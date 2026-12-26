"""Reversed legends keep each handle with its label and color mapping."""

import numpy as np
import pytest

from pltrs.figure import Figure
from pltrs.legend_handler import HandlerLine2D
from pltrs.lines import Line2D


def test_reversed_scatter_legend_keeps_each_color_mapping():
    fig = Figure()
    ax = fig.subplots()
    hot = ax.scatter([0, 1], [0, 1], c=[1, 2], cmap="Reds", label="hot")
    cold = ax.scatter([0, 1], [1, 0], c=[3, 4], cmap="Blues", label="cold")
    legend = ax.legend(reverse=True, ncols=2)
    fig.draw_without_rendering()

    assert [text.get_text() for text in legend.get_texts()] == ["cold", "hot"]
    for handle, points in zip(legend.legend_handles, [cold, hot], strict=True):
        assert handle.norm is points.norm
        assert handle.cmap is points.cmap
        np.testing.assert_array_equal(handle.get_facecolors(), points.get_facecolors())


def test_reversed_legend_calls_handlers_in_display_order():
    calls = []

    class Handler(HandlerLine2D):
        def legend_artist(self, legend, orig_handle, fontsize, handlebox):
            calls.append(orig_handle)
            return super().legend_artist(legend, orig_handle, fontsize, handlebox)

    ax = Figure().subplots()
    first, = ax.plot([1, 2])
    second, = ax.plot([2, 1])
    with pytest.warns(UserWarning, match="Legend does not support handles"):
        legend = ax.legend([object(), first, second], ["other", "first", "second"],
                           handler_map={Line2D: Handler()}, reverse=True)

    assert calls == [second, first]
    assert legend.legend_handles[-1] is None


def test_reversed_legend_truncates_after_reversing():
    ax = Figure().subplots()
    first, = ax.plot([1, 2], color="red")
    second, = ax.plot([2, 1], color="blue")
    with pytest.warns(UserWarning, match="Mismatched number of handles and labels"):
        legend = ax.legend([first, second], ["only"], reverse=True)

    assert [line.get_color() for line in legend.get_lines()] == ["blue"]
