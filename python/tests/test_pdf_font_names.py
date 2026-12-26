"""The names a PDF gives to the font subsets a program asks for."""

import io

import numpy as np
import pytest

from pltrs import font_manager
from pltrs.backends.backend_pdf import PdfFile, RendererPdf
from pltrs.font_manager import FontProperties


@pytest.mark.parametrize("flag", [bool, np.bool_])
def test_flags_name_the_subsets_zero_and_one(flag):
    pdf = PdfFile(io.BytesIO())
    pdf.newPage(1, 1)
    renderer = RendererPdf(pdf, 72, 1, 1)
    prop = FontProperties(family="DejaVu Sans")
    # The Greek letter goes to the second subset of the font.
    renderer.draw_text(renderer.new_gc(), 0, 0, "A\N{GREEK SMALL LETTER PI}", prop, 0)
    path = font_manager.findfont(prop)
    names = [pdf.fontName(path, subset) for subset in (0, 1)]
    assert names[0] != names[1]
    assert [pdf.fontName(path, flag(subset)) for subset in (0, 1)] == names
    renderer.finalize()
    pdf.finalize()
    pdf.close()
