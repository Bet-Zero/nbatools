"""Dataset dependencies for queries against fixed-cutoff season data."""

import re
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import fields
from datetime import date

from pandas import DataFrame

from nbatools.commands._date_utils import MONTH_NAME_TO_NUM, read_explicit_date_list
from nbatools.commands._parse_helpers import wants_leaderboard
from nbatools.commands._seasons import resolve_seasons
from nbatools.data_source import qualified_data_paths
from nbatools.qualified_slices import directory, read_slice

# Admission is by structured operation and data dependency. The engine still
# enforces subject, sample, statistic, and observation coverage.
_TEAM_ROUTES = {
    "team_record",
    "game_summary",
    "game_finder",
    "top_team_games",
    "season_team_leaders",
    "team_compare",
    "team_split_summary",
    "team_streak_finder",
    "team_occurrence_leaders",
}
_PLAYER_ROUTES = {
    "player_game_finder",
    "player_game_summary",
    "top_player_games",
    "season_leaders",
    "player_compare",
    "player_split_summary",
    "player_streak_finder",
    "player_occurrence_leaders",
}
_RANKING_ROUTES = {
    "top_team_games",
    "top_player_games",
    "season_team_leaders",
    "season_leaders",
    "team_occurrence_leaders",
    "player_occurrence_leaders",
}
_CORE_STATS = frozenset(
    "pts fg fgm fga fg_pct fg3m fg3a fg3_pct ftm fta ft_pct reb oreb dreb ast "
    "stl blk tov pf minutes plus_minus margin win_margin loss_margin efg_pct ts_pct "
    "wins losses games gp win_pct opponent_pts".split()
)
_ENRICHED_STATS = {"usg_pct", "ast_pct", "reb_pct", "tov_pct"}
_TEAM_TURNOVER_CONTEXT = {"team_tov", "opponent_tov", "opp_tov"}
_TEAM_TURNOVER_NOTE = "Full team turnover counts lack qualified coverage"
_PLAYER_TURNOVER_NOTE = "Player turnover counts lack qualified coverage"
_FEATURES = {
    "role": "player_game_starter_roles",
    "back_to_back": "schedule_context_features",
    "rest_days": "schedule_context_features",
    "one_possession": "schedule_context_features",
    "nationally_televised": "schedule_context_features",
    "with_player": "player_game_stats",
    "opponent_player": "player_game_stats",
    "without_player": "player_game_availability",
    "membership_player": "player_game_availability",
    "without_player_reason": "player_game_absence_reasons",
}
_PERIOD_WORD = re.compile(r"\b(?:q[1-4]|[12]h|quarters?|halves|half|halftime|overtime|ot)\b")
_MONTHS = "|".join(MONTH_NAME_TO_NUM)
_CALENDAR_ENDPOINT = re.compile(
    rf"\b(?P<direction>since|from|after|through|thru|until|till|before|as\s+of|by)\s+(?:the\s+)?"
    rf"(?:(?:start|beginning|middle|end)\s+of\s+)?(?:{_MONTHS})\b"
)
_CLOCK_TIME = re.compile(
    r"\b\d{1,2}(?::[0-5]\d)?\s*[ap]\.?\s*m\b"
    r"|\b(?:at|before|after|since|by)\s+\d{1,2}:[0-5]\d\b"
)
_NATURAL_SCOPE: ContextVar[dict | None] = ContextVar("nbatools_natural_scope", default=None)


@contextmanager
def natural_scope(parsed: dict):
    """Retain natural-language qualifiers for the shared build call."""
    token = _NATURAL_SCOPE.set(parsed)
    try:
        yield
    finally:
        _NATURAL_SCOPE.reset(token)


class UnqualifiedRequest(ValueError):
    """The resolved scope cannot answer the full requested question."""

    def __init__(self, message, coverage=None):
        super().__init__(message)
        self.coverage = coverage


def _condition_metrics(conditions):
    for condition in conditions or ():
        if isinstance(condition, dict):
            if isinstance(stat := condition.get("stat"), str):
                yield stat
            yield from _condition_metrics(condition.get("conditions"))


def _metrics(kwargs, extra):
    metrics = {
        value
        for key in ("stat", "requested_stat", "rank_stat", "attempt_stat")
        if isinstance(value := kwargs.get(key), str)
    }
    metrics.update(
        value for value in kwargs.get("requested_metrics") or () if isinstance(value, str)
    )
    metrics.update(_condition_metrics(kwargs.get("conditions")))
    metrics.update(_condition_metrics(extra))
    sort = kwargs.get("sort_by")
    if isinstance(sort, str):
        metrics.update(
            stat
            for stat in _ENRICHED_STATS | {"tov"} | _TEAM_TURNOVER_CONTEXT
            if _matches_metric(sort, stat)
        )
    return metrics


def _matches_metric(value, stat):
    return isinstance(value, str) and (value == stat or value.startswith(stat + "_"))


def suppress_unqualified_rates(result):
    """Remove implicit rate columns and comparison rows from whole-game output."""
    return _suppress_metrics(result, _ENRICHED_STATS)


def suppress_unqualified_metrics(result, route, coverage):
    """Return notices for incomplete metrics suppressed from implicit output."""
    return [
        f"{message}."
        for metrics, message in _metric_restrictions(route, coverage)
        if _suppress_metrics(result, metrics)
    ]


def _metric_restrictions(route, coverage):
    restrictions = coverage.get("unqualified_metrics", {})
    if "tov" in restrictions.get("team_game_stats", ()):
        team_metrics = _TEAM_TURNOVER_CONTEXT | ({"tov"} if route in _TEAM_ROUTES else set())
        yield team_metrics, _TEAM_TURNOVER_NOTE
    if route in _PLAYER_ROUTES and "tov" in restrictions.get("player_game_stats", ()):
        yield {"tov"}, _PLAYER_TURNOVER_NOTE


def _suppress_metrics(result, metrics):

    def unqualified(label):
        return any(_matches_metric(label, stat) for stat in metrics)

    removed = False
    for field in fields(result):
        frame = getattr(result, field.name)
        if not isinstance(frame, DataFrame):
            continue
        columns = [name for name in frame.columns if unqualified(name)]
        rows = frame["metric"].map(unqualified) if "metric" in frame else None
        if columns or (rows is not None and rows.any()):
            projected = frame.drop(columns=columns)
            if rows is not None:
                projected = projected.loc[~rows].reset_index(drop=True)
            setattr(result, field.name, projected)
            removed = True
    return removed


def requested_slice(kwargs):
    season, start, end = (kwargs.get(key) for key in ("season", "start_season", "end_season"))
    if not season and (not start or not end):
        return None
    kind = kwargs.get("season_type") or "Regular Season"
    try:
        seasons = resolve_seasons(
            season, start, end, selected_seasons=kwargs.get("selected_seasons")
        )
    except (TypeError, ValueError):
        return None  # The existing engine owns validation of malformed season arguments.
    slices = [receipt for value in seasons if (receipt := read_slice(value, kind)) is not None]
    if not slices:
        return None
    if len(seasons) != 1:
        raise UnqualifiedRequest("Choose a single season for data with a fixed cutoff.")
    return slices[0]


def coverage_metadata(receipt):
    coverage = {
        "kind": "qualified_snapshot",
        "season": receipt["season"],
        "season_type": receipt["season_type"],
        "through": receipt["through"],
        "source_as_of": receipt["source_as_of"],
        "full_season": False,
        "live": False,
        "qualified_datasets": sorted(
            {row["name"] for row in receipt["validation"]["datasets"]}
            | receipt.get("supplemental_datasets", {}).keys()
        ),
    }
    if "unqualified_metrics" in receipt:
        coverage["unqualified_metrics"] = receipt["unqualified_metrics"]
    return coverage


def query_scope(route, kwargs, extra=None):
    from nbatools.commands._natural_query_execution import _normalize_unsupported_filters

    if _normalize_unsupported_filters(kwargs.get("unsupported_filters")):
        return nullcontext(), None  # Keep the engine's specific interpretation refusal.
    receipt = requested_slice(kwargs)
    if receipt is None:
        return nullcontext(), None
    coverage = coverage_metadata(receipt)

    def refuse(detail):
        raise UnqualifiedRequest(
            f"{detail} for the snapshot through {receipt['through']}.", coverage
        )

    if route not in _TEAM_ROUTES | _PLAYER_ROUTES:
        refuse("This query operation has no qualified data scope")
    if (parsed := _NATURAL_SCOPE.get()) is not None:
        text = parsed["normalized_query"]
        from nbatools.commands.natural_query import _MISSED_GAMES

        if (
            route in _PLAYER_ROUTES
            and not kwargs.get("without_player")
            and (
                _MISSED_GAMES.search(text) or re.search(r"\b(?:sat|sit|sits|sitting)\s+out\b", text)
            )
        ):
            refuse("The requested absence has no qualified execution path")
        if route not in _RANKING_ROUTES and wants_leaderboard(text):
            refuse("The requested ranking has no qualified execution path")
        date_list = read_explicit_date_list(text, receipt["season"])
        if date_list and date_list[0] != sorted(set(kwargs.get("game_dates") or ())):
            refuse("The requested date list has no qualified execution path")
        if any(
            parsed.get(key) and parsed[key] != kwargs.get(key) for key in ("quarter", "half")
        ) or (_PERIOD_WORD.search(text) and not (kwargs.get("quarter") or kwargs.get("half"))):
            refuse("The requested game period has no qualified execution path")
        for endpoint in _CALENDAR_ENDPOINT.finditer(text):
            start = endpoint["direction"] in {"since", "from", "after"}
            if not kwargs.get("start_date" if start else "end_date"):
                refuse("The requested calendar endpoint has no qualified execution path")
        if _CLOCK_TIME.search(text):
            refuse("The requested time of day has no qualified execution path")
        if any(
            parsed.get(key) and parsed[key] != kwargs.get(key)
            for key in ("clutch", "role", "back_to_back", "rest_days", "nationally_televised")
        ):
            refuse("The requested game context has no qualified execution path")
        if any(
            parsed.get(key) and parsed[key] != kwargs.get(key)
            for key in ("start_date", "end_date", "game_dates", "home_only", "away_only", "last_n")
        ):
            refuse("The requested game sample has no qualified execution path")
    if any(
        kwargs.get(key)
        for key in (
            "position",
            "rookies_only",
            "sophomores_only",
            "series_situation",
            "condition_expression",
        )
    ) or any(kwargs.get(key) is not None for key in ("df", "player_df")):
        refuse("The requested condition has no qualified data scope")
    if any(
        date.fromisoformat(value).isoformat() > receipt["through"]
        for value in (
            kwargs.get("start_date"),
            kwargs.get("end_date"),
            *(kwargs.get("game_dates") or ()),
        )
        if value
    ):
        refuse("The requested date exceeds qualified coverage")
    prefix = "player" if route in _PLAYER_ROUTES else "team"
    dependencies = {"schedule", "games", "team_game_stats", f"{prefix}_game_stats"}
    period = kwargs.get("quarter") or kwargs.get("half")
    if period:
        dependencies.add(f"{prefix}_game_period_stats")
    if kwargs.get("clutch"):
        dependencies.add(f"{prefix}_game_clutch_stats")
    dependencies.update(dataset for key, dataset in _FEATURES.items() if kwargs.get(key))
    metrics = _metrics(kwargs, extra)
    from nbatools.commands._condition_utils import PLAYER_GAME_CONTEXT_STATS

    for restricted, message in _metric_restrictions(route, coverage):
        if any(_matches_metric(metric, name) for metric in metrics for name in restricted):
            refuse(message)

    unknown = metrics - _CORE_STATS - _ENRICHED_STATS - set(PLAYER_GAME_CONTEXT_STATS)
    if unknown:
        refuse(f"Qualified coverage is unavailable for {', '.join(sorted(unknown))}")
    if metrics & _ENRICHED_STATS and not period:
        dependencies.add("player_season_advanced")

    records = receipt["validation"]["datasets"]
    paths = {row["name"]: row["path"] for row in records}
    paths.update(receipt.get("supplemental_datasets", {}))
    if missing := dependencies - paths.keys():
        refuse(f"Qualified {', '.join(sorted(missing))} data is unavailable")
    root = directory(receipt["season"], receipt["season_type"])
    # Bind all qualified files in this slice. Existing loaders may enrich
    # results from additional qualified inputs without requiring them.
    return qualified_data_paths(
        {path: (root / path).as_posix() for path in paths.values()}
    ), coverage
