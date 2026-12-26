"""Point filtering with integer coordinates."""

import numpy as np
import pytest

from pltrs.cbook import delete_masked_points


def test_integer_points_keep_arrays_and_convert_sequences():
    x = np.arange(6, dtype=np.int32)[::-2]
    y = np.array([0, 1, 2], dtype=np.uint64)
    labels = ["left", "right"]
    a, b, flags, other, color = delete_masked_points(
        x, y, [True, False, True], labels, "red")
    assert a is x and b is y
    assert type(flags) is np.ndarray and flags.dtype == np.bool_
    np.testing.assert_array_equal(flags, [True, False, True])
    assert other is labels and color == "red"


def test_integer_points_follow_masks_and_nonfinite_values():
    x = np.ma.array([1, 2, 3, 4], mask=[False, True, False, False])
    y = np.array([1., 2., np.inf, np.nan])
    colors = np.arange(12).reshape(4, 3)
    a, b, rows = delete_masked_points(x, y, colors)
    assert type(a) is np.ndarray
    np.testing.assert_array_equal(a, [1])
    np.testing.assert_array_equal(b, [1.])
    np.testing.assert_array_equal(rows, [[0, 1, 2]])


def test_integer_points_respect_masked_data_subclass():
    class WithSentinel(np.ndarray):
        def __array_ufunc__(self, ufunc, method, *inputs, **kwargs):
            if ufunc is np.isfinite:
                return np.asarray(self) != -1
            return NotImplemented

    x = np.array([0, -1, 2]).view(WithSentinel)
    plain, masked = delete_masked_points(x, np.ma.array(x))
    assert type(plain) is np.ndarray and type(masked) is WithSentinel
    np.testing.assert_array_equal(plain, [0, 2])
    np.testing.assert_array_equal(np.asarray(masked), [0, 2])


def test_integer_points_reject_invalid_shapes():
    with pytest.raises(ValueError, match="Masked arrays must be 1-D"):
        delete_masked_points([1, 2], np.ma.array([[1], [2]]))

    class TwoRows(np.ndarray):
        def __len__(self):
            return 2

    # np.asarray drops the subclass and exposes all three rows.
    with pytest.raises(ValueError):
        delete_masked_points([1, 2], np.arange(3).view(TwoRows))
