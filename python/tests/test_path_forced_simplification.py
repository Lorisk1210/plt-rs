"""A path that is told to simplify does, whatever its length and codes."""

import numpy as np
import pytest

from pltrs.path import Path

LINE = [(0, 0), (1, 0), (2, 0), (3, 0), (3, 5)]


def forced(vertices, codes=None):
    path = Path(vertices, codes)
    path.should_simplify = True
    return path


def test_a_short_line_loses_the_points_on_its_way():
    segments = [vertices.tolist() for vertices, _ in forced(LINE).iter_segments()]
    assert segments == [[0, 0], [3, 0], [3, 5], [3, 5]]
    assert len(list(Path(LINE).iter_segments())) == 5
    assert len(list(forced(LINE).iter_segments(simplify=False))) == 5


def test_a_curve_becomes_lines_between_its_control_points():
    path = forced([(0, 0), (2, 6), (4, 0)], [Path.MOVETO, Path.CURVE3, Path.CURVE3])
    assert {code for _, code in path.iter_segments()} == {Path.MOVETO, Path.LINETO}
    np.testing.assert_array_equal(path.get_extents().extents, [0, 0, 4, 6])


@pytest.mark.parametrize("should_simplify, points", [(True, 4), (False, 5)])
def test_polygons_follow_the_setting(should_simplify, points):
    path = Path(LINE, [Path.MOVETO, *[Path.LINETO] * 4])
    path.should_simplify = should_simplify
    polygon, = path.to_polygons(closed_only=False)
    assert len(polygon) == points


def test_a_long_path_can_refuse():
    path = Path(np.column_stack([np.arange(200.), np.zeros(200)]))
    assert path.should_simplify
    assert len(list(path.iter_segments())) < 10
    path.should_simplify = False
    assert len(list(path.iter_segments())) == 200
