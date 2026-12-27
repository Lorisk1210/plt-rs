"""A color limit that a program unsets after a draw, ``norm.vmin = None``."""

import gc
import pickle
import weakref

import numpy as np
import pytest

import pltrs.pyplot as plt
from pltrs.colors import FuncNorm, LogNorm, Normalize
from pltrs.image import PcolorImage
from pltrs.mpl_toolkits.mplot3d.art3d import Line3DCollection, Poly3DCollection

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


def surface(ax, **kwargs):
    return ax.plot_surface(*np.indices((3, 3)), np.arange(10., 100, 10).reshape(3, 3),
                           cmap="viridis", **kwargs)


def points(ax, **kwargs):
    return ax.scatter([0, 1, 2], [0, 1, 2], [0, 1, 2], c=[10., 20, 40], **kwargs)


def flat_and_solid(flat, solid, norm, tickers=False):
    """A 2-D and a 3-D artist sharing *norm*, and their figure."""
    fig = plt.figure(figsize=(3, 1.5))
    ax = fig.add_subplot(1, 2, 1)
    if tickers:
        ax.xaxis.set_major_formatter(lambda x, pos: "")
    artists = [flat(ax, norm=norm),
               solid(fig.add_subplot(1, 2, 2, projection="3d"), norm=norm)]
    return fig, artists


@pytest.mark.parametrize("unset", [("vmin",), ("vmax",), ("vmin", "vmax")])
@pytest.mark.parametrize("tickers", [False, True])
@pytest.mark.parametrize("solid", [surface, points])
@pytest.mark.parametrize("flat", [image, mesh, scatter])
def test_an_artist_drawn_before_a_3d_one_sets_the_limits_they_share(
        flat, solid, tickers, unset):
    norm = Normalize()
    fig, _ = flat_and_solid(flat, solid, norm, tickers)
    fig.canvas.draw()
    norm.vmin, norm.vmax = 1, 4
    for name in unset:
        setattr(norm, name, None)
    drawn = pixels(fig)
    assert (norm.vmin, norm.vmax) == (1, 4)
    given, _ = flat_and_solid(flat, solid, Normalize(1, 4), tickers)
    assert np.array_equal(drawn, pixels(given))


@pytest.mark.parametrize("solid", [surface, points])
def test_a_3d_artist_drawn_first_sets_the_limits_it_shares(solid):
    norm = Normalize()
    fig, (flat, _) = flat_and_solid(image, solid, norm)
    flat.axes.set_zorder(1)
    fig.canvas.draw()
    norm.vmin = norm.vmax = None
    fig.canvas.draw()
    assert norm.vmin >= 10


@pytest.mark.parametrize("hide", [lambda artist: artist, lambda artist: artist.axes])
@pytest.mark.parametrize("solid", [surface, points])
def test_a_hidden_3d_artist_sets_no_limits(solid, hide):
    norm = Normalize()
    fig, (flat, solid) = flat_and_solid(image, solid, norm)
    fig.canvas.draw()
    flat.set_visible(False)
    hide(solid).set_visible(False)
    norm.vmin = norm.vmax = None
    fig.canvas.draw()
    assert (norm.vmin, norm.vmax) == (None, None)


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


@pytest.mark.parametrize("first", ["axes", "figure image"])
def test_custom_tickers_keep_the_order_that_artists_set_limits_in(first):
    norm = Normalize()
    fig, axs = plt.subplots(1, 2)
    axs[0].imshow(100 * DATA, norm=norm)
    axs[0].xaxis.set_major_formatter(lambda x, pos: f"{x:g}")
    if first == "axes":
        axs[0].set_zorder(1)
        axs[1].imshow(DATA, norm=norm)
    else:
        fig.figimage(DATA, norm=norm, zorder=-1)
    fig.canvas.draw()
    norm.vmin, norm.vmax = 1, 4
    norm.vmin = None
    fig.canvas.draw()
    assert (norm.vmin, norm.vmax) == (1, 4)


@pytest.mark.parametrize("unset", ["vmin", "vmax"])
@pytest.mark.parametrize("tickers", [False, True])
@pytest.mark.parametrize("first", [surface, points])
def test_the_first_3d_polygons_made_set_the_limits_of_a_shared_norm(first, tickers, unset):
    norm = Normalize()
    ax = plt.figure().add_subplot(projection="3d")
    if tickers:
        ax.zaxis.set_major_formatter(lambda x, pos: "")
    first(ax, norm=norm)
    for low in 100, 1:
        z = low + np.arange(9.).reshape(3, 3)
        ax.plot_surface(*np.indices((3, 3)), z, cmap="viridis", norm=norm)
    ax.figure.canvas.draw()
    if first is points:
        # The averages of the corners of the first surface's faces.
        limits = norm.vmin, norm.vmax = 102, 106
    else:
        limits = norm.vmin, norm.vmax = 30, 70
    setattr(norm, unset, None)
    ax.figure.canvas.draw()
    assert (norm.vmin, norm.vmax) == limits


def test_lines_of_a_3d_axes_set_the_limits_before_the_next_one():
    norm = Normalize()
    fig, (first, second) = plt.subplots(1, 2, subplot_kw={"projection": "3d"})
    segments = [[(0, 0, i), (1, 1, i)] for i in range(4)]
    first.add_collection3d(Line3DCollection(segments, array=[1., 2, 3, 4], norm=norm))
    surface(second, norm=norm)
    fig.canvas.draw()
    norm.vmin, norm.vmax = None, 100
    fig.canvas.draw()
    assert (norm.vmin, norm.vmax) == (1, 100)


class ReadingNorm(Normalize):
    """A norm of the program's that maps by itself."""

    def __call__(self, value, clip=None):
        return np.ma.masked_array(np.interp(value, [self.vmin, self.vmax], [0, 1]))


@pytest.mark.parametrize("change", [
    lambda polygons: None,
    lambda polygons: polygons.set_facecolor("red"),
    lambda polygons: polygons.set_edgecolor("red"),
    lambda polygons: polygons.set_alpha(0.5)])
@pytest.mark.parametrize("norm, limits", [
    (Normalize, (None, None)), (LogNorm, (None, None)),
    (lambda: LogNorm(vmax=10), (None, 10)), (lambda: ReadingNorm(0, 10), (0, 10)),
    (lambda: FuncNorm((np.sqrt, np.square), vmin=0, vmax=10), (0, 10))])
def test_polygons_with_values_are_added_without_setting_limits(norm, limits, change):
    faces = [[(0, 0, i), (1, 0, i), (1, 1, i + 1)] for i in range(3)]
    polygons = Poly3DCollection(faces, cmap="viridis")
    polygons.set_array([1., 4, 9])
    polygons.set_norm(norm())
    ax = plt.figure().add_subplot(projection="3d")
    ax.add_collection3d(polygons)
    change(polygons)
    assert polygons.get_clim() == limits
    ax.figure.canvas.draw()
    assert polygons.get_clim() == (1 if limits[0] is None else 0, limits[1] or 9)
    assert len(np.unique(polygons.get_facecolor(), axis=0)) == 3


def test_a_hidden_grid_image_sets_no_limits_with_custom_tickers():
    norm = Normalize()
    fig, ax = plt.subplots()
    ax.xaxis.set_major_formatter(lambda x, pos: "")
    grid = PcolorImage(ax, [0, 1, 2], [0, 1, 2], 10 * DATA, norm=norm)
    ax.add_image(grid)
    grid.set_visible(False)
    ax.scatter([0, 1], [0, 1], c=[1, 4], norm=norm)
    norm.vmin = norm.vmax = None
    fig.canvas.draw()
    assert (norm.vmin, norm.vmax) == (1, 4)


@pytest.mark.parametrize("make", [scatter, points])
def test_a_legend_sets_no_limits(make):
    projection = "3d" if make is points else None
    fig, ax = plt.subplots(subplot_kw={"projection": projection})
    mapped = make(ax, label="a")
    mapped.set_norm(LogNorm())
    ax.legend()
    assert mapped.get_clim() == (None, None)
    mapped.set_array(np.multiply(mapped.get_array(), 100))
    fig.canvas.draw()
    assert mapped.get_clim() == (mapped.get_array().min(), mapped.get_array().max())


def test_properties_copied_from_a_collection_set_no_limits():
    ax = plt.figure().add_subplot()
    mapped, other = scatter(ax), scatter(ax)
    mapped.set_norm(Normalize())
    other.update_from(mapped)
    assert mapped.get_clim() == (None, None)


def test_custom_tickers_are_called_in_drawing_order():
    fig, axs = plt.subplots(1, 2)
    called = []
    for name, ax in zip("ab", axs):
        ax.xaxis.set_major_formatter(lambda x, pos, name=name: called.append(name) or "")
    axs[0].set_zorder(1)
    fig.canvas.draw()
    assert list(dict.fromkeys(called)) == ["b", "a"]


class ProgramNorm(Normalize):
    """A norm of the program's."""


@pytest.mark.parametrize("draw", [False, True])
def test_a_colorbar_scales_a_program_s_norm_to_a_figure_image(draw):
    fig, ax = plt.subplots()
    norm = ProgramNorm()
    mapped = fig.figimage(DATA, norm=norm)
    if draw:
        fig.canvas.draw()
    fig.colorbar(mapped, ax=ax)
    assert (norm.vmin, norm.vmax) == (1, 4)
    norm.vmin = None
    assert (norm.vmin, norm.vmax) == (1, 4)


@pytest.mark.parametrize("kind", ["contour", "contourf"])
def test_a_removed_contour_set_sets_no_limits(kind):
    fig, axs = plt.subplots(1, 2)
    norm = Normalize()
    contours = getattr(axs[0], kind)(10 * DATA, norm=norm)
    axs[1].imshow(DATA, norm=norm)
    fig.canvas.draw()
    contours.remove()
    removed = weakref.ref(contours)
    del contours
    gc.collect()
    assert removed() is None
    norm.vmin, norm.vmax = 1, 4
    norm.vmin = None
    fig.canvas.draw()
    assert (norm.vmin, norm.vmax) == (1, 4)
