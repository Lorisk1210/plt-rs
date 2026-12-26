"""Style reads and labels for contour legends."""

import numpy as np
import pytest

import pltrs.pyplot as plt
from pltrs import _own_state
from pltrs.contour import QuadContourSet

from test_smoke import close_figures  # noqa: F401


Z = np.arange(16).reshape(4, 4)
LEVELS = [1, 4, 8, 12]


@pytest.mark.parametrize("filled, expected", [
    (False, ["edgecolors", "linewidths", "linestyles"]),
    (True, ["paths", "facecolors"]),
])
def test_legend_reads_each_array_once_per_call(monkeypatch, filled, expected):
    _, ax = plt.subplots()
    cs = (ax.contourf if filled else ax.contour)(Z, levels=LEVELS)
    reads = []
    hand_out = _own_state.hand_out

    def record(artist, state):
        if artist is cs:
            reads.append(state.name)
        return hand_out(artist, state)

    monkeypatch.setattr(_own_state, "hand_out", record)
    cs.legend_elements()
    assert reads == expected
    if filled:
        cs.set_facecolor("red")
    else:
        cs.set_linewidth(1)
        cs.set_linestyle("--")
    with pytest.raises(IndexError, match="index 1 is out of bounds"):
        cs.legend_elements()


def test_legend_reads_overridden_linewidth_at_each_level():
    calls = []

    class Contours(QuadContourSet):
        def get_linewidth(self):
            calls.append("width")
            return super().get_linewidth()

    _, ax = plt.subplots()
    cs = Contours(ax, Z, levels=LEVELS)
    calls.clear()
    cs.legend_elements()
    assert calls == ["width"] * len(LEVELS)


@pytest.mark.parametrize("filled", [False, True])
def test_legend_stops_at_first_missing_color(filled):
    _, ax = plt.subplots()
    cs = (ax.contourf if filled else ax.contour)(Z, levels=LEVELS)
    colors = iter([np.ones((4, 4)), np.ones((1, 4))])
    if filled:
        cs.get_facecolor = lambda: next(colors)
    else:
        cs.get_edgecolor = lambda: next(colors)
    with pytest.raises(IndexError, match="index 1 is out of bounds"):
        cs.legend_elements()


def test_legend_checks_empty_colors_before_reading_widths():
    _, ax = plt.subplots()
    cs = ax.contour(Z, levels=LEVELS)
    cs.set_edgecolor("none")
    cs._read_linewidth = lambda: pytest.fail("read widths after a missing color")
    with pytest.raises(IndexError, match="index 0 is out of bounds"):
        cs.legend_elements()


def test_legend_formats_levels_and_propagates_errors():
    _, ax = plt.subplots()
    cs = ax.contour(Z, levels=LEVELS, linewidths=[1, 2, 3, 4])
    handles, labels = cs.legend_elements("z", "{:.0f}".format)
    assert labels == [f"$z = {level}$" for level in LEVELS]
    assert [h.get_linewidth() for h in handles] == [1, 2, 3, 4]
    cs.get_linewidths()[0] = 5
    assert cs.legend_elements()[0][0].get_linewidth() == 5

    def fail(value):
        raise ValueError(f"bad level {value}")

    with pytest.raises(ValueError, match="bad level 1"):
        cs.legend_elements(str_format=fail)
