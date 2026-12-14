"""Bind the earlier set or time reference once per candidate fact."""

import numpy as np
import pandas as pd

from nbatools.deadlines import remaining_query_work
from nbatools.engine.models import Presence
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


def opposing(matched, selection, stage):
    """Prove the meeting on full boxes. Subject tests apply only to the subject."""
    rows, confirmed = _candidates(matched, selection)
    first, second = stage.player_ids
    players = selection.players
    participants = players[players.player_id.isin(stage.player_ids)]
    if participants.duplicated(["player_id", "game_id"]).any():
        raise UnsupportedOperation("Head-to-head requires a unique player box in each game.")
    paired = np.zeros(len(rows), dtype=bool)
    certain = confirmed.copy()
    for subject, other in ((first, second), (second, first)):
        take = rows.player_id.eq(subject).to_numpy(dtype=bool)
        if not take.any():
            continue
        present = selection.predicate(rows[take], Presence(player_id=other, side="opponent"))
        paired[take] = present.fillna(True)
        certain[take] &= present.fillna(False).to_numpy(dtype=bool)
    selection.note(
        f"Head-to-head counts only opposing appearances in the same {stage.period or 'game'}. "
        "Filters apply to each subject separately. This does not establish shared minutes."
    )
    if (paired & ~certain).any():
        selection.note("Unresolved participation can affect both sides of a meeting.")
    return _retain(selection, rows, certain, paired)


def _boundary(ref, binding, groups, dates):
    """Classify each fact against every possible date of its selected parent."""
    key = binding.column
    values = ref.values[key]
    upper = ref.upper[key].values if key in ref.upper else values
    may = ref.may
    index = ref.samples.group[may]
    low = np.full(len(ref.keys), np.inf)
    high = np.full(len(ref.keys), -np.inf)
    np.minimum.at(low, index, values[may])
    np.maximum.at(high, index, upper[may])
    op = COMPARE[binding.op]
    known = np.isfinite(low[groups]) & np.isfinite(high[groups])
    a, b = op(dates, low[groups]), op(dates, high[groups])
    return known & a & b, ~known | a | b


def _link_cutoffs(rows, ref, binding, candidates, dates):
    """Keep games on the same side of every possible cutoff together.

    A single date chooses one prefix or suffix, never an arbitrary subset.
    Only link records that are independently confirmed before the date test.
    Missing or interval-valued dates allow every intervening cutoff.
    """
    column = binding.column
    later = binding.op in {"gt", "ge"}
    groups = rows["_boundary"].to_numpy()
    positions = np.flatnonzero(candidates)
    if not len(positions):
        return
    may = np.flatnonzero(ref.may)
    values = ref.values[column]
    parent = ref.samples.group[may]
    alternatives = pd.Series(may).groupby(parent, sort=False).indices
    decisions = np.full(len(rows), -1, dtype=int)
    levels = np.zeros(len(rows), dtype=int)
    for group, indices in pd.Series(positions).groupby(groups[positions], sort=False):
        remaining_query_work()
        ids = indices.to_numpy()
        if len(ids) < 2:
            continue
        thresholds = values[may[alternatives[group]]]
        if np.isfinite(thresholds).all() and column not in ref.upper:
            side = "left" if binding.op in {"gt", "le"} else "right"
            bins = np.searchsorted(np.sort(thresholds), dates[ids], side)
        else:
            bins = dates[ids]
        # Start at the verified intersection. A relaxation of the cutoff
        # releases the closest remaining block, then the next, and so on.
        decisions[ids] = group
        levels[ids] = 1 + np.unique(-bins if later else bins, return_inverse=True)[1]
    if (decisions >= 0).any():
        rows["_decision"] = decisions
        rows["_level"] = levels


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
            always, sometimes = _boundary(ref, binding, j, dates[take])
            certain[take] &= always
            possible[take] &= sometimes
        if ref.open_keys:
            certain[:] = False
            possible[:] = True
        disputed = np.zeros(len(rows), dtype=bool)
        if "side_disputed" in rows and set(fields) & {"team_id", "opponent_team_id", "wl", "venue"}:
            disputed = rows.side_disputed.eq(True).fillna(False).to_numpy(dtype=bool)
            certain[disputed] = False
            possible[disputed] = True
        if role == "boundary" and not ref.open_keys and not selection.windows:
            _link_cutoffs(rows, ref, binding, must & possible & ~certain & ~disputed, dates)
        uncertain = int(np.count_nonzero(may & possible & ~certain))
        excluded = int(np.count_nonzero(may & ~possible))
        selection.note(
            f"Matched {binding.stage} by {', '.join(binding.on) or 'global reference'}. "
            f"{excluded} outside scope, {uncertain} unresolved."
        )
        must &= certain
        may &= possible
    return _retain(selection, rows, must, may)
