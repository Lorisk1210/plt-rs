"""Engineering offsets apply to every label and to the displayed unit."""

import pytest

from pltrs.figure import Figure
from pltrs.ticker import EngFormatter


@pytest.mark.parametrize("base, offset", [(1e9, "1 Hz+1 GHz"), (-1e9, "1 Hz−1 GHz")])
def test_explicit_engineering_offset(base, offset):
    fig = Figure()
    ax = fig.subplots()
    ax.set_xlim(base, base + 2)
    ax.set_xticks([base, base + 1, base + 2])
    ax.xaxis.set_major_formatter(EngFormatter("Hz", useOffset=base))
    fig.draw_without_rendering()
    assert [t.get_text() for t in ax.get_xticklabels()] == ["0", "1", "2"]
    assert ax.xaxis.get_offset_text().get_text() == offset


def test_engineering_offset_keeps_the_tick_precision():
    ax = Figure().subplots()
    ax.set_xlim(1e9, 1e9 + 2)
    formatter = EngFormatter("Hz", useOffset=True)
    ax.xaxis.set_major_formatter(formatter)
    assert formatter.format_ticks([1e9, 1e9 + 1, 1e9 + 2]) == ["−1", "0", "1"]
    assert formatter(1e9 + .1) == "−1"
    formatter.unit = "s"
    assert formatter.get_offset() == "1 s+1 Gs"
