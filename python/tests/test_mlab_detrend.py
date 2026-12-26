"""Trends removed along an axis, as matplotlib's `mlab` removes them."""

import numpy as np
import pytest

from pltrs import mlab


@pytest.mark.parametrize("shape, axis", [((5, 24), 1), ((24, 5), 0),
                                         ((4, 5, 6), -1), ((4, 5, 6), -2)])
@pytest.mark.parametrize("dtype", [np.int16, np.float64])
def test_each_signal_loses_its_own_line(shape, axis, dtype):
    x = (np.arange(120, dtype=dtype) ** 2 % 23).reshape(shape)[:, ::-1]
    expected = np.apply_along_axis(mlab.detrend_linear, axis, x)
    result = mlab.detrend(x, "linear", axis=axis)
    assert result.dtype == expected.dtype
    assert result.strides == expected.strides
    np.testing.assert_array_equal(result, expected)


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_a_nan_stays_in_its_signal(dtype):
    x = np.array([[1e6, 0.3, 1e6], [1, np.nan, 2]], dtype=dtype)
    result = mlab.detrend(x, mlab.detrend_linear, axis=1)
    expected = np.apply_along_axis(mlab.detrend_linear, 1, x)
    assert result.dtype == expected.dtype
    np.testing.assert_array_equal(result, expected)


def test_each_signal_of_one_sample_warns():
    with pytest.warns(RuntimeWarning, match="invalid value encountered") as caught:
        result = mlab.detrend([[1.], [2.]], mlab.detrend_linear, axis=1)
    assert len(caught) == 2
    assert np.isnan(result).all()


def test_a_replaced_detrend_linear_is_called(monkeypatch):
    monkeypatch.setattr(mlab, "detrend_linear", lambda row: row - row[0])
    result = mlab.detrend([[3, 5], [2, 1]], "linear", axis=1)
    np.testing.assert_array_equal(result, [[0, 2], [0, -1]])


def test_the_mean_goes_from_arrays_of_any_dimension():
    x = np.arange(24.).reshape(2, 3, 4) ** 2
    for axis in (None, 0, 1, -1):
        expected = x - x.mean(axis, keepdims=True)
        np.testing.assert_array_equal(mlab.detrend_mean(x, axis), expected)
    np.testing.assert_array_equal(mlab.detrend(x, "mean", axis=2),
                                  x - x.mean(2, keepdims=True))
    with pytest.raises(np.exceptions.AxisError):
        mlab.detrend_mean(x, -4)
