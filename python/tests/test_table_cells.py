"""Cells reached and changed one by one in a table of many."""

import pytest

import pltrs.pyplot as plt
from pltrs.table import Cell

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
