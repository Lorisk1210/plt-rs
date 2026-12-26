import numpy as np

import pltrs.pyplot as plt


def test_grid_update_moves_only_its_own_subplots():
    fig = plt.figure(layout="none")
    try:
        grid = fig.add_gridspec(1, 2)
        nested = grid[0].subgridspec(2, 1)
        ax = fig.add_subplot(nested[0])
        other = fig.add_subplot(fig.add_gridspec(2, 1)[0])
        other.set_position([.3, .25, .5, .5])

        grid.update(left=.2)

        assert ax.get_position().x0 == .2
        assert ax.get_in_layout()
        np.testing.assert_allclose(other.get_position().bounds, [.3, .25, .5, .5])
    finally:
        plt.close(fig)
