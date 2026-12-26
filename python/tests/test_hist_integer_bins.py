"""Automatic bin widths for integer and floating point samples."""

import numpy as np
import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("bins", ["auto", "rice", "sqrt", "sturges"])
@pytest.mark.parametrize("dtype", [np.int32, np.uint64, np.float64])
def test_hist_estimates_edges_in_the_sample_type(bins, dtype):
    values = np.array([0, 0, 1, 1], dtype=dtype)
    counts, edges, bars = Figure().subplots().hist(values, bins=bins)
    expected, expected_edges = np.histogram(values, bins=bins)
    np.testing.assert_array_equal(edges, expected_edges)
    np.testing.assert_array_equal(counts, expected)
    assert len(bars) == len(expected)


def test_hist_estimates_shared_edges_in_the_common_type():
    samples = [[0, 0, 1], [1, 1, 2]]
    for second in (samples[1], np.asarray(samples[1], float)):
        data = [samples[0], second]
        counts, edges, _ = Figure().subplots().hist(data, bins="auto")
        expected = np.histogram_bin_edges(np.concatenate(data), bins="auto")
        np.testing.assert_array_equal(edges, expected)
        for row, values in zip(counts, data):
            np.testing.assert_array_equal(row, np.histogram(values, bins=expected)[0])
