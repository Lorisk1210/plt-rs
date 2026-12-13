"""Marginal bars and custom hexbin reducers in matplotlib 3.11.2."""

import numpy as np
import pytest

from pltrs.collections import PolyCollection
from pltrs.colors import Normalize
from pltrs.figure import Figure


@pytest.mark.parametrize("dtype", [np.int16, np.float32])
def test_hexbin_reduces_lists_for_hexagons_and_arrays_for_marginals(dtype):
    calls = []

    def reduce(values):
        calls.append((type(values), tuple(values)))
        if isinstance(values, list):
            assert all(type(value) is dtype for value in values)
            return np.sum(values)
        assert values.dtype == dtype
        return values.max()

    collection = Figure().subplots().hexbin(
        [.1, .2, 1.9, 1.5], [.1, .1, .9, .5], C=np.array([1, 2, 4, 8], dtype=dtype),
        gridsize=(2, 1), extent=(0, 2, 0, 1), marginals=True, reduce_C_function=reduce)

    assert calls == [
        (list, (1, 2)), (list, (4,)), (list, (8,)),
        (np.ndarray, (1, 2)), (np.ndarray, (4, 8)),
        (np.ndarray, (1, 2, 8)), (np.ndarray, (4,)),
    ]
    for artist, expected in [(collection, [3, 4, 8]), (collection.hbar, [2, 8]),
                             (collection.vbar, [8, 4])]:
        assert artist.get_array().dtype == np.float64
        np.testing.assert_array_equal(artist.get_array(), expected)


def test_hexbin_does_not_retry_a_failed_marginal_reduction():
    calls = []

    def reduce(values):
        calls.append(type(values))
        if isinstance(values, np.ndarray):
            raise ValueError("first marginal")
        return 0

    with pytest.raises(ValueError, match="first marginal"):
        Figure().subplots().hexbin([.5], [.5], C=[8], gridsize=2, marginals=True,
                                   reduce_C_function=reduce)
    assert calls == [list, np.ndarray]


def test_hexbin_exposes_the_bars_on_the_axes():
    ax = Figure().subplots()
    plain = ax.hexbin([], [], gridsize=2)
    assert not hasattr(plain, "hbar") and not hasattr(plain, "vbar")

    mesh = ax.hexbin([0, 1], [0, 1], gridsize=2, marginals=True,
                     alpha=.4, label="sample", cmap="Greens")
    assert ax.collections[:] == [plain, mesh, mesh.hbar, mesh.vbar]
    for bar, transform in [(mesh.hbar, ax.get_xaxis_transform()),
                           (mesh.vbar, ax.get_yaxis_transform())]:
        assert isinstance(bar, PolyCollection)
        assert bar.get_transform() is transform
        assert bar.get_alpha() == .4 and bar.get_label() == "sample"
        assert bar.get_clim() == (None, None)

    mesh.set_cmap("plasma")
    mesh.set_clim(0, 5)
    assert mesh.hbar.get_cmap() is mesh.get_cmap()
    assert mesh.vbar.get_cmap().name == "Greens"
    assert mesh.hbar.get_clim() == (None, None)
    assert mesh.vbar.get_clim() == (0, 5)


def test_hexbin_bars_share_the_given_norm_and_keep_the_reduced_values():
    norm = Normalize()
    mesh = Figure().subplots().hexbin(
        [.1, .2, 1.9, 1.5], [.1, .1, .9, .5], C=[1, 2, 4, 8],
        gridsize=(2, 1), extent=(0, 2, 0, 1), marginals=True,
        reduce_C_function=np.sum, bins=3, norm=norm)
    assert mesh.hbar.norm is mesh.vbar.norm is mesh.norm is norm
    np.testing.assert_array_equal(mesh.hbar.get_array(), [3, 12])
    np.testing.assert_array_equal(mesh.vbar.get_array(), [11, 4])


def test_hexbin_reducer_can_add_other_collections_without_weights():
    ax = Figure().subplots()

    def reduce(values):
        ax.scatter([0], [0])
        return len(values)

    mesh = ax.hexbin([0, 1], [0, 1], gridsize=2, marginals=True,
                     reduce_C_function=reduce)
    polygons = [c for c in ax.collections if isinstance(c, PolyCollection)]
    assert polygons == [mesh, mesh.hbar, mesh.vbar]
