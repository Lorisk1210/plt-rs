"""Conversion of color sequences to RGBA rows."""

import numpy as np
import pytest

from pltrs import colors


@pytest.mark.parametrize("sequence", [list, tuple])
def test_palette_conversion_does_not_format_rows(sequence):
    rgb = np.linspace(0, 1, 15).reshape(5, 3)
    formatted = []

    def format_float(value):
        formatted.append(value)
        return str(value)

    with np.printoptions(formatter={"float_kind": format_float}):
        rgba = colors.to_rgba_array(sequence(rgb))
    assert not formatted
    np.testing.assert_array_equal(rgba, np.column_stack([rgb, np.ones(5)]))


def test_palette_checks_alpha_before_rows():
    palette = ["red"] * 4 + [np.array(["r", "g", "b"])]
    with pytest.raises(ValueError, match="'alpha' must be between 0 and 1"):
        colors.to_rgba_array(palette, alpha=2)
    with pytest.raises(ValueError, match="Invalid RGBA argument: array"):
        colors.to_rgba_array(palette)


def test_palette_uses_current_names(monkeypatch):
    names = colors.get_named_colors_mapping()
    palette = ["accent", "C0", "none", np.ma.masked, ("red", .5)]
    for spec in ["#123456", "#abcdef"]:
        monkeypatch.setitem(names, "accent", spec)
        np.testing.assert_array_equal(
            colors.to_rgba_array(palette),
            [colors.to_rgba(spec), colors.to_rgba("C0"), (0, 0, 0, 0),
             (0, 0, 0, 0), (1, 0, 0, .5)])
