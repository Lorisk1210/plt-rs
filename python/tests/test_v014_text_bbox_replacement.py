"""Replacing a text box leaves the previous patch independent."""

import pytest

from pltrs.colors import to_rgba
from pltrs.patches import BoxStyle
from pltrs.text import Text


@pytest.mark.parametrize("remove_first", [False, True])
def test_replacing_bbox_detaches_old_patch(remove_first):
    text = Text(text="label", bbox=dict(fc="red", boxstyle="round"))
    old = text.get_bbox_patch()
    if remove_first:
        text.set_bbox(None)
    text.set_bbox(dict(fc="blue", boxstyle="square"))
    old.set_facecolor("green")

    current = text.get_bbox_patch()
    assert current is not old
    assert isinstance(current.get_boxstyle(), BoxStyle.Square)
    assert current.get_facecolor() == to_rgba("blue")
    assert old.get_facecolor() == to_rgba("green")
    assert isinstance(old.get_boxstyle(), BoxStyle.Round)
