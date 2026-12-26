"""Polygon centers and sizes control the transform on the next draw."""

import pickle

import numpy as np
import pytest

from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure
from pltrs.patches import CirclePolygon, RegularPolygon


def test_circle_polygon_inherits_geometry_setters():
    patch = CirclePolygon((1, 2), 3, resolution=8)
    patch.xy = [4, 5]
    patch.radius = 2
    patch.orientation = np.pi / 2
    np.testing.assert_allclose(patch.get_patch_transform().transform((1, 0)), [4, 7])
    assert len(patch.get_path().vertices) == 9


@pytest.mark.parametrize("cls", [RegularPolygon, CirclePolygon])
@pytest.mark.parametrize("make", [list, np.array])
def test_polygon_tracks_center_until_replaced(cls, make):
    center = make([1.0, 2.0])
    patch = cls(center, 4)
    center[:] = [3.0, 4.0]
    np.testing.assert_array_equal(patch.get_patch_transform().transform((0, 0)), [3, 4])
    assert patch.xy is center
    patch.xy = (5, 6)
    center[:] = [7.0, 8.0]
    assert patch.xy == (5, 6)


def test_center_moves_polygon_after_pickle():
    figure = Figure(figsize=(2, 1), dpi=50, facecolor="white")
    canvas = FigureCanvasAgg(figure)
    ax = figure.add_axes((0, 0, 1, 1))
    ax.set_axis_off()
    patch = CirclePolygon([0.25, 0.5], radius=0.1, facecolor="red")
    patch = ax.add_patch(pickle.loads(pickle.dumps(patch)))
    canvas.draw()
    patch.xy[0] = 0.75
    canvas.draw()
    pixels = np.asarray(canvas.buffer_rgba())
    np.testing.assert_array_equal(pixels[25, 25], [255, 255, 255, 255])
    np.testing.assert_array_equal(pixels[25, 75], [255, 0, 0, 255])
