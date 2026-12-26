import numpy as np
import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("existing", [False, True])
def test_plot_scales_once_for_a_group_of_lines(existing):
    fig = Figure()
    reference = fig.add_subplot(121, projection="3d")
    ax = fig.add_subplot(122, projection="3d")
    if existing:
        for target in (reference, ax):
            target.plot([-2, 0], [1, 2], [1, 3])
    first = ([1, 2], [3, 4], [5, 6], "r-")
    reference.plot(*first, zdir="x")
    lines = ax.plot(*first, [12, 16], [22, 34], "b-", zdir="x")
    fig.draw_without_rendering()

    np.testing.assert_array_equal(lines[1].get_data_3d(), [[5, 6], [12, 16], [22, 34]])
    np.testing.assert_allclose(ax.get_w_lims(), reference.get_w_lims())
