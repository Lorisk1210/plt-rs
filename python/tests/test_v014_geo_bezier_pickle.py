import copy
import pickle

import numpy as np
import pytest

from pltrs.bezier import BezierSegment


@pytest.mark.parametrize("clone", [
    copy.deepcopy,
    lambda obj: pickle.loads(pickle.dumps(obj)),
], ids=["deepcopy", "pickle"])
def test_bezier_copy_keeps_its_own_control_points(clone):
    curve = BezierSegment([[0, 0], [2, 6], [4, 0]])
    other = clone(curve)
    curve.control_points[1] = [1, 1]

    np.testing.assert_array_equal(other.control_points[1], [2, 6])
    np.testing.assert_array_equal(other(0.5), [2, 3])
