"""The vertices and the codes of an artist's path, assigned one after the
other."""

import numpy as np
import pytest

import pltrs.pyplot as plt
from pltrs.collections import PolyCollection
from pltrs.patches import PathPatch
from pltrs.path import Path

from test_smoke import close_figures  # noqa: F401 (autouse: rcdefaults)

TRIANGLE = Path([[0, 0], [1, 0], [1, 1], [0, 0]],
                [Path.MOVETO, Path.LINETO, Path.LINETO, Path.CLOSEPOLY])


def fill(ax):
    return ax.fill_between([0, 1, 2], [1, 2, 1]).get_paths()[0]


def polygon(ax):
    return ax.add_collection(PolyCollection([TRIANGLE.vertices])).get_paths()[0]


def patch(ax):
    return ax.add_patch(PathPatch(TRIANGLE.deepcopy())).get_path()


def drawn(fig):
    fig.canvas.draw()
    return np.array(fig.canvas.buffer_rgba())


@pytest.mark.parametrize("count", [3, 12])
@pytest.mark.parametrize("order", [("vertices", "codes"), ("codes", "vertices")])
@pytest.mark.parametrize("make", [fill, polygon, patch])
def test_a_shape_of_another_length_is_drawn(make, order, count):
    x = np.linspace(0, 1, count)
    new = {"vertices": np.column_stack([x, x ** 2]),
           "codes": np.array([Path.MOVETO] + [Path.LINETO] * (count - 1), Path.code_type)}
    images = []
    for assigned in (order, reversed(order)):
        fig, ax = plt.subplots(figsize=(2, 2), dpi=50)
        ax.set(xlim=(0, 2), ylim=(0, 2))
        path = make(ax)
        before = drawn(fig)
        for name in assigned:
            setattr(path, name, new[name])
        assert (len(path.vertices), len(path.codes)) == (count, count)
        images.append(drawn(fig))
        assert (images[-1] != before).any()
    np.testing.assert_array_equal(*images)
