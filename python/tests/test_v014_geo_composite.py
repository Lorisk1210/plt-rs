import numpy as np

from pltrs.transforms import Affine2D, CompositeGenericTransform


def test_editing_the_affine_part_leaves_the_composite_unchanged():
    transform = CompositeGenericTransform(
        Affine2D().scale(2), Affine2D().translate(1, 1))

    affine = transform.get_affine().translate(4, 5)
    np.testing.assert_array_equal(affine.transform((1, 1)), [7, 8])
    np.testing.assert_array_equal(transform.transform((1, 1)), [3, 3])

    transform.get_matrix()[0, 2] = 100
    np.testing.assert_array_equal(transform.transform((1, 1)), [3, 3])
