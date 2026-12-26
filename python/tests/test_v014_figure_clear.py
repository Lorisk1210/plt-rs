import pytest

from pltrs.figure import Figure
from pltrs.image import FigureImage
from pltrs.lines import Line2D
from pltrs.patches import Rectangle


@pytest.mark.parametrize("subfigure", [False, True])
def test_clear_replaces_artist_lists(subfigure):
    root = Figure()
    fig = root.subfigures() if subfigure else root
    fig.suppressComposite = True
    fig.lines.append(Line2D([0, 1], [1, 0]))
    fig.patches.append(Rectangle((0, 0), 1, 1))
    fig.images.append(FigureImage(fig))
    texts = fig.texts
    note = fig.text(.5, .5, "old")
    lines = fig.lines

    fig.clear()

    assert fig.get_children() == [fig.patch]
    assert fig.suppressComposite is None
    assert texts == [note]
    assert len(lines) == 1
    lines.append(Line2D([0, 1], [0, 1]))
    assert fig.get_children() == [fig.patch]
    fig.text(0, 0, "new")
    assert texts == [note]
