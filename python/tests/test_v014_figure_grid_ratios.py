import numpy as np
import pytest

from pltrs.figure import Figure
from pltrs.gridspec import GridSpec


def test_nested_grid_uses_current_widths_and_heights():
    fig = Figure(layout="none")
    widths = np.array([1., 1.])
    grid = fig.add_gridspec(1, 2, width_ratios=widths, wspace=0)
    nested = grid[1].subgridspec(2, 1, hspace=0)
    widths[0] = 3
    nested.get_height_ratios()[0] = 2

    width = fig.subplotpars.right - fig.subplotpars.left
    height = fig.subplotpars.top - fig.subplotpars.bottom
    box = nested[0].get_position(fig)
    assert box.width == pytest.approx(width / 4)
    assert box.height == pytest.approx(2 * height / 3)
    np.testing.assert_allclose(fig.add_subplot(nested[0]).get_position().bounds,
                               box.bounds)


@pytest.mark.parametrize("method", ["adjust", "tight", "draw", "execute"])
def test_layout_reads_changes_to_grid_ratios(method):
    automatic = method in ("draw", "execute")
    fig = Figure(layout="constrained" if automatic else "none")
    grid = GridSpec(1, 2, figure=fig if automatic else None)
    left, right = (fig.add_subplot(grid[i]) for i in range(2))
    fig.draw_without_rendering()

    grid.get_width_ratios()[0] = 2
    if method == "adjust":
        fig.subplots_adjust()
    elif method == "tight":
        fig.tight_layout()
    elif method == "execute":
        fig.get_layout_engine().execute(fig)
    else:
        fig.draw_without_rendering()
    assert left.get_position().width == pytest.approx(2 * right.get_position().width)
