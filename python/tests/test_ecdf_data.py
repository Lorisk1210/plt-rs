"""An ECDF sorts and groups observations in their original dtype."""

import numpy as np
import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("dtype, start", [(np.int64, 2**58), (np.uint64, 2**63)])
@pytest.mark.parametrize("complementary", [False, True])
@pytest.mark.parametrize("orientation", ["vertical", "horizontal"])
def test_ecdf_distinguishes_large_integers(dtype, start, complementary, orientation):
    ax = Figure().subplots()
    values = np.array([start + 2, start, start + 1], dtype=dtype)
    line = ax.ecdf(values, compress=True, weights=np.array([1., 1., 2.]),
                   orientation=orientation, complementary=complementary)
    x, y = line.get_data()
    if orientation == "horizontal":
        x, y = y, x
    assert x.dtype == values.dtype
    order = [1, 2, 0, 0] if complementary else [1, 1, 2, 0]
    np.testing.assert_array_equal(x, values[order])
    cdf = np.array([0, .25, .75, 1])
    np.testing.assert_array_equal(y, 1 - cdf if complementary else cdf)


def test_ecdf_preserves_weight_precision():
    ax = Figure().subplots()
    values = np.array([3., 1., 2.])
    weights = np.array([.2, .1, .3], dtype=np.float32)
    line = ax.ecdf(values, weights=weights)
    ordered = weights[np.argsort(values)]
    np.testing.assert_array_equal(line.get_ydata()[1:], np.cumsum(ordered / ordered.sum()))
