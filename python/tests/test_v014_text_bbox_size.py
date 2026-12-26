"""Text box size and padding at the renderer's resolution."""

import pytest

from pltrs.backends.backend_agg import RendererAgg
from pltrs.figure import Figure


def test_update_bbox_uses_renderer_resolution():
    fig = Figure(dpi=72)
    text = fig.text(0.3, 0.4, "label", fontsize=12, bbox=dict(boxstyle="round"))
    for dpi in [144, 72]:
        renderer = RendererAgg(300, 200, dpi)
        text.update_bbox_position_size(renderer)
        patch = text.get_bbox_patch()
        bounds = text.get_window_extent(renderer)
        assert patch.get_width() == pytest.approx(bounds.width)
        assert patch.get_height() == pytest.approx(bounds.height)
        assert patch.get_mutation_scale() == renderer.points_to_pixels(12)
