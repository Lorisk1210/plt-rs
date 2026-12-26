"""Tick positions set after a reset must survive in get_tick_params."""

import pytest

import pltrs
from pltrs.figure import Figure


@pytest.fixture(autouse=True)
def matplotlib_defaults():
    # The modern look turns the grid on and moves the layout between draws.
    with pltrs.rc_context():
        pltrs.rcdefaults()
        yield


@pytest.mark.parametrize("position, shown", [("both", True), ("none", False)])
def test_tick_position_without_labels_after_reset(position, shown):
    axis = Figure().subplots().xaxis
    axis.set_tick_params(reset=True, length=8)
    axis.set_ticks_position(position)
    assert axis.get_tick_params() == {
        "gridOn": False, "length": 8, "bottom": shown, "top": shown,
    }


def test_tick_right_after_reset():
    axis = Figure().subplots().yaxis
    axis.set_tick_params(which="both", reset=True)
    axis.tick_right()
    for level in ("major", "minor"):
        assert axis.get_tick_params(level) == {
            "gridOn": False, "left": False, "labelleft": False,
            "right": True, "labelright": True,
        }
    axis.set_ticks_position("left")
    assert axis.get_tick_params()["labelleft"]
    assert not axis.get_tick_params("minor")["labelright"]
