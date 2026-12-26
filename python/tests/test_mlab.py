"""Linear detrending along an axis."""

from unittest.mock import patch

import numpy as np
import pytest

from pltrs import mlab


@pytest.mark.parametrize("shape, axis", [((5, 24), 1), ((24, 5), 0),
                                         ((4, 5, 6), -1), ((4, 5, 6), -2)])
@pytest.mark.parametrize("dtype", [np.int16, np.float64])
def test_linear_detrend_fits_all_signals_in_one_call(shape, axis, dtype):
    x = (np.arange(120, dtype=dtype) ** 2 % 23).reshape(shape)[:, ::-1]
    expected = np.apply_along_axis(mlab.detrend_linear, axis, x)
    with patch.object(mlab._mlab, "detrend", wraps=mlab._mlab.detrend) as fit:
        result = mlab.detrend(x, "linear", axis=axis)
    fit.assert_called_once()
    assert result.dtype == expected.dtype
    assert result.strides == expected.strides
    np.testing.assert_array_equal(result, expected)


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_linear_detrend_keeps_nonfinite_values_in_their_signal(dtype):
    x = np.array([[1e6, 0.3, 1e6], [1, np.nan, 2]], dtype=dtype)
    result = mlab.detrend(x, mlab.detrend_linear, axis=1)
    expected = np.apply_along_axis(mlab.detrend_linear, 1, x)
    assert result.dtype == expected.dtype
    np.testing.assert_array_equal(result, expected)


def test_linear_detrend_warns_for_each_single_sample():
    with pytest.warns(RuntimeWarning, match="invalid value encountered") as caught:
        result = mlab.detrend([[1.], [2.]], mlab.detrend_linear, axis=1)
    assert len(caught) == 2
    assert np.isnan(result).all()


def test_linear_detrend_uses_the_programs_replacement(monkeypatch):
    monkeypatch.setattr(mlab, "detrend_linear", lambda row: row - row[0])
    result = mlab.detrend([[3, 5], [2, 1]], "linear", axis=1)
    np.testing.assert_array_equal(result, [[0, 2], [0, -1]])
