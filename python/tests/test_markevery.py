"""Marker selection from arrays and other sequences."""

import numpy as np
import pytest

from pltrs import _native
from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure
from pltrs.lines import Line2D


@pytest.mark.parametrize("every, replacement", [
    (np.array([True, False, True, False]), [False, True, False, True]),
    (np.array([0, -2]), [1, -1]),
    (np.array([-2, 0], dtype=">i4")[::-1], [1, -1]),
    (np.array([0, 2], dtype=np.uint16), [1, 3]),
    (np.array([0, 2], dtype=object), [1, 3]),
    ([0, 2], [1, 3]),
])
def test_markevery_follows_changes_in_place(every, replacement):
    line = Line2D(range(4), range(4), marker="o")
    line.set_markevery(every)
    assert line.get_markevery() is every
    assert _native.lines.marker_indices(line._native) == [0, 2]
    every[:] = replacement
    assert _native.lines.marker_indices(line._native) == [1, 3]


def test_markevery_empty_mask_and_index_overflow():
    line = Line2D(range(4), range(4), marker="o")
    line.set_markevery(np.array([], dtype=bool))
    assert _native.lines.marker_indices(line._native) == []
    with pytest.raises(OverflowError):
        line.set_markevery(np.array([0, 2**63], dtype=np.uint64))


@pytest.mark.skipif(np.lib.NumpyVersion(np.__version__) < "2.0.0",
                    reason="NumPy 2 added StringDType")
def test_markevery_rejects_strings_after_a_boolean_missing_value():
    dtype = np.dtypes.StringDType(na_object=True)
    every = np.array([True, "left", "", "right"], dtype=dtype)
    with pytest.raises(ValueError, match="not a recognized value"):
        _native.lines.markevery_indices(every, np.zeros((4, 2)), None)


@pytest.mark.parametrize("every, message", [
    (np.array([0., 2.]), "not a valid numpy fancy index"),
    (np.array([0, 2.], dtype=object), "not a valid numpy fancy index"),
    (np.array([[0, 2]]), "not a recognized value"),
    (np.ma.array([0, 2], mask=[False, True]), "not a recognized value"),
    (np.array([True, False]), "mask has 2 entries"),
    (np.array([0, 4]), "index 4 is out of range"),
])
def test_markevery_errors_wait_until_draw(every, message):
    fig = Figure()
    canvas = FigureCanvasAgg(fig)
    line, = fig.subplots().plot(range(4), "o")
    line.set_markevery(every)
    assert line.get_markevery() is every
    with pytest.raises(ValueError, match=message):
        canvas.draw()
