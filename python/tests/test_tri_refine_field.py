import numpy as np
import pytest

from pltrs import tri


@pytest.mark.parametrize("mask", [None, [True, False, True]])
@pytest.mark.parametrize("kind", ["default", "geom", "linear"])
def test_refinement_keeps_values_at_their_original_nodes(mask, kind):
    mesh = tri.Triangulation(
        [0., 1., 0., 1., 2.], [0., 0., 1., 1., 0.],
        [[0, 1, 2], [1, 3, 2], [1, 4, 3]], mask=mask)
    z = 2 * mesh.x + 3 * mesh.y
    if mask is not None:
        # Neither end node belongs to the visible triangle.
        z[[0, 4]] = [100., 200.]
    interp = None
    if kind == "geom":
        interp = tri.CubicTriInterpolator(mesh, z, kind="geom")
    elif kind == "linear":
        interp = tri.LinearTriInterpolator(mesh, z)

    refined, values = tri.UniformTriRefiner(mesh).refine_field(z, interp, subdiv=1)
    visible = np.unique(refined.get_masked_triangles())
    expected = 2 * refined.x[visible] + 3 * refined.y[visible]
    np.testing.assert_allclose(values[visible].filled(np.nan), expected, atol=1e-12)
