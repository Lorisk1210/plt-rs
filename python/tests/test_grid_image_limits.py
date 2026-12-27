"""The color limits of images on a grid of their own, made directly."""

import numpy as np
import pytest

import pltrs.pyplot as plt
from pltrs.colors import Normalize
from pltrs.image import NonUniformImage, PcolorImage

from test_smoke import close_figures  # noqa: F401 (autouse: rcdefaults)


def non_uniform(ax, **kwargs):
    image = NonUniformImage(ax, extent=(0, 1, 0, 1), **kwargs)
    image.set_data([0, .5, 1], [0, .5, 1], np.arange(9.).reshape(3, 3))
    return image


def pcolor(ax, **kwargs):
    return PcolorImage(ax, [0, 1, 2, 3], [0, 1, 2, 3], np.arange(9.).reshape(3, 3),
                       **kwargs)


@pytest.mark.parametrize("make", [non_uniform, pcolor])
def test_a_draw_gives_the_norm_the_limits_of_the_data(make):
    fig, ax = plt.subplots()
    image = make(ax)
    ax.add_image(image)
    assert image.get_clim() == (None, None)
    fig.canvas.draw()
    assert image.get_clim() == (0, 8)
    assert (image.norm.vmin, image.norm.vmax) == (0, 8)


def drawn(make, norm, unset=()):
    """The image *make* makes through *norm*, and the pixels of its figure:
    drawn again with the limits named in *unset* unset, if any."""
    fig, ax = plt.subplots(figsize=(2, 2))
    image = make(ax, norm=norm)
    ax.add_image(image)
    fig.canvas.draw()
    for name in unset:
        setattr(image.norm, name, None)
    if unset:
        assert None in image.get_clim()
        fig.canvas.draw()
    return image, np.asarray(fig.canvas.buffer_rgba()).copy()


@pytest.mark.parametrize("make", [non_uniform, pcolor])
@pytest.mark.parametrize("unset, limits", [
    (("vmin",), (0, 3)), (("vmax",), (2, 8)), (("vmin", "vmax"), (0, 8))])
def test_an_unset_limit_comes_from_the_data_at_the_next_draw(make, unset, limits):
    image, pixels = drawn(make, Normalize(2, 3), unset)
    assert image.get_clim() == limits
    assert np.array_equal(pixels, drawn(make, Normalize(*limits))[1])
