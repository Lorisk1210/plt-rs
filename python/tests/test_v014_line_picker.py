from types import SimpleNamespace

import pytest

from pltrs.lines import Line2D


@pytest.mark.parametrize("picker", [True, False])
def test_boolean_picker_keeps_the_constructor_radius(picker):
    line = Line2D([0], [0], picker=picker, pickradius=9)
    assert line.get_picker() is picker
    assert line.get_pickradius() == 9
    assert line.contains(SimpleNamespace(x=7, y=0))[0]


def test_numeric_picker_overrides_the_constructor_radius():
    line = Line2D([0], [0], picker=3, pickradius=9)
    assert line.get_pickradius() == 3
    assert not line.contains(SimpleNamespace(x=7, y=0))[0]
