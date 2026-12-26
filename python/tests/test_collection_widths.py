"""Line widths and dash patterns that cycle at different lengths."""

import numpy as np
import pytest

import pltrs
from pltrs import lines
from pltrs.collections import Collection, LineCollection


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


@pytest.mark.parametrize("cls", [Collection, LineCollection])
def test_width_reads_use_custom_broadcast_rules(cls, monkeypatch):
    broadcast = Collection._bcast_lwls

    def capped(widths, dashes):
        return broadcast(np.minimum(widths, 2.), dashes)

    monkeypatch.setattr(cls, "_bcast_lwls", staticmethod(capped))
    traces = LineCollection([], linewidths=[1., 2., 3.], linestyles=['-', (1, (3, 1))])
    assert traces.get_linewidth() == [1., 2., 2.] * 2
    assert traces.get_linestyle()[-1] == (2., [6., 2.])


def test_classic_mode_does_not_count_widths():
    class Widths(np.ndarray):
        def __len__(self):
            raise TypeError("no length")

    widths = np.array([1., 2.]).view(Widths)
    with pltrs.rc_context({"_internal.classic_mode": True}):
        traces = LineCollection([], linewidths=widths)
        assert traces.get_linewidth() is widths


def test_width_reads_preserve_dash_arithmetic_errors():
    class DashType(type):
        def __eq__(cls, other):
            return other is float

    class Dash(float, metaclass=DashType):
        def __mul__(self, width):
            raise TypeError("custom dash")

    with pytest.raises(TypeError, match="custom dash"):
        LineCollection([], linewidths=[1., 2.], linestyles=(0, (Dash(3), 1))).get_linewidth()
    with np.errstate(over="raise"), pytest.raises(FloatingPointError):
        LineCollection([], linewidths=[1., np.finfo(float).max],
                       linestyles=(0, (3, 1))).get_linewidth()
