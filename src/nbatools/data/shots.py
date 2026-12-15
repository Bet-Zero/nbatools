"""Qualify shot locations and credited assists from the retained NBA action files."""

import numpy as np
import pandas as pd

from nbatools.data.action_state import select_clutch
from nbatools.data.court_evidence import GAME_KEY
from nbatools.data.period_samples import WINDOWS
from nbatools.data.schemas import PERIOD_DESCRIPTOR_LOOKUP

AREA = {
    "corner": {"Left Corner 3", "Right Corner 3"},
    "left_corner": {"Left Corner 3"},
    "right_corner": {"Right Corner 3"},
    "above_break": {"Above the Break 3"},
}
SHOT_STATS = ["pts", "fgm", "fga", "fg3m", "fg3a", "assisted_fgm", "assisted_pts"]
# All official actions in the selected games must match, including misses and
# actions at the same clock. A final score alone cannot establish the linkage.
IDENTITY = {
    "gameId": "game_id",
    "actionNumber": "action_number",
    "orderNumber": "source_order_number",
    "period": "period",
    "clock": "clock",
    "teamId": "team_id",
    "personId": "player_id",
    "scoreHome": "score_home",
    "scoreAway": "score_away",
    "actionType": "action_type",
}


def _locations(shots, require):
    """Report source zones only for verified threes. NBA legacy coordinates are tenths of a foot."""
    x, y = shots.xLegacy, shots.yLegacy
    distance = shots.shotDistance
    # The rounded court point can differ from reported distance by just
    # over 0.07 feet. The straight part of the arc ends at about 9 feet.
    left = shots.area.eq("Left Corner 3") & x.le(-219)
    right = shots.area.eq("Right Corner 3") & x.ge(219)
    corner = (left | right) & y.between(-53, 90) & distance.ge(22)
    above = shots.area.eq("Above the Break 3") & y.ge(89) & distance.ge(23.75)
    valid = (
        (corner | above)
        & x.abs().le(250)
        & y.le(888)
        & (np.hypot(x, y) / 10 - distance).abs().le(0.08)
    ).fillna(False)
    three = shots.action_type.eq("3pt")
    if require and not valid[three].all():
        raise ValueError("The three-point source area and location disagree")
    # Some two-point records contain a placeholder coordinate. Do not
    # extrapolate trustworthy three-point zones to those records.
    return shots.area.where(valid & three)


def _assists(shots, teams, players):
    linked = shots[shots.assistPersonId.notna()]
    if not (
        linked.pts.gt(0) & linked.assistPersonId.gt(0) & linked.assistPersonId.ne(linked.player_id)
    ).all():
        raise ValueError("Expected a different, credited teammate on a made field goal")
    for keys, boxes in ((GAME_KEY, teams), ([*GAME_KEY, "player_id"], players)):
        expected = boxes.set_index(keys).ast
        observed = linked.assign(player_id=linked.assistPersonId).groupby(keys).size()
        if expected.isna().any() or not expected.subtract(observed, fill_value=0).eq(0).all():
            raise ValueError("Credited assists differ from the final boxes")
    name = players.set_index([*GAME_KEY, "player_id"]).player_name
    index = pd.MultiIndex.from_frame(shots[[*GAME_KEY, "assistPersonId"]])
    return name.reindex(index).to_numpy()


def verify_scoring(actions, originals, extra=()):
    """Match the full stream. Check free throws as well as field goal attempts."""
    raw = originals.rename(columns=IDENTITY).copy()
    raw["game_id"] = raw.game_id.astype(str).str.zfill(10)
    raw["team_id"] = raw.team_id.fillna(0)
    raw["player_id"] = raw.player_id.fillna(0)
    fields = ["isFieldGoal", "shotResult", *extra]
    joined = actions.merge(
        raw[[*IDENTITY.values(), *fields]],
        on=list(IDENTITY.values()),
        sort=False,
        validate="one_to_one",
    )
    if (
        len(joined) != len(raw)
        or len(joined) != len(actions)
        or raw.duplicated(["game_id", "action_number"]).any()
        or raw.duplicated(["game_id", "source_order_number"]).any()
        or not joined.fga.eq(joined.isFieldGoal).all()
    ):
        raise ValueError("Shot and event timelines differ")
    attempts = joined[joined.fga | joined.action_type.eq("freethrow")]
    if (
        not (
            attempts.shotResult.isin(("Made", "Missed"))
            & attempts.shotResult.eq("Made").eq(attempts.pts.gt(0))
            & attempts.player_id.gt(0)
            & attempts.team_id.gt(0)
        )
        .fillna(False)
        .all()
    ):
        raise ValueError("Scoring delta conflicts with shot result or identity")
    return joined


def verified_shots(actions, originals, teams, players, *, require_location=False):
    """Enrich an already verified ordered scoring timeline before any filtering."""
    joined = verify_scoring(
        actions, originals, ("assistPersonId", "area", "xLegacy", "yLegacy", "shotDistance")
    )
    if joined.loc[~joined.fga, "assistPersonId"].notna().any():
        raise ValueError("Only a field goal can carry a credited assist")
    shots = joined[joined.fga].copy()
    shots["passer_name"] = _assists(shots, teams, players)
    shots["passer_id"] = shots.assistPersonId.astype("Int64")
    shots["assisted_fgm"] = shots.passer_id.notna()
    shots["assisted_pts"] = shots.pts.where(shots.assisted_fgm, 0)
    shots["area"] = _locations(shots, require_location)
    return shots


def select_shots(shots, scope, *, by_passer):
    """Choose attempts before constructing each subject's game contributions."""
    mask = pd.Series(True, index=shots.index)
    if by_passer:
        mask &= shots.assisted_fgm
    if scope:
        if scope.zone in AREA:
            mask &= shots.area.isin(AREA[scope.zone])
        elif scope.zone in {"two", "three"}:
            mask &= shots.fg3a.eq(scope.zone == "three")
        if scope.period:
            start, end = PERIOD_DESCRIPTOR_LOOKUP[WINDOWS[scope.period]]
            mask &= shots.period.between(start, end)
        if scope.assisted_by:
            mask &= shots.passer_id.isin(scope.assisted_by)
        if scope.clutch:
            mask &= select_clutch(shots)
    return shots[mask]
