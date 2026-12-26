"""Edits to default date locators and formatters affect the next draw."""

import copy
from datetime import datetime
import pickle

import numpy as np

from pltrs import dates, rc_context
from pltrs.figure import Figure


def date_axes():
    ax = Figure().subplots()
    span = [datetime(2024, 1, 1), datetime(2024, 2, 1)]
    ax.plot(span, [0, 1])
    ax.set_xlim(*span)
    ax.figure.draw_without_rendering()
    return ax


def test_edit_default_date_intervals():
    ax = date_axes()
    locator = ax.xaxis.get_major_locator()
    locator.intervald[dates.DAILY][:] = [7]
    ax.figure.draw_without_rendering()
    assert ax.xaxis.get_major_locator() is locator
    assert ax.xaxis.isDefault_majloc
    np.testing.assert_array_equal(ax.get_xticks(), locator())
    assert [day.day for day in dates.num2date(ax.get_xticks())] == [1, 8, 15, 22, 1]


def test_edit_default_date_formats():
    with rc_context({"date.converter": "auto"}):
        ax = date_axes()
        formatter = ax.xaxis.get_major_formatter()
        formatter.scaled[1] = "%d!"
        ax.figure.draw_without_rendering()
        assert ax.xaxis.get_major_formatter() is formatter
        assert ax.xaxis.isDefault_majfmt
        assert ax.get_xticklabels()[1].get_text() == "05!"
        formatter.scaled[1] = lambda value, pos: f"day {dates.num2date(value).day}"
        assert ax.get_xticklabels()[1].get_text() == "day 5"


def test_edit_default_concise_formats():
    with rc_context({"date.converter": "concise"}):
        ax = date_axes()
        formatter = ax.xaxis.get_major_formatter()
        formatter.formats[2] = "%d!"
        formatter.zero_formats[2] = "%m/"
        formatter.show_offset = False
        ax.figure.draw_without_rendering()
        assert [t.get_text() for t in ax.get_xticklabels()[:2]] == ["01/", "05!"]
        assert ax.xaxis.get_offset_text().get_text() == ""


def test_edits_to_shared_date_ticks_survive_pickle():
    with rc_context({"date.converter": "auto"}):
        fig = Figure()
        top, bottom = fig.subplots(2, 1, sharex=True)
        span = [datetime(2024, 1, 1), datetime(2024, 2, 1)]
        top.plot(span, [0, 1])
        bottom.set_xlim(*span)
        top.xaxis.get_major_locator().intervald[dates.DAILY] = [7]
        top.xaxis.get_major_formatter().scaled[1] = "%d!"
        restored = pickle.loads(pickle.dumps(fig))
        restored.draw_without_rendering()
        labels = restored.axes[1].get_xticklabels()
        assert [t.get_text() for t in labels] == ["01!", "08!", "15!", "22!", "01!"]


def test_an_edited_copy_of_a_locator_leaves_the_axis_alone():
    with rc_context({"date.converter": "auto"}):
        ax = date_axes()
        ax.figure.draw_without_rendering()
        before = [t.get_text() for t in ax.get_xticklabels()]
        locator = ax.xaxis.get_major_locator()
        copy.copy(locator).interval_multiples = False
        ax.figure.draw_without_rendering()
        assert ax.xaxis.get_major_locator() is locator
        assert [t.get_text() for t in ax.get_xticklabels()] == before
