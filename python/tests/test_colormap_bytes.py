"""Colormap samples with byte output."""

import numpy as np
import pytest

from pltrs import colormaps, colors


@pytest.mark.parametrize("size", [256, 65536])
def test_byte_samples_match_the_full_table(size):
    cmap = colormaps["viridis"].resampled(size).with_extremes(
        under="red", over="blue", bad=(0, 0.5, 0, 0.25))
    values = np.array([[-1, 0, size // 2], [size - 1, size, size + 1]])
    values = np.ma.array(values, mask=values > size)
    alpha = np.array([[-1, 0.25, 0.5], [0.75, 2, 0.5]])
    expected = (cmap(values, alpha=alpha) * 255).astype(np.uint8)
    actual = cmap(values, alpha=alpha, bytes=True)
    assert actual.dtype == np.uint8
    np.testing.assert_array_equal(actual, expected)
    table = cmap(np.arange(size), bytes=True)
    for index in (0, size // 2, size - 1):
        sample = cmap(index, bytes=True)
        assert isinstance(sample, tuple)
        assert all(isinstance(channel, np.uint8) for channel in sample)
        assert sample == tuple(table[index])


def test_bad_color_can_become_transparent_in_bytes():
    cmap = colormaps["viridis"].with_extremes(bad=(0.001, 0, 0, 0))
    assert cmap(np.nan, alpha=0.5, bytes=True) == (0, 0, 0, 0)
    assert cmap(np.nan, alpha=0.5) == (0.001, 0, 0, 0.5)
    with pytest.raises(ValueError, match="alpha is array-like"):
        cmap([0, 1], alpha=[0.5], bytes=True)


def test_byte_lookup_uses_the_bad_color_before_alpha_conversion():
    cmap = colormaps["viridis"]

    class Alpha:
        def __array__(self, dtype=None, copy=None):
            cmap._lut[-1] = (1, 0, 0, 1)
            return np.array(0.5, dtype=dtype)

    assert cmap(np.nan, alpha=Alpha(), bytes=True) == (0, 0, 0, 0)
    assert cmap(np.nan, bytes=True) == (255, 0, 0, 255)


def test_copy_of_a_colormap_with_a_boolean_table():
    class Binary(colors.Colormap):
        def _init(self):
            self._lut = np.ones((self.N + 3, 4), dtype=bool)
            self._isinit = True

    cmap = Binary("binary")
    assert cmap(0, bytes=True) == (255, 255, 255, 255)
    assert cmap.copy()(0, bytes=True) == (255, 255, 255, 255)


def test_byte_samples_follow_table_edits():
    cmap = colormaps["viridis"]
    before = cmap([0], bytes=True)
    cmap._lut[0] = (1, 0.5, 0, 1)
    assert cmap(0, bytes=True) == (255, 127, 0, 255)
    assert tuple(before[0]) != cmap(0, bytes=True)
    assert cmap(0) == (1, 0.5, 0, 1)


def test_byte_conversion_checks_unused_colors():
    cmap = colors.ListedColormap([(0, 0, 0)] * 256)
    cmap(0, bytes=True)
    with np.errstate(invalid="raise"):
        with pytest.raises(FloatingPointError):
            cmap.with_extremes(bad=(np.nan, 0, 0))(0, bytes=True)
        cmap._lut[1, 0] = np.nan
        with pytest.raises(FloatingPointError):
            cmap(0, bytes=True)
