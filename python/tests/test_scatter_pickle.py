"""Scatter offsets in a pickled figure in matplotlib 3.11."""

import pickle

import numpy as np

from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure


def scatter(x, y):
    fig = Figure(figsize=(2, 2))
    return fig, fig.subplots().scatter(x, y)


def reload(fig):
    fig = pickle.loads(pickle.dumps(fig))
    return fig, fig.axes[0].collections[0]


def pixels(fig):
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    return bytes(canvas.buffer_rgba())


def assert_offsets(points, data, mask):
    offsets = points.get_offsets()
    assert type(offsets) is np.ma.MaskedArray
    np.testing.assert_array_equal(offsets.data, data)
    np.testing.assert_array_equal(np.ma.getmaskarray(offsets), mask)


def test_a_reload_keeps_unmasked_nans_and_the_values_under_the_mask():
    fig, _ = scatter([1, None, 4], [5, 4, 3])
    data, mask = [[1, 5], [np.nan, 4], [4, 3]], np.zeros((3, 2), dtype=bool)
    assert_offsets(reload(fig)[1], data, mask)
    # A second pickle, with no read between the two, keeps them too.
    assert_offsets(reload(reload(fig)[0])[1], data, mask)

    fig, _ = scatter(np.ma.array([1.0, 2.0, 3.0], mask=[False, True, False]), [3.0, 2.0, 1.0])
    assert_offsets(reload(fig)[1], [[1, 3], [2, 2], [3, 1]], [[0, 0], [1, 1], [0, 0]])


def test_offsets_without_a_mask_are_pickled_one_time():
    _, points = scatter([1, 2, 4], [5, 4, 3])
    points.get_offsets()[0] = [0, 0]
    assert "_pickled_offsets" not in points.__getstate__()


def test_changes_in_place_before_and_after_the_reload_are_drawn():
    fig, points = scatter(np.ma.array([1.0, 2.0, 3.0], mask=[False, True, False]), [3.0, 2.0, 1.0])
    offsets = points.get_offsets()
    offsets[0] = [1.5, 2.5]
    offsets[2] = np.ma.masked
    loaded, points = reload(fig)
    assert_offsets(points, [[1.5, 2.5], [2, 2], [3, 1]], [[0, 0], [1, 1], [1, 1]])
    before = pixels(loaded)
    assert before == pixels(fig)

    offsets = points.get_offsets()
    offsets[1] = [2.5, 2.5]
    assert points.get_offsets() is offsets
    assert pixels(loaded) != before
    again, points = reload(loaded)
    assert_offsets(points, [[1.5, 2.5], [2.5, 2.5], [3, 1]], [[0, 0], [0, 0], [1, 1]])
    assert pixels(again) == pixels(loaded)


def test_a_replacement_before_or_after_the_reload_drops_the_array():
    fig, points = scatter([1, None, 4], [5, 4, 3])
    loaded, replaced = reload(fig)
    for owner, collection in ((fig, points), (loaded, replaced)):
        collection.set_offsets([[1, 1], [2, 2]])
        np.testing.assert_array_equal(collection.get_offsets(), [[1, 1], [2, 2]])
        offsets = reload(owner)[1].get_offsets()
        assert type(offsets) is np.ndarray
        np.testing.assert_array_equal(offsets, [[1, 1], [2, 2]])


def test_replacing_offsets_with_a_masked_array_keeps_the_hidden_values():
    fig, points = scatter([1, 2], [3, 4])
    data = [[4., 7.], [8., np.nan]]
    mask = [[0, 1], [0, 0]]
    points.set_offsets(np.ma.array(data, mask=mask))
    assert_offsets(points, data, mask)
    assert_offsets(reload(fig)[1], data, mask)
