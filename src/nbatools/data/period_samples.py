"""Match verified periods to the same teams, appearances and final scores."""

import pandas as pd

from nbatools.data.periods import (
    load_player_game_period_stats_for_seasons,
    load_team_game_period_stats_for_seasons,
)
from nbatools.data.player_games import BOX, CoverageGap
from nbatools.data.schemas import normalize_season_type
from nbatools.data.verified import verify

WINDOWS = {
    "Q1": ("quarter", "1"),
    "Q2": ("quarter", "2"),
    "Q3": ("quarter", "3"),
    "Q4": ("quarter", "4"),
    "H1": ("half", "first"),
    "H2": ("half", "second"),
    "OT": ("overtime", "ot"),
}
KEYS = ["game_id", "team_id"]


def _window(season, kind, window, boxes, player):
    name = "player" if player else "team"
    verify(f"raw/{name}_game_period_stats/{season}_{normalize_season_type(kind)}.csv")
    load = (
        load_player_game_period_stats_for_seasons
        if player
        else load_team_game_period_stats_for_seasons
    )
    rows = load([season], kind)
    if not rows.season.eq(season).all() or not rows.season_type.eq(kind).all():
        raise ValueError("Unmatched period scope")
    rows["game_id"] = rows.game_id.astype(str).str.zfill(10)
    keys = [*KEYS, "player_id"] if player else KEYS
    identities = boxes.set_index(keys)
    expected = identities.pts
    aligned = identities[["game_date", "opponent_team_id"]].reindex(
        pd.MultiIndex.from_frame(rows[keys])
    )
    if not (
        (aligned.game_date.to_numpy() == pd.to_datetime(rows.game_date).to_numpy()).all()
        and (aligned.opponent_team_id.to_numpy() == rows.opponent_team_id.to_numpy()).all()
    ):
        raise ValueError("Period matchup differs from the final box")
    if rows[list(BOX)].isna().any().any() or rows.minutes.lt(0).any():
        raise ValueError("Incomplete period counts")
    family, value = WINDOWS[window]
    required = "half" if family == "half" else "quarter"
    primary = rows[rows.period_family.eq(required)]
    counts = primary.groupby(keys).size()
    if not counts.eq(2 if required == "half" else 4).all() or set(counts.index) != set(
        expected.index
    ):
        raise ValueError("Incomplete period coverage")
    duration = (24 if required == "half" else 12) * (1 if player else 5)
    if primary.minutes.gt(duration).any() or (
        not player and primary.minutes.lt(duration - 0.15).any()
    ):
        raise ValueError("Invalid period duration")
    totals = rows[rows.period_family.isin([required, "overtime"])].groupby(keys).pts.sum()
    if not totals.reindex(expected.index).eq(expected).all():
        raise ValueError("Periods do not reconcile with the final box")
    part = rows[rows.period_family.eq(family) & rows.period_value.astype(str).str.lower().eq(value)]
    return part[[*keys, *BOX]].copy()


def period_rows(rows, season, kind, period, *, player):
    try:
        sides = rows.drop_duplicates(KEYS).assign(pts=lambda df: df.team_pts)
        teams = _window(season, kind, period, sides, False)
        if not teams.groupby("game_id").size().eq(2).all():
            raise ValueError("Incomplete period opponent")
        if period == "OT":
            overtime = sides.groupby("game_id").team_minutes.mean().gt(252)
            if set(overtime[overtime].index) != set(teams.game_id):
                raise ValueError("OT coverage mismatch")
        out = rows.drop(columns=[prefix + k for prefix in ("team_", "opp_") for k in BOX])
        own = teams.rename(columns={k: "team_" + k for k in BOX})
        opp = teams.rename(columns={"team_id": "opponent_team_id", **{k: "opp_" + k for k in BOX}})
        out = out.merge(own, on=KEYS, validate="many_to_one").merge(
            opp, on=["game_id", "opponent_team_id"], validate="many_to_one"
        )
        out["final_margin"] = out.margin
        out["final_abs_margin"] = out.abs_margin
        out["margin"] = out.team_pts - out.opp_pts
        out["abs_margin"] = out.margin.abs()
        out["combined_pts"] = out.team_pts + out.opp_pts
        out["team_plus_minus"] = out.margin
        out["opp_plus_minus"] = -out.margin
        if player:
            part = _window(season, kind, period, rows, True)
            totals = part.groupby(KEYS).pts.sum()
            if not totals.reindex(teams.set_index(KEYS).index).eq(teams.set_index(KEYS).pts).all():
                raise ValueError("Period scoring does not match team points")
            out = out.drop(columns=list(BOX)).merge(
                part, on=[*KEYS, "player_id"], validate="one_to_one"
            )
            # A sub-second substitution can have credited activity even
            # when the period clock itself displays zero.
            appeared = out[list(BOX)].ne(0).any(axis=1)
            out = out[appeared].copy()
            out["exact_minutes"] = out.minutes.where(out.minutes.gt(0))
            out["minutes_resolution"] = 1 / 60
            out["participation"] = "played"
        return out
    except (ValueError, KeyError, OSError, TypeError) as exc:
        raise CoverageGap(
            f"No verified {period} boxes reconcile with the {season} {kind} finals."
        ) from exc
