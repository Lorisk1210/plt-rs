"""Changes to a mutable ellipse center affect its next measure and draw."""

import pickle

import numpy as np
import pytest

from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure
from pltrs.patches import Arc, Circle, Ellipse


@pytest.mark.parametrize("cls, args", [(Circle, (1,)), (Ellipse, (2, 1)), (Arc, (2, 1))])
@pytest.mark.parametrize("make", [list, np.array])
def test_center_tracks_changes_to_the_original_point(cls, args, make):
    center = make([1.0, 2.0])
    patch = cls(center, *args)
    center[:] = [3.0, 5.0]
    transform = patch.get_patch_transform()
    np.testing.assert_array_equal(transform.transform((0, 0)), [3, 5])
    assert patch.center is center
    patch.set_center((4, 6))
    center[:] = [9.0, 8.0]
    assert patch.get_center() == (4, 6)


def test_center_set_after_creation_moves_drawn_circle():
    figure = Figure(figsize=(2, 1), dpi=50, facecolor="white")
    canvas = FigureCanvasAgg(figure)
    ax = figure.add_axes((0, 0, 1, 1))
    ax.set_axis_off()
    circle = ax.add_patch(Circle((0, 0), 0.1, facecolor="red"))
    center = [0.25, 0.5]
    circle.center = center
    canvas.draw()
    center[0] = 0.75
    canvas.draw()
    pixels = np.asarray(canvas.buffer_rgba())
    np.testing.assert_array_equal(pixels[25, 25], [255, 255, 255, 255])
    np.testing.assert_array_equal(pixels[25, 75], [255, 0, 0, 255])


def test_center_after_pickle():
    patch = pickle.loads(pickle.dumps(Ellipse([1, 2], 2, 4)))
    patch.center[:] = [2, 3]
    np.testing.assert_array_equal(patch.get_extents().bounds, [1, 1, 2, 4])
