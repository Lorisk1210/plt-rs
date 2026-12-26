import numpy as np
import pytest

import pltrs
from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure
from pltrs.lines import Line2D


@pytest.fixture(autouse=True)
def matplotlib_defaults():
    # The modern look turns the grid on and moves the layout between draws.
    with pltrs.rc_context():
        pltrs.rcdefaults()
        yield


def _pixels(fig):
    fig.canvas.draw()
    return np.asarray(fig.canvas.buffer_rgba()).copy()


@pytest.mark.parametrize("source", ["constructor", "plot", "setter", "copy"])
def test_automatic_alternate_face_tracks_the_line_color(source):
    fig = Figure(figsize=(2, 2), dpi=72)
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    options = dict(color="red", marker="o", fillstyle="left", markersize=30)
    if source == "plot":
        line, = ax.plot([0], [1], mfcalt="auto", **options)
    else:
        line = Line2D([0], [1], markerfacecoloralt=None, **options)
        if source == "setter":
            line.set_markerfacecoloralt("auto")
        elif source == "copy":
            original = line
            line = Line2D([0], [1])
            line.update_from(original)
        ax.add_line(line)

    assert line.get_markerfacecoloralt() == "red"
    line.set_color("blue")
    assert line.get_markerfacecoloralt() == "blue"
    automatic = _pixels(fig)
    line.set_markerfacecoloralt("blue")
    np.testing.assert_array_equal(_pixels(fig), automatic)
    line.set_color("green")
    assert line.get_markerfacecoloralt() == "blue"
