"""Read team and player rows for individual periods."""

from __future__ import annotations

import pandas as pd

from nbatools.data.data_source import data_read_csv, data_source_cache_key
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.game_logs import (
    _combine_cached_frames,
    _require_season_files,
    _season_frame_cache_key,
)
from nbatools.data.schemas import (
    PERIOD_DESCRIPTOR_LOOKUP,
    PLAYER_GAME_PERIOD_OPTIONAL_COLUMNS,
    PLAYER_GAME_PERIOD_REQUIRED_COLUMNS,
    TEAM_GAME_PERIOD_OPTIONAL_COLUMNS,
    TEAM_GAME_PERIOD_REQUIRED_COLUMNS,
    normalize_season_type,
)
from nbatools.statistics.shooting import add_advanced_pct_columns


def _empty_player_game_period_df() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            *PLAYER_GAME_PERIOD_REQUIRED_COLUMNS,
            *PLAYER_GAME_PERIOD_OPTIONAL_COLUMNS,
        ]
    )


def _load_player_game_period_stats_cached(
    season: str, season_type: str, data_root: str
) -> pd.DataFrame:
    def load() -> pd.DataFrame:
        safe = normalize_season_type(season_type)
        path = f"data/raw/player_game_period_stats/{season}_{safe}.csv"
        from nbatools.data.development_data import selected_snapshot

        snapshot = selected_snapshot()
        df = (
            snapshot.read_player_period_frame(path) if snapshot is not None else data_read_csv(path)
        )
        missing = [col for col in PLAYER_GAME_PERIOD_REQUIRED_COLUMNS if col not in df.columns]
        if missing:
            raise ValueError(f"player_game_period_stats missing required columns: {missing}")
        if df.duplicated(subset=["game_id", "player_id", "period_family", "period_value"]).any():
            raise ValueError(
                "Duplicate (game_id, player_id, period_family, period_value) "
                "in player_game_period_stats"
            )

        numeric_cols = [
            "game_id",
            "team_id",
            "opponent_team_id",
            "player_id",
            "source_start_period",
            "source_end_period",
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
        for col in numeric_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        period_keys = list(
            zip(
                df["period_family"].fillna("").astype(str).str.lower(),
                df["period_value"].fillna("").astype(str).str.lower(),
            )
        )
        if not all(key in PERIOD_DESCRIPTOR_LOOKUP for key in period_keys):
            raise ValueError(
                "player_game_period_stats has unsupported period_family/period_value rows"
            )
        expected_windows = pd.Series(period_keys).map(PERIOD_DESCRIPTOR_LOOKUP)
        expected_start = expected_windows.map(lambda pair: pair[0])
        expected_end = expected_windows.map(lambda pair: pair[1])
        if not df["source_start_period"].eq(expected_start).all():
            raise ValueError("player_game_period_stats source_start_period mismatch")
        if not df["source_end_period"].eq(expected_end).all():
            raise ValueError("player_game_period_stats source_end_period mismatch")

        return add_advanced_pct_columns(df, zero_attempts=None)

    from nbatools.data.development_data import selected_snapshot

    if selected_snapshot() is not None:
        # Reverify pinned bytes and qualification on every development request;
        # cached frames must never conceal corruption after a previous read.
        return load()
    return FRAME_CACHE.get_or_load(
        _season_frame_cache_key("player_game_period_stats", data_root, season_type, season),
        load,
    )


def load_player_game_period_stats_for_seasons(seasons: list[str], season_type: str) -> pd.DataFrame:
    from nbatools.data.development_data import selected_snapshot

    data_root = data_source_cache_key()
    if selected_snapshot() is None:
        _require_season_files(
            seasons,
            season_type,
            directory="data/raw/player_game_period_stats",
            dataset="player_game_period_stats",
        )
    frames = [
        _load_player_game_period_stats_cached(season, season_type, data_root) for season in seasons
    ]
    return _combine_cached_frames(frames, empty_factory=_empty_player_game_period_df)


def _empty_team_game_period_df() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            *TEAM_GAME_PERIOD_REQUIRED_COLUMNS,
            *TEAM_GAME_PERIOD_OPTIONAL_COLUMNS,
        ]
    )


def _load_team_game_period_stats_cached(
    season: str, season_type: str, data_root: str
) -> pd.DataFrame:
    def load() -> pd.DataFrame:
        safe = normalize_season_type(season_type)
        path = f"data/raw/team_game_period_stats/{season}_{safe}.csv"
        df = data_read_csv(path)
        missing = [col for col in TEAM_GAME_PERIOD_REQUIRED_COLUMNS if col not in df.columns]
        if missing:
            raise ValueError(f"team_game_period_stats missing required columns: {missing}")
        if df.duplicated(subset=["game_id", "team_id", "period_family", "period_value"]).any():
            raise ValueError(
                "Duplicate (game_id, team_id, period_family, period_value) "
                "in team_game_period_stats"
            )

        numeric_cols = [
            "game_id",
            "team_id",
            "opponent_team_id",
            "source_start_period",
            "source_end_period",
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
        for col in numeric_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        period_keys = list(
            zip(
                df["period_family"].fillna("").astype(str).str.lower(),
                df["period_value"].fillna("").astype(str).str.lower(),
            )
        )
        if not all(key in PERIOD_DESCRIPTOR_LOOKUP for key in period_keys):
            raise ValueError(
                "team_game_period_stats has unsupported period_family/period_value rows"
            )
        expected_windows = pd.Series(period_keys).map(PERIOD_DESCRIPTOR_LOOKUP)
        expected_start = expected_windows.map(lambda pair: pair[0])
        expected_end = expected_windows.map(lambda pair: pair[1])
        if not df["source_start_period"].eq(expected_start).all():
            raise ValueError("team_game_period_stats source_start_period mismatch")
        if not df["source_end_period"].eq(expected_end).all():
            raise ValueError("team_game_period_stats source_end_period mismatch")

        return add_advanced_pct_columns(df, zero_attempts=None)

    return FRAME_CACHE.get_or_load(
        _season_frame_cache_key("team_game_period_stats", data_root, season_type, season),
        load,
    )


def load_team_game_period_stats_for_seasons(seasons: list[str], season_type: str) -> pd.DataFrame:
    data_root = data_source_cache_key()
    _require_season_files(
        seasons,
        season_type,
        directory="data/raw/team_game_period_stats",
        dataset="team_game_period_stats",
    )
    frames = [
        _load_team_game_period_stats_cached(season, season_type, data_root) for season in seasons
    ]
    return _combine_cached_frames(frames, empty_factory=_empty_team_game_period_df)
