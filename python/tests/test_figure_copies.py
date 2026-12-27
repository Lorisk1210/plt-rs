"""A shallow copy of a figure shares its artists, also what a program
changes in them in place after the copy."""

import copy
import pickle

import pytest

import pltrs.pyplot as plt

from test_smoke import close_figures  # noqa: F401 (autouse: rcdefaults)


def read_back(obj):
    return pickle.loads(pickle.dumps(obj))


@pytest.mark.parametrize("drawn", [False, True])
@pytest.mark.parametrize("copies", [1, 2])
def test_a_pickled_copy_has_the_array_changed_after_it(drawn, copies):
    fig, ax = plt.subplots()
    offsets = ax.scatter([1, 2], [3, 4]).get_offsets()
    if drawn:
        fig.canvas.draw()
    copied = fig
    for _ in range(copies):
        copied = copy.copy(copied)
    offsets[0, 0] = 7
    assert read_back(copied).axes[0].collections[0].get_offsets()[0, 0] == 7
    assert read_back(fig).axes[0].collections[0].get_offsets()[0, 0] == 7


def test_a_pickled_copy_has_an_array_taken_after_it():
    fig, ax = plt.subplots()
    scatter = ax.scatter([1, 2], [3, 4])
    copied = copy.copy(fig)
    scatter.get_offsets()[0, 0] = 5
    assert read_back(copied).axes[0].collections[0].get_offsets()[0, 0] == 5


def test_a_pickled_copy_has_the_limits_changed_in_their_array():
    fig, ax = plt.subplots()
    ax.set_xlim(0, 1)
    points = ax.viewLim.get_points()
    copied = copy.copy(fig)
    points[1, 0] = 4
    assert read_back(copied).axes[0].get_xlim() == (0, 4)


def test_a_pickled_copy_has_the_changes_in_its_subfigures():
    fig = plt.figure()
    ax = fig.subfigures(1, 2)[0].add_subplot()
    offsets = ax.scatter([1, 2], [3, 4]).get_offsets()
    copied = copy.copy(fig)
    offsets[0, 0] = 9
    [scatter] = read_back(copied).subfigs[0].axes[0].collections
    assert scatter.get_offsets()[0, 0] == 9
