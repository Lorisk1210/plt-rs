import numpy as np
import pytest

from pltrs.artist import Artist
from pltrs.figure import Figure
from pltrs.transforms import Bbox


@pytest.mark.parametrize("subfigure", [False, True])
def test_extra_artist_gets_the_figure_renderer(subfigure):
    class Extra(Artist):
        def get_tightbbox(self, renderer):
            return Bbox.from_bounds(0, 0, renderer.dpi, 2 * renderer.dpi)

    fig = Figure(dpi=80)
    parent = fig.subfigures() if subfigure else fig
    box = parent.get_tightbbox(bbox_extra_artists=[Extra()])
    expected = (0, 0, 80, 160) if subfigure else (0, 0, 1, 2)
    np.testing.assert_allclose(box.bounds, expected)
