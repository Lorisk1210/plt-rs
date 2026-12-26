"""Path updates on stair plots in matplotlib 3.11.2."""

import numpy as np
import pytest

from pltrs.figure import Figure
from pltrs.patches import StepPatch
from pltrs.path import Path


@pytest.mark.parametrize("orientation", ["vertical", "horizontal"])
def test_resize_stairs_with_a_new_baseline(orientation):
    patch = Figure().subplots().stairs(
        [1, 2, 1], baseline=[0, 1, 1], orientation=orientation)
    patch.set_data(values=[3, 4], edges=[0, 1, 2], baseline=[0, 2])
    expected = StepPatch([3, 4], [0, 1, 2], baseline=[0, 2], orientation=orientation)
    np.testing.assert_array_equal(patch.get_path().vertices, expected.get_path().vertices)


def test_failed_update_keeps_the_path_until_the_data_are_valid():
    patch = StepPatch([1, 2], [0, 1, 2])
    old = patch.get_path()
    with pytest.raises(ValueError, match="Size mismatch"):
        patch.set_data(values=[4])
    assert patch.get_path() is old
    patch.set_data(edges=[0, 1])
    old.vertices[:] = -30
    np.testing.assert_array_equal(patch.get_path().vertices, [[0, 0], [0, 4], [1, 4], [1, 0]])


def test_set_data_replaces_a_custom_path():
    patch = StepPatch([1, 2], [0, 1, 2], baseline=None)
    path = Path([[0, 2], [1, 1]])
    patch.set_path(path)
    assert patch.get_path() is path
    patch.set_data(values=[3, 4])
    path.vertices[:] = -10
    assert patch.get_path().get_extents().bounds == (0, 3, 2, 1)
    patch.set_path(None)
    patch.set_data(values=[1, 2])
    assert patch.get_path().get_extents().bounds == (0, 1, 2, 1)
