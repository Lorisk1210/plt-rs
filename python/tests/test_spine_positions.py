"""Spine positions can come from lists in a plot configuration."""

import numpy as np
import pytest

from pltrs.figure import Figure


@pytest.mark.parametrize("position", [
    ["data", 2], ["axes", .25], ["outward", 7],
])
def test_spine_position_from_list(position):
    fig = Figure()
    ax = fig.subplots()
    ax.set_xlim(1, 4)
    spine = ax.spines["left"]
    spine.set_position(position)
    fig.draw_without_rendering()

    expected = {
        "data": ax.transData.transform((2, 0))[0],
        "axes": ax.transAxes.transform((.25, 0))[0],
        "outward": ax.bbox.x0 - 7 * fig.dpi / 72,
    }
    assert spine.get_position() is position
    points = spine.get_transform().transform(spine.get_path().vertices)
    np.testing.assert_allclose(points[:, 0], expected[position[0]])
