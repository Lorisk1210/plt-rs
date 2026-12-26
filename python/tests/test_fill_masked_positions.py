"""Fills between curves with masked positions keep finite crossings."""

import numpy as np
import pytest

import pltrs.pyplot as plt


@pytest.fixture
def ax():
    fig, ax = plt.subplots()
    yield ax
    plt.close(fig)


def outlines(collection, name):
    order = [0, 1] if name == "fill_between" else [1, 0]
    return [path.vertices[:, order] for path in collection.get_paths()]


@pytest.mark.parametrize("name", ["fill_between", "fill_betweenx"])
@pytest.mark.parametrize("where", [None, [True, True, True]])
def test_a_crossing_beside_a_masked_position_is_interpolated(ax, name, where):
    # The curve goes through 0 between the masked position and the last one.
    t = np.ma.array([0., 1, 2], mask=[False, True, False])
    fill = getattr(ax, name)(t, [3., 2, -1], 0, where=where, interpolate=True)
    first, second = outlines(fill, name)
    np.testing.assert_allclose(first, [[0, 3], [0, 3], [1, 2], [0, 0], [0, 3]])
    np.testing.assert_allclose(second[:, 0], [5 / 3, 2, 2, 2, 5 / 3])
    np.testing.assert_allclose(second[1:4, 1], [-1, -1, 0])
    limits = ax.dataLim.extents
    np.testing.assert_allclose(limits if name == "fill_between" else limits[[1, 0, 3, 2]],
                               [0, -1, 2, 3])


def test_new_data_with_masked_positions(ax):
    fill = ax.fill_between([0., 1], [1., 1], interpolate=True)
    fill.set_data(np.ma.array([0., 1, 2, 3], mask=[False, False, True, False]),
                  np.array([1., 2, 2, 2]), np.zeros(4))
    first, second = outlines(fill, "fill_between")
    assert first.tolist() == [[0, 1], [0, 1], [1, 2], [1, 2], [1, 0], [0, 0], [0, 1]]
    assert second.tolist() == [[2, 2], [3, 2], [3, 2], [3, 0], [2, 2]]


@pytest.mark.parametrize("interpolate", [False, True])
def test_a_masked_position_splits_the_fill(ax, interpolate):
    t = np.ma.array([0., 1, 2, 3, 4], mask=[False, False, True, False, False])
    fill = ax.fill_between(t, np.arange(1., 6), interpolate=interpolate)
    assert len(fill.get_paths()) == 2
    assert ax.dataLim.extents.tolist() == [0, 0, 4, 5]
