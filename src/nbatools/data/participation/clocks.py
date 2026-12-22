"""Batch evidence for listed player boxes, keyed to the actual team on the game date."""

from __future__ import annotations

import numpy as np
import pandas as pd

from nbatools.data.data_source import data_exists, data_generation_context, data_source_cache_key
from nbatools.data.dataframe_cache import FRAME_CACHE
from nbatools.data.freshness import manifest_entry
from nbatools.data.participation.observations import _OFFICIAL_REPORT, load_observations
from nbatools.data.participation.rotations import resolve_rotations
from nbatools.data.qualified_slices import served_slices
from nbatools.data.schemas import PERIOD_DESCRIPTOR_LOOKUP, normalize_season_type
from nbatools.data.verified import read_csv, verify

_KEYS = ["game_id", "team_id", "player_id", "game_date"]


def _keyed(rows: pd.DataFrame) -> pd.DataFrame:
    return rows.assign(
        game_id=pd.to_numeric(rows.game_id), game_date=pd.to_datetime(rows.game_date).dt.normalize()
    )


def report_clocks(rows: pd.DataFrame, reports: pd.DataFrame) -> pd.DataFrame:
    """Return participation and original-scorer clocks without changing box minutes."""
    out = rows.assign(
        participation=np.where(rows.minutes.gt(0), "played", "unknown"), exact_minutes=np.nan
    )
    if reports.empty or rows.empty:
        return out
    fields = ["participation_state", "source_minutes", "source", "source_comment"]
    reports = _keyed(reports).drop_duplicates(["game_id", "player_id"], keep=False)
    matched = _keyed(rows[_KEYS]).join(
        reports.set_index(_KEYS).reindex(columns=fields), on=_KEYS, validate="many_to_one"
    )
    minutes = pd.to_numeric(matched.source_minutes, errors="coerce")
    seconds = minutes * 60
    scorer = matched.source.str.fullmatch(_OFFICIAL_REPORT, na=False)
    precise_rotation = (
        scorer
        & matched.source_comment.eq("PLAYED - NBA GameRotation precise clock")
        & seconds.gt(0)
        & seconds.lt(1)
        & (seconds * 10).sub((seconds * 10).round()).abs().le(1e-8)
    )
    whole_second = seconds.round().between(1, 98 * 60) & seconds.sub(seconds.round()).abs().le(1e-8)
    positive = matched.participation_state.eq("played") & (whole_second | precise_rotation)
    zero = rows.minutes.eq(0)
    out.loc[zero & positive & seconds.lt(60), "participation"] = "played"
    # An explicit DNP must agree with the clock and the listed line.
    dnp = matched.participation_state.eq("did_not_play") & (
        matched.source_minutes.isna() | minutes.eq(0)
    )
    activity = [
        name
        for name in ("pts", "ast", "reb", "stl", "blk", "tov", "pf", "fga", "fta", "plus_minus")
        if name in rows
    ]
    blank = rows[activity].eq(0).all(axis=1) & rows.pts.eq(0)
    out.loc[zero & dnp & blank, "participation"] = "did_not_play"
    if (dnp & (~zero | ~blank)).any():
        raise ValueError("Nonparticipant contradicts player activity")
    exact = (
        positive & scorer & out.participation.eq("played") & minutes.sub(rows.minutes).abs().lt(1)
    )
    # Preserve validated sub-second rotation ticks. Never infer seconds from period sums.
    out.loc[exact, "exact_minutes"] = (seconds[exact] * 10).round() / 600
    return out


def _period_witnesses(periods: pd.DataFrame) -> pd.DataFrame:
    """Admit only positive, consistent, same-side official period clocks for a short appearance.

    These are independent windows onto a game. Quarter and half totals overlap and
    may differ from the scorer's clock by a second. Never substitute the resulting
    sums for precise full-game minutes. Even a listed zero clock remains unresolved.
    """
    p = _keyed(periods)
    p["period_value"] = p.period_value.astype(str).str.lower()
    if p.duplicated(["game_id", "player_id", "period_family", "period_value"]).any():
        raise ValueError("Duplicate period clock")
    codes = p.period_family + "_" + p.period_value
    descriptors = {
        f"{family}_{value}": pair for (family, value), pair in PERIOD_DESCRIPTOR_LOOKUP.items()
    }
    start = codes.map({key: x[0] for key, x in descriptors.items()})
    end = codes.map({key: x[1] for key, x in descriptors.items()})
    valid = p.source_start_period.eq(start) & p.source_end_period.eq(end)
    seconds = p.minutes * 60
    if not (valid & seconds.ge(0) & seconds.sub(seconds.round()).abs().le(1e-8)).all():
        raise ValueError("Invalid period clock")
    values = p.assign(window=codes, seconds=seconds.round()).pivot(
        index=_KEYS, columns="window", values="seconds"
    )
    values = values.reindex(columns=descriptors)
    q1 = values.quarter_1 + values.quarter_2
    q2 = values.quarter_3 + values.quarter_4
    consistent = q1.eq(values.half_first) & q2.eq(values.half_second)
    total = q1 + q2 + values.overtime_ot.fillna(0)
    return values.index[consistent & total.between(1, 59)].to_frame(index=False)


def _read_periods(path: str, season: str, season_type: str) -> pd.DataFrame:
    entry = manifest_entry(season, season_type)
    if not entry or entry["validation_state"] != "passed":
        return pd.DataFrame(columns=_KEYS)
    periods = read_csv(
        path,
        usecols=[
            *_KEYS,
            "season",
            "season_type",
            "period_family",
            "period_value",
            "source_start_period",
            "source_end_period",
            "minutes",
        ],
    )
    if not (periods.season.eq(season) & periods.season_type.eq(season_type)).all():
        raise ValueError("Period clock scope mismatch")
    return _period_witnesses(periods)


def attach_clocks(rows: pd.DataFrame, season: str, season_type: str) -> pd.DataFrame:
    """Resolve all appearances in a verified season, retaining unknowns and precision."""
    suffix = f"{season}_{normalize_season_type(season_type)}.csv"
    observations = f"raw/player_game_availability/{suffix}"
    periods = f"raw/player_game_period_stats/{suffix}"
    with data_generation_context():
        reports = pd.DataFrame()
        if data_exists(observations):
            verify(observations)
            reports = load_observations([season], season_type, include_inactive=False)
        out = report_clocks(rows, reports)
        out["minutes_resolution"] = 1.0
        # Qualified current slices use second-granular source logs. This describes
        # the resolution of the raw minutes, not original scorer verification.
        if (season, season_type) in served_slices() and rows.minutes.mod(1).ne(0).any():
            out["minutes_resolution"] = 1 / 60
        uncertain = out.minutes.eq(0) & out.participation.eq("unknown")
        if uncertain.any() and data_exists(periods):
            witnesses = FRAME_CACHE.get_or_load(
                ("short-period-clocks", data_source_cache_key(), season, season_type),
                lambda: _read_periods(periods, season, season_type),
            )
            if not witnesses.empty:
                candidates = _keyed(out.loc[uncertain, _KEYS])
                found = pd.MultiIndex.from_frame(candidates).isin(
                    pd.MultiIndex.from_frame(witnesses)
                )
                out.loc[candidates.index[found], "participation"] = "played"
        if out.participation.eq("unknown").any():
            resolve_rotations(out, suffix)
        return out


def short_appearances(rows: pd.DataFrame) -> dict:
    """Show subminute clocks and listed seconds without changing scorer precision."""
    if "player_id" not in rows or rows.empty:
        return {}
    played = rows[rows.minutes.lt(1) & rows.participation.eq("played")]
    reports = {
        (r.game_id, r.team_id, r.player_id): round(r.minutes * 600) / 10
        for r in played[played.minutes.gt(0)].itertuples()
    }
    short = played[played.minutes.eq(0)]
    if short.empty:
        return reports
    for (season, kind), group in short.groupby(["season", "season_type"], observed=True):
        path = f"raw/player_game_availability/{season}_{normalize_season_type(kind)}.csv"
        if not data_exists(path):
            continue
        verify(path)
        available = load_observations([season], kind, include_inactive=False)
        if available.empty or "source_minutes" not in available:
            continue
        matched = _keyed(group[_KEYS]).merge(
            _keyed(available), on=_KEYS, how="inner", validate="one_to_one"
        )
        seconds = pd.to_numeric(matched.source_minutes, errors="coerce") * 60
        valid = (
            matched.participation_state.eq("played")
            & matched.source.str.startswith("nba_stats_structured_archive:")
            & seconds.round().between(1, 59)
            & seconds.sub(seconds.round()).abs().le(1e-8)
        )
        for r in matched.loc[valid].itertuples():
            reports[str(r.game_id).zfill(10), r.team_id, r.player_id] = round(seconds[r.Index])
    return reports
