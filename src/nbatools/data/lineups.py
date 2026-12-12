"""League lineups and team player on/off source tables."""

from __future__ import annotations

import unicodedata

import pandas as pd

from nbatools.data.data_source import data_read_csv, data_source_cache_key
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.game_logs import (
    _combine_cached_frames,
    _require_season_files,
    _season_frame_cache_key,
)
from nbatools.data.schemas import (
    LEAGUE_LINEUP_VIZ_REQUIRED_COLUMNS,
    TEAM_PLAYER_ON_OFF_REQUIRED_COLUMNS,
    normalize_season_type,
)


def _empty_team_player_on_off_summary_df() -> pd.DataFrame:
    return pd.DataFrame(columns=TEAM_PLAYER_ON_OFF_REQUIRED_COLUMNS)


def _load_team_player_on_off_summary_cached(
    season: str, season_type: str, data_root: str
) -> pd.DataFrame:
    def load() -> pd.DataFrame:
        safe = normalize_season_type(season_type)
        path = f"data/raw/team_player_on_off_summary/{season}_{safe}.csv"
        df = data_read_csv(path)
        missing = [col for col in TEAM_PLAYER_ON_OFF_REQUIRED_COLUMNS if col not in df.columns]
        if missing:
            raise ValueError(f"team_player_on_off_summary missing required columns: {missing}")
        if df.duplicated(
            subset=["season", "season_type", "team_id", "player_id", "presence_state"]
        ).any():
            raise ValueError(
                "Duplicate (season, season_type, team_id, player_id, presence_state) "
                "in team_player_on_off_summary"
            )

        df["presence_state"] = df["presence_state"].fillna("").astype(str).str.lower()
        if not df["presence_state"].isin(["on", "off"]).all():
            raise ValueError("team_player_on_off_summary presence_state must be on/off")

        numeric_cols = [
            "team_id",
            "player_id",
            "gp",
            "minutes",
            "plus_minus",
            "off_rating",
            "def_rating",
            "net_rating",
            "coverage_trusted",
        ]
        for col in numeric_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        if not df["coverage_trusted"].dropna().isin([0, 1]).all():
            raise ValueError("team_player_on_off_summary coverage_trusted must be 0/1")

        return df

    return FRAME_CACHE.get_or_load(
        _season_frame_cache_key("team_player_on_off_summary", data_root, season_type, season),
        load,
    )


def load_team_player_on_off_summary_for_seasons(
    seasons: list[str], season_type: str
) -> pd.DataFrame:
    """Load validated team/player on-off summary rows for the given seasons."""
    data_root = data_source_cache_key()
    _require_season_files(
        seasons,
        season_type,
        directory="data/raw/team_player_on_off_summary",
        dataset="team_player_on_off_summary",
    )
    frames = [
        _load_team_player_on_off_summary_cached(season, season_type, data_root)
        for season in seasons
    ]
    return _combine_cached_frames(frames, empty_factory=_empty_team_player_on_off_summary_df)


def _empty_league_lineup_viz_df() -> pd.DataFrame:
    return pd.DataFrame(columns=LEAGUE_LINEUP_VIZ_REQUIRED_COLUMNS)


def _split_pipe_values(value: object) -> list[str]:
    return [part.strip() for part in str(value or "").split("|") if part.strip()]


def _normalize_lineup_member(value: object) -> str:
    text = " ".join(str(value or "").strip().lower().split())
    return "".join(
        char for char in unicodedata.normalize("NFKD", text) if not unicodedata.combining(char)
    )


def _load_league_lineup_viz_cached(season: str, season_type: str, data_root: str) -> pd.DataFrame:
    def load() -> pd.DataFrame:
        safe = normalize_season_type(season_type)
        path = f"data/raw/league_lineup_viz/{season}_{safe}.csv"
        df = data_read_csv(path)
        missing = [col for col in LEAGUE_LINEUP_VIZ_REQUIRED_COLUMNS if col not in df.columns]
        if missing:
            raise ValueError(f"league_lineup_viz missing required columns: {missing}")
        if df.duplicated(
            subset=["season", "season_type", "team_id", "unit_size", "lineup_id", "minute_minimum"]
        ).any():
            raise ValueError(
                "Duplicate (season, season_type, team_id, unit_size, lineup_id, "
                "minute_minimum) in league_lineup_viz"
            )

        numeric_cols = [
            "team_id",
            "unit_size",
            "minute_minimum",
            "minutes",
            "off_rating",
            "def_rating",
            "net_rating",
            "pace",
            "ts_pct",
            "coverage_trusted",
        ]
        for col in numeric_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        if not df["coverage_trusted"].dropna().isin([0, 1]).all():
            raise ValueError("league_lineup_viz coverage_trusted must be 0/1")

        id_counts = df["player_ids"].map(lambda value: len(_split_pipe_values(value)))
        name_counts = df["player_names"].map(lambda value: len(_split_pipe_values(value)))
        expected_trusted = (
            id_counts.eq(df["unit_size"]) & (name_counts.eq(0) | name_counts.eq(df["unit_size"]))
        ).astype(int)
        if not df["coverage_trusted"].eq(expected_trusted).all():
            raise ValueError("league_lineup_viz coverage_trusted mismatch")

        trusted = df["coverage_trusted"].eq(1)
        if (
            not df.loc[trusted, "coverage_validation_reason"]
            .astype("string")
            .fillna("")
            .eq("")
            .all()
        ):
            raise ValueError("Trusted lineup rows must have blank coverage_validation_reason")
        if (
            not df.loc[~trusted, "coverage_validation_reason"]
            .astype("string")
            .fillna("")
            .ne("")
            .all()
        ):
            raise ValueError("Untrusted lineup rows must explain coverage_validation_reason")

        return df

    return FRAME_CACHE.get_or_load(
        _season_frame_cache_key("league_lineup_viz", data_root, season_type, season),
        load,
    )


def load_league_lineup_viz_for_seasons(seasons: list[str], season_type: str) -> pd.DataFrame:
    """Load validated lineup-unit rows for the given seasons."""
    data_root = data_source_cache_key()
    _require_season_files(
        seasons,
        season_type,
        directory="data/raw/league_lineup_viz",
        dataset="league_lineup_viz",
    )
    frames = [_load_league_lineup_viz_cached(season, season_type, data_root) for season in seasons]
    return _combine_cached_frames(frames, empty_factory=_empty_league_lineup_viz_df)


def select_trusted_league_lineup_viz_rows(
    df: pd.DataFrame,
    *,
    unit_size: int | None = None,
    minute_minimum: int | None = None,
    lineup_members: list[str] | None = None,
    limit: int | None = None,
    sort_by: str = "net_rating",
) -> tuple[pd.DataFrame, list[str]]:
    """Return trusted lineup-viz rows plus coverage failures for the requested slice."""
    work = df.copy()

    if unit_size is not None:
        work = work[work["unit_size"].eq(int(unit_size))]
    if minute_minimum is not None:
        work = work[work["minute_minimum"].eq(int(minute_minimum))]

    if lineup_members:
        target_ids = {
            str(member).strip() for member in lineup_members if str(member).strip().isdigit()
        }
        target_names = {
            _normalize_lineup_member(member)
            for member in lineup_members
            if not str(member).strip().isdigit()
        }

        def has_members(row: pd.Series) -> bool:
            row_ids = set(_split_pipe_values(row.get("player_ids")))
            row_names = {
                _normalize_lineup_member(name)
                for name in _split_pipe_values(row.get("player_names"))
            }
            return target_ids.issubset(row_ids) and target_names.issubset(row_names)

        work = work[work.apply(has_members, axis=1)]

    coverage_failures = sorted(
        {
            reason
            for reason in work.loc[~work["coverage_trusted"].eq(1), "coverage_validation_reason"]
            .fillna("")
            .astype(str)
            .str.strip()
            if reason
        }
    )

    trusted = work[work["coverage_trusted"].eq(1)].copy()
    if sort_by in trusted.columns:
        trusted = trusted.sort_values(sort_by, ascending=False)
    if limit is not None:
        trusted = trusted.head(int(limit))

    return trusted.reset_index(drop=True), coverage_failures
