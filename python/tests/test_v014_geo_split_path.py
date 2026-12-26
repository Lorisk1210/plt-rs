import numpy as np

from pltrs.bezier import split_path_inout
from pltrs.path import Path


def test_split_keeps_collinear_vertices_when_simplification_is_off():
    path = Path(np.column_stack([np.arange(130), np.zeros(130)]),
                [Path.MOVETO] + [Path.LINETO] * 129)
    path.should_simplify = False

    left, right = split_path_inout(path, lambda xy: xy[0] < 2.5)

    np.testing.assert_array_equal(left.vertices[:-1], path.vertices[:3])
    np.testing.assert_array_equal(right.vertices[1:], path.vertices[3:])
    np.testing.assert_allclose(left.vertices[-1], [2.5, 0], atol=0.01)
    np.testing.assert_array_equal(left.vertices[-1], right.vertices[0])
