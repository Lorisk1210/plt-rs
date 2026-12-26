"""Path.to_polygons closes the vertices before it applies the transform."""

import numpy as np
import pytest

from pltrs.path import Path
from pltrs.transforms import Affine2D


@pytest.mark.parametrize("first, last, indices", [
    (1, 2, [0, 1, 2, 0]),
    (1, 1, [0, 1, 2]),
    (np.nan, np.nan, [0, 1, 2, 0]),
])
def test_affine_polygon_closure(first, last, indices):
    vertices = np.array([[last, 0], [3, 4], [first, 0]], dtype=float)[::-1]
    path = Path(vertices, readonly=True)
    # This transform maps both finite endpoints to the same point.
    transform = Affine2D().scale(0, 2).translate(1, 2)
    polygon, = path.to_polygons(transform)
    np.testing.assert_array_equal(polygon, transform.transform(vertices[indices]))
    assert polygon.dtype == np.float64
    assert not np.shares_memory(polygon, vertices)


def test_custom_transform_gets_the_closing_row_view():
    class Custom(Affine2D):
        def frozen(self):
            return self

        def transform(self, values):
            return values

    class CustomFrozen(Affine2D):
        def frozen(self):
            affine = super().frozen()
            affine.transform_affine = lambda values: values
            return affine

    path = Path([[0, 0], [1, 0], [0, 1]])
    for transform in (None, Custom(), CustomFrozen()):
        polygon, = path.to_polygons(transform)
        assert isinstance(polygon, list)
        assert len(polygon) == 4
        assert np.shares_memory(polygon[-1], path.vertices[0])
