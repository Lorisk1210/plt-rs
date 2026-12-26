"""Irregular pcolorfast images keep the cell boundaries used for cursor lookup."""

from types import SimpleNamespace

import numpy as np
import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("x, y", [
    ([1, 2, 4, 8], [1, 3, 5]),
    ([1, 1, 2, 4], [1, 3, 5]),
    ([4, 3, 2, 1], [10, 3, 1]),
])
def test_irregular_grid_uses_given_extent(x, y):
    ax = Figure().subplots()
    values = np.arange(6).reshape(2, 3)
    image = ax.pcolorfast(x, y, values)
    np.testing.assert_array_equal(image.get_extent(), [x[0], x[-1], y[0], y[-1]])
    np.testing.assert_array_equal(ax.get_xlim(), [x[0], x[-1]])
    np.testing.assert_array_equal(ax.get_ylim(), [y[0], y[-1]])
    event = SimpleNamespace(xdata=(x[-1] + x[-2]) / 2, ydata=(y[0] + y[1]) / 2)
    assert image.get_cursor_data(event) == 2
    assert image.get_cursor_data(SimpleNamespace(xdata=0, ydata=0)) is None
