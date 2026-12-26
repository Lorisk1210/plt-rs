"""Each dimension of a 2D histogram has its own bin specification."""

import numpy as np
import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("bins", [
    [[1, 2, 3], [1, 2, 3, 4]],
    (2, [1, 2, 3, 4]),
    (np.array([1, 2, 3], dtype=np.float32), 3),
    [[3.], [4., 5.]],
    [[3., 4.], [4.]],
    [[3.], [4.]],
])
def test_hist2d_independent_bin_edges(bins):
    ax = Figure().subplots()
    x = [1, 2, 3]
    y = [2, 3, 4]
    expected = np.histogram2d(x, y, bins=bins)
    counts, xe, ye, mesh = ax.hist2d(x, y, bins=bins)
    for result, reference in zip((counts, xe, ye), expected, strict=True):
        np.testing.assert_array_equal(result, reference)
        assert result.dtype == reference.dtype
    assert mesh.get_coordinates().shape == (len(ye), len(xe), 2)
