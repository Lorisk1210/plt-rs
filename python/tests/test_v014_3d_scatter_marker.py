import numpy as np
import pytest

from pltrs.figure import Figure
from pltrs.markers import MarkerStyle


@pytest.mark.parametrize("marker", [0, "", np.array([[0, 1], [1, 1], [0, -1]])])
def test_scatter_uses_the_given_marker_path(marker):
    fig = Figure()
    ax = fig.add_subplot(projection="3d")
    points = ax.scatter([1, 2], [3, 4], [5, 6], marker=marker)
    fig.draw_without_rendering()

    style = MarkerStyle(marker)
    expected = style.get_path().transformed(style.get_transform())
    np.testing.assert_allclose(points.get_paths()[0].vertices, expected.vertices)
