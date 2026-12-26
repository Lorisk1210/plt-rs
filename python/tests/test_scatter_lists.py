"""List and tuple inputs to Axes.scatter in matplotlib 3.11."""

import numpy as np
import pytest

from pltrs.figure import Figure


def test_scatter_combines_masks_from_a_list_subclass_and_nested_arrays():
    class MaskedList(list):
        _mask = np.array([False, True, False, False])

    x = MaskedList([1., 2., 3., 4.])
    y = [np.ma.array([5., 6., 7., 8.], mask=[False, False, True, False])]
    points = Figure().subplots().scatter(x, y, s=[1., 2., 3., np.nan])
    offsets = points.get_offsets()
    np.testing.assert_array_equal(offsets.data, [[1, 5], [2, 6], [3, 7], [4, 8]])
    np.testing.assert_array_equal(offsets.mask, [[0, 0], [1, 1], [1, 1], [1, 1]])


def test_scatter_keeps_unsigned_sizes_and_converts_mixed_coordinates():
    sizes = [2**63, 2**64 - 1]
    points = Figure().subplots().scatter([True, False], (3, 4.5), s=sizes)
    np.testing.assert_array_equal(points.get_offsets(), [[1, 3], [0, 4.5]])
    assert points.get_sizes().dtype == np.uint64
    np.testing.assert_array_equal(points.get_sizes(), sizes)


@pytest.mark.parametrize("sizes, dtype", [
    ([True, False], "bool"),
    ([1, 2**64], "object"),
])
def test_scatter_rejects_boolean_and_object_sizes(sizes, dtype):
    with pytest.raises(ValueError, match=f"s must be float, but has type {dtype}"):
        Figure().subplots().scatter([1., 2.], [3., 4.], s=sizes)
