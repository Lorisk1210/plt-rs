import numpy as np
import pytest

from pltrs.figure import Figure
from pltrs.lines import Line2D
from pltrs.markers import MarkerStyle
from pltrs.path import Path


@pytest.mark.parametrize("marker", [
    (5, 1),
    [(0, 0), (1, 1), (0, 1)],
    np.array([[0, 0], [1, 1]]),
    Path([[0, 0], [1, 1]]),
])
def test_line_keeps_the_custom_marker(marker):
    line = Line2D([], [], marker=marker)
    assert line.get_marker() is marker

    plotted, = Figure().subplots().plot([1, 2], marker=MarkerStyle(marker))
    assert plotted.get_marker() is marker
    plotted.set_marker("o")
    assert plotted.get_marker() == "o"
    plotted.set_marker(marker)
    assert plotted.get_marker() is marker


def test_update_from_copies_marker_vertices():
    vertices = [(0, 0), (1, 1), (0, 1)]
    line = Line2D([], [])
    line.update_from(Line2D([], [], marker=vertices))
    assert line.get_marker() == vertices
    assert line.get_marker() is not vertices
