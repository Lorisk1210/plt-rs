"""What the paths a collection hands out hold."""

import gc

import numpy as np
import pytest

import pltrs.pyplot as plt
from pltrs.collections import LineCollection, PathCollection
from pltrs.path import Path


@pytest.fixture
def ax():
    fig, ax = plt.subplots()
    yield ax
    plt.close(fig)


FIELDS = ("_vertices", "_codes", "_readonly", "should_simplify", "simplify_threshold",
          "_interpolation_steps")


def test_paths_read_back_as_the_constructor_makes_them(ax):
    long = np.column_stack([np.arange(200.), np.zeros(200)])
    lines = LineCollection([long, long[:3]])
    barbs = ax.barbs([1., 2.], [3., 1.], [60, 0], [5, 0])
    for path in [*lines.get_paths(), *barbs.get_paths()]:
        made = Path(path.vertices, path.codes)
        for name in FIELDS:
            np.testing.assert_array_equal(getattr(path, name), getattr(made, name))
            assert type(getattr(path, name)) is type(getattr(made, name)), name


def test_an_assigned_path_reaches_every_collection_that_keeps_it(ax):
    path = Path([[0, 0], [1, 1]])
    first, second = (ax.add_collection(PathCollection([path])) for _ in range(2))
    gone = PathCollection([path])
    del gone
    gc.collect()
    path.vertices = np.array([[0., 0], [2, 5]])
    for collection in (first, second):
        assert collection.get_paths()[0] is path
        assert collection.get_datalim(ax.transData).ymax == 5
    first.get_paths()[0].vertices[1, 1] = 7
    assert second.get_datalim(ax.transData).ymax == 7
