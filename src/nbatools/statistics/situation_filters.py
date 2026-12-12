"""Schedule, venue and starter role data and filtering."""

from __future__ import annotations

import pandas as pd

from nbatools.data.coverage import exact_coverage_failure
from nbatools.data.data_source import data_exists, data_read_csv, data_source_cache_key
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.game_logs import (
    _combine_cached_frames,
    _require_season_files,
    _season_frame_cache_key,
)
from nbatools.data.schemas import (
    PLAYER_GAME_STARTER_ROLE_OPTIONAL_COLUMNS,
    PLAYER_GAME_STARTER_ROLE_REQUIRED_COLUMNS,
    SCHEDULE_CONTEXT_REQUIRED_COLUMNS,
    normalize_season_type,
)


def _empty_schedule_context_features_df() -> pd.DataFrame:
    return pd.DataFrame(columns=SCHEDULE_CONTEXT_REQUIRED_COLUMNS)


def _load_schedule_context_features_cached(
    season: str, season_type: str, data_root: str
) -> pd.DataFrame:
    def load() -> pd.DataFrame:
        safe = normalize_season_type(season_type)
        path = f"data/processed/schedule_context_features/{season}_{safe}.csv"
        df = data_read_csv(path)
        missing = [col for col in SCHEDULE_CONTEXT_REQUIRED_COLUMNS if col not in df.columns]
        if missing:
            raise ValueError(f"schedule_context_features missing required columns: {missing}")
        if df.duplicated(subset=["game_id", "team_id"]).any():
            raise ValueError("Duplicate (game_id, team_id) in schedule_context_features")

        for col in (
            "game_id",
            "team_id",
            "opponent_team_id",
            "is_home",
            "is_away",
            "rest_days",
            "opponent_rest_days",
            "back_to_back",
            "score_margin",
            "one_possession",
            "nationally_televised",
            "national_tv_source_trusted",
            "schedule_context_source_trusted",
        ):
            df[col] = pd.to_numeric(df[col], errors="coerce")

        for flag_col in (
            "back_to_back",
            "one_possession",
            "nationally_televised",
            "national_tv_source_trusted",
            "schedule_context_source_trusted",
        ):
            values = df[flag_col].dropna()
            if not values.isin([0, 1]).all():
                raise ValueError(f"schedule_context_features {flag_col} must be 0/1")

        rest_states = {"advantage", "disadvantage", "even", "unknown"}
        if not df["rest_advantage"].fillna("unknown").isin(rest_states).all():
            raise ValueError("schedule_context_features rest_advantage has unsupported values")

        return df

    return FRAME_CACHE.get_or_load(
        _season_frame_cache_key("schedule_context_features", data_root, season_type, season),
        load,
    )


def load_schedule_context_features_for_seasons(
    seasons: list[str], season_type: str
) -> pd.DataFrame:
    """Load validated team-game schedule-context features for the given seasons."""
    data_root = data_source_cache_key()
    _require_season_files(
        seasons,
        season_type,
        directory="data/processed/schedule_context_features",
        dataset="schedule_context_features",
    )
    frames = [
        _load_schedule_context_features_cached(season, season_type, data_root) for season in seasons
    ]
    return _combine_cached_frames(frames, empty_factory=_empty_schedule_context_features_df)


def build_schedule_context_filter_coverage_notes(
    *,
    back_to_back: bool = False,
    rest_days: str | int | None = None,
    one_possession: bool = False,
    nationally_televised: bool = False,
) -> list[str]:
    notes: list[str] = []
    if back_to_back:
        notes.append(
            "back_to_back filter is not supported with current data; try removing this "
            "filter or asking for games without schedule-context filters."
        )
    if rest_days is not None:
        notes.append(
            "rest filter is not supported with current data; try removing this filter "
            "or asking for games without schedule-context filters."
        )
    if one_possession:
        notes.append(
            "one_possession filter is not supported with current data; try removing this "
            "filter or asking for games without close-game filters."
        )
    if nationally_televised:
        notes.append(
            "national_tv filter is not supported with current data; try removing this "
            "filter or asking for games without national-TV filters."
        )
    return notes


def _drop_schedule_context_helper_columns(df: pd.DataFrame) -> pd.DataFrame:
    helper_cols = [
        col
        for col in df.columns
        if col.startswith("_schedule_context_") or col.startswith("_national_tv_")
    ]
    return df.drop(columns=helper_cols) if helper_cols else df


def apply_schedule_context_filters(
    df: pd.DataFrame,
    seasons: list[str],
    season_type: str,
    *,
    back_to_back: bool = False,
    rest_days: str | int | None = None,
    one_possession: bool = False,
    nationally_televised: bool = False,
) -> tuple[pd.DataFrame, list[str]]:
    requested = any(
        [
            back_to_back,
            rest_days is not None,
            one_possession,
            nationally_televised,
        ]
    )
    if not requested or df.empty:
        return df.copy(), []

    join_cols = ["game_id", "team_id"]
    missing = [col for col in join_cols if col not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns for schedule-context filters: {missing}")

    try:
        features = load_schedule_context_features_for_seasons(seasons, season_type)
    except FileNotFoundError:
        return df.copy(), build_schedule_context_filter_coverage_notes(
            back_to_back=back_to_back,
            rest_days=rest_days,
            one_possession=one_possession,
            nationally_televised=nationally_televised,
        )

    if features.empty:
        return df.copy(), build_schedule_context_filter_coverage_notes(
            back_to_back=back_to_back,
            rest_days=rest_days,
            one_possession=one_possession,
            nationally_televised=nationally_televised,
        )

    feature_cols = [
        "game_id",
        "team_id",
        "rest_days",
        "back_to_back",
        "rest_advantage",
        "one_possession",
        "nationally_televised",
        "national_tv_source_trusted",
        "schedule_context_source_trusted",
    ]
    lookup = features[feature_cols].drop_duplicates(subset=join_cols)
    work = df.merge(
        lookup.rename(
            columns={
                "rest_days": "_schedule_context_rest_days",
                "back_to_back": "_schedule_context_back_to_back",
                "rest_advantage": "_schedule_context_rest_advantage",
                "one_possession": "_schedule_context_one_possession",
                "nationally_televised": "_schedule_context_nationally_televised",
                "national_tv_source_trusted": "_national_tv_source_trusted",
                "schedule_context_source_trusted": "_schedule_context_source_trusted",
            }
        ),
        on=join_cols,
        how="left",
        validate="many_to_one",
    )

    context_trusted = (
        pd.to_numeric(work["_schedule_context_source_trusted"], errors="coerce").fillna(0).eq(1)
    )
    if not context_trusted.all():
        return df.copy(), build_schedule_context_filter_coverage_notes(
            back_to_back=back_to_back,
            rest_days=rest_days,
            one_possession=one_possession,
            nationally_televised=nationally_televised,
        )

    notes: list[str] = []
    filtered = work

    if back_to_back:
        filtered = filtered[
            pd.to_numeric(filtered["_schedule_context_back_to_back"], errors="coerce")
            .fillna(0)
            .eq(1)
        ].copy()

    if rest_days is not None:
        if isinstance(rest_days, str) and rest_days in {"advantage", "disadvantage"}:
            filtered = filtered[
                filtered["_schedule_context_rest_advantage"]
                .fillna("unknown")
                .astype(str)
                .str.lower()
                .eq(rest_days)
            ].copy()
        else:
            requested_rest = int(rest_days)
            filtered = filtered[
                pd.to_numeric(filtered["_schedule_context_rest_days"], errors="coerce").eq(
                    requested_rest
                )
            ].copy()

    if one_possession:
        filtered = filtered[
            pd.to_numeric(filtered["_schedule_context_one_possession"], errors="coerce")
            .fillna(0)
            .eq(1)
        ].copy()

    if nationally_televised:
        national_tv_trusted = (
            pd.to_numeric(work["_national_tv_source_trusted"], errors="coerce").fillna(0).eq(1)
        )
        if national_tv_trusted.all():
            filtered = filtered[
                pd.to_numeric(filtered["_schedule_context_nationally_televised"], errors="coerce")
                .fillna(0)
                .eq(1)
            ].copy()
        else:
            notes.extend(build_schedule_context_filter_coverage_notes(nationally_televised=True))

    return _drop_schedule_context_helper_columns(filtered), notes


def build_role_filter_coverage_note(
    role: str | None = None, *, detail: str | None = None
) -> str | None:
    if role is None:
        return None
    coverage_detail = f" ({detail})" if detail else ""
    return (
        f"role filter ({role}) is not supported with current data; try removing this "
        "filter or asking for player stats without starter/bench role filters"
        f"{coverage_detail}."
    )


def _empty_player_game_starter_roles_df() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            *PLAYER_GAME_STARTER_ROLE_REQUIRED_COLUMNS,
            *PLAYER_GAME_STARTER_ROLE_OPTIONAL_COLUMNS,
        ]
    )


def _load_player_game_starter_roles_cached(
    season: str, season_type: str, data_root: str
) -> pd.DataFrame:
    def load() -> pd.DataFrame:
        safe = normalize_season_type(season_type)
        path = f"data/raw/player_game_starter_roles/{season}_{safe}.csv"
        if not data_exists(path):
            return _empty_player_game_starter_roles_df()

        df = data_read_csv(path)
        missing = [
            col for col in PLAYER_GAME_STARTER_ROLE_REQUIRED_COLUMNS if col not in df.columns
        ]
        if missing:
            raise ValueError(f"player_game_starter_roles missing required columns: {missing}")
        if df.duplicated(subset=["game_id", "player_id"]).any():
            raise ValueError("Duplicate (game_id, player_id) in player_game_starter_roles")

        for col in (
            "game_id",
            "team_id",
            "player_id",
            "starter_flag",
            "role_source_trusted",
            "starter_count_for_team_game",
        ):
            df[col] = pd.to_numeric(df[col], errors="coerce")

        return df

    return FRAME_CACHE.get_or_load(
        _season_frame_cache_key("player_game_starter_roles", data_root, season_type, season),
        load,
    )


def load_player_game_starter_roles_for_seasons(
    seasons: list[str], season_type: str
) -> pd.DataFrame:
    """Load the optional starter-role dataset for the given seasons."""
    data_root = data_source_cache_key()
    frames = [
        _load_player_game_starter_roles_cached(season, season_type, data_root) for season in seasons
    ]
    return _combine_cached_frames(frames, empty_factory=_empty_player_game_starter_roles_df)


def apply_player_role_filter(
    df: pd.DataFrame,
    seasons: list[str],
    season_type: str,
    role: str | None,
) -> tuple[pd.DataFrame, str | None]:
    if role is None or df.empty:
        return df.copy(), None

    role_normalized = str(role).strip().lower()
    if role_normalized not in {"starter", "bench"}:
        raise ValueError(f"Unsupported role: {role}")

    required_join_cols = ["game_id", "team_id", "player_id"]
    missing = [col for col in required_join_cols if col not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns for role filter: {missing}")

    roles = load_player_game_starter_roles_for_seasons(seasons, season_type)
    coverage_failure = exact_coverage_failure(
        df,
        roles,
        dataset="player_game_starter_roles",
        key_columns=required_join_cols,
        trust_column="role_source_trusted",
        reason_column="role_validation_reason",
    )
    if coverage_failure:
        return df.copy(), build_role_filter_coverage_note(role_normalized, detail=coverage_failure)

    join_cols = required_join_cols
    role_cols = join_cols + ["starter_flag", "role_source_trusted"]
    role_lookup = roles[role_cols].drop_duplicates(subset=join_cols)
    work = df.merge(
        role_lookup.rename(
            columns={
                "starter_flag": "_role_starter_flag",
                "role_source_trusted": "_role_source_trusted",
            }
        ),
        on=join_cols,
        how="left",
        validate="one_to_one",
    )

    expected_flag = 1 if role_normalized == "starter" else 0
    filtered = work.loc[
        pd.to_numeric(work["_role_starter_flag"], errors="coerce").fillna(-1).eq(expected_flag)
    ].copy()
    filtered = filtered.drop(columns=["_role_starter_flag", "_role_source_trusted"])
    return filtered, None
