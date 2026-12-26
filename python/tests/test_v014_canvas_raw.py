import io

import pytest

from pltrs.figure import Figure
from pltrs.transforms import Bbox


@pytest.mark.parametrize("bbox, height, width", [
    (None, 120, 180),
    (Bbox.from_bounds(0, 0, 2, 1), 60, 120),
    ("tight", 150, 210),
])
def test_raw_writer_gets_the_rgba_buffer(bbox, height, width):
    class Writer(io.BytesIO):
        def write(self, data):
            self.shape = data.shape
            return super().write(data)

    output = Writer()
    fig = Figure(figsize=(3, 2), dpi=60)
    fig.savefig(output, format="rgba", bbox_inches=bbox, pad_inches=0.25)
    assert output.shape == (height, width, 4)
    assert len(output.getvalue()) == height * width * 4


def test_raw_writer_reports_invalid_marker_spacing():
    fig = Figure()
    fig.add_subplot().plot([1, 2], marker="o", markevery=0)
    with pytest.raises(ValueError):
        fig.savefig(io.BytesIO(), format="raw")
