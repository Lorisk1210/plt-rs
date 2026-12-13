"""
The layout of figures in the modern looks.

The modern looks give each figure constrained layout
(``figure.constrained_layout.use``). In matplotlib, ``subplots_adjust``
warns under constrained layout and does nothing. In the modern looks the
program did not choose that layout, so ``subplots_adjust`` ends it
(``pltrs.subplots_adjust.replace_constrained``). The figure then behaves
as a figure that never had a layout engine. A layout engine that the
program chose stays, as in matplotlib.

matplotlib leaves a ``GridSpec`` made without ``figure`` out of
constrained layout and warns. The constrained layout of the modern looks
places it (``pltrs.gridspec.constrained_without_figure``). A layout engine
that the program chose leaves it out, as in matplotlib.
"""

import io
import pickle
import warnings

import numpy as np
import pytest

import pltrs.pyplot as plt
from pltrs.gridspec import GridSpec, GridSpecFromSubplotSpec
from pltrs.layout_engine import ConstrainedLayoutEngine, PlaceHolderLayoutEngine

NOT_CALLING = "not calling subplots_adjust"


@pytest.fixture(autouse=True)
def close_figures():
    yield
    plt.close("all")


@pytest.fixture(params=["pltrs-modern", "pltrs-modern-dark"])
def modern(request):
    """One of the modern looks, with each warning an error."""
    with plt.style.context(request.param), warnings.catch_warnings():
        warnings.simplefilter("error")
        yield


def _without_engine():
    """The rc parameters of a figure that never has a layout engine."""
    return plt.rc_context({"figure.constrained_layout.use": False})


def _bounds(*axes):
    return [ax.get_position().bounds for ax in axes]


def test_subplots_adjust_places_the_subplots(modern):
    fig, ax = plt.subplots()
    assert isinstance(fig.get_layout_engine(), ConstrainedLayoutEngine)
    fig.subplots_adjust(left=0.25, bottom=0.3)
    assert fig.get_layout_engine() is None
    fig.canvas.draw()
    assert ax.get_position().x0 == 0.25
    assert ax.get_position().y0 == pytest.approx(0.3)
    assert fig.subplotpars.left == 0.25


def test_axes_added_by_hand_stay_clear_of_the_subplot(modern):
    """The slider layout of the matplotlib gallery."""
    fig, ax = plt.subplots()
    fig.subplots_adjust(left=0.25, bottom=0.25)
    slider = fig.add_axes([0.25, 0.1, 0.65, 0.03])
    fig.canvas.draw()
    assert slider.get_position().y1 < ax.get_position().y0


def test_pyplot_and_subfigures_adjust_too(modern):
    fig, axs = plt.subplots(2, 1)
    plt.subplots_adjust(hspace=0.6)
    assert fig.get_layout_engine() is None
    assert fig.subplotpars.hspace == 0.6

    fig = plt.figure()
    left, _ = fig.subfigures(1, 2)
    ax = left.subplots()
    left.subplots_adjust(left=0.4)
    assert fig.get_layout_engine() is None
    fig.canvas.draw()
    assert ax.get_position().x0 == 0.4


@pytest.mark.parametrize("choose", [
    lambda: plt.figure(layout="constrained"),
    lambda: plt.figure(constrained_layout=True),
    lambda: plt.figure(layout="compressed"),
    lambda: plt.figure().set_layout_engine("constrained"),
    lambda: plt.figure().set_layout_engine(None, w_pad=0.1),
])
def test_a_layout_engine_that_the_program_chose_stays(choose):
    with plt.style.context("pltrs-modern"):
        choose()
        fig = plt.gcf()
        ax = fig.add_subplot()
        engine = fig.get_layout_engine()
        with pytest.warns(UserWarning, match=NOT_CALLING):
            fig.subplots_adjust(left=0.4)
        assert fig.get_layout_engine() is engine
        fig.canvas.draw()
        assert ax.get_position().x0 < 0.4


def test_the_matplotlib_look_warns_as_matplotlib():
    with plt.rc_context():
        plt.rcdefaults()
        plt.rcParams["figure.constrained_layout.use"] = True
        fig, ax = plt.subplots()
        with pytest.warns(UserWarning, match=NOT_CALLING):
            fig.subplots_adjust(left=0.4)
        assert isinstance(fig.get_layout_engine(), ConstrainedLayoutEngine)


def _image_and_colorbar(when):
    """A figure with an image and its colorbar, adjusted before or after
    the colorbar."""
    fig, ax = plt.subplots()
    image = ax.imshow(np.arange(12.0).reshape(3, 4))
    if when == "before":
        fig.subplots_adjust(left=0.2, bottom=0.2)
    colorbar = fig.colorbar(image)
    if when == "after":
        fig.canvas.draw()
        fig.subplots_adjust(left=0.2, bottom=0.2)
    fig.canvas.draw()
    return fig, ax, colorbar


@pytest.mark.parametrize("when", ["before", "after"])
def test_a_colorbar_takes_its_place_on_the_grid(modern, when):
    fig, ax, colorbar = _image_and_colorbar(when)
    with _without_engine():
        _, expected_ax, expected_colorbar = _image_and_colorbar(when)
    assert fig.get_layout_engine() is None
    assert _bounds(ax, colorbar.ax) == _bounds(expected_ax, expected_colorbar.ax)
    assert ax.get_position().x1 < colorbar.ax.get_position().x0
    # The colorbar gives the cell back, as one made on the grid does.
    assert colorbar.ax.get_subplotspec() is not None
    colorbar.remove()
    fig.subplots_adjust()
    assert ax.get_subplotspec().get_gridspec().nrows == 1
    assert ax.get_position(original=True).x0 == pytest.approx(0.2)


def _tight_then_adjusted():
    fig, axs = plt.subplots(2, 2)
    for ax in axs.flat:
        ax.set_title("title")
        ax.set_xlabel("x")
    fig.suptitle("suptitle")
    fig.tight_layout()
    fig.subplots_adjust(top=0.85)
    fig.canvas.draw()
    return fig, axs


def test_tight_layout_then_subplots_adjust_is_matplotlibs_layout(modern):
    """``tight_layout`` leaves the figure to constrained layout. If
    ``subplots_adjust`` then ends that layout, the tight pass runs first,
    as the program wrote it."""
    fig, axs = _tight_then_adjusted()
    with _without_engine():
        expected_fig, expected = _tight_then_adjusted()
    assert isinstance(fig.get_layout_engine(), PlaceHolderLayoutEngine)
    assert _bounds(*axs.flat) == _bounds(*expected.flat)
    assert fig.subplotpars.top == 0.85
    assert fig.subplotpars.hspace == expected_fig.subplotpars.hspace != 0.2


def test_tight_layout_alone_keeps_constrained_layout(modern):
    fig, axs = plt.subplots(2, 2)
    fig.tight_layout()
    assert isinstance(fig.get_layout_engine(), ConstrainedLayoutEngine)


def test_clearing_the_figure_forgets_a_kept_tight_layout(modern):
    fig, axs = plt.subplots(2, 2)
    fig.tight_layout()
    fig.clear()
    fig.add_subplot()
    fig.subplots_adjust(left=0.3)
    assert fig.get_layout_engine() is None


def test_a_pickled_figure_remembers_who_chose_its_layout(modern):
    fig, ax = plt.subplots()
    fig = pickle.loads(pickle.dumps(fig))
    fig.subplots_adjust(left=0.3)
    assert fig.get_layout_engine() is None

    chosen = pickle.loads(pickle.dumps(plt.figure(layout="constrained")))
    with pytest.warns(UserWarning, match=NOT_CALLING):
        chosen.subplots_adjust(left=0.3)


NO_GRIDS = "There are no gridspecs with layoutgrids"


def _wide_over_narrow(fig, gridspec):
    """A wide Axes over a narrow one on the 2 by 2 grid *gridspec*, each
    with a title, drawn into a file."""
    axes = [fig.add_subplot(gridspec[0, :]), fig.add_subplot(gridspec[1, 0])]
    for ax in axes:
        ax.set_title("title")
    fig.savefig(io.BytesIO())
    return axes


def _by_subplot_params(make):
    """The bounds of the Axes that *make* adds, in a figure without a
    layout engine."""
    with _without_engine():
        return _bounds(*make(plt.figure()))


def test_a_gridspec_made_without_a_figure_is_laid_out(modern):
    """``GridSpec(2, 2)`` takes part as ``GridSpec(2, 2, figure=fig)``
    does, and the draw gives no warning."""
    fig = plt.figure()
    wide, narrow = _wide_over_narrow(fig, GridSpec(2, 2))
    expected = plt.figure()
    assert _bounds(wide, narrow) == _bounds(
        *_wide_over_narrow(expected, GridSpec(2, 2, figure=expected)))
    # The lower title is clear of the tick labels of the upper Axes.
    assert narrow.title.get_window_extent().y1 < wide.get_tightbbox().y0
    assert _bounds(wide, narrow) != _by_subplot_params(
        lambda fig: _wide_over_narrow(fig, GridSpec(2, 2)))


@pytest.mark.parametrize("spacing", [{}, {"hspace": 0}, {"hspace": 0.4}])
def test_grids_nested_in_a_gridspec_without_a_figure_are_laid_out(modern, spacing):
    """Both columns use the same layout, even with manual spacing."""
    def nested(fig, figure):
        outer = GridSpec(1, 2, figure=figure)
        inner = GridSpecFromSubplotSpec(2, 1, subplot_spec=outer[0, 1], **spacing)
        axes = [fig.add_subplot(outer[0, 0]), fig.add_subplot(inner[0, 0]),
                fig.add_subplot(inner[1, 0])]
        for ax in axes:
            ax.set_title("title")
        fig.savefig(io.BytesIO())
        return axes

    if spacing:
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=NO_GRIDS)
            actual = _bounds(*nested(plt.figure(), None))
        assert actual == _by_subplot_params(lambda fig: nested(fig, None))
    else:
        fig, expected = plt.figure(), plt.figure()
        assert _bounds(*nested(fig, None)) == _bounds(*nested(expected, expected))


def test_a_colorbar_beside_a_gridspec_without_a_figure(modern):
    def image_and_colorbar(fig, gridspec):
        ax = fig.add_subplot(gridspec[0, 0])
        colorbar = fig.colorbar(ax.imshow(np.arange(12.0).reshape(3, 4)), ax=ax)
        fig.savefig(io.BytesIO())
        return ax, colorbar.ax

    fig, expected = plt.figure(), plt.figure()
    ax, cax = image_and_colorbar(fig, GridSpec(1, 1))
    assert _bounds(ax, cax) == _bounds(
        *image_and_colorbar(expected, GridSpec(1, 1, figure=expected)))
    assert ax.get_position().x1 < cax.get_position().x0


@pytest.mark.parametrize("choose", [
    lambda: plt.figure(layout="constrained"),
    lambda: plt.figure(constrained_layout=True),
    lambda: plt.figure().set_layout_engine("constrained"),
    lambda: plt.figure().set_layout_engine(ConstrainedLayoutEngine()),
])
def test_a_chosen_engine_leaves_out_a_gridspec_without_a_figure(choose):
    """As in matplotlib: the draw warns, and the subplot parameters place
    the Axes."""
    with plt.style.context("pltrs-modern"):
        choose()
        with pytest.warns(UserWarning, match=NO_GRIDS):
            axes = _wide_over_narrow(plt.gcf(), GridSpec(2, 2))
        assert _bounds(*axes) == _by_subplot_params(
            lambda fig: _wide_over_narrow(fig, GridSpec(2, 2)))


def test_the_matplotlib_look_leaves_out_a_gridspec_without_a_figure():
    with plt.rc_context():
        plt.rcdefaults()
        plt.rcParams["figure.constrained_layout.use"] = True
        fig = plt.figure()
        assert isinstance(fig.get_layout_engine(), ConstrainedLayoutEngine)
        with pytest.warns(UserWarning, match=NO_GRIDS):
            axes = _wide_over_narrow(fig, GridSpec(2, 2))
        assert _bounds(*axes) == _by_subplot_params(
            lambda fig: _wide_over_narrow(fig, GridSpec(2, 2)))


def test_a_pickled_figure_lays_out_its_gridspec_without_a_figure(modern):
    fig = plt.figure()
    axes = _wide_over_narrow(fig, GridSpec(2, 2))
    read = pickle.loads(pickle.dumps(fig))
    before = _bounds(*axes)
    assert _bounds(*read.axes) == before
    for target in (fig, read):
        target.axes[1].set_xlabel("x")
        target.savefig(io.BytesIO())
    assert _bounds(*read.axes) == _bounds(*axes)
    assert read.axes[1].get_position().y0 > before[1][1]


@pytest.mark.parametrize("params", [{"left": 0.35, "right": 0.75}, {"hspace": 0}, {"wspace": 0}])
def test_a_gridspec_without_a_figure_keeps_explicit_margins_and_spacing(modern, params):
    def make(fig):
        return _wide_over_narrow(fig, GridSpec(2, 2, **params))

    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=NO_GRIDS)
        assert _bounds(*make(plt.figure())) == _by_subplot_params(make)
