"""Check the arrays that Path.make_compound_path gives the caller."""

import numpy as np
import pytest

from pltrs.path import Path


@pytest.mark.parametrize("order", ["C", "F"])
def test_compound_path_owns_c_order_arrays(order):
    vertices = np.array([[0, 1], [2, 3], [4, 5]], dtype=float, order=order)
    codes = np.array([1, 0, 3, 0, 3], dtype=Path.code_type)[::2]
    curve = Path(vertices, codes, readonly=True)
    line = Path(vertices[::-2])
    joined = Path.make_compound_path(curve, line)

    assert joined.vertices.flags.c_contiguous
    assert joined.vertices.flags.writeable and joined.codes.flags.writeable
    assert not np.shares_memory(joined.vertices, vertices)
    assert not np.shares_memory(joined.codes, codes)
    np.testing.assert_array_equal(joined.vertices, [[0, 1], [2, 3], [4, 5], [4, 5], [0, 1]])
    np.testing.assert_array_equal(joined.codes, [1, 3, 3, 1, 2])


def test_compound_path_removes_stops_and_their_vertices():
    path = Path([[0, 1], [2, 3], [4, 5], [6, 7]],
                [Path.MOVETO, Path.STOP, Path.LINETO, Path.STOP])
    joined = Path.make_compound_path(path, Path([[8, 9]]))
    np.testing.assert_array_equal(joined.vertices, [[0, 1], [4, 5], [8, 9]])
    np.testing.assert_array_equal(joined.codes, [1, 2, 1])


def test_compound_path_keeps_subclasses():
    class CustomPath(Path):
        STOP = 99

    class Vertices(np.ndarray):
        __array_priority__ = 1

    vertices = np.arange(6.).reshape(3, 2).view(Vertices)
    path = Path(vertices, [Path.MOVETO, CustomPath.STOP, Path.LINETO])
    assert isinstance(Path.make_compound_path(path).vertices, Vertices)
    joined = CustomPath.make_compound_path(path)
    assert isinstance(joined, CustomPath)
    np.testing.assert_array_equal(joined.vertices, [[0, 1], [4, 5]])
    np.testing.assert_array_equal(joined.codes, [1, 2])
