"""Colors in the modern looks, with explicit colors and matplotlib defaults."""

import inspect

import numpy as np
import pytest

import pltrs
import pltrs.pyplot as plt
from pltrs import colors as mcolors
from pltrs._native import rcsetup as _rcsetup
from pltrs.mpl_toolkits.axes_grid1.anchored_artists import AnchoredSizeBar
from pltrs.quiver import Quiver
from pltrs.table import Cell, Table
from pltrs.widgets import (Button, CheckButtons, RadioButtons, RangeSlider, Slider,
                           TextBox)

DARK = "pltrs-modern-dark"
LOOKS = ["pltrs-modern", DARK]


def _param(name):
    """The current value of the pltrs-only rcParam *name*."""
    return _rcsetup.get(None, name)


@pytest.fixture(params=LOOKS)
def fig(request):
    """A figure in one of the modern looks."""
    with plt.style.context(request.param):
        fig = plt.figure(layout="none")
        yield fig
        plt.close(fig)


@pytest.fixture
def matplotlib_fig():
    """A figure with the matplotlib defaults."""
    with plt.style.context("default"):
        fig = plt.figure()
        yield fig
        plt.close(fig)


def _same(color, expected):
    return mcolors.same_color(color, expected)


def _field(ax, **kwargs):
    return ax.quiver([0, 1], [0, 1], [1, 0], [0, 1], **kwargs)


def _size_handle(ax, **kwargs):
    points = ax.scatter([1, 2, 3], [1, 2, 3], s=[10, 20, 30])
    handles, _ = points.legend_elements(prop="sizes", **kwargs)
    return handles[0]


def _error_color(bars):
    return bars.errorbar.lines[2][0].get_color()[0]


def _size_bar(ax, **kwargs):
    """The rectangle and the text of a size bar."""
    bar = AnchoredSizeBar(ax.transData, 1, "1 km", "lower right", **kwargs)
    rectangle, = bar.size_bar.get_children()
    return rectangle, bar.txt_label._text


def test_the_looks_have_different_inks():
    inks = []
    for name in LOOKS:
        with plt.style.context(name):
            inks.append(_param("pltrs.ink"))
    assert not _same(inks[0], inks[1])
    assert not any(_same(ink, "black") for ink in inks)


def test_marks_that_matplotlib_draws_black_take_the_ink(fig):
    ink = _param("pltrs.ink")
    ax = fig.add_subplot()
    assert _same(_field(ax).get_facecolor()[0], ink)
    assert _same(_error_color(ax.bar([1, 2], [3, 4], yerr=[1, 1])), ink)
    assert _same(_error_color(ax.barh([1, 2], [3, 4], xerr=[1, 1])), ink)
    assert _same(_size_handle(ax).get_color(), ink)
    rectangle, text = _size_bar(ax)
    assert _same(rectangle.get_edgecolor(), ink)
    assert _same(text.get_color(), ink)


def test_the_arrow_of_a_quiver_key_takes_the_ink(fig):
    ax = fig.add_subplot()
    key = ax.quiverkey(_field(ax), 0.5, 0.5, 1, "1 m/s")
    fig.canvas.draw()
    assert _same(key.vector.get_facecolor()[0], _param("pltrs.ink"))


def test_a_color_that_the_program_gives_stays(fig):
    ax = fig.add_subplot()
    assert _same(_field(ax, color="k").get_facecolor()[0], "black")
    assert _same(_field(ax, color="C1").get_facecolor()[0], "C1")
    assert _same(_error_color(ax.bar([1, 2], [3, 4], yerr=[1, 1], ecolor="k")), "black")
    assert _same(_size_handle(ax, color="k").get_color(), "black")
    rectangle, text = _size_bar(ax, color="black")
    assert _same(rectangle.get_edgecolor(), "black")
    assert _same(text.get_color(), "black")
    button = Button(fig.add_axes([0.1, 0.1, 0.2, 0.1]), "go", color="0.85")
    assert _same(button.ax.get_facecolor(), "0.85")
    slider = Slider(fig.add_axes([0.1, 0.3, 0.8, 0.1]), "x", 0, 1, track_color="lightgrey")
    assert _same(slider.track.get_facecolor(), "lightgrey")


def test_added_cells_use_the_table_colors(fig):
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_axis_off()
    table = Table(ax, bbox=[0.25, 0.25, 0.5, 0.5])
    added = table.add_cell(0, 0, 1, 1)
    ax.add_table(table)
    face = _param("pltrs.table.facecolor")
    edge = _param("pltrs.table.edgecolor")
    for cell in (added, Cell((0, 0), 1, 1)):
        assert _same(cell.get_facecolor(), face)
        assert _same(cell.get_edgecolor(), edge)
    fig.canvas.draw()
    pixels = np.asarray(fig.canvas.buffer_rgba())
    center = pixels[len(pixels) // 2, pixels.shape[1] // 2, :3]
    assert mcolors.to_hex(center / 255) == mcolors.to_hex(face)

    explicit = table.add_cell(0, 1, 1, 1, edgecolor="k", facecolor="w")
    assert _same(explicit.get_facecolor(), "white")
    assert _same(explicit.get_edgecolor(), "black")


def test_buttons_and_text_boxes_take_the_colors_of_the_look(fig):
    button = Button(fig.add_axes([0.1, 0.1, 0.2, 0.1]), "go")
    assert _same(button.color, _param("pltrs.widgets.button.color"))
    assert _same(button.hovercolor, _param("pltrs.widgets.button.hovercolor"))
    assert _same(button.ax.get_facecolor(), button.color)
    box = TextBox(fig.add_axes([0.1, 0.3, 0.2, 0.1]), "name")
    assert _same(box.color, _param("pltrs.widgets.textbox.color"))
    assert _same(box.hovercolor, _param("pltrs.widgets.textbox.hovercolor"))
    assert _same(box.ax.get_facecolor(), box.color)
    assert _same(box.cursor.get_edgecolor()[0], _param("pltrs.ink"))


def test_sliders_take_the_colors_of_the_look(fig):
    track_color = _param("pltrs.widgets.slider.track_color")
    initcolor = _param("pltrs.widgets.slider.initcolor")
    slider = Slider(fig.add_axes([0.1, 0.1, 0.8, 0.1]), "x", 0, 1)
    assert _same(slider.track.get_facecolor(), track_color)
    assert _same(slider.vline.get_color(), initcolor)
    upright = Slider(fig.add_axes([0.1, 0.3, 0.1, 0.6]), "y", 0, 1, orientation="vertical")
    assert _same(upright.track.get_facecolor(), track_color)
    assert _same(upright.hline.get_color(), initcolor)
    span = RangeSlider(fig.add_axes([0.3, 0.3, 0.6, 0.1]), "range", 0, 1)
    assert _same(span.track.get_facecolor(), track_color)


def test_check_and_radio_buttons_take_the_colors_of_the_look(fig):
    ink = _param("pltrs.ink")
    checks = CheckButtons(fig.add_axes([0.1, 0.1, 0.3, 0.3]), ["a", "b"], [True, False])
    assert _same(checks._frames.get_edgecolor()[0], ink)
    assert _same(checks._active_check_colors[0], ink)
    radios = RadioButtons(fig.add_axes([0.5, 0.1, 0.3, 0.3]), ["a", "b"])
    active = _param("pltrs.widgets.radiobuttons.activecolor")
    assert _same(radios.activecolor, active)
    assert _same(radios._active_colors[0], active)
    assert _same(radios._buttons.get_edgecolor()[0], ink)


def test_the_look_frames_the_axes_of_widgets(fig):
    assert _param("pltrs.widgets.frame") is True
    assert pltrs.rcParams["axes.spines.top"] is False
    widgets = [
        Button(fig.add_axes([0.1, 0.1, 0.2, 0.1]), "go"),
        TextBox(fig.add_axes([0.1, 0.3, 0.2, 0.1]), "name"),
        CheckButtons(fig.add_axes([0.1, 0.5, 0.2, 0.2]), ["a"]),
        RadioButtons(fig.add_axes([0.5, 0.5, 0.2, 0.2]), ["a"]),
    ]
    for widget in widgets:
        assert all(spine.get_visible() for spine in widget.ax.spines.values()), widget
    # A slider has no frame in either look.
    slider = Slider(fig.add_axes([0.5, 0.1, 0.4, 0.1]), "x", 0, 1)
    assert not slider.ax.spines["top"].get_visible()


def test_the_matplotlib_defaults_keep_the_matplotlib_values(matplotlib_fig):
    fig = matplotlib_fig
    cell = Cell((0, 0), 1, 1)
    assert _same(cell.get_facecolor(), "white")
    assert _same(cell.get_edgecolor(), "black")
    ax = fig.add_subplot()
    assert _same(_field(ax).get_facecolor()[0], "black")
    assert _same(_error_color(ax.bar([1, 2], [3, 4], yerr=[1, 1])), "black")
    assert _same(_size_handle(ax).get_color(), "black")
    button = Button(fig.add_axes([0.1, 0.1, 0.2, 0.1]), "go")
    # The attributes are the matplotlib defaults as matplotlib writes them.
    assert (button.color, button.hovercolor) == ("0.85", "0.95")
    assert type(button.color) is str
    box = TextBox(fig.add_axes([0.1, 0.3, 0.2, 0.1]), "name")
    assert (box.color, box.hovercolor) == (".95", "1")
    assert _same(box.cursor.get_edgecolor()[0], "black")
    slider = Slider(fig.add_axes([0.1, 0.5, 0.8, 0.1]), "x", 0, 1)
    assert _same(slider.track.get_facecolor(), "lightgrey")
    assert _same(slider.vline.get_color(), "r")
    radios = RadioButtons(fig.add_axes([0.5, 0.1, 0.3, 0.3]), ["a", "b"])
    assert radios.activecolor == "blue"
    assert _same(radios._buttons.get_edgecolor()[0], "black")
    # No frame: the spines are as ``axes.spines.*`` says.
    with pltrs.rc_context({"axes.spines.top": False}):
        plain = Button(fig.add_axes([0.5, 0.5, 0.2, 0.1]), "go")
    assert not plain.ax.spines["top"].get_visible()


@pytest.mark.parametrize(("function", "defaults"), [
    (Quiver.__init__, {"color": "k"}),
    (Cell.__init__, {"edgecolor": "k", "facecolor": "w"}),
    (Button.__init__, {"color": "0.85", "hovercolor": "0.95"}),
    (TextBox.__init__, {"color": ".95", "hovercolor": "1"}),
    (Slider.__init__, {"initcolor": "r", "track_color": "lightgrey"}),
    (RangeSlider.__init__, {"track_color": "lightgrey"}),
    (AnchoredSizeBar.__init__, {"color": "black"}),
], ids=lambda value: getattr(value, "__qualname__", ""))
def test_the_signatures_show_the_matplotlib_defaults(function, defaults):
    parameters = inspect.signature(function).parameters
    for name, default in defaults.items():
        assert parameters[name].default == default
        assert repr(parameters[name].default) == repr(default)


def test_the_default_style_sets_the_parameters_of_pltrs_to_their_defaults():
    with plt.style.context(DARK):
        assert not _same(_param("pltrs.ink"), "black")
        plt.style.use("default")
        assert _same(_param("pltrs.ink"), "black")
        assert _param("pltrs.widgets.frame") is False
        assert _same(_param("pltrs.widgets.button.color"), "0.85")
        assert pltrs.rcParams["figure.facecolor"] == "white"


def test_a_changed_parameter_applies_to_new_marks_only():
    with plt.style.context(DARK):
        fig = plt.figure()
        ax = fig.add_subplot()
        before = _field(ax)
        ink = np.array(before.get_facecolor()[0])
        pltrs.rcParams["pltrs.ink"] = "C2"
        assert _same(_field(ax).get_facecolor()[0], "C2")
        assert np.array_equal(before.get_facecolor()[0], ink)
        plt.close(fig)
