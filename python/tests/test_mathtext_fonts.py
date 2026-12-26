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


def test_replaced_lookup_keeps_glyph_order(monkeypatch):
    calls = []

    def get_font(path):
        calls.append(path)
        if len(calls) == 3:
            raise OSError("third glyph")
        return object()

    monkeypatch.setattr(mathtext, "get_font", get_font)
    with pytest.raises(OSError, match="third glyph"):
        mathtext.MathTextParser("path").parse("$x+x+x$")
    assert calls[0] == calls[2] != calls[1]


def test_face_index_is_part_of_the_lookup(monkeypatch):
    def parse_path(*args):
        return (3, 1, 0), [
            (("DejaVuSans.ttf", i), 12, (97, 68), (x, 0))
            for x, i in enumerate([0, 1, 0])], []

    monkeypatch.setattr(mathtext._native_mathtext, "parse_path", parse_path)
    with pytest.raises(RuntimeError, match="Can not load face"):
        mathtext.MathTextParser("path").parse("$aaa$")
