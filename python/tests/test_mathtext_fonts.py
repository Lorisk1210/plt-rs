"""Font identity, face indices and lookup errors in vector mathtext."""
from functools import lru_cache

import pytest

from pltrs import font_manager, mathtext


def test_repeated_faces_and_new_parses(monkeypatch):
    fonts = lru_cache(2)(font_manager._get_font.__wrapped__)
    monkeypatch.setattr(font_manager, "_get_font", fonts)
    parser = mathtext.MathTextParser("path")
    first = parser.parse("$x+x+x+x+x$")
    assert first.glyphs[0][0] is first.glyphs[-1][0]
    assert first.glyphs[0][0] is not first.glyphs[1][0]
    assert parser.parse("$x+x+x+x+x$") is first
    assert fonts.cache_info().misses == 2
    assert fonts.cache_info().hits <= 2
    fonts.cache_clear()
    assert parser.parse("$xxx$").glyphs[0][0] is not first.glyphs[0][0]


def test_font_eviction_order(monkeypatch):
    fonts = lru_cache(2)(font_manager._get_font.__wrapped__)
    monkeypatch.setattr(font_manager, "_get_font", fonts)
    parser = mathtext.MathTextParser("path")
    first = parser.parse("$x+x$").glyphs[0][0]
    parser.parse(r"$\mathbf{x}$")
    assert parser.parse("$x$").glyphs[0][0] is first
    many = parser.parse(r"$x+\mathbf{x}x$").glyphs
    assert many[0][0] is not many[-1][0]


@pytest.mark.parametrize("before_import", [False, True])
def test_replaced_lookup_keeps_glyph_order(monkeypatch, before_import):
    calls = []

    def get_font(path):
        calls.append(path)
        if len(calls) == 3:
            raise OSError("third glyph")
        return object()

    if before_import:
        # A replacement made before mathtext loads reaches both modules.
        monkeypatch.setattr(font_manager, "get_font", get_font)
    monkeypatch.setattr(mathtext, "get_font", get_font)
    with pytest.raises(OSError, match="third glyph"):
        mathtext.MathTextParser("path").parse("$x+x+x$")
    assert calls[0] == calls[2] != calls[1]


def test_font_path_subclass_sees_every_glyph(monkeypatch):
    calls = []

    class Path(font_manager.FontPath):
        def __init__(self, path, index):
            calls.append((path, index))

    monkeypatch.setattr(mathtext, "FontPath", Path)
    mathtext.MathTextParser("path").parse("$xxxxx$")
    assert len(calls) == 5


def test_invalid_face_keeps_the_eviction_order_up_to_the_error(monkeypatch):
    fonts = lru_cache(3)(font_manager._get_font.__wrapped__)
    monkeypatch.setattr(font_manager, "_get_font", fonts)
    sans = ("DejaVuSans.ttf", 0)
    serif = ("DejaVuSerif.ttf", 0)
    faces = [sans, serif, sans, ("DejaVuSerif.ttf", 1), serif, sans]

    def parse_path(*args):
        return (6, 1, 0), [(face, 12, (97, 68), (x, 0))
                           for x, face in enumerate(faces)], []

    monkeypatch.setattr(mathtext._native_mathtext, "parse_path", parse_path)
    path = font_manager._data_font_path(sans[0])
    first = font_manager.get_font(path)
    with pytest.raises(RuntimeError, match="Can not load face"):
        mathtext.MathTextParser("path").parse("$aaaaaa$")
    # The last successful lookup was Sans. The two new faces evict Serif.
    for file in ("cmr10.ttf", "cmmi10.ttf"):
        font_manager.get_font(font_manager._data_font_path(file))
    assert font_manager.get_font(path) is first
