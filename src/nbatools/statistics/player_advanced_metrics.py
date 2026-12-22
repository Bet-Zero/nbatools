"""Player rates from filtered game totals with matching team and opponent context."""

from __future__ import annotations

import math
from collections.abc import Iterable
from fractions import Fraction

import numpy as np
import pandas as pd


def _sum_col(df: pd.DataFrame, col: str) -> float:
    if col not in df.columns:
        return math.nan
    values = pd.to_numeric(df[col], errors="coerce")
    if values.isna().any() or values.isin([math.inf, -math.inf]).any():
        return math.nan
    return float(values.sum())


def _coerce_numeric(df: pd.DataFrame, cols: Iterable[str]) -> pd.DataFrame:
    out = df.copy()
    for col in cols:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
    return out


def build_player_team_context(player_df: pd.DataFrame, team_df: pd.DataFrame) -> pd.DataFrame:
    player = player_df.copy()
    teams = team_df.copy()

    own_cols = [
        "game_id",
        "team_id",
        "season",
        "season_type",
        "minutes",
        "fgm",
        "fga",
        "fta",
        "tov",
        "reb",
    ]
    own = (
        teams[own_cols]
        .drop_duplicates()
        .rename(
            columns={
                "minutes": "team_minutes",
                "fgm": "team_fgm",
                "fga": "team_fga",
                "fta": "team_fta",
                "tov": "team_tov",
                "reb": "team_reb",
            }
        )
    )

    out = player.merge(
        own,
        on=["game_id", "team_id", "season", "season_type"],
        how="left",
        validate="many_to_one",
    )

    opp_cols = [
        "game_id",
        "team_id",
        "season",
        "season_type",
        "minutes",
        "fgm",
        "fga",
        "fta",
        "tov",
        "reb",
    ]
    opp = (
        teams[opp_cols]
        .drop_duplicates()
        .rename(
            columns={
                "team_id": "opponent_team_id",
                "minutes": "opp_minutes",
                "fgm": "opp_fgm",
                "fga": "opp_fga",
                "fta": "opp_fta",
                "tov": "opp_tov",
                "reb": "opp_reb",
            }
        )
    )

    out = out.merge(
        opp,
        on=["game_id", "opponent_team_id", "season", "season_type"],
        how="left",
        validate="many_to_one",
    )

    numeric_cols = [
        "minutes",
        "fgm",
        "fga",
        "fta",
        "tov",
        "reb",
        "ast",
        "team_minutes",
        "team_fgm",
        "team_fga",
        "team_fta",
        "team_tov",
        "team_reb",
        "opp_minutes",
        "opp_fgm",
        "opp_fga",
        "opp_fta",
        "opp_tov",
        "opp_reb",
    ]
    out = _coerce_numeric(out, numeric_cols)

    return out


ADVANCED_INPUTS = {
    "usg_pct": ("minutes", "fga", "fta", "tov", "team_minutes", "team_fga", "team_fta", "team_tov"),
    "ast_pct": ("minutes", "ast", "fgm", "team_minutes", "team_fgm"),
    "reb_pct": ("minutes", "reb", "team_minutes", "team_reb", "opp_reb"),
    "tov_pct": ("tov", "fga", "fta"),
}


def _parts(values, metric, ticks):
    """Return numerator, denominator and their common scale for scalar or array inputs."""

    def actions(prefix):
        return 25 * (values[prefix + "fga"] + values[prefix + "tov"]) + 11 * values[prefix + "fta"]

    if metric == "tov_pct":
        return 25 * values["tov"], actions(""), 25
    # A decisecond is the finest source tick. A coarser report remains
    # at its original precision after conversion to the common tick scale.
    team = ticks(values["team_minutes"] * 600)
    player = ticks(values["minutes"] * 600) * 5
    if metric == "usg_pct":
        return actions("") * team, player * actions("team_"), 25 * team
    if metric == "ast_pct":
        denominator = player * values["team_fgm"] - values["fgm"] * team
        return values["ast"] * team, denominator, team
    return values["reb"] * team, player * (values["team_reb"] + values["opp_reb"]), team


def advanced_measure(totals: dict, metric: str):
    """Keep clock ticks and the 11/25 free-throw weight exact through division."""
    fields = ADVANCED_INPUTS[metric]
    if any(totals.get(k) is None or not math.isfinite(totals[k]) for k in fields):
        return None, None, None
    values = {k: float(totals[k]) if k.endswith("minutes") else int(totals[k]) for k in fields}
    n, d, scale = _parts(values, metric, round)
    if not scale:
        return None, None, None
    value = float(Fraction(100 * n, d)) if d > 0 else None
    return value, n / scale, d / scale


def advanced_rates(totals: dict, metric: str) -> np.ndarray:
    """Evaluate a batch in one pass, preserving scalar ties for very large totals."""
    fields = ADVANCED_INPUTS[metric]
    values = {k: np.asarray(totals[k], dtype=float) for k in fields}
    n, d, scale = _parts(values, metric, np.rint)
    valid = (d > 0) & (scale > 0) & np.isfinite(n) & np.isfinite(d)
    result = np.divide(100 * n, d, out=np.full(len(n), np.nan), where=valid)
    # All products above are integral. Outside float64's exact integer range
    # use the same unbounded integer calculation as a single displayed group.
    for i in np.flatnonzero(valid & ((100 * np.abs(n) >= 2**53) | (d >= 2**53))):
        result[i] = advanced_measure({k: values[k][i] for k in fields}, metric)[0]
    return result


def _rounded_pct(df: pd.DataFrame, metric: str) -> float | None:
    if df.empty:
        return None
    value, _, _ = advanced_measure({k: _sum_col(df, k) for k in ADVANCED_INPUTS[metric]}, metric)
    return None if value is None else round(value, 3)


def compute_sample_usg_pct(df: pd.DataFrame) -> float | None:
    return _rounded_pct(df, "usg_pct")


def compute_sample_ast_pct(df: pd.DataFrame) -> float | None:
    return _rounded_pct(df, "ast_pct")


def compute_sample_reb_pct(df: pd.DataFrame) -> float | None:
    return _rounded_pct(df, "reb_pct")


def compute_sample_tov_pct(df: pd.DataFrame) -> float | None:
    return _rounded_pct(df, "tov_pct")


def compute_sample_advanced_metrics(df: pd.DataFrame) -> dict[str, float | None]:
    return {
        "usg_pct_avg": compute_sample_usg_pct(df),
        "ast_pct_avg": compute_sample_ast_pct(df),
        "reb_pct_avg": compute_sample_reb_pct(df),
        "tov_pct_avg": compute_sample_tov_pct(df),
    }


def add_sample_advanced_metrics_to_summary_row(
    sample_df: pd.DataFrame,
    summary_row: dict,
) -> dict:
    out = dict(summary_row)
    metrics = compute_sample_advanced_metrics(sample_df)
    out.update(metrics)
    return out


def compute_grouped_sample_advanced_metrics(
    df: pd.DataFrame,
    group_col: str,
) -> pd.DataFrame:
    if group_col not in df.columns:
        raise ValueError(f"Missing group column: {group_col}")

    rows = []
    for bucket, group in df.groupby(group_col, dropna=False):
        metrics = compute_sample_advanced_metrics(group)
        rows.append(
            {
                group_col: bucket,
                "usg_pct_avg": metrics["usg_pct_avg"],
                "ast_pct_avg": metrics["ast_pct_avg"],
                "reb_pct_avg": metrics["reb_pct_avg"],
                "tov_pct_avg": metrics["tov_pct_avg"],
            }
        )

    if not rows:
        return pd.DataFrame(
            columns=[group_col, "usg_pct_avg", "ast_pct_avg", "reb_pct_avg", "tov_pct_avg"]
        )

    return pd.DataFrame(rows)


def compute_season_grouped_sample_advanced_metrics(df: pd.DataFrame) -> pd.DataFrame:
    if "season" not in df.columns:
        raise ValueError("Missing season column")

    return (
        compute_grouped_sample_advanced_metrics(df, "season")
        .sort_values("season")
        .reset_index(drop=True)
    )
