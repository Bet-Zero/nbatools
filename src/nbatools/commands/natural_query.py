import re
from contextvars import ContextVar

import pandas as pd

from nbatools.commands import _seasons
from nbatools.commands._compound_event_authorization import (
    CompoundEventAuthorization,
    authorize_compound_event_route,
    declared_event_conditions,
    unrouted_compound_event_reason,
    unsupported_availability_status,
)
from nbatools.commands._condition_utils import normalize_stat_conditions, stat_conditions_cover
from nbatools.commands._confidence import compute_parse_confidence, generate_alternates
from nbatools.commands._constants import (
    LOWER_IS_BETTER_STATS,
    STAT_ALIASES,
    STAT_PATTERN,
    TEAM_SEASON_ADVANCED_STATS,
    contains_boolean_or,
    normalize_text,
    route_to_intent,
)
from nbatools.commands._date_utils import (
    MONTH_NAME_TO_NUM,
    current_query_date,
    explicit_date_is_open_ended,
    extract_date_range,
    has_explicit_calendar_date,
    invalid_explicit_date,
    literal_query_day,
    season_span_ends_on_literal_day,
    seasons_for_explicit_dates,
    strip_explicit_calendar_date_clauses,
    unread_date_landmark,
    unread_month_pair,
    uses_fuzzy_date_term,
)
from nbatools.commands._default_rules import (
    metric_only_leaderboard_default,
    player_stat_context_summary_default,
    player_threshold_finder_default,
    player_timeframe_summary_default,
    streak_default_window,
    team_threshold_finder_default,
)
from nbatools.commands._leaderboard_eligibility import (
    METRIC_SCOPE_UNSUPPORTED as LEADERBOARD_METRIC_SCOPE_UNSUPPORTED,
)
from nbatools.commands._leaderboard_eligibility import (
    MULTIPLE_METRICS as LEADERBOARD_MULTIPLE_METRICS,
)
from nbatools.commands._leaderboard_eligibility import (
    NO_REQUESTED_METRIC as LEADERBOARD_METRIC_REQUIRED,
)
from nbatools.commands._leaderboard_eligibility import (
    SINGLE_GAME_RANKING,
    LeaderboardEligibility,
    anchored_leaderboard_metric,
    assess_leaderboard_request,
    requested_leaderboard_metrics,
    season_leaderboard_stat,
    unrouted_ranking_reason,
)
from nbatools.commands._leaderboard_eligibility import (
    UNCLEAR_REQUEST as LEADERBOARD_REQUEST_UNCLEAR,
)
from nbatools.commands._leaderboard_eligibility import (
    UNSUPPORTED_AGGREGATION as LEADERBOARD_AGGREGATION_UNSUPPORTED,
)
from nbatools.commands._leaderboard_utils import (
    detect_player_leaderboard_stat,
    detect_team_leaderboard_stat,
    wants_ascending_leaderboard,
)
from nbatools.commands._lineup_on_off_route_utils import try_lineup_on_off_route
from nbatools.commands._matchup_utils import (
    _bare_surname,
    comparison_operand_phrases,
    comparison_side_reading,
    detect_bare_player_vs_player_query,
    detect_head_to_head,
    detect_opponent,
    detect_opponent_player,
    detect_player,
    detect_player_resolved,
    detect_team_resolved,
    detect_unresolved_availability_player,
    detect_unresolved_player_typo,
    detect_with_player,
    detect_without_player,
    extract_adjacent_playoff_team_comparison,
    extract_player_comparison,
    extract_team_comparison,
    names_other_player_availability,
    presence_names_player_condition,
    presence_states_player_condition,
)
from nbatools.commands._natural_query_execution import (  # noqa: F401
    _apply_extra_conditions_to_result,
    _combine_or_results,
    _execute_build_result,
    _execute_grouped_boolean_build_result,
    _execute_or_query_build_result,
    _get_build_result_map,
    _split_or_clauses,
    render_query_result,
)
from nbatools.commands._occurrence_route_utils import (
    _COMPOUND_STAT_MAP,  # noqa: F401
    _parse_single_threshold,  # noqa: F401
    extract_compound_occurrence_event,
    extract_occurrence_event,
    players_with_counted_event,
    try_compound_occurrence_route,
    try_league_game_finder_route,
    try_league_streak_route,
    try_occurrence_count_route,
    wants_occurrence_leaderboard,
)
from nbatools.commands._parse_helpers import (
    _POSITION_GROUP_PATTERNS,
    _STAT_THRESHOLD_AFTER_NUMBER,
    ONE_POSSESSION_REWRITE,
    ONE_POSSESSION_TERM_PRESENT,
    _team_at,
    extract_min_attempts,
    names_unread_team_total,
    opponent_lists,
    season_span_ends_in_current_season,
    text_without_min_attempts,
)
from nbatools.commands._parse_helpers import (
    _TEAM_LEADER_RATES as _TEAM_LEADER_RATES,
)
from nbatools.commands._parse_helpers import (
    STREAK_SPECIAL_PATTERNS as STREAK_SPECIAL_PATTERNS,
)
from nbatools.commands._parse_helpers import (
    TEAM_STREAK_SPECIAL_PATTERNS as TEAM_STREAK_SPECIAL_PATTERNS,
)
from nbatools.commands._parse_helpers import (
    build_game_context_filter_notes as build_game_context_filter_notes,
)
from nbatools.commands._parse_helpers import (
    build_on_off_note as build_on_off_note,
)
from nbatools.commands._parse_helpers import (
    build_opponent_quality_note as build_opponent_quality_note,
)
from nbatools.commands._parse_helpers import (
    build_period_filter_note as build_period_filter_note,
)
from nbatools.commands._parse_helpers import (
    build_role_filter_note as build_role_filter_note,
)
from nbatools.commands._parse_helpers import (
    canonicalize_ranked_stat_games as canonicalize_ranked_stat_games,
)
from nbatools.commands._parse_helpers import (
    canonicalize_sample_phrases as canonicalize_sample_phrases,
)
from nbatools.commands._parse_helpers import (
    default_season_for_context as default_season_for_context,
)
from nbatools.commands._parse_helpers import (
    detect_award_query_boundary as detect_award_query_boundary,
)
from nbatools.commands._parse_helpers import (
    detect_back_to_back as detect_back_to_back,
)
from nbatools.commands._parse_helpers import (
    detect_career_intent as detect_career_intent,
)
from nbatools.commands._parse_helpers import (
    detect_championship_count_boundary as detect_championship_count_boundary,
)
from nbatools.commands._parse_helpers import (
    detect_clutch as detect_clutch,
)
from nbatools.commands._parse_helpers import (
    detect_distinct_player_count as detect_distinct_player_count,
)
from nbatools.commands._parse_helpers import (
    detect_distinct_team_count as detect_distinct_team_count,
)
from nbatools.commands._parse_helpers import (
    detect_half as detect_half,
)
from nbatools.commands._parse_helpers import (
    detect_home_away as detect_home_away,
)
from nbatools.commands._parse_helpers import (
    detect_last_n_scope as detect_last_n_scope,
)
from nbatools.commands._parse_helpers import (
    detect_lineup_query as detect_lineup_query,
)
from nbatools.commands._parse_helpers import (
    detect_month_rank as detect_month_rank,
)
from nbatools.commands._parse_helpers import (
    detect_multi_player_aggregate as detect_multi_player_aggregate,
)
from nbatools.commands._parse_helpers import (
    detect_nationally_televised as detect_nationally_televised,
)
from nbatools.commands._parse_helpers import (
    detect_on_off as detect_on_off,
)
from nbatools.commands._parse_helpers import (
    detect_one_possession as detect_one_possession,
)
from nbatools.commands._parse_helpers import (
    detect_opponent_conference as detect_opponent_conference,
)
from nbatools.commands._parse_helpers import (
    detect_opponent_conference_boundary as detect_opponent_conference_boundary,
)
from nbatools.commands._parse_helpers import (
    detect_opponent_conference_geography_boundary as detect_opponent_conference_geography_boundary,
)
from nbatools.commands._parse_helpers import (
    detect_opponent_division as detect_opponent_division,
)
from nbatools.commands._parse_helpers import (
    detect_opponent_division_boundary as detect_opponent_division_boundary,
)
from nbatools.commands._parse_helpers import (
    detect_opponent_quality as detect_opponent_quality,
)
from nbatools.commands._parse_helpers import (
    detect_player_summary_stat_context as detect_player_summary_stat_context,
)
from nbatools.commands._parse_helpers import (
    detect_quarter as detect_quarter,
)
from nbatools.commands._parse_helpers import (
    detect_rest_days as detect_rest_days,
)
from nbatools.commands._parse_helpers import (
    detect_role as detect_role,
)
from nbatools.commands._parse_helpers import (
    detect_role_leaderboard_boundary as detect_role_leaderboard_boundary,
)
from nbatools.commands._parse_helpers import (
    detect_rookie_leaderboard_boundary as detect_rookie_leaderboard_boundary,
)
from nbatools.commands._parse_helpers import (
    detect_schedule_lookup_boundary as detect_schedule_lookup_boundary,
)
from nbatools.commands._parse_helpers import (
    detect_season_high_intent as detect_season_high_intent,
)
from nbatools.commands._parse_helpers import (
    detect_season_type as detect_season_type,
)
from nbatools.commands._parse_helpers import (
    detect_series_comeback as detect_series_comeback,
)
from nbatools.commands._parse_helpers import (
    detect_series_situation as detect_series_situation,
)
from nbatools.commands._parse_helpers import (
    detect_sophomore_leaderboard_boundary as detect_sophomore_leaderboard_boundary,
)
from nbatools.commands._parse_helpers import (
    detect_split_type as detect_split_type,
)
from nbatools.commands._parse_helpers import (
    detect_stat as detect_stat,
)
from nbatools.commands._parse_helpers import (
    detect_stretch_query as detect_stretch_query,
)
from nbatools.commands._parse_helpers import (
    detect_subjective_best_player as detect_subjective_best_player,
)
from nbatools.commands._parse_helpers import (
    detect_team_bench_scoring_boundary as detect_team_bench_scoring_boundary,
)
from nbatools.commands._parse_helpers import (
    detect_team_leader_stat as detect_team_leader_stat,
)
from nbatools.commands._parse_helpers import (
    detect_team_rolling_stretch_boundary as detect_team_rolling_stretch_boundary,
)
from nbatools.commands._parse_helpers import (
    detect_team_stretch_request as detect_team_stretch_request,
)
from nbatools.commands._parse_helpers import (
    detect_wins_losses as detect_wins_losses,
)
from nbatools.commands._parse_helpers import (
    extract_bare_year_pair as extract_bare_year_pair,
)
from nbatools.commands._parse_helpers import (
    extract_bare_year_season as extract_bare_year_season,
)
from nbatools.commands._parse_helpers import (
    extract_last_n as extract_last_n,
)
from nbatools.commands._parse_helpers import (
    extract_last_n_seasons as extract_last_n_seasons,
)
from nbatools.commands._parse_helpers import (
    extract_min_games as extract_min_games,
)
from nbatools.commands._parse_helpers import (
    extract_min_occurrences as extract_min_occurrences,
)
from nbatools.commands._parse_helpers import (
    extract_min_value as extract_min_value,
)
from nbatools.commands._parse_helpers import (
    extract_opponent_points_allowed_conditions as extract_opponent_points_allowed_conditions,
)
from nbatools.commands._parse_helpers import (
    extract_position_filter as extract_position_filter,
)
from nbatools.commands._parse_helpers import (
    extract_relative_season as extract_relative_season,
)
from nbatools.commands._parse_helpers import (
    extract_season as extract_season,
)
from nbatools.commands._parse_helpers import (
    extract_season_list as extract_season_list,
)
from nbatools.commands._parse_helpers import (
    extract_season_range as extract_season_range,
)
from nbatools.commands._parse_helpers import (
    extract_since_season as extract_since_season,
)
from nbatools.commands._parse_helpers import (
    extract_streak_request as extract_streak_request,
)
from nbatools.commands._parse_helpers import (
    extract_team_streak_request as extract_team_streak_request,
)
from nbatools.commands._parse_helpers import (
    extract_threshold_conditions as extract_threshold_conditions,
)
from nbatools.commands._parse_helpers import (
    extract_top_n as extract_top_n,
)
from nbatools.commands._parse_helpers import (
    extract_top_n_games as extract_top_n_games,
)
from nbatools.commands._parse_helpers import (
    last_n_reach_back_seasons as last_n_reach_back_seasons,
)
from nbatools.commands._parse_helpers import (
    merge_opponent_points_allowed_conditions as merge_opponent_points_allowed_conditions,
)
from nbatools.commands._parse_helpers import (
    names_current_season as names_current_season,
)
from nbatools.commands._parse_helpers import (
    upper_bound_boundary as upper_bound_boundary,
)
from nbatools.commands._parse_helpers import (
    wants_count as wants_count,
)
from nbatools.commands._parse_helpers import (
    wants_finder as wants_finder,
)
from nbatools.commands._parse_helpers import (
    wants_leaderboard as wants_leaderboard,
)
from nbatools.commands._parse_helpers import (
    wants_recent_form as wants_recent_form,
)
from nbatools.commands._parse_helpers import (
    wants_split_summary as wants_split_summary,
)
from nbatools.commands._parse_helpers import (
    wants_summary as wants_summary,
)
from nbatools.commands._parse_helpers import (
    wants_team_leaderboard as wants_team_leaderboard,
)
from nbatools.commands._player_game_context import (
    _refuse_team_as_own_opponent,
    apply_player_game_context,
)
from nbatools.commands._playoff_record_route_utils import (
    _DECADE_SUPERLATIVE,
    _PLAYER_SERIES,
    detect_by_decade_intent,
    detect_by_round_intent,
    detect_how_did_playoffs,
    detect_playoff_appearance_intent,
    detect_playoff_history_intent,
    detect_playoff_round_filter,
    detect_record_intent,
    extract_decade_season_range,
    try_playoff_record_route,
    try_record_leaderboard_route,
)
from nbatools.commands._teammate_resolution import (
    AvailabilityConjunction,
    availability_pair,
    exact_condition_name,
    name_before_scope,
    played_matchup_pair,
    requested_availability_pair,
    requested_mixed_availability,
    requested_scalar_absence,
    resolve_teammate,
    shares_side,
)
from nbatools.commands._three_team_compare import three_teams
from nbatools.commands.entity_resolution import (
    TEAM_ALIASES,
    format_ambiguity_message,
    resolve_stat,
)
from nbatools.commands.freshness import compute_current_through
from nbatools.commands.query_boolean_parser import expression_contains_boolean_ops  # noqa: F401

# "leading at the half" (not "at the halfway point of the season")
_AT_THE_HALF = re.compile(r"\bat\s+the\s+half\b(?![- ]?way)")
_UNSUPPORTED_BOUNDARY_PHRASES = (
    # Score state during a game (no period scores are loaded).
    "in-game lead",
    "at halftime",
    "after 3 quarters",
    "after three quarters",
    "in the paint",
    "last 5 minutes",
    "last five minutes",
    "last 2 minutes",
    "last two minutes",
    "final 5 minutes",
    "final five minutes",
    "cooled off",
    "double-double over",
    "averaged a double-double",
    "paint points",
    "biggest triple-double",
    "drop-off",
    "co-star",
    "star teammate",
    "catch-and-shoot",
    "catch and shoot",
    "draw fouls",
    "draws fouls",
    "drawing fouls",
    "drawn fouls",
    "fouls drawn",
    "transition scorer",
    "isolation defender",
    "shot creator",
    "two-way",
    "all-around",
    "all around",
    "rebounding battle",
    "trailing after 3 quarters",
    "both play",
    "offensive rating when",
    "offensive rating without",
    "road by 20",
    "road team won by 20",
    "above .600",
    "salary",
    "contract",
)


# A minimum-attempts qualifier, in either the short or long form: "min 5
# attempts", "with at least 4 attempts per game". A number is what makes this a
# qualifier - the same test the metric boundary applies, where a metric next to
# a number is a condition rather than a ranking key.
#
# This used to be the bare phrase "attempts per game", which also swallowed
# "three-point attempts per game leaders" - a plain ranking whose metric and
# aggregation the product understands perfectly well. A generic "this phrase is
# unsupported" answer preempted the specific one, so the reader was told the
# question was unrecognizable rather than that only the season total exists.
#
# The player and team shooting-percentage leaderboards execute the qualifier
# (``min_attempts``); every other route still refuses it rather than drop it.
_ATTEMPT_QUALIFIER = re.compile(
    r"\bmin(?:imum)?\s+\d+\s+attempts\b|\b\d+\s+attempts?\s+per\s+game\b"
)


def _unsupported_phrase_boundary_note(q: str) -> str | None:
    if any(phrase in q for phrase in _UNSUPPORTED_BOUNDARY_PHRASES) or _AT_THE_HALF.search(q):
        return (
            "unsupported_boundary: this phrase is outside the shipped support boundary; "
            "no result was executed for the unsupported concept"
        )
    return None


def _unexecuted_attempt_qualifier_note(q: str, route: str, route_kwargs: dict) -> str | None:
    """Refuse a shot-attempt minimum the selected route would drop."""
    if not (extract_min_attempts(q) or _ATTEMPT_QUALIFIER.search(q)):
        return None
    if (
        route in ("season_leaders", "season_team_leaders")
        and route_kwargs.get("min_attempts") is not None
    ):
        return None
    applied = {route_kwargs.get("stat")} | {
        c.get("stat") for c in route_kwargs.get("conditions") or [] if isinstance(c, dict)
    }
    if any(str(stat or "").split("_")[-1] in ("fga", "fta", "fg3a") for stat in applied):
        # "LeBron games with 10 free throw attempts": the attempts are the
        # route's own bound or ranking, not a dropped qualifier.
        return None
    return (
        "unsupported_boundary: a shot-attempt minimum applies only to player and "
        "team shooting-percentage leaderboards; no result was executed without it"
    )


def _min_attempts_kwargs(parsed: dict, stat: str | None, *, team: bool = False) -> dict:
    """The attempt qualifier as leaderboard kwargs, for shooting rates only."""
    if team:
        from nbatools.commands.season_team_leaders import ALLOWED_STATS, PERCENTAGE_STATS
    else:
        from nbatools.commands.season_leaders import ALLOWED_STATS, PERCENTAGE_STATS

    qualifier = parsed.get("min_attempts")
    if not qualifier or ALLOWED_STATS.get(str(stat or "").lower()) not in PERCENTAGE_STATS:
        return {}
    return {
        "min_attempts": qualifier["value"],
        "min_attempts_per_game": qualifier["per_game"],
        "attempt_stat": qualifier["attempt_stat"],
    }


def _unsupported_boundary_note(
    q: str,
    route: str,
    route_kwargs: dict,
    *,
    requested_stat: str | None = None,
) -> str | None:
    if boundary_note := _unsupported_phrase_boundary_note(q):
        return boundary_note
    if attempt_note := _unexecuted_attempt_qualifier_note(q, route, route_kwargs):
        return attempt_note
    if route not in ("season_leaders", "season_team_leaders") and names_unread_team_total(q):
        return (
            "unsupported_boundary: a season points total is not read on this route "
            "yet; ask for points per game, a season leaderboard, or a game's combined "
            'score ("Lakers games with 230 total points")'
        )

    if route == "season_team_leaders":
        stat = requested_stat or route_kwargs.get("stat")
        rolling_window = route_kwargs.get("last_n") is not None or bool(
            route_kwargs.get("start_date") or route_kwargs.get("end_date")
        )
        if rolling_window and stat in {"off_rating", "def_rating", "net_rating", "pace"}:
            return (
                "unsupported_boundary: rolling/date-window team advanced rating leaderboards "
                "are outside the shipped support boundary"
            )

    return None


def _single_team_advanced_stat_summary_boundary(parsed: dict) -> bool:
    """Detect single-team season-advanced stat lookups with no scalar contract."""
    if parsed.get("stat") not in TEAM_SEASON_ADVANCED_STATS:
        return False
    if not parsed.get("team") or parsed.get("team_a") or parsed.get("team_b"):
        return False
    if parsed.get("player") or parsed.get("player_a") or parsed.get("player_b"):
        return False
    if parsed.get("lineup_members") or parsed.get("presence_state") is not None:
        return False
    if parsed.get("record_intent") or parsed.get("finder_intent") or parsed.get("count_intent"):
        return False
    if parsed.get("min_value") is not None or parsed.get("max_value") is not None:
        return False
    if parsed.get("threshold_conditions"):
        return False
    if (
        parsed.get("split_type")
        or parsed.get("streak_request")
        or parsed.get("team_streak_request")
    ):
        return False
    if parsed.get("window_size") is not None:
        return False
    return True


def _multi_player_availability_boundary(q: str) -> bool:
    """Detect unsupported multi-player availability phrasing."""
    with_player, _ = detect_with_player(q)
    without_player, _ = detect_without_player(q)
    if with_player and without_player and with_player != without_player:
        return True

    if re.search(
        r"\b(?:both\s+play(?:ing)?|play(?:ing)?\s+together|"
        r"(?:(?:are|were|is|was)\s+)?both\s+out)\b",
        q,
    ):
        return True

    with_without = re.search(
        r"\b(?:with|without|w/o)\s+(.+?)(?=\s+(?:record|games?|this|that|last|in|for)\b|$)",
        q,
    )
    if not with_without or " and " not in with_without.group(1):
        return False

    left, right = [part.strip(" .") for part in with_without.group(1).split(" and ", 1)]
    # "with LeBron and Davis": a bare surname is a second player too.
    return bool(
        (detect_player(left) or _bare_surname(left))
        and (detect_player(right) or _bare_surname(right))
    )


# Routes whose build_result() actually filters by a whole-game teammate
# presence/absence flag. Every other route only ever receives with_player /
# without_player as display metadata (set unconditionally by the parser) with
# nothing downstream applying it - see _player_availability_unsupported_markers.
_WITH_PLAYER_SUPPORTED_ROUTES = {
    "team_record",
    "player_game_finder",
    "player_game_summary",
    "game_summary",
    "player_split_summary",
    "team_split_summary",
}
_WITHOUT_PLAYER_SUPPORTED_ROUTES = {
    "team_record",
    "player_split_summary",
    "team_split_summary",
    "team_record_leaderboard",
    "game_finder",
    "game_summary",
    "player_stretch_leaderboard",
    "player_game_finder",
    "player_game_summary",
}
# "lineup with X and Y" is a distinct, already-correctly-handled feature
# (lineup composition via lineup_members), not a whole-game availability
# filter. It shares surface phrasing with detect_with_player, so with_player
# ends up set here too, but that's incidental parser noise, not an unapplied
# filter - gating on it would block a working, unrelated feature.
_PLAYER_AVAILABILITY_NOT_APPLICABLE_ROUTES = {"lineup_summary", "lineup_leaderboard"}


def _player_availability_unsupported_markers(parsed: dict, route: str | None) -> list[str]:
    """Return unsupported_filters markers for availability filters this route can't apply.

    detect_with_player/detect_without_player run unconditionally over every
    query regardless of which route it ends up on, so parsed["with_player"] /
    parsed["without_player"] get set even for routes that never learned to
    filter by them. Without this check those routes silently ignore the
    filter while the UI still shows it as applied.

    Deliberately does not gate on unresolved_with_player/unresolved_without_player:
    that fallback fragment detector is too imprecise to use as a blocking signal
    outside its original team-record-only context (e.g. it flags "with at least
    3 threes" as an unresolved availability player, which would incorrectly
    block ordinary stat-threshold queries on every other route).
    """
    if route in _PLAYER_AVAILABILITY_NOT_APPLICABLE_ROUTES:
        return []
    markers = []
    if parsed.get("with_player") and route not in _WITH_PLAYER_SUPPORTED_ROUTES:
        markers.append("with_player")
    if parsed.get("without_player") and route not in _WITHOUT_PLAYER_SUPPORTED_ROUTES:
        markers.append("without_player")
    return markers


# Routes whose build_result() actually applies a position-group filter. The
# parser sets parsed["position_filter"] on every query, but `position` is only
# ever forwarded into route_kwargs on the season_leaders branches, so any other
# route showed a "Position" badge over an unfiltered list.
_POSITION_FILTER_SUPPORTED_ROUTES = {"season_leaders"}

# Routes whose build_result() accepts and applies last_n. Derived from the
# build_result signatures in _natural_query_execution._get_build_result_map;
# routes outside this set (team_record, team_matchup_record, playoff_*,
# record_by_decade*, the occurrence leaders, ...) have no last_n parameter at
# all, so "last 10 games" silently returned the full span behind a
# "Last N games" badge.
_LAST_N_SUPPORTED_ROUTES = {
    "game_finder",
    "game_summary",
    "player_compare",
    "player_game_finder",
    "player_game_summary",
    "player_split_summary",
    "player_streak_finder",
    "player_stretch_leaderboard",
    "season_leaders",
    "season_team_leaders",
    "team_stretch_leaderboard",
    "team_compare",
    "team_record",
    "team_split_summary",
    "team_streak_finder",
    "top_player_games",
    "top_team_games",
}

# Game-log routes that can choose a last-N time window before applying game
# results and stat conditions (see detect_last_n_scope).
_LAST_N_WINDOW_ROUTES = {
    "game_finder",
    "game_summary",
    "player_game_finder",
    "player_game_summary",
    "player_split_summary",
    "team_record",
    "team_split_summary",
}


# Filters the parser attaches to `parsed` (where query_service builds badges
# from) but only forwards into route_kwargs on the routes that execute them.
# For these, presence in route_kwargs is the authoritative signal: a route that
# supports the filter always receives it, and a route that merely detected it
# never does. Checking build_result signatures instead would be wrong, because
# some of these are transformed before execution - opponent_conference and
# opponent_division are resolved into a list of `opponent` teams, so the routes
# that support them do not take a parameter by that name at all.
_ROUTE_KWARG_BACKED_FILTERS = {
    "opponent_conference": "opponent conference",
    "opponent_division": "opponent division",
    "wins_only": "wins-only",
    "losses_only": "losses-only",
    "home_only": "home-only",
    "away_only": "away-only",
    "start_date": "date range",
    "end_date": "date range",
}

# A split query sets the fields naming its own axis - "home vs away" sets
# home_only *and* away_only, "wins vs losses" sets both outcome flags - as the
# thing being split by, not as filters. The split routes handle that through
# `split`, so gating on the axis fields would block a working feature, exactly
# as gating with_player would break lineup composition queries. Only the axis
# of the split actually requested is exempt: "home vs away splits in wins"
# still has a genuine, unapplied wins-only filter on top.
_SPLIT_AXIS_FIELDS = {
    "home_away": ("home_only", "away_only"),
    "wins_losses": ("wins_only", "losses_only"),
    "month": (),
    "opponent": (),
    "season": (),
}
_SPLIT_AXIS_ROUTES = {"player_split_summary", "team_split_summary"}

# Routes that take an opponent conference or division (mirrors
# _natural_query_execution._OPPONENT_GROUP_ROUTES).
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


def _start_reach_back_at_served_data(route_kwargs: dict) -> None:
    """Move a reach-back start up to the first season the filters can read."""
    from nbatools.commands._seasons import int_to_season, season_to_int
    from nbatools.data_source import data_exists

    start, end = route_kwargs.get("start_season"), route_kwargs.get("end_season")
    if not start or not end:
        return
    suffix = "playoffs" if route_kwargs.get("season_type") == "Playoffs" else "regular_season"
    paths = ["data/raw/team_game_stats/{season}_" + suffix + ".csv"]
    if route_kwargs.get("opponent_quality"):
        paths.append("data/raw/standings_snapshots/{season}_regular_season.csv")
    year = season_to_int(start)
    while year < season_to_int(end) and not all(
        data_exists(path.format(season=int_to_season(year))) for path in paths
    ):
        year += 1
    route_kwargs["start_season"] = int_to_season(year)


def _team_compare_reach_back(route_kwargs: dict, parsed: dict) -> int:
    """Seasons a team comparison's last-N window may need to fill itself."""
    if route_kwargs.get("season_type") == "Playoffs":
        return 100
    if route_kwargs.get("head_to_head") or route_kwargs.get("opponent"):
        per_season = 2
    elif parsed.get("opponent_division"):
        per_season = 12
    elif parsed.get("opponent_conference") or route_kwargs.get("opponent_quality"):
        per_season = 24
    else:
        per_season = 60
    if any(
        route_kwargs.get(flag) for flag in ("home_only", "away_only", "wins_only", "losses_only")
    ):
        per_season = max(1, per_season // 2)
    return -(-int(route_kwargs["last_n"]) // per_season) + 1 + (per_season <= 2)


def _joined_team_pair(parsed: dict) -> bool:
    """ "Lakers and Warriors record" asks about each team, not their meetings."""
    from nbatools.commands._matchup_utils import _extract_compare_and_teams, strip_matchup_noise

    text = parsed.get("normalized_query") or ""
    if re.search(
        r"\b(?:each\s+other|one\s+another|head[- ]to[- ]head|h2h|meetings?|"
        r"matchups?|series|between)\b",
        text,
    ):
        return False
    return _extract_compare_and_teams(strip_matchup_noise(text))[0] is not None


def _third_team_opponent(text: str, team_a: str, team_b: str) -> str | None:
    from nbatools.commands._matchup_utils import _non_overlapping_team_mentions

    for start, _end, team in _non_overlapping_team_mentions(text):
        if team in {team_a, team_b}:
            continue
        if re.search(r"\b(?:vs\.?|versus|against)\s+(?:the\s+)?$", text[:start]):
            return team
    return None


def _team_vs_team_meetings(parsed: dict) -> bool:
    """ "Lakers vs Warriors last 10 games" means their last 10 meetings.

    Two teams joined by "vs" with a last-N window and nothing else to measure
    read as the games between them; "compare the Lakers and Warriors last 10
    games" (or a stat threshold) still compares each team's own last 10.
    """
    text = parsed.get("normalized_query") or ""
    return bool(
        parsed.get("last_n")
        and re.search(r"\b(?:vs\.?|versus|against)\b", text)
        and not parsed.get("opponent")
        and not _joined_team_pair(parsed)
        and not re.search(r"\bcompar", text)
        and parsed.get("min_value") is None
        and parsed.get("max_value") is None
        and not parsed.get("opponent_conference")
        and not parsed.get("opponent_division")
        and not parsed.get("opponent_quality")
    )


def _unexecuted_filter_markers(parsed: dict, route: str | None, route_kwargs: dict) -> list[str]:
    """Return unsupported_filters markers for filters this route parses but never applies.

    Same failure mode as _player_availability_unsupported_markers: the parser
    detects these unconditionally and query_service renders them as applied
    filter badges straight off ``parsed``, so a route that never received the
    corresponding kwarg answered a different question than the badge claimed.

    special_event is keyed off route_kwargs rather than a route allowlist
    because the routes that consume it do so through three different paths:
    an explicit ``special_event`` kwarg (finder/summary routes and occurrence
    counting), and ``special_condition`` on the streak finders, which encode
    "longest triple-double streak" as the streak's condition. Routes that
    merely detected it set neither - e.g. "team triple double leaders" reached
    team_occurrence_leaders, which silently counted 100-point games instead.
    """
    markers = []
    if parsed.get("position_filter") and route not in _POSITION_FILTER_SUPPORTED_ROUTES:
        markers.append("position_filter")
    if parsed.get("last_n") is not None and route not in _LAST_N_SUPPORTED_ROUTES:
        markers.append("last_n")
    occurrence_event = parsed.get("occurrence_event")
    detected_special_event = (
        occurrence_event.get("special_event") if isinstance(occurrence_event, dict) else None
    )
    executed_special_event = route_kwargs.get("special_event") or route_kwargs.get(
        "special_condition"
    )
    if detected_special_event and executed_special_event != detected_special_event:
        markers.append("special_event")

    if parsed.get("split_type") == "month" and route not in _SPLIT_AXIS_ROUTES:
        # "LeBron vs Curry by month", "Lakers leading scorer by month".
        markers.append("month_split")
    if parsed.get("split_type") == "season" and route not in _SPLIT_AXIS_ROUTES:
        # "LeBron vs Curry this season vs last season", "top scorers 2016 vs
        # 2017": one answer would cover every named season together.
        markers.append("season_split")

    axis_fields: tuple[str, ...] = ()
    if route in _SPLIT_AXIS_ROUTES:
        split_type = route_kwargs.get("split") or parsed.get("split_type")
        axis_fields = _SPLIT_AXIS_FIELDS.get(split_type, ())

    for field in _ROUTE_KWARG_BACKED_FILTERS:
        if not parsed.get(field) or field in axis_fields:
            continue
        if not route_kwargs.get(field):
            markers.append(field)

    return markers


# Months named for two seasons ("January to March this season and last
# season") and playoff rounds ("the 2016 and 2018 finals") keep their own
# readings (refusals) rather than a season split.
_SEASON_LIST_OTHER_READING = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
    r"|\bmay\s+(?:\d|to\b|through\b|and\b)|\b(?:to|through|and|from|in)\s+may\b"
    r"|\b(?:finals?|rounds?|conference|semis|semifinals?|quarterfinals?)\b"
)


def _season_split_kwargs(parsed: dict, split_type: str | None) -> dict:
    """ "this season vs last season": the seasons the split keeps."""
    if split_type != "season" or not parsed.get("season_list"):
        return {}
    return {"split_seasons": list(parsed["season_list"])}


def _month_rank_kwargs(parsed: dict, split_type: str | None) -> dict:
    """ "best month": rank the month split by the question's stat; "free throw
    shooting by month in 30 point games" shows the rate beside the bound."""
    if split_type != "month":
        return {}
    month_rank = parsed.get("month_rank")
    if month_rank:
        return {"rank_stat": month_rank["stat"], "rank_order": month_rank["order"]}
    if parsed.get("month_stat"):
        return {"rank_stat": parsed["month_stat"]}
    return {}


# Counting stats "which month did he score the most points" ranks by total.
_MONTH_TOTAL_STATS = {
    "pts", "reb", "ast", "stl", "blk", "tov", "fgm", "fga", "fg3m", "fg3a", "ftm", "fta",
    "oreb", "dreb", "pf", "minutes",
}  # fmt: skip
_MONTH_LEADER_WORDS = re.compile(
    r"\b(?:leading|leaders?|leads?|led)\b|^\s*(?:who|whom)\b"
    r"|\bwho\s+(?:led|leads?|scored|had|has|was|is|got|averaged|averages)\b"
    r"|\bwhich\s+(?:\w+\s+)?players?\b"
)
# "Lakers best month in games LeBron scored 30": the player only names the
# games; the team is the subject.
_MONTH_CONDITION_LEAD = re.compile(
    r"\b(?:in\s+games?(?:\s+(?:where|when|that|in\s+which))?|when|while|where|if|after|once)\s+"
    # "in LeBron's 30 point games".
    r"|\bin\s+(?=[a-z.\-]+(?:'s|s')\s)"
)


def _month_split_blocked(q: str, *, player: str | None, team: str | None, comparison: bool) -> bool:
    """A month split only divides one player's or one team's games.

    Comparisons ("LeBron vs Curry by month"), leaders ("Lakers leading scorer
    by month") and a team asked about in a player's games ("Lakers best month
    in games LeBron scored 30") have no month split; they refuse rather than
    drop the month or answer for the wrong subject.
    """
    from nbatools.commands._matchup_utils import detect_player

    if comparison or _MONTH_LEADER_WORDS.search(q):
        return True
    if player and team:
        lead = _MONTH_CONDITION_LEAD.search(q)
        if lead and not detect_player(q[: lead.start()]) and detect_player(q[lead.end() :]):
            return True
    return False


def _bare_team_with_player(
    q: str,
    stat: str | None,
    min_value: int | float | None,
    max_value: int | float | None,
    occurrence_event: dict | None,
) -> bool:
    """ "Bucks with Giannis this season": the team's record with him playing.

    Stat, bar, game-list or average wording ("Bucks with Giannis stats",
    "Lakers games with LeBron") keeps the player's own answer.
    """
    if stat is not None or min_value is not None or max_value is not None:
        return False
    if occurrence_event is not None:
        return False
    return not re.search(
        r"\b(?:stats?|statistics|averages?|averaging|averaged|numbers|games?|logs?|"
        r"per\s+game|ppg|rpg|apg|efficiency|summary|ranked|rank|best|worst|"
        r"scor(?:e|es|ed|ing)|shooting|played?|start(?:ing|s|ed)?)\b",
        q,
    )


def _team_record_availability_intent(
    *,
    record_intent: bool,
    wins_only: bool,
    stat: str | None,
    min_value: int | float | None,
    max_value: int | float | None,
    occurrence_event: dict | None,
) -> bool:
    """Return whether a team availability phrase is asking for a W/L record."""
    if record_intent:
        return True
    return (
        wins_only
        and stat is None
        and min_value is None
        and max_value is None
        and occurrence_event is None
    )


_RECORD_LEADERBOARD_PREFIXES = (
    "best",
    "worst",
    "top",
    "highest",
    "lowest",
    "most",
    "fewest",
    "team",
    "teams",
    "nba",
    "league",
    "home",
    "away",
    "road",
    "playoff",
    "postseason",
)


def _levenshtein_distance_at_most(value: str, target: str, max_distance: int) -> bool:
    if abs(len(value) - len(target)) > max_distance:
        return False

    previous = list(range(len(target) + 1))
    for i, value_char in enumerate(value, start=1):
        current = [i]
        row_min = i
        for j, target_char in enumerate(target, start=1):
            insert_cost = current[j - 1] + 1
            delete_cost = previous[j] + 1
            replace_cost = previous[j - 1] + (value_char != target_char)
            cost = min(insert_cost, delete_cost, replace_cost)
            current.append(cost)
            row_min = min(row_min, cost)
        if row_min > max_distance:
            return False
        previous = current

    return previous[-1] <= max_distance


def _looks_like_known_stat_typo(token: str) -> bool:
    if len(token) < 4 or token in STAT_ALIASES:
        return False

    stat_words = {
        alias for alias in STAT_ALIASES if alias.isalpha() and len(alias) >= 4 and " " not in alias
    }
    return any(
        sorted(token) == sorted(alias) or _levenshtein_distance_at_most(token, alias, 1)
        for alias in stat_words
    )


def _looks_like_month_typo(token: str) -> bool:
    if len(token) < 3 or token in MONTH_NAME_TO_NUM:
        return False

    month_words = {
        month
        for month in MONTH_NAME_TO_NUM
        if len(month) >= 3 and abs(len(month) - len(token)) <= 1
    }
    return any(
        sorted(token) == sorted(month) or _levenshtein_distance_at_most(token, month, 1)
        for month in month_words
    )


def _unresolved_team_record_boundary(parsed: dict) -> str | None:
    q = parsed["normalized_query"]
    if not parsed.get("record_intent"):
        return None
    if any(
        parsed.get(key) for key in ("team", "team_a", "team_b", "player", "player_a", "player_b")
    ):
        return None
    if parsed.get("occurrence_event"):
        return None

    match = re.match(
        r"^(?:the\s+)?(?P<fragment>[a-z][a-z'.-]*(?:\s+[a-z][a-z'.-]*){0,2})"
        r"\s+(?:home\s+|road\s+|away\s+)?record\b",
        q,
    )
    if not match:
        return None

    fragment = match.group("fragment")
    if fragment.split()[0] in _RECORD_LEADERBOARD_PREFIXES:
        return None
    return fragment


def _unresolved_leaderboard_stat_boundary(parsed: dict) -> str | None:
    q = parsed["normalized_query"]
    if parsed.get("stat") is not None:
        return None
    if not (parsed.get("leaderboard_intent") or parsed.get("team_leaderboard_intent")):
        return None

    for match in re.finditer(r"\b(?:in|for|by)?\s*([a-z][a-z-]{3,})\s+per\s+game\b", q):
        token = match.group(1).replace("-", "")
        if _looks_like_known_stat_typo(token):
            return token
    return None


def _unsupported_date_anchor_boundary(parsed: dict) -> str | None:
    if not (parsed.get("leaderboard_intent") or parsed.get("team_leaderboard_intent")):
        return None

    q = parsed["normalized_query"]
    if re.search(r"\b(?:since|after|post)\s+(?:the\s+)?trade\s+deadline\b", q):
        return "trade_deadline"
    return None


def _unresolved_date_boundary(parsed: dict) -> str | None:
    if parsed.get("start_date") or parsed.get("end_date"):
        return None
    if not (parsed.get("leaderboard_intent") or parsed.get("team_leaderboard_intent")):
        return None

    q = parsed["normalized_query"]
    for match in re.finditer(
        r"\b(?:in|during|since|after|post)\s+(?:the\s+)?([a-z]{3,9})\b",
        q,
    ):
        token = match.group(1)
        if _looks_like_month_typo(token):
            return token
    return None


def _unresolved_player_typo_boundary(parsed: dict) -> str | None:
    if parsed.get("split_type"):
        return None

    q = parsed["normalized_query"]
    if parsed.get("player_a") and parsed.get("player_b"):
        return detect_unresolved_player_typo(q, comparison=True)
    if parsed.get("player") and not parsed.get("player_a") and not parsed.get("player_b"):
        # "lebron vs cury against winning teams": the typoed second player
        # must not silently fall away behind the opponent filter.
        typo = detect_unresolved_player_typo(q, summary=True)
        if typo:
            return typo
        # "lebron vs curry's warriors" names a team after "vs", not a typo.
        match = _VS_SECOND_OPERAND_RE.search(q)
        if match and _vs_clause_is_opponent_group(q, match):
            return None
        return detect_unresolved_player_typo(q, comparison=True)
    return None


_VS_SECOND_OPERAND_RE = re.compile(r"\b(?:vs\.?|versus)\s+(?:the\s+)?([a-z][a-z'.\-]+)")
# Words after "vs" that mark a split or scope, not a second player name.
_VS_NON_PLAYER_OPERANDS = frozenset(
    {"home", "away", "road", "wins", "win", "losses", "loss", "last", "past", "recent"}
)


# Words that open an opponent group after "vs" ("vs the West", "vs Pacific").
_VS_GROUP_OPERANDS = frozenset(
    {
        "east",
        "eastern",
        "west",
        "western",
        "atlantic",
        "central",
        "southeast",
        "northwest",
        "pacific",
        "southwest",
        "midwest",
        "winning",
        "losing",
        "top",
        "best",
        "good",
        "bad",
        "playoff",
        "non",
        "contenders",
        "teams",
    }
)


def _detect_team_in_text(text: str):
    from nbatools.commands._matchup_utils import detect_team_in_text

    return detect_team_in_text(text)


def _league_occurrence_role(q: str) -> str | None:
    """Bench/starter wording on a league-wide occurrence leaderboard.

    Stricter than ``detect_role``: a bare "starting" is usually time ("starting
    in 2023-24"), so only lineup wording counts.
    """
    if re.search(r"\boff\s+the\s+bench\b|\bbench\b|\breserves?\b", q):
        return "bench"
    if re.search(
        r"\bas\s+(?:a\s+)?starters?\b|\bstarters\b|\bstarting\s+(?:five|lineup|unit|role)\b",
        q,
    ):
        return "starter"
    return None


def _mask_opponent_group_phrase(q: str, conference: str | None, division: str | None) -> str:
    """Hide "vs the West" from the player scan: West is a surname, not a player."""
    if conference:
        word = str(conference).lower() + r"(?:ern)?(?:\s+conference)?"
    elif division:
        word = re.escape(str(division).lower()) + r"(?:\s+division)?"
    else:
        return q
    return re.sub(rf"\b(?:against|vs\.?|versus)\s+(?:the\s+)?{word}\b", " ", q)


def _vs_clause_is_opponent_group(q: str, match: re.Match) -> bool:
    """The clause after "vs" names a team, quality bar or conference/division."""
    clause = re.split(r"\s+(?:against|vs\.?|versus)\s+", q[match.start(1) :])[0]
    return bool(
        _detect_team_in_text(clause)
        or detect_opponent_quality("vs " + clause)
        or clause.split()[0] in _VS_GROUP_OPERANDS
    )


def _unresolved_player_comparison_boundary(parsed: dict) -> str | None:
    """Detect a "<player> vs <name>" comparison whose second name did not resolve.

    "lebron vs jordan career" must not silently collapse into a one-player
    summary; when the second operand is an unidentified player name (not a
    team, opponent player, or split), refuse and ask the user to clarify.
    """
    if parsed.get("player_a") and parsed.get("player_b"):
        return None
    if not parsed.get("player"):
        return None
    # Any resolved opponent / split / situational interpretation means the
    # "vs" is already understood and must not be second-guessed.
    if any(
        parsed.get(key)
        for key in (
            "opponent_player",
            "split_type",
            "head_to_head",
            "presence_state",
            "lineup_members",
        )
    ):
        return None
    q = parsed["normalized_query"]
    match = _VS_SECOND_OPERAND_RE.search(q)
    if not match:
        return _unresolved_compare_and_operand(parsed)
    operand = match.group(1)
    if operand in _VS_NON_PLAYER_OPERANDS:
        return None
    if any(
        parsed.get(key)
        for key in ("opponent", "opponent_quality", "opponent_conference", "opponent_division")
    ):
        # The opponent filter explains this "vs" unless another clause
        # ("... against winning teams") carries it: "lebron vs cury against
        # winning teams" still has an unidentified second player.
        if _vs_clause_is_opponent_group(q, match):
            return None
        if not re.search(r"\s+(?:against|vs\.?|versus)\s+", q[match.end(1) :]):
            return None
    return operand


def _unresolved_compare_and_operand(parsed: dict) -> str | None:
    """ "compare LeBron and Jordan", "who's better, Tatum or Brown": a side
    that reads as a name but names no single player must not leave a
    one-player answer. Stat, scope and split sides ("points and assists",
    "this season and last season") are not names and keep their route."""
    if parsed.get("team") or parsed.get("opponent") or parsed.get("opponent_player"):
        return None
    operands = comparison_operand_phrases(parsed["normalized_query"])
    if not operands:
        return None
    readings = [comparison_side_reading(side) for side in operands]
    players = [player for player, _ in readings]
    names = [name for _, name in readings]
    if players.count(parsed["player"]) != 1:
        return None
    other = 1 if players[0] == parsed["player"] else 0
    return names[other]


# What a plain two-player comparison carries: no filter that could leave a
# side without games ("compare lebron and jordan", "... scoring").
_PLAIN_COMPARE_KEYS = frozenset({"player_a", "player_b", "season", "season_type", "stat"})
_ALL_TIME_WORDS = re.compile(r"\ball[- ]?time\b")
# "<player> stats vs/against <team>" (the opponent is checked separately).
_STATS_AGAINST_TEAM = re.compile(r"\bstats\s+(?:vs\.?|versus|against)\s")
_ONE_MEETING_WORDS = re.compile(r"\b(?:meetings?|matchups?|recent|latest|game)\b")
_TEAM_VS_WORDS = re.compile(r"\b(?:vs\.?|versus|against)\b")


def _all_time_team_matchup(parsed: dict) -> bool:
    """ "Lakers vs Clippers all time": the games between them, not each team's totals."""
    q = parsed["normalized_query"]
    if parsed.get("stat") is not None:
        return False
    if parsed.get("min_value") is not None or parsed.get("max_value") is not None:
        return False
    if re.search(r"\bcompare|\bcomparison\b", q):
        return False
    # A playoff round, series situation or last N belongs to other routes.
    if parsed.get("playoff_round_filter") or parsed.get("series_situation"):
        return False
    if parsed.get("last_n") or re.search(r"\b(?:finals|round|semis|semifinals)\b", q):
        return False
    # "best game", "biggest win", "top 5 games": a game list, not a record.
    if _RANKING_WORDS.search(q) or re.search(r"\bgames?\b", q):
        return False
    return bool(_TEAM_VS_WORDS.search(q) and _ALL_TIME_WORDS.search(q))


def _player_team_comparison(parsed: dict) -> bool:
    """ "compare LeBron and the Lakers": one player and one team.

    Read as LeBron's games for the Lakers it silently drops the comparison;
    read as games against them it guesses. Either way the answer would not
    be the comparison asked for, so it refuses with both readings to pick.
    """
    from nbatools.commands._player_comparison_scope import has_mixed_comparison_operands

    if has_mixed_comparison_operands(parsed.get("normalized_query") or ""):
        return True
    if parsed.get("player_a") or parsed.get("team_a") or parsed.get("opponent"):
        return False
    if not (parsed.get("player") and parsed.get("team")):
        return False
    return bool(
        re.search(
            r"^\s*compar(?:e|ing)\s+.+?\s+(?:and|with|to)\s+",
            parsed.get("normalized_query") or "",
        )
    )


def _unresolved_player_stretch_boundary(parsed: dict) -> str | None:
    q = parsed["normalized_query"]
    if parsed.get("window_size") is None or parsed.get("stretch_metric") is None:
        return None
    if any(
        parsed.get(key) for key in ("player", "player_a", "player_b", "team", "team_a", "team_b")
    ):
        return None

    if re.match(
        r"^(?:who|which|what|best|top|hottest|most|longest|worst|coldest|poorest|ugliest)\b", q
    ):
        return None

    match = re.match(
        r"^(?P<fragment>[a-z][a-z'.-]{2,})"
        r"\s+(?:hottest|best|top|longest|most\s+efficient|\d+\s*(?:-\s*|\s+)games?)\b",
        q,
    )
    if match:
        return match.group("fragment")
    return None


# Why a league-wide ranking was refused, in the parse notes. Each reason needs
# different guidance, so they do not share copy.
#: "season high" and "top scoring games" have meant points here since before
#: this boundary existed, and both are documented in the query catalog and
#: guide. Points is written out only where the query wording carries one of
#: those approved shorthands - never as a stand-in for a metric nobody named.
SCORING_SHORTHAND = "pts"

_LEADERBOARD_REFUSAL_NOTES = {
    LEADERBOARD_METRIC_REQUIRED: (
        "this asks for a ranking without naming a stat to rank by, and there is no default metric"
    ),
    LEADERBOARD_AGGREGATION_UNSUPPORTED: (
        "the aggregation this asks for is not the one this stat's leaderboard ranks"
    ),
    LEADERBOARD_REQUEST_UNCLEAR: (
        "part of this question is outside what a league-wide leaderboard can express"
    ),
    LEADERBOARD_MULTIPLE_METRICS: (
        "this asks for more than one stat, and a ranking orders by exactly one"
    ),
    LEADERBOARD_METRIC_SCOPE_UNSUPPORTED: (
        "the requested stat cannot be computed for the requested window, and no other "
        "stat was substituted for it"
    ),
}


def _ranking_refusal_kwargs(
    eligibility,
    *,
    season: str | None,
    start_season: str | None,
    end_season: str | None,
    start_date: str | None,
    end_date: str | None,
    season_type: str,
    team: str | None = None,
) -> tuple[dict, str]:
    """Typed refusal kwargs and note for any ranking branch, from one decision.

    Every variable-metric ranking branch refuses the same shape, so a
    specialized population cannot invent its own softer boundary, and every
    refusal publishes the same truthful metadata.

    Carries no ``stat``. Nothing ran, so there is no executed metric to report;
    publishing the detector's pick would present a partial interpretation of a
    refused question as its answer. What the user actually asked for travels in
    ``requested_stat`` and ``requested_metrics`` instead.
    """
    route_kwargs = _unsupported_route_kwargs(
        eligibility.reason,
        season=season,
        start_season=start_season,
        end_season=end_season,
        start_date=start_date,
        end_date=end_date,
        season_type=season_type,
    )
    if team is not None:
        route_kwargs["team"] = team
    route_kwargs["leaderboard_eligibility"] = eligibility.to_dict()
    if eligibility.published_requested_stat:
        route_kwargs["requested_stat"] = eligibility.published_requested_stat
    if eligibility.published_requested_metrics:
        route_kwargs["requested_metrics"] = list(eligibility.published_requested_metrics)
    # Both sides of an aggregation mismatch, so the copy can name the direction
    # instead of assuming one.
    if eligibility.requested_aggregation:
        route_kwargs["requested_aggregation"] = eligibility.requested_aggregation
    if eligibility.available_aggregation:
        route_kwargs["available_aggregation"] = eligibility.available_aggregation
    note = (
        "unsupported_boundary: "
        + _aggregation_refusal_note(eligibility)
        + "; no substituted leaderboard was returned"
    )
    return route_kwargs, note


_AGGREGATION_WORDS = {
    "total": "a season total",
    "per_game": "a per-game figure",
    "rate": "a rate or percentage",
    "count": "a season count",
}


def _aggregation_refusal_note(eligibility) -> str:
    """The reason text, naming the direction of an aggregation mismatch.

    A single fixed sentence used to say "asks for a season total of a stat the
    leaderboard ranks per game" for every aggregation refusal, which is exactly
    backwards for `minutes per game leaders`.
    """
    base = _LEADERBOARD_REFUSAL_NOTES[eligibility.reason]
    requested = _AGGREGATION_WORDS.get(eligibility.requested_aggregation or "")
    available = _AGGREGATION_WORDS.get(eligibility.available_aggregation or "")
    if requested and available:
        return f"this asks for {requested} of a stat the leaderboard ranks as {available}"
    return base


def _apply_compound_refusal_kwargs(
    route_kwargs: dict,
    authorization: CompoundEventAuthorization,
) -> None:
    """Attach what a compound refusal asked for, and no executed stat.

    ``stat`` is cleared for the same reason the metric boundary clears it:
    nothing ran, so there is no metric to report as the one that did - and on
    this boundary the stat sitting there is usually a *condition* metric, which
    published as the ranking key is exactly the confusion being removed.
    """
    route_kwargs.pop("stat", None)
    route_kwargs["compound_event_authorization"] = authorization.to_dict()
    if authorization.requested_event_conditions:
        route_kwargs["requested_event_conditions"] = [
            dict(condition) for condition in authorization.requested_event_conditions
        ]
    if authorization.requested_stat:
        route_kwargs["requested_stat"] = authorization.requested_stat
    if authorization.unsupported_scope:
        route_kwargs["unsupported_scope"] = authorization.unsupported_scope
    if authorization.unsupported_availability:
        existing = route_kwargs.get("unsupported_availability") or {}
        route_kwargs["unsupported_availability"] = {
            **existing,
            **authorization.unsupported_availability,
        }


def _compound_refusal_note(authorization: CompoundEventAuthorization) -> str:
    """Why the compound request was refused, naming the part that could not run."""
    if authorization.unsupported_availability:
        detail = "the availability condition this asks for is not execution-backed"
    elif authorization.requested_stat:
        detail = (
            f"this asks to rank by {authorization.requested_stat}, which "
            f"{authorization.unsupported_scope or 'this ranking'} cannot order by"
        )
    elif authorization.requested_event_conditions:
        detail = (
            "this states event conditions no available route can execute together "
            "with the rest of the request"
        )
    else:
        detail = "part of this request could not be executed as asked"
    return f"unsupported_boundary: {detail}; no reduced version of the question was answered"


def _unsupported_route_kwargs(
    filter_id: str,
    *,
    season: str | None,
    start_season: str | None,
    end_season: str | None,
    start_date: str | None,
    end_date: str | None,
    season_type: str,
    stat: str | None = None,
    limit: int | None = None,
    window_size: int | None = None,
    stretch_metric: str | None = None,
) -> dict:
    route_kwargs = {
        "season": season,
        "start_season": start_season,
        "end_season": end_season,
        "start_date": start_date,
        "end_date": end_date,
        "season_type": season_type,
        "unsupported_filters": [filter_id],
    }
    if stat is not None:
        route_kwargs["stat"] = stat
    if limit is not None:
        route_kwargs["limit"] = limit
    if window_size is not None:
        route_kwargs["window_size"] = window_size
    if stretch_metric is not None:
        route_kwargs["stretch_metric"] = stretch_metric
    return route_kwargs


_AMBIGUOUS_FRAGMENT_PATTERNS = (
    (r"^celtics recently$", "team + recent fragment needs summary, finder, or record intent"),
    (r"^tatum vs knicks$", "player/team matchup fragment needs summary or game-list intent"),
    (r"^best games booker$", "best-games fragment needs a stat or clearer player-game intent"),
    (r"^thunder clutch$", "team + clutch fragment needs record, summary, or game-list intent"),
)


_TEAM_PAIR_ALIASES = "|".join(
    re.escape(name)
    for name in sorted(TEAM_ALIASES, key=len, reverse=True)
    # "cs" doubles as a word; "was"/"min" only count inside a list of teams.
    if name not in {"cs", "c's"}
)
_TEAM_ONE = rf"(?:the\s+)?(?:{_TEAM_PAIR_ALIASES})(?![\w'])"
_TEAM_LIST_SEP = r"(?:\s*,\s*(?:(?:and|&)\s+)?|\s+(?:and|&)\s+)"
_TEAM_LIST_PATTERN = re.compile(rf"(?<![\w']){_TEAM_ONE}(?:{_TEAM_LIST_SEP}{_TEAM_ONE})+")
_TEAM_ONE_PATTERN = re.compile(rf"(?<![\w'])(?:the\s+)?({_TEAM_PAIR_ALIASES})(?![\w'])")
_OPPONENT_LEAD = re.compile(r"\b(?:vs\.?|versus|against|over|facing|beat|beating)\s*$")
_TEAM_VERSUS_CHAIN = re.compile(
    rf"(?<![\w']){_TEAM_ONE}(?:\s+(?:vs\.?|versus|v\.?)\s+{_TEAM_ONE})+"
)
# Aliases that are also everyday words count as teams only inside a list.
_WORD_TEAM_ALIASES = frozenset({"was", "min"})


# Title questions that ask more than a count: never answer them with one.
_TITLE_EXTRA_CONDITION = re.compile(
    r"back[- ]to[- ]back|repeat|three[- ]?peat|clinch|\bstats?\b|\bgames?\b|\broster\b"
    r"|\bwithout\b|\bwith\s+(?!(?:the\s+)?most\b)[a-z]"
)
_LEAGUE_TITLE_WORDING = re.compile(
    r"\b(?:which|what)\s+(?:nba\s+)?(?:teams?|franchises?)\b|\bteams?\b|\bfranchises?\b"
    r"|\bchampions?\b|\bwinners?\b|\bwho\s+won\s+the\b(?!.*\bmost\b)"
    r"|^(?!.*\b(?:who|players?)\b).*\bmost\b"
)
_BARE_YEAR = re.compile(r"(?<![\d-])(?:19|20)\d{2}(?!-\d{2}\b)(?!\d)")


def _title_year_left_unused(q: str) -> bool:
    """A year the title route would not apply ("titles from 1990 to 2010",
    "titles 2014"): refuse rather than count every season."""
    years = _BARE_YEAR.findall(q)
    if not years:
        return False
    if all(extract_season_range(q)):
        # "titles from 2000 to 2010": both years bound the span.
        return False
    if len(years) > 1:
        # "since 2010 until 2020": only one year is ever applied.
        return True
    return not (extract_season(q) or extract_since_season(q) or re.search(r"\b(?:19|20)\d0s\b", q))


_TEAM_TITLE_COUNT = re.compile(r"\b(?:championships?|champions?|titles?)\b")
# Rings belong to players; division and conference titles are not Finals wins.
_NON_LEAGUE_TITLE = re.compile(
    r"\brings?\b|\b(?:division|divisional|conference|east(?:ern)?|west(?:ern)?)\s+"
    r"(?:titles?|championships?|champions?)\b|\bscoring\s+(?:titles?|champions?)\b"
)

# A player's rings: "how many rings does LeBron have", "LeBron championships".
_PLAYER_RING_WORDS = re.compile(r"\brings?\b|\bchampionships?\b|\btitles?\b")
_NOT_A_RING = re.compile(
    r"\b(?:division|divisional|conference|east(?:ern)?|west(?:ern)?)\s+"
    r"(?:titles?|championships?|champions?)\b|\bscoring\s+(?:titles?|champions?)\b"
    r"|\b(?:mvp|dpoy|roy|awards?)\b"
)
# "players with the most rings", "who has the most rings": the players board.
# Every word a plain ring question can use once the spans the parser resolves are
# removed. Anything else (a second player, an opponent, "in a row", "at age 27",
# "by a center", "in the East", a bare number, "last year") is a qualifier the
# ring count cannot honour, so the question refuses instead of answering the
# whole total.
_RING_QUESTION_WORDS = frozenset(
    """
    how many much rings ring championships championship titles title does did do has
    have had got gotten won win wins winning the a an most who which what whats player
    players leaders leader is are of in by nba all time ever total overall with
    playoffs postseason career times count number so far currently now for owns own
    any single
    """.split()
)
_RING_SPAN_PHRASES = (
    # "over the last 5 seasons", "in the past 20 years"
    r"\b(?:(?:over|in|during|for)\s+)?(?:the\s+)?(?:last|past)\s+\d{1,2}\s+"
    r"(?:seasons?|years?|playoffs|postseasons?)\b",
    # "this season", "last season"
    r"\b(?:in\s+|during\s+)?(?:this|last|previous|current)\s+season\b",
    # "over his career", "in his whole career"
    r"\b(?:over|in|during|for|throughout)\s+(?:his|her|their)\s+(?:whole\s+|entire\s+)?career\b",
    # "in the 2010s"
    r"\b(?:in|during)\s+the\s+(?:19|20)\d0s\b",
    # "from 2012 to 2016", "between 2012 and 2016". Only these pairs: the parser
    # leaves a lone "through 2016" / "until 2016" unresolved, so it must stay.
    r"\b(?:from|between)\s+(?:the\s+)?(?:19|20)\d{2}(?:\s(?:19|20)?\d{2})?\s+"
    r"(?:to|and|through|thru|until)\s+(?:the\s+)?(?:19|20)\d{2}(?:\s(?:19|20)?\d{2})?"
    r"(?:\s+(?:playoffs|postseason|season))?\b",
    # "since 2015", "in 2012-13", "in the 2020 playoffs" (a lone "from 2015"
    # is not resolved either)
    r"\b(?:since|in|during)\s+(?:the\s+)?"
    r"(?:19|20)\d{2}(?:\s(?:19|20)?\d{2})?(?:\s+(?:playoffs|postseason|season))?\b",
    # "top 5"
    r"\btop\s+\d{1,2}\b",
)


def _ring_question_has_qualifier(q: str, player: str | None) -> bool:
    """True when ``q`` says more than "how many rings [player] [span]"."""
    from nbatools.commands.entity_resolution import (
        _normalize_for_matching,
        allowed_player_reference_tokens,
    )

    text = _normalize_for_matching(re.sub(r"'s\b", "", q)).replace("'", "")
    for phrase in _RING_SPAN_PHRASES:
        text = re.sub(phrase, " ", text)
    allowed = allowed_player_reference_tokens(player) if player else set()
    return any(
        token not in _RING_QUESTION_WORDS and token not in allowed
        for token in re.findall(r"[\w.]+", text)
    )


_PLAYER_RING_BOARD = re.compile(
    r"\brings?\b.*\b(?:most|leaders?)\b|\b(?:most|leaders?)\b.*\brings?\b"
    r"|\bplayers?\b.*\b(?:most|leaders?)\b|\b(?:most|leaders?)\b.*\bplayers?\b"
)

# Title words that qualify another question rather than ask for a title count:
# "record vs the defending champions", "best record by a title winner".
_TITLE_NOT_A_COUNT = re.compile(
    r"\b(?:defending|reigning)\s+champ|\b(?:vs\.?|versus|against|as)\s+(?:the\s+)?champions?\b"
    r"|\brecords?\b|\bbest\b|\bworst\b|\bsince\s+winning\b|\bhow\s+(?:did|do|does)\b"
    r"|\bstats?\b|\bpoints?\b|\baverag\w*"
    r"|(?<!title\s)(?<!championship\s)\bwins\b|\bbeat(?:en|ing|s)?\b|\bplay(?:ing|ed|s)?\b"
    r"|\bodds\b|\bchances?\b"
)


# "games between them", "each other", "in Lakers vs Celtics games": the
# games the two teams played against each other.
_TEAM_MEETING_WORDS = re.compile(
    r"\b(?:between\s+them|each\s+other|one\s+another|meetings?|matchups?|h2h"
    r"|head[\s-]+to[\s-]+head)\b"
    rf"|\b(?:vs\.?|versus|v\.?)\s+{_TEAM_ONE}\s+games\b"
)


def _named_team_pairs(q: str) -> dict:
    """Teams listed with "and"/commas: subjects ("lakers, celtics and knicks
    best stretch") or, after "vs"/"against", opponents ("vs lakers and knicks").
    """
    found: dict[str, list[str]] = {"subjects": [], "opponents": [], "lead": []}
    for match in _TEAM_LIST_PATTERN.finditer(q):
        teams: list[str] = []
        list_end = match.start()
        closed = False
        for one in _TEAM_ONE_PATTERN.finditer(q, match.start(), match.end()):
            if closed:
                break
            # "and" joins the last item: "vs celtics and knicks, lakers best..."
            # ends the list at the knicks.
            # An "and" chain ("vs celtics and knicks and heat") stays open.
            closed = bool(
                re.search(r"(?:\band|&)\s+(?:the\s+)?$", q[list_end : one.start()])
            ) and not re.match(r"\s+and\s", q[one.end() :])
            abbr = TEAM_ALIASES[one.group(1)]
            if abbr not in teams:
                teams.append(abbr)
            list_end = one.end()
        if len(teams) < 2:
            continue
        role = "opponents" if _OPPONENT_LEAD.search(q[: match.start()]) else "subjects"
        if not found[role]:
            found[role] = teams
            if role == "opponents":
                # The subject is a team named outside the opponent list.
                outside = q[: match.start()] + " " + q[list_end:]
                found["lead"] = [
                    TEAM_ALIASES[one.group(1)] for one in _TEAM_ONE_PATTERN.finditer(outside)
                ]
    # "Lakers vs Celtics best stretch": the teams joined by vs, and any other
    # team named, which counts only as an opponent ("... vs the Knicks").
    chain = _TEAM_VERSUS_CHAIN.search(q)
    found["versus"] = []
    found["versus_others"] = []
    found["versus_opponents"] = []
    if chain:
        found["versus"] = list(
            dict.fromkeys(
                TEAM_ALIASES[one.group(1)] for one in _TEAM_ONE_PATTERN.finditer(chain.group(0))
            )
        )
        rest = q[: chain.start()] + " " * len(chain.group(0)) + q[chain.end() :]
        for one in _TEAM_ONE_PATTERN.finditer(rest):
            if one.group(1) in _WORD_TEAM_ALIASES:
                continue
            abbr = TEAM_ALIASES[one.group(1)]
            found["versus_others"].append(abbr)
            if _OPPONENT_LEAD.search(rest[: one.start()]) or abbr in found["opponents"]:
                found["versus_opponents"].append(abbr)
    found["meeting"] = bool(_TEAM_MEETING_WORDS.search(q))
    return found


def _stretch_display_mode(q: str, player: str | None) -> str | None:
    """Classify rolling-stretch display intent when the query says so plainly."""
    if not re.search(r"\b(?:stretch(?:es)?|windows?|rolling)\b", q):
        return None
    if player:
        return "named_player"
    if re.search(r"\bwhich\s+players?\b", q):
        return "players"
    if re.search(r"\b(?:best|top|hottest)\b.*\b(?:stretch(?:es)?|windows?)\b", q):
        return "windows"
    return "windows"


def _specific_date_top_scorer_intent(q: str, start_date: str | None, end_date: str | None) -> bool:
    """Detect explicit-date top-scorer phrasing that needs game-level rows."""
    if not start_date or not end_date or start_date != end_date:
        return False
    if not (has_explicit_calendar_date(q) or literal_query_day(q)):
        return False
    return bool(
        re.search(
            r"\bwho\s+(?:scored|had)\s+(?:the\s+)?most\s+points\b"
            r"|\bmost\s+points\s+(?:on|in)\b",
            q,
        )
    )


def _wants_top_team_games(q: str) -> bool:
    """Detect team single-game performance intent without catching team seasons."""
    return bool(
        re.search(
            rf"\b(?:top|highest|best|biggest|lowest|fewest)\s+(?:\d{{1,3}}\s+)?team\s+"
            rf"(?:(?:points?|scoring|{STAT_PATTERN})\s+)?(?:games?|performances?|nights?)\b",
            q,
        )
        or re.search(
            rf"\b(?:top|highest|best|biggest|lowest|fewest)\s+(?:\d{{1,3}}\s+)?"
            rf"(?:(?:points?|scoring|{STAT_PATTERN})\s+)?team\s+"
            r"(?:games?|performances?|nights?)\b",
            q,
        )
        or re.search(r"\bmost\s+points\s+by\s+a\s+team\s+in\s+a\s+game\b", q)
        # "most threes in a game by a team", "most assists by a team in a single game"
        or re.search(
            r"\b(?:most|fewest)\s+(?:[a-z0-9%-]+\s+){1,3}(?:by|from)\s+an?\s+(?:nba\s+)?team\s+"
            r"in\s+an?\s+(?:single\s+)?game\b"
            r"|\b(?:most|fewest)\s+(?:[a-z0-9%-]+\s+){1,3}in\s+an?\s+(?:single\s+)?game\s+"
            r"(?:by|from)\s+an?\s+(?:nba\s+)?team\b",
            q,
        )
    )


_AVERAGING = re.compile(r"\baverag(?:es|ed|ing)\b")


_GAMES_THEMSELVES = re.compile(
    r"\b(?:did|who|what|which|when|opponents?|results?|scores?|box\s*scores?|stats?)\b"
)


def _asks_average(q: str, min_value, max_value) -> bool:
    """ "how many points is Shai averaging": his average, not a count. With a
    bar ("is he averaging 25 points", "averaged 30 in how many games") the bar
    is the question, so the existing routes keep it."""
    return bool(_AVERAGING.search(q)) and min_value is None and max_value is None


def _team_how_did_do_record_intent(q: str) -> bool:
    """Detect narrow team W/L summary phrasing like ``how did the Lakers do``."""
    return bool(
        re.search(
            r"\bhow\s+(?:did|do|does)\s+(?:the\s+)?[\w'.-]+(?:\s+[\w'.-]+){0,4}\s+do\b",
            q,
        )
        # "how are the Knicks doing", "how have the Knicks been doing lately"
        or re.search(
            r"\bhow(?:\s+(?:are|is|have|has)|'s|s)\s+(?:the\s+)?[\w'.-]+(?:\s+[\w'.-]+){0,3}"
            r"\s+(?:been\s+)?(?:doing|playing)\b",
            q,
        )
    )


def _explicit_washington_reference(raw_query: str, normalized_query: str) -> bool:
    if re.search(r"\b(?:washington|wizards|wiz)\b", normalized_query):
        return True
    return bool(re.search(r"\bWAS\b", raw_query))


def _was_team_alias_is_auxiliary(raw_query: str, normalized_query: str) -> bool:
    if _explicit_washington_reference(raw_query, normalized_query):
        return False
    return bool(re.search(r"^\s*(?:what|how|who|which|when|where)\s+was\b", normalized_query))


def _ambiguous_fragment_note(q: str) -> str | None:
    from nbatools.commands._parse_helpers import ambiguous_recent_sample

    if note := ambiguous_recent_sample(q):
        return note
    for pattern, reason in _AMBIGUOUS_FRAGMENT_PATTERNS:
        if re.search(pattern, q):
            return f"ambiguous: {reason}"
    return None


def _placeholder_template_note(q: str) -> str | None:
    if re.search(r"_{2,}", q):
        return (
            "unsupported_boundary: fill-in placeholder templates are documentation examples, "
            "not runnable shipped queries; replace the placeholder with a player, team, or stat"
        )
    return None


__all__ = [
    # Core public API
    "parse_query",
    "run",
    # Rendering / execution re-exports (from _natural_query_execution)
    "render_query_result",
    # Leaderboard helpers (from _leaderboard_utils)
    "detect_player_leaderboard_stat",
    "detect_team_leaderboard_stat",
    "wants_ascending_leaderboard",
    # Occurrence helpers (from _occurrence_route_utils)
    "extract_occurrence_event",
    "extract_compound_occurrence_event",
    "wants_occurrence_leaderboard",
    # Playoff / record helpers (from _playoff_record_route_utils)
    "detect_by_decade_intent",
    "detect_by_round_intent",
    "detect_playoff_appearance_intent",
    "detect_playoff_history_intent",
    "detect_playoff_round_filter",
    "detect_record_intent",
    "extract_decade_season_range",
    # Parsing helpers (from _parse_helpers)
    "STREAK_SPECIAL_PATTERNS",
    "TEAM_STREAK_SPECIAL_PATTERNS",
    "default_season_for_context",
    "detect_career_intent",
    "detect_distinct_player_count",
    "detect_distinct_team_count",
    "detect_home_away",
    "detect_back_to_back",
    "detect_rest_days",
    "detect_one_possession",
    "detect_nationally_televised",
    "detect_lineup_query",
    "detect_on_off",
    "detect_role",
    "detect_stretch_query",
    "detect_team_rolling_stretch_boundary",
    "detect_team_stretch_request",
    "detect_opponent_conference",
    "detect_opponent_conference_boundary",
    "detect_opponent_conference_geography_boundary",
    "detect_opponent_division",
    "detect_opponent_division_boundary",
    "detect_opponent_quality",
    "detect_quarter",
    "detect_half",
    "detect_season_high_intent",
    "detect_season_type",
    "detect_month_rank",
    "detect_split_type",
    "detect_stat",
    "detect_wins_losses",
    "extract_last_n",
    "extract_last_n_seasons",
    "extract_min_games",
    "extract_min_value",
    "extract_opponent_points_allowed_conditions",
    "extract_position_filter",
    "extract_relative_season",
    "extract_bare_year_pair",
    "extract_season_list",
    "detect_series_situation",
    "detect_series_comeback",
    "extract_bare_year_season",
    "extract_season",
    "extract_season_range",
    "extract_since_season",
    "extract_streak_request",
    "extract_team_streak_request",
    "extract_threshold_conditions",
    "merge_opponent_points_allowed_conditions",
    "extract_top_n",
    "extract_top_n_games",
    "wants_count",
    "wants_finder",
    "wants_leaderboard",
    "wants_recent_form",
    "wants_split_summary",
    "wants_summary",
    "wants_team_leaderboard",
    # Text normalisation (from _constants)
    "normalize_text",
    "detect_player",
]


_EVER_WORDS = re.compile(r"\bever\b|\bin\s+(?:nba\s+)?history\b|\bof\s+all\s+time\b")
# A player's single best game: "highest scoring game", "best game", "most
# points in a game".
_PLAYER_BEST_GAME = re.compile(
    r"\b(?:highest|best|biggest)\s+(?:(?!\d)[a-z-]+\s+){0,2}game\b(?!\s+(?:stretch|span|run|streak))"
    r"|\bmost\s+(?:[a-z-]+\s+){1,2}in\s+(?:a|one|any)\s+(?:single\s+)?game\b"
)
_NAMED_SEASON_WORDS = re.compile(
    r"(?<!\d)(?:19|20)\d{2}(?!\d)|'\d{2}\b"
    r"|\b(?:this|these|last|current|previous)\s+(?:season|year|postseason|playoffs)\b"
    r"|\b(?:today|tonight|yesterday|week|month)\b"
)


def _top_games_span(
    season: str | None,
    start_season: str | None,
    end_season: str | None,
    season_type: str,
) -> dict:
    """ "most points in a game since 2000" ranks every game in the span."""
    if start_season and end_season and not season:
        return {"season": None, "start_season": start_season, "end_season": end_season}
    return {"season": season or default_season_for_context(season_type)}


# "best defensive team this year", "who was the worst offensive team in
# 2024-25": the whole question is the league's rating board, asked of one
# team. It reads as the plural ("best defensive teams"), which ranks the
# rating. Only that whole shape: "celtics vs the best defensive team" and
# "lebron against the worst defense" are other questions.
_ONE_TEAM_RATING_BOARD = re.compile(
    r"^(?P<lead>\s*(?:(?:who|which\s+team)(?:'s|\s+is|\s+was|\s+has\s+been)\s+)?"
    r"(?:the\s+)?)(?P<side>best|worst)\s+(?P<kind>defensive|offensive)\s+team"
    r"(?P<tail>(?:\s+(?:in\s+the\s+(?:league|nba)|in\s+(?:19|20)\d{2}(?:-\d{2})?"
    r"|(?:19|20)\d{2}(?:-\d{2})?|this\s+(?:year|season)|last\s+(?:year|season)"
    r"|right\s+now|so\s+far))*\s*[?.!]?\s*)$",
    re.IGNORECASE,
)

# "won it all" is the title: without this it read as regular-season wins.
_WON_IT_ALL = re.compile(r"\b(win|won|wins|winning)\s+it\s+all\b")
# Fan slang for a scoring night: "30 piece", "a 50 bomb", "40 burger" are points.
# 20 or more: "10 bombs" is more often ten threes.
# "30+ piece" keeps its "+"; "thirty piece" is spelt out.
_SCORING_SLANG = re.compile(
    r"\b([2-9]\d\+?|\d{3}\+?|twenty|thirty|forty|fifty|sixty|seventy)(?![\d+])\s*-?\s*"
    r"(?:piece|bomb|burger)s?\b",
    re.IGNORECASE,
)
# "who won the 2016 Finals" is the title question ("who won the 2016 title").
_WHO_WON_THE_FINALS = re.compile(
    r"\bwho\s+won\s+the\s+((?:19|20)\d{2}(?:-\d{2})?\s+)?(?:nba\s+)?finals\b"
    r"(?!\s+(?:mvp|games?\b|series\s+mvp))"
)
# "Nuggets 2023 playoff run": the team's record over that postseason.
_PLAYOFF_RUN = re.compile(r"\b(?:playoffs?|postseason)\s+run\b")
_PLAYOFF_RUN_LIST = re.compile(
    r"\b(?:stats?|games?|logs?|box\s*scores?|results?|averag\w*|summary|ppg|rpg|apg|"
    r"leaders?|top|players?|shooting|margins?|streaks?|efficiency|best|worst|most)\b"
)
# "most points in a finals game" is the single-game question asked of the Finals.
_ROUND_SINGLE_GAME = re.compile(
    r"\b(a|one|single|any)\s+((?:nba\s+)?(?:conference\s+)?(?:finals|semifinals|semis"
    r"|(?:first|second|third|1st|2nd|3rd)[\s-]round))\s+game\b(?!\s*s\b)(?!\s+\d)"
)
_FEWEST_WORDS = re.compile(r"\b(?:fewest|lowest)\b|(?<!\bat\s)\bleast\b")
# "most points in an elimination game" is the single-game question asked of them.
_SITUATION_SINGLE_GAME = re.compile(
    r"\bin\s+(a|an|one|single|any|a\s+single)\s+(elimination|closeout|close-out|clinching"
    r"|series[\s-]clinching|deciding|winner[\s-]take[\s-]all)\s+game\b(?!\s*s\b)"
)
# "most points in a single season", "most wins in a season since 2000":
# one player or team season per row, not totals across the span.
_SINGLE_SEASON_RANKED_ROUTES = frozenset(
    {"season_leaders", "season_team_leaders", "team_record_leaderboard"}
)
_SINGLE_SEASON_UNRANKED_ROUTES = frozenset(
    {"top_player_games", "top_team_games", "team_occurrence_leaders"}
)
# "which decade did the Lakers win the most": the record is ranked.
_WHICH_DECADE_RECORD = re.compile(
    r"\bwhich\s+decade\b.*\b(?:win|won|lose|lost)\s+the\s+most(?!\s+(?:series|titles?))\b"
)
_RANKED_WINS_LOSSES = re.compile(
    r"\b(?:most|fewest|least)\s+(?:(?:road|home|away|playoffs?|postseason|regular[\s-]season)\s+)?"
    r"(?:wins|losses)\b"
    r"|\bwin(?:ning)?\s+(?:percentage|pct)|\bwin(?:ning)?\s*%"
)
# "LeBron best scoring season", "Jokic most rebounds in a single season":
# rank that player's own seasons.
_PLAYER_BEST_SEASON = re.compile(
    r"\b(?:best|highest|top|greatest|worst|lowest)\s+(?:[a-z0-9%-]+\s+){0,4}?seasons?\b"
    r"|\bseasons?\s+(?:ranked|sorted|ordered)\s+by\b"
    r"|\bseasons?\s+with\s+the\s+(?:most|fewest|least|highest|lowest|best|worst)\b"
)
_PLAYER_SEASON_LOW = re.compile(r"\b(?:worst|lowest|fewest)\b|(?<!\bat\s)\bleast\b")
# "per game" is a season average, not a single-game ask.
_PLAYER_SEASON_BLOCKERS = re.compile(r"(?<!\bper\s)\bgames?\b|\bstretch\b|\bseason[\s-]highs?\b")
_PLAYER_SEASON_ROUTES = frozenset({"player_game_finder", "player_game_summary"})
# Route kwargs the player-season board keeps; any other set filter declines.
_PLAYER_SEASON_KEPT = frozenset(
    {
        "season",
        "start_season",
        "end_season",
        "season_type",
        "player",
        "stat",
        "limit",
        "sort_by",
        "ascending",
    }
)
# "LeBron best three point shooting season": the shooting rate, not points.
_SEASON_SHOOTING_PATTERNS = (
    (r"\btrue\s+shooting\s+seasons?\b", "ts_pct"),
    (r"\beffective\s+(?:field\s+goal\s+)?shooting\s+seasons?\b", "efg_pct"),
    # "top 3 shooting seasons" is a count, not 3-point shooting.
    (
        r"(?:\bthree[\s-]?(?:point|pt)?s?|\b3[\s-]?(?:point|pt)s?"
        r"|(?<!\btop\s)(?<!\bbest\s)(?<!\bworst\s)\b3s?)\s+shooting\s+seasons?\b",
        "fg3_pct",
    ),
    (r"\bfree[\s-]?throw\s+shooting\s+seasons?\b", "ft_pct"),
    (r"\bshooting\s+seasons?\b", "fg_pct"),
)


_MONTH_SHOOTING_PATTERNS = tuple(
    (pattern.replace(r"\s+seasons?\b", r"\b"), stat) for pattern, stat in _SEASON_SHOOTING_PATTERNS
)


def _month_shooting_stat(q: str) -> tuple[str, tuple[int, int]] | None:
    for pattern, stat in _MONTH_SHOOTING_PATTERNS:
        match = re.search(pattern, q)
        if match:
            return stat, match.span()
    return None


def _season_shooting_stat(q: str) -> str | None:
    for pattern, stat in _SEASON_SHOOTING_PATTERNS:
        if re.search(pattern, q):
            return stat
    return None


# "Celtics best defensive seasons", "Lakers worst offensive season".
_TEAM_SEASON_RATING = (
    (r"\bdefensive\s+(?:rating\s+)?seasons?\b", "def_rating"),
    (r"\boffensive\s+(?:rating\s+)?seasons?\b", "off_rating"),
    (r"\bnet\s+rating\s+seasons?\b", "net_rating"),
)
# "Lakers top 3 seasons by wins", "Lakers best season with the most wins".
_TEAM_SEASON_RECORD_STAT = re.compile(
    r"\b(?:by|with\s+the\s+(?:most|fewest))\s+"
    r"(wins|losses|win(?:ning)?\s*(?:%|percentage|pct))(?![\w%])"
)


def _team_season_stat(q: str) -> str | None:
    for pattern, stat in _TEAM_SEASON_RATING:
        if re.search(pattern, q):
            return stat
    m = _TEAM_SEASON_RECORD_STAT.search(q)
    if m:
        word = m.group(1)
        return word if word in ("wins", "losses") else "win_pct"
    return _season_shooting_stat(q)


_TEAM_SEASON_ROUTES = frozenset({"game_finder", "game_summary", "team_record", "record_by_decade"})
_TEAM_SEASON_KEPT = _PLAYER_SEASON_KEPT - {"player"} | {"team"}
# "Lakers best season", "Lakers worst record in a single season": the record.
_TEAM_PLAIN_BEST_SEASON = re.compile(
    r"\b(?:best|worst|greatest|top\s+\d+)\s+"
    r"(?:(?:playoff|postseason|regular[\s-]season|regular|winning)\s+)?(?:seasons?|records?)\b"
    r"|\brecords?\b"
)
# "best scoring season by a Lakers player", "Lakers points allowed": not the
# team's own stat season.
_TEAM_SEASON_BLOCKERS = re.compile(
    r"\bplayers?\b|\bindividual\b|\bby\s+an?\b|\bwho\b|\ballow(?:ed|ing)?\b|\bgiven\s+up\b"
)
_SINGLE_SEASON_TEAM = re.compile(r"\bby\s+an?\s+team\b|\bwhich\s+teams?\b|\bteams?\b")
_SINGLE_SEASON = re.compile(r"\bin\s+(?:a|one|any)\s+(?:single\s+)?season\b|\bsingle[\s-]season\b")
# "highest scoring season ever", "best rebounding seasons of all time": the
# season is what is ranked, one player season at a time (these ranked career
# averages).
_STAT_SEASON_RANKED = re.compile(
    r"\b(?:best|highest|top|greatest|biggest)\s+(?:\d{1,2}\s+)?(?:individual\s+)?"
    r"(?:scoring|rebounding|passing|assist|playmaking|(?:shot[\s-])?blocking|stealing)\s+"
    r"(?:team\s+)?seasons?\b"
    # "best record ever", "best record in nba history": one season's record.
    r"|\b(?:best|worst)\s+(?:regular[\s-]season\s+)?records?\s+"
    r"(?:ever|of\s+all[\s-]time|all[\s-]time)\b"
)
_TITLE_WORD = re.compile(r"\b(?:titles?|championships?|champions?|rings?)\b")
_TITLE_RELATIVE_YEAR = re.compile(r"\b(this|last|previous)\s+year\b")


# "in '16", "the '90s", "'15-16": apostrophe years. Data starts in 1996-97,
# so '90-'99 are 1990s and everything else is 2000s.
_SHORT_YEAR = re.compile(r"(?<![\w'’])['’](\d{2})(s?)(?:-(\d{2}))?(?![\w%'’])")


# "15-16", "LeBron 09/10", "2015/16": a season written with two-digit years.
# Only consecutive years from 1990-91 to next season read as a season,
# and not as a record ("went 15-16", "a 15-16 start") or a stat range ("with
# 15-16 points").
_BARE_SHORT_SEASON = re.compile(
    r"(?<![\w'.:/+-])(?:(19|20)(\d{2})|(\d{2}))[-/](\d{2})(?![\w%.:/+-])"
)
_SHORT_SEASON_NOT_SEASON_BEFORE = re.compile(
    r"\b(?:went|go|goes|going|gone|finish(?:ed|es)?|start(?:ed|s)?|is|was|were|are|"
    r"at|by|with|scored|scores?|had|has|have|of|a|an|between|over|under|than|least|most|"
    r"on|series|leads?|led|trail(?:s|ed)?|up|down)\s*$"
)
_SHORT_SEASON_NOT_SEASON_AFTER = re.compile(
    r"\s*(?:starts?|finish|marks?|runs?|stretch|series|lead|deficit|"
    r"(?:in|over)\s+(?:their|the|his|its)\s+(?:last|first|next)|"
    # "10-11 in close games": a record in those games.
    # ("close games" already reads "games at 5 or fewer game margin" here).
    r"in\s+(?:close|one[-\s]possession)\s+games\b|"
    r"in\s+games\s+(?:decided|at\s+\d+\s+or\s+(?:fewer|more)\s+game\s+margin)\b|"
    # "10/11 from the line", "11-12 shooting": makes and attempts.
    r"shooting|from\s+(?:the\s+)?(?:line|field|floor|stripe|three|deep|3)|fg|ft|3pt)\b"
)


# "steph curry stats 2015 16": a season with a space for the dash. Only
# consecutive years read as a season, and not before a stat or bar ("2019
# 20 points" is 20-point games in 2019).
_SPACED_SEASON = re.compile(r"(?<![\w.:/+-])((?:19|20)\d{2})\s+(\d{2})(?![\w%.:/+-])")
_SPACED_SEASON_NOT_AFTER = re.compile(
    rf"\s*(?:\+|or\s+(?:more|less|fewer|better)|plus|(?:{STAT_PATTERN})\b|"
    r"games?\b|times?\b|straight\b|in\s+a\s+row\b|and\s+\d|\d)"
)
# "the bubble season" is 2019-20.
_BUBBLE_SEASON = re.compile(r"\b(?:the\s+)?bubble\s+season\b")


def _expand_spaced_season(match: re.Match) -> str:
    start, end = match.group(1), match.group(2)
    if (int(start) + 1) % 100 != int(end):
        return match.group(0)
    if _SPACED_SEASON_NOT_AFTER.match(match.string, match.end()):
        return match.group(0)
    latest = int(default_season_for_context("Regular Season")[:4]) + 1
    if not 1990 <= int(start) <= latest:
        return match.group(0)
    return f"{start}-{end}"


def _expand_bare_short_season(match: re.Match) -> str:
    text = match.string
    century, tail, short, end = match.groups()
    start = int(tail if century else short)
    if (start + 1) % 100 != int(end):
        return match.group(0)
    if century:
        return f"{century}{tail}-{end}"
    # '90-'99 are the 1990s, as for "'95-96"; earlier seasons have no data and
    # later two-digit pairs ("45-46") are records more often than seasons.
    full = (1900 if start >= 90 else 2000) + start
    latest = int(default_season_for_context("Regular Season")[:4]) + 1
    if not 1990 <= full <= latest:
        return match.group(0)
    if _SHORT_SEASON_NOT_SEASON_BEFORE.search(text[: match.start()]):
        return match.group(0)
    if _SHORT_SEASON_NOT_SEASON_AFTER.match(text, match.end()):
        return match.group(0)
    return f"{full}-{end}"


# "the 90s", "the 2000s" short form: four digits, like the apostrophe form.
# The 1930s and 1940s can never have data, so "the 30s"/"the 40s" stay
# unread.
_BARE_DECADE = re.compile(r"\bthe\s+([0-25-9])0s\b")
# "games with points in the 20s", "scoring in the 30s": a stat band, not a
# decade.
_STAT_BAND = re.compile(
    r"\b(?:scor\w*|shoot\w*|shot|games?|nights?|with\s+\w+(?:\s+\w+)?)\s+in\s+the\s+\d0s\b"
)
_THIS_DECADE = re.compile(r"\b(?:(?:in|during|of|from)\s+)?this\s+decade\b")
# "who won the most games in a season" is most wins; "in a row" is a streak.
_WON_MOST_GAMES = re.compile(
    r"\b(won|lost)\s+the\s+(most|fewest)\s+games\b"
    r"(?!\s+(?:in\s+a\s+row|straight|consecutive|without|when|by|vs|against))"
)
_WON_LOST = {"won": "wins", "lost": "losses"}


def _expand_short_year(match: re.Match) -> str:
    year = int(match.group(1))
    # A decade ("the '80s") is never in the future; a single year is 2000s
    # unless '90-'99.
    full = (1900 if year >= (30 if match.group(2) else 90) else 2000) + year
    if match.group(3):
        return f"{full}-{match.group(3)}"
    return f"{full}{match.group(2)}"


# "how many times did the Lakers beat the Celtics": a win over that opponent.
_BEAT_VERB = re.compile(
    r"\b(?:beat|beats|beaten|beating|defeat|defeats|defeated|defeating)\b"
    r"(?=\s+(?:the\s+)?(?:[a-z]|\d+[a-z]))"
    r"(?!\s+(?:the\s+)?(?:buzzer|clock|odds|spread|shot\s+clock)\b)"
)

# "the last time the Lakers played the Celtics", "Lakers faced Boston": a
# game against that team.
_PLAYED_BY_GROUP = re.compile(
    r"\b(?:teams?|players?|guys|who|which|whoever)\s+(?:that\s+|who\s+|which\s+)?(?:have\s+|has\s+)?"
    r"(?:played|plays|play|faced|faces|face)$"
)
_PLAYED_TEAM = re.compile(
    r"\b(played|plays|play|playing|faced|faces|face|facing)\s+"
    rf"(?=(?:the\s+)?(?!(?:{'|'.join(_WORD_TEAM_ALIASES)})\b)(?:{_TEAM_PAIR_ALIASES})(?![\w']))"
)

# "how many times did the Lakers lose to the Celtics": a loss against them.
_LOSE_TO = re.compile(r"\b(?:lose|loses|lost|losing)\s+to\b(?=\s+(?:the\s+)?(?:[a-z]|\d+[a-z]))")


# "which teams beat the Lakers", "teams the Lakers lost to", "who did the
# Celtics beat": a board of the teams with wins (or losses) against that team.
# The subject is lazy up to the verb; a margin ("beat by 20") stays a game list.
_WHO_BEAT = re.compile(
    r"^(?:(?:which|what)\s+teams?|teams?|who)\s+(?:that\s+|who\s+)?(?:have\s+|has\s+)?"
    r"(?:ever\s+|also\s+)?(?:beat|beaten|defeated|won\s+against)\s+"
    r"(?P<rest>(?:the\s+)?(?:[a-z]|\d+[a-z]).*)$"
)
_WHO_DID_BEAT = re.compile(
    r"^(?:(?:which|what)\s+teams?\s+(?:did|have|has)|teams?|who\s+(?:did|have|has))\s+"
    r"(?P<team>(?:the\s+)?[a-z][a-z0-9.' -]*?)\s+(?:ever\s+)?(?P<verb>beat|beaten|defeat|defeated"
    r"|lose\s+(?:to|against)|lost\s+(?:to|against)|won\s+against)\b(?P<rest>.*)$"
)
# A count the board cannot give: negation ("never beat", "not beaten"), a
# game condition ("with 120 points", "when scoring"), a streak, the spread or
# a comparison ("more than the Celtics").
_NOT_A_TEAM_COUNT = re.compile(
    r"\b(?:never|not|haven't|hasn't|didn't|without|with|when|while|whenever|scor\w*|"
    r"points?|in\s+a\s+row|straight|consecutive|spread|more\s+than\s+(?:the|[a-z]+s)\b|"
    r"overtime|ot)\b"
)
# "how many teams have the Lakers beaten", "how many different teams did
# Boston lose to": the count of the same board.
_HOW_MANY_TEAMS = re.compile(
    r"^how\s+many\s+(?:different\s+|distinct\s+|other\s+)?teams?\s+"
    r"(?:(?:did|have|has|didn't|haven't|hasn't|didnt|havent|hasnt)\s+"
    r"|(?=(?:ever\s+)?(?:beat|beaten|defeated|won\s+against)\b))"
)
_BEAT_OR_LOSE = re.compile(r"\b(?:beat|beaten|defeat(?:ed)?|won\s+against|lose|lost)\b")
_MOST_TAIL = re.compile(r"\s+(?:the\s+)?most(?:\s+(?:times|often))?\b")


_TIMES_TAIL = re.compile(
    r"\s+(?:(?P<more>more\s+than|over)\s+|at\s+least\s+)?"
    r"(?:(?P<n>\d+|two|three|four|five)\s+(?:or\s+more\s+)?times(?:\s+or\s+more)?"
    r"|(?P<twice>twice)"
    r"|(?P<once>once))\b"
)
_TIMES_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5}
# A single game, an exact count or a margin ranking is not this board.
_NOT_A_TEAM_BOARD = re.compile(
    r"\bmargin\b|\bby\s+(?:\d|double|the\s+most|the\s+biggest)|"
    r"\b(?:buzzer|clock|odds|spread|players?|overtime|ot)\b|"
    r"\b(?:only|exactly|just)\s+(?:once|twice|\d+|one|two|three)\b|\bevery\s+(?:time|game)\b|"
    r"\blast\s+(?:game|night|time|\d+\s+games|meeting)\b|\blast\s*$|\bmost\s+recent(?:ly)?\b|"
    r"\b(?:yesterday|tonight|today)\b"
)


# "which winning teams have the Lakers beaten", "which teams have the Lakers
# beaten that are over .500": a bar on the listed teams (refused, or dropped
# and every team beaten listed). The glossary term each one names.
_LISTED_BAR_TERMS = (
    (r"winning\s+teams", "winning teams"),
    (r"losing\s+teams", "losing teams"),
    (r"playoff\s+teams", "playoff teams"),
    (r"teams\s+(?:over|above)\s+\.500", "teams over .500"),
    (r"teams\s+(?:under|below)\s+\.500", "teams under .500"),
    (r"teams\s+\.500\s+or\s+(?:worse|below|lower)", "teams .500 or worse"),
    (r"teams\s+(?:with|that\s+(?:have|had))\s+(?:a\s+)?winning\s+records?", "teams over .500"),
    (r"teams\s+(?:with|that\s+(?:have|had))\s+(?:a\s+)?losing\s+records?", "teams under .500"),
    (r"teams\s+(?:that|who)\s+(?:are|were|finished)\s+(?:over|above)\s+\.500", "teams over .500"),
    (r"teams\s+(?:that|who)\s+(?:are|were|finished)\s+(?:under|below)\s+\.500", "teams under .500"),
    (r"teams\s+(?:that|who)\s+made\s+the\s+playoffs", "playoff teams"),
)
_LISTED_BAR_LEAD = re.compile(
    r"^(?P<lead>how\s+many|which|what)\s+(?P<mod>(?:different|distinct|other)\s+)?(?P<bar>"
    + "|".join(f"(?:{pattern})" for pattern, _ in _LISTED_BAR_TERMS)
    + r")(?=\s)"
)
_LISTED_BAR_TAIL = (
    (
        re.compile(r"\s+(?:that|who|which)\s+(?:are|were|finished)\s+(?:over|above)\s+\.500\b"),
        "teams over .500",
    ),
    (
        re.compile(r"\s+(?:that|who|which)\s+(?:are|were|finished)\s+(?:under|below)\s+\.500\b"),
        "teams under .500",
    ),
    (
        re.compile(
            r"\s+(?:with|(?:that|who|which)\s+(?:have|had))\s+(?:a\s+)?winning\s+records?\b"
        ),
        "teams over .500",
    ),
    (
        re.compile(r"\s+(?:with|(?:that|who|which)\s+(?:have|had))\s+(?:a\s+)?losing\s+records?\b"),
        "teams under .500",
    ),
    (re.compile(r"\s+(?:that|who|which)\s+made\s+the\s+playoffs\b"), "playoff teams"),
)


def _listed_team_bar(q: str) -> tuple[str, str | None]:
    """Strip a bar on the teams a beat / lost-to board lists; return its term."""
    if not _BEAT_OR_LOSE.search(q):
        return q, None
    match = _LISTED_BAR_LEAD.match(q)
    if match:
        bar = match.group("bar")
        term = next(t for pattern, t in _LISTED_BAR_TERMS if re.fullmatch(pattern, bar))
        mod = match.group("mod") or ""
        return f"{match.group('lead')} {mod}teams{q[match.end() :]}", term
    if not re.match(r"^(?:how\s+many|which|what)\s+(?:(?:different|distinct|other)\s+)?teams\b", q):
        return q, None
    for pattern, term in _LISTED_BAR_TAIL:
        tail = pattern.search(q)
        if tail:
            return q[: tail.start()] + q[tail.end() :], term
    return q, None


def _who_beat(q: str) -> tuple[str, dict | None]:
    """Rewrite "which teams beat X" into the opponent record board. Return
    the rewritten text and the request: the stat, the minimum count when
    every team with one is listed ("beat the Lakers twice": 2; None for "the
    most"), and that home/away is the named team's ("who did the Lakers beat
    at home" is their home games, the listed teams' road games)."""
    barred, team_bar = _listed_team_bar(q)
    if team_bar is not None:
        rewritten, request = _who_beat(barred)
        if request and not request.get("unsupported"):
            from nbatools.commands._glossary import OPPONENT_QUALITY_TERMS

            request["team_quality"] = {
                "type": "team_quality",
                "surface_term": team_bar,
                "definition": dict(OPPONENT_QUALITY_TERMS[team_bar].resolved_definition),
            }
            return rewritten, request
        return q, request
    counted = bool(_HOW_MANY_TEAMS.match(q))
    if _NOT_A_TEAM_BOARD.search(q):
        # "how many teams did the Lakers lose to by 10", "... exactly once":
        # the games route would count games; refuse the team count.
        return q, ({"unsupported": True} if counted and _BEAT_OR_LOSE.search(q) else None)
    from nbatools.commands._matchup_utils import detect_team_in_text

    original = q
    if counted:
        # "how many teams have beaten the Lakers" / "... have the Lakers beaten".
        verb_first = re.match(
            r"(?:ever\s+)?(?:beat|beaten|defeated|won\s+against)\b",
            q[_HOW_MANY_TEAMS.match(q).end() :],
        )
        rewritten = _HOW_MANY_TEAMS.sub(
            "which teams have " if verb_first else "which teams did ", q
        )
        if not (_WHO_BEAT.match(rewritten) or _WHO_DID_BEAT.match(rewritten)):
            # "how many teams have won 8 straight": not a beat / lost-to board.
            return q, None
        if _NOT_A_TEAM_COUNT.search(q):
            # "how many teams did the Lakers never beat", "beat with 120
            # points": the board would count a different set, and the games
            # route counts games. Refuse.
            return q, {"unsupported": True}
        q = rewritten
    match = _WHO_BEAT.match(q)
    if match:
        stat, rest = "wins", match.group("rest")
        named = rest
    else:
        match = _WHO_DID_BEAT.match(q)
        if not match:
            return original, ({"unsupported": True} if counted else None)
        stat = "wins" if match.group("verb").startswith(("lose", "lost")) else "losses"
        named = match.group("team")
        rest = f"{named}{match.group('rest')}"
    minimum = 1
    times = _TIMES_TAIL.search(rest)
    if times:
        n = times.group("n")
        minimum = (
            2 if times.group("twice") else 1 if times.group("once") else int(_TIMES_WORDS.get(n, n))
        )
        if times.group("more"):
            minimum += 1
        rest = rest[: times.start()] + rest[times.end() :]
    if re.search(r"\b(?:and|or)\b|,", rest) or not detect_team_in_text(named):
        # Two teams, or a player ("who did LeBron beat"): not this board.
        return original, ({"unsupported": True} if counted else None)
    listed = _MOST_TAIL.search(rest) is None
    rest = " ".join(_MOST_TAIL.sub("", rest).split())
    if counted and not listed:
        return original, {"unsupported": True}
    return f"which teams have the most {stat} against {rest}", {
        "stat": stat,
        "minimum": minimum if listed else None,
        "count": counted,
    }


# "how many losses to the Celtics do the Lakers have": the Lakers' games lost
# to Boston (the opponent came before the subject and was read as it).
_HOW_MANY_RESULTS_AGAINST = re.compile(
    r"^how\s+many\s+(?P<kind>losses|wins|victories|defeats)\s+(?:against|to|over|vs\.?|versus)\s+"
    r"(?P<opp>.+?)\s+(?:do|does|did|have|has)\s+"
    r"(?P<team>.+?)\s+(?:have|had|got|get)\b(?P<rest>.*)$"
)


def _results_against_subject_first(q: str) -> str:
    match = _HOW_MANY_RESULTS_AGAINST.match(q)
    if not match:
        return q
    if re.search(r"\bspread\b", match.group("opp")):
        return q
    # "lost to" / "beat" keep a margin that follows ("... by 10 or more").
    verb = "lost to" if match.group("kind") in ("losses", "defeats") else "beat"
    return (
        f"how many games have {match.group('team')} {verb} {match.group('opp')}"
        f"{match.group('rest')}"
    )


# "how many teams did the Lakers play / have the Celtics faced": the distinct
# opponents of their games (it counted the games).
_HOW_MANY_OPPONENTS = re.compile(
    r"^how\s+many\s+(?:different\s+|distinct\s+)?(?:teams|opponents)\s+(?:did|have|has)\s+"
    r"(?P<team>.+?)\s+(?P<verb>play|played|face|faced)\b(?P<rest>.*)$"
)


# "Lakers top 3 scoring games where the Celtics made 15 threes": the clause
# names the other team, so it is the Lakers' games against the Celtics with
# the opponent's number (the Celtics became the subject: their own games).
_OTHER_TEAM_CLAUSE = re.compile(
    r"\b(?P<lead>when|where|while|whenever|in\s+games?\s+(?:where|when)|in\s+which"
    # "when they shoot 50% and the Celtics score 110": a joined clause.
    r"|and)\s+"
    r"(?:the\s+)?(?P<name>[a-z0-9.']+(?:\s+[a-z0-9.']+){0,2}?)\s+"
    r"(?P<verb>made|makes?|scored|scores?|had|has|have|hit|hits|shot|shoots?|grabbed|grabs|"
    r"committed|commits|recorded|records|put\s+up|puts\s+up)\b"
    # A number follows: "had a winning record" / "had Tatum" are not stat clauses.
    r"(?=\s+(?:at\s+least\s+|over\s+|more\s+than\s+|under\s+|fewer\s+than\s+|less\s+than\s+)?\d)"
)
_LA_NAME = re.compile(r"la|l\.a\.|los\s+angeles")
_CLAUSE_OPPONENT_LEAD = re.compile(r"\b(?:against|vs\.?|versus|facing)\s+(?:the\s+)?$")
_AT_LEAD = re.compile(r"(?:\bat|@)\s*(?:the\s+)?$")
# "Lakers vs Celtics when ...", "compare the Lakers and Celtics": two sides
# compared, not a team and its opponent.
_TWO_TEAM_JOIN = re.compile(r"^\s*(?:the\s+)?(?:vs\.?|versus|and|&|,)?\s*(?:the\s+)?$")


def _teams_in_order(text: str) -> list[tuple[int, int, str]]:
    """Each team named in *text* (start, end, abbreviation), first mention first."""
    from nbatools.commands._matchup_utils import TEAM_ALIASES
    from nbatools.commands.entity_resolution import mask_player_owned_team_words

    text = mask_player_owned_team_words(text)

    found: dict[str, tuple[int, int]] = {}
    taken: list[tuple[int, int]] = []
    for key in sorted(TEAM_ALIASES, key=len, reverse=True):
        for m in re.finditer(rf"\b{re.escape(key)}\b", text):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            team = TEAM_ALIASES[key]
            if team not in found or m.start() < found[team][0]:
                found[team] = (m.start(), m.end())
    return sorted((start, end, team) for team, (start, end) in found.items())


def _team_mentions(text: str) -> list[tuple[int, int, str]]:
    """Every team mention in *text* (start, end, abbreviation), in order."""
    from nbatools.commands._matchup_utils import TEAM_ALIASES
    from nbatools.commands.entity_resolution import mask_player_owned_team_words

    text = mask_player_owned_team_words(text)

    taken: list[tuple[int, int, str]] = []
    for key in sorted(TEAM_ALIASES, key=len, reverse=True):
        for m in re.finditer(rf"\b{re.escape(key)}\b", text):
            if any(a < m.end() and m.start() < b for a, b, _ in taken):
                continue
            taken.append((m.start(), m.end(), TEAM_ALIASES[key]))
    return sorted(taken)


_PLAYER_TEAM_CACHE: dict[tuple[str, str, str], str | None] = {}


def _player_latest_team(name: str) -> str | None:
    """The one team a player played for in the latest season (None when he
    played for more than one, or none)."""
    from nbatools.commands._seasons import default_end_season
    from nbatools.commands.data_utils import load_player_games_for_seasons
    from nbatools.data_source import data_source_cache_key

    season = default_end_season("Regular Season")
    # The source and its published generation: a new generation re-reads.
    key = (name, season, data_source_cache_key())
    if key not in _PLAYER_TEAM_CACHE:
        try:
            games = load_player_games_for_seasons([season], "Regular Season")
        except (FileNotFoundError, ValueError, KeyError):
            return None
        teams = set(games.loc[games["player_name"] == name, "team_abbr"].astype(str))
        _PLAYER_TEAM_CACHE[key] = teams.pop() if len(teams) == 1 else None
    return _PLAYER_TEAM_CACHE[key]


_PLAYER_TEAMS_EVER_CACHE: dict[tuple[str, str], frozenset[str]] = {}


def _player_teams_ever(name: str) -> frozenset[str]:
    """Every team a player has a regular-season game for, in any season held
    (empty when nothing can be read)."""
    from nbatools.commands._seasons import resolve_career, resolve_seasons
    from nbatools.commands.data_utils import load_player_games_for_seasons
    from nbatools.data_source import data_source_cache_key

    key = (name, data_source_cache_key())
    if key not in _PLAYER_TEAMS_EVER_CACHE:
        start, end = resolve_career("Regular Season")
        try:
            games = load_player_games_for_seasons(
                resolve_seasons(None, start, end), "Regular Season", player=name
            )
        except (FileNotFoundError, ValueError, KeyError):
            return frozenset()
        _PLAYER_TEAMS_EVER_CACHE[key] = frozenset(
            games.loc[games["player_name"] == name, "team_abbr"].astype(str)
        )
    return _PLAYER_TEAMS_EVER_CACHE[key]


# Other seasons than the latest: a player's team there is not looked up.
_OTHER_SEASON_WORDS = re.compile(
    r"\b(?:(?:19|20)\d{2}|career|all[-\s]?time|ever|since|seasons|last\s+season|"
    r"previous\s+season|last\s+year|past)\b"
)
# "teams that beat the Lakers at Boston": the team after these is an opponent.
_AT_OPPONENT_LEAD = re.compile(
    r"\b(?:against|vs\.?|versus|facing|beat|beats|beating|beaten\s+by|defeated|defeat|"
    r"lost\s+to|lose\s+to|losses\s+to|loss\s+to|fell\s+to)\s+(?:the\s+)?$"
)


# "which Laker scored the most points in Boston": a team's games in another
# team's city are road games there. Only a city name after a team subject
# ("LeBron points in Miami" may mean his Miami years; "in Lakers wins" is a
# team, and Los Angeles is two teams).
_IN_LEAD = re.compile(r"\bin\s+$")
_NOT_A_VENUE = re.compile(
    r"\b(?:born|drafted|traded|raised|grew\s+up|signed|started|career|bubble|moved|relocated)\b"
)
_IN_CITIES = frozenset(
    {
        "atlanta", "boston", "brooklyn", "charlotte", "chicago", "cleveland", "dallas",
        "denver", "detroit", "golden state", "houston", "indiana", "memphis", "miami",
        "milwaukee", "minnesota", "new orleans", "new york", "oklahoma city", "orlando",
        "philadelphia", "philly", "phoenix", "portland", "sacramento", "san antonio",
        "toronto", "utah", "washington",
    }
)  # fmt: skip


# "best pizza in boston", "weather in miami": a city named for something
# other than basketball. The question must name an off-topic thing; a city
# with any basketball word keeps its answer.
_OFF_TOPIC_WORDS = re.compile(
    r"\b(?:pizza|pizzas|food|foods|restaurants?|eat|eats|eating|dinner|lunch|"
    r"brunch|coffee|beers?|tacos?|sushi|seafood|burgers?|steak|bbq|barbecue|bakery|"
    r"weather|forecast|is\s+it\s+(?:cold|hot|raining|snowing|humid)|hotels?|airbnb|"
    r"rent|apartments?|housing|population|traffic|flights?|airport|tourists?|"
    r"tourism|attractions?|museums?|things\s+to\s+do|nightlife|cost\s+of\s+living|"
    r"crime|taxes|mayor|zip\s+code|time\s+zone|universit(?:y|ies))\b"
    # Not bare "cold", "rain" or "school": "who went cold", "make it rain",
    # "old school" are basketball talk.
)
# Words that make it about basketball after all.
_BASKETBALL_WORDS = frozenset(
    """game games win wins won winning loss losses lost losing record records score
    scores scored scoring scorer scorers play plays played playing beat beats
    season seasons playoff playoffs postseason finals title titles championship
    championships team teams franchise roster stat stats point points rebound
    rebounds assist assists steal steals block blocks three threes player players
    coach coaches home road away vs versus against nba basketball mvp draft drafted
    trade traded injury injured starter starters bench lineup lineups arena streak
    standings ranked conference division ppg rpg apg defense defensive offense
    offensive shooting shot shots dunk dunks matchup series fans tickets""".split()
)
_CITY_WORDS = re.compile(
    r"\b(?:"
    + "|".join(sorted((*_IN_CITIES, "los angeles", "la", "okc", "nyc"), key=len, reverse=True))
    + r")\b"
)


def _off_topic_place_question(q: str) -> bool:
    """True for a question about a city's food, weather and the like, not its team."""
    from nbatools.commands.entity_resolution import TEAM_ALIASES

    if not _OFF_TOPIC_WORDS.search(q) or not _CITY_WORDS.search(q):
        return False
    rest = _CITY_WORDS.sub(" ", q)
    words = re.findall(r"[a-z][a-z'-]*", rest)
    if any(word in _BASKETBALL_WORDS for word in words):
        return False
    # A team's own name ("celtics") besides the city makes it a team question.
    return not any(word in TEAM_ALIASES for word in words)


# Team words that are also other words: "at min 30", "at was".
_AT_SKIP = frozenset({"la", "min", "was"})


# "who led the Lakers in scoring over the Celtics", "LeBron points over the
# Celtics": "over" another team is the opponent (the Celtics became the
# subject). A number after "over" is a threshold and is never a team.
_OVER_LEAD = re.compile(r"\bover\s+(?:the\s+)?$")
_OVER_SPAN_AFTER = re.compile(
    r"(?:'s?|s')|\s+(?:last|past|previous|first|next|recent|most\s+recent|\d|season|seasons|"
    r"stretch|run|span|schedule|games)\b"
)


def _over_team(q: str) -> str:
    from nbatools.commands._matchup_utils import detect_player

    for start, end, team in reversed(_team_mentions(q)):
        lead = _OVER_LEAD.search(q[:start])
        if not lead or q[start:end] in _AT_SKIP or _OVER_SPAN_AFTER.match(q, end):
            # "over the Lakers' last 10 games", "over the Lakers season": a
            # span of games, not an opponent; "the over was hit" is a bet.
            continue
        before = q[: lead.start()]
        subjects = {t for _s, _e, t in _team_mentions(before)}
        player = detect_player(before)
        if player and _player_latest_team(player) == team:
            # "LeBron points over the Lakers ...": his own team.
            continue
        if team in subjects or not (subjects or player):
            # "Celtics over the Celtics", or no subject ("wins over Boston"
            # alone is read as before).
            continue
        q = f"{before}against {q[lead.start() + len('over') :].lstrip()}"
    return q


def _at_team(q: str) -> str:
    """ "Lakers games at the Celtics", "LeBron stats @ Boston": road games
    against that team (the Celtics became the subject). "Celtics record at
    Boston" / "Tatum points against the Lakers at Boston": home games."""
    from nbatools.commands._matchup_utils import detect_player

    for start, end, team in reversed(_team_mentions(q)):
        at = _AT_LEAD.search(q[:start])
        in_city = None
        if not at and q[start:end] in _IN_CITIES:
            at = in_city = _IN_LEAD.search(q[:start])
        if not at or q[start:end] in _AT_SKIP:
            continue
        before = q[: at.start()].rstrip()
        compared = re.split(r"\b(?:vs\.?|versus|and)\b", before)
        two_players = len(compared) > 1 and detect_player(compared[-1])
        two_teams = (
            len(compared) > 1
            and bool(_team_mentions(compared[0]))
            and bool(_team_mentions(compared[-1]))
        )
        if two_players or two_teams:
            # "LeBron vs Tatum at Boston", "Lakers vs Celtics at Boston": two
            # sides compared, one venue for each.
            continue
        named = [(s, t) for s, _, t in _team_mentions(before)]
        subjects = [t for s, t in named if not _AT_OPPONENT_LEAD.search(before[:s])]
        opponents = [t for s, t in named if _AT_OPPONENT_LEAD.search(before[:s])]
        player = detect_player(before)
        if in_city and (player or not subjects or _NOT_A_VENUE.search(q)):
            # "drafted in Boston", "the Orlando bubble": not games there.
            continue
        if player and _OTHER_SEASON_WORDS.search(q):
            # "Butler averages at Miami in 2023-24": his team then is not read.
            continue
        own = _player_latest_team(player) if player else (subjects[0] if subjects else None)
        if own is None:
            # No subject ("most points at Boston"): left as it was.
            continue
        if team == own:
            venue = "at home"
        elif team in opponents:
            venue = "on the road"
        elif opponents:
            # A third team: not read.
            continue
        else:
            venue = f"on the road against the {q[start:end]}"
        q = f"{before} {venue}{q[end:]}"
    return q


def _other_team_clause(q: str) -> str:
    from nbatools.commands._matchup_utils import detect_player, detect_team_in_text

    # The first clause that names a team ("when they score 120 and the
    # Celtics score 110" names one in its second clause).
    m = next(
        (
            c
            for c in _OTHER_TEAM_CLAUSE.finditer(q)
            if detect_team_in_text(c.group("name")) or _LA_NAME.fullmatch(c.group("name"))
        ),
        None,
    )
    if not m:
        return q
    if m.group("lead") == "and" and not re.search(
        r"\b(?:when|where|while|whenever)\b", q[: m.start()]
    ):
        # Only a clause joined to an earlier "when ..." clause.
        return q
    if len(_teams_in_order(m.group("name"))) > 1:
        # "when Knicks and Celtics score 110": not one opponent.
        return q
    if re.search(r"\b(?:players?|opponents?|opposition)$", m.group("name")):
        # "when the Lakers' opponents score 110": the opponent's total.
        # "when a Celtics player scores 40": one player, not the team's total.
        return q
    other = detect_team_in_text(m.group("name")) or m.group("name")
    prefix = q[: m.start()]
    from nbatools.commands._parse_helpers import opponent_lists

    if any(other in teams for _, _, teams in opponent_lists(prefix)):
        # With several opponents, "the opponent" loses WHICH team's bound
        # this was. The existing scoped condition reader retains that owner.
        return q
    if not other or detect_player(prefix):
        return q
    ordered = _teams_in_order(prefix)
    if _LA_NAME.fullmatch(m.group("name")):
        # "Lakers record when they score 120 and LA makes 15 threes": LA is
        # the subject when the subject is the Lakers or the Clippers.
        if not ordered or ordered[0][2] not in ("LAL", "LAC"):
            return q
        other = ordered[0][2]
    if not ordered or any(_AT_LEAD.search(prefix[:start]) for start, _, _ in ordered):
        # "Lakers games at the Celtics" is not read as an opponent yet.
        return q
    if len(ordered) >= 2 and _TWO_TEAM_JOIN.match(prefix[ordered[0][1] : ordered[1][0]]):
        # "Lakers vs Celtics when the Celtics scored 120": two sides compared.
        return q
    subjects = [t for start, _, t in ordered if not _CLAUSE_OPPONENT_LEAD.search(prefix[:start])]
    opponents = [t for start, _, t in ordered if _CLAUSE_OPPONENT_LEAD.search(prefix[:start])]
    if not subjects or other in subjects[1:]:
        # "Lakers Celtics head to head when the Celtics scored 120".
        return q
    if other == subjects[0]:
        # "Celtics games against the Lakers when the Celtics scored 110": the
        # subject's own number ("they"; the name was read as the opponent).
        rest = f"{prefix}{m.group('lead')} they {m.group('verb')}{q[m.end() :]}"
        # "Lakers record (vs Celtics) when the Lakers score 120 and the Celtics
        # score 110": the subject's own clause; a later one may name the opponent.
        return _other_team_clause(rest)
    if opponents and other not in opponents:
        return q
    lead = "" if opponents else f"against the {m.group('name')} "
    clause = f"{m.group('lead')} the opponent {m.group('verb')}"
    return f"{prefix}{lead}{clause}{q[m.end() :]}"


# "vs teams that are over .500", "against teams with a losing record": the
# opponent bars "teams over / under .500" (the filter was dropped: 47-13).
_OPPONENT_RECORD_BAR = re.compile(
    r"\b(?P<lead>vs\.?|versus|against|facing|over)\s+(?:the\s+)?(?:teams|opponents)\s+"
    r"(?:(?:that|who|which)\s+(?:are|were|finished|have\s+been)\s+"
    r"(?:(?P<over>over|above)|under|below)\s+\.500"
    r"|with\s+(?:a\s+)?(?:(?P<winning>winning)|losing)\s+records?)\b"
)


# "facing the Celtics", "when facing winning teams": the opponent lead
# "against" (no filter was read: 47-13). "wins over winning teams": the same
# (it counted every win).
_FACING = re.compile(
    r"\b(?:when\s+|while\s+)?facing\b"
    # "facing elimination" is a series situation; "facing a deficit", "a back
    # to back", "double teams" are not opponents.
    r"(?!\s+(?:elimination|a\s+deficit|deficits?|a\s+back|back|double|zone|pressure|"
    r"adversity|a\s+must|must|a\s+\d|\d)\b)"
)
_WINS_OVER_QUALITY = re.compile(
    r"\b(wins?|victories|won|have|had|records?)\s+over\s+(?=(?:the\s+)?(?:winning|losing|playoff|non[\s-]playoff|"
    r"good|bad|top|best|contenders|teams?\s+(?:over|above|under|below|that|who|with)|opponents?)\b)"
)


_GAME_NOUN_AHEAD = r"(?=[\s-]+(?:games?|performances?|outings?)\b)"
_THRESHOLD_GAME_SPELLINGS = (
    # "most 30 points games", "players with 30+ points games": the event
    # reader knows "30 point games" (other plural stats already read).
    (
        # Not a list size ("top 5 points games", "best 3 points games").
        re.compile(
            r"(?<!\btop\s)(?<!\bbest\s)(?<!\bworst\s)(?<!\bhighest\s)(?<!\blowest\s)"
            r"(?<!\bbiggest\s)(?<!\bgreatest\s)(?<!\blast\s)(?<!\bfirst\s)(?<!\bpast\s)"
            r"(?<!\bnext\s)(?<!\brecent\s)"
            rf"\b(\d+\+?(?:\s+or\s+more)?)\s*-?\s*points{_GAME_NOUN_AHEAD}"
        ),
        r"\1 point",
    ),
    # "most 30 or more point games", "players with 5 or more three games": the
    # floor "30+" the event reader knows (it ranked points per game instead).
    (
        re.compile(
            r"\b(\d+)\s+or\s+more\s+(?=(?:points?|pts?|rebounds?|rebs?|assists?|asts?|steals?"
            r"|blocks?|threes?|3[\s-]?pointers?|three[\s-]?pointers?|turnovers?)"
            rf"{_GAME_NOUN_AHEAD})"
        ),
        r"\1+ ",
    ),
    # "30 pt game", "5 three pointer game": the spellings the threshold reader
    # knows ("30 point game", "5 three game"). Not the count in "top 5 three
    # pointer games".
    (re.compile(rf"\b(\d+\+?)\s*[- ]?\s*pt\b{_GAME_NOUN_AHEAD}"), r"\1 point"),
    (
        re.compile(
            r"(?<!\btop\s)(?<!\bbest\s)(?<!\bbiggest\s)(?<!\bhighest\s)(?<!\bgreatest\s)"
            rf"\b(\d+\+?)\s*[- ]?\s*(?:three|3)[- ]?pointers?\b{_GAME_NOUN_AHEAD}"
        ),
        r"\1 three",
    ),
    # "his last 30 point outing / performance" is a game.
    (
        re.compile(
            r"\b(\d+\+?\s*[- ]?\s*(?:points?|pts|rebounds?|assists?|steals?|blocks?|threes?|3s)"
            r"(?:\s+and\s+\d+\+?\s*[- ]?\s*[a-z]+)?)[\s-]+(?:performance|outing)(s?)\b"
        ),
        r"\1 game\2",
    ),
)


def _threshold_game_words(q: str) -> str:
    for pattern, replacement in _THRESHOLD_GAME_SPELLINGS:
        q = pattern.sub(replacement, q)
    return _stat_spellings(q)


_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
}  # fmt: skip
_RATE_AFTER = (
    r"(?:%|percent|percentage|pct|rate|shooting|shooters?|line|range|attempts?|attempted|"
    r"tries|makes?|made|field|shots?|missed|misses|missing|taken|fg%?|fga|fgm|ft%?)"
)
# Stat spellings the readers miss ("5 3-pointers", "10 free throws", "five
# threes" read no bound and answered every game; "5 3 point games" and "10
# 3-point attempts" read a 3-point floor). Each is rewritten to the form the
# readers know.
_STAT_SPELLINGS = (
    # "30-plus point games", "30 plus points", "who scored 30-plus": the floor
    # "30+" (the bound was dropped and every game listed). Only beside a stat
    # word or after "scored": not "3 plus times" (a count of games), "plus
    # minus", or "plus" joining two amounts ("30 plus 10 rebounds").
    (
        re.compile(
            r"(?<![\d.])\b(\d{1,3})\s*-?\s*plus\b"
            r"(?=\s*-?\s*(?:points?|pts?|rebounds?|rebs?|boards|assists?|asts?|dimes"
            r"|steals?|stls?|blocks?|blks?|threes?|3s|3[\s-]?pointers?|three[\s-]?pointers?"
            r"|turnovers?|tov|minutes|mins|made\s+threes|(?:triple|double)[\s-]doubles?)\b)"
        ),
        r"\1+",
    ),
    (re.compile(r"\b(scored\s+\d{1,3})\s*-?\s*plus\b"), r"\1+"),
    # "20 points plus 10 rebounds": "plus" between two stat amounts is "and"
    # (only the second amount was kept).
    (
        re.compile(
            r"\b(\d{1,3}\+?\s*-?\s*(?:points?|pts|rebounds?|rebs?|boards|assists?|asts?"
            r"|dimes|steals?|stls?|blocks?|blks?|threes|3s|three[\s-]?pointers|3[\s-]?pointers"
            r"|turnovers?))\s+plus\s+"
            r"(?=\d{1,3}\+?\s*-?\s*(?:points?|pts|rebounds?|rebs?|boards|assists?|asts?|dimes"
            r"|steals?|stls?|blocks?|blks?|threes|3s|three[\s-]?pointers|3[\s-]?pointers"
            r"|turnovers?)\b)"
        ),
        r"\1 and ",
    ),
    # "best three pointer games": the games ranked by threes (it became "best
    # three games").
    (
        re.compile(
            r"\b(top|best|biggest|highest|greatest)\s+(\d{1,2}\s+)?(?:3|three)[\s-]*pointer\s+games\b"
        ),
        r"\1 \2three point games",
    ),
    (re.compile(r"\b(free|field)-(throws?|goals?)\b"), r"\1 \2"),
    # "3pt fg%", "3pt fga", "3pt fgm": the three-point rate, attempts, makes.
    (
        re.compile(
            r"\b(?:3|three)[\s-]*(?:pt|point)\s+(?:fg\s*%|fg\s+pct|fg\s+percentage|field\s+goal\s+"
            r"(?:%|pct|percentage))"
        ),
        "3 point percentage",
    ),
    (re.compile(r"\b(?:3|three)[\s-]*(?:pt|point)\s+fga\b"), "three point attempts"),
    (re.compile(r"\b(?:3|three)[\s-]*(?:pt|point)\s+fgm\b"), "threes"),
    # Three-point attempts: "10 3-point attempts", "3pt attempts", "3pa".
    (
        re.compile(
            r"\b(?:3|three)(?:[\s-]*(?:pointers?|point(?:ers?)?)|-?pts?)\s+(?:attempts?|attempted|tries)\b"
        ),
        "three point attempts",
    ),
    # "5 3 point games", "5 three-point games": made threes, not a 3-point floor
    # ("top 3 three point games" is a count of games to list).
    (
        re.compile(
            r"(?<!\btop\s)(?<!\bbest\s)(?<!\bworst\s)(?<!\blowest\s)(?<!\bhighest\s)"
            r"(?<!\bbottom\s)(?<!\bfewest\s)(?<!\bleast\s)(?<!\bfirst\s)(?<!\blast\s)"
            r"(?<!\bbiggest\s)\b(\d+\+?)\s+(?:3|three)[\s-]*point\s+(?=games?\b)"
        ),
        r"\1 three ",
    ),
    # Made threes: "3-pointers", "three pointers", "3pt", "3 point shots"; one
    # is "a three".
    (
        re.compile(
            r"(?<!\btop\s)(?<!\blast\s)(?<!\bfirst\s)(?<!\bpast\s)(?<!\bbottom\s)"
            r"(?<!\bby\s)\b(?:(?:3|three)[\s-]*pointer(?P<plural>s)?|3-?pt|3-?ptrs?|three-?pt"
            r"|(?:3|three)[\s-]*point\s+(?:shots?|field\s+goals?|baskets?|buckets?))\b"
            rf"(?!\s*{_RATE_AFTER}\b)(?!\s*%)"
        ),
        lambda m: "three" if m.group(0).endswith("pointer") else "threes",
    ),
    # Bare "free throws" / "field goals" are makes ("10 free throws").
    (re.compile(rf"\bfree\s+throws\b(?!\s+{_RATE_AFTER}\b)(?!\s*%)"), "free throws made"),
    # Not "two point field goals" (no such column).
    (
        re.compile(rf"(?<!\bpoint\s)(?<!\bpt\s)\bfield\s+goals\b(?!\s+{_RATE_AFTER}\b)(?!\s*%)"),
        "field goals made",
    ),
)
# "five threes", "ten rebounds", "twenty-five points": the number in digits.
_NUMBER_BEFORE_STAT = re.compile(
    r"\b(?P<tens>twenty|thirty|forty|fifty|sixty)(?:[\s-]+(?P<unit>one|two|three|four|five|six|"
    r"seven|eight|nine))?\b(?=\s+(?:made\s+)?(?:points?|rebounds?|assists?|steals?|blocks?|"
    r"threes|3s|turnovers?|boards|dimes|free\s+throws|field\s+goals)\b)"
    r"|\b(?P<word>one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|"
    r"fifteen|sixteen|seventeen|eighteen|nineteen)\b"
    r"(?=\s+(?:made\s+)?(?:rebounds?|assists?|steals?|blocks?|threes|3s|turnovers?|boards|dimes|"
    r"free\s+throws|field\s+goals|points|point\s+(?:games?|performances?|outings?))\b)"
)


# A shooting rate the attempt qualifier would qualify.
_RATE_ASKED = re.compile(
    r"%|\bpercent(?:age)?s?\b|\bpct\b|\bshooting\b|\bshooters?\b|\befficien\w*|"
    r"\baccuracy\b|\befg\b|\bts\b|\bmin(?:imum)?\b|\bqualif\w*"
)


def _number_word(m: re.Match) -> str:
    if m.group("word") == "three" and re.match(r"\s+point\b", m.string[m.end() :]):
        # "three point games" is the three-point line, not a 3-point floor.
        return m.group(0)
    if m.group("word"):
        return str(_NUMBER_WORDS[m.group("word")])
    return str(_NUMBER_WORDS[m.group("tens")] + _NUMBER_WORDS.get(m.group("unit") or "", 0))


# "10 boards", "10 dimes", "3 swipes": the bound readers know "rebounds",
# "assists" and "steals" ("lebron 30 points and 10 boards" kept only the
# points).
_STAT_SLANG_AFTER_NUMBER = (
    (re.compile(r"\b(\d+\+?)\s*(?:boards?|rebs)\b"), r"\1 rebounds"),
    (re.compile(r"\b(\d+\+?)\s*dimes\b"), r"\1 assists"),
    (re.compile(r"\b(\d+\+?)\s*swipes\b"), r"\1 steals"),
)


# "conceded 120 points", "surrendered 50 rebounds": the opponent readers know
# "allowed" (these read as the team's own line).
_CONCEDE = re.compile(r"\b(?:conced(e|es|ed|ing)|surrender(|s|ed|ing))\b")
_CONCEDE_FORMS = {
    "e": "allow",
    "": "allow",
    "es": "allows",
    "s": "allows",
    "ed": "allowed",
    "ing": "allowing",
}


# "has curry made a three", "games with a made 3": at least one three (the
# condition was dropped). Not "a three point lead", "a 3 game streak" or "a
# three pointer percentage".
_A_THREE = re.compile(
    # Not "won / lost / beat ... with a three" (a game-winning shot).
    r"(?<!\bwon\s)(?<!\bwin\s)(?<!\bwins\s)(?<!\blost\s)(?<!\blose\s)(?<!\bbeat\s)(?<!\btied\s)"
    r"\b(made|make|makes|making|hit|hits|hitting|drain(?:ed|s|ing)?|with|had|has|have|having)"
    r"\s+(?:a|at\s+least\s+one|one)\s+(?:made\s+)?"
    r"(?:three|3)(?:[\s-]*pointer|[\s-]*pt(?:r|er)?)?"
    # Only where the phrase ends its clause: "a three block game", "a 3
    # seed", "a 3-1 lead", "a three-peat" and "a three guard lineup" are not
    # made threes.
    r"(?=\s*(?:$|[?,.!;]|(?:in(?!\s+\d+\s+games?\b)|this|last|since|vs\.?|versus|against|at|on(?!\s+\d)|during|from|before|"
    r"after|every|each|so|yet|lately|recently|today|tonight|yesterday|when|while|but|or\s+not)\b"
    r"|(?:19|20)\d{2}\b|and\s+\d+\+?\s+[a-z]))"
)


# A shot that decided a game ("beat the Celtics with a three", "a three for
# the win", "at the buzzer"): not "games with at least one three".
_DECIDING_SHOT = re.compile(
    r"\b(?:win|won|wins|winning|winner|beat|beats|tie|tied|ties|seal(?:ed|s)?|clinch\w*|"
    r"buzzer|game[\s-]?winn\w*|go[\s-]ahead|series|lead|overtime|ot)\b"
)
# Win/loss filters, not a deciding shot: "in home wins", "in a win", "vs
# winning teams", "with a winning record", "in a winning streak".
_RESULT_FILTERS = re.compile(
    # "in the clutch to win", "in overtime to win": "win" is a verb there.
    r"\b(?:in|during)\s+(?:a\s+|the\s+)?"
    r"(?:(?!(?:to|overtime|ot|clutch|time|game|corner|final|last|seconds?)\b)[a-z]+\s+){0,2}"
    r"(?<!\bto\s)(?:wins?|losses|loss)\b"
    r"|\bwinning\s+(?:records?|teams?|streaks?|seasons?|percentages?)\b"
)
_STREAK_WORDS_ANY = re.compile(r"\b(?:streaks?|straight|consecutive|in\s+a\s+row)\b")


def _stat_spellings(q: str) -> str:
    from nbatools.commands._parse_helpers import STREAK_SPECIAL_PATTERNS

    # The streak reader's own "made three" wordings keep their condition.
    if not (
        _STREAK_WORDS_ANY.search(q)
        and any(re.search(p, q) for p in STREAK_SPECIAL_PATTERNS["made_three"])
    ) and not _DECIDING_SHOT.search(_RESULT_FILTERS.sub(" ", q)):
        q = _A_THREE.sub(r"\1 1+ threes", q)
    q = _CONCEDE.sub(
        lambda m: _CONCEDE_FORMS[m.group(1) if m.group(1) is not None else m.group(2)], q
    )
    for pattern, replacement in _STAT_SPELLINGS:
        q = pattern.sub(replacement, q)
    q = _NUMBER_BEFORE_STAT.sub(_number_word, q)
    for pattern, replacement in _STAT_SLANG_AFTER_NUMBER:
        q = pattern.sub(replacement, q)
    return q


# "which teams are over .500 against the Celtics": each team's record against
# them (unread before), the head-to-head bar below.
_ARE_OVER_500_AGAINST = re.compile(
    r"\b(?:are|were|finished|have\s+been)\s+(?:(?P<over>over|above)|under|below)\s+\.500\s+"
    r"(?=(?:against|vs\.?|versus)\b)"
)


_VS_AHEAD = r"(?=\s+(?:against|vs\.?|versus)\b)"
_BETTER = r"(?:(?P<better>better|above|higher)|worse|below|lower)"
# ".500 or better against the Knicks", "a record over .500 against the
# Lakers", "a better than .500 record vs Boston": the head-to-head bars in
# the forms the reader below knows ("an or" read as a top-level OR).
_HEAD_TO_HEAD_SPELLINGS = (
    (
        re.compile(
            rf"\b(?:are|were|is|was|finished|have\s+been)\s+(?:at\s+)?\.500\s+or\s+{_BETTER}{_VS_AHEAD}"
        ),
        lambda m: f"have a record at {'least' if m.group('better') else 'most'} .500",
    ),
    (
        re.compile(
            r"\b(?P<lead>with|have|has|had)\s+an?\s+(?:record\s+of\s+)?(?:at\s+)?\.500\s+or\s+"
            rf"{_BETTER}(?:\s+record)?{_VS_AHEAD}"
        ),
        lambda m: f"{m.group('lead')} a record at {'least' if m.group('better') else 'most'} .500",
    ),
    (
        re.compile(rf"\bteams\s+(?:at\s+)?\.500\s+or\s+{_BETTER}{_VS_AHEAD}"),
        lambda m: f"teams with a record at {'least' if m.group('better') else 'most'} .500",
    ),
    (
        re.compile(
            r"\b(?P<lead>with|have|has|had)\s+an?\s+(?:record\s+(?:of\s+)?(?:(?P<over>over|above|"
            r"better\s+than)|under|below|worse\s+than)\s+\.500|(?:(?P<over2>better)|worse)\s+than\s+"
            rf"\.500\s+record){_VS_AHEAD}"
        ),
        lambda m: (
            f"{m.group('lead')} a "
            f"{'winning' if m.group('over') or m.group('over2') else 'losing'} record"
        ),
    ),
    # "against opponents over .500": the opponent bar's "teams" form.
    (
        re.compile(
            r"\b(?P<lead>against|vs\.?|versus|over|facing)\s+(?:the\s+)?opponents\s+"
            r"(?=(?:(?:that|who)\s+(?:are|were)\s+)?(?:over|above|under|below)\s+\.500|"
            r"with\s+(?:a\s+)?(?:winning|losing)\s+records?)"
        ),
        lambda m: f"{m.group('lead')} teams ",
    ),
    # "Lakers record over .500 teams".
    (
        re.compile(r"\b(records?)\s+(?:over|above)\s+\.500\s+teams?\b"),
        lambda m: f"{m.group(1)} against teams over .500",
    ),
)


# "scored 40 on the Lakers", "dropped 50 on Boston", "had 15 assists on the
# Knicks", "most points scored on the Lakers": "on" right after a scoring
# verb and its bar names the opponent. Left alone: "who on the Lakers scored
# 30", "LeBron on the Lakers", "40 point games on the Lakers", "who leads in
# scoring on the Lakers" (no bar), "has 2000 points on the Lakers" (a total
# with the team), "30 on the Lakers bench", and a question that already names
# an opponent ("lebron scored 30 on the lakers against the celtics").
# "went for 30", "hung 50" and "30 and 10" are not read as bars, so they
# are left alone too rather than answered without the bar.
_STAT_NOUN = (
    r"(?:points?|pts|rebounds?|rebs?|boards|assists?|asts?|dimes|threes?|3s|3-pointers?|"
    r"three[-\s]pointers?|steals?|stls?|blocks?|blks?)"
)
# "at least 30" / "over 30" are not kept as bars after "against", so they are
# left alone.
_NUMBER_BAR = r"\d+(?:\.\d+)?\+?(?:\s+or\s+more)?"
_NOUN_BAR = rf"{_NUMBER_BAR}\s+{_STAT_NOUN}"
_SCORED_ON_HEAD = (
    r"\b(?:(?:scor(?:ed|es|e|ing)|dropp(?:ed|ing)|drops?|put(?:s|ting)?\s+up)"
    rf"\s+(?:{_NOUN_BAR}(?:\s+and\s+{_NOUN_BAR})*|{_NUMBER_BAR})"
    # "most points scored on the Lakers"; a bare "points scored on" is left
    # alone ("average points scored on the Lakers" is not routed).
    r"|(?:most|fewest|least|highest|lowest)\s+points?\s+scored"
    rf"|(?:had|got|recorded)\s+{_NOUN_BAR}(?:\s+and\s+{_NOUN_BAR})*)"
)
_NAMES_AN_OPPONENT = re.compile(r"\b(?:against|vs\.?|versus)\b")
# "did anyone score 40 on the Lakers": the "anyone" form is not routed with
# "against" either, so it is left alone.
_ANYONE = re.compile(r"\b(?:anyone|anybody|someone|somebody)\b")


def _scored_on_team(q: str) -> str:
    if " on " not in q or _NAMES_AN_OPPONENT.search(q) or _ANYONE.search(q):
        return q
    from nbatools.commands._matchup_utils import detect_player
    from nbatools.commands.entity_resolution import TEAM_ALIASES

    aliases = "|".join(
        re.escape(a)
        for a in sorted(TEAM_ALIASES, key=len, reverse=True)
        # "scored 30 on was ..." is not Washington.
        if "'" not in a and len(a) > 2 and a not in {"was", "min", "den"}
    )

    def _against(m: re.Match) -> str:
        player = detect_player(q[: m.start()])
        if player and TEAM_ALIASES.get(m.group("team")) in _player_teams_ever(player):
            # "lebron scored 40 on the lakers": a team he has played for is
            # read as his team, as before ("luka scored 40 on the lakers" is
            # his Lakers games, not his Dallas games against them).
            return m.group(0)
        return f"{m.group('head')} against {m.group('the') or ''}{m.group('team')}"

    return re.sub(
        rf"(?P<head>{_SCORED_ON_HEAD})\s+on\s+(?P<the>the\s+)?(?P<team>{aliases})\b"
        r"(?!'?\s+(?:bench|roster|starters|team|reserves|lineup|squad|side)\b)",
        _against,
        q,
    )


# "who's leading the league in assists", "who is leading the nba in
# rebounds", "who was leading the league in scoring in 2019": the "leads"
# wording ("who leads the league in assists"). "the leading scorer /
# rebounder" is "the top" one. "who's leading the lakers in scoring" already
# reads, and "leading by 10" / "leading 3-1" are not boards.
_IS_LEADING = re.compile(
    r"(?:\b(?:is|was)|'s|(?<=\bwho)s)\s+(?:currently\s+)?leading\s+"
    r"(?=(?:the\s+(?:league|nba)\s+)?in\s+[a-z])"
)
# Only "the leading scorer": "Lakers leading scorer by month" is a split the
# routes cannot build and stays refused.
_LEADING_NOUN = re.compile(
    r"\bthe\s+leading\s+(?=(?:scorers?|rebounders?|passers?|shot\s+blockers?|"
    r"three[-\s]point\s+shooters?)\b)"
)


# "is lebron averaging 25 points this season", "is curry shooting 40 percent
# from three": a question about the season average, answered by the
# player's summary. These listed his games over the number.
_AVERAGING_STAT = (
    r"(?:over\s+|above\s+|under\s+|below\s+|at\s+least\s+|more\s+than\s+|less\s+than\s+)?"
    r"\d+(?:\.\d+)?(?:\s*(?:%|percent|pct))?"
    r"(?:\s+(?:points?|pts|rebounds?|boards|assists?|dimes|steals?|blocks?|threes?|3s"
    r"|ppg|rpg|apg|a\s+game|per\s+game))*"
    r"(?:\s+(?:from\s+(?:three|3|deep|the\s+field|the\s+line|the\s+free\s+throw\s+line)"
    r"|on\s+threes|from\s+3\s+point\s+range))?"
)
# "25 points and 8 assists", "25 points, 10 rebounds and 10 assists": every
# number is part of the question, never a game filter (a filter would
# average only the games over it).
_IS_AVERAGING = re.compile(
    r"^(?:is|are)\s+(?P<who>.+?)\s+(?:still\s+|currently\s+)?(?:averaging|shooting)\s+"
    + _AVERAGING_STAT
    + r"(?:(?:\s*,\s*|\s+)(?:and\s+)?"
    + _AVERAGING_STAT
    + r")*(?P<rest>.*)$"
)


def _is_averaging_words(q: str) -> str:
    m = _IS_AVERAGING.match(q.rstrip("?").strip())
    if m is None:
        return q
    who = m.group("who")
    # Only a named player or team ("are any players averaging 30" is a
    # league question; "the lakers bench" is a part of a team).
    from nbatools.commands.entity_resolution import resolve_player, resolve_team

    if re.search(r"\b(?:and|bench|starters|reserves|lineup)\b|&", who):
        # "are lebron and ad averaging 50 combined", "the lakers bench".
        return q
    if resolve_player(who).resolved is None and resolve_team(who).resolved is None:
        return q
    return f"{who} averages{m.group('rest')}"


# "lebron and luka last 5 games", "last 5 games lebron and luka", "lebron and
# luka stats this season": both
# players compared, as "compare lebron and luka last 5 games" does. These
# answered for LeBron alone, or refused.
_PAIR_SEASON = r"(?:this|last)\s+season|(?:in\s+)?\d{4}-\d{2}"
_PAIR_LAST_GAMES = (
    r"(?:in\s+)?(?:the(?:ir)?\s+)?last\s+\d+\s+games?(?:\s+(?:of\s+|in\s+)?(?:"
    + _PAIR_SEASON
    + r"))?"
)
_PAIR_SPAN = (
    r"(?:(?:stats|numbers|averages)\s+)?(?:"
    + _PAIR_LAST_GAMES
    + r"|"
    + _PAIR_SEASON
    + r")|stats|numbers|averages"
)
_PAIR_NAME = r"[a-z][a-z.'-]*(?:\s+[a-z][a-z.'-]*)?"
_PAIR_LAST_N = re.compile(
    r"^(?:(?P<a>" + _PAIR_NAME + r")\s+(?:and|&)\s+(?P<b>" + _PAIR_NAME + r")\s+"
    r"(?P<tail>" + _PAIR_SPAN + r")"
    r"|(?P<tail2>" + _PAIR_LAST_GAMES + r")\s+(?:for\s+)?"
    r"(?P<a2>" + _PAIR_NAME + r")\s+(?:and|&)\s+(?P<b2>" + _PAIR_NAME + r"))$"
)


def _pair_last_n_words(q: str) -> str:
    m = _PAIR_LAST_N.match(q.rstrip("?").strip())
    if m is None:
        return q
    a, b = (m.group("a"), m.group("b")) if m.group("a") else (m.group("a2"), m.group("b2"))
    tail = m.group("tail") or m.group("tail2")
    from nbatools.commands.entity_resolution import resolve_player

    if any(resolve_player(name).resolved is None for name in (a, b)):
        return q
    return f"compare {a} and {b} {tail}"


# Time-span wordings the date and season readers didn't know:
# "over the last year" / "past 12 months" is a rolling 365-day window, not
# last season (bare "last year" still is); "a year ago today" is that date;
# "since last season ended" is this season; "compare X to Y" compares both
# ("compare lebron to curry" answered for LeBron alone, "compare lebron
# 2023-24 to last season" summed every season in between).
_PAST_YEAR = re.compile(
    r"\b(?:over\s+|in\s+|during\s+|for\s+)?(?:the\s+)?(?:past|last)\s+"
    r"(?:12\s+months|twelve\s+months|365\s+days)\b"
    r"|\b(?:over\s+|in\s+|during\s+|for\s+)?the\s+(?:past|last)\s+year\b"
    r"|\b(?:over\s+|in\s+|during\s+|for\s+)?past\s+year\b"
)
_YEAR_AGO_TODAY = re.compile(
    r"\b(?:on\s+)?(?:(?:a|one)\s+year\s+ago\s+today|this\s+(?:day|date)\s+last\s+year"
    r"|today\s+(?:a|one)\s+year\s+ago)\b"
)
_SINCE_LAST_SEASON_ENDED = re.compile(
    r"\bsince\s+(?:the\s+end\s+of\s+last\s+season|last\s+season\s+ended)\b"
)
_COMPARE_TO = re.compile(r"^(?P<head>compare\s+.+?)\s+(?:to|with)\s+(?P<rest>(?!date\b).+)$")
_ROLLING_DAY_COUNT = re.compile(
    r"\b(?:last|past)\s+(?:(?P<count>-?\d+)|(?P<tens>twenty|thirty|forty|fifty|sixty)"
    r"(?:[\s-]+(?P<unit>one|two|three|four|five|six|seven|eight|nine))?"
    rf"|(?P<word>{'|'.join(_NUMBER_WORDS)}))\s+days?\b"
)


def _time_span_words(q: str) -> str:
    q = _PAST_YEAR.sub("last 365 days", q)
    q = _ROLLING_DAY_COUNT.sub(
        lambda match: f"last {match['count'] or _number_word(match)} days", q
    )
    if _YEAR_AGO_TODAY.search(q):
        day = (pd.Timestamp(current_query_date()) - pd.DateOffset(years=1)).date()
        q = _YEAR_AGO_TODAY.sub(f"on {day:%B} {day.day} {day.year}".lower(), q)
    q = _SINCE_LAST_SEASON_ENDED.sub("this season", q)
    if (
        (m := _COMPARE_TO.match(q))
        # "compare X and Y head to head" already names both sides, and "from
        # january to march" is a span, not a second side.
        and not re.search(r"\b(?:and|vs\.?|versus)\b", m.group("head"))
        and not re.search(r"\bhead$", m.group("head"))
        and not re.search(r"\bfrom\s+\S+(?:\s+\S+)?$", m.group("head"))
    ):
        q = f"{m.group('head')} and {m.group('rest')}"
    return q


# "most points in nba history", "most 3s in a season in league history", "in
# the history of the nba": all time, as "ever" reads. These were refused
# ("history" was left over). A team's history ("in lakers history") is not.
_IN_NBA_HISTORY = re.compile(
    r"\bin\s+(?:(?:all\s+of\s+)?(?:the\s+)?(?:nba|league)\s+history"
    r"|(?:all\s+of\s+)?history|the\s+history\s+of\s+the\s+(?:nba|league))\b"
)


# "closest lakers celtics games", "lakers celtics games", "closest games between
# the lakers and celtics": the first team's games against the second, as
# "lakers closest games against the celtics" reads. Only the second team was
# kept. "lakers vs celtics" keeps its own reading.
_TEAM_PAIR_BETWEEN = re.compile(r"\bbetween\s+(?:the\s+)?(\w+)\s+and\s+(?:the\s+)?(\w+)\b")
_TEAM_PAIR_ADJACENT = re.compile(r"(\w+)\s+(\w+)(\s+games\b)?")
_TEAM_PAIR_HISTORY = re.compile(
    r"\b(?:playoffs?|postseason|series|finals|history|matchups?|rivalry|h2h)\b"
    r"|\bhead\s+to\s+head\b"
)
_CLOSEST_TEAM_GAMES = re.compile(
    r"\b(closest|tightest|most\s+competitive|narrowest)\s+(?:the\s+)?(\w+)\s+games\b"
)


def _team_pair_words(q: str) -> str:
    from nbatools.commands.entity_resolution import TEAM_ALIASES

    if _TEAM_PAIR_HISTORY.search(q):
        # "heat knicks playoff history" already reads as their matchup.
        return q

    def pair(a: str, b: str) -> bool:
        # Nicknames only: "was" and "nyk" are also aliases.
        return (
            len(a) > 3
            and len(b) > 3
            and a in TEAM_ALIASES
            and b in TEAM_ALIASES
            and TEAM_ALIASES[a] != TEAM_ALIASES[b]
        )

    m = _TEAM_PAIR_BETWEEN.search(q)
    if m and pair(m.group(1), m.group(2)):
        q = f"{q[: m.start()]}{m.group(1)} against the {m.group(2)}{q[m.end() :]}"
    else:
        # Every word start, so "closest lakers celtics" tries "lakers celtics".
        for word in re.finditer(r"\b\w", q):
            if re.search(r"\bvs?\.?\s+$", q[: word.start()]):
                continue
            m = _TEAM_PAIR_ADJACENT.match(q, word.start())
            if m and pair(m.group(1), m.group(2)):
                games = " games" if m.group(3) else ""
                q = f"{q[: m.start()]}{m.group(1)}{games} against the {m.group(2)}{q[m.end() :]}"
                break
    m = _CLOSEST_TEAM_GAMES.search(q)
    if m and m.group(2) in TEAM_ALIASES:
        q = f"{q[: m.start()]}{m.group(2)} {m.group(1)} games{q[m.end() :]}"
    return q


# "most points in lakers history", "most 3s in warriors franchise history": the
# team's players over every season served, as "by a lakers player ever"
# reads (it answered this season's team games). A team's own record, wins,
# seasons or titles are left as they are.
_IN_TEAM_HISTORY = re.compile(
    r"\bin\s+(?:the\s+)?(?P<team>[a-z0-9.]+(?:\s+(?!franchise\b)[a-z0-9.]+)?)\s+"
    r"(?:franchise\s+)?history\b"
)
_TEAM_OWN_HISTORY = re.compile(
    r"\b(?:wins?|loss(?:es)?|records?|seasons?|titles?|championships?|rings?|streaks?|"
    r"teams?|playoffs?|finals|by\s+an?\b)"
)


def _team_history_words(q: str) -> str:
    m = _IN_TEAM_HISTORY.search(q)
    if not m or _TEAM_OWN_HISTORY.search(q):
        return q
    from nbatools.commands.entity_resolution import TEAM_ALIASES

    team = m.group("team")
    if team not in TEAM_ALIASES:
        return q
    return f"{q[: m.start()]}by a {team} player ever{q[m.end() :]}"


# "greatest scoring season", "best passing season ever": the ranked player
# seasons, as "best scoring season" and "best assist season" read (these were
# not understood).
_SEASON_RANK_WORDS = re.compile(
    r"\b(?P<rank>greatest|best|top)\s+(?P<n>\d{1,2}\s+)?(?:(?P<pass>passing|playmaking)|"
    r"(?P<stat>scoring|rebounding|assist|blocking|shot[\s-]blocking))\s+(?P<s>seasons?)\b"
)


def _season_rank_words(q: str) -> str:
    def repl(m: re.Match) -> str:
        rank = "best" if m.group("rank") == "greatest" else m.group("rank")
        stat = "assist" if m.group("pass") else m.group("stat")
        return f"{rank} {m.group('n') or ''}{stat} {m.group('s')}"

    return _SEASON_RANK_WORDS.sub(repl, q)


def _history_words(q: str) -> str:
    return _season_rank_words(_team_pair_words(_team_history_words(_IN_NBA_HISTORY.sub("ever", q))))


# "lebron stats when he plays the celtics", "curry numbers when playing
# against boston": his games against that team, as "against the celtics"
# reads (a summary). These listed the games.
_WHEN_HE_PLAYS = re.compile(
    r"\b(?:when|whenever)\s+(?:(?:he|she|they)\s+(?:plays?|faces?|goes\s+up\s+against)"
    r"|playing|facing)\s+(?:against\s+|vs\.?\s+)?"
    r"(?!(?:at|on|in|well|badly|with|without|for|home|away|on\s+the\s+road|minutes|starters?"
    r"|off|bench|back|games?|tonight|today|elimination|a\s+must|alongside|next\s+to|together|each\s+other)\b)(?=(?:the\s+)?[a-z])"
)


def _when_he_plays_words(q: str) -> str:
    return _WHEN_HE_PLAYS.sub("against ", q)


def _leading_words(q: str) -> str:
    q = _IS_LEADING.sub(lambda m: " leads ", q)
    return _LEADING_NOUN.sub("the top ", q)


# "who eliminated the celtics in 2023", "who knocked out the lakers last
# season", "when were the celtics eliminated in 2023": the team's playoff
# series that year, whose answer names the series it lost ("lost to the
# Miami Heat 3-4 in the conference finals"). These listed the team's
# regular-season games.
_WHO_ELIMINATED = re.compile(
    r"^(?:who|which\s+team|what\s+team)\s+(?:eliminated|knocked\s+out|ousted|bounced)\s+"
    r"(?P<rest>.+)$"
)
_WHEN_ELIMINATED = re.compile(
    r"^(?:when|where|how)\s+(?:were|was|did)\s+(?P<team>.+?)\s+(?:get\s+)?"
    r"(?:eliminated|knocked\s+out|ousted|bounced)\b(?P<rest>.*)$"
)


# "who knocked the nuggets out", "what round were the nuggets eliminated",
# "what round did the nuggets lose in": the same question (these listed the
# team's regular-season games).
_WHO_KNOCKED_OUT = re.compile(
    r"^(?:who|which\s+team|what\s+team)\s+(?:knocked|bounced)\s+(?P<team>.+?)\s+out\b"
    r"(?P<rest>.*)$"
)
_WHAT_ROUND_ELIMINATED = re.compile(
    r"^(?:what|which)\s+round\s+(?:were|was|did)\s+(?P<team>.+?)\s+(?:get\s+)?"
    r"(?:eliminated|knocked\s+out|ousted|bounced|lose|lost)(?:\s+in)?\b(?P<rest>.*)$"
)
# A year, season or span named: "in 2024", "last year", "ever", "since 2010".
_ELIMINATION_WHEN = re.compile(
    r"\b\d{4}\b|\b(?:this|last|previous)\s+(?:year|season|postseason|playoffs?)\b|"
    r"\b(?:ever|all[\s-]time|history|since|times|most|how\s+many)\b"
)


def _eliminated_words(q: str) -> str:
    m = (
        _WHO_ELIMINATED.match(q)
        or _WHEN_ELIMINATED.match(q)
        or _WHO_KNOCKED_OUT.match(q)
        or _WHAT_ROUND_ELIMINATED.match(q)
    )
    if not m:
        return q
    team = m.group("team") if "team" in m.groupdict() else ""
    rest = m.group("rest")
    if not _ELIMINATION_WHEN.search(f"{team} {rest}"):
        # "who eliminated the nuggets": their latest playoffs, not every
        # series they ever lost.
        from nbatools.commands._seasons import default_end_season

        rest = f"{rest} {default_end_season('Playoffs')}"
    return f"{team} {rest} playoff series".strip()


# "who scored 30 the most times", "who has scored 30 for the lakers the most
# often", "who on the lakers has scored 30 the most": the "most 30 point
# games" board ("who has the most 30 point games for the lakers").
_SCORED_MOST_TIMES = re.compile(
    r"\b(?:has\s+|have\s+)?(?:scored|dropped|had|put\s+up)\s+(?P<n>\d+)\+?(?:\s+(?:points?|pts))?"
    r"(?P<mid>(?:\s+(?:for|from|with)\s+(?:the\s+)?[a-z.' ]+?)?)"
    r"\s+the\s+most(?:\s+(?:times|often|games))?\b"
)


def _scored_most_times(q: str) -> str:
    return _SCORED_MOST_TIMES.sub(
        lambda m: f"has the most {m.group('n')} point games{m.group('mid')}", q
    )


def _canonicalize_opponent_record_bars(q: str) -> str:
    for pattern, replacement in _HEAD_TO_HEAD_SPELLINGS:
        q = pattern.sub(replacement, q)
    q = _ARE_OVER_500_AGAINST.sub(
        lambda m: f"have a {'winning' if m.group('over') else 'losing'} record ", q
    )
    q = _FACING.sub("against", q)
    q = _scored_on_team(q)
    q = _WINS_OVER_QUALITY.sub(r"\1 against ", q)
    return _OPPONENT_RECORD_BAR.sub(
        lambda m: (
            f"{m.group('lead')} teams "
            + ("over" if m.group("over") or m.group("winning") else "under")
            + " .500"
        ),
        q,
    )


# A named season span ("from 2023-24 to 2025-26", "over the last 2 seasons"):
# the parse applies it, so the scope checks below read it as one scope.
_SEASON_SPAN = re.compile(
    r"\b(?:from|between)\s+\d{4}(?:-\d{2})?\s+(?:to|and|through)\s+\d{4}(?:-\d{2})?\b"
    r"|\b(?:(?:over|in|during)\s+)?(?:the\s+)?(?:last|past)\s+\d+\s+seasons\b"
)
# "how many teams that are .500 or better have the Lakers beaten": the beat
# board does not take a bar on the listed teams (it counted 60 games).
_BAR_TEAMS_BEATEN = re.compile(
    r"^(?:how\s+many|which|what)\s+(?:winning\s+teams|losing\s+teams|teams\s+(?:over|under|"
    r"above|below)\s+\.500|teams\s+\.500\s+or\s+worse|teams\s+(?:that|who)\b.*?\.500)"
)


# What may follow "how many teams did the Lakers play": a season, a span,
# dates, home/road or the playoffs. "played for", "twice", "when LeBron scored
# 30" or "in games with ..." are other questions; they refuse.
_OPPONENT_COUNT_SCOPE = re.compile(
    r"^(?:\s+(?:against|in|the|at|home|on|road|away|this|last|season|seasons|year|years|since|"
    r"playoffs|postseason|regular|after|all|star|break|ever|so|far|of|january|february|march|"
    r"april|may|june|july|october|november|december|\d{4}(?:-\d{2})?|\d{4}s))*\s*\??$"
)
# A player's "how many teams did he play" is ambiguous (for or against);
# "faced" or "against" says it.
_OPPONENT_COUNT_PLAYER_VERB = re.compile(r"^(?:face|faced)$")


_YEARLESS_WINDOW = re.compile(
    r"\b(?:january|february|march|april|may|june|july|august|september|october|november|"
    r"december|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)(?!\w)"
    # "Mar. 3, 2025", "Jan. 2025", "March 2025": the window names its year.
    r"(?!\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+(?:19|20)\d{2})(?!\.?\s*,?\s*(?:19|20)\d{2})"
    r"|\ball[\s-]star\s+break\b"
)


_MONTH_NAME = (
    r"(?:january|february|march|april|may|june|july|august|september|october|november|"
    r"december|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)"
)
_TWO_MONTHS = re.compile(
    rf"(?<!between\s){_MONTH_NAME}\s+(?:19|20)\d{{2}}\s+and\s+(?:in\s+)?{_MONTH_NAME}\s+"
    r"(?:19|20)\d{2}\b"
)


def _dates_over_seasons(parsed: dict) -> bool:
    """ "in March from 2023-24 to 2025-26": the date window is read in one
    season only, so a multi-season span with dates is not applied."""
    start, end = parsed.get("start_season"), parsed.get("end_season")
    if not (start and end and start != end):
        return False
    if not _YEARLESS_WINDOW.search(parsed.get("normalized_query") or ""):
        # "since January 2025", "from March 2024 to March 2026": the window
        # names its year, so it is one window, not one per season.
        return False
    from nbatools.commands._date_utils import _season_for_date

    def season_of(day: str) -> str:
        stamp = pd.Timestamp(day)
        return _season_for_date(stamp.year, stamp.month)

    # One window across the span ("since January 2025") is applied as is;
    # a month repeated in each season starts after the first or ends before
    # the last.
    first, last = parsed.get("start_date"), parsed.get("end_date")
    # "before March in the last 3 seasons": a yearless end alone is one cut
    # per season, not one window across them.
    return bool(
        (first and season_of(first) > start)
        or (last and season_of(last) < end)
        # "since 2022 through March 1" is one window from the named start.
        or (
            last and not first and not re.search(r"\bsince\b", parsed.get("normalized_query") or "")
        )
    )


def _opponent_count_supported(match: re.Match) -> bool:
    from nbatools.commands._matchup_utils import detect_team_in_text

    rest = _SEASON_SPAN.sub(" ", match.group("rest"))
    if not _OPPONENT_COUNT_SCOPE.match(rest):
        return False
    if detect_team_in_text(match.group("team")):
        return True
    return bool(
        _OPPONENT_COUNT_PLAYER_VERB.match(match.group("verb")) or re.match(r"\s+against\b", rest)
    )


def _build_parse_state(query: str) -> dict:
    availability_condition_query = normalize_text(query)
    opponents_counted = _HOW_MANY_OPPONENTS.match(normalize_text(query))
    opponent_count_unsupported = bool(
        opponents_counted and not _opponent_count_supported(opponents_counted)
    )
    if opponents_counted:
        query = (
            f"how many games did {opponents_counted.group('team')} play"
            f"{opponents_counted.group('rest')}"
        )
    from nbatools.commands._date_utils import _MONTH_PUNCT_YEAR

    q = canonicalize_ranked_stat_games(
        _canonicalize_opponent_record_bars(
            _scored_most_times(
                _leading_words(
                    _yes_no_last_words(
                        _eliminated_words(
                            _threshold_game_words(
                                _is_averaging_words(
                                    _pair_last_n_words(
                                        _when_he_plays_words(
                                            _history_words(
                                                _time_span_words(
                                                    _MONTH_PUNCT_YEAR.sub(
                                                        r"\1 \2", normalize_text(query)
                                                    )
                                                )
                                            )
                                        )
                                    )
                                )
                            )
                        )
                    )
                )
            )
        )
    )
    q = canonicalize_sample_phrases(
        _results_against_subject_first(_other_team_clause(_at_team(_over_team(_team_singular(q)))))
    )
    calendar_day = literal_query_day(q)
    point_differential = bool(_POINT_DIFFERENTIAL.search(q))
    # "scoring margin", "point diff": the readers know "point differential"
    # (team-season boards included).
    q = _POINT_DIFFERENTIAL_SYNONYMS.sub("point differential", q)
    q, opponent_record_list = _who_beat(q)
    q = _BEAT_VERB.sub("won against", q)
    q = _LOSE_TO.sub("lost against", q)
    # "teams that played the Celtics" asks for a group, not a game: only the
    # verb right after the group words is left as it is.
    q = _PLAYED_TEAM.sub(
        lambda m: (
            m.group(0)
            if _PLAYED_BY_GROUP.search(q[max(0, m.start() - 40) : m.end(1)])
            else f"{m.group(1)} against "
        ),
        q,
    )
    q = _SHORT_YEAR.sub(_expand_short_year, q)
    q = _BUBBLE_SEASON.sub("2019-20 season", q)
    q = _SPACED_SEASON.sub(_expand_spaced_season, q)
    q = _BARE_SHORT_SEASON.sub(_expand_bare_short_season, q)
    from nbatools.commands._parse_helpers import rewrite_seasons_ago

    q = rewrite_seasons_ago(q)
    if not _STAT_BAND.search(q):
        q = _BARE_DECADE.sub(lambda m: f"the {19 if int(m.group(1)) >= 5 else 20}{m.group(1)}0s", q)
    if _THIS_DECADE.search(q):
        # "this decade": the decade the current season starts in.
        start = int(default_season_for_context("Regular Season")[:4]) // 10 * 10
        q = _THIS_DECADE.sub(f"in the {start}s", q)
    if not re.search(r"\bplayers?\b|\bcoach(?:es)?\b", q):
        # "which player won the most games" is not a team record.
        q = _WON_MOST_GAMES.sub(lambda m: f"had the {m.group(2)} {_WON_LOST[m.group(1)]}", q)
    if not re.search(r"\bcome\s*backs?\b|\bcame\s+back\b|\bcomebacks?\b", q):
        q = _WON_IT_ALL.sub(r"\1 the title", q)
    if not re.search(r"\bgames?\b|\bmvp\b", q):
        # "who won the finals in game 7" keeps the round and the game.
        q = _WHO_WON_THE_FINALS.sub(r"who won the \1title", q)
    q = _ROUND_SINGLE_GAME.sub(r"\1 game in the \2", q)
    if not re.search(
        r"\bper\s+game\b|\baverages?\b|\bavg\b|\bppg\b|\b(?:fewest|lowest|least)\b", q
    ):
        # Averages and "fewest" stay on the season board over those games.
        q = _SITUATION_SINGLE_GAME.sub(r"in a game in \2 games", q)
    if _TITLE_WORD.search(q):
        # "who won the title last year": a title belongs to one season, so the
        # year reads as that season instead of falling back to every season.
        q = _TITLE_RELATIVE_YEAR.sub(r"\1 season", q)
    from nbatools.commands._compound_event_authorization import availability_status_subject_view

    reason_clause = requested_scalar_absence(q)
    count_clause = next((m for rx in _MISSED_SHAPES if (m := rx.match(q))), None)
    reported_reason_spans = (
        [(reason_clause.start, reason_clause.end)]
        if reason_clause and reason_clause.reported_reason
        else [(count_clause.start("who"), count_clause.end("verb"))]
        if count_clause and count_clause.group("verb") in {"rest", "rested"}
        else []
    )
    subject_q, status_condition_spans = availability_status_subject_view(
        q, preserved_spans=reported_reason_spans
    )
    season_type = detect_season_type(q)

    # -- Historical span detection (must run before single-season extraction) --
    start_season, end_season = extract_season_range(q, season_type)
    if start_season and end_season:
        from nbatools.commands._seasons import default_end_season, season_to_int

        # "from 2020 to 2030": the span ends with the latest season played. A
        # span that starts after it is left alone, so it finds no games rather
        # than quietly answering for the latest season.
        latest = default_end_season(season_type)
        if season_to_int(start_season) <= season_to_int(latest) < season_to_int(end_season):
            end_season = latest
    # "2019-2020" is one season written out, not a span.
    written_out_season = start_season if start_season and start_season == end_season else None
    if written_out_season:
        start_season = end_season = None
    career_intent = False

    if not (start_season and end_season):
        decade_start, decade_end = extract_decade_season_range(q)
        if decade_start and decade_end:
            start_season, end_season = decade_start, decade_end

    if not (start_season and end_season):
        # Try "since SEASON/YEAR"
        since_season = extract_since_season(q)
        if since_season:
            from nbatools.commands._seasons import default_end_season

            start_season = since_season
            end_season = default_end_season(season_type)

    if (
        start_season
        and end_season
        and (season_span_ends_on_literal_day(q) or season_span_ends_in_current_season(q))
    ):
        end_season = _seasons.season_for_date(_seasons.today())

    if not (start_season and end_season):
        # Try "last N seasons"
        last_n_seasons = extract_last_n_seasons(q)
        if last_n_seasons:
            from nbatools.commands._seasons import resolve_last_n_seasons

            start_season, end_season = resolve_last_n_seasons(last_n_seasons, season_type)

    if not (start_season and end_season):
        # Try "career" / "all-time" / "ever" when no season is named
        if detect_career_intent(q) or (_EVER_WORDS.search(q) and not _NAMED_SEASON_WORDS.search(q)):
            from nbatools.commands._seasons import resolve_career

            career_intent = True
            start_season, end_season = resolve_career(season_type)

    # "this season vs last season", "2023-24 vs 2024-25", "in 2016 and
    # 2020": each named season, split one row per season.
    season_list = None
    if (
        not (start_season and end_season)
        and SEASON_LIST_READING.get()
        and not _SEASON_LIST_OTHER_READING.search(q)
    ):
        season_list = extract_season_list(q, season_type)
        if season_list:
            start_season, end_season = season_list[0], season_list[-1]

    explicit_relative_season = False
    bare_year_season = None
    bare_year_span = False
    season = None
    if not (start_season and end_season):
        season = extract_season(q) or written_out_season
        if season is None:
            season = extract_relative_season(q, season_type)
            explicit_relative_season = season is not None
        if season is None and calendar_day is not None:
            season = _seasons.season_for_date(pd.Timestamp(calendar_day).date())
        if season is None:
            # An explicit "<month> <year>" or ISO date pins the season as well as the date
            # window. This has to run before the default_season_for_context
            # fallbacks below, or the season stays on the current one while the
            # date window points at a year that season never covers.
            first_date_season, last_date_season = seasons_for_explicit_dates(q)
            if first_date_season and explicit_date_is_open_ended(q):
                from nbatools.commands._seasons import default_end_season

                last_date_season = max(last_date_season, default_end_season(season_type))
            if first_date_season != last_date_season:
                start_season, end_season = first_date_season, last_date_season
            else:
                season = first_date_season
        if season is None and not (start_season and end_season):
            bare_pair = extract_bare_year_pair(q)
            if bare_pair is not None:
                start_season, end_season = bare_pair
                bare_year_span = True
        if season is None and not (start_season and end_season):
            bare_year = extract_bare_year_season(q)
            if bare_year is not None:
                bare_year_season = bare_year
                season = bare_year[1]

    stretch_request = detect_stretch_query(q)
    q_stat = q
    if stretch_request and (metric_span := stretch_request.get("metric_span")):
        # A named shooting-rate metric is not a game-level scoring bound.
        # Keep the original query for window, subject and clause ownership;
        # only the consumed metric span is excluded from threshold detection.
        start, end = metric_span
        q_stat = q[:start] + " " * (end - start) + q[end:]
    min_attempts = extract_min_attempts(q)
    # Metric and threshold detection skip the attempt qualifier: "minimum 150
    # three point attempts" qualifies the ranking, it does not name its metric.
    q_metric = text_without_min_attempts(q_stat)
    stat = (
        stretch_request["stretch_metric"]
        if stretch_request and stretch_request.get("metric_span")
        else detect_stat(q_metric)
    )
    if (
        min_attempts
        and min_attempts.get("attempt_stat")
        and not (stat and stat.endswith("_pct"))
        and not _RATE_ASKED.search(q)
    ):
        # "Curry games with 10 free throw attempts": with no rate asked, the
        # attempts are the stat itself (the bound was dropped).
        min_attempts = None
        q_metric = q_stat
        stat = detect_stat(q_stat)
    last_n = extract_last_n(q)
    min_games = extract_min_games(q)
    top_n = extract_top_n(q)
    split_type = detect_split_type(q)
    season_split_blocked = False
    if season_list:
        # A second split ("home vs away this season vs last season") or a
        # last-N window (the last N of which season?) has no season split.
        season_split_blocked = split_type is not None or last_n is not None
        split_type = "season"
    leaderboard_intent = wants_leaderboard(q)
    team_leaderboard_intent = wants_team_leaderboard(q)
    window_size = stretch_request["window_size"] if stretch_request else None
    stretch_metric = stretch_request["stretch_metric"] if stretch_request else None
    window_defaulted = bool(stretch_request and stretch_request.get("window_defaulted"))
    stretch_worst = bool(stretch_request and stretch_request.get("worst"))
    stretch_player_group = stretch_request.get("player_group") if stretch_request else None
    stretch_opponent_description = (
        stretch_request.get("opponent_description") if stretch_request else None
    )
    team_rolling_stretch_boundary = detect_team_rolling_stretch_boundary(q)
    team_stretch_request = detect_team_stretch_request(q)
    if team_stretch_request is not None:
        team_stretch_request.update(_named_team_pairs(q))
        # "Lakers vs Celtics best stretch vs playoff teams": the pair parse skips
        # opponent quality, so read it here for the vs path to honor or refuse.
        team_stretch_request["opponent_quality"] = detect_opponent_quality(q)
    stretch_names_players = bool(stretch_request and re.search(r"\b(?:players?|who)\b", q))
    rookie_leaderboard_boundary = detect_rookie_leaderboard_boundary(q)
    sophomore_leaderboard_boundary = detect_sophomore_leaderboard_boundary(q)
    team_leader_stat = detect_team_leader_stat(q)
    subjective_best_player = detect_subjective_best_player(q)
    multi_player_aggregate = detect_multi_player_aggregate(q)
    role_leaderboard_boundary = detect_role_leaderboard_boundary(q)
    team_bench_scoring_boundary = detect_team_bench_scoring_boundary(q)
    award_query_boundary = detect_award_query_boundary(q)
    championship_count_boundary = detect_championship_count_boundary(q)
    schedule_lookup_boundary = detect_schedule_lookup_boundary(q)
    opponent_conference = detect_opponent_conference(q)
    opponent_conference_boundary = opponent_conference is not None
    opponent_conference_geography_boundary = detect_opponent_conference_geography_boundary(q)
    opponent_division = detect_opponent_division(q)
    opponent_division_boundary = detect_opponent_division_boundary(q)
    if opponent_division_boundary:
        opponent_conference = None
        opponent_conference_boundary = False
    if (
        stretch_request
        and top_n == window_size
        and window_size is not None
        and re.search(rf"\b(?:best|top|worst)\s+{window_size}\s*(?:-\s*|\s+)games?\b", q)
    ):
        top_n = None

    # Fallback: if no STAT_ALIASES hit but leaderboard intent is present,
    # promote a leaderboard-only alias (e.g. "scoring", "scorers") into the
    # `stat` slot so question/search/shorthand forms produce identical states.
    if stat is None and leaderboard_intent:
        stat = detect_player_leaderboard_stat(q_metric)
    if stat is None and team_leaderboard_intent:
        stat = detect_team_leaderboard_stat(q_metric)
    occurrence_event = extract_occurrence_event(q) or players_with_counted_event(q)
    compound_occurrence_conditions = extract_compound_occurrence_event(q)
    occurrence_leaderboard_intent = wants_occurrence_leaderboard(q)
    position_filter = extract_position_filter(q)
    head_to_head = detect_head_to_head(q)
    streak_request = extract_streak_request(q)
    team_streak_request = extract_team_streak_request(q)
    season_high_intent = detect_season_high_intent(q)
    top_team_game_intent = _wants_top_team_games(q)
    distinct_player_count = detect_distinct_player_count(q)
    distinct_team_count = detect_distinct_team_count(q)

    # -- Playoff history / era-bucket intent detection --
    by_decade_intent = detect_by_decade_intent(q)
    playoff_appearance_intent = detect_playoff_appearance_intent(q)
    playoff_history_intent = detect_playoff_history_intent(q)
    playoff_round_filter = detect_playoff_round_filter(q)
    by_round_intent = detect_by_round_intent(q)
    if playoff_round_filter and season_type != "Playoffs":
        from nbatools.commands._seasons import default_end_season

        regular_default_end = default_end_season(season_type)
        season_type = "Playoffs"
        if start_season and end_season == regular_default_end:
            end_season = default_end_season("Playoffs")
    # "Celtics record in game 7s": a playoff series situation filters playoff
    # games, every season since 1996-97 unless a season is named.
    series_situation = detect_series_situation(q)
    series_comeback = detect_series_comeback(q)
    series_situation_career = False
    if (series_situation or series_comeback) and season_type != "Playoffs":
        from nbatools.commands._seasons import default_end_season

        regular_default_end = default_end_season(season_type)
        season_type = "Playoffs"
        if start_season and end_season == regular_default_end:
            end_season = default_end_season("Playoffs")
    if (
        (series_situation or series_comeback)
        and not (season or start_season or end_season)
        and not explicit_relative_season
        and not re.search(
            r"\b(?:this|current|last|previous)\s+(?:season|year|postseason|playoffs)\b", q
        )
    ):
        from nbatools.commands._seasons import resolve_career

        start_season, end_season = resolve_career("Playoffs")
        series_situation_career = True
    # "LeBron stats in the Finals": a round with no span named covers every
    # playoff season, as a series situation does.
    playoff_round_unnamed_span = bool(
        playoff_round_filter
        and not (season or start_season or end_season)
        and not explicit_relative_season
        and not re.search(
            r"\b(?:this|current|last|previous)\s+(?:season|year|postseason|playoffs)\b", q
        )
    )
    historical_route_intent = bool(
        by_decade_intent
        or playoff_appearance_intent
        or playoff_history_intent
        or playoff_round_filter
        or by_round_intent
    )

    threshold_conditions = merge_opponent_points_allowed_conditions(
        extract_threshold_conditions(q_metric),
        extract_opponent_points_allowed_conditions(q),
    )

    # "between 20 and 30 points and 5 assists": the threshold scan reads only
    # operator-led conditions, so a plain "5 assists" in the same list was
    # dropped and summaries counted the first condition alone.
    threshold_conditions = _complete_threshold_conditions(
        threshold_conditions, compound_occurrence_conditions
    )

    extra_conditions = []
    stat_context_only = False
    if threshold_conditions:
        primary = threshold_conditions[0]
        stat = primary["stat"]
        min_value = primary["min_value"]
        max_value = primary["max_value"]
        extra_conditions = threshold_conditions[1:]
    else:
        if stat is None and last_n is not None:
            stat_context = detect_player_summary_stat_context(q)
            if stat_context is not None:
                stat = stat_context
                stat_context_only = True
        min_value = extract_min_value(q_metric, stat)
        max_value = None

    # Stat resolution confidence: "confident" when a recognized alias was
    # matched, "none" when no stat was detected.
    stat_resolution = resolve_stat(stat)
    stat_resolution_confidence = stat_resolution.confidence

    if last_n is None and wants_recent_form(q):
        last_n = 10

    summary_intent = wants_summary(q)
    finder_intent = wants_finder(q)
    count_intent = wants_count(q)
    record_intent = detect_record_intent(q)
    range_intent = bool(start_season and end_season)
    split_intent = wants_split_summary(q)

    season_defaulted = False
    if season is None and start_season is None and end_season is None:
        if (
            last_n is not None
            or split_intent
            or summary_intent
            or stat is not None
            or min_value is not None
            or max_value is not None
            or leaderboard_intent
            or team_leaderboard_intent
            or record_intent
            or window_size is not None
        ) and not historical_route_intent:
            season = default_season_for_context(season_type)
            season_defaulted = True

    from nbatools.commands._player_comparison_scope import read_shared_comparison

    comparison_scope = read_shared_comparison(subject_q)
    player_a, player_b = extract_player_comparison(subject_q)
    if comparison_scope:
        player_a, player_b = comparison_scope["players"] or [None, None]
        if not comparison_scope["unsupported"] and comparison_scope["conditions"]:
            threshold_conditions = comparison_scope["conditions"]
            primary = threshold_conditions[0]
            stat, min_value, max_value = (
                primary["stat"],
                primary["min_value"],
                primary["max_value"],
            )
            extra_conditions = threshold_conditions[1:]
    bare_player_vs_player = False
    if player_a and player_b:
        bare_a, bare_b = detect_bare_player_vs_player_query(q)
        bare_player_vs_player = bool(bare_a == player_a and bare_b == player_b)
    team_a, team_b = (None, None)

    if not (player_a and player_b):
        team_a, team_b = extract_team_comparison(subject_q)
        if not (team_a and team_b):
            team_a, team_b = extract_adjacent_playoff_team_comparison(subject_q)

    player = None
    entity_ambiguity: dict | None = None
    if not (player_a and player_b) and comparison_scope is None:
        player_result = detect_player_resolved(
            _mask_opponent_group_phrase(subject_q, opponent_conference, opponent_division)
        )
        if player_result.is_confident:
            player = player_result.resolved
        elif player_result.is_ambiguous:
            entity_ambiguity = {
                "type": "player",
                "input": q,
                "candidates": player_result.candidates,
                "source": player_result.source,
            }

    opponent = None
    opponent_quality = None
    opponent_player = None
    q_without_opponent = subject_q
    team = None
    on_off_request = detect_on_off(q)
    lineup_request = detect_lineup_query(q)
    lineup_members = on_off_request["lineup_members"] if on_off_request else []
    presence_state = on_off_request["presence_state"] if on_off_request else None
    if not lineup_members and lineup_request:
        lineup_members = lineup_request["lineup_members"]
    unit_size = lineup_request["unit_size"] if lineup_request else None
    minute_minimum = lineup_request["minute_minimum"] if lineup_request else None
    lineup_query_mode = lineup_request["route"] if lineup_request else None
    with_player = None
    without_player = None
    without_player_reason = None
    unresolved_with_player = None
    unresolved_without_player = None
    mixed_availability = None
    mixed_availability_requested = None

    team_resolution_confidence = "none"

    if team_a and team_b:
        # "compare the Lakers and Warriors vs winning teams", "Lakers and
        # Warriors last 10 games vs the Celtics": a third team is the opponent.
        opponent_quality = detect_opponent_quality(q)
        opponent = _third_team_opponent(q, team_a, team_b)
    if not (team_a and team_b):
        opponent, q_without_opponent = detect_opponent(subject_q)

        # If no team opponent found via "vs", check if "vs" targets a player
        if opponent is None and not (player_a and player_b):
            opp_player, q_cleaned = detect_opponent_player(subject_q)
            if opp_player:
                opponent_player = opp_player
                q_without_opponent = q_cleaned

        if opponent is None and opponent_player is None:
            opponent_quality = detect_opponent_quality(q)

        if not (player_a and player_b):
            team_result = detect_team_resolved(q_without_opponent)
            if team_result.is_confident:
                team = team_result.resolved
                team_resolution_confidence = "confident"
            else:
                team_resolution_confidence = team_result.confidence

    if comparison_scope and comparison_scope["team"]:
        team = comparison_scope["team"]
        team_resolution_confidence = "confident"

    # Detect game-absence only when the query is not an on/off-court request.
    if on_off_request is None:
        from nbatools.commands._participation_observations import resolve_observed_name
        from nbatools.commands._seasons import resolve_seasons

        observed_condition = False
        condition_names = {}

        def resolve_condition_name(phrase):
            nonlocal observed_condition
            if phrase not in condition_names:
                seasons = season_list or (
                    resolve_seasons(season, start_season, end_season)
                    if season or (start_season and end_season)
                    else [default_season_for_context(season_type)]
                )
                condition_names[phrase] = resolve_observed_name(phrase, seasons, season_type)
            observed = condition_names[phrase]
            if observed.confidence != "none":
                observed_condition = True
                return observed.resolved if observed.is_confident else None
            return detect_player(phrase)

        presence_q = subject_q
        if comparison_scope and not comparison_scope["unsupported"]:
            start, end = comparison_scope["subject_span"]
            # The WITH joining two comparison operands is not an availability
            # predicate. Only this fully consumed subject span is masked.
            presence_q = subject_q[:start] + " " * (end - start) + subject_q[end:]
        raw_pair = requested_availability_pair(presence_q)
        raw_scalar = requested_scalar_absence(presence_q) if not raw_pair else None
        if raw_scalar:
            without_player_reason = raw_scalar.reported_reason
        presence_remainder = raw_scalar.mask_clause(presence_q) if raw_scalar else presence_q
        with_player, q_without_presence = detect_with_player(
            presence_remainder, resolve_name=resolve_condition_name
        )
        if raw_pair:
            # Preserve the complete requested list before scalar resolution.
            with_player = without_player = None
            q_without_presence = q_without_absence = raw_pair.mask_clause(presence_q)
        elif raw_scalar:
            q_without_absence = raw_scalar.mask_clause(presence_q)
            # The condition cannot become the primary subject. Resolve bare
            # surnames in the remaining subject's existing teammate context.
            primary = detect_player_resolved(q_without_absence)
            player = primary.resolved if primary.is_confident else None
            candidate = resolve_condition_name(raw_scalar.players)
            without_player = (
                candidate
                if candidate and exact_condition_name(raw_scalar.players, candidate)
                else None
            )
        else:
            without_player, q_without_absence = detect_without_player(
                presence_q, resolve_name=resolve_condition_name
            )
            if without_player is None and (team or player):
                # Keep the existing absence reader's whole clause and tail
                # guards when an actor needs teammate context to resolve.
                def resolve_absent_teammate(phrase):
                    name = resolve_teammate(
                        phrase,
                        team=team,
                        player=player,
                        season=season,
                        start_season=start_season,
                        end_season=end_season,
                        season_type=season_type,
                    )
                    return name if name and exact_condition_name(phrase, name) else None

                without_player, q_without_absence = detect_without_player(
                    presence_q, resolve_name=resolve_absent_teammate
                )
        unresolved_with_player = (
            raw_pair.players
            if raw_pair and raw_pair.mode == "with"
            else (
                detect_unresolved_availability_player(
                    q_without_presence if with_player else presence_remainder,
                    mode="with",
                    resolve_name=resolve_condition_name,
                )
            )
        )
        unresolved_without_player = (
            raw_pair.players
            if raw_pair and raw_pair.mode == "without"
            else raw_scalar.players
            if raw_scalar and without_player is None
            else (
                detect_unresolved_availability_player(
                    presence_q, mode="without", resolve_name=resolve_condition_name
                )
                if without_player is None
                else None
            )
        )
        if raw_scalar:
            # A complete scalar clause cannot erase a separate absence
            # request. The current scalar consumer has no second slot; keep
            # that requested name visible to the unresolved-clause guard.
            extra_absence = detect_without_player(
                presence_remainder, resolve_name=resolve_condition_name
            )[0] or detect_unresolved_availability_player(
                presence_remainder, mode="without", resolve_name=resolve_condition_name
            )
            if extra_absence:
                unresolved_without_player = raw_scalar.players + " and " + extra_absence
        if with_player and (not player or player.upper() == with_player.upper()):
            player_without_presence = detect_player_resolved(q_without_presence)
            if player_without_presence.is_confident:
                player = player_without_presence.resolved
        if without_player and (not player or player.upper() == without_player.upper()):
            player_without_absence = detect_player_resolved(q_without_absence)
            if player_without_absence.is_confident:
                player = player_without_absence.resolved
        if observed_condition and (with_player or without_player):
            # Initial subject detection can see an unrelated indexed surname
            # inside a source-only condition. Re-read only the actual subject.
            primary_q = raw_scalar.mask_clause(presence_q) if raw_scalar else presence_q
            _, primary_q = detect_with_player(primary_q, resolve_name=resolve_condition_name)
            _, primary_q = detect_without_player(primary_q, resolve_name=resolve_condition_name)
            primary = detect_player_resolved(primary_q)
            player = primary.resolved if primary.is_confident else None
            entity_ambiguity = (
                dict(type="player", input=q, candidates=primary.candidates, source=primary.source)
                if primary.is_ambiguous
                else None
            )
        if bool(unresolved_with_player) != bool(unresolved_without_player):
            # "Lakers record without Davis": the one Davis on the team.
            teammate = resolve_teammate(
                unresolved_with_player or unresolved_without_player,
                team=team,
                player=player,
                season=season,
                start_season=start_season,
                end_season=end_season,
                season_type=season_type,
            )
            if teammate and unresolved_with_player and not with_player:
                with_player, unresolved_with_player = teammate, None
            elif teammate and unresolved_without_player and not without_player:
                without_player, unresolved_without_player = teammate, None
        trailing = re.search(
            r"\bwith\s+\d[^,]*?\s+(?:and|with)\s+([a-z][a-z'\-]+)(?=\s*$|[?.!,;:]|\s+(?:this|last|since"
            r"|in|vs\.?|versus|against|at|on|from|during)\b)",
            (raw_pair or raw_scalar).mask_clause(q) if raw_pair or raw_scalar else q,
        )
        if trailing and not with_player and (team or player):
            # "LeBron games with 30 points and Davis": the bound, then the teammate.
            teammate = resolve_teammate(
                trailing.group(1),
                team=team,
                player=player,
                season=season,
                start_season=start_season,
                end_season=end_season,
                season_type=season_type,
            )
            if teammate:
                with_player = teammate

        if re.search(r"\b(?:with|without|w/o)\b", presence_q) and " and " in presence_q:
            pair = availability_pair(
                presence_q,
                team=team,
                player=player,
                season=season,
                start_season=start_season,
                end_season=end_season,
                season_type=season_type,
                season_list=season_list,
            )
            if pair:
                with_player = pair.players if pair.mode == "with" else None
                without_player = pair.players if pair.mode == "without" else None
                unresolved_with_player = unresolved_without_player = None
                # A leading two-player condition must not own the summary.
                primary = detect_player_resolved(pair.mask_clause(presence_q))
                player = primary.resolved if primary.is_confident else None
                entity_ambiguity = (
                    dict(
                        type="player", input=q, candidates=primary.candidates, source=primary.source
                    )
                    if primary.is_ambiguous
                    else None
                )

        mixed_availability_requested = requested_mixed_availability(presence_q)
        if mixed_availability_requested:
            resolved_clauses = []
            for clause in mixed_availability_requested.clauses:
                name = resolve_condition_name(clause.players)
                if not name or not exact_condition_name(clause.players, name):
                    name = resolve_teammate(
                        clause.players,
                        team=team,
                        player=None,
                        season=season,
                        start_season=start_season,
                        end_season=end_season,
                        season_type=season_type,
                    )
                if clause.mode == "without":
                    without_player_reason = clause.reported_reason
                if clause.mode == "with":
                    with_player, unresolved_with_player = name, None if name else clause.players
                else:
                    without_player, unresolved_without_player = (
                        name,
                        None if name else clause.players,
                    )
                if name:
                    resolved_clauses.append(clause._replace(players=name))
            primary = detect_player_resolved(mixed_availability_requested.mask_clause(presence_q))
            player = primary.resolved if primary.is_confident else None
            entity_ambiguity = (
                dict(type="player", input=q, candidates=primary.candidates, source=primary.source)
                if primary.is_ambiguous
                else None
            )
            if len(resolved_clauses) == 2 and with_player != without_player:
                mixed_availability = AvailabilityConjunction(tuple(resolved_clauses))

    if (
        team_streak_request
        and team_streak_request.get("special_condition") in ("wins", "losses")
        and _HOW_MANY_WON_IN_A_ROW.search(q)
        and not re.search(r"\bstreaks?\b|\bteams?\b", q)
        and (player or not team)
    ):
        # "how many games in a row has LeBron won" is not a team's run, and
        # "how many in a row have they won" names no team; neither is read
        # as every team's streak.
        team_streak_request = None
    wins_only, losses_only = detect_wins_losses(q)
    if team_streak_request and team_streak_request.get("special_condition") in ("wins", "losses"):
        # "how many teams won 8 straight": the outcome is the streak itself.
        wins_only = losses_only = False
    if (
        re.search(r"\bseries\b", q)
        and not re.search(r"\bgames?\b", q)
        and (
            re.search(r"\b(?:playoffs?|postseason)\b", q)
            # "LeBron series wins", "how many series has he won": only
            # playoff series have results.
            or re.search(
                r"\bseries\s+(?:wins?|won|losses|lost|records?)\b|\bhow\s+many\s+series\b"
                r"|\b(?:won|lost)\s+(?:a\s+|\d+\s+)?series\b",
                q,
            )
        )
    ):
        # "how many playoff series have the Lakers won": series won and lost
        # come from the playoff history, not a filter to winning games.
        wins_only = losses_only = False
    if (
        re.search(_RANKED_WINS_LOSSES, q)
        or re.search(_WHICH_DECADE_RECORD, q)
        or _DECADE_SUPERLATIVE.search(q)
    ):
        # "most wins in a single season", "most wins over a 10 game stretch",
        # "which decade did the Lakers win the most": wins are the ranked
        # stat, not a filter to won games.
        wins_only = losses_only = False

    if (
        team
        and not player
        and _PLAYOFF_RUN.search(q)
        and stat is None
        and min_value is None
        and max_value is None
        and not _PLAYOFF_RUN_LIST.search(q)
    ):
        record_intent = True

    # If without_player is the same as the detected player, clear player so the
    # query routes to the team path (e.g., "Lakers record without LeBron")
    if without_player and player and without_player.upper() == player.upper():
        player = None

    if (
        team
        and _team_record_availability_intent(
            record_intent=record_intent,
            wins_only=wins_only,
            stat=stat,
            min_value=min_value,
            max_value=max_value,
            occurrence_event=occurrence_event,
        )
        and with_player
        and player
        and with_player.upper() == player.upper()
    ):
        player = None
    elif (
        team
        and with_player
        and player
        and with_player.upper() == player.upper()
        and _bare_team_with_player(q, stat, min_value, max_value, occurrence_event)
    ):
        # "Bucks with Giannis this season" asks for the team's record.
        player = None
        record_intent = True

    if (
        streak_request
        and with_player
        and player
        and not team
        and with_player.upper() == player.upper()
    ):
        # "streaks of 5 straight games with a three does Curry have": the
        # "with" phrase is the streak condition, not Curry as his own teammate.
        with_player = None

    if team == "MIN" and re.search(r"\bmin(?:imum)?\s+\d+", q):
        team = None
        team_resolution_confidence = "none"
    if team == "WAS" and (re.search(r"\bwas\s+out\b", q) or _was_team_alias_is_auxiliary(query, q)):
        team = None
        team_resolution_confidence = "none"

    role = detect_role(q) if any([player, player_a, player_b]) else None

    home_only, away_only = detect_home_away(q)
    clutch = detect_clutch(q)
    back_to_back = detect_back_to_back(q)
    rest_days = detect_rest_days(q)
    one_possession = detect_one_possession(q)
    nationally_televised = detect_nationally_televised(q)
    quarter = detect_quarter(q)
    half = detect_half(q)

    if season is None and start_season is None and end_season is None:
        if (
            any(
                [
                    player,
                    team,
                    opponent,
                    player_a,
                    player_b,
                    team_a,
                    team_b,
                ]
            )
            and not historical_route_intent
        ):
            season = default_season_for_context(season_type)
            season_defaulted = True

    if (
        season_defaulted
        and player
        and not (team or player_a or player_b or team_a or team_b)
        and last_n is None
        and _PLAYER_BEST_GAME.search(q)
        and not _NAMED_SEASON_WORDS.search(q)
        and not re.search(
            r"\b(?:seasons?|since|last\s+\d+|rookie|sophomore|and|with|so\s+far|of\s+the\s+year)\b",
            q,
        )
    ):
        # "Kobe highest scoring game", "LeBron most points in a game": his
        # best game of all, like "career high", not this season's.
        from nbatools.commands._seasons import resolve_career

        season, season_defaulted, career_intent = None, False, True
        start_season, end_season = resolve_career(season_type)

    # Calendar windows use the request day. Named month expressions can
    # still use the served cutoff for month-to-date and season context.
    anchor_date = None
    fuzzy_window = uses_fuzzy_date_term(q)
    rolling_days = fuzzy_window and not re.search(r"\bthis\s+month\b", q)
    if season and calendar_day is None and not names_current_season(q) and not rolling_days:
        ct = compute_current_through(season, season_type or "Regular Season")
        if ct is not None:
            ct_ts = pd.Timestamp(ct)
            if ct_ts < current_query_date():
                anchor_date = ct_ts

    start_date, end_date = extract_date_range(q, season, anchor_date=anchor_date)
    # A month or date with no year and no season named that would start in
    # the future is its most recent one: "since January" in December is this
    # past January, not next.
    if (
        season_defaulted
        and season
        and start_date
        and not names_current_season(q)
        and start_date > (anchor_date or current_query_date()).date().isoformat()
    ):
        start_date, end_date = extract_date_range(q, None, anchor_date=anchor_date)
        reread_season = season
    else:
        reread_season = None
    if start_date and reread_season:
        from datetime import date

        first_season = _seasons.season_for_date(date.fromisoformat(start_date))
        last_season = (
            _seasons.season_for_date(date.fromisoformat(end_date))
            if end_date
            else max(season, first_season)
        )
        if (first_season, last_season) != (season, season):
            if first_season == last_season:
                season = first_season
            else:
                season, start_season, end_season = None, first_season, last_season
    # A window that crosses a season boundary reads both seasons: "last 365
    # days" in December held only this season's games.
    if (
        (calendar_day is not None or fuzzy_window)
        and start_date
        and end_date
        and start_date < end_date
        and season
    ):
        from datetime import date

        first_season = _seasons.season_for_date(date.fromisoformat(start_date))
        last_season = _seasons.season_for_date(date.fromisoformat(end_date))
        if first_season != last_season and not explicit_relative_season and not extract_season(q):
            season, start_season, end_season = None, first_season, last_season
    if comparison_scope and not comparison_scope["unsupported"]:
        sample_start, sample_end = extract_date_range(
            comparison_scope["sample_text"], season, anchor_date=anchor_date
        )
        comparison_scope["sample"].update(start_date=sample_start, end_date=sample_end)
    fuzzy_date_window = bool(calendar_day is None and rolling_days and (start_date or end_date))
    stretch_display_mode = _stretch_display_mode(q, player)

    explicit_single_season = extract_season(q)
    explicit_range_start, explicit_range_end = extract_season_range(q, season_type)

    if player and team_streak_request and team_streak_request.get("team_condition_only"):
        # A bare stat condition is a team streak only without a player subject.
        team_streak_request = None
    if (
        (streak_request or team_streak_request)
        # "this season" / "last season" name a season too.
        and not explicit_relative_season
        and not names_current_season(q)
        and not career_intent
        # "Lakers win streak in 2024" names its season.
        and bare_year_season is None
        and not bare_year_span
        and explicit_single_season is None
        and explicit_range_start is None
        and explicit_range_end is None
        # "since 2024", "in the 2010s", "last 5 seasons" name a span too.
        and not (start_season and end_season)
        and start_date is None
        and end_date is None
    ):
        pre_streak_scope = (season, start_season, end_season)
        default_end = default_season_for_context(season_type)
        end_year = int(default_end.split("-")[0])
        start_year = end_year - 2
        season = None
        start_season = f"{start_year}-{str(start_year + 1)[-2:]}"
        end_season = default_end
        streak_default_window = True
    else:
        streak_default_window = False
        pre_streak_scope = None

    # "best month", "best 3 point shooting month", "which month did he score
    # the most": a ranked month split. The wording's stat ("scoring", "3 point
    # shooting") is the ranking; otherwise an unbounded stat the question names
    # is, and a stat that only filters the games ("in 30 point games") is not.
    month_rank = detect_month_rank(q) if split_type == "month" else None
    shooting = _month_shooting_stat(q) if split_type == "month" else None
    if shooting and not threshold_conditions:
        # "Curry 3 point shooting by month": the shooting rate, and its "3" is
        # not a points bound. A bound elsewhere ("in 30 point games") keeps
        # its own stat.
        start, end = shooting[1]
        if min_value is None or extract_min_value(q[:start] + q[end:], stat) is None:
            stat, min_value = shooting[0], None
    month_stat = shooting[0] if shooting and shooting[0] != stat else None
    if month_rank:
        if month_rank["span"] and not threshold_conditions:
            start, end = month_rank["span"]
            min_value = extract_min_value(q[:start] + q[end:], stat)
        bounded = bool(min_value is not None or max_value is not None or threshold_conditions)
        rank_stat = month_rank["stat"]
        if rank_stat and not bounded:
            stat = rank_stat
        elif month_rank.get("needs_stat"):
            # "which month did he have the most 30 point games" counts the
            # qualifying games; "which month did they win the most" the wins.
            if bounded:
                rank_stat = "games"
            elif stat:
                rank_stat = stat
                if stat in _MONTH_TOTAL_STATS and not re.search(
                    r"\b(?:average|averaged|averages|avg|per\s+game|ppg|rpg|apg)\b", q
                ):
                    # "which month did he score the most points": the month's
                    # total, not its per-game average.
                    rank_stat = f"{stat}_sum"
            elif re.search(r"\b(?:win|wins|won)\b", q):
                rank_stat = "wins"
            elif re.search(r"\b(?:lose|losses|lost)\b", q):
                rank_stat = "losses"
        elif not rank_stat and stat and not bounded:
            rank_stat = stat
        if (month_rank.get("needs_stat") and rank_stat is None) or (
            # Months with none of the games are not in the split, so "fewest"
            # cannot be read off it.
            rank_stat == "games" and month_rank["order"] == "asc"
        ):
            month_rank = None
            split_type = None
        else:
            if rank_stat in ("wins", "losses"):
                # "which month did they win the most": every game counts, the
                # wins are the ranking, not a filter.
                wins_only = losses_only = False
            month_rank = {"order": month_rank["order"], "stat": rank_stat}

    month_split_blocked = split_type in ("month", "season") and (
        _month_split_blocked(
            q, player=player, team=team, comparison=bool(player_a or player_b or team_a or team_b)
        )
        or (split_type == "season" and season_split_blocked)
    )

    return {
        "normalized_query": q,
        "availability_condition_query": availability_condition_query,
        "status_condition_spans": status_condition_spans,
        "reported_reason_spans": reported_reason_spans,
        "requested_availability_status": unsupported_availability_status(
            {"normalized_query": q, "reported_reason_spans": reported_reason_spans}
        ),
        "requested_on_off": on_off_request,
        "month_rank": month_rank,
        "month_stat": month_stat,
        "month_split_blocked": month_split_blocked,
        "point_differential": point_differential,
        "opponent_record_list": opponent_record_list,
        "season": season,
        "start_season": start_season,
        "end_season": end_season,
        "explicit_relative_season": explicit_relative_season,
        "season_defaulted": season_defaulted and not names_current_season(q),
        "start_date": start_date,
        "end_date": end_date,
        "season_type": season_type,
        "stat": stat,
        "player": player,
        "player_a": player_a,
        "player_b": player_b,
        "bare_player_vs_player": bare_player_vs_player,
        "player_comparison_scope": comparison_scope,
        "team": team,
        "team_a": team_a,
        "team_b": team_b,
        "opponent": opponent,
        "opponent_quality": opponent_quality,
        "lineup_members": lineup_members,
        "presence_state": presence_state,
        "unit_size": unit_size,
        "minute_minimum": minute_minimum,
        "lineup_query_mode": lineup_query_mode,
        "window_size": window_size,
        "window_defaulted": window_defaulted,
        "bare_year_season": bare_year_season,
        "series_situation": series_situation,
        "series_comeback": series_comeback,
        "series_situation_career": series_situation_career,
        "single_season_intent": bool(_SINGLE_SEASON.search(q) or _STAT_SEASON_RANKED.search(q)),
        "playoff_round_unnamed_span": playoff_round_unnamed_span,
        "stretch_worst": stretch_worst,
        "stretch_player_group": stretch_player_group,
        "stretch_opponent_description": stretch_opponent_description,
        "stretch_metric": stretch_metric,
        "stretch_display_mode": stretch_display_mode,
        "team_rolling_stretch_boundary": team_rolling_stretch_boundary,
        "team_stretch_request": team_stretch_request,
        "stretch_names_players": stretch_names_players,
        "rookie_leaderboard_boundary": rookie_leaderboard_boundary,
        "sophomore_leaderboard_boundary": sophomore_leaderboard_boundary,
        # Only meaningful for a team-scoped leader; a league-wide "top scorers"
        # query carries no team and must stay equivalent to "points leaders".
        "team_leader_stat": team_leader_stat if team else None,
        "subjective_best_player": subjective_best_player,
        "multi_player_aggregate": multi_player_aggregate,
        "role_leaderboard_boundary": role_leaderboard_boundary,
        "team_bench_scoring_boundary": team_bench_scoring_boundary,
        "award_query_boundary": award_query_boundary,
        "championship_count_boundary": championship_count_boundary,
        "schedule_lookup_boundary": schedule_lookup_boundary,
        "fuzzy_date_window": fuzzy_date_window,
        "opponent_conference": opponent_conference,
        "opponent_conference_boundary": opponent_conference_boundary,
        "opponent_conference_geography_boundary": opponent_conference_geography_boundary,
        "opponent_division": opponent_division,
        "opponent_division_boundary": opponent_division_boundary,
        "min_value": min_value,
        "max_value": max_value,
        "last_n": last_n,
        "last_n_scope": detect_last_n_scope(q, threshold_conditions) if last_n else None,
        "min_games": min_games,
        "min_attempts": min_attempts,
        "top_n": top_n,
        "game_top_n": extract_top_n_games(q),
        "split_type": split_type,
        "season_list": season_list,
        "home_only": home_only,
        "away_only": away_only,
        "wins_only": wins_only,
        "losses_only": losses_only,
        "clutch": clutch,
        "back_to_back": back_to_back,
        "rest_days": rest_days,
        "one_possession": one_possession,
        "nationally_televised": nationally_televised,
        "role": role,
        "quarter": quarter,
        "half": half,
        "summary_intent": summary_intent,
        "finder_intent": finder_intent,
        "count_intent": count_intent
        or bool(opponent_record_list and opponent_record_list.get("count")),
        # "how many teams did LeBron score 30 against": his distinct opponents.
        "distinct_opponent_count": bool(opponents_counted)
        or bool(
            distinct_team_count
            and player
            and not opponent
            and _AGAINST_TAIL.search(_SEASON_SPAN.sub(" ", q))
        ),
        "opponent_count_unsupported": opponent_count_unsupported
        # A player's team count is only his opponents ("... against").
        or bool(
            distinct_team_count
            and player
            and not opponents_counted
            and not opponent
            and not _AGAINST_TAIL.search(_SEASON_SPAN.sub(" ", q))
        ),
        "record_intent": record_intent,
        "range_intent": range_intent,
        "career_intent": career_intent,
        "split_intent": split_intent,
        "leaderboard_intent": leaderboard_intent,
        "team_leaderboard_intent": team_leaderboard_intent,
        "occurrence_event": occurrence_event,
        "compound_occurrence_conditions": compound_occurrence_conditions,
        "occurrence_leaderboard_intent": occurrence_leaderboard_intent,
        "position_filter": position_filter,
        "head_to_head": head_to_head,
        "streak_request": streak_request,
        "team_streak_request": team_streak_request,
        "streak_default_window": streak_default_window,
        "pre_streak_scope": pre_streak_scope,
        "season_high_intent": season_high_intent,
        "top_team_game_intent": top_team_game_intent,
        "distinct_player_count": distinct_player_count,
        # "how many teams have the Lakers beaten" counts the listed teams.
        "distinct_team_count": distinct_team_count
        or bool(opponent_record_list and opponent_record_list.get("count")),
        "team_count_unsupported": bool(
            opponent_record_list and opponent_record_list.get("unsupported")
        )
        or bool(_BAR_TEAMS_BEATEN.match(q) and _BEAT_OR_LOSE.search(q)),
        "opponent_player": opponent_player,
        "with_player": with_player,
        "without_player": without_player,
        "without_player_reason": without_player_reason,
        "unresolved_with_player": unresolved_with_player,
        "unresolved_without_player": unresolved_without_player,
        "mixed_availability": mixed_availability,
        "mixed_availability_requested": mixed_availability_requested,
        "entity_ambiguity": entity_ambiguity,
        "team_resolution_confidence": team_resolution_confidence,
        "stat_resolution_confidence": stat_resolution_confidence,
        "stat_context_only": stat_context_only,
        "by_decade_intent": by_decade_intent,
        "playoff_appearance_intent": playoff_appearance_intent,
        "playoff_history_intent": playoff_history_intent
        or bool(team and not player and not player_a and detect_how_did_playoffs(q)),
        "playoff_round_filter": playoff_round_filter,
        "by_round_intent": by_round_intent,
        "threshold_conditions": [
            {
                "stat": c["stat"],
                "min_value": c["min_value"],
                "max_value": c["max_value"],
                "text": c["text"],
            }
            for c in threshold_conditions
        ],
        "extra_conditions": [
            {
                "stat": c["stat"],
                "min_value": c["min_value"],
                "max_value": c["max_value"],
                "text": c["text"],
            }
            for c in extra_conditions
        ],
    }


def _complete_threshold_conditions(
    threshold_conditions: list[dict], compound_conditions: list[dict] | None
) -> list[dict]:
    """Add list conditions the operator-led threshold scan missed."""
    compound = list(compound_conditions or [])
    # With no operator-led conditions at all, routes already read the list.
    if not threshold_conditions or len(compound) <= len(threshold_conditions):
        return threshold_conditions
    by_stat = {c["stat"]: c for c in threshold_conditions}
    if not set(by_stat) <= {c.get("stat") for c in compound}:
        return threshold_conditions
    completed = []
    for cond in compound:
        existing = by_stat.get(cond.get("stat"))
        if existing is not None:
            completed.append(existing)
            continue
        completed.append(
            {
                "stat": cond["stat"],
                "min_value": cond.get("min_value"),
                "max_value": cond.get("max_value"),
                "text": cond.get("text") or cond["stat"],
            }
        )
    return completed


def _same_bounds(a: dict, b: dict) -> bool:
    return a.get("min_value") == b.get("min_value") and a.get("max_value") == b.get("max_value")


def _conditions_for_route(parsed: dict, route: str, route_kwargs: dict) -> list[dict]:
    """Return canonical condition-list filters consumed by the selected route."""
    comparison_scope = parsed.get("player_comparison_scope")
    if route == "player_compare" and comparison_scope and not comparison_scope["unsupported"]:
        return normalize_stat_conditions(comparison_scope["conditions"])
    route_conditions = normalize_stat_conditions(route_kwargs.get("conditions"))
    if route_conditions:
        return route_conditions

    # Summaries and records take the list too: "LeBron summary with 30 points
    # and 10 rebounds" counted only the 10-rebound games.
    if route in {
        "player_game_finder",
        "game_finder",
        "player_game_summary",
        "game_summary",
        "team_record",
        "player_split_summary",
        "team_split_summary",
    }:
        threshold_conditions = normalize_stat_conditions(parsed.get("threshold_conditions"))
        if len(threshold_conditions) >= 2:
            return threshold_conditions

        compound_conditions = normalize_stat_conditions(
            parsed.get("compound_occurrence_conditions")
        )
        if any(
            t["stat"] == f"opponent_{c['stat']}" and _same_bounds(t, c)
            for t in threshold_conditions
            for c in compound_conditions
        ):
            # "when the opponent scores 110 and makes 15 threes": the list
            # read the opponent's clause as the team's own.
            return []
        if len(compound_conditions) >= 2:
            return compound_conditions

    return []


def _apply_route_conditions(parsed: dict, route: str, route_kwargs: dict) -> None:
    """Attach compound conditions to routes and clear duplicate post-filters."""
    conditions = _conditions_for_route(parsed, route, route_kwargs)
    if not conditions:
        return

    route_kwargs["conditions"] = conditions
    parsed["conditions"] = conditions

    if not parsed.get("threshold_conditions"):
        parsed["threshold_conditions"] = conditions

    if parsed.get("extra_conditions") and stat_conditions_cover(
        conditions,
        parsed.get("extra_conditions"),
    ):
        parsed["extra_conditions"] = []

    if route not in {"player_game_finder", "game_finder"}:
        return

    primary = conditions[0]
    route_kwargs["stat"] = primary["stat"]
    route_kwargs["min_value"] = primary.get("min_value")
    route_kwargs["max_value"] = primary.get("max_value")
    parsed["stat"] = primary["stat"]
    parsed["min_value"] = primary.get("min_value")
    parsed["max_value"] = primary.get("max_value")


def _ranks_lower_is_better(stat: str | None) -> bool:
    """True for a lower-is-better metric, in either total or per-game form.

    "best total turnover teams" ranks ``tov_total``; it is still turnovers, so
    "best" still means fewest.
    """
    if not stat:
        return False
    base = stat.removesuffix("_total").removesuffix("_per_game")
    return bool({stat, base, f"{base}_per_game"} & LOWER_IS_BETTER_STATS)


def _is_aggregation_sibling(ranked: str | None, detected: str | None) -> bool:
    """True when *ranked* is *detected* in an explicit total/per-game form."""
    if not ranked or not detected or ranked == detected:
        return False
    return ranked in (f"{detected}_total", f"{detected}_per_game")


def _counts_streaks(route_kwargs: dict) -> bool:
    """A count of streaks needs a stated length and no "longest"/"current".

    A league ranking keeps each entity's best run, so its count is how many
    players or teams had a run that long.
    """
    if not route_kwargs.get("min_streak_length") or route_kwargs.get("current"):
        return False
    league = route_kwargs.get("team") is None and route_kwargs.get("player") is None
    return league or not route_kwargs.get("longest")


_NOT_A_PERSON_WORD = re.compile(
    r"\b(?:the|a|an|true|effective|free|shooting|most|fewest|least|highest|lowest|best|worst"
    r"|rest|days?|minutes?|points?|games?|teams?|sits?|plays?|and|or|double|doubles|home|court|starters?|bench)\b|\d"
)


def _names_a_person(fragment: str | None, *, require_index: bool = True) -> bool:
    """ "davis" or "anthony davis" (a player's last name), not "30 points",
    "the fewest", "double doubles" or "home court".

    Index-free checking only preserves an explicit unread availability request;
    it never resolves identity or supplies participation evidence.
    """
    from nbatools.commands.entity_resolution import player_last_name_candidates

    return bool(
        fragment
        and re.fullmatch(
            r"[a-z.'\-]+(?:\s+[a-z.'\-]+)?"
            if require_index
            else r"[a-z.'\-]+(?:\s+[a-z.'\-]+){0,3}",
            fragment,
        )
        and not _NOT_A_PERSON_WORD.search(fragment)
        and detect_stat(fragment) is None
        and (not require_index or player_last_name_candidates(fragment.split()[-1]))
    )


# "biggest wins this season", "worst losses in 2025-26": no team named, so
# every team's games, ranked by margin later (_margin_ranking). Only one side
# of each game is listed (the winner's for wins, the loser's for losses), so a
# game appears once; "closest games" would list each game twice and is left
# out. Nothing else may be asked: every word must be the margin phrase, a
# season or date word, a team (the opponent) or filler.
_LEAGUE_MARGIN_KEYS = frozenset(
    {
        "availability_condition_query",
        "normalized_query",
        "season",
        "season_type",
        "season_defaulted",
        "explicit_relative_season",
        "start_season",
        "end_season",
        "range_intent",
        "start_date",
        "end_date",
        "stat_resolution_confidence",
        "team_resolution_confidence",
        "wins_only",
        "losses_only",
        "home_only",
        "away_only",
        "opponent",
        "game_top_n",
        "top_n",
    }
)
_LEAGUE_MARGIN_FILLER = re.compile(
    r"\b(?:what|which|were|was|are|is|the|show|me|list|give|top|nba|league|leaguewide|"
    r"in|of|this|last|season|seasons|year|years|since|so|far|"
    r"regular|playoffs?|postseason|against|vs|versus|on|at|road|home|away|games?|"
    r"\d{4}(?:-\d{2,4})?s?)\b|[?.,'-]"
)
# "of all time", "ever", "in NBA history": every season.
_LEAGUE_MARGIN_ALL_TIME = re.compile(
    r"\b(?:of\s+)?all[-\s]?time\b|\bever\b"
    r"|\b(?:in\s+)?(?:(?:the\s+)?(?:nba|league)\s+)?history(?:\s+of\s+the\s+(?:nba|league))?\b"
)


def _league_margin_ask(parsed: dict) -> str | None:
    """None, or how to scope it: "all_time" or "as_parsed"."""
    q = parsed["normalized_query"]
    # "blowouts" reads as a win-margin bar (glossary); it is kept.
    margin_bar = parsed.get("stat") == "win_margin" and parsed.get("max_value") is None
    allowed = (
        _LEAGUE_MARGIN_KEYS
        | {"career_intent", "finder_intent", "bare_year_season"}
        | ({"stat", "min_value", "threshold_conditions"} if margin_bar else set())
    )
    if any(
        value not in (None, False, [], {}, "", 0)
        for key, value in parsed.items()
        if key not in allowed
    ):
        return None
    match = next(
        (
            m
            for rx, (_stat, _asc, side) in _MARGIN_RANKS
            if side in ("wins_only", "losses_only") and (m := rx.search(q))
        ),
        None,
    )
    if match is None:
        return None
    # "the 10 biggest wins": a count right before the phrase (read as the
    # number of games); any other number is not read.
    rest = (
        re.sub(r"(?<!game\s)(?<!games\s)\b\d{1,2}\s*$", " ", q[: match.start()])
        + " "
        + q[match.end() :]
    )
    rest = _TEAM_ONE_PATTERN.sub(" ", rest)
    if parsed.get("start_season") and parsed.get("end_season"):
        # "in the last 3 seasons": the span the parser read.
        rest = re.sub(r"\b(?:last|past|previous)\s+\d{1,2}\s+(?:seasons?|years?)\b", " ", rest)
    all_time = bool(_LEAGUE_MARGIN_ALL_TIME.search(rest))
    rest = _LEAGUE_MARGIN_ALL_TIME.sub(" ", rest)
    if margin_bar:
        # The bar as normalized: "blowouts" -> "wins at 15+ win margin".
        rest = re.sub(
            r"\b(?:at|with|by)?\s*(?:a\s+)?\d+\+?\s*(?:point\s+)?(?:win\s+)?margin\b", " ", rest
        )
    if _LEAGUE_MARGIN_FILLER.sub(" ", rest).strip():
        return None
    if re.search(r"\b(?:last|past|previous)\s+(?:\d+\s+)?years?\b", rest) and not (
        parsed.get("season") or parsed.get("start_season") or parsed.get("start_date")
    ):
        # "last year" is not read as a season here; never answer for this one.
        return None
    if parsed.get("career_intent") and (not all_time or re.search(r"\b(?:19|20)\d{2}\b", q)):
        # "of all time in 2025-26": the parse kept every season and lost the
        # named one, so it is not answered.
        return None
    named_scope = (
        parsed.get("season") or parsed.get("start_season") or parsed.get("start_date")
    ) and not (parsed.get("career_intent") or parsed.get("season_defaulted"))
    # "biggest wins ever since 2020", "in 2025-26 ever": the named scope stands.
    return "all_time" if all_time and not named_scope else "as_parsed"


# "best players on/for the Warriors", "Warriors best players": not "when their
# best players rest", an availability filter.
_TEAM_BEST_PLAYERS = re.compile(
    r"\bbest\s+players\b(?!.*\b(?:rest|rests|resting|sits?|sitting|out|miss|misses|missing"
    r"|without|injured|play|plays|playing)\b)"
)

# "record with the best players", "when their best players": who played.
_WITH_BEST_PLAYERS = re.compile(r"\b(?:with|without|when)\s+(?:\w+\s+){0,2}best\s+players\b")


def _route_parsed_query(parsed: dict) -> dict:
    q = parsed["normalized_query"]
    season = parsed["season"]
    start_season = parsed["start_season"]
    end_season = parsed["end_season"]
    start_date = parsed.get("start_date")
    end_date = parsed.get("end_date")
    season_type = parsed["season_type"]
    stat = parsed["stat"]
    player = parsed["player"]
    player_a = parsed["player_a"]
    player_b = parsed["player_b"]
    bare_player_vs_player = parsed.get("bare_player_vs_player", False)
    team = parsed["team"]
    team_a = parsed["team_a"]
    team_b = parsed["team_b"]
    opponent = parsed["opponent"]
    opponent_quality = parsed.get("opponent_quality")
    min_value = parsed["min_value"]
    max_value = parsed["max_value"]
    last_n = parsed["last_n"]
    min_games = parsed.get("min_games")
    top_n = parsed.get("top_n")
    game_top_n = parsed.get("game_top_n")
    split_type = None if parsed.get("month_split_blocked") else parsed["split_type"]
    home_only = parsed["home_only"]
    away_only = parsed["away_only"]
    wins_only = parsed["wins_only"]
    losses_only = parsed["losses_only"]
    clutch = parsed.get("clutch", False)
    back_to_back = parsed.get("back_to_back", False)
    rest_days = parsed.get("rest_days")
    one_possession = parsed.get("one_possession", False)
    nationally_televised = parsed.get("nationally_televised", False)
    role = parsed.get("role")
    quarter = parsed.get("quarter")
    half = parsed.get("half")
    summary_intent = parsed["summary_intent"]
    finder_intent = parsed.get("finder_intent", False)
    count_intent = parsed.get("count_intent", False)
    record_intent = parsed.get("record_intent", False)
    range_intent = parsed["range_intent"]
    if range_intent and _asks_one_qualifying_game(parsed.get("normalized_query") or ""):
        # "last time LeBron scored 30 since 2024-25": one game from the span,
        # not a summary of it.
        range_intent = False
    career_intent = parsed.get("career_intent", False)
    leaderboard_intent = parsed.get("leaderboard_intent", False)
    team_leaderboard_intent = parsed.get("team_leaderboard_intent", False)
    occurrence_event = parsed.get("occurrence_event")
    position_filter = parsed.get("position_filter")
    head_to_head = parsed.get("head_to_head", False)
    streak_request = parsed.get("streak_request")
    team_streak_request = parsed.get("team_streak_request")
    season_high_intent = parsed.get("season_high_intent", False)
    # "Lakers top 5 team rebounding games" lists the Lakers' games.
    top_team_game_intent = parsed.get("top_team_game_intent", False) and not parsed.get("team")
    distinct_player_count = parsed.get("distinct_player_count", False)
    opponent_player = parsed.get("opponent_player")
    with_player = parsed.get("with_player")
    without_player = parsed.get("without_player")
    unresolved_with_player = parsed.get("unresolved_with_player")
    unresolved_without_player = parsed.get("unresolved_without_player")
    lineup_members = parsed.get("lineup_members") or []
    presence_state = parsed.get("presence_state")
    lineup_query_mode = parsed.get("lineup_query_mode")
    window_size = parsed.get("window_size")
    stretch_metric = parsed.get("stretch_metric")
    stretch_display_mode = parsed.get("stretch_display_mode")
    team_rolling_stretch_boundary = parsed.get("team_rolling_stretch_boundary", False)
    team_stretch_request = parsed.get("team_stretch_request")
    stretch_names_players = parsed.get("stretch_names_players", False)
    # "Lakers vs Celtics best 10 game stretch": the teams joined by vs, each on
    # its own games. Any other team named must be an opponent, and wording about
    # the games they played each other is a head-to-head stretch instead.
    versus_teams = (team_stretch_request or {}).get("versus", [])
    versus_pair = bool(
        team_stretch_request is not None
        and len(versus_teams) >= 2
        and not head_to_head
        and not team_stretch_request.get("meeting")
        and set(team_stretch_request.get("versus_others", []))
        <= set(team_stretch_request.get("versus_opponents", []))
        # "Lakers vs Celtics and Knicks": the Celtics are also in an opponent
        # list, so the wording does not say who is ranked.
        and not set(versus_teams) & set(team_stretch_request.get("opponents", []))
    )
    if versus_pair and opponent_quality is None:
        opponent_quality = team_stretch_request.get("opponent_quality")
    rookie_leaderboard_boundary = parsed.get("rookie_leaderboard_boundary", False)
    sophomore_leaderboard_boundary = parsed.get("sophomore_leaderboard_boundary", False)
    team_leader_stat = parsed.get("team_leader_stat")
    subjective_best_player = parsed.get("subjective_best_player", False) or (
        # "best players on the Warriors" names no stat either: the same
        # subjective ask ("best players on the Warriors in scoring" ranks).
        team is not None
        and stat is None
        and team_leader_stat is None
        and bool(_TEAM_BEST_PLAYERS.search(q))
        and not _WITH_BEST_PLAYERS.search(q)
    )
    multi_player_aggregate = parsed.get("multi_player_aggregate", False)
    role_leaderboard_boundary = parsed.get("role_leaderboard_boundary", False)
    team_bench_scoring_boundary = parsed.get("team_bench_scoring_boundary", False)
    award_query_boundary = parsed.get("award_query_boundary", False)
    championship_count_boundary = parsed.get("championship_count_boundary", False)
    schedule_lookup_boundary = parsed.get("schedule_lookup_boundary", False)
    opponent_conference = parsed.get("opponent_conference")
    opponent_conference_boundary = parsed.get("opponent_conference_boundary", False)
    opponent_conference_geography_boundary = parsed.get(
        "opponent_conference_geography_boundary", False
    )
    opponent_division = parsed.get("opponent_division")
    opponent_division_boundary = parsed.get("opponent_division_boundary", False)
    supported_opponent_division_record_scope = bool(opponent_division) and not any(
        [
            with_player,
            without_player,
            unresolved_with_player,
            unresolved_without_player,
        ]
    )

    notes: list[str] = []
    route = None
    route_kwargs = None
    applied_pair = None

    # "<team> when <player> <condition>" ("knicks when brunson scores 30")
    # is a record-shaped ask even without the word "record" — answer with
    # the summary (record + averages) like the triple-double phrasing
    # does, not with a game list.
    if (
        team
        and player
        and not summary_intent
        and re.search(r"\bwhen\b", q)
        and (min_value is not None or occurrence_event)
    ):
        summary_intent = True
        parsed["summary_intent"] = True

    # "luka doncic stats vs the celtics": his stats against that team, like
    # "averages vs the celtics", not a list of the games. Only when the word
    # after "vs" named a team (the opponent), not a second player.
    if (
        player
        and not team
        and opponent
        and not opponent_player
        and not player_b
        and not summary_intent
        and not finder_intent
        and not count_intent
        and min_value is None
        and max_value is None
        and not occurrence_event
        and _STATS_AGAINST_TEAM.search(q)
        # "sorted by points", "top 3": an ordered list. "last meeting", "most
        # recent game": one game, the top of the newest-first list.
        and not _RANKING_WORDS.search(q)
        and not _ONE_MEETING_WORDS.search(q)
    ):
        summary_intent = True
        parsed["summary_intent"] = True

    # Playoff season honesty: never silently substitute the previous
    # completed playoffs for an explicit current-season ask, and say so
    # when an unanchored playoff ask falls back to the default.
    if (
        season_type == "Playoffs"
        and season is not None
        and season == default_season_for_context("Playoffs")
        and extract_season(q) is None
        and not parsed.get("explicit_relative_season")
        and not parsed.get("bare_year_season")
    ):
        if re.search(r"\bthis\s+(?:year|season)\b|\bcurrent\s+season\b", q):
            season = default_season_for_context("Regular Season")
            parsed["season"] = season
            notes.append(
                f"current-season playoffs requested: showing the {season} "
                f"playoffs; an empty result means no {season} playoff data is loaded"
            )
        else:
            notes.append(
                f"no season specified: defaulted to the {season} playoffs, "
                f"the most recent completed playoffs in the data"
            )

    # -- Occurrence event: propagate stat/min_value when occurrence event is
    #    detected and no explicit threshold conditions were parsed.  This lets
    #    "how many 40 point games" correctly set stat=pts, min_value=40 even
    #    when the threshold-condition parser didn't fire (no operator word).
    if occurrence_event and "special_event" not in occurrence_event:
        occ_stat = occurrence_event.get("stat")
        occ_min = occurrence_event.get("min_value")
        occ_max = occurrence_event.get("max_value")
        if stat is None and occ_stat:
            stat = occ_stat
            if max_value is None and occ_max is not None:
                max_value = occ_max
        if min_value is None and occ_min is not None:
            min_value = occ_min
    special_event = (
        occurrence_event.get("special_event")
        if isinstance(occurrence_event, dict) and occurrence_event.get("special_event") is not None
        else None
    )
    team_record_availability_intent = _team_record_availability_intent(
        record_intent=record_intent,
        wins_only=wins_only,
        stat=stat,
        min_value=min_value,
        max_value=max_value,
        occurrence_event=occurrence_event,
    )
    from nbatools.commands._parse_helpers import (
        _original_participation_window,
        explicit_qualifying_participation_window,
    )

    explicit_qualifying_pair_window = explicit_qualifying_participation_window(q)
    original_pair_window = _original_participation_window(q)
    explicit_original_pair_marker = bool(
        original_pair_window or re.search(r"\blast\b", q) and re.search(r"\boriginal\b", q)
    )
    played_pair = (
        played_matchup_pair(q)
        if team
        and opponent
        and team_record_availability_intent
        and not without_player
        and (
            last_n is None
            or (parsed.get("last_n_scope") == "original_window" or explicit_qualifying_pair_window)
        )
        else None
    )
    # Bare/default last-N retains its prior boundary for new separate played
    # clauses. Explicit original/qualifying windows now have backed ordering.

    # Generic semantic/product boundaries must fail before route inference can
    # turn them into plausible player, finder, or leaderboard answers. Keep the
    # dedicated team-record availability boundary more specific than the
    # generic "both play" phrase guard.
    generic_boundary_note = _unsupported_phrase_boundary_note(q)
    dedicated_availability_boundary = bool(
        "both play" in q and team and team_record_availability_intent
    )
    if generic_boundary_note and "both play" in q and player:
        dedicated_availability_boundary = dedicated_availability_boundary or bool(
            availability_pair(
                q,
                team=None,
                player=player,
                season=season,
                start_season=start_season,
                end_season=end_season,
                season_type=season_type,
                season_list=parsed.get("season_list"),
            )
        )
    if generic_boundary_note and not dedicated_availability_boundary:
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = _unsupported_route_kwargs(
            "unsupported_concept",
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
            stat=stat,
        )
        out["intent"] = "unsupported"
        out["notes"] = [generic_boundary_note]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    # "best pizza in boston": the team was read from a city named as a place,
    # and nothing else in the question is about basketball. Refuse rather than
    # answer with the Celtics' games.
    if (
        team
        and not player
        and not player_a
        and not player_b
        and not team_a
        and not team_b
        and stat is None
        and min_value is None
        and max_value is None
        and _off_topic_place_question(q)
    ):
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = _unsupported_route_kwargs(
            "off_topic",
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
            stat=stat,
        )
        out["intent"] = "unsupported"
        out["notes"] = [
            "unsupported_boundary: this doesn't read as a basketball question (the "
            "city is named as a place); no team answer was given"
        ]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    # -- Entity ambiguity: short-circuit if we can't resolve a required entity --
    entity_ambiguity = parsed.get("entity_ambiguity")
    if (
        entity_ambiguity
        and not player
        and not player_a
        and not player_b
        and not team
        and not lineup_query_mode
    ):
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = {}
        out["intent"] = "unsupported"
        msg = format_ambiguity_message(
            entity_ambiguity.get("input", ""),
            entity_ambiguity.get("candidates", []),
            entity_ambiguity.get("type", "player"),
        )
        out["notes"] = [msg]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    if ambiguous_note := _ambiguous_fragment_note(q):
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = {}
        out["intent"] = "unsupported"
        out["entity_ambiguity"] = {
            "type": "intent",
            "input": q,
            "candidates": [],
            "source": "ambiguous_fragment",
        }
        out["notes"] = [ambiguous_note]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    if placeholder_note := _placeholder_template_note(q):
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = {}
        out["intent"] = "unsupported"
        out["entity_ambiguity"] = {
            "type": "intent",
            "input": q,
            "candidates": [],
            "source": "placeholder_template",
        }
        out["notes"] = [placeholder_note]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    invalid_date = invalid_explicit_date(q)
    invalid_day_count = re.search(r"\blast\s+(?:0+|-\d+)\s+days?\b", q)
    if invalid_date or invalid_day_count:
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "unsupported_filters": ["invalid_date"],
        }
        out["intent"] = "unsupported"
        invalid_note = (
            "A calendar window needs a positive number of days."
            if invalid_day_count
            else f"{invalid_date} is not a calendar date."
        )
        out["notes"] = [f"invalid_date: {invalid_note}"]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    # A leaderboard "since the trade deadline" keeps its own date-anchor refusal.
    landmark = unread_date_landmark(
        q, (parsed.get("player"), parsed.get("player_a"), parsed.get("player_b"))
    )
    if landmark and not _unsupported_date_anchor_boundary(parsed):
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "season_type": season_type,
            "unsupported_filters": ["date_landmark"],
        }
        out["intent"] = "unsupported"
        out["notes"] = [
            f"unsupported_boundary: {landmark} is not a date the query reads; "
            "ask for a month or a date range"
        ]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    if month_pair := unread_month_pair(q, season):
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "season_type": season_type,
            "unsupported_filters": ["month_pair"],
        }
        out["intent"] = "unsupported"
        out["notes"] = [
            f"unsupported_boundary: {month_pair} is not one span of months; "
            "ask for each month, or a range"
        ]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    if award_query_boundary:
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "unsupported_filters": ["award_query"],
        }
        out["intent"] = "unsupported"
        out["notes"] = [
            "unsupported_boundary: NBA awards and award winners are not supported "
            "by the current stats query contract"
        ]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    player_ring_question = (
        championship_count_boundary
        and _PLAYER_RING_WORDS.search(q)
        and not team
        and not (player_a or player_b or team_a or team_b)
        and not _NOT_A_RING.search(q)
        and not _TITLE_NOT_A_COUNT.search(q)
        and not _TITLE_EXTRA_CONDITION.search(q)
        and not _title_year_left_unused(q)
        and not (with_player or without_player)
        and not _ring_question_has_qualifier(q, player)
        and not any(
            parsed.get(key)
            for key in (
                "opponent",
                "opponent_quality",
                "opponent_player",
                "opponent_conference",
                "opponent_division",
                "home_only",
                "away_only",
                "stat",
                "min_value",
                "max_value",
                "threshold_conditions",
            )
        )
        and not unresolved_without_player
        and not (
            unresolved_with_player
            and not re.match(r"(?:the\s+)?most\b", str(unresolved_with_player))
        )
    )
    if player_ring_question and (player or _PLAYER_RING_BOARD.search(q)):
        # "how many rings does LeBron have": titles won with the team he played for.
        named_season = (
            extract_season(q)
            or parsed.get("explicit_relative_season")
            or re.search(r"\b(?:this|current|last|previous)\s+season\b", q)
        )
        notes = []
        if not start_season and not end_season and not named_season:
            from nbatools.commands._seasons import resolve_career

            season = None
            start_season, end_season = resolve_career("Playoffs")
            notes.append("default: every playoff season since 1996-97")
        out = dict(parsed)
        # A title is won in the playoffs.
        out.update(
            season=season,
            start_season=start_season,
            end_season=end_season,
            season_type="Playoffs",
        )
        # The ring board already answers "how many": keep its title seasons.
        out["count_intent"] = False
        out["route"] = "playoff_appearances"
        out["route_kwargs"] = {
            "player": player,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "titles": True,
            "player_titles": not player,
            "limit": top_n or 10,
        }
        out["intent"] = "summary" if player else "leaderboard"
        out["notes"] = notes
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    if (
        (player or player_a or player_b)
        and parsed.get("playoff_round_filter")
        # Player appearance counts have their own typed boundary, and series
        # results ("LeBron first round series record") come from team rows.
        and not re.search(r"\bappearances?\b|\bpicks?\b|\bdraft(?:ed)?\b", q)
        and not (player and _PLAYER_SERIES.search(q))
    ):
        # Player rows carry no playoff round, so "LeBron 2016 finals" must not
        # answer with the whole postseason.
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "unsupported_filters": ["player_playoff_round"],
        }
        out["intent"] = "unsupported"
        out["notes"] = [
            "unsupported_boundary: player stats by playoff round (Finals, conference "
            "finals, first or second round) are not supported yet; ask for the whole "
            "playoffs instead"
        ]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    if (
        championship_count_boundary
        and team
        and not player
        and not player_a
        and not player_b
        and not team_a
        and not team_b
        and _TEAM_TITLE_COUNT.search(q)
        and not _NON_LEAGUE_TITLE.search(q)
        and not _TITLE_NOT_A_COUNT.search(q)
        and not _TITLE_EXTRA_CONDITION.search(q)
        and not _title_year_left_unused(q)
        and not (with_player or without_player)
        and not (unresolved_with_player or unresolved_without_player)
    ):
        # A team title is a Finals series won: "Lakers titles since 2000".
        last_years = re.search(r"\b(?:last|past)\s+(\d+)\s+years?\b", q)
        if last_years and not start_season and int(last_years.group(1)) > 0:
            from nbatools.commands._seasons import resolve_last_n_seasons

            season = None
            start_season, end_season = resolve_last_n_seasons(int(last_years.group(1)), "Playoffs")
        named_season = (
            extract_season(q)
            or parsed.get("explicit_relative_season")
            or re.search(r"\b(?:this|current|last|previous)\s+season\b", q)
        )
        if not (season or start_season or end_season) and re.search(
            r"\b(?:this|current)\s+season\b", q
        ):
            from nbatools.commands._seasons import default_end_season

            season = default_end_season("Playoffs")
        if not start_season and not end_season and not named_season:
            # "Lakers titles" counts every season, not the default one.
            from nbatools.commands._seasons import resolve_career

            season = None
            start_season, end_season = resolve_career("Playoffs")
        out = dict(parsed)
        out.update(
            season=season,
            start_season=start_season,
            end_season=end_season,
            season_type="Playoffs",
        )
        out["route"] = "playoff_history"
        out["route_kwargs"] = {
            "team": team,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "opponent": opponent,
        }
        out["intent"] = "summary"
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    if (
        championship_count_boundary
        and not team
        and not player
        and not player_a
        and not player_b
        and not team_a
        and not team_b
        and _TEAM_TITLE_COUNT.search(q)
        and _LEAGUE_TITLE_WORDING.search(q)
        and not re.search(r"\bplayers?\b", q)
        and not _NON_LEAGUE_TITLE.search(q)
        and not _TITLE_NOT_A_COUNT.search(q)
        and not _TITLE_EXTRA_CONDITION.search(q)
        and not _title_year_left_unused(q)
        and not (with_player or without_player)
        and not (
            (unresolved_with_player and not re.match(r"(?:the\s+)?most\b", unresolved_with_player))
            or unresolved_without_player
        )
    ):
        # "which team has won the most titles since 2000" / "who won the 2016 title"
        last_years = re.search(r"\b(?:last|past)\s+(\d+)\s+years?\b", q)
        if last_years and not start_season and int(last_years.group(1)) > 0:
            from nbatools.commands._seasons import resolve_last_n_seasons

            season = None
            start_season, end_season = resolve_last_n_seasons(int(last_years.group(1)), "Playoffs")
        named_season = (
            extract_season(q)
            or parsed.get("explicit_relative_season")
            or re.search(r"\b(?:this|current|last|previous)\s+season\b", q)
        )
        if not (season or start_season or end_season) and re.search(
            r"\b(?:this|current)\s+season\b", q
        ):
            from nbatools.commands._seasons import default_end_season

            season = default_end_season("Playoffs")
        if not start_season and not end_season and not named_season:
            from nbatools.commands._seasons import resolve_career

            season = None
            start_season, end_season = resolve_career("Playoffs")
        out = dict(parsed)
        # A title is won in the playoffs.
        out.update(
            season=season,
            start_season=start_season,
            end_season=end_season,
            season_type="Playoffs",
        )
        out["route"] = "playoff_appearances"
        out["route_kwargs"] = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "playoff_round": "04",
            "titles": True,
            # Every title winner unless a top N is asked: 11 franchises won since 2010.
            "limit": top_n or 30,
        }
        out["intent"] = "leaderboard"
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    if championship_count_boundary:
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "unsupported_filters": ["championship_count"],
        }
        out["intent"] = "unsupported"
        out["notes"] = [
            "unsupported_boundary: championship, ring, and title counts are not "
            "in the game-stats data; the engine answers game-level stat questions"
        ]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    if schedule_lookup_boundary:
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "unsupported_filters": ["schedule_lookup"],
        }
        out["intent"] = "unsupported"
        out["notes"] = [
            "unsupported_boundary: future schedule lookups are not supported; "
            "the engine answers questions about games already played"
        ]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    if multi_player_aggregate:
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "unsupported_filters": ["multi_player_aggregate"],
        }
        out["intent"] = "unsupported"
        out["notes"] = [
            "unsupported_boundary: combined totals across two players are not "
            "supported; ask for each player separately or use a comparison"
        ]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    # Subjective "best player" with no objective metric — refuse rather than
    # answer with a game list. "best scorer / rebounder" is objective and is
    # handled by the team-leader and leaderboard routes, not here.
    if subjective_best_player and team_leader_stat is None:
        out = dict(parsed)
        out["route"] = None
        out["route_kwargs"] = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "unsupported_filters": ["subjective_query"],
        }
        out["intent"] = "unsupported"
        out["notes"] = [
            "unsupported_boundary: 'best player' is subjective; ask for a "
            "specific stat leader such as 'Lakers leading scorer'"
        ]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out

    if unresolved_team_fragment := _unresolved_team_record_boundary(parsed):
        route = "team_record_leaderboard"
        notes.append(
            "unsupported_boundary: unresolved team record fragment was not "
            "broadened to a team record leaderboard"
        )
        route_kwargs = _unsupported_route_kwargs(
            "unresolved_team",
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
            stat="win_pct",
            limit=top_n or 10,
        )
        route_kwargs["unresolved_team_fragment"] = unresolved_team_fragment
    elif unresolved_stat_fragment := _unresolved_leaderboard_stat_boundary(parsed):
        route = "season_team_leaders" if team_leaderboard_intent else "season_leaders"
        notes.append(
            "unsupported_boundary: unresolved leaderboard stat fragment was not "
            "broadened to the default points leaderboard"
        )
        route_kwargs = _unsupported_route_kwargs(
            "unresolved_stat",
            season=season or default_season_for_context(season_type),
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
            limit=top_n or 10,
        )
        route_kwargs["unresolved_stat_fragment"] = unresolved_stat_fragment
    elif unsupported_date_anchor := _unsupported_date_anchor_boundary(parsed):
        route = "season_team_leaders" if team_leaderboard_intent else "season_leaders"
        notes.append(
            "unsupported_boundary: unsupported date anchor was not broadened to "
            "a full-scope leaderboard"
        )
        route_kwargs = _unsupported_route_kwargs(
            "unsupported_date_anchor",
            season=season or default_season_for_context(season_type),
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
            stat=stat,
            limit=top_n or 10,
        )
        route_kwargs["unsupported_date_anchor"] = unsupported_date_anchor
    elif unresolved_date_fragment := _unresolved_date_boundary(parsed):
        route = "season_team_leaders" if team_leaderboard_intent else "season_leaders"
        notes.append(
            "unsupported_boundary: unresolved date fragment was not broadened to "
            "a full-scope leaderboard"
        )
        route_kwargs = _unsupported_route_kwargs(
            "unresolved_date",
            season=season or default_season_for_context(season_type),
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
            stat=stat,
            limit=top_n or 10,
        )
        route_kwargs["unresolved_date_fragment"] = unresolved_date_fragment
    elif unresolved_player_fragment := _unresolved_player_stretch_boundary(parsed):
        route = "player_stretch_leaderboard"
        notes.append(
            "unsupported_boundary: unresolved player rolling-stretch fragment was "
            "not broadened to a league-wide stretch leaderboard"
        )
        route_kwargs = _unsupported_route_kwargs(
            "unresolved_player",
            season=season or default_season_for_context(season_type),
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
            stat=stat,
            limit=top_n or 10,
            window_size=window_size,
            stretch_metric=stretch_metric,
        )
        route_kwargs["unresolved_player_fragment"] = unresolved_player_fragment
    elif unresolved_player_fragment := _unresolved_player_typo_boundary(parsed):
        if player_a and player_b:
            route = "player_compare"
        else:
            route = "player_game_summary"
        notes.append(
            "unsupported_boundary: unresolved player typo was not corrected to a "
            "confident player identity"
        )
        route_kwargs = _unsupported_route_kwargs(
            "unresolved_player",
            season=season or default_season_for_context(season_type),
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
            stat=stat,
            limit=top_n or 10,
        )
        route_kwargs["unresolved_player_fragment"] = unresolved_player_fragment
    elif (comparison_scope := parsed.get("player_comparison_scope")) and comparison_scope[
        "unsupported"
    ]:
        route = "player_compare"
        notes.append(
            "unsupported_boundary: the comparison subjects and shared team sample "
            "could not be fully consumed; no single-player answer was substituted"
        )
        route_kwargs = _unsupported_route_kwargs(
            comparison_scope["unsupported"],
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
    elif unresolved_compare_operand := _unresolved_player_comparison_boundary(parsed):
        route = "player_compare"
        notes.append(
            "unsupported_boundary: a player-vs-player comparison was requested "
            f"but the second player ('{unresolved_compare_operand}') could not be "
            "identified; no single-player answer was substituted"
        )
        route_kwargs = _unsupported_route_kwargs(
            "unresolved_player",
            season=season or default_season_for_context(season_type),
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
        route_kwargs["unresolved_player_fragment"] = unresolved_compare_operand
    elif _player_team_comparison(parsed):
        route = "player_compare"
        notes.append(
            "unsupported_boundary: comparing a player with a team is ambiguous; "
            "no single-player answer was substituted"
        )
        route_kwargs = _unsupported_route_kwargs(
            "player_team_comparison",
            season=season or default_season_for_context(season_type),
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
    elif (lineup_route := try_lineup_on_off_route(parsed)) is not None:
        route, route_kwargs = lineup_route
    elif window_size is not None and (
        min_value is not None or max_value is not None or parsed.get("threshold_conditions")
    ):
        # Rolling-window consumers do not apply game-level stat predicates.
        # Keep a genuine clause distinct from the consumed metric phrase and
        # refuse it rather than badge an unfiltered ranking as filtered.
        team_scope = bool(team or team_a or team_b or team_rolling_stretch_boundary) and not (
            player or stretch_names_players
        )
        route = "team_stretch_leaderboard" if team_scope else "player_stretch_leaderboard"
        notes.append(
            "unsupported_boundary: game-level stat conditions within rolling stretches "
            "are not supported yet; no unfiltered stretch ranking was substituted"
        )
        route_kwargs = _unsupported_route_kwargs(
            "stretch_stat_condition",
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
    elif window_size is not None and parsed.get("stretch_opponent_description"):
        # "best stretch against the worst defenses": no filter reads that
        # description, so refuse rather than rank stretches against everyone.
        team_scope = bool(team or team_a or team_b or team_rolling_stretch_boundary) and not (
            player or stretch_names_players
        )
        route = "team_stretch_leaderboard" if team_scope else "player_stretch_leaderboard"
        notes.append(
            f"unsupported_boundary: the opponent description "
            f"'{parsed['stretch_opponent_description']}' is not a supported filter; "
            "no unfiltered stretch ranking was substituted"
        )
        route_kwargs = _unsupported_route_kwargs(
            "opponent_description",
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
    elif (
        team_stretch_request is not None
        and window_size is not None
        and not player
        and not player_a
        and not player_b
        # "compare the Lakers and Celtics 10 game stretches" names both teams, and
        # so does "Lakers vs Celtics best 10 game stretch".
        and (
            not (team_a or team_b)
            or len(team_stretch_request.get("subjects", [])) >= 2
            or versus_pair
        )
        and (
            team_rolling_stretch_boundary
            or (
                (team or len(team_stretch_request.get("subjects", [])) >= 2 or versus_pair)
                and not stretch_names_players
            )
        )
    ):
        route = "team_stretch_leaderboard"
        stretch_opponent = team_stretch_request.get("opponents") or opponent
        if versus_pair and team_stretch_request.get("versus_opponents"):
            # "Lakers vs Celtics best stretch vs Knicks": the Knicks are the opponent.
            versus_opponents = team_stretch_request["versus_opponents"]
            stretch_opponent = (
                versus_opponents[0] if len(versus_opponents) == 1 else versus_opponents
            )
        opponents = (
            {stretch_opponent} if isinstance(stretch_opponent, str) else set(stretch_opponent or [])
        )
        subject_teams = [
            abbr for abbr in team_stretch_request.get("subjects", []) if abbr not in opponents
        ]
        if len(subject_teams) < 2 and versus_pair:
            subject_teams = list(versus_teams)
        stretch_team = team
        if team in opponents:
            # "Lakers best stretch vs Celtics, Knicks and Heat": the subject is the
            # team named before the opponent list, else the whole league.
            leads = [abbr for abbr in team_stretch_request.get("lead", []) if abbr not in opponents]
            stretch_team = leads[0] if leads else None
        route_kwargs = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            # "Lakers and Celtics best 5 game stretch" ranks both teams' best runs.
            "team": stretch_team if len(subject_teams) < 2 else None,
            "teams": subject_teams if len(subject_teams) >= 2 else None,
            "opponent": stretch_opponent,
            "home_only": home_only,
            "away_only": away_only,
            "last_n": last_n,
            "window_size": window_size,
            "stretch_metric": team_stretch_request["metric"],
            "worst": team_stretch_request["worst"],
            "limit": top_n or 10,
        }
    elif (
        team_stretch_request is not None
        and window_size is not None
        and team_a
        and team_b
        and (head_to_head or team_stretch_request.get("meeting"))
        and not player
    ):
        # "Lakers vs Celtics head to head best 10 game stretch": a stretch inside
        # their meetings is not built; refuse rather than compare whole seasons.
        route = "team_stretch_leaderboard"
        notes.append(
            "unsupported_boundary: rolling stretches within head-to-head games are not "
            "supported yet; ask for each team's best stretch or their head-to-head record"
        )
        route_kwargs = _unsupported_route_kwargs(
            "head_to_head_stretch",
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
    elif (
        window_size is not None
        and stretch_names_players
        and not player
        and (len((team_stretch_request or {}).get("subjects", [])) >= 2 or (team_a and team_b))
    ):
        # "which Lakers and Celtics player": one team per player ranking, so refuse
        # rather than rank one team's players.
        route = "player_stretch_leaderboard"
        route_kwargs = _unsupported_route_kwargs(
            "multi_team_player_stretch",
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
            window_size=window_size,
            stretch_metric=stretch_metric,
            limit=top_n or 10,
        )
    elif (
        window_size is not None
        and stretch_metric is not None
        and not player_a
        and not player_b
        and not team_a
        and not team_b
        and not (team and player is None and not stretch_names_players)
        and parsed.get("stretch_player_group")
        and not player
    ):
        # "best stretch by a rookie": the stretch ranking cannot narrow to a
        # player group, so refuse rather than rank every player.
        route = "player_stretch_leaderboard"
        notes.append(
            f"unsupported_boundary: stretches limited to {parsed['stretch_player_group']} "
            "are not supported yet; no all-player ranking was substituted"
        )
        route_kwargs = _unsupported_route_kwargs(
            "player_group_stretch",
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
            window_size=window_size,
            stretch_metric=stretch_metric,
            limit=top_n or 10,
        )
    elif (
        window_size is not None
        and stretch_metric is not None
        and not player_a
        and not player_b
        and not team_a
        and not team_b
        and not (team and player is None and not stretch_names_players)
    ):
        route = "player_stretch_leaderboard"
        route_kwargs = {
            "worst": bool(parsed.get("stretch_worst")),
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "player": player,
            "team": team,
            "opponent": opponent,
            "opponent_player": opponent_player,
            "without_player": without_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "last_n": last_n,
            "window_size": window_size,
            "stretch_metric": stretch_metric,
            "dedupe_players": stretch_display_mode == "players",
            "limit": top_n or 10,
        }

    # ---------------------------------------------------------------------------
    # Season-high / single-game-best routing
    # ---------------------------------------------------------------------------
    elif (
        season_high_intent
        and top_team_game_intent
        and not player
        and not player_a
        and not player_b
        and not (
            _rank_elig := assess_leaderboard_request(parsed, ranking_mode=SINGLE_GAME_RANKING)
        ).authorized
    ):
        # Ranked team games still need a named metric: "best team performances"
        # says which games to look at, not what makes one best.
        route = "top_team_games"
        route_kwargs, _note = _ranking_refusal_kwargs(
            _rank_elig,
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
        notes.append(_note)
    elif (
        season_high_intent and top_team_game_intent and not player and not player_a and not player_b
    ):
        route = "top_team_games"
        route_kwargs = {
            **_top_games_span(season, start_season, end_season, season_type),
            # Non-None: the eligibility guard above refuses an unanchored request.
            "stat": anchored_leaderboard_metric(parsed),
            "limit": game_top_n or 10,
            "season_type": season_type,
            # "fewest points by a team in a game" ranks from the bottom.
            "ascending": bool(_FEWEST_WORDS.search(q)),
            "start_date": start_date,
            "end_date": end_date,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "last_n": last_n,
            "opponent": opponent,
        }
        notes.append(
            "default: top team games ranked by " + str(anchored_leaderboard_metric(parsed))
        )
    elif season_high_intent and player and not player_a and not player_b:
        # Single player season-high: "Cade Cunningham season high"
        # Route to finder, limit 1, sort by stat descending
        route = "player_game_finder"
        route_kwargs = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "player": player,
            "team": team,
            "opponent": opponent,
            "opponent_player": opponent_player,
            "without_player": without_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            # "<player> season high" is a documented shorthand for the player's
            # best scoring game, listed in the query catalog and guide. Points
            # here is the request, not a substitute for one.
            "stat": stat or SCORING_SHORTHAND,
            "min_value": min_value,
            "max_value": max_value,
            "limit": game_top_n or 5,
            "sort_by": "stat",
            "ascending": False,
            "last_n": last_n,
        }
        notes.append("season_high: showing top single-game performances")
    elif (
        season_high_intent
        and not player
        and not player_a
        and not player_b
        and not team
        and not team_a
        and not team_b
        and not (
            _rank_elig := assess_leaderboard_request(parsed, ranking_mode=SINGLE_GAME_RANKING)
        ).authorized
    ):
        route = "top_player_games"
        route_kwargs, _note = _ranking_refusal_kwargs(
            _rank_elig,
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
        notes.append(_note)
    elif (
        season_high_intent
        and not player
        and not player_a
        and not player_b
        and not team
        and not team_a
        and not team_b
    ):
        # League-wide season-high: "highest scoring games this season"
        route = "top_player_games"
        route_kwargs = {
            **_top_games_span(season, start_season, end_season, season_type),
            # Non-None: the eligibility guard above refuses an unanchored request.
            "stat": anchored_leaderboard_metric(parsed),
            "limit": game_top_n or 10,
            "season_type": season_type,
            "ascending": False,
            "start_date": start_date,
            "end_date": end_date,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "last_n": last_n,
            "opponent": opponent,
        }
        notes.append("season_high: league-wide top single-game performances")
    # ---------------------------------------------------------------------------
    # Distinct player/team count routing
    # ---------------------------------------------------------------------------
    elif (
        distinct_player_count
        # "how many players have had 5 straight 20 point games" counts
        # players with a streak that long (league streak route below).
        and not (streak_request and streak_request.get("min_streak_length"))
    ) and (
        occurrence_event
        or (stat and (min_value is not None or max_value is not None))
        or len(parsed.get("compound_occurrence_conditions") or []) >= 2
        or (contains_boolean_or(q) or "(" in q or ")" in q)
    ):
        # "How many players have had a 40 point game this season?"
        # "How many players scored 40 points this season?"
        route = "player_occurrence_leaders"
        from nbatools.commands._seasons import default_end_season

        special_event = (
            occurrence_event.get("special_event") if isinstance(occurrence_event, dict) else None
        )
        compound_conditions = list(parsed.get("compound_occurrence_conditions") or [])
        compound = len(compound_conditions) >= 2
        route_kwargs = {
            # "this season" carries no explicit season of its own.
            "season": season
            or (None if start_season or end_season else default_end_season(season_type)),
            "start_season": start_season,
            "end_season": end_season,
            "season_type": season_type,
            "stat": None if special_event or compound else stat,
            "min_value": None if special_event or compound else min_value,
            "max_value": None if special_event or compound else max_value,
            "special_event": special_event,
            "occurrence_event": occurrence_event,
            # "how many players had 30 points and 10 rebounds": every condition
            # must hold in the same game.
            "conditions": compound_conditions if compound else None,
            "limit": None,
            "team": team,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "start_date": start_date,
            "end_date": end_date,
            "opponent": opponent,
            # "how many players had 30 off the bench" counts bench games only.
            "role": detect_role(q),
            "min_occurrences": extract_min_occurrences(q),
        }
        # Metadata (the Role chip and the count headline) reads parsed.
        parsed["role"] = route_kwargs["role"]
        parsed["min_occurrences"] = route_kwargs["min_occurrences"]
        notes.append("distinct_count: counting distinct players meeting condition")
    elif (
        team
        and team_streak_request
        and not team_a
        and not team_b
        and not player
        and not player_a
        and not player_b
    ):
        route = "team_streak_finder"
        route_kwargs = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "season_type": season_type,
            "team": team,
            "opponent": opponent,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "start_date": start_date,
            "end_date": end_date,
            "last_n": last_n,
            "stat": team_streak_request.get("stat"),
            "min_value": team_streak_request.get("min_value"),
            "max_value": team_streak_request.get("max_value"),
            "special_condition": team_streak_request.get("special_condition"),
            "min_streak_length": team_streak_request.get("min_streak_length"),
            "longest": team_streak_request.get("longest", False),
            "current": bool(team_streak_request.get("current")),
            "limit": 25,
            "conditions": team_streak_request.get("conditions"),
        }
        _fires, _note = streak_default_window(parsed)
        if _fires:
            notes.append(_note)
    # ---------------------------------------------------------------------------
    # Playoff / record / decade routing cluster
    # ---------------------------------------------------------------------------
    elif (ppr := try_playoff_record_route(parsed)) is not None:
        route, route_kwargs = ppr
        if route == "playoff_matchup_history" and route_kwargs.get("start_season"):
            # The pair's whole playoff history ran, not the latest postseason.
            notes[:] = [n for n in notes if not n.startswith("no season specified: defaulted")]
            # Metadata (the season chip) reads these, so publish the window run.
            parsed["season"] = None
            parsed["start_season"] = route_kwargs["start_season"]
            parsed["end_season"] = route_kwargs["end_season"]
    elif (
        opponent_division_boundary
        and record_intent
        and not any([player, player_a, player_b, team_a, team_b])
        and not supported_opponent_division_record_scope
    ):
        notes.append(
            "unsupported_boundary: opponent-division filters are not supported "
            "for this record scope"
        )
        if team:
            route = "team_record"
            route_kwargs = {
                "team": team,
                "season": season,
                "start_season": start_season,
                "end_season": end_season,
                "season_type": season_type,
                "opponent": opponent,
                "without_player": without_player,
                "home_only": home_only,
                "away_only": away_only,
                "wins_only": wins_only,
                "losses_only": losses_only,
                "stat": stat,
                "min_value": min_value,
                "max_value": max_value,
                "start_date": start_date,
                "end_date": end_date,
                "opponent_division": opponent_division,
                "unsupported_filters": ["opponent_division"],
            }
        else:
            route = "team_record_leaderboard"
            route_kwargs = {
                "season": season,
                "start_season": start_season,
                "end_season": end_season,
                "season_type": season_type,
                "stat": "win_pct",
                "opponent": opponent,
                "without_player": without_player,
                "home_only": home_only,
                "away_only": away_only,
                "wins_only": wins_only,
                "losses_only": losses_only,
                "limit": top_n or 10,
                "ascending": False,
                "start_date": start_date,
                "end_date": end_date,
                "opponent_division": opponent_division,
                "unsupported_filters": ["opponent_division"],
            }
    elif (
        team_bench_scoring_boundary
        and team
        and not any([player, player_a, player_b, team_a, team_b])
    ):
        route = "game_finder"
        notes.append(
            "unsupported_boundary: team bench scoring is not supported by the "
            "current team game finder contract"
        )
        # Refusal path: carry whatever stat the query named, never a stand-in.
        route_kwargs = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "team": team,
            "opponent": opponent,
            "with_player": with_player,
            "without_player": without_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "limit": 25,
            "sort_by": "stat",
            "ascending": False,
            "last_n": last_n,
            "unsupported_filters": ["team_bench_scoring"],
        }
    elif split_type and player and not player_a and not player_b:
        route = "player_split_summary"
        # The split divides the same sample the player summary describes, so
        # every summary filter travels with it (the split axis is dropped by
        # the route itself).
        route_kwargs = {
            "split": split_type,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "player": player,
            "team": team,
            "opponent": opponent,
            "opponent_player": opponent_player,
            "without_player": without_player,
            "with_player": with_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "last_n": last_n,
            "special_event": special_event,
            **_month_rank_kwargs(parsed, split_type),
            **_season_split_kwargs(parsed, split_type),
        }
    elif split_type and team and not team_a and not team_b:
        route = "team_split_summary"
        route_kwargs = {
            "split": split_type,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "team": team,
            "opponent": opponent,
            "without_player": without_player,
            "with_player": with_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "last_n": last_n,
            **_month_rank_kwargs(parsed, split_type),
            **_season_split_kwargs(parsed, split_type),
        }
    elif player_a and player_b and bare_player_vs_player:
        route = "player_compare"
        route_kwargs = {
            "player_a": player_a,
            "player_b": player_b,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "team": team,
            "opponent": opponent,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "last_n": last_n,
            "head_to_head": head_to_head,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "ambiguous_intent": "bare_player_vs_player",
            "clarification_options": [
                {
                    "intent": "player_stat_comparison",
                    "query": f"Compare {player_a} and {player_b} this season",
                },
                {
                    "intent": "player_head_to_head",
                    "query": f"{player_a} head-to-head vs {player_b}",
                },
                {
                    "intent": "player_opponent_games",
                    "query": f"{player_a} stats vs {player_b}",
                },
            ],
        }
        notes.append(
            "ambiguous_query: bare player-vs-player phrasing can mean stat "
            "comparison, head-to-head games, or player-opponent stats; add "
            "comparison, head-to-head, or stats wording"
        )
    elif player_a and player_b:
        route = "player_compare"
        route_kwargs = {
            "player_a": player_a,
            "player_b": player_b,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "team": team,
            "opponent": opponent,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "last_n": last_n,
            "head_to_head": head_to_head,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
        }
    # ---------------------------------------------------------------------------
    # ---------------------------------------------------------------------------
    # Record-oriented routing: team-vs-team matchup record
    #
    # Rule: two teams + any W/L-outcome keyword (record, win, lose, record,
    # head-to-head, matchup) → team_matchup_record.
    # Without a record-intent keyword the query is treated as a side-by-side
    # stat comparison → team_compare.
    # The ``record_intent`` flag (set by ``detect_record_intent``) is the
    # canonical gate; do not add duplicate guards here.
    # ---------------------------------------------------------------------------
    elif (
        team_a
        and team_b
        and (record_intent or _all_time_team_matchup(parsed))
        and not _joined_team_pair(parsed)
    ):
        route = "team_matchup_record"
        route_kwargs = {
            "team_a": team_a,
            "team_b": team_b,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
        }
    elif team_a and team_b:
        # Two teams without a record-intent keyword → side-by-side stat comparison.
        route = "team_compare"
        route_kwargs = {
            "team_a": team_a,
            "team_b": team_b,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "opponent": opponent,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "last_n": last_n,
            "head_to_head": head_to_head or _team_vs_team_meetings(parsed),
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
        }
    elif player and streak_request and not player_a and not player_b:
        route = "player_streak_finder"
        route_kwargs = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "season_type": season_type,
            "player": player,
            "team": team,
            "opponent": opponent,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "start_date": start_date,
            "end_date": end_date,
            "last_n": last_n,
            "stat": streak_request.get("stat"),
            "min_value": streak_request.get("min_value"),
            "max_value": streak_request.get("max_value"),
            "special_condition": streak_request.get("special_condition"),
            "min_streak_length": streak_request.get("min_streak_length"),
            "longest": streak_request.get("longest", False),
            "current": bool(streak_request.get("current")),
            "limit": 25,
        }
        if streak_request.get("conditions"):
            route_kwargs["conditions"] = streak_request["conditions"]
        _fires, _note = streak_default_window(parsed)
        if _fires:
            notes.append(_note)
    elif (league_streak := try_league_streak_route(parsed)) is not None:
        route, route_kwargs = league_streak
        _fires, _note = streak_default_window(parsed)
        if _fires:
            notes.append(_note.replace("team streak", "league streak ranking"))
    elif (
        "top" in q
        and "games" in q
        and player is None
        and team is None
        and team_a is None
        and team_b is None
        and ("scoring" in q or stat is not None)
        and not leaderboard_intent
    ):
        # The condition already requires "scoring" or an explicit stat, so the
        # metric below is the one the query named, not a stand-in for none.
        route = "top_player_games"
        route_kwargs = {
            **_top_games_span(season, start_season, end_season, season_type),
            # Non-None: the eligibility guard above refuses an unanchored request.
            "stat": anchored_leaderboard_metric(parsed),
            "limit": top_n or 10,
            "season_type": season_type,
            "ascending": False,
            "start_date": start_date,
            "end_date": end_date,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "last_n": last_n,
            "opponent": opponent,
        }
        notes.append("default: top games ranked by " + str(stat or SCORING_SHORTHAND))
    elif (
        top_team_game_intent
        and not player
        and not player_a
        and not player_b
        and not (
            _rank_elig := assess_leaderboard_request(parsed, ranking_mode=SINGLE_GAME_RANKING)
        ).authorized
    ):
        route = "top_team_games"
        route_kwargs, _note = _ranking_refusal_kwargs(
            _rank_elig,
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
        notes.append(_note)
    elif top_team_game_intent and not player and not player_a and not player_b:
        # Expanded trigger: catches "highest-scoring team games", "best team
        # performances", "biggest team scoring nights" in addition to the
        # literal "top team" / "top ... team games" phrasings.
        route = "top_team_games"
        route_kwargs = {
            **_top_games_span(season, start_season, end_season, season_type),
            # Non-None: the eligibility guard above refuses an unanchored request.
            "stat": anchored_leaderboard_metric(parsed),
            "limit": top_n or 10,
            "season_type": season_type,
            # "fewest points by a team in a game" ranks from the bottom.
            "ascending": bool(_FEWEST_WORDS.search(q)),
            "start_date": start_date,
            "end_date": end_date,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "last_n": last_n,
            "opponent": opponent,
        }
        notes.append(
            "default: top team games ranked by " + str(anchored_leaderboard_metric(parsed))
        )
    # ---------------------------------------------------------------------------
    # Occurrence routing cluster (compound + single leaderboard)
    # ---------------------------------------------------------------------------
    elif (ocr := try_compound_occurrence_route(parsed)) is not None:
        route, route_kwargs = ocr
        # "most triple doubles off the bench": the leaderboard counts only games
        # in that role (dropping it ranked every game).
        occurrence_role = (
            _league_occurrence_role(q)
            if route == "player_occurrence_leaders"
            and not route_kwargs.get("role")
            and not route_kwargs.get("player")
            else None
        )
        if occurrence_role:
            route_kwargs["role"] = occurrence_role
            parsed["role"] = occurrence_role
            notes.append(
                f"role_leaderboard: filtered to {occurrence_role} games using trusted "
                "starter-role data"
            )
    elif (lgf := try_league_game_finder_route(parsed)) is not None:
        route, route_kwargs = lgf
    # ---------------------------------------------------------------------------
    # Record-leaderboard routing cluster
    # ---------------------------------------------------------------------------
    elif (rlr := try_record_leaderboard_route(parsed)) is not None:
        route, route_kwargs, rl_notes = rlr
        notes.extend(rl_notes)
    elif (
        team_leader_stat is not None
        and team
        and not player
        and not player_a
        and not player_b
        and not team_a
        and not team_b
        and not (
            _team_elig := assess_leaderboard_request(parsed, metric=team_leader_stat)
        ).authorized
    ):
        # Same rule as the league-wide gate, on the route that would otherwise
        # answer. "Lakers record without their leading scorer" anchors a metric
        # through "leading scorer", but the record intent and the availability
        # clause are things this ranking cannot express - returning the team's
        # top five scorers answers a different question.
        route = "season_leaders"
        route_kwargs, _note = _ranking_refusal_kwargs(
            _team_elig,
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
            team=team,
        )
        notes.append(_note)
    elif (
        team_leader_stat is not None
        and team
        and not player
        and not player_a
        and not player_b
        and not team_a
        and not team_b
    ):
        # Team-scoped player leader ("Lakers leading scorer"): the team's
        # top players for the stat, leader first.
        route = "season_leaders"
        notes.append(f"team_scoped_leader: top {team} players ranked by the requested stat")
        span = bool(start_season and end_season)
        route_kwargs = {
            # "Lakers leading scorer since 2023" is the span, not one season
            # beside it (both together found no data).
            "season": None if span else season or default_season_for_context(season_type),
            "stat": team_leader_stat,
            "limit": top_n or 5,
            "season_type": season_type,
            "min_games": min_games or 1,
            # "Lakers worst free throw shooters" ranks a shooting rate from the
            # bottom; a scorer or rebounder board stays leader first.
            "ascending": (team_leader_stat in LOWER_IS_BETTER_STATS)
            != bool(
                team_leader_stat in _TEAM_LEADER_RATES
                and re.search(r"\b(?:worst|lowest|bottom)\b", q)
            ),
            "start_date": start_date,
            "end_date": end_date,
            "start_season": start_season,
            "end_season": end_season,
            "team": team,
            # "Lakers best three point shooters vs the Celtics" (it was dropped).
            "opponent": opponent,
            # "Lakers leading scorer last 5 games": the team's last 5 games.
            "team_last_n": last_n,
        }
        if _team_span_total(q, route_kwargs, team_leader_stat):
            # "Lakers all-time leading scorer": the most total points.
            route_kwargs["stat"] = f"{team_leader_stat}_total"
    elif (
        sophomore_leaderboard_boundary
        and not any([player, player_a, player_b, team, team_a, team_b])
        and not (_rank_elig := assess_leaderboard_request(parsed)).authorized
    ):
        # A specialized population says who to rank, never what to rank
        # them by. This branch used to end its metric resolution in
        # `or "pts"`, so "sophomore leaders" ranked by points
        # nobody asked for. Same decision as every other ranking branch.
        route = "season_leaders"
        route_kwargs, _note = _ranking_refusal_kwargs(
            _rank_elig,
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
        notes.append(_note)
    elif sophomore_leaderboard_boundary and not any(
        [player, player_a, player_b, team, team_a, team_b]
    ):
        # Sophomore leaderboards: roster experience_years == 1 per season.
        route = "season_leaders"
        notes.append(
            "sophomore_leaderboard: filtered to players with 1 year of "
            "roster experience in each season"
        )
        route_kwargs = {
            "season": season or default_season_for_context(season_type),
            "stat": season_leaderboard_stat(parsed),
            "limit": top_n or 10,
            "season_type": season_type,
            "min_games": min_games or 1,
            "ascending": wants_ascending_leaderboard(q),
            "start_date": start_date,
            "end_date": end_date,
            "start_season": start_season,
            "end_season": end_season,
            "opponent": opponent,
            "position": position_filter,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "last_n": last_n,
            "sophomores_only": True,
        }
    elif (
        rookie_leaderboard_boundary
        and not any([player, player_a, player_b, team, team_a, team_b])
        and not (_rank_elig := assess_leaderboard_request(parsed)).authorized
    ):
        # A specialized population says who to rank, never what to rank
        # them by. This branch used to end its metric resolution in
        # `or "pts"`, so "rookie leaders" ranked by points
        # nobody asked for. Same decision as every other ranking branch.
        route = "season_leaders"
        route_kwargs, _note = _ranking_refusal_kwargs(
            _rank_elig,
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
        notes.append(_note)
    elif rookie_leaderboard_boundary and not any(
        [player, player_a, player_b, team, team_a, team_b]
    ):
        # Rookie leaderboards: roster experience_years == 0 per season.
        route = "season_leaders"
        notes.append(
            "rookie_leaderboard: filtered to players with 0 years of "
            "roster experience in each season"
        )
        route_kwargs = {
            "season": season or default_season_for_context(season_type),
            "stat": season_leaderboard_stat(parsed),
            "limit": top_n or 10,
            "season_type": season_type,
            "min_games": min_games or 1,
            "ascending": wants_ascending_leaderboard(q),
            "start_date": start_date,
            "end_date": end_date,
            "start_season": start_season,
            "end_season": end_season,
            "opponent": opponent,
            "position": position_filter,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "last_n": last_n,
            "rookies_only": True,
        }
    elif (
        role_leaderboard_boundary
        and not any([player, player_a, player_b, team, team_a, team_b])
        and not (_rank_elig := assess_leaderboard_request(parsed)).authorized
    ):
        # A specialized population says who to rank, never what to rank
        # them by. This branch used to end its metric resolution in
        # `or "pts"`, so "starter leaders" ranked by points
        # nobody asked for. Same decision as every other ranking branch.
        route = "season_leaders"
        route_kwargs, _note = _ranking_refusal_kwargs(
            _rank_elig,
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
        notes.append(_note)
    elif role_leaderboard_boundary and not any([player, player_a, player_b, team, team_a, team_b]):
        # Starter/bench leaderboards run against trusted per-game starter
        # flags; seasons without that coverage refuse inside the command.
        leaderboard_role = detect_role(q)
        route = "season_leaders"
        route_kwargs = {
            "season": season or default_season_for_context(season_type),
            "stat": season_leaderboard_stat(parsed),
            "limit": top_n or 10,
            "season_type": season_type,
            "min_games": min_games or 1,
            "ascending": wants_ascending_leaderboard(q),
            "start_date": start_date,
            "end_date": end_date,
            "start_season": start_season,
            "end_season": end_season,
            "opponent": opponent,
            "position": position_filter,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "last_n": last_n,
        }
        if leaderboard_role is not None:
            notes.append(
                f"role_leaderboard: filtered to {leaderboard_role} games "
                f"using trusted starter-role data"
            )
            route_kwargs["role"] = leaderboard_role
        else:
            notes.append(
                "unsupported_boundary: starter/bench phrasing did not resolve to a role filter"
            )
            route_kwargs["unsupported_filters"] = ["role_leaderboard"]
    elif (
        opponent_conference_geography_boundary
        and team
        and record_intent
        and not any([team_a, team_b])
    ):
        route = "team_record"
        notes.append(
            "unsupported_boundary: east/west coast geography filters are not "
            "supported as opponent-conference record filters"
        )
        route_kwargs = {
            "team": team,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "season_type": season_type,
            "opponent": opponent,
            "opponent_division": opponent_division,
            "with_player": with_player,
            "without_player": without_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "start_date": start_date,
            "end_date": end_date,
            "unsupported_filters": ["opponent_conference"],
        }
    elif opponent_conference_boundary and team and record_intent and not any([team_a, team_b]):
        route = "team_record"
        route_kwargs = {
            "team": team,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "season_type": season_type,
            "opponent": opponent,
            "opponent_conference": opponent_conference,
            "without_player": without_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "start_date": start_date,
            "end_date": end_date,
            "opponent_division": opponent_division,
        }
    elif (
        _single_team_advanced_stat_summary_boundary(parsed)
        and not start_date
        and not end_date
        and not start_season
        and not end_season
        and not opponent
        and not (home_only or away_only or wins_only or losses_only)
        and last_n is None
    ):
        # Single-team season advanced-stat scalar ("wolves defensive
        # rating"): answer from the full team leaderboard so the value
        # arrives with its league rank.
        route = "season_team_leaders"
        notes.append(
            "single_team_advanced_stat: answered from the full team "
            "leaderboard with league rank context"
        )
        route_kwargs = {
            "season": season,
            "stat": stat,
            "limit": 30,
            "season_type": season_type,
            "min_games": min_games or 1,
            "ascending": stat in LOWER_IS_BETTER_STATS,
        }
    elif _single_team_advanced_stat_summary_boundary(parsed):
        route = "game_summary"
        notes.append(
            "unsupported_boundary: single-team advanced-stat summaries with "
            "date windows or game filters are not supported"
        )
        route_kwargs = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "team": team,
            "opponent": opponent,
            "without_player": without_player,
            "with_player": with_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "last_n": last_n,
            "unsupported_filters": ["single_team_advanced_stat_summary"],
        }
    elif (
        _specific_date_top_scorer_intent(q, start_date, end_date)
        and not player
        and not team
        and not player_a
        and not player_b
        and not team_a
        and not team_b
    ):
        route = "top_player_games"
        route_kwargs = {
            **_top_games_span(season, start_season, end_season, season_type),
            "stat": "pts",
            "limit": top_n or 10,
            "season_type": season_type,
            "ascending": False,
            "start_date": start_date,
            "end_date": end_date,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "last_n": last_n,
            "opponent": opponent,
        }
        notes.append("specific_date_top_scorer: using game-level top performances")
    elif (
        not player
        and not team
        and not player_a
        and not player_b
        and not team_a
        and not team_b
        and stat is not None
        and min_value is not None
        and not leaderboard_intent
        and not team_leaderboard_intent
        and not occurrence_event
        and re.search(r"^\s*(?:who|which\s+players?)\b", q)
    ):
        # League-wide threshold games: "who dropped 40 this week",
        # "who scored 40+ points this season" — list every qualifying
        # game, not a capped top-10.
        route = "top_player_games"
        route_kwargs = {
            **_top_games_span(season, start_season, end_season, season_type),
            "stat": stat,
            "limit": 100,
            "season_type": season_type,
            "ascending": False,
            "start_date": start_date,
            "end_date": end_date,
            "min_value": min_value,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "last_n": last_n,
            "opponent": opponent,
        }
        notes.append("league_threshold_games: listing all games at or above the threshold")
    elif (
        not player
        and not team
        and not player_a
        and not player_b
        and not team_a
        and not team_b
        and not stat
        and not leaderboard_intent
        and not team_leaderboard_intent
        and (opponent_quality or clutch)
    ):
        # A bare context fragment: clutch or opponent-quality with nothing to
        # apply it to. This used to hand the leaderboard ``stat="pts"`` so the
        # route had something to rank, which invented a metric the question
        # never named - the same defect the eligibility gate below exists to
        # stop, reached by a branch that runs before it. Naming a stat would
        # not rescue these either: with no player, team, or population there is
        # no ranking request to complete, so the request is unclear rather than
        # merely metric-less.
        route = "season_leaders"
        route_kwargs = _unsupported_route_kwargs(
            LEADERBOARD_REQUEST_UNCLEAR,
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
        notes.append(
            "unsupported_boundary: "
            f"{'clutch' if clutch else 'opponent-quality'} context was requested with "
            "no player, team, or stat to apply it to; no substituted leaderboard was "
            "returned"
        )
    elif (_lb := metric_only_leaderboard_default(parsed))[0] and not (
        _elig := assess_leaderboard_request(parsed)
    ).authorized:
        # A league-wide ranking was requested, and it is not one this product
        # can answer: either no metric was named, or the aggregation asked for
        # is not the one leaderboards compute, or part of the question is
        # outside the stat-shaped grammar. Ranking by points anyway would be a
        # confident answer to a different question.
        route = "season_team_leaders" if team_leaderboard_intent else "season_leaders"
        # No substituted ranking metric reaches the blocked route.
        route_kwargs, _note = _ranking_refusal_kwargs(
            _elig,
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
        notes.append(_note)
    elif _lb[0]:
        # No subject entity → league-wide leaderboard default (spec §15.2),
        # reached only once the request is eligible.
        notes.append(_lb[1])
        # For leaderboards, prefer multi-season params if available
        lb_season = season
        lb_start_season = start_season
        lb_end_season = end_season
        if not lb_season and not lb_start_season and not lb_end_season:
            lb_season = default_season_for_context(season_type)

        lb_ascending = wants_ascending_leaderboard(q)

        # Smart ascending for stats where lower = better:
        # "best defensive teams" → def_rating ascending (lower is better)
        # "best/lowest turnover teams" → turnovers ascending
        # But "worst defensive teams" → def_rating descending (higher = worse)
        if team_leaderboard_intent:
            # Non-None: the eligibility gate above refuses an unanchored request.
            leaderboard_stat = season_leaderboard_stat(parsed)

            # Semantic ascending for lower-is-better stats
            if _ranks_lower_is_better(leaderboard_stat):
                if re.search(r"\b(best|top|lowest|fewest|least)\b", q):
                    lb_ascending = True
                elif re.search(r"\b(worst|most|highest)\b", q):
                    lb_ascending = False

            # Season-advanced-only team stats blocked in date-window/multi-season
            route = "season_team_leaders"
            route_kwargs = {
                "season": lb_season,
                "stat": leaderboard_stat,
                "limit": top_n or 10,
                "season_type": season_type,
                "min_games": min_games or 1,
                "ascending": lb_ascending,
                "start_date": start_date,
                "end_date": end_date,
                "start_season": lb_start_season,
                "end_season": lb_end_season,
                "opponent": opponent,
                "home_only": home_only,
                "away_only": away_only,
                "wins_only": wins_only,
                "losses_only": losses_only,
                "last_n": last_n,
            }
            route_kwargs.update(_min_attempts_kwargs(parsed, leaderboard_stat, team=True))
        elif "team" in q or "teams" in q:
            leaderboard_stat = season_leaderboard_stat(parsed)
            route = "season_team_leaders"
            route_kwargs = {
                "season": lb_season,
                "stat": leaderboard_stat,
                "limit": top_n or 10,
                "season_type": season_type,
                "min_games": min_games or 1,
                "ascending": lb_ascending,
                "start_date": start_date,
                "end_date": end_date,
                "start_season": lb_start_season,
                "end_season": lb_end_season,
                "opponent": opponent,
                "home_only": home_only,
                "away_only": away_only,
                "wins_only": wins_only,
                "losses_only": losses_only,
                "last_n": last_n,
            }
            route_kwargs.update(_min_attempts_kwargs(parsed, leaderboard_stat, team=True))
        else:
            leaderboard_stat = season_leaderboard_stat(parsed)

            # Semantic ascending for lower-is-better stats
            if _ranks_lower_is_better(leaderboard_stat):
                if re.search(r"\b(best|top|lowest|fewest|least)\b", q):
                    lb_ascending = True
                elif re.search(r"\b(worst|most|highest)\b", q):
                    lb_ascending = False

            route = "season_leaders"
            route_kwargs = {
                "season": lb_season,
                "stat": leaderboard_stat,
                "limit": top_n or 10,
                "season_type": season_type,
                "min_games": min_games or 1,
                "ascending": lb_ascending,
                "start_date": start_date,
                "end_date": end_date,
                "start_season": lb_start_season,
                "end_season": lb_end_season,
                "opponent": opponent,
                "position": position_filter,
                "home_only": home_only,
                "away_only": away_only,
                "wins_only": wins_only,
                "losses_only": losses_only,
                "last_n": last_n,
            }
            route_kwargs.update(_min_attempts_kwargs(parsed, leaderboard_stat))
    # ---------------------------------------------------------------------------
    # Team-record player availability routing
    # ---------------------------------------------------------------------------
    elif (
        team
        and team_record_availability_intent
        and (
            played_pair
            or parsed.get("mixed_availability_requested")
            or requested_availability_pair(q)
            or _multi_player_availability_boundary(q)
        )
    ):
        # Preserve the team record and every availability predicate. Only a
        # complete pair reading can replace the default unsupported marker.
        route = "team_record"
        notes.append(
            "unsupported_boundary: multi-player availability filters are outside "
            "the current record execution boundary"
        )
        route_kwargs = {
            "team": team,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "season_type": season_type,
            "opponent": opponent,
            "with_player": with_player,
            "without_player": without_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "start_date": start_date,
            "end_date": end_date,
            "unsupported_filters": ["multi_player_availability"],
        }
        mixed = parsed.get("mixed_availability") if not player else None
        pair = (
            mixed
            or played_pair
            or availability_pair(
                q,
                team=team,
                player=None,
                season=season,
                start_season=start_season,
                end_season=end_season,
                season_type=season_type,
                season_list=parsed.get("season_list"),
            )
        )
        if explicit_original_pair_marker and not pair:
            # An unsupported conjunction/disjunction still owns its requested
            # original population; OR execution must not reparse a cohort-first
            # branch after losing this scope.
            parsed["last_n_scope"] = route_kwargs["last_n_scope"] = "original_window"
        if pair:
            # "Lakers record with LeBron and Davis": the games both played.
            route_kwargs.update(with_player=None, without_player=None, unsupported_filters=[])
            if mixed:
                route_kwargs.update(
                    with_player=mixed.name("with"), without_player=mixed.name("without")
                )
                if opponent and re.search(r"\b(?:while|when)\b", q):
                    # Accepted explicit-matchup participant clauses keep each
                    # actor's qualified side; bare WITH/WITHOUT stays TEAM.
                    route_kwargs["participation_scope"] = "legacy"
            else:
                route_kwargs[f"{pair.mode}_player"] = pair.players
            applied_pair = pair
            if played_pair:
                # The named players are predicates of the explicit team record.
                parsed.update(player=None, with_player=pair.players, without_player=None)
                route_kwargs["participation_scope"] = "legacy"
            notes.pop()
            original_mixed_window = bool(mixed and explicit_original_pair_marker)
            if original_mixed_window:
                parsed["last_n_scope"] = route_kwargs["last_n_scope"] = "original_window"
            if (
                (played_pair or original_mixed_window)
                and (
                    last_n is not None
                    or explicit_qualifying_pair_window
                    or explicit_original_pair_marker
                )
                and (
                    last_n is None
                    or len(
                        re.findall(
                            r"\blast\s+(?:\d+|original|qualifying|game|meeting|matchup)\b", q
                        )
                    )
                    > 1
                    or (
                        explicit_original_pair_marker
                        and parsed.get("last_n_scope") != "original_window"
                    )
                    or (original_mixed_window and not original_pair_window)
                    or parsed.get("season_defaulted")
                    or not season
                    or start_season
                    or end_season
                    or not isinstance(opponent, str)
                    and not (mixed and opponent is None)
                    or quarter is not None
                    or half is not None
                    or wins_only
                    or losses_only
                    or clutch
                    or parsed.get("series_situation")
                    or back_to_back
                    or rest_days is not None
                    or one_possession
                    or nationally_televised
                )
            ):
                # Temporal promotion preserves the explicit single-season,
                # whole-game sample and every requested context.
                route_kwargs["unsupported_filters"] = ["multi_player_availability"]
                notes.append("Temporal participation composition is not yet supported")
    elif (
        team
        and team_record_availability_intent
        and (unresolved_with_player or unresolved_without_player)
    ):
        route = "team_record"
        raw_fragment = unresolved_with_player or unresolved_without_player
        notes.append(
            "unsupported_boundary: requested availability player could not be resolved; "
            "no broad team record was returned"
        )
        route_kwargs = {
            "team": team,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "season_type": season_type,
            "opponent": opponent,
            "with_player": with_player,
            "without_player": without_player,
            "unresolved_availability_player": raw_fragment,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "start_date": start_date,
            "end_date": end_date,
            "unsupported_filters": ["unresolved_player_availability"],
        }
    elif (
        team
        and team_record_availability_intent
        and not without_player
        and (with_player or (parsed.get("status_condition_spans") and count_intent and not player))
    ):
        # A requested team win count keeps its operation even when an
        # unavailable status actor is correctly excluded from played cohorts.
        route = "team_record"
        route_kwargs = {
            "team": team,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "season_type": season_type,
            "opponent": opponent,
            "with_player": with_player,
            "without_player": without_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "start_date": start_date,
            "end_date": end_date,
        }
    # ---------------------------------------------------------------------------
    # Single-player special-event occurrence count
    # ---------------------------------------------------------------------------
    elif (oco := try_occurrence_count_route(parsed)) is not None:
        route, route_kwargs = oco
    elif (
        (finder_intent or (count_intent and not _asks_average(q, min_value, max_value)))
        and player
        and not player_a
        and not player_b
    ):
        # Explicit list/count intent overrides summary/range routing; "how
        # many points is he averaging" asks for an average, not a count.
        finder_limit = None if count_intent else (game_top_n or 25)
        route = "player_game_finder"
        route_kwargs = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "player": player,
            "team": team,
            "opponent": opponent,
            "opponent_player": opponent_player,
            "without_player": without_player,
            "special_event": special_event,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "limit": finder_limit,
            "sort_by": "stat" if stat else "game_date",
            "ascending": False,
            "last_n": last_n,
        }
    elif (finder_intent or count_intent) and team and not team_a and not team_b:
        # Explicit list/count intent overrides summary/range routing
        finder_limit = None if count_intent else (game_top_n or 25)
        route = "game_finder"
        route_kwargs = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "team": team,
            "opponent": opponent,
            "without_player": without_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "limit": finder_limit,
            "sort_by": "stat" if stat else "game_date",
            "ascending": False,
            "last_n": last_n,
        }
    elif player and (
        summary_intent
        or career_intent
        or range_intent
        or bool(re.search(r"\brecord\b", q))
        or ("averages" in q)
        or ("average" in q)
        or _asks_average(q, min_value, max_value)
        or (without_player and not player_threshold_finder_default(parsed)[0])
        or parsed.get("stat_context_only")
        or player_stat_context_summary_default(parsed)[0]
        or player_timeframe_summary_default(parsed)[0]
    ):
        route = "player_game_summary"
        _fires, _note = player_stat_context_summary_default(parsed)
        if _fires:
            notes.append(_note)
        _fires, _note = player_timeframe_summary_default(parsed)
        if _fires:
            notes.append(_note)
        route_kwargs = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "player": player,
            "team": team,
            "opponent": opponent,
            "opponent_player": opponent_player,
            "without_player": without_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "last_n": last_n,
            "career_intent": career_intent,
            "special_event": special_event,
        }
    # ---------------------------------------------------------------------------
    # Record-oriented routing: single team record
    #
    # Rule: single team + (explicit record intent OR a without-player clause
    # with no stat filter) → team_record.
    # A "without" clause alone (e.g. "Lakers without LeBron record") qualifies
    # only when the query has no stat threshold, so the result is a W/L record
    # rather than a stat finder.
    # ---------------------------------------------------------------------------
    elif (
        team
        and not team_a
        and not team_b
        and (
            record_intent
            or (without_player and stat is None and re.search(r"\b(?:without|w/o)\b", q))
            or (
                (
                    _team_how_did_do_record_intent(q)
                    # "Lakers last 10 games": how the stretch went is its record
                    # (the record keeps the game log).
                    or (
                        last_n is not None
                        and re.search(r"\blast\s+\d+\b", q)
                        and not summary_intent
                        and not opponent
                        and not player
                        # Wins or losses only, yes/no and "who/what" ask
                        # for the games themselves.
                        and not wins_only
                        and not losses_only
                        and not _GAMES_THEMSELVES.search(q)
                    )
                )
                and not any(
                    [
                        finder_intent,
                        count_intent,
                        leaderboard_intent,
                        team_leaderboard_intent,
                        occurrence_event,
                        season_high_intent,
                        streak_request,
                        team_streak_request,
                        window_size,
                    ]
                )
                and stat is None
                and min_value is None
                and max_value is None
            )
        )
    ):
        route = "team_record"
        route_kwargs = {
            "team": team,
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "season_type": season_type,
            "opponent": opponent,
            "opponent_division": opponent_division,
            "with_player": with_player,
            "without_player": without_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "start_date": start_date,
            "end_date": end_date,
        }
    elif team and (
        summary_intent
        or career_intent
        or range_intent
        or bool(re.search(r"\brecord\b", q))
        or ("averages" in q)
        or ("average" in q)
        or without_player
    ):
        route = "game_summary"
        route_kwargs = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "team": team,
            "opponent": opponent,
            "without_player": without_player,
            "with_player": with_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "last_n": last_n,
        }
    elif player:
        route = "player_game_finder"
        _fires, _note = player_threshold_finder_default(parsed)
        if _fires:
            notes.append(_note)
        route_kwargs = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "player": player,
            "team": team,
            "opponent": opponent,
            "opponent_player": opponent_player,
            "without_player": without_player,
            "special_event": special_event,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "limit": game_top_n or 25,
            "sort_by": "stat" if stat else "game_date",
            "ascending": False,
            "last_n": last_n,
        }
    elif team:
        route = "game_finder"
        route_kwargs = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "team": team,
            "opponent": opponent,
            "without_player": without_player,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "limit": game_top_n or 25,
            "sort_by": "stat" if stat else "game_date",
            "ascending": False,
            "last_n": last_n,
        }
        _fires, _note = team_threshold_finder_default(parsed)
        if _fires:
            notes.append(_note)
    elif not team and not player and (_league_scope := _league_margin_ask(parsed)):
        from nbatools.commands._seasons import EARLIEST_SEASON, default_end_season

        if _league_scope == "all_time":
            # "biggest wins of all time": every season.
            season, start_season = None, EARLIEST_SEASON
            end_season = default_end_season(season_type)
        elif not (season or start_season or end_season or start_date or end_date):
            # "biggest wins": this season, as other game lists default.
            season = default_season_for_context(season_type)
        parsed.update(season=season, start_season=start_season, end_season=end_season)
        route = "game_finder"
        route_kwargs = {
            "season": season,
            "start_season": start_season,
            "end_season": end_season,
            "start_date": start_date,
            "end_date": end_date,
            "season_type": season_type,
            "team": None,
            "opponent": opponent,
            "home_only": home_only,
            "away_only": away_only,
            "wins_only": wins_only,
            "losses_only": losses_only,
            "stat": stat,
            "min_value": min_value,
            "max_value": max_value,
            "limit": game_top_n or 25,
            "sort_by": "game_date",
            "ascending": False,
        }
    elif (_unrouted_compound := unrouted_compound_event_reason(parsed)) is not None:
        # Two stated event conditions and nothing saying what to do with them.
        # Executing one reading of it invents the aggregation the question left
        # out; an unrouted error throws both conditions away. Refuse holding
        # them.
        _compound_unrouted = CompoundEventAuthorization(
            authorized=False,
            reason=_unrouted_compound,
            requested_event_conditions=declared_event_conditions(parsed),
        )
        route = "season_team_leaders" if re.search(r"\bteams?\b", q) else "season_leaders"
        route_kwargs = _unsupported_route_kwargs(
            _unrouted_compound,
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
        _apply_compound_refusal_kwargs(route_kwargs, _compound_unrouted)
        notes.append(_compound_refusal_note(_compound_unrouted))
    elif (_unrouted_reason := unrouted_ranking_reason(parsed)) is not None:
        # A legible ranking request that matched no route: it names who to rank
        # but not what by, or names several stats. This used to surface as an
        # unrouted error, which tells the user nothing about what to change.
        route = "season_team_leaders" if re.search(r"\bteams?\b", q) else "season_leaders"
        route_kwargs, _note = _ranking_refusal_kwargs(
            LeaderboardEligibility(
                authorized=False,
                reason=_unrouted_reason,
                requested_metrics=requested_leaderboard_metrics(parsed),
            ),
            season=season,
            start_season=start_season,
            end_season=end_season,
            start_date=start_date,
            end_date=end_date,
            season_type=season_type,
        )
        notes.append(_note)
    else:
        raise ValueError(
            "Could not map query to a supported pattern yet. "
            "Try queries like: "
            "'Jokic under 20 points', "
            "'Jokic between 20 and 30 points', "
            "'Jokic last 10 games over 25 points and under 15 rebounds', "
            "'Jokic over 25 points or over 10 rebounds', "
            "'Jokic (over 25 points and over 10 rebounds) or over 15 assists', "
            "'Jokic recent form', "
            "'Jokic vs Embiid recent form'."
        )

    if parsed.get("without_player_reason"):
        route_kwargs["without_player_reason"] = parsed["without_player_reason"]
    route_kwargs["back_to_back"] = back_to_back
    route_kwargs["rest_days"] = rest_days
    route_kwargs["one_possession"] = one_possession
    route_kwargs["nationally_televised"] = nationally_televised
    route_kwargs["clutch"] = clutch
    if route_kwargs.get("role") is None:
        # Don't stomp a role set by a routing branch (league-wide
        # starter/bench leaderboards detect role without a player entity).
        route_kwargs["role"] = role
    route_kwargs["opponent_quality"] = opponent_quality
    route_kwargs["quarter"] = quarter
    route_kwargs["half"] = half
    _apply_route_conditions(parsed, route, route_kwargs)

    availability_markers = _player_availability_unsupported_markers(parsed, route)
    if availability_markers:
        # Record what the question asked for before clearing it. The applied
        # slot is cleared because nothing applied it; the request itself still
        # has to travel, or a refusal for an absence filter stops mentioning the
        # absence and reads as a refusal of the rest of the question.
        requested_availability = {
            marker: parsed.get(marker) for marker in availability_markers if parsed.get(marker)
        }
        if requested_availability:
            existing_availability = route_kwargs.get("unsupported_availability") or {}
            route_kwargs["unsupported_availability"] = {
                **existing_availability,
                **requested_availability,
            }
        parsed = dict(parsed)
        if "with_player" in availability_markers:
            parsed["with_player"] = None
        if "without_player" in availability_markers:
            parsed["without_player"] = None
        existing_unsupported = route_kwargs.get("unsupported_filters") or []
        if not isinstance(existing_unsupported, list):
            existing_unsupported = list(existing_unsupported)
        for marker in availability_markers:
            if marker not in existing_unsupported:
                existing_unsupported.append(marker)
        route_kwargs["unsupported_filters"] = existing_unsupported
        notes.append(
            "unsupported_boundary: whole-game teammate presence/absence filtering "
            "is only execution-backed for team records; no unfiltered fallback "
            "was returned for this route"
        )

    if (
        route == "team_record"
        and (route_kwargs.get("with_player") or route_kwargs.get("without_player"))
        and (route_kwargs.get("stat") == "minutes" or presence_states_player_condition(q))
    ):
        # A minutes bound or "plays and scores 30" next to a presence filter
        # is that player's own condition; team rows only carry team totals
        # (~240 minutes, the team's points), so applying it there answered a
        # different question. This happens when another player's clause keeps
        # "when X plays" as presence. Refuse instead.
        existing_unsupported = list(route_kwargs.get("unsupported_filters") or [])
        if "player_minutes_bound" not in existing_unsupported:
            existing_unsupported.append("player_minutes_bound")
        route_kwargs["unsupported_filters"] = existing_unsupported

    if (
        route in ("player_game_summary", "player_game_finder")
        and route_kwargs.get("player")
        and (_multi_player_availability_boundary(q) or requested_availability_pair(q))
    ):
        # "LeBron stats with Davis and Austin": both teammates, or a refusal
        # rather than dropping one.
        pair = availability_pair(
            q,
            team=None,
            player=route_kwargs["player"],
            season=route_kwargs.get("season"),
            start_season=route_kwargs.get("start_season"),
            end_season=route_kwargs.get("end_season"),
            season_type=route_kwargs.get("season_type") or "Regular Season",
            season_list=parsed.get("season_list"),
        )
        if pair:
            route_kwargs.update(with_player=None, without_player=None)
            route_kwargs[f"{pair.mode}_player"] = pair.players
            applied_pair = pair
        else:
            route_kwargs["unsupported_filters"] = ["multi_player_availability"]
    elif (
        route in ("player_game_summary", "player_game_finder")
        and route_kwargs.get("player")
        and with_player
        and not route_kwargs.get("unsupported_filters")
    ):
        # "LeBron games with Davis": the games they played together. A player
        # who was never on his side ("with Curry") is not read as a teammate.
        if shares_side(
            with_player,
            player=route_kwargs["player"],
            season=route_kwargs.get("season"),
            start_season=route_kwargs.get("start_season"),
            end_season=route_kwargs.get("end_season"),
            season_type=route_kwargs.get("season_type") or "Regular Season",
        ):
            route_kwargs["with_player"] = with_player
        else:
            route_kwargs["unsupported_filters"] = ["with_player"]
    applied_clause = applied_pair or (
        requested_scalar_absence(q) if route_kwargs.get("without_player") else None
    )
    trailing = re.search(
        r"\bwith\s+\d[^,]*?\s+(?:and|with)\s+([a-z][a-z'\-]+)(?=\s*$|[?.!,;:]|\s+(?:this|last"
        r"|since|in|vs\.?|versus|against|at|on|from|during)\b)",
        applied_clause.mask_clause(q) if applied_clause else q,
    )
    if (
        route in ("player_game_summary", "player_game_finder")
        and route_kwargs.get("player")
        and not route_kwargs.get("with_player")
        and trailing
        and (_names_a_person(trailing.group(1)) or detect_player(trailing.group(1)))
    ):
        # "LeBron games with 30 points and Curry": not his teammate, and the
        # name would otherwise be dropped.
        route_kwargs["unsupported_filters"] = list(
            route_kwargs.get("unsupported_filters") or []
        ) + ["unresolved_player_availability"]

    if (
        route in ("player_game_summary", "player_game_finder")
        and route_kwargs.get("player")
        or route == "team_record"
        and (applied_pair or route_kwargs.get("with_player") or route_kwargs.get("without_player"))
    ) and names_other_player_availability(
        applied_clause.mask_clause(q) if applied_clause else q,
        route_kwargs.get("player"),
        (route_kwargs.get("without_player"), route_kwargs.get("with_player")),
        also=(route_kwargs.get("opponent_player"),),
    ):
        # "in games LeBron plays 35 minutes and Luka sits": the player route
        # reads only its own player, so the second clause would be dropped.
        existing_unsupported = list(route_kwargs.get("unsupported_filters") or [])
        if "multi_player_availability" not in existing_unsupported:
            existing_unsupported.append("multi_player_availability")
        route_kwargs["unsupported_filters"] = existing_unsupported

    if (
        route in ("player_game_summary", "player_game_finder")
        and route_kwargs.get("player")
        and (
            (unresolved_with_player or unresolved_without_player)
            and any(
                _names_a_person(part.strip(), require_index=False)
                for fragment in (unresolved_with_player, unresolved_without_player)
                if fragment
                and (
                    fragment == unresolved_without_player
                    or detect_stat(fragment) is None
                    and re.search(r"\b(?:with|w/)\s+" + re.escape(fragment), q)
                )
                for part in re.split(r"\s+and\s+|[,;&]", name_before_scope(fragment))
            )
            or any(
                _names_a_person(f) or _names_a_person(name_before_scope(f))
                for f in (unresolved_with_player, unresolved_without_player)
                if f
            )
        )
    ):
        # An unread explicit availability name/pair remains requested even when its
        # surnames are absent from the global appearance index. This marker
        # preserves a condition; it neither resolves identity nor proves DNP.
        existing_unsupported = list(route_kwargs.get("unsupported_filters") or [])
        if "unresolved_player_availability" not in existing_unsupported:
            existing_unsupported.append("unresolved_player_availability")
        route_kwargs["unsupported_filters"] = existing_unsupported

    if (
        route in {"team_record", "player_game_summary", "player_game_finder"}
        and len(re.findall(r"\b(?:without|w/o)\s+", q)) > 1
    ):
        # The existing two-actor requirement has one shared absence clause.
        # Separately requested absences can name different sides or windows.
        route_kwargs["unsupported_filters"] = list(
            dict.fromkeys(
                [*(route_kwargs.get("unsupported_filters") or []), "multi_player_availability"]
            )
        )

    # "LeBron games when the Lakers score 120": a team-subject bound is the
    # team's total, read from the team rows of the player's games.
    apply_player_game_context(route, route_kwargs, q)

    if route == "team_record" and last_n is not None and route_kwargs.get("last_n") is None:
        # Every team_record branch selects the same game log, so the last-N
        # window applies to all of them rather than to each kwargs literal.
        route_kwargs["last_n"] = last_n

    if (
        route == "team_record"
        and parsed.get("without_player_reason")
        and explicit_original_pair_marker
    ):
        parsed["last_n_scope"] = "original_window"

    if parsed.get("last_n_scope") == "original_window":
        from nbatools.commands._parse_helpers import original_participation_window_owner
        from nbatools.commands.entity_resolution import TEAM_ALIASES

        route_kwargs["last_n_scope"] = "original_window"
        owner = original_participation_window_owner(q)
        if owner and TEAM_ALIASES.get(owner) != route_kwargs.get("team"):
            # An opponent's or unresolved owner's original games are a
            # different sample. Do not quietly substitute the record subject.
            route_kwargs["unsupported_filters"] = list(
                dict.fromkeys(
                    [*(route_kwargs.get("unsupported_filters") or []), "multi_player_availability"]
                )
            )

    if route_kwargs.get("last_n") is not None and route in _LAST_N_WINDOW_ROUTES:
        # "30 point games in his last 10" measures conditions inside the time
        # window; "last 10 games where he scored 30" counts qualifying games.
        route_kwargs["last_n_scope"] = parsed.get("last_n_scope") or "qualifying"
        if (
            parsed.get("season_defaulted")
            and route_kwargs.get("season") == parsed.get("season")
            and not route_kwargs.get("start_season")
            and not route_kwargs.get("start_date")
            and not route_kwargs.get("end_date")
        ):
            # No season was named, so "last 10 games" means the 10 most
            # recent games even when the current season has fewer. "The last
            # time LeBron scored 35 against the Warriors" may be any season.
            from nbatools.commands._parse_helpers import _LAST_SINGLE_QUALIFYING_GAME
            from nbatools.commands._seasons import EARLIEST_SEASON, season_to_int

            single_game = (
                route_kwargs["last_n"] == 1
                and re.search(_LAST_SINGLE_QUALIFYING_GAME, q)
                # "who scored the most the last time ...": a board, not the game.
                and not re.search(
                    r"\b(?:who|whom|which)\b.*\b(?:most|least|fewest|highest|lowest|"
                    r"leading|led|top|best)\b",
                    q,
                )
            )
            route_kwargs.update(
                last_n_reach_back_seasons(
                    route_kwargs["season"],
                    seasons_back=(
                        season_to_int(route_kwargs["season"]) - season_to_int(EARLIEST_SEASON)
                        if single_game
                        else 1
                    ),
                )
            )
            if single_game and route_kwargs.get("start_season"):
                # Say which seasons were searched.
                notes[:] = [n for n in notes if not n.startswith("no season specified: defaulted")]
                parsed.update(
                    season=None,
                    start_season=route_kwargs["start_season"],
                    end_season=route_kwargs["end_season"],
                )

    if (
        route in ("player_game_finder", "game_finder")
        and route_kwargs.get("limit") == _DEFAULT_LIST_ROWS
        and not parsed.get("game_top_n")
        and not parsed.get("top_n")
        # "at least 20 points" is a bound, not a ranking.
        and not _RANKING_WORDS.search(
            re.sub(
                r"\bat\s+(?:least|most)\b|\b(?:sorted|ordered)\s+by\s+(?:game\s+)?date\b", " ", q
            )
        )
    ):
        # A player's or team's plain game list shows every match when it is
        # small enough to read:
        # "last 30 games with 20 points" all 30, "Westbrook triple doubles in
        # 2016-17" all 42 (one season is at most about 110 games). A list
        # over several seasons keeps the 25 most recent, and says so.
        last_n = route_kwargs.get("last_n")
        if last_n:
            route_kwargs["limit"] = max(last_n, _DEFAULT_LIST_ROWS)
        elif (
            route_kwargs.get("season")
            and not route_kwargs.get("start_season")
            # One player's or team's season; the whole league's is thousands.
            and (route_kwargs.get("player") or route_kwargs.get("team"))
        ):
            route_kwargs["limit"] = None

    if (
        (
            route == "player_game_finder"
            # "Luka stats vs the Celtics" reads as his averages against them.
            or (route == "player_game_summary" and route_kwargs.get("opponent"))
        )
        and parsed.get("season_defaulted")
        and route_kwargs.get("season") == parsed.get("season")
        and route_kwargs.get("player")
        and (
            route_kwargs.get("min_value") is not None
            or route_kwargs.get("max_value") is not None
            # "Luka stats vs the Celtics": his games against them, the same way.
            or route_kwargs.get("opponent")
            # "LeBron triple doubles": an achievement is a bar too.
            or route_kwargs.get("special_event")
        )
        and route_kwargs.get("last_n") is None
        and not route_kwargs.get("start_season")
        and not route_kwargs.get("start_date")
        and not route_kwargs.get("end_date")
    ):
        # "Kobe games with 80+ points" names no season: the current season
        # first, then every season if it has none (owner decision, 2026-12-07).
        from nbatools.commands._seasons import resolve_career

        parsed["all_seasons_fallback"] = resolve_career(
            route_kwargs.get("season_type") or "Regular Season"
        )

    if (
        route == "player_compare"
        and parsed.get("season_defaulted")
        and route_kwargs.get("season") == parsed.get("season")
        and route_kwargs.get("player_a")
        and route_kwargs.get("player_b")
        # Only an unfiltered comparison: an opponent, split, bar or head to
        # head can leave a side with no game for reasons other than the season.
        and not any(
            value not in (None, False, "", [], {})
            for key, value in route_kwargs.items()
            if key not in _PLAIN_COMPARE_KEYS
        )
    ):
        # "compare lebron and jordan" names no season: this season, unless a
        # player has no game in it (Jordan retired in 2003); then their careers.
        from nbatools.commands._seasons import resolve_career

        parsed["all_seasons_fallback"] = resolve_career(
            route_kwargs.get("season_type") or "Regular Season"
        )

    if (
        route == "team_compare"
        and route_kwargs.get("last_n")
        and parsed.get("season_defaulted")
        and route_kwargs.get("season") == parsed.get("season")
        and not route_kwargs.get("start_season")
        and not route_kwargs.get("start_date")
        and not route_kwargs.get("end_date")
    ):
        # "Lakers vs Warriors last 10 games" means their 10 most recent
        # meetings. Regular-season teams meet at least twice a season (bar the
        # 1998-99 and 2011-12 lockouts), so reach back that far plus a margin;
        # playoff meetings are rare, so search every season.
        # Filters that thin the games (an opponent, a conference or division,
        # a quality bar, home/away) need proportionally more seasons.
        seasons_back = _team_compare_reach_back(route_kwargs, parsed)
        route_kwargs.update(
            last_n_reach_back_seasons(route_kwargs["season"], seasons_back=seasons_back)
        )
        _start_reach_back_at_served_data(route_kwargs)

    if route == "season_leaders" and route_kwargs.get("team"):
        # "Lakers and Celtics leading scorers": rank both rosters, not just
        # the last team named.
        from nbatools.commands._matchup_utils import (
            _extract_compare_and_teams,
            strip_matchup_noise,
        )

        pair = _extract_compare_and_teams(strip_matchup_noise(parsed["normalized_query"]))
        if all(pair) and route_kwargs["team"] in pair:
            route_kwargs["team"] = list(pair)

    if route in _OPPONENT_GROUP_ROUTES:
        # Conference/division opponents resolve season by season at
        # execution, on every route that filters games through the shared
        # opponent mask (see _natural_query_execution._OPPONENT_GROUP_ROUTES).
        already_blocked = set(route_kwargs.get("unsupported_filters") or [])
        for field in ("opponent_conference", "opponent_division"):
            if parsed.get(field) and field not in already_blocked:
                route_kwargs.setdefault(field, parsed[field])

    if parsed.get("opponent_conference_geography_boundary"):
        # "vs the West coast" / "vs the Pacific Northwest" is geography, not a
        # conference; refuse rather than answer for every opponent.
        blocked = list(route_kwargs.get("unsupported_filters") or [])
        if "opponent_conference" not in blocked:
            route_kwargs["unsupported_filters"] = [*blocked, "opponent_conference"]

    unexecuted_markers = _unexecuted_filter_markers(parsed, route, route_kwargs)
    if unexecuted_markers:
        parsed = dict(parsed)
        if "position_filter" in unexecuted_markers:
            parsed["position_filter"] = None
        if "last_n" in unexecuted_markers:
            parsed["last_n"] = None
        for marker in unexecuted_markers:
            if marker in _ROUTE_KWARG_BACKED_FILTERS:
                parsed[marker] = None
        existing_unsupported = route_kwargs.get("unsupported_filters") or []
        if not isinstance(existing_unsupported, list):
            existing_unsupported = list(existing_unsupported)
        for marker in unexecuted_markers:
            if marker not in existing_unsupported:
                existing_unsupported.append(marker)
        route_kwargs["unsupported_filters"] = existing_unsupported
        notes.append(
            "unsupported_boundary: this route parses "
            f"{', '.join(unexecuted_markers)} but has no execution path for it; "
            "no unfiltered fallback was returned"
        )

    from nbatools.commands.query_boolean_parser import has_owned_conjunction

    if (
        route == "player_occurrence_leaders"
        and parsed.get("distinct_player_count")
        and (contains_boolean_or(q) or "(" in q or ")" in q or has_owned_conjunction(q))
    ):
        from nbatools.commands._natural_query_execution import (
            _bind_distinct_player_opponents,
            _distinct_player_boolean_text,
        )

        try:
            _bind_distinct_player_opponents(q, parsed, route_kwargs)
            expression = _distinct_player_boolean_text(q, {**parsed, "route_kwargs": route_kwargs})
        except ValueError:
            route_kwargs["unsupported_filters"] = list(
                dict.fromkeys(
                    [*(route_kwargs.get("unsupported_filters") or []), "distinct_boolean_scope"]
                )
            )
        else:
            parsed["condition_expression"] = expression
            route_kwargs["condition_expression"] = expression
            # The complete owned expression now executes in this consumer.
            # Retain every unrelated unsupported-clause marker.
            route_kwargs["unsupported_filters"] = [
                f for f in route_kwargs.get("unsupported_filters", []) if f != "team_stat_context"
            ]
            for key in (
                "stat",
                "min_value",
                "max_value",
                "conditions",
                "special_event",
                "occurrence_event",
            ):
                route_kwargs.pop(key, None)

    # An "or fewer" / "at most" bound the parse or the route dropped refuses
    # rather than answering unfiltered.
    if not route_kwargs.get("unsupported_filters"):
        bound_boundary = upper_bound_boundary(
            parsed.get("normalized_query") or "",
            parsed.get("threshold_conditions") or [],
            route_kwargs,
        )
        if bound_boundary:
            route_kwargs["unsupported_filters"] = [bound_boundary]
            notes.append(
                "unsupported_boundary: an upper bound in the question was not "
                "applied; no unfiltered fallback was returned"
            )

    # Compound/event routing integrity. A route may answer only when it accounts
    # for every meaningful part of the request - executes it, is defined by it,
    # or refuses and says so. Runs last so it sees the kwargs that will actually
    # be executed rather than the parser's reading of them.
    if route_kwargs.get("condition_expression"):
        parsed["condition_expression"] = route_kwargs["condition_expression"]
    compound_authorization = authorize_compound_event_route(parsed, route, route_kwargs)
    if not compound_authorization.authorized:
        existing_unsupported = route_kwargs.get("unsupported_filters") or []
        if not isinstance(existing_unsupported, list):
            existing_unsupported = list(existing_unsupported)
        # First, so the refusal is read as the compound-semantic one it is: a
        # broader boundary that also fired says less about what went wrong.
        route_kwargs["unsupported_filters"] = [
            compound_authorization.reason,
            *(f for f in existing_unsupported if f != compound_authorization.reason),
        ]
        _apply_compound_refusal_kwargs(route_kwargs, compound_authorization)
        notes.append(_compound_refusal_note(compound_authorization))

    # A fully read common-team player comparison retains its two subjects,
    # grain and whole sample through the final executable route boundary.
    comparison_scope = parsed.get("player_comparison_scope")
    if comparison_scope and not comparison_scope["unsupported"]:
        from nbatools.commands._player_comparison_scope import comparison_contract_matches

        if not comparison_contract_matches(comparison_scope, route, route_kwargs):
            route = "player_compare"
            route_kwargs = _unsupported_route_kwargs(
                "player_comparison_scope",
                season=season,
                season_type=season_type,
                start_season=start_season,
                end_season=end_season,
                start_date=start_date,
                end_date=end_date,
            )
            notes.append(
                "unsupported_boundary: the complete player comparison sample "
                "has no matching executable consumer; no partial answer was substituted"
            )

    out = dict(parsed)
    out["route"] = route
    out["route_kwargs"] = route_kwargs
    if route in {
        "playoff_appearances",
        "playoff_history",
        "playoff_matchup_history",
        "playoff_round_record",
    }:
        out["season_type"] = "Playoffs"
    if route == "season_team_leaders" and route_kwargs.get("stat"):
        out["stat"] = route_kwargs["stat"]
    elif route == "season_leaders" and _is_aggregation_sibling(
        route_kwargs.get("stat"), out.get("stat")
    ):
        # "total rebounds leaders" ranks `reb_total`; publishing the detector's
        # `reb` would name the per-game board that did not run.
        out["stat"] = route_kwargs["stat"]
    if count_intent and route == "playoff_appearances":
        # "how many Finals appearances does LeBron have" is the appearance
        # count itself, not a count of leaderboard rows.
        count_intent = False
        out["count_intent"] = False
    if count_intent and route in ("player_streak_finder", "team_streak_finder"):
        if _counts_streaks(route_kwargs):
            # "how many 10 game winning streaks": every qualifying run counts.
            route_kwargs["limit"] = None
            out["streak_count"] = True
        else:
            # "how many games was the Lakers longest winning streak" asks for
            # the streak itself; its length is the answer.
            count_intent = False
            out["count_intent"] = False
    out["intent"] = route_to_intent(route, count_intent=count_intent)

    if clutch:
        notes.append(
            "clutch: filter detected; supported routes require trusted "
            "play-by-play-derived clutch coverage"
        )
    if route not in {"player_game_finder", "team_record"} and (
        period_note := build_period_filter_note(quarter=quarter, half=half)
    ):
        notes.append(period_note)
    if route not in {"player_game_summary", "team_record"}:
        notes.extend(
            build_game_context_filter_notes(
                back_to_back=back_to_back,
                rest_days=rest_days,
                one_possession=one_possession,
                nationally_televised=nationally_televised,
            )
        )
    if route not in {"player_game_summary", "player_game_finder", "season_leaders"}:
        if role_note := build_role_filter_note(role=role):
            notes.append(role_note)
    if opponent_quality_note := build_opponent_quality_note(opponent_quality=opponent_quality):
        notes.append(opponent_quality_note)
    if on_off_note := build_on_off_note(
        lineup_members=lineup_members,
        presence_state=presence_state,
    ):
        notes.append(on_off_note)
    date_window_active = start_date is not None or end_date is not None
    if date_window_active and route in ("season_leaders", "season_team_leaders"):
        notes.append(
            "leaderboard_source: game-log derived (season-advanced stats excluded in date window)"
        )

    if route in ("player_game_summary", "player_compare", "player_split_summary"):
        notes.append(
            "sample_advanced_metrics: usg_pct, ast_pct, reb_pct, tov_pct"
            " recomputed from filtered sample"
        )
    if not route_kwargs.get("unsupported_filters") and (
        boundary_note := _unsupported_boundary_note(
            applied_clause.mask_clause(q) if applied_clause else q,
            route,
            route_kwargs,
            requested_stat=stat,
        )
    ):
        route_kwargs["unsupported_filters"] = ["unsupported_concept"]
        notes.append(boundary_note)

    if (
        parsed.get("pre_streak_scope")
        and route not in ("player_streak_finder", "team_streak_finder")
        and "season" in route_kwargs
    ):
        # The three-season window is a streak default; a question that ends up
        # on another route keeps the scope it would have had without it.
        pre_season, pre_start, pre_end = parsed["pre_streak_scope"]
        route_kwargs.update(season=pre_season, start_season=pre_start, end_season=pre_end)
        notes = [note for note in notes if "three-season window" not in note]

    if career_intent and route is not None:
        from nbatools.commands._seasons import EARLIEST_SEASON

        if route_kwargs.get("start_season") == EARLIEST_SEASON:
            # The data starts in 1996-97, so a career that began earlier is
            # only partly covered; say so rather than claim the full career.
            notes.append(
                f"career_span: covers {EARLIEST_SEASON} onward; earlier seasons are not in the data"
            )

    if parsed.get("bare_year_season"):
        year, named = parsed["bare_year_season"]
        notes.append(f"default: read {year} as the {named} season, the one that ended in {year}")
        from nbatools.commands._seasons import EARLIEST_SEASON, default_end_season

        latest = default_end_season(parsed.get("season_type") or "Regular Season")
        if named < EARLIEST_SEASON or named > latest:
            notes.append(f"coverage: the data covers {EARLIEST_SEASON} to {latest}")
    if parsed.get("window_defaulted") and route in {
        "player_stretch_leaderboard",
        "team_stretch_leaderboard",
    }:
        notes.append(f"default: no stretch length named; ranked {window_size}-game windows")
    if notes:
        out["notes"] = notes

    out["confidence"] = compute_parse_confidence(out)
    out["alternates"] = generate_alternates(out)

    return out


_SITUATION_BOARD_WORDS = re.compile(
    r"\b(?:who|which|what)\b|\bteams?\b|\bfranchises?\b|\bmost\b|\bbest\b|\bworst\b|"
    r"\bfewest\b|\bleast\b|\bleaders?\b|\branks?\b|\branking\b|\btop\s+\d+\b"
)
_SITUATION_BOARD_PLAYER = re.compile(r"\bplayers?\b|\bscor(?:e|ed|er|ers|ing)\b")
_SITUATION_BOARD_OTHER = re.compile(
    r"\b(?:triple|double|quadruple)[\s-]doubles?\b|\bhome\b|\broad\b|\baway\b|"
    r"\bmargin\b|\bpoints?\b|\brebounds?\b|\bassists?\b|\bthrees?\b"
)


def _series_situation_board_stat(q: str) -> tuple[str, bool]:
    """Stat and sort order for "who has won the most game 7s"-style boards."""
    if re.search(r"\b(?:worst|lowest)\s+(?:record|win)", q):
        return "win_pct", True
    if re.search(
        r"\b(?:best|highest|top)\s+(?:record|win)|\bwin\s*(?:pct|percentage|%)|\brecord\b", q
    ):
        return "win_pct", False
    if re.search(r"\b(?:lost|loss(?:es)?|losing)\b", q):
        return "losses", bool(re.search(r"\b(?:fewest|least)\b", q))
    if re.search(r"\b(?:won|wins?|winning)\b", q):
        return "wins", bool(re.search(r"\b(?:fewest|least)\b", q))
    # "who is the best team in game 7s" ranks by record, not games played.
    if re.search(r"\b(?:worst|lowest)\b", q):
        return "win_pct", True
    if re.search(r"\b(?:best|highest)\b", q):
        return "win_pct", False
    return "games_played", bool(re.search(r"\b(?:fewest|least)\b", q))


def _series_situation_board(parsed: dict) -> dict | None:
    """Route "who has won the most game 7s" to the team playoff record board."""
    q = parsed["normalized_query"]
    if any(
        parsed.get(key)
        for key in ("player", "player_a", "player_b", "team", "team_a", "team_b", "opponent")
    ):
        return None
    if parsed.get("stat") not in (None, "win_pct", "wins", "losses"):
        return None
    # The board ranks overall records: a home/road split or a stat it cannot
    # read ("most triple doubles in game 7s") is another question.
    if parsed.get("home_only") or parsed.get("away_only") or _SITUATION_BOARD_OTHER.search(q):
        return None
    if not _SITUATION_BOARD_WORDS.search(q) or _SITUATION_BOARD_PLAYER.search(q):
        return None
    stat, ascending = _series_situation_board_stat(q)
    out = dict(parsed)
    out["route"] = "playoff_round_record"
    out["route_kwargs"] = {
        "season": parsed["season"],
        "start_season": parsed["start_season"],
        "end_season": parsed["end_season"],
        "playoff_round": parsed.get("playoff_round_filter"),
        "stat": stat,
        "ascending": ascending,
        "limit": parsed.get("top_n") or 10,
    }
    out["intent"] = "leaderboard"
    out["notes"] = []
    return out


def _series_refusal_route(parsed: dict, unsupported: str, note: str) -> dict:
    """Refuse a series question the data cannot answer rather than answer another."""
    out = dict(parsed)
    out["route"] = None
    out["route_kwargs"] = {
        "season": parsed["season"],
        "start_season": parsed["start_season"],
        "end_season": parsed["end_season"],
        "season_type": "Playoffs",
        "unsupported_filters": [unsupported],
    }
    out["intent"] = "unsupported"
    out["notes"] = [f"unsupported_boundary: {note}"]
    return out


def _series_comeback_route(parsed: dict) -> dict:
    """ "teams that came back from 3-1 down": refuse rather than answer a game record."""
    return _series_refusal_route(
        parsed,
        "series_comeback",
        "series comebacks (came back from 3-1, blew a 3-1 lead) can be listed for teams "
        "by opponent, round and season only; this question adds something that list "
        "cannot answer (a player, a count or ranking, a game condition or a team group)",
    )


_COMEBACK_UNSUPPORTED_KEYS = (
    "player",
    "player_a",
    "player_b",
    "stat",
    "min_value",
    "max_value",
    "threshold_conditions",
    "home_only",
    "away_only",
    "opponent_quality",
    "opponent_player",
    "opponent_conference",
    "opponent_division",
    "with_player",
    "without_player",
    "last_n",
)


# Every word a plain comeback-list question can use once the series score, the
# spans the parser resolves, the round and the named teams are removed.
# Anything else ("most", "twice", "in game 7", "with Poole", "western
# conference teams", "in March") asks for something the list cannot answer.
_COMEBACK_QUESTION_WORDS = frozenset(
    """
    teams team which who what whats how many has have had ever the a an did does do in
    from down series playoffs playoff postseason nba come came back coming comeback
    comebacks rallied rally overcome overcame blew blown blow blowing squandered lead
    leads led list all every any anyone anybody been was were is are of that to against
    vs versus there times deficit collapse collapsed collapses hole win won often history and
    """.split()
)
_COMEBACK_EXTRA_SPANS = (
    r"\b(?:in\s+|during\s+)?(?:this|current)\s+(?:postseason|playoffs)\b",
    r"\b(?:in\s+)?(?:the\s+)?(?:19|20)\d{2}(?:\s(?:19|20)?\d{2})?\s+(?:playoffs|postseason)\b",
)


def _team_reference_tokens(abbr: str | None) -> set[str]:
    from nbatools.commands.entity_resolution import TEAM_ALIASES, _normalize_for_matching

    if not abbr:
        return set()
    tokens = {abbr.lower()}
    for key, value in TEAM_ALIASES.items():
        if value == abbr:
            tokens.update(_normalize_for_matching(key).split())
    return tokens


def _comeback_question_has_qualifier(q: str, parsed: dict) -> bool:
    """True when ``q`` says more than "[team] came back from 3-1 [vs X] [round] [span]"."""
    from nbatools.commands.entity_resolution import _normalize_for_matching
    from nbatools.commands.playoff_history import ROUND_ALIASES

    text = _normalize_for_matching(re.sub(r"'s\b", "", q)).replace("'", "")
    spans = [phrase for phrase in _RING_SPAN_PHRASES if "top" not in phrase]
    for phrase in (*_COMEBACK_EXTRA_SPANS, *spans):
        text = re.sub(phrase, " ", text)
    # "conference semifinals": the round names it; for a named team the
    # conference ("Thunder ... western conference finals") adds nothing.
    side = r"(?:(?:western|eastern|west|east)\s+)?" if parsed.get("team") else ""
    text = re.sub(rf"\b{side}conference\s+(?=(?:finals?|semifinals?|semis)\b)", " ", text)
    for alias in sorted(ROUND_ALIASES, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(_normalize_for_matching(alias))}\b", " ", text)
    # The series score itself ("3-1" reads "3 1" once normalized), once: any
    # other number ("2 times", "in 7") is a qualifier the list cannot answer.
    text = re.sub(r"\b[0-3]\s+(?:games?\s+)?(?:to\s+)?[0-3]\b", " ", text, count=1)
    allowed = _team_reference_tokens(parsed.get("team")) | _team_reference_tokens(
        parsed.get("opponent")
    )
    return any(
        token not in _COMEBACK_QUESTION_WORDS and token not in allowed
        for token in re.findall(r"[\w.]+", text)
    )


def _series_comeback_list_route(parsed: dict) -> dict:
    """ "teams that came back from 3-1 down": the series they won after trailing."""
    q = parsed["normalized_query"]
    if (
        any(parsed.get(key) for key in _COMEBACK_UNSUPPORTED_KEYS)
        or _comeback_question_has_qualifier(q, parsed)
        or re.search(r"\bplayers?\b|\bcoach(?:es|ed|ing)?\b|\bregular[\s-]season\b", q)
        # "came back from 3-1 and won the title": the title is a later series.
        or re.search(
            r"\b(?:win|won|wins|winning)\s+(?:the\s+|it\s+)?(?:championship|title|finals|ring|all)\b",
            q,
        )
        or parsed.get("team_a")
        or parsed.get("team_b")
    ):
        return _series_comeback_route(parsed)
    comeback = parsed["series_comeback"]
    team = parsed.get("team")
    opponent = parsed.get("opponent")
    season = parsed.get("season")
    if not (season or parsed.get("start_season") or parsed.get("end_season")):
        # "this season" / "this postseason": the current playoffs.
        from nbatools.commands._seasons import default_end_season

        season = default_end_season("Playoffs")
    out = dict(parsed)
    out["route"] = "playoff_series_comebacks"
    out["route_kwargs"] = {
        "deficit_wins": comeback["wins"],
        "deficit_losses": comeback["losses"],
        "blown": comeback["blown"],
        "team": team,
        "opponent": opponent,
        "season": season,
        "start_season": parsed.get("start_season"),
        "end_season": parsed.get("end_season"),
        "playoff_round": parsed.get("playoff_round_filter"),
    }
    # The series list already answers "how many" and "has ... ever".
    out["count_intent"] = False
    out["intent"] = "leaderboard"
    return out


# Counting stats whose total is the natural "most points in game 7s" answer.
_SITUATION_TOTAL_STATS = {"pts", "reb", "ast", "fg3m", "stl", "blk", "tov", "oreb", "dreb"}
_PER_GAME_WORDS = re.compile(
    r"\bper\s+game\b|\bpg\b|\baverag(?:e|es|ed|ing)\b|\bavg\b|\b[prab]pg\b|\bmean\b"
)


def _series_situation_totals(out: dict, q: str) -> None:
    """ "who scored the most points in game 7s": a total over those few games."""
    route_kwargs = out.get("route_kwargs") or {}
    if out.get("route") != "season_leaders" or _PER_GAME_WORDS.search(q):
        return
    if route_kwargs.get("stat") not in _SITUATION_TOTAL_STATS:
        return
    out["route_kwargs"] = {**route_kwargs, "stat": f"{route_kwargs['stat']}_total"}
    out["notes"] = [
        *(out.get("notes") or []),
        "default: totals over those games; ask per game for averages",
    ]


def _single_season_totals(out: dict, q: str) -> None:
    """ "most points in a season ever": the season total (Kobe's 2,832), not
    the best scoring average; a stated "per game" or "average" keeps the rate,
    and "highest scoring season" stays the scoring average."""
    route_kwargs = out.get("route_kwargs") or {}
    if out.get("route") != "season_leaders" or not route_kwargs.get("per_season"):
        return
    if route_kwargs.get("stat") not in _SITUATION_TOTAL_STATS or _PER_GAME_WORDS.search(q):
        return
    if not re.search(r"\bmost\b", q):
        return
    out["route_kwargs"] = {**route_kwargs, "stat": f"{route_kwargs['stat']}_total"}
    out["stat"] = out["route_kwargs"]["stat"]
    out["notes"] = [
        *(out.get("notes") or []),
        "default: season totals; ask per game for averages",
    ]


_SPAN_MOST = re.compile(r"\bmost\b|\b(?:all[\s-]?time|career)\b[\w\s]*\bleaders?\b")
_SINGLE_SEASON_WORDS = re.compile(
    r"\b(?:single|one)\s+season\b|\bin\s+(?:a|any|one)\s+season\b|\bper\s+season\b|\bseason\s+high"
)


def _span_totals(out: dict, q: str) -> None:
    """ "most career points", "most playoff points all time": a total.

    Over several seasons the most points is the cumulative list (LeBron's
    career total), not the best scoring average; a stated "per game" or
    "average" keeps the rate, and single-season boards keep their own rule.
    """
    route_kwargs = out.get("route_kwargs") or {}
    if out.get("route") != "season_leaders" or _PER_GAME_WORDS.search(q):
        return
    if route_kwargs.get("stat") not in _SITUATION_TOTAL_STATS or route_kwargs.get("per_season"):
        return
    start, end = route_kwargs.get("start_season"), route_kwargs.get("end_season")
    if not (start and end and start != end) or not _SPAN_MOST.search(q):
        return
    if _SINGLE_SEASON_WORDS.search(q):
        return
    out["route_kwargs"] = {**route_kwargs, "stat": f"{route_kwargs['stat']}_total"}
    out["stat"] = out["route_kwargs"]["stat"]
    out["notes"] = [
        *(out.get("notes") or []),
        "default: totals over the span; ask per game for averages",
    ]


# Routes that answer a playoff round themselves; everything else filters game
# rows by the round as a series situation ("round_04", "game_7@04").
_ROUND_NATIVE_ROUTES = {
    "playoff_history",
    "playoff_appearances",
    "playoff_matchup_history",
    "playoff_round_record",
}
_ROUND_AS_SITUATION_REFUSALS = {"player_playoff_round", "leaderboard_request_unclear"}


# Wording that makes a round something other than "only that round's games":
# an exclusion, a conference half, an award or draft pick, teams that reached
# it, a count of trips, a single game, or a relative season the parser misses.
_ROUND_NOT_A_FILTER = re.compile(
    r"\b(?:not|non|excluding|exclude|except|outside|other\s+than|besides|minus|"
    r"east|eastern|west|western|mvps?|picks?|draft(?:ed)?|"
    r"made|make|making|reach(?:ed|es)?|appearances?|trips?|been\s+to|"
    r"most\s+recent|latest|ago)\b"
    r"|\b(?:before|after|without|until|prior\s+to)\s+(?:the\s+)?(?:nba\s+|conference\s+)?"
    r"(?:finals?|semifinals?|semis|championship|(?:first|second|third|1st|2nd|3rd)\s+round)\b"
    r"|\b(?:against|vs\.?|versus)\b.*\bteams?\b"
    # "how many Finals has he won" counts series; "how many Finals games" is a
    # game question in that round.
    r"|\bhow\s+many\s+(?:nba\s+)?finals\b(?!\s+games?\b)"
    # "how many Finals games in a row": a streak, which a game count is not.
    r"|\bhow\s+many\s+(?:nba\s+)?finals\s+games?\b.*\b(?:in\s+a\s+row|straight|consecutive)\b"
    r"|\b(?:finals?|round|semifinals?|semis|championship)\s+game\b(?!\s*s\b)(?!\s+\d)(?!\s+logs?\b)"
)


# A round filters games only where each mention reads "in/during the [2016]
# <round>" or "<round> stats/averages/games/record/game 7". Any other framing
# ("beyond the first round", "every round but the finals", "his first finals",
# "first round series wins") falls back.
_ROUND_LEAD_IN = re.compile(
    r"\b(?:in|during)\s+(?:the\s+)?(?:nba\s+)?(?:(?:19|20)\d{2}(?:\s(?:19|20)?\d{2})?\s+)?"
    r"(?:conference\s+|conf\s+)?$"
    r"|(?<!\d)(?:19|20)\d{2}\s+$"
    # "game 7s of the finals", "game 1 in the first round"
    r"|\bgames?\s+(?:\d|one|two|three|four|five|six|seven)s?\s+(?:of|in)\s+(?:the\s+)?$"
)
# "years he lost in the finals", "runs that ended in the finals", "since the
# 2016 finals": the round dates a clause, not the games asked about.
_ROUND_CLAUSE_LEAD = re.compile(
    r"\b(?:lost|lose|loses|losing|won|winning|played|plays|play|playing|was|were|is|are|"
    r"been|ended|ends|end|ending|got|made|appeared|went|reached|faced|met|swept|fell)\s+"
    r"(?:in|to|into)\s+(?:the\s+)?(?:(?:19|20)\d{2}\s+)?(?:conference\s+)?$"
    r"|\b(?:since|after|before|until|till|from|through|thru|to)\s+(?:the\s+)?"
    r"(?:(?:19|20)\d{2}(?:\s(?:19|20)?\d{2})?\s+)?(?:conference\s+)?$"
)
_ROUND_FOLLOWER = re.compile(
    r"^\s+(?:stats?|statistics|averages?|avg|numbers|line|totals?|games|record"
    r"|game\s+(?:\d|one|two|three|four|five|six|seven)|performances?"
    # "LeBron finals ppg", "Curry finals game log", "Jokic finals triple doubles"
    r"|ppg|rpg|apg|spg|bpg|game\s+logs?|logs?|scoring|shooting"
    r"|(?:points|rebounds|assists|steals|blocks|threes|turnovers)(?:\s+per\s+game)?"
    r"|(?:triple|double)[\s-]doubles?)\b"
)
_ROUND_EXTRA_BLOCKS = re.compile(
    r"\bseries\b|\bnumber\s+of\b|\b(?:his|her|their)\s+(?:first|last|second|final)\b"
    r"|\b(?:exits?|eliminated|eliminating|upsets?|advanc\w*|swept|sweeps?|clinch\w*)\b"
    r"|\b(?:aside\s+from|save\s+for|apart\s+from)\b"
    r"|\b(?:first|second|third|1st|2nd|3rd)\s+(?:and|or|&|to|through)\s+"
    r"(?:the\s+)?(?:first|second|third|1st|2nd|3rd)\b"
)


def _round_mentions(q: str) -> list[tuple[str, int, int]]:
    from nbatools.commands.playoff_history import ROUND_ALIASES

    text = q.replace("-", " ")
    found: list[tuple[str, int, int]] = []
    taken: list[tuple[int, int]] = []
    for alias in sorted(ROUND_ALIASES, key=len, reverse=True):
        for match in re.finditer(rf"\b{re.escape(alias)}\b", text):
            if any(match.start() < end and start < match.end() for start, end in taken):
                continue
            taken.append(match.span())
            found.append((ROUND_ALIASES[alias], *match.span()))
    return found


def _round_reads_as_filter(q: str) -> bool:
    text = q.replace("-", " ")
    mentions = _round_mentions(q)
    if not mentions or len({code for code, _, _ in mentions}) > 1:
        return False
    if _ROUND_EXTRA_BLOCKS.search(text):
        return False
    return all(
        not _ROUND_CLAUSE_LEAD.search(text[:start])
        and (_ROUND_LEAD_IN.search(text[:start]) or _ROUND_FOLLOWER.match(text[end:]))
        for _, start, end in mentions
    )


def _round_as_situation(parsed: dict) -> dict | None:
    """ "LeBron stats in the Finals", "Lakers game 7s in the Finals": the round
    becomes a series situation on game routes instead of being dropped."""
    round_code = parsed.get("playoff_round_filter")
    if not round_code or parsed.get("series_comeback") or parsed.get("by_round_intent"):
        return None
    q = parsed["normalized_query"]
    years = re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", q)
    several_years = len(set(years)) > 1 and not (
        parsed.get("start_season") or parsed.get("end_season")
    )
    two_subjects = (parsed.get("player_a") and parsed.get("player_b")) or (
        parsed.get("team_a") and parsed.get("team_b")
    )
    if _ROUND_NOT_A_FILTER.search(q) or several_years or not _round_reads_as_filter(q):
        # "excluding the first round", "first and second round", "western
        # conference finals", "finals mvp", "most points in a finals game":
        # never answer only one round's games for these.
        return None
    if not (parsed.get("season") or parsed.get("start_season") or parsed.get("end_season")):
        if re.search(r"(?<!\d)(?:19|20)\d{2}(?!\d)", parsed["normalized_query"]):
            # A year the parser did not resolve: never answer another span.
            return None
    from nbatools.commands._natural_query_execution import _SERIES_SITUATION_ROUTES

    situation = parsed.get("series_situation")
    if situation:
        # "which teams won game 4 in the finals": the round record board takes
        # the round itself and names it.
        if _series_situation_board(parsed) is not None:
            return None
    else:
        try:
            trial = _route_parsed_query(parsed)
        except ValueError:
            return None
        route = trial.get("route")
        refused = set((trial.get("route_kwargs") or {}).get("unsupported_filters") or [])
        if route in _ROUND_NATIVE_ROUTES:
            return None
        if route is None and not (refused & _ROUND_AS_SITUATION_REFUSALS):
            return None
        if route is not None and route not in _SERIES_SITUATION_ROUTES:
            return None
    rerouted = dict(parsed)
    if two_subjects:
        # "LeBron vs Curry in the Finals": only a comparison takes two subjects
        # and the round together.
        try:
            compare = _route_parsed_query({**parsed, "playoff_round_filter": None})
        except ValueError:
            return None
        if compare.get("route") not in {"player_compare", "team_compare"}:
            return None
    rerouted["playoff_round_filter"] = None
    # The leaderboard check may count round words as answered only now.
    rerouted["series_situation_round"] = round_code
    rerouted["series_situation"] = (
        f"{situation}@{round_code}" if situation else f"round_{round_code}"
    )
    if parsed.get("playoff_round_unnamed_span") and not parsed.get("series_situation_career"):
        from nbatools.commands._seasons import resolve_career

        rerouted["season"] = None
        rerouted["start_season"], rerouted["end_season"] = resolve_career("Playoffs")
        rerouted["series_situation_career"] = True
    elif not (parsed.get("season") or parsed.get("start_season") or parsed.get("end_season")):
        # "most rebounds in the first round this season": round questions skip
        # the default season, so "this/last season" is resolved here.
        from nbatools.commands._seasons import default_end_season, previous_season

        q = parsed["normalized_query"]
        if re.search(r"\b(?:last|previous)\s+(?:season|year|postseason|playoffs)\b", q):
            rerouted["season"] = previous_season("Playoffs")
        else:
            rerouted["season"] = default_end_season("Playoffs")
    return rerouted


def _single_season_refusal(parsed: dict) -> dict:
    """ "most team points in a single season": refuse rather than rank one season."""
    out = dict(parsed)
    out.update(route=None, intent="unsupported", season=None, start_season=None, end_season=None)
    out["route_kwargs"] = {
        "season": None,
        "start_season": None,
        "end_season": None,
        "season_type": parsed.get("season_type") or "Regular Season",
        "unsupported_filters": ["single_season"],
    }
    out["notes"] = [
        "unsupported_boundary: best single seasons are ranked for player and team "
        'season boards only; ask for one season ("most 40-point games this season") instead'
    ]
    out["confidence"] = compute_parse_confidence(out)
    out["alternates"] = generate_alternates(out)
    return out


_WITH_SUPERLATIVE = re.compile(r"\bwith\s+the\s+(?:most|fewest|least|highest|lowest|best|worst)\b")


def _best_season_scope(parsed: dict, out: dict, kept: frozenset) -> dict | None:
    """Shared checks for "<subject> best <stat> season(s)"; the span, or None."""
    q = parsed["normalized_query"]
    route_kwargs = out.get("route_kwargs") or {}
    if not (parsed.get("single_season_intent") or _PLAYER_BEST_SEASON.search(q)):
        return None
    if _PLAYER_SEASON_BLOCKERS.search(q):
        return None
    if _WITH_SUPERLATIVE.search(q) and detect_unresolved_availability_player(q, mode="with"):
        # "season with the highest scoring teammate": a person, not a stat.
        return None
    if route_kwargs.get("start_season") is None and (
        _NAMED_SEASON_WORDS.search(q) or extract_season(q) is not None
    ):
        # "LeBron best scoring season in 2016" names one season.
        return None
    if _season_shooting_stat(q):
        # "3 point shooting season": the 3 is not a points threshold.
        kept = kept | {"min_value"} if route_kwargs.get("min_value") == 3 else kept
    if any(
        value not in (None, False, "", [], (), {})
        for key, value in route_kwargs.items()
        if key not in kept
    ):
        # "LeBron best scoring season vs Curry / in the clutch / with Luka":
        # the season board would drop the filter.
        return None
    from nbatools.commands._seasons import EARLIEST_SEASON, resolve_career

    season_type = route_kwargs.get("season_type") or "Regular Season"
    notes = list(out.get("notes") or [])
    start, end = route_kwargs.get("start_season"), route_kwargs.get("end_season")
    if not start:
        start, end = resolve_career(season_type)
        notes.append(f"default: every season since {EARLIEST_SEASON}")
    return {
        "season": None,
        "start_season": start,
        "end_season": end,
        "season_type": season_type,
        "per_season": True,
        "limit": parsed.get("top_n") or 10,
        "ascending": bool(_PLAYER_SEASON_LOW.search(q)),
        "notes": notes,
    }


def _rerouted_to_seasons(out: dict, route: str, kwargs: dict, note: str) -> dict:
    notes = kwargs.pop("notes") + [note]
    rerouted = dict(out)
    rerouted.update(route=route, intent="leaderboard", route_kwargs=kwargs)
    for key in ("season", "start_season", "end_season"):
        rerouted[key] = kwargs[key]
    rerouted["notes"] = notes
    return rerouted


def _players_named(q: str, player: str) -> str | list[str]:
    """ "LeBron and Curry best scoring season": both players, else the one."""
    for sep in (" and ", " & "):
        if sep in q:
            left, right = q.split(sep, 1)
            names = [detect_player(left.strip(" .")), detect_player(right.strip(" ."))]
            if all(names) and names[0] != names[1]:
                return names
    return player


_PLAYER_PLAIN_BEST_SEASON = re.compile(
    r"\b(?:best|worst|greatest|top(?:\s+\d+)?)\s+(?:(?:regular[\s-]season|playoff)\s+)?seasons?\b"
)


def _player_best_seasons(parsed: dict, out: dict) -> dict | None:
    """ "LeBron best scoring season": that player's seasons, best first."""
    route_kwargs = out.get("route_kwargs") or {}
    player = parsed.get("player")
    q = parsed["normalized_query"]
    stat = _season_shooting_stat(q) or route_kwargs.get("stat")
    plain = stat is None and _PLAYER_PLAIN_BEST_SEASON.search(q)
    if plain:
        # "LeBron best season" names no stat: rank by scoring and say so.
        stat = "pts"
    if out.get("route") not in _PLAYER_SEASON_ROUTES or not player or not stat:
        return None
    kwargs = _best_season_scope(parsed, out, _PLAYER_SEASON_KEPT)
    if kwargs is None:
        return None
    if plain:
        kwargs["notes"].append("default: best season ranked by points per game")
    kwargs.update(stat=stat, player=_players_named(parsed["normalized_query"], player))
    return _rerouted_to_seasons(
        out,
        "season_leaders",
        kwargs,
        "single_season: each of the player's seasons ranked on its own",
    )


def _team_best_seasons(parsed: dict, out: dict) -> dict | None:
    """ "Lakers best scoring season", "Lakers best record in a single season"."""
    q = parsed["normalized_query"]
    route_kwargs = dict(out.get("route_kwargs") or {})
    team = route_kwargs.get("team")
    kept = _TEAM_SEASON_KEPT
    if (
        out.get("route") == "season_team_leaders"
        and team is None
        and isinstance(parsed.get("team"), str)
    ):
        # "Lakers best offensive rating season" landed on the league board.
        team = parsed["team"]
        kept = kept | {"min_games"}
    elif out.get("route") not in _TEAM_SEASON_ROUTES:
        return None
    if not isinstance(team, str):
        return None
    if parsed.get("player") or parsed.get("team_a") or parsed.get("team_b"):
        return None
    if _TEAM_SEASON_BLOCKERS.search(q):
        return None
    worded = _team_season_stat(q)
    stat = worded or route_kwargs.get("stat")
    if stat in ("wins", "losses", "win_pct"):
        # "by wins" read as wins_only: the stat names the board, not a filter.
        route_kwargs.pop("wins_only", None)
        route_kwargs.pop("losses_only", None)
    if route_kwargs.get("unsupported_filters") == ["single_team_advanced_stat_summary"]:
        # The team's game summary has no ratings; the season board does.
        route_kwargs.pop("unsupported_filters")
    record = stat in (None, "wins", "losses", "win_pct")
    if stat is None and not _TEAM_PLAIN_BEST_SEASON.search(q):
        # "Celtics best clutch season": a stat the parser did not read.
        return None
    kwargs = _best_season_scope(parsed, {**out, "route_kwargs": route_kwargs}, kept)
    if kwargs is None:
        return None
    if stat == "losses" or _ranks_lower_is_better(stat):
        # Lower is better: "most losses" / "highest defensive rating" first
        # when said, else "best" is the lowest and "worst" the highest; a
        # plain "ranked by defensive rating" is lowest first, "losses" most.
        if re.search(r"\b(?:most|highest)\b", q):
            kwargs["ascending"] = False
        elif re.search(r"\b(?:fewest|lowest)\b|(?<!\bat\s)\bleast\b", q):
            kwargs["ascending"] = True
        elif re.search(r"\b(?:best|greatest)\b|\btop\b(?!\s+\d)", q):
            kwargs["ascending"] = True
        elif re.search(r"\bworst\b", q):
            kwargs["ascending"] = False
        else:
            kwargs["ascending"] = stat != "losses"
    kwargs.update(team=team, stat=stat or "win_pct")
    route = "team_record_leaderboard" if record else "season_team_leaders"
    return _rerouted_to_seasons(
        out, route, kwargs, "single_season: each of the team's seasons ranked on its own"
    )


# "teams with at least 50 wins", "seasons with 40 or more wins": a bound on
# each team season's wins. Group 1 is a floor, group 2 a ceiling.
class _WinBound:
    """``body`` after a verb, ending in its wins noun: "with 50 wins" or "won 50
    games" ("with 50 games" counts games played, not wins)."""

    def __init__(self, body: str, tail: str = "") -> None:
        self.patterns = (
            re.compile(rf"\b(?:with|had|having|of)\s+{body}\s*(?:wins|victories)\b{tail}"),
            re.compile(rf"\b(?:won|winning)\s+{body}\s*(?:wins|victories|games)\b{tail}"),
        )

    def search(self, q: str) -> re.Match | None:
        found = [m for m in (p.search(q) for p in self.patterns) if m]
        return min(found, key=lambda m: m.start()) if found else None


_WIN_FLOOR = _WinBound(
    r"(?:(?P<lead>at\s+least|more\s+than|over)\s+)?(?P<n>\d{1,2})\+?(?:\s+or\s+more)?"
)
_WIN_TEAMS = re.compile(r"\b(\d{1,2})[\s-]+win\b(?=\s+(?:teams?|seasons?)\b)")
_WIN_CEILING = _WinBound(
    r"(?:(?P<under>fewer\s+than|less\s+than|under)\s+(?P<u>\d{1,2})"
    r"|(?:at\s+most|no\s+more\s+than)\s+(?P<m>\d{1,2})"
    r"|(?P<o>\d{1,2})\s+or\s+(?:fewer|less))"
)
_WIN_CEILING_TAIL = _WinBound(r"(?P<t>\d{1,2})", r"\s+or\s+(?:fewer|less)\b")
_WIN_RANGE = _WinBound(r"between\s+(?P<a>\d{1,2})\s+and\s+(?P<b>\d{1,2})")
# Team-season stats a league season board ranks: (pattern, stat).
_LEAGUE_SEASON_STATS = (
    (r"\bnet\s+rating\b", "net_rating"),
    (r"\b(?:offensive|off)\s+rating\b", "off_rating"),
    (r"\b(?:defensive|def)\s+rating\b", "def_rating"),
    (r"\bpoint\s+differential\b|\bdifferential\b|\bmargin\b", "plus_minus_per_game"),
    # Bare "plus minus" is a player stat unless teams are named.
    (r"\bplus[\s/-]?minus\b", "plus_minus"),
    (
        r"\b(?:opponent|opp)\s+(?:points|ppg|scoring)\b|\bpoints\s+allowed\b",
        "opponent_pts_per_game",
    ),
    (r"\bpace\b", "pace"),
    (r"\btrue\s+shooting\b", "ts_pct"),
    (r"\b(?:three|3)[\s-]?(?:point|pt)?\s+(?:shooting|percentage)\b", "fg3_pct"),
    (r"\bfree[\s-]?throw\s+(?:shooting|percentage)\b", "ft_pct"),
    (r"\bthrees\b|\b(?:three|3)[\s-]?pointers\b", "fg3m"),
    (r"\bturnovers\b", "tov"),
    (r"\brebounds\b|\brebounding\b", "reb"),
    (r"\bassists\b", "ast"),
    (r"\bsteals\b", "stl"),
    (r"\bblocks\b", "blk"),
    (r"\b(?:points|scoring|ppg)\b", "pts"),
    (r"\bwins\b", "wins"),
    (r"\blosses\b", "losses"),
    (r"\brecords?\b|\bwin(?:ning)?\s*(?:%|percentage|pct)", "win_pct"),
    (r"\bdefensive\b", "def_rating"),
    (r"\boffensive\b", "off_rating"),
    (r"\bshooting\b", "fg_pct"),
)
# Words a league season board reads besides its stat, bound and span.
_LEAGUE_SEASON_WORDS = frozenset(
    "teams team seasons season single a an the with by ranked sorted ordered "
    "best worst most fewest least highest lowest top greatest which what who "
    "had have has show list me and in of all time ever nba history since from "
    "to through until between during this last current regular playoffs playoff "
    "postseason per game that did were was are".split()
)
_LEAGUE_SEASON_SPAN = re.compile(
    r"(?<!\d)(?:19|20)\d{2}(?:-\d{2})?s?(?!\d)|\ball[\s-]time\b|\bnba\s+history\b"
    r"|\bregular[\s-]season\b"
)
_TEAM_ONLY_SEASON_STATS = frozenset(
    {
        "net_rating",
        "off_rating",
        "def_rating",
        "plus_minus_per_game",
        "opponent_pts_per_game",
        "pace",
        "wins",
        "losses",
        "win_pct",
    }
)
_ADJECTIVE_STAT = {"def_rating": "opponent_pts_per_game", "off_rating": "pts"}
_WIN_COUNT = re.compile(
    r"\b(?:most|fewest|least|how\s+many|number\s+of|count\s+of)\s+"
    r"(?:\d{1,2}\+?[\s-]+win\b|(?:seasons|teams|times)\s+(?:with|of|winning|that\s+won)\b)"
)
_LEAGUE_SEASON_SPAN_COUNT = re.compile(
    r"\b(?:last|past|previous)\s+(?:\d+\s+)?seasons\b"
    r"|(?<!\btop\s)(?<!\bbest\s)(?<!\bworst\s)\b\d+\s+seasons\b"
)


def _league_season_limit(top_n: int | None, q: str) -> int:
    """ "best 50 win teams": the 50 is the wins floor, not the row count."""
    if top_n and re.search(rf"\b(?:best|top|worst)\s+{top_n}[\s-]+win\b", q):
        return 10
    return top_n or 10


def _win_bounds(q: str) -> tuple[int | None, int | None, str]:
    """The wins floor and ceiling a question sets, and ``q`` without them."""

    def cut(m: re.Match) -> str:
        return q[: m.start()] + " " + q[m.end() :]

    low = high = None
    m = _WIN_RANGE.search(q)
    if m:
        low, high = sorted(int(n) for n in (m.group("a"), m.group("b")))
        return low, high, cut(m)
    m = _WIN_CEILING_TAIL.search(q) or _WIN_CEILING.search(q)
    if m:
        groups = m.groupdict()
        if groups.get("u"):
            high = int(groups["u"]) - 1
        else:
            high = int(next(groups[k] for k in ("t", "m", "o") if groups.get(k)))
        q = cut(m)
    m = _WIN_FLOOR.search(q)
    if m:
        low = int(m.group("n")) + (1 if m.group("lead") in ("more than", "over") else 0)
        q = cut(m)
    else:
        m = _WIN_TEAMS.search(q)
        if m:
            low = int(m.group(1))
            q = cut(m)
    return low, high, q


def _league_team_seasons(parsed: dict, out: dict) -> dict | None:
    """ "teams with at least 50 wins ranked by net rating", "seasons with the
    most wins", "best point differential seasons": rank team seasons league-wide.
    """
    q = parsed["normalized_query"]
    if out.get("route") not in ("season_team_leaders", "team_record_leaderboard", "season_leaders"):
        return None
    if parsed.get("player") or parsed.get("team") or parsed.get("team_a") or parsed.get("team_b"):
        return None
    if _PLAYER_SUBJECT.search(q) or re.search(r"\bplayers?\b|\bfranchises?\b", q):
        return None
    if _WIN_COUNT.search(q):
        # "teams with the most 50 win seasons": a count of seasons, not a list.
        return None
    low, high, text = _win_bounds(q)
    bare = text
    seasons_board = bool(re.search(r"\bseasons\b", q)) and not _LEAGUE_SEASON_SPAN_COUNT.search(q)
    if low is None and high is None and not seasons_board:
        return None
    if low is not None and high is not None and low > high:
        return None
    found: list[str] = []
    for pattern, stat in _LEAGUE_SEASON_STATS:
        if re.search(pattern, text):
            text = re.sub(pattern, " ", text)
            if pattern.endswith("ive\\b") and found == [_ADJECTIVE_STAT[stat]]:
                # "best defensive teams by opponent points": the adjective
                # describes the stat the question names.
                continue
            found.append(stat)
    stats = list(dict.fromkeys("plus_minus_per_game" if s == "plus_minus" else s for s in found))
    if len(stats) > 1:
        return None
    stat = stats[0] if stats else ("wins" if low is not None or high is not None else None)
    if stat is None:
        return None
    if not (
        (stat in _TEAM_ONLY_SEASON_STATS and "plus_minus" not in found)
        or low is not None
        or high is not None
        or re.search(r"\bteams?\b", q)
    ):
        # "best scoring seasons" asks about players.
        return None
    if (low is not None or high is not None) and (
        (out.get("route_kwargs") or {}).get("season_type") or "Regular Season"
    ) != "Regular Season":
        # "teams with 50 wins ... in the playoffs": the wins are the regular
        # season's, which a playoff board does not count.
        return None
    text = _LEAGUE_SEASON_SPAN.sub(" ", text)
    text = re.sub(r"\btop\s+\d+\b", " ", text)
    if re.search(r"(?<!between\s)\b\d{4}(?:-\d{2})?\s+and\s+\d{4}(?:-\d{2})?\b", q):
        # "teams with 40 wins in 2024-25 and 2025-26" read the first season only.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["two_named_seasons"]
        refused["notes"] = [
            'unsupported_boundary: two seasons joined by "and" are not one span; ask '
            '"from 2024-25 to 2025-26" or for each season'
        ]
        return refused
    if parsed.get("start_season"):
        # "in the last 2 seasons": the parse already holds the span.
        text = re.sub(
            r"\b(?:over\s+)?(?:the\s+)?(?:last|past|previous)\s+(?:\d+|two|three|four|five)\s+seasons\b",
            " ",
            text,
        )
    if any(word not in _LEAGUE_SEASON_WORDS for word in re.findall(r"[a-z0-9%+'-]+", text)):
        # "teams with 50 wins at home": a filter this board does not read.
        return None
    route_kwargs = out.get("route_kwargs") or {}
    season_type = route_kwargs.get("season_type") or "Regular Season"
    start, end = route_kwargs.get("start_season"), route_kwargs.get("end_season")
    season = route_kwargs.get("season")
    notes = [n for n in out.get("notes") or [] if not n.startswith("unsupported_boundary")]
    if start:
        season = None
    elif names_current_season(q):
        # "teams with 40 wins this season".
        season = season or _seasons.season_for_date(_seasons.today())
    elif not _NAMED_SEASON_WORDS.search(q):
        from nbatools.commands._seasons import EARLIEST_SEASON, resolve_career

        season = None
        start, end = resolve_career(season_type)
        notes.append(f"default: every season since {EARLIEST_SEASON}")
    if season is None and not start:
        return None
    lower_better = (
        stat == "losses" or _ranks_lower_is_better(stat) or stat == "opponent_pts_per_game"
    )
    if re.search(r"\b(?:most|highest)\b", bare):
        ascending = False
    elif re.search(r"\b(?:fewest|lowest)\b|(?<!\bat\s)\bleast\b", bare):
        ascending = True
    elif re.search(r"\b(?:best|greatest)\b|\btop\b", bare):
        ascending = lower_better and stat != "losses"
    elif re.search(r"\bworst\b", bare):
        ascending = not lower_better or stat == "losses"
    else:
        # "teams with fewer than 20 wins": the fewest first.
        ascending = (lower_better and stat != "losses") or (
            stat == "wins" and high is not None and low is None
        )
    record = stat in ("wins", "losses", "win_pct")
    kwargs = {
        "season": season,
        "start_season": start,
        "end_season": end,
        "season_type": season_type,
        "stat": stat,
        "limit": _league_season_limit(parsed.get("top_n"), q),
        "ascending": ascending,
        "per_season": bool(start),
        "min_wins": low,
        "max_wins": high,
    }
    note = "single_season: each team season ranked on its own" if start else "team_season_board"
    bar_note = []
    if stat == "wins" and (low is not None or high is not None) and not parsed.get("top_n"):
        # "teams with 50 wins": every team season at the bound, not a top 10.
        kwargs["limit"] = 10000
        bar_note = [f"record_bar: wins:{'' if low is None else low}:{'' if high is None else high}"]
    rerouted = dict(out)
    rerouted.update(
        route="team_record_leaderboard" if record else "season_team_leaders",
        intent="leaderboard",
        route_kwargs=kwargs,
    )
    for key in ("season", "start_season", "end_season"):
        rerouted[key] = kwargs[key]
    # The parser read "50 wins ranked by point differential" as a points
    # threshold; publish the stat the board ranks, and the wins bound only in
    # its own kwargs and caveat, not as a bound on that stat.
    rerouted.update(stat=stat, min_value=None, max_value=None)
    rerouted["notes"] = notes + [note] + bar_note
    return rerouted


# "Curry best 3 point shooting game", "LeBron top 5 games", "worst shooting
# night": a list of that player's games ranked by one stat.
_PLAYER_GAME_LIST = re.compile(
    r"\b(?:best|worst|top|greatest|highest|lowest)\b(?:\s+[a-z0-9%-]+){0,4}?\s+"
    r"(?:games?|nights?|performances?|outings?)\b"
)
_PLAYER_GAME_LIST_BLOCKERS = re.compile(
    r"\bgame\s+score\b|\bper\s+game\b|\bin\s+a\s+row\b|\bstraight\b|\bstreaks?\b"
    r"|\bstretch(?:es)?\b|\bspan\b|\bseasons\b|\bsingle[\s-]season\b|\bin\s+a\s+season\b"
    r"|\baverage|\bavg\b|\brecord\b|\bdefen[sc]"
)
_GAME_SHOOTING_PATTERNS = tuple(
    (pattern.replace(r"seasons?\b", r"(?:games?|nights?|performances?|outings?)\b"), stat)
    for pattern, stat in _SEASON_SHOOTING_PATTERNS
)
_RATE_STATS = frozenset({"fg_pct", "fg3_pct", "ft_pct", "efg_pct", "ts_pct"})
_GAME_LIST_PERCENT_BOUND = re.compile(
    r"\b(over|above|better\s+than|at\s+least|under|below|less\s+than|worse\s+than)\s+"
    r"(\d+(?:\.\d+)?)\s*(?:%|percent)"
    r"(?:\s+(?:(?:from|at)\s+)?(?:the\s+)?"
    r"(three(?:[\s-]point\s+range)?|3|deep|downtown|(?:free[\s-]throw\s+)?line|stripe|"
    r"free\s+throws?|field))?"
)
_PLAYER_GAME_LIST_ROUTES = frozenset({"player_game_finder", "player_game_summary"})
# List nouns a league game list reads itself.
_LEAGUE_GAME_LIST_WORDS = re.compile(r"games?|nights?|performances?|outings?")
# Subjects and samples a league game list cannot apply.
_LEAGUE_LIST_UNREAD = re.compile(
    r"\b(?:guards?|forwards?|centers?|wings?|bigs?|big\s+m[ae]n)\b|\blast\s+\d+"
    r"(?!\s+(?:seasons?|years?|postseasons?|playoffs?)\b)"
)
# "in the last 10 games": each player's own last games, which a league list
# cannot apply.
_LEAGUE_LIST_LAST_GAMES = re.compile(
    r"\blast\s+\d+(?!\s+(?:seasons?|years?|postseasons?|playoffs?)\b)"
)
# What may follow a number the parse reads as a stat bound.
_LEAGUE_LIST_BOUND_TAIL = re.compile(
    r"\s*(?:\+|\s+or\s+(?:more|fewer|less))?\s*(?:points?|pts|rebounds?|reb|assists?|ast|"
    r"threes?|3s|3pm|turnovers?|tov|minutes?|mins?|steals?|stl|blocks?|blk|fouls?|"
    r"made\s+threes|free\s+throws?|field\s+goals?|(?:(?:win|game|loss)\s+)?margin)\b|\s+or\s+more\b"
)
# Seasons and dates in a league game list's tail.
_LEAGUE_LIST_DATES = re.compile(
    r"\b(?:19|20)\d\d\s*[-/]\s*(?:(?:19|20)?\d\d)\b(?:[-/]\d\d\b)?"
    r"|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"
    r"|\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b"
)
# Player groups a league game list has no filter for.
_LEAGUE_LIST_GROUP = re.compile(
    r"\b(?:for|among|from|of)\s+(?:the\s+)?(?:top\s+)?(?:\d+\s+)?(?:leading\s+)?"
    r"(?:scorers|shooters|rebounders|passers|all[\s-]?stars|stars|starters?\s+only|veterans|"
    r"mvps?|superstars)\b"
)
# Routes a league-wide "best shooting games" question lands on.
_LEAGUE_GAME_LIST_ROUTES = frozenset({"season_leaders", "season_team_leaders", "top_player_games"})


def _percent_rate(source: str | None, default: str) -> str:
    """The rate a "% from ..." bound names; the ranked rate when none."""
    if not source:
        return default
    if re.search(r"line|stripe|free", source):
        return "ft_pct"
    return "fg_pct" if source == "field" else "fg3_pct"


# "Lakers highest scoring games since 2024", "Lakers top 3 scoring games with
# 15 threes from 2023-24 to 2025-26": a span sent the team's list to its
# summary (one row, no games).
_TEAM_GAME_LIST = re.compile(
    r"\b(?:top|highest|biggest|best)\b(?:\s+\d+)?\s+(?P<adj>scoring|rebounding|assist|passing|"
    r"three[\s-]point|3[\s-]?(?:point|pt))\s+games\b"
    r"|\b(?:top|highest|biggest|best)\b(?:\s+\d+)?\s+games\s+by\s+(?P<by>[a-z]+(?:\s+[a-z]+)?)"
)
_TEAM_GAME_LIST_ADJ = {
    "scoring": "pts",
    "rebounding": "reb",
    "assist": "ast",
    "passing": "ast",
}


def accepted_stats():
    from nbatools.commands.game_finder import ALLOWED_STATS

    return ALLOWED_STATS


def _team_game_list(parsed: dict, out: dict) -> dict | None:
    if out.get("route") != "game_summary":
        return None
    route_kwargs = dict(out.get("route_kwargs") or {})
    q = parsed["normalized_query"]
    if not route_kwargs.get("team") or not route_kwargs.get("start_season"):
        return None
    match = _TEAM_GAME_LIST.search(q)
    if not match or _PLAYER_GAME_LIST_BLOCKERS.search(q):
        return None
    if route_kwargs.get("unsupported_filters") or re.search(
        r"\b(?:summary|stats|averages?|splits?)\b"
        # The opponent's stat ("points allowed", "opponent scoring") is not
        # the team's own.
        r"|\ballowed\b|\bgiven\s+up\b|\bopponents?\b|\bopp\b",
        q,
    ):
        return None
    # Only a stat the words name ranks the list: "best games" or "games by
    # month" stay the summary.
    adj = match.group("adj")
    if adj:
        stat = _TEAM_GAME_LIST_ADJ.get(adj, "fg3m")
    elif re.match(r"(?:point\s+)?differential|plus[\s-]?minus", match.group("by")):
        stat = "plus_minus"
    else:
        stat = detect_stat(match.group("by"))
        if stat is None:
            return None
    from inspect import signature

    from nbatools.commands.game_finder import build_result as finder

    accepted = set(signature(finder).parameters)
    if any(
        value not in (None, False, "", [], (), {})
        for key, value in route_kwargs.items()
        if key not in accepted
    ):
        # A filter the game list cannot apply: keep the summary.
        return None
    kwargs = {key: value for key, value in route_kwargs.items() if key in accepted}
    if stat not in accepted_stats():
        return None
    kwargs.update(stat=stat, sort_by="stat", limit=parsed.get("top_n") or 10, ascending=False)
    apply_player_game_context("game_finder", kwargs, q)
    rerouted = dict(out)
    rerouted.update(route="game_finder", intent="finder", route_kwargs=kwargs)
    rerouted.update(stat=kwargs["stat"], min_value=kwargs.get("min_value"))
    rerouted["notes"] = list(out.get("notes") or []) + [
        f"game_list: {route_kwargs['team']} games ranked by {kwargs['stat']}"
    ]
    return rerouted


def _league_game_list_refusal(parsed: dict) -> dict:
    # The board under it would answer a different question (season points).
    refused = _single_season_refusal(parsed)
    refused["route_kwargs"]["unsupported_filters"] = ["league_game_list_unread"]
    refused["notes"] = [
        "unsupported_boundary: league game lists rank every player's games; a group, "
        'number or recent-games window they do not read ("the top 10 scorers", "with 20 '
        'shots", "in the last 10 games") is not applied'
    ]
    return refused


def _player_game_list(parsed: dict, out: dict) -> dict | None:
    """ "Curry best 3 point shooting game": that player's games, best first.

    "best shooting games this season" with no player ranks every player's
    games the same way; the season boards answered season percentages.
    """
    q = parsed["normalized_query"]
    route_kwargs = dict(out.get("route_kwargs") or {})
    player = route_kwargs.get("player")
    league = (
        out.get("route") in _LEAGUE_GAME_LIST_ROUTES
        and not player
        and not parsed.get("player")
        and not route_kwargs.get("team")
        and not parsed.get("team")
        and not re.search(r"\bteams?\b|\bfranchises?\b", q)
    )
    if not league and (
        out.get("route") not in _PLAYER_GAME_LIST_ROUTES or not isinstance(player, str)
    ):
        return None
    # "in the last 3 seasons" is a span, not a season list.
    spanless = re.sub(r"\b(?:last|past|previous)\s+\d+\s+seasons\b", " ", q)
    if not _PLAYER_GAME_LIST.search(q) or _PLAYER_GAME_LIST_BLOCKERS.search(spanless):
        return None
    shooting = next(
        (stat for pattern, stat in _GAME_SHOOTING_PATTERNS if re.search(pattern, q)), None
    )
    if league:
        if shooting is None:
            # "highest scoring games": the league game board already ranks it.
            return None
        unclear = route_kwargs.get("unsupported_filters") or []
        if unclear not in ([], ["leaderboard_request_unclear"]):
            return None
        if unclear:
            # The board's parse is partial; answer only when every word it
            # could not read is one this list reads itself ("performances",
            # "over 50% from three"). "by a guard", "by a Laker" refuse.
            residual = (route_kwargs.get("leaderboard_eligibility") or {}).get("residual") or []
            # Bound words count as read only inside a "% ..." bound this list
            # applies; "under 25", "from deep", "in 10 years" are not.
            bound_words = {
                word
                for match in _GAME_LIST_PERCENT_BOUND.finditer(q)
                for word in match.group(0).split()
            }
            if not all(
                _LEAGUE_GAME_LIST_WORDS.fullmatch(str(word)) or str(word) in bound_words
                for word in residual
            ):
                return None
            # The residual misses filters the partial parse dropped ("for
            # rookies", "among guards", "in his last 10", "under 25").
            plain = _GAME_LIST_PERCENT_BOUND.sub(" ", q)
            if _LEAGUE_LIST_LAST_GAMES.search(plain):
                return _league_game_list_refusal(parsed)
            if _ROOKIE_SUBJECT.search(plain) or _LEAGUE_LIST_UNREAD.search(plain):
                return None
            # Seasons and dates ("2022-23", "jan 5") are read by the parse.
            dateless = _LEAGUE_LIST_DATES.sub(lambda m: " " * len(m.group(0)), plain)
            for number in re.finditer(r"\b\d+(?:\.\d+)?\b", dateless):
                if re.fullmatch(r"(?:19|20)\d\d", number.group(0)):
                    continue
                if not _LEAGUE_LIST_BOUND_TAIL.match(dateless, number.end()) and not re.match(
                    r"\s+(?:seasons?|years?|playoffs|postseasons)\b", dateless[number.end() :]
                ):
                    # "over 50% from three under 25": a number nothing applies.
                    return None
            plain = re.sub(r"\b(?:nights?|performances?|outings?)\b", "games", plain)
            try:
                again = _finalize_route_inner(_build_parse_state(plain))
            except ValueError:
                return None
            again_kwargs = again.get("route_kwargs") or {}
            explained = {"leaderboard_request_unclear", "compound_event_request_unexecutable"}
            if (
                again.get("route") not in _LEAGUE_GAME_LIST_ROUTES
                or not set(again_kwargs.get("unsupported_filters") or []) <= explained
            ):
                return None
            for key, value in again_kwargs.items():
                if key in ("unsupported_filters", "leaderboard_eligibility"):
                    continue
                if value not in (None, False, "", [], (), {}) and not route_kwargs.get(key):
                    # A filter the finder cannot take refuses below.
                    route_kwargs[key] = value
        if re.search(r"\bby\s+(?!(?:an?\s+)?players?\b)", q):
            # "by the top 10 scorers", "by a rookie": a subject this list
            # does not filter.
            return None
        if route_kwargs.get("last_n"):
            # "in the last 10 games" means each player's last games, which a
            # league game list cannot apply; the season board would answer
            # season percentages.
            return _league_game_list_refusal(parsed)
        head = _PLAYER_GAME_LIST.search(q)
        # Seasons, dates and percent bounds are read by the parse already.
        plain = _LEAGUE_LIST_DATES.sub(lambda m: " " * len(m.group(0)), q)
        plain = _GAME_LIST_PERCENT_BOUND.sub(lambda m: " " * len(m.group(0)), plain)
        if route_kwargs.get("series_situation") or parsed.get("series_situation"):
            # "in game 7", "when up 3-1": the series situation reads them.
            plain = re.sub(
                r"\bgames?\s+[1-7]\b|\b[0-4]\s*-\s*[0-4]\b",
                lambda m: " " * len(m.group(0)),
                plain,
            )
        for number in re.finditer(r"\b\d+(?:\.\d+)?\b", plain):
            if re.fullmatch(r"(?:19|20)\d\d", number.group(0)) or (
                head and number.end() <= head.end()
            ):
                # A year, or the list's own count ("top 5 shooting games").
                continue
            if not _LEAGUE_LIST_BOUND_TAIL.match(plain, number.end()) and not re.match(
                r"(?:st|nd|rd|th)\b|\s+(?:seasons?|years?|days?|weeks?|months?|playoffs|"
                r"postseasons)\b",
                plain[number.end() :],
            ):
                # "for the top 10 scorers": a number no filter reads.
                return _league_game_list_refusal(parsed)
        if _LEAGUE_LIST_GROUP.search(q):
            # "for the top scorers", "among all-stars": a group the list does
            # not filter.
            return _league_game_list_refusal(parsed)
        for key in ("unsupported_filters", "leaderboard_eligibility", "min_games", "per_season"):
            route_kwargs.pop(key, None)
        if parsed.get("min_value") is not None or parsed.get("max_value") is not None:
            # "worst shooting games under 15 points": the season board kept
            # the stat but not its bound.
            route_kwargs.update(
                stat=parsed.get("stat"),
                min_value=parsed.get("min_value"),
                max_value=parsed.get("max_value"),
            )
    if shooting == "fg_pct" and route_kwargs.get("stat") in _RATE_STATS:
        # "best shooting games shooting over 50% from three": the named rate.
        shooting = route_kwargs["stat"]
    if shooting and route_kwargs.get("min_value") == 3 and route_kwargs.get("stat") == "pts":
        # "3 point shooting": the 3 is not a points threshold.
        route_kwargs.pop("min_value")
        route_kwargs.pop("stat")
    elif shooting is None and out["route"] == "player_game_finder":
        # Already a ranked list of the stat asked for.
        return None
    elif (
        shooting
        and route_kwargs.get("stat") not in (None, shooting)
        and (route_kwargs.get("min_value") is not None or route_kwargs.get("max_value") is not None)
    ):
        # "worst shooting games under 15 points": the bound is on another
        # stat; keep it as a condition and rank by the shooting stat.
        bound = {
            "stat": route_kwargs.pop("stat"),
            "min_value": route_kwargs.pop("min_value", None),
            "max_value": route_kwargs.pop("max_value", None),
        }
        route_kwargs["conditions"] = list(route_kwargs.get("conditions") or []) + [bound]
    conditions = list(route_kwargs.get("conditions") or [])
    if shooting and route_kwargs.get("stat") == shooting:
        # A bound on the ranked rate ("over 50%", "at least 50%") becomes a
        # condition, so the finder's attempt floor still applies.
        bound = {
            "stat": shooting,
            "min_value": route_kwargs.pop("min_value", None),
            "max_value": route_kwargs.pop("max_value", None),
        }
        for key in ("min_value", "max_value"):
            if (bound[key] or 0) > 1:
                # "at least 50%" can arrive unscaled; percentages are fractions.
                bound[key] = bound[key] / 100
        if bound["min_value"] is not None or bound["max_value"] is not None:
            conditions.append(bound)
    percents = list(_GAME_LIST_PERCENT_BOUND.finditer(q)) if shooting else []
    named = [_percent_rate(m.group(3), shooting) for m in percents]
    if any(m.group(3) for m in percents):
        # "over 50% from three": the bound names its own rate, so a rate bound
        # the parser read on another rate is dropped.
        conditions = [c for c in conditions if c.get("stat") not in _RATE_STATS]
        if shooting == "fg_pct" and not re.search(r"\bfield[\s-]goal|\bfg\b", q):
            # Plain "shooting games over 50% from three" ranks the named rate.
            shooting = named[0]
            named = [_percent_rate(m.group(3), shooting) for m in percents]
    elif percents and any(c.get("stat") in _RATE_STATS for c in conditions):
        percents = []
    for match, rate in zip(percents, named):
        value = float(match.group(2))
        value = value / 100 if value > 1 else value
        if match.group(1) in ("over", "above", "better than"):
            conditions.append({"stat": rate, "min_value": value + 0.0001, "max_value": None})
        elif match.group(1) == "at least":
            conditions.append({"stat": rate, "min_value": value, "max_value": None})
        else:
            conditions.append({"stat": rate, "min_value": None, "max_value": value - 0.0001})
    if conditions:
        route_kwargs["conditions"] = conditions
    # "LeBron top 5 games" with no stat named: the top-games scoring shorthand.
    stat = shooting or route_kwargs.get("stat") or SCORING_SHORTHAND
    route_kwargs.pop("career_intent", None)
    from inspect import signature

    from nbatools.commands.player_game_finder import build_result as finder

    accepted = set(signature(finder).parameters)
    if any(
        value not in (None, False, "", [], (), {})
        for key, value in route_kwargs.items()
        if key not in accepted
    ):
        # A filter the game list cannot apply: keep the original answer.
        return None
    kwargs = {key: value for key, value in route_kwargs.items() if key in accepted}
    kwargs.update(
        stat=stat,
        sort_by="stat",
        limit=parsed.get("top_n") or 10,
        ascending=bool(re.search(r"\b(?:worst|lowest)\b", q)),
    )
    if shooting is None and not league:
        # "top 3 games by assists with 20 points from 2023-24 to 2025-26":
        # the summary route held no bound; read the game condition here.
        apply_player_game_context("player_game_finder", kwargs, q)
        stat = kwargs.get("stat") or stat
    rerouted = dict(out)
    rerouted.update(route="player_game_finder", intent="finder", route_kwargs=kwargs)
    rerouted.update(stat=stat, min_value=kwargs.get("min_value"))
    whose = f"{player}'s games" if player else "every player's games"
    rerouted["notes"] = list(out.get("notes") or []) + [f"game_list: {whose} ranked by {stat}"]
    return rerouted


# "worst free throw shooting games since 2020", "top 5 shooting performances
# this season", "best shooting games by a team": single-game lists the base
# parse could not map, or mapped to a season board.
_LEAGUE_GAME_LIST_FRAME = re.compile(
    r"^(?:(?:what|which)\s+(?:are|were)\s+)?(?:the\s+)?(?:nba\s+)?"
    r"(?P<dir>best|worst|top|highest|lowest|greatest)(?:\s+(?P<n>\d{1,2}))?\s+"
    r"(?:(?P<team>team)\s+)?"
    r"(?:(?P<rate>free[\s-]?throw|ft|three[\s-]?point|3[\s-]?(?:point|pt)|true|"
    r"effective(?:\s+field[\s-]goal)?|field[\s-]goal)\s+)?"
    r"(?P<what>shooting|scoring|rebounding|assist|passing)\s+"
    r"(?P<noun>games|performances|nights|outings)\b"
    r"(?:\s+(?:by|from|for)\s+an?\s+(?P<by>team|player))?"
)
_LEAGUE_GAME_LIST_RATES = (
    (r"free|ft", "ft_pct"),
    (r"three|3", "fg3_pct"),
    (r"true", "ts_pct"),
    (r"effective", "efg_pct"),
    (r"field", "fg_pct"),
)


_BOTH_SEASON_TYPES = re.compile(
    r"\bregular\s+season\s+(?:and|or|plus|&|,)\s+(?:the\s+)?(?:playoffs?|post[\s-]?season)\b"
    r"|\b(?:playoffs?|post[\s-]?season)\s+(?:and|or|plus|&|,)\s+(?:the\s+)?regular\s+season\b"
)


def _league_game_list_frame(parsed: dict) -> dict | None:
    """A league-wide single-game list in a wording the base parse misses.

    The question is answered as the canonical "best shooting games ..." with
    the same tail, so every filter in the tail goes through that list's
    guards; then the rate, the direction and the row count asked for are set.
    """
    q = parsed["normalized_query"]
    match = _LEAGUE_GAME_LIST_FRAME.match(q)
    if match is None or parsed.get("player") or parsed.get("team"):
        return None
    if parsed.get("game_list_reparse"):
        # The canonical wording is answered as it stands.
        return None
    tail = q[match.end() :]
    seasons = list(re.finditer(r"\b(?:19|20)\d\d(?:\s*-\s*\d\d)?\b", tail))
    if (
        len(seasons) > 1
        and not re.search(
            r"\b(?:to|through|thru|until|till|between)\b", tail[: seasons[-1].start()]
        )
    ) or _BOTH_SEASON_TYPES.search(tail):
        # "in 2024-25 and 2025-26", "regular season and playoffs": the parse
        # keeps one of them.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["two_season_windows"]
        refused["notes"] = [
            "unsupported_boundary: a game list covers one season, one span or one season "
            'type; ask for each, or a range ("from 2023-24 to 2025-26")'
        ]
        return refused
    team = bool(match.group("team")) or match.group("by") == "team"
    what = match.group("what")
    rate = match.group("rate")
    if what == "shooting":
        stat = next(
            (stat for pattern, stat in _LEAGUE_GAME_LIST_RATES if rate and re.match(pattern, rate)),
            "fg_pct",
        )
    elif rate:
        return None
    elif not team:
        # "best scoring performances": the scoring game board with games for
        # performances; "best scoring games" already reaches it.
        if match.group("noun") == "games":
            return None
        canonical = q[: match.start("noun")] + "games" + q[match.end("noun") :]
        out = _reparsed_as(parsed, canonical)
        return _counting_game_list(parsed, out, "top_player_games", what)
    else:
        # "highest scoring games by a team": the team game board, in the
        # wording it reads.
        if _wants_top_team_games(q):
            return None
        count = f" {match.group('n')}" if match.group("n") else ""
        noun = "assist" if what == "passing" else what
        canonical = f"{match.group('dir')}{count} team {noun} games" + q[match.end() :]
        out = _reparsed_as(parsed, canonical)
        return _counting_game_list(parsed, out, "top_team_games", what)
    canonical = "best shooting games" + tail
    if canonical == q:
        return None
    out = _reparsed_as(parsed, canonical)
    if out is None or out.get("route") != "player_game_finder":
        return None
    if not any("every player's games" in note for note in out.get("notes") or []):
        return None
    kwargs = dict(out["route_kwargs"])
    conditions = list(kwargs.get("conditions") or [])
    if stat != "fg_pct" and any(c.get("stat") in _RATE_STATS for c in conditions):
        percents = list(_GAME_LIST_PERCENT_BOUND.finditer(tail))
        rates = [c for c in conditions if c.get("stat") in _RATE_STATS]
        unbounded = _GAME_LIST_PERCENT_BOUND.sub(" ", tail)
        if (
            not percents
            or any(m.group(3) for m in percents)
            or len(percents) != len(rates)
            or any(c.get("stat") != "fg_pct" for c in rates)
            # "over 90% and over 50%": two floors, so one may be another rate.
            or sum(c.get("min_value") is not None for c in rates) > 1
            or sum(c.get("max_value") is not None for c in rates) > 1
            # "with fg% over 50%", "over 50% shooting": the bound names a
            # rate before or after it, so it is not on the ranked rate.
            or re.search(
                r"\b(?:fg|ts|efg|3p|ft)\b|%|\bfield[\s-]goal|\bshooting\b|\bpercent(?:age)?\b"
                r"|\btrue\b|\beffective\b|\bthrees?\b|\bfree[\s-]throws?\b",
                unbounded,
            )
        ):
            # A rate bound this wording does not explain: keep it unanswered.
            return None
        # "best free throw shooting games over 90%": the unnamed bound is on
        # the rate the list ranks, read as FG% by the canonical wording.
        kwargs["conditions"] = [
            dict(c, stat=stat) if c.get("stat") == "fg_pct" else c for c in conditions
        ]
    kwargs.update(
        stat=stat,
        ascending=match.group("dir") in ("worst", "lowest"),
        limit=int(match.group("n") or 10),
    )
    whose = "every player's games"
    if team:
        from inspect import signature

        from nbatools.commands.game_finder import build_result as team_finder

        accepted = set(signature(team_finder).parameters)
        if any(
            value not in (None, False, "", [], (), {})
            for key, value in kwargs.items()
            if key not in accepted
        ):
            # "best shooting games by a team in the clutch": a filter team
            # games cannot apply; the season board would drop "games".
            refused = _single_season_refusal(parsed)
            refused["route_kwargs"]["unsupported_filters"] = ["team_game_list_filter"]
            refused["notes"] = [
                "unsupported_boundary: league team game lists take seasons, dates, "
                "home/road, wins/losses and the opponent; this one adds a filter team "
                "games cannot apply"
            ]
            return refused
        kwargs = {key: value for key, value in kwargs.items() if key in accepted}
        out["route"] = "game_finder"
        whose = "every team's games"
    out["route_kwargs"] = kwargs
    out.update(stat=stat, min_value=kwargs.get("min_value"))
    out["notes"] = [note for note in out.get("notes") or [] if not note.startswith("game_list:")]
    out["notes"].append(f"game_list: {whose} ranked by {stat}")
    return out


def _named_team_game_list_frame(parsed: dict) -> dict | None:
    """ "Lakers worst shooting games", "best 3 point shooting games by the Celtics".

    The team's own games ranked by the shooting rate asked for, answered as
    the league team list with the same tail and then limited to that team.
    The team summary or plain game list answered without the rate or the
    direction.
    """
    team = parsed.get("team")
    q = parsed["normalized_query"]
    if not parsed.get("player") and not parsed.get("game_list_reparse") and _two_team_owners(q):
        # "best scoring games by the Lakers and Knicks": one team's list was
        # answered and the other dropped.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["two_team_game_lists"]
        refused["notes"] = [
            "unsupported_boundary: a game list covers one team or one team's players; "
            "ask for each team"
        ]
        return refused
    owner_after_opponent = False
    if isinstance(parsed.get("opponent"), str) and _LEAGUE_GAME_LIST_FRAME.match(q):
        # "best scoring games vs the Celtics by Lakers players": the opponent
        # read first and the owner was dropped. Entity-span extraction now
        # preserves the owner too; qualification must not depend on whether
        # the initial alias scan happened to find it.
        qualified_owner = _game_list_owner_after_opponent(q)
        if qualified_owner is not None:
            team = qualified_owner
            owner_after_opponent = True
        elif team is not None:
            return _team_group_refusal(parsed)
    elif (
        team is None
        and parsed.get("team_a")
        and parsed.get("team_b")
        and parsed.get("opponent") is None
        and _LEAGUE_GAME_LIST_FRAME.match(q)
    ):
        # "best scoring games by the Lakers vs the Celtics": read as a
        # matchup comparison of the two teams.
        team = parsed["team_a"]
        owner_after_opponent = True
    elif parsed.get("team_a") or parsed.get("team_b"):
        return None
    if not isinstance(team, str) or parsed.get("player") or parsed.get("game_list_reparse"):
        return None
    aliases = "|".join(
        re.escape(name)
        for name in sorted(TEAM_ALIASES, key=len, reverse=True)
        if TEAM_ALIASES[name] == team and name not in _WORD_TEAM_ALIASES
    )
    if not aliases:
        return None
    # "Lakers players worst shooting games", "... by Lakers players": the
    # team's players' own games, not the team's.
    prefix = re.match(rf"(?:the\s+)?(?P<alias>{aliases})(?:'s?)?\s+(?P<players>players?'?\s+)?", q)
    if prefix:
        players = bool(prefix.group("players"))
        league_q = q[prefix.end() :]
        alias = prefix.group("alias")
    else:
        match = _LEAGUE_GAME_LIST_FRAME.match(q)
        if match is None or match.group("by"):
            return None
        tail = q[match.end() :]
        # The owner may follow the list or close the question ("best free
        # throw shooting games over 90% by the Celtics").
        owner = re.search(
            rf"\s+(?:by|for|from|of|among)\s+(?:the\s+)?(?P<alias>{aliases})"
            rf"(?P<players>'?\s*players?)?\b",
            tail,
        )
        if owner is None:
            return None
        if not _clause_ends(tail, owner.end()):
            # "by Lakers centers", "by the Lakers' rookies": a group of the
            # team's players these lists do not read.
            return _team_group_refusal(parsed)
        players = bool(owner.group("players"))
        alias = owner.group("alias")
        league_q = q[: match.end()] + tail[: owner.start()] + tail[owner.end() :]
    match = _LEAGUE_GAME_LIST_FRAME.match(league_q)
    if match is None or match.group("by"):
        return None
    if (
        not players
        and not owner_after_opponent
        and _PLAYER_GROUP_WORDS.search(league_q, match.end())
    ):
        # "by the Lakers at center", "... shooting guards": the team's totals
        # would drop the group the question names.
        return _team_group_refusal(parsed)
    if players:
        return _team_players_game_list(parsed, team, league_q, match)
    if owner_after_opponent:
        # "best scoring games vs the Celtics by the Lakers": read with the
        # owner first, as "Lakers best scoring games vs the Celtics".
        from nbatools.commands._parse_helpers import _LIST_VS

        if not _opponents_end_cleanly(league_q):
            # "by the Lakers vs Celtics centers": the opponents' players.
            return _opponent_group_refusal(parsed)
        if _PLAYER_GROUP_WORDS.search(league_q, match.end()):
            # "... by the Lakers vs the Celtics at center": the team's totals
            # would drop the group.
            return _team_group_refusal(parsed)
        if (
            _GAME_LIST_ALLOWED.search(q)
            or len(_LIST_VS.findall(q)) != 1
            or re.search(r"\bcompared\b|\bthan\b", q)
        ):
            # Points allowed, a second "vs", a comparison, or the opponents'
            # own players: not this team's list against one opponent.
            return None
        named = _vs_team_lists(q)
        if len(named) != 1:
            return None
        expected = list(dict.fromkeys(named[0][1]))
        if team in expected:
            # "by the Lakers vs the Celtics and the Lakers".
            refused = _single_season_refusal(parsed)
            refused["route_kwargs"]["unsupported_filters"] = ["team_is_opponent"]
            refused["notes"] = [
                "unsupported_boundary: a team's games against itself are not a sample"
            ]
            return refused
        expected = expected[0] if len(expected) == 1 else expected
        try:
            out = _finalize_route(_build_parse_state(f"{alias} {league_q}"))
        except ValueError:
            return None
        out = dict(out)
        out["normalized_query"] = q
        kwargs = out.get("route_kwargs") or {}
        if out.get("route") is None and kwargs.get("unsupported_filters"):
            return out
        if out.get("route") != "game_finder" or kwargs.get("team") != team:
            return None
        if kwargs.get("opponent") != expected:
            return None
        if _owner_list_drops_a_word(alias, league_q, kwargs):
            # "... by the Lakers vs the Celtics winning players", "... under
            # 25": words the team's list does not read.
            refused = _single_season_refusal(parsed)
            refused["route_kwargs"]["unsupported_filters"] = ["team_game_list_words"]
            refused["notes"] = [
                "unsupported_boundary: this team game list does not read every word of the question"
            ]
            return refused
        return out
    if match.group("what") != "shooting":
        # "best scoring games by the Lakers": the team game list reads it.
        return None
    team_q = league_q
    if not match.group("team"):
        team_q = league_q[: match.end()] + " by a team" + league_q[match.end() :]
    state = _build_parse_state(team_q)
    if state.get("team") or state.get("player"):
        # Another team or a player in the tail: not this team's own list.
        return None
    out = _league_game_list_frame(state)
    if out is None:
        return None
    out = dict(out)
    out["normalized_query"] = q
    if out.get("route") != "game_finder":
        # A refusal that names its own reason.
        return out
    kwargs = dict(out["route_kwargs"], team=team)
    _refuse_team_as_own_opponent(kwargs)
    out["route_kwargs"] = kwargs
    out["team"] = team
    out["notes"] = [
        note.replace("every team's games", f"{team} games") for note in out.get("notes") or []
    ]
    return out


_TEAM_ALIAS_PATTERN = "|".join(
    re.escape(name)
    for name in sorted(TEAM_ALIASES, key=len, reverse=True)
    if name not in _WORD_TEAM_ALIASES
)
_TEAM_PAIR = (
    rf"(?:the\s+)?(?:{_TEAM_ALIAS_PATTERN})\s*(?:,|and|or|&|\+|/)\s*"
    rf"(?:the\s+)?(?:{_TEAM_ALIAS_PATTERN})\b"
)
# "Lakers and Knicks players worst shooting games".
_TEAM_PAIR_PREFIX = re.compile(rf"^{_TEAM_PAIR}(?:'s?|s')?(?:\s+players?'?)?\s+")
# "... by the Lakers and Knicks", "... for Lakers and Knicks players".
_TEAM_PAIR_OWNER = re.compile(rf"\s(?:by|for|from|of|among)\s+{_TEAM_PAIR}")


def _two_team_owners(q: str) -> bool:
    """A single-game list owned by two teams or two teams' players."""
    prefix = _TEAM_PAIR_PREFIX.match(q)
    if prefix is not None:
        return _LEAGUE_GAME_LIST_FRAME.match(q[prefix.end() :]) is not None
    match = _LEAGUE_GAME_LIST_FRAME.match(q) or _MOST_IN_A_GAME.match(q)
    if match is None:
        return False
    owner = _TEAM_PAIR_OWNER.search(q, match.end())
    return owner is not None and not _NOT_THE_TEAMS_OWN.search(q[: owner.start()])


# Owners that are not the team itself: "by opponents of the Lakers", "by
# former Lakers players".
# A group of a team's players named right after the team ("by Lakers centers",
# "by the Lakers' rookies", "vs the Celtics and Knicks bench"): these lists
# read the team, not the group, so the wording is refused rather than answered
# for every player. Anything else after the team opens the next clause.
_TEAM_PLAYERS_GROUP = re.compile(
    r"(?:'s?|s')(?!\s*(?:players?|team|season|franchise|squad|own)\b)"
    r"|\s+(?:(?:best|top|key|main|young|starting|bench|depth|role|perimeter|second[\s-]year)"
    r"\s+(?:players?|guys|men|five|5|lineup|unit|core|scorers?)\b"
    r"|all[\s-]?stars?|big\s+m[ae]n|big\s+(?:three|3|two|2)|sixth\s+m[ae]n|front\s*line"
    r"|free\s+agents?|draft\s+picks?|ball[\s-]?handlers?|non[\s-]?starters?)"
)
# What opens the next clause after a team: anything else there ("by the
# Lakers backups") is read as a group of the team's players and refused,
# since these lists read only the team.
_AFTER_TEAM_CLAUSE = re.compile(
    r"\s*(?:$|[,?.!;:()\-\u2013\u2014\"']|\d"
    r"|(?:in|since|this|last|past|during|from|over|under|at|on|vs\.?|versus|against|when"
    r"|with|without|while|before|after|between|through|thru|until|til|till|to|where|if"
    r"|who|that|which|home|away|road|regular|playoffs?|post[\s-]?season|and|or|by|for"
    r"|the|a|an|ever|all|of|so|lately|recently|historically|including|excluding|off|top"
    r"|min|minimum|max|please|ranked|ranking|list|overall|now|today|tonight|yet|only"
    r"|sorted|order|ordered|each|every|per|across|career|season|seasons|year|years"
    r"|first|early|late|both|also|ever|as|team|franchise|squad|ascending|descending"
    r"|just|yesterday|night|shooting|scoring|they|he|we|it|plus|show|right|games?|wins?"
    r"|losses|won|lost|winning|losing|holding|allowing|giving|having|getting|making"
    r"|hitting|going|while|led|leading|trailing|down|up|back|straight|consecutive)\b)"
)


# Player groups and positions anywhere in a team-totals list's tail ("at
# center", "with rookies", "just their guards", "in the frontcourt").
_PLAYER_GROUP_WORDS = re.compile(
    r"\b(?:guards?|centers?|forwards?|wings?|bigs|big\s+m[ae]n|front\s*court|back\s*court"
    r"|rookies?|starters?|bench|reserves?|back[\s-]?ups?|subs|sixth\s+m[ae]n"
    r"|all[\s-]?stars?(?!\s+(?:break|weekend|game))"
    r"|down\s+low|up\s+front|debut(?:s|ing)?|getting\s+minutes)\b"
)


# The words a team game list's tail reads after the opponent: time and
# place, results, stat bounds and ordering. Another word ("winning players",
# "under 25 year olds") is something the team's list would drop.
_OWNER_LIST_TAIL_WORDS = frozenset(
    """
    a an any the of in on at to for by from with without and or as so vs versus against
    games game ever all time times please only just their his its far yet now today
    tonight this since during before after between through thru until til till over
    under above below more less fewer than least most at most or more exactly each every
    per by season seasons year years day days regular playoff playoffs postseason
    post-season home away road neutral win wins won winning loss losses lost losing they
    we it he team point points pts rebound rebounds reb assist assists ast steal steals
    stl block blocks blk three threes 3s 3pm turnover turnovers tov fouls minutes
    overtime ot pointers pointer field goals goal free throws throw shooting scoring
    percent percentage pct made makes attempts attempted back-to-back back to yesterday
    overall both also list top show me right since january february march april may june
    july october november december jan feb mar apr jun jul oct nov dec plus up down by
    led leading trailing that where which when who whose while if meeting meetings
    matchup matchups
    """.split()
)


# Phrases whose ordinal or noun is not read alone ("in the second", "in
# league history" are checked word by word). A phrase is set aside only when
# the parse read exactly it: "in the 4th quarter" as quarter 4, not "in fourth
# quarters" or a second quarter named beside the first.
_OWNER_LIST_PHRASES = re.compile(
    r"\b(?:(?P<n>first|second|third|fourth|1st|2nd|3rd|4th)\s+(?P<kind>quarter|half|round)"
    r"|(?P<night>second|2nd)\s+(?:night|game)s?\s+of\s+(?:an?\s+|the\s+)?back[\s-]to[\s-]backs?"
    r"|nba\s+(?P<nba>history|playoffs|postseason))\b"
)
_ORDINALS = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3}
_ORDINALS.update({"fourth": 4, "4th": 4})


def _owner_list_phrase_read(phrase: re.Match, kwargs: dict) -> bool:
    if phrase.group("night"):
        return kwargs.get("back_to_back") is True
    if phrase.group("nba"):
        if phrase.group("nba") == "history":
            return bool(kwargs.get("start_season"))
        return kwargs.get("season_type") == "Playoffs"
    n = _ORDINALS[phrase.group("n")]
    kind = phrase.group("kind")
    if kind == "quarter":
        return kwargs.get("quarter") == str(n)
    if kind == "half":
        return n <= 2 and kwargs.get("half") == ("first" if n == 1 else "second")
    return kwargs.get("series_situation") == f"round_0{n}"


def _owner_list_blank_read_phrases(tail: str, kwargs: dict) -> str:
    seen: set[str] = set()
    out = tail
    for phrase in _OWNER_LIST_PHRASES.finditer(tail):
        kind = phrase.group("kind") or ("night" if phrase.group("night") else "nba")
        if kind in seen or not _owner_list_phrase_read(phrase, kwargs):
            continue
        seen.add(kind)
        out = out[: phrase.start()] + " " * len(phrase.group()) + out[phrase.end() :]
    return out


def _owner_list_drops_a_word(alias: str, league_q: str, kwargs: dict) -> bool:
    """A word or number after the opponent that the team's list does not read.

    Each number is moved by one and the list parsed again: a number the list
    reads ("since 2020", "over 120 points", "top 5") changes what it asks for.
    """
    lists = _vs_team_lists(league_q)
    if not lists:
        return False
    end = lists[-1][0]
    tail = league_q[end:]
    # Each run of words outside the list's usual vocabulary must change what
    # the list reads: "in the 4th quarter" or "on national TV" do, "winning
    # players" or "going big" do not.
    if re.search(r"\b(?:rounds?|finals)\b", tail) and not kwargs.get("series_situation"):
        # "in the first quarter of the first round": the round was not read.
        return True
    if re.search(r"\b(?:first|last|final|opening)\s+games?\s+of\b", tail):
        # "in the last game of the season" is not the last meeting.
        return True
    blanked = _owner_list_blank_read_phrases(tail, kwargs)
    words = list(re.finditer(r"\b[a-z][a-z'\-]*", blanked))
    runs: list[list] = []
    for word in words:
        if word.group().strip("'") in _OWNER_LIST_TAIL_WORDS:
            continue
        if runs and tail[runs[-1][-1].end() : word.start()].strip() == "":
            runs[-1].append(word)
        else:
            runs.append([word])
    for run in runs:
        other_tail = tail[: run[0].start()] + tail[run[-1].end() :]
        try:
            other = _finalize_route(_build_parse_state(f"{alias} {league_q[:end]}{other_tail}"))
        except ValueError:
            continue
        if other.get("route") == "game_finder" and (other.get("route_kwargs") or {}) == kwargs:
            return True
    for number in re.finditer(r"\d+", blanked):
        digits = number.group()
        moved = str((int(digits) + 1) % 10 ** len(digits)).zfill(len(digits))
        other_tail = tail[: number.start()] + moved + tail[number.end() :]
        if number.end() < len(tail) and tail[number.end()] == "-":
            # "2023-24": move both years together.
            after = re.match(r"-(\d+)", tail[number.end() :])
            if after:
                d2 = after.group(1)
                m2 = str((int(d2) + 1) % 10 ** len(d2)).zfill(len(d2))
                other_tail = (
                    tail[: number.start()] + moved + "-" + m2 + tail[number.end() + after.end() :]
                )
        if number.start() > 0 and tail[number.start() - 1] == "-":
            continue
        try:
            other = _finalize_route(_build_parse_state(f"{alias} {league_q[:end]}{other_tail}"))
        except ValueError:
            continue
        if other.get("route") == "game_finder" and (other.get("route_kwargs") or {}) == kwargs:
            return True
    return False


def _team_group_refusal(parsed: dict) -> dict:
    refused = _single_season_refusal(parsed)
    refused["route_kwargs"]["unsupported_filters"] = ["team_players_group"]
    refused["notes"] = [
        "unsupported_boundary: a team's game lists read the team or all its "
        "players, not a group of them"
    ]
    return refused


def _opponent_group_refusal(parsed: dict) -> dict:
    refused = _single_season_refusal(parsed)
    refused["route_kwargs"]["unsupported_filters"] = ["opponent_players_group"]
    refused["notes"] = [
        "unsupported_boundary: game lists read the opponent team, not a group of its players"
    ]
    return refused


def _clause_ends(text: str, pos: int) -> bool:
    if _TEAM_PLAYERS_GROUP.match(text, pos):
        return False
    return _AFTER_TEAM_CLAUSE.match(text, pos) is not None


# "points allowed by the Lakers": the opponents' games, which these lists do
# not read.
_GAME_LIST_ALLOWED = re.compile(
    r"\b(?:allow(?:ed|s|ing)?|conced(?:ed|es|ing)|surrender(?:ed|s)?|gave\s+up|given\s+up)\b"
)


def _vs_team_lists(text: str) -> list[tuple[int, list[str]]]:
    """Each "vs <team>( and <team>)*": where it ends, and its teams in order."""
    from nbatools.commands._parse_helpers import _LIST_SEP, _LIST_VS

    found = []
    for vs in _LIST_VS.finditer(text):
        first = _team_at(text, vs.end())
        if first is None:
            continue
        end, teams = first[0], [first[1]]
        while (sep := _LIST_SEP.match(text, end)) and (item := _team_at(text, sep.end())):
            end = item[0]
            teams.append(item[1])
        found.append((end, teams))
    return found


def _opponents_end_cleanly(text: str) -> bool:
    """Every "vs <team>" or "vs <team> and <team>" closes before the next clause."""
    return all(_clause_ends(text, end) for end, _ in _vs_team_lists(text))


_NOT_THE_TEAMS_OWN = re.compile(
    r"\b(?:opponents?|opposing|teammates?|former|ex|guarded|traded|against|vs\.?|versus"
    r"|allowed|conceded|surrendered|given\s+up|gave\s+up)\s*$"
)


def _game_list_owner_after_opponent(q: str) -> str | None:
    """The team in "... vs the Celtics by Lakers players", else None."""
    aliases = "|".join(
        re.escape(name)
        for name in sorted(TEAM_ALIASES, key=len, reverse=True)
        if name not in _WORD_TEAM_ALIASES
    )
    found = list(
        re.finditer(
            rf"\s+(?:by|for|from|of|among)\s+(?:the\s+)?(?P<alias>{aliases})"
            rf"(?:'?\s*players?)?\b",
            q,
        )
    )
    if len(found) != 1:
        return None
    match = found[0]
    if _NOT_THE_TEAMS_OWN.search(q[: match.start()]) or re.search(
        r"\b(?:opponents?|opposing|former|ex)\b", q
    ):
        return None
    return TEAM_ALIASES[match.group("alias")]


def _every_players_game_list(parsed: dict, league_q: str, match) -> dict | None:
    """Every player's single games, ranked by the stat the list names.

    The shooting list's wording carries the tail through its guards; the
    counted stat is set afterwards. A refusal that names its own reason is
    returned as it is (its route is None).
    """
    what = match.group("what")
    if match.group("team") or (match.group("rate") and what != "shooting"):
        return None
    if _GAME_LIST_ALLOWED.search(league_q):
        return None
    if not _opponents_end_cleanly(league_q):
        # "by Lakers players vs the Celtics starters": the opponents' players.
        return _opponent_group_refusal(parsed)
    lists = opponent_lists(league_q)
    if len(lists) > 1:
        return None
    opponents = None
    if lists:
        # "vs the Celtics and Knicks": read with the first team, then every
        # team in the list (the second was read as the owner).
        start, end, opponents = lists[0]
        first_end = _team_at(league_q, start)[0]
        league_q = league_q[:first_end] + league_q[end:]
        match = _LEAGUE_GAME_LIST_FRAME.match(league_q)
        if match is None:
            return None
    player_q = league_q
    if what != "shooting":
        player_q = league_q[: match.start("what")] + "shooting" + league_q[match.end("what") :]
    state = _build_parse_state(player_q)
    if state.get("team") or state.get("player"):
        return None
    try:
        out = _finalize_route(state)
    except ValueError:
        return None
    out = dict(out)
    out["normalized_query"] = parsed["normalized_query"]
    kwargs = dict(out.get("route_kwargs") or {})
    if out.get("route") is None and kwargs.get("unsupported_filters"):
        return out
    if (
        out.get("route") != "player_game_finder"
        or kwargs.get("player")
        or kwargs.get("team")
        or not any("every player's games" in note for note in out.get("notes") or [])
    ):
        return None
    if what != "shooting":
        if any(c.get("stat") in _RATE_STATS for c in kwargs.get("conditions") or []):
            # "best scoring games by Lakers players over 50%": not a bound on
            # the counted stat.
            return None
        kwargs["stat"] = _LEAGUE_GAME_LIST_COUNTS[what]
        out["stat"] = kwargs["stat"]
    if opponents:
        if kwargs.get("opponent") != opponents[0]:
            return None
        kwargs["opponent"] = list(dict.fromkeys(opponents))
        out["opponent"] = kwargs["opponent"]
    out["route_kwargs"] = kwargs
    return out


def _relabel_every_player(out: dict, whose: str) -> None:
    out["notes"] = [
        re.sub(
            r"game_list: every player's games ranked by \w+",
            f"game_list: {whose} games ranked by {out['route_kwargs']['stat']}",
            note,
        )
        for note in out.get("notes") or []
    ]


def _team_players_game_list(parsed: dict, team: str, league_q: str, match) -> dict | None:
    """ "Lakers players worst shooting games": every Lakers player's games."""
    out = _every_players_game_list(parsed, league_q, match)
    if out is None or out.get("route") is None:
        return out
    kwargs = out["route_kwargs"]
    kwargs["team"] = team
    # "Lakers players vs the Lakers": refused, as for the team's own games.
    _refuse_team_as_own_opponent(kwargs)
    if isinstance(kwargs.get("opponent"), list) and team in kwargs["opponent"]:
        kwargs["unsupported_filters"] = [
            *(kwargs.get("unsupported_filters") or []),
            "team_is_opponent",
        ]
    _relabel_every_player(out, f"{team} players'")
    return out


_GAME_LIST_POSITIONS = r"guards?|forwards?|centers?|bigs|big\s+m[ae]n|wings?"
_GAME_LIST_GROUP = rf"(?:rookies?(?:\s+(?:{_GAME_LIST_POSITIONS}))?|(?:{_GAME_LIST_POSITIONS}))\b"
_GAME_LIST_LEAD = (
    r"(?:(?:what|which)\s+(?:are|were)\s+)?(?:the\s+)?(?:nba\s+)?"
    r"(?:best|worst|top|highest|lowest|greatest)(?:\s+\d{1,2})?\s+"
)
# "rookies' best scoring games", "centers best rebounding games".
_GAME_LIST_GROUP_PREFIX = re.compile(
    rf"^(?:the\s+)?(?P<grp>{_GAME_LIST_GROUP})(?:'s?|s')?(?:\s+players?'?)?\s+"
    r"(?=(?:best|worst|top|highest|lowest|greatest)\b)"
)
# "best rookie scoring games", "top 5 center rebounding games".
_GAME_LIST_GROUP_ADJECTIVE = re.compile(
    rf"^(?P<lead>{_GAME_LIST_LEAD})(?P<grp>{_GAME_LIST_GROUP})\s+"
)
# "best scoring games by rookies", "worst shooting games among centers".
_GAME_LIST_GROUP_OWNER = re.compile(
    rf"\s+(?:by|from|for|among)\s+(?:an?\s+|the\s+)?(?P<grp>{_GAME_LIST_GROUP})"
    r"(?:'?\s*players?)?\b"
)
# A group mention still in the question once the owner is taken out.
_GAME_LIST_GROUP_LEFT = re.compile(
    rf"\b(?:rookies?|{_GAME_LIST_POSITIONS}|point|shooting\s+guards?|small\s+forwards?"
    r"|power\s+forwards?|sophomores?|veterans?)\b"
)


def _group_game_list_frame(parsed: dict) -> dict | None:
    """ "best scoring games by rookies", "worst shooting games by centers".

    Every player's single games limited to that season's rookies or to the
    players listed at the position group, ranked as the league list ranks.
    """
    q = parsed["normalized_query"]
    # The frame owns the group, while the existing season parser owns time.
    # Move an explicit leading season behind the frame so reparsing keeps both.
    leading_season = re.match(
        r"^(?:in|during|for)\s+(?:the\s+)?(?P<season>\d{4}-\d{2})"
        r"(?:\s+season)?\s*,?\s+",
        q,
    )
    if leading_season and leading_season.group("season") == parsed.get("season"):
        q = q[leading_season.end() :] + " in " + leading_season.group("season")
    if parsed.get("game_list_reparse") or parsed.get("player") or not _no_team_owner(parsed, q):
        return None
    if re.search(r"\brookies?\s+of\s+the\s+year\b", q) or _GAME_LIST_ALLOWED.search(q):
        # An award, or the opponents' games.
        return None
    found = _GAME_LIST_GROUP_PREFIX.match(q)
    if found is not None:
        league_q = q[found.end() :]
    else:
        found = _GAME_LIST_GROUP_ADJECTIVE.match(q)
        if found is not None:
            league_q = found.group("lead") + q[found.end() :]
        else:
            match = _LEAGUE_GAME_LIST_FRAME.match(q)
            if match is None or match.group("by"):
                return None
            owners = list(_GAME_LIST_GROUP_OWNER.finditer(q, match.end()))
            if len(owners) != 1:
                return None
            found = owners[0]
            league_q = q[: found.start()] + q[found.end() :]
    match = _LEAGUE_GAME_LIST_FRAME.match(league_q)
    if match is None or match.group("by") or match.group("team"):
        return None
    if _GAME_LIST_GROUP_LEFT.search(league_q[match.end() :]):
        # A second group, a narrower position or another role: not one
        # group's list.
        return None
    group = found.group("grp")
    rookies = bool(re.match(r"rookies?\b", group))
    position_term = re.sub(r"^rookies?\s*", "", group)
    position = None
    if position_term:
        position = _POSITION_GROUP_PATTERNS.get(re.sub(r"\s+", " ", position_term))
        if position is None:
            return None
    out = _every_players_game_list(parsed, league_q, match)
    if out is None or out.get("route") is None:
        return out
    kwargs = out["route_kwargs"]
    if kwargs.get("last_n") is not None:
        # A "last N games" window of one group is not read here.
        return None
    whose = []
    if rookies:
        kwargs["rookies_only"] = True
        whose.append("rookies'")
    if position:
        kwargs["position"] = position
        out["position_filter"] = position
        whose = [f"{position}" + ("" if rookies else "'")]
        if rookies:
            whose = [f"rookie {position}'"]
    _relabel_every_player(out, whose[0])
    return out


def _no_team_owner(parsed: dict, q: str) -> bool:
    """No team owns the list; a team read only from an opponent list ("vs the
    Celtics and Knicks" made New York the team) is not an owner."""
    team = parsed.get("team")
    if parsed.get("team_a") or parsed.get("team_b"):
        return False
    if team is None:
        return True
    lists = opponent_lists(q)
    return len(lists) == 1 and team in lists[0][2][1:]


def _opponent_list_game_list_frame(parsed: dict) -> dict | None:
    """ "best scoring games vs the Celtics and Knicks": every player's games
    against any of them (the second team was read as the owner)."""
    if parsed.get("game_list_reparse") or parsed.get("player"):
        return None
    q = parsed["normalized_query"]
    match = _LEAGUE_GAME_LIST_FRAME.match(q)
    if match is None or match.group("by") or match.group("team"):
        return None
    if len(opponent_lists(q)) != 1 or not _no_team_owner(parsed, q):
        return None
    if not _opponents_end_cleanly(q):
        # "vs the Celtics and Knicks rookies": the opponents' players, which
        # the game lists do not read (the last team was read as the owner).
        return _opponent_group_refusal(parsed)
    if _two_team_owners(q) or _GAME_LIST_GROUP_OWNER.search(q, match.end()):
        return None
    return _every_players_game_list(parsed, q, match)


# "most points in a game by a rookie": the scoring game list of that group.
_MOST_IN_A_GAME = re.compile(
    r"^(?:what\s+(?:is|was|are|were)\s+)?(?:the\s+)?most\s+"
    r"(?P<stat>points|rebounds|assists)\s+in\s+(?:an?|one)\s+(?:single\s+)?game\b"
)
_MOST_IN_A_GAME_WHAT = {"points": "scoring", "rebounds": "rebounding", "assists": "assist"}


def _most_in_a_game_frame(parsed: dict) -> dict | None:
    """ "most points in a game by a rookie", "... by Lakers players".

    Read as the group's or the team's players' scoring game list; a question
    with no such owner keeps the league game board.
    """
    if parsed.get("game_list_reparse") or parsed.get("player"):
        return None
    q = parsed["normalized_query"]
    match = _MOST_IN_A_GAME.match(q)
    if match is None:
        return None
    canonical = f"best {_MOST_IN_A_GAME_WHAT[match.group('stat')]} games" + q[match.end() :]
    state = _build_parse_state(canonical)
    out = _group_game_list_frame(state) or _named_team_game_list_frame(state)
    if out is None:
        return None
    out = dict(out)
    out["normalized_query"] = q
    if out.get("route") not in ("player_game_finder", None):
        return None
    return out


_LEAGUE_GAME_LIST_COUNTS = {
    "scoring": "pts",
    "rebounding": "reb",
    "assist": "ast",
    "passing": "ast",
}


def _counting_game_list(parsed: dict, out: dict | None, route: str, what: str) -> dict | None:
    """The reparsed counting list, when it ranks the stat the words name."""
    if out is None:
        return None
    kwargs = out.get("route_kwargs") or {}
    if kwargs.get("unsupported_filters"):
        # Already a refusal that names its own reason ("by rookies").
        return out
    if out.get("route") != route:
        return None
    if any(
        value is not None
        for value in (
            out.get("min_value"),
            out.get("max_value"),
            kwargs.get("min_value"),
            kwargs.get("max_value"),
        )
    ):
        # "best scoring performances over 40 points": the game board ranks
        # but does not filter by a bound.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["game_list_bound_unapplied"]
        refused["notes"] = [
            "unsupported_boundary: this game list ranks one stat; a bound such as "
            '"over 40 points" is not applied to it'
        ]
        return refused
    if kwargs.get("stat") != _LEAGUE_GAME_LIST_COUNTS[what]:
        # "best scoring performances in wins by 20 or more": the margin took
        # the ranked stat and its bound was lost.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["game_list_stat_conflict"]
        refused["notes"] = [
            "unsupported_boundary: this game list ranks one stat; a margin or second "
            "stat beside it is not applied as a filter"
        ]
        return refused
    return out


def _reparsed_as(parsed: dict, canonical: str) -> dict | None:
    state = _build_parse_state(canonical)
    state["game_list_reparse"] = True
    try:
        out = _finalize_route(state)
    except ValueError:
        return None
    out = dict(out)
    out.pop("game_list_reparse", None)
    out["normalized_query"] = parsed["normalized_query"]
    return out


# Short decades ("the 90s", "the '80s") are already four digits here.
_NAMED_DECADE = re.compile(r"\bthe\s+(?:19|20)\d0s\b")
_NAMED_DECADE_PHRASE = re.compile(
    r"\b(?:(?:in|during|of|from|over)\s+)?the\s+(?:19|20)\d0s"
    r"(?:\s+(?:and|to|through|thru)\s+(?:the\s+)?(?:19|20)\d0s)?\b"
)
_DECADE_BUCKETS = re.compile(r"\b(?:by|per|each|every)\s+decade\b|\bdecades\b")
_RECORD_WORDS = re.compile(r"\brecords?\b|\bwin(?:ning)?\s*(?:%|pct|percentage)")


def _decade_stat_board(parsed: dict, out: dict) -> dict | None:
    """ "most points in a season in the 2010s": a stat board over that decade.

    The decade record board ranks team records; a stat question landed there
    and answered wins. The named decade is folded into the equivalent year
    range and the question parsed again, so every other filter (rookies, home,
    totals, minimum games) is kept exactly as the range form keeps it.
    """
    if out.get("route") != "record_by_decade_leaderboard":
        return None
    q = parsed["normalized_query"]
    if not _NAMED_DECADE.search(q) or _DECADE_BUCKETS.search(q):
        return None
    stat = parsed.get("stat")
    record = (
        stat in (None, "wins", "losses", "win_pct")
        or _RANKED_WINS_LOSSES.search(q)
        or _RECORD_WORDS.search(q)
    )
    if record and not parsed.get("single_season_intent") and not _PLAYER_SUBJECT.search(q):
        # "best record in the 2010s": the decade record board.
        return None
    phrases = list(_NAMED_DECADE_PHRASE.finditer(q))
    if len(phrases) != 1:
        # Two decades not joined by "and"/"to" ("the 2010s by a rookie
        # compared to the 2020s"): folding them would drop whatever sits
        # between, and the record board would answer wins. Refuse.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["leaderboard_request_unclear"]
        refused["notes"] = [
            "unsupported_boundary: ask about one decade or one year range at a time"
        ]
        return refused
    starts = [int(year) for m in phrases for year in re.findall(r"\d{4}", m.group(0))]
    # "the 2010s and the 2020s": one span from the first decade to the last.
    first, last = min(starts), max(starts) + 9

    # Playoff years name the season ending in them, so the 2020s playoffs
    # (2020-21 to 2029-30) are "from 2021 to 2030".
    def _reparse(shift: int) -> dict:
        span = f"from {first + shift} to {last + shift}"
        return _finalize_route(
            _build_parse_state(q[: phrases[0].start()] + span + q[phrases[-1].end() :])
        )

    # Playoff years can read as the season ending in them ("the finals"),
    # so check which reading starts the span at the decade's first season.
    want = f"{first}-{str(first + 1)[2:]}"
    rerouted = _reparse(0)
    if (rerouted.get("route_kwargs") or {}).get("start_season") not in (None, want):
        shifted = _reparse(1)
        if (shifted.get("route_kwargs") or {}).get("start_season") == want:
            rerouted = shifted
    if rerouted.get("route") in (None, "record_by_decade_leaderboard"):
        return None
    rerouted["normalized_query"] = q
    rerouted["notes"] = list(rerouted.get("notes") or []) + [f"decade: read as {first} to {last}"]
    if first < 1996:
        rerouted["notes"].append("coverage: data starts in 1996-97")
    return rerouted


# "against rookies" names opponents, not the players ranked.
_ROOKIE_SUBJECT = re.compile(
    r"(?<!\bagainst\s)(?<!\bvs\s)(?<!\bvs\.\s)(?<!\bversus\s)\brookies?\b"
    r"(?!\s+(?:head\s+)?coach)"
)
# "guards with the best record": a position group of players.
_POSITION_SUBJECT = re.compile(r"\b(guards|forwards|centers|big\s+men|bigs|wings)\b")
_PLAYER_SUBJECT = re.compile(
    r"\bplayers?\b|\bby\s+an?\s+(?:player|individual)\b|"
    + _ROOKIE_SUBJECT.pattern
    + "|"
    + _POSITION_SUBJECT.pattern
)
# Team-record kwargs a player wins board can keep.
_PLAYER_WINS_KEPT = frozenset(
    {
        "season",
        "start_season",
        "end_season",
        "season_type",
        "stat",
        "limit",
        "ascending",
        "home_only",
        "away_only",
        "per_season",
        "opponent",
        "start_date",
        "end_date",
    }
)


def _player_wins_board(parsed: dict, out: dict) -> dict | None:
    """ "most playoff wins by a player": players ranked by games won.

    The record board ranks teams; a player's wins are the games he played
    that his team won, and his record ("players with the best record") is
    those wins over the games he played.
    """
    q = parsed["normalized_query"]
    if (
        out.get("route") == "record_by_decade_leaderboard"
        and _PLAYER_SUBJECT.search(q)
        and not re.search(r"\bteams?\b|\bfranchises?\b", q)
    ):
        # "players with the most wins by decade": the decade board ranks
        # teams; a player board per decade is not built yet.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["player_record_by_decade"]
        refused["notes"] = [
            "unsupported_boundary: player wins and records are ranked over one season or "
            'one span ("players with the most wins in the 2010s"), not decade by decade'
        ]
        return refused
    if out.get("route") != "team_record_leaderboard":
        return None
    route_kwargs = out.get("route_kwargs") or {}
    stat = route_kwargs.get("stat")
    if stat not in ("wins", "losses", "win_pct") or not _PLAYER_SUBJECT.search(q):
        return None
    if re.search(r"\bteams?\b|\bfranchises?\b", q):
        # "teams with the most wins when their best players rest".
        return None
    if parsed.get("team") or parsed.get("player"):
        return None
    position = _POSITION_SUBJECT.search(q)
    if position and route_kwargs.get("unsupported_filters") == ["position_filter"]:
        # "most wins by guards": the team board cannot filter positions; the
        # player board can.
        route_kwargs = {k: v for k, v in route_kwargs.items() if k != "unsupported_filters"}
    if any(
        value not in (None, False, "", [], (), {})
        for key, value in route_kwargs.items()
        if key not in _PLAYER_WINS_KEPT
    ):
        # "players with the most road wins": a filter this board would drop.
        return None
    kwargs = {key: route_kwargs.get(key) for key in ("season", "start_season", "end_season")}
    kwargs.update(
        season_type=route_kwargs.get("season_type") or "Regular Season",
        stat="win_pct" if stat == "win_pct" else "games_played",
        limit=route_kwargs.get("limit") or 10,
        ascending=bool(route_kwargs.get("ascending")),
        min_games=parsed.get("min_games") or 1,
        opponent=route_kwargs.get("opponent"),
        start_date=route_kwargs.get("start_date"),
        end_date=route_kwargs.get("end_date"),
        wins_only=stat == "wins",
        losses_only=stat == "losses",
        home_only=bool(route_kwargs.get("home_only")),
        away_only=bool(route_kwargs.get("away_only")),
        per_season=bool(route_kwargs.get("per_season")),
        rookies_only=bool(_ROOKIE_SUBJECT.search(q)),
        role=detect_role(q),
    )
    if position:
        kwargs["position"] = re.sub(r"\s+", " ", position.group(1))
    notes = list(out.get("notes") or [])
    named = bool(_NAMED_SEASON_WORDS.search(q))
    if parsed.get("single_season_intent") and not kwargs["start_season"] and not named:
        # "most wins in a single season by a player": every season since 1996-97.
        from nbatools.commands._seasons import EARLIEST_SEASON, resolve_career

        kwargs["season"] = None
        kwargs["start_season"], kwargs["end_season"] = resolve_career(kwargs["season_type"])
        notes.append(f"default: every season since {EARLIEST_SEASON}")
    if parsed.get("single_season_intent") and kwargs["start_season"]:
        kwargs["per_season"] = True
    rerouted = dict(out)
    rerouted.update(route="season_leaders", intent="leaderboard", route_kwargs=kwargs)
    for key in ("season", "start_season", "end_season"):
        rerouted[key] = kwargs[key]
    outcome = {"wins": "won", "losses": "lost", "win_pct": "won or lost"}[stat]
    rerouted["notes"] = notes + [f"player_{stat}: games played that the player's team {outcome}"]
    return rerouted


# The most anyone has had in one NBA game. "players with 2000 points" asks for a
# season total: no game ever reached the number.
_SINGLE_GAME_RECORD = {"pts": 100, "reb": 55, "ast": 30, "stl": 11, "blk": 17, "fg3m": 14}
# The smallest number read as a total. Just above the record ("12 steals",
# "31 assists") a total is no likelier than a typo for a game; leave it there.
_SEASON_TOTAL_FLOOR = {"pts": 150, "reb": 100, "ast": 50, "stl": 25, "blk": 25, "fg3m": 25}
# Wording a season-total list cannot honour: a single game ("in one game",
# "last night"), a per-season repeat ("in each of the last 2 seasons", "in
# both"), a game-count window ("first 60 games", "before the all star break"),
# game totals ("games with 250 total points") or a second condition ("or").
_SEASON_TOTAL_REFUSES = re.compile(
    r"\b(?:per\s+game|a\s+game|one\s+game|single[-\s]game|in\s+a\s+night|last\s+night|"
    r"tonight|yesterday|average|averag(?:ed|ing)|and|or|"
    r"\d+\s+games?|all[-\s]?star|break|games?\s+with)\b"
)
# "1500 points in each of the last 2 seasons", "in both", "in multiple
# seasons": a total repeated across seasons, which the list does not count.
_SEASON_TOTAL_REPEAT = re.compile(
    r"\b(?:each|both|multiple|several|every\s+season|\d+\s+(?:different\s+)?seasons|"
    r"(?:two|three|four|five)\s+seasons|\d+\s+times)\b"
)
# Wording that is part of a plain threshold list, not a second condition.
_SEASON_TOTAL_PLAIN = re.compile(
    r"\bor\s+(?:more|better|higher|above|greater|over)\b|\bevery\s+(?:player|one)\b"
)
# A named player's total "in a season", "seasons with", "2000-point seasons".
_NAMED_PLAYER_SEASON_WORD = re.compile(
    r"\b(?:in\s+(?:a|one|any)\s+(?:single\s+)?season|single[\s-]season|seasons)\b"
)
# Filters a season-total threshold list cannot apply; any of them keeps the
# question on its own route.
_SEASON_TOTAL_STOPS = (
    "player",
    "player_a",
    "player_b",
    "team_a",
    "team_b",
    "max_value",
    "last_n",
    "with_player",
    "without_player",
    "unresolved_without_player",
    "clutch",
    "quarter",
    "half",
    "back_to_back",
    "rest_days",
    "one_possession",
    "nationally_televised",
    "opponent_quality",
    "opponent_conference",
    "opponent_division",
    "opponent_player",
    "occurrence_event",
    "series_situation",
    "playoff_round_filter",
    "team_bench_scoring_boundary",
    "compound_occurrence_conditions",
)


# "20000 career points", "1000 total rebounds", "scored 2000": a number the
# threshold reader leaves when a word sits between it and the stat.
_TOTAL_NUMBER_STAT = re.compile(
    r"\b(\d{3,6})(?!\d)\s+(?:(?:career|total|season|regular[-\s]season|playoff|"
    r"postseason)\s+)?(points?|pts|rebounds?|assists?|steals?|blocks?|threes|3s|"
    r"three\s+pointers|3\s+pointers)\b"
)
# "in scoring 2016" names a season, so only the verb reads a total.
_SCORED_NUMBER = re.compile(
    r"\bscor(?:ed|es?)\s+(?:at\s+least\s+|over\s+|more\s+than\s+)?(\d{3,6})(?!\d)"
)


def _season_total_wording(q: str, stat: str | None) -> tuple[str | None, float | None]:
    """The stat and number of a total the threshold reader did not read."""
    if match := _TOTAL_NUMBER_STAT.search(q):
        return detect_stat(match.group(2)) or stat, float(match.group(1))
    if stat in (None, "pts") and (match := _SCORED_NUMBER.search(q)):
        return "pts", float(match.group(1))
    return stat, None


def _season_total_threshold_board(parsed: dict) -> dict | None:
    """ "how many players scored 2000 points", "players with 500 rebounds":
    every player whose season total reaches the number.

    No player has had that many in a game, so the number is a season total
    (or a total over a named span), never a per-game threshold.
    """
    q = parsed["normalized_query"]
    stat, value = parsed.get("stat"), parsed.get("min_value")
    if re.search(r"\b\d{1,3},\d{3}\b", q):
        # "players with 1,500 points": the threshold reader took "500".
        q = re.sub(r"\b(\d{1,3}),(\d{3})\b", r"\1\2", q)
        value = None
    if value is None:
        stat, value = _season_total_wording(q, stat)
    floor = _SEASON_TOTAL_FLOOR.get(stat or "")
    if floor is None or value is None or value < floor:
        return None
    plain = _SEASON_TOTAL_PLAIN.sub(" ", q)
    if _SEASON_TOTAL_REPEAT.search(plain) and _PLAYER_SUBJECT.search(q):
        # Refuse rather than fall back to a game count that reads the total
        # as one game ("0 players have had a game with 1500+ points").
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["season_total_repeat"]
        refused["notes"] = [
            "unsupported_boundary: a total reached in several seasons is not counted "
            'yet; ask for one season or a span ("players with 1500 points in a season '
            'since 2020")'
        ]
        return refused
    if _SEASON_TOTAL_REFUSES.search(plain):
        # The list would drop it and answer a different question.
        return None
    if len(parsed.get("threshold_conditions") or []) > 1:
        return None
    # "LeBron seasons with 1500 points", "how many times has LeBron scored 2000
    # points in a season": one named player's seasons at the total (a game
    # list read the total as one game).
    named = parsed.get("player")
    named_seasons = (
        isinstance(named, str)
        and bool(_NAMED_PLAYER_SEASON_WORD.search(q))
        and not _PLAYER_SUBJECT.search(q)
    )
    stops = [k for k in _SEASON_TOTAL_STOPS if not (named_seasons and k == "player")]
    if any(parsed.get(key) not in (None, False, "", [], {}) for key in stops):
        return None
    unresolved = parsed.get("unresolved_with_player")
    if unresolved and not re.match(r"\d", str(unresolved)):
        # "players with 1000 total rebounds" is the threshold, not a teammate.
        return None
    if not (named_seasons or _PLAYER_SUBJECT.search(q) or re.search(r"\bwho\b", q)) or re.search(
        r"\bteams?\b|\bfranchises?\b", q
    ):
        return None
    season_type = parsed.get("season_type") or "Regular Season"
    from nbatools.commands._seasons import int_to_season

    notes = list(parsed.get("notes") or [])
    season = parsed.get("season")
    year = int(value)
    if season and season == int_to_season(year - 1) and len(re.findall(rf"\b{year}\b", q)) == 1:
        # "players with 2000 playoff points": the number was read as the 2000
        # playoffs; it is the total, so the latest season answers.
        from nbatools.commands._seasons import default_end_season

        season = default_end_season(season_type)
        notes.append(f"no season specified: defaulted to {season}")
    kwargs = {
        "season": season,
        "start_season": parsed.get("start_season"),
        "end_season": parsed.get("end_season"),
        "season_type": season_type,
        "stat": f"{stat}_total",
        "limit": 10,
        "min_games": 1,
        "ascending": False,
        "min_total": value,
        "team": parsed.get("team"),
        "opponent": parsed.get("opponent"),
        "start_date": parsed.get("start_date"),
        "end_date": parsed.get("end_date"),
        "home_only": bool(parsed.get("home_only")),
        "away_only": bool(parsed.get("away_only")),
        "wins_only": bool(parsed.get("wins_only")),
        "losses_only": bool(parsed.get("losses_only")),
        "rookies_only": bool(_ROOKIE_SUBJECT.search(q)),
        "role": detect_role(q),
    }
    position = _POSITION_SUBJECT.search(q)
    if position:
        kwargs["position"] = re.sub(r"\s+", " ", position.group(1))
    if named_seasons:
        kwargs["player"] = named
        if parsed.get("season_defaulted"):
            # "LeBron seasons with 1500 points": every season he played.
            from nbatools.commands._seasons import EARLIEST_SEASON, resolve_career

            kwargs["season"] = None
            kwargs["start_season"], kwargs["end_season"] = resolve_career(season_type)
            notes = [n for n in notes if not n.startswith("no season specified")]
            notes.append(f"default: every season since {EARLIEST_SEASON}")
        if kwargs["start_season"]:
            kwargs["per_season"] = True
            notes.append("single_season: each player season ranked on its own")
    elif parsed.get("single_season_intent") and parsed.get("season_defaulted"):
        # "players with 2000 points in a season": every season served.
        from nbatools.commands._seasons import EARLIEST_SEASON, resolve_career

        kwargs["season"] = None
        kwargs["start_season"], kwargs["end_season"] = resolve_career(season_type)
        notes = [n for n in notes if not n.startswith("no season specified")]
        notes.append(f"default: every season since {EARLIEST_SEASON}")
    if parsed.get("single_season_intent") and kwargs["start_season"]:
        # "2000 points in a season since 2010": each player season on its own.
        kwargs["per_season"] = True
        notes.append("single_season: each player season ranked on its own")
    # Not ":g": "over 1500" is 1500.0001 and must stay a strict floor.
    amount = format(value, "f").rstrip("0").rstrip(".")
    label = f"{amount}+ {stat} ({kwargs['stat']})"
    # The headline names every filter the list applied.
    where = [
        text
        for flag, text in (
            (kwargs["home_only"], "at home"),
            (kwargs["away_only"], "on the road"),
            (kwargs["wins_only"], "in wins"),
            (kwargs["losses_only"], "in losses"),
            (kwargs["opponent"], "against {opponent}"),
        )
        if flag
    ]
    start, end = kwargs["start_date"], kwargs["end_date"]
    if start or end:
        where.append(
            f"on {start}"
            if start == end
            else f"from {start} to {end}"
            if start and end
            else f"since {start}"
            if start
            else f"through {end}"
        )
    subject = f"{named} seasons" if named_seasons else "players"
    notes.append(f"season_total_list: {subject} with {label}" + "".join(f"|{w}" for w in where))
    out = dict(parsed)
    out.update(route="season_leaders", intent="leaderboard", route_kwargs=kwargs, notes=notes)
    for key in ("season", "start_season", "end_season"):
        out[key] = kwargs[key]
    out["confidence"] = compute_parse_confidence(out)
    out["alternates"] = generate_alternates(out)
    return out


# "how many players average 25 points", "players averaging 10 rebounds",
# "Lakers players averaging 20", "who averages 8 assists": every qualified
# player whose per-game average reaches the number (it counted single games).
_AVERAGE_WORDING = re.compile(
    r"\baverag(?:e|es|ed|ing)\b|\bper\s+game\b|\b(?:ppg|rpg|apg|spg|bpg)\b"
)
_AVERAGE_STAT_WORDS = {
    "pts": r"points?|pts|ppg",
    "reb": r"rebounds?|boards?|rebs|rpg",
    "ast": r"assists?|asts|dimes|apg",
    "stl": r"steals?|stls|spg",
    "blk": r"blocks?|blks|bpg",
    "fg3m": r"threes?|3s|3pm|(?:three|3)[- ]?pointers?",
}
_AVERAGE_STAT_WORD = "|".join(_AVERAGE_STAT_WORDS.values())
_MONTH_NAMES = (
    r"(?:january|february|march|april|may|june|july|august|september|october|november|"
    r"december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)"
)
_AVERAGE_OP = (
    r"(?:(?P<op>over|more\s+than|above|at\s+least|under|below|less\s+than|fewer\s+than|"
    r"up\s+to)\s+)?"
)
_AVERAGE_BOUND = (
    _AVERAGE_OP
    + r"(?P<num>\d+(?:\.\d+)?|\.\d+)\s*(?P<plus>\+)?\s*(?:or\s+(?:more|better|higher)\s+)?"
)
# "players averaging 25.5 points", "over 10 rpg", "at least 1.5 steals".
_AVERAGE_STAT_BOUND = re.compile(
    rf"(?<![\w.]){_AVERAGE_BOUND}(?P<stat>{_AVERAGE_STAT_WORD})\b(?!\s+(?:or\s+)?(?:more|fewer)\s+than)"
)
# "Lakers players averaging 20", "rookies averaging 15 this season": points.
# Only when the number closes the question or a time/place word follows; any
# other word after it ("20 minutes", "3 turnovers", "25 PER") is its own stat.
_AVERAGE_BARE_BOUND = re.compile(
    rf"\baverag(?:e|es|ed|ing)\s+{_AVERAGE_OP}(?P<num>\d{{1,2}}(?:\.\d+)?|\.\d+)"
    r"(?P<plus>\+)?(?:\s+or\s+(?:more|better|higher))?"
    r"(?=\s*(?:$|[?.!,]|(?:this|last|since|for|at\s+home|on\s+the\s+road|vs\.?|versus|"
    r"against|during|a\s+game|per\s+game|a\s+night)\b"
    # "in the playoffs", "in 2024-25", "in December", "in wins"; not "in
    # assists", "in the paint", "from three", "at the line".
    rf"|(?:in|from)\s+(?:the\s+)?(?:playoffs|postseason|regular\s+season|wins|losses|"
    rf"(?:19|20)\d{{2}}|{_MONTH_NAMES})\b))"
)
_AVERAGE_STATS = frozenset(_AVERAGE_STAT_WORDS)
_AVERAGE_REFUSES = re.compile(
    r"\b(?:and|or(?!\s+(?:more|better|higher)\b)|a\s+game\s+with|single[-\s]game|in\s+a\s+night|"
    r"last\s+\d+(?!\s+(?:seasons?|years?)\b)|\d+\s+games?|career|all[-\s]?time|in\s+a\s+season|"
    r"each\s+season|every\s+season|per\s+(?:\d+|minute)|shooting|on\s+\d+(?:\.\d+)?\s*%|"
    r"between|bench|reserves?|conference|division|east(?:ern)?|west(?:ern)?|minutes?|mpg|"
    # "this season vs last season": a comparison of two samples.
    r"(?:vs\.?|versus|compared\s+(?:to|with))\s+(?:last|this|the\s+previous|previous)\s+"
    r"(?:season|year)|"
    # "players under 25 averaging 20 points": an age.
    r"years?\s+old|age|ages|aged|younger|older|(?:under|over)\s+\d+\s+(?:who\s+)?averag\w*)\b"
)
# "who averages 30 points in a game": one game, not the season's average.
_AVERAGE_ONE_GAME = re.compile(r"\bin\s+(?:a|one|any)\s+(?:single\s+)?game\b")


def _average_bound(q: str) -> tuple[str, float, str | None] | None:
    """The stat, number and operator of an average threshold, or None."""
    bounds = list(_AVERAGE_STAT_BOUND.finditer(q))
    if bounds:
        if len(bounds) != 1:
            return None
        m = bounds[0]
        stat = next(
            key
            for key, words in _AVERAGE_STAT_WORDS.items()
            if re.fullmatch(words, m.group("stat"))
        )
    else:
        m = _AVERAGE_BARE_BOUND.search(q)
        if not m:
            return None
        stat = "pts"
    op = re.sub(r"\s+", " ", m.group("op")) if m.group("op") else None
    return stat, float(m.group("num")), op


def _season_average_threshold_board(parsed: dict) -> dict | None:
    q = parsed["normalized_query"]
    if not _AVERAGE_WORDING.search(q) or _AVERAGE_ONE_GAME.search(q):
        return None
    if re.search(r"\b(?:teams|opponents)\s+(?:that|who|which)\s+averag", q):
        # "Lakers record vs teams who average 115": the opponents' season, not
        # a list of players.
        return None
    bound = _average_bound(q)
    if bound is None:
        return None
    stat, value, op = bound
    team_players = bool(parsed.get("team")) and bool(
        re.search(r"\bplayers?\b|\bwho\b", q) or _POSITION_SUBJECT.search(q)
    )
    if not (
        _PLAYER_SUBJECT.search(q)
        or _POSITION_SUBJECT.search(q)
        or re.search(r"^who\b|\bwho\s+(?:has\s+)?averag", q)
        or team_players
    ):
        return None
    stops = [k for k in _SEASON_TOTAL_STOPS if k not in ("occurrence_event",)]
    if (
        any(parsed.get(key) not in (None, False, "", [], {}) for key in stops)
        or _AVERAGE_REFUSES.search(q)
        or op in ("under", "below", "less than", "fewer than", "up to")
        or len({c.get("stat") for c in parsed.get("threshold_conditions") or []}) > 1
        or (parsed.get("team") and not team_players)
    ):
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["season_average_condition"]
        refused["notes"] = [
            "unsupported_boundary: players by scoring average take one stat at or above a "
            "number with a season, span, team, position, opponent, home/road, wins/losses "
            "or dates; this one adds a condition or bound the average list cannot apply"
        ]
        return refused
    strict = op in ("over", "more than", "above")
    season_type = parsed.get("season_type") or "Regular Season"
    season = parsed.get("season")
    if not (season or parsed.get("start_season")):
        season = default_season_for_context(season_type)
    kwargs = {
        "season": season,
        "start_season": parsed.get("start_season"),
        "end_season": parsed.get("end_season"),
        "season_type": season_type,
        "stat": f"{stat}_per_game",
        "limit": 10,
        "ascending": False,
        # "over 25 points": a strict floor (an average of exactly 25 is out).
        "min_total": value + 1e-9 if strict else value,
        "team": parsed.get("team"),
        "opponent": parsed.get("opponent"),
        "start_date": parsed.get("start_date"),
        "end_date": parsed.get("end_date"),
        "home_only": bool(parsed.get("home_only")),
        "away_only": bool(parsed.get("away_only")),
        "wins_only": bool(parsed.get("wins_only")),
        "losses_only": bool(parsed.get("losses_only")),
        "rookies_only": bool(_ROOKIE_SUBJECT.search(q)),
        "role": detect_role(q),
    }
    position = _POSITION_SUBJECT.search(q)
    if position:
        kwargs["position"] = re.sub(r"\s+", " ", position.group(1))
    if any(
        kwargs[key]
        for key in (
            "opponent",
            "start_date",
            "end_date",
            "home_only",
            "away_only",
            "wins_only",
            "losses_only",
        )
    ):
        # "players averaging 25 vs the Celtics": a few games each; every player's
        # average over the games he played counts (a 3-game floor dropped them).
        kwargs.update(min_games=1, exact_min_games=True)
    amount = (">" if strict else "") + format(value, "f").rstrip("0").rstrip(".")
    where = [
        text
        for flag, text in (
            (kwargs["home_only"], "at home"),
            (kwargs["away_only"], "on the road"),
            (kwargs["wins_only"], "in wins"),
            (kwargs["losses_only"], "in losses"),
            (kwargs["opponent"], "against {opponent}"),
        )
        if flag
    ]
    start, end = kwargs["start_date"], kwargs["end_date"]
    if start or end:
        where.append(
            f"from {start} to {end}"
            if start and end
            else f"since {start}"
            if start
            else f"through {end}"
        )
    counted = bool(re.match(r"^how\s+many\b", q))
    out = dict(parsed)
    out.update(
        route="season_leaders",
        intent="leaderboard",
        route_kwargs=kwargs,
        count_intent=counted or bool(parsed.get("count_intent")),
        distinct_player_count=counted,
        notes=list(parsed.get("notes") or [])
        + [
            f"season_total_list: players with {amount}+ {stat} ({kwargs['stat']})"
            + "".join(f"|{w}" for w in where)
        ],
    )
    for key in ("season", "start_season", "end_season"):
        out[key] = kwargs[key]
    out["confidence"] = compute_parse_confidence(out)
    out["alternates"] = generate_alternates(out)
    return out


# A decade ranked by something other than its record.
_DECADE_STAT_CUE = re.compile(
    r"\b(?:scor\w*|offens\w*|defens\w*|differential|rating|points?|pointers?|threes?|"
    r"rebound\w*|assists?|blocks?|steals?|shooting)\b"
)


def _decade_superlative_stat(parsed: dict, out: dict) -> dict | None:
    """ "best decade for points": refuse rather than rank decades by record.

    "best decade" alone is a record question; with a stat it asks for a
    decade board the record tables cannot give.
    """
    q = parsed["normalized_query"]
    if out.get("route") not in ("record_by_decade", "record_by_decade_leaderboard"):
        return None
    if not _DECADE_SUPERLATIVE.search(q):
        return None
    stat = parsed.get("stat")
    if stat in (None, "wins", "losses", "win_pct") and not _DECADE_STAT_CUE.search(q):
        return None
    refused = _single_season_refusal(parsed)
    refused["route_kwargs"]["unsupported_filters"] = ["decade_stat"]
    refused["notes"] = [
        "unsupported_boundary: decades are ranked by record; ask for one decade's "
        'stat leaders by name ("most points in the 2010s")'
    ]
    return refused


_AGAINST_TAIL = re.compile(
    r"\b(?:against|vs\.?|versus)(?=(?:\s+(?:in|the|at|home|on|road|away|this|last|season|"
    r"seasons|year|since|playoffs|postseason|regular|after|all|star|break|so|far|january|"
    r"february|march|april|may|june|july|october|november|december|\d{4}(?:-\d{2})?))*\s*\??$)"
)


# "teams with a winning record", "how many teams are over .500": a record bar
# on the team board (every team at it, uncut). A bar after "vs" / "against" /
# "beat" is an opponent filter, not this.
_RECORD_BARS = (
    (re.compile(r"\bwinning\s+records?\b|\b(?:over|above)\s+\.500\b"), "winning"),
    (re.compile(r"\blosing\s+records?\b|\b(?:under|below)\s+\.500\b"), "losing"),
    (
        re.compile(
            r"(?:\bat\s+)?(?<![\w.])\.500\s+or\s+(?:better|above|higher)\b|\bat\s+least\s+\.500\b"
        ),
        "at_least_500",
    ),
    (re.compile(r"(?:\bat\s+)?(?<![\w.])\.500\s+or\s+(?:worse|below|lower)\b"), "at_most_500"),
    # "winning teams" is the glossary's .500-or-better bar (as an opponent
    # filter too); "teams .500 or better" arrives here in that form.
    (re.compile(r"\bwinning\s+teams\b"), "at_least_500"),
    (re.compile(r"\blosing\s+teams\b"), "losing"),
)
_RECORD_BAR_NOT_A_POPULATION = re.compile(
    r"\b(?:vs\.?|versus|against|beat|beaten|played|play|facing|faced|opponents?|when|"
    r"players?|with\s+(?:the|a)\s+(?:best|worst)|games?)\b"
)


# Words a record-bar question may carry besides the bar itself.
_RECORD_BAR_SCOPE = re.compile(
    r"^(?:\s*(?:how|many|which|what|who|list|show|me|all|the|teams?|franchises?|nba|league|"
    r"have|has|had|having|with|a|an|are|were|is|was|there|that|who|finished|finish|ended|end|"
    r"record|records|currently|now|in|at|home|on|road|away|this|last|season|year|years|seasons|"
    r"since|playoffs|postseason|regular|after|star|break|so|far|of|january|february|march|"
    r"april|may|june|july|october|november|december|win|winning|percentage|pct|"
    r"\d{4}(?:-\d{2})?|\d{4}s|[?.,]))*\s*$"
)


def _team_record_bar_board(parsed: dict) -> dict | None:
    q = parsed["normalized_query"]
    if not re.search(r"\bteams?\b|\bfranchises?\b", q) or _RECORD_BAR_NOT_A_POPULATION.search(q):
        return None
    if any(
        parsed.get(key)
        for key in ("team", "player", "opponent", "team_a", "team_b", "opponent_quality", "last_n")
    ):
        return None
    bar = next((name for pattern, name in _RECORD_BARS if pattern.search(q)), None)
    if bar is None:
        return None
    rest = _SEASON_SPAN.sub(" ", q)
    for pattern, _ in _RECORD_BARS:
        rest = pattern.sub(" ", rest)
    if not _RECORD_BAR_SCOPE.match(rest) or _dates_over_seasons(parsed):
        # "in the East", "that made the playoffs", "on back to backs", "every
        # season", "and 10 home losses": the board would drop the condition.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["record_bar_condition"]
        refused["notes"] = [
            "unsupported_boundary: teams by record take a season, a span, dates, home/road "
            "or the playoffs; this one adds a condition the record board cannot apply"
        ]
        return refused
    season_type = parsed.get("season_type") or "Regular Season"
    season = parsed.get("season")
    if not (season or parsed.get("start_season")):
        season = default_season_for_context(season_type)
    start_date, end_date = parsed.get("start_date"), parsed.get("end_date")
    if (start_date or end_date) and season:
        # "in October" was read before the season was known (today's year);
        # read it within the board's season.
        start_date, end_date = extract_date_range(q, season)
    kwargs = {
        "season": season,
        "start_season": parsed.get("start_season"),
        "end_season": parsed.get("end_season"),
        "season_type": season_type,
        "stat": "win_pct",
        "limit": 30,
        "ascending": bar in ("losing", "at_most_500"),
        "record_bar": bar,
        "home_only": bool(parsed.get("home_only")),
        "away_only": bool(parsed.get("away_only")),
        "start_date": start_date,
        "end_date": end_date,
    }
    counted = bool(re.match(r"^how\s+many\b", q))
    out = dict(parsed)
    out.update(
        route="team_record_leaderboard",
        intent="leaderboard",
        route_kwargs=kwargs,
        count_intent=counted or bool(parsed.get("count_intent")),
        distinct_team_count=counted,
        notes=list(parsed.get("notes") or [])
        + [
            f"record_bar: {bar}"
            + (" at home" if kwargs["home_only"] else " on the road" if kwargs["away_only"] else "")
        ],
    )
    # Response metadata reads the season and dates from the parse state.
    for key in ("season", "start_season", "end_season", "start_date", "end_date"):
        out[key] = kwargs[key]
    out["confidence"] = compute_parse_confidence(out)
    out["alternates"] = generate_alternates(out)
    return out


# "which teams have a winning record against the Lakers": the bar is on each
# team's record against that opponent (the board listed every opponent).
_HEAD_TO_HEAD_LEAD = r"\s+(?:against|vs\.?|versus)\b"
_HEAD_TO_HEAD_BARS = (
    (re.compile(rf"\bwinning\s+records?{_HEAD_TO_HEAD_LEAD}"), "winning"),
    (re.compile(rf"\blosing\s+records?{_HEAD_TO_HEAD_LEAD}"), "losing"),
    (
        re.compile(
            rf"(?<![\w.])\.500\s+or\s+(?:better|above|higher){_HEAD_TO_HEAD_LEAD}"
            rf"|\bat\s+least\s+\.500{_HEAD_TO_HEAD_LEAD}"
        ),
        "at_least_500",
    ),
    (
        re.compile(
            rf"(?<![\w.])\.500\s+or\s+(?:worse|below|lower){_HEAD_TO_HEAD_LEAD}"
            rf"|\bat\s+most\s+\.500{_HEAD_TO_HEAD_LEAD}"
        ),
        "at_most_500",
    ),
)


def _head_to_head_record_bar(parsed: dict, out: dict) -> dict | None:
    kwargs = out.get("route_kwargs") or {}
    if (
        out.get("route") != "team_record_leaderboard"
        or not kwargs.get("opponent")
        or kwargs.get("team")
        or kwargs.get("record_bar")
    ):
        return None
    q = parsed["normalized_query"]
    bar = next((name for pattern, name in _HEAD_TO_HEAD_BARS if pattern.search(q)), None)
    if bar is None:
        return None
    kwargs = dict(kwargs)
    kwargs.update(
        stat="win_pct",
        record_bar=bar,
        limit=30,
        ascending=bar in ("losing", "at_most_500"),
    )
    counted = bool(re.match(r"^how\s+many\b", q))
    result = dict(out)
    result.update(
        route_kwargs=kwargs,
        count_intent=counted or bool(out.get("count_intent")),
        distinct_team_count=counted or bool(out.get("distinct_team_count")),
        notes=[note for note in out.get("notes") or [] if not str(note).startswith("record_bar:")]
        + [
            f"record_bar: {bar}"
            + (" at home" if kwargs.get("home_only") else "")
            + (" on the road" if kwargs.get("away_only") else "")
        ],
    )
    result["confidence"] = compute_parse_confidence(result)
    result["alternates"] = generate_alternates(result)
    return result


# "which Laker has the most triple doubles", "most 30 point games by a
# Celtic": one of the team's players (the singular was not read as a team).
_TEAM_SINGULARS = {
    "laker": "lakers", "celtic": "celtics", "knick": "knicks", "warrior": "warriors",
    "bull": "bulls", "cavalier": "cavaliers", "cav": "cavs", "maverick": "mavericks",
    "mav": "mavs", "nugget": "nuggets", "piston": "pistons", "rocket": "rockets",
    "pacer": "pacers", "clipper": "clippers", "pelican": "pelicans", "sixer": "sixers",
    "76er": "76ers", "blazer": "blazers", "trail blazer": "trail blazers", "spur": "spurs",
    "raptor": "raptors", "hornet": "hornets", "hawk": "hawks", "wizard": "wizards",
    "grizzly": "grizzlies", "timberwolf": "timberwolves",
}  # fmt: skip
# Only leads that name some one player: "no / every / each Laker" would be
# read as "some Laker" (the opposite), and "a Laker game" is a team game.
_TEAM_SINGULAR = re.compile(
    r"\b(?P<lead>a|an|which|what|any|one)\s+"
    r"(?P<name>" + "|".join(sorted(_TEAM_SINGULARS, key=len, reverse=True)) + r")\b(?!')"
    r"(?!\s+games?\b)"
)


def _team_singular(q: str) -> str:
    def rewrite(m: re.Match) -> str:
        before = q[: m.start()]
        if (
            re.search(r"\bgames?\b", before)
            and not q.startswith("how many")
            and not re.search(r"\d+\+?\s*[- ]?\s*[a-z]+\s+games?\b|\bdoubles?\b", before)
        ):
            # "best shooting games by a Laker": a game list the boards do not
            # build for one team's players; left as it was.
            return m.group(0)
        return f"{m.group('lead')} {_TEAM_SINGULARS[m.group('name')]} player"

    return _TEAM_SINGULAR.sub(rewrite, q)


# "which Lakers player has the most 30 point games", "who has the most triple
# doubles for the Celtics": a board of that team's players (it listed team
# games, or the whole league).
_TEAM_PLAYER_SUBJECT = re.compile(
    r"\b(?:which|what)\s+(?:[a-z0-9.']+\s+){0,2}?players?\b"
    r"|\b(?:by|for|from)\s+an?\s+[a-z0-9.' ]+?\s+player\b"
    r"|\bplayers?\s+(?:with|who|has|had|have|that|in)\b"
    r"|\bwho\s+(?:has|had|have|leads?|led|scored|recorded|got|made|hit)\b"
    r"|\bleaders?\b|\bleading\b"
)
_TEAM_PLAYER_MOST = re.compile(r"\b(?:most|leads?|led|leaders?|leading)\b")
# "who has the best plus minus on the Lakers", "highest ppg on the Lakers": a
# per-game board of the team's players (it listed team games or summarized
# the team). Only with a named stat; "best game" stays a game.
_TEAM_PLAYER_BEST = re.compile(r"\b(?:best|highest|top)\b")
_SINGLE_GAME_WORDS = re.compile(
    r"\bin\s+(?:a|one|any)\s+(?:single\s+)?game\b|\bsingle[\s-]game\b|\bgame[\s-]high\b"
)
_TEAM_PLAYER_UNREAD = re.compile(
    r"\bfewest\b|\bleast\b|\bstreaks?\b|\bin\s+a\s+row\b|\bstraight\b|\bconsecutive\b"
    r"|\bsame\s+game\b|\btogether\b|\bcombined\b"
)
_TEAM_PLAYER_CONTEXT_KEYS = (
    "season",
    "start_season",
    "end_season",
    "season_type",
    "opponent",
    "home_only",
    "away_only",
    "wins_only",
    "losses_only",
    "start_date",
    "end_date",
)


# "Lakers point differential", "scoring margin", "average margin": the
# team's per-game plus-minus (it ranked games by points).
_POINT_DIFFERENTIAL = re.compile(
    r"\b(?:point|points|pt|scoring)\s+(?:differential|diff)\b|\bscoring\s+margin\b"
    r"|\b(?:average|avg)\s+(?:point\s+)?margin\b(?!\s+of\b)|\bnet\s+points\b"
)
_POINT_DIFFERENTIAL_SUMMARY_KEYS = (
    "season",
    "start_season",
    "end_season",
    "season_type",
    "team",
    "player",
    "opponent",
    "without_player",
    "home_only",
    "away_only",
    "wins_only",
    "losses_only",
    "start_date",
    "end_date",
    "last_n",
    "last_n_scope",
)
# A ranking or a game list keeps the game reading ("biggest point
# differential", "games with a point differential over 20").
_POINT_DIFFERENTIAL_SYNONYMS = re.compile(
    r"\b(?:points?|pt)\s+diff\b|\bpoints\s+differential\b|\bscoring\s+(?:margin|differential)\b"
)
_POINT_DIFFERENTIAL_GAMES = re.compile(
    r"\b(?:best|worst|biggest|largest|highest|lowest|top|most|fewest|games?|nights?|"
    r"which|when|where|times?)\b|\d"
    # One summary cannot answer a grouping, comparison or rank.
    r"|\bby\b|\beach\b|\bcompared?\b|\branks?\b|\branking\b|\bvs\.?\s+last\b"
    r"|\band\s+(?:the\s+)?(?:playoffs|postseason|regular\s+season)\b"
)
_SEASON_BOARD_UNREAD_KWARGS = (
    "home_only",
    "away_only",
    "opponent",
    "wins_only",
    "losses_only",
    "last_n",
    "start_date",
    "end_date",
)
_PLAYER_WORDS = re.compile(r"\bplayers?\b|\bindividual\b")
# A window the dates did not read ("until March", "over the
# last two months", "in the 2025 calendar year"): a season answer would
# claim it.
_WINDOW_WORDS = re.compile(
    r"\b(?:months?|weeks?|days?|until|till|up\s+to|calendar|january|february|march|"
    r"april|may|june|july|august|september|october|november|december)\b"
)


def _unread_window(parsed: dict, out: dict) -> dict | None:
    """The refusal when the query names a window no date was read for."""
    kwargs = dict(out.get("route_kwargs") or {})
    if (
        parsed.get("start_date")
        or parsed.get("end_date")
        or kwargs.get("start_date")
        or kwargs.get("end_date")
        or not _WINDOW_WORDS.search(parsed["normalized_query"])
    ):
        return None
    refused = dict(out)
    refused["route_kwargs"] = {
        **kwargs,
        "unsupported_filters": [*(kwargs.get("unsupported_filters") or []), "date_window"],
    }
    return refused


def _point_differential_board(parsed: dict, out: dict) -> dict | None:
    """ "best point differential in the league", "scoring margin leaders": a
    team board (a team's margin); it ranked players' plus-minus."""
    if not parsed.get("point_differential") or parsed.get("team") or parsed.get("player"):
        return None
    route, kwargs = out.get("route"), dict(out.get("route_kwargs") or {})
    if route != "season_leaders" or kwargs.get("stat") != "plus_minus":
        return None
    q = parsed["normalized_query"]
    if _PLAYER_WORDS.search(q) or kwargs.get("unsupported_filters"):
        return None
    if refused := _unread_window(parsed, out):
        return refused
    seasons_board = re.search(r"\bseasons\b", q)
    ever = re.search(r"\bever\b|\ball[\s-]time\b|\bof\s+all\s+time\b", q)
    if (seasons_board or ever) and (
        any(kwargs.get(k) for k in _SEASON_BOARD_UNREAD_KWARGS)
        or any(parsed.get(k) for k in _TEAM_BOARD_UNREAD_FILTERS)
    ):
        # "best point differential ever at home": the team-season board does
        # not apply the filter, and a players' board is not a differential.
        refused = dict(out)
        blocked = list(kwargs.get("unsupported_filters") or [])
        blocked.append("team_seasons_filter")
        refused["route_kwargs"] = {**kwargs, "unsupported_filters": blocked}
        return refused
    if seasons_board:
        # "best point differential seasons ever": the team-season board.
        return None
    if ever:
        # "best point differential ever": the best team seasons (a career
        # board of players' plus-minus is not a point differential).
        seasons = {
            "start_season": kwargs.get("start_season"),
            "end_season": kwargs.get("end_season"),
            "season_type": kwargs.get("season_type") or "Regular Season",
            "stat": "plus_minus_per_game",
            "limit": kwargs.get("limit") or 10,
            "per_season": True,
        }
        if kwargs.get("ascending"):
            seasons["ascending"] = True
        result = dict(out)
        result.update(route="season_team_leaders", route_kwargs=seasons)
        result["confidence"] = compute_parse_confidence(result)
        result["alternates"] = generate_alternates(result)
        return result
    import inspect

    from nbatools.commands.season_team_leaders import build_result as team_board

    accepted = inspect.signature(team_board).parameters
    if any(v not in (None, False) for k, v in kwargs.items() if k not in accepted):
        return None
    kwargs = {k: v for k, v in kwargs.items() if k in accepted}
    result = dict(out)
    result.update(route="season_team_leaders", route_kwargs=kwargs)
    result["confidence"] = compute_parse_confidence(result)
    result["alternates"] = generate_alternates(result)
    return result


def _point_differential_summary(parsed: dict, out: dict) -> dict | None:
    """ "Lakers point differential" is the season's average margin."""
    if not parsed.get("point_differential"):
        return None
    route, kwargs = out.get("route"), dict(out.get("route_kwargs") or {})
    target = {
        "game_finder": "game_summary",
        "player_game_finder": "player_game_summary",
        "game_summary": "game_summary",
        "player_game_summary": "player_game_summary",
    }
    # "average margin" and "net points" read no stat or points.
    if route not in target or kwargs.get("stat") not in (None, "pts", "plus_minus"):
        return None
    # Years and a last-N window are the sample, not a game list.
    q = re.sub(r"\b(?:19|20)\d{2}(?:-\d{2})?\b", "", parsed["normalized_query"])
    q = re.sub(r"\bper\s+game\b", "", q)
    if kwargs.get("last_n"):
        q = re.sub(r"\b(?:last|past|previous)\s+\d+\s+games?\b", "", q)
    if _POINT_DIFFERENTIAL_GAMES.search(q):
        return None
    if refused := _unread_window(parsed, out):
        return refused
    extra = {
        k
        for k, v in kwargs.items()
        if v not in (None, False, [], "")
        and k not in _POINT_DIFFERENTIAL_SUMMARY_KEYS
        and k not in ("stat", "limit", "sort_by", "ascending")
    }
    if extra or kwargs.get("min_value") is not None or kwargs.get("max_value") is not None:
        return None
    base = {k: kwargs[k] for k in _POINT_DIFFERENTIAL_SUMMARY_KEYS if k in kwargs}
    base["stat"] = "plus_minus"
    result = dict(out)
    result.update(route=target[route], intent="summary", route_kwargs=base, stat="plus_minus")
    result["confidence"] = compute_parse_confidence(result)
    result["alternates"] = generate_alternates(result)
    return result


# Filters the team-player board does not apply.
_TEAM_BOARD_UNREAD_FILTERS = (
    "clutch",
    "quarter",
    "half",
    "nationally_televised",
    "back_to_back",
    "rest_days",
    "one_possession",
    "without_player",
    "with_player",
    "opponent_conference",
    "opponent_division",
    "opponent_quality",
    "last_n",
    "role",
    "position_filter",
    "threshold_conditions",
)


def _team_span_total(q: str, kwargs: dict, stat: str) -> bool:
    """ "most points by a Laker ever", "Lakers all-time leading scorer": over
    several seasons the most is the total (Kobe's), as the league board reads
    it; "per game" or "average" keeps the rate."""
    start, end = kwargs.get("start_season"), kwargs.get("end_season")
    return bool(
        stat in _SITUATION_TOTAL_STATS
        and start
        and end
        and start != end
        # "most points for the Lakers last game" reaches back a season for
        # the team's last game; it is not a span.
        and not kwargs.get("last_n")
        and not kwargs.get("team_last_n")
        and not _PER_GAME_WORDS.search(q)
        and not _SINGLE_SEASON_WORDS.search(q)
        and re.search(r"\bmost\b|\ball[\s-]?time\b|\bcareer\b", q)
    )


def _team_player_board(parsed: dict, out: dict) -> dict | None:
    team = parsed.get("team")
    if not team or any(parsed.get(k) for k in ("player", "team_a", "team_b", "player_a")):
        return None
    q = parsed["normalized_query"]
    mentions = [(a, b, t) for a, b, t in _team_mentions(q) if q[a:b] != "min"]
    # "best plus minus on the Lakers": "on" a team is one of its players.
    on_team = any(t == team and re.search(r"\bon\s+(?:the\s+)?$", q[:a]) for a, b, t in mentions)
    if not (_TEAM_PLAYER_SUBJECT.search(q) or on_team):
        return None
    best_words = (
        bool(_TEAM_PLAYER_BEST.search(q))
        and not _TEAM_PLAYER_MOST.search(q)
        # "best scoring season by a Lakers player" is one season, not a board.
        and not re.search(r"\b(?:best|highest|top)\s+(?:\w+\s+)?seasons?\b", q)
    )
    if not (_TEAM_PLAYER_MOST.search(q) or best_words):
        return None
    if re.search(r"\b(?:lead(?:s|ing)?|led)\s+the\s+(?:league|nba)\b", q) and not re.search(
        r"\bplayers?\b|\bwho\b", q
    ):
        # "are the Lakers leading the league in rebounds": the team's rank.
        return None
    others = {t for a, b, t in mentions if t != team}
    if others - {parsed.get("opponent")} or not any(
        t == team
        and not re.search(
            r"(?:\bat|\bin|@|\bvs\.?|\bversus|\bagainst|\bover)\s+(?:the\s+)?$", q[:a]
        )
        for a, b, t in mentions
    ):
        # "who scored the most points at boston", "for the Lakers and Celtics",
        # "min minutes": the team is not the players' own one team (a named
        # opponent is fine: "most points against the Celtics").
        return None
    if _TEAM_PLAYER_UNREAD.search(q):
        return None
    if best_words and (
        any(parsed.get(key) for key in _TEAM_BOARD_UNREAD_FILTERS)
        # "in close games", "in his last 10 games": a sample the board may not
        # apply.
        or re.search(r"\bgames\b", q)
    ):
        # "who has the best plus minus on the Lakers in the clutch / without
        # LeBron / against the West": the board would drop the filter.
        return None
    single_game = bool(_SINGLE_GAME_WORDS.search(q)) or (
        # "which Lakers player had the highest scoring game": one game ("last
        # 10 games" and "close games" are samples).
        best_words
        and not parsed.get("last_n")
        and bool(re.search(r"(?<!\bper\s)\b(?:game|night|performance)\b", q))
    )
    route, kwargs = out.get("route"), dict(out.get("route_kwargs") or {})
    if kwargs.get("unsupported_filters"):
        return None
    if refused := _unread_window(parsed, out):
        # "who has the most points on the Lakers until March": the board
        # would answer the season.
        return refused
    if route == "player_occurrence_leaders":
        if kwargs.get("team"):
            return None
        kwargs["team"] = team
        result = dict(out)
        result["route_kwargs"] = kwargs
        return result
    if route not in ("game_finder", "game_summary"):
        return None
    event = {} if single_game else parsed.get("occurrence_event") or {}
    if best_words and (
        event or not kwargs.get("stat") or kwargs.get("stat") in LOWER_IS_BETTER_STATS
    ):
        # "best" ranks a stat the board sorts high-to-low; counts of games
        # and turnovers are left as they were.
        return None
    base = {key: kwargs.get(key) for key in _TEAM_PLAYER_CONTEXT_KEYS if key in kwargs}
    base["team"] = team
    base["limit"] = parsed.get("top_n") or 10
    if event.get("special_event"):
        new_route = "player_occurrence_leaders"
        base["special_event"] = event["special_event"]
    elif event.get("stat"):
        new_route = "player_occurrence_leaders"
        base.update(
            stat=event["stat"], min_value=event.get("min_value"), max_value=event.get("max_value")
        )
    elif (
        kwargs.get("stat")
        and kwargs.get("min_value") is None
        and kwargs.get("max_value") is None
        and not kwargs.get("conditions")
    ):
        stat = kwargs["stat"]
        if single_game:
            # "which Lakers player scored the most points in a game".
            from nbatools.commands.player_game_finder import ALLOWED_STATS as GAME_STATS

            if stat not in GAME_STATS:
                return None
            new_route = "player_game_finder"
            base.update(stat=stat, sort_by="stat")
        else:
            # Season leaders, per game as the league board reads them ("most
            # total points": the total).
            from nbatools.commands.season_leaders import ALLOWED_STATS as LEADER_STATS

            if re.search(r"\btotal\b", q) or _team_span_total(q, kwargs, stat):
                stat = f"{stat}_total"
            if stat not in LEADER_STATS:
                return None
            new_route = "season_leaders"
            base.update(stat=stat, min_games=1)
            if parsed.get("last_n"):
                # "who led the Lakers in scoring last game": the team's last
                # game, not its players' season.
                base["team_last_n"] = parsed["last_n"]
    else:
        return None
    result = dict(out)
    result.update(route=new_route, intent="leaderboard", route_kwargs=base)
    result["notes"] = list(out.get("notes") or []) + [f"team_players: {team} players"]
    result["confidence"] = compute_parse_confidence(result)
    result["alternates"] = generate_alternates(result)
    return result


# "Lakers biggest win", "worst losses", "closest games", "largest margin of
# victory": games ranked by the final margin (they were listed by date).
_N = r"(?:\d{1,2}\s+)?(?:(?:road|home|away|playoff|postseason|regular[\s-]season)\s+)?"
_MARGIN_RANKS = (
    (
        re.compile(
            rf"\b(?:biggest|largest|widest|most\s+lopsided)\s+{_N}(?:wins?|victor(?:y|ies)|"
            r"blowout\s+wins?|margins?\s+of\s+victory|win(?:ning)?\s+margins?)\b"
        ),
        ("win_margin", False, "wins_only"),
    ),
    (
        re.compile(
            rf"\b(?:smallest|narrowest|slimmest)\s+{_N}(?:margins?\s+of\s+victory|win(?:ning)?\s+margins?)\b"
            rf"|\b(?:closest|narrowest|tightest)\s+{_N}(?:wins?|victor(?:y|ies))\b"
        ),
        ("win_margin", True, "wins_only"),
    ),
    (
        re.compile(
            rf"\b(?:biggest|largest|worst|widest|most\s+lopsided)\s+{_N}(?:loss(?:es)?|defeats?|"
            r"blowout\s+loss(?:es)?|margins?\s+of\s+defeat|los(?:s|ing)\s+margins?)\b"
        ),
        ("loss_margin", False, "losses_only"),
    ),
    (
        re.compile(rf"\b(?:closest|narrowest|tightest)\s+{_N}(?:loss(?:es)?|defeats?)\b"),
        ("loss_margin", True, "losses_only"),
    ),
    (
        re.compile(rf"\b(?:closest|tightest)\s+{_N}games?\b"),
        ("margin", True, None),
    ),
    (
        # "biggest blowouts": the team's own (wins).
        re.compile(rf"\b(?:biggest|largest)\s+{_N}blowouts?\b(?!\s+(?:wins?|loss))"),
        ("win_margin", False, "wins_only"),
    ),
    (
        # "Lakers best wins", "top 5 wins": the biggest margins (listed by date).
        re.compile(
            rf"\b(?:best|top|greatest)\s+{_N}(?:wins?|victor(?:y|ies))\b"
            r"(?!\s*(?:%|pct\b|percentage|totals?\b|streaks?\b|shares?\b|in\s+a\s+row\b))"
        ),
        ("win_margin", False, "wins_only"),
    ),
    (
        # "Lakers top 5 games", "best games", "best game": a team's games by
        # final margin (listed by date). Player routes rank by points elsewhere.
        re.compile(
            rf"\b(?:best|top|greatest)\s+{_N}games?\b"
            r"(?![\s-]*(?:stretch|span|run|streak|window|segment|score|stretches)\b)"
            r"(?!\s+(?:by\b(?!\s+(?:point\s+)?margin\b)|in\s+a\s+row\b))"
            r"|\bgames\s+by\s+(?:point\s+)?margin\b"
        ),
        ("plus_minus", False, None),
    ),
    (
        re.compile(
            rf"\bworst\s+{_N}games?\b"
            r"(?!\s+(?:by\b|in\s+a\s+row\b))"
            r"(?![\s-]*(?:stretch|span|run|streak|window|segment|score|stretches)\b)"
        ),
        ("plus_minus", True, None),
    ),
)
_MARGIN_ROUTES = {
    "game_finder": "game_finder",
    "game_summary": "game_finder",
    "player_game_finder": "player_game_finder",
    "player_game_summary": "player_game_finder",
}


def _margin_ranking(parsed: dict, out: dict) -> dict | None:
    q = parsed["normalized_query"]
    found = next(((m, spec) for rx, spec in _MARGIN_RANKS if (m := rx.search(q))), None)
    route = out.get("route")
    if found is None or route not in _MARGIN_ROUTES:
        return None
    if found[1][0] == "plus_minus" and not route.startswith("game_"):
        return None
    kwargs = dict(out.get("route_kwargs") or {})
    if kwargs.get("unsupported_filters") or parsed.get("count_intent"):
        return None
    m, (stat, ascending, side) = found
    if (
        kwargs.get("stat")
        and kwargs.get("sort_by") == "stat"
        and (kwargs.get("min_value") is None and kwargs.get("max_value") is None)
        and kwargs["stat"] not in ("pts", "plus_minus")
    ):
        # Already ranked by another stat the question names.
        return None
    conditions = [dict(c) for c in kwargs.get("conditions") or []]
    if (
        not conditions
        and kwargs.get("stat")
        and (kwargs.get("min_value") is not None or kwargs.get("max_value") is not None)
    ):
        conditions = [
            {
                "stat": kwargs["stat"],
                "min_value": kwargs.get("min_value"),
                "max_value": kwargs.get("max_value"),
            }
        ]
    number = re.search(r"\d+", m.group(0))
    # "best game", "biggest win": one game.
    single = not number and not re.search(
        r"\b(?:games|wins|victories|losses|defeats|blowouts|margins)\b", m.group(0)
    )
    if (
        side == "wins_only"
        and kwargs.get("losses_only")
        or (side == "losses_only" and kwargs.get("wins_only"))
    ):
        return None
    if side:
        kwargs[side] = True
    kwargs.update(
        stat=stat,
        min_value=None,
        max_value=None,
        sort_by="stat",
        ascending=ascending,
        limit=int(number.group(0)) if number else 1 if single else kwargs.get("limit") or 25,
    )
    if conditions:
        kwargs["conditions"] = conditions
    new_route = _MARGIN_ROUTES[route]
    if new_route != route:
        from inspect import signature

        from nbatools.commands.game_finder import build_result as team_finder
        from nbatools.commands.player_game_finder import build_result as player_finder

        finder = team_finder if new_route == "game_finder" else player_finder
        accepted = set(signature(finder).parameters)
        if any(v for k, v in kwargs.items() if k not in accepted):
            # "LeBron biggest wins on back to backs": a filter the game list
            # cannot apply; left as it was rather than dropped.
            return None
        kwargs = {k: v for k, v in kwargs.items() if k in accepted}
    result = dict(out)
    result.update(route=new_route, intent="finder", route_kwargs=kwargs)
    result["notes"] = list(out.get("notes") or []) + [f"margin_rank: {stat}"]
    result["confidence"] = compute_parse_confidence(result)
    result["alternates"] = generate_alternates(result)
    return result


# "how many teams have 50 wins", "how many teams won 40 games last season":
# the count of the win-total board (unrouted before).
_HOW_MANY_TEAMS_WON = re.compile(
    r"^how\s+many\s+(?:different\s+)?teams\s+(?:(?P<verb>have|had|has|got|reached|recorded|"
    r"finished\s+with|ended\s+with|with)|(?P<won>won|win))\s+(?P<rest>.*)$"
)


def _team_win_total_count(parsed: dict) -> dict | None:
    q = parsed["normalized_query"]
    match = _HOW_MANY_TEAMS_WON.match(q)
    if not match or not re.search(r"\bwins?\b|\bwon\b", q):
        return None
    if re.search(r"\bin\s+a\s+row\b|\bstraight\b|\bconsecutive\b|\bstreaks?\b", q):
        # "how many teams won 5 games in a row": the streak board's.
        return None
    lead = "teams that won" if match.group("won") else "teams with"
    rest = match.group("rest")
    if (
        match.group("verb") in ("have", "has", "got")
        # "have had / have won 40": ever, not this season.
        and not re.match(r"(?:had|won|ever|been)\b", rest)
        # "a 40 win season" is any season.
        and not re.search(r"\bwin\s+seasons?\b", rest)
        and not _NAMED_SEASON_WORDS.search(q)
        # The parse fills a default span; only words name a season here.
        and not re.search(
            r"\b(?:19|20)\d{2}\b|\bsince\b|\bseasons\b|\bcareer\b|\ball[\s-]time\b|"
            r"\bever\b|\bhistory\b|\bthis\s+year\b",
            q,
        )
    ):
        # "how many teams have 40 wins": this season, as "how many teams have
        # a winning record" is.
        rest += " this season"
    rewritten = re.sub(r"\bthis\s+year\b", "this season", f"{lead} {rest}")
    low, high, _ = _win_bounds(rewritten)
    if low is None and high is None:
        return None
    try:
        inner = _finalize_route(_build_parse_state(rewritten))
    except ValueError:
        inner = {}
    kwargs = inner.get("route_kwargs") or {}
    two_seasons = re.search(r"(?<!between\s)\b\d{4}(?:-\d{2})?\s+and\s+\d{4}(?:-\d{2})?\b", q)
    if (
        two_seasons
        or inner.get("route") != "team_record_leaderboard"
        or (kwargs.get("min_wins") is None and kwargs.get("max_wins") is None)
    ):
        # "how many teams have 40 wins at home": a filter the board does not read.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["win_total_condition"]
        refused["notes"] = [
            "unsupported_boundary: teams by win total take a season or a span; this one "
            "adds a condition the season board cannot apply"
        ]
        return refused
    out = dict(inner)
    out.update(
        count_intent=True,
        distinct_team_count=True,
        normalized_query=q,
    )
    if re.match(r"^how\s+many\s+(?:different|distinct)\b", q) and kwargs.get("per_season"):
        # "how many different teams have had 40 wins": franchises, not seasons.
        out["notes"] = list(out.get("notes") or []) + ["distinct_teams"]
    out["confidence"] = compute_parse_confidence(out)
    return out


# "did any Lakers player score 40", "Lakers players with 40 point games",
# "how many Lakers players scored 40", "anyone on the Lakers score 30": the
# team's players' games (it read the team's points: 153, 141, ...).
_TEAM_PLAYERS_SUBJECT = re.compile(
    r"\b(?:any|which|what|how\s+many)\s+(?:[a-z0-9.']+\s+){0,3}?players?\b"
    r"|\b(?:[a-z0-9.']+\s+)players?\s+(?:with|who|that|had|have|has|scored|scores?|hit|hits|"
    r"made|make|makes|recorded|record|posted|got|get|grabbed|dished|to|over|under|above|below|"
    r"at\s+least)\b"
    r"|\b(?:anyone|anybody|someone|somebody)\s+(?:on|from|for)\s+(?:the\s+)?[a-z0-9.' ]+"
    r"|\b(?:by|from)\s+an?\s+[a-z0-9.' ]+?\s+player\b"
    r"|\bplayers?\s+\d+"
)


def _who_for_team(q: str, team: str) -> bool:
    """ "who scored 30 for the lakers", "who on the lakers scored 30", "which
    lakers scored 30", "lakers who scored 30": the team's players (these
    listed the team's own games)."""
    from nbatools.commands.entity_resolution import TEAM_ALIASES

    aliases = "|".join(
        re.escape(a)
        for a, code in sorted(TEAM_ALIASES.items(), key=lambda kv: -len(kv[0]))
        if code == team and "'" not in a
    )
    if not aliases:
        return False
    team_words = rf"(?:the\s+)?(?:{aliases})"
    # "which lakers (home / playoff) games", "lakers who won", "which lakers
    # opponents": the team's games or the team.
    not_games = (
        r"(?!(?:\s+(?:home|road|away|playoffs?|postseason|regular|season))*\s+"
        r"(?:games?|wins?|losses|record|teams?|won|lost|beat|played|seasons?|opponents?)\b)"
    )
    if any(int(n) >= 90 for n in re.findall(r"(?<![\d-])\b\d{2,3}\b(?![\d-])", q)):
        # "which lakers scored 130": a team-sized total is the team's games.
        return False
    if re.match(rf"^(?:which|what)\s+{team_words}\b{not_games}", q) or re.match(
        rf"^{team_words}\s+(?:players?\s+)?(?:who|that)\b{not_games}", q
    ):
        return True
    if not re.match(r"^(?:who|which\s+players?)\b", q):
        return False
    if re.match(rf"^(?:who|which\s+players?)\s+(?:on|from|for)\s+{team_words}\b", q):
        # "who on the lakers scored 30": "on" right after "who" is membership.
        return True
    # "on the lakers" later is against them ("who scored 40 on the lakers").
    return bool(re.search(rf"\b(?:for|from)\s+{team_words}\b", q))


def _team_players_threshold(parsed: dict) -> dict | None:
    q = parsed["normalized_query"]
    team = parsed.get("team")
    if not team or parsed.get("player") or parsed.get("team_a") or parsed.get("team_b"):
        return None
    if not (_TEAM_PLAYERS_SUBJECT.search(q) or _who_for_team(q, team)):
        return None
    if parsed.get("count_intent") and (contains_boolean_or(q) or "(" in q or ")" in q):
        # The shared occurrence engine now accepts the complete boolean tree;
        # keep the team's player population instead of the one-bound adapter.
        parsed["distinct_player_count"] = True
        return None
    stat, low, high = parsed.get("stat"), parsed.get("min_value"), parsed.get("max_value")
    event = parsed.get("occurrence_event") or {}
    if (low is None and high is None) and event.get("stat"):
        # "Lakers players with 40 point games".
        stat, low, high = event["stat"], event.get("min_value"), event.get("max_value")
    special = event.get("special_event")
    if special and low is None and high is None:
        # "Celtics players with a triple double", "how many triple doubles do
        # Celtics players have": the team's players' games (refused before).
        stat = None
    elif stat is None or (low is None and high is None):
        return None
    if re.search(r"\baverag\w*|\bper\s+game\b|\bppg\b", q):
        # "how many Lakers players average 20 points": a season average, not a
        # game (the game route counted team games: 60).
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["team_players_average"]
        refused["notes"] = [
            "unsupported_boundary: players by scoring average are not listed yet; ask for "
            'games ("Lakers players with 20 point games") or totals'
        ]
        return refused
    if (
        parsed.get("summary_intent")
        or parsed.get("record_intent")
        or re.search(r"\brecord\b|\bmost\b|\bleaders?\b", q)
    ):
        # "Lakers players who average 20", "Lakers record when any player
        # scores 40": other boards read these.
        return None
    unread = [
        key
        for key in (
            "without_player",
            "with_player",
            "quarter",
            "half",
            "back_to_back",
            "streak_request",
            "opponent_quality",
            "opponent_conference",
            "opponent_division",
            "team_a",
            "team_b",
            "role",
            "one_possession",
            "nationally_televised",
            "rest_days",
        )
        if parsed.get(key)
    ]
    compound = parsed.get("compound_occurrence_conditions") or []
    thresholds = parsed.get("threshold_conditions") or []
    if (
        unread
        or len(compound) > 1
        or len({c.get("stat") for c in thresholds}) > 1
        # "N times" is a repeat count; "how many times ..." is the games count.
        or (re.search(r"\btimes\b", q) and not re.match(r"^how\s+many\s+times\b", q))
        or re.search(
            r"\btwice\b|\bat\s+least\s+\d+\s+(?:\d+\s+point\s+)?games\b|"
            r"\b\d+\s+\d+\s+point\s+games\b|\bin\s+a\s+row\b|\bconsecutive\b|\bstraight\b|"
            r"\bovertime\b|\bquarter\b|\bhalf\b|\band\s+(?:the\s+)?[a-z]+\s+players?\b|"
            # Modifiers the parse may not hold: refuse rather than drop them.
            r"\bfirst\s+\d+\b|\bchristmas\b|\bbench\b|\bstart(?:er|ers|ing)\b|"
            r"\bpercent\b|%|\bshooting\b|\bblowouts?\b|\bclose\b|\bvs\.?\s+last\b",
            q,
        )
        # A three-point count beside another stat ("30 with 5 threes / 3-pointers").
        or (
            stat != "fg3m"
            and re.search(r"\bthrees?\b|\b3s\b|\b3pm\b|\b(?:3|three)[\s-]?pointers?\b", q)
        )
    ):
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["team_players_condition"]
        refused["notes"] = [
            "unsupported_boundary: a team's players' games take one stat bound with a "
            "season, span, opponent, home/road, wins/losses or dates; this one adds a "
            "condition that list cannot apply"
        ]
        return refused
    if parsed.get("last_n") or parsed.get("min_occurrences"):
        # "did any Lakers player score 40 last game": the team's last game is
        # not each player's last game; refuse rather than guess.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["team_players_window"]
        refused["notes"] = [
            "unsupported_boundary: a team's players are listed over a season or span; a "
            "last-N window or repeated occurrence of the team is not supported"
        ]
        return refused
    from inspect import signature

    from nbatools.commands.player_game_finder import ALLOWED_STATS
    from nbatools.commands.player_game_finder import build_result as finder

    if stat is not None and stat not in ALLOWED_STATS:
        return None
    season_type = parsed.get("season_type") or "Regular Season"
    season = parsed.get("season")
    if not (season or parsed.get("start_season")):
        season = default_season_for_context(season_type)
    kwargs = {
        "season": season,
        "start_season": parsed.get("start_season"),
        "end_season": parsed.get("end_season"),
        "season_type": season_type,
        "team": team,
        "opponent": parsed.get("opponent"),
        "home_only": bool(parsed.get("home_only")),
        "away_only": bool(parsed.get("away_only")),
        "wins_only": bool(parsed.get("wins_only")),
        "losses_only": bool(parsed.get("losses_only")),
        "start_date": parsed.get("start_date"),
        "end_date": parsed.get("end_date"),
        "stat": stat,
        "min_value": low,
        "max_value": high,
        "sort_by": "stat",
        "limit": 200,
    }
    if stat is None:
        kwargs.update(special_event=special, sort_by="game_date")
    accepted = set(signature(finder).parameters)
    kwargs = {k: v for k, v in kwargs.items() if k in accepted}
    counted = bool(re.match(r"^how\s+many\b", q))
    # "how many times has a Lakers player scored 40": games, not players.
    games_counted = bool(
        re.match(
            r"^how\s+many\s+(?:times\b|games\b|(?:triple|double)[\s-]?doubles\b"
            r"|(?:(?!players?\b)[a-z0-9+.-]+\s+){1,4}?games\b)",
            q,
        )
    )
    if counted:
        # The count reads every row, not a capped list.
        kwargs["limit"] = 100000
    out = dict(parsed)
    out.update(
        route="player_game_finder",
        intent="finder",
        route_kwargs=kwargs,
        count_intent=counted or bool(parsed.get("count_intent")),
        distinct_player_count=counted and not games_counted,
        notes=list(parsed.get("notes") or []) + [f"team_players: {team} players' games"],
    )
    for key in ("season", "start_season", "end_season"):
        out[key] = kwargs.get(key)
    out["confidence"] = compute_parse_confidence(out)
    out["alternates"] = generate_alternates(out)
    return out


# "how many games has LeBron missed", "games LeBron missed this season": his
# team's games he did not play (it counted the games he played).
_MISSED_GAMES = re.compile(
    r"\bmiss(?:ed|es|ing)?\b(?!\s+(?:shots?|threes?|free|field|layups?|dunks?|the\s+playoffs|"
    r"playoffs|the\s+postseason|a\s+shot|the\s+cut|\d|time|out\s+on))"
)


# Only these shapes, with the missing player as the subject: "how many
# (home) games has/did X miss", "games X (has) missed", "X missed games".
_MISSED_SHAPES = (
    re.compile(
        r"^how\s+many\s+(?:(?:home|road|away|playoff|regular\s+season)\s+)?games\s+"
        r"(?:has|have|did|does|had)\s+(?P<who>.+?)\s+(?P<verb>miss|missed|rest|rested)\b(?P<rest>.*)$"
    ),
    re.compile(
        r"^(?:(?:which|what|count(?:\s+the)?)\s+)?(?:(?:home|road|away|playoff)\s+)?"
        r"games\s+(?:has\s+|have\s+|did\s+)?"
        r"(?P<who>.+?)\s+(?:has\s+|have\s+)?(?P<verb>miss|missed|rest|rested)\b(?P<rest>.*)$"
    ),
    re.compile(r"^(?P<who>.+?)\s+(?P<verb>missed|rested)\s+games\b(?P<rest>.*)$"),
    re.compile(
        r"^(?:the\s+)?number\s+of\s+games\s+(?P<who>.+?)\s+(?:has\s+|have\s+)?(?P<verb>missed|rested)\b(?P<rest>.*)$"
    ),
    re.compile(r"^(?P<who>.+?)\s+games\s+(?P<verb>missed|rested)\b(?P<rest>.*)$"),
)
# Season and span wording, read by the parse: taken out before the check.
_MISSED_SEASON_WORDS = re.compile(
    r"\b\d{4}(?:-\d{2})?(?:\s+(?:and|to|through)\s+\d{4}(?:-\d{2})?)?\b"
    r"|\b(?:regular\s+season|season|seasons|playoffs|postseason)\b"
)
# Anything else asked about those games is not a missed-games count.
_MISSED_NOT_A_COUNT = re.compile(
    r"\b(?:shots?|free\s+throws?|threes?|3s|field\s+goals?|layups?|dunks?|misses|points?|"
    r"rebounds?|assists?|stats?|average\w*|per\s+game|more\s+than|fewer\s+than|over|under|"
    r"at\s+least|consecutive|in\s+a\s+row|straight|streak|record|win|wins|won|lose|lost|"
    r"loss(?:es)?|how\s+did|when|while|with|without|and|all[\s-]?star|break|christmas)\b|\d+"
)


def _missed_games(parsed: dict) -> dict | None:
    q = parsed["normalized_query"]
    player = parsed.get("player")
    shape = next((m for rx in _MISSED_SHAPES if (m := rx.match(q))), None)
    if not player or shape is None:
        return None
    if any(
        parsed.get(k)
        for k in (
            "player_a",
            "player_b",
            "team_a",
            "team_b",
            "last_n",
            "with_player",
            "without_player",
            "opponent_player",
        )
    ):
        return None
    reported_rest = shape.group("verb") in {"rest", "rested"}
    who = shape.group("who")
    if len(who.split()) > 3 or _team_mentions(who) or _MISSED_NOT_A_COUNT.search(who):
        # "how many games did the Lakers win when LeBron missed": not his count.
        return None
    from nbatools.commands._membership_games import read_missed_team_conditions

    rest, missed_conditions = read_missed_team_conditions(shape.group("rest"))
    from nbatools.commands._date_utils import MONTH_NAME_TO_NUM, read_explicit_date_list
    from nbatools.commands._matchup_utils import _tail_is_read_scope

    date_list = read_explicit_date_list(rest, parsed.get("season"))
    unread_date_scope = False
    if date_list:
        game_dates, rest = date_list
        # This bounded reader owns the whole date set. Do not override another
        # calendar window (including a month the general scope reader knows).
        unread_date_scope = bool(
            not _tail_is_read_scope(" " + rest.strip(" ,;:.?!\t\n"), 0)
            or any(word.strip(".") in MONTH_NAME_TO_NUM for word in rest.split())
            or parsed.get("opponent_quality")
            or parsed.get("split_intent")
            or re.search(r"\b(?:if|by)\b", rest)
        )
    else:
        game_dates = None
    if not date_list and (parsed.get("start_date") or parsed.get("end_date")):
        rest = strip_explicit_calendar_date_clauses(rest)
    rest = _MISSED_SEASON_WORDS.sub(" ", _SEASON_SPAN.sub(" ", rest))
    for start, end, team in reversed(_team_mentions(rest)):
        if team == parsed.get("team") and re.search(r"\bfor\s+(?:the\s+)?$", rest[:start]):
            rest = rest[:start] + " " + rest[end:]
    if unread_date_scope or _MISSED_NOT_A_COUNT.search(rest):
        if date_list or parsed.get("start_date") or parsed.get("end_date"):
            refused = _single_season_refusal(parsed)
            refused["route_kwargs"]["unsupported_filters"] = ["missed_games_extra_clause"]
            refused["notes"] = [
                "unsupported_boundary: missed-game count includes an unread date list or "
                "additional condition; no partial sample is answered"
            ]
            return refused
        # A recognized missed-game subject with an unread condition must not
        # fall through to an appearance finder and silently count played games.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["missed_games_extra_clause"]
        return refused
    if parsed.get("season_list") or (
        re.search(r"\b\d{4}(?:-\d{2})?\s+and\s+\d{4}", q) and not parsed.get("start_season")
    ):
        # "in 2024-25 and 2025-26": the parse keeps one season; ask for a span.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["missed_games_seasons"]
        refused["notes"] = [
            "unsupported_boundary: two named seasons are not read together; ask for a span "
            '("from 2024-25 to 2025-26")'
        ]
        return refused
    from nbatools.commands._seasons import resolve_seasons
    from nbatools.commands.data_utils import load_player_games_for_seasons

    season_type = parsed.get("season_type") or "Regular Season"
    season = parsed.get("season")
    if not (season or parsed.get("start_season")):
        season = default_season_for_context(season_type)
    seasons = resolve_seasons(season, parsed.get("start_season"), parsed.get("end_season"))
    refused = None
    try:
        rows = load_player_games_for_seasons(seasons, season_type, player=player)
        rows = rows[rows["player_name"] == player]
    except FileNotFoundError:
        rows = None
    teams = sorted(set(rows["team_abbr"])) if rows is not None else []
    # Which teams he was on comes from his box-score games (query guide, "Who
    # played"). Without them, never answer a one-club subtotal.
    multiple_clubs = rows is None or len(set(rows.team_id)) > 1 or len(teams) > 1
    selected_team = parsed.get("team") or (
        teams[0] if len(teams) == 1 and not multiple_clubs else None
    )
    membership_scope = (
        multiple_clubs or len(teams) != 1 or bool(parsed.get("team") and parsed["team"] != teams[0])
    )
    # Reported rest has its own source/reason contract; do not broaden it here.
    if membership_scope and reported_rest:
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["missed_games_team"]
        return refused
    if not reported_rest:
        # Games he missed are read on box scores (query guide, "Who played"):
        # every team he was on, or the team named, counting only days he was
        # on it.
        selected_team = parsed.get("team")
    kwargs = {
        "season": season,
        "start_season": parsed.get("start_season"),
        "end_season": parsed.get("end_season"),
        "season_type": season_type,
        "team": selected_team,
        "opponent": parsed.get("opponent"),
        "home_only": bool(parsed.get("home_only")),
        "away_only": bool(parsed.get("away_only")),
        "wins_only": bool(parsed.get("wins_only")),
        "losses_only": bool(parsed.get("losses_only")),
        "start_date": parsed.get("start_date"),
        "end_date": parsed.get("end_date"),
        "without_player": player,
        "sort_by": "game_date",
        "limit": 100000,
    }
    if missed_conditions:
        kwargs["conditions"] = missed_conditions
    if not reported_rest:
        kwargs["membership_player"] = player
    if reported_rest:
        kwargs["without_player_reason"] = "reported_rest"
    if game_dates:
        kwargs.update(game_dates=game_dates, start_date=None, end_date=None)
    out = dict(parsed)
    out.update(
        route="game_finder",
        intent="finder",
        route_kwargs=kwargs,
        # Answered as a count with the games listed ("games LeBron missed":
        # none is an answer, not an empty sample).
        count_intent=True,
        player=None,
        team=selected_team,
        notes=list(parsed.get("notes") or [])
        + [
            (
                f"reported_rest_games: {teams[0]} games {player} was officially reported resting"
                if reported_rest
                else f"missed_games: {selected_team or 'NBA'} games {player} did not play"
            )
            + ("; home" if kwargs["home_only"] else "; road" if kwargs["away_only"] else "")
        ],
    )
    if missed_conditions:
        out.update(
            conditions=missed_conditions,
            threshold_conditions=missed_conditions,
            extra_conditions=[],
            stat=None,
            min_value=None,
            max_value=None,
        )
    for key in ("season", "start_season", "end_season"):
        out[key] = kwargs[key]
    if game_dates:
        out.update(game_dates=game_dates, start_date=None, end_date=None)
    out["confidence"] = compute_parse_confidence(out)
    out["alternates"] = generate_alternates(out)
    return out


def _three_team_comparison(parsed: dict, *, allow_stretch: bool = True) -> dict | None:
    """ "Lakers vs Celtics vs Knicks": three teams side by side (one was dropped)."""
    found = three_teams(parsed["normalized_query"], allow_stretch=allow_stretch)
    if found is None:
        return None
    teams, read = found
    out = dict(parsed)
    kwargs = {
        key: parsed.get(key)
        for key in (
            "season",
            "start_season",
            "end_season",
            "start_date",
            "end_date",
            "home_only",
            "away_only",
            "last_n",
        )
    }
    kwargs.update(
        team_a=teams[0],
        team_b=teams[1],
        team_c=teams[2],
        season_type=parsed.get("season_type") or "Regular Season",
    )
    if not (kwargs["season"] or kwargs["start_season"]):
        kwargs["season"] = default_season_for_context(kwargs["season_type"])
    if not read:
        # An opponent or a condition beside three teams is not read here.
        kwargs["unsupported_filters"] = ["three_team_condition"]
    out.update(
        route="team_compare",
        route_kwargs=kwargs,
        intent="comparison",
        team=None,
        team_a=teams[0],
        team_b=teams[1],
        opponent=None,
    )
    out["notes"] = [f"three_team_compare: {', '.join(teams)}"]
    out["confidence"] = compute_parse_confidence(out)
    out["alternates"] = generate_alternates(out)
    return out


# "this month" with another time ("last season", "in 2024-25", "last year",
# "vs last month", "in March"): the two windows contradict each other.
_THIS_MONTH = re.compile(r"\bthis\s+month\b")
_OTHER_TIME = re.compile(
    r"\b(?:last|next|previous|past)\s+(?:year|month|season)s?\b|(?<!\d)(?:19|20)\d{2}(?!\d)"
    r"|\b(?:january|february|march|april|may|june|july|august|september|october|"
    r"november|december)\b"
)


def _this_month_conflict(parsed: dict) -> bool:
    q = parsed["normalized_query"]
    if not _THIS_MONTH.search(q):
        return False
    from nbatools.commands._seasons import default_end_season

    current = default_end_season(parsed.get("season_type") or "Regular Season")
    if parsed.get("season") == current and not parsed.get("start_season"):
        # "this month in 2025-26" / "in 2026" while 2025-26 is the season:
        # the same window; other times still conflict.
        other = re.sub(r"(?<!\d)(?:19|20)\d{2}(?:-\d{2})?(?!\d)", " ", _THIS_MONTH.sub(" ", q))
        return bool(_OTHER_TIME.search(other))
    named_season = not parsed.get("season_defaulted") and not names_current_season(q)
    return bool(_OTHER_TIME.search(_THIS_MONTH.sub(" ", q))) or named_season


def _finalize_route(parsed: dict) -> dict:
    """Route a parse state; named seasons answer only as a season split."""
    out = _finalize_route_unchecked(parsed)
    status = unsupported_availability_status(parsed)
    requested_on_off = parsed.get("requested_on_off")
    kwargs = dict(out.get("route_kwargs") or {})
    unsupported = None
    if _this_month_conflict(parsed):
        kwargs["unsupported_filters"] = list(
            dict.fromkeys([*(kwargs.get("unsupported_filters") or []), "date_window"])
        )
        out["route_kwargs"] = kwargs
        out["notes"] = [
            *(out.get("notes") or []),
            'unsupported_boundary: "this month" with another time frame; ask for one',
        ]
        return out
    if status:
        unsupported = "availability_status"
        kwargs["unsupported_availability"] = {
            **(kwargs.get("unsupported_availability") or {}),
            "condition": status,
        }
    elif requested_on_off:
        members = requested_on_off["lineup_members"]
        # A whole-game consumer cannot answer court presence. The on/off
        # consumer must retain the requested participant and query subject.
        if not (
            members
            and out.get("route") == "player_on_off"
            and kwargs.get("lineup_members") == members
            and kwargs.get("presence_state") == requested_on_off["presence_state"]
            and (not parsed.get("player") or parsed["player"] in members)
            and not parsed.get("record_intent")
            and parsed.get("stat")
            in {None, "minutes", "plus_minus", "off_rating", "def_rating", "net_rating"}
            and parsed.get("min_value") is None
            and parsed.get("max_value") is None
        ):
            unsupported = "on_court_presence"
    if unsupported:
        kwargs["unsupported_filters"] = list(
            dict.fromkeys(
                [
                    *(kwargs.get("unsupported_filters") or []),
                    unsupported,
                ]
            )
        )
        out["route_kwargs"] = kwargs
        out["notes"] = list(out.get("notes") or []) + [
            *(
                "requested_availability_condition: " + c["text"]
                for c in parsed.get("status_condition_spans") or []
            ),
            "unsupported_boundary: participation does not establish health/status "
            "or on-court presence; the requested condition needs qualified data and a consumer",
        ]
        return out
    route = out.get("route")
    condition_q = (
        (parsed.get("availability_condition_query") or parsed["normalized_query"])
        if kwargs.get("without_player_reason")
        else parsed["normalized_query"]
    )
    scalar_absence = requested_scalar_absence(condition_q)
    mixed = parsed.get("mixed_availability")
    raw_mixed = (
        requested_mixed_availability(condition_q)
        if mixed and kwargs.get("without_player_reason")
        else mixed
    )
    condition_spans = (
        {
            clause.players: (raw.start, raw.end)
            for clause in mixed.clauses
            for raw in (raw_mixed.clauses if raw_mixed else ())
            if raw.mode == clause.mode
        }
        if mixed
        else {}
    )
    if any(
        presence_names_player_condition(
            condition_q,
            name,
            condition_span=condition_spans.get(name)
            or (
                (scalar_absence.start, scalar_absence.end)
                if scalar_absence
                and scalar_absence.reported_reason
                and name == kwargs.get("without_player")
                else None
            ),
            primary_player=kwargs.get("player") if not parsed.get("record_intent") else None,
            team_stat_consumer=route in {"team_record", "game_finder", "game_summary"},
            absence_span=(scalar_absence.start, scalar_absence.end)
            if scalar_absence and name == kwargs.get("without_player")
            else None,
        )
        for name in (
            parsed.get("with_player"),
            parsed.get("without_player"),
            parsed.get("unresolved_with_player"),
            parsed.get("unresolved_without_player"),
        )
        if name
    ):
        kwargs["unsupported_filters"] = [
            *(kwargs.get("unsupported_filters") or []),
            "teammate_stat_condition",
        ]
        out["route_kwargs"] = kwargs
        return out

    named_three = three_teams(parsed["normalized_query"], allow_stretch=False)
    if named_three is not None:
        teams, _ = named_three
        kwargs = out.get("route_kwargs") or {}
        retained = (
            route == "team_stretch_leaderboard" and set(kwargs.get("teams") or []) == set(teams)
        ) or (
            route == "team_compare"
            and [kwargs.get(key) for key in ("team_a", "team_b", "team_c")] == teams
        )
        if not retained:
            # A recognized stretch may still be routed to a player query by an
            # additional clause. Only consumers retaining all subjects may answer.
            return _three_team_comparison(parsed, allow_stretch=False)
    if (
        parsed.get("season_list")
        and route
        and route not in _SPLIT_AXIS_ROUTES
        and not (out.get("route_kwargs") or {}).get("unsupported_filters")
    ):
        # "how many games did LeBron miss this season vs last season", "top
        # scorers 2024 vs 2025": one answer would pool the named seasons (and
        # any between them).
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["season_split"]
        refused["notes"] = [
            "unsupported_boundary: named seasons are compared one row per season for one "
            "player's or one team's games and records; ask for one season, or a span "
            '("from 2023-24 to 2025-26")'
        ]
        return refused
    if route == "player_game_finder" and (
        kwargs.get("quarter") is not None or kwargs.get("half") is not None
    ):
        # Natural source-rate bounds use percentage points; canonical period
        # source rates are fractions. Keep this origin explicit through OR/tree
        # execution, without changing structured canonical numeric bounds.
        out["route_kwargs"] = {**out["route_kwargs"], "_source_rate_bounds_percent_points": True}
    return out


def _finalize_route_unchecked(parsed: dict) -> dict:
    """Route a parse state, then rank single seasons when one season is asked."""
    three = _three_team_comparison(parsed)
    if three is not None:
        return three
    win_totals = _team_win_total_count(parsed)
    if win_totals is not None:
        return win_totals
    missed = _missed_games(parsed)
    if missed is not None:
        return missed
    if parsed.get("team_count_unsupported"):
        # "how many teams did the Lakers never beat": the games route would
        # count games, not teams.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["team_count_unsupported"]
        refused["notes"] = [
            "unsupported_boundary: teams are counted for plain beat / lost-to questions "
            '("how many teams have the Lakers beaten"); this one adds a condition the '
            "count cannot apply"
        ]
        return refused
    if parsed.get("opponent_count_unsupported") or (
        parsed.get("distinct_opponent_count") and _dates_over_seasons(parsed)
    ):
        # "how many teams did LeBron play for", "... play twice", "... when
        # LeBron scored 30": distinct opponents would drop the condition.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["opponent_count_unsupported"]
        refused["notes"] = [
            "unsupported_boundary: teams played are counted as distinct opponents over a "
            'season, span, dates, home/road or the playoffs ("how many teams did the '
            'Lakers play", "how many teams has LeBron faced"); this one asks something '
            "else"
        ]
        return refused
    if _TWO_MONTHS.search(parsed.get("normalized_query") or ""):
        # "in March 2024 and March 2025": two windows; the parse read the first.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["two_date_windows"]
        refused["notes"] = [
            "unsupported_boundary: two separate months are not one window; ask for each "
            'month, or a range ("from January 2025 to March 2025")'
        ]
        return refused
    if _dates_over_seasons(parsed) and not parsed.get("series_comeback"):
        # "Lakers record in March from 2023-24 to 2025-26": the month is read
        # in one season only (1-2 for 6-4); no route repeats it per season.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["date_window_per_season"]
        refused["notes"] = [
            "unsupported_boundary: a month or window repeated in each season of a span is "
            'not supported; ask for one season, or a single window such as "since '
            'January 2025"'
        ]
        return refused
    totals = _season_total_threshold_board(parsed)
    if totals is not None:
        return totals
    averages = _season_average_threshold_board(parsed)
    if averages is not None:
        return averages
    team_players = _team_players_threshold(parsed)
    if team_players is not None:
        return team_players
    record_bar = _team_record_bar_board(parsed)
    if record_bar is not None:
        return record_bar
    game_list = (
        _most_in_a_game_frame(parsed)
        or _group_game_list_frame(parsed)
        or _opponent_list_game_list_frame(parsed)
        or _league_game_list_frame(parsed)
        or _named_team_game_list_frame(parsed)
    )
    if game_list is not None:
        return game_list
    try:
        out = _finalize_route_inner(parsed)
    except ValueError:
        # "50 win teams", "best defensive seasons": no base route; the league
        # season board may still read the whole question.
        base = dict(parsed)
        base.update(route="season_team_leaders", notes=[])
        base["route_kwargs"] = {
            key: parsed.get(key) for key in ("season", "start_season", "end_season")
        } | {"season_type": parsed.get("season_type") or "Regular Season"}
        league = _league_team_seasons(parsed, base)
        if league is None:
            raise
        league["confidence"] = compute_parse_confidence(league)
        league["alternates"] = generate_alternates(league)
        return league
    decade = _decade_stat_board(parsed, out)
    if decade is not None:
        return decade
    wins = _player_wins_board(parsed, out)
    if wins is not None:
        return wins
    decade_stat = _decade_superlative_stat(parsed, out)
    if decade_stat is not None:
        return decade_stat
    team_board = _team_player_board(parsed, out)
    if team_board is not None:
        return team_board
    differential = _point_differential_summary(parsed, out) or _point_differential_board(
        parsed, out
    )
    if differential is not None:
        return differential
    if parsed.get("player") and (
        _DECADE_SUPERLATIVE.search(parsed["normalized_query"])
        or re.search(r"\bby\s+decade\b|\bwhich\s+decade\b", parsed["normalized_query"])
    ):
        # "LeBron best decade", "which decade did LeBron win the most":
        # decades are ranked for team records only.
        refused = _single_season_refusal(parsed)
        refused["route_kwargs"]["unsupported_filters"] = ["player_decade"]
        refused["notes"] = [
            "unsupported_boundary: decades are ranked for team records; ask for a "
            'player\'s decade by name ("LeBron points per game in the 2010s")'
        ]
        return refused
    head_to_head = _head_to_head_record_bar(parsed, out)
    if head_to_head is not None:
        return head_to_head
    margin = _margin_ranking(parsed, out)
    if margin is not None:
        return margin
    games = _player_game_list(parsed, out) or _team_game_list(parsed, out)
    if games is not None:
        return games
    best = _player_best_seasons(parsed, out) or _team_best_seasons(parsed, out)
    if best is not None:
        return best
    league = _league_team_seasons(parsed, out)
    if league is not None:
        return league
    if not parsed.get("single_season_intent") or not out.get("route"):
        return out
    route_kwargs = dict(out.get("route_kwargs") or {})
    if route_kwargs.get("unsupported_filters"):
        return out
    q = parsed["normalized_query"]
    named = bool(_NAMED_SEASON_WORDS.search(q))
    if out["route"] in _SINGLE_SEASON_UNRANKED_ROUTES and not named:
        # "most points in a game in a single season" has no per-season board:
        # never answer the current season only.
        return _single_season_refusal(parsed)
    if out["route"] not in _SINGLE_SEASON_RANKED_ROUTES:
        return out
    if out["route"] == "season_leaders" and _SINGLE_SEASON_TEAM.search(q) and not named:
        # A team question that landed on the player board.
        return _single_season_refusal(parsed)
    if route_kwargs.get("without_player") and not named:
        # "most wins in a single season without LeBron": the record board
        # has no absence filter, so refuse rather than answer an empty list.
        return _single_season_refusal(parsed)
    notes = list(out.get("notes") or [])
    if (
        not route_kwargs.get("start_season")
        and not named
        and not (route_kwargs.get("start_date") or route_kwargs.get("end_date"))
    ):
        # "most points in a single season": every season since 1996-97.
        from nbatools.commands._seasons import EARLIEST_SEASON, resolve_career

        season_type = route_kwargs.get("season_type") or "Regular Season"
        route_kwargs["season"] = None
        route_kwargs["start_season"], route_kwargs["end_season"] = resolve_career(season_type)
        notes.append(f"default: every season since {EARLIEST_SEASON}")
    if route_kwargs.get("start_season"):
        route_kwargs["per_season"] = True
        kind = "player" if out["route"] == "season_leaders" else "team"
        notes.append(f"single_season: each {kind} season ranked on its own")
    out = dict(out)
    out["route_kwargs"] = route_kwargs
    # Response metadata reads the span from the parse state.
    for key in ("season", "start_season", "end_season"):
        out[key] = route_kwargs.get(key)
    out["notes"] = notes
    _single_season_totals(out, q)
    return out


def _opponent_record_list(out: dict, request: dict | None) -> None:
    """ "which teams beat the Lakers": every team with a win against them,
    most first, rather than a top-10 cut that pads with winless teams."""
    if not request or request.get("unsupported") or out.get("route") != "team_record_leaderboard":
        return
    stat, minimum = request["stat"], request["minimum"]
    kwargs = out.setdefault("route_kwargs", {})
    if kwargs.get("stat") != stat or not kwargs.get("opponent"):
        return
    # "at home" is the named team's home: the listed teams' road games.
    kwargs["home_only"], kwargs["away_only"] = kwargs.get("away_only"), kwargs.get("home_only")
    venue = "home" if kwargs["away_only"] else "road" if kwargs["home_only"] else None
    note = f"opponent_record_list: teams with {minimum or 0}+ {stat}"
    if venue:
        note += f"; {venue}"
    team_quality = request.get("team_quality")
    if team_quality:
        kwargs["team_quality"] = team_quality
        note += f"; bar={team_quality['surface_term']}"
    if minimum:
        kwargs["limit"] = 30
        kwargs["min_wins" if stat == "wins" else "min_losses"] = minimum
    out["notes"] = [*(out.get("notes") or []), note]


def _finalize_route_inner(parsed: dict) -> dict:
    """Route a parse state; playoff series situations ride on every route."""
    rerouted = _round_as_situation(parsed)
    if rerouted is not None:
        parsed = rerouted
    situation = parsed.get("series_situation")
    q = parsed["normalized_query"]
    refused = True
    if parsed.get("series_comeback"):
        out = _series_comeback_list_route(parsed)
        if out.get("route") and parsed.get("series_situation_career"):
            from nbatools.commands._seasons import EARLIEST_SEASON

            out["notes"] = [
                *(out.get("notes") or []),
                f"default: every playoff season since {EARLIEST_SEASON}",
            ]
        out["confidence"] = compute_parse_confidence(out)
        out["alternates"] = generate_alternates(out)
        return out
    elif situation and re.search(r"\bregular[\s-]season\b", q):
        out = _series_refusal_route(
            parsed,
            "series_situation",
            "series situations (game 7s, closeout games, up 3-1) are playoff games; "
            "the regular season has none",
        )
    elif situation and re.search(r"\bcoach(?:es|ed|ing)?\b", q):
        out = _series_refusal_route(
            parsed, "coach", "coaches are not in the data, so coach records are not supported"
        )
    else:
        refused = False
        board = _series_situation_board(parsed) if situation else None
        out = board if board is not None else _route_parsed_query(parsed)
        if out.get("route") == "team_compare" and parsed.get("playoff_round_filter"):
            # "Celtics vs Heat in the eastern conference finals": a comparison
            # that cannot take the round must not compare whole postseasons.
            out = _series_refusal_route(
                parsed,
                "playoff_round",
                "this comparison cannot be limited to that playoff round; ask for the "
                'teams\' games in that round ("Celtics vs Heat in the conference finals") '
                "or their playoff series history",
            )
            refused = True
        if situation and board is None:
            _series_situation_totals(out, q)
        elif not situation:
            _span_totals(out, q)
            _opponent_record_list(out, parsed.get("opponent_record_list"))
    if refused or not situation:
        if refused:
            out["confidence"] = compute_parse_confidence(out)
            out["alternates"] = generate_alternates(out)
        return out
    notes = list(out.get("notes") or [])
    if situation and out.get("route"):
        from nbatools.commands.playoff_history import series_situation_label

        route_kwargs = dict(out.get("route_kwargs") or {})
        route_kwargs["series_situation"] = situation
        out["route_kwargs"] = route_kwargs
        notes.append(f"series_situation: {series_situation_label(situation)}")
    if parsed.get("series_situation_career"):
        from nbatools.commands._seasons import EARLIEST_SEASON

        notes.append(f"default: every playoff season since {EARLIEST_SEASON}")
    out["notes"] = notes
    out["confidence"] = compute_parse_confidence(out)
    out["alternates"] = generate_alternates(out)
    return out


_YES_NO_LAST_GAME = re.compile(r"^(?:did|does|do|was|were|is|has|have|had)\b")
# Stats the answer can phrase; another bound keeps its own reading.
_YES_NO_STATS = frozenset({"pts", "reb", "ast", "fg3m", "stl", "blk", "tov", "minutes"})
# "did any Lakers player ...", "did LeBron and AD both ...": not one subject's row.
_YES_NO_NOT_ONE_ROW = re.compile(r"\b(?:any|anyone|anybody|someone|players?|both|either)\b")
# Other words for the single last game, read as "last game" in a yes/no question.
_YES_NO_LAST_WORDS = (
    (
        re.compile(
            r"\b(?:most\s+recent|latest)\s+(?:game|outing|contest)\b|\blast\s+(?:outing|contest)\b"
        ),
        "last game",
    ),
    (re.compile(r"\blast\s+(?:playoff|postseason)\s+game\b"), "last game in the playoffs"),
    (re.compile(r"\blast\s+home\s+game\b"), "last game at home"),
    (re.compile(r"\blast\s+(?:road|away)\s+game\b"), "last game on the road"),
    (re.compile(r"\blast\s+night\b"), "last game"),
)


def _yes_no_last_words(q: str) -> str:
    if not _YES_NO_LAST_GAME.match(q):
        return q
    for pattern, words in _YES_NO_LAST_WORDS:
        q = pattern.sub(words, q)
    return q


# Words that may follow "play" in "did LeBron play (in the Lakers') last
# game / last night"; anything else ("play well", "play the whole game",
# "play point guard") is a different question.
_PLAYED_TAIL_WORDS = frozenset(
    {"in", "for", "the", "his", "her", "their", "last", "latest", "most", "recent", "game"}
    | {"night", "yesterday", "team's", "teams"}
)


def _played_last_game(q: str) -> bool:
    from nbatools.commands._matchup_utils import detect_team_in_text

    m = re.search(r"\bplay(?:ed|s)?\b(?!-in)", q)
    if not m or re.search(
        r"\bplay-in\b|\bthe\s+play\s+in\b|\bplay\s+in\s+(?:games?|tournament)\b", q
    ):
        return False
    for word in re.findall(r"[a-z0-9.'-]+", q[m.end() :]):
        if word in _PLAYED_TAIL_WORDS or re.fullmatch(r"(?:19|20)\d{2}(?:-\d{2})?|of|season", word):
            # "... in his last game of 2023-24".
            continue
        if detect_team_in_text(re.sub(r"'s?$|s'$", "", word)) or detect_team_in_text(word):
            continue
        return False
    return True


def _yes_no_last_game(out: dict) -> dict:
    """ "did LeBron score 30 last game": list that one game and check it.

    The condition picked which game ("his last 30-point game"); now the last
    game is listed whatever it holds, and the check rides in a note the
    answer reads ("No: LeBron James had 22 points in his last game ...").
    """
    kwargs = out.get("route_kwargs") or {}
    q = out.get("normalized_query") or ""
    if (
        out.get("route") not in ("player_game_finder", "game_finder", "player_game_summary")
        or kwargs.get("last_n") != 1
        or out.get("last_n_scope") != "window"
        or not _YES_NO_LAST_GAME.match(q)
        or _YES_NO_NOT_ONE_ROW.search(q)
        or kwargs.get("unsupported_filters")
    ):
        return out
    checks: list[dict] = []
    for bound in [
        {
            "stat": kwargs.get("stat"),
            "min_value": kwargs.get("min_value"),
            "max_value": kwargs.get("max_value"),
        },
        {
            "stat": out.get("stat"),
            "min_value": out.get("min_value"),
            "max_value": out.get("max_value"),
        },
        *(kwargs.get("conditions") or []),
        *(out.get("threshold_conditions") or []),
    ]:
        if not bound.get("stat") or (
            bound.get("min_value") is None and bound.get("max_value") is None
        ):
            continue
        if not any(c["stat"] == bound["stat"] for c in checks):
            checks.append(
                {
                    "stat": bound["stat"],
                    "min_value": bound.get("min_value"),
                    "max_value": bound.get("max_value"),
                }
            )
    if any(c["stat"] not in _YES_NO_STATS for c in checks):
        # "did the Lakers win by 10 last game": a bound the answer cannot phrase.
        return out
    event = kwargs.get("special_event")
    if event not in (None, "triple_double", "double_double"):
        return out
    outcome = "W" if kwargs.get("wins_only") else "L" if kwargs.get("losses_only") else None
    if outcome is None and not checks and not event:
        # "did the Lakers lose / win last game".
        if re.search(r"\b(?:lose|lost)\b", q):
            outcome = "L"
        elif re.search(r"\b(?:win|won)\b", q):
            outcome = "W"
    if (
        not checks
        and outcome is None
        and not event
        and out["route"] in ("player_game_summary", "player_game_finder")
        and _played_last_game(q)
    ):
        # "did LeBron play last night": his last game against his team's.
        event = "played"
    if not checks and outcome is None and not event:
        return out
    route = out["route"]
    new_kwargs = dict(kwargs)
    if route == "player_game_summary":
        # "did LeBron win last game": his last game, listed.
        from inspect import signature

        from nbatools.commands.player_game_finder import build_result as finder

        accepted = set(signature(finder).parameters)
        new_kwargs = {k: v for k, v in kwargs.items() if k in accepted}
        new_kwargs.update(limit=1)
        route = "player_game_finder"
    cleared = {
        "min_value": None,
        "max_value": None,
        "conditions": None,
        "wins_only": False,
        "losses_only": False,
        "special_event": None,
    }
    # Only keys the route already takes ("special_event" is a player key).
    new_kwargs.update({k: v for k, v in cleared.items() if k in new_kwargs})
    new_kwargs.update(last_n_scope="window", sort_by="game_date")
    if checks:
        new_kwargs["stat"] = None
    rerouted = dict(out)
    rerouted.update(route=route, route_kwargs=new_kwargs)
    scope = []
    if kwargs.get("opponent"):
        scope.append("opponent")
    if kwargs.get("home_only"):
        scope.append("home")
    if kwargs.get("away_only"):
        scope.append("road")
    if (kwargs.get("season_type") or "") == "Playoffs":
        scope.append("playoffs")
    import json

    rerouted["notes"] = list(out.get("notes") or []) + [
        "yes_no_last_game: "
        + json.dumps({"checks": checks, "outcome": outcome, "event": event, "scope": scope})
    ]
    return rerouted


_DEFAULT_LIST_ROWS = 25

_RANKING_WORDS = re.compile(
    r"\b(?:top|best|worst|highest|lowest|most(?!\s+recent)|fewest|least|biggest|largest|"
    r"smallest|greatest|ranked|sorted|order(?:ed)?)\b"
    # "by points" ranks; "by LeBron" names the player.
    rf"|\bby\s+(?:the\s+)?(?:most\s+)?(?:{STAT_PATTERN})\b"
)


def _last_n_in_date_order(parsed: dict) -> dict:
    """List "his last 3 30 point games" newest first, not by points.

    The N most recent qualifying games (or, with no N, "his last 30 point
    games") were ranked by the stat; a ranking word ("top 3 scoring games
    in his last 20") keeps the ranking.
    """
    kwargs = parsed.get("route_kwargs") or {}
    if (
        parsed.get("route") in {"player_game_finder", "game_finder"}
        and (
            kwargs.get("last_n")
            or re.search(
                rf"\b(?:last|latest|most\s+recent)\s+\d+{_STAT_THRESHOLD_AFTER_NUMBER}",
                parsed.get("normalized_query") or "",
            )
        )
        and kwargs.get("sort_by") == "stat"
        and not _RANKING_WORDS.search(parsed.get("normalized_query") or "")
    ):
        kwargs["sort_by"] = "game_date"
        kwargs["ascending"] = False
    return parsed


_SMALL_COUNTS = {
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10,
}  # fmt: skip
# "LeBron's first 3 30 point games": his three earliest such games (they were
# ranked by points). Only the adjective form: "first 3 games with 30 points"
# can mean the 30-point games among his first three.
_FIRST_N_QUALIFYING_GAMES = re.compile(
    rf"\b(?:first|earliest)\s+([1-9]\d?|{'|'.join(_SMALL_COUNTS)})\s+"
    rf"(?=\d+{_STAT_THRESHOLD_AFTER_NUMBER})"
)


def _first_qualifying_game(parsed: dict) -> dict:
    """ "first time LeBron scored 30", "LeBron's first triple double", "when
    did the Lakers first score 150": the earliest game that meets it ("his
    first 3 30 point games": the earliest three).

    The list was ranked by the stat (or newest first). With no season named,
    the earliest game is searched in every season, not just this one.
    """
    from nbatools.commands._parse_helpers import _FIRST_SINGLE_QUALIFYING_GAME
    from nbatools.commands._seasons import EARLIEST_SEASON

    q = parsed.get("normalized_query") or ""
    kwargs = parsed.get("route_kwargs") or {}
    if (
        parsed.get("route") not in {"player_game_finder", "game_finder"}
        or kwargs.get("unsupported_filters")
        or parsed.get("count_intent")
        or not (re.search(_FIRST_SINGLE_QUALIFYING_GAME, q) or _FIRST_N_QUALIFYING_GAMES.search(q))
        # "first time he scored at least 30" is a bar, not a ranking.
        or _RANKING_WORDS.search(re.sub(r"\bat\s+(?:least|most)\b", " ", q))
        or kwargs.get("last_n")
        # "games since the first time he scored 30" asks about the games after it.
        or _SINCE_FIRST.search(q)
        # "first time LeBron and AD both scored 30": a game for several
        # players, which this one-player list cannot answer.
        or _GROUP_FIRST.search(q)
    ):
        return parsed
    first_n = _FIRST_N_QUALIFYING_GAMES.search(q)
    count = first_n.group(1) if first_n else "1"
    kwargs["sort_by"] = "game_date"
    kwargs["ascending"] = True
    kwargs["limit"] = int(_SMALL_COUNTS.get(count, count))
    # No second search in every season: either every season is searched
    # below, or the question named this season ("first win of the season").
    parsed.pop("all_seasons_fallback", None)
    notes = list(parsed.get("notes") or [])
    if (
        parsed.get("season_defaulted")
        and kwargs.get("season")
        # "the Lakers' first win of the season" means this season.
        and not _OF_THE_SEASON.search(q)
    ):
        kwargs["start_season"] = EARLIEST_SEASON
        kwargs["end_season"] = kwargs.pop("season")
        kwargs["season"] = None
        parsed.update(season=None, start_season=EARLIEST_SEASON, end_season=kwargs["end_season"])
        # Every season is already searched: no note saying one was assumed.
        notes = [n for n in notes if not n.startswith("no season specified: defaulted")]
        notes.append(
            f"career_span: covers {EARLIEST_SEASON} onward; earlier seasons are not in the data"
        )
    parsed["notes"] = notes + ["first_qualifying_game"]
    return parsed


# "how many games in a row have the Lakers won", "how many home games have
# they won in a row" (the outcome is the verb, not "wins in a row").
_HOW_MANY_WON_IN_A_ROW = re.compile(
    r"\bhow\s+many\s+(?!(?:playoff\s+|road\s+)?(?:seasons?|series|trips?|months?|years?|titles?|championships?)\b)(?:(?:home|road|away|playoff|postseason)\s+)?(?:games?\s+)?"
    r"(?:(?:straight|consecutive|in\s+a\s+row)\b.*\b(?:won|win|lost|lose)\b"
    r"|(?:(?!(?:when|while|after|before|since|until|if|that|think)\b)[\w.'-]+\s+){0,6}?(?:won|win|lost|lose)\s+(?:games?\s+)?"
    r"(?:straight|consecutive|in\s+a\s+row)\b)"
)


def _asks_one_qualifying_game(q: str) -> bool:
    """ "last time LeBron scored 30", "the Lakers' first win against Boston"."""
    from nbatools.commands._parse_helpers import (
        _FIRST_SINGLE_QUALIFYING_GAME,
        _LAST_SINGLE_QUALIFYING_GAME,
    )

    return bool(
        (re.search(_LAST_SINGLE_QUALIFYING_GAME, q) or re.search(_FIRST_SINGLE_QUALIFYING_GAME, q))
        and not _SINCE_FIRST.search(q)
        and not _GROUP_FIRST.search(q)
        # "first win of each season since 2023-24": one game per season, which
        # the by-season summary shows and a single game would hide.
        and not _PER_SEASON.search(q)
        # "stats since 2024-25 until his first triple double": the games on
        # one side of that game, not the game itself.
        and not _AROUND_A_GAME.search(q)
    )


_PER_SEASON = re.compile(
    r"\b(?:each|every|per|by)\s+season\b|\bin\s+each\s+of\b|\bseason[- ]by[- ]season\b"
    r"|\bof\s+the\s+season\s+since\b"
)
_AROUND_A_GAME = re.compile(
    r"\b(?:since|before|until|till|after|up\s+to|leading\s+up\s+to)\s+"
    r"(?:the\s+|his\s+|her\s+|their\s+|its\s+|[\w.-]+(?:'s|s')\s+)?"
    r"(?:first|earliest|last|latest|most\s+recent)\b"
)


_SINCE_FIRST = re.compile(
    r"\bsince\s+(?:the\s+|his\s+|her\s+|their\s+|its\s+|[\w.-]+(?:'s|s')\s+)?(?:first|earliest)\b"
)
_OF_THE_SEASON = re.compile(
    # "in the playoffs" only names the season type; "of the playoffs" is these playoffs.
    r"\bof\s+the\s+(?:(?:regular\s+)?(?:season|year)|playoffs|postseason)\b"
    r"|\bin\s+the\s+(?:season|year)\b"
)
_GROUP_FIRST = re.compile(
    r"\bboth\b|\bsame\s+game\b|\btogether\b|\beach\s+(?:scored|had|recorded)\b"
    r"|\b(?:two|three|four|five|multiple|\d)\s+(?:[\w.-]+\s+)?(?:players|teammates|starters)\b"
    r"|\b(?:two|three|four|five)\s+[a-z]+s\s+(?:scor|had|record|post|drop|put)"
    r"|\b(?:first\s+time|when\s+did)\s+[\w.' ]+?\s+(?:and|&)\s+"
    r"(?!(?:he|she|they|it|also|then|still)\b)[\w.' ]+?\s+"
    r"(?:scor|had|record|post|drop|put|got|combin|first)"
)


# "how many games since LeBron's last 30 point game / since LeBron scored
# 30 / since the Lakers lost": his games after the most recent one.
_GAMES_SINCE = re.compile(
    r"^how\s+many\s+games\s+(?:has\s+it\s+been\s+|have\s+there\s+been\s+|ago\s+)?"
    r"since\s+(?P<rest>.+?)\s*\??$"
)
_SINCE_WINDOW = re.compile(
    r"^(?:the\s+)?(?:(?:19|20)\d{2}\b|january|february|march|april|may|june|july|august|"
    r"september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec|"
    r"all[-\s]?star|christmas|thanksgiving|new\s+year|opening\s+(?:night|day)|"
    r"trade\s+deadline|start|beginning|last\s+(?:season|year|month|week)|this\s+"
    r"(?:season|year|month)|playoffs|postseason|season|week|month)\b"
)
_SINCE_EVENT = re.compile(
    r"^(?P<subject>.+?)\s+(?:last\s+)?(?P<verb>scored|had|recorded|posted|dropped|put\s+up|made|"
    r"hit|grabbed|dished|got|won|lost)\b(?P<tail>.*)$"
)


def _games_since(query: str) -> dict | None:
    m = _GAMES_SINCE.match(normalize_text(query))
    if not m:
        return None
    rest = m.group("rest")
    if re.search(r"\s(?:has|have|did|do|does)\s", f" {rest} ") or _SINCE_WINDOW.match(rest):
        # "how many games since january (has) LeBron scored 30": a date window,
        # counted by the normal reading.
        return None
    event = _SINCE_EVENT.match(rest)
    if event and event.group("verb") in ("won", "lost") and not event.group("tail").strip():
        # "since the Lakers lost": their last loss.
        noun = "loss" if event.group("verb") == "lost" else "win"
        rest = f"{event.group('subject')} last {noun}"
    elif event and not re.search(r"\blast\s+\d", rest):
        # "since LeBron scored 30": the last time he did.
        rest = f"the last time {event.group('subject')} {event.group('verb')}{event.group('tail')}"
    state = _build_parse_state(rest)
    if state.get("start_date") or state.get("end_date"):
        # A date window in the condition: the normal reading counts it.
        return None
    named_season = None
    if not state.get("season_defaulted"):
        if state.get("start_season") and state.get("end_season"):
            named_season = f"{state['start_season']} to {state['end_season']}"
        elif state.get("season"):
            named_season = state["season"]
    parsed = _finalize_route(state)
    kwargs = parsed.get("route_kwargs") or {}
    condition = (
        kwargs.get("min_value") is not None
        or kwargs.get("max_value") is not None
        or kwargs.get("conditions")
        or kwargs.get("special_event")
        or kwargs.get("wins_only")
        or kwargs.get("losses_only")
    )
    two_subjects = re.search(r"\b(?:both|either|together)\b", rest) or any(
        detect_player(part) and detect_player(part) != kwargs.get("player")
        for part in re.split(r"\band\b|,", rest)[1:]
    )
    bounds = list(kwargs.get("conditions") or [])
    if kwargs.get("min_value") is not None or kwargs.get("max_value") is not None:
        bounds.append({"stat": kwargs.get("stat")})
    if (
        two_subjects
        # "since the Lakers won by 20": a bound the answer cannot name.
        or any(b.get("stat") not in _YES_NO_STATS for b in bounds)
        or parsed.get("route") not in ("player_game_finder", "game_finder")
        or kwargs.get("last_n") != 1
        or parsed.get("last_n_scope") == "window"
        or not condition
        or kwargs.get("unsupported_filters")
    ):
        refused = _single_season_refusal(_build_parse_state(query))
        refused["route_kwargs"]["unsupported_filters"] = ["games_since"]
        refused["notes"] = [
            "unsupported_boundary: games since are counted after a game condition "
            '("how many games since LeBron\'s last 30 point game", "since the Lakers lost"); '
            "this one names no game condition the list can read"
        ]
        return refused
    import json

    out = dict(parsed)
    out["normalized_query"] = normalize_text(query)
    out["notes"] = list(parsed.get("notes") or []) + [
        "games_since: "
        + json.dumps(
            {
                "stat": kwargs.get("stat"),
                "min_value": kwargs.get("min_value"),
                "max_value": kwargs.get("max_value"),
                "conditions": kwargs.get("conditions") or [],
                "event": kwargs.get("special_event"),
                "opponent": bool(kwargs.get("opponent")),
                "named_season": named_season,
                "home": bool(kwargs.get("home_only")),
                "road": bool(kwargs.get("away_only")),
                "outcome": "W"
                if kwargs.get("wins_only")
                else "L"
                if kwargs.get("losses_only")
                else None,
                "season_type": kwargs.get("season_type"),
            }
        )
    ]
    return out


# "last time a player scored 40 against the lakers", "who was the last player
# to score 50", "last 50 point game": the most recent qualifying game by
# anyone, from every season served. These were refused, or ranked one
# season's games by points.
_ANY_PLAYER = r"(?:a\s+player|someone|somebody|anyone|anybody|any\s+player|a\s+guy)"
_LEAGUE_LAST_TIME = re.compile(
    r"^(?:when\s+was\s+)?(?:the\s+)?last\s+time\s+" + _ANY_PLAYER + r"\s+"
    r"(?P<rest>(?:scored|had|dropped|put\s+up|recorded|got)\s+.+)$"
)
_LEAGUE_LAST_PLAYER_TO = re.compile(
    r"^who\s+(?:was|is)\s+the\s+(?:last|most\s+recent|latest)\s+(?:player|person|guy|one)\s+"
    r"to\s+(?P<verb>score|have|drop|put\s+up|record|get)\s+(?P<rest>.+)$"
)
_LEAGUE_LAST_POINT_GAME = re.compile(
    r"^(?:when\s+was\s+)?(?:the\s+)?(?:last|most\s+recent|latest)\s+(?P<n>\d+)[\s-]+point\s+"
    r"game(?:\s+by\s+" + _ANY_PLAYER + r")?(?P<rest>(?:\s+.+)?)$"
)
_PAST_TENSE = {
    "score": "scored",
    "have": "had",
    "drop": "dropped",
    "record": "recorded",
    "get": "got",
}


def _league_last_time(query: str) -> dict | None:
    q = normalize_text(query).rstrip("?").strip()
    if m := _LEAGUE_LAST_TIME.match(q):
        rest = m.group("rest")
    elif m := _LEAGUE_LAST_PLAYER_TO.match(q):
        verb = m.group("verb")
        rest = f"{_PAST_TENSE.get(verb, 'put up')} {m.group('rest')}"
    elif m := _LEAGUE_LAST_POINT_GAME.match(q):
        rest = f"scored {m.group('n')} points{m.group('rest')}"
    else:
        return None
    # The full outer parse, so role and games-played qualifiers ("off the
    # bench") are refused here as in "who scored 30 off the bench".
    parsed = _parse_query_outer(f"who {rest}")
    kwargs = parsed.get("route_kwargs") or {}
    if parsed.get("route") != "top_player_games" or kwargs.get("min_value") is None:
        return None
    if kwargs.get("unsupported_filters"):
        # "last time someone scored 30 off the bench": refused as "who scored
        # 30 off the bench" is, never answered without the filter.
        return parsed
    from nbatools.commands._seasons import resolve_career

    kwargs = dict(kwargs, most_recent=True, limit=1)
    if parsed.get("season_defaulted") or not (
        extract_season(q) or _NAMED_SEASON_WORDS.search(q) or kwargs.get("start_season")
    ):
        kwargs["season"] = None
        kwargs["start_season"], kwargs["end_season"] = resolve_career(
            kwargs.get("season_type") or "Regular Season"
        )
    notes = list(parsed.get("notes") or []) + ["most_recent: the latest qualifying game"]
    out = dict(parsed, route_kwargs=kwargs, notes=notes)
    if kwargs.get("start_season"):
        # The answer's season label follows the span searched, not the
        # default season.
        from nbatools.commands._seasons import EARLIEST_SEASON

        out["notes"] = [n for n in notes if not n.startswith("no season specified")] + [
            f"default: every season since {EARLIEST_SEASON}"
        ]
        for key in ("season", "start_season", "end_season"):
            out[key] = kwargs.get(key)
    return out


# "closest games this season", "tightest games of the year": league-wide,
# every close game once, from its winner's side ("closest wins" already
# reads so). A team's "lakers closest games" keeps its own reading.
_CLOSEST_GAMES = re.compile(
    r"\b(?:closest|tightest|most\s+competitive|narrowest)\s+(?:nba\s+)?games\b"
)


def parse_query(query: str) -> dict:
    last_time = _league_last_time(query)
    if last_time is not None:
        return last_time
    if _CLOSEST_GAMES.search(normalize_text(query)):
        try:
            closest = _parse_query_outer(query)
        except ValueError:
            closest = None
        if closest is None or closest.get("route") is None:
            return _parse_query_outer(_CLOSEST_GAMES.sub("closest wins", normalize_text(query)))
        return closest
    return _parse_query_outer(query)


def _parse_query_outer(query: str) -> dict:
    team_list = _team_counted_list(query)
    if team_list is not None:
        return team_list
    counted = _counted_with_list(query)
    if counted is not None:
        return counted
    with _seasons.request_calendar():
        parsed = _parse_query_with_calendar(query)
    return _preserve_sample_qualifiers(query, parsed)


# "who scored 30 for the lakers at least 3 times", "lakers players with at
# least 3 30 point games", "which lakers had 30 points 3 times", "how many
# lakers players had 3 30 point games": the league list with that count,
# restricted to games for that team (it listed the team's own games). Only a
# stated count is read here; "lakers players with 30 point games" keeps its
# game list.
def _team_counted_list(query: str) -> dict | None:
    from nbatools.commands._occurrence_route_utils import players_with_min_count
    from nbatools.commands.entity_resolution import TEAM_ALIASES

    text = normalize_text(query).strip(" ?.!")
    aliases = "|".join(
        re.escape(a) for a in sorted(TEAM_ALIASES, key=len, reverse=True) if "'" not in a
    )
    team = rf"(?:the\s+)?(?P<team>{aliases})"
    rewrites = (
        # "how many lakers players had ..." / "how many players on the lakers had ...".
        (rf"^how\s+many\s+{team}\s+players\s+", "how many players "),
        (rf"^how\s+many\s+players\s+(?:on|for|from)\s+{team}\s+", "how many players "),
        # "lakers players with ...", "lakers players who had ...".
        (rf"^{team}\s+players\s+(?=with\b)", "players "),
        (rf"^{team}\s+players\s+(?:who\s+|that\s+)?(?=(?:has|have|had|scored)\b)", "who "),
        # "which lakers (players) had ...".
        (rf"^which\s+{team}(?:\s+players?)?\s+(?=(?:has|have|had|scored)\b)", "who "),
        # "players on the lakers with ...".
        (rf"^players\s+(?:on|for|from)\s+{team}\s+(?=with\b)", "players "),
    )
    listed = None
    for pattern, replacement in rewrites:
        m = re.match(pattern, text)
        if m:
            listed = replacement + text[m.end() :]
            break
    if listed is None:
        # "who scored 30 for the lakers at least 3 times".
        m = re.match(
            # "on the lakers" is against them ("who dropped 40 on the lakers").
            rf"^(?P<head>(?:who|which\s+players?)\s+.*?)\s+(?:for|from)\s+{team}(?=\s|$)",
            text,
        )
        if not m:
            return None
        listed = m.group("head") + text[m.end() :]
    abbr = TEAM_ALIASES[m.group("team")]
    probe = listed.removeprefix("how many players ")
    if probe != listed:
        probe = f"who {probe}" if not probe.startswith("with ") else f"players {probe}"
    if not players_with_min_count(probe):
        return None
    try:
        parsed = parse_query(listed)
    except ValueError:
        return None
    kwargs = dict(parsed.get("route_kwargs") or {})
    if (
        parsed.get("route") != "player_occurrence_leaders"
        or kwargs.get("unsupported_filters")
        or kwargs.get("team")
        or not kwargs.get("min_occurrences")
    ):
        return None
    kwargs["team"] = abbr
    parsed = dict(parsed)
    parsed.update(
        query=query,
        normalized_query=text,
        team=abbr,
        route_kwargs=kwargs,
        notes=[*(parsed.get("notes") or []), f"team_players: {abbr} players"],
    )
    return parsed


# "how many players had 4 30 point games", "how many players scored 30 in
# exactly 6 games", "how many teams had 5 120 point games": the "players with"
# / "who had" / "teams with" list with that count, counted. Only a stated
# count is read here; an uncounted "how many players had a 40 point game"
# keeps its own route.
_HOW_MANY_WITH = re.compile(r"^how\s+many\s+(?P<subject>players|teams)\s+(?P<rest>\S.*)$")
_PLAYERS_HAD = re.compile(r"(?:(?:has|have)\s+)?(?:had|scored|recorded|posted|put\s+up)\b")
_TEAMS_HAD = re.compile(r"(?:with|(?:have\s+|has\s+)?had)\s+")


def _counted_with_list(query: str) -> dict | None:
    from nbatools.commands._occurrence_route_utils import (
        players_with_max_count,
        players_with_min_count,
    )

    text = normalize_text(query).strip(" ?.!")
    m = _HOW_MANY_WITH.match(text)
    if not m:
        return None
    rest = m.group("rest")
    if m.group("subject") == "players":
        if rest.startswith("with "):
            listed = f"players {rest}"
        elif _PLAYERS_HAD.match(rest):
            listed = f"who {rest}"
        else:
            return None
    else:
        had = _TEAMS_HAD.match(rest)
        if not had:
            return None
        listed = f"teams with {rest[had.end() :]}"
    minimum = players_with_min_count(listed)
    if not minimum:
        return None
    try:
        parsed = parse_query(listed)
    except ValueError:
        return None
    teams = parsed.get("route") == "team_occurrence_leaders"
    kwargs = parsed.get("route_kwargs") or {}
    if not (teams or parsed.get("route") == "player_occurrence_leaders") or kwargs.get(
        "unsupported_filters"
    ):
        return None
    parsed = dict(parsed)
    parsed.update(
        query=query,
        normalized_query=text,
        count_intent=True,
        distinct_player_count=not teams,
        distinct_team_count=teams,
        min_occurrences=minimum,
        max_occurrences=players_with_max_count(listed),
        notes=[
            *(parsed.get("notes") or []),
            f"distinct_count: counting distinct {'teams' if teams else 'players'} meeting "
            "condition",
        ],
    )
    return parsed


_EXPLICIT_PLAYER_ROLE = re.compile(r"\bas\s+(?:a\s+)?starter\b|\boff\s+the\s+bench\b")


def _preserve_sample_qualifiers(query: str, parsed: dict) -> dict:
    """Keep role and games-played qualifiers through the final route selection."""
    kwargs = parsed["route_kwargs"]
    if kwargs.get("unsupported_filters"):
        return parsed
    markers = []
    text = normalize_text(query)
    if _EXPLICIT_PLAYER_ROLE.search(text) and not kwargs.get("role"):
        markers.append("role")
    # Route normalization can turn a margin such as "decided by 4+ points"
    # into wording that resembles a games-played floor.
    minimum = extract_min_games(text)
    if minimum is not None and minimum != kwargs.get("min_games"):
        if parsed["route"] == "team_occurrence_leaders":
            kwargs["min_games"] = minimum
        elif minimum not in (kwargs.get("min_occurrences"), kwargs.get("min_streak_length")):
            markers.append("min_games")
    if markers:
        kwargs["unsupported_filters"] = markers
        parsed["notes"] = [
            *parsed.get("notes", []),
            f"unsupported_boundary: no execution path for {', '.join(markers)} on this route",
        ]
    return parsed


def _parse_query_with_calendar(query: str) -> dict:
    query = _SCORING_SLANG.sub(r"\1 point", query)
    query = _ONE_TEAM_RATING_BOARD.sub(r"\g<lead>\g<side> \g<kind> teams\g<tail>", query)
    since = _games_since(query)
    if since is not None:
        return since
    from nbatools.commands._team_participation_query import (
        apply_team_participation_scope,
        clean_scope_words,
    )

    out = _parse_query_once(query)
    if out.get("route") == "team_record" and clean_scope_words(query) != query:
        out = _parse_query_once(clean_scope_words(query))
    from nbatools.commands._parse_helpers import invalid_stat_equality

    if invalid_stat_equality(query):
        out["route_kwargs"]["unsupported_filters"] = ["statistical_equality_syntax"]
        return out
    if {"availability_status", "on_court_presence", "teammate_stat_condition"}.intersection(
        (out.get("route_kwargs") or {}).get("unsupported_filters", [])
    ):
        return out
    if ONE_POSSESSION_TERM_PRESENT.search(query.lower()):
        # "one possession games with 10 reb": the margin the rewrite adds can
        # take the parse's one stat slot and drop a bound the question named.
        # The reading without the rewrite (its flag refuses) wins then.
        token = ONE_POSSESSION_REWRITE.set(False)
        try:
            unrewritten = _parse_query_once(query)
        finally:
            ONE_POSSESSION_REWRITE.reset(token)
        if _stat_bounds(unrewritten) - _stat_bounds(out) or _unread_numbers(query, out):
            return unrewritten
    if out.get("season_list") and out.get("route") in _SPLIT_AXIS_ROUTES:
        # The split runs the summary's sample; it answers only what the
        # one-season reading answers with the same filters ("LeBron stats
        # when Reaves scores 20 this season vs last season" refuses there).
        token = SEASON_LIST_READING.set(False)
        try:
            one_season = _parse_query_once(query)
        finally:
            SEASON_LIST_READING.reset(token)
        dropped = _season_split_drops(one_season, out)
        if dropped:
            return _season_split_refusal(out, dropped)
    return apply_team_participation_scope(query, out)


_QUERY_NUMBER = re.compile(r"(?<![\w.-])(\d+(?:\.\d+)?)(?![\w-]|\.\d)")


def _parsed_numbers(value, found: set[float]) -> None:
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        # Exclusive bounds sit just off the number ("over 30" -> 30.0001).
        for number in (float(value), float(value) * 100):
            found.update({round(number, 6), round(number, 1), float(round(number))})
    elif isinstance(value, dict):
        for item in value.values():
            _parsed_numbers(item, found)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _parsed_numbers(item, found)


def _without_margin_bounds(value, in_list: bool = False):
    """The parse without the margin bound the one-possession rewrite adds
    (its 3 or 4 is not a number the question named)."""
    if isinstance(value, dict):
        margin = value.get("stat") in _MARGIN_STATS
        if margin and in_list:
            return None
        return {
            k: _without_margin_bounds(v)
            for k, v in value.items()
            if k not in ("normalized_query", "confidence", "alternates")
            and not (margin and k in ("min_value", "max_value"))
        }
    if isinstance(value, (list, tuple)):
        return [_without_margin_bounds(item, in_list=True) for item in value]
    return value


def _unread_numbers(query: str, parsed: dict) -> bool:
    """True when a number the question names appears nowhere in the parse
    ("when LeBron gets 30": the count was dropped)."""
    margins = {
        value
        for source in (parsed, parsed.get("route_kwargs") or {})
        if source.get("stat") in _MARGIN_STATS
        for value in (source.get("min_value"), source.get("max_value"))
        if value is not None
    }
    trimmed = dict(parsed)
    trimmed["route_kwargs"] = dict(parsed.get("route_kwargs") or {})
    for source in (trimmed, trimmed["route_kwargs"]):
        # "decided by 4+" also fills min_games with its 4.
        if source.get("min_games") in margins:
            source.pop("min_games")
    found: set[float] = set()
    _parsed_numbers(_without_margin_bounds(trimmed), found)
    text = re.sub(r"\b(?:19|20)\d{2}(?:-\d{2})?\b", " ", query.lower())
    return any(float(n) not in found for n in _QUERY_NUMBER.findall(text))


_MARGIN_STATS = {"margin", "win_margin", "loss_margin"}


def _stat_bounds(parsed: dict) -> set[tuple]:
    """Every (stat, min, max) bound a parse reads, margins aside."""
    kwargs = parsed.get("route_kwargs") or {}
    bounds = set()
    for source in (parsed, kwargs):
        if source.get("stat") and (
            source.get("min_value") is not None or source.get("max_value") is not None
        ):
            bounds.add((source["stat"], source.get("min_value"), source.get("max_value")))
        for key in ("threshold_conditions", "conditions", "extra_conditions"):
            for cond in source.get(key) or []:
                if isinstance(cond, dict) and cond.get("stat"):
                    bounds.add((cond["stat"], cond.get("min_value"), cond.get("max_value")))
    return {b for b in bounds if b[0] not in _MARGIN_STATS}


# "Lakers biggest win each season", "LeBron best game every season": the top
# game of each season (it gave the span's top games, or one game).
_EACH_SEASON = re.compile(
    r"\b(?:(?:in\s+)?(?:each|every)\s+season|per\s+season|season\s+by\s+season|by\s+season)\b"
)
_EACH_SEASON_RANKED = re.compile(
    r"\b(?:top|best|worst|biggest|largest|highest|lowest|greatest|closest|most|fewest|least"
    r"|career[\s-]+highs?)\b"
)
_EACH_SEASON_GAMES_COUNT = re.compile(
    r"\b(?:top|best|worst|biggest|largest|highest|lowest|greatest|closest|most|fewest)"
    r"\s+(\d{1,2})\s+games\b"
)
_EACH_SEASON_COUNT = re.compile(
    r"\b(?:top|best|worst|biggest|largest|highest|lowest|greatest|closest|most|fewest)"
    r"\s+(\d{1,2})\b(?!\s*[-\s]?(?:point|pt|game\s+stretch))"
)


def _per_season_games(parsed: dict) -> dict:
    q = parsed.get("normalized_query") or ""
    kwargs = parsed.get("route_kwargs") or {}
    if (
        parsed.get("route") not in {"game_finder", "player_game_finder"}
        or kwargs.get("sort_by") != "stat"
        or kwargs.get("unsupported_filters")
        or kwargs.get("last_n")
        or parsed.get("count_intent")
        or not _EACH_SEASON_RANKED.search(q)
        or not _EACH_SEASON.search(q)
    ):
        return parsed
    count = _EACH_SEASON_COUNT.search(q)
    if kwargs.get("min_value") is not None or kwargs.get("max_value") is not None:
        # "30 point games by season", "most 10 rebound games each season": the
        # number is the bar; every qualifying game, not each season's top
        # ones. "top 5 games with 30 points each season" names its count.
        count = _EACH_SEASON_GAMES_COUNT.search(q)
        if not count:
            return parsed
    kwargs = dict(kwargs)
    kwargs["per_season_limit"] = int(count.group(1)) if count else 1
    if parsed.get("season_defaulted"):
        from nbatools.commands._seasons import resolve_career

        kwargs["season"] = None
        kwargs["start_season"], kwargs["end_season"] = resolve_career(
            kwargs.get("season_type") or "Regular Season"
        )
    result = dict(parsed)
    result["route_kwargs"] = kwargs
    result["notes"] = list(parsed.get("notes") or []) + ["per_season: each season's top games"]
    return result


SEASON_LIST_READING: ContextVar[bool] = ContextVar("season_list_reading", default=True)
_SEASON_SPLIT_FROM = {
    "player_game_summary": "player",
    "player_game_finder": "player",
    "team_record": "team",
    "game_finder": "team",
    "game_summary": "team",
}
# Keys the split sets for itself, or that only place the one season.
_SEASON_SPLIT_OWN_KEYS = {
    "season",
    "start_season",
    "end_season",
    "split",
    "split_seasons",
    "season_type",
    # How a game list orders and cuts its rows.
    "limit",
    "sort_by",
    "ascending",
}


_OPPONENT_STAT_WORDS = re.compile(
    r"\ballow(?:ed|s|ing)?\b|\bopponents?'?s?\b|\bopp\b|\bgiv(?:e|es|ing|en)\s+up\b"
    r"|\bgave\s+up\b|\bheld\b|\bdefen[cs]e\b|\bforced\b"
)


_OPPONENT_SPLIT_WORDS = re.compile(
    r"\bby\s+(?:opponents?|teams?)\b|\bper\s+opponent\b"
    r"|\b(?:vs\.?|versus|against)\s+(?:each|every)\s+(?:opponent|team)\b"
)


def _has_opponent_bound(kwargs: dict) -> bool:
    bounded = (
        [kwargs]
        if kwargs.get("min_value") is not None or kwargs.get("max_value") is not None
        else []
    )
    bounded += [c for c in kwargs.get("conditions") or [] if isinstance(c, dict)]
    return any(str(c.get("stat") or "").startswith("opponent_") for c in bounded)


def _season_split_drops(one_season: dict, split: dict) -> list[str]:
    """What the one-season reading applies that the season split does not."""
    kind = _SEASON_SPLIT_FROM.get(one_season.get("route"))
    split_route = "player_split_summary" if kind == "player" else "team_split_summary"
    if kind is None or split.get("route") != split_route:
        return ["a question that is not one player's or one team's games"]
    base = one_season.get("route_kwargs") or {}
    if base.get("unsupported_filters"):
        return list(base["unsupported_filters"])
    kwargs = split.get("route_kwargs") or {}
    if (
        kind == "team"
        and _OPPONENT_STAT_WORDS.search(split.get("normalized_query") or "")
        and not _has_opponent_bound(kwargs)
    ):
        # "Lakers points allowed per game": the team summary reads the
        # team's own points (on one season too); the split would repeat it.
        # A bound on the opponent ("when allowing 100") filters correctly.
        return ["the opponent's stats"]
    if _OPPONENT_SPLIT_WORDS.search(split.get("normalized_query") or ""):
        # "LeBron stats by opponent 2023-24 vs 2024-25": a second split the
        # parse missed beside an explicit season (it is read on main too).
        return ["a split by opponent"]
    if kwargs.get("opponent_player"):
        # The split's per-bucket advanced metrics need the team rows a
        # player-vs-player sample does not carry.
        return ["opponent_player"]
    return [
        key
        for key, value in base.items()
        if key not in _SEASON_SPLIT_OWN_KEYS
        and value not in (None, False, [], {}, "")
        and kwargs.get(key) != value
    ]


def _season_split_refusal(parsed: dict, dropped: list[str]) -> dict:
    refused = _single_season_refusal(parsed)
    refused["route_kwargs"]["unsupported_filters"] = ["season_split"]
    refused["notes"] = [
        "unsupported_boundary: named seasons are compared one row per season for one "
        "player's or one team's games with filters the season split runs; this one also "
        f"asks for {', '.join(sorted(set(dropped)))}"
    ]
    return refused


def _parse_query_once(query: str) -> dict:
    from nbatools.commands._latest_original_both import prepare

    return _per_season_games(
        prepare(
            _yes_no_last_game(
                _first_qualifying_game(
                    _last_n_in_date_order(_finalize_route(_build_parse_state(query)))
                )
            )
        )
    )


def _merge_inherited_context(base: dict, clause: dict) -> dict:
    out = dict(clause)

    inherit_keys_if_missing = [
        "season",
        "start_season",
        "end_season",
        "explicit_relative_season",
        "start_date",
        "end_date",
        "season_type",
        "player",
        "player_a",
        "player_b",
        "team",
        "team_a",
        "team_b",
        "opponent",
        "opponent_quality",
        "opponent_conference",
        "lineup_members",
        "presence_state",
        "unit_size",
        "minute_minimum",
        "window_size",
        "stretch_metric",
        "last_n",
        # "how many of his last 10 games had 20 points or 10 assists": the
        # window (or qualifying) reading carries to every clause.
        "last_n_scope",
        "split_type",
        "season_list",
        "role",
        "rest_days",
        "quarter",
        "half",
        "head_to_head",
    ]
    for key in inherit_keys_if_missing:
        if out.get(key) in (None, "", False):
            base_value = base.get(key)
            if base_value not in (None, "", False):
                out[key] = base_value

    if not out.get("home_only") and base.get("home_only"):
        out["home_only"] = True
    if not out.get("away_only") and base.get("away_only"):
        out["away_only"] = True
    if not out.get("wins_only") and base.get("wins_only"):
        out["wins_only"] = True
    if not out.get("losses_only") and base.get("losses_only"):
        out["losses_only"] = True
    if not out.get("back_to_back") and base.get("back_to_back"):
        out["back_to_back"] = True
    if not out.get("one_possession") and base.get("one_possession"):
        out["one_possession"] = True
    if not out.get("nationally_televised") and base.get("nationally_televised"):
        out["nationally_televised"] = True
    if not out.get("summary_intent") and base.get("summary_intent"):
        out["summary_intent"] = True
    if not out.get("finder_intent") and base.get("finder_intent"):
        out["finder_intent"] = True
    if not out.get("count_intent") and base.get("count_intent"):
        out["count_intent"] = True
    if not out.get("record_intent") and base.get("record_intent"):
        out["record_intent"] = True
    if not out.get("split_intent") and base.get("split_intent"):
        out["split_intent"] = True

    if (
        out.get("season") is None
        and out.get("start_season") is None
        and out.get("end_season") is None
    ):
        if base.get("season") is not None:
            out["season"] = base["season"]
        else:
            out["start_season"] = base.get("start_season")
            out["end_season"] = base.get("end_season")

    return _finalize_route(out)


def run(
    query: str,
    pretty: bool = True,
    export_csv_path: str | None = None,
    export_txt_path: str | None = None,
    export_json_path: str | None = None,
) -> None:
    from nbatools.query_service import execute_natural_query

    qr = execute_natural_query(query)

    render_query_result(
        qr,
        query,
        pretty=pretty,
        export_csv_path=export_csv_path,
        export_txt_path=export_txt_path,
        export_json_path=export_json_path,
    )
