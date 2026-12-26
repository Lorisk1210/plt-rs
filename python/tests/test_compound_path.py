"""The arrays that `Path.make_compound_path` gives a joined path."""

import numpy as np
import pytest

from pltrs.path import Path


@pytest.mark.parametrize("order", ["C", "F"])
def test_a_joined_path_has_arrays_of_its_own_in_c_order(order):
    vertices = np.array([[0, 1], [2, 3], [4, 5]], dtype=float, order=order)
    codes = np.array([Path.MOVETO, Path.CURVE3, Path.CURVE3], dtype=Path.code_type)
    curve = Path(vertices, codes, readonly=True)
    for joined in (Path.make_compound_path(curve), Path.make_compound_path(curve, curve)):
        assert joined.vertices.flags.c_contiguous
        assert joined.vertices.flags.writeable and joined.codes.flags.writeable
        assert not np.shares_memory(joined.vertices, vertices)
        assert not np.shares_memory(joined.codes, codes)
        np.testing.assert_array_equal(joined.vertices[:3], vertices)
        np.testing.assert_array_equal(joined.codes[:3], codes)


def test_paths_without_codes_start_with_a_move():
    line = Path([[0, 0], [1, 1], [2, 0]])
    joined = Path.make_compound_path(line, Path(np.empty((0, 2))), line)
    np.testing.assert_array_equal(joined.vertices, [*line.vertices, *line.vertices])
    np.testing.assert_array_equal(joined.codes, [1, 2, 2, 1, 2, 2])


def test_stops_are_removed_with_their_vertices():
    path = Path([[0, 1], [2, 3], [4, 5], [6, 7]],
                [Path.MOVETO, Path.STOP, Path.LINETO, Path.STOP])
    joined = Path.make_compound_path(path, Path([[8, 9]]))
    np.testing.assert_array_equal(joined.vertices, [[0, 1], [4, 5], [8, 9]])
    np.testing.assert_array_equal(joined.codes, [1, 2, 1])


def test_a_subclass_joins_with_its_own_stop_code():
    class OwnStop(Path):
        STOP = 99

    path = Path([[0, 1], [2, 3], [4, 5]], [Path.MOVETO, OwnStop.STOP, Path.LINETO])
    joined = OwnStop.make_compound_path(path)
    assert type(joined) is OwnStop
    np.testing.assert_array_equal(joined.vertices, [[0, 1], [4, 5]])
    np.testing.assert_array_equal(joined.codes, [1, 2])
