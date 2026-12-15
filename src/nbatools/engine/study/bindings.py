"""Bind the earlier set or time reference once per candidate fact."""

import numpy as np
import pandas as pd

from nbatools.deadlines import remaining_query_work
from nbatools.engine.models import Presence
from nbatools.engine.qualification import GROUP_FIELDS
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.stat_lines import COMPARE
from nbatools.engine.study import choices
from nbatools.engine.study.match import lookup
from nbatools.engine.study.table import guard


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


def _constraints(ref, binding, groups, positions, dates, rules):
    """Project each reference's membership and date onto the same facts.

    A date that was never reached releases no games in that history.
    When a reference has only bounds, no individual date is a witness.
    """
    unresolved = []
    paths = ref.samples.decisions
    variants = choices.alternatives(ref.samples)
    work = 0
    for n, i in enumerate(positions):
        if n % 256 == 0:
            remaining_query_work()
        key = groups[i]
        if key not in paths:
            unresolved.append(i)
            continue
        cases = variants[key]
        work += len(cases)
        guard(work, 2_000_000, "linked reference tests")
        active = ref.may[cases]
        if np.any(active != ref.must[cases]):
            unresolved.append(i)
            continue
        if dates is not None:
            values = ref.values[binding.column][cases]
            if not np.isfinite(values[active]).all() or (
                binding.column in ref.upper
                and np.any(ref.upper[binding.column].values[cases][active] != values[active])
            ):
                unresolved.append(i)
                continue
            active &= COMPARE[binding.op](dates[i], values)
        rules[i] = (*rules.get(i, ()), (paths[key], active))
    return unresolved


def bind_games(stage, matched, selection, previous):
    rows, must = _candidates(matched, selection)
    may = np.ones(len(rows), dtype=bool)
    disputed_input = ~must
    constraints = {}
    incomplete = np.zeros(len(rows), dtype=bool)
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
        dates = None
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
        if role == "boundary" or ref.samples.decisions:
            unlinked = _constraints(
                ref,
                binding,
                idx,
                np.flatnonzero(may & possible & ~certain & ~disputed),
                dates,
                constraints,
            )
            if role == "boundary":
                incomplete[unlinked] = True
                incomplete |= disputed
            else:
                disputed_input[unlinked] = True
        else:
            disputed_input |= possible & ~certain
        uncertain = int(np.count_nonzero(may & possible & ~certain))
        excluded = int(np.count_nonzero(may & ~possible))
        selection.note(
            f"Matched {binding.stage} by {', '.join(binding.on) or 'global reference'}. "
            f"{excluded} outside scope, {uncertain} unresolved."
        )
        must &= certain
        may &= possible
    if (incomplete & may).any():
        field = stage.subject + "_id"
        blocked = rows.loc[incomplete & may, field].unique()
        choices.omit(stage, selection, rows, blocked, "an unresolved time reference")
        may &= ~rows[field].isin(blocked).to_numpy()
        must &= may
    if constraints:
        rows["_constraints"] = [constraints.get(i, ()) for i in range(len(rows))]
        rows["_disputed"] = disputed_input
    return _retain(selection, rows, must, may)
