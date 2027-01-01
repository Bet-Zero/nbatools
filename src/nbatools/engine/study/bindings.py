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
from nbatools.engine.uncertainty import MAX_WORK
from nbatools.notes import Note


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
        Note(
            "opposed",
            f"Head-to-head counts only opposing appearances in the same {stage.period or 'game'}. "
            "Filters apply to each subject separately. This does not establish shared minutes.",
        )
    )
    if (paired & ~certain).any():
        selection.note(
            Note(
                "uncertain_opposed", "Unresolved participation can affect both sides of a meeting."
            )
        )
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


def boundary_context(table, binding, ref):
    """Disclose a single date only when these group keys imply one settled marker."""
    if (
        not len(table.keys)
        or ref.open_keys
        or not set(binding.on).issubset(table.keys)
        or not len(ref.keys)
    ):
        return
    idx = lookup(table.keys, ref.keys, binding.on)
    key = binding.column
    dates = ref.values[key][idx]
    confirmed = (
        (idx >= 0)
        & ref.assured[idx]
        & ref.detail[idx]
        & ~ref.missing[key][idx]
        & ~ref.changes[key][idx]
        & np.isfinite(dates)
    )
    if confirmed.any():
        markers = np.full(len(idx), np.datetime64("NaT", "D"))
        markers[confirmed] = dates[confirmed].astype("datetime64[D]")
        table.meta["boundary_date"] = markers


def _constraints(ref, binding, groups, positions, dates, rules):
    """Project each reference's membership and date onto the same facts.

    A date that was never reached releases no games in that history.
    When a reference has only bounds, no individual date is a witness.
    """
    unresolved = []
    paths = ref.samples.decisions
    variants = choices.alternatives(ref.samples)
    # Charge before projecting a single reference. Preserve the independent
    # bindings even if one large history would use up the entire budget.
    keys, counts = np.unique(groups[positions], return_counts=True)
    costs = {
        k: int(count) * len(variants[k])
        for k, count in zip(keys, counts, strict=True)
        if k in paths
    }
    excess = choices.over_budget(costs, MAX_WORK)
    memberships = {}
    for n, i in enumerate(positions):
        if n % 256 == 0:
            remaining_query_work()
        key = groups[i]
        if key not in paths or key in excess:
            unresolved.append(i)
            continue
        if dates is None and key in memberships:
            rules[i] = (*rules.get(i, ()), memberships[key])
            continue
        cases = variants[key]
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
        constraint = choices.predicate(paths[key], active)
        if dates is None:
            memberships[key] = constraint
        rules[i] = (*rules.get(i, ()), constraint)
    return unresolved, bool(excess)


def bind_games(stage, matched, selection, previous):
    rows, must = _candidates(matched, selection)
    may = np.ones(len(rows), dtype=bool)
    disputed_input = ~must
    constraints = {}
    incomplete = np.zeros(len(rows), dtype=bool)
    limited = False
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
            unlinked, over_budget = _constraints(
                ref,
                binding,
                idx,
                np.flatnonzero(may & possible & ~certain & ~disputed),
                dates,
                constraints,
            )
            limited |= over_budget
            # If a linked cohort is too large to resolve its cutoff, a
            # subject cannot independently qualify on a subset of its games.
            incomplete[unlinked] = True
            if role == "boundary":
                incomplete |= disputed
        else:
            disputed_input |= possible & ~certain
        uncertain = int(np.count_nonzero(may & possible & ~certain))
        excluded = int(np.count_nonzero(may & ~possible))
        selection.note(
            Note(
                "population",
                f"Matched {binding.stage} by {', '.join(binding.on) or 'global reference'}. "
                f"{excluded} outside scope, {uncertain} unresolved.",
                key=binding.stage,
            )
        )
        must &= certain
        may &= possible
    if (incomplete & may).any():
        field = stage.subject + "_id"
        blocked = rows.loc[incomplete & may, field].unique()
        reason = "an unresolved reference date or membership"
        if limited:
            reason += " (linked calculation limit)"
        choices.omit(stage, selection, rows, blocked, reason)
        may &= ~rows[field].isin(blocked).to_numpy()
        must &= may
    if constraints:
        rows["_constraints"] = [constraints.get(i, ()) for i in range(len(rows))]
        rows["_disputed"] = disputed_input
    return _retain(selection, rows, must, may)
