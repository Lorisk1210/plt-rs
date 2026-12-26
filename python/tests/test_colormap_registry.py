"""Named colormap lookups and changes to the registry."""

import numpy as np
import pytest

from pltrs import cm, colormaps, colors


def test_builtin_lookup_copies_the_map_without_sorting(monkeypatch):
    def unexpected_sort(names):
        pytest.fail("A known colormap does not need a sorted list of names")

    monkeypatch.setattr(cm, "sorted", unexpected_sort, raising=False)
    first = colormaps.get_cmap("viridis")
    original = first(0)
    first._lut[0] = (1, 0, 0, 1)
    assert colormaps.get_cmap("viridis")(0) == original


def test_lookup_follows_registration_and_removal():
    name = "test-registry-map"
    cmap = colors.ListedColormap(["black", "white"], bad="red", under="blue", over="lime")
    cmap(0)
    colormaps.register(cmap, name=name)
    try:
        other = colormaps.get_cmap(name)
        other._lut[0] = (1, 1, 1, 1)
        values = np.ma.array([-1., 0., 2., 1.], mask=[0, 0, 0, 1])
        np.testing.assert_array_equal(colormaps.get_cmap(name)(values), [
            [0, 0, 1, 1], [0, 0, 0, 1], [0, 1, 0, 1], [1, 0, 0, 1]])
        assert other(np.nan) == (1, 0, 0, 1)
    finally:
        colormaps.unregister(name)
    with pytest.raises(ValueError, match="not a valid value for cmap"):
        colormaps.get_cmap(name)


def test_lookup_preserves_name_comparison_errors():
    colormaps.register(colormaps["viridis"], name=3)
    try:
        with pytest.raises(TypeError, match="not supported between instances"):
            colormaps.get_cmap("viridis")
    finally:
        colormaps.unregister(3)
