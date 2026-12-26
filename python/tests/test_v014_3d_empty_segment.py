import numpy as np
import pytest

from pltrs.figure import Figure
from pltrs.mpl_toolkits.mplot3d.art3d import Line3DCollection


@pytest.mark.parametrize("replace", [False, True])
def test_empty_segment_keeps_other_lines_and_their_order(replace):
    fig = Figure()
    ax = fig.add_subplot(projection="3d")
    segments = [np.array([[1, 2, 3], [2, 4, 6]]), np.empty((0, 3)),
                np.array([[2, 2, 2], [5, 4, 7]])]
    lines = Line3DCollection(segments[:1] if replace else segments)
    ax.add_collection3d(lines)
    if replace:
        lines.set_segments(segments)
    else:
        assert ax.get_zlim()[1] > 7
    fig.draw_without_rendering()

    assert [len(segment) for segment in lines.get_segments()] == [2, 0, 2]
    assert lines.do_3d_projection() < 0


def test_replacing_all_segments_with_empty_arrays_clears_the_projection():
    fig = Figure()
    ax = fig.add_subplot(projection="3d")
    lines = ax.add_collection3d(Line3DCollection([[(0, 0, 0), (1, 1, 1)]]))
    fig.draw_without_rendering()

    lines.set_segments([np.empty((0, 3))])
    fig.draw_without_rendering()
    assert lines.get_segments() == []
    assert np.isnan(lines.do_3d_projection())


def test_empty_collection_needs_no_projection_matrix():
    lines = Line3DCollection([np.empty((0, 3))])
    assert np.isnan(lines.do_3d_projection())
    assert lines.get_segments() == []
