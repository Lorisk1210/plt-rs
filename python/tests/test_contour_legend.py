"""The styles `ContourSet.legend_elements` reads from the levels."""

import numpy as np
import pytest

import pltrs.pyplot as plt
from pltrs.contour import QuadContourSet

from test_smoke import close_figures  # noqa: F401 (autouse: rcdefaults)

Z = np.arange(16.0).reshape(4, 4)
LEVELS = [1, 4, 8, 12]


def test_lines_have_the_style_of_their_level():
    _, ax = plt.subplots()
    cs = ax.contour(Z, levels=LEVELS, linewidths=[1, 2, 3, 4],
                    linestyles=["-", "--", ":", "-."], colors=["r", "g", "b", "k"])
    lines, labels = cs.legend_elements("z", "{:.0f}".format)
    assert labels == [f"$z = {level}$" for level in LEVELS]
    assert [line.get_linewidth() for line in lines] == [1, 2, 3, 4]
    np.testing.assert_array_equal([line.get_color() for line in lines], cs.get_edgecolor())
    cs.get_linewidths()[0] = 5
    assert cs.legend_elements()[0][0].get_linewidth() == 5


def test_rectangles_have_the_color_of_their_band():
    _, ax = plt.subplots()
    cs = ax.contourf(Z, levels=LEVELS)
    rectangles, _ = cs.legend_elements()
    np.testing.assert_array_equal([r.get_facecolor() for r in rectangles], cs.get_facecolor())


@pytest.mark.parametrize("filled, change, missing", [
    (True, {"facecolor": "red"}, 1),
    (False, {"edgecolor": "none"}, 0),
    (False, {"edgecolor": "red"}, 1),
    (False, {"linewidth": 1}, None),
    (False, {"linewidth": 1, "linestyle": "--"}, 1),
])
def test_a_level_without_a_style_fails(filled, change, missing):
    _, ax = plt.subplots()
    cs = (ax.contourf if filled else ax.contour)(Z, levels=LEVELS)
    cs.set(**change)
    if missing is None:
        assert len(cs.legend_elements()[0]) == len(LEVELS)
        return
    with pytest.raises(IndexError, match=f"index {missing} is out of bounds"):
        cs.legend_elements()


@pytest.mark.parametrize("getter", ["get_linewidth", "get_linewidths"])
def test_a_getter_of_the_program_is_called_at_each_level(getter):
    calls = []

    def widths(self):
        calls.append(getter)
        return np.ones(len(LEVELS) if len(calls) < 3 else 1)

    contours = type("Contours", (QuadContourSet,), {getter: widths})
    _, ax = plt.subplots()
    cs = contours(ax, Z, levels=LEVELS)
    calls.clear()
    with pytest.raises(IndexError, match="index 2 is out of bounds"):
        cs.legend_elements()
    assert len(calls) == 3
