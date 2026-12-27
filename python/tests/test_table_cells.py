"""Cells reached and changed one by one in a table of many."""

import numpy as np
import pytest

import pltrs.pyplot as plt
from pltrs.table import Cell
from pltrs.transforms import Bbox

from test_smoke import close_figures  # noqa: F401 (autouse: rcdefaults)


def table_of(rows, columns):
    _, ax = plt.subplots()
    return ax.table([[f"{row},{column}" for column in range(columns)] for row in range(rows)])


def test_the_dict_of_cells_follows_the_table():
    table = table_of(2, 2)
    cells = table.get_celld()
    replaced = table.add_cell(0, 1, 0.1, 0.1, text="new")
    added = table.add_cell(-1, 5, 0.1, 0.1)
    assert table.get_celld() is cells
    assert list(cells) == [(0, 0), (0, 1), (1, 0), (1, 1), (-1, 5)]
    assert cells[0, 1] is table[0, 1] is replaced
    assert cells[-1, 5] is table[-1, 5] is added
    del cells[0, 0]
    again = table.add_cell(0, 0, 0.1, 0.1)
    assert list(cells) == [(0, 1), (1, 0), (1, 1), (-1, 5), (0, 0)]
    assert list(cells.values()) == table.get_children()
    assert table.get_children()[-1] is again


def test_a_cell_put_in_the_dict_stays_in_its_place():
    table = table_of(1, 3)
    cells = table.get_celld()
    cell = Cell((0, 0), 0.1, 0.1, text="new")
    cells[0, 1] = cell
    assert list(table.get_celld()) == [(0, 0), (0, 1), (0, 2)]
    assert table.get_celld()[0, 1] is cell


@pytest.mark.parametrize("position", [(0, 0), (3, 0)])
def test_a_stale_callback_finds_the_new_cell(position):
    table = table_of(1, 2)
    cell = Cell((0, 0), 0.1, 0.1)
    found = []
    table.stale_callback = lambda table, stale: found.append(table.get_celld()[position])
    table[position] = cell
    assert found and all(each is cell for each in found)


@pytest.mark.parametrize("change, error", [
    (lambda cell: cell.set_width("4.0"), TypeError),
    (lambda cell: cell.set_agg_filter(3), TypeError),
    (lambda cell: cell.set_snap("yes"), RuntimeError),
])
@pytest.mark.parametrize("changed_first", [False, True])
def test_a_table_fails_on_the_value_of_one_cell(change, error, changed_first):
    table = table_of(2, 2)
    cell = Cell((0, 0), 0.1, 0.1)
    if changed_first:
        change(cell)
    table[0, 1] = cell
    if not changed_first:
        change(cell)
    table[1, 1].set_height(0.1)
    with pytest.raises(error):
        table.figure.canvas.draw()
    table[0, 1] = Cell((0, 0), 0.1, 0.1)
    table.figure.canvas.draw()


def test_a_cell_takes_the_transform_of_its_table():
    table = table_of(1, 2)
    cell = Cell((0, 0), 0.1, 0.1)
    cell.set_transform("replaced by the table")
    table[0, 1] = cell
    table[0, 0].set_height(0.1)
    table.figure.canvas.draw()
    assert cell.get_data_transform() is table.axes.transAxes


def test_scaling_a_table_reads_each_cell_a_few_times(monkeypatch):
    reads = []
    get_width = Cell.get_width
    monkeypatch.setattr(Cell, "get_width", lambda cell: reads.append(cell) or get_width(cell))
    table = table_of(10, 5)
    table.scale(1, 1.5)
    assert len(reads) <= 5 * 50


def corners(table):
    return {position: cell.get_xy() for position, cell in table.get_celld().items()}


@pytest.mark.parametrize("change", [
    lambda table: table[0, 0].set_width(0.05),
    lambda table: table[1, 1].get_text().set_text("a text wider than its cell was before"),
    lambda table: table.scale(1.5, 2),
    lambda table: table.auto_set_column_width([0, 1]),
    lambda table: table.set_fontsize(30),
    lambda table: table.axes.set_position([0.2, 0.2, 0.3, 0.3]),
    lambda table: table.figure.set_size_inches(2, 2),
])
def test_the_cells_keep_their_place_until_the_next_draw(change):
    table = table_of(2, 2)
    table.figure.canvas.draw()
    placed = corners(table)
    size = table[1, 0].get_fontsize()
    change(table)
    assert corners(table) == placed
    assert table[1, 0].get_fontsize() in (size, 30)
    table.figure.canvas.draw()


def test_a_cell_keeps_its_place_in_another_table():
    table = table_of(2, 2)
    table.figure.canvas.draw()
    cell = table[1, 1]
    corner = cell.get_xy()
    other = table.axes.table([["other"]], loc="top")
    other[0, 0] = cell
    assert cell.get_xy() == corner
    given = Cell((0.3, 0.4), 0.1, 0.1)
    table[2, 0] = given
    assert given.get_xy() == (0.3, 0.4)
    table.figure.canvas.draw()
    assert given.get_xy() != (0.3, 0.4)


def test_the_box_of_a_text_is_where_it_was_drawn():
    table = table_of(1, 1)
    fig = table.figure
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    before = Bbox.from_bounds(*table[0, 0].get_text_bounds(renderer))
    drawn = before.transformed(table.axes.transAxes)
    table.axes.set_position([0.2, 0.2, 0.3, 0.3])
    after = Bbox.from_bounds(*table[0, 0].get_text_bounds(renderer))
    np.testing.assert_allclose(after.transformed(table.axes.transAxes).p0, drawn.p0)


def test_a_replaced_cell_keeps_its_place_and_the_old_one_its_text():
    table = table_of(2, 2)
    cells = table.get_celld()
    old, new = cells[0, 0], Cell((0, 0), 0.1, 0.1, text="new")
    new.set_figure(table.figure)
    cells[0, 0] = new
    assert table[0, 0] is new
    assert table.get_children()[0] is new
    old.get_text().set_text("old")
    assert new.get_text().get_text() == "new"
    again = Cell((0, 0), 0.1, 0.1, text="again")
    table[0, 0] = again
    new.get_text().set_text("changed")
    assert again.get_text().get_text() == "again"


def test_two_cells_change_places_in_the_dict():
    table = table_of(1, 2)
    cells = table.get_celld()
    first, second = cells[0, 0], cells[0, 1]
    first.get_text().set_text("first")
    second.get_text().set_text("second")
    cells[0, 0], cells[0, 1] = second, first
    assert table.get_children() == [second, first]
    table.figure.canvas.draw()
    assert [cell.get_text().get_text() for cell in table.get_children()] == ["second", "first"]


def test_a_cell_put_back_in_the_dict_is_the_last():
    table = table_of(1, 3)
    cells = table.get_celld()
    cells[0, 0] = cells.pop((0, 0))
    assert list(table.get_celld()) == [(0, 1), (0, 2), (0, 0)]
    assert table.get_children() == list(cells.values())


def test_a_table_finds_the_cells_of_the_dict():
    table = table_of(1, 2)
    cells = table.get_celld()
    table[0, 0]
    cells[3, 0] = cells.pop((0, 1))
    assert table[3, 0] is cells[3, 0]
    with pytest.raises(KeyError):
        table[0, 1]
