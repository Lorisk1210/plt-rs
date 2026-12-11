"""
The values of the look for what matplotlib fixes in its code.

matplotlib has some colors in its code and in its signatures, for example
the black of quiver arrows and the gray of buttons. pltrs (Rust) reads
them from the pltrs-only rcParams (``pltrs.*``), and the modern looks set
these. The defaults of these rcParams are the matplotlib values. This
module gives pltrs (Python) the same values.
"""

from ._native import rcsetup as _rcsetup

#: The defaults of the pltrs-only rcParams read so far, by name.
_defaults = {}


class Fixed(str):
    """
    A default of a matplotlib signature that the look can replace.

    It is equal to the matplotlib default and has the same repr, so the
    signature is the matplotlib signature. `chosen` tells it from an equal
    value that a program gave.
    """

    def __new__(cls, value, param):
        fixed = super().__new__(cls, value)
        fixed.param = param
        return fixed


def _default(param):
    """Return the default of the rcParam *param*."""
    try:
        return _defaults[param]
    except KeyError:
        default = _defaults[param] = _rcsetup.get(_rcsetup.defaults(), param)
        return default


def color(param, fixed):
    """
    Return the color of the rcParam *param*, or *fixed* at its default.

    *fixed* is the color in the matplotlib code, and the default of
    *param* is the same color. If *param* has its default, the caller
    thus gets the matplotlib value as matplotlib writes it.
    """
    chosen = _rcsetup.get(None, param)
    return fixed if chosen == _default(param) else chosen


def chosen(value):
    """Return *value*, or the color of the look if it is a `Fixed` default."""
    if type(value) is Fixed:
        return color(value.param, str(value))
    return value


def frame(ax):
    """Show all four spines of the widget Axes *ax* if the look frames widgets."""
    if _rcsetup.get(None, "pltrs.widgets.frame"):
        ax.spines[:].set_visible(True)
