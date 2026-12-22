"""Validate sample keys, playing periods and overtime coverage."""

from __future__ import annotations

from typing import Any

import pandas as pd

from nbatools.data.schemas import (
    _COVERAGE_DETAIL_KEY_LIMIT,
    OVERTIME_TEAM_MINUTES_THRESHOLD,
    normalize_season_type,
)


def _normalize_period_request(
    quarter: str | None = None,
    half: str | None = None,
) -> tuple[str, str] | None:
    if quarter and half:
        raise ValueError("quarter and half cannot both be set")
    if quarter is not None:
        quarter_value = str(quarter).strip().upper()
        if quarter_value == "OT":
            return ("overtime", "ot")
        if quarter_value in {"1", "2", "3", "4"}:
            return ("quarter", quarter_value)
        raise ValueError(f"Unsupported quarter value: {quarter}")
    if half is not None:
        half_value = str(half).strip().lower()
        if half_value in {"first", "second"}:
            return ("half", half_value)
        raise ValueError(f"Unsupported half value: {half}")
    return None


def _coverage_key_value(value: Any) -> str:
    if pd.isna(value):
        return "<missing>"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _coverage_key_tuples(df: pd.DataFrame, key_columns: list[str]) -> list[tuple[str, ...]]:
    missing = [column for column in key_columns if column not in df.columns]
    if missing:
        raise ValueError(f"Missing coverage key columns: {missing}")
    return sorted(
        {
            tuple(_coverage_key_value(value) for value in row)
            for row in df[key_columns].itertuples(index=False, name=None)
        }
    )


def _format_coverage_keys(keys: list[tuple[str, ...]], key_columns: list[str]) -> str:
    shown = keys[:_COVERAGE_DETAIL_KEY_LIMIT]
    detail = "; ".join(
        ", ".join(f"{column}={value}" for column, value in zip(key_columns, key)) for key in shown
    )
    omitted = len(keys) - len(shown)
    suffix = f"; ... (+{omitted} more)" if omitted else ""
    return f"[{detail}{suffix}]"


def exact_coverage_failure(
    requested: pd.DataFrame,
    available: pd.DataFrame,
    *,
    dataset: str,
    key_columns: list[str],
    window: str | None = None,
    trust_column: str | None = None,
    reason_column: str | None = None,
) -> str | None:
    """Describe exact missing or untrusted keys for a requested downstream slice."""
    requested_keys = _coverage_key_tuples(requested, key_columns)
    if not requested_keys:
        return None

    available_keys = _coverage_key_tuples(available, key_columns)
    available_key_set = set(available_keys)
    missing_keys = [key for key in requested_keys if key not in available_key_set]

    untrusted_keys: list[tuple[str, ...]] = []
    untrusted_reasons: set[str] = set()
    if trust_column is not None:
        if trust_column not in available.columns:
            raise ValueError(f"{dataset} missing trust column: {trust_column}")
        normalized_keys = available[key_columns].apply(
            lambda column: column.map(_coverage_key_value)
        )
        trust = pd.to_numeric(available[trust_column], errors="coerce").fillna(0).eq(1)
        key_tuples = normalized_keys.apply(tuple, axis=1)
        trust_by_key = trust.groupby(key_tuples).all()
        requested_key_set = set(requested_keys)
        untrusted_keys = sorted(
            key
            for key, is_trusted in trust_by_key.items()
            if key in requested_key_set and not is_trusted
        )
        if untrusted_keys and reason_column is not None and reason_column in available.columns:
            untrusted_key_set = set(untrusted_keys)
            untrusted_row_mask = key_tuples.isin(untrusted_key_set) & ~trust
            untrusted_reasons.update(
                reason
                for reason in available.loc[untrusted_row_mask, reason_column]
                .fillna("")
                .astype(str)
                .str.strip()
                if reason
            )

    if not missing_keys and not untrusted_keys:
        return None

    covered_count = len(requested_keys) - len(missing_keys) - len(untrusted_keys)
    parts = [
        f"{dataset} coverage incomplete",
        f"requested_keys={len(requested_keys)}",
        f"covered_keys={covered_count}",
    ]
    if window is not None:
        parts.append(f"window={window}")
    if missing_keys:
        parts.append(f"missing_keys_total={len(missing_keys)}")
        parts.append(f"missing_keys={_format_coverage_keys(missing_keys, key_columns)}")
    if untrusted_keys:
        parts.append(f"untrusted_keys_total={len(untrusted_keys)}")
        parts.append(f"untrusted_keys={_format_coverage_keys(untrusted_keys, key_columns)}")
    if untrusted_reasons:
        parts.append(f"untrusted_reasons=[{'; '.join(sorted(untrusted_reasons))}]")
    return "; ".join(parts)


def period_coverage_failure(
    base: pd.DataFrame,
    period_rows: pd.DataFrame,
    *,
    dataset: str,
    entity_key_columns: list[str],
    quarter: str | None = None,
    half: str | None = None,
) -> str | None:
    descriptor = _normalize_period_request(quarter=quarter, half=half)
    if descriptor is None:
        return None
    period_family, period_value = descriptor
    coverage_base = base
    if period_family == "overtime" and entity_key_columns == ["team_id", "player_id"]:
        from nbatools.data.development_data import selected_snapshot

        snapshot = selected_snapshot()
        if snapshot is not None:
            expected = set()
            for season in base.season.astype(str).unique():
                safe = normalize_season_type(base.season_type.iloc[0])
                proof = snapshot.player_period_qualification(
                    f"data/raw/player_game_period_stats/{season}_{safe}.csv"
                )
                if proof is None:
                    break
                expected.update(tuple(key) for key in proof["overtime_player_keys"])
            else:
                # The qualified source's OT participation list is the population;
                # regulation games/unlisted whole-game players are not zero rows.
                keys = list(
                    base[["game_id", "team_id", "player_id"]].itertuples(index=False, name=None)
                )
                coverage_base = base.loc[[tuple(map(int, key)) in expected for key in keys]].copy()
    if period_family == "overtime" and entity_key_columns == ["team_id"]:
        if "minutes" not in coverage_base.columns:
            raise ValueError("team overtime coverage requires whole-game team minutes")
        team_minutes = pd.to_numeric(coverage_base["minutes"], errors="coerce")
        if team_minutes.isna().any():
            raise ValueError("team overtime coverage contains invalid whole-game team minutes")
        coverage_base = coverage_base.loc[team_minutes.ge(OVERTIME_TEAM_MINUTES_THRESHOLD)].copy()
    return exact_coverage_failure(
        coverage_base,
        period_rows,
        dataset=dataset,
        key_columns=["game_id", *entity_key_columns],
        window=f"{period_family}:{period_value}",
    )


def period_window_label(*, quarter: str | None = None, half: str | None = None) -> str | None:
    descriptor = _normalize_period_request(quarter=quarter, half=half)
    return f"{descriptor[0]}:{descriptor[1]}" if descriptor is not None else None


def filter_period_rows(
    df: pd.DataFrame,
    *,
    quarter: str | None = None,
    half: str | None = None,
) -> pd.DataFrame:
    descriptor = _normalize_period_request(quarter=quarter, half=half)
    if descriptor is None:
        return df.copy()

    period_family, period_value = descriptor
    work = df.copy()
    family = work["period_family"].fillna("").astype(str).str.lower()
    value = work["period_value"].fillna("").astype(str).str.lower()
    return work.loc[family.eq(period_family) & value.eq(period_value)].copy()
