"""Line widths and dash patterns that cycle at different lengths."""

import numpy as np
import pytest

import pltrs
from pltrs import lines
from pltrs.collections import LineCollection


def test_reading_widths_cycles_them_without_scaling_each_dash(monkeypatch):
    styles = [(1, (n, 1)) for n in range(1, 7)]
    traces = LineCollection([], linestyles=styles)
    traces.set_linewidth(np.arange(1., 5.))
    with monkeypatch.context() as patch:
        def unexpected(*args):
            pytest.fail("A width read scaled the dash patterns")

        patch.setattr(lines, "_scale_dashes", unexpected)
        widths = traces.get_linewidth()
    assert widths == [1., 2., 3., 4.] * 3
    assert traces.get_linestyle()[6] == (3., [3., 3.])
    widths[1] = 9.
    assert traces.get_linewidth() is widths
    assert traces.get_linewidth()[1] == 9.


@pytest.mark.parametrize("classic", [True, False])
def test_classic_mode_alone_disables_width_cycling(classic):
    widths = np.array([1., 2., 3.], dtype=np.float32)
    styles = [(0, (3, 1)), (1, (1, 2))]
    with pltrs.rc_context({"_internal.classic_mode": classic, "lines.scale_dashes": False}):
        traces = LineCollection([], linewidths=widths, linestyles=styles)
        if classic:
            assert traces.get_linewidth() is widths
            assert traces.get_linestyle() == styles
        else:
            assert traces.get_linewidth() == list(widths) * 2
            assert traces.get_linestyle() == styles * 3


def test_width_reads_preserve_dash_arithmetic_errors():
    class Dash(float):
        def __mul__(self, width):
            raise TypeError("custom dash")

    with pytest.raises(TypeError, match="custom dash"):
        LineCollection([], linewidths=[1., 2.], linestyles=(0, (Dash(3), 1))).get_linewidth()
    with np.errstate(over="raise"), pytest.raises(FloatingPointError):
        LineCollection([], linewidths=[1., np.finfo(float).max],
                       linestyles=(0, (3, 1))).get_linewidth()
