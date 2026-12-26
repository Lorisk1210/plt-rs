"""How matplotlib containers list their children."""

from pltrs.container import BarContainer
from pltrs.figure import Figure
from pltrs.patches import Rectangle


def test_bars_return_a_fresh_list_from_the_tuple():
    bars = Figure().subplots().bar([0, 1], [1, 2], yerr=0.25, capsize=3)
    expected = list(bars)
    bars.patches.reverse()
    children = bars.get_children()
    assert children == expected
    children.clear()
    assert bars.get_children() == expected
    line, caps, collections = bars.errorbar.lines
    assert line is None
    assert bars.errorbar.get_children() == [*caps, *collections]


def test_bars_flatten_iterable_rectangles_and_unhashable_types():
    class Parts(Rectangle):
        def __iter__(self):
            return iter([None, [bar, bar]])

    class Unhashable(type):
        __hash__ = None

    class Group(list, metaclass=Unhashable):
        pass

    bar = Rectangle((0, 0), 1, 1)
    parts = Parts((0, 0), 1, 1)
    assert BarContainer([bar, parts]).get_children() == [bar, bar, bar]
    assert BarContainer([bar, Group([None, (bar,)])]).get_children() == [bar, bar]
    assert BarContainer([]).get_children() == []


def test_bar_container_subclass_iterates_once():
    class Bars(BarContainer):
        def __iter__(self):
            return self.items

    bar = Rectangle((0, 0), 1, 1)
    bars = Bars([])
    bars.items = iter([bar])
    assert bars.get_children() == [bar]


def test_bars_respect_iteration_added_to_rectangle(monkeypatch):
    bars = BarContainer([Rectangle((0, 0), 1, 1)])
    monkeypatch.setattr(Rectangle, "__iter__", lambda self: iter([None]), raising=False)
    assert bars.get_children() == []
