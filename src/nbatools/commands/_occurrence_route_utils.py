"""Occurrence and compound-occurrence detection, extraction, and route helpers.

Extracted from natural_query.py to reduce file size and give the
occurrence route-family clearer ownership.
"""

from __future__ import annotations

import re

from nbatools.commands._constants import contains_boolean_or
from nbatools.commands._seasons import default_end_season

# ---------------------------------------------------------------------------
# Single occurrence event extraction
# ---------------------------------------------------------------------------


_RANKED_COUNT = re.compile(r"\b(?:top|best|worst|highest|lowest|biggest|greatest)\s*$")


# "20 points or fewer" / "2 turnovers or less": the number is a maximum.
# "30 points or less than 5 assists" is two conditions joined by "or".
_OR_FEWER_AFTER = re.compile(r"\s+or\s+(?:fewer|less)\b(?!\s+than)")


def _explicit_equality(text: str) -> dict | None:
    """Reuse shared spans before a bare event reader can reinterpret the value."""
    from nbatools.commands._constants import STAT_EQUALITY_OPERATOR
    from nbatools.commands._parse_helpers import extract_threshold_conditions

    for condition in extract_threshold_conditions(text):
        if (
            re.search(STAT_EQUALITY_OPERATOR, condition.get("text", ""))
            and condition["min_value"] is not None
            and condition["min_value"] == condition["max_value"]
        ):
            return {k: condition[k] for k in ("stat", "min_value", "max_value")}
    return None


def extract_occurrence_event(text: str) -> dict | None:
    """Detect and extract an occurrence-event definition from natural language.

    Returns a dict with either:
    - {"stat": str, "min_value": float}  for single-stat thresholds
    - {"special_event": str}  for multi-stat events (triple_double, double_double)

    Returns None if no occurrence event is detected.

    Examples:
        "40 point games"       → {"stat": "pts", "min_value": 40}
        "40-point games"       → {"stat": "pts", "min_value": 40}
        "5+ three games"       → {"stat": "fg3m", "min_value": 5}
        "triple doubles"       → {"special_event": "triple_double"}
        "double doubles"       → {"special_event": "double_double"}
        "15 rebound games"     → {"stat": "reb", "min_value": 15}
        "120 point games"      → {"stat": "pts", "min_value": 120}
        "games with 5+ threes" → {"stat": "fg3m", "min_value": 5}
    """
    # Special events: triple double / double double
    if re.search(r"\btriple[- ]?doubles?\b", text):
        return {"special_event": "triple_double"}
    if re.search(r"\bdouble[- ]?doubles?\b", text):
        return {"special_event": "double_double"}

    equality = _explicit_equality(text)
    if equality:
        return equality

    # Pattern: "NUMBER+ STAT games" or "NUMBER STAT games" or "NUMBER-STAT games"
    stat_event_patterns = [
        # "40+ point games", "5+ three games", "15+ rebound games"
        (r"\b(\d+)\+?\s*[- ]?(point|pts|scoring)\s+games?\b", "pts"),
        (r"\b(\d+)\+?\s*[- ]?(rebound|reb|rebounds)\s+games?\b", "reb"),
        (r"\b(\d+)\+?\s*[- ]?(assist|ast|assists)\s+games?\b", "ast"),
        (r"\b(\d+)\+?\s*[- ]?(steal|stl|steals)\s+games?\b", "stl"),
        (r"\b(\d+)\+?\s*[- ]?(block|blk|blocks)\s+games?\b", "blk"),
        (r"\b(\d+)\+?\s*[- ]?(three|3pm|threes|3s|three-pointer|fg3m)\s+games?\b", "fg3m"),
        (r"\b(\d+)\+?\s*[- ]?(turnover|tov|turnovers)\s+games?\b", "tov"),
    ]

    for pattern, stat in stat_event_patterns:
        for m in re.finditer(pattern, text):
            # "top 5 scoring games": a count of games to list, not 5+ points.
            if _RANKED_COUNT.search(text[: m.start()]):
                continue
            if re.search(r"\bat\s+least\s+$", text[: m.start()]):
                return {"stat": stat, "min_value": float(m.group(1))}
            return _threshold_condition(stat, m.group(1), m.group(0))

    # Explicit inclusive event floor, using the shared stat vocabulary.
    event_floor = re.search(
        rf"\bgames?\s+(?:scoring|grabbing|dishing)\s+at\s+least\s+(\d+)\s+({_COMPOUND_STAT_WORDS})\b",
        text,
    )
    if event_floor:
        return {
            "stat": _COMPOUND_STAT_MAP[event_floor.group(2)],
            "min_value": float(event_floor.group(1)),
        }

    # Pattern: "games with NUMBER+ STAT" or "games scoring NUMBER+"
    games_with_patterns = [
        (r"\bgames?\s+(?:with|scoring|of)\s+(\d+)\+?\s+(?:or\s+more\s+)?(points?|pts)\b", "pts"),
        (r"\bgames?\s+(?:with|grabbing)\s+(\d+)\+?\s+(?:or\s+more\s+)?(rebounds?|reb)\b", "reb"),
        (r"\bgames?\s+(?:with|dishing)\s+(\d+)\+?\s+(?:or\s+more\s+)?(assists?|ast)\b", "ast"),
        (r"\bgames?\s+(?:with)\s+(\d+)\+?\s+(?:or\s+more\s+)?(steals?|stl)\b", "stl"),
        (r"\bgames?\s+(?:with)\s+(\d+)\+?\s+(?:or\s+more\s+)?(blocks?|blk)\b", "blk"),
        (
            # Not "8 three point attempts" (attempts, not makes).
            r"\bgames?\s+(?:with)\s+(\d+)\+?\s+(?:or\s+more\s+)?(threes?|3pm|3s|fg3m|three-pointers?)\b"
            r"(?![\s-]+(?:point|pointers?|attempts?|attempted|tries)\b)",
            "fg3m",
        ),
        (r"\bgames?\s+(?:with)\s+(\d+)\+?\s+(?:or\s+more\s+)?(turnovers?|tov)\b", "tov"),
    ]

    for pattern, stat in games_with_patterns:
        m = re.search(pattern, text)
        if m:
            # "games with 20 points or fewer" is an upper bound; reading the
            # number as a minimum too left only games with exactly 20.
            if _OR_FEWER_AFTER.match(text, m.end()):
                return {"stat": stat, "min_value": None, "max_value": float(m.group(1))}
            return _threshold_condition(stat, m.group(1), m.group(0))

    return None


def _threshold_condition(stat: str, number: str, phrase: str) -> dict:
    """One "N stat" game condition: at least N, except a bare zero.

    "10 assist games" means ten or more, but "0 turnover games" means none at
    all. Reading zero as a lower bound made every game qualify, so "10+
    assists and 0 turnovers" silently counted every 10-assist game. "0+"
    keeps its literal at-least reading.
    """
    value = float(number)
    if value == 0 and "+" not in phrase and "or more" not in phrase:
        return {"stat": stat, "min_value": None, "max_value": 0.0}
    return {"stat": stat, "min_value": value}


# ---------------------------------------------------------------------------
# Compound occurrence event extraction
# ---------------------------------------------------------------------------

# Stat aliases for compound occurrence parsing
_COMPOUND_STAT_MAP = {
    "points": "pts",
    "point": "pts",
    "pts": "pts",
    "rebounds": "reb",
    "rebound": "reb",
    "reb": "reb",
    "assists": "ast",
    "assist": "ast",
    "ast": "ast",
    "steals": "stl",
    "steal": "stl",
    "stl": "stl",
    "blocks": "blk",
    "block": "blk",
    "blk": "blk",
    "threes": "fg3m",
    "three": "fg3m",
    "3pm": "fg3m",
    "3s": "fg3m",
    "fg3m": "fg3m",
    "three-pointers": "fg3m",
    "three-pointer": "fg3m",
    "turnovers": "tov",
    "turnover": "tov",
    "tov": "tov",
    # Multi-word stat phrases: a list item the parser did not recognize was
    # dropped, so "3 or fewer made threes and 30 points" kept only the bound.
    "made threes": "fg3m",
    "made three": "fg3m",
    "made 3s": "fg3m",
    "made three-pointers": "fg3m",
    "made three-pointer": "fg3m",
    "field goal attempts": "fga",
    "field goal attempt": "fga",
    "fga": "fga",
}

_COMPOUND_STAT_WORDS = (
    r"made (?:threes?|3s|three-pointers?)|field goal attempts?|fga|"
    r"points?|pts|rebounds?|reb|assists?|ast|steals?|stl|"
    r"blocks?|blk|threes?|3pm|3s|fg3m|three-pointers?|turnovers?|tov"
)

#: "0", "zero" and "no" all state an exact zero ("a 10-assist, no-turnover game").
_CONDITION_NUMBER = r"(\d+\+?|zero|no)"

# A run of two or more "N stat" adjectives describing one game: "30 point 10
# rebound games", "30-point, 10-rebound games", "25 point 10 rebound 5 assist
# games", "10 assist 0 turnover games". Every adjective is a condition on the
# same game, exactly as "games with 30+ points and 10+ rebounds" states them.
_ADJECTIVE_CHAIN = re.compile(
    rf"(?:(?<=\s)|^){_CONDITION_NUMBER}\s*[- ]?\s*({_COMPOUND_STAT_WORDS})"
    rf"(?:(?:\s*,\s*|\s+(?:and|&)\s+|\s+){_CONDITION_NUMBER}\s*[- ]?\s*({_COMPOUND_STAT_WORDS}))+"
    r"\s+(?:games?|performances?|nights?|outings?|stat\s*lines?)\b"
)
# The game noun left out: "lebron 30 points 10 rebounds" kept only the
# rebounds. Only a run joined by spaces, with no bound word before it and no
# further "N stat" after it; lists joined by "and" or commas, and bounds such
# as "under", "exactly" or "between", stay with the list reader below.
_BOUND_WORD_BEFORE = (
    r"(?<!\bunder\s)(?<!\bover\s)(?<!\bexactly\s)(?<!\bleast\s)(?<!\bmost\s)"
    r"(?<!\bthan\s)(?<!\bbelow\s)(?<!\babove\s)(?<!\bbetween\s)(?<!\band\s)"
    r"(?<!\bjust\s)(?<!\bonly\s)(?<!\bmax\s)(?<!\bmin\s)(?<![<>=]\s)(?<![<>=])"
)
_CHAIN_ITEM = rf"{_CONDITION_NUMBER}\s*[- ]?\s*(?:{_COMPOUND_STAT_WORDS})\b"
# "30 points or more 10 rebounds or more": each item may carry its own floor.
_FLOOR_SUFFIX = r"(?:\s+or\s+(?:more|better|higher|above)\b)?"
_BARE_CHAIN = re.compile(
    rf"(?:(?<=\s)|^){_BOUND_WORD_BEFORE}{_CHAIN_ITEM}{_FLOOR_SUFFIX}"
    rf"(?:\s+{_CHAIN_ITEM}{_FLOOR_SUFFIX})+"
    rf"(?!\s*(?:,|&|\band\b)?\s*{_CHAIN_ITEM})"
    # "or more" / "or better" is the floor the run already reads.
    r"(?!\s+(?:or(?!\s+(?:more|better|higher|above)\b)|max|tops|at\s+most|exactly"
    r"|and\s+(?:under|below|fewer|less|lower|down))\b)"
)
# The run is someone else's line ("lakers allowed 110 points 45 rebounds",
# "held teams to 100 points") or capped ("limited to", "up to"): the list
# reader and the opponent readers handle those.
_NOT_OWN_FLOOR_BEFORE = re.compile(
    r"\b(?:allow\w*|gave\s+up|give\s+up|giving\s+up|gives\s+up|conced\w*|opp(?:onent)?s?|"
    r"opponent'?s|held|hold\w*|limit\w*|surrender\w*|to)\b"
)
_ITEM_BEFORE = re.compile(rf"{_CHAIN_ITEM}\s*(?:,|&|\band\b|\bor\b)?\s*$")


# "from 2023-24 to 2024-25", "2020 to 2024": a span, not a cap.
_SEASON_RANGE_TO = re.compile(r"\b\d{4}(?:-\d{2})?\s+(?:to|through|thru)\s+\d{4}(?:-\d{2})?\b")


def _bare_chain(text: str) -> re.Match | None:
    # The whole run or nothing: a match that starts inside a longer run
    # ("under 10 points 10 rebounds 5 assists") would drop its bound.
    for match in _BARE_CHAIN.finditer(text):
        before = text[: match.start()]
        before = _SEASON_RANGE_TO.sub(" ", before)
        if _ITEM_BEFORE.search(before) or _NOT_OWN_FLOOR_BEFORE.search(before):
            return None
        return match
    return None


_CHAIN_PART = re.compile(rf"{_CONDITION_NUMBER}\s*[- ]?\s*({_COMPOUND_STAT_WORDS})\b")

# Fan shorthand for points and rebounds, "30 and 10 games" / "30/10 games".
# The same reading and bounds the finder threshold parser already applies.
_FAN_COMBO = re.compile(r"(?<!\bbetween )\b(\d{1,2})\s*(?:and\s+|/\s*)?(\d{1,2})\s+games?\b")


def _chain_conditions(text: str) -> list[dict] | None:
    match = _ADJECTIVE_CHAIN.search(text) or _bare_chain(text)
    if match is None:
        return None
    conditions: list[dict] = []
    seen: set[str] = set()
    for number, stat_word in _CHAIN_PART.findall(match.group(0)):
        stat = _COMPOUND_STAT_MAP.get(stat_word)
        if stat is None or stat in seen:
            return None
        seen.add(stat)
        digits = "0" if number in ("zero", "no") else number.rstrip("+")
        conditions.append(_threshold_condition(stat, digits, number))
    return conditions if len(conditions) >= 2 else None


def _fan_combo_conditions(text: str) -> list[dict] | None:
    for match in _FAN_COMBO.finditer(text):
        pts_value, reb_value = int(match.group(1)), int(match.group(2))
        if 10 <= pts_value <= 60 and 5 <= reb_value <= 30 and pts_value >= reb_value:
            return [
                {"stat": "pts", "min_value": float(pts_value)},
                {"stat": "reb", "min_value": float(reb_value)},
            ]
    return None


# A verb can carry the stat the number belongs to, with the stat noun left out:
# "games scoring 120+ and making 15+ threes" states two conditions, but only the
# second one names its stat. Reading only the named half turned a two-condition
# question into an ordinary threes leaderboard. Every verb here already carries
# the same stat in ``extract_occurrence_event``'s "games scoring/grabbing/dishing
# N ..." patterns, so this adds no new vocabulary - only the elliptical form.
_ELLIPTICAL_STAT_VERBS = (
    (r"\b(?:scoring|scored|scores)\s+(\d+)\+?", "pts"),
    (r"\b(?:grabbing|grabbed|grabs)\s+(\d+)\+?", "reb"),
    (r"\b(?:dishing|dished|dishes)\s+(\d+)\+?", "ast"),
)


def _parse_single_threshold(text: str) -> dict | None:
    """Parse a single threshold phrase like '30+ points' or '10 rebounds'.

    Returns {"stat": str, "min_value": float} or None if no match.
    """
    # Pattern: "NUMBER+ STAT" or "NUMBER STAT" or "under NUMBER STAT"
    # Examples: "30+ points", "10 rebounds", "5+ threes", "under 10 turnovers"

    equality = _explicit_equality(text)
    if equality:
        return equality

    # Upper bounds. "under 2 turnovers" / "fewer than 2" are strict; "at most 1
    # turnover" / "1 or fewer turnovers" include the number. Read as a bare
    # number they became lower bounds ("at most 1 turnover" counted tov >= 1).
    stat_words = _COMPOUND_STAT_WORDS
    for pattern, strict in (
        (
            rf"(?<!\bno )(?<!\bnot )\b(?:under|below|fewer\s+than|less\s+than)"
            rf"\s+(\d+)\+?\s+({stat_words})\b",
            True,
        ),
        (rf"\bno(?:t)?\s+(?:greater\s+than|over|above)\s+(\d+)\s+({stat_words})\b", False),
        (
            rf"\b(?:at\s+most|no(?:t)?\s+more\s+than|a\s+max(?:imum)?\s+of|max(?:imum)?(?:\s+of)?)"
            rf"\s+(\d+)\s+({stat_words})\b",
            False,
        ),
        (rf"\b(\d+)\s+or\s+(?:fewer|less)\s+({stat_words})\b", False),
        (rf"\b(\d+)\s+({stat_words})\s+or\s+(?:fewer|less)\b(?!\s+than)", False),
    ):
        bound_match = re.search(pattern, text)
        if bound_match:
            stat = _COMPOUND_STAT_MAP.get(bound_match.group(2))
            if stat:
                value = float(bound_match.group(1))
                # "under 10" means < 10
                return {"stat": stat, "max_value": value - 0.0001 if strict else value}

    # Inclusive lower bounds that put the operator between the number and the
    # stat: "10 or more assists". The standard pattern below needs the stat
    # noun right after the number, so this form matched nothing and the whole
    # list fell back to a single condition ("30 points and 10 or more assists"
    # kept only the assists).
    lower_match = re.search(
        rf"\b(\d+)\s+or\s+more\s+(?:made\s+)?({stat_words})\b",
        text,
    ) or re.search(
        # "no fewer than 10 assists" is a floor, not the ceiling "fewer than" is.
        rf"\bno(?:t)?\s+(?:(?:fewer|less)\s+than|under|below)\s+(\d+)\s+(?:made\s+)?({stat_words})\b",
        text,
    )
    if lower_match:
        stat = _COMPOUND_STAT_MAP.get(lower_match.group(2))
        if stat:
            return _threshold_condition(stat, lower_match.group(1), lower_match.group(0))

    # Standard patterns: "30+ points", "10 rebounds", "0 turnovers", "no turnovers"
    standard_match = re.search(
        rf"\b(\d+\+?|zero|no)\s+({_COMPOUND_STAT_WORDS})\b(\s+or\s+more)?",
        text,
    )
    if standard_match:
        number = standard_match.group(1)
        stat_text = standard_match.group(2)  # already lowercase from pipeline normalization
        stat = _COMPOUND_STAT_MAP.get(stat_text)
        if stat:
            digits = "0" if number in ("zero", "no") else number.rstrip("+")
            return _threshold_condition(stat, digits, standard_match.group(0))

    # Verb-carried stat with the noun elided ("scoring 120+"). Tried last so an
    # explicit stat noun always wins: "scoring 30+ rebounds" stays rebounds.
    for pattern, stat in _ELLIPTICAL_STAT_VERBS:
        elliptical_match = re.search(pattern, text)
        if elliptical_match:
            return {"stat": stat, "min_value": float(elliptical_match.group(1))}

    return None


_BETWEEN_RANGE = re.compile(rf"\bbetween\s+(\d+)\s+and\s+(\d+)\s+({_COMPOUND_STAT_WORDS})\b")


def extract_compound_occurrence_event(text: str) -> list[dict] | None:
    """Extract compound occurrence conditions from natural language.

    Parses queries like:
    - "games with 30+ points and 10+ rebounds"
    - "40+ points and 5+ threes"
    - "25+ points and 10+ assists"
    - "120+ points and 15+ threes" (team)
    - "130+ points and under 10 turnovers"

    Returns a list of condition dicts:
    [{"stat": "pts", "min_value": 30}, {"stat": "reb", "min_value": 10}]

    Returns None if no compound pattern is detected or only single condition found.
    Only returns for queries that explicitly have AND between conditions.
    """
    # Check for compound pattern with " and " between thresholds
    # We need to detect patterns like "X+ stat and Y+ stat"
    # Receives pre-normalized (lowercased) text from _build_parse_state.
    text_lower = text

    chain = _chain_conditions(text_lower)
    if chain:
        return chain
    combo = _fan_combo_conditions(text_lower)
    if combo:
        return combo

    # Conditions are joined by "and", "&" or commas ("30 points, 10 rebounds
    # and 5 assists"). Matching only the first "X and Y" pair, or splitting
    # only on "and", silently dropped the rest of a longer list.
    if not re.search(r"\s(?:and|&)\s|,", text_lower):
        return None

    found_conditions: list[dict] = []
    seen_stats: set[str] = set()
    # "between 20 and 30 points" is one ranged condition; its "and" is not a
    # list separator (splitting there kept only "30 points" as a minimum).
    for range_match in _BETWEEN_RANGE.finditer(text_lower):
        stat = _COMPOUND_STAT_MAP.get(range_match.group(3))
        low, high = sorted((float(range_match.group(1)), float(range_match.group(2))))
        if stat and stat not in seen_stats:
            found_conditions.append({"stat": stat, "min_value": low, "max_value": high})
            seen_stats.add(stat)
    text_lower = _BETWEEN_RANGE.sub(" ", text_lower)
    for part in re.split(r"\s*(?:,|\s(?:and|&)\s)\s*", text_lower):
        cond = _parse_single_threshold(part)
        if cond:
            stat = cond.get("stat")
            if stat and stat not in seen_stats:
                found_conditions.append(cond)
                seen_stats.add(stat)

    # Only return if we found 2+ distinct conditions
    if len(found_conditions) >= 2:
        return found_conditions

    return None


# "players with 25 points and 10 rebounds", "players with a triple double":
# every player who had such a game, most often first. A bare "players with 30
# points" names no game and stays out (a game or a season total).
_PLAYERS_WITH = re.compile(
    r"^(?:(?:show|list|give)(?:\s+me)?\s+)?(?:all\s+)?(?:the\s+)?(?P<subject>players|teams)"
    r"\s+with\b"
)
# "who had 30 points and 10 rebounds at least 3 times", "which players have 3
# or more triple doubles": the same list, read only when a count of games is
# stated (an uncounted "who had a 30 point game" keeps its game list).
_WHO_HAD = re.compile(
    r"^(?:who|which\s+players?)\s+(?:(?P<scored>(?:has|have)\s+scored|scored)"
    r"|(?:has|have)\s+had|had|has|have|recorded|posted|put\s+up)\b"
)
# "who scored 30 in at least 3 games": after "scored" a bare number is points.
_SCORED_BARE_NUMBER = re.compile(r"^(\d{1,3}\+?(?:\s+or\s+more)?)(?![\d+]|\s*-?\s*[a-z])")
_SCORED_NUMBER_IN = re.compile(r"^(\d{1,3}\+?(?:\s+or\s+more)?)(?=\s+(?:in|at|\d)\b)")

# A minimum number of qualifying games, before the condition ("players with
# at least 3 30 point games", "3 or more", "3+") or after it ("... in 3 or
# more games", "at least 3 times", "3 times or more"). The board keeps every
# player with that many, instead of a top 10 that cut the rest off or a
# refusal.
#
# "exactly 3" keeps only players with that many. A bare count ("players with
# 3 30 point games", "which player had 30 points 3 times") reads as at least
# that many; the answer says so and shows each player's count. A bare "in 3
# games" after the condition is left alone ("in 3 games" can be a window).
# A count of games is 1 or more: "0 times" / "0 30 point games" asks for
# players with none, which the board (players with at least one) cannot list.
_N = r"[1-9]\d{0,2}"
_COUNT_FLOOR = (
    rf"(?:at\s+least\s+({_N})|({_N})\s+or\s+more|({_N})\s*\+"
    rf"|exactly\s+(?P<exact>{_N}))"
)
_MIN_COUNT_BEFORE = re.compile(rf"(?:{_COUNT_FLOOR}|(?P<bare>{_N}))\s+(?=\S)")
_MIN_COUNT_AFTER = (
    rf"(?:in\s+)?{_COUNT_FLOOR}\s+(?:different\s+|separate\s+)?(?:games|times)"
    rf"|(?:in\s+)?({_N})\s+(?:different\s+|separate\s+)?(?:games|times)\s+or\s+more"
    rf"|(?P<bare_times>{_N})\s+times"
)


# The whole question must read as game conditions plus filters the
# occurrence board applies; anything else ("per game", "in 5 games", "three
# 30 point games", "two seasons ago", "in the finals") keeps its old route.
_GAME_STAT = (
    r"(?:points?|pts|rebounds?|rebs?|boards|assists?|asts?|steals?|stls?|blocks?|blks?"
    r"|threes?|three[\s-]pointers?|3[\s-]pointers?|3s|turnovers?|tov)"
)
_GAME_ATOM = (
    rf"(?:(?:\d{{1,3}}\+?(?:\s+or\s+more)?|no|zero)[\s-]+{_GAME_STAT}"
    r"|(?:triple|double)[\s-]doubles?)"
)
_GAME_CONDITIONS = re.compile(
    rf"(?:an?\s+)?{_GAME_ATOM}(?:\s*(?:,|and|&)?\s*{_GAME_ATOM})*"
    r"(?:\s+games?)?(?:\s+in\s+(?:a|one|a\s+single)\s+game)?"
)
_YEAR = r"(?:19|20)\d{2}(?:-\d{2})?"
_MONTH = (
    r"(?:january|february|march|april|may|june|july|august|september|october|november"
    r"|december)"
)
# One filter clause of each kind, at most.
_GAME_LIST_FILTERS = {
    "span": (
        rf"(?:this|last)\s+season|since\s+{_YEAR}"
        rf"|(?:from|between)\s+{_YEAR}\s+(?:to|and|through)\s+{_YEAR}"
        # A bare span ("2024-25", "2023-24 to 2025-26"); the range is tried
        # first so its first year is not read alone.
        rf"|{_YEAR}\s+(?:to|through)\s+{_YEAR}"
        rf"|(?:(?:in|during)\s+(?:the\s+)?)?{_YEAR}(?:\s+season)?"
    ),
    "season_type": r"(?:in|during)\s+the\s+(?:playoffs|regular\s+season)",
    "location": r"at\s+home|on\s+the\s+road|away(?:\s+from\s+home)?",
    "outcome": r"in\s+(?:wins|losses|a\s+win|a\s+loss)|(?:and|in)\s+an?\s+(?:win|loss)",
    # A named team, conference, division or quality group; no free words.
    "opponent": r"(?:vs\.?|versus|against)\s+(?:the\s+)?(?:{teams}|"
    r"(?:east|west|eastern|western)(?:\s+conference)?(?:\s+teams)?|"
    r"(?:atlantic|central|southeast|northwest|pacific|southwest|midwest)(?:\s+division)?"
    r"(?:\s+teams)?|"
    r"(?:winning|losing|good|bad|playoff|non[\s-]playoff|above[\s-]\.500|below[\s-]\.500"
    r"|over[\s-]\.500|under[\s-]\.500|\.500)\s+teams)",
    "month": rf"in\s+{_MONTH}",
    "min_count": _MIN_COUNT_AFTER,
}
_SINGLE_GAME_CEILING = {"pts": 100, "reb": 55, "ast": 30, "stl": 11, "blk": 17, "fg3m": 14}
# A team's own single-game line ("teams with 120 point games") runs higher.
_TEAM_GAME_CEILING = {"pts": 200, "reb": 90, "ast": 60, "stl": 30, "blk": 30, "fg3m": 35}


def _game_list_filters() -> dict[str, str]:
    from nbatools.commands.entity_resolution import TEAM_ALIASES

    teams = "|".join(re.escape(alias) for alias in sorted(TEAM_ALIASES, key=len, reverse=True))
    return {kind: p.replace("{teams}", teams) for kind, p in _GAME_LIST_FILTERS.items()}


def _only_game_list_filters(rest: str) -> bool:
    filters = _game_list_filters()
    seen: set[str] = set()
    rest = rest.strip()
    while rest:
        for kind, pattern in filters.items():
            m = re.match(rf"(?:and\s+)?(?:{pattern})(?:\s+|$)", rest)
            if m:
                if kind in seen:
                    return False
                seen.add(kind)
                rest = rest[m.end() :].strip()
                break
        else:
            return False
    return True


_BARE_FOUR_DIGIT_YEAR = re.compile(
    r"(?<![\w-])(?<!\bin\s)(?<!\bduring\s)(?<!\bthe\s)(?<!\bsince\s)(?<!\bfrom\s)"
    r"(?<!\bbetween\s)(?<!\bto\s)(?<!\bthrough\s)(?<!\band\s)"
    r"(?:19|20)\d{2}(?![\w-])(?!\s+(?:to|through)\b)"
)


def _unread_bare_year(text: str, rest: str) -> bool:
    """A lone four-digit year with no "in" that the season reader does not
    take ("players with 30 point games 2099", or one mid-question) would be
    dropped; the list keeps out instead."""
    if not _BARE_FOUR_DIGIT_YEAR.search(rest):
        return False
    from nbatools.commands._parse_helpers import extract_bare_year_season

    return extract_bare_year_season(text) is None


def _players_with_body(text: str) -> tuple[str, int | None] | None:
    """The words after "players with", less a leading count of games, and
    that count ("at least 3 30 point games" -> "30 point games", 3)."""
    prefix = _PLAYERS_WITH.search(text)
    counted_only = False
    if not prefix:
        prefix = _WHO_HAD.search(text)
        counted_only = True
    if not prefix:
        return None
    body = text[prefix.end() :].strip(" ?.!")
    if counted_only and prefix.group("scored"):
        bare = _SCORED_BARE_NUMBER.match(body) or _SCORED_NUMBER_IN.match(body)
        if bare:
            body = f"{bare.group(1)} points{body[bare.end() :]}"
        elif not re.match(r"\d{1,3}\+?(?:\s+or\s+more)?\s+(?:points?|pts)\b", body):
            return None
    count = _MIN_COUNT_BEFORE.match(body)
    if count:
        rest = body[count.end() :]
        conditions = _GAME_CONDITIONS.match(rest)
        # The count must count games: "at least 3 30 point games", "3 or more
        # triple doubles", not "at least 30 points" or "30 or more points".
        if conditions and re.search(
            r"\bgames?$|\b(?:triple|double)[\s-]doubles?$", conditions.group(0)
        ):
            return rest, _stated_count(count)
    if counted_only and not re.search(rf"(?:^|\s)(?:{_MIN_COUNT_AFTER})(?=\s|$)", body):
        return None
    return body, None


def _with_list_subject(text: str) -> str | None:
    """ "players" or "teams": whom a "<subject> with ..." list names."""
    prefix = _PLAYERS_WITH.search(text)
    if prefix:
        return prefix.group("subject")
    return "players" if _WHO_HAD.search(text) else None


def _stated_count(m: re.Match) -> tuple[int, bool]:
    """The count a count match states, and whether it is exact."""
    if m.groupdict().get("exact"):
        return int(m.group("exact")), True
    return int(next(g for g in m.groups() if g)), False


def _players_with_count(text: str) -> tuple[int, bool] | None:
    if not (wants_players_with_list(text) or wants_teams_with_list(text)):
        return None
    body, count = _players_with_body(text)
    if count is not None:
        return count
    m = re.search(rf"(?:^|\s)(?:{_MIN_COUNT_AFTER})(?=\s|$)", body)
    if not m:
        return None
    return _stated_count(m)


def players_with_min_count(text: str) -> int | None:
    """Qualifying games each listed player (or team) needs, when the list
    states one."""
    count = _players_with_count(text)
    return count[0] if count else None


def players_with_max_count(text: str) -> int | None:
    """ "exactly 3 30 point games": the most qualifying games a listed player
    (or team) may have."""
    count = _players_with_count(text)
    return count[0] if count and count[1] else None


def wants_players_with_list(text: str) -> bool:
    """ "players with 25 points and 10 rebounds": every player with such a game."""
    return _with_list_subject(text) == "players" and _wants_with_list(text, _SINGLE_GAME_CEILING)


def wants_teams_with_list(text: str) -> bool:
    """ "teams with 120 point games": every team with such a game."""
    return _with_list_subject(text) == "teams" and _wants_with_list(text, _TEAM_GAME_CEILING)


def _wants_with_list(text: str, ceilings: dict[str, int]) -> bool:
    split = _players_with_body(text)
    if split is None:
        return False
    body, count = split
    m = _GAME_CONDITIONS.match(body)
    if not m:
        return False
    filters = _game_list_filters()
    if count is not None and re.search(f"(?:^|\\s)(?:{filters['min_count']})", body[m.end() :]):
        return False  # two counts of games
    if not _only_game_list_filters(body[m.end() :]):
        return False
    if _unread_bare_year(text, body[m.end() :]):
        return False
    conditions = extract_compound_occurrence_event(text) or [extract_occurrence_event(text) or {}]
    for cond in conditions:
        value = cond.get("min_value")
        if value is not None and value > ceilings.get(cond.get("stat"), 100):
            return False
    return True


def players_with_counted_event(text: str) -> dict | None:
    """ "players with 30 points 3 or more times": a bare stat bound is a
    single-game condition once games are counted ("players with 30 points"
    alone may be a season total and stays out)."""
    if extract_occurrence_event(text) or extract_compound_occurrence_event(text):
        return None
    if players_with_min_count(text) is None:
        return None
    body, _ = _players_with_body(text)
    return _parse_single_threshold(body)


def wants_occurrence_leaderboard(text: str) -> bool:
    """Detect if the query is asking for an occurrence leaderboard.

    Triggers on patterns like:
    - "most 40 point games since 2015"
    - "leaders in triple doubles since 2020"
    - "who has the most 5+ three games"
    """
    event = (
        extract_occurrence_event(text)
        or extract_compound_occurrence_event(text)
        or players_with_counted_event(text)
    )
    if event is None:
        return False
    if wants_players_with_list(text) or wants_teams_with_list(text):
        return True

    return bool(
        re.search(
            # "at most 1 turnover" is a bound, not a ranking; "vs top teams"
            # is an opponent filter ("lebron vs top teams 25 points and 8
            # rebounds" answered a league board without LeBron).
            r"\b((?<!\bat )(?<!\bno )most|leaders?"
            r"|top(?!(?:\s+\d+)?\s+(?:teams?|opponents?|defen[cs]es?|seeds?|competition|contenders?"
            r"|clubs?|squads?)\b)(?:\s+\d+)?|rank|ranked|ranking"
            r"|who\s+(?:leads?|led)|(?:largest|highest|most)\s+counts?)\b",
            text,
        )
    )


def _team_ranked_games(team: str | None, q: str) -> bool:
    """ "Lakers top 5 games with 120 points (and 30 assists)": the team's own
    games, ranked, not a board of teams or players."""
    return bool(team) and bool(re.search(r"\b(?:top|best|greatest)\s+\d{1,2}\s+games\s+with\b", q))


# ---------------------------------------------------------------------------
# Route helpers — called from _finalize_route() in natural_query.py
# ---------------------------------------------------------------------------


def _player_board_limit(q: str, top_n: int | None) -> int | None:
    """ "players with ...": every player who did it, unless a top N is asked."""
    if top_n:
        return top_n
    return None if wants_players_with_list(q) else 10


def _team_board_limit(q: str, top_n: int | None) -> int:
    """ "teams with ...": every team that did it (former franchises included
    over a span), unless a top N is asked."""
    if top_n:
        return top_n
    return 100 if wants_teams_with_list(q) else 10


def try_compound_occurrence_route(parsed: dict) -> tuple[str, dict] | None:
    """Try to resolve a compound-occurrence or occurrence-leaderboard route.

    Covers:
    - Compound occurrence routing (multiple AND thresholds)
    - Single occurrence leaderboard routing (player/team)

    Returns ``(route, route_kwargs)`` or ``None`` if no occurrence route matches.
    """
    q = parsed["normalized_query"]
    if parsed.get("count_intent") and re.search(r"\bplayer\s+games?\b", q):
        return None  # Explicit appearance grain belongs to the existing finder.
    compound_occurrence_conditions = parsed.get("compound_occurrence_conditions")
    occurrence_event = parsed.get("occurrence_event")
    occurrence_leaderboard_intent = parsed.get("occurrence_leaderboard_intent", False)
    count_intent = parsed.get("count_intent", False)
    team_leaderboard_intent = parsed.get("team_leaderboard_intent", False)
    stat = parsed.get("stat")
    min_value = parsed.get("min_value")
    max_value = parsed.get("max_value")
    season = parsed["season"]
    start_season = parsed["start_season"]
    end_season = parsed["end_season"]
    season_type = parsed["season_type"]
    opponent = parsed["opponent"]
    home_only = parsed["home_only"]
    away_only = parsed["away_only"]
    wins_only = parsed["wins_only"]
    losses_only = parsed["losses_only"]
    start_date = parsed.get("start_date")
    end_date = parsed.get("end_date")
    top_n = parsed.get("top_n")
    player = parsed["player"]
    player_a = parsed["player_a"]
    player_b = parsed["player_b"]
    team = parsed["team"]
    team_a = parsed["team_a"]
    team_b = parsed["team_b"]

    from nbatools.commands._leaderboard_utils import detect_player_leaderboard_stat

    team_how_often_threshold = bool(
        re.search(r"\bhow\s+often\b", q)
        and re.search(r"\bteams?\b", q)
        and not re.search(r"\bplayers?\b", q)
    )

    if (
        (count_intent or team_how_often_threshold)
        and not occurrence_event
        and stat
        and min_value is not None
        and max_value is None
        and not player
        and not player_a
        and not player_b
        and re.search(r"\bteams?\b", q)
    ):
        occ_season = season
        occ_start = start_season
        occ_end = end_season
        if not occ_season and not occ_start and not occ_end:
            occ_season = default_end_season(season_type)

        return "team_occurrence_leaders", {
            "stat": stat,
            "min_value": min_value,
            "season": occ_season,
            "start_season": occ_start,
            "end_season": occ_end,
            "season_type": season_type,
            "opponent": opponent,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "start_date": start_date,
            "end_date": end_date,
            "limit": top_n or 10,
        }

    if count_intent and player and not compound_occurrence_conditions:
        points_rebounds_match = re.search(
            r"\b30\+?\s*(?:points?|pts)?\s+10\+?\s*(?:rebounds?|reb)?\b",
            q,
        )
        if points_rebounds_match:
            compound_occurrence_conditions = [
                {"stat": "pts", "min_value": 30.0},
                {"stat": "reb", "min_value": 10.0},
            ]

    # -----------------------------------------------------------------------
    # Compound occurrence routing
    # -----------------------------------------------------------------------
    if (
        compound_occurrence_conditions
        and len(compound_occurrence_conditions) >= 2
        and not re.search(r"\b(last|past|recent)\s+\d+\s+games?\b", q)
        and (occurrence_leaderboard_intent or count_intent or team_leaderboard_intent)
        and not (not count_intent and _team_ranked_games(team, q))
        # One named player with only "top teams" behind the team-board flag:
        # an opponent filter on his games, not a league board ("lebron vs
        # top teams 25 points and 8 rebounds" dropped LeBron).
        and not (
            player
            and not player_a
            and not player_b
            and not count_intent
            and not occurrence_leaderboard_intent
        )
    ):
        occ_season = season
        occ_start = start_season
        occ_end = end_season
        if not occ_season and not occ_start and not occ_end:
            occ_season = default_end_season(season_type)

        is_team_occurrence = (
            bool(
                re.search(r"\bteam\b|\bteams?\b", q)
                and not re.search(r"\bplayer\b|\bplayers?\b", q)
            )
            or team_leaderboard_intent
            or (team and not player)
        ) and not wants_players_with_list(q)

        # Single player compound occurrence count
        if player and not player_a and not player_b and count_intent:
            return "player_occurrence_leaders", {
                "conditions": compound_occurrence_conditions,
                "season": occ_season,
                "start_season": occ_start,
                "end_season": occ_end,
                "season_type": season_type,
                "opponent": opponent,
                "home_only": home_only,
                "away_only": away_only,
                "wins_only": wins_only,
                "losses_only": losses_only,
                "start_date": start_date,
                "end_date": end_date,
                "limit": 500,  # Large limit to ensure player is included
                "player": player,  # Filter to this player
            }
        # Single team compound occurrence count
        if team and not team_a and not team_b and (count_intent or is_team_occurrence):
            return "team_occurrence_leaders", {
                "conditions": compound_occurrence_conditions,
                "season": occ_season,
                "start_season": occ_start,
                "end_season": occ_end,
                "season_type": season_type,
                "opponent": opponent,
                "home_only": home_only,
                "away_only": away_only,
                "wins_only": wins_only,
                "losses_only": losses_only,
                "start_date": start_date,
                "end_date": end_date,
                "limit": 500 if count_intent else (top_n or 10),
                "team": team,  # Filter to this team
            }
        # Team compound occurrence leaderboard (no specific team)
        if is_team_occurrence and not player and not player_a and not player_b:
            return "team_occurrence_leaders", {
                "conditions": compound_occurrence_conditions,
                "season": occ_season,
                "start_season": occ_start,
                "end_season": occ_end,
                "season_type": season_type,
                "opponent": opponent,
                "home_only": home_only,
                "away_only": away_only,
                "wins_only": wins_only,
                "losses_only": losses_only,
                "start_date": start_date,
                "end_date": end_date,
                "limit": _team_board_limit(q, top_n),
                "min_occurrences": players_with_min_count(q),
                "max_occurrences": players_with_max_count(q),
            }
        # A league-wide count ("how often has a player had ...") counts games,
        # not one row of a top-10 board; the league game finder answers it.
        if count_intent and not occurrence_leaderboard_intent and not player:
            return None
        # Player compound occurrence leaderboard (no specific player)
        return "player_occurrence_leaders", {
            "conditions": compound_occurrence_conditions,
            "season": occ_season,
            "start_season": occ_start,
            "end_season": occ_end,
            "season_type": season_type,
            "opponent": opponent,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "start_date": start_date,
            "end_date": end_date,
            "limit": _player_board_limit(q, top_n),
            "min_occurrences": players_with_min_count(q),
            "max_occurrences": players_with_max_count(q),
        }

    # -----------------------------------------------------------------------
    # Single occurrence leaderboard routing
    # -----------------------------------------------------------------------
    if (
        occurrence_leaderboard_intent
        and occurrence_event
        and not player
        and not player_a
        and not player_b
        and not _team_ranked_games(team, q)
        and (
            # "most 30 point games" ranks on the season board; "players with
            # 30 point games" lists every player who had one.
            wants_players_with_list(q)
            or wants_teams_with_list(q)
            or not re.match(r"games_\d", detect_player_leaderboard_stat(q) or "")
        )
    ):
        occ_season = season
        occ_start = start_season
        occ_end = end_season
        if not occ_season and not occ_start and not occ_end:
            occ_season = default_end_season(season_type)

        is_team_occurrence = (
            bool(
                re.search(r"\bteam\b|\bteams?\b", q)
                and not re.search(r"\bplayer\b|\bplayers?\b", q)
            )
            or team_leaderboard_intent
        ) and not wants_players_with_list(q)

        if is_team_occurrence:
            occ_stat = occurrence_event.get("stat", "pts")
            occ_min = occurrence_event.get("min_value", 100)
            return "team_occurrence_leaders", {
                "stat": occ_stat,
                "min_value": occ_min,
                "max_value": occurrence_event.get("max_value"),
                "season": occ_season,
                "start_season": occ_start,
                "end_season": occ_end,
                "season_type": season_type,
                "opponent": opponent,
                "home_only": home_only,
                "away_only": away_only,
                "wins_only": wins_only,
                "losses_only": losses_only,
                "start_date": start_date,
                "end_date": end_date,
                "limit": _team_board_limit(q, top_n),
                "min_occurrences": players_with_min_count(q),
                "max_occurrences": players_with_max_count(q),
            }
        # A named own team restricts the board to its players; it is never
        # dropped ("most double doubles 2026-27 Mavericks").
        if "special_event" in occurrence_event:
            return "player_occurrence_leaders", {
                "special_event": occurrence_event["special_event"],
                "team": team,
                "season": occ_season,
                "start_season": occ_start,
                "end_season": occ_end,
                "season_type": season_type,
                "opponent": opponent,
                "home_only": home_only,
                "away_only": away_only,
                "wins_only": wins_only,
                "losses_only": losses_only,
                "start_date": start_date,
                "end_date": end_date,
                "limit": _player_board_limit(q, top_n),
                "min_occurrences": players_with_min_count(q),
                "max_occurrences": players_with_max_count(q),
            }
        return "player_occurrence_leaders", {
            "stat": occurrence_event.get("stat"),
            "min_value": occurrence_event.get("min_value"),
            "max_value": occurrence_event.get("max_value"),
            "team": team,
            "season": occ_season,
            "start_season": occ_start,
            "end_season": occ_end,
            "season_type": season_type,
            "opponent": opponent,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "start_date": start_date,
            "end_date": end_date,
            "limit": _player_board_limit(q, top_n),
            "min_occurrences": players_with_min_count(q),
            "max_occurrences": players_with_max_count(q),
        }

    return None


def try_occurrence_count_route(parsed: dict) -> tuple[str, dict] | None:
    """Defer single-player special-event counts to ``player_game_finder``.

    Count phrasing like ``count Jokic triple doubles since 2021`` should stay
    on the player finder/count contract instead of broadening into occurrence
    leaderboard rows.
    """
    return None


# A league-wide list of matching player games: "games with 10+ assists and 0
# turnovers", "show me 30 point 10 rebound games this season", "who had a
# triple double last night". The question names game conditions and asks to
# see the games, with no player or team as the subject.
_GAME_LIST_WORDING = re.compile(
    r"^(?:(?:show|list|find|give)\s+(?:me\s+)?(?:all\s+|every\s+)?)?(?:the\s+|any\s+)?"
    r"(?:player\s+)?games?\s+(?:with|where|in\s+which|that)\b"
    r"|\b(?:who|which\s+players?|what\s+players?|any\s+players?|anyone)\s+(?:had|has|have|got|posted|recorded)\b"
    r"|\b(?:show|list|find|give)\s+(?:me\s+)?(?:all\s+|every\s+)?(?:the\s+)?[\w\s+/-]*\bgames?\b"
)


# Wording a league game list or count is allowed to contain besides its
# conditions and the scope the parser resolved.
_GAME_LIST_GRAMMAR = (
    r"\bexactly\s+(?=(?:zero|0)\b)",
    r"\b\d+(?:\.\d+)?\+?",
    rf"\b(?:{_COMPOUND_STAT_WORDS})\b",
    r"\b(?:zero|no|under|over|above|exceed(?:s|ed)?|at\s+least|or\s+more|more\s+than|fewer\s+than|less\s+than)\b",
    r"\btriple[- ]?doubles?\b|\bdouble[- ]?doubles?\b",
    r"\b(?:games?|performances?|nights?|outings?|times?|stat\s*lines?|occasions?)\b",
    r"\b(?:how\s+many|how\s+often|count|number\s+of|total)\b",
    r"\b(?:show|list|find|give|me|all|every|there|been|anyone|any|player)\b",
    r"\b(?:with|where|which|that|had|has|have|got|posted|recorded|put\s+up|did)\b",
    r"\b(?:this|current|so\s+far|seasons?|years?)\b",
)


def _unaccounted_words(q: str, parsed: dict) -> list[str]:
    from nbatools.commands._leaderboard_eligibility import _claimed_ranges, _residual_tokens
    from nbatools.commands._parse_helpers import extract_threshold_conditions

    ranges = _claimed_ranges(q, parsed, None)
    # Claim only complete predicates read by the shared threshold reader. An
    # isolated operator or an unread subject/unit still remains residual.
    ranges.extend((c["start"], c["end"]) for c in extract_threshold_conditions(q))
    for pattern in _GAME_LIST_GRAMMAR:
        ranges.extend(m.span() for m in re.finditer(pattern, q))
    return _residual_tokens(q, ranges)


def try_league_game_finder_route(parsed: dict) -> tuple[str, dict] | None:
    """Route a subjectless list of player games that meet game conditions."""
    q = parsed["normalized_query"]
    from nbatools.commands.query_boolean_parser import has_owned_conjunction

    explicit_player_games = bool(re.search(r"\bplayer\s+games?\b", q))
    if any(parsed.get(key) for key in ("player", "player_a", "player_b", "team_a", "team_b")) or (
        parsed.get("team") and not explicit_player_games
    ):
        return None
    if parsed.get("occurrence_leaderboard_intent"):
        return None
    count_intent = bool(parsed.get("count_intent"))
    if (
        (count_intent or _GAME_LIST_WORDING.search(q))
        and not parsed.get("distinct_player_count")
        and ("(" in q or ")" in q or contains_boolean_or(q) or has_owned_conjunction(q))
    ):
        from nbatools.commands._natural_query_execution import _distinct_player_boolean_text

        scope = {
            key: parsed.get(key)
            for key in (
                "season",
                "start_season",
                "end_season",
                "season_type",
                "start_date",
                "end_date",
                "team",
                "opponent",
                "home_only",
                "away_only",
                "wins_only",
                "losses_only",
            )
        }
        try:
            expression = _distinct_player_boolean_text(q, {**parsed, "route_kwargs": scope})
        except ValueError:
            return None
        if not scope["season"] and not scope["start_season"] and not scope["end_season"]:
            scope["season"] = default_end_season(parsed["season_type"])
        return "player_game_finder", dict(
            scope,
            condition_expression=expression,
            limit=None if count_intent else 25,
            sort_by="game_date",
            ascending=False,
        )
    if re.search(r"\bteams?\b", q) or not (count_intent or _GAME_LIST_WORDING.search(q)):
        return None

    if _unaccounted_words(q, parsed):
        # An unread word may be a misspelled player or team; a league-wide
        # answer would silently drop that subject.
        return None

    compound = parsed.get("compound_occurrence_conditions") or []
    event = parsed.get("occurrence_event") or {}
    kwargs: dict = {}
    if len(compound) >= 2:
        kwargs["conditions"] = [dict(c) for c in compound]
    elif event.get("special_event"):
        kwargs["special_event"] = event["special_event"]
    elif event.get("stat"):
        kwargs.update(
            stat=event["stat"],
            min_value=event.get("min_value"),
            max_value=event.get("max_value"),
        )
    elif count_intent and parsed.get("threshold_conditions"):
        kwargs["conditions"] = [dict(c) for c in parsed["threshold_conditions"]]
    else:
        return None

    season = parsed["season"]
    if not season and not parsed["start_season"] and not parsed["end_season"]:
        season = default_end_season(parsed["season_type"])
    return "player_game_finder", {
        "season": season,
        "start_season": parsed["start_season"],
        "end_season": parsed["end_season"],
        "start_date": parsed.get("start_date"),
        "end_date": parsed.get("end_date"),
        "season_type": parsed["season_type"],
        "opponent": parsed["opponent"],
        "home_only": parsed["home_only"],
        "away_only": parsed["away_only"],
        "wins_only": parsed["wins_only"],
        "losses_only": parsed["losses_only"],
        "limit": None if count_intent else 25,
        "sort_by": "game_date",
        "ascending": False,
        **kwargs,
    }


# Wording a league streak ranking may contain besides its condition and scope:
# "who has the longest 30 point streak this season", "longest winning streak".
_STREAK_GRAMMAR = (
    r"\b(?:streaks?|straight|consecutive|longest|most|current|active|ongoing|running)\b",
    r"\bgames?\s+in\s+a\s+row\b|\bin\s+a\s+row\b",
    r"\b(?:win(?:ning|s)?|won|los(?:ing|s|e|t))\b",
    r"\b(?:who|which|what|players?|teams?|of|the|a|an|in|is|are|league|nba)\b",
)


def _opponent_group_span(q: str, parsed: dict) -> tuple[int, int] | None:
    """Where "vs the West" / "against Pacific teams" names the resolved group."""
    conference, division = parsed.get("opponent_conference"), parsed.get("opponent_division")
    if conference:
        word = r"(?:the\s+)?" + str(conference).lower() + r"(?:ern)?(?:\s+conference)?"
    elif division:
        word = r"(?:the\s+)?" + re.escape(str(division).lower()) + r"(?:\s+division)?"
    else:
        return None
    match = re.search(rf"\b(?:against|vs\.?|versus)\s+{word}\b", q)
    return match.span() if match else None


def try_league_streak_route(parsed: dict) -> tuple[str, dict] | None:
    """Rank every player (or team) by their longest or current streak."""
    q = parsed["normalized_query"]
    if any(
        parsed.get(key) for key in ("player", "player_a", "player_b", "team", "team_a", "team_b")
    ):
        return None
    player_request = parsed.get("streak_request")
    team_request = parsed.get("team_streak_request")
    if team_request and (
        team_request.get("special_condition") in ("wins", "losses") or re.search(r"\bteams?\b", q)
    ):
        route, request, subject_key = "team_streak_finder", team_request, "team"
    elif player_request:
        route, request, subject_key = "player_streak_finder", player_request, "player"
    else:
        return None

    from nbatools.commands._leaderboard_eligibility import _claimed_ranges, _residual_tokens

    ranges = _claimed_ranges(q, parsed, None)
    for pattern in (*_GAME_LIST_GRAMMAR, *_STREAK_GRAMMAR):
        ranges.extend(m.span() for m in re.finditer(pattern, q))
    if group_span := _opponent_group_span(q, parsed):
        # "longest winning streak vs the East": the group is read upstream and
        # applied season by season on the streak finders. Only that one
        # phrase is accounted for; a second group word stays unread.
        ranges.append(group_span)
    if _residual_tokens(q, ranges):
        # An unread word may be a misspelled player or team; a league-wide
        # ranking would silently drop that subject.
        return None

    season = parsed["season"]
    if not season and not parsed["start_season"] and not parsed["end_season"]:
        # "this season" carries no explicit season of its own.
        season = default_end_season(parsed["season_type"])
    kwargs = {
        "season": season,
        "start_season": parsed["start_season"],
        "end_season": parsed["end_season"],
        "season_type": parsed["season_type"],
        subject_key: None,
        "opponent": parsed["opponent"],
        "home_only": parsed["home_only"],
        "away_only": parsed["away_only"],
        "start_date": parsed.get("start_date"),
        "end_date": parsed.get("end_date"),
        "last_n": parsed.get("last_n"),
        "stat": request.get("stat"),
        "min_value": request.get("min_value"),
        "max_value": request.get("max_value"),
        "special_condition": request.get("special_condition"),
        "min_streak_length": request.get("min_streak_length"),
        "longest": True,
        "current": bool(request.get("current")),
        "limit": 10,
    }
    if request.get("conditions"):
        kwargs["conditions"] = request["conditions"]
    return route, kwargs
