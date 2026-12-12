"""Check source qualifications against independently known fractions."""

from fractions import Fraction

import pytest

from tools.qualify_advanced_basis import true_shooting
from tools.qualify_minute_precision import minute_mean_interval


def test_source_rate_and_clock_rounding():
    assert true_shooting(124, 96, 36) == Fraction(775, 1398)
    low, high = minute_mean_interval(["0.1", "0.3"])
    assert low <= Fraction(1, 5) <= high


@pytest.mark.parametrize("counts", [(-1, 1, 0), (1, 0.5, 0), (1, 1, -1), (1, 0, 0)])
def test_source_rejects_invalid_shooting_counts(counts):
    with pytest.raises(ValueError):
        true_shooting(*counts)
