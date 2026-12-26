"""Image cursor lookups use the displayed extent, transform and array."""

from types import SimpleNamespace

import pytest

from pltrs.figure import Figure
from pltrs.image import AxesImage
from pltrs.transforms import Affine2D


class ShiftedExtent(AxesImage):
    def get_extent(self):
        return 1, 3, 0, 2


class ShiftedTransform(AxesImage):
    def get_transform(self):
        return Affine2D().translate(1, 0) + self.axes.transData


class FirstColumn(AxesImage):
    def get_array(self):
        return super().get_array()[:, :1]


@pytest.mark.parametrize("cls", [ShiftedExtent, ShiftedTransform, FirstColumn])
def test_cursor_reads_the_displayed_pixel(cls):
    ax = Figure().subplots()
    ax.set(xlim=(0, 4), ylim=(0, 2))
    image = cls(ax, extent=(0, 2, 0, 2), origin="lower")
    image.set_data([[1, 2], [3, 4]])
    ax.add_image(image)
    x, y = ax.transData.transform((1.5, 0.5))
    assert image.get_cursor_data(SimpleNamespace(x=x, y=y)) == 1
    x, y = ax.transData.transform((3.5, 0.5))
    assert image.get_cursor_data(SimpleNamespace(x=x, y=y)) is None


def test_cursor_before_adding_image_to_axes():
    image = AxesImage(Figure().subplots(), extent=(0, 2, 0, 2), origin="upper")
    image.set_data([[1, 2], [3, 4]])
    assert image.get_cursor_data(SimpleNamespace(x=0.5, y=0.5)) == 3
