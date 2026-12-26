"""Read the Python color that matches an artist's native RGBA value."""

import gc

from cycler import cycler
import numpy as np
import pytest

import pltrs
import pltrs.pyplot as plt
from pltrs import _values, colors


@pytest.fixture
def line():
    with pltrs.rc_context({"axes.prop_cycle": cycler(color=[(1, 0, 0)])}):
        fig, ax = plt.subplots()
        line, = ax.plot([0, 1])
        try:
            assert line.get_color() == (1, 0, 0)
            yield line
        finally:
            plt.close(fig)


def test_rc_cycle_uses_the_first_match_and_restores_the_original(line):
    original = line.get_color()
    red = (1., 0., 0., 1.)
    with pltrs.rc_context({"axes.prop_cycle": cycler(color=[red, original])}):
        assert line.get_color() is line.get_color() is red
        pltrs.rcParams["axes.prop_cycle"] = cycler(color=[(0, 1, 0)])
        assert line.get_color() == (1., 0., 0., 1.)
    assert line.get_color() is original


def test_invalid_assignment_preserves_the_cycle(line):
    original = line.get_color()
    with pytest.raises(ValueError, match="Cannot put cycle reference"):
        pltrs.rcParams["axes.prop_cycle"] = cycler(color=["C1"])
    assert line.get_color() is original


def test_replacing_rcparams_applies_to_the_next_read(line, monkeypatch):
    params = pltrs.rcParams.copy()
    params["axes.prop_cycle"] = cycler(color=["red"])
    monkeypatch.setattr(pltrs, "rcParams", params)
    assert line.get_color() == "red"


@pytest.mark.parametrize("validators, key", [
    (pltrs.rcParams.validate, "axes.prop_cycle"),
    (pltrs.rcsetup._prop_validators, "color"),
])
def test_replaced_validators_run_on_the_next_read(line, monkeypatch, validators, key):
    def reject(cycle):
        raise ValueError("invalid cycle")

    monkeypatch.setitem(validators, key, reject)
    with pytest.raises(ValueError, match="invalid cycle"):
        line.get_color()


def test_cycle_uses_the_current_color_converter(line, monkeypatch):
    to_rgba = colors.to_rgba

    def convert(color, alpha=None):
        if color == (1, 0, 0):
            raise ValueError("invalid red")
        return to_rgba(color, alpha)

    monkeypatch.setattr(colors, "to_rgba", convert)
    with pytest.raises(ValueError, match="does not look like a color arg"):
        line.get_color()


def test_cycle_uses_the_current_by_key(line, monkeypatch):
    cycle = pltrs.rcParams["axes.prop_cycle"]
    monkeypatch.setattr(cycle, "by_key", cycler(color=["red"]).by_key)
    assert line.get_color() == "red"


def test_temporary_cycle_releases_its_index(line):
    with pltrs.rc_context({"axes.prop_cycle": cycler(color=[(1, 0, 0, 1)])}):
        assert line.get_color() == (1, 0, 0, 1)
    gc.collect()
    assert _values._rc_colors is None


def test_cycle_key_changes_still_run_the_validator(line):
    cycle = pltrs.rcParams["axes.prop_cycle"]
    cycle.change_key("color", "c")
    assert line.get_color() == (1, 0, 0)
    assert cycle.keys == {"color"}
    cycle.change_key("color", "unknown")
    with pytest.raises(ValueError, match="Unknown artist properties"):
        line.get_color()


@pytest.mark.parametrize("factory", [list, np.array])
def test_mutable_cycle_colors_are_checked_on_each_read(line, factory):
    red = factory([1., 0., 0.])
    pltrs.rcParams["axes.prop_cycle"] = cycler(color=[red])
    assert line.get_color() is red
    red[0] = 0
    assert line.get_color() == (1., 0., 0., 1.)
    red[0] = 2
    with pytest.raises(ValueError, match="does not look like a color arg"):
        line.get_color()


def test_cycle_follows_named_color_changes(line, monkeypatch):
    pltrs.rcParams["axes.prop_cycle"] = cycler(color=["red"])
    assert line.get_color() == "red"
    monkeypatch.setitem(colors.get_named_colors_mapping(), "red", "#00ff00")
    assert line.get_color() == (1., 0., 0., 1.)


def test_axes_cycle_takes_precedence_over_rc(line):
    ax = line.axes
    blue = (0., 0., 1.)
    ax.set_prop_cycle(color=[blue, "g"], linestyle=["-", "--"])
    assert ax.plot([1])[0].get_color() is blue
    assert ax.plot([1])[0].get_color() == "g"
    ax.set_prop_cycle(None)
    assert ax.plot([1])[0].get_color() == (1, 0, 0)
