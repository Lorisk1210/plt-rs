"""A color limit that a program unsets after a draw, ``norm.vmin = None``."""

import pickle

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


def pixels(fig):
    fig.canvas.draw()
    return np.asarray(fig.canvas.buffer_rgba()).copy()


def two_artists_sharing(first, second, norm, colorbar=False):
    """Two artists of different data through *norm*, and their figure."""
    fig, axs = plt.subplots(1, 2, figsize=(3, 1.5))
    artists = [first(axs[0], norm=norm), second(axs[1], norm=norm)]
    artists[1].set_array(np.multiply(artists[1].get_array(), 10))
    if colorbar:
        fig.colorbar(artists[0], ax=axs)
    return fig, artists


@pytest.mark.parametrize("colorbar", [False, True])
@pytest.mark.parametrize("read", [False, True])
@pytest.mark.parametrize("unset", [("vmin",), ("vmax",), ("vmin", "vmax")])
@pytest.mark.parametrize("second", [image, mesh, scatter])
@pytest.mark.parametrize("first", [image, mesh, scatter])
def test_the_first_artist_drawn_sets_the_limits_of_a_shared_norm(
        first, second, unset, read, colorbar):
    norm = Normalize()
    fig, artists = two_artists_sharing(first, second, norm, colorbar)
    fig.canvas.draw()
    if read:
        assert artists[1].get_clim() == (1, 4)
    for name in unset:
        setattr(norm, name, None)
    drawn = pixels(fig)
    assert (norm.vmin, norm.vmax) == (1, 4)
    assert [artist.get_clim() for artist in artists] == [(1, 4), (1, 4)]
    given, _ = two_artists_sharing(first, second, Normalize(1, 4), colorbar)
    assert np.array_equal(drawn, pixels(given))


def test_a_hidden_artist_leaves_a_shared_norm_to_the_next():
    norm = Normalize()
    fig, artists = two_artists_sharing(image, mesh, norm)
    artists[0].set_visible(False)
    norm.vmin = norm.vmax = None
    fig.canvas.draw()
    assert (norm.vmin, norm.vmax) == (10, 40)


@pytest.mark.parametrize("make", [mesh, scatter])
def test_the_colors_read_are_those_drawn_until_the_next_draw(make):
    fig, ax = plt.subplots()
    mapped = make(ax)
    mapped.set_norm(Normalize(vmin=0))
    fig.canvas.draw()
    drawn = mapped.get_facecolor().copy()
    assert len(drawn) == 4
    mapped.norm.vmin = None
    assert np.array_equal(mapped.get_facecolor(), drawn)
    assert mapped.get_clim() == (None, 4), "reading the colors sets no limit"


def test_a_colorbar_takes_the_scale_of_a_norm_without_limits():
    fig, ax = plt.subplots()
    mapped = image(ax)
    colorbar = fig.colorbar(mapped)
    mapped.norm = LogNorm()
    assert mapped.get_clim() == (1, 4)
    assert colorbar.ax.get_yscale() == "log"


def test_a_shared_norm_is_scaled_after_a_pickle():
    norm = Normalize()
    fig, _ = two_artists_sharing(mesh, scatter, norm)
    norm.vmin = norm.vmax = None
    read = pickle.loads(pickle.dumps(fig))
    first, second = (ax.collections[0] for ax in read.axes)
    assert first.get_clim() == (None, None)
    read.canvas.draw()
    assert first.get_clim() == second.get_clim() == (1, 4)


def test_a_figure_pickles_without_an_image_taken_out_of_it():
    fig = plt.figure()
    fig.figimage(DATA)
    fig.figimage(DATA)
    fig.images.pop()
    read = pickle.loads(pickle.dumps(fig))
    read.canvas.draw()
    assert [image.get_clim() for image in read.images] == [(1, 4)]
