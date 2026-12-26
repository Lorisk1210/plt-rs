"""RGB components must be real numbers before conversion to floats."""

import warnings

import numpy as np
import pytest

from pltrs.colors import to_rgba, to_rgba_array


@pytest.mark.parametrize("channel", [np.ma.masked, np.bool_(True), 0.5 + 0j])
def test_invalid_rgb_components_do_not_become_numbers(channel):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises(ValueError, match="Invalid RGBA argument"):
            to_rgba([0, channel, 1])
        assert not caught


@pytest.mark.parametrize("row", [
    np.ma.array([1., 0., 0.], mask=[False, True, False]),
    np.array([True, False, False]),
])
def test_mixed_colors_validate_array_components(row):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        with pytest.raises(ValueError, match="Invalid RGBA argument"):
            to_rgba_array(["blue", row])
        assert not caught


def test_mixed_colors_accept_single_row_and_masked_color():
    actual = to_rgba_array(["blue", np.array([[1., 0., 0.]]), np.ma.masked])
    np.testing.assert_array_equal(actual, [[0, 0, 1, 1], [1, 0, 0, 1], [0, 0, 0, 0]])
