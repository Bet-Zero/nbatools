"""Bound large sets of scalar results through later arithmetic and tests.

Keep endpoint fractions so an additional formula doesn't round the bound.
For an unlocated credit, even the preview can have bounds. Its point value
stays marked missing and must never be rendered as either endpoint.
"""

from dataclasses import dataclass
from itertools import product

import numpy as np

from nbatools.data.period_samples import credit_limits
from nbatools.engine.stat_lines import COMPARE
from nbatools.engine.stat_lines import calculate as measures
from nbatools.engine.uncertainty import Samples
from nbatools.statistics.arithmetic import arithmetic, game_ratios
from nbatools.statistics.studies import point_difference


@dataclass
class Upper:
    values: np.ndarray
    ratios: tuple | None = None

    def take(self, indices):
        basis = tuple(x[indices] for x in self.ratios) if self.ratios else None
        return Upper(self.values[indices], basis)


def _end(table, key, default):
    return table.upper[key].values if key in table.upper else default


def bound_credits(table, specs):
    """Project independent credit limits through the ordinary measure definitions.

    Counts and rates of nonnegative sums reach their extrema at corners
    (at most eight per affected sample). If any denominator can be zero,
    keep the input open. Never substitute a bound in the raw totals.
    """
    s = table.samples
    for spec in specs:
        k = spec.id
        if not table.missing[k].any():
            continue
        variants = [
            credit_limits(key) if credit_limits(key)[0] in s.totals else (key,)
            for key in spec.inputs
        ]
        if not any(len(keys) > 1 for keys in variants):
            continue
        idx = np.flatnonzero(table.missing[k] & (s.games > 0))
        if not len(idx):
            continue
        results, ratios, missing = [], [], []
        for inputs in product(*variants):
            totals = {
                key: s.totals[name][idx] for key, name in zip(spec.inputs, inputs, strict=True)
            }
            sample = Samples(s.keys, s.group[idx], s.games[idx], totals, [])
            values, unavailable = measures(sample, [spec])
            results.append(values[k])
            missing.append(unavailable[k])
            if k in table.ratios:
                ratios.append(game_ratios([spec], totals, sample.games, values)[k])
        scores = np.array(results)
        # All corners with a known zero denominator establish an
        # undefined rate. A mix of zero and positive stays unknown.
        undefined = np.isnan(scores).all(axis=0) & ~np.any(missing, axis=0)
        table.missing[k][idx[undefined]] = False
        valid = np.flatnonzero(np.isfinite(scores).all(axis=0))
        if not len(valid):
            continue
        selected = idx[valid]

        def endpoint(which):
            values = table.values[k].copy()
            values[selected] = scores[which, valid]
            pair = None
            if ratios:
                pair = tuple(part.copy() for part in table.ratios[k])
                for part, block in zip(pair, zip(*ratios, strict=True), strict=True):
                    part[selected] = np.asarray(block)[which, valid]
            return Upper(values, pair)

        low = endpoint(scores[:, valid].argmin(axis=0))
        high = endpoint(scores[:, valid].argmax(axis=0))
        table.values[k] = low.values
        if ratios:
            table.ratios[k] = low.ratios
        table.upper[k] = high
        table.missing[k][selected] = low.values[selected] != high.values[selected]


def compare(table, test, lo, other):
    """Return true for the whole interval, or mark possible changes inside it."""
    top = _end(table, test.column, lo)
    high = _end(table, test.value, other)
    if test.op in ("eq", "ne"):
        overlap = (top >= other) & (lo <= high)
        equal = (top == lo) & (high == other) & (top == high)
        return (equal if test.op == "eq" else ~overlap), overlap & ~equal
    op = COMPARE[test.op]
    a = op(lo, high)
    b = op(top, other)
    return a & b, a ^ b


def _ends(table, key, lower):
    yield lower, table.ratios.get(key)
    if key in table.upper:
        end = table.upper[key]
        yield end.values, end.ratios


def _corners(table, formula, a, b):
    """Evaluate x/(x+y) with the same x on both sides of the division.

    With a fixed denominator sign, extrema lie at corners of the two
    addends, not at unrelated extremes of x and the precomputed sum.
    Retain the exact fractions for later formulas and comparisons.
    """
    first, second = formula.args
    terms = table.sums.get(second, ())
    if formula.op in {"share", "ratio", "change", "per_minute"} and first in terms:
        other = terms[1] if terms[0] == first else terms[0]
        c = table.values[other] if isinstance(other, str) else np.full(len(a), other)
        for x in _ends(table, first, a):
            for y in (x,) if other == first else _ends(table, other, c):
                yield x, arithmetic("sum", x[0], y[0], x[1], y[1])
        return
    yield from product(_ends(table, first, a), _ends(table, second, b))


def calculate(table, formula, a, b):
    """Every supported binary operation is monotone along each axis per sign region."""
    op = formula.op
    first, second = formula.args
    pp = point_difference(formula, table.shape.columns)
    # A denominator straddling zero has no finite bound. Only a known
    # point zero gives an undefined ratio in every possible resolution.
    top = _end(table, second, b)
    divide = op in {"change", "share", "per_minute", "ratio"}
    zero = (b == 0) & (top == 0) if divide else False
    crosses = (b <= 0) & (top >= 0) & ~zero if divide else False
    corners = _corners(table, formula, a, b)

    def evaluate(x, y):
        return arithmetic(op, x[0], y[0], x[1], y[1], pp)

    low, basis = evaluate(*next(corners))
    table.ratios[formula.id] = basis
    if first not in table.upper and second not in table.upper:
        return low, zero
    high = low.copy()
    exact = tuple(x.copy() for x in basis)
    for x, y in corners:
        values, pair = evaluate(x, y)
        less, more = values < low, values > high
        for i, part in enumerate(pair):
            basis[i][less] = part[less]
            exact[i][more] = part[more]
        low[less] = values[less]
        high[more] = values[more]
    if divide:
        low[crosses] = high[crosses] = np.nan
    table.upper[formula.id] = Upper(high, exact)
    return low, zero


def rank_inputs(table, rule, scores, missing, column):
    """Position and tie bounds need best and worst eligible scores for each group."""
    s = table.samples
    if column not in table.upper:
        return s, scores, missing, table.may, table.must
    top = table.upper[column].values
    extra = np.flatnonzero(top > table.values[column])
    if not len(extra):
        return s, scores, missing, table.may, table.must
    high = top[extra] if rule.order == "asc" else -top[extra]

    def extend(arr):
        return np.r_[arr, arr[extra]]

    return (
        Samples(s.keys, extend(s.group), extend(s.games), {}, []),
        np.r_[scores, high],
        extend(missing),
        extend(table.may),
        extend(table.must),
    )
