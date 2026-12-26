from pltrs.backend_bases import MouseEvent
from pltrs.figure import Figure


def test_mouse_event_hits_the_axes_patch():
    fig = Figure(figsize=(2, 2), dpi=100)
    lower = fig.add_axes([0, 0, 1, 1])
    upper = fig.add_axes([0, 0, 1, 1])
    upper.patch.set_width(0.25)

    assert MouseEvent("motion_notify_event", fig.canvas, 25, 100).inaxes is upper
    assert MouseEvent("motion_notify_event", fig.canvas, 100, 100).inaxes is lower
