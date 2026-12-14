"""Bind the earlier set or time reference once per candidate fact."""

import numpy as np
import pandas as pd

from nbatools.engine.qualification import GROUP_FIELDS
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.stat_lines import COMPARE
from nbatools.engine.study.match import lookup


def _candidates(matched, selection):
    if selection.unresolved is None:
        return matched.copy(deep=False), np.ones(len(matched), dtype=bool)
    rows = pd.concat([matched, selection.unresolved])
    return rows, np.arange(len(rows)) < len(matched)


def _retain(selection, rows, must, may):
    optional = may & ~must
    selection.unresolved = rows[optional] if optional.any() else None
    return rows[must].copy(deep=False)


def opposing(matched, selection, stage, source):
    """Both selected appearances must be on opposite sides of the same game."""
    rows, confirmed = _candidates(matched, selection)
    first, second = stage.player_ids
    want = rows.player_id.map({first: second, second: first})
    if rows.duplicated(["player_id", "game_id"]).any():
        raise UnsupportedOperation("Head-to-head requires a unique player box in each game.")
    other = lookup(rows.assign(other=want), rows, {"game_id": "game_id", "other": "player_id"})
    paired = other >= 0
    if len(rows):
        team = rows.team_id.to_numpy()
        opponent = rows.opponent_team_id.to_numpy()
        verified = (team == opponent[other]) & (team[other] == opponent)
        disputed = np.zeros(len(rows), dtype=bool)
        if "side_disputed" in rows:
            disputed = rows.side_disputed.eq(True).fillna(False).to_numpy(dtype=bool)
            disputed = disputed | disputed[other]
        paired &= verified | disputed
        certain = confirmed & confirmed[other] & paired & ~disputed
    else:
        certain = paired
    selection.note(
        "Head-to-head counts only opposing appearances in the same game. "
        "It does not establish shared minutes."
    )
    if (paired & ~certain).any():
        selection.note("Unresolved participation can affect both sides of a meeting.")
    return _retain(selection, rows, certain, paired)


def bind_games(stage, matched, selection, previous):
    rows, must = _candidates(matched, selection)
    may = np.ones(len(rows), dtype=bool)
    for role, binding in (("member", stage.member), ("boundary", stage.boundary)):
        if not binding:
            continue
        ref = previous[binding.stage]
        if ref.rating_date and stage.end_date and stage.end_date < ref.rating_date:
            raise UnsupportedOperation(
                "Final ratings cannot establish an earlier ranking. Choose a completed period."
            )
        fields = {GROUP_FIELDS.get(k, k): v for k, v in binding.on.items()}
        if "month" in fields:
            rows["month"] = rows.game_date.dt.strftime("%Y-%m")
        if "decade" in fields:
            rows["decade"] = rows.season.str[:3] + "0s"
        idx = lookup(rows, ref.keys, fields)
        rows["_" + role] = idx
        matched_keys = idx >= 0
        take = np.flatnonzero(matched_keys)
        certain = np.zeros(len(rows), dtype=bool)
        possible = np.zeros(len(rows), dtype=bool)
        j = idx[take]
        detail = ref.detail[j]
        certain[take] = ref.visible[j] & ref.assured[j] & detail
        possible[take] = ref.possible[j] & detail
        if role == "boundary":
            dates = rows.game_date.to_numpy(dtype="datetime64[D]").astype(int)
            known = ~(ref.changes[binding.column][j] | ref.missing[binding.column][j])
            passes = COMPARE[binding.op](dates[take], ref.values[binding.column][j])
            certain[take] &= known & passes
            possible[take] &= ~known | passes
        if ref.open_keys:
            certain[:] = False
            possible[:] = True
        if "side_disputed" in rows and set(fields) & {"team_id", "opponent_team_id", "wl", "venue"}:
            disputed = rows.side_disputed.eq(True).fillna(False).to_numpy(dtype=bool)
            certain[disputed] = False
            possible[disputed] = True
        uncertain = int(np.count_nonzero(may & possible & ~certain))
        excluded = int(np.count_nonzero(may & ~possible))
        selection.note(
            f"Matched {binding.stage} by {', '.join(binding.on) or 'global reference'}. "
            f"{excluded} outside scope, {uncertain} unresolved."
        )
        must &= certain
        may &= possible
    return _retain(selection, rows, must, may)
