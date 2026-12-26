"""Arrow routes reflect edits to the points or path supplied by the caller."""

import pickle

import numpy as np

from pltrs.figure import Figure
from pltrs.patches import ConnectionPatch, FancyArrowPatch
from pltrs.path import Path


def test_arrow_keeps_mutable_points_until_replaced():
    start = [1, 2]
    end = np.array([5.0, 6.0])
    arrow = FancyArrowPatch(start, end, arrowstyle="-", shrinkA=0, shrinkB=0)
    start[0], end[1] = 3, 7
    np.testing.assert_array_equal(arrow.get_path().vertices[[0, -1]], [[3, 2], [5, 7]])
    replacement = [8, 9]
    arrow.set_positions(None, replacement)
    start[1], end[1], replacement[1] = 4, 10, 11
    np.testing.assert_array_equal(arrow.get_path().vertices[[0, -1]], [[3, 4], [8, 11]])


def test_arrow_follows_a_supplied_path():
    path = Path([[0, 0], [1, 1], [2, 1]])
    arrow = FancyArrowPatch(path=path, arrowstyle="-")
    path.vertices[1] = [1, 3]
    np.testing.assert_array_equal(arrow.get_path().vertices, path.vertices)


def test_connection_moves_with_its_endpoints():
    fig = Figure()
    start = [0.2, 0.4]
    arrow = ConnectionPatch(start, (0.8, 0.4), "figure fraction")
    fig.add_artist(arrow)
    arrow.xy2 = np.array([0.75, 0.25])
    arrow.xy2[1] = 0.75
    start[1] = 0.5
    np.testing.assert_allclose(arrow.get_path().vertices[[0, -1]], [[0.2, 0.5], [0.75, 0.75]])


def test_arrow_keeps_shared_path_after_pickle():
    path = Path([[0, 0], [2, 1]])
    arrow = FancyArrowPatch(path=path, arrowstyle="-")
    path, arrow = pickle.loads(pickle.dumps((path, arrow)))
    path.vertices[1, 1] = 3
    np.testing.assert_array_equal(arrow.get_path().vertices, path.vertices)
