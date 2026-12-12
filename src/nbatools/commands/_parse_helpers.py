import re
from contextvars import ContextVar

from nbatools.commands._constants import (
    STAT_ALIASES,
    STAT_EQUALITY_OPERATOR,
    STAT_PATTERN,
    canonicalize_500_team_bars,
    canonicalize_trailing_ceilings,
)
from nbatools.commands._glossary import FUZZY_LAST_N_TERMS, OPPONENT_QUALITY_TERMS
from nbatools.commands._leaderboard_utils import (
    MIN_GAMES_PATTERNS,
    detect_player_leaderboard_stat,
    detect_team_leaderboard_stat,
)
from nbatools.commands._matchup_utils import detect_player
from nbatools.commands.entity_resolution import (
    _normalize_for_matching,
    player_last_name_candidates,
    resolve_player,
    resolve_players_in_query,
)

# "best 3 point percentage" names the three-point stat, not a top-3 list.
_NOT_A_COUNT = r"(?!\s*-?\s*(?:point|pt|pointers?|ptrs?|p%|pa|pm|fg)\b)"


def extract_top_n(text: str) -> int | None:
    # "top N" pattern
    m = re.search(rf"\btop\s+(\d+)\b{_NOT_A_COUNT}", text)
    if m:
        value = int(m.group(1))
        return value if value > 0 else None
    # Explicit population count: "which 5 players ...".
    m = re.search(r"\b(?:show(?:\s+the)?|list(?:\s+the)?)\s+(\d+)\s+players?\b", text)
    if m:
        value = int(m.group(1))
        return value if value > 0 else None
    m = re.search(rf"\bwhich\s+(\d+)\b{_NOT_A_COUNT}", text)
    if m:
        value = int(m.group(1))
        return value if value > 0 else None
    # "bottom N" pattern
    m = re.search(rf"\bbottom\s+(\d+)\b{_NOT_A_COUNT}", text)
    if m:
        value = int(m.group(1))
        return value if value > 0 else None
    # "rank N" / "best N" / "worst N" pattern (e.g. "best 10 scorers")
    m = re.search(
        rf"\b(?:best|worst|highest|lowest|leading|first|rank)\s+(\d{{1,3}})\b{_NOT_A_COUNT}", text
    )
    if m:
        value = int(m.group(1))
        return value if value > 0 else None
    # "5 highest scoring games", "3 best games": the count comes first.
    m = re.search(
        r"(?<![\d.+-])\b(\d{1,2})\s+(?:highest|best|biggest|greatest|largest|lowest|worst)\b", text
    )
    if m:
        value = int(m.group(1))
        return value if value > 0 else None
    return None


# "vs top 10 defenses" ranks the opponents, not the games to list.
_OPPONENT_RANK = re.compile(
    r"\b(?:top|bottom|best|worst)[- ]\d+\s+(?:[a-z]+\s+)?"
    r"(?:teams?|defen[cs]es?|offen[cs]es?|opponents?|seeds?|units?)\b"
    # "top 3 team scoring games" counts games.
    r"(?!\s+(?:[a-z]+\s+)?games?\b)"
)


# "show 10 LeBron games with 20 points": the number of games to list. Not a
# bar ("show 30 point games") and not a window ("show the last 10 games").
_SHOW_N_GAMES = re.compile(
    r"\b(?:show|list|give)(?:\s+me)?(?:\s+(?:the|his|her|their))?\s+(\d{1,3})"
    r"(?![\d.%+-])\s+(?!(?:" + STAT_PATTERN + r"|pts?|pt|point|pointers?|ptrs?|\d+|"
    r"threes?|3s|triples?|treys?)\b)"
    r"(?:[a-z'.]+\s+){0,4}?(?:games?|wins|losses|(?:triple|double)[- ]doubles)\b"
)
# Streak lengths and board sizes are not a number of games to list.
_NOT_SHOW_N_GAMES = re.compile(
    r"\bstreaks?\b|\bin\s+a\s+row\b|\b(?:consecutive|straight)\b|\bor\s+more\b"
    r"|\b(?:players|teams|leaders)\b"
    # Aggregates: "show 10 LeBron games totals / stats / splits".
    r"|\b(?:stats|statistics|totals?|splits?|percentages?|averages?)\b"
)
# "show 5 best LeBron games" ranks; the best/worst path takes it.
_RANKED_SHOW = re.compile(
    r"\b(?:best|worst|top|biggest|highest|lowest|most|fewest|greatest|largest|smallest)\b"
)


def show_n_games(text: str) -> int | None:
    """N in "show 10 LeBron games with 20 points"; None for a summary ask."""
    if _NOT_SHOW_N_GAMES.search(text) or wants_summary(text):
        return None
    shown = _SHOW_N_GAMES.search(text)
    if not shown or _RANKED_SHOW.search(shown.group(0)):
        return None
    return int(shown.group(1)) or None


def extract_top_n_games(text: str) -> int | None:
    """How many games a "top 5 scoring games" list asks for."""
    cleaned = _OPPONENT_RANK.sub(" ", text)
    top_n = extract_top_n(cleaned)
    return top_n if top_n is not None else show_n_games(cleaned)


def wants_leaderboard(text: str) -> bool:
    if re.search(
        r"\bseason leaders?\b|\bled the league\b|\bleaders?\s+in\b"
        r"|\bleads?\s+(?:the\s+)?(?:nba|league)\s+in\b"
        r"|\b(?:career|playoff|all[- ]?time)\s+(?:\w+\s+)*leaders?\b"
        r"|\bleaders?\s+(?:since|last|past|this|over)\b"
        r"|\brank\b|\branked\b|\branking\b|\bwho\s+(?:has|had|leads?|led)\s+the\s+most\b"
        r"|\brank\s+(?:players?|teams?)\s+by\b",
        text,
    ):
        return True

    if re.search(
        r"\bin a game\b|\bsingle game\b|\bgame high\b|\bgame-high\b|\bseason[- ]?high\b", text
    ):
        return False

    # "top/highest/best scoring games" -> single-game-best, not a season leaderboard.
    if re.search(
        rf"\b(?:top|highest|best)\s+(?:single[- ]?)?(?:(?:team|player)\s+)?"
        rf"{STAT_PATTERN}\s+(?:(?:team|player)\s+)?games?\b",
        text,
    ):
        return False

    if detect_player_leaderboard_stat(text) is None:
        return False

    # Stat-alias + the noun "leaders" anywhere is a strong leaderboard signal.
    # Covers `scoring leaders`, `points leaders`, `last 10 scoring leaders`,
    # etc., where no operator word like `most`/`best` is present.
    if re.search(r"\bleaders?\b", text):
        return True

    # "who led/leads ... in <stat>" is leaderboard intent even without an
    # explicit "the most" ("who led the playoffs in scoring").
    if re.search(r"\bwho\s+(?:leads?|led)\b", text):
        return True

    return bool(
        re.search(
            r"\btop(?:\s+\d+)?\b|\bhighest\b|\bmost\b|\bbest\b|\bhottest\b|\blowest\b|\bfewest\b|\bleast\b|\bworst\b|\bbottom(?:\s+\d+)?\b",
            text,
        )
    )


# ---------------------------------------------------------------------------
# Position / subset filtering for leaderboard queries
# ---------------------------------------------------------------------------

_POSITION_GROUP_PATTERNS: dict[str, str] = {
    "guards": "guards",
    "guard": "guards",
    "point guards": "guards",
    "point guard": "guards",
    "shooting guards": "guards",
    "shooting guard": "guards",
    "forwards": "forwards",
    "forward": "forwards",
    "small forwards": "forwards",
    "small forward": "forwards",
    "power forwards": "forwards",
    "power forward": "forwards",
    "centers": "centers",
    "center": "centers",
    "bigs": "bigs",
    "big men": "bigs",
    "big man": "bigs",
    "wings": "wings",
    "wing": "wings",
}


def _position_term_pattern() -> str:
    terms = sorted(_POSITION_GROUP_PATTERNS, key=len, reverse=True)
    return "|".join(re.escape(term) for term in terms)


def extract_position_filter(text: str) -> str | None:
    """Extract a position-group filter from the query text.

    Returns the canonical position group name or None.
    """
    position_pattern = _position_term_pattern()

    # "among guards", "among centers", "among big men", etc.
    m = re.search(
        r"\bamong\s+([\w\s]+?)(?=\s+(?:since|this|last|over|in|from|during)\b|[^\w\s]|$)",
        text,
    )
    if m:
        candidate = m.group(1).strip()  # already lowercase from pipeline normalization
        if candidate in _POSITION_GROUP_PATTERNS:
            return _POSITION_GROUP_PATTERNS[candidate]

    # "by guards", "for centers", etc.
    m = re.search(rf"\b(?:by|for)\s+({position_pattern})\b", text)
    if m:
        candidate = m.group(1).strip()  # already lowercase from pipeline normalization
        if candidate in _POSITION_GROUP_PATTERNS:
            return _POSITION_GROUP_PATTERNS[candidate]

    # Noun-prefix leaderboard forms:
    # "centers rebound leaders", "guard scoring leaders",
    # "Which centers have the most rebounds".
    m = re.search(
        rf"^(?:which\s+|what\s+)?({position_pattern})\b"
        r"(?=\s+(?:"
        r"have|has|had|average|averages|averaged|lead|leads|led|leaders?|"
        r"scoring|score|scores|points?|pts|rebound(?:s|ing)?|reb|assists?|ast|"
        r"blocks?|blk|steals?|stl|turnovers?|tov|fg|field|effective|true|"
        r"three|3|ts|efg|ft|free"
        r")\b)",
        text,
    )
    if m:
        candidate = m.group(1).strip()
        if candidate in _POSITION_GROUP_PATTERNS:
            return _POSITION_GROUP_PATTERNS[candidate]

    return None


def detect_rookie_leaderboard_boundary(text: str) -> bool:
    """Detect rookie leaderboard requests ("rookie scoring leaders")."""
    if re.search(r"\b(?:top|best|leading)\s+rookies?\b", text):
        return True
    return bool(re.search(r"\brookies?\b", text) and wants_leaderboard(text))


def detect_sophomore_leaderboard_boundary(text: str) -> bool:
    """Detect sophomore (second-year) leaderboard requests."""
    if re.search(r"\b(?:top|best|leading)\s+sophomores?\b", text):
        return True
    has_sophomore = bool(re.search(r"\bsophomores?\b|\b(?:2nd|second)[\s-]year\b", text))
    return bool(has_sophomore and wants_leaderboard(text))


_TEAM_LEADER_STAT_NOUNS = {
    "scorer": "pts",
    "scorers": "pts",
    "scoring": "pts",
    "rebounder": "reb",
    "rebounders": "reb",
    "rebounding": "reb",
    "passer": "ast",
    "passers": "ast",
}


_TEAM_LEADER_RATES = frozenset({"fg_pct", "fg3_pct", "ft_pct", "ts_pct", "efg_pct"})


def detect_team_leader_stat(text: str) -> str | None:
    """Return the stat for a team-scoped player-leader ask, else None.

    Handles "Lakers leading scorer", "who scores the most for the Celtics",
    and "Lakers leader in assists". These are objective (per-game leader),
    distinct from the subjective "best player on the Lakers".
    """
    # Person-nouns only ("top scorer"), never "top scoring games" which is a
    # game-level query.
    m = re.search(
        r"\b(?:leading|top|best)\s+(scorer|scorers|rebounder|rebounders|passer|passers)\b",
        text,
    )
    if m:
        return _TEAM_LEADER_STAT_NOUNS.get(m.group(1))
    if re.search(r"\bwho\s+(?:scores?|score)\s+(?:the\s+)?most\b", text):
        return "pts"
    if re.search(r"\bleads?\s+(?:the\s+team\s+)?in\s+scoring\b", text):
        return "pts"
    m = re.search(r"\bleader\s+in\s+([a-z0-9 %]+)", text)
    if m:
        return detect_stat(m.group(1))
    if re.search(
        # "Lakers record with 60% true shooting" has no ranking word.
        r"\b(?:best|top|leading|highest|worst|lowest)\b.*?"
        r"(?:\b(?:shooters?|percentage|pct)\b|%)",
        text,
    ) and not re.search(
        # Game lists, team seasons ("Lakers best 3P% season") and player groups
        # the team board cannot apply ("bench", "starters", "rookies").
        r"\bgames?\b|\bnights?\b|\bstretch|(?:%|percentage|pct|shooting)\s+seasons?\b"
        r"|\b(?:in|for|of|during)\s+(?:a\s+|any\s+|one\s+)?(?:single\s+)?season\b|\bbench\b"
        r"|\bstart(?:ers?|ing)\b|\breserves?\b|\brookies?\b|\bsophomores?\b",
        text,
    ):
        # "Lakers best three point shooters", "Lakers best free throw
        # percentage": the team's players ranked by the shooting rate.
        from nbatools.commands._leaderboard_utils import detect_player_leaderboard_stat

        stat = detect_player_leaderboard_stat(text)
        if stat in _TEAM_LEADER_RATES:
            return stat
    return None


def detect_subjective_best_player(text: str) -> bool:
    """Detect subjective "best player" asks with no objective metric."""
    return bool(re.search(r"\bbest\s+player\b", text))


def detect_multi_player_aggregate(text: str) -> bool:
    """Detect unsupported two-player combined-total asks.

    "luka and kyrie combined points" silently dropping one player is a
    wrong answer; these must refuse.
    """
    if re.search(r"\b[a-z][a-z'.\-]+\s+and\s+[a-z][a-z'.\-]+\s+combined\b", text):
        return True
    return bool(
        re.search(r"\bcombined\s+(?:points?|stats?|scoring|numbers?)\b", text) and " and " in text
    )


def detect_role_leaderboard_boundary(text: str) -> bool:
    """Detect unsupported league-wide starter/bench leaderboard requests."""
    if not wants_leaderboard(text):
        return False
    return bool(
        re.search(
            r"\b(?:bench|off\s+the\s+bench|reserves?|starters?|starting)\b",
            text,
        )
    )


def detect_team_bench_scoring_boundary(text: str) -> bool:
    """Detect unsupported team bench scoring requests."""
    return bool(
        re.search(r"\b(?:bench|reserves?)\b", text)
        and re.search(r"\b(?:scoring|score|points?|pts)\b", text)
    )


_AWARD_TERMS_PATTERN = (
    r"(?:"
    r"\bmvp\b|"
    r"\bmost\s+valuable\s+player\b|"
    r"\brookie\s+of\s+the\s+year\b|"
    r"\bdefensive\s+player\s+of\s+the\s+year\b|"
    r"\bdpoy\b|"
    r"\bsixth\s+man(?:\s+of\s+the\s+year)?\b|"
    r"\bmost\s+improved(?:\s+player)?\b|"
    r"\bmip\b|"
    r"\bcoach\s+of\s+the\s+year\b|"
    r"\bclutch\s+player\s+of\s+the\s+year\b|"
    r"\bawards?\b"
    r")"
)


def detect_award_query_boundary(text: str) -> bool:
    """Detect unsupported awards-result requests without inferring from stats."""
    if not re.search(_AWARD_TERMS_PATTERN, text):
        return False

    return bool(
        re.search(r"\b(?:who|which|what)\s+(?:player\s+)?won\b", text)
        or re.search(r"\bwon\s+(?:the\s+)?", text)
        or re.search(r"\bwinners?\b", text)
    )


def detect_championship_count_boundary(text: str) -> bool:
    """Detect championship/ring/title questions the game-stats contract cannot answer.

    "how many rings does lebron have" must refuse honestly, never answer
    with a count of games.
    """
    return bool(re.search(r"\b(?:rings?|championships?|champions?|titles?)\b", text))


def detect_schedule_lookup_boundary(text: str) -> bool:
    """Detect future-schedule questions (next game, when do they play).

    The engine answers questions about played games only; schedule
    lookups must refuse honestly, never return past games.
    """
    return bool(
        re.search(
            r"\bplay(?:ing)?\s+next\b|\bnext\s+game\b|\bupcoming\s+games?\b"
            r"|\bwhen\s+(?:do|does|is|are)\b[\w\s'\-]*\bplay(?:ing)?\b"
            r"|\bwhat\s+time\b|\bschedule\b",
            text,
        )
    )


def detect_opponent_conference(text: str) -> str | None:
    """Extract a normalized opponent-conference filter from supported phrasing."""
    patterns = [
        r"\b(?:against|vs\.?|versus)\s+(?:the\s+)?"
        r"(?P<direction>eastern|western)\s+conference\s+(?:teams?|opponents?)\b",
        r"\b(?:against|vs\.?|versus)\s+(?:the\s+)?"
        r"(?P<direction>east|west)\s+(?:teams?|opponents?)\b",
        r"\b(?:against|vs\.?|versus)\s+(?:the\s+)?"
        r"(?P<direction>eastern|western)\s+conference\b(?!\s+finals?\b)",
        r"\b(?:against|vs\.?|versus)\s+(?:the\s+)?"
        r"(?P<direction>east|west)\b(?!\s+(?:coast|conference\s+finals?|finals?)\b)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        direction = match.group("direction")
        if direction in {"east", "eastern"}:
            return "East"
        if direction in {"west", "western"}:
            return "West"
    return None


def detect_opponent_conference_boundary(text: str) -> bool:
    """Detect supported opponent-conference filter phrasing."""
    return detect_opponent_conference(text) is not None


def detect_opponent_conference_geography_boundary(text: str) -> bool:
    """Detect unsupported geography wording that resembles a conference filter."""
    return bool(
        re.search(
            r"\b(?:against|vs\.?|versus)\s+(?:the\s+)?"
            r"(?:(?:east|west|atlantic|pacific)\s+coast|pacific\s+northwest)\b",
            text,
        )
    )


_DIVISION_NAMES_PATTERN = r"atlantic|central|southeast|northwest|pacific|southwest|midwest"
# "vs Pacific Division teams", "vs Pacific teams", "vs the Pacific" and a bare
# "vs Pacific" all name the division (no NBA team shares those names).
_OPPONENT_DIVISION_PATTERN = re.compile(
    rf"\b(?:against|vs\.?|versus)\s+(?P<article>the\s+)?"
    rf"(?P<conference_prefix>(?:east|west|eastern|western)\s+(?:conference\s+)?)?"
    rf"(?P<division>{_DIVISION_NAMES_PATTERN})"
    rf"(?P<suffix>\s+division(?:\s+(?:teams?|opponents?))?|\s+(?:teams?|opponents?))?\b"
)


def _opponent_division_match(text: str):
    for match in _OPPONENT_DIVISION_PATTERN.finditer(text):
        # "vs the Pacific Northwest" / "vs the Atlantic coast" are geography.
        if not match.group("suffix") and re.match(
            r"\s+(?:northwest|coast|coastal|time)\b", text[match.end() :]
        ):
            continue
        return match
    return None


def _normalize_division_name(value: str) -> str:
    return {
        "atlantic": "Atlantic",
        "central": "Central",
        "southeast": "Southeast",
        "northwest": "Northwest",
        "pacific": "Pacific",
        "southwest": "Southwest",
        "midwest": "Midwest",
    }[value.strip().lower()]


def detect_opponent_division(text: str) -> str | None:
    """Extract a normalized opponent-division filter for accepted phrasing."""
    match = _opponent_division_match(text)
    if not match:
        return None
    if match.group("conference_prefix"):
        return None
    return _normalize_division_name(match.group("division"))


def detect_opponent_division_boundary(text: str) -> bool:
    """Detect explicit NBA opponent-division record filters."""
    return _opponent_division_match(text) is not None


def wants_team_leaderboard(text: str) -> bool:
    # A team-owned threshold is a predicate, not the requested population.
    from nbatools.commands._player_game_context import team_noun_stat_conditions

    for item in sorted(team_noun_stat_conditions(text), key=lambda c: c["start"], reverse=True):
        text = text[: item["start"]] + " " * (item["end"] - item["start"]) + text[item["end"] :]
    # Explicit player population outranks a generic team-flavored metric alias.
    if re.search(r"\bplayers?\b", text) and not re.search(r"\bteams?\b", text):
        return False
    if detect_team_leaderboard_stat(text) is not None:
        return True

    if re.search(r"\bteam\s+records?\b", text):
        return True

    if re.search(r"\bteams?\b", text):
        if re.search(
            r"\b(best|highest|most|top(?:\s+\d+)?|rank|ranked|ranking|lowest|fewest|least|worst|bottom(?:\s+\d+)?)\b",
            text,
        ):
            return True

    # "rank teams by ..."
    if re.search(r"\brank\s+teams?\s+by\b", text):
        return True

    return False


def extract_season(text: str) -> str | None:
    # The lookahead keeps an ISO date ("2025-11-01") from reading as the
    # nonexistent season "2025-11".
    m = re.search(r"\b(?:19|20)\d{2}-\d{2}\b(?!-\d)", text)
    if m:
        return m.group(0)
    # "the 2024 playoffs" / "2016 finals": playoffs are played in the spring,
    # so the year names the season that ends in it (2023-24). "the 2017 title" /
    # "won the championship in 2016" / "the 2016 champions" name the same season.
    # A year that opens or closes a range ("since the 2016 playoffs", "from 2010
    # to 2020 playoffs") is not one season.
    patterns = (
        r"\b((?:19|20)\d{2})\s+(?:nba\s+)?"
        r"(?:play-?offs?|postseason|finals|conference\s+finals|(?:first|second)\s+round)\b",
        r"\b((?:19|20)\d{2})\s+(?:nba\s+)?(?:titles?|championships?|champions?)\b",
        r"\b(?:titles?|championships?|champions?)\s+in\s+((?:19|20)\d{2})\b",
    )
    for pattern in patterns:
        for m in re.finditer(pattern, text):
            before = text[: m.start(1)]
            if re.search(r"\b(?:since|after|before|to|until|through|thru)\s+(?:the\s+)?$", before):
                continue
            if re.search(r"\bfrom\s+(?:the\s+)?$", before) and (
                _SINCE_JOIN_AFTER.match(text, m.end()) or _OPEN_END.match(text, m.end())
            ):
                # "from the 2016 playoffs to 2019": one end of a range.
                continue
            from nbatools.commands._seasons import int_to_season

            return int_to_season(int(m.group(1)) - 1)
    return None


# "LeBron points per game in 2019", "the 2016 season": a lone year names the
# season that ended in it, as the 2016 playoffs and the 2016 title do.
_YEAR = r"(?:19|20)\d{2}"
# "scored 30 points in 2000 games" is a count, not a year: a stat value
# earlier in the question and "games"/"times" right after the number.
_YEAR_COUNT_NOUN = re.compile(r"\s+(?:games?|times)\b")
_YEAR_COUNT_CONTEXT = re.compile(
    r"\b\d+\+?\s*(?:points?|pts|rebounds?|assists?|steals?|blocks?|threes?)\b|\bscored\b"
)
# "from 2019 on" is open-ended when "on" closes the question or another clause
# follows ("from 2019 on vs the Celtics"); "in 2019 on the Lakers", "from 2019
# on the road" keep the one season.
_CLAUSE_NEXT = (
    r"(?=\s*(?:[,?.!]|$)|\s+(?:(?:vs|versus)(?!\.?\s+off\b)\.?|against|in(?!-|\s+season\b)"
    r"|at(?!\s+(?:least|most)\b)|with|without|when|as|during|for(?!\s+\d)|while|including"
    r"|excluding)\b)"
)
_OPEN_END_WORDS = (
    rf"on{_CLAUSE_NEXT}|onwards?\b|forward\b|and\s+(?:on|after|later|beyond){_CLAUSE_NEXT}"
    r"|(?:up\s+to|to|through|thru|until|till|til)\s+(?:now|today|tonight|date|present"
    r"|the\s+present|this\s+(?:season|year)|the\s+current\s+season|current)\b"
)
# "in 2019 on" / "for 2019 onward" open a span only when the open end closes the
# question: "in 2024 on with Brown", "in 2024 on vs bench" are on-court wording.
_STRICT_OPEN_END_WORDS = (
    r"on(?=\s*(?:[?.!]|$))|onwards?\b|forward\b|and\s+(?:on|after|later|beyond)(?=\s*(?:[?.!]|$))"
    r"|(?:up\s+to|to|through|thru|until|till|til)\s+(?:now|today|tonight|date|present"
    r"|the\s+present|this\s+(?:season|year)|the\s+current\s+season|current)\b"
)
_STRICT_OPEN_END = re.compile(
    r"(?:\s+(?:nba\s+)?(?:season|play-?offs?|postseason))?\s*(?:,\s*)?(?:"
    + _STRICT_OPEN_END_WORDS
    + ")"
)
# "from 2019 on", "from 2019 to now": a span reaching the latest season.
_OPEN_END = re.compile(
    r"(?:\s+(?:nba\s+)?(?:season|play-?offs?|postseason))?\s*(?:,\s*)?(?:" + _OPEN_END_WORDS + ")"
)
_SINCE_JOIN_AFTER = re.compile(r"(?:\s+(?:nba\s+)?season)?\s*(?:-|to|through|thru|until|till)\b")
_BARE_YEAR = re.compile(
    # "best scoring games from 2019" names the 2019 season, as "in 2019" does;
    # "from 2019 to 2021" and "from 2019 on" are spans.
    rf"\b(?:in|during|for|from)\s+(?:the\s+)?({_YEAR})(?:\s+(?:nba\s+)?season)?\b"
    r"(?![-/]\d|\s*(?:-|to\b|through\b|thru\b|until\b|till\b|and\b|or\b"
    r"|,?\s*(?:" + _STRICT_OPEN_END_WORDS + ")))"
    rf"|\b(?:the\s+)?({_YEAR})\s+(?:nba\s+)?(?:season|stats|record|numbers|averages)\b"
    # "Lakers record 2024", "LeBron stats 2016": a year closing the question.
    rf"|(?<![\d/-])\b({_YEAR})\s*[?.!]?\s*$"
)
# "how many players scored 2000", "top scorers min 2000", "record when allowing
# 2000": a closing number a value word owns is not a year.
_TRAILING_YEAR_IS_A_VALUE = re.compile(
    r"\b(?:scored|scores?|scoring|had|has|have|with|over|under|least|than|above|below|"
    r"top|reach(?:ed|es)?|surpass(?:ed|es)?|pass(?:ed|es)?|exceed(?:ed|s)?|"
    r"allow(?:s|ed|ing)?|giv(?:e|es|ing)\s+up|gave\s+up|held\s+to|last|next)\s*$"
    r"|\bmin(?:imum)?(?:\s+(?:fga|fta|3pa|fg3a|attempts|minutes|mins|games|gp))?\s*$"
)
# "pre 2016", "up to 2024", "LeBron 2013 vs 2016": the closing year is one end
# of a range or a comparison, not the season.
_TRAILING_YEAR_ANCHOR = re.compile(
    r"\b(?:pre|post|up\s+to|as\s+of|ending|beginning|to|vs\.?|versus|compared\s+to|"
    r"and|or)\s*$"
)
# Other time wording already names the time ("this season 2016", "career
# 2016", "since 2010 2016"): a closing year beside it is not read.
_TRAILING_YEAR_OTHER_TIME = re.compile(
    r"\b(?:this|current|last|past|previous|next)\s+(?:\d+\s+|two\s+|three\s+|four\s+|"
    r"five\s+|ten\s+)?(?:seasons?|years?|campaign)\b"
    r"|\bcareer\b|\ball[-\s]?time\b|\bever\b|\bsince\b"
    rf"|\b(?:from|between)\s+(?:the\s+)?{_YEAR}\b"
)


def _trailing_year_owned_elsewhere(text: str, match: re.Match) -> bool:
    """True when a closing year is a value, a range end, or beside other time."""
    before = text[: match.start()]
    if _TRAILING_YEAR_IS_A_VALUE.search(before) or _TRAILING_YEAR_ANCHOR.search(before):
        return True
    if _TRAILING_YEAR_OTHER_TIME.search(text):
        return True
    year = int(match.group(3))
    if {int(y) for y in re.findall(rf"(?<!\d)({_YEAR})(?!\d)", text)} - {year}:
        # "Lakers record 2010 2016", "Warriors 2017 vs Cavs 2016".
        return True
    from nbatools.commands._seasons import today

    # "Lakers record 2099": no NBA season ended then.
    return not 1947 <= year <= today().year + 1


# A year closing the question, as read by ``extract_bare_year_season``.
TRAILING_YEAR = re.compile(rf"(?<![\d/-])\b({_YEAR})\s*[?.!]?\s*$")

# "since the 2019 season", "before 2025": a range word owns the year.
_BARE_YEAR_RANGE_WORD = re.compile(
    r"\b(?:since|after|before|until|till|through|thru|starting|from|by|prior\s+to)"
    r"(?:\s+the)?\s*$"
)
# Years in a list: "2024 and 2025", "2024 & 2025", "2024, 2025", "2024 and in 2025".
_YEAR_LIST = re.compile(
    rf"\b{_YEAR}(?:\s*(?:,|&|\band\b|\bor\b|\bvs\.?|\bversus\b)\s*(?:and\s+)?(?:in\s+)?{_YEAR})+\b"
    r"(?![-/]\d)"
)
_YEAR_LIST_JOIN = re.compile(r"\s*(?:,|&|\band\b)\s*(?:and\s+)?(?:in\s+)?")
# Years that name something other than a season.
_BARE_YEAR_NOT_A_SEASON = re.compile(
    r"\b(?:drafted|draft(?:\s+class)?|born|class\s+of|picked|signed|traded|hired|retired)"
    rf"\s+(?:in\s+)?(?:the\s+)?{_YEAR}\b"
)


def extract_bare_year_season(text: str) -> tuple[int, str] | None:
    """``(year, season)`` for a lone year such as "in 2019" (2018-19), else None.

    None when the year is one of several ("2024 and 2025", "2019 or 2020"), or
    a range word owns it ("since the 2019 season").
    """
    if _BARE_YEAR_NOT_A_SEASON.search(text) or _YEAR_LIST.search(text):
        return None
    match = _BARE_YEAR.search(text)
    if not match or _BARE_YEAR_RANGE_WORD.search(text[: match.start()]):
        return None
    if extract_since_season(text):
        # "from 2019 on LeBron stats": the year opens a span.
        return None
    if match.group(0).startswith("from") and re.search(
        rf"\b(?:to|through|thru|until|till)\s+(?:the\s+)?{_YEAR}", text[match.end() :]
    ):
        # "from 2016 playoffs to 2019 playoffs": one end of a range.
        return None
    if _YEAR_COUNT_NOUN.match(text, match.end()) and _YEAR_COUNT_CONTEXT.search(
        text[: match.start()]
    ):
        return None
    if match.group(3) and _trailing_year_owned_elsewhere(text, match):
        return None
    from nbatools.commands._seasons import int_to_season

    year = int(match.group(1) or match.group(2) or match.group(3))
    return year, int_to_season(year - 1)


def extract_bare_year_pair(text: str) -> tuple[str, str] | None:
    """First and last season of "in 2024 and 2025" (2023-24 to 2024-25), else None.

    Only two consecutive years joined by "and", "&" or a comma make a span.
    """
    if _BARE_YEAR_NOT_A_SEASON.search(text):
        return None
    match = _YEAR_LIST.search(text)
    if not match or _BARE_YEAR_RANGE_WORD.search(text[: match.start()]):
        return None
    years = [int(y) for y in re.findall(_YEAR, match.group(0))]
    joins = re.split(_YEAR, match.group(0))[1:-1]
    if len(years) != 2 or not all(_YEAR_LIST_JOIN.fullmatch(j) for j in joins):
        return None
    from nbatools.commands._seasons import int_to_season

    first, last = sorted(years)
    if last - first != 1:
        return None
    return int_to_season(first - 1), int_to_season(last - 1)


_CURRENT_SEASON_PHRASE = (
    r"\b(?:this|current)\s+(?:nba\s+)?(?:regular[\s-]+season|season|year|postseason|playoffs)\b"
)
_CURRENT_SEASON_WORDS = re.compile(_CURRENT_SEASON_PHRASE)

# One season named in a list of seasons: "2023-24", "the 2016 season",
# "this season", "last year". A bare year names the season that ended in it.
_PAIR_SEASON_TOKEN = re.compile(
    r"(?P<explicit>(?<![\d-])(?:19|20)\d{2}-\d{2}(?![-\d]))(?:\s+(?:nba\s+)?season)?"
    r"|(?P<bare>(?<![\d/.-])(?:19|20)\d{2}(?![-/\d]))(?:\s+(?:nba\s+)?season)?"
    rf"|(?P<this>{_CURRENT_SEASON_PHRASE})"
    r"|(?P<last>\b(?:last|previous)\s+(?:season|year)\b)"
    r"|(?P<lone_last>(?<=\s)last"
    r"(?=\s*[?.!]?\s*$|\s+(?:and|or|,)\b))"
)
# What may stand between two listed seasons: "2023-24 vs 2024-25", "this
# season compared to last season", "in 2016, 2018 and in 2020".
_PAIR_SEASON_JOIN = re.compile(
    r"\s*(?:,|&|\band\b|\bor\b|\bvs\.?|\bversus\b|\bthan\b"
    r"|\bcompared?\s+(?:to|with)\b|\bcompares\s+(?:to|with)\b)\s*"
    r"(?:(?:and|or)\s+)?(?:(?:in|during|for)\s+)?(?:the\s+)?"
)
_PAIR_SEASON_BEFORE = re.compile(
    r"\s*(?:,|&|\band\b|\bor\b|\bvs\.?|\bversus\b|\bthan\b|\bcompared?\s+(?:to|with)\b)\s*"
    r"(?:the\s+)?(?:(?:season|year)\s+(?:before|after|prior)|(?:previous|prior|next)\s+(?:season|year))"
)
_PAIR_NOT_SEASONS_AFTER = re.compile(
    r"\s*(?:points?|pts|rebounds?|assists?|minutes?|mins?|steals?|blocks?|turnovers?"
    r"|threes?|3s|fg|games?|times|wins?|losses?)\b"
)


def extract_season_list(text: str, season_type: str) -> list[str] | None:
    """Every season named in a list of two or more, oldest first, else None.

    "Lakers record this season vs last season", "LeBron 2023-24 vs 2024-25",
    "Lakers record in 2016 and 2020" name more than one season; reading only
    the first (or the current one) answered a different question. Two
    consecutive bare years joined by "and" stay the span they already read
    as ("in 2024 and 2025"). Spans ("from 2016 to 2020") are read earlier.
    """
    from nbatools.commands._seasons import (
        int_to_season,
        previous_season,
        season_for_date,
        season_to_int,
        today,
    )

    if _BARE_YEAR_NOT_A_SEASON.search(text):
        return None
    tokens = list(_PAIR_SEASON_TOKEN.finditer(text))
    groups: list[list[re.Match]] = []
    for token in tokens:
        if groups and _PAIR_SEASON_JOIN.fullmatch(text[groups[-1][-1].end() : token.start()]):
            groups[-1].append(token)
        else:
            groups.append([token])
    for group in groups:
        if len(group) < 2:
            continue
        if any(t.group("lone_last") for t in group[:1]):
            continue
        if _PAIR_NOT_SEASONS_AFTER.match(text, group[-1].end()):
            continue
        if _PAIR_SEASON_BEFORE.match(text, group[-1].end()):
            # "this season vs last season vs the season before": a season
            # named from another one is not read; the list would miss it.
            return None
        if _BARE_YEAR_RANGE_WORD.search(text[: group[0].start()]):
            continue
        current = season_for_date(today()) if any(t.group("this") for t in group) else None
        seasons: list[str] = []
        for token in group:
            if token.group("explicit"):
                seasons.append(token.group("explicit"))
            elif token.group("bare"):
                seasons.append(int_to_season(int(token.group("bare")) - 1))
            elif token.group("this"):
                seasons.append(current)
            elif current is not None:
                seasons.append(int_to_season(season_to_int(current) - 1))
            else:
                seasons.append(previous_season(season_type))
        if all(t.group("bare") for t in group) and extract_bare_year_pair(text) is not None:
            return None
        distinct = sorted(set(seasons), key=season_to_int)
        if len(distinct) >= 2:
            return distinct
    return None


def extract_relative_season(text: str, season_type: str) -> str | None:
    """Resolve singular season words within their calendar or snapshot scope."""
    if names_current_season(text):
        from nbatools.commands._seasons import season_for_date, today

        return season_for_date(today())
    if re.search(r"\b(?:last|previous)\s+season\b", text) or re.search(
        # "Lakers record last year": the season before this one, as titles and
        # playoff rounds already read it. "over the last year" is a span.
        # "his last year", "Kobe's last year", "last year of his contract":
        # the player's own final season, not the league's previous one.
        r"(?<!the\s)(?<!his\s)(?<!her\s)(?<!their\s)(?<!its\s)(?<!'s\s)"
        r"\b(?:last|previous)\s+year\b(?!\s+of\b)",
        text,
    ):
        from nbatools.commands._seasons import previous_season

        return previous_season(season_type)
    return None


_AGO_NUMBERS = {
    "a": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
_SEASONS_AGO = re.compile(
    # "in the last 2 years ago", "more than 2 years ago", "within a year
    # ago": a count of seasons or a bound, not one season.
    r"(?<!last\s)(?<!past\s)(?<!previous\s)(?<!than\s)(?<!over\s)(?<!under\s)"
    r"(?<!within\s)(?<!least\s)(?<!almost\s)(?<!nearly\s)"
    r"\b(\d{1,2}|a|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
    r"(?:seasons?|years?)\s+ago\b"
    # "a year ago today / on this day" is a date a year back, not a season.
    r"(?!\s+(?:today|tonight|tomorrow|yesterday|this\s+(?:week|month)|on\s+this\s+(?:day|date)))"
)
# Two players in one game ("LeBron and AD both"), not "both 30 points and 10".
_GROUP_WORDING = re.compile(
    r"\b(?:and|&)\s+[\w.' ]{1,30}?\s+both\b|\bsame\s+game\b|\btogether\b"
    r"|\beach\s+(?:scored|had|recorded|posted|put)\b"
)
_SINCE_LAST_SEASON = re.compile(r"\b(since)\s+(?:last|previous)\s+(?:year|season)\b(?!'s|\s+of\b)")
_TO_LAST_SEASON = re.compile(
    r"\b((?:19|20)\d{2}-\d{2}\s+(?:to|through|thru|until))\s+(?:the\s+)?(?:last|previous)\s+"
    r"(?:year|season)\b(?!'s|\s+of\b)"
)
# "since the All-Star break 2 years ago": a point inside that season, which
# no season span reads; left as written.
_SINCE_LANDMARK = re.compile(
    r"\b(?:all[- ]?star|break|deadline|christmas|thanksgiving|new\s+year|opening\s+night|"
    r"playoffs?|finals?|mvp|title|championship)\b"
)
# A season-closing "to" ("2023-24 to last year"), not "moving to the Lakers".
_CLAUSE_SPLIT = re.compile(
    r",|;|\b(?:and|but|vs\.?|versus)\b"
    r"|(?:\b(?:19|20)\d{2}(?:-\d{2})?|\bseasons?|\byears?|\bago)\s+(?:to|through|thru|until)\b"
)


def rewrite_seasons_ago(text: str) -> str:
    """ "Lakers record 2 years ago" -> "Lakers record 2023-24".

    Counted back from the current season, as "last season" is (one season
    ago), for both season types. Written as the season so that every season
    reader handles it: "since 2 years ago", "from 3 years ago to last year",
    "2 years ago and last year".
    """
    if not (
        _SEASONS_AGO.search(text) or _SINCE_LAST_SEASON.search(text) or _TO_LAST_SEASON.search(text)
    ):
        return text
    if _GROUP_WORDING.search(text) and (
        re.search(_LAST_SINGLE_QUALIFYING_GAME, text)
        or re.search(_FIRST_SINGLE_QUALIFYING_GAME, text)
    ):
        # "last time LeBron and AD both scored 30 since last season": the
        # span reading would answer for LeBron alone; left as written.
        return text
    from nbatools.commands._seasons import default_end_season, int_to_season, season_to_int

    current = season_to_int(default_end_season("Regular Season"))
    previous = int_to_season(current - 1)

    def _season(match: re.Match) -> str:
        n = _AGO_NUMBERS.get(match.group(1)) or int(match.group(1))
        season = int_to_season(current - n)
        before = text[: match.start()]
        # "since the trade two years ago": from then on, as "since 2023-24" is.
        clause = _CLAUSE_SPLIT.split(before)[-1]
        since = re.search(r"\bsince\b(.*)$", clause)
        if since and _SINCE_LANDMARK.search(since.group(1)):
            # "since the Finals 2 years ago": a point inside that season, which
            # a span of whole seasons would misread; left as it was.
            return match.group(0)
        if since and since.group(1).strip():
            return f"since {season}"
        return season

    text = _SEASONS_AGO.sub(_season, text)
    # "since last year" runs through this season ("last time he scored 40
    # since last season" is the newest game in that span).
    text = _SINCE_LAST_SEASON.sub(lambda m: f"{m.group(1)} {previous}", text)
    # "from 3 years ago to last year" ends at last season.
    return _TO_LAST_SEASON.sub(lambda m: f"{m.group(1)} {previous}", text)


_RANGE_POINT = r"((?:19|20)\d{2}(?:-\d{2})?)(?![-\d])"
_RANGE_JOIN = r"(?:\s+season)?\s*(?:-|\bto\b|\bthrough\b|\bthru\b|\buntil\b|\btill\b|\band\b)\s*"
# "since 2020 and 2021" is not a span; "since" only closes with to/through/until.
_SINCE_JOIN = r"(?:\s+season)?\s+(?:to|through|thru|until|till)\s+"
# "between 2000 and 2050 points" is a stat bound, not seasons.
_RANGE_NOT_A_STAT = (
    r"(?!\s*(?:points?|pts|rebounds?|assists?|minutes?|mins?|yards?|steals?|blocks?|"
    r"turnovers?|threes?|3s|fg|games?)\b)"
)
_SEASON_RANGES = (
    # "from 2010 to 2015", "between 2000-01 and 2009-10", "from 1999 through 2003"
    re.compile(
        r"\b(?:from|between)\s+(?:the\s+)?"
        + _RANGE_POINT
        + _RANGE_JOIN
        + r"(?:the\s+)?"
        + _RANGE_POINT
        + _RANGE_NOT_A_STAT
    ),
    re.compile(
        r"\bsince\s+(?:the\s+)?"
        + _RANGE_POINT
        + _SINCE_JOIN
        + r"(?:the\s+)?"
        + _RANGE_POINT
        + _RANGE_NOT_A_STAT
    ),
    # "2015-2017", "2003 - 2010", "2010-11 to 2014-15", "2010 through 2015"
    re.compile(r"(?<![\w-])((?:19|20)\d{2})\s*-\s*((?:19|20)\d{2})(?![-\d])" + _RANGE_NOT_A_STAT),
    re.compile(
        r"(?<![\w-])"
        + _RANGE_POINT
        + r"\s+(?:to|through|thru|until|till)\s+(?:the\s+)?"
        + _RANGE_POINT
        + _RANGE_NOT_A_STAT
    ),
)
# Playoffs and titles are named by the year they end in, as extract_season
# reads "the 2016 playoffs" and "the 2017 title": "titles from 1991 to 1998"
# runs from 1990-91 to 1997-98. "against playoff teams" is a regular-season
# filter, so only the season type or a title word switches this on.
_TITLE_YEAR_CONTEXT = re.compile(r"\b(?:finals|titles?|championships?|champions?|rings?)\b")


def _range_point_season(point: str, ending_year: bool) -> str:
    from nbatools.commands._seasons import int_to_season

    if "-" in point:
        return point
    return int_to_season(int(point) - 1 if ending_year else int(point))


def extract_season_range(
    text: str, season_type: str | None = None
) -> tuple[str | None, str | None]:
    """Two seasons or years that bound a span, inclusive.

    "from 2010-11 to 2014-15" -> 2010-11..2014-15. A bare year names the season
    starting in it, as "since 2010" and "the 2010s" do ("from 2010 to 2015" ->
    2010-11..2015-16). For playoffs and titles a year names the season ending
    in it ("titles from 1991 to 1998" -> 1990-91..1997-98). Two consecutive
    years joined by a hyphen are one season ("2019-2020" -> 2019-20), except
    for titles, where they are two ("Warriors titles 2017-2018"). A span
    written backwards ("from 2010 to 2005") covers the same seasons.
    """
    from nbatools.commands._seasons import int_to_season, season_to_int

    for pattern in _SEASON_RANGES:
        m = pattern.search(text)
        if not m:
            continue
        first, last = m.group(1), m.group(2)
        joined = text[m.start(1) + len(first) : m.start(2)]
        title_years = bool(_TITLE_YEAR_CONTEXT.search(text))
        if (
            not title_years
            and "-" not in first
            and "-" not in last
            and int(last) == int(first) + 1
            and joined.strip() == "-"
        ):
            # "2019-2020" is the 2019-20 season written out.
            season = int_to_season(int(first))
            return season, season
        ending_year = title_years or season_type == "Playoffs"
        start = _range_point_season(first, ending_year)
        end = _range_point_season(last, ending_year)
        if season_to_int(start) > season_to_int(end):
            start, end = end, start
        return start, end
    return None, None


# ---------------------------------------------------------------------------
# Historical span detection
# ---------------------------------------------------------------------------


def detect_career_intent(text: str) -> bool:
    """Detect career / all-time intent in a query."""
    return bool(re.search(r"\b(career|all[- ]?time|lifetime)\b", text))


def extract_since_season(text: str) -> str | None:
    """Extract a 'since SEASON' or 'since YEAR' pattern.

    Returns the season string (e.g. '2020-21') or None.
    'since 2020-21' -> '2020-21'
    'since 2020'    -> '2020-21'  (the season starting in that year)
    """
    # Explicit season format first
    m = re.search(r"\bsince\s+((?:19|20)\d{2}-\d{2})\b(?!-\d)", text)
    if m:
        return m.group(1)
    # "since the 2016 playoffs": the playoffs that end the 2015-16 season
    m = re.search(
        r"\bsince\s+(?:the\s+)?((?:19|20)\d{2})\s+(?:nba\s+)?"
        r"(?:play-?offs?|postseason|finals|conference\s+finals|title|championship)\b",
        text,
    )
    if m:
        from nbatools.commands._seasons import int_to_season

        return int_to_season(int(m.group(1)) - 1)
    # Bare year
    m = re.search(r"\bsince\s+((?:19|20)\d{2})\b(?!-\d)", text)
    if m:
        from nbatools.commands._seasons import int_to_season

        return int_to_season(int(m.group(1)))
    # "from 2019 on", "for 2019 on", "from the 2019-20 season onward", "2019
    # onwards", "from 2019 to now", "from the 2019 playoffs on": read as "since".
    for m in re.finditer(
        r"(?P<lead>\b(?:from|in|for|during|starting(?:\s+(?:in|from))?)\s+(?:the\s+)?)?"
        r"(?<![\w-])((?:19|20)\d{2}(?:-\d{2})?)(?![-\d])",
        text,
    ):
        lead = (m.group("lead") or "").split()
        opener = lead[0] if lead else ""
        rest = (_OPEN_END if opener in ("", "from", "starting") else _STRICT_OPEN_END).match(
            text, m.end()
        )
        if not rest and opener in ("from", "starting") and m.start() == 0:
            # "from 2019 on, LeBron stats" / "from 2019 on LeBron stats".
            rest = re.match(r"\s*,?\s*on\b", text[m.end() :])
        if not rest:
            continue
        if not m.group("lead") and not re.match(r"\s*onwards?\b", text[m.end() :]):
            # A bare "2019 on" may be "2019 on the road"; only "onward" stands alone.
            continue
        if "-" in m.group(2):
            return m.group(2)
        from nbatools.commands._seasons import int_to_season

        year = int(m.group(2))
        if re.match(r"\s+(?:nba\s+)?(?:play-?offs?|postseason)\b", text[m.end() :]):
            # "from the 2019 playoffs on": the playoffs ending the 2018-19 season.
            year -= 1
        return int_to_season(year)
    return None


def extract_last_n_seasons(text: str) -> int | None:
    """Extract 'last N seasons' / 'over the last N seasons' / 'past N seasons'.

    Returns N or None.
    """
    m = re.search(
        r"\b(?:(?:over|in)\s+the\s+)?(?:last|past)\s+(\d+)\s+"
        r"(?:seasons?|years?|playoffs|postseasons?)\b",
        text,
    )
    if m:
        value = int(m.group(1))
        return value if value > 0 else None
    return None


_NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "twenty five": 25,
    "twenty-five": 25,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
}
_NUMBER_WORD_PATTERN = "|".join(
    re.escape(word) for word in sorted(_NUMBER_WORDS, key=len, reverse=True)
)
_RECENT_WORD = r"(?:last|past|previous|prior|latest|final|most\s+recent)"
_SAMPLE_UNIT = (
    r"(?:games?|contests?|outings?|appearances?|matchups?|meetings?|seasons?|starts?|wins?|losses)"
)


def ambiguous_recent_sample(text: str) -> str | None:
    """A recent sample needs both a count and an unambiguous row unit."""
    if re.search(
        rf"\b{_RECENT_WORD}\s+(?:\d+|{_NUMBER_WORD_PATTERN})\s+"
        r"(?:playoff|postseason)\s+appearances?\b",
        text,
    ):
        return "ambiguous: specify individual playoff games or playoff seasons"
    if re.search(rf"\b{_RECENT_WORD}\s+(?:games|contests|outings|appearances)\b", text):
        return "ambiguous: specify how many recent games to include"
    return None


_OPPONENT_COMMA = re.compile(
    r"(\b(?:vs\.?|versus|against)\s+(?:the\s+)?[a-z.']+(?:\s+[a-z.']+)?),\s+"
    r"(?=(?:at|in|on|this|last|since|during|from|before|after|over)\b)"
)


_LIST_VS = re.compile(r"\b(?:vs\.?|versus|against)\s+(?:either\s+)?(?:the\s+)?")
_LIST_SEP = re.compile(r"\s*(?:,\s*(?:(?:and|or|&)\s+)?|\s(?:and|or|&)\s+|/)\s*(?:the\s+)?")
_TEAM_AT: re.Pattern | None = None


def _team_at(text: str, pos: int) -> tuple[int, str] | None:
    global _TEAM_AT
    from nbatools.commands._matchup_utils import TEAM_ALIASES

    if _TEAM_AT is None:
        keys = sorted(TEAM_ALIASES, key=len, reverse=True)
        _TEAM_AT = re.compile("(" + "|".join(re.escape(k) for k in keys) + r")\b")
    m = _TEAM_AT.match(text, pos)
    return (m.end(), TEAM_ALIASES[m.group(1)]) if m else None


def _team_ends_here(text: str) -> bool:
    from nbatools.commands._matchup_utils import TEAM_ALIASES

    return any(text.endswith(" " + k) or text == k for k in TEAM_ALIASES)


def opponent_lists(
    text: str, *, repeated_leads: bool = False, allow_subject_before: bool = False
) -> list[tuple[int, int, list[str]]]:
    """Lists of two or more teams after vs/against ("vs Celtics, Knicks and
    Heat"): (start of the first team, end of the last, teams in order)."""
    found = []
    for vs in _LIST_VS.finditer(text):
        if repeated_leads and found and vs.start() < found[-1][1]:
            continue
        first = _team_at(text, vs.end())
        if not first or (not allow_subject_before and _team_ends_here(text[: vs.start()].rstrip())):
            # "Celtics vs Knicks or Heat" pairs teams; a list there is not read.
            continue
        end, teams = first[0], [first[1]]
        joined = False
        while sep := _LIST_SEP.match(text, end):
            lead = _LIST_VS.match(text, sep.end()) if repeated_leads else None
            item = _team_at(text, lead.end() if lead else sep.end())
            if not item:
                break
            bare_comma = re.fullmatch(r"\s*,\s*(?:the\s+)?", sep.group(0))
            if joined and bare_comma:
                # "against the Celtics and Knicks, Lakers best stretch": the
                # "and" closed the list; the team after the comma is the subject.
                break
            joined = joined or not bare_comma
            end = item[0]
            teams.append(item[1])
        if len(set(teams)) > 1:
            found.append((vs.end(), end, teams))
    return found


def join_opponent_lists(text: str) -> str:
    # "vs Celtics, Knicks and Heat": the comma made Boston the team, and "vs
    # Celtics or Knicks" read as a boolean OR.
    for start, end, _ in reversed(opponent_lists(text)):
        text = (
            text[:start]
            + re.sub(
                r"\s*(?:,\s*(?:(?:and|or|&)\s+)?|\s(?:or|&)\s+|/)\s*", " and ", text[start:end]
            )
            + text[end:]
        )
    return text


def canonicalize_sample_phrases(text: str) -> str:
    """Rewrite recent-sample wording into the one form the detectors read.

    Every detector downstream reads "last N games" (or "last N seasons"), so
    "last ten games", "previous 5 games", "his 5 most recent games" and
    "past five seasons" used to drop their window silently and answer for
    the whole season. Meetings read as matchups against the named opponent:
    "last 3 meetings with the Warriors" is the last 3 games vs the Warriors.
    Only phrases with an explicit sample unit are rewritten, so "the last
    five minutes" and "previous season" are left alone.
    """
    # "best 10 game window / span / spell" is a 10 game stretch.
    text = re.sub(
        r"\b(\d+)([\s-]*games?(?:\s+[a-z%-]+){0,3}?)\s+(?:window|span|spell)(s?)\b",
        r"\1\2 stretch\3",
        text,
    )
    text = re.sub(r"\bstretchs\b", "stretches", text)
    # Number words to digits, only inside a recent-sample phrase.
    text = re.sub(
        rf"\b({_RECENT_WORD})\s+({_NUMBER_WORD_PATTERN})\s+"
        rf"(?=(?:(?:qualifying|original)\s+)?{_SAMPLE_UNIT}\b)",
        lambda m: f"{m.group(1)} {_NUMBER_WORDS[m.group(2)]} ",
        text,
    )
    # "his 5 most recent games" / "LeBron's five latest games" -> "his last 5 games".
    # A determiner is required so "30 points most recent game" keeps its threshold.
    text = re.sub(
        rf"((?:\b(?:his|her|their|its|the|my|your)|'s)\s+)(\d+|{_NUMBER_WORD_PATTERN})\s+"
        rf"(?:most\s+recent|latest)\s+(?={_SAMPLE_UNIT}\b)",
        lambda m: f"{m.group(1)}last {_NUMBER_WORDS.get(m.group(2), m.group(2))} ",
        text,
    )
    # "previous/prior/latest/most recent N games" -> "last N games"
    text = re.sub(
        rf"\b(?:previous|prior|latest|final|most\s+recent)\s+(\d+)\s+(?={_SAMPLE_UNIT}\b)",
        r"last \1 ",
        text,
    )
    # Appearances in a numbered recent-game sample mean the player's games,
    # not career/playoff appearance counts or time spent on the court.
    text = re.sub(r"\blast\s+(\d+)\s+appearances?\b", r"last \1 games", text)
    # "past N games" too; "past N seasons" already has its own season reading.
    text = re.sub(
        r"\bpast\s+(\d+)\s+(?=(?:games?|contests?|outings?|matchups?|meetings?|starts?)\b)",
        r"last \1 ",
        text,
    )
    # In an explicitly scoped played pair, "meeting with A playing" uses
    # with for participation, not for an opponent. Normalize only the window
    # unit before the legacy meeting-with-opponent rewrite can steal that role.
    from nbatools.commands._teammate_resolution import played_matchup_pair

    window = _original_participation_window(text) or _QUALIFYING_PLAYED_WINDOW.search(text)
    if window and played_matchup_pair(text):
        unit = "games" if window.group("unit").endswith("s") else "game"
        text = text[: window.start("unit")] + unit + text[window.end("unit") :]
    # A single latest meeting is a one-game window against that opponent.
    text = re.sub(
        r"\b(?:last|latest|most\s+recent|previous)\s+(?:meeting|matchup)\s+"
        r"(?:with|against|vs\.?|versus)\b",
        "last game vs",
        text,
    )
    # "meetings/matchups with X" -> "matchups vs X": "with" names the opponent.
    text = re.sub(
        r"\b(?:meetings?|matchups?)\s+(?:with|against|vs\.?|versus)\b",
        "matchups vs",
        text,
    )
    text = re.sub(r"\bmeetings?\b", "matchups", text)
    # "vs Celtics, at home": the comma cut the opponent off and Boston became
    # the team.
    text = _OPPONENT_COMMA.sub(r"\1 ", text)
    text = join_opponent_lists(text)
    text = canonicalize_bound_phrases(text)
    text = canonicalize_margin_phrases(" ".join(text.split()))

    return canonicalize_adjective_game_lists(text)


# "when held to 100": the subject's own score. Not "opponents were held to
# 100" or "held to 40% shooting".
_HELD_TO = re.compile(
    r"\b((?:when|if|while|games?)\s+(?:(?:they|we|he)\s+)?(?:(?:were|are|was|is|get|gets|got)\s+)?)"
    rf"held\s+to\s+(\d+)(?:\s+points?)?\b(?!\s*(?:%|percent|or\b|-|\.\d|{STAT_PATTERN}))"
)


# "when held to under 100": a strict ceiling on the subject's own score.
_HELD_TO_UNDER = re.compile(
    r"\b((?:when|if|while|games?)\s+(?:(?:they|we|he)\s+)?(?:(?:were|are|was|is|get|gets|got)\s+)?)"
    r"held\s+to\s+(?:under|below|fewer\s+than|less\s+than)\s+(\d+)(?:\s+points?)?\b"
    rf"(?!\s*(?:%|percent|or\b|-|\.\d|{STAT_PATTERN}))"
)
_OPPONENTS_HELD_TO_UNDER = re.compile(
    r"\b((?:when|if|while)\s+)(?:the\s+)?(?:opponents?|(?:other|opposing)\s+teams?)\s+"
    r"(?:were|are|was|is|get|gets|got)\s+held\s+to\s+(?:under|below|fewer\s+than|less\s+than)\s+"
    r"(\d+)(?:\s+points?)?\b"
    rf"(?!\s*(?:%|percent|or\b|-|\.\d|{STAT_PATTERN}))"
)


# "when opponents were held to 100": the opponents' points.
_OPPONENTS_HELD_TO = re.compile(
    r"\b((?:when|if|while)\s+)(?:the\s+)?(?:opponents?|(?:other|opposing)\s+teams?)\s+"
    r"(?:were|are|was|is|get|gets|got)\s+held\s+to\s+(\d+)(?:\s+points?)?\b"
    r"(?:\s+or\s+(?:fewer|less)\b(?:\s+points?\b)?)?"
    rf"(?!\s*(?:%|percent|or\b|-|\.\d|{STAT_PATTERN}))"
)
# "when LeBron is held to 20": the named player's points.
_NAMED_HELD_TO = re.compile(
    r"\b((?:when|if|while)\s+)(?!(?:they|we|he|she|the|opponents?|other|opposing|teams?)\b)"
    r"([a-z.'-]+(?:\s+[a-z.'-]+)?\s+(?:is|was|gets|got))\s+held\s+to\s+(\d+)(?:\s+points?)?\b"
    rf"(?!\s*(?:%|percent|or\b|-|\.\d|{STAT_PATTERN}))"
)


def _named_held_to(m: re.Match) -> str:
    """Only a player the question resolves; a team or an unknown name stays."""
    from nbatools.commands._matchup_utils import detect_player, detect_team_in_text

    name = m.group(2).rsplit(" ", 1)[0]
    if detect_team_in_text(name) or not detect_player(name):
        return m.group(0)
    return f"{m.group(1)}{m.group(2)} held to {m.group(3)} or fewer points"


# "when held to 40% shooting": the subject's shooting rate is a ceiling.
_HELD_TO_RATE = re.compile(
    r"\b((?:when|if|while|games?)\s+(?:(?:they|we|he)\s+)?(?:(?:were|are|was|is|get|gets|got)\s+)?)"
    r"held\s+to\s+(\d+(?:\.\d+)?)\s*(?:%|percent\b)(?!(?:\s+shooting)?\s+(?:or|and)\b)"
    r"(?:\s+shooting\b)?"
)


# Only the team's own forcing is rewritten ("when they force", "games
# forcing"); "when LeBron forces 3 turnovers" or "when the Celtics force 15"
# is left for the context reader to refuse.
_FORCED_TURNOVERS = re.compile(
    r"\b(?P<lead>when|while|if|whenever|where|and|games|record|wins|losses)\s+"
    r"(?:(?:they|we)\s+)?forc(?:e|es|ed|ing)\s+"
    r"(?P<n>(?:(?:at\s+(?:least|most)|over|under|more\s+than|fewer\s+than|less\s+than"
    r"|no\s+more\s+than)\s+)?\d+\+?(?:\s+or\s+(?:more|fewer|less))?)\s+turnovers?\b"
    r"(?P<and>\s*,?\s*and\s+(?!(?:they|he|we|the|opponents?|their)\b)(?=[a-z]+\s+\d))?"
)


def _forced_turnovers(m: re.Match) -> str:
    # "when they force 15 turnovers and commit 15": the joined clause is the
    # team's own again, so it keeps "they".
    joined = f"{m.group('and')}they " if m.group("and") else ""
    return f"{m.group('lead')} opponents commit {m.group('n')} turnovers{joined}"


_OPPONENTS_THAT = re.compile(
    r"\b(?:vs\.?|versus|against|facing)\s+(?:the\s+)?(?:teams|opponents)\s+(?:that|who|which)\s+"
    r"((?:scor(?:e|es|ed)|shoot|shoots|shot|ma(?:ke|kes|de)|ha(?:ve|s|d)|commit(?:s|ted)?"
    r"|grab(?:s|bed)?)\s+(?:(?:at\s+least|over|under|more\s+than|fewer\s+than|less\s+than)\s+)?\d+)"
    # "teams that had 50 wins / 3 all-stars" describe their season.
    r"(?!\d|\s+(?:wins?|losses|games|all[\s-]?stars?|titles?|championships?)\b)"
    # "teams that score 115 points per game" or "shoot 50% a game" describe their season.
    r"(?!%?(?:\s+[a-z%]+)?\s+(?:per\s+game|a\s+game|ppg|on\s+average|a\s+night|per\s+night)\b)"
)
_GROUP_OPPONENTS = re.compile(
    r"\b(winning|losing|good|bad|top(?:[- ]\d+)?|best|playoff|non-playoff|contending"
    r"|(?:above|over|under|below)\s+\.500|western|eastern)\s+opponents\b"
)


_MARGIN_NEGATION = (
    r"\b(?:excluding|exclude|outside(?:\s+of)?|not\s+in|except(?:\s+(?:for|in))?"
    r"|other\s+than|non)[\s-]*(?:the\s+)?"
)
# "excluding close losses" and "excluding close games and blowouts" are not
# one excluded margin; they keep their reading.
_NEGATED_MARGIN_TERM = re.compile(_MARGIN_NEGATION + r"(close|blowouts?)(?:\s+games?)?\b")
_NOT_ONE_EXCLUDED_MARGIN = re.compile(
    r"\s+(?:wins?|loss(?:es)?)\b"
    r"|\s*(?:,|&|\band\b|\bor\b|\bnor\b)\s*(?:(?:non|excluding|not\s+in)[\s-]*)?(?:the\s+)?"
    r"(?:close|blowouts?|one[\s-]+possession|games\s+decided)"
)


def _negated_margin(m: re.Match) -> str:
    if _NOT_ONE_EXCLUDED_MARGIN.match(m.string, m.end()):
        return m.group(0)
    if m.group(1) == "close":
        return "games decided by 6+"
    return "games decided by 14 or fewer"


_ONE_POSSESSION = r"one[\s-]+possession"
ONE_POSSESSION_TERM_PRESENT = re.compile(rf"\b{_ONE_POSSESSION}\b")
# Off while ``parse_query`` reads a question the way it did before the
# rewrite, to check the rewrite kept every stat bound.
ONE_POSSESSION_REWRITE: ContextVar[bool] = ContextVar("one_possession_rewrite", default=True)
# "within one possession in the final minute", "one possession games at
# halftime": a score during the game, not the final margin.
_IN_GAME_STATE = re.compile(
    r"[^.?!]*\b(?:minutes?|mins?|seconds?|secs?|halftime|half|quarters?|q[1-4]|overtime|ot"
    r"|late|clutch|left|remaining|lead|leads|leading|trailing|down\s+the\s+stretch|stretch"
    r"|crunch|period|frame|entering|heading|going\s+into|after\s+(?:three|3|two|2|one|1)"
    r"|(?:1st|2nd|3rd|4th|first|second|third|fourth|final|last)(?!\s+(?:\d+\s+)?"
    r"(?:seasons?|games?|years?|meetings?|matchups?|months?|weeks?|days?)\b))\b"
)
# "one possession games vs close games": a comparison of two margins.
_MARGIN_COMPARED = re.compile(
    r"\s+(?:vs\.?|versus|compared\s+(?:to|with)|or|and)\s+(?:in\s+)?"
    r"(?:close|blowouts?|games\s+decided|non[\s-]|one[\s-]+possession)"
)
_ONE_POSSESSION_TERM = re.compile(
    rf"(?P<neg>{_MARGIN_NEGATION})?"
    rf"(?:\b{_ONE_POSSESSION}\s+(?P<outcome>wins|losses|win|loss)\b"
    rf"|\b{_ONE_POSSESSION}\s+(?P<record>record)\b"
    rf"|\b{_ONE_POSSESSION}\s+games?\b"
    rf"|\bgames?\s+(?:decided\s+)?within\s+{_ONE_POSSESSION}\b)"
)
_MARGIN_COMPARED_BEFORE = re.compile(
    r"\b(?:close|blowouts?|decided\s+by\s+\S+(?:\s+or\s+(?:fewer|less|more))?)\s+(?:games?\s+)?"
    r"(?:vs\.?|versus|compared\s+(?:to|with)|or|and)\s+(?:in\s+)?$"
)
# "one possession losses to the Celtics" reads Boston as the subject ("losses
# to the Celtics by 3 or fewer" reads it right); "from 2023-24" is a span.
_TEAM_AFTER_TO = re.compile(
    r"\s+(?:to|from)\s+(?!(?:the\s+)?(?:\d|last\b|this\b|previous\b|date\b|now\b))"
)


def _canonicalize_one_possession(text: str) -> str:
    """One-possession games are decided by 3 or fewer, from the final score.

    The schedule-context flag they set covered two seasons and two routes.
    "excluding one possession games" is decided by 4+. A score during the
    game ("within one possession in the final minute"), a team after
    "losses to" (the team read as the subject) and a comparison with another
    margin keep the flag and its refusal.
    """

    def rewrite(m: re.Match) -> str:
        after = m.string[m.end() :]
        if (
            not ONE_POSSESSION_REWRITE.get()
            or _IN_GAME_STATE.match(after)
            or _MARGIN_COMPARED.match(after)
            or _MARGIN_COMPARED_BEFORE.search(m.string[: m.start()])
            or _TEAM_AFTER_TO.match(after)
        ):
            return m.group(0)
        if m.group("neg"):
            if m.group("outcome") or m.group("record"):
                return m.group(0)
            return "games decided by 4+"
        if m.group("outcome"):
            return f"{m.group('outcome')} by 3 or fewer"
        if m.group("record"):
            return "record in games decided by 3 or fewer"
        return "games decided by 3 or fewer"

    return _ONE_POSSESSION_TERM.sub(rewrite, text)


# "25-30 points", "25 to 30 rebounds", "8–10 assists", "25-30 point games": a
# range of a counting stat, read as the "between 25 and 30 points" form. Not a
# margin ("won by 10-15 points"), a window ("last 5-10 games"), a year or a
# season ("LeBron 15-16 points" names 2015-16, as "2015-16 points" does).
_RANGE_STAT_NOUN = (
    r"points?|pts|rebounds?|boards|assists?|dimes|threes?|3s|3pm|three[- ]pointers?|"
    r"steals?|blocks?|turnovers?|fouls?|minutes|mins"
)
_RANGE_STAT_ADJECTIVE = {
    "point": "points",
    "rebound": "rebounds",
    "assist": "assists",
    "three": "threes",
    "steal": "steals",
    "block": "blocks",
    "turnover": "turnovers",
}
_STAT_RANGE = re.compile(
    r"(?<![\w.%/-])(?P<lead>(?:between|from)\s+)?(?P<low>\d{1,3})\s*(?:-|to)\s*(?P<high>\d{1,3})"
    r"(?:\s*(?:points?|pts))?"
    r"(?:(?P<adj>[- ](?:point|rebound|assist|three|steal|block|turnover))"
    r"\s+(?P<games>games?|nights?)"
    rf"|\s+(?P<noun>{_RANGE_STAT_NOUN})(?:\s+(?P<noun_games>games?|nights?))?)\b"
)
# Words before a range that make it a margin, a window or a series score.
_STAT_RANGE_NOT_BEFORE = re.compile(
    r"\b(?:by|last|past|first|next|previous|prior|won|lost|up|down|leads?|led|trail\w*)\s*$"
)
# Words that read a consecutive pair ("15-16") as a range, not a season.
_STAT_RANGE_LEAD = re.compile(
    r"\b(?:with|scored|scores?|scoring|had|has|have|grabbed|dished|made|hit|of|between|from)\s*$"
)
_FULL_SEASON = re.compile(r"\b(?:19|20)\d{2}-\d{2}\b")


def _reads_as_season(match: re.Match) -> bool:
    """A "15-16" pair that names a season (1990-91 to next season) rather
    than a range: no range word before it, a hyphen, not an adjective game
    list ("21-22 point games") and no other season named."""
    low, high = int(match.group("low")), int(match.group("high"))
    if not (len(match.group("low")) == len(match.group("high")) == 2 and (low + 1) % 100 == high):
        return False
    from nbatools.commands._seasons import default_end_season

    latest = int(default_end_season("Regular Season")[:4]) + 1
    if not 1990 <= (1900 if low >= 90 else 2000) + low <= latest:
        return False
    return not (
        match.group("lead")
        or match.group("adj")
        or match.group("noun_games")
        or "-" not in match.group(0)
        or _STAT_RANGE_LEAD.search(match.string[: match.start()])
        or _FULL_SEASON.search(match.string)
    )


def _stat_range(match: re.Match) -> str:
    low, high = int(match.group("low")), int(match.group("high"))
    before = match.string[: match.start()]
    if low >= high or _STAT_RANGE_NOT_BEFORE.search(before) or _reads_as_season(match):
        return match.group(0)
    if match.group("adj"):
        stat = _RANGE_STAT_ADJECTIVE[match.group("adj")[1:]]
        if stat == "points" and high <= 5:
            # "1-2 point games", "2-3 point games": close finishes, not a
            # score of 2 or 3.
            return match.group(0)
        return f"{match.group('games')} with between {low} and {high} {stat}"
    if match.group("noun_games"):
        # "5-10 assists games": the games with that range.
        return f"{match.group('noun_games')} with between {low} and {high} {match.group('noun')}"
    return f"between {low} and {high} {match.group('noun')}"


def canonicalize_stat_ranges(text: str) -> str:
    """Rewrite "25-30 points" and "25-30 point games" into the between form."""
    return _STAT_RANGE.sub(_stat_range, text)


_TOTAL_STAT_WORDS = {
    "pts": r"points?|pts",
    "reb": r"rebounds?|boards",
    "ast": r"assists?",
    "stl": r"steals?",
    "blk": r"blocks?",
    "fg3m": r"threes|3s|three[- ]pointers|3[- ]pointers",
}
# Above these no player has had that many in a game. Up to them "40 total
# points" is the subject's own count; above, "250 total rebounds" is a season
# total and keeps its "total" for that reader. Points above 100 are a game's
# combined score (below).
_ONE_SIDE_GAME_CEILING = {"pts": 100, "reb": 55, "ast": 30, "stl": 11, "blk": 17, "fg3m": 14}
# "players with 1500 total points", "who has 2000 total points": a player's
# season total, not a game's combined score.
_PLAYER_POPULATION = re.compile(
    r"\b(?:players?|who|rookies?|sophomores?|guards?|forwards?|centers?|starters?|scorers?)\b"
)
_TOTAL_OF = re.compile(
    r"\b(?:an?\s+)?totals?\s+of\s+(\d+)\s+(" + "|".join(_TOTAL_STAT_WORDS.values()) + r")\b"
)
_NUMBER_TOTAL = re.compile(
    r"(?<![\w.%/-])(\d+)(?P<bound>\s+or\s+(?:more|fewer|less))?\s+total\s+("
    + "|".join(_TOTAL_STAT_WORDS.values())
    + r")\b"
)


def _population_owns(match: re.Match) -> bool:
    """ "players with 2000 total points", "who has 1500 total points": a
    player population before the total asks for season totals. A clause
    after it ("where a player scored 40") or "a player" does not."""
    before = match.string[: match.start()]
    return any(
        not re.search(r"\b(?:a|an|one|any|each|every|no)\s+$", before[: m.start()])
        for m in _PLAYER_POPULATION.finditer(before)
    )


def names_unread_team_total(text: str) -> bool:
    """A points total left as "N total points" after the rewrites: a team's
    season total ("Lakers 6000 total points") or a population's season total
    ("players in Lakers games with 230 total points"). Only a season list
    reads it; a game list or record would drop it."""
    return any(
        _total_stat_key(m.group(3)) == "pts"
        for m in _NUMBER_TOTAL.finditer(canonicalize_total_counts(text))
    )


def _total_stat_key(word: str) -> str:
    return next(k for k, w in _TOTAL_STAT_WORDS.items() if re.fullmatch(w, word))


def canonicalize_total_counts(text: str) -> str:
    """ "a total of 2000 points" is "2000 total points". In a game, "total
    points" is both teams' combined score ("Mavericks games with 130 total
    points", "games with over 230 total points"): no player has scored over
    100, so a larger number is the game's total. A player population
    ("players with 2000 total points") keeps its season total. Counts a player
    can reach ("LeBron games with 40 total points") are his own."""
    text = _TOTAL_OF.sub(r"\1 total \2", text)

    def number_total(match: re.Match) -> str:
        population = _population_owns(match)
        word = match.group(3)
        stat = _total_stat_key(word)
        value = int(match.group(1))
        bound = match.group("bound") or ""
        if value <= _ONE_SIDE_GAME_CEILING[stat]:
            return f"{value}{bound} {word}"
        if stat == "pts" and not population and value <= _COMBINED_SCORE_CEILING:
            # A bare number is a floor ("230+"), read by the shared condition
            # list so a second condition ("where they allowed 120") joins it.
            bare = not bound and not _BOUND_BEFORE.search(match.string[: match.start()])
            return f"{value}{'+' if bare else bound} combined points"
        return match.group(0)

    return _NUMBER_TOTAL.sub(number_total, text)


# No NBA game has had 400 combined points; "Lakers 6000 total points" is a
# season total, not a game's score.
_COMBINED_SCORE_CEILING = 400
_BOUND_BEFORE = re.compile(
    r"\b(?:over|under|above|below|than|least|most|exactly|between|and|to|from)\s*$"
)


def canonicalize_bound_phrases(text: str) -> str:
    """Rewrite bound wording the readers miss into the form they read.

    "10 assists at most" / "10 assists max" / "30 minutes or under" read as
    floors or refused; "no-more-than" and "never more than" read as floors;
    "when held to 100" was a 100-point floor; "vs above .500 teams" was
    ignored and answered with every game; "close games" and "blowouts" were
    ignored too; "one possession games" refused outside two seasons.
    """
    text = re.sub(r"\bgiveaway(s?)\b", r"turnover\1", text)
    text = canonicalize_stat_ranges(text)
    text = canonicalize_total_counts(text)
    text = canonicalize_trailing_ceilings(text)
    text = _canonicalize_one_possession(text)
    # "excluding close games", "non-blowout games": the games left out.
    text = _NEGATED_MARGIN_TERM.sub(_negated_margin, text)
    # "close games" and "blowouts" use the glossary's final-margin cutoffs.
    text = re.sub(r"\bclose\s+(wins|losses)\b", r"\1 by 5 or fewer", text)
    text = re.sub(r"\bclose\s+(win|loss)\b", r"\1 by 5 or fewer", text)
    text = re.sub(r"\bclose\s+games?\b", "games decided by 5 or fewer", text)
    # "biggest blowout(s)": the team's own blowout wins, ranked by margin.
    text = re.sub(
        r"\b(biggest|largest)\s+(\d{1,2}\s+)?blowout(s?)\b(?!\s+(?:wins?|loss(?:es)?|games?)\b)",
        lambda m: f"{m.group(1)} {m.group(2) or ''}win{m.group(3)} by 15+",
        text,
    )
    text = re.sub(r"\bblowout\s+(wins|losses|win|loss)\b", r"\1 by 15+", text)
    text = re.sub(r"\bblowouts?(?:\s+games?)?\b", "games decided by 15+", text)
    text = re.sub(r"\b(no|not)-(more|fewer|less)-than\b", r"\1 \2 than", text)
    text = re.sub(r"\bnever\s+(more|fewer|less|greater)\s+than\b", r"no \1 than", text)
    text = _HELD_TO_UNDER.sub(r"\1scoring under \2 points", text)
    text = _OPPONENTS_HELD_TO_UNDER.sub(r"\1opponents score under \2 points", text)
    text = _HELD_TO.sub(r"\1held to \2 or fewer points", text)
    text = _OPPONENTS_HELD_TO.sub(r"\1opponents score \2 or fewer points", text)
    text = _NAMED_HELD_TO.sub(_named_held_to, text)
    text = _HELD_TO_RATE.sub(r"\1shooting \2% or worse", text)
    # "when they force 15 turnovers", "15 forced turnovers": the opponent's
    # turnovers (they read as the team's own).
    text = _FORCED_TURNOVERS.sub(_forced_turnovers, text)
    text = re.sub(r"\b(\d+\+?)\s+forced\s+turnovers\b", r"\1 opponent turnovers", text)
    # "vs winning opponents", "above .500 opponents", "Western opponents": the
    # same groups as "... teams" (the opponents wording was ignored).
    text = _GROUP_OPPONENTS.sub(r"\1 teams", text)
    # "vs teams that scored 120", "against opponents who shoot 50%": the
    # opponent's line in those games ("allowed" stays unread).
    text = _OPPONENTS_THAT.sub(r"when opponents \1", text)
    # "teams that have a winning record": the .500 bar, like "teams with a
    # winning record".
    text = re.sub(
        r"\bteams\s+(?:that|who|which)\s+(?:have|had)\s+(?:a\s+)?winning\s+records?\b",
        "teams over .500",
        text,
    )
    text = re.sub(
        r"\bteams\s+(?:that|who|which)\s+(?:have|had)\s+(?:a\s+)?losing\s+records?\b",
        "teams under .500",
        text,
    )
    # "teams that are winning": winning teams.
    text = re.sub(
        r"\bteams\s+(?:that|who|which)\s+(?:are|were)\s+(winning|losing)\b(?!\s+teams)",
        r"\1 teams",
        text,
    )
    # "vs good / elite / bad defensive teams": the rating groups ("defensive"
    # read as a defensive-rating stat).
    text = re.sub(
        r"\b((?:vs\.?|versus|against|facing)\s+(?:the\s+)?"
        r"(?:top|best|elite|great|good|strong|bottom|worst|bad|poor|weak)"
        r"(?:[- ]?\d{1,2})?)\s+(defens|offens)ive\s+teams\b",
        r"\1 \2es",
        text,
    )
    # "vs contending / elite / weak teams": the glossary's names for them.
    text = re.sub(r"\bcontending\s+teams\b", "contenders", text)
    text = re.sub(r"\b(?:elite|great)\s+(?:teams|opponents)\b", "top teams", text)
    text = re.sub(r"\bstrong\s+(?:teams|opponents)\b", "good teams", text)
    text = re.sub(r"\b(?:weak|poor)\s+(?:teams|opponents)\b", "bad teams", text)
    text = re.sub(r"\b(western|eastern)\s+teams\b", r"\1 conference teams", text)
    # "vs .500 teams", "teams .500 or better", ".500 or worse teams": the
    # winning-teams bar, or the bar that includes .500.
    text = canonicalize_500_team_bars(text)
    text = re.sub(
        r"(?<!over\s)(?<!above\s)(?<!under\s)(?<!below\s)(?<![\w.])\.500\s+teams?\b",
        "winning teams",
        text,
    )
    # "wins over .500 teams": "over" is the preposition, the .500 bar.
    text = re.sub(
        r"\b(wins?|victor(?:y|ies))\s+over\s+\.500\s+teams?\b", r"\1 against winning teams", text
    )
    return re.sub(r"\b(over|above|under|below)\s+\.500\s+(teams?)\b", r"\2 \1 .500", text)


# "top 3 assist games", "best 5 rebounding games": the "games by <stat>" form.
# With a condition ("top 3 assist games with 20 points") the number was read
# as an assist bar (a league board), and "top 3 rebounding games with 20
# points" found nothing.
_RANKED_STAT_GAMES = re.compile(
    r"\b(?P<rank>top|best|highest|biggest|lowest|fewest|(?<!\bat\s)least|worst)\s+(?P<n>\d+)\s+"
    r"(?P<stat>scoring|points|rebounding|rebound|assists?|passing|steals?|blocks?|"
    r"shot[\s-]blocking|threes|three[\s-]point|3[\s-]?(?:point|pt))\s+games\b"
)
# Only with a single game condition later on: the bare league form ("top 5
# scoring games") has its own game board, and "with 2 steals and 2 blocks",
# "120 points allowed", "where / while ..." already read (or refuse) as written.
_RANKED_STAT_CONDITION = re.compile(
    r"(?<!\bteams\s)(?<!\bopponents\s)"
    r"\b(?:with|when|in\s+(?:games|\d+[\s-]+(?:point|rebound|assist|three)))\b"
)
_RANKED_STAT_KEEP = re.compile(
    r"\band\b|\ballowed\b|\bgiven\s+up\b|\bopponents?\b|\bopp\b|\bwhere\b|\bwhile\b"
    # An opponent bar ("against teams over .500 with 20 points") reads as written.
    r"|\.500\b|\b(?:winning|losing)\s+(?:teams|records?)\b"
)
_RANKED_STAT_WORDS = {
    "scoring": "points",
    "points": "points",
    "rebounding": "rebounds",
    "rebound": "rebounds",
    "passing": "assists",
    "shot blocking": "blocks",
    "shot-blocking": "blocks",
}


def _ranked_stat_games(match: re.Match) -> str:
    stat = match.group("stat")
    if stat.startswith(("three", "3")) or stat == "threes":
        word = "threes"
    elif stat.rstrip("s") in ("assist", "steal", "block"):
        word = stat.rstrip("s") + "s"
    else:
        word = _RANKED_STAT_WORDS[stat]
    # "biggest 3" / "highest 3": the row count reads after "top"; "fewest /
    # least / worst 3" after "lowest".
    rank = {"biggest": "top", "highest": "top", "fewest": "lowest", "least": "lowest"}.get(
        match.group("rank"), match.group("rank")
    )
    return f"{rank} {match.group('n')} games by {word}"


# "Lakers best 3 point games", "LeBron top three point games": no count, so
# the 3 is not a points bar (they ranked by points, or read points >= 3).
_UNCOUNTED_THREE_GAMES = re.compile(
    r"\b(?P<rank>top|best|highest|biggest|greatest)\s+"
    r"(?:three|3)[\s-]?(?:point|pt)(?:ers?)?\s+games\b(?!\s+by\b)"
)


def canonicalize_ranked_stat_games(text: str) -> str:
    match = _RANKED_STAT_GAMES.search(text)
    if not match:
        three = _UNCOUNTED_THREE_GAMES.search(text)
        if three and _names_subject(text[: three.start()]):
            return (
                text[: three.start()]
                + f"{three.group('rank')} games by threes"
                + text[three.end() :]
            )
        return text
    tail = text[match.end() :]
    # A named team after the ranking is an owner, not a stat or opponent.
    # The owner-frame reader consumes this form directly. Rewriting only its
    # ranking into "games by points" hides the owner from that reader and can
    # fall through to a two-team comparison when a condition is also present.
    from nbatools.commands.entity_resolution import TEAM_ALIASES

    for owner in re.finditer(r"\b(?:by|for|from|of|among)\s+(?:the\s+)?", tail):
        rest = tail[owner.end() :]
        if any(re.match(rf"{re.escape(alias)}\b", rest) for alias in TEAM_ALIASES):
            return text
    low = match.group("rank") in ("lowest", "fewest", "least", "worst")
    if low and match.group("stat") in ("scoring", "points"):
        # "lowest 3 scoring games" reads as written.
        return text
    if low:
        # "lowest 3 assist games": the 3 is the row count, not a 3-assist bar.
        if _RANKED_STAT_KEEP.search(tail):
            return text
    elif (
        _RANKED_STAT_KEEP.search(tail)
        or not (
            _RANKED_STAT_CONDITION.search(tail)
            # "LeBron top 3 three point games": "three point" read as points (or a
            # 3-point bar). With a subject named, the games by threes; the league
            # form ("top 5 three point games") keeps its earlier reading.
            or (_is_three_stat(match.group("stat")) and _names_subject(text[: match.start()]))
        )
    ):
        return text
    return text[: match.start()] + _ranked_stat_games(match) + tail


def _names_subject(text: str) -> bool:
    """A player or team is named ("LeBron", "the Lakers"), not just a lead-in
    ("show me the")."""
    from nbatools.commands._matchup_utils import detect_player, detect_team_in_text

    # "against the Celtics top 5 three point games": an opponent, not the
    # subject.
    subject = re.sub(
        r"\b(?:against|vs\.?|versus|over|at|@|in|facing|beat|beating)\s+(?:the\s+)?[a-z0-9.' ]+$",
        "",
        text.strip(),
    )
    return bool(subject) and bool(detect_player(subject) or detect_team_in_text(subject))


def _is_three_stat(stat: str) -> bool:
    return stat == "threes" or stat.startswith(("three", "3"))


def canonicalize_adjective_game_lists(text: str) -> str:
    # "30 point games with 10 assists" -> "games with 30 points and 10 assists":
    # the list form every condition reader handles. Only before another
    # number, so "30 point games with LeBron" keeps its teammate.
    m = _ADJECTIVE_GAMES_WITH.search(text)
    if m is None:
        # "30 point games shooting 50%", "30 point games on 50% shooting":
        # the rate keeps its own wording after the count.
        r = _ADJECTIVE_GAMES_RATE.search(text)
        if r is None:
            return text
        first = f"{r.group(1)}{r.group(2) or ''} {r.group(3)}s"
        return f"{text[: r.start()]}games {r.group('filler')}with {first} {text[r.end() :]}"
    first = f"{m.group(1)}{m.group(2) or ''} {m.group(3)}s"
    # "30 point games with 10 assists or 10 rebounds" groups the "or" under
    # the second clause. The condition list reads "or" loosest, so repeat
    # the first clause in each alternative: (30 and 10 ast) or (30 and 10 reb).
    rest = _ALTERNATIVE_COUNT.sub(lambda a: f"or {first} and {a.group(1)}", text[m.end() :])
    return f"{text[: m.start()]}games {m.group('filler')}with {first} and {rest}"


# "or 10 rebounds": an alternative stat count, never "or 2024-25".
_ALTERNATIVE_COUNT = re.compile(
    r"\bor\s+((?:at\s+least\s+|over\s+|more\s+than\s+|under\s+)?\d+\+?\s+"
    r"(?:points?|rebounds?|assists?|threes?|3s|steals?|blocks?|turnovers?)\b)"
)
_ADJECTIVE_GAMES_WITH = re.compile(
    r"\b(\d+)(\+)?[- ](point|rebound|assist|three|steal|block|turnover)\s+games?\s+"
    # "30 point games did LeBron have with 5+ threes", "... this season with":
    # a few words between, none of which starts another clause.
    r"(?P<filler>(?:(?!(?:with|without|w/|w/o|and|or|vs|versus|against|where|when|if|while)\b)"
    r"[\w.'\-]+\s+){0,5}?)"
    r"(?:with|where\s+(?:he|she|they)\s+(?:had|made|hit|grabbed|dished))\s+"
    # Only before a stat count: "with 2 players scoring 30" or "with 3 days
    # rest" are not stat bounds.
    r"(?=(?:at\s+least\s+|over\s+|more\s+than\s+)?\d+\+?(?:\s+or\s+(?:more|fewer|less))?\s+"
    r"(?:points?|pts|rebounds?|boards|assists?|dimes|threes?|3s|3pm|three[- ]pointers?"
    r"|steals?|blocks?|turnovers?|fouls?)\b)"
)

_ADJECTIVE_GAMES_RATE = re.compile(
    r"\b(\d+)(\+)?[- ](point|rebound|assist|three|steal|block|turnover)\s+games?\s+"
    r"(?P<filler>(?:(?!(?:with|without|w/|w/o|and|or|vs|versus|against|where|when|if|while"
    r"|shooting|on)\b)[\w.'\-]+\s+){0,5}?)"
    r"(?=(?:shooting|with|on)\s+(?:at\s+least\s+|over\s+|under\s+)?\d+(?:\.\d+)?\s*(?:%|percent)"
    r"|shooting\s+(?:at\s+least\s+|over\s+|under\s+))"
)


_PTS_WORD = r"(?:\s+(?:points?|pts))?"
# "by 10+", "by 10 or more points", "by at least 10", "by double digits":
# the final margin, which is the absolute team plus-minus. Each entry gives
# the bound's direction and how the number turns into an inclusive bound.
_MARGIN_BOUNDS = (
    (rf"(\d+)\s*\+{_PTS_WORD}", "min", 0),
    (rf"(\d+){_PTS_WORD}\s+or\s+more{_PTS_WORD}", "min", 0),
    (rf"at\s+least\s+(\d+){_PTS_WORD}", "min", 0),
    (rf"(?:more\s+than|over){_PTS_WORD}\s+(\d+){_PTS_WORD}", "min", 1),
    (rf"(\d+){_PTS_WORD}\s+or\s+(?:fewer|less){_PTS_WORD}", "max", 0),
    (rf"(?:at\s+most|no\s+more\s+than)\s+(\d+){_PTS_WORD}", "max", 0),
    (rf"(?:(?:fewer|less)\s+than|under){_PTS_WORD}\s+(\d+){_PTS_WORD}", "max", -1),
    (r"double[- ]digits?", "min", 10),
    (r"single[- ]digits?", "max", 9),
    (rf"(\d+){_PTS_WORD}\s*(?:to|-|–)\s*(\d+){_PTS_WORD}", "range", 0),
    (rf"between\s+(\d+){_PTS_WORD}\s+and\s+(\d+){_PTS_WORD}", "range", 0),
    (rf"exactly\s+(\d+){_PTS_WORD}", "exact", 0),
    # A bare number: "won by 1", "lost by 3" name that margin exactly, while
    # "won by 20", "beat them by 15" mean a blowout of at least that much.
    (rf"(\d+){_PTS_WORD}", "bare", 0),
)
# From 10 up a bare margin reads as "at least": "how many times did they win
# by 20" counts every 20+ win, not only the games decided by exactly 20.
_BARE_MARGIN_FLOOR = 10
_MARGIN_LEAD = (
    r"\b((?:winning|losing)\s+streaks?|won|wins?|winning|beat|beats|beaten|lost|loses|lose|losing|loss(?:es)?"
    r"|decided)\s+by\s+"
)
# "double-digit wins/losses". A number there ("30 point wins") stays a score:
# for a player it is their points, for a team it can be its own score.
_MARGIN_PREFIX = re.compile(r"\bdouble[- ]digit\s+(wins?|victor(?:y|ies)|loss(?:es)?|defeats?)\b")
# "winning by 10 at halftime", "within 5 in the last 5 minutes", "by 10 in
# the paint": not the final margin.
_MARGIN_NOT_FINAL = re.compile(
    r"\s+(?:at|by|after|in|through|going\s+into|entering)\s+(?:the\s+)?"
    r"(?:half(?:time)?\b(?!\s*(?:way|-way|of))|break\b|"
    r"(?:end\s+of\s+(?:the\s+)?)?(?:first|second|third|fourth|1st|2nd|3rd|4th)\s+"
    r"(?:quarter|half|period)\b(?!\s+of\s+the\s+season)|end\s+of\s+(?:the\s+)?"
    r"(?:quarter|half|regulation|period)\b|(?:\d+|one|two|three)\s+quarters?\b|"
    r"(?:last|final)\s+\w+\s+minutes?\b|clutch\b|paint\b)"
)
IN_GAME_LEAD_MARKER = "in-game lead"
_OPPOSITE_OUTCOME = {
    "won": "lost",
    "win": "lose",
    "wins": "loses",
    "winning": "losing",
    "beat": "lost",
    "beats": "loses",
    "lost": "won",
    "loses": "wins",
    "lose": "win",
    "losing": "winning",
}


_WIN_LEADS = re.compile(
    r"(?:winning\s+streaks?|won|wins?|winning|beat|beats|beaten|victor(?:y|ies))$"
)
_LOSS_LEADS = re.compile(r"(?:losing\s+streaks?|lost|loses|lose|losing|loss(?:es)?|defeats?)$")


def _margin_phrase(direction: str, value, lead: str = "") -> str:
    """The canonical bound: "won by" reads the winning margin (losses never
    match it), "lost by" the losing margin, "decided by" either."""
    stat = "game margin"
    if _WIN_LEADS.search(lead):
        stat = "win margin"
    elif _LOSS_LEADS.search(lead):
        stat = "loss margin"
    if direction == "min":
        return f"{value}+ {stat}"
    if direction == "exact":
        return f"between {value} and {value} {stat}"
    if direction == "range":
        low, high = value
        return f"between {low} and {high} {stat}"
    return f"{value} or fewer {stat}"


def _bound_phrase(tail: str, lead: str) -> str | None:
    for pattern, direction, adjust in _MARGIN_BOUNDS:
        bound = re.fullmatch(pattern, tail)
        if bound is None:
            continue
        if direction == "range":
            value = tuple(sorted(int(g) for g in bound.groups()))
        elif bound.groups():
            value = int(bound.group(1)) + adjust
        else:
            value = adjust
        if direction == "bare":
            direction = "min" if value >= _BARE_MARGIN_FLOOR else "exact"
        return _margin_phrase(direction, value, lead)
    return None


def canonicalize_margin_phrases(text: str) -> str:
    """Rewrite final-margin wording into a "game margin" bound.

    "Lakers games won by 10+ points" used to read as games where the Lakers
    scored 10 or more; "decided by 3 or fewer" refused. The margin is the
    absolute plus-minus of the team's game; "won by" and "lost by" read the
    winning or losing margin, so a record "when winning by double digits"
    counts wins only: "won by 10+" -> "won at 10+ win margin".
    """
    bounds = "|".join(f"(?:{pattern})" for pattern, _, _ in _MARGIN_BOUNDS)

    def by_phrase(m: re.Match) -> str:
        before, after = m.string[: m.start()], m.string[m.end() :]
        if re.search(r"\b(?:road|home|away|visiting)\s+teams?\s+$", before):
            # "road team won by 20" names a side, not the subject's games.
            return m.group(0)
        other_stat = re.match(rf"\s+(?:made\s+)?{_OPP_STAT_WORD}", after)
        if other_stat and detect_stat(other_stat.group(0)) != "pts":
            # Another stat ("won by 5 steals") is not a margin.
            return m.group(0)
        if _MARGIN_NOT_FINAL.match(after):
            # A lead at halftime or in a quarter: no period scores are
            # loaded, so mark it for the unsupported boundary.
            return f"{m.group(0)} {IN_GAME_LEAD_MARKER}"
        lead = m.group(1)
        phrase = _bound_phrase(m.group(2), lead)
        if phrase is None:
            return m.group(0)
        # "with" would read as a teammate ("with 3 ..."); "at" reads as
        # nothing else.
        word = "" if lead == "decided" else f"{lead} "
        return f"{word}at {phrase}"

    def opponent_by_phrase(m: re.Match) -> str:
        if _MARGIN_NOT_FINAL.match(m.string[m.end() :]):
            return f"{m.group(0)} {IN_GAME_LEAD_MARKER}"
        verb, opponent = m.group(1), m.group(2)
        lead = "lost" if verb.startswith(("lose", "lost", "losing")) else "beat"
        phrase = _bound_phrase(m.group(3), lead)
        if phrase is None:
            return m.group(0)
        return f"{verb} {opponent} at {phrase}"

    # "a win margin of 10+" says "won by 10+".
    text = re.sub(
        r"\b(?:with\s+)?(?:an?\s+)?(?:(win(?:ning)?)|los(?:s|ing))\s+margin\s+of\s+"
        r"(?=\d|at\s+(?:least|most)|more|over|under|fewer|less|double|single|between)",
        lambda m: "won by " if m.group(1) else "lost by ",
        text,
    )
    # "the opponent won by 10+" is the subject losing by 10+.
    text = re.sub(
        r"\b(?:the\s+)?(?:opponents?|opposing\s+teams?|other\s+team)\s+"
        r"(won|wins?|winning|beat|beats|lost|loses|lose|losing)\s+by\s+",
        lambda m: f"{_OPPOSITE_OUTCOME[m.group(1)]} by ",
        text,
    )
    # "Lakers losses to the Celtics", "Lakers defeats to Boston", "Lakers wins
    # over the Celtics": the named team's games against the other ("to"/"over"
    # read the other team as the subject, and "defeats" as wins).
    # With a margin after the opponent ("losses to the Celtics by 10 or
    # more", "games beaten by 10 by the Celtics") the verb form keeps it.
    opp = r"(?P<opp>(?:the\s+)?[a-z0-9][a-z0-9.'-]*(?:\s+[a-z][a-z0-9.'-]*){0,2}?)"
    margin_after = rf"\s+by\s+(?=(?:{bounds})(?:$|\s|[,.?!;]))"

    def named(team: str) -> str:
        # "76ers" resolves after "the" only.
        return f"the {team}" if team[0].isdigit() else team

    text = re.sub(
        rf"\b(?:losses|loss|defeats|defeat)\s+(?:to|against|at\s+the\s+hands\s+of)\s+{opp}"
        + margin_after,
        lambda m: f"lost to {named(m.group('opp'))} by ",
        text,
    )
    text = re.sub(
        rf"\b(?:wins|win|victories|victory)\s+(?:over|against)\s+{opp}" + margin_after,
        lambda m: f"beat {named(m.group('opp'))} by ",
        text,
    )
    text = re.sub(
        rf"\b(?P<games>games?)\s+beaten\s+by\s+{opp}" + margin_after,
        lambda m: f"{m.group('games')} lost to {named(m.group('opp'))} by ",
        text,
    )
    text = re.sub(
        rf"\b(?P<games>games?)\s+beaten\s+by\s+(?P<margin>(?:{bounds}))\s+by\s+{opp}"
        r"(?=$|\s|[,.?!;])",
        lambda m: f"{m.group('games')} lost to {named(m.group('opp'))} by {m.group('margin')}",
        text,
    )
    text = re.sub(
        r"\b(?:losses|loss|defeats|defeat)\s+(?:to|at\s+the\s+hands\s+of)\b", "losses against", text
    )
    # "wins over 120 points" / "over .500" keep the strict "over" ("76ers" is
    # a team, not a number).
    text = re.sub(
        r"\b(?:wins|win|victories|victory)\s+over\b(?!\s*\.?\d+(?![\da-z]))",
        "wins against",
        text,
    )
    text = re.sub(r"\bvictories\b", "wins", text)
    text = re.sub(r"\bvictory\s+(?=against\b)", "win ", text)
    # "Lakers games beaten by the Celtics (by 20)": the games they lost; a
    # number or margin word after "by" is the losing margin.
    text = re.sub(
        r"\b(games?)\s+beaten\s+by\s+(?=\d+(?![\da-z])|(?:at\s+(?:least|most)|more\s+than|less\s+than|"
        r"fewer\s+than|over|under|double|single|between|exactly)\b)",
        r"\1 lost by ",
        text,
    )
    # A number left here is a team ("76ers"): margins were read above.
    text = re.sub(r"\b(games?)\s+beaten\s+by\s+(?=(?:the\s+)?[a-z0-9])", r"\1 lost against ", text)
    # "were the Lakers beaten by the Celtics (by 20)": a loss, not a win.
    if re.search(r"\b(?:were|was|got|get|gets|been|be|being)\b", text):
        text = re.sub(rf"\bbeaten\s+by\s+(?=(?:{bounds})(?:$|\s|[,.?!;]))", "lost by ", text)
        text = re.sub(r"\bbeaten\s+by\s+(?=(?:the\s+)?[a-z0-9])", "lost to ", text)
    # "beat the Celtics by 20", "lost to Boston by 10 or more": the margin
    # follows the opponent.
    text = re.sub(
        r"\b(beat|beats|beaten|beating|defeat|defeats|defeated|defeating"
        r"|(?:lose|loses|lost|losing)\s+to)\s+"
        r"((?:the\s+)?[a-z0-9][a-z0-9.'-]*(?:\s+[a-z][a-z0-9.'-]*){0,2}?)\s+by\s+"
        rf"({bounds})(?=$|\s|[,.?!;])(?!\s*%)(?!\s+(?:made\s+)?{_OPP_STAT_WORD})",
        opponent_by_phrase,
        text,
    )
    text = re.sub(
        rf"{_MARGIN_LEAD}({bounds})(?=$|\s|[,.?!;])(?!\s*%)",
        by_phrase,
        text,
    )
    # "games within 5 points", "within 3": a close game either way.
    text = re.sub(
        r"\b(games?|decided)\s+within\s+(\d+)(?:\s+(?:points?|pts))?\b",
        lambda m: (
            f"{m.group(0)} {IN_GAME_LEAD_MARKER}"
            if _MARGIN_NOT_FINAL.match(m.string[m.end() :])
            else (
                f"{m.group(1) if m.group(1) != 'decided' else ''} at "
                f"{_margin_phrase('max', int(m.group(2)))}"
            ).strip()
        ),
        text,
    )

    return _MARGIN_PREFIX.sub(
        lambda m: f"{m.group(1)} at {_margin_phrase('min', 10, m.group(1))}", text
    )


# A last-N phrase introduced by one of these words names the time window the
# rest of the question is measured over ("30 point games in his last 10").
_WINDOW_PREPOSITION = (
    r"(?:in|over|during|across|within|through|throughout|of|from|for)\s+"
    r"(?:(?:his|her|their|its|the|my|your|them|those)\s+)?"
)
# Words that attach a condition to the games themselves ("last 10 games where
# he scored 30"), so the condition picks which games count toward N.
_QUALIFYING_CLAUSE = (
    r"\s+(?:where|when|whenever|with|in\s+which|that|which|scoring|shooting|"
    r"grabbing|dishing|recording|having|posting|putting\s+up|making|he|she|they|"
    r"the\s+\w+\s+(?:scored|had|made|won|lost))\b"
)
# A number written straight before a stat word and a game noun is a game
# threshold, not a count of games: "LeBron's last 30 point game", "last 10
# assist game", "Lakers last 130 point game", "last 30 point and 10 assist
# game". Without the noun the number stays a count ("last 10 pts", "last 10
# threes", "last 10 points per game"); "3 point" stays a count too ("last 3
# point games" was never a threes threshold).
_THRESHOLD_STAT_WORD = (
    r"(?:points?|pts?|pt|rebounds?|rebs?|boards?|assists?|asts?|dimes?|"
    r"steals?|stls?|blocks?|blks?|threes?(?![- ]?(?:points?|pt)\b)|3s|3pm|"
    r"three[- ]?pointers?|3[- ]?pointers?|turnovers?)\b"
)
_THRESHOLD_GAME_NOUN = r"(?:games?|performances?|outings?)\b"


def _stat_threshold_after_number(noun: str = _THRESHOLD_GAME_NOUN) -> str:
    return (
        r"(?<!\b3(?=\s*[- ]?\s*(?:points?|pts?|pt)\b))"
        rf"\+?\s*[- ]?\s*{_THRESHOLD_STAT_WORD}"
        rf"(?:[\s+-]+(?:\d+\+?|and|{_THRESHOLD_STAT_WORD}))*[\s-]+{noun}"
    )


_STAT_THRESHOLD_AFTER_NUMBER = _stat_threshold_after_number()
_LAST_N_GAMES = (
    r"\blast\s+\d+(?!\s+(?:seasons?|weeks?|days?|months?|minutes?))"
    rf"(?!\d|{_STAT_THRESHOLD_AFTER_NUMBER})"
    r"(?:\s+(?:games?|contests?|outings?))?\b"
)
# "LeBron's last 30 point game", "Jokic's last triple double", "when did
# LeBron last score 30": the single most recent game that meets it.
_SINGLE_GAME_NOUN = r"(?:game|performance|outing)\b(?!s)"
# "when did LeBron last score 30", "the last time Jokic had a triple double":
# a game condition follows within a few words ("when did the Lakers last make
# the playoffs" is a season question).
_LAST_TIME_CONDITION = (
    # Not a streak ("won 10 straight") or a count of games, seasons or picks
    # ("won 60 games", "missed 10 games", "a top 3 pick", "started 10-0").
    r"(?!.*\b(?:straight|in\s+a\s+row|consecutive|streaks?)\b)"
    r"(?=(?:\s+[\w.'-]+){0,5}?\s+(?:(?<![\d-])\d{1,3}(?![\d-])"
    r"(?!\s+(?:games?|seasons?|years?|picks?|times|wins|losses|straight)\b)"
    r"|(?:a\s+)?(?:triple|double)[- ]double"
    # "the last time the Lakers played (against) the Celtics", "when did they
    # last beat Boston": the most recent meeting.
    r"|(?:against|vs\.?|versus)\b))"
)
_LAST_SINGLE_QUALIFYING_GAME = (
    r"\b(?:last|latest|most\s+recent)\s+(?:"
    rf"\d+(?={_stat_threshold_after_number(_SINGLE_GAME_NOUN)})"
    r"|triple[- ]double\b(?!s)|double[- ]double\b(?!s)"
    # "the Lakers' last loss / win": the most recent one.
    r"|(?:win|victory|loss|defeat)\b(?![\s-]+(?:streak|percentage|pct|total)))"
    r"|\bwhen\s+(?:did|was|has|have)\b.*\blast\s+(?:scor\w*|had|have|record\w*|post\w*|"
    r"drop\w*|put\s+up|made|make|hit|grab\w*|dish\w*|got|get|"
    r"won|win|lost|lose|played|play|faced|face)\b"
    + _LAST_TIME_CONDITION
    # "the last time Jokic had a triple double", "last time LeBron scored 20".
    # "games since the last time he scored 40" is the span after it.
    + r"|(?<!since\s)(?<!since\sthe\s)\b(?:the\s+)?last\s+time\b(?!\s+out\b)"
    + _LAST_TIME_CONDITION
)
# "LeBron's first 30 point game", "first time Jokic had a triple double",
# "when did the Lakers first score 150": the earliest game that meets it.
_FIRST_SINGLE_QUALIFYING_GAME = (
    r"\b(?:first|earliest)\s+(?:"
    rf"\d+(?={_stat_threshold_after_number(_SINGLE_GAME_NOUN)})"
    r"|triple[- ]double\b(?!s)|double[- ]double\b(?!s)"
    r"|(?:win|victory|loss|defeat)\b(?![\s-]+(?:streak|percentage|pct|total)))"
    r"|\bwhen\s+(?:did|was|has|have)\b.*\bfirst\s+(?:scor\w*|had|have|record\w*|post\w*|"
    r"drop\w*|put\s+up|made|make|hit|grab\w*|dish\w*|got|get|"
    r"won|win|lost|lose|played|play|faced|face)\b"
    + _LAST_TIME_CONDITION
    + r"|\b(?:the\s+)?first\s+time\b"
    + _LAST_TIME_CONDITION
    + r"|\bfirst\s+game\s+(?:with|where|in\s+which)\b"
)
_POSSESSIVE_WINDOW = r"\bof\s+(?:the\s+)?(?:[\w.-]+\s+){0,2}[\w.-]+(?:'s|s'|')\s*$"
_STAT_PERFORMANCE_WORDS = (
    r"\b(?:triple[- ]doubles?|double[- ]doubles?)\b"
    r"|\b\d+\+?\s*[- ]?\s*(?:points?|pts?|rebounds?|rebs?|assists?|asts?|"
    r"steals?|blocks?|threes?|3s|3pm)\b"
)
_PERFORMANCE_WORDS = rf"\b(?:wins?|won|losses|lost)\b|{_STAT_PERFORMANCE_WORDS}"


_YES_NO_LEAD = r"(?:did|does|do|was|were|is|has|have|had)\b"
_LAST_SINGLE_GAME = (
    r"\b(?:his|her|their|its|the)?\s*(?:last|latest|most\s+recent)\s+"
    r"(?:game|night|outing|contest|time\s+out)\b|\blast\s+night\b"
)


_ORIGINAL_PLAYED_WINDOW = re.compile(
    r"\b(?P<preposition>within|among|of|in)\s+"
    r"(?P<owner>(?:(?!(?:within|among|of|in|against|vs|with)\b)[\w.'’\-]+\s+){0,4}?)last\s+"
    r"(?:(?P<n>\d+)\s+)?(?P<original>original\s+)?(?P<unit>games?|meetings?|matchups?)\b"
)
_QUALIFYING_PLAYED_WINDOW = re.compile(
    r"\blast\s+(?:(?P<n>\d+)\s+)?qualifying\s+(?P<unit>games?|meetings?|matchups?)\b"
)


def _original_participation_window(text: str) -> re.Match | None:
    match = _ORIGINAL_PLAYED_WINDOW.search(text)
    # Ordinary in-window availability remains legacy cohort context unless
    # the user explicitly says original. within/among/of name that window.
    if match and (match.group("preposition") != "in" or match.group("original")):
        return match
    return None


def explicit_qualifying_participation_window(text: str) -> bool:
    return bool(_QUALIFYING_PLAYED_WINDOW.search(text))


def original_participation_window_owner(text: str) -> str | None:
    """The explicitly named window owner, or None for the record subject."""
    match = _original_participation_window(text)
    if not match:
        return None
    owner = match.group("owner").strip()
    owner = re.sub(r"^the\s+", "", owner)
    owner = re.sub(r"(?:['’]s|['’])$", "", owner)
    return None if owner in {"", "their", "its"} else owner


def detect_last_n_scope(text: str, threshold_conditions: list[dict] | None = None) -> str:
    """Say whether a last-N phrase is a time window or a qualifying count.

    ``window``: "how many 30 point games in his last 10 games" takes the 10
    most recent games, then counts the ones that meet the condition.
    ``qualifying``: "his last 10 games where he scored 30" (and "last 10
    wins", "last 5 home games") keeps the games that meet the condition,
    then the 10 most recent of them. Context such as opponent, home/away,
    season and teammate availability always picks the sample first; only
    game results and stat conditions differ between the two. The explicit
    ``original_window`` played-pair record slice selects the candidate window
    before participation; it does not alter those legacy scopes.
    """
    # Availability remains cohort context for every legacy scope. Only an
    # explicit original-window reading of a complete played pair changes that
    # ordering; ordinary scalar and bare last-N readings retain their contract.
    from nbatools.commands._teammate_resolution import played_matchup_pair

    if re.search(r"\blast\b", text) and played_matchup_pair(text):
        if explicit_qualifying_participation_window(text):
            return "qualifying"
        if _original_participation_window(text):
            return "original_window"
    match = re.search(_LAST_N_GAMES, text)
    if not match:
        if re.match(_YES_NO_LEAD, text) and re.search(_LAST_SINGLE_GAME, text):
            # "did LeBron score 30 last game": that game, then the check (it
            # answered with his last 30-point game).
            return "window"
        return "qualifying"
    # Without a game result or stat condition both readings select the same
    # games, so equivalent phrasings keep one parse state.
    if not threshold_conditions and not re.search(_PERFORMANCE_WORDS, text):
        return "qualifying"
    after = text[match.end() :]
    outcome_unit = re.match(r"\s+(?:wins?|losses|loss)\b", after)
    if outcome_unit:
        # "his last 10 wins" is the sample. With another condition ("how many
        # of his last 10 wins did he score 30") it is counted inside those
        # wins; alone, the 10 most recent wins are the answer.
        rest = text[: match.start()] + " " + after[outcome_unit.end() :]
        other_condition = threshold_conditions or re.search(_STAT_PERFORMANCE_WORDS, rest)
        return "outcome_window" if other_condition else "qualifying"
    if re.match(_QUALIFYING_CLAUSE, after):
        return "qualifying"
    before = text[: match.start()]
    if re.search(rf"\b{_WINDOW_PREPOSITION}$", before):
        return "window"
    # "how many of LeBron's last 10 games ...", "of the Lakers' last 10 ...":
    # the possessive names whose window it is.
    if re.search(_POSSESSIVE_WINDOW, before):
        return "window"
    # "LeBron's last 10 games, how many 30 point games": the question about
    # the games comes after the window.
    if re.search(r"\bhow\s+many\b", after):
        return "window"
    # A condition stated before a bare last-N phrase ("LeBron 30 point games
    # last 10") is measured over that window.
    condition_starts = [
        text.find(condition["text"])
        for condition in threshold_conditions or []
        if condition.get("text") and condition["text"] in text
    ]
    condition_starts.extend(m.start() for m in re.finditer(_PERFORMANCE_WORDS, before))
    if condition_starts and min(condition_starts) < match.start():
        return "window"
    return "qualifying"


def last_n_reach_back_seasons(season: str, *, seasons_back: int = 1) -> dict:
    """Season kwargs letting a last-N window reach into the prior season.

    With no season named, "Warriors last 10 games" is the ten most recent
    games, even when the current season has only played a few. The window
    is still the N most recent games; the earlier season only fills it.
    """
    from nbatools.commands._seasons import EARLIEST_SEASON, int_to_season, season_to_int

    if season_to_int(season) <= season_to_int(EARLIEST_SEASON):
        return {}
    start = max(season_to_int(season) - seasons_back, season_to_int(EARLIEST_SEASON))
    return {
        "season": None,
        "start_season": int_to_season(start),
        "end_season": season,
    }


_CURRENT_SEASON_RANGE_END = re.compile(
    r"\b(?:to|through|thru|until|till)\s+(?:the\s+)?" + _CURRENT_SEASON_PHRASE
)


def names_current_season(text: str) -> bool:
    """True when the query pins the sample to the current season in words."""
    return bool(_CURRENT_SEASON_WORDS.search(text))


def season_span_ends_in_current_season(text: str) -> bool:
    return bool(_CURRENT_SEASON_RANGE_END.search(text))


def extract_last_n(text: str) -> int | None:
    # A singular explicit played-pair window is one meeting. Keep this
    # extension tied to the same scope reader; legacy implicit forms retain
    # their existing behavior rather than changing availability ordering.
    window = _original_participation_window(text) or _QUALIFYING_PLAYED_WINDOW.search(text)
    if window and not window.group("n") and window.group("unit") in {"game", "meeting", "matchup"}:
        from nbatools.commands._teammate_resolution import played_matchup_pair

        if played_matchup_pair(text):
            return 1
    # Fuzzy time words → fixed last-N values (glossary / spec §18.1)
    for term, last_n in FUZZY_LAST_N_TERMS.items():
        if re.search(rf"\b{re.escape(term)}\b", text):
            return last_n
    if re.search(_LAST_SINGLE_QUALIFYING_GAME, text):
        return 1

    not_span = r"(?!\s+(?:seasons?|years?|playoffs|postseasons?|weeks?|days?|months?))"
    not_threshold = rf"(?!\d|{_STAT_THRESHOLD_AFTER_NUMBER})\b"
    patterns = [
        r"\blast\s+(\d+)\s+games?\b",
        r"\bpast\s+(\d+)\s+games?\b",
        r"\brecent\s+(\d+)\s+games?\b",
        # "LeBron's 3 most recent 30 point games", "his latest 3 ...".
        r"\b(\d+)\s+most\s+recent\b",
        rf"\b(?:last|past|recent|latest)\s+(\d+){not_span}{not_threshold}",
    ]
    for pattern in patterns:
        m = re.search(pattern, text)
        if m:
            value = int(m.group(1))
            return value if value > 0 else None
    return None


STREAK_SPECIAL_PATTERNS = {
    "made_three": [
        r"\bconsecutive\s+games?\s+with\s+(?:a|an|at\s+least\s+one)?\s*(?:made\s+three|made\s+3|3pm|three-pointer|three pointer)\b",  # noqa: E501
        # "most consecutive games with a three": "a"/"at least one" makes a
        # bare "three" one made three, not a count of 3.
        r"\bgames?\s+(?:in\s+a\s+row\s+)?(?:with|making|hitting)\s+(?:a|at\s+least\s+one)\s+(?:three|3)(?:[- ]?pointers?)?\b(?![- ]?(?:point|pt)\b)",  # noqa: E501
        r"\blongest\s+streak\s+of\s+(?:a|an|at\s+least\s+one)?\s*(?:made\s+three|made\s+3|3pm|three-pointer|three pointer)\b",  # noqa: E501
    ],
    "triple_double": [
        r"\blongest\s+triple[- ]double\s+streak\b",
    ],
}


_STREAK_WORD = re.compile(r"\b(streaks?|straight|consecutive|in\s+a\s+row)\b")
# "current"/"active" asks for the streak alive at the latest game, not a
# season-scope word ("current season").
_CURRENT_STREAK = re.compile(r"\b(?:current|active|ongoing)\b(?!\s+season)")
# The streak length, never a game condition: "5 straight games with 30",
# "3 straight 30 point games", "5 games in a row", "a 3 game winning streak".
# Each match spans only the length words, so removing it keeps the condition.
_STREAK_LENGTH = re.compile(
    r"\b(\d+)\s+(?:straight|consecutive)\b"
    r"(?=\s+(?:[\w+-]+\s+){0,3}?(?:games?|(?:triple|double)[- ]doubles)\b)"
    r"|\b(\d+)\s+games?\s+in\s+a\s+row\b"
    r"|\b(\d+)\+?[- ]games?\b(?=\s+(?:[\w+-]+\s+){0,3}?streak)"
    # "winning streaks of 5 or more games", "streaks of at least 10 games"
    # The span stops before the noun so the condition after it stays readable.
    r"|(?:(?<=streak\s)|(?<=streaks\s))of\s+(?:at\s+least\s+)?(\d+)(?:\+|\s+or\s+(?:more|longer))?"
    r"(?=(?:\s+(?:straight|consecutive))?\s+(?:games?|(?:triple|double)[- ]doubles)\b)"
)


def _streak_length(normalized: str) -> tuple[int | None, str]:
    """The stated streak length and the text with the length words removed."""
    match = _STREAK_LENGTH.search(normalized)
    if match is None:
        return None, normalized
    length = int(next(group for group in match.groups() if group))
    return length, normalized[: match.start()] + " " + normalized[match.end() :]


# "how many games in a row have the Lakers won", "how many straight games has
# LeBron scored 20": the run alive now (present perfect), as "current" is.
_HOW_MANY_IN_A_ROW_NOW = re.compile(
    r"\bhow\s+many\b(?=.*\b(?:straight|consecutive|in\s+a\s+row)\b)(?=.*\b(?:have|has)\b)"
)


# "how many straight games has LeBron scored 25", "how many games in a row has
# Jokic had a triple double": the condition after the verb, the run alive
# now. ("how many straight 30 point games has LeBron had" names the games
# first and keeps its longest-run reading.)
_HOW_MANY_GAMES_HAS_NOW = re.compile(
    r"\bhow\s+many\s+(?:(?:straight|consecutive)\s+games|games\s+(?:straight|in\s+a\s+row))\s+"
    r"(?:has|have)\s+.+?\s+(?:scored|had|recorded|made|hit|dropped|put\s+up|grabbed|dished)\b"
)


# A closed or long span, or past tense: the longest run there, not the one
# alive now ("how many in a row have the Lakers won in 2024-25", "... did they
# have", "... all time").
_NOT_NOW = re.compile(
    r"\b(?:did|do|does)\b|\b(?:19|20)\d{2}\b|\b(?:last|previous|past)\s+(?:seasons?|years?)\b"
    r"|\b(?:career|all[- ]time|history|franchise|best|ever|since|longest|times)\b"
    r"|\bmost\b(?!\s+recent)"
)


def _with_streak_mode(request: dict | None, normalized: str) -> dict | None:
    if request is not None and (
        _CURRENT_STREAK.search(normalized)
        or (
            # Only a win or loss run: "how many straight 30 point games has
            # LeBron had" keeps its longest-run reading.
            request.get("special_condition") in {"wins", "losses"}
            and _HOW_MANY_IN_A_ROW_NOW.search(normalized)
            and not request.get("min_streak_length")
            and not _NOT_NOW.search(normalized)
        )
        or (
            _HOW_MANY_GAMES_HAS_NOW.search(normalized)
            and not request.get("min_streak_length")
            and not _NOT_NOW.search(normalized)
        )
    ):
        request = {**request, "current": True, "longest": False}
    return request


def extract_streak_request(text: str) -> dict | None:
    # Receives pre-normalized text from _build_parse_state; no per-detector
    # normalization needed.
    normalized = re.sub(r"[?.!,]+$", "", text)
    if not _STREAK_WORD.search(normalized):
        return None
    # A player's consecutive appearances are the existing played-game sample.
    # Canonicalize the unit only inside this reader; retain the original query
    # for subjects, other clauses, metadata and authorization.
    normalized = re.sub(r"\bappearances?\b", "games", normalized)
    # Several game conditions ("30 point 10 rebound games") go to the generic
    # reader first: the fixed patterns would keep only one of them.
    request = _generic_streak_request(normalized, compound_only=True)
    if request is None:
        request = _extract_streak_request_patterns(normalized)
        length, without_length = _streak_length(normalized)
        if request is not None and length and request.get("min_streak_length") is None:
            # A fixed pattern read the condition but not a length stated before
            # it ("3 consecutive 30 point games", "a 3 game 20 point streak").
            request = _extract_streak_request_patterns(without_length) or _generic_streak_request(
                normalized
            )
            if request is not None:
                request = {**request, "min_streak_length": length, "longest": False}
    if request is None:
        request = _generic_streak_request(normalized)
    return _with_streak_mode(request, normalized)


def _generic_streak_request(normalized: str, compound_only: bool = False) -> dict | None:
    """Read the streak's game condition with the occurrence-event parser.

    Covers wording the fixed patterns miss: "longest streak of games with 5+
    threes", "consecutive games with 10+ rebounds", "streak of 30 point 10
    rebound games", "consecutive double doubles".
    """
    from nbatools.commands._occurrence_route_utils import (
        _parse_single_threshold,
        extract_compound_occurrence_event,
        extract_occurrence_event,
    )

    request: dict = {
        "special_condition": None,
        "stat": None,
        "min_value": None,
        "max_value": None,
        "min_streak_length": None,
        "longest": bool(re.search(r"\b(?:longest|most\s+consecutive)\b", normalized)),
    }
    request["min_streak_length"], condition_text = _streak_length(normalized)
    if "in a row" in normalized and condition_text != normalized:
        condition_text += " games"

    compound = extract_compound_occurrence_event(condition_text)
    if compound and len(compound) >= 2:
        return {**request, "conditions": [dict(c) for c in compound]}
    if compound_only:
        return None
    # An upper bound alone ("games with under 20 points", "at most 2
    # turnovers") is read by the threshold parser; the event parser only
    # knows lower bounds.
    event = extract_occurrence_event(condition_text) or _parse_single_threshold(condition_text)
    if not event:
        return None
    if event.get("special_event") in ("triple_double", "double_double"):
        return {**request, "special_condition": event["special_event"]}
    if event.get("stat") and event["stat"] in STAT_ALIASES.values():
        return {
            **request,
            "stat": event["stat"],
            "min_value": event.get("min_value"),
            "max_value": event.get("max_value"),
        }
    return None


def _extract_streak_request_patterns(normalized: str) -> dict | None:

    for pattern in STREAK_SPECIAL_PATTERNS["triple_double"]:
        if re.search(pattern, normalized):
            return {
                "special_condition": "triple_double",
                "stat": None,
                "min_value": None,
                "max_value": None,
                "min_streak_length": None,
                "longest": True,
            }

    m = re.search(
        r"\b(\d+)\s+straight\s+games?\s+with\s+(?:a|an|at\s+least\s+one)?\s*(?:made\s+three|made\s+3|3pm|three-pointer|three pointer)\b",  # noqa: E501
        normalized,
    )
    if m:
        return {
            "special_condition": "made_three",
            "stat": None,
            "min_value": None,
            "max_value": None,
            "min_streak_length": int(m.group(1)),
            "longest": False,
        }

    for pattern in STREAK_SPECIAL_PATTERNS["made_three"]:
        if re.search(pattern, normalized):
            return {
                "special_condition": "made_three",
                "stat": None,
                "min_value": None,
                "max_value": None,
                "min_streak_length": None,
                "longest": True,
            }

    m = re.search(
        r"\b(\d+)\s+straight\s+games?\s+with\s+(\d+)\+\s+([a-z0-9 .%-]+?)(?=\s+(?:from|to|in|on|at|with|home|away|road|wins?|loss(?:es)?|summary|average|averages|record|for|during|playoff|playoffs|postseason|last|past|recent|form|split|over|under|between|and|or)\b|$)",  # noqa: E501
        normalized,
    )
    if m:
        stat = detect_stat(m.group(3))
        if stat:
            return {
                "special_condition": None,
                "stat": stat,
                "min_value": float(m.group(2)),
                "max_value": None,
                "min_streak_length": int(m.group(1)),
                "longest": False,
            }

    m = re.search(
        r"\blongest\s+streak\s+of\s+(\d+)(?:\+)?\s+([a-z0-9 .%-]+?)\s+games?\b",
        normalized,
    )
    if m:
        stat = detect_stat(m.group(2))
        if stat:
            return {
                "special_condition": None,
                "stat": stat,
                "min_value": float(m.group(1)),
                "max_value": None,
                "min_streak_length": None,
                "longest": True,
            }

    # `longest streak with (at least) N STAT` — e.g.
    # "Curry longest streak with at least 3 threes"
    # "longest Curry streak with at least 3 threes" (word-order variant)
    m = re.search(
        (
            r"\blongest\s+(?:[a-z .'\-]+\s+)?streak\s+with\s+"
            r"(?:at\s+least\s+)?(\d+)(?:\+)?\s+([a-z0-9 .%-]+?)(?=\s|$)"
        ),
        normalized,
    )
    if m:
        stat = detect_stat(m.group(2))
        if stat:
            return {
                "special_condition": None,
                "stat": stat,
                "min_value": float(m.group(1)),
                "max_value": None,
                "min_streak_length": None,
                "longest": True,
            }

    # `N+ STAT streak` or `current N+ STAT streak` — e.g.
    # "LeBron current 20+ point streak", "Jokic longest 30-point streak"
    m = re.search(
        r"\b(?:longest|current)?\s*(\d+)(?:\+)?[- ]([a-z0-9 .%-]+?)\s+streak\b",
        normalized,
    )
    if m:
        stat = detect_stat(m.group(2))
        if stat:
            longest = "longest" in normalized or "current" not in normalized
            return {
                "special_condition": None,
                "stat": stat,
                "min_value": float(m.group(1)),
                "max_value": None,
                "min_streak_length": None,
                "longest": longest,
            }

    # `consecutive N STAT games (longest)` — e.g.
    # "Jokic consecutive 30 point games longest"
    m = re.search(
        r"\bconsecutive\s+(\d+)(?:\+)?[- ]?([a-z0-9 .%-]+?)\s+games?\b",
        normalized,
    )
    if m:
        stat = detect_stat(m.group(2))
        if stat:
            longest = "longest" in normalized
            return {
                "special_condition": None,
                "stat": stat,
                "min_value": float(m.group(1)),
                "max_value": None,
                "min_streak_length": None,
                "longest": longest,
            }

    return None


TEAM_STREAK_SPECIAL_PATTERNS = {
    "wins": [
        r"\blongest\s+[a-z0-9 .&'\-]+\s+winning\s+streak\b",
        r"\blongest\s+winning\s+streak\b",
    ],
    "losses": [
        r"\blongest\s+[a-z0-9 .&'\-]+\s+losing\s+streak\b",
        r"\blongest\s+losing\s+streak\b",
    ],
}


_OUTCOME_STREAK = re.compile(r"\b(win(?:ning)?|los(?:ing|s))\s+streaks?\b")
# "streak of 120 point wins", "5 straight 10+ point losses", "wins in a row"
_OUTCOME_STREAK_OF = re.compile(
    r"\b(?:streak\s+of|straight|consecutive)\s+(?:[a-z0-9+-]+\s+){0,4}?(win|loss)(?:es|s)?\b"
    r"|\b(win|loss)(?:es|s)?\s+in\s+a\s+row\b"
    # "how many times did the Lakers win 5 straight", "lost 3 in a row"
    r"|\b(win|won|los)(?:e|t|ing)?\s+\d+\s+(?:games?\s+)?(?:straight|consecutive|in\s+a\s+row)\b"
    # "how many games in a row have the Lakers won", "how many straight have
    # the Celtics lost", "how many home games have the Lakers won in a row"
    r"|\bhow\s+many\s+(?!(?:playoff\s+|road\s+)?(?:seasons?|series|trips?|months?|years?|titles?|championships?)\b)(?:(?:home|road|away|playoff|postseason)\s+)?(?:games?\s+)?"
    r"(?:straight|consecutive|in\s+a\s+row)\s+(?:(?!(?:when|while|after|before|since|until|if|that|think)\b)[\w.'-]+\s+){0,6}?(won|win|lost|lose)\b"
    r"|\bhow\s+many\s+(?!(?:playoff\s+|road\s+)?(?:seasons?|series|trips?|months?|years?|titles?|championships?)\b)(?:(?:home|road|away|playoff|postseason)\s+)?(?:games?\s+)?"
    r"(?:(?!(?:when|while|after|before|since|until|if|that|think)\b)[\w.'-]+\s+){0,6}?(won|win|lost|lose)\s+(?:games?\s+)?"
    r"(?:straight|consecutive|in\s+a\s+row)\b"
)
# "streak of games without a loss" is unbeaten: the outcome is the other one.
_NOT_OUTCOME = re.compile(r"\b(?:without|no|zero)\s+(?:a\s+|any\s+)?(win|los)(?:s|ses|ing)?\b")
# "5 straight wins", "10 consecutive road wins", "3 wins in a row"
_OUTCOME_LENGTH = re.compile(
    r"\b(\d+)\s+(?:straight|consecutive)\s+(?:[a-z0-9+-]+\s+){0,4}?(?:win|loss)(?:es|s)?\b"
    r"|\b(\d+)\s+(?:wins|losses)\s+in\s+a\s+row\b"
    r"|\b(?:win|won|lose|lost|losing|winning)\s+(\d+)\s+(?:games?\s+)?"
    r"(?:straight|consecutive|in\s+a\s+row)\b"
)


def _streak_outcome(normalized: str) -> str | None:
    """ "wins" or "losses" for an outcome streak, else None."""
    negated = _NOT_OUTCOME.search(normalized)
    if negated:
        return "losses" if negated.group(1) == "win" else "wins"
    match = _OUTCOME_STREAK.search(normalized) or _OUTCOME_STREAK_OF.search(normalized)
    if match is None:
        return None
    word = next(group for group in match.groups() if group)
    return "wins" if word.startswith(("win", "won")) else "losses"


def _outcome_streak_length(normalized: str) -> int | None:
    length = _streak_length(normalized)[0]
    if length is None and (match := _OUTCOME_LENGTH.search(normalized)):
        length = int(next(group for group in match.groups() if group))
    return length


def extract_team_streak_request(text: str) -> dict | None:
    # Receives pre-normalized text from _build_parse_state; no per-detector
    # normalization needed.
    normalized = re.sub(r"[?.!,]+$", "", text)
    if not _STREAK_WORD.search(normalized):
        return None
    request = _with_opponent_stat_conditions(_team_streak_request_base(normalized), normalized)
    outcome = _streak_outcome(normalized)
    if request and outcome and request.get("stat") and not request.get("special_condition"):
        # "longest win streak with 30+ assists": every game is a win and
        # meets the bound; the stat reading had dropped the outcome.
        bound = {k: request.get(k) for k in ("stat", "min_value", "max_value")}
        length = request.get("min_streak_length") or _outcome_streak_length(normalized)
        request = {
            **request,
            "special_condition": outcome,
            "min_streak_length": length,
            "longest": _longest_unless_length(length, normalized),
            "stat": None,
            "min_value": None,
            "max_value": None,
            "conditions": [bound, *(request.get("conditions") or [])],
        }
    return _with_streak_mode(request, normalized)


def _longest_unless_length(length: int | None, normalized: str) -> bool:
    """A stated length without "longest" asks for every run that long.

    Plural "winning streaks" with no length and no "longest" lists them too.
    """
    if length is None and re.search(r"\bstreaks\b", normalized):
        return bool(re.search(r"\b(?:longest|most|best)\b", normalized))
    return length is None or bool(re.search(r"\blongest\b", normalized))


def _team_streak_request_base(normalized: str) -> dict | None:
    request = _extract_team_streak_request_patterns(normalized)
    if request is None and not _OUTCOME_STREAK.search(normalized):
        # One team stat condition ("120 point games", "games with 15+
        # threes"); the team finder takes a single stat bound.
        generic = _generic_streak_request(normalized)
        if generic and generic.get("stat") and not generic.get("conditions"):
            request = {**generic, "team_condition_only": True}
        elif generic is None and len(bounds := extract_threshold_conditions(normalized)) == 1:
            # "longest streak of games decided by 5 or fewer": a bound the
            # occurrence reader does not know (the final margin).
            request = {
                "special_condition": None,
                "stat": bounds[0]["stat"],
                "min_value": bounds[0]["min_value"],
                "max_value": bounds[0]["max_value"],
                "min_streak_length": _streak_length(normalized)[0],
                "longest": True,
                "team_condition_only": True,
            }
    if request is None and not _streak_outcome(normalized):
        # "Celtics longest streak holding opponents under 100": the only bound
        # is on the opponent; the own-stat readers above miss a bare number.
        opponent = extract_opponent_points_allowed_conditions(normalized)
        if len(opponent) == 1:
            request = {
                "special_condition": None,
                "stat": opponent[0]["stat"],
                "min_value": opponent[0]["min_value"],
                "max_value": opponent[0]["max_value"],
                "min_streak_length": _streak_length(normalized)[0],
                "longest": bool(re.search(r"\b(?:longest|most\s+consecutive)\b", normalized)),
                "team_condition_only": True,
            }
    if request is None and (outcome := _streak_outcome(normalized)):
        # "Lakers current winning streak", "Celtics winning streak at home",
        # "5 straight wins" (every run of 5 or more)
        length = _outcome_streak_length(normalized)
        longest = _longest_unless_length(length, normalized)
        if length is None and not longest and not _CURRENT_STREAK.search(normalized):
            # "Lakers winning streaks since 2024": every run, and one game is
            # not a streak.
            length = 2
        request = {
            "special_condition": outcome,
            "stat": None,
            "min_value": None,
            "max_value": None,
            "min_streak_length": length,
            "longest": longest,
        }
    return request


def _with_opponent_stat_conditions(request: dict | None, normalized: str) -> dict | None:
    """Read "allowing 15+ threes" on a team streak as the opponent's stat.

    The stat readers above see "15+ threes" as the team's own threes. An
    opponent bound on the same stat replaces that reading; any other
    opponent bound joins as an extra condition.
    """
    if request is None:
        return None
    # Points allowed too: "streak of games holding opponents under 100".
    opponent = extract_opponent_points_allowed_conditions(normalized)
    if not opponent and not request.get("special_condition"):
        return request
    request = dict(request)
    stat = request.get("stat")
    own_extra: list[dict] = []
    if request.get("special_condition"):
        # "longest win streak with 15+ threes", "winning streak scoring 120
        # or more while allowing under 110": the team's own bounds outside
        # the opponent phrases hold in every game of the streak.
        masked = list(normalized)
        for cond in opponent:
            masked[cond["start"] : cond["end"]] = " " * (cond["end"] - cond["start"])
        own_extra = [
            {"stat": c["stat"], "min_value": c.get("min_value"), "max_value": c.get("max_value")}
            for c in extract_threshold_conditions("".join(masked))
        ]
    if stat is not None:
        # "120 point games while allowing under 110": with the opponent
        # phrases blanked, an own-stat reading that survives is the primary
        # bound, whatever it read before ("scoring 120 or more while
        # allowing 15+ threes" first read the threes as the team's own).
        masked = list(normalized)
        for cond in opponent:
            masked[cond["start"] : cond["end"]] = " " * (cond["end"] - cond["start"])
        own = _team_streak_request_base("".join(masked))
        if own is not None and own.get("stat") is not None:
            request["stat"] = own["stat"]
            request["min_value"] = own.get("min_value")
            request["max_value"] = own.get("max_value")
            stat = None
    extra = []
    for cond in opponent:
        if not request.get("special_condition") and cond["stat"] == stat:
            # The opponent bound is already the streak's primary condition.
            continue
        if (
            not request.get("special_condition")
            and stat is not None
            and cond["stat"] == f"opponent_{stat}"
        ):
            request["stat"] = cond["stat"]
            request["min_value"] = cond["min_value"]
            request["max_value"] = cond["max_value"]
            stat = None
            continue
        extra.append(
            {
                "stat": cond["stat"],
                "min_value": cond["min_value"],
                "max_value": cond["max_value"],
            }
        )
    extra = own_extra + extra
    if extra:
        request["conditions"] = [*(request.get("conditions") or []), *extra]
    return request


def _extract_team_streak_request_patterns(normalized: str) -> dict | None:

    m = re.search(
        r"\b(?:[a-z0-9 .&'\-]+?)\s+(\d+)\s+straight\s+games?\s+scoring\s+(\d+)\+(?:\s+(?:points?|pts))?(?=\s|$)",  # noqa: E501
        normalized,
    )
    if m:
        return {
            "special_condition": None,
            "stat": "pts",
            "min_value": float(m.group(2)),
            "max_value": None,
            "min_streak_length": int(m.group(1)),
            "longest": False,
        }

    for pattern in TEAM_STREAK_SPECIAL_PATTERNS["wins"]:
        if re.search(pattern, normalized):
            return {
                "special_condition": "wins",
                "stat": None,
                "min_value": None,
                "max_value": None,
                "min_streak_length": None,
                "longest": True,
            }

    for pattern in TEAM_STREAK_SPECIAL_PATTERNS["losses"]:
        if re.search(pattern, normalized):
            return {
                "special_condition": "losses",
                "stat": None,
                "min_value": None,
                "max_value": None,
                "min_streak_length": None,
                "longest": True,
            }

    m = re.search(
        r"\b(\d+)\s+straight\s+games?\s+scoring\s+(\d+)\+(?:\s+(?:points?|pts))?(?=\s|$)",
        normalized,
    )
    if m:
        return {
            "special_condition": None,
            "stat": "pts",
            "min_value": float(m.group(2)),
            "max_value": None,
            "min_streak_length": int(m.group(1)),
            "longest": False,
        }

    m = re.search(
        r"\b(\d+)\s+straight\s+games?\s+with\s+(\d+)\+\s+(?:points?|pts)\b",
        normalized,
    )
    if m:
        return {
            "special_condition": None,
            "stat": "pts",
            "min_value": float(m.group(2)),
            "max_value": None,
            "min_streak_length": int(m.group(1)),
            "longest": False,
        }

    m = re.search(
        r"\b([a-z0-9 .&'\-]+?)\s+consecutive\s+games?\s+with\s+(\d+)\+\s+(points?|pts|threes|3pm|rebounds?|reb|assists?|ast)\b",  # noqa: E501
        normalized,
    )
    if m:
        stat_text = m.group(3)
        stat = detect_stat(stat_text)
        if stat:
            return {
                "special_condition": None,
                "stat": stat,
                "min_value": float(m.group(2)),
                "max_value": None,
                "min_streak_length": None,
                "longest": True,
            }

    m = re.search(
        r"\blongest\s+[a-z0-9 .&'\-]+\s+streak\s+with\s+(\d+)\+\s+(points?|pts|threes|3pm|rebounds?|reb|assists?|ast)\b",  # noqa: E501
        normalized,
    )
    if m:
        stat_text = m.group(2)
        stat = detect_stat(stat_text)
        if stat:
            return {
                "special_condition": None,
                "stat": stat,
                "min_value": float(m.group(1)),
                "max_value": None,
                "min_streak_length": None,
                "longest": True,
            }

    return None


def detect_stat(text: str) -> str | None:
    # Word-boundary match so short codes like "ast" do not falsely match
    # substrings in words like "last" — the pre-fix behavior of `key in text`
    # caused `top scorers last 10 games` to resolve stat to 'ast'.
    for key in sorted(STAT_ALIASES.keys(), key=len, reverse=True):
        if re.search(rf"(?<!\w){re.escape(key)}(?!\w)", text):
            return STAT_ALIASES[key]
    return None


def detect_player_summary_stat_context(text: str) -> str | None:
    """Detect narrow stat-context phrases that should not imply thresholds."""
    if re.search(r"\bfrom\s+(?:three|3)\b", text):
        return "fg3m"
    return None


_OPPONENT_QUALITY_PREFIX_PATTERN = (
    r"(?:against|vs\.?|versus)\s+(?:the\s+)?"
    r"(?:(?:east|west|eastern|western)(?:\s+conference)?\s+"
    r"|(?:atlantic|central|southeast|northwest|pacific|southwest|midwest)\s+division\s+)?"
)

_PLAYOFF_TEAM_OPPONENT_QUALITY_PATTERNS = [
    rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}(?:playoff|postseason)\s+teams\b",
    r"\b(?:against|vs\.?|versus|playing|facing|beating|beat|beats|beaten|over)\s+(?:the\s+)?(?:teams?|opponents?)\s+(?:that|which|who)\s+(?:made|make|qualified\s+for|qualify\s+for)\s+(?:the\s+)?(?:playoffs|postseason)\b",
    rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}playoff\s+qualifiers\b",
]

_NON_PLAYOFF_TEAM_OPPONENT_QUALITY_PATTERNS = [
    rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}(?:non[- ]playoff|non[- ]postseason)\s+teams\b",
    r"\b(?:against|vs\.?|versus|playing|facing|beating|beat|beats|beaten|over)\s+(?:the\s+)?(?:teams?|opponents?)\s+(?:that|which|who)\s+(?:missed|miss)\s+(?:the\s+)?(?:playoffs|postseason)\b",
]


def detects_playoff_team_opponent_quality(text: str) -> bool:
    return any(
        re.search(pattern, text)
        for pattern in (
            *_PLAYOFF_TEAM_OPPONENT_QUALITY_PATTERNS,
            *_NON_PLAYOFF_TEAM_OPPONENT_QUALITY_PATTERNS,
        )
    )


def _has_explicit_playoff_competition_context(text: str) -> bool:
    patterns = [
        r"\b(?:in|during)\s+(?:the\s+)?(?:playoffs|postseason)\b",
        r"\b(?:playoff|postseason)\s+(?:record|history|games?|series|summary|leaders?|leaderboard|appearances?)\b",
        r"\b(?:record|games?|summary|leaders?|leaderboard)\s+(?:in|during|for)\s+(?:the\s+)?(?:playoffs|postseason)\b",
    ]
    return any(re.search(pattern, text) for pattern in patterns)


def detect_season_type(text: str) -> str:
    if re.search(r"\b(playoff|playoffs|postseasons?)\b", text):
        if detects_playoff_team_opponent_quality(
            text
        ) and not _has_explicit_playoff_competition_context(text):
            return "Regular Season"
        return "Playoffs"
    return "Regular Season"


def default_season_for_context(season_type: str) -> str:
    from nbatools.commands._seasons import default_end_season

    return default_end_season(season_type)


# "by month", "month by month", "monthly", "each month", "split by month".
# "this month" / "last month" are date windows, not splits.
_MONTH_SPLIT_RE = re.compile(
    r"\b(?:by|per|each|every|in\s+each|for\s+each)\s+(?:calendar\s+)?month\b"
    r"|\bmonth[\s-]+(?:by|to)[\s-]+month\b|\bmonthly\b"
    r"|\bmonth(?:ly)?\s+splits?\b|\bsplits?\s+by\s+month\b"
)
# "best month", "worst month", "best scoring month", "best 3 point shooting
# month": the adjective names the stat when the question names none.
_MONTH_RANK_STATS = {
    "scoring": "pts",
    "rebounding": "reb",
    "passing": "ast",
    "shooting": "fg_pct",
}
_MONTH_RANK_RE = re.compile(
    r"\b(?P<word>best|worst|top|greatest|highest|lowest|biggest)\s+"
    r"(?:(?P<kind>3[\s-]?(?:point|pt)|three[\s-]?(?:point|pt)|free[\s-]?throw)\s+)?"
    r"(?:(?P<adj>scoring|shooting|rebounding|passing)\s+)?months?\b"
)
_WHICH_MONTH_RE = re.compile(r"\b(?:which|what)\s+month\b")
_FEWEST_RE = re.compile(r"\b(?:fewest|least|lowest|worst|fewer|minimum)\b")


def detect_month_rank(text: str) -> dict | None:
    """ "best month for LeBron" -> {"order": "desc", "stat": None}.

    ``stat`` is what the wording itself names ("scoring" is points, "3 point
    shooting" is three-point percentage); None leaves it to the question's
    stat or the route default. "which month did he score the most" ranks by
    the named stat; "which month" with no stat is not a ranking.
    """
    match = _MONTH_RANK_RE.search(text)
    if match:
        word, kind, adj = match.group("word"), match.group("kind"), match.group("adj")
        if word in ("highest", "lowest", "biggest") and not adj:
            return None
        if kind and adj != "shooting":
            return None
        stat = _MONTH_RANK_STATS.get(adj) if adj else None
        if kind and adj == "shooting":
            stat = "ft_pct" if kind.startswith("free") else "fg3_pct"
        order = "asc" if word in ("worst", "lowest") else "desc"
        # The "3" of "3 point shooting" is not a points bound.
        span = match.span() if kind else None
        return {"order": order, "stat": stat, "span": span}
    if _WHICH_MONTH_RE.search(text):
        order = "asc" if _FEWEST_RE.search(text) else "desc"
        return {"order": order, "stat": None, "needs_stat": True, "span": None}
    return None


def detect_split_type(text: str) -> str | None:
    if re.search(
        r"\bhome\s+(?:vs\.?|versus|and|&|or)\s+(?:away|road)\b|\bhome\s*[/-]?\s*(?:away|road)\b"
        r"|\b(?:away|road)\s+(?:vs\.?|versus|and|&|or)\s+home\b|\b(?:away|road)\s*[/-]?\s*home\b"
        r"|\bat\s+home\s+(?:vs\.?|versus|and|&|or)\s+on\s+the\s+road\b"
        r"|\bon\s+the\s+road\s+(?:vs\.?|versus|and|&|or)\s+at\s+home\b",
        text,
    ):
        return "home_away"
    if _MONTH_SPLIT_RE.search(text) or detect_month_rank(text):
        return "month"
    if re.search(
        r"\bwins?\s+(?:vs\.?|versus)\s+loss(?:es)?\b|\bwins?\s+loss(?:es)?\b|\bwins_losses\b|\bin\s+wins\s+(?:and|&)\s+loss(?:es)?\b"
        # "wins and losses split", "split by wins and losses", "win/loss splits"
        r"|\bwins?\s*(?:and|&|/|-)\s*loss(?:es)?\s+splits?\b"
        r"|\b(?:split|splits|broken\s+down)\s+by\s+wins?\s+(?:and|&|or|vs\.?)\s+loss(?:es)?\b",
        text,
    ):
        return "wins_losses"
    # "Lakers record by opponent", "LeBron averages vs each team": one row per
    # opponent (it gave the whole sample).
    if re.search(
        # Not "by opponent points" (a ranking by the opponent's stat).
        r"(?<!\ballowed\s)\b(?:by|per)\s+opponents?\b(?=\s*$|\s*[,?.]|\s+(?:since|this|last|in|from|during"
        r"|vs\.?|versus|against|at|on|over|with|when|and|split|splits|breakdown)\b)"
        r"|\bopponent[\s-]+(?:by[\s-]+opponent|splits?)\b"
        r"|\b(?:vs\.?|versus|against)\s+(?:each|every)\s+(?:team|opponent)\b",
        text,
    ):
        return "opponent"
    return None


_PERCENTAGE_THRESHOLD_STATS = {"fg_pct", "fg3_pct", "ft_pct", "efg_pct", "ts_pct"}


def _normalize_threshold_value(value_text: str, stat: str) -> float:
    value = float(value_text)
    if stat in _PERCENTAGE_THRESHOLD_STATS and value > 1:
        return value / 100
    return value


def _threshold_bounds(
    value_text: str,
    stat: str,
    mode: str,
    epsilon: float,
) -> tuple[float | None, float | None]:
    value = _normalize_threshold_value(value_text, stat)
    if mode == "eq":
        return value, value
    if mode == "min":
        return value + epsilon, None
    return None, value - epsilon


def _parse_threshold_match(
    value_text: str, stat_text: str, mode: str, epsilon: float
) -> tuple[str, float | None, float | None]:
    stat = detect_stat(stat_text)
    if stat is None:
        raise ValueError(f"Unsupported stat phrase: {stat_text}")
    min_value, max_value = _threshold_bounds(value_text, stat, mode, epsilon)
    return stat, min_value, max_value


def _shooting_percentage_stat_for_context(match_text: str) -> str:
    if re.search(
        r"\b(?:from\s+)?(?:three|3|deep|threes|3s|three[\s-]pointers?|3[\s-]pointers?)\b"
        r"|\bthe\s+arc\b|\b(?:3|three)[\s-]?pt\b",
        match_text,
    ):
        return "fg3_pct"
    if re.search(r"\b(?:free\s+throws?|from\s+the\s+line)\b", match_text):
        return "ft_pct"
    return "fg_pct"


# "free throw shooting 90%", "3-point shooting 40%": the rate the word names.
# "true shooting" and "effective shooting" read TS% and eFG%.
_SHOOTING_MODIFIER = re.compile(
    r"\b(?P<ft>free[\s-]throw)\s*$|\b(?P<three>three|3)[\s-]?(?:point|pt)\s*$"
    r"|\b(?P<other>true|effective|ts|efg)\s*$"
)


def _rate_word_stat(match_text: str) -> str | None:
    if re.search(r"\b(?:true\s+shooting|ts)\b", match_text):
        return "ts_pct"
    if re.search(r"\b(?:effective\s+(?:field[\s-]goal\s+)?shooting|efg)\b", match_text):
        return "efg_pct"
    return None


def _extract_shooting_percentage_conditions(text: str) -> list[dict]:
    """Infer shooting percentage thresholds from clear shooting contexts only."""
    _NUM = r"(\d+(?:\.\d+)?|\.\d+)(?:\s*(?:%|percent))?"
    operator = r"(over|above|at\s+least|under|below|less\s+than|at\s+most|no\s+more\s+than)"
    _AREA = (
        r"(?:\s+(?:from\s+(?:the\s+)?(?:field|floor|threes?|3s?|deep|line|beyond\s+the\s+arc)"
        r"|beyond\s+the\s+arc"
        r"|on\s+(?:threes|3s|three[\s-]pointers|3[\s-]pointers|free\s+throws)))"
    )
    _FROM = rf"{_AREA}?(?!\s+(?:from|on|beyond)\b)"
    _TAIL = r"(?:\s+or\s+(better|more|higher|above|worse|less|lower|below))?"
    _RATE = r"(\d+(?:\.\d+)?|\.\d+)\s*(?:%|percent)"
    # "40% three point shooting", "60% true shooting", "55% efg".
    _SHOT = (
        r"(?:(?:(?:three|3)[\s-]?(?:point|pt)\s+|free[\s-]throw\s+|true\s+"
        r"|effective\s+(?:field[\s-]goal\s+)?)?shooting|ts|efg)\b"
    )
    patterns = [
        rf"\b(?:shoots?|shooting|shot)\s+{operator}\s+{_NUM}{_FROM}\b",
        rf"\b(?:from\s+(?:the\s+)?(?:field|floor|three|3))\s+{operator}\s+{_NUM}\b",
        rf"\b(?:free\s+throws?|from\s+the\s+line)\s+{operator}\s+{_NUM}\b",
        # "when they shoot 50 percent", "shooting 50% or better": a bare
        # percentage is a floor, "or worse" a ceiling. The sign is required,
        # so "shot 10 threes" stays a count.
        rf"\b(?:shoots?|shooting|shot)()\s+(\d+(?:\.\d+)?|\.\d+)\s*(?:%|percent)"
        rf"(?:\s+or\s+(better|more|higher|above|worse|less|lower|below))?{_FROM}(?!\w)",
        # "on 50% shooting", "50% shooting games": a floor. After a bound word
        # ("under 40% shooting", "held them to 40% shooting") it is read
        # elsewhere.
        # "allow 45% shooting" and "opponents at 45%" are the opponent's.
        # "50% shooting from three", "40% three point shooting" name the rate.
        r"(?<!under )(?<!over )(?<!below )(?<!above )(?<!than )(?<!least )(?<!most )"
        r"(?<!to )(?<!at )(?<!allow )(?<!allows )(?<!allowed )(?<!allowing )(?<!up )"
        r"(?<![\w.])()(\d+(?:\.\d+)?)\s*(?:%|percent)\s+"
        rf"{_SHOT}()"
        rf"{_AREA}?(?!\s+or\b)(?!\s+(?:from|on|beyond)\b)",
        # "under 40% shooting", "at least 50% three point shooting": the bound
        # word comes first. "allow under 45% shooting" is the opponent's and
        # "held to under 40% shooting" is read elsewhere.
        r"(?<!allow )(?<!allows )(?<!allowed )(?<!allowing )(?<!to )"
        rf"\b{operator}\s+{_RATE}\s+"
        rf"{_SHOT}"
        rf"{_AREA}?(?!\s+or\b)(?!\s+(?:from|on|beyond)\b)",
        # "with ts 60%", "fg 50% or better": the rate's own abbreviation.
        # "6 ft 50%" is a height, not a rate.
        rf"(?<!\d)(?<!\d\s)\b(?:ts|efg|fg|ft|3p|3pt)\s*%?\s+(?:of\s+)?(?:{operator}\s+)?{_RATE}{_TAIL}(?!\w)",
        # "shooting 50% from the field and 40% from three": a joined rate
        # names its own area.
        rf"\band\s+(){_RATE}{_TAIL}{_AREA}(?!\s+(?:from|on|beyond)\b)(?!\w)",
    ]
    # "shooting between 40 and 50 percent", "between 40% and 50% shooting":
    # both bounds, inclusive.
    ranges = [
        rf"\b(?:shoots?|shooting|shot)\s+between\s+(\d+(?:\.\d+)?)\s*(?:%|percent)?\s+and\s+"
        rf"{_RATE}{_FROM}(?!\w)",
        r"(?<!allow )(?<!allows )(?<!allowed )(?<!allowing )(?<!to )"
        rf"\bbetween\s+(\d+(?:\.\d+)?)\s*(?:%|percent)?\s+and\s+{_RATE}\s+"
        rf"{_SHOT}"
        rf"{_AREA}?(?!\s+or\b)(?!\s+(?:from|on|beyond)\b)",
    ]
    abbreviation = re.compile(r"(ts|efg|fg|ft|3pt|3p)\b")
    abbreviated = {"ts": "ts_pct", "efg": "efg_pct", "fg": "fg_pct", "ft": "ft_pct"}

    matches = []
    for pattern in ranges:
        for m in re.finditer(pattern, text):
            if any(m.start() < e["end"] and e["start"] < m.end() for e in matches):
                continue
            stat = _rate_word_stat(m.group(0)) or _shooting_percentage_stat_for_context(m.group(0))
            modifier = _SHOOTING_MODIFIER.search(text[: m.start()])
            if modifier and not modifier.group("other"):
                stat = "ft_pct" if modifier.group("ft") else "fg3_pct"
            elif modifier:
                stat = "ts_pct" if modifier.group("other") in {"true", "ts"} else "efg_pct"
            low, high = sorted(
                (
                    _normalize_threshold_value(m.group(1), stat),
                    _normalize_threshold_value(m.group(2), stat),
                )
            )
            matches.append(
                {
                    "start": m.start(),
                    "end": m.end(),
                    "stat": stat,
                    "min_value": low,
                    "max_value": high,
                    "text": m.group(0),
                }
            )
    for index, pattern in enumerate(patterns):
        for m in re.finditer(pattern, text):
            if any(m.start() < e["end"] and e["start"] < m.end() for e in matches):
                continue
            if index == len(patterns) - 1 and not any(e["end"] <= m.start() for e in matches):
                # A joined rate needs a shooting rate before it.
                continue
            op = m.group(1)
            value_text = m.group(2)
            if not op:
                tail = m.group(3)
                op = "at most" if tail in {"worse", "less", "lower", "below"} else "at least"
            op = " ".join(op.split())
            mode = "min" if op in {"over", "above", "at least"} else "max"
            epsilon = 0.0 if op in {"at least", "at most", "no more than"} else 0.0001
            stat = _shooting_percentage_stat_for_context(m.group(0))
            modifier = _SHOOTING_MODIFIER.search(text[: m.start()])
            short = abbreviation.match(m.group(0)) if index == len(patterns) - 2 else None
            if short:
                stat = abbreviated.get(short.group(1), "fg3_pct")
            elif word := _rate_word_stat(m.group(0)):
                stat = word
            elif modifier:
                if modifier.group("other"):
                    stat = "ts_pct" if modifier.group("other") in {"true", "ts"} else "efg_pct"
                else:
                    stat = "ft_pct" if modifier.group("ft") else "fg3_pct"
            min_value, max_value = _threshold_bounds(value_text, stat, mode, epsilon)
            matches.append(
                {
                    "start": m.start(),
                    "end": m.end(),
                    "stat": stat,
                    "min_value": min_value,
                    "max_value": max_value,
                    "text": m.group(0),
                }
            )
    return matches


_JOINED_STAT_THRESHOLD_RE = re.compile(
    rf"\s*(?:,\s*)?(?:and\s+)?(\d{{1,3}})(?!\d)(?:\s*\+)?\s+{STAT_PATTERN}\b"
)


def _joined_stat_thresholds(text: str, end: int) -> list[dict]:
    """Thresholds joined onto a scoring verb: "scoring 30 points and 5 assists".

    The verb carries over to each joined "N <stat>", so the bare "5 assists"
    is a 5+ assists condition rather than leftover text.
    """
    joined = []
    while True:
        m = _JOINED_STAT_THRESHOLD_RE.match(text, end)
        if not m or m.start(1) == m.start():
            break
        stat = detect_stat(m.group(2)) or "pts"
        joined.append(
            {
                "start": m.start(1),
                "end": m.end(),
                "stat": stat,
                "min_value": _normalize_threshold_value(m.group(1), stat),
                "max_value": None,
                "text": text[m.start(1) : m.end()],
            }
        )
        end = m.end()
    return joined


def _verb_upper_bound(text: str, m: re.Match, stat: str) -> dict | None:
    """Read "scoring 110 or fewer (points)" as a maximum, not 110+.

    The verb patterns stop at the number, so the trailing "or fewer" was
    left to a second, max-only reading and the two together kept only
    games with exactly that number.
    """
    if "+" in m.group(0):
        return None
    tail = re.compile(rf"\s+or\s+(?:fewer|less)\b(?!\s+than)(?:\s+{STAT_PATTERN}\b)?").match(
        text, m.end()
    )
    if not tail:
        return None
    if (tail.lastindex or 0) >= 1 and tail.group(1):
        stat = detect_stat(tail.group(1)) or stat
    return {
        "start": m.start(),
        "end": tail.end(),
        "stat": stat,
        "min_value": None,
        "max_value": _normalize_threshold_value(m.group(1), stat),
        "text": text[m.start() : tail.end()],
    }


_OR_FEWER_PHRASE = re.compile(r"\bor\s+(?:fewer|less)\b(?!\s+than)")
_COUNT_OR_FEWER = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s+or\s+(?:fewer|less)\b(?!\s+than)")
_UPPER_BOUND_TEXT = re.compile(
    r"\b(?:or\s+(?:fewer|less)|at\s+most|no\s+more\s+than|max(?:imum)?)\b"
)
# "won by 5 or fewer", "games decided by 3 points or less": a margin, not the
# team's own points.
_MARGIN_BEFORE = re.compile(
    r"\b(?:decided|won|wins?|winning|lost|loses|lose|losing|beat|beats|beaten|margin(?:\s+of)?)"
    r"\s+(?:by\s+)?$"
)


def upper_bound_boundary(text: str, conditions: list[dict], route_kwargs: dict) -> str | None:
    """Refuse an inclusive upper bound the parse or the route did not apply.

    "or fewer" / "or less" used to read as a boolean "or" the parser refused.
    Now that it reads as a bound, a phrase no pattern understood ("decided by 5
    or less", "shooting 40% or less") or a bound the route never received
    would otherwise return an unfiltered answer.
    """
    masked = text
    for condition in conditions:
        if condition.get("text"):
            masked = masked.replace(condition["text"], " ")
    # "with 10 or fewer opponent turnovers" is read by the route's own
    # clause readers, which leave no threshold condition behind.
    # Each applied ceiling covers one phrase naming its own stat.
    route_maxima = [(route_kwargs.get("stat"), route_kwargs.get("max_value"))] + [
        (c.get("stat"), c.get("max_value")) for c in route_kwargs.get("conditions") or []
    ]

    # Explicit noun ownership also covers a trailing ceiling ("110 team
    # points or less"). Mask only a complete bound that the final consumer
    # actually received with the same owner, floor and ceiling.
    from nbatools.commands._player_game_context import team_noun_stat_conditions

    executable = list(route_kwargs.get("conditions") or []) + [route_kwargs]
    for item in reversed(team_noun_stat_conditions(masked)):
        owner_stat = ("team_" if route_kwargs.get("player") else "") + item["stat"]
        if any(
            c.get("stat") == owner_stat
            and c.get("min_value") == item["min_value"]
            and c.get("max_value") == item["max_value"]
            for c in executable
        ):
            masked = (
                masked[: item["start"]]
                + " " * (item["end"] - item["start"])
                + masked[item["end"] :]
            )

    def _applied(m: re.Match) -> str:
        stat = detect_stat(masked[m.end() : m.end() + 40])
        names = {stat, f"opponent_{stat}", f"team_{stat}"} if stat else set()
        for pair in route_maxima:
            if pair[0] in names and pair[1] == float(m.group(1)):
                route_maxima.remove(pair)
                return " "
        return m.group(0)

    masked = _COUNT_OR_FEWER.sub(_applied, masked)
    if _OR_FEWER_PHRASE.search(masked):
        return "unparsed_upper_bound"

    bounds = [
        c
        for c in conditions
        if c.get("max_value") is not None
        and c.get("min_value") is None
        and _UPPER_BOUND_TEXT.search(c.get("text") or "")
    ]
    keys = [(c["stat"], c["max_value"]) for c in bounds]
    # "when Luka scores 20 or less and LeBron scores 20 or less": one bound
    # per player, which no route applies separately.
    if len(keys) != len(set(keys)):
        return "unparsed_upper_bound"
    applied = {(route_kwargs.get("stat"), route_kwargs.get("max_value"))}
    for condition in route_kwargs.get("conditions") or []:
        applied.add((condition.get("stat"), condition.get("max_value")))
    # "when the Lakers score 110 or fewer" is read as pts and applied as the
    # team's column (team_pts) on a player route.
    applied |= {
        (str(stat).split("_", 1)[1], value)
        for stat, value in list(applied)
        if str(stat).startswith(("team_", "opponent_"))
    }
    if any(key not in applied for key in keys):
        return "unparsed_upper_bound"
    return None


def extract_threshold_conditions(
    text: str,
    *,
    exact_stat: str | frozenset[str] | None = None,
    preserve_numeric_text: bool = False,
) -> list[dict]:
    """Read threshold spans; an exact statistic retains operator inclusivity.

    Legacy consumers keep their epsilon-shifted bounds and dictionary shape.
    Exact-time consumers use unshifted bounds plus internal inclusive flags.
    ``preserve_numeric_text`` additionally retains original decimal values as
    JSON-safe strings for consumers that compare them using Decimal.
    """

    exact_stats = {exact_stat} if isinstance(exact_stat, str) else set(exact_stat or ())

    def numeric(value_text, stat):
        if preserve_numeric_text and stat in exact_stats:
            from decimal import Decimal

            return Decimal(value_text)
        return _normalize_threshold_value(value_text, stat)

    def bounds(value_text, stat, mode, epsilon):
        value = numeric(value_text, stat)
        if mode == "eq":
            return value, value
        if stat in exact_stats:
            return (value, None) if mode == "min" else (None, value)
        return (value + epsilon, None) if mode == "min" else (None, value - epsilon)

    def exact_flags(stat, mode=None, epsilon=0.0):
        if stat not in exact_stats:
            return {}
        return {
            "min_inclusive": not (mode == "min" and epsilon),
            "max_inclusive": not (mode == "max" and epsilon),
        }

    _NUM = r"(\d+(?:\.\d+)?|\.\d+)(?:\s*(?:%|percent))?"

    # Standard patterns: operator NUMBER STAT
    patterns = [
        (rf"(?<![\w]){STAT_EQUALITY_OPERATOR}\s*{_NUM}\s+(?:made\s+)?{STAT_PATTERN}\b", "eq", 0.0),
        (
            rf"\bbetween\s+{_NUM}\s+and\s+{_NUM}\s+{STAT_PATTERN}\b",
            "between",
            0.0,
        ),
        (
            rf"(?<!\bno )(?<!\bnot )\b(?:over|above|exceed(?:s|ed)?)\s+{_NUM}\s+{STAT_PATTERN}\b",
            "min",
            0.0001,
        ),
        # "more than 10 assists" is the same strict floor as "over 10 assists".
        # Only the inclusive readings were listed here, so it fell through to a
        # bare-number reading and counted games with exactly 10.
        (
            # "no more than" / "not more than" are ceilings, read below.
            rf"(?<!\bno )(?<!\bnot )\bmore than\s+{_NUM}\s+(?:made\s+)?{STAT_PATTERN}\b",
            "min",
            0.0001,
        ),
        (
            rf"\bat least\s+{_NUM}\s+(?:made\s+)?{STAT_PATTERN}\b",
            "min",
            0.0,
        ),
        (
            # Not reaching a named value is strictly below it.
            rf"\b(?:did|does|do)\s+not\s+reach\s+{_NUM}\s+{STAT_PATTERN}\b",
            "max",
            0.0001,
        ),
        (
            # Reaching a named statistical value is an inclusive floor.
            rf"(?<!\bnot )(?<!\bnever )\breach(?:es|ed)?\s+{_NUM}\s+{STAT_PATTERN}\b",
            "min",
            0.0,
        ),
        (
            rf"\b{_NUM}\s+or\s+more\s+(?:made\s+)?{STAT_PATTERN}\b",
            "min",
            0.0,
        ),
        (
            # "below 3 turnovers" is the same strict ceiling as "under 3".
            rf"(?<!\bno )(?<!\bnot )\b(?:under|below)\s+{_NUM}\s+{STAT_PATTERN}\b",
            "max",
            0.0001,
        ),
        (
            rf"(?<!\bno )(?<!\bnot )\bless than\s+{_NUM}\s+{STAT_PATTERN}\b",
            "max",
            0.0001,
        ),
        (
            rf"(?<!\bno )(?<!\bnot )\bfewer than\s+{_NUM}\s+{STAT_PATTERN}\b",
            "max",
            0.0001,
        ),
        # Inclusive upper bounds: "at most 5 points", "no more than 2 turnovers",
        # "5 points or fewer". Read as a bare number they became minimums.
        (
            rf"\b(?:at most|no(?:t)? more than|a max(?:imum)? of)\s+{_NUM}\s+{STAT_PATTERN}\b",
            "max",
            0.0,
        ),
        (
            rf"\b{_NUM}\s+or\s+(?:fewer|less)\s+(?:made\s+)?{STAT_PATTERN}\b",
            "max",
            0.0,
        ),
        (
            rf"\b{_NUM}\s+{STAT_PATTERN}\s+or\s+(?:fewer|less)\b(?!\s+than)",
            "max",
            0.0,
        ),
        # A negated bound flips: "no fewer than 10" is a floor and "not over
        # 2" a ceiling. The plain operators inside them read the opposite way.
        (
            rf"\bno(?:t)? (?:(?:fewer|less) than|under|below)"
            rf"\s+{_NUM}\s+(?:made\s+)?{STAT_PATTERN}\b",
            "min",
            0.0,
        ),
        (
            rf"\bno(?:t)? (?:greater than|over|above)\s+{_NUM}\s+(?:made\s+)?{STAT_PATTERN}\b",
            "max",
            0.0,
        ),
        # Shorthand: N+ STAT — "30+ points", "5+ threes" (implicit >=)
        (
            rf"\b{_NUM}\+\s*(?:made\s+)?{STAT_PATTERN}\b",
            "min",
            0.0,
        ),
    ]

    # Reverse patterns: STAT operator NUMBER (for advanced stats like "TS% over .700")
    reverse_patterns = [
        (
            # "30 points exactly 3 times" is skipped below.
            rf"{STAT_PATTERN}\s*{STAT_EQUALITY_OPERATOR}\s*{_NUM}(?![\d.])",
            "eq",
            0.0,
        ),
        (
            rf"{STAT_PATTERN}\s+over\s+{_NUM}",
            "min",
            0.0001,
        ),
        (
            rf"{STAT_PATTERN}\s+above\s+{_NUM}",
            "min",
            0.0001,
        ),
        (
            # "30 points at least 5 times" counts games, not a points floor.
            rf"{STAT_PATTERN}\s+at least\s+{_NUM}(?![\d.])(?!\s+(?:times?|games?)\b)",
            "min",
            0.0,
        ),
        (
            # "did LeBron score more than 22 last game": the verb names the
            # stat ("score over 22" already read; this one parsed no bound).
            # "30 points more than 5 times" counts games.
            rf"(?<!\bno )(?<!\bnot ){STAT_PATTERN}\s+more than\s+{_NUM}(?![\d.])"
            r"(?!\s+(?:times?|games?)\b)",
            "min",
            0.0001,
        ),
        (
            rf"{STAT_PATTERN}\s+(?:less|fewer) than\s+{_NUM}(?![\d.])"
            r"(?!\s+(?:times?|games?)\b)",
            "max",
            0.0001,
        ),
        (
            rf"{STAT_PATTERN}\s+under\s+{_NUM}",
            "max",
            0.0001,
        ),
        (
            rf"{STAT_PATTERN}\s+below\s+{_NUM}",
            "max",
            0.0001,
        ),
        (
            rf"{STAT_PATTERN}\s+between\s+{_NUM}\s+and\s+{_NUM}",
            "between",
            0.0,
        ),
    ]

    matches = []
    for pattern, mode, epsilon in patterns:
        for m in re.finditer(pattern, text):
            if mode == "between":
                stat = detect_stat(m.group(3))
                if stat is None:
                    continue
                low = numeric(m.group(1), stat)
                high = numeric(m.group(2), stat)
                if low > high:
                    low, high = high, low
                matches.append(
                    {
                        "start": m.start(),
                        "end": m.end(),
                        "stat": stat,
                        "min_value": low,
                        "max_value": high,
                        "text": m.group(0),
                        **exact_flags(stat),
                    }
                )
            else:
                if detect_stat(m.group(2)) is None:
                    continue
                if mode == "max" and _MARGIN_BEFORE.search(text[: m.start()]):
                    continue
                stat = detect_stat(m.group(2))
                min_value, max_value = bounds(m.group(1), stat, mode, epsilon)
                matches.append(
                    {
                        "start": m.start(),
                        "end": m.end(),
                        "stat": stat,
                        "min_value": min_value,
                        "max_value": max_value,
                        "text": m.group(0),
                        **exact_flags(stat, mode, epsilon),
                    }
                )

    # Reverse patterns: STAT comes first, then operator, then number
    for pattern, mode, epsilon in reverse_patterns:
        for m in re.finditer(pattern, text):
            stat_text = m.group(1)
            stat = detect_stat(stat_text)
            if stat is None:
                continue
            if (
                mode == "eq"
                and _COUNTED_EXACTLY_AFTER.match(text, m.end(1))
                and _NUMBER_BEFORE_STAT.search(text[: m.start()])
            ):
                # "30 points exactly 3 times / games" counts games after a
                # stated value; "points exactly 30 games" and "assists = 10
                # games" stay equalities.
                continue
            if mode == "between":
                # "5 assists between 2023 and 2025" is a season span after a
                # threshold, not an assist range.
                if all(re.fullmatch(r"(?:19[4-9]|20[0-9])\d", g) for g in (m.group(2), m.group(3))):
                    continue
                low = numeric(m.group(2), stat)
                high = numeric(m.group(3), stat)
                if low > high:
                    low, high = high, low
                matches.append(
                    {
                        "start": m.start(),
                        "end": m.end(),
                        "stat": stat,
                        "min_value": low,
                        "max_value": high,
                        "text": m.group(0),
                        **exact_flags(stat),
                    }
                )
            else:
                min_value, max_value = bounds(
                    m.group(2), stat, mode, 0.0 if stat in exact_stats else epsilon
                )
                matches.append(
                    {
                        "start": m.start(),
                        "end": m.end(),
                        "stat": stat,
                        "min_value": min_value,
                        "max_value": max_value,
                        "text": m.group(0),
                        **exact_flags(stat, mode, epsilon),
                    }
                )

    # Fan-verb scoring thresholds with implied points: "when brunson
    # scores 30", "dropped 40", "puts up 25+". An explicit stat word after
    # the number ("drops 12 assists") keeps that stat instead of points.
    verb_pattern = (
        rf"\b(?:scores?|scored|drops?|dropped|puts?\s+up|put\s+up)\s+"
        rf"(\d{{1,3}})(?!\d)(?:\s*\+)?(?:\s+{STAT_PATTERN})?"
    )
    # "Lakers record when scoring 120", "LeBron splits scoring 30+": the
    # participle reads the same way, except as a ranking adjective ("top
    # scoring 5 games", "highest scoring 10 game stretch").
    scoring_pattern = (
        rf"\bscoring\s+(\d{{1,3}})(?!\d)(?:\s*\+)?(?:\s+{STAT_PATTERN})?"
        r"(?!\s*(?:-|\s)?(?:games?|players?|teams?|stretch(?:es)?|seasons?|nights?)\b)"
    )
    for m in re.finditer(scoring_pattern, text):
        if re.search(
            r"\b(?:top|highest|best|most|lowest|leading|worst|biggest)\s+$",
            text[: m.start()],
        ):
            continue
        stat_text = m.group(2) if (m.lastindex or 0) >= 2 else None
        stat = (detect_stat(stat_text) if stat_text else None) or "pts"
        upper = _verb_upper_bound(text, m, stat)
        if upper:
            matches.append(upper)
            continue
        matches.append(
            {
                "start": m.start(),
                "end": m.end(),
                "stat": stat,
                "min_value": numeric(m.group(1), stat),
                "max_value": None,
                "text": m.group(0).rstrip(" +"),
            }
        )
        matches.extend(_joined_stat_thresholds(text, m.end()))
    for m in re.finditer(verb_pattern, text):
        stat_text = m.group(2) if (m.lastindex or 0) >= 2 else None
        stat = (detect_stat(stat_text) if stat_text else None) or "pts"
        upper = _verb_upper_bound(text, m, stat)
        if upper:
            matches.append(upper)
            continue
        min_value = numeric(m.group(1), stat)
        matches.append(
            {
                "start": m.start(),
                "end": m.end(),
                "stat": stat,
                "min_value": min_value,
                "max_value": None,
                # Normalize trailing "+" / whitespace so equivalent
                # phrasings ("scores 35 or more" / "scores 35+") record
                # identical condition text.
                "text": m.group(0).rstrip(" +"),
            }
        )
        matches.extend(_joined_stat_thresholds(text, m.end()))

    # "Celtics record when scoring at most 100": a verb-led inclusive maximum.
    for m in re.finditer(
        r"\b(?:scor(?:e|es|ed|ing)|drops?|dropped|puts?\s+up)\s+"
        r"(?:at\s+most|no\s+more\s+than)\s+(\d{1,3})(?!\d)"
        rf"(?:\s+{STAT_PATTERN}\b)?",
        text,
    ):
        stat_text = m.group(2) if (m.lastindex or 0) >= 2 else None
        stat = (detect_stat(stat_text) if stat_text else None) or "pts"
        matches.append(
            {
                "start": m.start(),
                "end": m.end(),
                "stat": stat,
                "min_value": None,
                "max_value": numeric(m.group(1), stat),
                "text": m.group(0),
            }
        )

    # An explicit equality can also carry an implied points noun.
    for m in re.finditer(
        rf"\b(?:scor(?:e|es|ed|ing)|drops?|dropped|puts?\s+up|put\s+up)\s+"
        rf"{STAT_EQUALITY_OPERATOR}\s*(\d+(?:\.\d+)?)(?:\s+{STAT_PATTERN}\b)?",
        text,
    ):
        stat = (detect_stat(m.group(2)) if m.group(2) else None) or "pts"
        value = numeric(m.group(1), stat)
        matches.append(
            dict(
                start=m.start(),
                end=m.end(),
                stat=stat,
                min_value=value,
                max_value=value,
                text=m.group(0),
                **exact_flags(stat),
            )
        )

    # Fan combo shorthand: "20 10 games" / "20 and 10 games" / "20/10
    # games" = 20+ points and 10+ rebounds.
    for m in re.finditer(
        r"(?<!\bbetween )\b(\d{1,2})\s*(?:and\s+|/\s*)?(\d{1,2})\s+games?\b", text
    ):
        pts_value = int(m.group(1))
        reb_value = int(m.group(2))
        if not (10 <= pts_value <= 60 and 5 <= reb_value <= 30 and pts_value >= reb_value):
            continue
        for combo_stat, combo_value in (("pts", pts_value), ("reb", reb_value)):
            matches.append(
                {
                    "start": m.start(),
                    "end": m.end(),
                    "stat": combo_stat,
                    "min_value": float(combo_value),
                    "max_value": None,
                    "text": m.group(0),
                }
            )

    matches.extend(_extract_shooting_percentage_conditions(text))

    matches.sort(key=lambda x: x["start"])

    deduped = []
    for item in matches:
        if item["stat"] in exact_stats:
            item.setdefault("min_inclusive", True)
            item.setdefault("max_inclusive", True)
        # "scores 25+ points" also matches "25+ points" on its own; keep one
        # copy of a condition when two readings of the same words agree.
        if any(
            kept["stat"] == item["stat"]
            and kept["min_value"] == item["min_value"]
            and kept["max_value"] == item["max_value"]
            and kept.get("min_inclusive", True) == item.get("min_inclusive", True)
            and kept.get("max_inclusive", True) == item.get("max_inclusive", True)
            and item["start"] < kept["end"]
            and kept["start"] < item["end"]
            for kept in deduped
        ):
            continue
        deduped.append(item)

    if preserve_numeric_text:
        # JSON-safe internal note values retain the original decimal cutoff.
        # Conversion happens after numerical range ordering and deduplication.
        for item in deduped:
            if item["stat"] in exact_stats:
                for edge in ("min_value", "max_value"):
                    if item[edge] is not None:
                        item[edge] = str(item[edge])
    return deduped


def extract_stat_predicate_spans(
    text: str,
    *,
    exact_stat: str | frozenset[str] | None = None,
    preserve_numeric_text: bool = False,
) -> list[dict]:
    """Complete numerical predicate spans, including their directly governing verb.

    Owner/connector/static-scope validation belongs to the consuming reader.
    Unknown words or identities remain outside these spans; they are never
    erased merely because a number was recognized elsewhere in the clause.
    """
    verbs = r"play(?:ed|s)?|ha(?:d|s|ve)|record(?:ed|s)?|scor(?:e|es|ed)|put(?:s)?\s+up"
    found = []
    for condition in extract_threshold_conditions(
        text, exact_stat=exact_stat, preserve_numeric_text=preserve_numeric_text
    ):
        start, end = condition["start"], condition["end"]
        verb = re.search(rf"\b(?:(?:have|has|had)\s+)?(?P<verb>{verbs})\s*$", text[:start])
        if verb:
            start = verb.start()
            governing = verb["verb"]
        else:
            leading = re.match(rf"(?P<verb>{verbs})\b", text[start:end])
            governing = leading["verb"] if leading else None
        unit = re.match(rf"\s+({STAT_PATTERN})\b", text[end:])
        if unit and detect_stat(unit[1]) == condition["stat"]:
            end += unit.end()
        found.append(
            {**condition, "start": start, "end": end, "text": text[start:end], "verb": governing}
        )
    return found


def extract_opponent_points_allowed_conditions(text: str) -> list[dict]:
    """Extract defensive points-allowed thresholds.

    Phrases like "held opponents under 100 points" describe the opponent's
    score, not the subject team's points. Keep them out of the generic
    ``pts`` threshold path so team finders filter on ``opponent_pts``.
    """
    _NUM = r"(\d+(?:\.\d+)?|\.\d+)"
    _POINT_SUFFIX = (
        r"(?:\s+(?:points?|pts))?"
        # Followed by the end of the clause: punctuation, a joining word, a
        # filter phrase ("at home", "vs Boston", "since March") or a season.
        # "47.5 percent": the "." of a decimal is not the clause's end.
        r"(?=\s*(?:[?!,]|\.(?!\d)|$|\d{4}(?:-\d{2})?\b|\b(?:this|that|in|during|last|"
        r"season|year|record|when|and|or|at|on|vs|versus|against|since|over|from|"
        r"for|with|without|while|but|after|before|home|away|road|games?)\b"
        # or the next item of a space-joined list ("allowed 110 points 45
        # rebounds").
        # A trailing cap ("40 rebounds or fewer") would bind only the last
        # item: the list is then left as before.
        rf"|(?<=\s)\d+\+?\s*(?:{STAT_PATTERN})\b"
        r"(?!(?:\s+(?:\d+\+?\s*)?[a-z%]+)*?\s+(?:or\s+(?:fewer|less|under|below)|max|tops|at\s+most"
        r"|and\s+(?:under|below|fewer|less))\b)))"
    )
    patterns = [
        r"\b(?:opponents?|(?:the\s+)?(?:other|opposing)\s+team)\s+"
        rf"(?:did|does|do)\s+not\s+reach\s+{_NUM}\s+(?:points?|pts)\b",
        # The explicit opponent owns this score, including an omitted "points"
        # at the clause end. The suffix excludes percentages and other stats.
        rf"\b(?:opponents?|(?:the\s+)?(?:other|opposing)\s+team)\s+"
        rf"(?:stay(?:s|ed)?|finish(?:es|ed)?)\s+"
        rf"(?:under|below|fewer\s+than|less\s+than)\s+{_NUM}{_POINT_SUFFIX}",
        rf"\bh(?:e|o)ld(?:s|ing)?\s+(?:opponents?|teams?|them|the\s+other\s+team)\s+(?:to\s+)?"
        rf"(?:under|below|fewer\s+than|less\s+than)\s+{_NUM}{_POINT_SUFFIX}",
        rf"\blimit(?:s|ed|ing)?\s+opponents?\s+to\s+(?:under|below|fewer\s+than|less\s+than)\s+"
        rf"{_NUM}{_POINT_SUFFIX}",
        rf"\bkept\s+the\s+other\s+team\s+below\s+{_NUM}{_POINT_SUFFIX}",
        rf"\ballow(?:s|ing|ed)?\s+(?:under|below|fewer\s+than|less\s+than)\s+{_NUM}{_POINT_SUFFIX}",
        rf"\b(?:points?|pts)\s+allowed\s+(?:under|below|fewer\s+than|less\s+than)\s+{_NUM}\b",
        rf"\b(?:opponent|opp)\s+(?:points?|pts)\s+(?:under|below|fewer\s+than|less\s+than)\s+{_NUM}\b",
        rf"\b(?:gave|given|giving|give|gives)\s+up\s+(?:under|below|fewer\s+than|less\s+than)\s+"
        rf"{_NUM}{_POINT_SUFFIX}",
        # "opponents under 40 percent shooting" is a rate, not points.
        rf"\bopponents?\s+under\s+{_NUM}(?![\d.]*\s*(?:%|percent\b|pct\b))(?:\s+(?:points?|pts))?\b",
    ]
    # Inclusive bounds: "held opponents to 100 or fewer points", "allowing at
    # most 100 points", "opponents score no more than 100". Without these the
    # generic "100 or fewer points" read as the team's own score.
    _AT_MOST = r"(?:at\s+most|no\s+more\s+than|a\s+max(?:imum)?\s+of)\s+"
    _OR_FEWER = (
        r"(?:\s+(?:points?|pts))?\s+or\s+(?:fewer|less)\b(?!\s+than)"
        rf"(?:\s+(?:points?|pts)\b)?(?!\s+{STAT_PATTERN})"
    )
    _SUBJECTS = (
        r"(?:\bh(?:e|o)ld(?:s|ing)?\s+(?:opponents?|teams?|them|the\s+other\s+team)\s+to"
        r"|\blimit(?:s|ed|ing)?\s+opponents?\s+to"
        r"|\ballow(?:s|ing|ed)?|\b(?:gave|given|giving|give|gives)\s+up"
        r"|\bopponents?\s+(?:scor(?:e|es|ed|ing)|put\s+up|had)"
        r"|\b(?:teams?|opponents?)\s+(?:that|who)\s+(?:scor(?:e|es|ed)|put\s+up|had)"
        r"|\b(?:points?|pts)\s+allowed(?:\s+(?:of|was|is))?"
        r"|\b(?:opponent|opp)\s+(?:points?|pts)(?:\s+(?:of|was|is))?)\s+"
    )
    inclusive_patterns = [
        rf"{_SUBJECTS}{_AT_MOST}{_NUM}{_POINT_SUFFIX}",
        rf"{_SUBJECTS}{_NUM}{_OR_FEWER}",
        # "held opponents to 100 points": a bare count after a holding verb
        # is a ceiling.
        r"(?:\bh(?:e|o)ld(?:s|ing)?\s+(?:opponents?|teams?|them|the\s+other\s+team)"
        r"|\blimit(?:s|ed|ing)?\s+opponents?)\s+to\s+"
        rf"{_NUM}{_POINT_SUFFIX}",
    ]
    # Lower bounds: "allow 110 or more points", "giving up 120+", "opponents
    # score at least 120". Read as the team's own points before. "held
    # opponents to 100" is a ceiling, so holding verbs stay out.
    _MIN_SUBJECTS = (
        r"(?:\ballow(?:s|ing|ed)?|\b(?:gave|given|giving|give|gives)\s+up"
        r"|\bopponents?\s+(?:scor(?:e|es|ed|ing)|put\s+up|had)"
        r"|\b(?:teams?|opponents?)\s+(?:that|who)\s+(?:scor(?:e|es|ed)|put\s+up|had))\s+"
    )
    # A stat other than points after the bound ("allow 15 or more threes") is
    # not a points-allowed condition.
    _NOT_OTHER_STAT = rf"(?!\s+{STAT_PATTERN})"
    from nbatools.commands._matchup_utils import detect_team_in_text

    # "Lakers record when teams score 120": the teams it plays. With no team
    # named ("best record when teams score 120") they are the subject.
    _WHEN_TEAMS = r"|\b(?<=when\s)teams" if detect_team_in_text(text) else ""
    _OPPONENT_SCORERS = (
        rf"(?:\b(?:the\s+)?(?:opponents?|(?:other|opposing)\s+teams?|opposition|another\s+team)"
        rf"{_WHEN_TEAMS})\s+"
        r"(?:scor(?:e|es|ed|ing)|puts?\s+up|had)\s+"
    )
    # "opponents score below 100": a ceiling, not the team's own points.
    patterns.append(
        rf"{_OPPONENT_SCORERS}(?:under|below|fewer\s+than|less\s+than)\s+{_NUM}{_POINT_SUFFIX}"
    )
    _OR_MORE = r"(?:\s+(?:points?|pts))?\s+or\s+more\b(?:\s+(?:points?|pts)\b)?" + _NOT_OTHER_STAT
    min_patterns = [
        (
            r"\b(?:opponents?|(?:the\s+)?(?:other|opposing)\s+team)\s+reach(?:es|ed)?\s+"
            rf"{_NUM}\s+(?:points?|pts)\b",
            0.0,
        ),
        (rf"{_MIN_SUBJECTS}(?:at\s+least|a\s+min(?:imum)?\s+of)\s+{_NUM}{_POINT_SUFFIX}", 0.0),
        (rf"{_MIN_SUBJECTS}(?:over|more\s+than)\s+{_NUM}{_POINT_SUFFIX}", 0.0001),
        (rf"{_MIN_SUBJECTS}{_NUM}{_OR_MORE}", 0.0),
        (rf"{_MIN_SUBJECTS}{_NUM}\+(?:\s+(?:points?|pts)\b)?{_NOT_OTHER_STAT}", 0.0),
        # A bare count after an opponent subject is a floor, as "scored 30"
        # is: "opponents score 120", "the other team scored 120 points".
        (rf"{_OPPONENT_SCORERS}{_NUM}{_POINT_SUFFIX}{_NOT_OTHER_STAT}", 0.0),
        # "they allow 120", "gave up 120 points": the opponent's score.
        (
            r"\b(?:allow(?:s|ing|ed)?|(?:gave|given|giving|give|gives)\s+up)\s+"
            rf"{_NUM}{_POINT_SUFFIX}{_NOT_OTHER_STAT}",
            0.0,
        ),
    ]

    matches = []
    for pattern_list, epsilon in ((patterns, 0.0001), (inclusive_patterns, 0.0)):
        for pattern in pattern_list:
            for m in re.finditer(pattern, text):
                value = float(m.group(1))
                matches.append(
                    {
                        "start": m.start(),
                        "end": m.end(),
                        "stat": "opponent_pts",
                        "min_value": None,
                        "max_value": value - epsilon,
                        "text": m.group(0),
                    }
                )

    for pattern, epsilon in min_patterns:
        for m in re.finditer(pattern, text):
            matches.append(
                {
                    "start": m.start(),
                    "end": m.end(),
                    "stat": "opponent_pts",
                    "min_value": float(m.group(1)) + epsilon,
                    "max_value": None,
                    "text": m.group(0),
                }
            )

    # "allowing between 100 and 110", "opponents score between 100 and 110":
    # both bounds are the opponent's score.
    _RANGE_LEAD = (
        rf"(?:{_MIN_SUBJECTS}|{_OPPONENT_SCORERS}"
        r"|\bh(?:e|o)ld(?:s|ing)?\s+(?:opponents?|teams?|them|the\s+other\s+team)\s+to\s+"
        r"|\blimit(?:s|ed|ing)?\s+opponents?\s+to\s+)"
    )
    # "opponents score 100 to 110", "they allow 100-110 points" too.
    _RANGES = (
        rf"{_RANGE_LEAD}between\s+{_NUM}(?:\s+(?:points?|pts))?\s+and\s+{_NUM}{_POINT_SUFFIX}",
        rf"{_RANGE_LEAD}(?!(?:19|20)\d\d\b){_NUM}(?:\s*-\s*|\s+to\s+){_NUM}{_POINT_SUFFIX}",
    )
    for m in (m for pattern in _RANGES for m in re.finditer(pattern, text)):
        low, high = sorted((float(m.group(1)), float(m.group(2))))
        matches.append(
            {
                "start": m.start(),
                "end": m.end(),
                "stat": "opponent_pts",
                "min_value": low,
                "max_value": high,
                "text": m.group(0),
            }
        )

    # Explicit equality preserves the defensive score even with the points
    # noun elided, using the same subject/suffix ownership as other bounds.
    for m in re.finditer(
        rf"{_RANGE_LEAD}{STAT_EQUALITY_OPERATOR}\s*{_NUM}{_POINT_SUFFIX}",
        text,
    ):
        value = float(m.group(1))
        matches.append(
            dict(
                start=m.start(),
                end=m.end(),
                stat="opponent_pts",
                min_value=value,
                max_value=value,
                text=m.group(0),
            )
        )

    matches.extend(_opponent_box_stat_conditions(text))

    matches.sort(key=lambda x: (x["start"], -(x["end"] - x["start"])))
    deduped = []
    accepted_spans: list[tuple[int, int]] = []
    for item in matches:
        span = (item["start"], item["end"])
        if any(not (span[1] <= start or span[0] >= end) for start, end in accepted_spans):
            continue
        accepted_spans.append(span)
        deduped.append(item)
    return deduped + _opponent_list_continuations(text, deduped)


_OPP_STAT_SUBJECT = (
    r"(?:\ballow(?:s|ing|ed)?|\b(?:gave|given|giving|give|gives)\s+up"
    r"|\bh(?:e|o)ld(?:s|ing)?\s+(?:opponents?|teams?|them)(?:\s+to)?"
    r"|\blimit(?:s|ed|ing)?\s+opponents?(?:\s+to)?"
    r"|\b(?:the\s+)?(?:opponents?|(?:other|opposing)\s+teams?|opposition|another\s+team)\s+"
    r"(?:had|has|have|made|makes?"
    r"|hit|hits|shot|shoots|scor(?:e|es|ed)|reach(?:es|ed)?|commit"
    r"|grabbed|grabs|got|gets|committed|commits|record(?:ed|s)?|turned\s+it\s+over)"
    r"|\b(?:teams?|opponents?)\s+(?:that|who)\s+(?:had|made|hit|shot|grabbed|committed))\s+"
)
_OPP_STAT_NUM = r"(\d+(?:\.\d+)?)"
# (prefix, suffix, mode, epsilon): the bound sits before the number, after
# it, or the number carries "+".
_OPP_STAT_BOUNDS = (
    (rf"{STAT_EQUALITY_OPERATOR}\s*", r"\s+", "eq", 0.0),
    (r"(?:at\s+least|a\s+min(?:imum)?\s+of)\s+", r"\s+", "min", 0.0),
    (r"(?:over|more\s+than)\s+", r"\s+", "min", 0.0001),
    (r"(?:under|below|fewer\s+than|less\s+than)\s+", r"\s+", "max", 0.0001),
    (r"(?:at\s+most|no\s+more\s+than|a\s+max(?:imum)?\s+of)\s+", r"\s+", "max", 0.0),
    (r"", r"\s+or\s+more\s+", "min", 0.0),
    (r"", r"\s+or\s+(?:fewer|less)\s+", "max", 0.0),
    (r"", r"\+\s*", "min", 0.0),
    # A bare count ("opponents made 15 3s") is a floor, as "scoring 30" is.
    (r"", r"\s+", "min", 0.0),
)
# Spellings STAT_PATTERN lacks, and the bound written after the stat
# ("allow 45 rebounds or more").
_OPP_STAT_WORD = rf"(?:{STAT_PATTERN}|(?:3|three)[- ]?pointers?|free\s+throws?)"
_OPP_STAT_AFTER = (
    (r"\s+or\s+more\b", "min"),
    (r"\s+or\s+(?:fewer|less)\b", "max"),
)
_HOLDING = re.compile(r"\s*(?:h(?:e|o)ld|limit)")
# "shot 40+ threes" counts attempts; "made"/"hit" counts makes.
_OPP_SHOT_ATTEMPTS = {"fg3m": "fg3a", "ftm": "fta", "fgm": "fga"}


def _opponent_stat_word(word: str, subject: str) -> str | None:
    word = word.strip()
    if re.fullmatch(r"(?:3|three)[- ]?pointers?", word):
        stat = "fg3m"
    elif re.fullmatch(r"free\s+throws?", word):
        stat = "ftm"
    else:
        stat = detect_stat(word)
    if stat and re.search(r"\bsho(?:t|ots?)\s*$", subject.strip()):
        stat = _OPP_SHOT_ATTEMPTS.get(stat, stat)
    return stat


def _opponent_box_stat_conditions(text: str) -> list[dict]:
    """Opponent box-score bounds: "allow 15 or more threes", "opponents had
    20+ turnovers", "held opponents to under 40 rebounds".

    These read the other team's row of the game. They were read as the
    subject team's own stat.
    """
    from nbatools.commands._condition_utils import OPPONENT_STATS

    subject = rf"({_OPP_STAT_SUBJECT})"
    found = []
    bounds = [(p, s, m, e, "") for p, s, m, e in _OPP_STAT_BOUNDS]
    bounds += [("", r"\s+", mode, 0.0, after) for after, mode in _OPP_STAT_AFTER]
    for prefix, suffix, mode, epsilon, after in bounds:
        pattern = (
            rf"{subject}{prefix}{_OPP_STAT_NUM}{suffix}(?:made\s+)?({_OPP_STAT_WORD})"
            rf"(?![\w-]){after}"
        )
        for m in re.finditer(pattern, text):
            stat = _opponent_stat_word(m.group(3), m.group(1))
            base = f"opponent_{stat}"
            if base not in OPPONENT_STATS:
                continue
            value = float(m.group(2))
            bound = mode
            if not prefix and not after and suffix == r"\s+" and _HOLDING.match(m.group(1)):
                # "held opponents to 10 threes" is a ceiling.
                bound = "max"
            found.append(
                {
                    "start": m.start(),
                    "end": m.end(),
                    "stat": base,
                    "min_value": value + epsilon if bound in ("min", "eq") else None,
                    "max_value": value - epsilon if bound in ("max", "eq") else None,
                    "text": m.group(0),
                }
            )
    # "opponents had between 40 and 50 rebounds", "allowing between 10 and 15
    # threes": both bounds are the opponent's.
    # "opponents had 40 to 50 rebounds", "allowing 10-15 threes" too.
    ranged = (
        rf"{subject}(?:between\s+(?=\d)|(?=\d+(?:\.\d+)?(?:\s*-\s*|\s+to\s+)\d))"
        rf"{_OPP_STAT_NUM}(?:\s+and\s+|\s*-\s*|\s+to\s+){_OPP_STAT_NUM}\s+"
        rf"(?:made\s+)?({_OPP_STAT_WORD})(?![\w-])"
    )
    for m in re.finditer(ranged, text):
        stat = _opponent_stat_word(m.group(4), m.group(1))
        base = f"opponent_{stat}"
        if base not in OPPONENT_STATS:
            continue
        low, high = sorted((float(m.group(2)), float(m.group(3))))
        found.append(
            {
                "start": m.start(),
                "end": m.end(),
                "stat": base,
                "min_value": low,
                "max_value": high,
                "text": m.group(0),
            }
        )
    # Several bounds can read one phrase ("allow 45 rebounds or more" is also
    # a bare "45 rebounds"): keep the longest reading at each place.
    found.sort(key=lambda x: (x["start"], -(x["end"] - x["start"])))
    kept: list[dict] = []
    for item in found:
        if all(item["start"] >= k["end"] or item["end"] <= k["start"] for k in kept):
            kept.append(item)
    return kept


# "gave up 15 threes and 50 rebounds": later list items share the opponent
# subject. Each may carry its own bound; a bare count takes the first one's.
_OPP_LIST_ITEM = re.compile(
    # A plain space joins them too ("allowed 110 points 45 rebounds" read the
    # rebounds as the team's own).
    r"\s*(?:,\s*(?:and\s+)?|\s+and\s+|\s+)"
    rf"(?P<pre>{STAT_EQUALITY_OPERATOR}\s*|at\s+least\s+|at\s+most\s+|over\s+|more\s+than\s+|under\s+|below\s+"
    r"|fewer\s+than\s+|less\s+than\s+|no\s+more\s+than\s+)?"
    r"(?P<num>\d+(?:\.\d+)?)(?P<plus>\+)?(?P<mid>\s+or\s+(?:more|fewer|less))?\s*"
    rf"(?P<stat>points?|pts|{_OPP_STAT_WORD})(?![\w-])"
    r"(?P<post>\s+or\s+(?:more|fewer|less)\b)?"
)
_OPP_LIST_PRE = {
    "at least": ("min", 0.0),
    "over": ("min", 0.0001),
    "more than": ("min", 0.0001),
    "under": ("max", 0.0001),
    "below": ("max", 0.0001),
    "fewer than": ("max", 0.0001),
    "less than": ("max", 0.0001),
    "at most": ("max", 0.0),
    "no more than": ("max", 0.0),
}


def _opponent_list_continuations(text: str, conditions: list[dict]) -> list[dict]:
    from nbatools.commands._condition_utils import OPPONENT_STATS

    found: list[dict] = []
    for cond in conditions:
        mode = (
            "eq"
            if cond.get("min_value") is not None and cond.get("min_value") == cond.get("max_value")
            else "min"
            if cond.get("min_value") is not None
            else "max"
        )
        bound = cond.get("min_value") if mode in ("min", "eq") else cond.get("max_value")
        # "under 100 points and 40 rebounds": a strict first bound stays strict.
        strict = 0.0 if float(bound).is_integer() else 0.0001
        end = cond["end"]
        # "opponents shot 40+ threes and 20 free throws": both are attempts.
        subject = "shot" if re.search(r"\bsho(?:t|ots?|oting)\b", cond.get("text") or "") else ""
        while m := _OPP_LIST_ITEM.match(text, end):
            word = m.group("stat")
            if re.fullmatch(r"points?|pts", word):
                stat = "pts"
            else:
                stat = _opponent_stat_word(word, subject)
            base = f"opponent_{stat}"
            if base != "opponent_pts" and base not in OPPONENT_STATS:
                break
            item_mode, epsilon = mode, strict
            if m.group("pre"):
                pre = re.sub(r"\s+", " ", m.group("pre").strip())
                item_mode, epsilon = (
                    ("eq", 0.0) if re.fullmatch(STAT_EQUALITY_OPERATOR, pre) else _OPP_LIST_PRE[pre]
                )
            elif m.group("plus"):
                item_mode, epsilon = "min", 0.0
            elif bound_words := m.group("mid") or m.group("post"):
                item_mode = "min" if "more" in bound_words else "max"
                epsilon = 0.0
            value = float(m.group("num"))
            found.append(
                {
                    "start": m.start("num") if not m.group("pre") else m.start("pre"),
                    "end": m.end(),
                    "stat": base,
                    "min_value": value + epsilon if item_mode in ("min", "eq") else None,
                    "max_value": value - epsilon if item_mode in ("max", "eq") else None,
                    "text": m.group(0).strip(),
                }
            )
            end = m.end()
    return found


def merge_opponent_points_allowed_conditions(
    threshold_conditions: list[dict],
    opponent_conditions: list[dict],
) -> list[dict]:
    """Prefer opponent-points conditions over overlapping generic pts ones."""
    if not opponent_conditions:
        return threshold_conditions

    def overlaps_opponent_condition(condition: dict) -> bool:
        start = condition.get("start")
        end = condition.get("end")
        if start is None or end is None:
            return False
        return any(
            not (end <= opponent["start"] or start >= opponent["end"])
            for opponent in opponent_conditions
        )

    merged = [
        condition
        for condition in threshold_conditions
        if not overlaps_opponent_condition(condition)
    ]
    merged.extend(opponent_conditions)
    merged.sort(key=lambda item: item.get("start", 0))
    return merged


_MIN_OCCURRENCES = re.compile(
    r"\bin\s+(?:at\s+least\s+(\d+)|(\d+)\s*\+|(\d+)\s+or\s+more)"
    r"\s+(?:different\s+|separate\s+)?(?:games?|times?)\b"
    r"|\bat\s+least\s+(\d+)\s+times\b"
)


def extract_min_occurrences(text: str) -> int | None:
    """Qualifying games each player needs: "scored 30 in at least 5 games"."""
    m = _MIN_OCCURRENCES.search(text)
    if not m:
        return None
    return int(next(g for g in m.groups() if g))


def extract_min_games(text: str) -> int | None:
    """Extract a games-played minimum such as ``at least 50 games``.

    This is a sample-size qualifier on leaderboards, distinct from a per-game
    stat threshold. It is matched only when the number is directly followed by
    "games", so "at least 30 point games" stays a stat threshold.
    """
    for pattern in MIN_GAMES_PATTERNS:
        m = re.search(pattern, text)
        if m:
            value = int(m.group(1))
            if value > 0:
                return value
    return None


# Shot-attempt nouns a rate qualifier is stated in, mapped to the attempt
# column they count. A bare "attempts"/"shots" leaves the column to the rate
# being ranked (three-point percentage counts three-point attempts).
_ATTEMPT_NOUNS = (
    (
        r"(?:three[- ]?point(?:er)?|3[- ]?(?:pt|point)|three|3)s?\s+(?:attempts?|tries)|3pa|fg3a",
        "fg3a",
    ),
    (r"free[- ]?throws?\s+(?:attempts?|tries)|ft\s+attempts?|fta", "fta"),
    (r"(?:field[- ]?goal|fg|shot)s?\s+(?:attempts?|tries)|fga", "fga"),
    (r"attempts?|shots", None),
)
_ATTEMPT_NOUN = "|".join(f"(?:{pattern})" for pattern, _ in _ATTEMPT_NOUNS)
_PER_GAME_TAIL = r"(?P<per_game>\s+(?:per|a|each)\s+game)?"
_MIN_ATTEMPT_PATTERNS = (
    rf"\b(?:min(?:imum)?\.?(?:\s+of)?|(?:a\s+)?floor\s+of|at\s+least|with(?:\s+at\s+least)?)\s+"
    rf"(?P<value>\d+(?:\.\d+)?)\+?\s+(?:or\s+more\s+)?(?P<noun>{_ATTEMPT_NOUN})\b{_PER_GAME_TAIL}",
    rf"\b(?P<value>\d+(?:\.\d+)?)\+?\s+(?:or\s+more\s+)?(?P<noun>{_ATTEMPT_NOUN})\b{_PER_GAME_TAIL}"
    r"\s+(?:min(?:imum)?|minimum\s+required|to\s+qualify)\b",
    rf"\b(?P<value>\d+(?:\.\d+)?)\+\s+(?P<noun>{_ATTEMPT_NOUN})\b{_PER_GAME_TAIL}",
)


def extract_min_attempts(text: str) -> dict | None:
    """Extract a shot-attempt qualifier such as ``minimum 100 attempts``.

    A sample-size qualifier on a shooting-rate leaderboard, distinct from a
    stat threshold: "best three point percentage minimum 100 attempts" ranks
    three-point percentage among players with at least 100 three-point
    attempts. Returns ``{"value", "per_game", "attempt_stat", "span"}``;
    ``attempt_stat`` is ``None`` when the noun does not name a shot type.
    """
    for pattern in _MIN_ATTEMPT_PATTERNS:
        m = re.search(pattern, text)
        if not m:
            continue
        value = float(m.group("value"))
        if value <= 0:
            continue
        noun = m.group("noun")
        attempt_stat = next(
            (stat for noun_pattern, stat in _ATTEMPT_NOUNS if re.fullmatch(noun_pattern, noun)),
            None,
        )
        return {
            "value": value,
            "per_game": bool(m.group("per_game")),
            "attempt_stat": attempt_stat,
            "span": m.span(),
        }
    return None


def text_without_min_attempts(text: str) -> str:
    """*text* with any shot-attempt qualifier blanked out, offsets preserved.

    The qualifier names an attempt stat ("minimum 150 three point attempts")
    that is not the metric being ranked, so metric and threshold detection
    read the question without it.
    """
    qualifier = extract_min_attempts(text)
    if qualifier is None:
        return text
    start, end = qualifier["span"]
    return text[:start] + " " * (end - start) + text[end:]


def extract_min_value(text: str, stat: str | None) -> float | None:
    """Fallback threshold extraction for when extract_threshold_conditions
    finds no stat-aware match.

    Handles stat-less generic patterns (``30+``, ``at least 30``) and bare
    ``N STAT`` phrases using the unified alias table from ``STAT_PATTERN``.
    """
    # Generic stat-less patterns (no stat word adjacent to number).
    # The (?!\s+games?\b) guard keeps a games-played minimum ("at least 50
    # games") out of the stat threshold: that is a sample-size qualifier, not a
    # per-game stat cutoff, and extract_min_games picks it up instead. A stat
    # word between the number and "games" ("at least 30 point games") still
    # reads as a threshold because the lookahead only rejects a bare "games".
    _NOT_GAMES = r"(?!\s+games?\b)"
    patterns = [
        rf"\b(\d+){_NOT_GAMES}\+",
        rf"\bat least (\d+)(?!\d){_NOT_GAMES}(?!\s+times?\b)",
        rf"\bminimum (\d+){_NOT_GAMES}\b",
        rf"\bmin(?:imum)? (\d+){_NOT_GAMES}\b",
        rf"\b(\d+){_NOT_GAMES}\s+or\s+more\b",
    ]
    for pattern in patterns:
        for m in re.finditer(pattern, text):
            # "30 points 3+ times", "30 points in 3 or more games": a count of
            # games after a stated stat floor, not a 3-point floor (every game
            # was listed).
            if _COUNT_NOUN_AFTER.match(text, m.end()) and _STATED_FLOOR_BEFORE.search(
                text[: m.start()]
            ):
                continue
            return float(m.group(1))

    if stat is None:
        return None

    # Bare N STAT — uses the unified alias table instead of per-stat
    # hardcoded patterns.  Order matters: "N STAT games" is more specific
    # than bare "N STAT", so try it first.
    # Guard against matching count/limit numbers that happen to precede
    # a stat word (e.g. "last 10 scoring" where 10 is last_n, not a threshold).
    _CG = r"(?<!last )(?<!past )(?<!top )(?<!first )(?<!bottom )"
    # "LeBron 2015-16 points": the season's closing year is not a "16 points"
    # floor.
    _CG += r"(?<!\d-)(?<!\d–)"
    bare_patterns = [
        rf"{_CG}\b(\d+)\s+{STAT_PATTERN}\s+games?\b",  # "30 point games"
        rf"{_CG}\b(\d+)-{STAT_PATTERN}\s+games?\b",  # "30-point games"
        rf"{_CG}\b(\d+)\s+(?:made\s+)?{STAT_PATTERN}\b",  # "30 points", "5 made threes"
        rf"{_CG}\b(\d+)-{STAT_PATTERN}\b",  # "30-points"
    ]
    for pattern in bare_patterns:
        for m in re.finditer(pattern, text):
            if detect_stat(m.group(2)) != stat:
                continue
            # "best 5 scoring games" counts games; "best 50 point games" is a floor.
            if _RANKED_BEFORE.search(text[: m.start()]) and _STAT_ACTIVITY.fullmatch(m.group(2)):
                continue
            return float(m.group(1))

    return None


_COUNTED_EXACTLY_AFTER = re.compile(
    r"\s*exactly\s*\d+(?:\.\d+)?\s+(?:different\s+|separate\s+)?(?:times?|games?)\b"
)
_NUMBER_BEFORE_STAT = re.compile(r"\d\+?\s*-?\s*$")
_COUNT_NOUN_AFTER = re.compile(r"\s*(?:different\s+|separate\s+)?(?:games?|times?)\b")
_STATED_FLOOR_BEFORE = re.compile(rf"\b\d+\+?\s*-?\s*{STAT_PATTERN}\b")
_RANKED_BEFORE = re.compile(r"\b(?:best|worst|highest|lowest|biggest|greatest)\s*$")
_STAT_ACTIVITY = re.compile(
    r"(?:scoring|rebounding|passing|shooting|assisting|blocking|stealing|playmaking)"
)


def detect_home_away(text: str) -> tuple[bool, bool]:
    # "Away from home" names one venue; its final word is not a home filter.
    venue_text = re.sub(r"\baway\s+from\s+home\b", "away", text)
    home_only = bool(re.search(r"\bhome\b", venue_text))
    away_only = bool(re.search(r"\baway\b|\broad\b", venue_text))
    return home_only, away_only


_OPPONENT_QUALITY_PATTERNS = [
    (rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}contenders\b", "contenders"),
    (rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}good\s+teams\b", "good teams"),
    (rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}bad\s+teams\b", "bad teams"),
    (rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}top\s+teams\b", "top teams"),
    (rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}best\s+teams\b", "top teams"),
    (rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}top[- ]10\s+teams\b", "top 10 teams"),
    (rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}top[- ]5\s+teams\b", "top 5 teams"),
    (
        rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}top[- ]seeded\s+teams\b",
        "top seeded teams",
    ),
    *[(pattern, "playoff teams") for pattern in _PLAYOFF_TEAM_OPPONENT_QUALITY_PATTERNS],
    *[(pattern, "non-playoff teams") for pattern in _NON_PLAYOFF_TEAM_OPPONENT_QUALITY_PATTERNS],
    (rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}winning\s+teams\b", "winning teams"),
    (rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}losing\s+teams\b", "losing teams"),
    (
        rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}teams?\s+(?:over|above)\s+\.500\b",
        "teams over .500",
    ),
    (
        rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}teams?\s+\.500\s+or\s+worse\b",
        "teams .500 or worse",
    ),
    (
        rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}teams?\s+(?:under|below)\s+\.500\b",
        "teams under .500",
    ),
    (rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}top[- ]10\s+defenses\b", "top-10 defenses"),
    (rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}top\s+defenses\b", "top-10 defenses"),
]


# "vs top 5 offenses", "vs bottom 10 defenses", "vs elite defenses": a group
# ranked by the season's offensive or defensive rating. A bare "top"/"good"
# is the top 10, "elite" the top 5, and "bad"/"worst" the bottom 10.
_RATING_GROUP = re.compile(
    rf"\b{_OPPONENT_QUALITY_PREFIX_PATTERN}"
    r"(?:(?P<rank>top|bottom|best|worst)[- ]?(?P<n>\d{1,2})"
    r"|(?P<word>top|best|elite|great|good|strong|bottom|worst|bad|poor|weak))\s+"
    r"(?P<side>defens|offens)(?:es|ive\s+teams)\b"
)
_RATING_LOW_WORDS = {"bottom", "worst", "bad", "poor", "weak"}


def _rating_group(text: str) -> dict | None:
    m = _RATING_GROUP.search(text)
    if not m:
        return None
    word = m.group("rank") or m.group("word")
    count = int(m.group("n")) if m.group("n") else (5 if word == "elite" else 10)
    if not 1 <= count <= 30:
        return None
    low = word in _RATING_LOW_WORDS
    side = "defenses" if m.group("side") == "defens" else "offenses"
    return {
        "type": "opponent_quality",
        "surface_term": f"{'bottom' if low else 'top'}-{count} {side}",
        "definition": {
            "metric": "def_rating_rank" if side == "defenses" else "off_rating_rank",
            "operator": "bottom_n" if low else "top_n",
            "value": count,
            "source": "team_season_advanced",
            "snapshot": "latest_regular_season",
        },
    }


def detect_opponent_quality(text: str) -> dict | None:
    rating = _rating_group(text)
    if rating is not None:
        return rating
    patterns = _OPPONENT_QUALITY_PATTERNS
    for pattern, term in patterns:
        if re.search(pattern, text):
            policy = OPPONENT_QUALITY_TERMS[term]
            return {
                "type": "opponent_quality",
                "surface_term": term,
                "definition": dict(policy.resolved_definition),
            }
    return None


def opponent_quality_span_end(text: str, pos: int) -> int | None:
    """End of an opponent-quality phrase ("vs playoff teams") starting at ``pos``.

    "top" terms are left out: "vs top 5 teams" after a stat bound routes to
    an occurrence leaderboard, and top-10 defenses are not served yet.
    """
    if _RATING_GROUP.match(text, pos):
        return None
    for pattern, term in _OPPONENT_QUALITY_PATTERNS:
        m = re.compile(pattern).match(text, pos)
        if m:
            return None if term.startswith("top") else m.end()
    return None


def build_opponent_quality_note(opponent_quality: dict | None = None) -> str | None:
    del opponent_quality
    # Opponent-quality filters are represented as applied-filter chips in
    # result metadata, so repeating them as notes only leaks implementation
    # detail into the user-facing UI.
    return None


def detect_wins_losses(text: str) -> tuple[bool, bool]:
    # "win-loss record" names the record basis, not two sample predicates.
    # Keep genuine outcome clauses elsewhere in the same question.
    text = re.sub(r"\bwin[\s-]+loss\s+record\b", "record", text)
    wins_only = bool(re.search(r"\bwins?\b|\bwon\b", text))
    losses_only = bool(
        re.search(r"\bloss(?:es)?\b|\blost\b", text)
        # "... but loses", "and the Lakers lose": a loss clause on the sample.
        # Not "win and lose" (both outcomes) or a record ranking, where the
        # clause is not a sample filter.
        or (
            re.search(r"\b(?:but|and)\s+(?:(?:the\s+)?[\w.']+\s+)?los(?:e|es)\b", text)
            and not wins_only
            and not re.search(r"\b(?:best|worst)\s+records?\b", text)
        )
        # "how many times did the Lakers lose (on the road)", "how often do
        # they lose": the question's verb is the outcome.
        or (
            re.search(r"\bhow\s+(?:many|often)\b", text)
            and re.search(r"\b(?:did|do|does)\s+(?:(?:the\s+)?[\w.']+\s+){1,3}?lose\b", text)
            and not wins_only
        )
    )
    return wins_only, losses_only


def detect_clutch(text: str) -> bool:
    """Detect clutch context filter.

    Surface forms: ``clutch``, ``in the clutch``, ``clutch time``,
    ``late-game`` / ``late game``.
    """
    return bool(
        re.search(r"\bclutch\b|\bin\s+the\s+clutch\b|\bclutch\s+time\b|\blate[- ]game\b", text)
    )


def detect_back_to_back(text: str) -> bool:
    """Detect back-to-back schedule context filters."""
    return bool(
        re.search(
            r"\b(?:back[- ]to[- ]backs?|b2b)\b"
            r"|\bsecond\s+of\s+(?:a\s+)?(?:back[- ]to[- ]back|b2b)\b",
            text,
        )
    )


def detect_rest_days(text: str) -> str | int | None:
    """Detect rest-context filters.

    Returns ``"advantage"`` / ``"disadvantage"`` for relative rest phrases,
    or an integer for specific-day-rest phrases such as ``on 2 days rest``.
    """
    if re.search(r"\brest\s+advantage\b", text):
        return "advantage"
    if re.search(r"\brest\s+disadvantage\b", text):
        return "disadvantage"
    if re.search(r"\b(?:on|with|after)\s+no\s+rest\b", text):
        return 0

    number_words = {
        "zero": 0,
        "one": 1,
        "two": 2,
        "three": 3,
        "four": 4,
        "five": 5,
    }
    word_pattern = "|".join(number_words)

    m = re.search(r"\b(?:on|with|after)\s+(\d+)\s+days?\s+rest\b", text)
    if m:
        return int(m.group(1))

    m = re.search(rf"\b(?:on|with|after)\s+({word_pattern})\s+days?\s+rest\b", text)
    if m:
        return number_words[m.group(1)]

    return None


def detect_one_possession(text: str) -> bool:
    """Detect one-possession game context filters."""
    return bool(
        re.search(
            r"\bone[- ]possession(?:\s+games?)?\b|\bwithin\s+one\s+possession\b",
            text,
        )
    )


def detect_nationally_televised(text: str) -> bool:
    """Detect national-TV context filters."""
    return bool(
        re.search(
            r"\bnationally\s+televised\b|\bon\s+national\s+tv\b|\bnational\s+tv\b",
            text,
        )
    )


def detect_role(text: str) -> str | None:
    """Detect starter/bench role filters for player-context queries."""
    if re.search(r"\bas\s+(?:a\s+)?starter\b|\bstarting\b|\bstarters?\b", text):
        return "starter"
    if re.search(r"\boff\s+the\s+bench\b|\bcoming\s+off\s+the\s+bench\b", text):
        return "bench"
    if re.search(r"\bbench\b|\breserve\b", text):
        return "bench"
    return None


def detect_quarter(text: str) -> str | None:
    """Detect quarter-level context filters.

    Surface forms: ``1st quarter`` / ``first quarter`` through
    ``4th quarter`` / ``fourth quarter``, plus ``overtime`` / ``OT``.
    """
    patterns = (
        (r"\b(?:1st|first)\s+quarters?\b|\bq1\b", "1"),
        (r"\b(?:2nd|second)\s+quarters?\b|\bq2\b", "2"),
        (r"\b(?:3rd|third)\s+quarters?\b|\bq3\b", "3"),
        (r"\b(?:4th|fourth)\s+quarters?\b|\bq4\b", "4"),
        (r"\b(?:overtime|ot)\b", "OT"),
    )
    for pattern, value in patterns:
        if re.search(pattern, text):
            return value
    return None


def detect_half(text: str) -> str | None:
    """Detect half-level context filters.

    Surface forms: ``first half`` / ``1st half`` and
    ``second half`` / ``2nd half``.
    """
    if re.search(r"\b(?:1st|first)\s+(?:half|halves)\b", text):
        return "first"
    if re.search(r"\b(?:2nd|second)\s+(?:half|halves)\b", text):
        return "second"
    return None


def build_period_filter_note(
    quarter: str | None = None,
    half: str | None = None,
) -> str | None:
    """Describe quarter/half filters that cannot execute on a selected route.

    The parser recognizes these surface forms. Unsupported route combinations
    fail closed with ``filter_not_supported`` instead of returning unfiltered
    full-game results.
    """
    if quarter is not None:
        return (
            "quarter filter is not supported with current data; try removing this filter "
            "or asking for full-game stats."
        )
    if half is not None:
        return (
            "half filter is not supported with current data; try removing this filter "
            "or asking for full-game stats."
        )
    return None


def detect_on_off(text: str) -> dict | None:
    """Detect single-player on/off phrasing."""
    from nbatools.commands._teammate_resolution import _only_the_name, requested_scalar_absence

    # Explicit bench location/time is within-game presence. It cannot become a
    # whole-game DNP or reported-reason predicate. Keep role phrases such as
    # OFF THE BENCH and team bench scoring on their existing routes.
    if re.search(
        r"\bon\s+(?:(?:the|his|her|their)\s+)?bench\b"
        r"|\bduring\s+(?:(?:the|his|her|their)\s+)?bench\s+(?:minutes?|stints?|time)\b",
        text,
    ):
        return {"lineup_members": [], "presence_state": "off"}

    # An explicit WITH-name-SITTING clause describes whole-game absence.
    # Bare "Davis sitting" and explicit court/on-off requests keep their
    # existing on-court meaning; no participation fact can answer those.
    scalar_absence = requested_scalar_absence(text)
    if scalar_absence and not re.search(r"\b(?:court|floor|on\s*(?:/|-|\s)\s*off)\b", text):
        text = scalar_absence.mask_clause(text)

    player_fragment = r"[\w .&'\-]+?"
    court_states = list(re.finditer(r"\b(on|off)\s+(?:the\s+)?(?:court|floor)\b", text))
    comparison = re.search(
        r"\bon\s+(?:the\s+)?(?:court|floor)\s+(?:vs\.?|versus)\s+"
        r"off\s+(?:the\s+)?(?:court|floor)\b",
        text,
    )
    if len(court_states) > 1 and not (len(court_states) == 2 and comparison):
        return {"lineup_members": [], "presence_state": "both"}
    # Read owned court conditions before broad subject phrases. An unresolved
    # target remains unresolved; finding another player elsewhere is not repair.
    explicit = list(
        re.finditer(
            rf"\b(?P<mode>with|without|when|whenever|while|if)\s+"
            rf"(?P<target>{player_fragment})\s+(?:(?:is|was|were)\s+)?"
            r"(?P<state>on|off)\s+(?:the\s+)?(?:court|floor)\b",
            text,
        )
    )
    if explicit:
        clause = explicit[0]
        state = clause.group("state")
        if clause.group("mode") == "without":
            state = "off" if state == "on" else "on"
        target = clause.group("target").strip()
        player = detect_player(target)
        if len(explicit) != 1 or not player or not _only_the_name(target, player):
            return {"lineup_members": [], "presence_state": state}
        if state == "on" and re.search(
            r"\b(?:vs\.?|versus)\s+off\s+(?:the\s+)?(?:floor|court)\b", text
        ):
            state = "both"
        return {"lineup_members": [player], "presence_state": state}
    phrase_patterns = (
        (rf"\b({player_fragment})\s+on\s+(?:the\s+)?court\b", "on"),
        (rf"\b({player_fragment})\s+off\s+(?:the\s+)?court\b", "off"),
        (rf"\b({player_fragment})\s+sitting\b", "off"),
    )

    for pattern, presence_state in phrase_patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        fragment = match.group(1).strip()
        player = detect_player(fragment)
        # Bare syntax is one person's name with optional summary words, not
        # a license to search across another subject or an unread condition.
        bare_name = re.sub(
            r"\b(?:(?:net|offensive|defensive)\s+rating|stats|statistics)\b", "", fragment
        ).strip()
        if player and not _only_the_name(bare_name, player):
            return {"lineup_members": [], "presence_state": presence_state}
        if player:
            if presence_state == "on" and re.search(
                r"\b(?:vs\.?|versus)\s+off\s+(?:the\s+)?(?:floor|court)\b", text
            ):
                presence_state = "both"
            return {
                "lineup_members": [player],
                "presence_state": presence_state,
            }

    if re.search(r"\bon\s*(?:/|-|\s)\s*off\b", text):
        player = detect_player(text)
        if player:
            return {
                "lineup_members": [player],
                "presence_state": "both",
            }

    return None


def build_on_off_note(
    lineup_members: list[str] | None = None,
    presence_state: str | None = None,
) -> str | None:
    """Describe the coverage-gated on/off execution contract."""
    if not lineup_members or presence_state is None:
        return None
    return (
        "on_off: source-backed execution is coverage-gated; requests fail closed when "
        "trustworthy on/off rows are unavailable for the requested slice"
    )


DEFAULT_STRETCH_WINDOW = 10
_UNSIZED_STRETCH = re.compile(
    r"\b(?:best|hottest|worst|coldest|greatest|top|poorest|ugliest)\b"
    r"(?:\s+[a-z0-9%.'/-]+){0,3}?\s+stretch(?:es)?\b"
)
# "down the stretch" is late-game play and "stretch run" the end of a season.
_NOT_A_ROLLING_STRETCH = re.compile(
    r"\b(?:down|in)\s+the\s+stretch\b|\bstretch\s+run\b"
    # "stretch four" / "stretch big" are positions.
    r"|\bstretch\s+(?:four|4|five|5|bigs?|forwards?)\b"
)


def _extract_stretch_window_size(text: str) -> int | None:
    explicit = _extract_explicit_window_size(text)
    if explicit is not None:
        return explicit
    # "Celtics best stretch" names no length; rank 10-game windows and say so.
    if _UNSIZED_STRETCH.search(text) and not _NOT_A_ROLLING_STRETCH.search(text):
        return DEFAULT_STRETCH_WINDOW
    return None


def _extract_explicit_window_size(text: str) -> int | None:
    patterns = (
        r"\b(\d+)\s*(?:-\s*|\s+)games?(?:\s+[a-z0-9%.'/-]+){0,3}\s+stretch(?:es)?\b",
        r"\brolling\s+(\d+)\s*(?:-\s*|\s+)games?\b",
        r"\brolling\s+(\d+)\s+games?\b",
    )
    for pattern in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        value = int(match.group(1))
        return value if value > 0 else None
    return None


# Shooting rates only when "shooting" names the stretch ("3 point shooting
# stretch"), never "by a shooting guard" or "scoring stretch while shooting".
_SIZE_GAP = r"(?:\s+\d+\s*(?:-\s*|\s+)games?)?\s+"
_STRETCH_SHOOTING_PATTERNS = (
    (rf"\btrue\s+shooting{_SIZE_GAP}stretch", "ts_pct"),
    (rf"\beffective\s+(?:field\s+goal\s+)?shooting{_SIZE_GAP}stretch", "efg_pct"),
    (rf"\b(?:3|three)[\s-]?(?:point|pt)?s?\s+shooting{_SIZE_GAP}stretch", "fg3_pct"),
    (rf"\bfree[\s-]?throw\s+shooting{_SIZE_GAP}stretch", "ft_pct"),
    (rf"\bshooting{_SIZE_GAP}stretch", "fg_pct"),
)
_STRETCH_GROUP_WORDS = (
    r"(?:rookies?|sophomores?|(?:point|shooting)\s+guards?|guards?"
    r"|(?:small|power)\s+forwards?|forwards?|centers?|bigs?|wings?|bench\s+players?"
    r"|reserves?|starters?)"
)
# Player groups a player stretch ranking cannot filter to, named as the subject:
# "by a rookie", "among guards", "which centers", "rookie's best stretch".
_STRETCH_PLAYER_GROUP = re.compile(
    rf"\b(?:by|for|among|of|from)\s+(?:a|an|the|all|any)?\s*{_STRETCH_GROUP_WORDS}\b"
    rf"|\b(?:which|what)\s+{_STRETCH_GROUP_WORDS}\b"
    rf"|^(?:the\s+)?{_STRETCH_GROUP_WORDS}(?:'s)?\s+(?:with\s+the\s+)?"
    r"(?:best|top|hottest|worst|coldest)\b"
)
# Worst grades the stretch unless it describes the opponent: "LeBron worst 5
# game 3 point shooting stretch", not "best stretch against the worst teams".
_OPPONENT_GRADE = re.compile(
    r"\b(?:against|vs\.?|versus|facing|over|beating|beat)\s+(?:the\s+)?"
    r"(?:worst|coldest|poorest|ugliest|bad|best|good|top|bottom|weak|strong|elite|tough)\b"
)


def stretch_text_without_opponent_grades(text: str) -> str:
    """The question with opponent grades ("against the worst teams") removed."""
    return _OPPONENT_GRADE.sub(" ", text)


_STRETCH_GRADE = re.compile(r"\b(?:(worst|coldest|poorest|ugliest|bad)|best|hottest|greatest)\b")
_STRETCH_ANCHOR = re.compile(r"\bstretch(?:es)?\b|\brolling\b")


def stretch_grade_is_worst(text: str, *, team: bool = False) -> bool | None:
    """True for worst, False for best, None when no grade is named.

    The grade nearest before the stretch ("LeBron best 5 game stretch with the
    worst teammates" is best) decides; with none there, the first grade left
    after opponent grades are removed.
    """
    graded = stretch_text_without_opponent_grades(text)
    anchor = _STRETCH_ANCHOR.search(graded)
    grades = [m for m in _STRETCH_GRADE.finditer(graded) if team or m.group(0) != "bad"]
    before = [m for m in grades if anchor and m.start() < anchor.start()]
    chosen = before[-1] if before else (grades[0] if grades else None)
    if chosen is None:
        return None
    return chosen.group(1) is not None


# Opponent descriptions no filter understands ("against the worst defenses").
_STRETCH_OPPONENT_DESCRIPTION = re.compile(
    r"\b(?:against|vs\.?|versus|facing|over|beating|beat)\s+(?:the\s+)?"
    r"(?:worst|best|bad|good|top|bottom|weak|strong|elite|tough)\s+[a-z-]+"
)


def detect_stretch_query(text: str) -> dict | None:
    """Detect rolling-window stretch leaderboard queries."""
    stretch_marker = bool(re.search(r"\bstretch(?:es)?\b", text))
    rolling_marker = bool(re.search(r"\brolling\b", text))
    if not stretch_marker and not rolling_marker:
        return None

    window_size = _extract_stretch_window_size(text)
    if window_size is None:
        return None

    if re.search(r"\b(?:winning|losing)\s+streak\b", text):
        return None

    shooting_match = next(
        (
            (key, match)
            for pattern, key in _STRETCH_SHOOTING_PATTERNS
            if (match := re.search(pattern, text))
        ),
        None,
    )
    shooting = shooting_match[0] if shooting_match else None
    if re.search(r"\bgame\s+score\b", text):
        stretch_metric = "game_score"
    elif shooting is not None:
        # "best 3 point shooting stretch" is 3P%, not points.
        stretch_metric = shooting
    else:
        explicit_stat = detect_stat(text)
        if explicit_stat is not None:
            stretch_metric = explicit_stat
        elif re.search(r"\b(?:efficient|efficiency)\b", text):
            stretch_metric = "ts_pct"
        else:
            stretch_metric = "game_score"

    return {
        "window_size": window_size,
        "stretch_metric": stretch_metric,
        "metric_span": shooting_match[1].span() if shooting_match else None,
        "window_defaulted": _extract_explicit_window_size(text) is None,
        "worst": bool(stretch_grade_is_worst(text)),
        "opponent_description": (
            desc.group(0).strip()
            if (desc := _STRETCH_OPPONENT_DESCRIPTION.search(text))
            and detect_opponent_quality(text) is None
            else None
        ),
        "player_group": (
            re.search(_STRETCH_GROUP_WORDS, group.group(0)).group(0)
            if (group := _STRETCH_PLAYER_GROUP.search(text))
            else None
        ),
    }


def detect_team_rolling_stretch_boundary(text: str) -> bool:
    """Detect explicit team-scoped rolling-stretch wording.

    Team rolling-window leaderboards do not have a route/result contract yet.
    This detector only covers clear generic team scope so player rolling-stretch
    queries continue to use ``player_stretch_leaderboard``.
    """
    if detect_stretch_query(text) is None:
        return False

    team_scope_patterns = (
        r"\bwhich\s+teams?\b",
        r"\bteams?\s+have\b",
        r"\bteam\s+\d+\s*(?:-\s*|\s+)games?\b",
        r"\b\d+\s*(?:-\s*|\s+)games?\s+team\b",
        r"\bstretch(?:es)?\s+by\s+(?:a\s+)?team\b",
        r"\bby\s+(?:a\s+|any\s+)?team\b",
        r"\bteams?\s+with\b",
        r"\bteams?\s+(?:best|top|hottest|worst|coldest|longest)\b",
        # "best team shooting stretch"
        r"\b(?:best|top|worst|hottest|coldest)\s+team\s+(?:[a-z0-9%-]+\s+){0,3}stretch(?:es)?\b",
    )
    return any(re.search(pattern, text) for pattern in team_scope_patterns)


_TEAM_STRETCH_METRIC_PATTERNS = (
    (r"\bnet\s+rating\b", "net_rating"),
    (r"\b(?:offensive|off)\s+rating\b", "off_rating"),
    (r"\b(?:defensive|def)\s+rating\b", "def_rating"),
    (r"\b(?:points?\s+allowed|allow(?:ed|ing)?|defen[cs]e|defensive)\b", "opp_pts"),
    (
        r"\b(?:point\s+differential|differential|margin|plus[\s-]?minus|\+/-)\b",
        "plus_minus",
    ),
    (
        r"\b(?:3|three)[\s-]?(?:point|pt)?\s+(?:shooting|percentage|pct)\b|\b3p%|\bfg3\s*%",
        "fg3_pct",
    ),
    (r"\bthrees\b|\b3s\b|\b(?:3|three)[\s-]?pointers\b", "fg3m"),
    (r"\bfree[\s-]?throw\b", "ft_pct"),
    (r"\b(?:efficient|efficiency|true\s+shooting)\b", "ts_pct"),
    (r"\bshooting\b", "fg_pct"),
    (r"\b(?:scoring|offensive|offense|points?)\b", "pts"),
    (r"\brebound(?:ing|s)?\b", "reb"),
    (r"\bassists?\b", "ast"),
    (r"\bturnovers?\b", "tov"),
    (r"\bsteals?\b", "stl"),
    (r"\bblocks?\b", "blk"),
)
# "lowest"/"most" name the end of the raw number, not good or bad.
_TEAM_STRETCH_LOW = re.compile(r"\b(?:lowest|fewest|least|min(?:imum)?)\b")
# "most defensive"/"least efficient" grade the team, not the raw number.
_TEAM_STRETCH_QUALITY = re.compile(
    r"\b(most|least)\s+(?:efficient|efficiency|defensive|offensive|dominant)\b"
)
_TEAM_STRETCH_HIGH = re.compile(
    r"\b(?:highest|most|max(?:imum)?)\b(?!\s+(?:efficient|efficiency|defensive|offensive))"
)
_TEAM_STRETCH_LOWER_IS_BETTER = {"opp_pts", "tov", "def_rating"}


def detect_team_stretch_request(text: str) -> dict | None:
    """Metric and direction of a team rolling stretch ("Celtics best 10 game stretch").

    A team's "best stretch" with no stat named means its best record over the
    window. A named stat the team route cannot rank (Game Score, minutes) is
    passed through so the route refuses it rather than ranking by record.
    ``None`` when the text is not a rolling-stretch query.
    """
    if detect_stretch_query(text) is None:
        return None
    if re.search(r"\bgame\s+score\b", text):
        metric = "game_score"
    else:
        metric = next(
            (key for pattern, key in _TEAM_STRETCH_METRIC_PATTERNS if re.search(pattern, text)),
            detect_stat(text) or "wins",
        )
    quality = _TEAM_STRETCH_QUALITY.search(text)
    grade = stretch_grade_is_worst(text, team=True)
    if grade is True:
        worst = True
    elif quality:
        worst = quality.group(1) == "least"
    elif grade is False:
        worst = False
    elif _TEAM_STRETCH_LOW.search(text):
        worst = metric not in _TEAM_STRETCH_LOWER_IS_BETTER
    elif _TEAM_STRETCH_HIGH.search(text):
        worst = metric in _TEAM_STRETCH_LOWER_IS_BETTER
    else:
        worst = False
    return {"metric": metric, "worst": worst}


_LINEUP_MEMBER_SPAN_RE = re.compile(
    r"\b(?:with|featuring|including)\s+(.+?)"
    r"(?=\s+(?:in|during|for|since|this|last|over|at|on|from|who|that|together"
    r"|lineups?|units?|combos?|minimum|min|playing|play|played)\b|\s+\d|[?!,.;]?$)"
)
_LINEUP_MEMBER_SPLIT_RE = re.compile(r"\s*(?:,|&|\band\b|\bplus\b)\s*")


def _lineup_member_phrases(text: str) -> list[tuple[int, str]]:
    """Phrases listed after "with" ("with brunson and hart" -> brunson, hart)."""
    match = _LINEUP_MEMBER_SPAN_RE.search(text)
    if not match:
        return []
    phrases = []
    span_start = match.start(1)
    for piece in _LINEUP_MEMBER_SPLIT_RE.split(match.group(1)):
        piece = piece.strip()
        if piece:
            phrases.append((text.find(piece, span_start), piece))
    return phrases


def _extract_player_mentions(text: str) -> list[str]:
    """Lineup members, in question order, resolved by the shared resolver.

    Full names and aliases anywhere in the question count. A listed member
    phrase ("with brunson and hart") that is only a last name resolves through
    ``resolve_player``; when that name belongs to several players it is kept as
    typed, so the lineup keeps its size and matches no real unit instead of
    silently answering for the members that did resolve.
    """
    players = resolve_players_in_query(text)
    extra: list[tuple[int, str]] = []
    for position, phrase in _lineup_member_phrases(text):
        if resolve_players_in_query(phrase):
            continue
        result = resolve_player(phrase)
        if result.is_confident:
            extra.append((position, result.resolved))
        elif result.is_ambiguous or len(player_last_name_candidates(phrase)) > 1:
            extra.append((position, phrase))
    if not extra:
        return players
    # Members found by the full scan keep their order; each phrase-resolved
    # member goes where its phrase sits in the question.
    ordered: list[tuple[int, str]] = []
    for name in players:
        ordered.append((_mention_position(text, name), name))
    ordered.extend(extra)
    result_names: list[str] = []
    for _, name in sorted(ordered, key=lambda item: item[0]):
        if name not in result_names:
            result_names.append(name)
    return result_names


def _mention_position(text: str, name: str) -> int:
    """Earliest position in ``text`` of any word of ``name`` (accents folded)."""
    folded = _normalize_for_matching(text)
    hits = [folded.find(word) for word in _normalize_for_matching(name).split()]
    hits = [hit for hit in hits if hit >= 0]
    return min(hits) if hits else len(text)


def detect_lineup_query(text: str) -> dict | None:
    """Detect lineup and unit phrasing that should route to lineup routes."""
    lineup_marker = bool(re.search(r"\b(?:lineups?|units?|combos?)\b", text))
    together_marker = bool(re.search(r"\btogether\b", text))
    leaderboard_marker = bool(re.search(r"\b(?:best|top|leaders?|highest|lowest)\b", text))
    with_lineup_marker = bool(re.search(r"\blineups?\s+with\b", text))

    if not lineup_marker and not together_marker and not with_lineup_marker:
        return None

    unit_size_match = re.search(r"\b([235])\s*(?:-\s*|\s+)man\b", text)
    unit_size = int(unit_size_match.group(1)) if unit_size_match else None

    minute_patterns = (
        r"\bat\s+least\s+(\d+)\+?\s+minutes\b",
        r"\bwith\s+(\d+)\+?\s+minutes\b",
        r"\b(\d+)\+\s+minutes\b",
        r"\b(\d+)\s+minutes\b",
    )
    minute_minimum = None
    for pattern in minute_patterns:
        match = re.search(pattern, text)
        if match:
            minute_minimum = int(match.group(1))
            break

    lineup_members = _extract_player_mentions(text)
    if not lineup_marker and not together_marker and len(lineup_members) < 2:
        return None

    route = "lineup_leaderboard"
    if lineup_members and (with_lineup_marker or together_marker) and not leaderboard_marker:
        route = "lineup_summary"

    if unit_size is None and lineup_members:
        unit_size = len(lineup_members)

    return {
        "route": route,
        "lineup_members": lineup_members,
        "unit_size": unit_size,
        "minute_minimum": minute_minimum,
    }


def build_lineup_note(
    lineup_members: list[str] | None = None,
    unit_size: int | None = None,
    minute_minimum: int | None = None,
) -> str | None:
    """Describe missing lineup coverage honestly."""
    if not lineup_members and unit_size is None and minute_minimum is None:
        return None
    return (
        "lineup: trusted league_lineup_viz coverage is unavailable for the requested slice; "
        "unsupported route response returned"
    )


def build_game_context_filter_notes(
    *,
    back_to_back: bool = False,
    rest_days: str | int | None = None,
    one_possession: bool = False,
    nationally_televised: bool = False,
) -> list[str]:
    """Describe schedule-context filters that cannot execute on a route.

    Unsupported route combinations fail closed with ``filter_not_supported``;
    these notes explain how to retry without the blocked filter.
    """
    notes: list[str] = []

    if back_to_back:
        notes.append(
            "back_to_back filter is not supported with current data; try removing this "
            "filter or asking for games without schedule-context filters."
        )
    if rest_days is not None:
        notes.append(
            "rest filter is not supported with current data; try removing this filter "
            "or asking for games without schedule-context filters."
        )
    if one_possession:
        notes.append(
            "one_possession filter is not supported with current data; try removing this "
            "filter or asking for games without close-game filters."
        )
    if nationally_televised:
        notes.append(
            "national_tv filter is not supported with current data; try removing this "
            "filter or asking for games without national-TV filters."
        )

    return notes


def build_role_filter_note(role: str | None = None) -> str | None:
    """Describe a starter/bench role filter blocked on the selected route."""
    if role is None:
        return None
    return (
        f"role filter ({role}) is not supported with current data; try removing this "
        "filter or asking for player stats without starter/bench role filters."
    )


def wants_summary(text: str) -> bool:
    # Word-bounded so `record` does not match `recorded` etc.
    if re.search(
        r"\bsummary\b|\bsummarize\b|\baverage\b|\baverages\b|\bavg\b"
        r"|\brecord\b|\bwhat is the record\b|\bwhat was the record\b",
        text,
    ):
        return True
    # Verb-phrase triggers for summary intent. Word-bounded so that
    # substrings like `perform` don't accidentally match `form`, and tight
    # enough not to pick up `how many` / `how often` (which are counting
    # intents, handled elsewhere).
    if re.search(
        r"\bhow\s+(?:has|have|did|do|does)\s+(?:the\s+)?[\w'\-]+"
        r"(?:\s+[\w'\-]+){0,4}\s+"
        r"(?:perform|performs|performed|play|plays|played|shoot|shoots|shot"
        r"|score|scores|scored|rebound|rebounds|rebounded|done|fared|fare)\b",
        text,
    ):
        return True
    if re.search(r"\brecent\s+form\b|\bform\b", text):
        # Preserve pre-existing `form` / `recent form` detection, but guard
        # with a word boundary so substrings like `perform` do not count.
        return True
    # "LeBron stats in close games / in games with 30 points": the sample's
    # stats, like "stats in wins" (it listed the games).
    if re.search(r"\bstats\s+in\s+(?:close\s+games|blowouts|games\b)", text):
        return True
    # "LeBron stats in December", "stats this month", "stats from January to
    # March": the window's stats, as "stats this season" is (it listed the
    # games).
    if re.search(
        r"\b(?:stats|numbers)\s+(?:(?:so\s+far\s+)?this\s+month|last\s+month"
        r"|(?:in|during|for|over|from|between|since)\s+(?:the\s+months?\s+of\s+)?"
        r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b(?!\.?\s+\d{1,2}\b))",
        text,
    ):
        return True
    # Per-game-average phrasing ("points per game", "Jokic ppg") asks for
    # averages, not a game list.
    if re.search(r"\bper\s+game\b|\bppg\b|\brpg\b|\bapg\b", text):
        return True
    # "Washington defensive rebounds 2026-27 total": the sample's aggregate, not
    # a list of its games. A ranked total ("most total rebounds"), a game or
    # season threshold ("130 total points", "players with ... total") and a
    # two-subject combined total keep their own readings.
    if re.search(r"\btotals?\b", text) and not re.search(
        r"\btotal\s+(?:number|count|games?)\b|\bcombined\b|\btogether\b"
        r"|\b(?:most|fewest|least|highest|lowest|top|leaders?|leading|leads?|led|best|worst"
        r"|rank|ranks|ranked|ranking)\b"
        r"|(?<![\d\-–])(?<!last )(?<!past )(?<!previous )(?!(?:19|20)\d\d\b)\d+(?:\.\d+)?\+?\s+"
        r"(?:\w+\s+){0,2}totals?\b"
        r"|\btotals?\s+(?:of\s+)?(?!(?:19|20)\d\d\b|\d\d(?:\d\d)?[-–]\d\d\b)\d"
        r"|\b(?:players?|teams?|games?)\s+(?:with|where|when|in\s+which)\b",
        text,
    ):
        return True
    return False


def wants_finder(text: str) -> bool:
    """Detect explicit list/finder intent.

    Triggers on phrases like 'show me', 'list', 'find', 'give me',
    'what games', 'which games', 'show all', 'show every', 'show games'.
    """
    explicit_list = bool(
        re.search(
            r"\b(list|find|what\s+games|which\s+games|show\s+all|show\s+every|show\s+games)\b",
            text,
        )
    )
    # Polite response verbs do not select an output grain when the request
    # already names a summary/average. Explicit game-list wording still wins.
    response_command = bool(re.search(r"\b(show\s+me|give\s+me)\b", text))
    # "show 10 LeBron games": a number of games to list.
    return (
        explicit_list
        or show_n_games(text) is not None
        or (response_command and not wants_summary(text))
    )


def wants_count(text: str) -> bool:
    """Detect explicit count intent.

    Triggers on phrases like 'how many', 'how often', 'count', 'number of',
    'total number', 'total count', 'total games'.
    """
    # In "rank players by how often ...", frequency is the ranking metric,
    # not a request to collapse the resulting board to one count.
    rank_frequency = re.search(
        r"\b(?:rank|ranking|order|sort)\b[^?;.]*\bby\s+(?:how\s+often|(?:the\s+)?(?:number|count)\s+of)\b",
        text,
    )
    if rank_frequency and not re.search(r"\bhow\s+many\b", text[: rank_frequency.start()]):
        return False
    # "how many points does X average" asks for a per-game rate, not a
    # count of games — that is summary intent, handled by wants_summary.
    if re.search(r"\bhow\s+many\b[\w\s'\-]*\b(?:do|does|did)\b[\w\s'\-]*\baverages?\b", text):
        return False
    return bool(
        re.search(
            r"\b(how\s+many|how\s+often|count|number\s+of|total\s+(?:number|count|games))\b",
            text,
        )
    )


def detect_season_high_intent(text: str) -> bool:
    """Detect single-game-best / season-high intent.

    Triggers on:
    - 'season high' / 'season-high'
    - 'best game' / 'best single game'
    - 'highest game' / 'highest single game'
    - 'game high' / 'game-high'
    - 'best scoring game(s)'
    - 'top/highest scoring game(s)'
    - 'biggest scoring game(s)'
    - 'most dominant game(s)'
    """
    # The season-type qualifier ("playoff(s)"/"postseason") is captured
    # separately; strip it so it does not split phrases like "best playoff
    # games" / "best playoff performances".
    scan = re.sub(r"\b(?:playoffs?|postseason)\b", " ", text)
    scan = re.sub(r"\s+", " ", scan).strip()

    if re.search(
        r"\b(?:season|career)[- ]?highs?\b"
        r"|\b(?:best|highest)\s+(?:\d{1,2}\s+)?(?:single[- ]?)?games?\b"
        # "top 5 games" ranks like "best 5 games" ("vs Celtics" listed the last 5).
        r"|\btop\s+\d{1,2}\s+(?:single[- ]?)?games\b"
        # "best 5 scoring games" is a top-5 list; "best 50 point games" is a floor.
        rf"|\b(?:top\s+(?:\d{{1,3}}\s+)?|(?:best|highest)\s+(?:\d{{1,3}}\s+(?!(?:points?|pts?)\b))?)"
        rf"(?:single[- ]?)?(?:(?:team|player)\s+)?"
        rf"{STAT_PATTERN}\s+(?:(?:team|player)\s+)?games?\b"
        r"|\bbiggest\s+(?:single\s+)?(?:scoring\s+|triple[- ]double\s+)?games?\b"
        r"|\bmost\s+dominant\s+(?:single\s+)?games?\b"
        r"|\bgame[- ]?high\b"
        # "best/top performances" is the same top-single-game concept as
        # "best games", phrased differently.
        r"|\b(?:best|top|highest|biggest|greatest)\s+(?:single[- ]?)?(?:scoring\s+)?performances?\b"
        r"|\bsingle[- ]?game\s+(?:high|best|record)\b",
        scan,
    ):
        return True

    if detect_stat(scan) is None:
        return False

    single_game_marker = re.search(r"\bin a game\b|\bsingle[- ]game\b", scan)
    ranking_marker = re.search(
        r"\b(?:most|highest|biggest|best|top|leaders?)\b",
        scan,
    )
    if single_game_marker and ranking_marker:
        return True

    stat_games_marker = re.search(
        rf"\b(?:highest|biggest|best)\s+{STAT_PATTERN}\s+games?\b",
        scan,
    )
    return bool(stat_games_marker)


def detect_distinct_player_count(text: str) -> bool:
    """Detect 'how many players' / 'number of players' counting intent.

    Triggers on queries asking for count of distinct players meeting a condition.
    Example: 'How many players have recorded 10+ assists in a game this year?'
    """
    return bool(
        re.search(
            r"\b(?:how\s+many|number\s+of|count(?:\s+of)?)\s+"
            r"(?:(?:distinct|different|unique)\s+)?players?\b(?!\s+games?\b)",
            text,
        )
    )


def detect_distinct_team_count(text: str) -> bool:
    """Detect 'how many teams' counting intent."""
    return bool(
        re.search(
            r"\bhow\s+many\s+teams?\b"
            r"|\bnumber\s+of\s+teams?\b"
            r"|\bcount\s+(?:of\s+)?(?:distinct\s+)?teams?\b",
            text,
        )
    )


def wants_recent_form(text: str) -> bool:
    return bool(re.search(r"\b(recent form|form)\b", text))


def wants_split_summary(text: str) -> bool:
    return "split" in text or detect_split_type(text) is not None


# -- Playoff series situations --------------------------------------------

_SERIES_GAME_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
}
_SERIES_GAME_TOKEN = r"(?:[1-7]|one|two|three|four|five|six|seven)"
# What follows a game number when it is a count or a stat, not a series game:
# "game 5 3 pointers", "games 2 and 3 steals", "game 3 times". A year
# ("game 7s 2016") or "2 seasons ago" is not a count.
_NOT_A_SERIES_GAME_TAIL = (
    r"(?!\s*(?:\+|-|\.\d|\d(?!\d{3}\b|\d{3}-|\s+(?:seasons?|years?|postseasons?)\s+ago\b)|"
    r"or\s+(?:more|fewer|less)|times?\b|straight\b|in\s+a\s+row\b|made\b|from\s+(?:three|3)\b|"
    rf"games?\b|days?\b|seasons?\b|{STAT_PATTERN}))"
)
# "game 7", "game sevens", "a game 6". "games 5 3 pointers" and "last 10
# games 3 pointers" are counts, so a lone number takes the singular "game".
_SERIES_GAME_NUMBER = re.compile(
    rf"\bgame\s*(?:#\s*)?({_SERIES_GAME_TOKEN})(?:s|es)?\b" + _NOT_A_SERIES_GAME_TAIL
)
# "games 2 and 3", "game 6 or game 7", "games 1 through 5", "games 5-7".
_SERIES_GAME_SET = re.compile(
    rf"\bgames?\s*({_SERIES_GAME_TOKEN})(?:s|es)?\s*"
    r"(?:(,|and|&|or)\s*(?:game\s*)?|(through|thru|to|-|–)\s*(?:game\s*)?)"
    rf"({_SERIES_GAME_TOKEN})(?:s|es)?\b" + _NOT_A_SERIES_GAME_TAIL
)
_SERIES_ELIMINATION = re.compile(
    r"\b(?:elimination\s+games?|facing\s+elimination|faced\s+elimination|"
    r"on\s+the\s+brink\s+of\s+elimination|do[\s-]or[\s-]die|must[\s-]win\s+games?|"
    r"with\s+(?:their|his|the)\s+season\s+on\s+the\s+line)\b"
)
_SERIES_CLOSEOUT = re.compile(
    r"\b(?:close[\s-]?out\s+games?|closeout\s+opportunit(?:y|ies)|"
    r"(?:series[\s-])?clinching\s+games?|chances?\s+to\s+(?:close\s+out|clinch)(?:\s+a\s+series)?)\b"
)
_SERIES_DECIDING = re.compile(
    r"\b(?:winner[\s-]take[\s-]all(?:\s+games?)?|deciding\s+games?|decisive\s+games?)\b"
)
_SERIES_SCORE = re.compile(
    r"\b(?:(leading|up|ahead)|(trailing|down|behind)|(tied))"
    r"(?:\s+in\s+(?:the|a)\s+series)?\s+([0-3])\s*[-–]\s*([0-3])\b"
    r"(?!\s*(?:in\s+(?:the\s+)?(?:first|second|third|fourth|1st|2nd|3rd|4th)\s+quarter|run\b))"
)
# "game 2 of a back to back", "game 3 of the road trip" are not series games.
_NOT_A_SERIES_GAME = re.compile(
    r"\s+(?:of|in)\s+(?:a|an|the|this|their|his)?\s*"
    r"(?:back[\s-]to[\s-]backs?|b2bs?|road\s+trips?|homestands?|home\s+stands?|trips?|seasons?)\b"
    r"|\s+of\s+(?:the|their|his|its)\s+(?:last|past)\b"
)
# "up 2-0 in the season series" or "on the season" is not a playoff series;
# "tied 2-2 after the first quarter" and "down 0-3 in their last 3" are not either.
_NOT_A_SERIES_SCORE = re.compile(
    r"\s+(?:(?:in|on|for)\s+(?:the|their|a)\s+season\b"
    r"|(?:in|after|through|at)\s+(?:the\s+)?(?:first|second|third|fourth|1st|2nd|3rd|4th)\b"
    r"|(?:at|by)\s+(?:the\s+)?half(?:time)?\b"
    r"|in\s+(?:the|their|his|its)\s+(?:last|past|first)\b"
    r"|(?:in|on|over)\s+(?:the|their|this|a)\s+(?:road\s+trip|homestand|stretch|month|week)\b)"
)
# Series-level outcomes: "came back from 3-1 down", "blew a 3-1 lead".
_SERIES_SCORE_TEXT = r"([0-3])\s*[-–]\s*([0-3])"
_SERIES_COMEBACK = re.compile(
    r"\b(?:came\s+back\s+from|come\s+back\s+from|comebacks?\s+from|overc[ao]me|"
    r"rallied\s+from|rally\s+from)\b[^.?!]{0,25}?\b" + _SERIES_SCORE_TEXT + r"\b"
    r"|\b" + _SERIES_SCORE_TEXT + r"\s+(?:series\s+)?comebacks?\b"
)
_SERIES_BLOWN = re.compile(
    r"\b(?:blew|blown|blow|blowing|squandered|collapsed?\s+(?:from|after))\b"
    r"[^.?!]{0,25}?\b" + _SERIES_SCORE_TEXT + r"\b"
    r"|\b" + _SERIES_SCORE_TEXT + r"\s+(?:series\s+)?(?:collapses?|leads?\s+blown)\b"
)


#: Wording a resolved series situation accounts for (leaderboard residual check).
SERIES_SITUATION_PATTERNS: tuple[str, ...] = (
    _SERIES_GAME_SET.pattern,
    r"\bgames?\s*(?:#\s*)?(?:[1-7]|one|two|three|four|five|six|seven)(?:s|es)?\b",
    _SERIES_ELIMINATION.pattern,
    _SERIES_CLOSEOUT.pattern,
    _SERIES_DECIDING.pattern,
    r"\b(?:leading|up|ahead|trailing|down|behind|tied)(?:\s+in\s+(?:the|a)\s+series)?"
    r"\s+[0-3]\s*[-–]\s*[0-3]\b",
    r"\b(?:when|while|with|of\s+(?:a|the)\s+series|in\s+(?:a|the)\s+series)\b",
)


def detect_series_comeback(text: str) -> dict | None:
    """Series comeback or collapse wording, with the series score it turned on.

    "came back from 3-1 down" is ``{"wins": 1, "losses": 3, "blown": False}``
    (the team trailed 1-3 and won the series); "blew a 3-1 lead" is
    ``{"wins": 3, "losses": 1, "blown": True}`` (led 3-1 and lost it).
    """
    lowered = text.lower()
    for pattern, blown in ((_SERIES_BLOWN, True), (_SERIES_COMEBACK, False)):
        match = pattern.search(lowered)
        if not match:
            continue
        a, b = (int(n) for n in match.groups() if n is not None)
        if a == b:
            return None
        high, low = max(a, b), min(a, b)
        if blown:
            return {"wins": high, "losses": low, "blown": True}
        return {"wins": low, "losses": high, "blown": False}
    return None


def detect_series_situation(text: str) -> str | None:
    """Playoff series situation named in ``text``, as a code.

    ``game_N`` (game N of a series; ``game_2_3`` for games 2 and 3),
    ``elimination`` (one loss from going home), ``closeout`` (one win from
    taking the series), ``deciding`` (both teams one win away), or
    ``score_W_L`` (the team's series wins and losses before the game: "up 3-1"
    is ``score_3_1``, "down 3-1" and "trailing 1-3" ``score_1_3``).
    """
    lowered = text.lower()
    if detect_series_comeback(lowered):
        return None
    if _SERIES_DECIDING.search(lowered):
        return "deciding"
    if _SERIES_ELIMINATION.search(lowered):
        return "elimination"
    if _SERIES_CLOSEOUT.search(lowered):
        return "closeout"
    score = _SERIES_SCORE.search(lowered)
    if score and not _NOT_A_SERIES_SCORE.match(lowered, score.end()):
        a, b = int(score.group(4)), int(score.group(5))
        if score.group(3):
            if a != b:
                return None
            wins = losses = a
        elif score.group(1):
            wins, losses = max(a, b), min(a, b)
        else:
            wins, losses = min(a, b), max(a, b)
        if score.group(3) is None and wins == losses:
            return None
        return f"score_{wins}_{losses}"
    games = _SERIES_GAME_SET.search(lowered)
    if games and not _NOT_A_SERIES_GAME.match(lowered, games.end()):
        first, last = (_series_game_value(games.group(n)) for n in (1, 4))
        if games.group(3):
            numbers = list(range(min(first, last), max(first, last) + 1))
        else:
            numbers = sorted({first, last})
        return "game_" + "_".join(str(n) for n in numbers)
    number = _SERIES_GAME_NUMBER.search(lowered)
    if number and not _NOT_A_SERIES_GAME.match(lowered, number.end()):
        return f"game_{_series_game_value(number.group(1))}"
    return None


def _series_game_value(token: str) -> int:
    return int(token) if token.isdigit() else _SERIES_GAME_WORDS[token]


def invalid_stat_equality(text: str) -> bool:
    """Keep unread operators and a negated statistical governor out of equality.

    Validate each complete bound span, in either word order. Negation is scoped
    to its clause and statistical governor, not to unrelated zero/absence facts.
    """
    from nbatools.commands._player_game_context import _opponent_bounds, team_noun_stat_conditions

    text = text.lower()
    if re.search(r"[!<>]=|={2,}", text):
        return True
    operators = list(
        re.finditer(rf"(?<!\w){STAT_EQUALITY_OPERATOR}\s*(?:\d+(?:\.\d+)?|\.\d+)", text)
    )
    if not operators:
        return False
    conditions = extract_threshold_conditions(text)
    conditions.extend(team_noun_stat_conditions(text))
    conditions.extend(dict(start=m.span()[0], end=m.span()[1]) for m, _ in _opponent_bounds(text))
    governor = re.compile(
        r"\b(?:scor(?:e|es|ed|ing)|ha(?:ve|s|d)|ma(?:ke|kes|de)|hits?|hit|"
        r"record(?:s|ed)?|post(?:s|ed)?|commit(?:s|ted)?|grab(?:s|bed)?|"
        r"dish(?:es|ed)?|shoot(?:s|ing)?|reach(?:es|ed)?|puts?\s+up|put\s+up)\b"
    )
    for operator in operators:
        spans = [
            c for c in conditions if c["start"] <= operator.start() and c["end"] >= operator.end()
        ]
        if any(
            re.search(r"\bor\s+(?:more|fewer|less)\b", text[operator.end() : c["end"]])
            for c in spans
        ):
            return True
        ends = [operator.end(), *(c["end"] for c in spans)]
        if any(re.match(r"\s*(?:\+|or\s+(?:more|fewer|less)\b)", text[end:]) for end in ends):
            return True
        clause = re.split(
            r"[,;()]|\b(?:and|or|but|when|where|while|if)\b", text[: operator.start()]
        )[-1]
        negative = list(re.finditer(r"\b(?:not|never|didn't|doesn't|don't)\b", clause))
        if negative:
            tail = clause[negative[-1].end() :].strip()
            if not tail or governor.search(tail) or re.search(_OPP_STAT_SUBJECT, tail + " "):
                return True
        if re.search(r"\bno\s*$", clause):
            return True
    return False
