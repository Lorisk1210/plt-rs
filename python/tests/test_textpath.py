"""TextPath uses the same outlines as TextToPath.get_text_path."""

import numpy as np
import pytest

from pltrs import textpath
from pltrs.font_manager import FontProperties
from pltrs.path import Path


def test_text_path_keeps_the_native_arrays(monkeypatch):
    verts = np.array([[1., 2.], [3., 4.]])
    codes = np.array([Path.MOVETO, Path.LINETO])
    monkeypatch.setattr(textpath._textpath, "get_text_path", lambda *args: (verts, codes))
    path = textpath.TextPath((0, 0), "I")
    assert path._vertices is verts and path.codes is codes


@pytest.mark.parametrize("s, ismath", [
    ("AV office", False),
    (r"$\frac{x}{2}$", True),
    ("a\t\n\U0010ffffb", False),
])
def test_text_path_matches_the_public_lists(s, ismath):
    prop = FontProperties(size=textpath.TextToPath.FONT_SCALE)
    verts, codes = textpath.text_to_path.get_text_path(prop, s, ismath=ismath)
    assert type(verts) is list and type(verts[0]) is np.ndarray
    assert type(codes) is list and type(codes[0]) is np.uint8

    path = textpath.TextPath((0, 0), s, prop=prop)
    np.testing.assert_array_equal(path.vertices, verts)
    np.testing.assert_array_equal(path.codes, codes)
    assert not path.vertices.flags.writeable and not path.codes.flags.writeable


def test_blank_text_keeps_an_empty_code_list():
    verts, codes = textpath.text_to_path.get_text_path(FontProperties(), "  ")
    assert verts.shape == (0, 2) and codes == []
    with pytest.raises(AttributeError, match="'list' object has no attribute 'flags'"):
        textpath.TextPath((0, 0), "  ")


@pytest.mark.parametrize("target", [textpath.TextToPath, textpath.text_to_path])
def test_text_path_calls_a_replaced_get_text_path(monkeypatch, target):
    def replacement(*args, ismath):
        assert args[-1] == "$x$" and ismath is True
        return [(2, 4)], [Path.MOVETO]

    monkeypatch.setattr(target, "get_text_path", replacement)
    path = textpath.TextPath((3, 5), "$x$", size=50)
    np.testing.assert_array_equal(path.vertices, [[4, 7]])
    np.testing.assert_array_equal(path.codes, [Path.MOVETO])
