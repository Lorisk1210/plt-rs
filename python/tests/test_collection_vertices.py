"""Line and polygon collections accept a stack of paths or individual rows."""

import numpy as np
import pytest

from pltrs.collections import LineCollection, PolyCollection
from pltrs.figure import Figure
from pltrs.path import Path


def test_closed_polygons_repeat_the_first_vertex_of_each_row():
    vertices = np.array([[[-0., 1], [1, 0], [1, 1]],
                         [[2., 2], [np.nan, 3], [2, 2]]])
    vertices.flags.writeable = False
    polygons = PolyCollection(vertices)
    for path, row in zip(polygons.get_paths(), vertices, strict=True):
        assert path.vertices.tobytes() == np.concatenate([row, row[:1]]).tobytes()
        np.testing.assert_array_equal(
            path.codes, [Path.MOVETO, Path.LINETO, Path.LINETO, Path.CLOSEPOLY])

    polygons.set_verts(vertices, closed=False)
    for path, row in zip(polygons.get_paths(), vertices, strict=True):
        np.testing.assert_array_equal(path.vertices, row)
        assert path.codes is None


@pytest.mark.parametrize("cls", [LineCollection, PolyCollection])
def test_replacing_vertices_detaches_old_paths_and_keeps_new_edits(cls):
    vertices = np.arange(12.).reshape(2, 3, 2)
    collection = cls(vertices)
    old = collection.get_paths()
    replacement = vertices + 10
    collection.set_verts(replacement)
    old[0].vertices[1] = (-100, -100)
    new = collection.get_paths()
    np.testing.assert_array_equal(new[0].vertices[:3], replacement[0])
    assert (new[0].codes is None) == (cls is LineCollection)
    new[1].vertices[1] = (30, 40)
    ax = Figure().subplots()
    ax.add_collection(collection)
    assert ax.dataLim.extents.tolist() == [10, 11, 30, 40]


@pytest.mark.parametrize("cls", [LineCollection, PolyCollection])
def test_empty_rows_and_masked_vertices(cls):
    collection = cls(np.empty((0, 3, 2)))
    assert collection.get_paths() == []
    collection.set_verts(np.empty((2, 0, 2)))
    assert [path.vertices.shape for path in collection.get_paths()] == [(0, 2), (0, 2)]
    vertices = np.ma.array(np.arange(12.).reshape(2, 3, 2))
    vertices[1, 1, 0] = np.ma.masked
    collection.set_verts(vertices)
    np.testing.assert_array_equal(collection.get_paths()[1].vertices[1], [np.nan, 9])


@pytest.mark.parametrize("cls, rows", [(LineCollection, 2), (PolyCollection, 3)])
def test_invalid_coordinate_count_reports_the_path_shape(cls, rows):
    with pytest.raises(ValueError, match=rf"shape \({rows}, 3\)"):
        cls(np.zeros((4, 2, 3)))


def test_closed_polygons_keep_the_rows_before_an_invalid_row():
    polygons = PolyCollection(np.zeros((2, 3, 2)))
    with pytest.raises(ValueError, match=r"shape \(3, 3\)"):
        polygons.set_verts([np.ones((3, 2)), np.zeros((2, 3))])
    path, = polygons.get_paths()
    np.testing.assert_array_equal(path.vertices, np.ones((4, 2)))
