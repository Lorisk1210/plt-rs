"""Property cycle references respect the color selected by the cycle."""

import numpy as np
import pytest
from cycler import cycler

from pltrs import rc_context, rcParams, style
from pltrs.colors import ListedColormap, to_rgba, to_rgba_array
from pltrs.figure import Figure
from pltrs.lines import Line2D


def test_cycle_none_stays_transparent_with_explicit_alpha():
    with rc_context({"axes.prop_cycle": cycler(color=["red", "none"])}):
        cmap = ListedColormap(["red", "blue"]).with_extremes(bad=("C1", 0.5))
        assert cmap(np.nan) == (0, 0, 0, 0)
        np.testing.assert_array_equal(to_rgba_array("C3", [0.5, 1.0]),
                                      np.zeros((2, 4)))
    with rc_context({"axes.prop_cycle": cycler(color=["red", "blue"])}):
        assert to_rgba("C1", alpha=0.5) == (0, 0, 1, 0.5)


def test_cycle_index_can_exceed_native_integer_range():
    with rc_context({"axes.prop_cycle": cycler(color=["red", "blue", "cyan"])}):
        name = f"C{2**64}"
        assert to_rgba(name) == to_rgba("blue")
        np.testing.assert_array_equal(to_rgba_array([name, "C2"]),
                                      to_rgba_array(["blue", "cyan"]))


def test_a_style_sheets_cycle_is_one_object():
    with style.context("ggplot"):
        cycle = rcParams["axes.prop_cycle"]
        assert rcParams["axes.prop_cycle"] is cycle
        rcParams["lines.linewidth"] = 3
        assert rcParams["axes.prop_cycle"] is cycle
        cycle += cycler(alpha=[0.5] * len(cycle))
        assert rcParams["axes.prop_cycle"].keys == {"color", "alpha"}


def test_reading_the_cycle_does_not_validate_it_again(monkeypatch):
    def refuse(value):
        raise ValueError("validated again")

    with rc_context({"axes.prop_cycle": cycler(color=["red", "blue"])}):
        cycle = rcParams["axes.prop_cycle"]
        monkeypatch.setitem(rcParams.validate, "axes.prop_cycle", refuse)
        assert rcParams["axes.prop_cycle"] is cycle
        assert to_rgba("C1") == (0, 0, 1, 1)
        with pytest.raises(ValueError, match="validated again"):
            rcParams["axes.prop_cycle"] = cycler(color=["red"])


def test_a_new_cycle_applies_to_the_next_read():
    with rc_context({"axes.prop_cycle": cycler(color=["red"])}):
        cycle = rcParams["axes.prop_cycle"]
        assert to_rgba("C0") == (1, 0, 0, 1)
        with rc_context({"axes.prop_cycle": "cycler(color=['blue'])"}):
            assert to_rgba("C0") == (0, 0, 1, 1)
        assert rcParams["axes.prop_cycle"] is cycle
        assert to_rgba("C0") == (1, 0, 0, 1)


def test_line_colors_read_back_as_the_cycle_holds_them():
    colors = [(1, 0, 0), (0., 0., 1., 0.5), "g", np.array([0, 1, 1])]
    ax = Figure().subplots()
    ax.set_prop_cycle(color=colors)
    for color in colors:
        line, = ax.plot([0, 1])
        assert line.get_color() is color


@pytest.mark.parametrize("name", ["color", "markerfacecolor", "markeredgecolor"])
def test_line_colors_of_nans_read_back_as_given(name):
    line = Line2D([], [])
    for color in [(np.nan, 0, 0), (0, 0, np.nan, 0.5)]:
        line.set(**{name: color})
        assert getattr(line, f"get_{name}")() is color
