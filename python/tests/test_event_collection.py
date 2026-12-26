"""Line offsets and lengths in EventCollection."""

import numpy as np
import pytest

from pltrs.collections import EventCollection
from pltrs.path import Path


@pytest.mark.parametrize("orientation", ["horizontal", "vertical"])
def test_move_event_lines(orientation):
    events = EventCollection([3, 1], orientation)
    events.set_lineoffset(-2)
    events.set_linelength(0.5)
    expected = np.array([[[1, -1.75], [1, -2.25]], [[3, -1.75], [3, -2.25]]])
    if orientation == "vertical":
        expected = expected[:, :, ::-1]
    np.testing.assert_array_equal(events.get_segments(), expected)


@pytest.mark.parametrize("segment", [
    np.empty((0, 2)), [[1, 0]], [[1, 0], [1, np.nan]], [[np.inf, 1], [np.inf, 0]],
])
def test_event_line_needs_two_points_after_cleanup(segment):
    events = EventCollection([1])
    events.set_segments([segment])
    with pytest.raises(IndexError):
        events.set_lineoffset(2)
    assert events.get_lineoffset() == 0


def test_event_line_uses_edited_paths():
    events = EventCollection([1])
    events.get_paths()[0].vertices[:, 0] = 4
    events.set_linelength(2)
    np.testing.assert_array_equal(events.get_segments(), [[[4, 1], [4, -1]]])
    events.get_paths()[0].vertices[1, 0] = np.nan
    with pytest.raises(IndexError):
        events.set_linelength(3)
    assert events.get_linelength() == 2


@pytest.mark.parametrize("override", ["class", "instance"])
def test_event_line_uses_custom_segments(override):
    class Events(EventCollection):
        def get_segments(self):
            return [np.zeros((1, 2))]

    events = Events([1])
    if override == "instance":
        getter = events.get_segments
        events = EventCollection([1])
        events.get_segments = getter
    with pytest.raises(IndexError):
        events.set_linelength(2)
    assert events.get_linelength() == 1


def test_event_line_keeps_subclass_data():
    class Events(EventCollection):
        _event_segments = None

    events = Events([1])
    events.set_lineoffset(2)
    np.testing.assert_array_equal(events.get_segments(), [[[1, 2.5], [1, 1.5]]])


def test_event_line_checks_points_after_custom_cleanup(monkeypatch):
    def one_point(path, *args, **kwargs):
        return Path([path.vertices[0], [0, 0]], [Path.MOVETO, Path.STOP])

    events = EventCollection([1])
    monkeypatch.setattr(Path, "cleaned", one_point)
    with pytest.raises(IndexError):
        events.set_lineoffset(2)
    assert events.get_lineoffset() == 0


def test_event_line_rejects_numeric_strings():
    events = EventCollection([1])
    with pytest.raises(TypeError):
        events.set_lineoffset("2")
    with pytest.raises(TypeError):
        events.set_linelength("2")
    np.testing.assert_array_equal(events.get_segments(), [[[1, 0.5], [1, -0.5]]])
