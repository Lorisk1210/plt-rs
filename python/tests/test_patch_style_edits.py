"""Edits to the style objects of fancy patches affect their paths."""

import pickle

import numpy as np

from pltrs.patches import BoxStyle, ConnectionStyle, FancyArrowPatch, FancyBboxPatch


def test_box_tracks_shared_style_until_replaced():
    style = BoxStyle.Square(pad=0.25)
    first, second = [FancyBboxPatch((0, 0), 2, 1, boxstyle=style) for _ in range(2)]
    first.set_boxstyle("square,pad=0.5")
    style.pad = 1
    assert second.get_boxstyle() is style
    np.testing.assert_array_equal(second.get_extents().bounds, [-1, -1, 4, 3])
    np.testing.assert_array_equal(first.get_extents().bounds, [-0.5, -0.5, 3, 2])


def test_arrow_uses_edited_connection_style():
    style = ConnectionStyle.Arc3(rad=0)
    arrow = FancyArrowPatch((0, 0), (2, 0), arrowstyle="-", connectionstyle=style,
                            shrinkA=0, shrinkB=0)
    style.rad = 0.5
    np.testing.assert_array_equal(arrow.get_path().vertices[1], [1, -1])
    assert arrow.get_connectionstyle() is style


def test_arrow_uses_edited_head_width():
    arrow = FancyArrowPatch((0, 0), (10, 0), arrowstyle="simple", shrinkA=0, shrinkB=0)
    arrow.get_arrowstyle().head_width = 4
    assert np.ptp(arrow.get_path().vertices[:, 1]) == 4


def test_box_keeps_style_after_pickle():
    style = BoxStyle.Square(pad=0.25)
    box = FancyBboxPatch((0, 0), 2, 1, boxstyle=style)
    style, box = pickle.loads(pickle.dumps((style, box)))
    style.pad = 1
    np.testing.assert_array_equal(box.get_extents().bounds, [-1, -1, 4, 3])
