"""Edits to LinearLocator presets apply to the next tick calculation."""

import numpy as np

from pltrs.figure import Figure
from pltrs.ticker import LinearLocator


def test_linear_locator_follows_preset_edits():
    fig = Figure()
    ax = fig.subplots()
    ax.set_xlim(0, 1)
    presets = {(0, 1): [.2, .8]}
    locator = LinearLocator(3, presets=presets)
    ax.xaxis.set_major_locator(locator)
    fig.draw_without_rendering()

    presets[0, 1][0] = .3
    np.testing.assert_array_equal(ax.get_xticks(), [.3, .8])
    presets[0, 1] = [.4, .6, .9]
    fig.draw_without_rendering()
    np.testing.assert_array_equal([tick.get_loc() for tick in ax.xaxis.get_major_ticks()],
                                  [.4, .6, .9])
    presets.clear()
    np.testing.assert_array_equal(ax.get_xticks(), [0., .5, 1.])


def test_linear_locator_accepts_new_presets_after_installation():
    fig = Figure()
    ax = fig.subplots()
    locator = LinearLocator(3)
    ax.xaxis.set_major_locator(locator)
    fig.draw_without_rendering()
    locator.presets[0, 1] = [.25, .75]
    np.testing.assert_array_equal(ax.get_xticks(), [.25, .75])
