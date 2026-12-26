"""Vector image exports use the data conversion of Figure.figimage."""

import base64
import io
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image
import pytest

from pltrs.image import imsave


def _svg_pixels(data):
    stream = io.BytesIO()
    imsave(stream, data, format="svg", cmap="gray")
    root = ET.fromstring(stream.getvalue())
    image = root.find(".//{http://www.w3.org/2000/svg}image")
    href = image.attrib["{http://www.w3.org/1999/xlink}href"]
    raw = base64.b64decode(href.split(",", 1)[1])
    with Image.open(io.BytesIO(raw)) as embedded:
        return np.array(embedded.convert("RGBA"))


@pytest.mark.parametrize("data, expected", [
    ([[[255, 0, 0], [0, 255, 1]]], [[255, 0, 0, 255], [0, 255, 1, 255]]),
    (np.array([[[0, 168, 0, 127]]], dtype=np.int16), [[0, 168, 0, 127]]),
    ([[[1.5, 0., 0.2]]], [[255, 0, 51, 255]]),
    ([[[1.], [0.]]], [[255, 255, 255, 255], [0, 0, 0, 255]]),
    ([[0., np.nan, 1.]], [[0, 0, 0, 255], [0, 0, 0, 0], [255, 255, 255, 255]]),
])
def test_svg_uses_figure_image_colors(data, expected):
    np.testing.assert_array_equal(_svg_pixels(data), [expected])


def test_png_still_requires_uint8_for_integer_rgb():
    with pytest.raises(ValueError, match="Image RGB array must be uint8"):
        imsave(io.BytesIO(), [[[255, 0, 0]]], format="png")
