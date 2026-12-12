"""When a league-wide leaderboard is allowed to answer.

The bug: `best NBA teams this season` returned a team points-per-game
leaderboard. So did `best team while depleted`, `teams that cope best`, and
`NBA leaders this season`. None of them named a metric. The route needed one,
so it used points.

That fallback is the defect. A ranking question with no metric in it is not a
points question - it is a question the product cannot answer yet, and the
honest reply is to ask which stat.

Two rules, applied before the default may fire:

1. **The metric must be anchored.** It comes from the query, either from a stat
   the parser resolved or from an already-approved leaderboard shorthand
   (`top scorers`, `best offensive teams`). Nothing is inferred: `best team`,
   `NBA leaders`, `top players` and `play best` name no metric, and there is no
   default to fall back on.

2. **The rest of the question must be stat-shaped.** Every content-bearing word
   has to belong to the approved grammar - ranking wording, the population being
   ranked, the metric, a time window, or a qualifier the route actually
   executes. Anything left over is content the leaderboard would drop, so the
   request is refused instead.

Rule 2 is deliberately not a vocabulary of narrative phrases. `stayed afloat`,
`while depleted` and `once their center fouled out` are refused because nothing
in the approved grammar accounts for them, not because they were listed. A word
this module has never seen produces no claim, which leaves residual, which
refuses - so a gap here costs coverage of a real question and cannot invent
permission. That direction is the whole point; listing phrases to reject is the
shape that failed.

Scope - deliberately narrow, and narrower than "every ranking route":

This is the metric-selection and aggregation-integrity boundary for the ranking
branches that *choose* their metric from the query. For those branches it
guarantees that no metric is invented, that several requested metrics are not
reduced to one, that an unsupported metric or window is not swapped for a
different metric, that aggregation wording is not dropped, and that a refusal
publishes no executed stat.

It is **not** universal residual-clause protection. Routes whose metric is
fixed by the route itself - record leaderboards, occurrence, stretch, lineup,
playoff and decade rankings - are not governed here: "which stat?" is not a
question they can be asked. Whether one of those drops an unsupported extra
clause is a real defect and a separate project. Compound threshold and event
routing, availability conditions on every route, vague-language understanding
and filter execution receipts are likewise out of scope.

Aggregation compatibility is route-specific, not metric-name-only. No metric
has one backing representation across every board that ranks it: ``pf`` is
``pf_total`` on the season leaderboard and a raw box-score number on the
single-game board. Callers say which ranking mode they are asking about, and
the wording is read as six distinct signals rather than one per-game category,
so an explicit "per game" outranks a rate word and a bare "average" is settled
against the metric instead of forcing every metric into per-game.

The governed and deferred route families are listed in
``docs/architecture/parser/leaderboard_metric_boundary.md`` and owned as test
data in ``tests/test_leaderboard_metric_boundary.py``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from nbatools.commands._leaderboard_utils import (
    MIN_GAMES_PATTERNS,
    detect_player_leaderboard_stat,
    detect_team_leaderboard_stat,
    text_without_min_games,
)
from nbatools.commands._parse_helpers import SERIES_SITUATION_PATTERNS, TRAILING_YEAR
from nbatools.commands.entity_resolution import TEAM_ALIASES

# Stable ids reported in ``unsupported_filters``. Each one needs different
# guidance from the user, so they stay distinct.

#: A ranking was requested and no metric was named.
NO_REQUESTED_METRIC = "leaderboard_metric_required"
#: A season total was requested for a metric this leaderboard ranks per-game.
UNSUPPORTED_AGGREGATION = "leaderboard_aggregation_unsupported"
#: Part of the question is outside the stat-shaped grammar.
UNCLEAR_REQUEST = "leaderboard_request_unclear"
#: Several distinct metrics were requested; no route ranks by more than one.
MULTIPLE_METRICS = "leaderboard_multiple_metrics_unsupported"
#: The requested metric cannot be computed for the requested window or scope.
METRIC_SCOPE_UNSUPPORTED = "leaderboard_metric_unavailable_for_scope"

#: Every blocker this boundary raises. A result carrying one of these ran no
#: ranking, so it must publish no executed metric - see ``is_boundary_refusal``.
BOUNDARY_FILTERS = frozenset(
    {
        NO_REQUESTED_METRIC,
        UNSUPPORTED_AGGREGATION,
        UNCLEAR_REQUEST,
        MULTIPLE_METRICS,
        METRIC_SCOPE_UNSUPPORTED,
    }
)


@dataclass(frozen=True)
class LeaderboardEligibility:
    """Whether a league-wide leaderboard may answer, the metric, and why not."""

    authorized: bool
    metric: str | None = None
    reason: str | None = None
    #: Content-bearing words nothing in the approved grammar accounted for.
    residual: tuple[str, ...] = ()
    #: Every distinct metric the question named, in query order.
    requested_metrics: tuple[str, ...] = ()
    #: The window or scope that put the metric out of reach, when that is why.
    unsupported_scope: str | None = None
    #: The aggregation the question explicitly asked for, when that is why.
    requested_aggregation: str | None = None
    #: The aggregation this metric's leaderboard actually ranks, when that is why.
    available_aggregation: str | None = None

    @property
    def published_requested_stat(self) -> str | None:
        """The one explicit metric a refusal is *about*, when there is one.

        Only the aggregation and scope refusals have one: the user named a
        metric, the product recognized it, and then could not serve it in the
        form or window asked for. Saying so is useful and true.

        The other two refusals deliberately publish nothing. ``metric`` is set
        for an unclear request too, but there it is a detector reading of a
        question the product could *not* read in full - publishing it would
        present a partial interpretation as the request, which is the defect
        this contract exists to remove.
        """
        if self.authorized or self.reason not in (
            UNSUPPORTED_AGGREGATION,
            METRIC_SCOPE_UNSUPPORTED,
        ):
            return None
        return self.metric

    @property
    def published_requested_metrics(self) -> tuple[str, ...]:
        """Every metric the question named, when it named more than one.

        Published whole or not at all. A one-entry list next to a "more than
        one stat" refusal would be the silent reduction this refuses to make.
        """
        if self.authorized or len(self.requested_metrics) < 2:
            return ()
        return self.requested_metrics

    def to_dict(self) -> dict[str, object]:
        """The refusal record, carrying requested intent but no executed stat.

        ``metric`` is deliberately absent: nothing ran, so there is no metric
        to report as the one that did. What the user asked for travels in
        ``requested_stat`` and ``requested_metrics`` instead.
        """
        return {
            "authorized": self.authorized,
            "reason": self.reason,
            "residual": list(self.residual),
            "requested_stat": self.published_requested_stat,
            "requested_metrics": list(self.published_requested_metrics),
            "unsupported_scope": self.unsupported_scope,
            "requested_aggregation": self.requested_aggregation,
            "available_aggregation": self.available_aggregation,
        }


def is_boundary_refusal(route_kwargs: dict | None) -> bool:
    """True when this route was blocked by the metric boundary.

    The single test both metadata builders and the router use, so "no ranking
    executed" and "no executed metric is published" can never drift apart.
    """
    if not isinstance(route_kwargs, dict):
        return False
    filters = route_kwargs.get("unsupported_filters") or []
    if isinstance(filters, str):
        filters = [filters]
    return any(f in BOUNDARY_FILTERS for f in filters)


# ---------------------------------------------------------------------------
# 1. Metric anchoring
# ---------------------------------------------------------------------------


def anchored_leaderboard_metric(parsed: dict) -> str | None:
    """The metric this ranking question named, or ``None`` if it named none.

    Mirrors the route's own resolution order exactly, minus its ``or "pts"``
    tail. Keeping the order identical is what guarantees every question that
    resolves a metric today still resolves the same one.
    """
    from nbatools.commands._parse_helpers import text_without_min_attempts

    # A shot-attempt qualifier names an attempt stat that is not the metric.
    q = text_without_min_games(text_without_min_attempts(parsed.get("normalized_query") or ""))
    stat = parsed.get("stat")
    if parsed.get("team_leaderboard_intent"):
        return detect_team_leaderboard_stat(q) or stat
    if "team" in q or "teams" in q:
        return stat
    return detect_player_leaderboard_stat(q) or stat


# ---------------------------------------------------------------------------
# 2. Aggregation
# ---------------------------------------------------------------------------

# The aggregation a question asks for, and the one a ranking actually produces.
# Both sides are named so they can be compared in either direction: asking for
# a total of a per-game column and asking for a per-game figure of a total
# column are the same mistake, and answering either one is a wrong answer
# rather than a near one.
#
# Crucially, the second side is a property of the *route*, not of the metric
# name. `pf` means `pf_total` on the season leaderboard and a raw box-score
# number on the single-game board. Judging a top-game question against the
# season column refuses "most personal fouls in a game", which is a perfectly
# ordinary thing to ask.
UNSPECIFIED = "unspecified"
TOTAL = "total"
PER_GAME = "per_game"
RATE = "rate"
#: A season count that is neither a per-game figure nor a total *of* a stat -
#: games played, occurrence counts, wins and losses. Only an unqualified
#: request matches one.
COUNT = "count"
#: One game's raw figure, as the top-game boards rank. Deliberately not the
#: same thing as a season per-game average.
SINGLE_GAME = "single_game"

#: Which family of ranking is being asked for. The backing representation
#: cannot be read off a metric name alone, so the caller says which board.
SEASON_LEADERBOARD = "season_leaderboard"
SINGLE_GAME_RANKING = "single_game_ranking"

# Requested-aggregation wording, as six distinct signals rather than one
# undifferentiated per-game category.
#
# The explicit ones are checked strongest-first. A single-game phrase names the
# unit being ranked and settles the question before "a game" can be read as a
# season average; explicit "per game" then beats a rate word, so "true shooting
# percentage per game" is the mismatch it plainly is rather than an ordinary
# rate request.
_EXPLICIT_SINGLE_GAME = re.compile(
    r"\bin\s+(?:a|one|any|a\s+single)\s+game\b|\bsingle[-\s]game\b|\bgame[-\s]high\b"
)
_EXPLICIT_TOTAL = re.compile(r"\b(?:total|totals|combined|cumulative|aggregate|accumulated)\b")
_EXPLICIT_PER_GAME = re.compile(r"\bper[-\s]game\b|\ba\s+game\b|\beach\s+game\b")
_EXPLICIT_RATE = re.compile(r"\b(?:percentages?|percent|pct|rate|accuracy)\b|%")
#: "average" says an average is wanted without saying of what kind. Forcing it
#: to mean per-game refused `average pace leaders`, which is already a rate.
_SOFT_AVERAGE = re.compile(r"\b(?:average|averages|averaged|averaging|avg|mean)\b")
SOFT_AVERAGE = "soft_average"

#: The wording each backing aggregation is described by, for span accounting.
_AGGREGATION_WORDING = {
    TOTAL: _EXPLICIT_TOTAL,
    PER_GAME: _EXPLICIT_PER_GAME,
    RATE: _EXPLICIT_RATE,
    SINGLE_GAME: _EXPLICIT_SINGLE_GAME,
}

#: Columns whose name does not carry its aggregation in a suffix. Every one is
#: classified here on purpose rather than falling through to a default.
_EXCEPTIONAL_COLUMNS = {
    # Season counts of games, not a per-game or total-of-a-stat figure.
    "games_played": COUNT,
    "games_10a": COUNT,
    "games_10r": COUNT,
    "games_20p": COUNT,
    "games_30p": COUNT,
    "games_40p": COUNT,
    "wins": COUNT,
    "losses": COUNT,
    # Possessions per 48 minutes - a rate, not a count.
    "pace": RATE,
}


def _leaderboard_column(metric: str, *, team_scope: bool) -> str | None:
    """The column a season leaderboard would rank *metric* by, if it has one."""
    if team_scope:
        from nbatools.commands.season_team_leaders import ALLOWED_STATS as TEAM_STATS

        return TEAM_STATS.get(metric.lower())
    from nbatools.commands.season_leaders import ALLOWED_STATS as PLAYER_STATS

    return PLAYER_STATS.get(metric.lower())


def _ranks_single_game(metric: str, *, team_scope: bool) -> bool:
    """Whether the top-game board for this scope ranks *metric* at all."""
    if team_scope:
        from nbatools.commands.top_team_games import ALLOWED_STATS as TEAM_GAME_STATS

        return metric.lower() in TEAM_GAME_STATS
    from nbatools.commands.top_player_games import ALLOWED_STATS as PLAYER_GAME_STATS

    return metric.lower() in PLAYER_GAME_STATS


def column_aggregation(column: str | None) -> str | None:
    """What aggregation a *season leaderboard* column ranks, or ``None``."""
    if not column:
        return None
    if column in _EXCEPTIONAL_COLUMNS:
        return _EXCEPTIONAL_COLUMNS[column]
    if column.endswith("_total"):
        return TOTAL
    if column.endswith("_per_game"):
        return PER_GAME
    if column.endswith("_pct") or column.endswith("_rating"):
        return RATE
    return None


def metric_aggregation(
    metric: str, *, team_scope: bool, ranking_mode: str = SEASON_LEADERBOARD
) -> str | None:
    """What aggregation *this route* would produce for *metric*.

    Route-specific on purpose. The top-game boards rank raw box-score values,
    so their answer is ``SINGLE_GAME`` regardless of what the season
    leaderboard happens to store for the same metric name.
    """
    if ranking_mode == SINGLE_GAME_RANKING:
        return SINGLE_GAME if _ranks_single_game(metric, team_scope=team_scope) else None
    return column_aggregation(_leaderboard_column(metric, team_scope=team_scope))


def detect_requested_aggregation(text: str) -> str:
    """The aggregation wording, before it is resolved against a metric.

    Returns ``SOFT_AVERAGE`` for bare "average" wording, which does not by
    itself say whether a per-game figure or a rate is wanted.
    """
    if _EXPLICIT_SINGLE_GAME.search(text):
        return SINGLE_GAME
    if _EXPLICIT_TOTAL.search(text):
        return TOTAL
    if _EXPLICIT_PER_GAME.search(text):
        return PER_GAME
    if _EXPLICIT_RATE.search(text):
        return RATE
    if _SOFT_AVERAGE.search(text):
        return SOFT_AVERAGE
    return UNSPECIFIED


def resolve_requested_aggregation(requested: str, backing: str | None) -> str:
    """Settle soft "average" wording against what the metric actually ranks.

    "average points" means per game, "average true shooting percentage" and
    "average pace" mean the rate they already are. Reading every "average" as
    per-game refused rate metrics that were answering correctly.

    Against anything else - a season total, a count, a single-game board - a
    bare average is a per-game request, which is what makes "average minutes
    leaders" a mismatch rather than an answer.
    """
    if requested != SOFT_AVERAGE:
        return requested
    if backing in (PER_GAME, RATE):
        return backing
    return PER_GAME


def requested_aggregation_for(
    text: str, metric: str, *, team_scope: bool, ranking_mode: str = SEASON_LEADERBOARD
) -> str:
    """The aggregation this question asks of this metric on this route."""
    return resolve_requested_aggregation(
        detect_requested_aggregation(text),
        metric_aggregation(metric, team_scope=team_scope, ranking_mode=ranking_mode),
    )


def _aggregation_supported(
    text: str, metric: str, *, team_scope: bool, ranking_mode: str = SEASON_LEADERBOARD
) -> bool:
    """Whether the aggregation the question asked for is the one that would run.

    Symmetric, metric-specific *and* route-specific. The season leaderboards
    are not uniformly per-game and not uniformly totals - ``pts`` ranks
    ``pts_per_game`` and ``pf`` ranks ``pf_total`` - so "total points leaders"
    and "personal fouls per game leaders" are the same defect pointing opposite
    ways, and both are refused.

    The top-game boards rank raw box-score values, so the same metric has a
    different backing there. Judging them by the season column refused "most
    personal fouls in a game".

    An unqualified question asks for no particular aggregation and keeps the
    metric's established behavior. An unknown metric is left alone; the route
    refuses it on its own terms.
    """
    requested = detect_requested_aggregation(text)
    if requested == UNSPECIFIED:
        return True
    backing = metric_aggregation(metric, team_scope=team_scope, ranking_mode=ranking_mode)
    if backing is None:
        return True  # unknown metric; the route will refuse it on its own terms
    return resolve_requested_aggregation(requested, backing) == backing


def aggregation_variant(text: str, metric: str | None, *, team_scope: bool) -> str | None:
    """The season-leaderboard key that ranks *metric* in the asked aggregation.

    "total rebounds leaders" names rebounds, whose leaderboard column is
    ``reb_per_game``; the season total is ``reb_total``. Returns that sibling
    key when the question explicitly asks for the other of total/per-game and
    the leaderboard has it, else ``None`` (the metric is ranked as it is, or the
    mismatch is refused). Rates never have a sibling.
    """
    if not metric:
        return None
    requested = detect_requested_aggregation(text)
    backing_column = _leaderboard_column(metric, team_scope=team_scope)
    backing = column_aggregation(backing_column)
    if backing not in (TOTAL, PER_GAME) or requested not in (TOTAL, PER_GAME, SOFT_AVERAGE):
        return None
    wanted = resolve_requested_aggregation(requested, backing)
    if wanted == backing or wanted not in (TOTAL, PER_GAME):
        return None
    base = backing_column.removesuffix("_per_game").removesuffix("_total")
    sibling = f"{base}_{'total' if wanted == TOTAL else 'per_game'}"
    return sibling if _leaderboard_column(sibling, team_scope=team_scope) == sibling else None


def season_leaderboard_stat(parsed: dict) -> str | None:
    """The stat a season leaderboard ranks: the anchored metric, in the asked aggregation."""
    metric = anchored_leaderboard_metric(parsed)
    text = parsed.get("normalized_query") or ""
    team_scope = bool(parsed.get("team_leaderboard_intent")) or "team" in text
    return aggregation_variant(text, metric, team_scope=team_scope) or metric


def ranks_a_season_total(metric: str, *, team_scope: bool) -> bool:
    """True when this metric's leaderboard column already is a season total."""
    return metric_aggregation(metric, team_scope=team_scope) == TOTAL


# ---------------------------------------------------------------------------
# 2b. How many metrics the question named
# ---------------------------------------------------------------------------


def _alias_table(parsed: dict) -> dict[str, str]:
    """The metric vocabulary the route would read, in its own precedence."""
    from nbatools.commands._constants import STAT_ALIASES
    from nbatools.commands._leaderboard_utils import (
        LEADERBOARD_STAT_ALIASES,
        TEAM_LEADERBOARD_STAT_ALIASES,
    )

    text = parsed.get("normalized_query") or ""
    aliases: dict[str, str] = {**STAT_ALIASES, **LEADERBOARD_STAT_ALIASES}
    if parsed.get("team_leaderboard_intent") or "team" in text:
        aliases = {**aliases, **TEAM_LEADERBOARD_STAT_ALIASES}
    return aliases


# Phrases that contain a metric word but name something else. "point guard" is
# a position, not a request to rank by points; reading it as one made ordinary
# single-metric questions look compound.
_METRIC_LOOKALIKE = (
    r"\b(?:point|shooting|power|small)\s+(?:guards?|forwards?)\b",
    r"\bpoint\s+guard\b",
    r"\bfree\s+throw\s+line\b",
)


# A number touching a metric makes it a condition, not a ranking key: "games
# scoring 120+", "with at least 25 points", "30 point games". Counting those as
# separate requested metrics made ordinary threshold and milestone questions
# look compound.
_THRESHOLD_BEFORE = re.compile(
    r"(?:\d+\+?|at\s+least|more\s+than|over|under|fewer\s+than|less\s+than)\s*$"
)
_THRESHOLD_AFTER = re.compile(r"^\s*\d+\+?")


def _bound_to_a_threshold(text: str, start: int, end: int) -> bool:
    return bool(_THRESHOLD_BEFORE.search(text[:start]) or _THRESHOLD_AFTER.match(text[end:]))


def requested_leaderboard_metrics(parsed: dict) -> tuple[str, ...]:
    """Every distinct metric the question names, in query order.

    Longest alias first, and overlapping matches are skipped, so "true shooting
    percentage" is read as one metric rather than as true-shooting plus
    shooting. Without that, ordinary single-metric questions would look
    compound and be refused.

    Spans inside a position name are excluded for the same reason: "the
    starting point guard" contains "point", and counting it would report a
    compound points-and-assists request nobody made.
    """
    from nbatools.commands._parse_helpers import text_without_min_attempts

    # The attempt stat inside a qualifier is not a requested ranking metric.
    text = text_without_min_games(text_without_min_attempts(parsed.get("normalized_query") or ""))
    aliases = _alias_table(parsed)
    lookalikes = [m.span() for pattern in _METRIC_LOOKALIKE for m in re.finditer(pattern, text)]
    claimed: list[tuple[int, int]] = []
    found: list[tuple[int, str]] = []
    for phrase in sorted(aliases, key=len, reverse=True):
        for match in re.finditer(rf"(?<!\w){re.escape(phrase)}(?!\w)", text):
            start, end = match.span()
            if any(l_start <= start and end <= l_end for l_start, l_end in lookalikes):
                continue
            if _bound_to_a_threshold(text, start, end):
                continue
            if any(start < c_end and c_start < end for c_start, c_end in claimed):
                continue
            claimed.append((start, end))
            found.append((start, aliases[phrase]))
    ordered: list[str] = []
    for _, stat in sorted(found):
        if stat not in ordered:
            ordered.append(stat)
    return tuple(ordered)


# ---------------------------------------------------------------------------
# 2c. Whether the requested window can compute the requested metric
# ---------------------------------------------------------------------------


def unsupported_metric_scope(parsed: dict, metric: str) -> str | None:
    """The window or scope that puts *metric* out of reach, if one does.

    The routes used to answer these by swapping in points and appending a
    ``stat_fallback`` note. Substituting a different metric answers a different
    question, however plainly the note says so, so eligibility refuses here
    instead.
    """
    from nbatools.commands._constants import PLAYER_SEASON_ONLY_STATS, TEAM_SEASON_ONLY_STATS

    text = parsed.get("normalized_query") or ""
    team_scope = bool(parsed.get("team_leaderboard_intent")) or "team" in text
    multi_season = bool(parsed.get("start_season") and parsed.get("end_season"))
    date_window = parsed.get("start_date") is not None or parsed.get("end_date") is not None

    if team_scope and metric in TEAM_SEASON_ONLY_STATS:
        if date_window:
            return "date window"
        if multi_season:
            return "multi-season range"
        return None
    if not team_scope and metric in PLAYER_SEASON_ONLY_STATS:
        if multi_season:
            return "multi-season range"
        if parsed.get("opponent"):
            return "opponent filter"
    return None


# ---------------------------------------------------------------------------
# 3. Stat-shaped grammar
# ---------------------------------------------------------------------------

# Content tokens. Keeps "%", "+", "." and "-" inside a token so "ts%", "30+",
# ".500" and "2023-24" stay whole.
_TOKEN = re.compile(r"[a-z0-9][a-z0-9'%+./-]*")

# Closed-class words only. Nothing here may carry meaning a leaderboard would
# have to act on: "without", "missing", "while", "when", "despite", "out" and
# every aggregation word are deliberately absent.
_GRAMMAR_WORDS = frozenset(
    """
    a an the of in on at for to and or is are was were be been am has have had
    do does did this that these those there it its they them their he she his
    her him we our you your i my me s per by with from as than so just really
    actually please currently still any each every some all both up into about
    among amongst show list give tell find me
    """.split()
)

# Ranking wording. A ranking question is allowed to say it is a ranking
# question: interrogatives, superlatives, "leaders", and the ordinary verbs
# used to phrase one.
_RANKING = (
    r"\b(?:who's|whos|who|which|whose|what)\b",
    r"\b(?:top|best|worst|highest|lowest|most|fewest|least|greatest|biggest|largest"
    r"|dominant|bottom)\b",
    r"\b(?:leaders?|leads?|leading|led|rank(?:s|ed|ing|ings)?|standings)\b",
    r"\b(?:averages?|averaged|averaging|scores?|scored|scoring|shoots?|shot|shooting"
    r"|rebounds?|rebounded|rebounding|played|plays?|makes?|made|making|gets?|got"
    r"|posts?|posted|grabs?|grabbed|dishes|dished)\b",
)

# The population being ranked.
_POPULATION = (
    r"\b(?:players?|teams?|nba|league|league-?wide|games?)\b",
    # The unit a single-game ranking counts over, as in "single-game rebound
    # leaders". It names the scope, never a condition.
    r"\bsingle[-\s]game\b",
)

# Time and qualifier wording, each gated on the parse slot that proves the
# parser actually resolved it. Wording the parser did not read stays residual.
_SEASON = (
    r"\b(?:this|current|the\s+current)\s+(?:season|year|yr|campaign)\b",
    r"\b(?:last|past|previous)\s+(?:season|year)\b",
    r"\b(?:over|in|during|across|for)?\s*(?:the\s+)?(?:last|past|previous)\s+"
    r"(?:\d+|two|three|four|five|six|seven|eight|nine|ten)\s+"
    r"(?:seasons?|years?|playoffs|postseasons?)\b",
    r"\b(?:across\s+)?\d{4}\s*-\s*\d{2,4}\b",
    r"\b(?:in|for|during|from)\s+\d{4}\b",
    r"\bsince\s+\d{4}\b",
    # "from 2010 to 2019", "between 2010 and 2019", "in the 2010s".
    r"\b(?:from|between)?\s*\d{4}\s*(?:to|and|through|thru|until|-)\s*\d{4}\b",
    r"\b(?:in\s+)?the\s+(?:19|20)\d0s\b",
    r"\b(?:so\s+far|right\s+now|to\s+date|all[-\s]?time|career|ever)\b",
    r"\b(?:seasons?|years?)\b",
)
_SINGLE_SEASON = (r"\bin\s+(?:a|one|any)\s+(?:single\s+)?season\b", r"\bsingle[\s-]season\b")
_SEASON_TYPE = (r"\b(?:playoffs?|postseasons?|preseason|play-?in)\b",)
_LAST_N = (
    r"\b(?:over|in|during|across)?\s*(?:the\s+)?(?:his|her|their|its)?\s*"
    r"(?:last|past|previous|recent)\s+\d+\s*(?:games?)?\b",
    r"\b(?:last|past|previous|recent)\s+"
    r"(?:two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty)\s*(?:games?)?\b",
    r"\b(?:recently|lately|right\s+now|of\s+late)\b",
    r"\brecent\s+form\b",
)
# "Lakers leading scorer last game": the team's last game. Without a team
# ("who scored the most points last game") it stays unclear.
_TEAM_LAST_GAME = (
    r"\b(?:in\s+)?(?:the\s+)?(?:his|her|their|its)?\s*(?:last|previous|most\s+recent)\s+game\b",
)
_DATES = (
    # The trailing \b on the day stops "january 2024" reading as "january 20"
    # plus a stranded "24".
    r"\b(?:january|february|march|april|may|june|july|august|september|october"
    r"|november|december)\b(?:\s+\d{1,2}(?:st|nd|rd|th)?\b)?(?:,?\s*\d{4}\b)?",
    r"\b(?:jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\.?\s+\d{1,2}\b",
    r"\b\d{4}-\d{2}-\d{2}\b",
    r"\b(?:since|before|after|through|until|from)\b",
    r"\b(?:last\s+night|yesterday|today|tonight|this\s+week|this\s+month)\b",
    r"\b(?:over|in|during|across)?\s*(?:the\s+)?(?:last|past)\s+"
    r"(?:month|week|fortnight|\d+\s+(?:weeks?|days?|months?))\b",
    r"\ball[-\s]?star\s+break\b",
    r"\b(?:recently|lately)\b",
)
_OPPONENT_QUALITY = (
    r"\b(?:against|vs\.?|versus)\b",
    r"\b(?:top|bottom)[-\s]?\d+\s+(?:defenses?|offenses?|teams?)\b",
    r"\b(?:defenses?|offenses?|opponents?|contenders?)\b",
    r"\b(?:good|great|elite|bad|weak|poor|winning|losing|playoff|contending)\s+teams?\b",
    r"\bteams?\s+(?:over|above|under|below)\s*\.?\d+\b",
)
_OPPONENT = (r"\b(?:against|vs\.?|versus)\b",)
_CLUTCH = (r"\bclutch\b", r"\bcrunch[-\s]?time\b")
_PERIOD = (
    r"\b(?:1st|2nd|3rd|4th|first|second|third|fourth)\s+(?:quarter|qtr|period)\b",
    r"\bq[1-4]\b",
    r"\b(?:1st|2nd|first|second)\s+half\b",
)
_LOCATION = (
    r"\bat\s+home\b",
    r"\bhome\s+games?\b",
    r"\bon\s+the\s+road\b",
    r"\broad\s+games?\b",
    r"\baway\s+(?:games?|from\s+home)\b",
)
_OUTCOME = (r"\bin\s+(?:wins|losses|victories|defeats)\b",)
_POSITION = (
    # Longest first: "bigs?" before "big men" would strand "men".
    r"\b(?:point\s+guards?|shooting\s+guards?|small\s+forwards?|power\s+forwards?"
    r"|big\s+m[ae]n|wing\s+players?|guards?|forwards?|centers?|wings?|bigs?)\b",
)
_ROLE = (r"\b(?:starters?|starting\s+lineup|bench|reserves?|off\s+the\s+bench)\b",)
# Specialized populations these routes really do rank. Each is claimed only
# when its own boundary detector fired, so the word is accounted for exactly
# where the route can act on it - and still says nothing about which metric.
_ROOKIE_POPULATION = (r"\b(?:rookies?|first[-\s]year\s+players?)\b",)
_SOPHOMORE_POPULATION = (r"\b(?:sophomores?|second[-\s]year\s+players?)\b",)
_MIN_GAMES = MIN_GAMES_PATTERNS


def _min_attempt_patterns() -> tuple[str, ...]:
    from nbatools.commands._parse_helpers import _MIN_ATTEMPT_PATTERNS

    return _MIN_ATTEMPT_PATTERNS


_MIN_ATTEMPTS = _min_attempt_patterns()
_TOP_N = (
    r"\b(?:top|leading|rank|which)\s+\d+\b",
    r"\b(?:which|show(?:\s+the)?|list(?:\s+the)?)\s+\d+\s+players?\b",
    r"\bbottom\s+\d+\b",
    r"\b\d{1,3}\s+(?:best|highest|biggest|greatest|largest)\b",
    r"\b(?:best|highest)\s+\d{1,3}\b",
    # "lowest 5 turnovers" ranks players; "lowest 5 scoring games" is no list here.
    # Only "games" right after the stat words is the single-game list shape;
    # "per game", "min 20 games" and "last 10 games" still rank players.
    r"\b\d{1,3}\s+(?:worst|lowest)\b(?!(?:\s+(?!per\b|min\b|minimum\b|last\b)[a-z%-]+){0,3}\s+games?\b)",
    r"\b(?:worst|lowest)\s+\d{1,3}\b(?!(?:\s+(?!per\b|min\b|minimum\b|last\b)[a-z%-]+){0,3}\s+games?\b)",
    r"\bfirst\s+\d+\b",
)
_THRESHOLD = (
    r"\b\d+\+",
    r"\b(?:at\s+least|over|more\s+than|above|under|less\s+than|below|fewer\s+than)\s+\d+\b",
    r"\b\d+\s+or\s+(?:more|fewer|less)\b",
)

# A named team, drawn from the same alias table the resolver used. Claimed only
# when the parser actually resolved that team - as the ranking's own subject
# ("Lakers leading scorer") or as its opponent ("most points vs the Lakers").
# A team word the parser did not read as either is still residual.
_TEAM_NAME = ("|".join(re.escape(alias) for alias in sorted(TEAM_ALIASES, key=len, reverse=True)),)
_SUBJECT = (rf"(?<!\w)(?:{_TEAM_NAME[0]})(?!\w)",)

#: (parse keys that must be resolved, wording they then account for).
# A playoff round carried as a series situation ("most points in the Finals").
_ROUND_PATTERNS = (
    r"\b(?:in\s+)?(?:the\s+)?(?:nba\s+)?(?:(?:eastern|western|east|west)\s+)?"
    r"(?:conference\s+|conf\s+)?(?:finals?|semifinals?|semis)(?:\s+games)?\b",
    r"\b(?:in\s+)?(?:the\s+)?(?:first|1st|second|2nd|third|3rd)[\s-]+round"
    r"(?:\s+games)?\b",
)

_SLOT_CLAIMS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("season", "start_season", "end_season", "explicit_relative_season"), _SEASON),
    (("last_n",), _LAST_N),
    (("start_date", "end_date"), _DATES),
    (("opponent_quality",), _OPPONENT_QUALITY),
    (("opponent",), _OPPONENT + _SUBJECT),
    (("clutch",), _CLUTCH),
    (("quarter", "half"), _PERIOD),
    (("home_only", "away_only"), _LOCATION),
    (("wins_only", "losses_only"), _OUTCOME),
    (("position_filter",), _POSITION),
    (("role", "role_leaderboard_boundary"), _ROLE),
    (("rookie_leaderboard_boundary",), _ROOKIE_POPULATION),
    (("sophomore_leaderboard_boundary",), _SOPHOMORE_POPULATION),
    (("min_games",), _MIN_GAMES + (r"\brequiring\b", r"\bappeared\s+in\b")),
    (("min_attempts",), _MIN_ATTEMPTS),
    (("top_n",), _TOP_N),
    (("min_value", "max_value"), _THRESHOLD),
    (("team",), _SUBJECT + _TEAM_LAST_GAME),
    (("series_situation",), SERIES_SITUATION_PATTERNS),
    (("series_situation_round",), _ROUND_PATTERNS),
    (("single_season_intent",), _SINGLE_SEASON),
)


def _slot_resolved(parsed: dict, keys: tuple[str, ...]) -> bool:
    """True when the parser actually resolved one of *keys*.

    ``is not None`` rather than truthiness, so a meaningful ``0`` counts.
    """
    return any(parsed.get(key) not in (None, False) for key in keys)


def _claimed_ranges(
    text: str, parsed: dict, metric: str | None, *, ranking_mode: str = SEASON_LEADERBOARD
) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []

    def claim(patterns: tuple[str, ...]) -> None:
        for pattern in patterns:
            ranges.extend(m.span() for m in re.finditer(pattern, text) if m.group(0).strip())

    claim(_RANKING)
    claim(_POPULATION)
    if metric:
        claim(tuple(_metric_patterns(text, parsed)))
        # Aggregation wording is accounted for only when it describes what the
        # ranking actually produces: "total" for minutes_total, "per game" for
        # pts_per_game, "in a game" for a top-game board. Wording that points
        # the other way is left unclaimed on purpose - the aggregation check
        # refuses it first, and it must never pass as filler.
        team_scope = bool(parsed.get("team_leaderboard_intent")) or "team" in text
        backing = metric_aggregation(metric, team_scope=team_scope, ranking_mode=ranking_mode)
        if backing in _AGGREGATION_WORDING:
            claim((_AGGREGATION_WORDING[backing].pattern,))
        # Residual is only reached once the aggregation matched, so a soft
        # "average" here describes what runs.
        claim((_SOFT_AVERAGE.pattern,))
    for keys, patterns in _SLOT_CLAIMS:
        if _slot_resolved(parsed, keys):
            claim(patterns)
    bare_year = parsed.get("bare_year_season")
    closing = TRAILING_YEAR.search(text)
    if bare_year and closing and int(closing.group(1)) == bare_year[0]:
        # "top scorers 2024": only the closing year the parser read as the
        # season; one it set aside stays residual.
        ranges.append(closing.span())
    else:
        # "most points in the 2023 playoffs", "rebounding leaders in the 2019
        # season": a year written before its season word, naming the season
        # the parser read (the one ending that year). A year written twice
        # stays residual.
        season = str(parsed.get("season") or "")
        # "the 2026 season and playoffs" names both parts; the board reads
        # one, so the year stays residual and the question refuses.
        both_parts = re.search(r"\bseason\b", text) and re.search(
            r"\b(?:playoffs?|postseason)\b", text
        )
        if re.fullmatch(r"\d{4}-\d{2}", season) and not both_parts:
            end_year = int(season[:4]) + 1
            years = list(re.finditer(rf"(?<![\d/-])\b{end_year}\b(?![\d/-])", text))
            if len(years) == 1 and re.match(
                r"\s+(?:playoffs?|postseason|season|regular\s+season)\b",
                text[years[0].end() :],
            ):
                ranges.append(years[0].span())
    # The season-type qualifier is captured separately upstream.
    if str(parsed.get("season_type") or "").lower() != "regular season":
        claim(_SEASON_TYPE)
    claim((r"\bregular\s+season\b",))
    return ranges


def _metric_patterns(text: str, parsed: dict) -> list[str]:
    """Wording the resolved metric was read from.

    Built from the same alias tables the detectors used, so the words that
    produced the metric are the words it accounts for.
    """
    from nbatools.commands._constants import STAT_ALIASES
    from nbatools.commands._leaderboard_utils import (
        LEADERBOARD_STAT_ALIASES,
        TEAM_LEADERBOARD_STAT_ALIASES,
    )

    aliases: dict[str, str] = {**STAT_ALIASES, **LEADERBOARD_STAT_ALIASES}
    if parsed.get("team_leaderboard_intent") or "team" in text:
        aliases = {**aliases, **TEAM_LEADERBOARD_STAT_ALIASES}
    # The season-type qualifier sits inside phrases like "best playoff offense";
    # allow it between alias words so the span stays contiguous.
    gap = r"\s+(?:(?:playoffs?|postseason)\s+)?"
    return [
        rf"(?<!\w){gap.join(re.escape(word) for word in phrase.split())}(?!\w)"
        for phrase in sorted(aliases, key=len, reverse=True)
        if phrase.split()[0] in text
    ]


def _residual_tokens(text: str, ranges: list[tuple[int, int]]) -> list[str]:
    residual: list[str] = []
    for match in _TOKEN.finditer(text):
        token = match.group(0)
        if token in _GRAMMAR_WORDS:
            continue
        if any(start <= match.start() and match.end() <= end for start, end in ranges):
            continue
        residual.append(token)
    return residual


# ---------------------------------------------------------------------------
# The decision
# ---------------------------------------------------------------------------


def assess_leaderboard_request(
    parsed: dict,
    *,
    metric: str | None = None,
    check_residual: bool = True,
    ranking_mode: str = SEASON_LEADERBOARD,
) -> LeaderboardEligibility:
    """Whether a ranking route may answer this question.

    The one decision every ranking-producing branch asks, so a specialized
    population - rookies, sophomores, starters, bench players, team games -
    cannot quietly grow its own metric default. A population is not a metric:
    "rookie leaders" says who to rank, never what to rank them by.

    Four things are checked, in the order that gives the sharpest reason:

    1. exactly one metric was named,
    2. it is anchored in the query rather than supplied by a route,
    3. the requested window can actually compute it,
    4. the rest of the question is stat-shaped.

    ``metric`` lets a branch that resolved its own anchor pass it in - the
    team-scoped leader route reads ``team_leader_stat`` rather than the
    league-wide tables. ``ranking_mode`` says which board is being asked for,
    because the backing representation is a property of the route rather than
    of the metric name - the top-game boards rank raw box-score values, so a
    season column cannot decide their aggregation. ``check_residual=False`` is
    for routes whose grammar
    this module does not model; they still get rules 1-3.
    """
    from nbatools.commands._parse_helpers import text_without_min_attempts

    text = parsed.get("normalized_query") or ""
    requested = requested_leaderboard_metrics(parsed)
    team_scope = bool(parsed.get("team_leaderboard_intent")) or "team" in text
    # "with 5+ attempts per game" qualifies who ranks; its "per game" says
    # nothing about the aggregation of the metric being ranked.
    aggregation_text = text_without_min_attempts(text)

    # 1. One ranking ranks by one metric. Picking whichever the detectors
    #    happened to return last silently deletes the rest of the request.
    if len(requested) > 1:
        return LeaderboardEligibility(
            authorized=False, reason=MULTIPLE_METRICS, requested_metrics=requested
        )

    if metric is None and ranking_mode == SEASON_LEADERBOARD:
        metric = season_leaderboard_stat(parsed)
    metric = metric or anchored_leaderboard_metric(parsed)
    if metric is None:
        return LeaderboardEligibility(
            authorized=False, reason=NO_REQUESTED_METRIC, requested_metrics=requested
        )

    # 2. A metric the window cannot compute is not a reason to rank by another.
    scope = unsupported_metric_scope(parsed, metric)
    if scope is not None:
        return LeaderboardEligibility(
            authorized=False,
            metric=metric,
            reason=METRIC_SCOPE_UNSUPPORTED,
            requested_metrics=requested,
            unsupported_scope=scope,
        )

    if not _aggregation_supported(
        aggregation_text, metric, team_scope=team_scope, ranking_mode=ranking_mode
    ):
        backing = metric_aggregation(metric, team_scope=team_scope, ranking_mode=ranking_mode)
        return LeaderboardEligibility(
            authorized=False,
            metric=metric,
            reason=UNSUPPORTED_AGGREGATION,
            requested_metrics=requested,
            # The resolved reading, so the copy names what was actually asked
            # for rather than the bare word "average".
            requested_aggregation=resolve_requested_aggregation(
                detect_requested_aggregation(aggregation_text), backing
            ),
            available_aggregation=backing,
        )

    if check_residual:
        residual = _residual_tokens(
            text, _claimed_ranges(text, parsed, metric, ranking_mode=ranking_mode)
        )
        if residual:
            return LeaderboardEligibility(
                authorized=False,
                metric=metric,
                reason=UNCLEAR_REQUEST,
                residual=tuple(dict.fromkeys(residual)),
                requested_metrics=requested,
            )

    return LeaderboardEligibility(authorized=True, metric=metric, requested_metrics=requested)


# ---------------------------------------------------------------------------
# 5. Rankings that name a population but no metric
# ---------------------------------------------------------------------------

# "top players this season" matched no route at all and came back as an
# unrouted error, which tells the user nothing. The request is perfectly clear
# about who to rank and silent only about the stat, so it deserves the same
# "which stat?" answer every other metricless ranking gets.
_RANKING_WORD = re.compile(
    r"\b(?:top|best|worst|highest|lowest|most|fewest|least|greatest|leaders?|leading)\b"
)
_RANKED_POPULATION = re.compile(
    r"\b(?:players?|teams?|rookies?|sophomores?|starters?|bench|reserves?|guys)\b"
)


def unrouted_ranking_reason(parsed: dict) -> str | None:
    """Why an otherwise unroutable ranking request cannot be answered.

    These reach the end of the router with no match and used to surface as an
    unrouted error, which tells the user nothing about what to change. The
    request itself is legible - a ranking over a named population - so it gets
    the same reason any other ranking would.

    Deliberately narrow: it classifies the request, and never tries to work out
    what the user meant.
    """
    if any(
        parsed.get(key) for key in ("player", "team", "player_a", "player_b", "team_a", "team_b")
    ):
        return None
    text = parsed.get("normalized_query") or ""
    if not (_RANKING_WORD.search(text) and _RANKED_POPULATION.search(text)):
        return None
    metrics = requested_leaderboard_metrics(parsed)
    if len(metrics) > 1:
        return MULTIPLE_METRICS
    if not metrics and not parsed.get("stat"):
        return NO_REQUESTED_METRIC
    return None
