"""Changes to a colormap that several artists share."""

import pickle

import numpy as np
import pytest

from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.colors import LinearSegmentedColormap, LogNorm
from pltrs.figure import Figure


def test_set_gamma_updates_existing_artists_without_changed_events():
    fig = Figure()
    canvas = FigureCanvasAgg(fig)
    left, right = fig.subplots(1, 2)
    cmap = LinearSegmentedColormap.from_list("gray", ["black", "white"], N=5)
    image = left.imshow([[0.5]], cmap=cmap, vmin=0, vmax=1, interpolation="nearest")
    mesh = right.pcolormesh([[0.5]], cmap=cmap, vmin=0, vmax=1)
    bar = fig.colorbar(image, ax=left)
    canvas.draw()
    np.testing.assert_array_equal(mesh.get_facecolors(), [[0.5, 0.5, 0.5, 1]])

    events = []
    image.stale_callback = lambda artist, value: events.append(value)
    image.callbacks.connect("changed", events.append)
    mesh.callbacks.connect("changed", events.append)
    cmap.set_gamma(2)
    assert not fig.stale
    rgba = image.make_image(canvas.get_renderer())[0]
    np.testing.assert_array_equal(rgba[0, 0], [63, 63, 63, 255])
    canvas.draw()
    np.testing.assert_array_equal(mesh.get_facecolors(), [[0.25, 0.25, 0.25, 1]])
    np.testing.assert_array_equal(bar.solids.get_facecolors()[2], [0.25, 0.25, 0.25, 1])
    assert not events


def test_set_gamma_updates_contour_bands():
    fig = Figure()
    canvas = FigureCanvasAgg(fig)
    cmap = LinearSegmentedColormap.from_list("gray", ["black", "white"], N=5)
    bands = fig.subplots().contourf([[0, 0.5], [0.5, 1]], levels=[0, 0.25, 0.75, 1],
                                    cmap=cmap)
    canvas.draw()
    cmap.set_gamma(2)
    canvas.draw()
    np.testing.assert_array_equal(bands.get_facecolors()[1], [0.25, 0.25, 0.25, 1])


def test_set_gamma_after_a_pickle():
    fig = Figure()
    cmap = LinearSegmentedColormap.from_list("gray", ["black", "white"], N=5)
    fig.subplots().imshow([[0.5]], cmap=cmap, vmin=0, vmax=1, interpolation="nearest")
    restored = pickle.loads(pickle.dumps(fig))
    canvas = FigureCanvasAgg(restored)
    canvas.draw()
    image = restored.axes[0].images[0]
    image.get_cmap().set_gamma(2)
    rgba = image.make_image(canvas.get_renderer())[0]
    np.testing.assert_array_equal(rgba[0, 0], [63, 63, 63, 255])


def test_contours_fail_to_draw_with_limits_the_norm_refuses():
    fig = Figure()
    canvas = FigureCanvasAgg(fig)
    contours = fig.subplots().contourf(np.arange(9.).reshape(3, 3) - 4)
    contours.set_norm(LogNorm())
    for call in (lambda: contours.set_clim(0, 1), canvas.draw):
        with pytest.raises(ValueError, match="Invalid vmin or vmax"):
            call()
