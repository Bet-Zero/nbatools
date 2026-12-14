"""Bound large sets of scalar results through later arithmetic and tests.

Only an alternative can be an interval. The verified preview stays separate.
Keep endpoint fractions so an additional formula doesn't round the bound.
"""

from dataclasses import dataclass
from itertools import product

import numpy as np

from nbatools.engine.stat_lines import COMPARE
from nbatools.engine.uncertainty import Samples
from nbatools.statistics.arithmetic import arithmetic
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
    corners = product(_ends(table, first, a), _ends(table, second, b))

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
