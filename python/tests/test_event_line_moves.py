"""Moving the lines of an EventCollection and changing their length."""

import numpy as np
import pytest

from pltrs.collections import EventCollection
from pltrs.path import Path


@pytest.mark.parametrize("orientation, across", [("horizontal", 1), ("vertical", 0)])
def test_every_line_moves(orientation, across):
    events = EventCollection([3, 1], orientation)
    events.set_lineoffset(-2)
    events.set_linelength(0.5)
    segments = np.array(events.get_segments())
    assert segments[:, :, across].tolist() == [[-1.75, -2.25]] * 2
    assert segments[:, :, 1 - across].tolist() == [[1, 1], [3, 3]]


@pytest.mark.parametrize("second", [
    [[1, 0]], [[1, 0], [1, np.nan]], [[np.inf, 1], [np.inf, 0]], np.empty((0, 2))])
def test_a_line_of_no_two_points_refuses_the_move(second):
    events = EventCollection([1])
    events.set_segments([[[0, 1], [0, 0]], second])
    with pytest.raises(IndexError):
        events.set_lineoffset(2)
    with pytest.raises(IndexError):
        events.set_linelength(3)
    assert (events.get_lineoffset(), events.get_linelength()) == (0, 1)


def test_a_line_of_no_points_refuses_the_turn():
    events = EventCollection([1])
    events.set_segments([[[0, 1], [0, 0]], [[1, 0]]])
    events.switch_orientation()
    assert [segment.tolist() for segment in events.get_segments()] == [
        [[1, 0], [0, 0]], [[0, 1]]]
    events.set_segments([[[0, 1], [0, 0]], [[np.nan, 1], [np.nan, 0]]])
    with pytest.raises(ValueError):
        events.switch_orientation()
    assert not events.is_horizontal()


def test_a_curve_refuses_the_move():
    events = EventCollection([1])
    path = events.get_paths()[0]
    path.vertices = np.array([[0., 0], [1, 1], [2, 0]])
    path.codes = np.array([Path.MOVETO, Path.CURVE3, Path.CURVE3])
    with pytest.raises(ValueError):
        events.set_lineoffset(2)


def test_what_a_program_changed_in_a_path_moves():
    events = EventCollection([1, 2])
    events.get_paths()[1].vertices[:, 0] = 4
    events.set_linelength(2)
    assert np.array(events.get_segments())[:, :, 0].tolist() == [[1, 1], [4, 4]]
    events.get_paths()[1].vertices[1, 0] = np.nan
    with pytest.raises(IndexError):
        events.set_linelength(3)


@pytest.mark.parametrize("setter", ["set_lineoffset", "set_linelength"])
def test_text_is_refused_when_there_are_lines(setter):
    with pytest.raises(TypeError):
        getattr(EventCollection([1]), setter)("2")


def test_a_class_that_computes_its_segments_is_asked():
    class Short(EventCollection):
        def get_segments(self):
            return [segment[:1] for segment in super().get_segments()]

    with pytest.raises(IndexError):
        Short([1]).set_linelength(2)
