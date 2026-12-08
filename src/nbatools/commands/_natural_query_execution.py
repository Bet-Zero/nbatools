"""Execution, runtime, and orchestration helpers for natural query processing.

Extracted from natural_query.py to separate execution/result-manipulation
concerns from parsing and route selection.

This module contains:
- build_result map management
- result DataFrame accessors (get/set primary df)
- extra-condition post-filtering
- single-route execution
- OR-query execution and result combination
- grouped-boolean execution
- grouped-base-DataFrame loaders
- grouped-condition-text extraction
- CLI rendering/export wrapper
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from nbatools.commands._condition_utils import (
    normalize_stat_conditions,
    primary_condition_from_kwargs,
    stat_conditions_cover,
)
from nbatools.commands._constants import (
    BOOLEAN_OR_PATTERN,
    canonicalize_500_team_bars,
    contains_boolean_or,
    normalize_text,
)
from nbatools.commands._parse_helpers import (
    build_opponent_quality_note,
    canonicalize_adjective_game_lists,
    canonicalize_ranked_stat_games,
)
from nbatools.commands._seasons import resolve_seasons
from nbatools.commands.data_utils import (
    OpponentGroup,
    opponent_group_abbrs,
    opponent_group_tokens,
    resolve_opponent_quality_teams,
    resolve_opponent_quality_tokens,
)
from nbatools.commands.entity_resolution import PLAYER_ALIASES, TEAM_ALIASES
from nbatools.commands.format_output import (
    build_error_output,
    build_no_result_output,
    format_pretty_from_result,
    route_to_query_class,
    wrap_result_with_metadata,
    write_csv_from_result,
    write_json_from_result,
)
from nbatools.commands.game_finder import build_result as game_finder_build_result
from nbatools.commands.game_summary import (
    _apply_filters as apply_team_summary_filters,
)
from nbatools.commands.game_summary import (
    build_result as game_summary_build_result,
)
from nbatools.commands.game_summary import (
    load_team_games_for_seasons as load_team_summary_games,
)
from nbatools.commands.game_summary import (
    resolve_seasons as resolve_team_summary_seasons,
)
from nbatools.commands.lineup_leaderboard import (
    build_result as lineup_leaderboard_build_result,
)
from nbatools.commands.lineup_summary import (
    build_result as lineup_summary_build_result,
)
from nbatools.commands.player_compare import (
    build_result as player_compare_build_result,
)
from nbatools.commands.player_game_finder import (
    build_result as player_game_finder_build_result,
)
from nbatools.commands.player_game_summary import (
    _apply_filters as apply_player_summary_filters,
)
from nbatools.commands.player_game_summary import (
    build_result as player_game_summary_build_result,
)
from nbatools.commands.player_game_summary import (
    load_player_games_for_seasons as load_player_summary_games,
)
from nbatools.commands.player_game_summary import (
    resolve_seasons as resolve_player_summary_seasons,
)
from nbatools.commands.player_membership import build_result as player_membership_build_result
from nbatools.commands.player_occurrence_leaders import (
    build_result as player_occurrence_leaders_build_result,
)
from nbatools.commands.player_on_off import (
    build_result as player_on_off_build_result,
)
from nbatools.commands.player_split_summary import (
    build_result as player_split_summary_build_result,
)
from nbatools.commands.player_streak_finder import (
    build_result as player_streak_finder_build_result,
)
from nbatools.commands.player_stretch_leaderboard import (
    build_result as player_stretch_leaderboard_build_result,
)
from nbatools.commands.playoff_history import (
    build_matchup_by_decade_result,
    build_playoff_appearances_result,
    build_playoff_history_result,
    build_playoff_matchup_history_result,
    build_playoff_round_record_result,
    build_record_by_decade_leaderboard_result,
    build_record_by_decade_result,
    build_series_comebacks_result,
)
from nbatools.commands.query_boolean_parser import (
    evaluate_condition_tree,
    expression_contains_boolean_ops,
    parse_condition_text,
)
from nbatools.commands.season_leaders import (
    build_result as season_leaders_build_result,
)
from nbatools.commands.season_team_leaders import (
    build_result as season_team_leaders_build_result,
)
from nbatools.commands.structured_results import (
    FinderResult,
    LeaderboardResult,
    NoResult,
    StreakResult,
)
from nbatools.commands.team_compare import (
    build_result as team_compare_build_result,
)
from nbatools.commands.team_occurrence_leaders import (
    build_result as team_occurrence_leaders_build_result,
)
from nbatools.commands.team_record import (
    build_matchup_record_result,
    build_record_leaderboard_result,
    build_team_record_result,
)
from nbatools.commands.team_split_summary import (
    build_result as team_split_summary_build_result,
)
from nbatools.commands.team_streak_finder import (
    build_result as team_streak_finder_build_result,
)
from nbatools.commands.team_stretch_leaderboard import (
    build_result as team_stretch_leaderboard_build_result,
)
from nbatools.commands.top_player_games import (
    build_result as top_player_games_build_result,
)
from nbatools.commands.top_team_games import (
    build_result as top_team_games_build_result,
)

# ---------------------------------------------------------------------------
# build_result map
# ---------------------------------------------------------------------------
# Maps route name → build_result callable, used by the orchestration layer.

_BUILD_RESULT_MAP: dict[str, Callable] = {}

# ---------------------------------------------------------------------------
# Precomputed alias sequences (length-descending) for condition text extraction
# ---------------------------------------------------------------------------
# Sorted once at import time so _extract_grouped_condition_text doesn't re-sort
# on every call.

_SORTED_PLAYER_ALIAS_NAMES: list[str] = sorted(PLAYER_ALIASES.keys(), key=len, reverse=True)
_SORTED_TEAM_ALIAS_NAMES: list[str] = sorted(TEAM_ALIASES.keys(), key=len, reverse=True)

_SUPPORTED_OPPONENT_QUALITY_ROUTES = {
    "player_game_summary",
    "team_streak_finder",
    "player_streak_finder",
    "team_occurrence_leaders",
    "player_occurrence_leaders",
    "player_split_summary",
    "team_split_summary",
    "player_game_finder",
    "player_stretch_leaderboard",
    "game_summary",
    "game_finder",
    "team_record",
    "player_compare",
    "team_compare",
}

_PHASE_G_CLUTCH_TRANSPORT_ROUTES = {
    "player_game_summary",
    "player_split_summary",
    "player_game_finder",
    "team_record",
    "season_leaders",
}

_PHASE_G_PERIOD_TRANSPORT_ROUTES = {
    "player_game_finder",
    "team_record",
}

_PHASE_G_ROLE_TRANSPORT_ROUTES = {
    "player_game_summary",
    "player_split_summary",
    "player_game_finder",
    "season_leaders",
    "player_occurrence_leaders",
}

_PHASE_H_SCHEDULE_CONTEXT_ROUTES = {
    "player_game_summary",
    "player_split_summary",
    "team_record",
}

# Playoff series situations (game 7s, elimination games, up 3-1) filter game rows.
_SERIES_SITUATION_ROUTES = {
    "game_finder",
    "game_summary",
    "player_game_finder",
    "player_compare",
    "player_game_summary",
    "playoff_round_record",
    "season_leaders",
    "team_compare",
    "team_record",
    "top_player_games",
    "top_team_games",
}


def _get_build_result_map() -> dict[str, Callable]:
    if not _BUILD_RESULT_MAP:
        _BUILD_RESULT_MAP.update(
            {
                "top_player_games": top_player_games_build_result,
                "top_team_games": top_team_games_build_result,
                "season_leaders": season_leaders_build_result,
                "season_team_leaders": season_team_leaders_build_result,
                "player_game_summary": player_game_summary_build_result,
                "player_membership": player_membership_build_result,
                "game_summary": game_summary_build_result,
                "player_on_off": player_on_off_build_result,
                "player_stretch_leaderboard": player_stretch_leaderboard_build_result,
                "team_stretch_leaderboard": team_stretch_leaderboard_build_result,
                "lineup_summary": lineup_summary_build_result,
                "lineup_leaderboard": lineup_leaderboard_build_result,
                "player_game_finder": player_game_finder_build_result,
                "game_finder": game_finder_build_result,
                "player_compare": player_compare_build_result,
                "team_compare": team_compare_build_result,
                "team_record": build_team_record_result,
                "team_matchup_record": build_matchup_record_result,
                "team_record_leaderboard": build_record_leaderboard_result,
                "player_split_summary": player_split_summary_build_result,
                "team_split_summary": team_split_summary_build_result,
                "player_streak_finder": player_streak_finder_build_result,
                "team_streak_finder": team_streak_finder_build_result,
                "player_occurrence_leaders": player_occurrence_leaders_build_result,
                "team_occurrence_leaders": team_occurrence_leaders_build_result,
                "playoff_history": build_playoff_history_result,
                "playoff_appearances": build_playoff_appearances_result,
                "playoff_matchup_history": build_playoff_matchup_history_result,
                "playoff_round_record": build_playoff_round_record_result,
                "playoff_series_comebacks": build_series_comebacks_result,
                "record_by_decade": build_record_by_decade_result,
                "record_by_decade_leaderboard": build_record_by_decade_leaderboard_result,
                "matchup_by_decade": build_matchup_by_decade_result,
            }
        )
    return _BUILD_RESULT_MAP


# ---------------------------------------------------------------------------
# Helpers: work on result objects, not text
# ---------------------------------------------------------------------------


def _get_result_primary_df(result):
    """Extract the primary DataFrame from a structured result object."""
    if isinstance(result, FinderResult):
        return result.games
    if isinstance(result, LeaderboardResult):
        return result.leaders
    if isinstance(result, StreakResult):
        return result.streaks
    if isinstance(result, NoResult):
        return None
    # For summary/comparison/split: not applicable for tabular post-processing
    return None


def _set_result_primary_df(result, df):
    """Return a modified copy of a single-table result with a new DataFrame.

    Only applicable to FinderResult / LeaderboardResult / StreakResult.
    """
    new_result = copy.copy(result)
    if isinstance(result, FinderResult):
        new_result.games = df
    elif isinstance(result, LeaderboardResult):
        new_result.leaders = df
    elif isinstance(result, StreakResult):
        new_result.streaks = df
    return new_result


def _append_result_notes(result, notes: list[str]):
    """Append notes to a structured result without mutating the original."""
    if not notes:
        return result

    new_result = copy.copy(result)
    existing = list(getattr(new_result, "notes", []) or [])
    for note in notes:
        if note not in existing:
            existing.append(note)
    new_result.notes = existing
    return new_result


def _route_context_filters_for_execution(
    route: str, kwargs: dict
) -> tuple[dict, list[str], list[str]]:
    """Route context-filter kwargs through capability-aware transport.

    Routes with shipped clutch / period / role support retain those kwargs for
    execution. Other route/filter combinations are recorded as blocked.

    Returns ``(sanitized_kwargs, notes, blocked_filters)`` where
    ``blocked_filters`` is a non-empty list when at least one parsed filter
    cannot be applied on this route (route not in the relevant transport set).
    The caller should return ``NoResult(reason="filter_not_supported")`` when
    ``blocked_filters`` is non-empty instead of executing unfiltered, so users
    get an honest signal rather than silently wrong results.
    """
    routed = dict(kwargs)

    clutch = routed.get("clutch", False)
    quarter = routed.get("quarter")
    half = routed.get("half")
    role = routed.get("role")
    back_to_back = routed.get("back_to_back", False)
    rest_days = routed.get("rest_days")
    one_possession = routed.get("one_possession", False)
    nationally_televised = routed.get("nationally_televised", False)

    notes: list[str] = []
    blocked_filters: list[str] = []

    if route not in _PHASE_G_CLUTCH_TRANSPORT_ROUTES:
        clutch = routed.pop("clutch", False)
    if clutch and route not in _PHASE_G_CLUTCH_TRANSPORT_ROUTES:
        blocked_filters.append("clutch")

    if route not in _PHASE_G_PERIOD_TRANSPORT_ROUTES:
        quarter = routed.pop("quarter", None)
        half = routed.pop("half", None)
        if quarter is not None:
            blocked_filters.append("quarter")
        if half is not None:
            blocked_filters.append("half")

    if route not in _PHASE_G_ROLE_TRANSPORT_ROUTES:
        role = routed.pop("role", None)
        if role is not None:
            blocked_filters.append("role")

    if route not in _PHASE_H_SCHEDULE_CONTEXT_ROUTES:
        back_to_back = routed.pop("back_to_back", False)
        rest_days = routed.pop("rest_days", None)
        one_possession = routed.pop("one_possession", False)
        nationally_televised = routed.pop("nationally_televised", False)
        if back_to_back:
            blocked_filters.append("back_to_back")
        if rest_days is not None:
            blocked_filters.append("rest_days")
        if one_possession:
            blocked_filters.append("one_possession")
        if nationally_televised:
            blocked_filters.append("nationally_televised")

    if route not in _SERIES_SITUATION_ROUTES and routed.pop("series_situation", None):
        blocked_filters.append("series_situation")

    return routed, notes, blocked_filters


# A season#team token no game carries: an empty opponent list would read as
# no filter, so a quality bar no team met uses this instead.
_NO_OPPONENT_TOKEN = "0000#0"


def _resolve_opponent_quality_kwargs(
    route: str,
    kwargs: dict,
    *,
    original_kwargs: dict | None = None,
) -> tuple[dict, list[str], list[str]]:
    sanitized = dict(kwargs)
    opponent_quality = sanitized.pop("opponent_quality", None)

    if opponent_quality is None:
        return sanitized, [], []

    head_to_head_compare = route in {"player_compare", "team_compare"} and sanitized.get(
        "head_to_head"
    )
    if route not in _SUPPORTED_OPPONENT_QUALITY_ROUTES or head_to_head_compare:
        _mark_original_unsupported_filter(original_kwargs, "opponent_quality")
        return sanitized, [], ["opponent_quality"]

    season = sanitized.get("season")
    start_season = sanitized.get("start_season")
    end_season = sanitized.get("end_season")
    season_type = sanitized.get("season_type") or "Regular Season"

    seasons = resolve_seasons(season, start_season, end_season)
    notes = []
    if opponent_quality_note := build_opponent_quality_note(opponent_quality):
        notes.append(opponent_quality_note)
    if len(seasons) > 1 and route in _OPPONENT_GROUP_ROUTES:
        # A team counts only in the seasons it met the bar: "career vs playoff
        # teams" is not every game against any team that ever made it.
        try:
            tokens = resolve_opponent_quality_tokens(opponent_quality, seasons, season_type)
        except ValueError:
            tokens = None
        if tokens is not None:
            sanitized["opponent"] = OpponentGroup(
                tokens or [_NO_OPPONENT_TOKEN], "opponents that met the bar in that season"
            )
            notes.append("Opponent quality is applied season by season.")
            return sanitized, notes, []
    resolved_opponents = resolve_opponent_quality_teams(opponent_quality, seasons, season_type)
    # No team met the bar ("non-playoff teams" when every team made it): an
    # empty opponent list would read as no filter and return every game.
    sanitized["opponent"] = resolved_opponents or OpponentGroup(
        ["0000#0"], "no qualifying opponents"
    )
    if len(seasons) > 1:
        notes.append(
            "Multi-season opponent-quality filters use the union of qualifying teams "
            "across the selected seasons."
        )

    return sanitized, notes, []


def _normalize_opponent_conference(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip().lower()
    if normalized in {"east", "eastern"}:
        return "East"
    if normalized in {"west", "western"}:
        return "West"
    return None


def _normalize_opponent_division(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = str(value).strip().lower()
    return {
        "atlantic": "Atlantic",
        "central": "Central",
        "southeast": "Southeast",
        "northwest": "Northwest",
        "pacific": "Pacific",
        "southwest": "Southwest",
        "midwest": "Midwest",
    }.get(normalized)


def _mark_original_unsupported_filter(kwargs: dict | None, filter_id: str) -> None:
    if kwargs is None:
        return
    existing = _normalize_unsupported_filters(kwargs.get("unsupported_filters"))
    if filter_id not in existing:
        existing.append(filter_id)
    kwargs["unsupported_filters"] = existing


# Routes whose game filters go through ``data_utils.build_opponent_mask`` and
# so honour season-scoped opponent groups (conference and division).
_OPPONENT_GROUP_ROUTES = {
    "team_record",
    "team_streak_finder",
    "player_streak_finder",
    "team_occurrence_leaders",
    "player_occurrence_leaders",
    "team_record_leaderboard",
    "player_game_summary",
    "player_game_finder",
    "player_split_summary",
    "game_summary",
    "game_finder",
    "team_split_summary",
    "player_compare",
    "team_compare",
}


def _resolve_opponent_group_kwargs(
    route: str,
    kwargs: dict,
    *,
    filter_id: str,
    coverage_id: str,
    conference: str | None = None,
    division: str | None = None,
    original_kwargs: dict | None = None,
) -> tuple[dict, list[str], list[str]]:
    """Turn a conference or division filter into season-scoped opponents.

    Membership is resolved per season (the served table, else the historical
    alignment), so a multi-season span counts each team only in the seasons
    it belonged to the group.
    """
    sanitized = dict(kwargs)
    group = conference or division
    kind = "conference" if conference else "division"

    head_to_head_compare = route in {"player_compare", "team_compare"} and sanitized.get(
        "head_to_head"
    )
    if route not in _OPPONENT_GROUP_ROUTES or head_to_head_compare:
        _mark_original_unsupported_filter(original_kwargs, filter_id)
        return sanitized, [], [filter_id]

    seasons = resolve_seasons(
        sanitized.get("season"), sanitized.get("start_season"), sanitized.get("end_season")
    )
    try:
        by_season = opponent_group_tokens(seasons, conference=conference, division=division)
    except ValueError:
        _mark_original_unsupported_filter(original_kwargs, coverage_id)
        return sanitized, [], [coverage_id]

    if conference:
        label = f"{'Eastern' if conference == 'East' else 'Western'} Conference teams"
    else:
        label = f"{division} Division teams"
    tokens = [token for season in seasons for token in by_season[season]]
    existing_opponent = sanitized.get("opponent")
    sanitized["opponent"] = OpponentGroup(tokens, label, also=existing_opponent or None)
    if original_kwargs is not None:
        original_kwargs[f"{filter_id}_seasons"] = seasons
        abbr_tokens = by_season
        if isinstance(existing_opponent, OpponentGroup):
            kept = set(existing_opponent)
            abbr_tokens = {
                season: [token for token in season_tokens if token in kept]
                for season, season_tokens in by_season.items()
            }
        abbrs = opponent_group_abbrs(abbr_tokens)
        if isinstance(existing_opponent, str):
            abbrs = [abbr for abbr in abbrs if abbr == existing_opponent.upper()]
        elif isinstance(existing_opponent, list | tuple | set) and not isinstance(
            existing_opponent, OpponentGroup
        ):
            wanted = {str(value).upper() for value in existing_opponent}
            abbrs = [abbr for abbr in abbrs if abbr in wanted]
        original_kwargs["opponent_team_abbrs"] = abbrs

    season_label = seasons[0] if len(seasons) == 1 else f"{seasons[0]} to {seasons[-1]}"
    sizes = sorted({len(by_season[season]) for season in seasons})
    size_label = "/".join(str(size) for size in sizes)
    if existing_opponent:
        note = (
            f"opponent {kind} filter: {group} intersected with the existing opponent "
            f"filter for {season_label}"
        )
    else:
        note = f"opponent {kind} filter: {group} resolved to {size_label} teams for {season_label}"
    notes = [note]
    if len(seasons) > 1:
        notes.append(f"{kind} membership is applied season by season")
    return sanitized, notes, []


def _resolve_opponent_conference_kwargs(
    route: str,
    kwargs: dict,
    *,
    original_kwargs: dict | None = None,
) -> tuple[dict, list[str], list[str]]:
    sanitized = dict(kwargs)
    conference = _normalize_opponent_conference(sanitized.pop("opponent_conference", None))
    if conference is None:
        return sanitized, [], []
    if original_kwargs is not None:
        original_kwargs["opponent_conference"] = conference
    return _resolve_opponent_group_kwargs(
        route,
        sanitized,
        filter_id="opponent_conference",
        coverage_id="conference_coverage",
        conference=conference,
        original_kwargs=original_kwargs,
    )


def _resolve_opponent_division_kwargs(
    route: str,
    kwargs: dict,
    *,
    original_kwargs: dict | None = None,
) -> tuple[dict, list[str], list[str]]:
    sanitized = dict(kwargs)
    division = _normalize_opponent_division(sanitized.pop("opponent_division", None))
    if division is None:
        return sanitized, [], []
    if original_kwargs is not None:
        original_kwargs["opponent_division"] = division
    return _resolve_opponent_group_kwargs(
        route,
        sanitized,
        filter_id="opponent_division",
        coverage_id="division_coverage",
        division=division,
        original_kwargs=original_kwargs,
    )


def _normalize_unsupported_filters(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list | tuple | set):
        return [str(item) for item in value if item]
    return [str(value)]


# Routes that apply an AND set of game conditions to game rows before they
# aggregate, so "averages in games with 10+ rebounds and 5+ assists" counts
# games meeting both rather than post-filtering an aggregate table.
_CONDITION_ROUTES = {
    "player_game_finder",
    "game_finder",
    "player_game_summary",
    "game_summary",
    "team_record",
    "player_split_summary",
    "team_split_summary",
    "player_compare",
    "team_compare",
}


def _prepare_route_conditions(
    route: str,
    kwargs: dict,
    extra_conditions: list[dict],
) -> tuple[dict, list[dict]]:
    """Move compound finder filters into route-native condition execution."""
    if not extra_conditions:
        return kwargs, extra_conditions

    route_conditions = normalize_stat_conditions(kwargs.get("conditions"))
    # The route's own stat bound counts too: a team streak on "pts>=120"
    # with an opponent condition already applies an extra "scoring 120".
    primary_bound = primary_condition_from_kwargs(kwargs)
    if primary_bound is not None:
        route_conditions = [primary_bound, *route_conditions]
    if route_conditions and stat_conditions_cover(route_conditions, extra_conditions):
        return kwargs, []

    if route not in _CONDITION_ROUTES:
        return kwargs, extra_conditions

    primary = primary_condition_from_kwargs(kwargs)
    combined = normalize_stat_conditions(kwargs.get("conditions"))
    if primary is not None:
        combined.append(primary)
    combined.extend(normalize_stat_conditions(extra_conditions))

    if not combined:
        return kwargs, extra_conditions

    routed = dict(kwargs)
    routed["conditions"] = normalize_stat_conditions(combined)
    return routed, []


def _unidentified_comparison_player_note(fragment: str) -> str:
    """Name the comparison side that matched no single player, and who it could be."""
    from nbatools.commands.entity_resolution import resolve_player_in_query

    candidates = resolve_player_in_query(fragment).candidates
    if len(candidates) > 1:
        return (
            f"Couldn't tell which player '{fragment}' means: it could be "
            f"{', '.join(candidates)}. Use the full name; no one-player answer "
            "was given."
        )
    return (
        f"Couldn't find a player named '{fragment}'. Use the full name; no "
        "one-player answer was given."
    )


def _unsupported_filter_note(filter_id: str, all_filters: list[str]) -> str:
    if filter_id == "on_court_presence":
        return (
            "On-court presence requires qualified on/off data; "
            "whole-game participation cannot answer it."
        )
    if filter_id == "availability_status":
        return (
            "The requested injury, health or availability status needs qualified status data. "
            "Game participation does not establish that status or the reason for an absence."
        )
    if filter_id == "player_playoff_appearances":
        return (
            "player playoff-appearance counts are not supported because the current "
            "route has team-grain data only; ask for a team or league leaderboard "
            f"instead (blocked: {', '.join(all_filters)})"
        )
    if filter_id == "multi_team_player_stretch":
        return (
            "player stretches can be limited to one team at a time; ask for each "
            "team separately, such as 'which Lakers player had the best 5 game "
            f"scoring stretch' (blocked: {', '.join(all_filters)})"
        )
    if filter_id == "invalid_date":
        return (
            "a requested date does not exist on the calendar; check the day and "
            "month and ask again. No season-wide answer was substituted "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "unsupported_concept":
        return (
            "the requested concept is outside the supported NBA stats contract; "
            "no broader player, team, finder, or leaderboard answer was substituted "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "series_game_condition":
        return (
            "a playoff series record cannot take a single-game condition such as "
            "'when he scores 30'; ask for the series record alone, or for the record "
            f"in those games (blocked: {', '.join(all_filters)})"
        )
    if filter_id == "multi_player_series":
        return (
            "playoff series records answer one player at a time; ask for each "
            "player separately, such as 'LeBron playoff series record' "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "multi_player_availability":
        return (
            "The requested player participation conditions could not be verified together "
            "for this sample. Missing records establish neither a missed game nor "
            "nonmembership; no partial record was returned "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "teammate_stat_condition":
        return (
            "A numerical condition on the named teammate is not supported by this query; "
            "it was not applied to the primary player or team instead."
        )
    if filter_id == "player_minutes_bound":
        return (
            "a player's own condition (minutes, points, assists) can't be combined "
            "with another player's "
            "availability on a team record; ask with one player, such as 'Lakers "
            "record when LeBron plays at least 35 minutes' "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "scalar_participation":
        return (
            "This whole-game played check has an unresolved identity or unsupported scope; "
            "no partial player answer or omission-based No was returned."
        )
    if filter_id == "unresolved_player_availability":
        return (
            "The requested player's identity, team membership and participation could not "
            "all be verified for this sample. Missing records establish neither a missed "
            "game nor nonmembership; no unfiltered answer was returned "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id in ("with_player", "unresolved_with_player"):
        return (
            "whole-game 'with player' availability filtering is supported for team "
            "records and a player's own games with a teammate (e.g. 'Lakers record "
            "with Austin Reaves', 'LeBron games with Anthony Davis'); "
            "no unfiltered player answer was substituted "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id in ("without_player", "unresolved_without_player"):
        return (
            "whole-game 'without player' availability filtering is not supported on "
            "this route; no unfiltered answer was substituted "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "position_filter":
        return (
            "position-group filtering is only supported on player leaderboards "
            "(e.g. 'most rebounds among centers'); no unfiltered answer was "
            "substituted for this route "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "last_n":
        return (
            "a last-N game window is not supported on this route; season records, "
            "playoff history, decade splits and team occurrence counts cover the "
            "whole requested span, so no full-span answer was substituted "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "special_event":
        return (
            "triple-double / double-double filtering is not supported on this route; "
            "try a player query such as 'most triple doubles this season'; "
            "no unrelated answer was substituted "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id in ("opponent_conference", "opponent_division"):
        scope = "conference" if filter_id == "opponent_conference" else "division"
        return (
            f"this opponent {scope} filter could not be applied: it takes the NBA's "
            f"Eastern or Western Conference or a named division (e.g. 'Lakers record "
            f"against the East', 'LeBron stats vs Pacific Division teams') on game "
            f"summaries, game lists, records, splits, comparisons and streaks; no unfiltered "
            f"answer was substituted (blocked: {', '.join(all_filters)})"
        )
    if filter_id in ("wins_only", "losses_only"):
        outcome = "wins" if filter_id == "wins_only" else "losses"
        return (
            f"restricting to {outcome} is not supported on this route; no unfiltered "
            f"answer was substituted (blocked: {', '.join(all_filters)})"
        )
    if filter_id in ("home_only", "away_only"):
        location = "home" if filter_id == "home_only" else "away"
        return (
            f"restricting to {location} games is not supported on this route; no "
            f"unfiltered answer was substituted (blocked: {', '.join(all_filters)})"
        )
    if filter_id in ("start_date", "end_date"):
        return (
            "a date-range window is not supported on this route; it covers the whole "
            "requested season, so no full-span answer was substituted "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "unresolved_team":
        return (
            "the requested team could not be resolved confidently; no broad team "
            "leaderboard was returned "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "unresolved_stat":
        return (
            "the requested stat could not be resolved confidently; no default "
            "points leaderboard was returned "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "unresolved_date":
        return (
            "the requested date filter could not be resolved confidently; no "
            "full-scope leaderboard was returned "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "unsupported_date_anchor":
        return (
            "the requested date anchor is not supported by current date-window "
            "routing; no full-scope leaderboard was returned "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "unresolved_player":
        return (
            "the requested player could not be resolved confidently; no broad "
            "player leaderboard was returned "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "team_rolling_stretch":
        return (
            "team rolling-stretch leaderboards are not supported with current routes; "
            "try a player rolling stretch such as 'hottest 3-game scoring stretch' "
            "or a team single-game query such as 'top team scoring games this season' "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "single_team_playoff_round_record":
        return (
            "single-team playoff round records are not supported with the current "
            "route and round-data contract; use round appearance leaderboards or "
            "playoff matchup history instead "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "rookie_leaderboard":
        return (
            "rookie leaderboards are supported with roster-experience coverage; "
            "retry with an explicit stat and season "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "role_leaderboard":
        return (
            "starter and bench leaderboards are supported with trusted role "
            "coverage; retry with an explicit starter or bench role, stat, and season "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "team_bench_scoring":
        return (
            "team bench scoring is not supported by the current team game "
            "finder contract; use standard team scoring queries instead "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "award_query":
        return (
            "NBA awards and award winners are not supported by the current stats "
            "query contract; use supported stat summaries, comparisons, or "
            "leaderboards instead "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "single_team_advanced_stat_summary":
        return (
            "date-windowed single-team advanced-stat summaries are not supported; "
            "remove the date window or ask for a team advanced leaderboard, like "
            "'Which teams have the best net rating?' "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "opponent_conference":
        return (
            "opponent-conference filters are only supported for trusted team-record "
            "conference phrasing; geography or unsupported route variants cannot be "
            "executed as conference filters "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "opponent_division":
        return (
            "opponent-division record filters are not supported for this scope; no broad "
            "team record or conference-only fallback was returned "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "division_coverage":
        return (
            "opponent-division filters need the division to exist in every requested "
            "season (divisions are known from 1996-97; the Midwest ran through "
            "2003-04, and the Southeast, Northwest and Southwest began in 2004-05); no "
            "broad answer was returned "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "player_team_comparison":
        return (
            "comparing a player with a team needs one reading: ask for the player's "
            "games against that team ('LeBron stats vs the Celtics') or with it "
            "('LeBron stats with the Lakers'); no single-player answer was substituted "
            f"(blocked: {', '.join(all_filters)})"
        )
    if filter_id == "conference_coverage":
        return (
            "opponent-conference filters need conference membership for every "
            "requested season (known from 1996-97 onward); no broad answer was "
            "returned "
            f"(blocked: {', '.join(all_filters)})"
        )
    return (
        f"{filter_id} filter is not supported with current data; try removing this filter "
        f"or asking for standard player, team, or game stats "
        f"(blocked: {', '.join(all_filters)})"
    )


def _apply_extra_conditions_to_result(result, extra_conditions: list[dict]):
    """Apply stat-threshold extra conditions directly to the result's DataFrame.

    Returns a modified result (or NoResult if the filtered DataFrame is empty).
    """
    if not extra_conditions:
        return result

    if isinstance(result, NoResult):
        return result

    df = _get_result_primary_df(result)
    if df is None:
        # Summary/comparison/split types don't support tabular post-filtering
        return result

    for cond in extra_conditions:
        stat = cond.get("stat")
        if not stat:
            return NoResult(query_class=getattr(result, "query_class", "finder"))
        if stat not in df.columns:
            return NoResult(query_class=getattr(result, "query_class", "finder"))
        if cond.get("min_value") is not None:
            df = df[df[stat] >= cond["min_value"]]
        if cond.get("max_value") is not None:
            df = df[df[stat] <= cond["max_value"]]

    if df.empty:
        return NoResult(query_class=getattr(result, "query_class", "finder"))

    return _set_result_primary_df(result, df)


def _execute_build_result(
    route: str,
    kwargs: dict,
    extra_conditions: list[dict] | None = None,
):
    from nbatools.commands._qualified_query import (
        UnqualifiedRequest,
        query_scope,
        suppress_unqualified_metrics,
        suppress_unqualified_rates,
    )

    try:
        coverage = query_scope(route, kwargs, extra_conditions)
    except UnqualifiedRequest as exc:
        result = NoResult(
            query_class=route_to_query_class(route), reason="no_data", notes=[str(exc)]
        )
        if exc.coverage:
            result.metadata["data_scope"] = exc.coverage
        return result
    from nbatools.commands._box_score_participation import collecting_notes

    with collecting_notes() as participation_notes:
        result = _execute_route_result(route, kwargs, extra_conditions)
    result = _add_participation_notes(result, participation_notes)
    if coverage:
        result.metadata["data_scope"] = coverage
        result.current_through = coverage["through"]
        notes = [f"{coverage['season']} data through {coverage['through']}."]
        rate_dataset = (
            "player_game_period_stats"
            if kwargs.get("quarter") or kwargs.get("half")
            else "player_season_advanced"
        )
        if rate_dataset not in coverage["qualified_datasets"] and suppress_unqualified_rates(
            result
        ):
            notes.append(
                "Usage, assist, rebound and turnover rates aren't available for this season yet."
            )
        notes.extend(suppress_unqualified_metrics(result, route, coverage))
        result = _append_result_notes(result, notes)
    return result


def _add_participation_notes(result, notes: list[str]):
    """Who-played notes from box scores, on the answer (caveats) or refusal (notes)."""
    if not notes:
        return result
    shown = set(getattr(result, "caveats", None) or []) | set(getattr(result, "notes", None) or [])
    new = [note for note in notes if note not in shown]
    if not new:
        return result
    if isinstance(result, NoResult):
        result.notes = [*(result.notes or []), *new]
    else:
        result.caveats = [*(result.caveats or []), *new]
    return result


def _execute_route_result(route: str, kwargs: dict, extra_conditions: list[dict] | None):
    """Build a structured result directly from a command's build_result()."""
    if extra_conditions is None:
        extra_conditions = []

    if kwargs.get("last_n_scope") == "original_window" and route != "team_record":
        return NoResult(
            query_class=route_to_query_class(route),
            reason="filter_not_supported",
            notes=["Original participation windows are currently supported only for team records"],
        )
    build_fn = _get_build_result_map()[route]
    ambiguous_intent = kwargs.get("ambiguous_intent")
    if ambiguous_intent:
        clarification_options = kwargs.get("clarification_options") or []
        return NoResult(
            query_class=route_to_query_class(route),
            reason="ambiguous_query",
            result_status="no_result",
            result_reason="ambiguous_query",
            metadata={
                "ambiguous_intent": ambiguous_intent,
                "clarification_options": clarification_options,
            },
            notes=[
                "bare player-vs-player queries are ambiguous; add comparison, "
                "head-to-head, or stats wording"
            ],
        )

    sanitized_kwargs, notes, opponent_quality_blocked_filters = _resolve_opponent_quality_kwargs(
        route, kwargs, original_kwargs=kwargs
    )
    sanitized_kwargs, conference_notes, conference_blocked_filters = (
        _resolve_opponent_conference_kwargs(route, sanitized_kwargs, original_kwargs=kwargs)
    )
    notes.extend(conference_notes)
    sanitized_kwargs, division_notes, division_blocked_filters = _resolve_opponent_division_kwargs(
        route,
        sanitized_kwargs,
        original_kwargs=kwargs,
    )
    notes.extend(division_notes)
    unsupported_filters = _normalize_unsupported_filters(
        sanitized_kwargs.pop("unsupported_filters", None)
    )
    unsupported_filters.extend(
        blocked_filter
        for blocked_filter in opponent_quality_blocked_filters
        if blocked_filter not in unsupported_filters
    )
    sanitized_kwargs, context_notes, blocked_filters = _route_context_filters_for_execution(
        route, sanitized_kwargs
    )
    notes.extend(context_notes)

    # If any parsed filter cannot be applied on this route, return an honest
    # no-result rather than executing unfiltered and returning misleading data.
    if unsupported_filters:
        primary = unsupported_filters[0]
        # This admission guard represents an unimplemented comparison scope,
        # not missing data for a supported filter. Other data guards keep
        # their existing dataset-unavailable reason and explanation.
        comparison_scope = primary == "player_comparison_scope"
        reason = "unsupported" if comparison_scope else "filter_not_supported"
        note = (
            "The requested player comparison combination is not implemented; "
            "no partial answer was returned."
            if comparison_scope
            else _unsupported_filter_note(primary, unsupported_filters)
        )
        fragment = kwargs.get("unresolved_player_fragment")
        if primary == "unresolved_player" and route == "player_compare" and fragment:
            note = _unidentified_comparison_player_note(str(fragment))
        return NoResult(
            query_class=route_to_query_class(route),
            reason=reason,
            result_status="no_result",
            result_reason=reason,
            notes=[note],
        )

    if conference_blocked_filters:
        primary = conference_blocked_filters[0]
        return NoResult(
            query_class=route_to_query_class(route),
            reason="filter_not_supported",
            result_status="no_result",
            result_reason="filter_not_supported",
            notes=[_unsupported_filter_note(primary, conference_blocked_filters)],
        )

    if division_blocked_filters:
        primary = division_blocked_filters[0]
        return NoResult(
            query_class=route_to_query_class(route),
            reason="filter_not_supported",
            result_status="no_result",
            result_reason="filter_not_supported",
            notes=[_unsupported_filter_note(primary, division_blocked_filters)],
        )

    if blocked_filters:
        primary = blocked_filters[0]
        filter_list = ", ".join(blocked_filters)
        note = (
            f"{primary} filter is not supported with current data; try removing this filter "
            f"or asking for standard player, team, or game stats "
            f"(blocked: {filter_list})"
        )
        return NoResult(
            query_class=route_to_query_class(route),
            reason="filter_not_supported",
            result_status="no_result",
            result_reason="filter_not_supported",
            notes=[note],
        )

    sanitized_kwargs, extra_conditions = _prepare_route_conditions(
        route,
        sanitized_kwargs,
        extra_conditions,
    )

    reason = sanitized_kwargs.get("without_player_reason")
    if reason is not None:
        from nbatools.commands._reported_absence_reasons import (
            BASIS,
            ReasonCoverageError,
            coverage_note,
        )

        if (
            reason != "reported_rest"
            or not sanitized_kwargs.get("without_player")
            or route
            not in {
                "team_record",
                "game_summary",
                "game_finder",
                "player_game_summary",
                "player_game_finder",
            }
        ):
            return NoResult(
                query_class=route_to_query_class(route),
                reason="filter_not_supported",
                notes=["The requested officially reported Rest condition was not applied"],
            )
        evidence = {}
        sanitized_kwargs["_reported_reason_evidence"] = evidence
        try:
            result = build_fn(**sanitized_kwargs)
        except ReasonCoverageError as exc:
            result = NoResult(
                query_class=route_to_query_class(route), reason="no_data", notes=[str(exc)]
            )
        result.metadata = {
            **result.metadata,
            "reported_reason_basis": BASIS,
            "reported_reason_coverage": evidence,
        }
        result = _append_result_notes(result, [coverage_note(evidence)])
    else:
        result = build_fn(**sanitized_kwargs)
    result = _append_result_notes(result, notes)

    if extra_conditions:
        result = _apply_extra_conditions_to_result(result, extra_conditions)

    return result


def _combine_or_results(results: list):
    """Combine multiple finder-style results (for OR queries) into one FinderResult."""
    frames = []
    first_columns: list[str] | None = None
    query_class = "finder"

    for result in results:
        if isinstance(result, NoResult):
            continue
        df = _get_result_primary_df(result)
        if df is None or df.empty:
            continue
        query_class = getattr(result, "query_class", "finder")
        if first_columns is None:
            first_columns = list(df.columns)
        frames.append(df)

    if not frames:
        return NoResult(query_class=query_class)

    combined = pd.concat(frames, ignore_index=True)

    dedupe_keys = [c for c in ["game_id", "player_id", "team_id"] if c in combined.columns]
    if dedupe_keys:
        combined = combined.drop_duplicates(subset=dedupe_keys)
    else:
        combined = combined.drop_duplicates()

    if "game_date" in combined.columns:
        try:
            combined["_game_date_sort"] = pd.to_datetime(combined["game_date"], errors="coerce")
            sort_cols = ["_game_date_sort"]
            ascending = [False]
            if "game_id" in combined.columns:
                sort_cols.append("game_id")
                ascending.append(False)
            combined = combined.sort_values(sort_cols, ascending=ascending)
            combined = combined.drop(columns="_game_date_sort")
        except Exception:
            pass  # sorting is best-effort; failure here is cosmetic only

    if "rank" in combined.columns:
        combined = combined.drop(columns="rank")
        combined.insert(0, "rank", range(1, len(combined) + 1))

    if first_columns:
        ordered = [c for c in first_columns if c in combined.columns]
        extras = [c for c in combined.columns if c not in ordered]
        combined = combined[ordered + extras]

    return FinderResult(games=combined)


# ---------------------------------------------------------------------------
# OR-clause splitter (no natural_query dependency)
# ---------------------------------------------------------------------------


def _split_or_clauses(text: str) -> list[str]:
    # "30 point games with 10 assists or 10 rebounds" repeats its first
    # clause in each alternative before the split.
    text = canonicalize_adjective_game_lists(canonicalize_ranked_stat_games(normalize_text(text)))
    if not contains_boolean_or(text):
        return [text]
    # ".500 or better teams" is one opponent bar, never two clauses.
    text = canonicalize_500_team_bars(text).replace("teams .500 or worse", "teams_500_or_worse")
    return [
        part.replace("teams_500_or_worse", "teams .500 or worse") for part in _split_on_or(text)
    ]


def _split_on_or(text: str) -> list[str]:
    raw_parts = BOOLEAN_OR_PATTERN.split(text)
    parts = [normalize_text(p) for p in raw_parts if normalize_text(p)]
    return parts if parts else [text]


# A clause naming its own time ("30 points in 2024-25 or 10 assists in the
# playoffs") keeps it.
_CLAUSE_SCOPE = re.compile(
    r"\b(?:playoffs?|postseason|regular\s+season|(?:19|20)\d{2}|since|seasons?|career|"
    r"all[-\s]?time|years?)\b"
)
# "LeBron stats in games with 30 points or 10 assists": a summary, not a list.
_SUMMARY_WORDS = re.compile(r"\b(?:stats|averages?|averaging|record|splits?|summary)\b")
_OR_RANK_WORDS = (
    (re.compile(r"\b(?:top|best|highest|biggest)\s+(?:\d+\s+)?scoring\s+games?\b"), "pts"),
    (re.compile(r"\b(?:top|best|highest|biggest)\s+(?:\d+\s+)?rebounding\s+games?\b"), "reb"),
    (
        re.compile(r"\b(?:top|best|highest|biggest)\s+(?:\d+\s+)?(?:assist|passing)\s+games?\b"),
        "ast",
    ),
    (re.compile(r"\bgames?\s+by\s+(points|rebounds|assists|steals|blocks|threes)\b"), None),
    (
        re.compile(
            r"\b(?:most|highest)\s+(points|rebounds|assists|steals|blocks|threes)\b"
            r"(?=.*\bgames?\b)"
        ),
        None,
    ),
)


def _or_rank_stat(text: str) -> str | None:
    """The stat a ranked OR game list is ordered by ("top 5 scoring games")."""
    for pattern, stat in _OR_RANK_WORDS:
        match = pattern.search(text)
        if match:
            if stat:
                return stat
            from nbatools.commands._parse_helpers import detect_stat

            return detect_stat(match.group(1))
    return None


def _or_yes_no_last_game(query: str, clauses: list[str]) -> tuple | None:
    """ "did LeBron score 30 or 10 assists last game": check his last game.

    The OR path listed his last game meeting either clause (2026-09-26, not
    his last game). The whole question already reads as that one game; each
    clause becomes a check and either one passing is a yes. A clause the
    answer cannot phrase lists the game with no yes or no.
    """
    import json

    from nbatools.commands.natural_query import _YES_NO_STATS, _build_parse_state, parse_query

    try:
        parsed = parse_query(query)
    except ValueError:
        return None
    notes = list(parsed.get("notes") or [])
    note = next(
        (n for n in notes if isinstance(n, str) and n.startswith("yes_no_last_game:")), None
    )
    if note is None:
        return None
    request = json.loads(note.split(":", 1)[1])
    notes.remove(note)
    if re.search(
        r"\bplay-in\b|\bthe\s+play\s+in\b|\bplay\s+in\s+(?:games?|tournament)\b",
        normalize_text(query),
    ):
        # The play-in is not the regular-season last game the check reads.
        return None
    checks = []
    states = [_build_parse_state(clause) for clause in clauses]
    for state in states:
        if (
            any(
                state.get(key) and state.get(key) != parsed.get(key)
                for key in ("player", "team", "opponent")
            )
            # "did the Lakers lose or did LeBron score 40": a team clause on
            # a player's game (or a player clause on a team's).
            or (parsed.get("player") and not state.get("player") and state.get("team"))
            or (not parsed.get("player") and state.get("player"))
        ):
            # "did LeBron or AD score 30 last game", "did the Lakers or Celtics
            # win": two subjects' last games, not two checks on one game (the
            # OR path listed one subject's game meeting the condition).
            raise ValueError(
                "A yes/no about the last game takes one player or team; ask about each "
                "one's last game separately."
            )
    clause_outcomes = []
    for clause, state in zip(clauses, states, strict=True):
        # "did the Lakers win or score 120 last game": the result is a check.
        outcome = (
            "W"
            if state.get("wins_only") or re.search(r"\b(?:win|won)\b", clause)
            else "L"
            if state.get("losses_only") or re.search(r"\b(?:lose|lost)\b", clause)
            else None
        )
        clause_outcomes.append(outcome)
    for state, outcome in zip(states, clause_outcomes, strict=True):
        if outcome and not (
            state.get("threshold_conditions")
            or state.get("min_value") is not None
            or state.get("max_value") is not None
        ):
            checks.append({"outcome": outcome})
            continue
        if not (
            state.get("threshold_conditions")
            or state.get("min_value") is not None
            or state.get("max_value") is not None
            or state.get("special_event")
            or state.get("occurrence_event")
        ):
            # "did the Lakers win or score 120 last game": a clause with no
            # number to check.
            raise ValueError(
                "Each part of an OR about the last game needs a number to check "
                '("30 points or 10 assists"); this one has a part without one.'
            )
        bounds = [
            c
            for c in state.get("threshold_conditions") or []
            if c.get("min_value") is not None or c.get("max_value") is not None
        ]
        if not bounds and (
            state.get("min_value") is not None or state.get("max_value") is not None
        ):
            # "10 assists last game": a bare count carries its bound on the state.
            bounds = [state]
        if (
            len(bounds) != 1
            or bounds[0].get("stat") not in _YES_NO_STATS
            or state.get("special_event")
            or state.get("occurrence_event")
        ):
            checks = []
            break
        checks.append({key: bounds[0].get(key) for key in ("stat", "min_value", "max_value")})
    outcome_checked = any("outcome" in c for c in checks)
    if checks and (outcome_checked or not request.get("outcome")) and not request.get("event"):
        notes.append(
            "yes_no_last_game: "
            + json.dumps({**request, "outcome": None, "checks": checks, "any": True})
        )
    parsed["notes"] = notes
    # The clauses are checks on the listed game, not filters choosing it.
    parsed["extra_conditions"] = []
    result = _execute_build_result(parsed["route"], parsed["route_kwargs"], [])
    return result, parsed


def _execute_or_query_build_result(query: str) -> tuple:
    """Build a structured result for OR queries.

    Returns ``(result, parsed)`` so the caller can use the parsed state
    directly without re-parsing the query.

    ``_build_parse_state``, ``_merge_inherited_context``, and ``parse_query``
    are still imported lazily here because they depend on ``_finalize_route``
    and all of the parse-helper functions that live in ``natural_query.py``.
    Moving them cleanly requires extracting the full parsing layer into a
    dedicated module (a separate, larger cleanup pass).
    """
    # Lazy imports to avoid circular dependency with natural_query.py
    from nbatools.commands.natural_query import (
        _build_parse_state,
        _merge_inherited_context,
        parse_query,
    )

    clauses = _split_or_clauses(query)
    if len(clauses) <= 1:
        parsed = parse_query(query)
        result = _execute_build_result(
            parsed["route"], parsed["route_kwargs"], parsed.get("extra_conditions", [])
        )
        return result, parsed

    yes_no = _or_yes_no_last_game(query, clauses)
    if yes_no is not None:
        return yes_no

    full = parse_query(query)
    if full.get("route") == "player_game_finder" and (full.get("route_kwargs") or {}).get(
        "condition_expression"
    ):
        expression = full["route_kwargs"]["condition_expression"]
        return _execute_grouped_boolean_build_result(expression, full), full
    if full.get("distinct_player_count") and full.get("route") == "player_occurrence_leaders":
        condition_text = _distinct_player_boolean_text(query, full)
        return _execute_grouped_boolean_build_result(condition_text, full), full
    if full.get("last_n_scope") == "original_window":
        raise ValueError("Original participation windows with OR logic are not yet supported")

    base = _build_parse_state(query)
    # The raw name detections can mistake a list member for the subject.
    # Inherit the executable scope, including a cleared invented team, while
    # _merge_inherited_context still gives each clause's own scope precedence.
    canonical = full.get("route_kwargs") or {}
    if not isinstance(canonical.get("opponent"), list):
        try:
            canonical = parse_query(clauses[0]).get("route_kwargs") or {}
        except ValueError:
            canonical = {}
    for key in ("player", "team", "opponent"):
        if key in canonical:
            base[key] = canonical[key]
    full_kwargs = full.get("route_kwargs") or {}
    from nbatools.commands._player_game_context import team_subject_stat_conditions

    opponents = canonical.get("opponent")
    owned_or = isinstance(opponents, list) and any(
        item["team"] in opponents
        for clause in clauses
        for item in team_subject_stat_conditions(clause, tuple(opponents))
    )
    if owned_or and (
        full.get("route") != "game_finder"
        or not full_kwargs.get("team")
        or full_kwargs.get("player")
        or not isinstance(full_kwargs.get("opponent"), list)
        or full_kwargs.get("last_n")
    ):
        raise ValueError("This named-opponent OR composition is not yet supported.")

    conditionless = False
    explicit_season_pattern = re.compile(r"\b(?:19|20)\d{2}-\d{2}\b")
    full_query_has_explicit_season = bool(explicit_season_pattern.search(normalize_text(query)))
    clause_parsed = []
    for clause in clauses:
        clause_state = _build_parse_state(clause)
        owned_condition = None
        if owned_or:
            # A bare "Wizards score 125" names a predicate owner, not a
            # replacement subject. Mask only its consumed stat-clause span
            # before deciding whether another explicit subject was written.
            from nbatools.commands._matchup_utils import (
                _tail_is_read_scope,
                names_other_player_availability,
            )
            from nbatools.commands.natural_query import _team_mentions

            owners = team_subject_stat_conditions(clause, tuple(canonical["opponent"]))
            if len(owners) != 1 or owners[0]["team"] not in canonical["opponent"]:
                raise ValueError("Each named-opponent OR branch needs one qualified stat owner.")
            owner = owners[0]
            if not _tail_is_read_scope(clause, owner["end"]) or names_other_player_availability(
                clause, None
            ):
                # Exact recognized bounds do not prove that an additional
                # player/status clause was consumed, even for an unknown name.
                raise ValueError("This named-opponent OR branch has an unread condition.")
            remaining = clause[: owner["start"]] + " " + clause[owner["end"] :]
            if not _team_mentions(remaining):
                from nbatools.commands._player_game_context import _CLAUSE_OPENER

                prefix = clause[: owner["start"]]
                opener = _CLAUSE_OPENER.search(prefix)
                prefix = prefix[: opener.start()] if opener else prefix
                if not _tail_is_read_scope(" " + prefix.strip(), 0):
                    raise ValueError("This named-opponent OR branch has an unread condition.")
                clause_state.update(team=canonical["team"], opponent=canonical["opponent"])
            owned_condition = {
                "stat": "opponent_" + owner["stat"],
                "min_value": owner["min_value"],
                "max_value": owner["max_value"],
                "opponent_team": owner["team"],
            }
        if full_query_has_explicit_season and not explicit_season_pattern.search(clause):
            clause_state["season"] = None
            clause_state["start_season"] = None
            clause_state["end_season"] = None
        # "LeBron 30 points or 10 assists in the playoffs / since 2024": a scope
        # written once (usually at the end) belongs to every clause that names
        # none of its own ("30 points in 2024-25 or 10 assists in 2025-26"
        # keeps each).
        if not _CLAUSE_SCOPE.search(clause):
            if base.get("season_type") and base["season_type"] != "Regular Season":
                clause_state["season_type"] = base["season_type"]
            if base.get("start_season") and base.get("end_season"):
                clause_state.update(
                    season=None,
                    start_season=base["start_season"],
                    end_season=base["end_season"],
                    season_defaulted=False,
                )
            elif base.get("season") and not base.get("season_defaulted"):
                clause_state.update(
                    season=base["season"],
                    start_season=None,
                    end_season=None,
                    season_defaulted=False,
                )
        has_condition = (
            clause_state.get("min_value") is not None
            or clause_state.get("max_value") is not None
            or bool(clause_state.get("occurrence_event"))
        )
        if (
            has_condition
            and not base.get("summary_intent")
            and not base.get("count_intent")
            and not _SUMMARY_WORDS.search(normalize_text(query))
        ):
            # An OR clause with a stat condition is a game list ("LeBron 30
            # points since 2024" alone reads as a span summary). A clause with
            # no condition ("or better", "or 2024-25") still refuses below.
            clause_state["finder_intent"] = True
        merged = _merge_inherited_context(base, clause_state)
        if owned_or:
            kwargs = merged.get("route_kwargs") or {}
            if (
                merged["route"] != "game_finder"
                or kwargs.get("team") != canonical["team"]
                or kwargs.get("opponent") != canonical["opponent"]
                or kwargs.get("conditions") != [owned_condition]
                or kwargs.get("unsupported_filters")
            ):
                raise ValueError(
                    "This named-opponent OR branch has an unsupported scope or condition."
                )
        if not has_condition and not (merged.get("route_kwargs") or {}).get("conditions"):
            # "Lakers or Celtics over 130 points": a clause with no condition
            # would list every game of that team. ("top 3 games by assists
            # with 20 points" carries its bound in the route's conditions.)
            conditionless = True
        clause_parsed.append(merged)

    allowed_routes = {"player_game_finder", "game_finder"}
    routes = {item["route"] for item in clause_parsed}
    if conditionless or len(routes) != 1 or list(routes)[0] not in allowed_routes:
        raise ValueError(
            "Top-level OR is currently supported for finder-style queries, for example: "
            "'Jokic over 25 points or over 10 rebounds' or "
            "'Celtics over 120 points or over 15 threes'."
        )

    results = []
    for item in clause_parsed:
        # Each clause keeps every game: a capped list per clause ("top 25 by
        # points", "top 25 by assists") merged into an arbitrary subset.
        kwargs = {**item["route_kwargs"], "limit": None}
        results.append(
            _execute_build_result(item["route"], kwargs, item.get("extra_conditions", []))
        )

    parsed = dict(base)
    if clause_parsed:
        first = clause_parsed[0]
        parsed["route"] = first["route"]
        parsed["route_kwargs"] = dict(first["route_kwargs"])
        boolean_conditions = normalize_stat_conditions(base.get("threshold_conditions"))
        if boolean_conditions:
            parsed["conditions"] = boolean_conditions
            parsed["route_kwargs"]["conditions"] = boolean_conditions

    # An unavailable branch cannot be silently treated as an empty sample.
    for result in results:
        if isinstance(result, NoResult) and result.result_reason not in (None, "no_match"):
            return result, full
    combined = _combine_or_results(results)
    rank_stat = _or_rank_stat(canonicalize_ranked_stat_games(normalize_text(query)))
    if rank_stat and isinstance(combined, FinderResult) and rank_stat in combined.games:
        # "LeBron top 5 scoring games with 30 points or 10 assists": the
        # ranking stat orders the merged list (it was by date).
        games = combined.games.sort_values(rank_stat, ascending=False, kind="stable")
        if "rank" in games:
            games = games.drop(columns="rank")
            games.insert(0, "rank", range(1, len(games) + 1))
        combined = FinderResult(games=games.reset_index(drop=True))
    top_n = base.get("top_n")
    if base.get("last_n") and base.get("last_n_scope") == "qualifying":
        # "LeBron's last 10 games with 20 points or 10 assists": the 10 most
        # recent games meeting either (each clause kept its own 10).
        top_n = min(top_n or base["last_n"], base["last_n"])
    if top_n and isinstance(combined, FinderResult) and len(combined.games) > top_n:
        # "LeBron's last 10 games with 30 points or 10 assists": the asked cap.
        combined = FinderResult(games=combined.games.head(top_n).reset_index(drop=True))

    # Different branch samples cannot be described by the first branch's
    # global opponent or by flattening all thresholds into one sample.
    branches = []
    execution_options = {
        "stat",
        "min_value",
        "max_value",
        "conditions",
        "limit",
        "sort_by",
        "ascending",
    }
    for item in clause_parsed:
        kwargs = item["route_kwargs"]
        scope = {
            key: value
            for key, value in kwargs.items()
            if key not in execution_options
            and value is not None
            and value is not False
            and value != ""
            and value != []
            and value != {}
        }
        primary = primary_condition_from_kwargs(kwargs)
        if primary and any(
            condition.get("opponent_team")
            and all(condition.get(key) == primary.get(key) for key in primary)
            for condition in kwargs.get("conditions") or []
        ):
            primary = None  # The same bound already carries its stronger named owner.
        conditions = normalize_stat_conditions(
            ([primary] if primary else [])
            + list(kwargs.get("conditions") or [])
            + list(item.get("extra_conditions") or [])
        )
        branches.append({"scope": scope, "conditions": conditions})
    if branches and (
        owned_or or any(branch["scope"] != branches[0]["scope"] for branch in branches[1:])
    ):
        parsed["boolean_filter_branches"] = branches
        for key in set().union(*(branch["scope"] for branch in branches)):
            values = [branch["scope"].get(key) for branch in branches]
            if any(value != values[0] for value in values[1:]):
                parsed[key] = parsed["route_kwargs"][key] = None
        for key in ("conditions", "threshold_conditions", "extra_conditions"):
            parsed[key] = []
        parsed["route_kwargs"]["conditions"] = []
        for key in ("min_value", "max_value"):
            parsed[key] = parsed["route_kwargs"][key] = None
        parsed["stat"] = parsed["route_kwargs"]["stat"] = rank_stat
    return combined, parsed


def _execute_grouped_boolean_build_result(condition_text: str, parsed: dict):
    """Build a structured result for grouped boolean queries.

    ``parsed`` must be the result of ``parse_query(query)`` and is accepted as
    a parameter so the caller can supply it directly, avoiding a second
    ``parse_query`` call inside this function.

    ``condition_text`` must be the result of
    ``_extract_grouped_condition_text(query)`` and is accepted as a parameter
    so the caller controls all text pre-processing, keeping this function free
    of raw query string access.
    """
    route = parsed["route"]
    if parsed.get("last_n_scope") == "original_window":
        raise ValueError("Original participation windows with grouped logic are not yet supported")

    if route != "player_game_finder" and any(
        "opponent_team" in c for c in (parsed.get("route_kwargs") or {}).get("conditions") or []
    ):
        # This older boolean tree reparses plain stat bounds and cannot carry
        # an opponent owner. Do not discard an owned predicate on this path.
        raise ValueError("Named opponent stat conditions with grouped logic are not yet supported.")

    if route == "player_occurrence_leaders" and parsed.get("distinct_player_count"):
        # Existing occurrence filters select the common base, then the shared
        # tree runs before aggregation and before any leaderboard display limit.
        kwargs = dict(parsed["route_kwargs"])
        for key in (
            "stat",
            "min_value",
            "max_value",
            "conditions",
            "special_event",
            "occurrence_event",
        ):
            kwargs.pop(key, None)
        kwargs.update(condition_expression=condition_text, limit=None)
        parsed["condition_expression"] = condition_text
        parsed["route_kwargs"] = kwargs
        return _execute_build_result(route, kwargs)

    if route in {"player_game_summary", "player_split_summary"}:
        if not expression_contains_boolean_ops(condition_text):
            raise ValueError("No grouped boolean expression detected.")

        tree = parse_condition_text(condition_text)
        base_df = _load_grouped_player_base_df(parsed)

        if base_df.empty:
            qc = "summary" if route == "player_game_summary" else "split_summary"
            return NoResult(query_class=qc)

        filtered_df = evaluate_condition_tree(tree, base_df)

        if filtered_df.empty:
            qc = "summary" if route == "player_game_summary" else "split_summary"
            return NoResult(query_class=qc)

        build_fn = _get_build_result_map()[route]
        if route == "player_game_summary":
            return build_fn(
                season=parsed["season"],
                start_season=parsed["start_season"],
                end_season=parsed["end_season"],
                season_type=parsed["season_type"],
                player=parsed["player"],
                team=parsed["team"],
                opponent=parsed["opponent"],
                home_only=parsed["home_only"],
                away_only=parsed["away_only"],
                wins_only=parsed["wins_only"],
                losses_only=parsed["losses_only"],
                stat=None,
                min_value=None,
                max_value=None,
                last_n=None,
                df=filtered_df,
            )
        else:
            return build_fn(
                split=parsed["split_type"],
                season=parsed["season"],
                start_season=parsed["start_season"],
                end_season=parsed["end_season"],
                season_type=parsed["season_type"],
                player=parsed["player"],
                team=parsed["team"],
                opponent=parsed["opponent"],
                stat=None,
                min_value=None,
                max_value=None,
                last_n=None,
                df=filtered_df,
            )

    if route in {"game_summary", "team_split_summary"}:
        if not expression_contains_boolean_ops(condition_text):
            raise ValueError("No grouped boolean expression detected.")

        tree = parse_condition_text(condition_text)
        base_df = _load_grouped_team_base_df(parsed)

        if base_df.empty:
            return NoResult(query_class="summary" if route == "game_summary" else "split_summary")

        filtered_df = evaluate_condition_tree(tree, base_df)

        if filtered_df.empty:
            return NoResult(query_class="summary" if route == "game_summary" else "split_summary")

        build_fn = _get_build_result_map()[route]
        if route == "game_summary":
            return build_fn(
                season=parsed["season"],
                start_season=parsed["start_season"],
                end_season=parsed["end_season"],
                season_type=parsed["season_type"],
                team=parsed["team"],
                opponent=parsed["opponent"],
                home_only=parsed["home_only"],
                away_only=parsed["away_only"],
                wins_only=parsed["wins_only"],
                losses_only=parsed["losses_only"],
                stat=None,
                min_value=None,
                max_value=None,
                last_n=None,
                df=filtered_df,
            )
        else:
            return build_fn(
                split=parsed["split_type"],
                season=parsed["season"],
                start_season=parsed["start_season"],
                end_season=parsed["end_season"],
                season_type=parsed["season_type"],
                team=parsed["team"],
                opponent=parsed["opponent"],
                stat=None,
                min_value=None,
                max_value=None,
                last_n=None,
                df=filtered_df,
            )

    if route not in {"player_game_finder", "game_finder"}:
        raise ValueError(
            "Grouped boolean logic is currently supported for finder, player summary/split, "
            "and team summary/split natural queries."
        )

    if not expression_contains_boolean_ops(condition_text):
        raise ValueError("No grouped boolean expression detected.")

    tree = parse_condition_text(
        condition_text, team=parsed.get("team"), opponent=parsed.get("opponent")
    )

    # Build a base result without stat filters to get all matching games
    base_kwargs = dict(parsed["route_kwargs"])
    base_kwargs["stat"] = None
    base_kwargs["min_value"] = None
    base_kwargs["max_value"] = None
    base_kwargs["conditions"] = None
    base_kwargs.pop("condition_expression", None)
    # A display limit applies after evaluating the complete boolean expression.
    # Limiting the unfiltered base silently discards older qualifying games.
    result_limit = base_kwargs.get("limit")
    base_kwargs["limit"] = None
    base_kwargs["sort_by"] = "game_date"
    base_kwargs["ascending"] = False

    from nbatools.commands.query_boolean_parser import condition_tree_leaves

    if route == "player_game_finder" and (
        base_kwargs.get("quarter") is not None
        or base_kwargs.get("half") is not None
        or any(n.stat.startswith(("team_", "opponent_")) for n in condition_tree_leaves(tree))
    ):
        base_kwargs["condition_expression"] = condition_text
        base_kwargs["limit"] = result_limit
        parsed["condition_expression"] = condition_text
        parsed["route_kwargs"] = base_kwargs
        return _execute_build_result(route, base_kwargs)

    base_result = _execute_build_result(route, base_kwargs)
    if isinstance(base_result, NoResult):
        return base_result

    df = _get_result_primary_df(base_result)
    if df is None or df.empty:
        return NoResult(query_class="finder")

    df = evaluate_condition_tree(tree, df)

    if df.empty:
        return NoResult(query_class="finder")

    if "game_date" in df.columns:
        try:
            df["_game_date_sort"] = pd.to_datetime(df["game_date"], errors="coerce")
            sort_cols = ["_game_date_sort"]
            ascending_list = [False]
            if "game_id" in df.columns:
                sort_cols.append("game_id")
                ascending_list.append(False)
            df = df.sort_values(sort_cols, ascending=ascending_list)
            df = df.drop(columns="_game_date_sort")
        except Exception:
            pass  # sorting is best-effort; failure here is cosmetic only

    if result_limit is not None:
        df = df.head(result_limit)

    if "rank" in df.columns:
        df = df.drop(columns="rank")
        df.insert(0, "rank", range(1, len(df) + 1))

    return FinderResult(games=df)


# ---------------------------------------------------------------------------
# Grouped-boolean helpers
# ---------------------------------------------------------------------------


def _bind_distinct_player_opponents(query: str, parsed: dict, kwargs: dict) -> None:
    """Keep a common opponent list out of the subject-team slot."""
    from nbatools.commands._parse_helpers import opponent_lists
    from nbatools.commands.natural_query import _team_mentions

    text = normalize_text(query)
    lists = opponent_lists(text, repeated_leads=True, allow_subject_before=True)
    if not lists:
        return
    if len(lists) != 1:
        raise ValueError("Multiple opponent scopes cannot be flattened into a common filter.")
    start, end, opponents = lists[0]
    outside = text[:start] + " " * (end - start) + text[end:]
    subjects = {team for _, _, team in _team_mentions(outside)}
    if len(subjects) > 1:
        raise ValueError("Multiple subject-team scopes are not yet supported here.")
    subject = next(iter(subjects), None)
    kwargs.update(team=subject, opponent=list(dict.fromkeys(opponents)))
    parsed.update(team=subject, opponent=kwargs["opponent"])


def _distinct_player_boolean_text(query: str, parsed: dict) -> str:
    """Read a complete stat expression and retain only proven common scope."""
    from nbatools.commands._leaderboard_eligibility import (
        _SLOT_CLAIMS,
        _claimed_ranges,
        _residual_tokens,
    )
    from nbatools.commands.query_boolean_parser import consume_condition_at

    text = normalize_text(query)
    if (
        parsed.get("player_a")
        or parsed.get("player_b")
        or (parsed.get("distinct_player_count") and parsed.get("player"))
    ):
        raise ValueError("Cross-player boolean conditions are not yet supported.")
    if parsed.get("last_n") or parsed.get("top_n"):
        raise ValueError("Ranked/windowed distinct-player boolean counts are not yet supported.")
    spans = []
    for m in re.finditer(r"(?<!\w)(?=\S)", text):
        found = consume_condition_at(
            text, m.start(), team=parsed.get("team"), opponent=parsed.get("opponent")
        )
        if found:
            spans.append((m.start(), found[1]))
    if not spans:
        raise ValueError("No complete statistical boolean expression was read.")
    start, end = min(a for a, _ in spans), max(b for _, b in spans)
    while start and text[start - 1] in " (":
        start -= 1
    while end < len(text) and text[end] in " )":
        end += 1
    expression = text[start:end].strip()
    # No names, filters or other clauses between predicates are stripped.
    parse_condition_text(expression, team=parsed.get("team"), opponent=parsed.get("opponent"))
    outer = text[:start] + " " + text[end:]
    if not parsed.get("distinct_player_count") and re.search(r"\b(?:unique|distinct)\b", outer):
        raise ValueError("A global unique-game projection is not yet supported")
    from nbatools.commands._parse_helpers import opponent_lists

    for a, b, _ in reversed(opponent_lists(outer, repeated_leads=True, allow_subject_before=True)):
        outer = outer[:a] + " " * (b - a) + outer[b:]
    if contains_boolean_or(outer):
        raise ValueError(
            "Boolean scope clauses outside the statistical expression are not yet supported."
        )
    # A detected field is claimable only if this consumer actually receives it.
    # Reuse the existing scope claims; do not let leaderboard-only qualifiers
    # disappear merely because the broad parse recognized them.
    scope = dict(parsed)
    kwargs = parsed.get("route_kwargs") or {}
    for keys, _ in _SLOT_CLAIMS:
        for key in keys:
            scope[key] = kwargs.get(key)
    scope["min_value"] = scope["max_value"] = None
    ranges = _claimed_ranges(outer, scope, None)
    if kwargs.get("player"):
        from nbatools.commands.entity_resolution import (
            _normalize_for_matching,
            allowed_player_reference_tokens,
        )

        allowed = allowed_player_reference_tokens(kwargs["player"])
        ranges.extend(
            m.span()
            for m in re.finditer(r"[^\W\d_]+", outer)
            if _normalize_for_matching(m.group()) in allowed
        )
    grammar = (
        r"\b(?:how\s+many|number\s+of|count(?:\s+of)?|distinct|different|unique|players?)\b",
        r"\b(?:a|an|the|game|games|with|had|have|has|did|got|posted|recorded|put\s+up|in|during|for|from|at|on|that|who|show|me|list|find)\b",
    )
    for pattern in grammar:
        ranges.extend(m.span() for m in re.finditer(pattern, outer))
    if _residual_tokens(outer, ranges):
        raise ValueError("The distinct-player boolean request contains an unread scope or clause.")
    return expression


def _extract_grouped_condition_text(
    query: str,
    *,
    player: str | None = None,
    team: str | None = None,
    parsed: dict | None = None,
) -> str:
    if parsed and (
        parsed.get("distinct_player_count") or parsed.get("route") == "player_game_finder"
    ):
        return _distinct_player_boolean_text(query, parsed)
    normalized = normalize_text(query)
    condition_text = normalized

    for entity in (player, team):
        if entity:
            condition_text = re.sub(rf"\b{re.escape(normalize_text(entity))}\b", "", condition_text)

    for name in _SORTED_PLAYER_ALIAS_NAMES:
        condition_text = re.sub(rf"\b{re.escape(name)}\b", "", condition_text)

    for name in _SORTED_TEAM_ALIAS_NAMES:
        condition_text = re.sub(rf"\b{re.escape(name)}\b", "", condition_text)

    # Consume the resolved season phrase before removing standalone season tokens.
    # Leading "In 2023-24, ... with (...)" must leave the same condition tree
    # as the equivalent trailing-season form; unknown clauses remain unparsed.
    condition_text = re.sub(
        r"\bfrom\s+(?:19|20)\d{2}-\d{2}\s+to\s+(?:19|20)\d{2}-\d{2}\b", "", condition_text
    )
    condition_text = re.sub(r"\b(?:(?:in|during)\s+)?(?:19|20)\d{2}-\d{2}\b,?", "", condition_text)
    condition_text = re.sub(r"\b(last|past|recent)\s+\d+\s+games?\b", "", condition_text)
    condition_text = re.sub(r"\b(last|past|recent)\s+\d+\b", "", condition_text)
    condition_text = re.sub(r"\b(playoff|playoffs|postseason)\b", "", condition_text)
    condition_text = re.sub(r"\bhome\s+vs\.?\s+away\b", "", condition_text)
    condition_text = re.sub(r"\bwins?\s+vs\.?\s+loss(?:es)?\b", "", condition_text)
    condition_text = re.sub(
        r"\b(summary|summarize|average|averages|avg|record|split|form|where|(?:player\s+)?games|game"
        r"|show\s+me|list|find|give\s+me|how\s+many|count|number\s+of"
        r"|did|have|has|had)\b",
        "",
        condition_text,
    )
    condition_text = re.sub(r"\b(home|away|road|wins?|loss(?:es)?|won|lost)\b", "", condition_text)
    condition_text = re.sub(r"\b(vs\.?|versus|against)\s+[a-z0-9 .&'\-]+\b", "", condition_text)
    condition_text = re.sub(r"^(vs\.?|versus)\s+", "", condition_text)
    condition_text = re.sub(r"\b(?:in|during)\s*[?!.]*\s*$", "", condition_text)
    condition_text = re.sub(r"^\s*with\s+(?=\()", "", condition_text)
    condition_text = condition_text.strip(" ?!.")

    return normalize_text(condition_text)


def _load_grouped_player_base_df(parsed: dict) -> pd.DataFrame:
    seasons = resolve_player_summary_seasons(
        parsed["season"],
        parsed["start_season"],
        parsed["end_season"],
    )
    df = load_player_summary_games(seasons, parsed["season_type"])

    home_only = parsed["home_only"]
    away_only = parsed["away_only"]
    wins_only = parsed["wins_only"]
    losses_only = parsed["losses_only"]

    if parsed["route"] == "player_split_summary":
        home_only = False
        away_only = False
        wins_only = False
        losses_only = False

    df = apply_player_summary_filters(
        df=df,
        player=parsed["player"],
        team=parsed["team"],
        opponent=parsed["opponent"],
        home_only=home_only,
        away_only=away_only,
        wins_only=wins_only,
        losses_only=losses_only,
        stat=None,
        min_value=None,
        max_value=None,
        last_n=parsed["last_n"],
    )
    return df


def _load_grouped_team_base_df(parsed: dict) -> pd.DataFrame:
    seasons = resolve_team_summary_seasons(
        parsed["season"],
        parsed["start_season"],
        parsed["end_season"],
    )
    df = load_team_summary_games(seasons, parsed["season_type"])

    home_only = parsed["home_only"]
    away_only = parsed["away_only"]
    wins_only = parsed["wins_only"]
    losses_only = parsed["losses_only"]

    if parsed["route"] == "team_split_summary":
        home_only = False
        away_only = False
        wins_only = False
        losses_only = False

    df = apply_team_summary_filters(
        df=df,
        team=parsed["team"],
        opponent=parsed["opponent"],
        home_only=home_only,
        away_only=away_only,
        wins_only=wins_only,
        losses_only=losses_only,
        stat=None,
        min_value=None,
        max_value=None,
        last_n=parsed["last_n"],
    )
    return df


# ---------------------------------------------------------------------------
# CLI rendering / export
# ---------------------------------------------------------------------------


def render_query_result(
    query_result,
    query: str,
    pretty: bool = True,
    export_csv_path: str | None = None,
    export_txt_path: str | None = None,
    export_json_path: str | None = None,
) -> None:
    """Render a QueryResult to console and/or export files.

    This is the CLI rendering layer.  It takes a ``QueryResult`` from the
    query service and handles pretty/raw display and CSV/TXT/JSON exports.
    """
    result = query_result.result
    metadata = dict(query_result.metadata)
    query_class = route_to_query_class(query_result.route)

    # Build the wrapped raw output text
    if isinstance(result, NoResult):
        reason = result.result_reason or result.reason or "no_match"
        if result.result_status == "error":
            wrapped = build_error_output(metadata, reason=reason)
        else:
            wrapped = build_no_result_output(metadata, reason=reason)
    else:
        wrapped = wrap_result_with_metadata(result, metadata, query_class)

    # Export directly from structured result
    if export_csv_path:
        write_csv_from_result(result, export_csv_path)

    if export_json_path:
        write_json_from_result(result, export_json_path, metadata)

    if export_txt_path:
        if pretty:
            text_to_save = format_pretty_from_result(result, query)
        else:
            text_to_save = wrapped
        _p = Path(export_txt_path)
        if _p.parent != Path("."):
            _p.parent.mkdir(parents=True, exist_ok=True)
        _p.write_text(
            text_to_save + ("" if text_to_save.endswith("\n") else "\n"),
            encoding="utf-8",
        )

    # Console output
    if not pretty:
        print(wrapped, end="" if wrapped.endswith("\n") else "\n")
        return

    pretty_text = format_pretty_from_result(result, query)
    print(pretty_text)
