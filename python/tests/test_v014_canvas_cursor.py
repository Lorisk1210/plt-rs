from pltrs.backend_bases import MouseEvent, NavigationToolbar2
from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure


def test_toolbar_uses_the_top_images_cursor_methods():
    fig = Figure(figsize=(2, 2), dpi=100)
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.imshow([[1]])
    top = ax.imshow([[2]])
    top.get_cursor_data = lambda event: event.x
    top.format_cursor_data = lambda x: f"column {x}"
    canvas.draw()

    event = MouseEvent("motion_notify_event", canvas, 75, 100)
    message = NavigationToolbar2._mouse_event_to_message(event)
    assert message.splitlines()[-1] == "column 75"
