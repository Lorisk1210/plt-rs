"""Calls to a custom hexbin reducer in matplotlib 3.11.2."""

import numpy as np
import pytest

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
