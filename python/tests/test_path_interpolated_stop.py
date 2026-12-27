"""Interpolating a path with STOP codes keeps the vertices after them."""

import numpy as np
import pytest

from pltrs.path import Path


@pytest.mark.parametrize("steps", [2, 3])
def test_the_vertices_after_a_stop_are_interpolated(steps):
    vertices = [[0, 0], [1, 0], [1, 1], [2, 2]]
    path = Path(vertices, [Path.MOVETO, Path.LINETO, Path.STOP, Path.LINETO])
    interpolated = path.interpolated(steps)
    np.testing.assert_allclose(interpolated.vertices,
                               Path(vertices).interpolated(steps).vertices)
    assert list(interpolated.codes[::steps]) == list(path.codes)
    between = np.delete(interpolated.codes, np.s_[::steps])
    assert (between == Path.LINETO).all()


def test_each_part_of_a_compound_path_keeps_the_vertices_after_a_stop():
    path = Path([[0, 0], [2, 0], [2, 2], [5, 5], [7, 5]],
                [Path.MOVETO, Path.STOP, Path.LINETO, Path.MOVETO, Path.LINETO])
    interpolated = path.interpolated(2)
    assert interpolated.vertices.tolist() == [
        [0, 0], [1, 0], [2, 1], [2, 2], [5, 5], [6, 5], [7, 5]]
