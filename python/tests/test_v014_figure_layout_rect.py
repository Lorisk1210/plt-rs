import numpy as np
import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("layout", ["tight", "constrained"])
@pytest.mark.parametrize("sequence", [list, np.array])
def test_draw_reads_changes_to_layout_rect(layout, sequence):
    fig = Figure(layout=layout)
    ax = fig.subplots()
    engine = fig.get_layout_engine()
    rect = sequence([0., 0., 1., 1.])
    engine.set(rect=rect)
    fig.draw_without_rendering()
    assert ax.get_position().x1 > .8

    rect[2] = .7
    fig.draw_without_rendering()
    assert .5 < ax.get_position().x1 < .7
