"""Step histograms without a complete bin in matplotlib 3.11.2."""

import numpy as np
import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("histtype", ["step", "stepfilled"])
@pytest.mark.parametrize("orientation", ["vertical", "horizontal"])
def test_one_edge_has_no_bins(histtype, orientation):
    ax = Figure().subplots()
    counts, edges, (patch,) = ax.hist(
        [1, 2], bins=[3], histtype=histtype, orientation=orientation)
    assert counts.size == 0
    np.testing.assert_array_equal(edges, [3])
    if histtype == "step":
        vertex = [3, 0] if orientation == "vertical" else [0, 3]
        np.testing.assert_array_equal(patch.get_xy(), [vertex])
    else:
        assert patch.get_xy().shape == (0, 2)


@pytest.mark.parametrize("histtype", ["step", "stepfilled"])
def test_missing_step_edges_raise_before_the_axes_add_a_patch(histtype):
    ax = Figure().subplots()
    with pytest.raises(ValueError, match="negative dimensions"):
        ax.hist([1, 2], bins=[], histtype=histtype)
    for align in ("left", "right"):
        with pytest.raises(IndexError, match="index 1 is out of bounds"):
            ax.hist([1, 2], bins=[3], histtype=histtype, align=align)
    assert not ax.patches
