"""The color limits of images on a grid of their own, made directly."""

import numpy as np
import pytest

import pltrs.pyplot as plt
from pltrs.image import NonUniformImage, PcolorImage

from test_smoke import close_figures  # noqa: F401 (autouse: rcdefaults)


def non_uniform(ax):
    image = NonUniformImage(ax, extent=(0, 1, 0, 1))
    image.set_data([0, .5, 1], [0, .5, 1], np.arange(9.).reshape(3, 3))
    return image


def pcolor(ax):
    return PcolorImage(ax, [0, 1, 2, 3], [0, 1, 2, 3], np.arange(9.).reshape(3, 3))


@pytest.mark.parametrize("make", [non_uniform, pcolor])
def test_a_draw_gives_the_norm_the_limits_of_the_data(make):
    fig, ax = plt.subplots()
    image = make(ax)
    ax.add_image(image)
    assert image.get_clim() == (None, None)
    fig.canvas.draw()
    assert image.get_clim() == (0, 8)
    assert (image.norm.vmin, image.norm.vmax) == (0, 8)
