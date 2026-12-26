import numpy as np
import pytest

from pltrs.lines import Line2D


@pytest.mark.parametrize("drawstyle", ["steps", "steps-pre", "steps-post"])
def test_single_step_vertex_is_separate_from_the_data(drawstyle):
    line = Line2D([1], [2], drawstyle=drawstyle)
    vertices = line.get_path().vertices
    data = line.get_xydata()
    assert not np.shares_memory(vertices, data)

    data[0, 0] = 3
    assert line.get_path().vertices.tolist() == [[1, 2]]
    vertices[0, 1] = 9
    assert line.get_xydata().tolist() == [[3, 2]]
