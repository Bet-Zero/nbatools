"""Compact, overlapping appearance windows on additive box-score inputs.

Each endpoint is a slice of a shared ordered index. Only the neighborhood
of a disputed turn needs alternative slices. The ordinary measure, sample,
rank and inspection code consumes the same group interface as other clocks.
"""

from collections import Counter

import numpy as np
import pandas as pd

from nbatools.deadlines import remaining_query_work
from nbatools.engine.groups import Batch
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.stat_lines import calculate, totals_for
from nbatools.engine.study import choices as decisions
from nbatools.engine.study.history import MAX_TIMELINE_ROWS, MAX_WINDOW_ROWS
from nbatools.engine.study.table import guard
from nbatools.engine.uncertainty import Samples
from nbatools.notes import Note
from nbatools.statistics.studies import DISTRIBUTIONS, GAME_MEASURES


def supported(stage, selection):
    w = stage.window
    if not w or w.mode not in {"rolling", "running"} or w.clock != "appearance":
        return False
    grouping = {stage.subject}
    if w.reset == "season":
        grouping.add("season")
    # Splits and post-window predicates can leave holes in a slice. Keep
    # the general grouping path for those and for non-additive statistics.
    unknown = selection.unresolved
    return (
        set(stage.groups) == grouping
        and w.reset != "career"
        and not (w.after or w.max_gap or w.min_age or w.max_age)
        and not (stage.bands or stage.grid or stage.subtotals or stage.minimums)
        and all(
            GAME_MEASURES[k].calculation not in DISTRIBUTIONS
            and "minutes" not in GAME_MEASURES[k].inputs
            for k in stage.measures
        )
        and (unknown is None or "_constraints" not in unknown)
    )


class Spans(Batch):
    def reduce(self, values, operation=np.add):
        """Dates are ordered. Use exact prefix differences for integer counts."""
        stop = self.starts + self.lengths
        if operation == np.minimum:
            return values[self.index[stop - 1]]
        if operation == np.maximum:
            return values[self.index[self.starts]]
        ordered = values[self.index]
        valid = np.isfinite(ordered)
        total = np.r_[0, np.cumsum(np.where(valid, ordered, 0))]
        result = total[stop] - total[self.starts]
        if not valid.all():
            gaps = np.r_[0, np.cumsum(~valid)]
            result = np.where(gaps[stop] == gaps[self.starts], result, np.nan)
        return result


def _regions(optional, partitions, size):
    """After size confirmed turns a disputed turn affects no future window."""
    pending = np.flatnonzero(optional)
    if not len(pending):
        return
    cuts = np.diff(partitions[pending]) != 0
    if size:
        cuts |= np.diff(pending) > size
    for cluster in np.split(pending, np.flatnonzero(cuts) + 1):
        remaining_query_work()
        start, end = np.searchsorted(
            partitions, [partitions[cluster[0]], partitions[cluster[0]] + 1]
        )
        if size:
            start = max(start, cluster[0] - size + 1)
            end = min(end, cluster[-1] + size)
        yield cluster, start, end


def _slices(stage, rows, by, size):
    """Lay out the confirmed sample first, followed by sparse alternatives."""
    groups = rows.groupby(by, sort=False, observed=True)
    partitions = groups.ngroup().to_numpy(dtype=int)
    optional = rows.pop("_optional").to_numpy()
    primary = np.flatnonzero(~optional)
    observed = rows.iloc[primary].groupby(by, sort=False, observed=True)
    turn = observed.cumcount().to_numpy() + 1
    rows.loc[primary, "ordinal"] = turn
    rows.loc[primary, "gap"] = observed.game_date.diff().dt.days
    rows["window"] = rows.game_id
    component = np.full(len(rows), -1, dtype=int)
    cases = {}
    index, starts, lengths, variants = [], [], [], []
    used = 0

    def add(ids, counts, first, case):
        nonlocal used
        eligible = (counts >= (size or 1)) & (ids >= first)
        used += len(ids)
        index.append(ids[::-1])
        starts.append(used - 1 - np.flatnonzero(eligible))
        lengths.append(counts[eligible] if not size else np.full(eligible.sum(), size))
        variants.append(np.full(eligible.sum(), case))

    add(primary, turn, 0, 0)
    for block, (choices, start, end) in enumerate(_regions(optional, partitions, size)):
        cases[block] = tuple(decisions.facts(stage, rows.iloc[choices]))
        variants_count = 1 << len(choices)
        component[choices[0] : end] = block
        guard(used + (end - start) * (variants_count - 1), MAX_WINDOW_ROWS, "window references")
        candidates = np.arange(start, end)
        bits = np.zeros(len(candidates), dtype=int)
        bits[choices - start] = 1 << np.arange(len(choices))
        for case in range(1, variants_count):
            ids = candidates[(bits == 0) | ((bits & case) != 0)]
            add(ids, np.arange(1, len(ids) + 1), choices[0], case)

    batch = Spans(np.concatenate(index), np.concatenate(starts), np.concatenate(lengths))
    endpoints = batch.index[batch.starts]
    return batch, np.concatenate(variants), component[endpoints], cases


def _competitive(stage, rows, keys, batch, fixed):
    """Discard only fixed windows proved below every relevant tied cutoff.

    A top K of unaffected windows gives an outer threshold. Also retain
    competitors down to the worst score of every potential winner, so even
    the displayed leader's *worst* rank and tie bounds remain unchanged.
    """
    rule = stage.rank
    if (
        not rule
        or not rule.top
        or rule.percentile
        or stage.having
        or rule.column not in {"games", *stage.measures}
        or "window" in rule.within
    ):
        return np.ones(len(keys), dtype=bool)
    spec = GAME_MEASURES[rule.column]
    totals = totals_for(batch, rows, set(spec.inputs) - {"wl"})
    if "wl" in spec.inputs:
        totals["wl"] = batch.outcomes(rows)[0]
    samples = Samples(keys, np.arange(len(keys)), batch.lengths, totals, [])
    values, missing = calculate(samples, [spec])
    if missing[rule.column].any():
        return np.ones(len(keys), dtype=bool)
    score = values[rule.column].astype(float)
    if rule.order == "desc":
        score = -score
    fields = [stage.subject + "_id" if k == stage.subject else k for k in rule.within]
    peer = (
        keys.groupby(fields, observed=True).ngroup().to_numpy()
        if fields
        else np.zeros(len(keys), dtype=int)
    )
    stable = np.flatnonzero(fixed & np.isfinite(score))
    order = stable[np.lexsort((score[stable], peer[stable]))]
    n = np.bincount(peer[order], minlength=peer.max() + 1)
    enough = n >= rule.top
    limit = np.full(len(n), np.inf)
    limit[enough] = score[order[(n.cumsum() - n + rule.top - 1)[enough]]]
    endpoints = batch.index[batch.starts]
    best = np.full(len(rows), np.inf)
    np.fmin.at(best, endpoints, score)
    possible = (best[endpoints] <= limit[peer]) & np.isfinite(score)
    np.maximum.at(limit, peer[possible], score[possible])
    return ~fixed | ~(score > limit[peer])


def windows(stage, matched, selection):
    """Return compact group keys and slices, preserving the verified drill order."""
    optional = selection.unresolved
    count = len(matched) + (len(optional) if optional is not None else 0)
    guard(count, MAX_TIMELINE_ROWS, "chronological records")
    rows = matched.assign(_optional=False)
    if optional is not None:
        if "side_disputed" in optional and optional.side_disputed.eq(True).any():
            selection.uncertain = True
            selection.note(Note("chronology", "Unverified team assignment may change chronology."))
        rows = pd.concat([rows, optional.assign(_optional=True)], ignore_index=True)
        selection.unresolved = None
    by = [k + "_id" if k == stage.subject else k for k in stage.groups]
    rows = rows.sort_values([*by, "game_date", "game_id"], ignore_index=True)
    if optional is not None:
        subject = stage.subject + "_id"
        partitions = rows.groupby(by, sort=False, observed=True).ngroup().to_numpy()
        excess = set()
        overhead = Counter()
        for cluster, start, end in _regions(
            rows._optional.to_numpy(), partitions, stage.window.size
        ):
            who = rows[subject].iat[cluster[0]]
            if len(cluster) > decisions.MAX_CHOICES:
                excess.add(who)
            else:
                overhead[who] += (end - start) * ((1 << len(cluster)) - 1)
        for who in excess:
            overhead.pop(who, None)
        primary = (~rows._optional & ~rows[subject].isin(excess)).sum()
        excess.update(decisions.over_budget(overhead, MAX_WINDOW_ROWS - primary))
        if excess:
            keep = ~rows[subject].isin(excess)
            if not keep.any():
                raise UnsupportedOperation(
                    f"Too many overlapping disputed appearances ({decisions.MAX_CHOICES} maximum) "
                    "or window references. "
                    "Choose a shorter window or fewer seasons."
                )
            decisions.omit(
                stage,
                selection,
                rows,
                excess,
                "the limit of eight linked disputes or the window reference budget",
            )
            rows = rows[keep].reset_index(drop=True)
    batch, cases, blocks, sizes = _slices(stage, rows, by, stage.window.size)
    keys = rows[[*by, "window"]].iloc[batch.index[batch.starts]].reset_index(drop=True)
    keys["_case"] = cases
    # Bounds on materialized groups apply after rejecting provably dominated
    # endpoints. The scan itself is bounded by the reference budget above.
    if len(keys) > 100_000 and not selection.uncertain:
        take = _competitive(stage, rows, keys, batch, blocks == -1)
        if not take.all():
            batch = Spans(batch.index, batch.starts[take], batch.lengths[take])
            keys, blocks = keys.loc[take].reset_index(drop=True), blocks[take]
            selection.note(
                Note(
                    "unranked_windows",
                    f"{int((~take).sum())} fixed windows cannot reach the requested ranks.",
                )
            )
    guard(len(keys), 100_000, "window endpoints")
    order = keys.sort_values(["_case", *by, "window"], kind="stable").index.to_numpy()
    batch = Spans(batch.index, batch.starts[order], batch.lengths[order])
    keys["_component"] = blocks
    selection.note(
        Note(
            "window_dates",
            "Windows end on selected game dates. IDs identify endpoint games. Overlapping "
            "stretches share games.",
        )
    )
    return rows, batch, keys.iloc[order].reset_index(drop=True), sizes
