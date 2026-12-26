"""The selected range follows the arc of a polar slider."""

import numpy as np

from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure
from pltrs.widgets import RangeSlider


def test_polar_range_slider_moves_the_selected_arc():
    fig = Figure(figsize=(3, 3), dpi=100, layout="none")
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_axes((0.1, 0.1, 0.8, 0.8), projection="polar")
    slider = RangeSlider(ax, "", 0, 2 * np.pi, valinit=(0, np.pi),
                         facecolor="red", track_color="white")
    path = slider.poly.get_path()
    canvas.draw()
    pixels = np.asarray(canvas.buffer_rgba())
    # The upper half of the ring is selected.
    np.testing.assert_array_equal(pixels[90, 150], [255, 0, 0, 255])
    np.testing.assert_array_equal(pixels[210, 150], [255, 255, 255, 255])

    slider.set_val((np.pi, 2 * np.pi))
    canvas.draw()
    pixels = np.asarray(canvas.buffer_rgba())
    np.testing.assert_array_equal(pixels[90, 150], [255, 255, 255, 255])
    np.testing.assert_array_equal(pixels[210, 150], [255, 0, 0, 255])
    assert slider.poly.get_path() is path


def test_replacing_slider_vertices_detaches_the_old_path():
    fig = Figure(layout="none")
    FigureCanvasAgg(fig)
    slider = RangeSlider(fig.subplots(), "", 0, 1)
    old = slider.poly.get_path()
    slider.poly.set_xy(slider.poly.xy.copy())
    assert old._interpolation_steps == 100
    old._interpolation_steps = 3
    assert slider.poly.get_path()._interpolation_steps == 1
