"""Percentage labels use the current view and formatter settings."""

from pltrs.figure import Figure
from pltrs.ticker import PercentFormatter


def test_percent_label_after_zoom():
    ax = Figure().subplots()
    formatter = PercentFormatter(xmax=1)
    ax.xaxis.set_major_formatter(formatter)
    ax.set_xlim(0, 1)
    assert formatter.format_ticks([.12345]) == ["12%"]
    ax.set_xlim(.12, .13)
    assert formatter(.12345, 0) == "12.35%"
    assert formatter(.12345) == formatter.format_data(.12345)


def test_percent_label_after_new_settings():
    formatter = PercentFormatter(xmax=1, decimals=0)
    formatter.create_dummy_axis()
    formatter.set_locs([.5])
    assert formatter(.5) == "50%"
    formatter.symbol = " pct"
    assert formatter(.5) == "50 pct"
    formatter.xmax = 100
    formatter.decimals = 3
    assert formatter(.5) == "0.500 pct"
