import numpy as np
import pytest

from pltrs.figure import Figure
from pltrs.layout_engine import TightLayoutEngine


@pytest.mark.parametrize("rect", [None, (None, .2, .9, None), [.2, None, None, .8]])
def test_tight_engine_fits_unspecified_sides(rect):
    reference = Figure(layout="none")
    expected = reference.subplots()
    reference.tight_layout(rect=rect)

    engine = TightLayoutEngine(rect=rect)
    fig = Figure(layout=engine)
    ax = fig.subplots()
    fig.draw_without_rendering()

    np.testing.assert_allclose(ax.get_position().bounds, expected.get_position().bounds)
    assert fig.get_layout_engine() is engine
    assert engine.get()["rect"] == rect
