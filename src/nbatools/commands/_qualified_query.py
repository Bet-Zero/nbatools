"""What a current-season cutoff means for one answer.

The current season is served as an ordinary season (``nbatools.qualified_slices``
checks it once per data version). This module adds only what its cutoff date
changes about an answer: the coverage date, datasets that season doesn't have
yet, and team turnover counts its source doesn't give in full.
"""

from dataclasses import fields
from datetime import date

from pandas import DataFrame

from nbatools.commands._seasons import resolve_seasons
from nbatools.qualified_slices import served_slices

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
_ENRICHED_STATS = {"usg_pct", "ast_pct", "reb_pct", "tov_pct"}
_TEAM_TURNOVER_CONTEXT = {"team_tov", "opponent_tov", "opp_tov"}
_TEAM_TURNOVER_NOTE = "Full team turnover counts aren't available"
_PLAYER_TURNOVER_NOTE = "Player turnover counts aren't available"
_DATASET_NAMES = {
    "player_game_period_stats": "quarter and half stats",
    "team_game_period_stats": "quarter and half stats",
    "player_game_clutch_stats": "clutch stats",
    "team_game_clutch_stats": "clutch stats",
    "player_game_starter_roles": "starter and bench roles",
    "schedule_context_features": "rest and schedule details",
    "player_game_stats": "player box scores",
    "player_game_availability": "who missed games",
    "player_game_absence_reasons": "why players missed games",
    "player_season_advanced": "usage, assist, rebound and turnover rates",
}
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
    """The newest served current-season slice among the seasons a question covers."""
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
    served = served_slices()
    receipts = [served[(value, kind)] for value in sorted(seasons) if (value, kind) in served]
    return receipts[-1] if receipts else None


def _single_season(kwargs):
    start, end = kwargs.get("start_season"), kwargs.get("end_season")
    return not (start and end and start != end) and len(kwargs.get("selected_seasons") or ()) < 2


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
    """Return the coverage of a question touching the current season, or ``None``.

    Raises ``UnqualifiedRequest`` when the question needs something that
    season's data doesn't have: a date after its cutoff, a dataset it lacks,
    or a metric its source gives only in part.
    """
    from nbatools.commands._natural_query_execution import _normalize_unsupported_filters

    if _normalize_unsupported_filters(kwargs.get("unsupported_filters")):
        return None  # Keep the engine's specific interpretation refusal.
    receipt = requested_slice(kwargs)
    if receipt is None:
        return None
    coverage = coverage_metadata(receipt)

    def refuse(detail):
        raise UnqualifiedRequest(
            f"{detail} ({receipt['season']} data through {receipt['through']}).", coverage
        )

    start, end = kwargs.get("start_date"), kwargs.get("end_date")
    if start and end and start <= receipt["through"] < end:
        refuse(f"Only part of the requested {start} to {end} date range is covered")

    if any(
        date.fromisoformat(value).isoformat() > receipt["through"]
        for value in (
            kwargs.get("start_date"),
            kwargs.get("end_date"),
            *(kwargs.get("game_dates") or ()),
        )
        if value
    ):
        refuse("That date is after the latest games loaded")
    metrics = _metrics(kwargs, extra)
    for restricted, message in _metric_restrictions(route, coverage):
        if any(_matches_metric(metric, name) for metric in metrics for name in restricted):
            refuse(message)
    if not _single_season(kwargs):
        return coverage
    prefix = "player" if route in _PLAYER_ROUTES else "team"
    dependencies = set()
    period = kwargs.get("quarter") or kwargs.get("half")
    if period:
        dependencies.add(f"{prefix}_game_period_stats")
    if kwargs.get("clutch"):
        dependencies.add(f"{prefix}_game_clutch_stats")
    dependencies.update(dataset for key, dataset in _FEATURES.items() if kwargs.get(key))
    if metrics & _ENRICHED_STATS and not period:
        dependencies.add("player_season_advanced")
    if missing := dependencies - set(coverage["qualified_datasets"]):
        names = sorted({_DATASET_NAMES.get(name, name.replace("_", " ")) for name in missing})
        refuse(f"{', '.join(names).capitalize()} aren't available for this season yet")
    return coverage
