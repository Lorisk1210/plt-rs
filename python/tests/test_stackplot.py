"""Stacked areas and changes to their bounding curves in matplotlib 3.11.2."""

import numpy as np
import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("dtype, expected", [
    (np.int64, [-1.5, -1.5, -1.5, -2.5]),
    (np.float64, [-1.5, -1, -1.5, -1.375]),
])
def test_weighted_wiggle_uses_the_type_of_the_totals(dtype, expected):
    y = np.array([[1, 2, 1, 3], [2, 1, 2, 1]], dtype=dtype)
    layers = Figure().subplots().stackplot(range(4), y, baseline="weighted_wiggle")
    np.testing.assert_allclose(layers[0].get_paths()[0].vertices[1:5, 1], expected)


def test_each_stackplot_layer_can_replace_its_curves():
    ax = Figure().subplots()
    x = [0, 1, 2]
    layers = ax.stackplot(x, [1, 2, 1], [1, 2, 3], step="mid")
    for i, layer in enumerate(layers):
        layer.set_data(x, i, [3, 4, 5])
        assert layer.t_direction == "x"
        np.testing.assert_array_equal(layer.get_paths()[0].vertices[1:7], [
            [0, i], [.5, i], [.5, i], [1.5, i], [1.5, i], [2, i],
        ])


@pytest.mark.parametrize("method", ["fill_between", "fill_betweenx"])
def test_set_data_detaches_the_previous_fill_paths(method):
    ax = Figure().subplots()
    curves = ([0, 1, 2], [1, 2, 1], 0)
    fill = getattr(ax, method)(*curves)
    old = fill.get_paths()[0]
    expected = old.vertices.copy()
    fill.set_data(*curves)
    old.vertices[:] = -30
    np.testing.assert_array_equal(fill.get_paths()[0].vertices, expected)
