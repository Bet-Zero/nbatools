"""Regroup the full selected table. Keep a single lineage edge per child."""

from collections import defaultdict
from fractions import Fraction
from itertools import product
from math import isfinite, prod
from statistics import median, pstdev

import numpy as np
import pandas as pd

from nbatools.data.clubs import common_club
from nbatools.deadlines import remaining_query_work
from nbatools.engine.groups import Batch
from nbatools.engine.selection import UnsupportedOperation
from nbatools.engine.study import choices as paths
from nbatools.engine.study.intervals import Upper
from nbatools.engine.study.table import Table, guard
from nbatools.engine.uncertainty import MAX_RESOLUTIONS, MAX_WORK, Samples
from nbatools.notes import Note
from nbatools.statistics.arithmetic import fraction


def _value(table, key, i):
    return fraction(table.values[key], table.ratios.get(key), i)


def _amount(table, metric, i):
    weighted = metric.weight and metric.weight != "equal"
    weight = _value(table, metric.weight, i) if weighted else 1
    return (_value(table, metric.column, i) * weight, weight) if weight else (0, 0)


def _compact(metric, table, children, fixed, choices, budget):
    """Compute the possible sufficient statistics, merging identical totals.

    Distinct counts need only the subset of keys present for sure and the union
    of possible keys. Counts, sums and weighted means are additive before division.
    A thousand alternative rosters can therefore yield very few different answers.
    """
    op = metric.op
    if op in {"count", "distinct"}:
        selected = children[table.possible[children]]
        confirmed = children[table.assured[children]]

        def size(ids):
            return len(ids) if op == "count" else table.keys[metric.column].iloc[ids].nunique()

        low, high = size(confirmed), size(selected)
        if op == "count" and table.roster_dates is not None and high > low:
            # One player can belong to only one club on a given roster
            # date. Preserve multiple games for that club (doubleheaders).
            days = table.roster_dates.iloc[selected]
            if days.notna().all() and days.duplicated().any():
                schedule = table.keys.iloc[selected].assign(day=days)
                sizes = schedule.groupby(["day", "team"], observed=True).size()
                ceiling = int(sizes.groupby(level=0).max().sum())
                if ceiling >= low:
                    high = ceiling
        if high - low > MAX_RESOLUTIONS or high - low > budget:
            return None, 0
        return [(k, k or np.nan) for k in range(low, high + 1)], high - low + 1
    if op not in {"mean", "sum"}:
        return None, 0
    cost = len(children)

    def credit(i):
        if i < 0:
            return (0, 0, 0)
        if metric.weight and metric.weight != "equal":
            weight = table.values[metric.weight][i]
            if weight < 0:
                raise UnsupportedOperation("Use nonnegative volume weights.")
            if table.missing[metric.weight][i] or not np.isfinite(weight):
                return None
            if not weight:
                return (0, 0, 1)
        if table.missing[metric.column][i] or not np.isfinite(table.values[metric.column][i]):
            return None
        x, y = _amount(table, metric, i)
        return x, y, 1

    total = mass = 0
    for i in fixed:
        part = credit(i)
        if part is None:
            return None, cost
        total += part[0]
        mass += part[1]
    states = {(total, mass, len(fixed))}
    for option in choices:
        remaining_query_work()
        parts = {credit(i) for i in option}
        cost += len(states) * len(parts)
        if None in parts or cost > budget:
            return None, cost
        more = set()
        for a, b, c in states:
            for x, y, z in parts:
                more.add((a + x, b + y, c + z))
                if len(more) > MAX_RESOLUTIONS:
                    return None, cost
        states = more
    return [(n, (x if op == "sum" else x / y) if y else np.nan) for x, y, n in sorted(states)], cost


def _measure(metric, table, rows):
    # None is an undefined result on known evidence. A missing input can
    # still change eligibility and any later calculations.
    op, col = metric.op, metric.column
    if not len(rows):
        return np.nan, False
    if op == "count":
        return len(rows), False
    if op == "distinct":
        return len(np.unique(table.keys[col].to_numpy()[table.samples.group[rows]])), False
    vals = table.values[col][rows]
    missing = table.missing[col][rows]
    if metric.weight and metric.weight != "equal":
        weights = table.values[metric.weight][rows]
        if np.any(weights < 0):
            raise UnsupportedOperation("Use nonnegative volume weights.")
        if table.missing[metric.weight][rows].any() or np.any(~np.isfinite(weights)):
            return np.nan, True
        keep = weights > 0
        if not keep.any():
            return np.nan, False
        vals, weights, missing = vals[keep], weights[keep], missing[keep]
        if missing.any():
            return np.nan, True
        if np.isnan(vals).any():
            return np.nan, False
        credits = [_amount(table, metric, i) for i, take in zip(rows, keep, strict=True) if take]
        return sum(x for x, _ in credits) / sum(y for _, y in credits), False
    if missing.any():
        return np.nan, True
    if np.isnan(vals).any():
        return np.nan, False
    # Pass exact inputs through the middle pair and extrema too. Rounding
    # those to binary floats first can break a later equality or a tied rank.
    exact = (_value(table, col, i) for i in rows)
    if op in {"sum", "mean"}:
        total = sum(exact)
        return total if op == "sum" else total / len(rows), False
    reduction = {"median": median, "sd": pstdev, "min": min, "max": max}[op]
    return reduction(exact), False


def _joint_choices(source, groups):
    """Project linked alternatives onto each downstream group.

    A different row can win in each resolution of an ordered sample. Preserve
    the whole selected subset (including ties or the empty set) as one option.
    Independent eligibility gaps still use the conservative per-child bounds.
    """
    if not source.samples.joint or source.open_keys:
        return {}
    owner = np.full(len(source.keys), -1, dtype=int)
    for i, children in enumerate(groups):
        owner[children] = i
    linked = defaultdict(list)
    for block in source.samples.joint:
        remaining_query_work()
        parents = owner[block[0]]
        order = np.argsort(parents, kind="stable")
        for cols in np.split(order, np.flatnonzero(np.diff(parents[order])) + 1):
            parent = parents[cols[0]]
            if parent < 0 or len(cols) < 2:
                continue
            cases = block[:, cols]
            if np.any(source.may[cases] != source.must[cases]):
                continue
            linked[parent].append(cases)
    return linked


def _group_choices(table, children, options, blocks):
    fixed = []
    choices = []
    linked = []
    covered = set()
    for block in blocks:
        covered.update(block[0])
        linked.append([row[table.must[row]] for row in block])
    for i in children:
        if i in covered:
            continue
        branch = [j for j in options.get(i, [i]) if table.may[j]]
        if not table.assured[i]:
            branch.append(-1)
        if len(branch) == 1:
            if branch[0] >= 0:
                fixed.append(branch[0])
        else:
            choices.append(branch)
    return fixed, choices, linked


def _joint_history(source, children, options, budget):
    """Select all children together under each bounded assignment."""
    if source.open_keys or not source.samples.decisions:
        return
    spaces = source.samples.decisions
    domain = ()
    for i in children:
        if i in options and i not in spaces:
            return
        if i not in spaces and not source.assured[i]:
            return
        domain = paths.union(domain, spaces.get(i, ()))
        if (1 << len(domain)) > MAX_RESOLUTIONS:
            return
    if not domain or len(children) * (1 << len(domain)) > budget:
        return
    cases = np.empty((1 << len(domain), len(children)), dtype=int)
    for j, i in enumerate(children):
        if i in options:
            cases[:, j] = np.asarray(options[i])[paths.project(domain, spaces[i])]
        else:
            cases[:, j] = i
    if np.any(source.must[cases] != source.may[cases]):
        return
    return domain, cases


def _group_clubs(source, names, groups, parents):
    if not {"team", "player"}.intersection(names):
        return ()
    # A team game must have actual contributors. An optional credit can
    # preserve that identity only when its own box confirms the same side.
    sides = (
        source.meta.get("possible_teams")
        if ({"team", "game"} <= set(names) and "player" not in names and not source.open_keys)
        else None
    )
    return tuple(
        common_club(source.club(i) or sides.get(i) for i in children)
        if sides and len(known)
        else common_club(source.club(i) for i in children)
        for children, known in zip(groups, parents, strict=True)
    )


def aggregate(stage, shape, source):
    ids = np.flatnonzero((source.possible | source.visible) & source.detail)
    names = list(stage.by)
    # For a scalar count, an observed empty set is evidence of zero.
    # This never invents a group key or fills an unknown measurement.
    count_empty = stage.count_empty
    if not names:
        groups = [ids] if len(ids) or count_empty else []
        keys = pd.DataFrame(index=range(len(groups)))
    elif len(ids):
        selected = source.keys.iloc[ids]
        batch = Batch.grouped(selected, names)
        groups = [ids[batch.positions(i)] for i in range(len(batch.starts))]
        keys = selected[names].iloc[batch.index[batch.starts]].reset_index(drop=True)
    else:
        keys = source.keys[names].iloc[:0]
        groups = []
    n = len(keys)
    guard(len(ids) * len(stage.metrics), 1_000_000, "summary inputs")
    alternatives_by_group = paths.alternatives(source.samples)
    decisions = {}
    blocks = _joint_choices(source, groups)
    values = {m.id: [] for m in stage.metrics}
    missing = {m.id: [] for m in stage.metrics}
    indexes = []
    counts = []
    possible = []
    assured = []
    parents = []
    work = 0
    widened = False
    maxima = {}
    bounded = {
        k
        for m in stage.metrics
        if m.op not in {"count", "distinct"}
        for k in (m.column, m.weight)
        if k in source.upper
    }

    def append(i, rows, open_case=False):
        for m in stage.metrics:
            value, unknown = (np.nan, True) if open_case else _measure(m, source, rows)
            if count_empty and not len(rows) and not unknown:
                value = 0
            values[m.id].append(value)
            missing[m.id].append(unknown)
        indexes.append(i)
        counts.append(len(rows))
        possible.append(open_case or count_empty or bool(len(rows)))
        assured.append(count_empty or bool(len(rows)))

    for i, children in enumerate(groups):
        if i % 128 == 0:
            remaining_query_work()
        rows = children[source.visible[children]]
        parents.append(rows)
        append(i, rows)
    for i, children in enumerate(groups):
        if i % 128 == 0:
            remaining_query_work()
        if not source.open_keys and all(
            source.assured[j] and j not in alternatives_by_group for j in children
        ):
            continue
        fixed, choices, linked = _group_choices(
            source, children, alternatives_by_group, blocks.get(i, ())
        )
        if any(source.changes[k][children].any() for k in bounded):
            # Re-aggregating intervals can alter a statistic even when every
            # child is present. A count depends only on child membership.
            append(i, fixed, True)
            widened = True
            continue
        history = _joint_history(
            source, children, alternatives_by_group, (MAX_WORK - work) // len(stage.metrics)
        )
        if history is not None and len(indexes) + len(history[1]) <= 200_000:
            domain, cases = history
            decisions[i] = domain
            work += cases.size * len(stage.metrics)
            # Primary output already represents case zero.
            for subset in cases[1:]:
                append(i, subset[source.must[subset]])
            continue
        if not source.open_keys and not linked and len(stage.metrics) == 1:
            metric = stage.metrics[0]
            compact, cost = _compact(metric, source, children, fixed, choices, MAX_WORK - work)
            work += cost
            if compact is not None and len(indexes) + len(compact) <= 200_000:
                # Repeated benchmark matches must not multiply a scalar's
                # hundreds of alternatives by a league's worth of groups.
                if count_empty:
                    compact = [(nrow, v if nrow else 0) for nrow, v in compact]
                if len(compact) > 32:
                    finite = [v for nrow, v in compact if (nrow or count_empty) and isfinite(v)]
                    compact = list(
                        {(int(nrow > 0), np.nan) for nrow, v in compact if not isfinite(v)}
                    )
                    if finite:
                        maxima[len(indexes)] = max(finite)
                        compact.insert(0, (1, min(finite)))
                for amount, value in compact:
                    indexes.append(i)
                    counts.append(amount)
                    possible.append(count_empty or amount > 0)
                    assured.append(count_empty or amount > 0)
                    values[metric.id].append(value)
                    missing[metric.id].append(False)
                continue
        count = prod(map(len, choices)) * prod(map(len, linked))
        cost = count * len(children) * len(stage.metrics)
        if (
            source.open_keys
            or count > MAX_RESOLUTIONS
            or work + cost > MAX_WORK
            or len(indexes) + count > 200_000
        ):
            widened = True
            append(i, fixed, True)
            continue
        work += cost
        for k, add in enumerate(product(*choices, *linked)):
            if k % 128 == 0:
                remaining_query_work()
            rows = [*fixed, *(j for j in add[: len(choices)] if j >= 0)]
            for subset in add[len(choices) :]:
                rows.extend(subset)
            append(i, rows)
    samples = Samples(keys, np.array(indexes, dtype=int), np.array(counts, dtype=int), {}, [])

    samples.decisions = decisions
    paths.link(samples)

    def basis(items):
        if any(isinstance(v, Fraction) for v in items):
            return (
                np.array(
                    [v.numerator if isinstance(v, Fraction) else 0 for v in items], dtype=object
                ),
                np.array(
                    [v.denominator if isinstance(v, Fraction) else 1 for v in items], dtype=object
                ),
            )

    ratios = {k: parts for k, v in values.items() if (parts := basis(v)) is not None}
    upper = {}
    if maxima:
        key = stage.metrics[0].id
        endpoints = [maxima.get(j, x) for j, x in enumerate(values[key])]
        upper[key] = Upper(np.asarray(endpoints, dtype=float), basis(endpoints))
    table = Table(
        shape,
        samples,
        {k: np.asarray(v, dtype=float) for k, v in values.items()},
        {k: np.asarray(v, dtype=bool) for k, v in missing.items()},
        np.array(possible, dtype=bool),
        np.array(assured, dtype=bool),
        np.array(assured[:n], dtype=bool),
        labels=source.labels,
        ratios=ratios,
        upper=upper,
        parents={stage.source: parents},
        # Reuse the same sparse case index to verify exact contributors
        # when paging a summary. This stays local to the response.
        meta={"input_cases": alternatives_by_group}
        if alternatives_by_group and any(m.op in {"min", "max"} for m in stage.metrics)
        else {},
        clubs=_group_clubs(source, names, groups, parents),
        open_keys=source.open_keys,
    )
    if maxima:
        table.note(
            Note(
                "inclusive_bounds",
                "Large sets of possible values use inclusive bounds, including interior values.",
            )
        )
    if widened:
        table.note(
            Note(
                "bounded_inputs", "Some aggregate inputs have only bounds. Their values may change."
            )
        )
    return table
