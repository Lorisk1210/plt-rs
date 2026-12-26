from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure


def test_draw_event_runs_before_the_figure_resumes():
    calls = []

    class CustomFigure(Figure):
        def draw(self, renderer):
            calls.append("before")
            super().draw(renderer)
            calls.append("after")

    canvas = FigureCanvasAgg(CustomFigure())
    canvas.mpl_connect("draw_event", lambda event: calls.append("event"))
    canvas.draw()
    assert calls == ["before", "event", "after"]
