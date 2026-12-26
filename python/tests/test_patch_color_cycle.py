"""Resolve patch color cycle entries before applying an explicit alpha."""

import numpy as np
import pytest
from cycler import cycler

from pltrs import rc_context
from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure
from pltrs.patches import Rectangle


@pytest.mark.parametrize("color", ["C1", ("C1", 0.25)])
def test_cycle_none_suppresses_patch_opacity(color):
    with rc_context({"axes.prop_cycle": cycler(color=["red", "none"])}):
        patch = Rectangle((0, 0), 1, 1, color=color, alpha=0.5)
        assert patch.get_facecolor() == (0, 0, 0, 0)
        assert patch.get_edgecolor() == (0, 0, 0, 0)
        assert patch.get_hatchcolor() == (0, 0, 0, 0)
        patch.set_facecolor("#00000000")
        assert patch.get_facecolor() == (0, 0, 0, 0.5)
        patch.set_facecolor(color)
        assert patch.get_facecolor() == (0, 0, 0, 0)


def test_default_patch_cycle_none_leaves_the_background_visible():
    with rc_context({"axes.prop_cycle": cycler(color=["none"]),
                     "patch.facecolor": "C0"}):
        fig = Figure(figsize=(1, 1), dpi=40, facecolor="white")
        canvas = FigureCanvasAgg(fig)
        ax = fig.add_axes((0, 0, 1, 1))
        ax.set_axis_off()
        ax.add_patch(Rectangle((0, 0), 1, 1, alpha=0.5))
        canvas.draw()
        np.testing.assert_array_equal(np.asarray(canvas.buffer_rgba())[20, 20],
                                      [255, 255, 255, 255])


def test_patch_setters_use_the_current_cycle():
    with rc_context({"axes.prop_cycle": cycler(color=["blue"])}):
        patch = Rectangle((0, 0), 1, 1, color="C0")
    with rc_context({"axes.prop_cycle": cycler(color=["none"])}):
        assert patch.get_facecolor() == (0, 0, 1, 1)
        patch.set_alpha(0.5)
        assert patch.get_facecolor() == (0, 0, 0, 0)
    with rc_context({"axes.prop_cycle": cycler(color=["red"])}):
        patch.set_fill(True)
        assert patch.get_edgecolor() == (1, 0, 0, 0.5)
        assert patch.get_facecolor() == (1, 0, 0, 0.5)


def test_default_edge_cycle_none_stays_transparent():
    with rc_context({"axes.prop_cycle": cycler(color=["none"]),
                     "patch.edgecolor": "C0", "patch.force_edgecolor": True}):
        patch = Rectangle((0, 0), 1, 1, alpha=0.5)
        assert patch.get_edgecolor() == (0, 0, 0, 0)
