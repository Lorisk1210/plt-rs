"""LineCollection.get_segments returns a copy of each line in data coordinates."""

import numpy as np
import pytest

from pltrs.collections import LineCollection
from pltrs.path import Path
from pltrs.transforms import Affine2D


def test_segments_copy_the_current_path_without_simplifying_or_transforming_it():
    points = np.arange(512.0).reshape(-1, 2)
    lines = LineCollection([points], transform=Affine2D().scale(5))
    first, = lines.get_segments()
    np.testing.assert_array_equal(first, points)
    first[0] = -1
    path, = lines.get_paths()
    path.vertices[1] = (6, 9)
    second, = lines.get_segments()
    np.testing.assert_array_equal(second[:2], [[0, 1], [6, 9]])
    np.testing.assert_array_equal(first[1], [2, 3])


def test_segments_skip_invalid_points_and_keep_empty_lines():
    points = np.ma.array([[0, -0.0], [1, 2], [np.inf, 3], [4, np.nan], [5, 6]])
    points[1, 1] = np.ma.masked
    lines = LineCollection([points, np.empty((0, 2)), np.ma.masked_all((3, 2))])
    valid, empty, masked = lines.get_segments()
    np.testing.assert_array_equal(valid, [[0, 0], [5, 6]])
    assert not np.signbit(valid[0, 1])
    assert empty.shape == masked.shape == (0,)
    assert empty.dtype == masked.dtype == np.float64


def test_segments_use_the_path_iterator_for_curves_and_custom_paths():
    lines = LineCollection([[(0, 0), (1, 1), (2, 0)]])
    path, = lines.get_paths()
    path.codes = np.array([Path.MOVETO, Path.CURVE3, Path.CURVE3])
    # A move and a quadratic curve have different numbers of coordinates.
    with pytest.raises(ValueError):
        lines.get_segments()

    def custom_segments(*, simplify):
        assert not simplify
        yield [3, 4], Path.MOVETO

    path.codes = None
    path.iter_segments = custom_segments
    np.testing.assert_array_equal(lines.get_segments()[0], [[3, 4]])
