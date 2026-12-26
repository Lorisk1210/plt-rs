"""Annotation coordinates can change between measurements."""

import pytest

from pltrs.backends.backend_agg import FigureCanvasAgg, RendererAgg
from pltrs.figure import Figure
from pltrs.transforms import Bbox, BboxTransformTo


@pytest.mark.parametrize("kind", ["bbox", "transform", "callable", "pair"])
def test_annotation_tracks_moving_coordinates(kind):
    fig = Figure(dpi=72)
    canvas = FigureCanvasAgg(fig)
    ax = fig.subplots()
    box = Bbox.from_bounds(10, 20, 40, 60)

    def coordinates(renderer):
        return box.frozen()

    coords = {"bbox": box, "transform": BboxTransformTo(box),
              "callable": coordinates, "pair": (box, coordinates)}
    note = ax.annotate("label", (0, 0), xytext=(0.5, 0.5),
                       textcoords=coords[kind], va="bottom", ha="left")
    renderer = canvas.get_renderer()
    assert note.get_window_extent(renderer).p0 == pytest.approx((30, 50))
    box.set_points(box.translated(20, 10).get_points())
    assert note.get_window_extent(renderer).p0 == pytest.approx((50, 60))
    canvas.draw()
    assert note.get_window_extent(renderer).p0 == pytest.approx((50, 60))


def test_coordinate_callback_uses_measurement_renderer():
    ax = Figure(dpi=72).subplots()

    def coordinates(renderer):
        x = renderer.points_to_pixels(10)
        return Bbox.from_bounds(x, 0, 40, 60)

    note = ax.annotate("label", (0, 0), xytext=(0, 0), textcoords=coordinates)
    renderer = RendererAgg(300, 200, 144)
    assert note.get_window_extent(renderer).x0 == pytest.approx(20)
    assert note.get_transform().transform(note.xyann)[0] == pytest.approx(20)


def test_measurement_calls_shared_coordinates_once():
    ax = Figure(dpi=72).subplots()
    calls = []

    def coordinates(renderer):
        calls.append(renderer)
        return Bbox.from_bounds(10, 20, 40, 60)

    note = ax.annotate("label", (0.5, 0.5), xycoords=coordinates)
    renderer = RendererAgg(300, 200, 72)
    calls.clear()
    note.get_window_extent(renderer)
    assert note.get_transform().transform(note.xyann) == pytest.approx((30, 50))
    assert calls == [renderer]
