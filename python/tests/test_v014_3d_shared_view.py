import numpy as np
import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("vertical", ["x", "y"])
def test_shared_view_keeps_vertical_axis_after_angle_change(vertical):
    fig = Figure()
    first = fig.add_subplot(121, projection="3d")
    second = fig.add_subplot(122, projection="3d", shareview=first)
    first.view_init(12, 65, 41, vertical_axis=vertical, share=True)

    first.azim = second.azim = 70
    np.testing.assert_allclose(second.get_proj(), first.get_proj())
