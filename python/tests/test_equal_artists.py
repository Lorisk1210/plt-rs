"""Artists that compare equal keep the changes made in place in each."""

import pickle

import pytest

import pltrs.pyplot as plt
from pltrs.lines import Line2D


class EqualLine(Line2D):
    def __eq__(self, other):
        return isinstance(other, EqualLine)

    def __hash__(self):
        return 1


@pytest.fixture
def lines():
    fig, ax = plt.subplots()
    lines = [ax.add_line(EqualLine([0, 1], [i, i])) for i in range(3)]
    for i, line in enumerate(lines):
        line.get_xydata()[1] = 5, 10 + i
    yield lines
    plt.close(fig)


def test_a_pickle_has_the_changes_of_each_line(lines):
    read_back = pickle.loads(pickle.dumps(lines[0].figure))
    assert [line.get_xydata().tolist() for line in read_back.axes[0].lines] == [
        [[0, i], [5, 10 + i]] for i in range(3)]


def test_the_data_limits_have_the_changes_of_each_line(lines):
    ax = lines[0].axes
    ax.relim()
    assert ax.dataLim.extents.tolist() == [0, 0, 5, 12]
