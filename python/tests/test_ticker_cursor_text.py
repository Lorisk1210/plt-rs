"""Short coordinate labels use the axis resolution and numeric locale."""

import locale
from types import SimpleNamespace

import pytest

from pltrs.figure import Figure
from pltrs.ticker import EngFormatter, ScalarFormatter
from pltrs.transforms import Affine2D


def test_cursor_uses_the_formatter_locale(monkeypatch):
    settings = dict(locale.localeconv(), decimal_point=",", thousands_sep=".",
                    grouping=[3, 0])
    monkeypatch.setattr(locale, "localeconv", lambda: settings)
    ax = Figure(figsize=(6, 4), dpi=100).subplots()
    formatter = ScalarFormatter(useLocale=True)
    formatter.set_axis(ax.xaxis)
    assert formatter.format_data_short(.123456) == "0,123"
    assert formatter.format_data_short(1000010) == "1.000.010"


@pytest.mark.parametrize("name, expected", [("xaxis", "0.123457"), ("yaxis", "0.123")])
def test_cursor_uses_the_transform_of_a_custom_axis(name, expected):
    axes = SimpleNamespace(
        get_xaxis_transform=lambda: Affine2D().scale(1e6, 1),
        get_yaxis_transform=lambda: Affine2D().scale(1, 1e3))
    formatter = ScalarFormatter()
    formatter.set_axis(SimpleNamespace(__name__=name, axes=axes))
    assert formatter.format_data_short(.1234567893) == expected


def test_engineering_cursor_on_a_dummy_axis():
    formatter = EngFormatter("V")
    formatter.create_dummy_axis()
    assert formatter.format_data_short(.125) == "0.1250"
    formatter.axis.set_view_interval(0, .01)
    assert formatter.format_data_short(.125) == "0.125000"
