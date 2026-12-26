"""Logit labels use the current tick locations and style."""

from pltrs.ticker import LogitFormatter


def test_logit_minor_selection():
    formatter = LogitFormatter(minor=True)
    formatter.set_locs([.2, .3])
    assert formatter(.25) == ""
    assert formatter.format_data(.2) == r"$\mathdefault{0.2}$"


def test_logit_precision_for_data():
    formatter = LogitFormatter()
    formatter.set_locs([.23456, .23457])
    assert formatter.format_data(.23456) == r"$\mathdefault{0.23456}$"


def test_logit_labels_after_style_change():
    formatter = LogitFormatter()
    formatter.format_ticks([.1, .5, .9])
    formatter.set_one_half("HALF")
    formatter.use_overline(True)
    assert formatter(.5, 1) == r"$\mathdefault{HALF}$"
    assert formatter(.9, 2) == r"$\mathdefault{\overline{10^{-1}}}$"
