"""Read and validate play-by-play events."""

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
from nbatools.data.schemas import PLAY_BY_PLAY_EVENT_REQUIRED_COLUMNS, normalize_season_type
from nbatools.data.validation.source_invariants import (
    validate_cdn_play_by_play_timeline,
    validate_play_by_play_trust_decisions,
)


def _empty_play_by_play_events_df() -> pd.DataFrame:
    return pd.DataFrame(columns=PLAY_BY_PLAY_EVENT_REQUIRED_COLUMNS)


def _load_play_by_play_events_cached(season: str, season_type: str, data_root: str) -> pd.DataFrame:
    def load() -> pd.DataFrame:
        safe = normalize_season_type(season_type)
        path = f"data/raw/play_by_play_events/{season}_{safe}.csv"
        df = data_read_csv(path, dtype={"game_id": str})
        missing = [col for col in PLAY_BY_PLAY_EVENT_REQUIRED_COLUMNS if col not in df.columns]
        if missing:
            raise ValueError(f"play_by_play_events missing required columns: {missing}")
        event_key = ["season", "season_type", "game_id", "action_number"]
        if df.duplicated(subset=event_key).any():
            raise ValueError(
                "Duplicate (season, season_type, game_id, action_number) in play_by_play_events"
            )

        numeric_cols = [
            "action_number",
            "period",
            "clock_seconds_remaining",
            "score_home",
            "score_away",
            "pbp_source_trusted",
        ]
        for col in numeric_cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        for col in (
            "action_number",
            "period",
            "clock_seconds_remaining",
            "score_home",
            "score_away",
        ):
            if df[col].isna().any():
                raise ValueError(f"play_by_play_events {col} has invalid numeric values")

        if not df["pbp_source_trusted"].dropna().isin([0, 1]).all():
            raise ValueError("play_by_play_events pbp_source_trusted must be 0/1")

        trusted = df["pbp_source_trusted"].eq(1)
        if not df.loc[trusted, "pbp_validation_reason"].astype("string").fillna("").eq("").all():
            raise ValueError("Trusted play-by-play rows must have blank pbp_validation_reason")
        if not df.loc[~trusted, "pbp_validation_reason"].astype("string").fillna("").ne("").all():
            raise ValueError("Untrusted play-by-play rows must explain pbp_validation_reason")

        validate_cdn_play_by_play_timeline(df)
        team_path = f"data/raw/team_game_stats/{season}_{safe}.csv"
        if not data_exists(team_path):
            raise FileNotFoundError(
                "play_by_play_events trust requires matching team_game_stats file: " + team_path
            )
        team = data_read_csv(team_path, dtype={"game_id": str})
        trust_errors = validate_play_by_play_trust_decisions(df, team)
        decision_mismatches = [
            error for error in trust_errors if "trust decision mismatch" in error
        ]
        if decision_mismatches:
            raise ValueError(
                "play_by_play_events whole-game trust flags are invalid: "
                + "; ".join(decision_mismatches)
            )

        return df

    return FRAME_CACHE.get_or_load(
        _season_frame_cache_key("play_by_play_events", data_root, season_type, season),
        load,
    )


def load_play_by_play_events_for_seasons(seasons: list[str], season_type: str) -> pd.DataFrame:
    """Load validated play-by-play event rows for the given seasons."""
    data_root = data_source_cache_key()
    _require_season_files(
        seasons,
        season_type,
        directory="data/raw/play_by_play_events",
        dataset="play_by_play_events",
    )
    frames = [
        _load_play_by_play_events_cached(season, season_type, data_root) for season in seasons
    ]
    return _combine_cached_frames(frames, empty_factory=_empty_play_by_play_events_df)


def select_trusted_play_by_play_events(
    df: pd.DataFrame,
    *,
    game_ids: list[str] | set[str] | None = None,
) -> tuple[pd.DataFrame, list[str]]:
    """Return trusted play-by-play rows plus coverage failures for matching games."""
    work = df.copy()
    exact_failure: str | None = None
    if game_ids is not None:
        requested = {str(game_id) for game_id in game_ids}
        exact_failure = exact_coverage_failure(
            pd.DataFrame({"game_id": sorted(requested)}),
            work,
            dataset="play_by_play_events",
            key_columns=["game_id"],
            trust_column="pbp_source_trusted",
            reason_column="pbp_validation_reason",
        )
        work = work[work["game_id"].astype(str).isin(requested)]

    coverage_failures = sorted(
        {
            reason
            for reason in work.loc[~work["pbp_source_trusted"].eq(1), "pbp_validation_reason"]
            .fillna("")
            .astype(str)
            .str.strip()
            if reason
        }
    )
    if exact_failure:
        coverage_failures = [exact_failure]
    trusted = work[work["pbp_source_trusted"].eq(1)].copy()
    return trusted.reset_index(drop=True), coverage_failures
