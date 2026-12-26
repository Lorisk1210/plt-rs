import pytest

from pltrs.markers import MarkerStyle
from pltrs.path import Path


@pytest.mark.parametrize("marker, unit", [
    ("o", Path.unit_circle()),
    ("D", Path.unit_rectangle()),
    ("h", Path.unit_regular_polygon(6)),
    ((5, 1), Path.unit_regular_star(5)),
])
def test_markers_share_readonly_unit_paths(marker, unit):
    path = MarkerStyle(marker).get_path()
    assert path is unit
    assert path.readonly
    assert not path.vertices.flags.writeable


@pytest.mark.parametrize("marker", ["s", "p", "*", "8"])
def test_half_filled_markers_have_independent_paths(marker):
    first = MarkerStyle(marker, fillstyle="left")
    second = MarkerStyle(marker, fillstyle="left")
    assert first.get_path() is not second.get_path()
    assert first.get_alt_path() is not second.get_alt_path()


def test_half_filled_circle_uses_one_readonly_path():
    circle = MarkerStyle("o", fillstyle="left")
    assert circle.get_path() is circle.get_alt_path() is Path.unit_circle_righthalf()
