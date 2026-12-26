"""New data leaves the unset limits of an image's norm for the next draw."""

import numpy as np
import pytest

import pltrs.pyplot as plt
from pltrs.image import AxesImage, FigureImage, NonUniformImage, PcolorImage

FIRST = np.array([[1., 2], [3, 4]])
LAST = np.array([[0., 5], [9, 4]])


@pytest.fixture
def ax():
    fig, ax = plt.subplots(figsize=(2, 2), dpi=50)
    yield ax
    plt.close(fig)


def axes_image(ax):
    image = AxesImage(ax, extent=(0, 1, 0, 1), interpolation="nearest")
    ax.add_image(image)
    return image, image.set_data


def non_uniform_image(ax):
    image = NonUniformImage(ax, extent=(0, 1, 0, 1))
    ax.add_image(image)
    return image, lambda data: image.set_data([0, 1], [0, 1], data)


def pcolor_image(ax):
    edges = [0, .5, 1]
    image = PcolorImage(ax, edges, edges, FIRST)
    ax.add_image(image)
    return image, lambda data: image.set_data(edges, edges, data)


def drawn(ax):
    ax.figure.canvas.draw()
    return np.array(ax.figure.canvas.buffer_rgba())


@pytest.mark.parametrize("make", [axes_image, non_uniform_image, pcolor_image])
def test_the_last_data_before_a_draw_gives_the_colors(ax, make):
    image, set_data = make(ax)
    for data in (FIRST, LAST):
        set_data(data)
        assert image.get_clim() == (None, None)
    colors = drawn(ax)
    image.set_clim(0, 9)
    np.testing.assert_array_equal(colors, drawn(ax))
    image.set_clim(1, 4)
    assert (colors != drawn(ax)).any()


def test_the_last_data_before_a_draw_gives_the_limits(ax):
    image, set_data = axes_image(ax)
    set_data(FIRST)
    set_data(LAST)
    drawn(ax)
    assert image.get_clim() == (0, 9)


def test_new_data_of_a_figure_image_sets_no_limits(ax):
    image = FigureImage(ax.figure)
    ax.figure.add_artist(image)
    image.set_data(np.full((2, 2), 3.))
    assert image.get_clim() == (None, None)
    image.set_data(np.full((200, 200), 7.))
    drawn(ax)
    assert image.get_clim() == (7, 7)
