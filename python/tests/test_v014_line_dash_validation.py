import pytest

from pltrs.figure import Figure
from pltrs.lines import Line2D


@pytest.mark.parametrize("dashes, message", [
    ((0, 0), "At least one value in the dash list must be positive"),
    ((2, -1), "All values in the dash list must be non-negative"),
])
@pytest.mark.parametrize("direct", [True, False])
def test_check_dash_lengths_only_when_drawing_a_stroke(dashes, message, direct):
    fig = Figure()
    ax = fig.subplots()
    if direct:
        line = Line2D([0, 1], [1, 0], linestyle=(0, dashes), linewidth=0)
        ax.add_line(line)
    else:
        line, = ax.plot([1, 0], dashes=dashes, linewidth=0)
    assert line.is_dashed()
    fig.draw_without_rendering()

    line.set_linewidth(1)
    with pytest.raises(ValueError, match=message):
        fig.draw_without_rendering()
    line.set_dashes((2, 1))
    fig.draw_without_rendering()
