"""An axis update returns only the ticks that are drawn."""

import pytest

import pltrs
from pltrs.figure import Figure
from pltrs.ticker import FixedLocator


@pytest.fixture(autouse=True)
def matplotlib_defaults():
    # The modern look turns the grid on and moves the layout between draws.
    with pltrs.rc_context():
        pltrs.rcdefaults()
        yield


@pytest.mark.parametrize("level", ["major", "minor"])
def test_hidden_ticks_skip_the_formatter_until_the_grid_is_visible(level):
    axis = Figure().subplots().xaxis
    axis.set_ticks([.11, .22], minor=level == "minor")
    labels = []

    def label(value, pos):
        labels.append(value)
        return str(value)

    getattr(axis, f"set_{level}_formatter")(label)
    axis.set_tick_params(which=level, bottom=False, top=False,
                         labelbottom=False, labeltop=False)
    assert all(t._major != (level == "major") for t in axis._update_ticks())
    assert labels == []
    axis.grid(True, which=level)
    drawn = axis._update_ticks()
    assert [t.get_loc() for t in drawn if t._major == (level == "major")] == [.11, .22]
    assert labels == [.11, .22]


def test_log_tick_positions_near_zero():
    ax = Figure().subplots()
    ax.set_xscale("log")
    ax.set_xlim(1e-10, 1e-8)
    ax.xaxis.set_major_locator(FixedLocator(
        [-1e-11, 0, 1e-12, 1e-10, 1e-9, 1e-8, 1.2e-8]))
    ticks = ax.xaxis._update_ticks()
    assert [t.get_loc() for t in ticks if t._major] == [1e-10, 1e-9, 1e-8]


def test_inverted_view_uses_its_width_for_the_boundary_tolerance():
    ax = Figure().subplots()
    ax.set_xlim(1e8 + 1, 1e8)
    ax.xaxis.set_major_locator(FixedLocator(
        [1e8 - .01, 1e8, 1e8 + 1, 1e8 + 1.01]))
    assert [t.get_loc() for t in ax.xaxis._update_ticks()] == [1e8, 1e8 + 1]
