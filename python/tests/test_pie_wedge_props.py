"""Pie wedges apply explicit patch properties after the defaults."""

import pytest

from pltrs.colors import to_rgba
from pltrs.figure import Figure


@pytest.mark.parametrize("props, face, edge", [
    ({"color": "red"}, "red", "red"),
    ({"color": "red", "edgecolor": "green"}, "red", "green"),
    ({"edgecolor": "green", "color": "red"}, "red", "red"),
    ({"facecolor": "green", "color": "red"}, "red", "red"),
])
def test_wedge_colors_in_keyword_order(props, face, edge):
    ax = Figure().subplots()
    wedges, _ = ax.pie([1], colors=["blue"], wedgeprops=props)
    assert wedges[0].get_facecolor() == to_rgba(face)
    assert wedges[0].get_edgecolor() == to_rgba(edge)


def test_pie_clipping_and_labels():
    ax = Figure().subplots()
    ax.pie([1], labels=["a"], wedgeprops={"clip_on": True, "label": "wedge"},
           shadow={"clip_on": False, "label": "shadow"})
    wedge, shadow = ax.patches
    assert wedge.get_clip_on()
    assert wedge.get_label() == "wedge"
    assert not shadow.get_clip_on()
    assert shadow.get_label() == "shadow"
