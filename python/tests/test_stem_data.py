"""Stem plots accept column vectors and skip masked locations."""

import numpy as np
import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("orientation", ["vertical", "horizontal"])
@pytest.mark.parametrize("locations, heads", [
    ([[1], [2]], [3, 4]),
    ([1, 2], [[3], [4]]),
    ([[1], [2]], [[3], [4]]),
])
def test_stem_column_vectors(orientation, locations, heads):
    ax = Figure().subplots()
    stems = ax.stem(locations, heads, orientation=orientation)
    markers = np.array([[1, 3], [2, 4]])
    lines = np.array([[[1, 0], [1, 3]], [[2, 0], [2, 4]]])
    if orientation == "horizontal":
        markers = markers[:, ::-1]
        lines = lines[:, :, ::-1]
    np.testing.assert_array_equal(stems.markerline.get_xydata(), markers)
    np.testing.assert_array_equal(stems.stemlines.get_segments(), lines)


@pytest.mark.parametrize("orientation", ["vertical", "horizontal"])
def test_stem_baseline_skips_masked_locations(orientation):
    ax = Figure().subplots()
    locations = np.ma.array([1, 2, 3, 4], mask=[True, False, False, True])
    stems = ax.stem(locations, [4, 3, 2, 1], orientation=orientation, bottom=-1)
    ends = np.array([[2, -1], [3, -1]])
    if orientation == "horizontal":
        ends = ends[:, ::-1]
    np.testing.assert_array_equal(stems.baseline.get_xydata(), ends)


def test_empty_stem_leaves_no_lines():
    ax = Figure().subplots()
    with pytest.raises(ValueError, match="zero-size array"):
        ax.stem([], [])
    assert not ax.lines
    assert len(ax.collections) == 1
