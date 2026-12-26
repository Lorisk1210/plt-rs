"""Infinite coordinates split the fill and set the limits of a crossing."""

import numpy as np
import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("method", ["fill_between", "fill_betweenx"])
@pytest.mark.parametrize("gap, heights", [(np.inf, [1., 1.]), (-np.inf, [0., 2.])])
def test_interpolated_crossing_at_infinity(method, gap, heights):
    ax = Figure().subplots()
    fill = getattr(ax, method)([0., gap, 2.], [0., 1., 2.], 0.75, interpolate=True)
    left, right = fill.get_paths()
    points = np.array([left.vertices[2], right.vertices[0]])
    if method == "fill_betweenx":
        points = points[:, ::-1]
    np.testing.assert_array_equal(points[:, 0], [gap, gap])
    np.testing.assert_array_equal(points[:, 1], heights)
