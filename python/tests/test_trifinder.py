"""Point queries on a triangulation that already has a search map."""

import copy
import pickle
import weakref

import numpy as np
import pytest

from pltrs.tri import TrapezoidMapTriFinder, Triangulation


@pytest.fixture
def square():
    return Triangulation([0, 1, 0, 1], [0, 0, 1, 1], [[0, 1, 2], [1, 3, 2]])


@pytest.mark.parametrize("cached", [False, True])
def test_finder_follows_mask_changes(square, cached):
    find = square.get_trifinder() if cached else TrapezoidMapTriFinder(square)
    points = [0.25, 0.75]
    assert find(points, points).tolist() == [0, 1]
    square.set_mask([True, False])
    assert find(points, points).tolist() == [-1, 1]
    with pytest.raises(ValueError, match="same length"):
        square.set_mask([False])
    assert find(0.25, 0.25).item() == -1
    square.set_mask(None)
    assert find(0.25, 0.25).item() == 0


def test_scalar_and_batch_queries_agree(square):
    find = square.get_trifinder()
    x = np.array([[0, 0.5, np.nan, np.inf], [1, 0.25, 0.75, -np.inf]]).T
    y = np.array([[0, 0.5, 0.25, 0.5], [1, np.nan, 0.75, 0.5]]).T
    batch = find(x, y)
    assert batch.shape == x.shape
    assert batch.dtype == np.int32
    for i in np.ndindex(x.shape):
        index = find(x[i], y[i])
        assert isinstance(index, np.ndarray)
        assert index.shape == () and index.dtype == np.int32
        assert index.base.shape == (1,)
        assert index.item() == batch[i]
    assert find(x[:0], y[:0]).shape == (0, 2)
    with pytest.raises(ValueError, match="same shape"):
        find(0.25, [0.25])


def test_unmasking_overlapping_triangles_invalidates_the_map():
    tri = Triangulation([0, 1, 0, 1], [0, 0, 1, 1], [[0, 1, 2], [0, 1, 3]],
                        mask=[False, True])
    find = tri.get_trifinder()
    assert find(0.25, 0.25) == 0
    with pytest.raises(RuntimeError, match="Triangulation is invalid"):
        tri.set_mask(None)
    with pytest.raises(RuntimeError, match="Triangulation is invalid"):
        find(0.25, 0.25)
    tri.set_mask([False, True])
    assert find(0.25, 0.25) == 0


def test_mask_validation_survives_the_last_finder():
    tri = Triangulation([0, 1, 0, 1], [0, 0, 1, 1], [[0, 1, 2], [0, 1, 3]],
                        mask=[False, True])
    ref = weakref.ref(tri.get_trifinder())
    assert ref() is None
    with pytest.raises(RuntimeError, match="Triangulation is invalid"):
        tri.set_mask(None)


def test_direct_finder_outlives_the_default_finder(square):
    default = square.get_trifinder()
    direct = TrapezoidMapTriFinder(square)
    del default
    square.set_mask([True, False])
    assert direct(0.25, 0.25) == -1
    square.set_mask(None)
    assert direct(0.25, 0.25) == 0


def test_copy_and_pickle_rebuild_the_map(square):
    find = square.get_trifinder()
    square.set_mask([True, False])
    pair = square, find
    for restored, other in [copy.deepcopy(pair), pickle.loads(pickle.dumps(pair))]:
        assert restored.get_trifinder() is other
        assert other(0.25, 0.25) == -1
        restored.set_mask(None)
        assert other(0.25, 0.25) == 0
        assert find(0.25, 0.25) == -1


class _NamedFinder(TrapezoidMapTriFinder):
    __slots__ = ("name",)


def test_copy_and_pickle_keep_finder_slots(square):
    find = _NamedFinder(square)
    find.name = "square"
    for other in [copy.deepcopy(find), pickle.loads(pickle.dumps(find))]:
        assert other.name == find.name
        assert other(0.25, 0.25) == 0


def test_finder_keeps_the_grid_alive_without_a_cycle():
    tri = Triangulation([0, 1, 0], [0, 0, 1], [[0, 1, 2]])
    ref = weakref.ref(tri)
    find = tri.get_trifinder()
    assert tri.get_trifinder() is find
    del tri
    assert find(0.25, 0.25) == 0
    del find
    assert ref() is None
