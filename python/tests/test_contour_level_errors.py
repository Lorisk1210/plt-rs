"""What contours raise for levels that they cannot use."""

import numpy as np
import pytest

import pltrs.pyplot as plt

from test_smoke import close_figures  # noqa: F401 (autouse: rcdefaults)

GRID = (np.arange(9.).reshape(3, 3),)
TRIANGLES = ([0, 1, 0, 1], [0, 0, 1, 1], [0, 1, 2, 3])


@pytest.mark.parametrize("name, args", [("contourf", GRID), ("tricontourf", TRIANGLES)])
@pytest.mark.parametrize("levels", [[], [1]])
def test_filled_contours_need_two_levels(name, args, levels):
    _, ax = plt.subplots()
    with pytest.raises(ValueError, match=r"^Filled contours require at least 2 levels\.$"):
        getattr(ax, name)(*args, levels=levels)


@pytest.mark.parametrize("name, args", [
    ("contour", GRID), ("contourf", GRID),
    ("tricontour", TRIANGLES), ("tricontourf", TRIANGLES)])
@pytest.mark.parametrize("levels", [[2, 1], [1, 1], [1, 3, 2]])
def test_levels_increase(name, args, levels):
    _, ax = plt.subplots()
    with pytest.raises(ValueError, match="^Contour levels must be increasing$"):
        getattr(ax, name)(*args, levels=levels)
