"""An axis reports the sides its first tick marks and labels use."""

import pytest

from pltrs.figure import Figure
from pltrs.ticker import FixedLocator


@pytest.mark.parametrize("name, side", [("xaxis", "top"), ("yaxis", "right")])
def test_tick_position_after_editing_the_first_tick(name, side):
    axis = getattr(Figure().subplots(), name)
    tick = axis.get_major_ticks()[0]
    tick.tick1line.set_visible(False)
    assert axis.get_ticks_position() == "unknown"
    tick.tick2line.set_visible(True)
    tick.label1.set_visible(False)
    tick.label2.set_visible(True)
    assert axis.get_ticks_position() == side


def test_tick_position_when_major_and_minor_ticks_disagree():
    axis = Figure().subplots().xaxis
    axis.set_minor_locator(FixedLocator([.1]))
    axis.get_minor_ticks()[0].tick2line.set_visible(True)
    assert axis.get_ticks_position() == "unknown"
    axis.get_major_ticks()[0].tick2line.set_visible(True)
    assert axis.get_ticks_position() == "default"
