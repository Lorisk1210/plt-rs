import numpy as np
import pytest

from pltrs.figure import Figure
from pltrs.mpl_toolkits.mplot3d.art3d import Poly3DCollection


@pytest.mark.parametrize("replace", [False, True])
def test_masked_vertex_breaks_the_projected_polygon(replace):
    fig = Figure()
    ax = fig.add_subplot(projection="3d")
    vertices = np.ma.array(
        [[(0, 0, 0), (1, 0, 1), (10, 2, 2), (0, 1, 1)]], mask=False)
    vertices.mask[0, 2, 1] = True
    poly = Poly3DCollection(vertices.data if replace else vertices)
    ax.add_collection3d(poly)
    if replace:
        poly.set_verts(vertices)
    fig.draw_without_rendering()

    assert ax.get_xlim()[1] > 10
    path, = poly.get_paths()
    np.testing.assert_array_equal(np.isnan(path.vertices).all(axis=1),
                                  [False, False, True, False, False])
    poly._invalid_vertices[0, 2] = False
    fig.draw_without_rendering()
    assert np.isfinite(poly.get_paths()[0].vertices).all()
