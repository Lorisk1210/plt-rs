"""Mouse motion on linked axes."""

from pltrs._native import navigation
from pltrs.axes import Axes
from pltrs.backend_bases import MouseEvent
from pltrs.figure import Figure
from pltrs.widgets import MultiCursor


def test_ignored_motion_skips_hit_tests_but_reaches_other_callbacks(monkeypatch):
    fig = Figure()
    axes = fig.subplots(1, 2)
    cursor = MultiCursor(axes)
    move = MouseEvent._from_ax_coords("motion_notify_event", axes[1], (.25, .75))
    seen = []
    fig.canvas.mpl_connect(move.name, seen.append)
    hits = []
    contains = navigation.contains_point

    def hit_test(*args):
        hits.append(args)
        return contains(*args)

    monkeypatch.setattr(navigation, "contains_point", hit_test)
    cursor.set_active(False)
    move._process()
    cursor.set_active(True)
    lock = fig.canvas.widgetlock
    lock(axes[0])
    move._process()
    assert seen == [move, move]
    assert hits == []
    assert all(not line.get_visible() for line in cursor.vlines)

    lock.release(axes[0])
    lock(cursor)
    move._process()
    assert hits
    assert all(line.get_xdata() == (.25, .25) for line in cursor.vlines)


def test_custom_axes_can_enable_the_cursor_during_a_hit_test():
    class CustomAxes(Axes):
        def contains(self, event):
            cursor.set_active(True)
            return super().contains(event)

    ax = Figure().add_subplot(axes_class=CustomAxes)
    cursor = MultiCursor([ax])
    cursor.set_active(False)
    MouseEvent._from_ax_coords("motion_notify_event", ax, (.75, .25))._process()
    assert cursor.vlines[0].get_xdata() == (.75, .75)


def test_custom_motion_handlers_run_in_order_outside_the_axes(monkeypatch):
    calls = []

    class CustomCursor(MultiCursor):
        def ignore(self, event):
            calls.append("ignore")
            return False

    def contains(event):
        calls.append("contains")
        return False, {}

    fig = Figure()
    ax = fig.subplots()
    cursor = CustomCursor([ax])
    cursor.set_active(False)
    monkeypatch.setattr(ax, "contains", contains)
    monkeypatch.setattr(fig.canvas.widgetlock, "available",
                        lambda widget: calls.append("lock"))
    MouseEvent("motion_notify_event", fig.canvas, 0, 0)._process()
    assert calls == ["contains", "ignore"]
    assert not cursor.vlines[0].get_visible()


def test_cursor_uses_a_replaced_hit_test_while_locked(monkeypatch):
    fig = Figure()
    ax = fig.subplots()
    cursor = MultiCursor([ax])
    lock = fig.canvas.widgetlock
    lock(ax)

    def contains(event):
        lock.release(ax)
        return True, {}

    monkeypatch.setattr(ax, "contains", contains)
    MouseEvent._from_ax_coords("motion_notify_event", ax, (.75, .25))._process()
    assert cursor.vlines[0].get_xdata() == (.75, .75)


def test_custom_axes_list_can_enable_the_cursor():
    class AxesList(list):
        enable = None

        def __iter__(self):
            if self.enable is not None:
                self.enable()
            return super().__iter__()

    fig = Figure()
    ax = fig.subplots()
    axes = AxesList([ax])
    cursor = MultiCursor(axes)
    cursor.set_active(False)
    axes.enable = lambda: cursor.set_active(True)
    MouseEvent._from_ax_coords("motion_notify_event", ax, (.75, .25))._process()
    assert cursor.vlines[0].get_xdata() == (.75, .75)
