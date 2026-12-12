"""Match clutch stats to trusted play-by-play coverage."""

from __future__ import annotations

from collections.abc import Callable

import pandas as pd

from nbatools.data.coverage import (
    _coverage_key_tuples,
    _coverage_key_value,
    exact_coverage_failure,
)
from nbatools.data.data_source import data_read_csv, data_source_cache_key
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.events import (
    _empty_play_by_play_events_df,
    load_play_by_play_events_for_seasons,
)
from nbatools.data.game_logs import (
    _combine_cached_frames,
    _require_season_files,
    _season_frame_cache_key,
)
from nbatools.data.schemas import (
    CLUTCH_SCORE_MARGIN_MAX,
    CLUTCH_TIME_REMAINING_START,
    CLUTCH_WINDOW_LABEL,
    PLAYER_GAME_CLUTCH_REQUIRED_COLUMNS,
    TEAM_GAME_CLUTCH_REQUIRED_COLUMNS,
    normalize_season_type,
)


def _empty_player_game_clutch_stats_df() -> pd.DataFrame:
    return pd.DataFrame(columns=PLAYER_GAME_CLUTCH_REQUIRED_COLUMNS)


def _empty_team_game_clutch_stats_df() -> pd.DataFrame:
    return pd.DataFrame(columns=TEAM_GAME_CLUTCH_REQUIRED_COLUMNS)


def _load_clutch_stats_files(
    *,
    season: str,
    season_type: str,
    dataset: str,
    required_columns: list[str],
    key_columns: list[str],
) -> pd.DataFrame:
    safe = normalize_season_type(season_type)
    path = f"data/processed/{dataset}/{season}_{safe}.csv"
    df = data_read_csv(path, dtype={"game_id": str})
    missing = [col for col in required_columns if col not in df.columns]
    if missing:
        raise ValueError(f"{dataset} missing required columns: {missing}")
    if df.duplicated(subset=key_columns).any():
        raise ValueError(f"Duplicate {tuple(key_columns)} in {dataset}")

    numeric_cols = [
        "team_id",
        "clutch_window",
        "clutch_time_remaining_start",
        "clutch_score_margin_max",
        "clutch_events",
        "clutch_seconds",
        "pts",
        "clutch_source_trusted",
    ]
    if "player_id" in df.columns:
        numeric_cols.append("player_id")
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    if not df["clutch_source_trusted"].dropna().isin([0, 1]).all():
        raise ValueError(f"{dataset} clutch_source_trusted must be 0/1")
    trusted = df["clutch_source_trusted"].eq(1)
    if not df.loc[trusted, "clutch_validation_reason"].astype("string").fillna("").eq("").all():
        raise ValueError(f"Trusted {dataset} rows must have blank clutch_validation_reason")
    if not df.loc[~trusted, "clutch_validation_reason"].astype("string").fillna("").ne("").all():
        raise ValueError(f"Untrusted {dataset} rows must explain clutch_validation_reason")

    return df


def _load_player_game_clutch_stats_cached(
    season: str, season_type: str, data_root: str
) -> pd.DataFrame:
    return FRAME_CACHE.get_or_load(
        _season_frame_cache_key("player_game_clutch_stats", data_root, season_type, season),
        lambda: _load_clutch_stats_files(
            season=season,
            season_type=season_type,
            dataset="player_game_clutch_stats",
            required_columns=PLAYER_GAME_CLUTCH_REQUIRED_COLUMNS,
            key_columns=["season", "season_type", "game_id", "team_id", "player_id"],
        ),
    )


def load_player_game_clutch_stats_for_seasons(seasons: list[str], season_type: str) -> pd.DataFrame:
    """Load validated player-game clutch stats for the given seasons."""
    data_root = data_source_cache_key()
    _require_season_files(
        seasons,
        season_type,
        directory="data/processed/player_game_clutch_stats",
        dataset="player_game_clutch_stats",
    )
    frames = [
        _load_player_game_clutch_stats_cached(season, season_type, data_root) for season in seasons
    ]
    return _combine_cached_frames(frames, empty_factory=_empty_player_game_clutch_stats_df)


def _load_team_game_clutch_stats_cached(
    season: str, season_type: str, data_root: str
) -> pd.DataFrame:
    return FRAME_CACHE.get_or_load(
        _season_frame_cache_key("team_game_clutch_stats", data_root, season_type, season),
        lambda: _load_clutch_stats_files(
            season=season,
            season_type=season_type,
            dataset="team_game_clutch_stats",
            required_columns=TEAM_GAME_CLUTCH_REQUIRED_COLUMNS,
            key_columns=["season", "season_type", "game_id", "team_id"],
        ),
    )


def load_team_game_clutch_stats_for_seasons(seasons: list[str], season_type: str) -> pd.DataFrame:
    """Load validated team-game clutch stats for the given seasons."""
    data_root = data_source_cache_key()
    _require_season_files(
        seasons,
        season_type,
        directory="data/processed/team_game_clutch_stats",
        dataset="team_game_clutch_stats",
    )
    frames = [
        _load_team_game_clutch_stats_cached(season, season_type, data_root) for season in seasons
    ]
    return _combine_cached_frames(frames, empty_factory=_empty_team_game_clutch_stats_df)


def build_clutch_filter_coverage_note(reason: str | None = None) -> str:
    detail = f" ({reason})" if reason else ""
    return (
        "clutch filter is not supported with current data; try removing this filter "
        f"or asking for standard game-log stats{detail}."
    )


def _normalize_game_key_columns(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    if "game_id" in out.columns:
        out["game_id"] = out["game_id"].astype(str)
    for col in ("team_id", "player_id"):
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce").astype("Int64")
    return out


def _filter_clutch_rows_to_base(
    clutch: pd.DataFrame, base: pd.DataFrame, key_columns: list[str]
) -> pd.DataFrame:
    if clutch.empty or base.empty:
        return clutch.iloc[0:0].copy()

    clutch = _normalize_game_key_columns(clutch)
    base_keys = _normalize_game_key_columns(base)[key_columns].drop_duplicates()
    return clutch.merge(base_keys, on=key_columns, how="inner")


def _trusted_play_by_play_for_base(
    base: pd.DataFrame,
    seasons: list[str],
    season_type: str,
) -> tuple[pd.DataFrame, str | None]:
    requested_games = _normalize_game_key_columns(base[["game_id"]]).drop_duplicates()
    if requested_games.empty:
        return _empty_play_by_play_events_df(), None
    try:
        events = load_play_by_play_events_for_seasons(seasons, season_type)
    except FileNotFoundError:
        return _empty_play_by_play_events_df(), build_clutch_filter_coverage_note(
            "missing play_by_play_events dataset"
        )

    events = _normalize_game_key_columns(events)
    coverage_failure = exact_coverage_failure(
        requested_games,
        events,
        dataset="play_by_play_events",
        key_columns=["game_id"],
        trust_column="pbp_source_trusted",
        reason_column="pbp_validation_reason",
    )
    if coverage_failure:
        return _empty_play_by_play_events_df(), build_clutch_filter_coverage_note(coverage_failure)

    requested_ids = set(requested_games["game_id"].astype(str))
    trusted = events[
        events["game_id"].astype(str).isin(requested_ids)
        & pd.to_numeric(events["pbp_source_trusted"], errors="coerce").eq(1)
    ].copy()
    return trusted.reset_index(drop=True), None


def _expected_clutch_keys_from_events(
    events: pd.DataFrame,
    base: pd.DataFrame,
    key_columns: list[str],
) -> pd.DataFrame:
    if events.empty or base.empty:
        return pd.DataFrame(columns=key_columns)

    work = _normalize_game_key_columns(events)
    score_margin = (
        pd.to_numeric(work["score_home"], errors="coerce")
        - pd.to_numeric(work["score_away"], errors="coerce")
    ).abs()
    clutch = work.loc[
        pd.to_numeric(work["period"], errors="coerce").ge(4)
        & pd.to_numeric(work["clock_seconds_remaining"], errors="coerce").le(
            CLUTCH_TIME_REMAINING_START
        )
        & score_margin.le(CLUTCH_SCORE_MARGIN_MAX)
    ].copy()
    base_keys = _normalize_game_key_columns(base[key_columns]).drop_duplicates()
    return clutch.merge(base_keys, on=key_columns, how="inner")[key_columns].drop_duplicates()


def _select_clutch_stats_for_base(
    base: pd.DataFrame,
    seasons: list[str],
    season_type: str,
    *,
    dataset: str,
    key_columns: list[str],
    loader: Callable[[list[str], str], pd.DataFrame],
) -> tuple[pd.DataFrame, str | None]:
    events, pbp_note = _trusted_play_by_play_for_base(base, seasons, season_type)
    if pbp_note:
        return pd.DataFrame(), pbp_note

    expected = _expected_clutch_keys_from_events(events, base, key_columns)
    if expected.empty:
        return pd.DataFrame(), None

    try:
        clutch = loader(seasons, season_type)
    except FileNotFoundError:
        return pd.DataFrame(), build_clutch_filter_coverage_note(f"missing {dataset} dataset")

    scoped = _filter_clutch_rows_to_base(clutch, base, key_columns)
    correct_window = (
        pd.to_numeric(scoped["clutch_window"], errors="coerce").eq(1)
        & pd.to_numeric(scoped["clutch_time_remaining_start"], errors="coerce").eq(
            CLUTCH_TIME_REMAINING_START
        )
        & pd.to_numeric(scoped["clutch_score_margin_max"], errors="coerce").eq(
            CLUTCH_SCORE_MARGIN_MAX
        )
    )
    window_rows = scoped.loc[correct_window].copy()
    coverage_failure = exact_coverage_failure(
        expected,
        window_rows,
        dataset=dataset,
        key_columns=key_columns,
        window=CLUTCH_WINDOW_LABEL,
        trust_column="clutch_source_trusted",
        reason_column="clutch_validation_reason",
    )
    if coverage_failure:
        return pd.DataFrame(), build_clutch_filter_coverage_note(coverage_failure)

    expected_tuples = set(_coverage_key_tuples(expected, key_columns))
    normalized = window_rows[key_columns].apply(lambda column: column.map(_coverage_key_value))
    selected_mask = normalized.apply(tuple, axis=1).isin(expected_tuples)
    trusted_mask = pd.to_numeric(window_rows["clutch_source_trusted"], errors="coerce").eq(1)
    return window_rows.loc[selected_mask & trusted_mask].reset_index(drop=True), None


def select_player_clutch_stats_for_base(
    base: pd.DataFrame, seasons: list[str], season_type: str
) -> tuple[pd.DataFrame, str | None]:
    return _select_clutch_stats_for_base(
        base,
        seasons,
        season_type,
        dataset="player_game_clutch_stats",
        key_columns=["season", "season_type", "game_id", "team_id", "player_id"],
        loader=load_player_game_clutch_stats_for_seasons,
    )


def select_team_clutch_stats_for_base(
    base: pd.DataFrame, seasons: list[str], season_type: str
) -> tuple[pd.DataFrame, str | None]:
    return _select_clutch_stats_for_base(
        base,
        seasons,
        season_type,
        dataset="team_game_clutch_stats",
        key_columns=["season", "season_type", "game_id", "team_id"],
        loader=load_team_game_clutch_stats_for_seasons,
    )


def apply_player_clutch_filter(
    df: pd.DataFrame, seasons: list[str], season_type: str
) -> tuple[pd.DataFrame, str | None]:
    """Replace player game-log rows with trusted player-game clutch rows."""
    key_columns = ["season", "season_type", "game_id", "team_id", "player_id"]
    trusted, coverage_note = select_player_clutch_stats_for_base(df, seasons, season_type)
    if coverage_note:
        return df.copy(), coverage_note
    if trusted.empty:
        return df.iloc[0:0].copy(), None

    base_cols = [
        "game_id",
        "game_date",
        "season",
        "season_type",
        "player_id",
        "player_name",
        "team_id",
        "team_abbr",
        "team_name",
        "opponent_team_id",
        "opponent_team_abbr",
        "opponent_team_name",
        "is_home",
        "is_away",
        "wl",
    ]
    base = _normalize_game_key_columns(df[[c for c in base_cols if c in df.columns]])
    trusted = _normalize_game_key_columns(trusted)
    metrics = trusted[key_columns + ["clutch_events", "clutch_seconds", "pts"]].drop_duplicates(
        key_columns
    )
    out = base.merge(metrics, on=key_columns, how="inner")
    return out.reset_index(drop=True), None


def apply_team_clutch_filter(
    df: pd.DataFrame, seasons: list[str], season_type: str
) -> tuple[pd.DataFrame, str | None]:
    """Replace team game-log rows with trusted team-game clutch rows."""
    key_columns = ["season", "season_type", "game_id", "team_id"]
    trusted, coverage_note = select_team_clutch_stats_for_base(df, seasons, season_type)
    if coverage_note:
        return df.copy(), coverage_note
    if trusted.empty:
        return df.iloc[0:0].copy(), None

    base_cols = [
        "game_id",
        "game_date",
        "season",
        "season_type",
        "team_id",
        "team_abbr",
        "team_name",
        "opponent_team_id",
        "opponent_team_abbr",
        "opponent_team_name",
        "is_home",
        "is_away",
        "wl",
    ]
    base = _normalize_game_key_columns(df[[c for c in base_cols if c in df.columns]])
    trusted = _normalize_game_key_columns(trusted)
    metrics = trusted[key_columns + ["clutch_events", "clutch_seconds", "pts"]].drop_duplicates(
        key_columns
    )
    out = base.merge(metrics, on=key_columns, how="inner")
    return out.reset_index(drop=True), None
