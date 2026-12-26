"""Property cycle references respect the color selected by the cycle."""

import numpy as np
from cycler import cycler

from pltrs import rc_context
from pltrs.colors import ListedColormap, to_rgba, to_rgba_array


def test_cycle_none_stays_transparent_with_explicit_alpha():
    with rc_context({"axes.prop_cycle": cycler(color=["red", "none"])}):
        cmap = ListedColormap(["red", "blue"]).with_extremes(bad=("C1", 0.5))
        assert cmap(np.nan) == (0, 0, 0, 0)
        np.testing.assert_array_equal(to_rgba_array("C3", [0.5, 1.0]),
                                      np.zeros((2, 4)))
    with rc_context({"axes.prop_cycle": cycler(color=["red", "blue"])}):
        assert to_rgba("C1", alpha=0.5) == (0, 0, 1, 0.5)


def test_cycle_index_can_exceed_native_integer_range():
    with rc_context({"axes.prop_cycle": cycler(color=["red", "blue", "cyan"])}):
        name = f"C{2**64}"
        assert to_rgba(name) == to_rgba("blue")
        np.testing.assert_array_equal(to_rgba_array([name, "C2"]),
                                      to_rgba_array(["blue", "cyan"]))
