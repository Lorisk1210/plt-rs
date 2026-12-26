"""Arrays give the same numbers in every memory layout and byte order."""

import numpy as np
import pytest

from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure
from pltrs.transforms import Affine2D

DTYPES = ["?", "i1", "u1", "i2", ">u2", "u4", ">i4", "i8", "u8",
          "f2", ">f2", "f4", ">f4", "f8", ">f8"]
VIEWS = {
    "as made": lambda a: a,
    "transposed": lambda a: a[:a.shape[1]].T,
    "Fortran order": np.asfortranarray,
    "reversed rows": lambda a: a[::-1],
    "reversed columns": lambda a: a[:, ::-1],
    "every third row, reversed": lambda a: a[::-3],
    "one row repeated": lambda a: np.broadcast_to(a[1], a.shape),
    "one row": lambda a: a[2:3],
    "no rows": lambda a: a[:0],
}


def drawn(data, draw):
    fig = Figure(figsize=(.4, .3), dpi=100)
    draw(fig, data)
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    return np.array(canvas.buffer_rgba())


@pytest.mark.parametrize("view", VIEWS)
@pytest.mark.parametrize("dtype", DTYPES)
def test_points(dtype, view):
    points = VIEWS[view](np.arange(3, 25).reshape(11, 2).astype(dtype))
    np.testing.assert_array_equal(
        Affine2D().scale(2, -4).transform(points),
        points.astype(float) * [2, -4])


def test_special_half_floats():
    points = np.array([[np.nan, -np.inf], [2**-24, -65504], [-2**-14, 0.1]],
                      dtype="f2")
    np.testing.assert_array_equal(
        Affine2D([[2, 0, 0], [0, 1, 0], [0, 0, 1]]).transform(points)[1:],
        points.astype(float)[1:] * [2, 1])


@pytest.mark.parametrize("view", [v for v in VIEWS if v != "no rows"])
@pytest.mark.parametrize("dtype", DTYPES)
def test_gray_images(dtype, view):
    data = VIEWS[view](np.arange(120).reshape(12, 10).astype(dtype))

    def draw(fig, data):
        fig.add_axes((0, 0, 1, 1)).imshow(data, aspect="auto")

    np.testing.assert_array_equal(
        drawn(data, draw), drawn(np.array(data, order="C"), draw))


@pytest.mark.parametrize("channels", [3, 4])
@pytest.mark.parametrize("dtype", ["u1", "f4", "f8"])
def test_channel_first_images(dtype, channels):
    planes = (np.arange(channels * 30 * 40) * 7 % 256).astype("u1")
    planes = planes.reshape(channels, 30, 40)
    if channels == 4:
        planes[3] = 255
    given = planes if dtype == "u1" else (planes / 255).astype(dtype)
    pixels = drawn(given.transpose(1, 2, 0), lambda fig, a: fig.figimage(a))
    np.testing.assert_array_equal(
        pixels[..., :channels], planes.transpose(1, 2, 0))
