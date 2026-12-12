"""Translate basketball questions into ordered selections and a separate measurement."""

import re
from dataclasses import dataclass, field
from functools import partial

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

_STATS = {
    "pts": "pts",
    "pt": "pts",
    "point": "pts",
    "points": "pts",
    "scoring": "pts",
    "ppg": "pts",
    "reb": "reb",
    "rebs": "reb",
    "rebound": "reb",
    "rebounds": "reb",
    "boards": "reb",
    "rpg": "reb",
    "ast": "ast",
    "asts": "ast",
    "assist": "ast",
    "assists": "ast",
    "dimes": "ast",
    "apg": "ast",
}
_METRIC = r"(?:" + "|".join(_STATS) + r")"
_BOUNDS = {
    r"at least|>=|minimum(?: of)?|min(?:imum)?": ">=",
    r"more than|over|above|greater than|>": ">",
    r"at most|no more than|up to|<=": "<=",
    r"fewer than|less than|below|under|<": "<",
    r"exactly|equal to|=": "=",
}
_COMPARISON = "|".join(_BOUNDS)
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
_CONDITION = re.compile(
    rf"(?<!\S)(?:(score|scored|scoring|recorded|recording) )?"
    rf"(?:({_COMPARISON}) *)?(no|\d+)(\+| or more| or fewer)? ({_METRIC})\b"
    r"( or more| or fewer)?"
)
_DIRECTION = {
    "most": "desc",
    "highest": "desc",
    "descending": "desc",
    "desc": "desc",
    "top": "desc",
    "fewest": "asc",
    "lowest": "asc",
    "ascending": "asc",
    "asc": "asc",
    "bottom": "asc",
}
_GROUP = (
    r"\b(?:(?:split |grouped )?by (?:venue|location)|"
    r"home (?:and |vs |versus |/ )?(?:away|road)(?: split)?)\b"
)

# Leave negation, alternatives and unsupported modifiers unconsumed.
_LINKS = set(
    (
        "in for by of the a an nba league player players among did do does on what which who "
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
    players: list[int] = field(default_factory=list)
    rank: bool = False
    list_games: bool = False
    comparison: bool = False
    subject_connector: str = ""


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


def _condition(match: re.Match):
    verb, before, number, middle, stat, suffix = match.groups()
    if verb in {"score", "scoring", "scored"} and _STATS[stat] != "pts":
        raise Clarification("Which statistic applies to the scoring condition?")
    if middle and suffix:
        raise Clarification("Choose one comparison for the game threshold.")
    after = middle or suffix
    if stat in {"ppg", "apg", "rpg"}:
        raise Clarification("Do you mean a single-game threshold or a per-game average?")
    if before and after or number == "no" and (before or after):
        raise Clarification("Choose one comparison for the game threshold.")
    comparator = next((v for k, v in _BOUNDS.items() if before and re.fullmatch(k, before)), None)
    if after:
        comparator = "<=" if after == " or fewer" else ">="
    n = 0 if number == "no" else int(number)
    # This slice deals in integral box counts and the contract has inclusive bounds.
    if comparator == ">":
        return {"stat": _STATS[stat], "min_value": n + 1}
    if comparator == "<":
        return {"stat": _STATS[stat], "max_value": n - 1}
    if comparator == ">=":
        return {"stat": _STATS[stat], "min_value": n}
    if comparator == "<=":
        return {"stat": _STATS[stat], "max_value": n}
    return {"stat": _STATS[stat], "min_value": n, "max_value": n}


def _consume(words: list[str], slots: _Slots, resolve: Resolver):
    i = 0
    while i < len(words):
        word = words[i]
        if word in {"wins", "win", "won", "victories", "losses", "loss", "lost", "defeats"}:
            slots.steps.append({"wl": "W" if word in {"wins", "win", "won", "victories"} else "L"})
        elif word in _STATS:
            slots.metrics.append(_STATS[word])
            if word in {"ppg", "apg", "rpg"}:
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
        elif word in _LINKS:
            if word in {"and", "with"}:
                slots.subject_connector = word
        else:
            # Resolve the longest complete mention. Unknown words cannot disappear into
            # a shorter successful match, including after a valid player name.
            for end in range(min(i + 5, len(words)), i, -1):
                found = resolve(" ".join(words[i:end]))
                if found:
                    if slots.players and slots.subject_connector != "and":
                        raise Clarification("Do you want a comparison or games played together?")
                    slots.players.append(found)
                    slots.subject_connector = ""
                    i = end - 1
                    break
            else:
                raise Unsupported(
                    "Check the player spelling or enter the conditions in the builder."
                )
        i += 1


def interpret(
    query: str, *, resolver: Resolver = player_id
) -> tuple[PlayerGameRequest, tuple[str, ...]]:
    """Translate the complete question and report applied defaults without querying statistics."""
    text = normalize(query)
    if not text or len(text.split()) > 128 or re.search(r"\d{10}", text):
        raise Clarification("Ask a single basketball question.")
    if re.search(r"\b(?:in|for) (?:a|one|1) (?:single )?game\b", text):
        raise Unsupported("Single-game rankings are unavailable.")
    if re.search(rf"\b(?:19|20)\d\d(?:\+)? {_METRIC}\b", text):
        raise Clarification(
            "State the season as two years and give single-game filters separately."
        )
    if re.search(r"\b(?:wins?|won|losses|loss|lost|victories|defeats?) by\b", text):
        raise Unsupported("Winning and losing margins need team scores.")
    slots = _Slots()
    text, season, competition = _season(text, slots.notes)
    minimum = unique(
        (int(next(g for g in m.groups() if g)) for m in _FLOOR.finditer(text)),
        "Choose one minimum number of games.",
        1,
    )
    text = _FLOOR.sub(" ", text)
    limits = []

    def limit(m):
        slots.directions.append(_DIRECTION[m[1]])
        limits.append(int(m[2]))
        return " "

    text = re.sub(r"\b(top|bottom) (\d+)\b", limit, text)
    group = "player_venue" if re.search(_GROUP, text) else "player"
    text = re.sub(_GROUP, " ", text)
    windows = list(_WINDOW.finditer(text))
    if len(windows) > 1:
        raise Clarification("Choose one recent-game window.")
    text = _WINDOW.sub(" ", text)
    # Keep a reversed comparison attached to its own measure.
    text = re.sub(
        rf"\b({_METRIC}) *({_COMPARISON}) *(\d+)\b(?! (?:{_METRIC})\b)",
        r"\2 \3 \1",
        text,
    )
    conditions = []
    for m in _CONDITION.finditer(text):
        if re.search(r"\b(?:averaging|averages?|averaged|total) $", text[: m.start()]) or text[
            m.end() :
        ].startswith(" per game"):
            raise Clarification("Do you mean a game threshold or a group average?")
        conditions.append(_condition(m))
    remaining = _CONDITION.sub("!", text)
    if re.search(rf"\b{_METRIC} and !|! and {_METRIC}\b", remaining):
        raise Clarification("Give a separate threshold for each statistic.")
    text = remaining.replace("!", " ")
    text = re.sub(r"\bper game\b", "average", text)
    quantity = bool(re.search(rf"\bhow many (?:total )?{_METRIC}\b", text))
    text = re.sub(r"\bhow many\b", " " if quantity else "count", text)
    with player_identity_context():
        resolve = partial(player_id, season=season) if resolver is player_id else resolver
        _consume(text.split(), slots, resolve)
    if len(slots.players) > 1 and "combined" in text.split():
        raise Unsupported("A combined total across different players is unavailable.")
    if len({step["wl"] for step in slots.steps}) > 1:
        raise Clarification("Choose wins or losses.")
    slots.steps.extend(conditions)
    if windows:
        m = windows[0]
        step = {"last": int(m[2])}
        if m[1] and not {"such", "qualifying", "matching"}.intersection(m[0].split()):
            slots.steps.insert(0, step)
        else:
            slots.steps.append(step)

    rank = unique(slots.directions, "Rank highest or lowest first?")
    if rank is None and (slots.rank or not slots.players):
        rank = "desc"
    if len(slots.players) > 1 and not slots.comparison and (conditions or windows):
        raise Clarification("Do you want a comparison or games when both players qualified?")
    if slots.comparison and len(slots.players) < 2:
        raise Clarification("Which players should be compared?")
    metric = unique(slots.metrics, "Which statistic should the answer measure?")
    mode = unique(slots.modes, "Do you want a total, a per-game average, or a game count?")
    if mode == "count" and metric:
        raise Clarification("Do you want the number of games or a statistic over those games?")
    if quantity and not mode:
        mode = "total"
    if not metric and not slots.steps and not windows and not slots.players:
        raise Clarification("Which statistic should the answer measure?")
    if mode is None:
        if slots.list_games and metric and not rank and "games" in text.split():
            mode = "games"
        elif metric:
            mode = "total" if rank and not slots.players else "average"
        else:
            mode = "count" if rank else "games"
    if mode in {"average", "total"} and not metric:
        raise Clarification("Which statistic should the answer measure?")
    try:
        request = PlayerGameRequest(
            season=season,
            season_type=competition,
            player_ids=slots.players or None,
            steps=slots.steps,
            metric=metric or "pts",
            calculation=mode,
            minimum=minimum,
            group_by=group,
            rank=rank,
            limit=unique(limits, "Choose one result limit."),
        )
    except ValidationError as exc:
        raise Clarification("Check the game thresholds, limits and player names.") from exc
    return request, tuple(slots.notes)


def translate(query: str, *, resolver: Resolver = player_id) -> PlayerGameRequest:
    return interpret(query, resolver=resolver)[0]
