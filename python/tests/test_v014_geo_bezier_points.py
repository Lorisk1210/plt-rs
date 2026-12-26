import numpy as np

from pltrs.bezier import BezierSegment


def test_coefficients_and_extrema_follow_edited_control_points():
    curve = BezierSegment([[0, 0], [1, 2], [2, 0]])
    curve.control_points[1:] = [[1, -1], [2, 2]]

    np.testing.assert_array_equal(curve.polynomial_coefficients,
                                  [[0, 0], [2, -2], [0, 4]])
    dims, roots = curve.axis_aligned_extrema()
    np.testing.assert_array_equal(dims, [1])
    np.testing.assert_array_equal(roots, [0.25])
    # Evaluation uses the weights and points from construction.
    np.testing.assert_array_equal(curve(0.5), [1, 1])
