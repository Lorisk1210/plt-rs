"""The background color and the text box share the same face color."""

from pltrs.colors import to_rgba
from pltrs.text import Text


def test_background_color_survives_patch_edit():
    text = Text(text="label", bbox=dict(fc="red", ec="black", alpha=0.5))
    patch = text.get_bbox_patch()
    text.set_backgroundcolor("green")
    assert patch.get_facecolor() == to_rgba("green", 0.5)
    assert patch.get_edgecolor() == to_rgba("black", 0.5)

    patch.set_edgecolor("blue")
    assert text.get_bbox_patch().get_facecolor() == to_rgba("green", 0.5)
    assert patch.get_edgecolor() == to_rgba("blue", 0.5)
