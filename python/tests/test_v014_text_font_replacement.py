"""A text owns its current font properties."""

import pytest

from pltrs.text import Text


@pytest.mark.parametrize("method", ["set_fontproperties", "update_from"])
def test_old_font_properties_cannot_change_text(method):
    text = Text(text="label", size=12)
    old = text.get_fontproperties()
    other = Text(size=21, weight="normal")
    if method == "update_from":
        text.update_from(other)
    else:
        text.set_fontproperties(other.get_fontproperties())

    old.set_weight("bold")
    assert text.get_size() == 21
    assert text.get_weight() == "normal"
    text.get_fontproperties().set_size(18)
    assert text.get_size() == 18
    assert other.get_size() == 21
