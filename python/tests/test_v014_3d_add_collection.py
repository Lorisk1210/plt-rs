import numpy as np
import pytest

from pltrs.collections import LineCollection
from pltrs.figure import Figure
from pltrs.mpl_toolkits.mplot3d.art3d import Line3DCollection


def test_add_collection3d_keeps_a_subclass_with_its_own_projection():
    class ProjectedLines(LineCollection):
        def do_3d_projection(self):
            self.set_segments([[(0, 0), (0.05, 0.05)]])
            return 0

    fig = Figure()
    ax = fig.add_subplot(projection="3d")
    limits = ax.get_w_lims()
    lines = ProjectedLines([[(2, 3), (4, 5)]])
    ax.add_collection3d(lines, zs=7)
    fig.draw_without_rendering()

    assert isinstance(lines, ProjectedLines)
    np.testing.assert_allclose(lines.get_segments(), [[(0, 0), (0.05, 0.05)]])
    np.testing.assert_allclose(ax.get_w_lims(), limits)


@pytest.mark.parametrize("convert", [True, False])
def test_add_collection3d_applies_clipping_only_on_conversion(convert):
    fig = Figure()
    ax = fig.add_subplot(projection="3d")
    if convert:
        lines = LineCollection([[(0, 0), (1, 1)]])
    else:
        lines = Line3DCollection([[(0, 0, 0), (1, 1, 0)]])
    ax.add_collection3d(lines, axlim_clip=True)
    ax.set_xlim(0, 0.5)
    fig.draw_without_rendering()

    assert lines._axlim_clip is convert
    assert len(lines.get_segments()[0]) == (1 if convert else 2)
