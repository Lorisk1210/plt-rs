"""`None` among the heights of `bar` and the widths of `barh` in matplotlib 3.11."""

import datetime

import numpy as np
import pytest

from pltrs.figure import Figure

REFUSED = r"unsupported operand type\(s\) for \+: 'int' and 'NoneType'"


@pytest.mark.parametrize("method", ["bar", "barh"])
@pytest.mark.parametrize("align", ["center", "edge"])
def test_none_raises_and_the_bars_before_it_stay(method, align):
    ax = Figure().subplots()
    with pytest.raises(TypeError, match=REFUSED):
        getattr(ax, method)([0, 1, 2], [3, None, 5], align=align, color=["r", "g", "b"])
    assert ax.containers == []
    bar, = ax.patches
    assert bar.get_facecolor() == (1, 0, 0, 1)
    size = (0.8, 3) if method == "bar" else (3, 0.8)
    assert (bar.get_width(), bar.get_height()) == size


@pytest.mark.parametrize("heights", [[None, 1], None, np.array([None, 1], dtype=object)])
def test_none_in_the_first_bar_leaves_the_axes_empty(heights):
    ax = Figure().subplots()
    with pytest.raises(TypeError, match=REFUSED):
        ax.bar([0, 1], heights)
    assert len(ax.patches) == 0 and ax.containers == []


def test_missing_data_as_nan_or_mask_still_draws():
    ax = Figure().subplots()
    bars = [ax.bar([0, 1], [1, np.nan])]
    with pytest.warns(UserWarning, match="converting a masked element to nan"):
        bars.append(ax.bar([0, 1], np.ma.array([1.0, 2.0], mask=[False, True])))
    for container in bars:
        np.testing.assert_array_equal(container.datavalues, [1, np.nan])
        assert len(container.patches) == 2
    assert ax.containers == bars


def test_units_and_default_bases_still_draw():
    day = datetime.datetime(2020, 1, 1)
    step = datetime.timedelta(days=1)
    ax = Figure().subplots()
    assert len(ax.bar([day, day + step], [1, 2], width=step / 4).patches) == 2
    assert len(ax.bar([0, 1], [step, 2 * step], bottom=day).patches) == 2
    with pytest.raises(TypeError, match=REFUSED):
        ax.bar([day, day + step], [1, None])
    ax = Figure().subplots()
    assert [bar.get_xy() for bar in ax.barh(["a", "b"], [1, 2], left=None)] == [(0, -0.4), (0, 0.6)]
    with pytest.raises(TypeError, match=REFUSED):
        ax.barh(["a", "b"], [1, None])
    assert len(ax.patches) == 3
