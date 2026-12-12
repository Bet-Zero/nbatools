"""Translate basketball questions into ordered selections and a separate measurement."""

import re
from dataclasses import dataclass, field

from pydantic import ValidationError

from nbatools.data.identity.entity_resolution import player_identity_context
from nbatools.data.ratings import RATINGS
from nbatools.engine import PlayerGameRequest
from nbatools.interpretation.calendar import extract_calendar
from nbatools.interpretation.context import extract_basis, extract_context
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
    PLAYER_RATES,
    RATES,
    canonicalize,
    extract_conditions,
    extract_floor,
    verify_basis,
)
from nbatools.interpretation.measures import (
    STAT as _METRIC,
)
from nbatools.interpretation.sequences import extract_sequence
from nbatools.interpretation.subjects import direct_ids, subjects

_GAMES = r"(?:(?:such|qualifying|matching) )?(?:games?|appearances?|gp|meetings?)\b"
_FLOOR = re.compile(
    rf"\b(?:min(?:imum)?(?: of)?|at least) (\d+) {_GAMES}|"
    rf"\b(\d+)(?:\+| or more) {_GAMES}|"
    rf"\b(\d+) {_GAMES} min(?:imum)?\b"
)
_WINDOW = re.compile(
    rf"\b(?:(in|over|during|of|from|within|among) (?:(?:his|their|the) )?)?"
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
    if not text or len(text.split()) > 128:
        raise Clarification("Ask a single basketball question.")
    if text.count("(") != text.count(")") or text.count("(") > 8:
        raise Clarification("Check the parentheses around the conditions.")
    if "@" in text:
        raise Unsupported("Use names and write against to identify an opponent.")
    if re.search(r"\b(?:(?:point|shooting) guards?|(?:power|small) forwards?)\b", text):
        raise Unsupported("Position evidence covers guards, forwards and centers.")
    text, game_ids = direct_ids(text)
    text, basis = extract_basis(text, game_ids)
    text = canonicalize(text)
    slots = _Slots()
    individual = re.search(
        r"\b(?:who|which player|leaders?|players|rank(?:ed)?|top|bottom)\b", text
    )
    text, context = extract_context(text, slots.notes)
    if context.calculation:
        slots.modes.append(context.calculation)
    text, calendar = extract_calendar(text, slots.notes, game_ids)
    minimum = unique(
        (int(next(g for g in m.groups() if g)) for m in _FLOOR.finditer(text)),
        "Choose one minimum number of games.",
        1,
    )
    text = _FLOOR.sub(" ", text)
    text, sequence, length = extract_sequence(text, slots.notes)
    text = " ".join(text.split())
    rolling = sequence.get("sequence") == "rolling"
    if sequence and not rolling:
        slots.modes.append("count")
        if length:
            if minimum not in {1, length}:
                raise Clarification("Choose one minimum streak length.")
            minimum = length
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
            rf"\b(?:{_METRIC}) (?:high|low)\b|\b(?:high|low) (?:{_METRIC})\b",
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
    split = (
        r"(?:team|opponent|outcome|month|season|decade|round|series|"
        r"conference|division|role|position)"
    )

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
    if (sequence and not rolling) or re.search(r"\b(?:when|where|with|record)\b", text):
        text = re.sub(r"(?<!\d )(double_double|triple_double)\b", r"1+ \1", text)
    remaining, conditions = extract_conditions(" ".join(text.split()), period=context.period)
    markers = iter(range(len(conditions)))
    remaining = re.sub("!", lambda m: f"!{next(markers)}", remaining)
    remaining = bind_owners(remaining, conditions)
    with player_identity_context():
        text, scope = subjects(
            remaining,
            conditions,
            calendar["season"],
            calendar["season_type"],
            slots.notes,
            resolver,
            lineup=basis == "lineup",
            player_scope=context.players,
            team_scope=context.teams or bool(RATINGS.intersection(remaining.split())),
        )
    text = re.sub(r"\( *\)", " ", text)
    # A game-level question with no player or team named counts NBA games once.
    league_games = (
        context.steps
        and not context.players
        and not conditions
        and not scope.players
        and not scope.teams
        and not individual
    )
    text = context.bind(text, conditions)
    words, conditions = compile_conditions(text, conditions)
    text = " ".join(words)
    if league_games and (
        count_unit == "distinct_games" or re.search(r"\bhow many (?:nba )?games\b", text)
    ):
        scope.team = True
        count_unit = "distinct_games"
        text = re.sub(r"\bhow many (?:nba )?games\b", " ", text)
    team_population = (
        context.players and scope.teams and not scope.players and not individual and not count_unit
    )
    if team_population and re.search(r"\bhow many games\b", text):
        slots.modes.append("distinct_games")
        text = re.sub(r"\bhow many games\b", " ", text)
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
    named = bool(scope.teams if scope.team or team_population else scope.players)
    if count_unit:
        slots.modes.append(count_unit)
        scope.overall = True
    primary = "team" if team_population else scope.subject
    if basis == "lineup":
        primary = "lineup"
    if dimensions:
        if primary in dimensions and not scope.overall:
            dimensions.remove(primary)
        if group != "player_venue" or primary == "team" or len(dimensions) != 1:
            group = tuple(dimensions if scope.overall else [primary, *dimensions])
    else:
        group = "all" if scope.overall else primary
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

    if "def_rating" in slots.metrics and {"best", "worst"}.intersection(text.split()):
        if len(slots.directions) > 1:
            raise Clarification("Should defensive rating rank highest or lowest first?")
        slots.directions = ["asc" if "best" in text.split() else "desc"]
    rank = unique(slots.directions, "Rank highest or lowest first?")
    if rank is None and (slots.rank or (not named and not scope.overall)):
        rank = "desc"
    if (
        basis != "lineup"
        and len(scope.players) > 1
        and not slots.comparison
        and (conditions or windows)
    ):
        raise Clarification("Do you want a comparison or games when both players qualified?")
    if slots.comparison and max(len(scope.players), len(scope.teams)) < 2:
        raise Clarification("Which players should be compared?")
    metric = unique(slots.metrics, "Which statistic should the answer measure?")
    mode = unique(slots.modes, "Do you want a total, a per-game average, or a game count?")
    if (
        named
        and metric == "game_score"
        and rank
        and not mode
        and not sequence
        and group == scope.subject
    ):
        game_extreme = True
    if sequence and not rolling and not conditions:
        raise Clarification("What has to happen each game for the streak to continue?")
    if rolling and not (rank and metric):
        raise Clarification("Give a statistic and direction for the ranked stretches.")
    if context.calculation and metric:
        raise Clarification("Choose a playoff result or a statistical measure.")
    if context.calculation and not scope.team and context.calculation != "appearances":
        raise Unsupported("A team result cannot establish a player’s titles or series wins.")
    if mode == "record" and metric:
        raise Clarification("Do you want a record or a measured statistic?")
    if (mode == "count" or count_unit) and metric:
        raise Clarification("Do you want the number of games or a statistic over those games?")
    if basis == "on_off" and not metric:
        raise Clarification("Compare on/off plus-minus or minutes?")
    if (quantity or (basis != "game" and metric)) and not mode:
        mode = "total"
    if not metric and not slots.steps and not windows and not named and not mode:
        raise Clarification("Which statistic should the answer measure?")
    if mode is None:
        if slots.list_games and metric and not rank and "games" in text.split():
            mode = "games"
        elif metric:
            mode = (
                "total"
                if (rank and (not named or rolling) or metric in {"triple_double", "double_double"})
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
    if metric in PLAYER_RATES and scope.team:
        raise Clarification("Give a player or player population for this rate.")
    if metric in RATINGS and not scope.team:
        raise Unsupported("Ratings and pace use team results.")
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
            **calendar,
            **sequence,
            basis=basis,
            period=context.period,
            game_ids=game_ids or None,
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
