"""Event collections of a program's class with segments of its own."""

import numpy as np

from pltrs.collections import EventCollection


class Shifted(EventCollection):
    def get_segments(self):
        return [segment + 10 for segment in super().get_segments()]


class Doubled(EventCollection):
    def set_segments(self, segments):
        super().set_segments([2 * np.asarray(segment) for segment in segments])


class FirstPath(EventCollection):
    def get_paths(self):
        return super().get_paths()[:1]


def segments(events):
    return [segment.tolist() for segment in EventCollection.get_segments(events)]


def test_a_change_moves_the_segments_that_the_class_gives():
    events = Shifted([1, 2])
    events.set_lineoffset(3)
    assert segments(events) == [[[11, 3.5], [11, 2.5]], [[12, 3.5], [12, 2.5]]]
    events.set_linelength(4)
    assert segments(events) == [[[21, 5], [21, 1]], [[22, 5], [22, 1]]]
    events.switch_orientation()
    assert segments(events) == [[[15, 31], [11, 31]], [[15, 32], [11, 32]]]
    assert events.get_orientation() == "vertical"


def test_the_segments_go_through_the_setter_of_the_class():
    events = Doubled([1, 2])
    assert segments(events) == [[[2, 1], [2, -1]], [[4, 1], [4, -1]]]
    events.set_positions([5, 3])
    assert segments(events) == [[[6, 1], [6, -1]], [[10, 1], [10, -1]]]
    events.set_lineoffset(3)
    assert segments(events) == [[[12, 7], [12, 5]], [[20, 7], [20, 5]]]


def test_the_segments_are_those_of_all_paths():
    events = FirstPath([1, 2])
    events.set_lineoffset(3)
    assert segments(events) == [[[1, 3.5], [1, 2.5]], [[2, 3.5], [2, 2.5]]]
    assert events.get_positions() == [1, 2]
