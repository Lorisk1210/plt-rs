"""After the current Axes is removed, the one before it is current again."""

import pytest

import pltrs.pyplot as plt


@pytest.fixture
def fig():
    fig = plt.figure()
    yield fig
    plt.close(fig)


@pytest.mark.parametrize("kinds", [
    ("3d", None), (None, "3d"), ("3d", "3d"), (None, None), ("polar", "3d")])
def test_the_axes_before_a_removed_one_is_current(fig, kinds):
    first, second = (fig.add_subplot(1, 2, i, projection=kind)
                     for i, kind in enumerate(kinds, 1))
    second.remove()
    assert fig.gca() is first
    assert plt.gca() is first
    assert fig.axes == [first]


@pytest.mark.parametrize("projection", [None, "3d"])
def test_the_order_follows_sca(fig, projection):
    a, b, c = (fig.add_subplot(1, 3, i, projection=projection) for i in (1, 2, 3))
    fig.sca(a)
    fig.sca(b)
    fig.delaxes(b)
    assert fig.gca() is a
    fig.delaxes(a)
    assert fig.gca() is c
    assert fig.axes == [c]


def test_removing_another_axes_keeps_the_current_one(fig):
    a, b, c = (fig.add_subplot(1, 3, i) for i in (1, 2, 3))
    fig.sca(a)
    c.remove()
    assert fig.gca() is a
    a.remove()
    assert fig.gca() is b


def test_a_subfigure_returns_to_the_axes_of_its_figure(fig):
    left, right = fig.subfigures(1, 2)
    a, b = left.add_subplot(), right.add_subplot()
    c = right.add_axes([.1, .1, .2, .2])
    fig.sca(a)
    fig.sca(c)
    c.remove()
    assert fig.gca() is a
    assert left.gca() is a
    a.remove()
    assert fig.gca() is b
