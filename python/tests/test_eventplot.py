"""How Axes.eventplot groups positions into rows."""

import numpy as np
import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("positions", [
    np.array([3, 0, 1, 0, 2], dtype=np.float32)[::2],
    np.array([3, 1, 2], dtype=object),
    np.array(["1970-01-04", "1970-01-02", "1970-01-03"], dtype="datetime64[h]"),
])
def test_eventplot_one_row(positions):
    row, = Figure().subplots().eventplot(positions)
    np.testing.assert_array_equal(row.get_positions(), [1, 2, 3])


def test_eventplot_object_array_of_rows():
    positions = np.array([np.array([3, 1]), np.array([2])], dtype=object)
    first, second = Figure().subplots().eventplot(positions)
    np.testing.assert_array_equal(first.get_positions(), [1, 3])
    np.testing.assert_array_equal(second.get_positions(), [2])


def test_eventplot_array_subclass_can_yield_rows():
    class Rows(np.ndarray):
        def __iter__(self):
            return iter([[1, 2], [3]])

    positions = np.arange(3).view(Rows)
    first, second = Figure().subplots().eventplot(positions)
    np.testing.assert_array_equal(first.get_positions(), [1, 2])
    np.testing.assert_array_equal(second.get_positions(), [3])


@pytest.mark.parametrize("positions, added", [
    ([1, [2, 3]], 0),
    (np.array([[2, 3], 1], dtype=object), 1),
])
def test_eventplot_mixed_positions_keep_rows_before_error(positions, added):
    ax = Figure().subplots()
    with pytest.raises(ValueError, match="positions must be one-dimensional"):
        ax.eventplot(positions)
    assert len(ax.collections) == added
