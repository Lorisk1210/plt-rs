"""A color limit that a program unsets after a draw, ``norm.vmin = None``."""

import numpy as np
import pytest

import pltrs.pyplot as plt
from pltrs.colors import LogNorm, Normalize

from test_smoke import close_figures  # noqa: F401 (autouse: rcdefaults)

DATA = np.array([[1., 2], [3, 4]])


def image(ax, **kwargs):
    return ax.imshow(DATA, **kwargs)


def mesh(ax, **kwargs):
    return ax.pcolormesh(DATA, **kwargs)


def scatter(ax, **kwargs):
    return ax.scatter(*np.indices((2, 2)).reshape(2, -1), c=DATA.ravel(), **kwargs)


@pytest.mark.parametrize("make", [image, mesh, scatter])
@pytest.mark.parametrize("norm", [Normalize, LogNorm])
def test_an_unset_limit_comes_from_the_data_at_the_next_draw(make, norm):
    fig, ax = plt.subplots()
    mapped = make(ax, norm=norm(2, 3))
    fig.canvas.draw()
    for _ in range(2):
        mapped.norm.vmin = None
        assert mapped.get_clim() == (None, 3)
        fig.canvas.draw()
        assert mapped.get_clim() == (1, 3)
    mapped.norm.vmax = None
    assert mapped.get_clim() == (1, None)
    fig.canvas.draw()
    assert mapped.get_clim() == (1, 4)


@pytest.mark.parametrize("make", [image, mesh, scatter])
def test_a_limit_set_keeps_the_other_from_the_draw(make):
    fig, ax = plt.subplots()
    mapped = make(ax)
    mapped.norm = norm = Normalize()
    fig.canvas.draw()
    norm.vmin = 0.5
    assert mapped.get_clim() == (0.5, 4)
