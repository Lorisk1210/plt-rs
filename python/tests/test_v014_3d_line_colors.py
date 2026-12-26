import numpy as np
import pytest

from pltrs.colors import to_rgba_array
from pltrs.figure import Figure


@pytest.mark.parametrize("kind", ["quiver", "wireframe"])
@pytest.mark.parametrize("colors", [["red", "green"], ["blue", (1, 0, 0, 0.5)]])
def test_line_colors_cycle_after_projection(kind, colors):
    fig = Figure()
    ax = fig.add_subplot(projection="3d")
    if kind == "quiver":
        lines = ax.quiver([0, 1], [1, 2], 0, 0, 0, 1, color=colors)
    else:
        x, y = np.meshgrid(np.arange(3), np.arange(3))
        lines = ax.plot_wireframe(x, y, x + y, color=colors)
    fig.draw_without_rendering()

    assert len(lines.get_segments()) == 6
    np.testing.assert_allclose(lines.get_colors(), to_rgba_array(colors))
