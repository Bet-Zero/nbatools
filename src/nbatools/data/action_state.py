"""Scoring transitions on the full, ordered event stream, before any subset."""

import re

import numpy as np
import pandas as pd

from nbatools.data.schemas import (
    CLUTCH_SCORE_MARGIN_MAX,
    CLUTCH_SOURCE,
    CLUTCH_TIME_REMAINING_START,
)
from nbatools.data.validation.source_invariants import play_by_play_timeline_order

BEFORE = ("before_score_home", "before_score_away")


def current_clutch_definition(rows):
    """Check the definition as well as the producer's trust flag at every boundary."""
    expected = {
        "clutch_window": 1,
        "clutch_time_remaining_start": CLUTCH_TIME_REMAINING_START,
        "clutch_score_margin_max": CLUTCH_SCORE_MARGIN_MAX,
    }
    if "clutch_source" not in rows or expected.keys() - set(rows):
        return pd.Series(False, index=rows.index)
    current = rows.clutch_source.eq(CLUTCH_SOURCE)
    for column, value in expected.items():
        current &= pd.to_numeric(rows[column], errors="coerce").eq(value)
    return current.fillna(False)


def parse_clock_seconds_remaining(value: object) -> float:
    text = str(value).strip()
    match = re.fullmatch(r"PT(?P<minutes>\d+)M(?P<seconds>\d+(?:\.\d+)?)S", text)
    if match and float(match.group("seconds")) < 60:
        return int(match.group("minutes")) * 60 + float(match.group("seconds"))

    match = re.fullmatch(r"(?P<minutes>\d+):(?P<seconds>\d+(?:\.\d+)?)", text)
    if match and float(match.group("seconds")) < 60:
        return int(match.group("minutes")) * 60 + float(match.group("seconds"))

    raise ValueError(f"Unsupported play-by-play clock value: {value!r}")


def _ordered(events):
    required = {"game_id", "period", "clock_seconds_remaining", "score_home", "score_away"}
    if not required.issubset(events) or events.game_id.isna().any() or events.game_id.eq("").any():
        raise ValueError("An ordered score requires game identity, period, clock and both scores")
    if "action_number" in events:
        ids = pd.to_numeric(events.action_number, errors="raise")
        if ids.isna().any() or not ids.mod(1).eq(0).all() or ids.lt(0).any():
            raise ValueError("Missing or invalid action identity")
        events = events.assign(action_number=ids)
    if "pbp_source" not in events and "source_order_number" in events:
        order = pd.to_numeric(events.source_order_number, errors="raise")
    elif "action_number" in events:
        order = play_by_play_timeline_order(events)
    else:
        raise ValueError("Missing source order for play-by-play")
    work = events.assign(_order=order)
    for k in [*sorted(required - {"game_id"}), "_order"]:
        v = pd.to_numeric(work[k], errors="raise")
        if (
            v.isna().any()
            or not np.isfinite(v).all()
            or v.lt(0).any()
            or k != "clock_seconds_remaining"
            and v.mod(1).ne(0).any()
        ):
            raise ValueError(f"Missing or invalid action {k}")
        work[k] = v
    if (
        work.duplicated(["game_id", "_order"]).any()
        or work._order.le(0).any()
        or "action_number" in work
        and work.duplicated(["game_id", "action_number"]).any()
    ):
        raise ValueError("Ambiguous order or identity for play-by-play")
    work = work.sort_values(["game_id", "_order"], kind="stable").drop(columns="_order")
    game = work.groupby("game_id", sort=False)
    period = work.period
    clock = work.clock_seconds_remaining
    if "clock" in work and not work.clock.map(parse_clock_seconds_remaining).eq(clock).all():
        raise ValueError("Action clock disagrees with the source clock")
    step = game.period.diff()
    if (
        period.lt(1).any()
        or (clock > np.where(period.le(4), 720, 300)).any()
        or not step.dropna().isin([0, 1]).all()
        or (step.eq(0) & game.clock_seconds_remaining.diff().gt(0)).any()
        or (step.eq(1) & game.clock_seconds_remaining.shift().ne(0)).any()
    ):
        raise ValueError("Invalid clock or incomplete period transition in the source timeline")
    return work


def add_event_points(events: pd.DataFrame) -> pd.DataFrame:
    """Keep the actual predecessor, even at the same clock or across a period break."""
    work = _ordered(events)
    game = work.groupby("game_id", sort=False)
    previous = game[["score_home", "score_away"]].shift()
    # A verified opening at 0–0 supplies its own starting state. A fragment
    # starting later has no known predecessor for its first event.
    start = (
        previous.score_home.isna()
        & work.period.eq(1)
        & work.score_home.eq(0)
        & work.score_away.eq(0)
    )
    previous.loc[start] = 0
    if (
        game.period.diff().eq(1) & work.period.gt(4) & previous.score_home.ne(previous.score_away)
    ).any():
        raise ValueError("Overtime needs a tied score at the end of the preceding period")
    deltas = work[["score_home", "score_away"]] - previous
    if deltas.lt(0).any(axis=None) or deltas.gt(0).all(axis=1).any() or deltas.gt(3).any(axis=None):
        raise ValueError("Score change is ambiguous or includes a correction")
    work[list(BEFORE)] = previous.to_numpy()
    work["pts"] = deltas.sum(axis=1, min_count=2)
    if "action_type" in work:
        credit = work.action_type.map({"2pt": 2, "3pt": 3, "freethrow": 1})
        if (work.pts.gt(0) & work.pts.ne(credit)).any():
            raise ValueError("Score change not supported by a scoring action")
    return work


def clutch_mask(work: pd.DataFrame) -> pd.Series:
    """Test the state before an action, inclusive at five points and 5:00.

    Unprojected callers may supply a whole ordered timeline. On a fragment
    the first eligible event has an unknown state, never its own final score.
    """
    if not set(BEFORE) <= set(work):
        if not work.index.is_unique:
            raise ValueError("Ambiguous row identity for clutch selection")
        return clutch_mask(add_event_points(work)).reindex(work.index)
    margin = (work.before_score_home - work.before_score_away).abs().astype("Float64")
    return (
        work.period.ge(4)
        & work.clock_seconds_remaining.between(0, CLUTCH_TIME_REMAINING_START)
        & margin.le(CLUTCH_SCORE_MARGIN_MAX)
    )


def select_clutch(actions):
    """Require precomputed full-stream state when projecting onto shots or actors."""
    if not set(BEFORE) <= set(actions):
        raise ValueError("Clutch selection needs the full timeline before filtering actions")
    mask = clutch_mask(actions)
    if mask.isna().any():
        raise ValueError("The score immediately before a possible clutch action is missing")
    return mask


def filter_clutch_events(events: pd.DataFrame) -> pd.DataFrame:
    work = add_event_points(events)
    if "action_type" not in work or work.action_type.fillna("").str.strip().eq("").any():
        raise ValueError("Missing action types for credited clutch events")
    return work.loc[select_clutch(work)].copy()
