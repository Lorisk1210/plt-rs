import numpy as np
import pytest

from pltrs.transforms import Affine2D, CompositeAffine2D, CompositeGenericTransform


@pytest.mark.parametrize("compose", [CompositeAffine2D, CompositeGenericTransform])
def test_affine_product_keeps_single_precision(compose):
    first = np.array([[1, 0, 1e8], [0, 2, 1], [0, 0, 1]], dtype=np.float32)
    second = np.array([[1, 0, 1], [0, 1, 0], [0, 0, 1]], dtype=np.float32)
    transform = compose(Affine2D(first), Affine2D(second))

    assert transform.get_matrix().dtype == np.float32
    np.testing.assert_array_equal(transform.transform((-1e8, 1)), [0, 3])


def test_affine_inverse_keeps_single_precision():
    matrix = np.diag(np.array([3, 5, 1], dtype=np.float32))
    inverse = Affine2D(matrix).inverted().get_matrix()

    assert inverse.dtype == np.float32
    np.testing.assert_array_equal(inverse, np.linalg.inv(matrix))
