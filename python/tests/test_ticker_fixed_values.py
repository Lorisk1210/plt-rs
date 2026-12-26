"""A sampled FixedLocator returns a view of the original tick values."""

import numpy as np
import pytest

from pltrs.figure import Figure
from pltrs.ticker import FixedLocator


@pytest.mark.parametrize("positions", [
    np.arange(2**55 + 1, 2**55 + 5, dtype=np.int64),
    np.array([-1., 0., 1., 2.], dtype=np.float32),
])
def test_subsampled_ticks_keep_values_and_dtype(positions):
    locator = FixedLocator(positions, nbins=2)
    ax = Figure().subplots()
    ax.xaxis.set_major_locator(locator)
    expected = positions[1::2] if positions[1] == 0 else positions[::2]
    for ticks in (locator(), ax.get_xticks()):
        assert ticks.dtype == positions.dtype
        np.testing.assert_array_equal(ticks, expected)
        assert np.shares_memory(ticks, positions)


def test_edits_to_sampled_ticks_move_the_ticks():
    fig = Figure()
    ax = fig.subplots()
    locator = FixedLocator([0., .25, .5, .75], nbins=2)
    ax.xaxis.set_major_locator(locator)
    fig.draw_without_rendering()
    locator()[1] = .625
    fig.draw_without_rendering()
    np.testing.assert_array_equal(ax.get_xticks(), [0., .625])
    assert [tick.get_loc() for tick in ax.xaxis.get_major_ticks()] == [0., .625]
