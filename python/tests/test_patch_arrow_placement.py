"""Arrow.set_data changes the placement while preserving the arrow path."""

import numpy as np

from pltrs.patches import Arrow


def test_arrow_set_data_leaves_previous_transform_unchanged():
    arrow = Arrow(1, 2, 3, 0)
    previous = arrow.get_patch_transform()
    arrow.set_data(x=5, dx=2)
    current = arrow.get_patch_transform()
    np.testing.assert_array_equal(current.transform((1, 0)), [7, 2])
    np.testing.assert_array_equal(previous.transform((1, 0)), [4, 2])


def test_arrow_set_data_preserves_tip_edits():
    arrow = Arrow(0, 0, 1, 0)
    path = arrow.get_path()
    tip = path.vertices[4].copy()
    try:
        path.vertices[4] = [2, 0]
        assert arrow.get_extents().xmax == 2
        arrow.set_data(x=3, dx=2)
        assert arrow.get_path() is path
        assert arrow.get_extents().xmax == 7
        path.vertices[4] = [3, 0]
        assert arrow.get_extents().xmax == 9
    finally:
        path.vertices[4] = tip
