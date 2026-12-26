"""The numbers of a property cycle that rc text has no literal for."""

import math

import numpy as np
import pytest

import pltrs as mpl
import pltrs.pyplot as plt
from cycler import cycler

from test_smoke import close_figures  # noqa: F401 (autouse: rcdefaults)


@pytest.mark.parametrize("color", [(np.nan, 0, 0), np.array([0, np.nan, 1])])
def test_a_cycle_takes_a_color_with_nan(color):
    fig, ax = plt.subplots()
    ax.set_prop_cycle(color=[color, "r"])
    first, second = ax.plot(np.ones((2, 2)))
    np.testing.assert_array_equal(first.get_color(), color)
    assert second.get_color() == "r"
    fig.canvas.draw()


@pytest.mark.parametrize("width", [math.nan, math.inf, -math.inf])
def test_the_parameter_takes_a_width_that_is_not_finite(width):
    mpl.rcParams["axes.prop_cycle"] = cycler(linewidth=[width, 2])
    _, ax = plt.subplots()
    np.testing.assert_array_equal(
        [line.get_linewidth() for line in ax.plot(np.ones((2, 2)))], [width, 2])


def test_a_text_with_nan_stays_invalid():
    with pytest.raises(ValueError, match="axes.prop_cycle"):
        mpl.rcParams["axes.prop_cycle"] = "cycler(color=[(nan, 0, 0)])"
