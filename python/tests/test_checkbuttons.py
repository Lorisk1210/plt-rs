"""Check button states follow the current facecolors."""

import numpy as np
import pytest

from pltrs.backends.backend_agg import FigureCanvasAgg
from pltrs.figure import Figure
from pltrs.widgets import CheckButtons


@pytest.fixture
def ax():
    fig = Figure()
    FigureCanvasAgg(fig)
    return fig.subplots()


def test_status_after_toggle_and_clear(ax):
    checks = CheckButtons(ax, ["red", "black"], [True, False],
                          check_props={"color": [(1, 0, 0, 0), "black"]})
    status = checks.get_status()
    assert status[0] is True and status[1] is False
    assert checks.get_checked_labels() == ["red"]
    checks.set_active(0)
    checks.set_active(1)
    assert checks.get_status() == [False, True]
    assert checks.get_checked_labels() == ["black"]
    checks.clear()
    assert checks.get_status() == [False, False]
    assert checks.get_checked_labels() == []


def test_status_after_in_place_changes(ax):
    checks = CheckButtons(ax, ["a", "b"], [False, True])
    assert checks.get_status() == [False, True]
    facecolors = checks._buttons.get_facecolors()
    facecolors[0] = (0, 0.25, 0, 0)
    facecolors[1] = 0
    assert checks.get_status() == [True, False]
    assert checks.get_checked_labels() == ["a"]


def test_empty_status(ax):
    checks = CheckButtons(ax, [])
    assert checks.get_status() == []
    assert checks.get_checked_labels() == []


@pytest.mark.parametrize("value", [-0.1, 1.1, np.inf])
def test_invalid_facecolor(ax, value):
    checks = CheckButtons(ax, ["a", "b"])
    checks._buttons.get_facecolors()[1, 2] = value
    with pytest.raises(ValueError, match="Invalid RGBA argument"):
        checks.get_status()


@pytest.mark.parametrize("facecolors, expected", [
    (np.zeros((2, 3)), [True, True]),  # RGB black is opaque.
    (["red", (0, 0, 0, 0)], [True, False]),
])
def test_other_color_formats(ax, monkeypatch, facecolors, expected):
    checks = CheckButtons(ax, ["a", "b"])
    monkeypatch.setattr(checks._buttons, "get_facecolors", lambda: facecolors)
    assert checks.get_status() == expected
