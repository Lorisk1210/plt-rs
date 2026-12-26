"""A property cycle read from the rcParams is the parameter itself."""

import numpy as np
import pytest

import pltrs as mpl
import pltrs.pyplot as plt
from cycler import cycler

from test_smoke import close_figures  # noqa: F401 (autouse: rcdefaults)


def drawn_styles(lines=3):
    _, ax = plt.subplots()
    return [(line.get_color(), line.get_linewidth())
            for line in ax.plot(np.ones((2, lines)))]


def test_new_axes_draw_a_cycle_added_to_in_place():
    mpl.rcParams["axes.prop_cycle"] = cycler(color=["r", "g"])
    cycle = mpl.rcParams["axes.prop_cycle"]
    cycle += cycler(linewidth=[1, 5])
    assert mpl.rcParams["axes.prop_cycle"] is cycle
    assert drawn_styles() == [("r", 1), ("g", 5), ("r", 1)]
    # A second change of the same cycle.
    cycle *= cycler(linestyle=["-", "--"])
    assert drawn_styles() == [("r", 1), ("r", 1), ("g", 5)]


def test_new_axes_draw_the_changes_of_the_cycle_a_program_set():
    cycle = cycler(color=["r", "g"])
    mpl.rcParams["axes.prop_cycle"] = cycle
    cycle += cycler(linewidth=[1, 5])
    assert drawn_styles() == [("r", 1), ("g", 5), ("r", 1)]


def test_new_axes_draw_a_cycle_multiplied_in_place():
    mpl.rcParams["axes.prop_cycle"] = cycler(color=["r", "g"])
    cycle = mpl.rcParams["axes.prop_cycle"]
    cycle *= cycler(linewidth=[2, 3])
    assert drawn_styles() == [("r", 2), ("r", 3), ("g", 2)]


def test_a_cycle_with_arrays_changes_in_place():
    mpl.rcParams["axes.prop_cycle"] = cycler(color=np.eye(3))
    cycle = mpl.rcParams["axes.prop_cycle"]
    cycle += cycler(linewidth=[1, 2, 3])
    cycle *= cycler(linestyle=["-"])
    assert [width for _, width in drawn_styles()] == [1, 2, 3]


def test_a_cycle_replaced_is_the_parameter_no_more():
    old = mpl.rcParams["axes.prop_cycle"] = cycler(color=["r"])
    mpl.rcParams["axes.prop_cycle"]
    mpl.rcParams["axes.prop_cycle"] = cycler(color=["b"], linewidth=[4])
    old += cycler(linewidth=[9])
    assert drawn_styles(1) == [("b", 4)]


def test_a_cycle_changed_in_a_context_stays_changed():
    mpl.rcParams["axes.prop_cycle"] = cycler(color=["r", "g"])
    cycle = mpl.rcParams["axes.prop_cycle"]
    with mpl.rc_context({"lines.linewidth": 7}):
        cycle += cycler(linewidth=[1, 5])
    assert mpl.rcParams["axes.prop_cycle"] is cycle
    assert drawn_styles() == [("r", 1), ("g", 5), ("r", 1)]


def test_a_cycle_of_a_style_first_read_in_a_context_is_the_parameter_after_it():
    plt.style.use("ggplot")
    with mpl.rc_context():
        cycle = mpl.rcParams["axes.prop_cycle"]
    assert mpl.rcParams["axes.prop_cycle"] is cycle


def test_a_copy_of_the_parameters_has_the_very_cycle_of_a_style():
    plt.style.use("ggplot")
    assert mpl.rcParams.copy()["axes.prop_cycle"] is mpl.rcParams["axes.prop_cycle"]
