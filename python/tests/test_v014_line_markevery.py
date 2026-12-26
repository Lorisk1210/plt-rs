import pytest

from pltrs.figure import Figure
from pltrs.lines import Line2D


@pytest.mark.parametrize("drawstyle", ["default", "steps-mid"])
def test_markevery_is_checked_only_when_sampling_points(drawstyle):
    fig = Figure()
    line = Line2D([], [], marker="o", drawstyle=drawstyle, markevery=(0, 1, 2))
    fig.subplots().add_line(line)
    fig.draw_without_rendering()

    line.set_data([0, 1], [1, 2])
    line.set_markeredgecolor("invalid")
    with pytest.raises(ValueError, match="Invalid RGBA argument"):
        fig.draw_without_rendering()
    line.set_markeredgecolor("red")
    with pytest.raises(ValueError, match="markevery.*len is not 2"):
        fig.draw_without_rendering()
    line.set_markevery(1)
    fig.draw_without_rendering()
