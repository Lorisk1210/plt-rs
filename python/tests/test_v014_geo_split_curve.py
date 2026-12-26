import numpy as np

from pltrs.bezier import split_de_casteljau


def test_split_keeps_scalar_control_points():
    left, right = split_de_casteljau([0, 4, 1], 0.5)

    np.testing.assert_array_equal(left, [0, 2, 2.25])
    np.testing.assert_array_equal(right, [2.25, 2.5, 1])


def test_split_keeps_the_shape_of_each_control_point():
    points = np.arange(12).reshape(3, 2, 2)
    left, right = split_de_casteljau(points, 0.5)

    np.testing.assert_array_equal(left, [points[0], points[0] + 2, points[1]])
    np.testing.assert_array_equal(right, [points[1], points[1] + 2, points[2]])
