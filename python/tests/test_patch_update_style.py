"""Patch.update_from copies dashes and colors but keeps local stroke settings."""

import numpy as np

from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure
from pltrs.patches import Circle, Rectangle


def test_update_from_keeps_target_stroke_settings():
    source = Rectangle((0, 0), 1, 1, linewidth=4, linestyle="--", hatch="x",
                       hatchcolor="red", antialiased=True, hatch_linewidth=5,
                       capstyle="projecting", joinstyle="miter")
    target = Circle((2, 2), 1, linewidth=2, linestyle=":", antialiased=False,
                    hatch_linewidth=2, capstyle="round", joinstyle="bevel")
    target.update_from(source)
    assert target.get_linewidth() == 4
    assert target.get_linestyle() == ":"
    assert target.get_hatch() == "x"
    assert target.get_hatchcolor() == (1, 0, 0, 1)
    assert not target.get_antialiased()
    assert target.get_hatch_linewidth() == 2
    assert target.get_capstyle() == "round"
    assert target.get_joinstyle() == "bevel"


def test_update_from_draws_hatch_at_target_width():
    def pixels(patch):
        figure = Figure(figsize=(1, 1), dpi=72)
        canvas = FigureCanvasAgg(figure)
        ax = figure.add_axes((0, 0, 1, 1))
        ax.set_axis_off()
        ax.add_patch(patch)
        canvas.draw()
        return np.asarray(canvas.buffer_rgba()).copy()

    style = dict(hatch="/", hatchcolor="black", facecolor="white", edgecolor="none")
    source = Rectangle((0, 0), 1, 1, hatch_linewidth=6, **style)
    target = Rectangle((0, 0), 1, 1, hatch_linewidth=1)
    target.update_from(source)
    expected = Rectangle((0, 0), 1, 1, hatch_linewidth=1, **style)
    np.testing.assert_array_equal(pixels(target), pixels(expected))
