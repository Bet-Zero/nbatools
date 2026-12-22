from __future__ import annotations

from pathlib import Path

import pandas as pd

from nbatools.data.action_state import add_event_points, clutch_mask, filter_clutch_events
from nbatools.data.events import (
    load_play_by_play_events_for_seasons,
    select_trusted_play_by_play_events,
)
from nbatools.data.schemas import (
    CLUTCH_SCORE_MARGIN_MAX,
    CLUTCH_SOURCE,
    CLUTCH_TIME_REMAINING_START,
    PLAYER_GAME_CLUTCH_REQUIRED_COLUMNS,
    TEAM_GAME_CLUTCH_REQUIRED_COLUMNS,
    normalize_season_type,
)
from nbatools.pipeline.validate_raw import (
    validate_player_game_clutch_stats_df,
    validate_team_game_clutch_stats_df,
)

# Existing pipeline imports also expose the shared timeline helpers.
__all__ = [
    "add_event_points",
    "clutch_mask",
    "filter_clutch_events",
    "build_clutch_stats_for_season",
    "derive_player_game_clutch_stats",
    "derive_team_game_clutch_stats",
    "run",
]


def _summaries(clutch, by_player):
    """Credit each eligible action once. Never subtract clocks from different periods."""
    columns = (
        PLAYER_GAME_CLUTCH_REQUIRED_COLUMNS if by_player else TEAM_GAME_CLUTCH_REQUIRED_COLUMNS
    )
    keys = ["season", "season_type", "game_id", "team_id"]
    labels = ["team_abbr"]
    if by_player:
        keys.append("player_id")
        labels.append("player_name")
    for key in keys[3:]:
        clutch = clutch[pd.to_numeric(clutch[key], errors="raise").fillna(0).gt(0)]
    if clutch.empty:
        return pd.DataFrame(columns=columns)
    # Names are display labels, never extra grouping identities.
    clocks = clutch.groupby([*keys, "period"]).clock_seconds_remaining
    spans = (clocks.max() - clocks.min()).groupby(level=keys).sum()
    grouped = clutch.groupby(keys).agg(
        clutch_events=("action_number", "size"),
        pts=("pts", "sum"),
        **{label: (label, "first") for label in labels},
    )
    grouped["clutch_seconds"] = spans
    grouped["clutch_window"] = 1
    grouped["clutch_time_remaining_start"] = CLUTCH_TIME_REMAINING_START
    grouped["clutch_score_margin_max"] = CLUTCH_SCORE_MARGIN_MAX
    grouped["clutch_source"] = CLUTCH_SOURCE
    grouped["clutch_source_trusted"] = 1
    grouped["clutch_validation_reason"] = ""
    validate = (
        validate_player_game_clutch_stats_df if by_player else validate_team_game_clutch_stats_df
    )
    return validate(grouped.reset_index()[columns])


def derive_player_game_clutch_stats(events: pd.DataFrame) -> pd.DataFrame:
    return _summaries(filter_clutch_events(events), True)


def derive_team_game_clutch_stats(events: pd.DataFrame) -> pd.DataFrame:
    return _summaries(filter_clutch_events(events), False)


def build_clutch_stats_for_season(
    season: str, season_type: str
) -> tuple[pd.DataFrame, pd.DataFrame]:
    events = load_play_by_play_events_for_seasons([season], season_type)
    trusted_events, failures = select_trusted_play_by_play_events(events)
    if trusted_events.empty:
        reason = "; ".join(failures) if failures else "trusted play-by-play coverage is missing"
        raise ValueError(f"Cannot derive clutch stats: {reason}")
    eligible = filter_clutch_events(trusted_events)
    return _summaries(eligible, True), _summaries(eligible, False)


def run(season: str, season_type: str) -> None:
    safe = normalize_season_type(season_type)
    player_out_dir = Path("data/processed/player_game_clutch_stats")
    team_out_dir = Path("data/processed/team_game_clutch_stats")
    player_out_dir.mkdir(parents=True, exist_ok=True)
    team_out_dir.mkdir(parents=True, exist_ok=True)

    player_df, team_df = build_clutch_stats_for_season(season, season_type)
    player_path = player_out_dir / f"{season}_{safe}.csv"
    team_path = team_out_dir / f"{season}_{safe}.csv"
    player_df.to_csv(player_path, index=False)
    team_df.to_csv(team_path, index=False)

    print(f"Saved {player_path}")
    print(f"Player rows: {len(player_df)}")
    print(f"Saved {team_path}")
    print(f"Team rows: {len(team_df)}")
