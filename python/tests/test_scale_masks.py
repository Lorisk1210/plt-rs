"""Masked inputs to nonlinear scale transforms."""

import numpy as np
import pytest

from pltrs.scale import AsinhTransform, LogitTransform, SymmetricalLogTransform


def test_logit_clip_keeps_invalid_probabilities_masked():
    values = np.ma.array([0., .2, .5, 1.], mask=[False, True, False, False])
    out = LogitTransform("clip").transform_non_affine(values)
    assert out.tolist() == [None, None, 0., None]


@pytest.mark.parametrize("transform", [AsinhTransform(1), SymmetricalLogTransform(10, 1, 1)])
def test_masked_transforms_keep_the_fill_value(transform):
    values = np.ma.array([.5, 1., 2.], mask=[False, True, False], fill_value=-99.)
    for mapping in (transform, transform.inverted()):
        out = mapping.transform_non_affine(values)
        np.testing.assert_array_equal(out.mask, values.mask)
        assert out.filled()[1] == -99.
