"""Translate basketball questions into ordered selections and a separate measurement."""

import re
from dataclasses import dataclass, field

from pydantic import ValidationError

from nbatools.data.identity.entity_resolution import player_identity_context
from nbatools.data.seasons import int_to_season, season_for_date, today
from nbatools.engine import PlayerGameRequest
from nbatools.interpretation.language import (
    Clarification,
    Resolver,
    Unsupported,
    normalize,
    player_id,
    unique,
)
from nbatools.interpretation.logic import bind_owners, compile_conditions
from nbatools.interpretation.measures import (
    METRICS as _STATS,
)
from nbatools.interpretation.measures import (
    PER_GAME,
    RATES,
    canonicalize,
    extract_conditions,
    extract_floor,
    verify_basis,
)
from nbatools.interpretation.measures import (
    STAT as _METRIC,
)
from nbatools.interpretation.subjects import subjects

_SEASON = re.compile(
    r"\b(?:(?:this|current|last|previous) season|(?:19|20)\d\d(?:[-/](?:\d{2}|\d{4}))?)\b"
)
_GAMES = r"(?:(?:such|qualifying|matching) )?(?:games?|appearances?|gp)\b"
_FLOOR = re.compile(
    rf"\b(?:min(?:imum)?(?: of)?|at least) (\d+) {_GAMES}|"
    rf"\b(\d+)(?:\+| or more) {_GAMES}|"
    rf"\b(\d+) {_GAMES} min(?:imum)?\b"
)
_WINDOW = re.compile(
    rf"\b(?:(in|over|during|of|from) (?:(?:his|their|the) )?)?"
    rf"(?:last|most recent|past) (\d+) {_GAMES}"
)
_DIRECTION = {
    "most": "desc",
    "highest": "desc",
    "descending": "desc",
    "desc": "desc",
    "top": "desc",
    "best": "desc",
    "fewest": "asc",
    "lowest": "asc",
    "ascending": "asc",
    "asc": "asc",
    "bottom": "asc",
    "worst": "asc",
}
_GROUP = (
    r"\b(?:(?:split |grouped )?by (?:venue|location)|"
    r"home (?:and |vs |versus |/ )?(?:away|road)(?: split)?)\b"
)

# Leave negation, alternatives and unsupported modifiers unconsumed.
_LINKS = set(
    (
        "in for by of the a an nba league during someone player players team teams "
        "among did do does on what which who "
        "when where had have has with they he his their was were is are and such qualifying "
        "matching season please me tell get score scored games game times appearances play played "
    ).split()
)


@dataclass
class _Slots:
    notes: list[str] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    directions: list[str] = field(default_factory=list)
    metrics: list[str] = field(default_factory=list)
    modes: list[str] = field(default_factory=list)
    rank: bool = False
    list_games: bool = False
    comparison: bool = False


def _season(text: str, notes: list[str]):
    current = season_for_date(today())
    years = []
    for match in _SEASON.finditer(text):
        token = match[0]
        if token.endswith("season"):
            previous = token.startswith(("last", "previous"))
            year = int(current[:4]) - int(previous)
        elif len(token) == 4:
            year = int(token) - 1
        else:
            year = int(token[:4])
            if not str(year + 1).endswith(token[5:]):
                raise Clarification("Which season? Use consecutive years such as 2025–26.")
        years.append(int_to_season(year))
    if not years:
        notes.append(f"Default season: {current}.")
    season = unique(years, "Specify one season.", current)
    text = _SEASON.sub(" ", text)
    competitions = []
    for match in re.finditer(r"\b(regular season|postseason|playoffs?)\b", text):
        competitions.append("Regular Season" if match[0] == "regular season" else "Playoffs")
    if not competitions:
        notes.append("Regular season by default.")
    return (
        re.sub(r"\b(regular season|postseason|playoffs?)\b", " ", text),
        season,
        unique(competitions, "Choose regular season or playoffs.", "Regular Season"),
    )


def _consume(words: list[str], slots: _Slots):
    i = 0
    while i < len(words):
        word = words[i]
        if word == "record":
            slots.modes.append("record")
        elif word in _STATS:
            slots.metrics.append(_STATS[word])
            if word in PER_GAME:
                slots.modes.append("average")
        elif word in _DIRECTION:
            slots.directions.append(_DIRECTION[word])
        elif word in {"average", "averaged", "averages", "averaging", "avg"}:
            slots.modes.append("average")
        elif word in {"total", "totals", "sum", "combined"}:
            slots.modes.append("total")
        elif word in {"count", "frequency"}:
            slots.modes.append("count")
        elif word in {
            "rank",
            "ranked",
            "ranking",
            "leaders",
            "leaderboard",
            "led",
            "leads",
            "leader",
            "leading",
            "sort",
        }:
            slots.rank = True
        elif word in {"show", "list", "log", "find", "logs", "display"}:
            slots.list_games = True
        elif word in {"compare", "comparison"}:
            slots.comparison = True
        elif word not in _LINKS:
            raise Unsupported("Check the name or enter the conditions in the builder.")
        i += 1


def interpret(
    query: str, *, resolver: Resolver = player_id
) -> tuple[PlayerGameRequest, tuple[str, ...]]:
    """Translate the complete question and report applied defaults without querying statistics."""
    text = normalize(query)
    if not text or len(text.split()) > 128 or re.search(r"\d{10}", text):
        raise Clarification("Ask a single basketball question.")
    if text.count("(") != text.count(")") or text.count("(") > 8:
        raise Clarification("Check the parentheses around the conditions.")
    if "@" in text:
        raise Unsupported("Use names and write against to identify an opponent.")
    text = canonicalize(text)
    if re.search(rf"\b(?:19|20)\d\d(?:\+)? {_METRIC}\b", text):
        raise Clarification(
            "State the season as two years and give single-game filters separately."
        )
    slots = _Slots()
    text, season, competition = _season(text, slots.notes)
    minimum = unique(
        (int(next(g for g in m.groups() if g)) for m in _FLOOR.finditer(text)),
        "Choose one minimum number of games.",
        1,
    )
    text = _FLOOR.sub(" ", text)
    text, attempts, attempt_basis = extract_floor(text)
    limits = []

    def limit(m):
        slots.directions.append(_DIRECTION[m[1]])
        limits.append(int(m[2]))
        return m[1]

    text = re.sub(r"\b(top|bottom) (\d+)\b", limit, text)
    game_extreme = bool(
        re.search(
            rf"\b(?:in|for) (?:a|1) (?:single )?game\b|"
            rf"\b(?:highest|lowest|best|worst|top|bottom) (?:{_METRIC}) games?\b|"
            rf"\b(?:{_METRIC}) (?:high|low)\b",
            text,
        )
    )
    text = re.sub(r"\bsingle game\b", "game", text)
    text = re.sub(r"\b(high|low)\b", lambda m: "highest" if m[0] == "high" else "lowest", text)
    group = "player_venue" if re.search(_GROUP, text) else "player"
    dimensions = []
    count_unit = None
    text = re.sub(_GROUP, " ", text)
    if group == "player_venue":
        dimensions.append("venue")
    if re.search(r"\bwins (?:vs|versus) losses\b", text):
        dimensions.append("outcome")
        text = re.sub(r"\bwins (?:vs|versus) losses\b", " ", text)
    split = r"(?:team|opponent|outcome|month|season|decade)"

    def by(m):
        dimensions.extend(m[1].split(" and "))
        return " "

    text = re.sub(rf"\b(?:(?:split|grouped) )?by ({split}(?: and {split})*)\b", by, text)
    unit = re.search(
        r"\b(?:how many|count) (?:distinct |different |unique )?"
        r"(players|nba games|team games|performances)\b",
        text,
    )
    if unit:
        count_unit = {
            "players": "distinct_players",
            "nba games": "distinct_games",
            "team games": "team_games",
            "performances": "count",
        }[unit[1]]
        text = (
            text[: unit.start()]
            + (" players " if unit[1] == "players" else " ")
            + text[unit.end() :]
        )
    windows = list(_WINDOW.finditer(text))
    if len(windows) > 1:
        raise Clarification("Choose one recent-game window.")
    text = _WINDOW.sub(" ", text)
    if re.search(r"\b(?:when|where|with|record)\b", text):
        text = re.sub(r"(?<!\d )(double_double|triple_double)\b", r"1+ \1", text)
    remaining, conditions = extract_conditions(text)
    markers = iter(range(len(conditions)))
    remaining = re.sub("!", lambda m: f"!{next(markers)}", remaining)
    remaining = bind_owners(remaining, conditions)
    with player_identity_context():
        text, scope = subjects(remaining, conditions, season, competition, slots.notes, resolver)
    text = re.sub(r"\( *\)", " ", text)
    words, conditions = compile_conditions(text, conditions)
    text = " ".join(words)
    text = re.sub(r"\bper game\b", "average", text)
    quantity = bool(re.search(rf"\bhow many (?:total )?{_METRIC}\b", text))
    text = re.sub(r"\bhow many\b", " " if quantity else "count", text)
    if re.search(r"\b(?:stats|statistics)\b", text):
        if not scope.players and not scope.teams:
            raise Clarification("Whose statistics would you like?")
        text = re.sub(r"\b(?:stats|statistics)\b", " ", text)
        if not any(word in _STATS for word in text.split()):
            slots.metrics.append("pts")
            slots.notes.append("Points per game shown with totals for other available box scores.")
    _consume(text.split(), slots)
    named = bool(scope.players or scope.teams)
    if count_unit:
        slots.modes.append(count_unit)
        scope.overall = True
    if dimensions:
        if scope.subject in dimensions and not scope.overall:
            dimensions.remove(scope.subject)
        if group != "player_venue" or scope.team or len(dimensions) != 1:
            group = tuple(dimensions if scope.overall else [scope.subject, *dimensions])
    else:
        group = "all" if scope.overall else scope.subject
    if len(scope.players) > 1 and {"combined", "combined_pts"}.intersection(text.split()):
        raise Unsupported("A combined total across different players is unavailable.")
    slots.steps.extend(conditions)
    if windows:
        m = windows[0]
        step = {"last": int(m[2])}
        if m[1] and not {"such", "qualifying", "matching"}.intersection(m[0].split()):
            slots.steps.insert(0, step)
        else:
            slots.steps.append(step)

    rank = unique(slots.directions, "Rank highest or lowest first?")
    if rank is None and (slots.rank or (not named and not scope.overall)):
        rank = "desc"
    if len(scope.players) > 1 and not slots.comparison and (conditions or windows):
        raise Clarification("Do you want a comparison or games when both players qualified?")
    if slots.comparison and max(len(scope.players), len(scope.teams)) < 2:
        raise Clarification("Which players should be compared?")
    metric = unique(slots.metrics, "Which statistic should the answer measure?")
    mode = unique(slots.modes, "Do you want a total, a per-game average, or a game count?")
    if mode == "record" and metric:
        raise Clarification("Do you want a record or a measured statistic?")
    if (mode == "count" or count_unit) and metric:
        raise Clarification("Do you want the number of games or a statistic over those games?")
    if quantity and not mode:
        mode = "total"
    if not metric and not slots.steps and not windows and not named and not mode:
        raise Clarification("Which statistic should the answer measure?")
    if mode is None:
        if slots.list_games and metric and not rank and "games" in text.split():
            mode = "games"
        elif metric:
            mode = (
                "total"
                if (rank and not named or metric in {"triple_double", "double_double"})
                else "average"
            )
        elif scope.team and "games" in text.split() and conditions and not rank:
            mode = "games"
        elif scope.team and not scope.overall and not slots.list_games and not rank:
            mode = "record"
        else:
            mode = "count" if rank else "games"
    if mode in {"average", "total"} and not metric:
        raise Clarification("Which statistic should the answer measure?")
    verify_basis(metric, attempts, attempt_basis)
    if metric in RATES:
        if "total" in slots.modes:
            raise Clarification("Rates cannot be added. Which measurement should be totalled?")
        mode = "rate"
    if game_extreme:
        if not metric or not rank or group != scope.subject:
            raise Clarification("Which statistic and direction for the game ranking?")
        if named:
            group = (scope.subject, "game")
            mode = "rate" if metric in RATES else "total"
            if not limits:
                limits.append(1)
        else:
            mode = "high" if rank == "desc" else "low"
    try:
        request = PlayerGameRequest(
            season=season,
            season_type=competition,
            **scope.fields(),
            steps=slots.steps,
            metric=metric or "pts",
            calculation=mode,
            minimum=minimum,
            min_attempts=attempts,
            group_by=group,
            rank=rank,
            limit=unique(limits, "Choose one result limit."),
        )
    except ValidationError as exc:
        raise Clarification("Check the game thresholds, limits and player names.") from exc
    return request, tuple(slots.notes)


def translate(query: str, *, resolver: Resolver = player_id) -> PlayerGameRequest:
    return interpret(query, resolver=resolver)[0]
