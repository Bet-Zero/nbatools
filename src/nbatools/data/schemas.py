"""Column requirements, source labels and season file naming."""

from __future__ import annotations

CLUTCH_TIME_REMAINING_START = 300
CLUTCH_SCORE_MARGIN_MAX = 5
CLUTCH_WINDOW_LABEL = "clutch:last_5m_score_within_5_before_action"
CLUTCH_SOURCE = "play_by_play_events.pre_action.v2"
OVERTIME_TEAM_MINUTES_THRESHOLD = 250.0
_COVERAGE_DETAIL_KEY_LIMIT = 25

PLAYER_GAME_STARTER_ROLE_REQUIRED_COLUMNS = [
    "game_id",
    "season",
    "season_type",
    "team_id",
    "player_id",
    "starter_position_raw",
    "starter_flag",
    "role_source",
    "role_source_trusted",
    "starter_count_for_team_game",
    "role_validation_reason",
]

PLAYER_GAME_STARTER_ROLE_OPTIONAL_COLUMNS = [
    "team_abbr",
    "player_name",
]

TEAM_PLAYER_ON_OFF_REQUIRED_COLUMNS = [
    "season",
    "season_type",
    "team_id",
    "team_abbr",
    "team_name",
    "player_id",
    "player_name",
    "presence_state",
    "court_status_raw",
    "gp",
    "minutes",
    "plus_minus",
    "off_rating",
    "def_rating",
    "net_rating",
    "source_endpoint",
    "source_pull_date",
    "source_schema_version",
    "coverage_trusted",
    "coverage_validation_reason",
]

LEAGUE_LINEUP_VIZ_REQUIRED_COLUMNS = [
    "season",
    "season_type",
    "team_id",
    "team_abbr",
    "unit_size",
    "lineup_id",
    "lineup_name",
    "player_ids",
    "player_names",
    "minute_minimum",
    "minutes",
    "off_rating",
    "def_rating",
    "net_rating",
    "pace",
    "ts_pct",
    "source_endpoint",
    "source_pull_date",
    "source_schema_version",
    "coverage_trusted",
    "coverage_validation_reason",
]

PLAY_BY_PLAY_EVENT_REQUIRED_COLUMNS = [
    "season",
    "season_type",
    "game_id",
    "action_number",
    "period",
    "clock",
    "clock_seconds_remaining",
    "team_id",
    "team_abbr",
    "player_id",
    "player_name",
    "action_type",
    "sub_type",
    "description",
    "score_home",
    "score_away",
    "pbp_source",
    "pbp_source_trusted",
    "pbp_validation_reason",
]

PLAYER_GAME_CLUTCH_REQUIRED_COLUMNS = [
    "season",
    "season_type",
    "game_id",
    "team_id",
    "team_abbr",
    "player_id",
    "player_name",
    "clutch_window",
    "clutch_time_remaining_start",
    "clutch_score_margin_max",
    "clutch_events",
    "clutch_seconds",
    "pts",
    "clutch_source",
    "clutch_source_trusted",
    "clutch_validation_reason",
]

TEAM_GAME_CLUTCH_REQUIRED_COLUMNS = [
    "season",
    "season_type",
    "game_id",
    "team_id",
    "team_abbr",
    "clutch_window",
    "clutch_time_remaining_start",
    "clutch_score_margin_max",
    "clutch_events",
    "clutch_seconds",
    "pts",
    "clutch_source",
    "clutch_source_trusted",
    "clutch_validation_reason",
]

PLAYER_GAME_PERIOD_REQUIRED_COLUMNS = [
    "game_id",
    "season",
    "season_type",
    "game_date",
    "period_family",
    "period_value",
    "source_start_period",
    "source_end_period",
    "team_id",
    "team_abbr",
    "team_name",
    "opponent_team_id",
    "opponent_team_abbr",
    "opponent_team_name",
    "is_home",
    "is_away",
    "wl",
    "player_id",
    "player_name",
    "minutes",
    "pts",
    "fgm",
    "fga",
    "fg3m",
    "fg3a",
    "ftm",
    "fta",
    "oreb",
    "dreb",
    "reb",
    "ast",
    "stl",
    "blk",
    "tov",
    "pf",
    "plus_minus",
    "usg_pct",
    "ast_pct",
    "reb_pct",
    "tov_pct",
]

PLAYER_GAME_PERIOD_OPTIONAL_COLUMNS = [
    "fg_pct",
    "fg3_pct",
    "ft_pct",
    "efg_pct",
    "ts_pct",
    "comment",
]

TEAM_GAME_PERIOD_REQUIRED_COLUMNS = [
    "game_id",
    "season",
    "season_type",
    "game_date",
    "period_family",
    "period_value",
    "source_start_period",
    "source_end_period",
    "team_id",
    "team_abbr",
    "team_name",
    "opponent_team_id",
    "opponent_team_abbr",
    "opponent_team_name",
    "is_home",
    "is_away",
    "wl",
    "minutes",
    "pts",
    "fgm",
    "fga",
    "fg3m",
    "fg3a",
    "ftm",
    "fta",
    "oreb",
    "dreb",
    "reb",
    "ast",
    "stl",
    "blk",
    "tov",
    "pf",
    "plus_minus",
]

TEAM_GAME_PERIOD_OPTIONAL_COLUMNS = [
    "fg_pct",
    "fg3_pct",
    "ft_pct",
    "efg_pct",
    "ts_pct",
]

SCHEDULE_CONTEXT_REQUIRED_COLUMNS = [
    "game_id",
    "season",
    "season_type",
    "game_date",
    "team_id",
    "team_abbr",
    "team_name",
    "opponent_team_id",
    "opponent_team_abbr",
    "opponent_team_name",
    "is_home",
    "is_away",
    "rest_days",
    "opponent_rest_days",
    "back_to_back",
    "rest_advantage",
    "score_margin",
    "one_possession",
    "nationally_televised",
    "national_tv_source",
    "national_tv_source_trusted",
    "schedule_context_source",
    "schedule_context_source_trusted",
]

TEAM_CONFERENCE_MEMBERSHIP_REQUIRED_COLUMNS = [
    "season",
    "team_abbr",
    "team_id",
    "conference",
    "division",
    "source",
    "coverage_trusted",
]

NBA_DIVISIONS = {
    "Atlantic",
    "Central",
    "Southeast",
    "Northwest",
    "Pacific",
    "Southwest",
}
# Midwest existed through 2003-04, before the six-division alignment. Membership
# rows may carry it; division coverage checks use the current six.
HISTORICAL_NBA_DIVISIONS = NBA_DIVISIONS | {"Midwest"}

PERIOD_DESCRIPTOR_LOOKUP = {
    ("quarter", "1"): (1, 1),
    ("quarter", "2"): (2, 2),
    ("quarter", "3"): (3, 3),
    ("quarter", "4"): (4, 4),
    ("half", "first"): (1, 2),
    ("half", "second"): (3, 4),
    ("overtime", "ot"): (5, 14),
}


def normalize_season_type(season_type: str) -> str:
    """'Regular Season' -> 'regular_season'"""
    return season_type.lower().replace(" ", "_")


# Team and opponent fields available to join onto each player-game row.
OPPONENT_STAT_BASES = (
    "fgm",
    "fga",
    "fg3m",
    "fg3a",
    "ftm",
    "fta",
    "oreb",
    "dreb",
    "reb",
    "ast",
    "stl",
    "blk",
    "tov",
)
PLAYER_GAME_CONTEXT_BASES = ("pts", *OPPONENT_STAT_BASES)
PLAYER_GAME_CONTEXT_STATS = {
    f"{side}_{base}": f"{side}_{base}"
    for side in ("team", "opponent")
    for base in PLAYER_GAME_CONTEXT_BASES
}
