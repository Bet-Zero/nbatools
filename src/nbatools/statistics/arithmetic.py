"""Keep ratios of source counts through arithmetic, rounding once at the result."""

from fractions import Fraction

import numpy as np

from nbatools.deadlines import remaining_query_work
from nbatools.statistics.aggregate_metrics import shooting_basis


def game_ratios(specs, totals, games, values):
    ratios = {}
    for spec in specs:
        k = spec.id
        if spec.calculation == "average":
            if spec.metric == "minutes":
                ratios[k] = np.rint(600 * totals["minutes"]), 600 * games
            else:
                ratios[k] = totals[spec.metric], games
        elif k == "win_pct":
            ratios[k] = totals["wl"], games
        elif k == "efg_pct":
            ratios[k] = 2 * totals["fgm"] + totals["fg3m"], 2 * totals["fga"]
        elif k == "ts_pct":
            ratios[k] = 25 * totals["pts"], 50 * totals["fga"] + 22 * totals["fta"]
        elif spec.calculation == "rate":
            ratios[k] = shooting_basis(totals, k)
        elif spec.metric == "minutes" and spec.calculation == "total":
            ratios[k] = np.rint(600 * values[k]), np.full(len(games), 600)
    return ratios


def fraction(values, basis, i):
    if basis is not None:
        numerator, denominator = basis
        return Fraction(int(numerator[i]), int(denominator[i]))
    v = values[i]
    return Fraction(int(v)) if v == int(v) else Fraction(str(float(v)))


def arithmetic(op, a, b, first, second, percentage_points=False):
    """Reduce exact integers before division so equal differences stay tied.

    Only finite operands enter the calculation. Undefined results are
    represented by NaN in the numeric column. The caller tracks missing data.
    """
    result = np.full(len(a), np.nan)
    n, d = np.zeros(len(a), dtype=object), np.ones(len(a), dtype=object)
    valid = np.isfinite(a) & np.isfinite(b)
    if op in {"change", "ratio", "share", "per_minute"}:
        valid &= b != 0
    for count, i in enumerate(np.flatnonzero(valid)):
        if count % 1024 == 0:
            remaining_query_work()
        x, y = fraction(a, first, i), fraction(b, second, i)
        if op == "sum":
            value = x + y
        elif op == "difference":
            value = (x - y) * (100 if percentage_points else 1)
        elif op == "product":
            value = x * y
        elif op == "change":
            value = (x - y) / y
        else:
            value = x / y
        if max(value.numerator.bit_length(), value.denominator.bit_length()) > 512:
            raise OverflowError("Calculation exceeds the exact arithmetic limit")
        result[i] = float(value)
        n[i], d[i] = value.numerator, value.denominator
    return result, (n, d)
