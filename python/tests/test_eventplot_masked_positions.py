"""Event plots with masked positions: the masked events come last, outside
the data limits."""

import numpy as np
import pytest

import pltrs.pyplot as plt
from pltrs.collections import EventCollection


@pytest.fixture
def ax():
    fig, ax = plt.subplots()
    yield ax
    plt.close(fig)


MASKED = np.ma.array([5., 1, 3], mask=[False, True, False])


@pytest.mark.parametrize("orientation, limits", [
    ("horizontal", [3, 0, 5, 2]), ("vertical", [0, 3, 2, 5])])
def test_one_row(ax, orientation, limits):
    events, = ax.eventplot(MASKED, orientation=orientation)
    assert events.get_positions() == [3, 5, 1]
    assert ax.dataLim.extents.tolist() == limits
    ax.figure.canvas.draw()


def test_rows_with_and_without_a_mask(ax):
    rows = ax.eventplot([MASKED, [4, 2]], colors=["red", "blue"])
    assert [row.get_positions() for row in rows] == [[3, 5, 1], [2, 4]]
    assert ax.dataLim.extents.tolist() == [2, -1, 5, 2]


def test_all_positions_masked(ax):
    events, = ax.eventplot(np.ma.array([2., 1], mask=True))
    assert events.get_positions() == [2, 1]
    assert ax.dataLim.extents.tolist() == [np.inf, np.inf, -np.inf, -np.inf]


@pytest.mark.parametrize("orientation, along", [("horizontal", 0), ("vertical", 1)])
def test_the_collection_puts_masked_events_last(orientation, along):
    events = EventCollection(MASKED, orientation=orientation, lineoffset=2, linelength=3)
    segments = np.array(events.get_segments())
    assert segments[:, :, along].tolist() == [[3, 3], [5, 5], [1, 1]]
    assert segments[:, :, 1 - along].tolist() == [[3.5, 0.5]] * 3
    events.set_positions(np.ma.array([9., 7, 8], mask=[False, True, False]))
    assert events.get_positions() == [8, 9, 7]
    events.add_positions([10])
    assert events.get_positions() == [7, 8, 9, 10]
