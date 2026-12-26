"""AsinhScale uses numpy's arithmetic in both directions, as matplotlib does."""

import numpy as np
import pytest

from pltrs.scale import AsinhScale


@pytest.mark.parametrize("function", [np.arcsinh, np.sinh])
@pytest.mark.parametrize("width", [1.0, 2.5])
def test_asinh_arrays(function, width):
    transform = AsinhScale(linear_width=width).get_transform()
    if function is np.sinh:
        transform = transform.inverted()
    values = np.array([-np.inf, -1e300, -0.0, 0.0, 1e-310, 2.0, 711.0, np.inf, np.nan])
    column = np.column_stack([values, values])[::-1, :1]
    column.flags.writeable = False
    masked = np.ma.array(values, mask=values == 2.0)
    with np.errstate(all="ignore"):
        for x in (column, values, masked, values[:0], values[2:6].astype("f4")):
            expected = width * function(x / width)
            actual = transform.transform(x)
            assert actual.shape == x.shape
            assert actual.dtype == expected.dtype
            assert not np.shares_memory(actual, x)
            np.testing.assert_array_equal(
                np.ma.getmaskarray(actual), np.ma.getmaskarray(expected))
            np.testing.assert_array_equal(np.ma.getdata(actual), np.ma.getdata(expected))
            np.testing.assert_array_equal(np.signbit(actual), np.signbit(expected))
    scalar = transform.transform_non_affine(np.array(2.0))
    assert type(scalar) is np.float64
    assert scalar == width * function(2.0 / width)


def test_asinh_unit_width_divides_before_taking_arcsinh():
    signaling_nan = np.array([0x7ff0000000000001], dtype=np.uint64).view(np.float64)
    with np.errstate(invalid="raise"), pytest.raises(
            FloatingPointError, match="invalid value encountered in divide"):
        AsinhScale().get_transform().transform(signaling_nan)


@pytest.mark.parametrize("width, value, operation", [
    (0.25, 1e308, "divide"),
    (1.0, 1000.0, "sinh"),
    (1e308, 1.5e308, "multiply"),
])
def test_inverse_asinh_overflow(width, value, operation):
    transform = AsinhScale(linear_width=width).get_transform().inverted()
    message = f"overflow encountered in {operation}"
    with np.errstate(over="raise"), pytest.raises(FloatingPointError, match=message):
        transform.transform([value])
    with np.errstate(over="warn"), pytest.warns(RuntimeWarning, match=message):
        assert np.isposinf(transform.transform([value])[0])
