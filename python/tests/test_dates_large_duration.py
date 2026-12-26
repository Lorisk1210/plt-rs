"""Durations that fit in a timedelta but exceed a 64-bit microsecond count."""

from datetime import timedelta

import numpy as np
import pytest

from pltrs.dates import num2timedelta


def test_large_day_counts():
    assert num2timedelta(-999_999_999) == timedelta.min
    assert num2timedelta(999_999_999) == timedelta(days=999_999_999)
    days = np.ma.array([1., 120_000_000.5, 2.], mask=[False, False, True])
    assert num2timedelta(days) == [timedelta(days=1), timedelta(days=120_000_000, hours=12), None]


@pytest.mark.parametrize("days", [-1_000_000_000, 1_000_000_000])
def test_day_counts_outside_timedelta_range(days):
    with pytest.raises(OverflowError) as expected:
        timedelta(days=days)
    with pytest.raises(OverflowError) as actual:
        num2timedelta(days)
    assert str(actual.value) == str(expected.value)
