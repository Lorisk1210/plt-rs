import numpy as np
import pytest

from pltrs.colors import to_rgba_array
from pltrs.figure import Figure


@pytest.mark.parametrize("sampling", [
    {"rstride": 2, "cstride": 2},
    {"rcount": 3, "ccount": 3},
])
def test_surface_needs_colors_only_through_the_last_sampled_face(sampling):
    fig = Figure()
    ax = fig.add_subplot(projection="3d")
    x, y = np.meshgrid(np.arange(5), np.arange(5))
    colors = np.array([["r", "k", "b"], ["k", "k", "k"], ["c", "k", "m"]])
    surface = ax.plot_surface(x, y, x + y, facecolors=colors, shade=False,
                              **sampling)
    fig.draw_without_rendering()

    expected = to_rgba_array(["c", "r", "m", "b"])
    np.testing.assert_allclose(surface.get_facecolors(), expected)
    np.testing.assert_allclose(surface.get_edgecolors(), expected)
