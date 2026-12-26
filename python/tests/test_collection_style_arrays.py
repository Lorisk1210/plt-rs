"""Line widths and antialiasing flags on a collection."""

import numpy as np
import pytest

import pltrs
from pltrs.collections import LineCollection


@pytest.mark.parametrize("dtype", [np.float64, np.float32, np.int16])
def test_widths_keep_their_dtype_and_scale_the_dashes(dtype):
    lines = LineCollection([], linestyles=[(1, (2, 1)), (2, (3, 1))])
    widths = np.array([2, 3], dtype=dtype)
    lines.set_linewidths(widths)
    assert lines.get_linewidths() is widths
    assert lines._linewidths is widths
    assert lines.get_linestyles() == [(2, [4, 2]), (6, [9, 3])]
    widths[0] = 4
    assert lines.get_linewidths()[0] == 4
    lines.set_linewidths(widths[::-1].copy())
    widths[:] = 0
    assert lines.get_linewidths().tolist() == [3, 4]
    assert lines.get_linestyles() == [(3, [6, 3]), (8, [12, 4])]


def test_replacing_flags_detaches_the_previous_array():
    lines = LineCollection([])
    lines.set_antialiaseds(np.array([True, False]))
    flags = lines.get_antialiaseds()
    assert flags is lines._antialiaseds
    flags[0] = False
    assert not lines.get_antialiaseds().any()
    lines.set_antialiaseds(np.array([True, False, False])[::-1])
    flags[:] = True
    assert lines.get_antialiaseds().tolist() == [False, False, True]


def test_widths_with_two_columns_stay_as_rows():
    lines = LineCollection([], linestyles=["-", "--"])
    rows = np.array([[1., 2.], [3., 4.]])
    lines.set_linewidths(rows)
    assert lines.get_linewidths() is rows
    lines.set_linewidths(np.array([1., 3.]))
    assert lines.get_linewidths().tolist() == [1, 3]


def test_style_setters_send_independent_arrays_to_rust(monkeypatch):
    from pltrs.collections import _collections

    lines = LineCollection([])
    sent = []
    for name, values in [("set_linewidths", np.array([1.5, 2.])),
                         ("set_antialiaseds", np.array([True, False]))]:
        monkeypatch.setattr(_collections, name, lambda handle, array: sent.append(array))
        getattr(lines, name)(values)
        array = sent.pop()
        assert type(array) is np.ndarray and array.dtype == values.dtype
        assert not np.shares_memory(array, values)
        np.testing.assert_array_equal(array, values)


def test_style_setters_keep_scalar_conversions():
    class Reversed(np.ndarray):
        def __iter__(self):
            return reversed(self)

    lines = LineCollection([])
    lines.set_linewidths(np.array([1., 2.]).view(Reversed))
    lines.set_antialiaseds(np.array([False, True]).view(Reversed))
    assert lines._get("linewidth") == [2., 1.]
    assert lines._get("antialiased") == [True, False]
    lines.set_antialiaseds(np.ma.array([True, True], mask=[True, False]))
    assert lines.get_antialiaseds().tolist() == [False, True]
    with pytest.raises(ValueError, match="truth value of an array"):
        lines.set_antialiaseds(np.ones((2, 2), dtype=bool))
    assert lines.get_antialiaseds().tolist() == [False, True]


@pytest.mark.parametrize("scale", [True, False])
def test_widths_and_dashes_cycle_together(scale):
    with pltrs.rc_context({"lines.scale_dashes": scale}):
        lines = LineCollection([], linewidths=[1., 2., 4.],
                               linestyles=[(1, (3, 1)), "solid"])
        assert lines.get_linewidth() == [1, 2, 4] * 2
        by = [1, 2, 4] if scale else [1, 1, 1]
        assert [(offset, None if dashes is None else list(dashes))
                for offset, dashes in lines.get_linestyle()] == [
            (by[0], [3 * by[0], by[0]]), (0, None), (by[2], [3 * by[2], by[2]]),
            (0, None), (by[1], [3 * by[1], by[1]]), (0, None)]
