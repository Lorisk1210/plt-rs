"""Changes to the public mapping of named colors."""

import pytest

from pltrs.colors import get_named_colors_mapping, to_hex, to_rgba


def test_add_color_names_through_dict_methods():
    names = get_named_colors_mapping()
    try:
        names.setdefault("custom:sky", "#80ccff")
        names.setdefault("custom:sky", "#ff0000")
        names |= {"custom:sun": "#ffcc00"}
        assert to_hex("custom:sky") == "#80ccff"
        assert to_hex("custom:sun") == "#ffcc00"
    finally:
        del names["custom:sky"], names["custom:sun"]


def test_pop_removes_names_from_color_lookup():
    names = get_named_colors_mapping()
    names["custom:sky"] = "#80ccff"
    names["custom:sun"] = "#ffcc00"
    assert names.popitem() == ("custom:sun", "#ffcc00")
    assert names.pop("custom:sky") == "#80ccff"
    assert names.pop("custom:sky", None) is None
    for name in ("custom:sky", "custom:sun"):
        with pytest.raises(ValueError, match="Invalid RGBA argument"):
            to_rgba(name)
