"""Scatter offsets with missing coordinates in matplotlib 3.11."""

import numpy as np

from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure


def test_none_becomes_an_unmasked_nan_and_does_not_draw():
    fig = Figure(figsize=(2, 2))
    canvas = FigureCanvasAgg(fig)
    ax = fig.subplots()
    ax.set_axis_off()
    points = ax.scatter([0, None, 2, 3], [0, 1, None, 3])
    offsets = points.get_offsets()
    assert isinstance(offsets, np.ma.MaskedArray)
    assert offsets.dtype == np.float64
    np.testing.assert_array_equal(offsets.data, [[0, 0], [np.nan, 1], [2, np.nan], [3, 3]])
    np.testing.assert_array_equal(offsets.mask, np.zeros((4, 2), dtype=bool))

    canvas.draw()
    assert points.get_offsets() is offsets
    pixels = bytes(canvas.buffer_rgba())
    points.set_offsets([[0, 0], [3, 3]])
    canvas.draw()
    assert bytes(canvas.buffer_rgba()) == pixels


def test_none_preserves_the_combined_mask_and_the_values_under_it():
    ax = Figure().subplots()
    points = ax.scatter([0, 1, 2], [None, 4, 5], s=[10, np.nan, 20], c=[9, 8, 7])
    offsets = points.get_offsets()
    np.testing.assert_array_equal(offsets.data, [[0, np.nan], [1, 4], [2, 5]])
    np.testing.assert_array_equal(offsets.mask, [[False, False], [True, True], [False, False]])
    np.testing.assert_array_equal(points.get_array().mask, [False, True, False])
    assert points.get_clim() == (7, 9)
    np.testing.assert_array_equal(ax.dataLim.extents, [2, 5, 2, 5])
