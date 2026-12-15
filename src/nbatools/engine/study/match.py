"""Identity-safe one-to-one comparisons and many-to-one benchmarks."""

from itertools import product

import numpy as np
import pandas as pd

from nbatools.deadlines import remaining_query_work
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.study import choices
from nbatools.engine.study.table import Table, guard
from nbatools.engine.uncertainty import Samples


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


def _expand(left, right, lidx, ridx):
    # Preserve all column dependencies within each side. Across different
    # groups an independent superset of possibilities is safe, if conservative.
    a, b = choices.alternatives(left.samples), choices.alternatives(right.samples)
    decisions = {}
    targets = np.flatnonzero(np.isin(lidx, list(a)) | np.isin(ridx, list(b)))
    more = []
    for k in targets:
        remaining_query_work()
        i, j = lidx[k], ridx[k]
        x, y = a.get(i, [i]), b.get(j, [j])
        first, second = left.samples.decisions.get(i, ()), right.samples.decisions.get(j, ())
        space = choices.union(first, second)
        if (
            space
            and len(space) <= choices.MAX_CHOICES
            and len(x) == 1 << len(first)
            and len(y) == 1 << len(second)
        ):
            # Join on the decisions both sides share. Missing samples
            # remain absent in precisely the histories that omit them.
            decisions[k] = space
            pairs = zip(
                np.asarray(x)[choices.project(space, first)],
                np.asarray(y)[choices.project(space, second)],
                strict=True,
            )
            count = 1 << len(space)
        else:
            pairs, count = product(x, y), len(x) * len(y)
        guard(len(more) + count, 100_000, "matching alternatives")
        more.extend((k, p, q) for p, q in pairs if p != i or q != j)
    idx = np.arange(len(lidx))
    if not more:
        return idx, lidx, ridx, decisions
    group, x, y = np.array(more, dtype=int).T
    return np.r_[idx, group], np.r_[lidx, x], np.r_[ridx, y], decisions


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
    keys = left.keys.iloc[i].reset_index(drop=True)
    group, a, b, decisions = _expand(left, right, i, j)
    guard(len(group) * len(shape.columns), 3_000_000, "comparison values")
    values, missing, ratios, upper = {}, {}, {}, {}
    for name, t, idx in ((stage.left, left, a), (stage.right, right, b)):
        for k, arr in t.values.items():
            values[name + "." + k] = arr[idx]
            missing[name + "." + k] = t.missing[k][idx]
            if k in t.upper:
                upper[name + "." + k] = t.upper[k].take(idx)
            if k in t.ratios:
                ratios[name + "." + k] = tuple(x[idx] for x in t.ratios[k])
    samples = Samples(keys, group, np.ones(len(group), dtype=int), {}, [], decisions=decisions)
    choices.link(samples)
    meta = {"unmatched": unmatched}
    notes = []
    for name, source, idx in ((stage.left, left, i), (stage.right, right, j)):
        for key in (
            "from_team",
            "to_team",
            "change_date",
            "window_size",
            "window_start",
            "window_end",
        ):
            if key not in source.meta:
                continue
            col = source.meta[key]
            field = name + "." + key if key.startswith("window") else key
            meta[field] = np.array([col[n] if n < len(col) else None for n in idx])
    if "change_date" in meta:
        notes.append(
            "Observed team changes. Short windows are included. This comparison does not "
            "establish cause."
        )
    return Table(
        shape,
        samples,
        values,
        missing,
        left.may[a] & right.may[b],
        left.must[a] & right.must[b],
        visible[keep],
        ratios=ratios,
        upper=upper,
        shared={stage.right + "." + k: stage.on for k in right.values},
        labels=left.labels,
        excluded=excluded,
        parents={stage.left: i, stage.right: j},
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
        parents={stage.source: np.arange(len(source.keys))},
        open_keys=source.open_keys,
    )
