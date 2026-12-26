"""Scalar color normalization must match the value and dtype of a one-item array."""

import numpy as np
import pytest

from pltrs.colors import Normalize


@pytest.mark.parametrize("clip", [None, False, True])
@pytest.mark.parametrize("value", [
    -4.5, np.float64(16), 0.1, np.nan, np.inf, np.float32(0.1), np.int16(2),
    np.longdouble("0.10000000000000001"),
])
def test_normalize_scalar(value, clip):
    norm = Normalize(-3.2, 13, clip=True)
    expected = norm([value], clip=clip)[0]
    actual = norm(value, clip=clip)
    assert type(actual) is type(expected)
    np.testing.assert_equal(actual, expected)


def test_normalize_scalar_uses_current_limits():
    norm = Normalize(0, 1)
    np.testing.assert_equal(norm(-0.0), -0.0)
    # NumPy versions differ on the sign of a clipped zero.
    np.testing.assert_equal(norm(-0.0, clip=True), norm([-0.0], clip=True)[0])
    norm.vmax = 0
    assert norm(np.nan) == 0
    norm.vmax = -1
    with pytest.raises(ValueError, match="minvalue must be less than or equal to maxvalue"):
        norm(0.5)


def test_normalize_scalar_keeps_limit_precision():
    norm = Normalize(np.longdouble("0.99999999999999997"), 2)
    np.testing.assert_equal(norm(1.0), norm([1.0])[0])


def test_normalize_scalar_arithmetic_errors():
    with np.errstate(over="raise"):
        with pytest.raises(FloatingPointError, match="overflow encountered in subtract"):
            Normalize(-1e308, 1)(1e308)
        with pytest.raises(FloatingPointError, match="overflow encountered in divide"):
            Normalize(0, 1e-200)(1e200)


def test_normalize_scalar_propagates_autoscale_error():
    norm = Normalize()

    def changed():
        raise RuntimeError("limit changed")

    norm.callbacks.connect("changed", changed)
    with pytest.raises(RuntimeError, match="limit changed"):
        norm(0.5)
    assert (norm.vmin, norm.vmax) == (0.5, None)


def test_normalize_scalar_calls_custom_process_value(monkeypatch):
    process_value = Normalize.process_value

    def process(value):
        if value == 1:
            raise ValueError("invalid upper limit")
        return process_value(value)

    monkeypatch.setattr(Normalize, "process_value", staticmethod(process))
    with pytest.raises(ValueError, match="invalid upper limit"):
        Normalize(0, 1)(0.5)
