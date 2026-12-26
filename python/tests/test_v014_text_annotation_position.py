"""Annotation positions and extents before the first draw."""

import pytest

from pltrs.backends.backend_agg import RendererAgg
from pltrs.figure import Figure


def test_update_positions_refreshes_text_transform():
    ax = Figure(dpi=72).subplots()
    renderer = RendererAgg(300, 200, 72)
    note = ax.annotate("point", (0.25, 0.5), xytext=(3, 5), textcoords="offset points")
    for xy in [(0.25, 0.5), (0.75, 0.8)]:
        note.xy = xy
        note.update_positions(renderer)
        expected = ax.transData.transform(xy) + (3, 5)
        assert note.get_transform().transform(note.xyann) == pytest.approx(expected)


def test_annotation_extent_uses_last_renderer():
    ax = Figure(dpi=72).subplots()
    note = ax.annotate("point", (0.3, 0.4), fontsize=12)
    text = ax.text(0.3, 0.4, "point", fontsize=12)
    for dpi in [144, 72]:
        renderer = RendererAgg(300, 200, dpi)
        bounds = text.get_window_extent(renderer).bounds
        assert note.get_window_extent(renderer).bounds == pytest.approx(bounds)
        assert note.get_window_extent().bounds == pytest.approx(bounds)
