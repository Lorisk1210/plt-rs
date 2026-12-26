"""A text box follows the clipping settings of its text."""

from pltrs.figure import Figure
from pltrs.path import Path
from pltrs.text import Text
from pltrs.transforms import Affine2D, Bbox


def test_text_clips_the_box():
    text = Text(text="label", clip_on=False, bbox=dict(fc="green"))
    patch = text.get_bbox_patch()
    assert patch.get_clip_on() is False
    assert text.get_bbox_patch().get_clip_on() is False

    text.set_clip_on(True)
    text.set_clip_box(Bbox.from_extents(1, 2, 3, 4))
    text.set_clip_path(Path.unit_circle(), Affine2D())
    assert patch.get_clip_on() is True
    assert patch.get_clip_box() is text.get_clip_box()
    assert patch.get_clip_path() is text.get_clip_path()

    text.set_clip_box(None)
    text.set_clip_path(None)
    assert patch.get_clip_box() is None
    assert patch.get_clip_path() is None


def test_text_box_inherits_axes_clip_box():
    ax = Figure().subplots()
    text = ax.text(0.5, 0.5, "label", clip_on=True, bbox={})
    assert text.get_clip_box() is not None
    assert text.get_bbox_patch().get_clip_box() is text.get_clip_box()
