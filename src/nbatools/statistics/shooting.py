"""Shooting and efficiency columns for box-score processing."""

from __future__ import annotations

import pandas as pd


def safe_divide(numer: pd.Series, denom: pd.Series, fill: float | None = None) -> pd.Series:
    """Element-wise division that returns *fill* where *denom* is zero.

    Pass ``fill=None`` to leave divide-by-zero cells as NaN instead of filling.
    """
    numer = pd.Series(numer)
    denom = pd.Series(denom)
    out = numer / denom.replace(0, pd.NA)
    if fill is None:
        return out
    return out.mask(denom.eq(0) & numer.notna() & denom.notna(), fill)


def add_advanced_pct_columns(
    df: pd.DataFrame, *, zero_attempts: float | None = 0.0
) -> pd.DataFrame:
    """Add percentages from box-score totals, preserving missing source counts.

    Stored files use zero for zero attempts. Pass zero_attempts=None for an
    undefined rate when preparing a calculation.
    """

    def ratio(numer, denom):
        return safe_divide(numer, denom, fill=zero_attempts)

    out = df.copy()

    for rate, made, attempts in (
        ("fg_pct", "fgm", "fga"),
        ("fg3_pct", "fg3m", "fg3a"),
        ("ft_pct", "ftm", "fta"),
    ):
        if not {made, attempts}.issubset(out.columns):
            continue
        if rate not in out:
            out[rate] = ratio(out[made], out[attempts])
        elif zero_attempts is None:
            # Archives may use 0 as a placeholder for 0/0. Mask only on read.
            valid = out[made].notna() & out[attempts].gt(0)
            out[rate] = out[rate].where(valid)

    if {"fgm", "fg3m", "fga"}.issubset(out.columns):
        out["efg_pct"] = ratio(out["fgm"] + 0.5 * out["fg3m"], out["fga"])

    if {"pts", "fga", "fta"}.issubset(out.columns):
        out["ts_pct"] = ratio(25 * out["pts"], 50 * out["fga"] + 22 * out["fta"])

    if {"tov", "fga", "fta"}.issubset(out.columns) and "tov_pct" not in out.columns:
        out["tov_pct"] = ratio(out["tov"], out["fga"] + 0.44 * out["fta"] + out["tov"]) * 100.0

    return out
