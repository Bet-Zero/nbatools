"""Identity-safe one-to-one comparisons and many-to-one benchmarks."""

from collections import Counter
from itertools import product

import numpy as np
import pandas as pd

from nbatools.data.clubs import common_club
from nbatools.deadlines import remaining_query_work
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.study import choices
from nbatools.engine.study.table import Table, guard
from nbatools.engine.uncertainty import MAX_ALTERNATIVES, MAX_RESOLUTIONS, Samples
from nbatools.notes import Note


def lookup(facts, reference, on):
    """Return exactly one position per fact. Never fan out, even for a set."""
    if reference.empty and not len(reference):
        return np.full(len(facts), -1, dtype=int)
    if not on:
        if len(reference) != 1:
            raise UnsupportedOperation("A global benchmark must return one group.")
        return np.zeros(len(facts), dtype=int)
    keys = reference[list(on.values())]
    index = pd.MultiIndex.from_frame(keys)
    if not index.is_unique or keys.isna().any(axis=None):
        raise UnsupportedOperation("The reference keys must be unique and known.")
    return index.get_indexer(pd.MultiIndex.from_frame(facts[list(on)]))


def _expand(left, right, lidx, ridx, width):
    """Join on shared facts. Charge and isolate excess before allocating pairs."""
    a, b = choices.alternatives(left.samples), choices.alternatives(right.samples)
    targets = np.flatnonzero(np.isin(lidx, list(a)) | np.isin(ridx, list(b)))
    subject = next((key for key in ("player", "team") if key in left.keys), None)
    ids = left.keys[subject].to_numpy()[lidx] if subject else np.zeros(len(lidx), dtype=int)
    overhead = Counter()
    plans = {}
    excess = set()
    for k in targets:
        remaining_query_work()
        i, j = lidx[k], ridx[k]
        x, y = a.get(i, [i]), b.get(j, [j])
        first, second = left.samples.decisions.get(i, ()), right.samples.decisions.get(j, ())
        space = choices.union(first, second)
        # Older, non-chronological proofs can have count alternatives
        # without a decision identity. Their product is an outer bound.
        if len(x) != 1 << len(first) or len(y) != 1 << len(second):
            space = ()
        cost = (1 << len(space)) if space else len(x) * len(y)
        if cost > MAX_RESOLUTIONS:
            excess.add(ids[k])
        else:
            overhead[ids[k]] += cost - 1
        plans[k] = (first, second, space)
    for who in excess:
        overhead.pop(who, None)
    remaining = min(MAX_ALTERNATIVES, 3_000_000 // width - len(lidx))
    excess.update(choices.over_budget(overhead, remaining))
    keep = ~np.isin(ids, list(excess))
    if excess and (subject is None or not keep.any()):
        raise UnsupportedOperation(
            "Too many linked comparison alternatives. Choose fewer subjects or seasons."
        )
    omitted = {}
    if excess:
        names = left.labels.get(subject, {})
        omitted[subject] = {who: names.get(who, str(who)) for who in excess}
    decisions, more = {}, []
    positions = np.cumsum(keep) - 1
    for k in targets[keep[targets]]:
        remaining_query_work()
        i, j = lidx[k], ridx[k]
        x, y = a.get(i, [i]), b.get(j, [j])
        first, second, space = plans[k]
        if space:
            decisions[positions[k]] = space
            pairs = zip(
                np.asarray(x)[choices.project(space, first)],
                np.asarray(y)[choices.project(space, second)],
                strict=True,
            )
        else:
            pairs = product(x, y)
        more.extend((positions[k], p, q) for p, q in pairs if p != i or q != j)
    idx = np.arange(keep.sum())
    if not more:
        return keep, idx, lidx[keep], ridx[keep], decisions, omitted
    group, x, y = np.array(more, dtype=int).T
    return keep, np.r_[idx, group], np.r_[lidx[keep], x], np.r_[ridx[keep], y], decisions, omitted


def compare(stage, shape, previous):
    left, right = previous[stage.left], previous[stage.right]
    reference = lookup(left.keys, right.keys, {k: k for k in stage.on})
    # A filter or a top selection may remove either side. Expose all
    # unmatched verified keys, independently of display order or page.
    paired = (reference >= 0) & left.detail
    if len(right.keys):
        paired &= right.detail[reference]
    i = np.flatnonzero(paired)
    j = reference[paired]
    visible = left.visible[i] & right.visible[j]
    excluded = {}
    unmatched = {}
    for name, table, idx in ((stage.left, left, i), (stage.right, right, j)):
        unpaired = table.visible & table.detail
        unpaired[idx[visible]] = False
        excluded[name + "_unmatched"] = int(unpaired.sum())
        unmatched[name] = np.flatnonzero(unpaired)
    keep = visible | (left.possible[i] & right.possible[j])
    i, j = i[keep], j[keep]
    retained, group, a, b, decisions, omitted = _expand(left, right, i, j, len(shape.columns))
    i, j = i[retained], j[retained]
    keys = left.keys.iloc[i].reset_index(drop=True)
    guard(len(group) * len(shape.columns), 3_000_000, "comparison values")
    values, missing, ratios, upper, sums = {}, {}, {}, {}, {}
    for name, t, idx in ((stage.left, left, a), (stage.right, right, b)):
        for k, arr in t.values.items():
            values[name + "." + k] = arr[idx]
            missing[name + "." + k] = t.missing[k][idx]
            if k in t.upper:
                upper[name + "." + k] = t.upper[k].take(idx)
            if k in t.sums:
                sums[name + "." + k] = tuple(
                    name + "." + arg if isinstance(arg, str) else arg for arg in t.sums[k]
                )
            if k in t.ratios:
                ratios[name + "." + k] = tuple(x[idx] for x in t.ratios[k])
    samples = Samples(keys, group, np.ones(len(group), dtype=int), {}, [], decisions=decisions)
    choices.link(samples)
    meta = {"unmatched": unmatched}
    notes = []
    if omitted:
        notes.append(
            Note(
                "comparison_limit",
                "Some subjects exceeded the linked comparison budget. Narrow "
                "the seasons or subjects.",
            )
        )
    for name, source, idx in ((stage.left, left, i), (stage.right, right, j)):
        for key in (
            "from_team",
            "to_team",
            "change_date",
            "boundary_date",
            "window_size",
            "window_start",
            "window_end",
        ):
            if key not in source.meta:
                continue
            col = source.meta[key]
            field = name + "." + key if key.startswith(("window", "boundary")) else key
            meta[field] = np.array([col[n] if n < len(col) else None for n in idx])
    if "change_date" in meta:
        notes.append(
            Note(
                "observed_changes",
                "Observed team changes. Short windows are included. This comparison does not "
                "establish cause.",
            )
        )
    return Table(
        shape,
        samples,
        values,
        missing,
        left.may[a] & right.may[b],
        left.must[a] & right.must[b],
        visible[keep][retained],
        omitted=omitted,
        ratios=ratios,
        upper=upper,
        sums=sums,
        shared={stage.right + "." + k: stage.on for k in right.values},
        labels=left.labels,
        excluded=excluded,
        parents={stage.left: i, stage.right: j},
        # A league benchmark is not an additional sample for this player.
        clubs=tuple(
            common_club((left.club(x), right.club(y)))
            if {"team", "player"}.intersection(stage.on)
            else left.club(x)
            for x, y in zip(i, j, strict=True)
        ),
        parent_cases={stage.left: a, stage.right: b},
        open_keys=left.open_keys or right.open_keys,
        meta=meta,
        notes=notes,
    )


def derive(stage, shape, source):
    detail = source.detail
    return Table(
        shape,
        source.samples,
        source.values.copy(),
        source.missing.copy(),
        source.may & detail[source.samples.group],
        source.must & detail[source.samples.group],
        source.visible & detail,
        shared=source.shared.copy(),
        translations=source.translations.copy(),
        labels=source.labels,
        ratios=source.ratios.copy(),
        upper=source.upper.copy(),
        sums=source.sums.copy(),
        roster_dates=source.roster_dates,
        parents={stage.source: np.arange(len(source.keys))},
        clubs=source.clubs,
        open_keys=source.open_keys,
    )
