"""Event setters replace the paths from the previous geometry."""

import numpy as np
import pytest

from pltrs.collections import EventCollection


@pytest.mark.parametrize("method, args, expected", [
    ("set_positions", ([6, 4],), [[[4, 2], [4, 0]], [[6, 2], [6, 0]]]),
    ("add_positions", ([4],), [[[2, 2], [2, 0]], [[4, 2], [4, 0]]]),
    ("set_linelength", (4,), [[[2, 3], [2, -1]]]),
    ("set_lineoffset", (5,), [[[2, 6], [2, 4]]]),
    ("switch_orientation", (), [[[2, 2], [0, 2]]]),
])
def test_event_update_detaches_old_paths(method, args, expected):
    events = EventCollection([2], lineoffset=1, linelength=2)
    old = events.get_paths()[0]
    getattr(events, method)(*args)
    old.vertices[:] = -1
    np.testing.assert_array_equal(events.get_segments(), expected)


def test_replace_changed_event_positions():
    events = EventCollection([1, 2])
    events.get_paths()[0].vertices[:, 0] = 9
    events.set_positions([3, 5])
    np.testing.assert_array_equal(events.get_positions(), [3, 5])
