import io

import pytest
from PIL import Image

from pltrs.figure import Figure


@pytest.mark.parametrize("fmt, options", [("gif", {}), ("png", {"optimize": True})])
def test_pillow_export_draws_the_figure_subclass(fmt, options):
    class RedFigure(Figure):
        def draw(self, renderer):
            self.set_facecolor("red")
            super().draw(renderer)

    output = io.BytesIO()
    fig = RedFigure(figsize=(1, 1), facecolor="blue")
    fig.savefig(output, format=fmt, facecolor="auto", pil_kwargs=options)
    with Image.open(output) as image:
        assert image.convert("RGB").getpixel((5, 5)) == (255, 0, 0)
