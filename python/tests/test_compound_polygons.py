"""Compound paths copy their vertices and close each polygon."""

import numpy as np
import pytest

from pltrs.path import Path


@pytest.mark.parametrize("dtype", [np.float64, np.float32])
def test_compound_path_copies_strided_polygons(dtype):
    xy = np.arange(24, dtype=dtype).reshape(2, 6, 2)[:, ::-2]
    path = Path.make_compound_path_from_polys(xy)
    vertices = path.vertices.reshape(2, 4, 2)
    np.testing.assert_array_equal(vertices[:, :3], xy)
    np.testing.assert_array_equal(vertices[:, 3], 0)
    np.testing.assert_array_equal(
        path.codes, [Path.MOVETO, Path.LINETO, Path.LINETO, Path.CLOSEPOLY] * 2)
    assert not np.shares_memory(path.vertices, xy)
