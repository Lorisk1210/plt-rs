"""
Classes for the ticks and x- and y-axis (matplotlib's ``axis``).

pltrs (Rust) keeps every axis of an axes, ticks and tick helpers
included, and draws it. An `Axis` reaches its pltrs (Rust) axis through
its axes and its name: its locators and formatters are matplotlib's
objects kept by `._tick_helpers`, and its ticks, label and offset text are
artists mirroring what pltrs (Rust) draws (`._axis_artists`).
"""

import datetime
import functools
import itertools
import numbers
import types
import warnings

import numpy as np

from . import (
    _api, _artist_clipping, _artist_effects, _axis_artists, _docstring, _lazy_imports,
    _program_classes, _python_drawing, _tick_helpers, _unusable, _values, cbook, scale as mscale,
    units as munits)
from ._axis_artists import AxisLabel, OffsetText, Tick, XTick, YTick
from ._drawn_with import DrawnWith
from ._native import artist as _artist, axes as _axes, axis as _axis, axes_base as _axes_base
from ._native import scale as _native_scale
from .artist import Artist, allow_rasterization
from .text import _measured_by_given

_empty_conversions = _lazy_imports.module(globals(), "._empty_conversions")
_held_axis = _lazy_imports.module(globals(), "._held_axis")
_sharing = _lazy_imports.module(globals(), ".axes._sharing")
_numpy_values = _lazy_imports.module(globals(), "._numpy_values")
_unit_values = _lazy_imports.module(globals(), "._unit_values")

#: The number of segments of a gridline curved by its projection (polar
#: axes' circles), as matplotlib interpolates them.
GRIDLINE_INTERPOLATION_STEPS = 180

#: The most tick objects an axis makes of a level: asked for more, it
#: refuses, where matplotlib makes ticks until memory runs out.
_MAX_TICK_OBJECTS = 100_000

# The Line2D properties gridlines take as ``grid_<name>`` tick parameters.
_gridline_param_names = [
    'grid_' + name for name in (
        "agg_filter", "alpha", "animated", "antialiased", "clip_box",
        "clip_on", "clip_path", "color", "dash_capstyle", "dash_joinstyle",
        "dashes", "data", "drawstyle", "figure", "fillstyle", "gapcolor",
        "gid", "in_layout", "label", "linestyle", "linewidth", "marker",
        "markeredgecolor", "markeredgewidth", "markerfacecolor",
        "markerfacecoloralt", "markersize", "markevery", "mouseover",
        "path_effects", "picker", "pickradius", "rasterized", "sketch_params",
        "snap", "solid_capstyle", "solid_joinstyle", "transform", "url",
        "visible", "xdata", "ydata", "zorder",
        "aa", "c", "ds", "ls", "lw", "mec", "mew", "mfc", "mfcalt", "ms")]


def _typed_locs(locator, locs, minor, view):
    """The tick locations *locs* pltrs (Rust) computed with *locator* over
    the view limits *view*, as matplotlib's locator gives them: a
    `.FixedLocator` placing all its locations gives its array (the minor
    ones on major ticks left out, or every *nbins*-th, in its dtype), a
    categorical one the list
    of the category numbers, a radial one of a full circle the list of its
    ticks, a symlog major one of a view in its linear range the sorted list
    of ``{vmin, 0, vmax}`` (a minor one the array of them left once those on
    major ticks are out), a null major one an empty list."""
    from . import ticker as mticker
    from .category import StrCategoryLocator
    from .projections.polar import RadialLocator
    if isinstance(locator, RadialLocator) and locator._keeps_off_origin():
        return list(np.asarray(locs))
    if isinstance(locator, mticker.NullLocator) and not minor:
        return []
    if isinstance(locator, mticker.SymmetricalLogLocator) and not minor:
        vmin, vmax = sorted(map(np.float64, view))
        if -locator._linthresh <= vmin < vmax <= locator._linthresh:
            return sorted({vmin, 0, vmax})
    if isinstance(locator, StrCategoryLocator) and not minor:
        values = list(locator._units.values())
        return values if np.array_equal(np.asarray(values, float), locs) else locs
    if type(locator) is mticker.FixedLocator and not minor and locator.nbins is not None:
        return locator()
    if (isinstance(locator, mticker.FixedLocator)
            and np.issubdtype(locator._locs.dtype, np.number)):
        given = locator._locs
        if (not minor and locator.nbins is None
                and np.array_equal(given.astype(float), locs)):
            return given
        if np.isin(locs, given.astype(float)).all():
            return np.asarray(locs).astype(given.dtype)
    return locs


def _native_scale_of(scale):
    """The name and options of pltrs (Rust)'s scale matching the scale
    object *scale*, None for a scale of the program's."""
    kind = type(scale)
    if kind is mscale.LinearScale:
        return "linear", {}
    if kind is mscale.LogScale:
        nonpositive = "clip" if scale._transform._clip else "mask"
        return "log", {"base": scale.base, "subs": _floats(scale.subs),
                       "nonpositive": nonpositive}
    if kind is mscale.SymmetricalLogScale:
        transform = scale._transform
        return "symlog", {"base": transform.base,
                          "linthresh": transform.linthresh,
                          "linscale": transform.linscale,
                          "subs": _floats(scale.subs)}
    if kind is mscale.LogitScale:
        return "logit", {"nonpositive": scale._transform._nonpositive,
                         "one_half": scale._one_half,
                         "use_overline": scale._use_overline}
    if kind is mscale.AsinhScale:
        return "asinh", {"linear_width": scale.linear_width,
                         "base": scale._base, "subs": _floats(scale._subs)}
    if kind is mscale.FuncScale:
        transform = scale._transform
        return "function", {"functions": _array_functions(transform)}
    if kind is mscale.FuncScaleLog:
        return "functionlog", {"functions": _array_functions(scale._transform._a),
                               "base": scale.base}
    return None


def _native_converter_kind(converter):
    """The kind of pltrs (Rust)'s converter *converter* is: dates with
    ``"auto"`` or ``"concise"`` ticks, ``"category"`` names, or None for a
    converter of the program's."""
    from . import category, dates
    if isinstance(converter, dates.ConciseDateConverter):
        return "concise"
    if isinstance(converter, dates.DateConverter):
        return "auto"
    if isinstance(converter, category.StrCategoryConverter):
        return "category"
    return None


def _is_native_converter(converter):
    """Whether pltrs (Rust) converts what *converter* converts (dates, as
    :rc:`date.converter` says, and category names), which None, no
    converter, stands for too. Another date converter (a
    `.ConciseDateConverter` a program registered) converts as any
    converter of the program's, and so does a subclass of the category
    converter (pandas' of UUIDs converts them to bytes first)."""
    from . import category, dates
    if type(converter) is dates.DateConverter:
        return converter._interval_multiples
    return converter is None or type(converter) in (
        dates._SwitchableDateConverter, category.StrCategoryConverter)


def _warn_if_incompatible(current, converter):
    """matplotlib's warning for an axis whose converter *current* gives way
    to *converter*, of an unrelated class."""
    if (current is not None and not isinstance(converter, type(current))
            and not isinstance(current, type(converter))):
        _api.warn_external(
            "This axis already has a converter set and "
            "is updating to a potentially incompatible converter"
        )


def _check_native_units(converter, units):
    """Fail as matplotlib's category and date converters fail to give the
    axis info of *units* they cannot take (`Axis._update_axisinfo`), where
    pltrs (Rust) gives the axis its tick helpers: a category converter
    takes category data only, a date converter a time zone."""
    from . import category
    if isinstance(converter, category.StrCategoryConverter):
        category.StrCategoryConverter._validate_unit(units)
    elif converter is not None:
        from .dates import _get_tzinfo
        _get_tzinfo(units)


def _keeps_limit_types(locator):
    """Whether the limits an axis sets keep the types they were given in
    under *locator*: matplotlib's date, log and logit locators make them
    nonsingular without making them floats, as the others do, and so does
    a polar axis' radial locator around one of them."""
    from . import dates, ticker
    from .projections.polar import RadialLocator
    if isinstance(locator, RadialLocator):
        locator = locator.base
    return isinstance(locator, (dates.DateLocator, ticker.LogLocator,
                                ticker.LogitLocator))


def _converted_limit(axis, value):
    """The limit *value* of *axis* as matplotlib keeps it: a plain number
    as it is, a value in units converted (a numpy scalar)."""
    if munits._is_natively_supported(value):
        return value
    converted = axis.convert_units(value)
    if isinstance(converted, np.ndarray):
        # A converter's array of one (matplotlib's
        # ``_validate_converted_limits`` squeezes it).
        converted = converted.squeeze()
    return np.asarray(converted)[()] if np.ndim(converted) == 0 else converted


def _refuse_unfloatable_limits(axis, v0, v1):
    """Fail where matplotlib's ``Axis._set_lim`` fails on the limits *v0*,
    *v1* (as converted) when they are no plain numbers, such as a
    ``timedelta64`` on an axis without units, which numpy would cast to a
    float: it compares them, then has its major locator's ``nonsingular``
    take them (``float()`` of each)."""
    if all(np.asarray(v).dtype.kind in "biuf" for v in (v0, v1)):
        return
    bool(v0 > v1)
    axis.get_major_locator().nonsingular(v0, v1)


def _set_native_zone(axis, tz):
    """Have pltrs (Rust) take the zone *tz* as the unit of *axis* (a date
    axis then ticks in it)."""
    from ._date_locators import _native_tz
    _axis.set_date_unit(*axis._args(), _native_tz(tz))


def _first_value(data):
    """The first finite value of *data* as a list of one, or *data* itself
    when it is an empty array (whose type says what it holds)."""
    data = cbook._unpack_to_numpy(data)
    if not np.iterable(data):
        return [data]
    if isinstance(data, np.ndarray):
        if not data.size:
            return data
        data = data.ravel()
    return [cbook._safe_first_finite(data)]


def _floats(values):
    """*values* as a list of floats, None staying None."""
    return None if values is None else [float(v) for v in np.ravel(values)]


def _array_functions(transform):
    """The forward and inverse functions of a `.scale.FuncTransform`, which
    pltrs (Rust) calls with arrays, as matplotlib's transform does."""
    return (transform._forward, transform._inverse)


def _interval_method(kind):
    """
    Name the decorated interval method as matplotlib's
    ``_make_getset_interval`` names the *kind* (``'getter'`` or
    ``'setter'``) it makes, which Python's errors for a wrong call give
    (``... setter() missing 1 required positional argument: 'vmax'``).
    """
    def name(method):
        method.__qualname__ = f"_make_getset_interval.<locals>.{kind}"
        method.__module__ = __name__
        return method
    return name


def _category_names(x):
    """Whether *x* holds category names only (strings or bytes), as
    matplotlib's category converter takes them."""
    return all(isinstance(value, (str, bytes))
               for value in np.atleast_1d(np.array(x, dtype=object)).ravel())


def _interval_ends(getter, vmin, vmax, ignore):
    """
    The ends ``(vmin, vmax, True)`` an interval setter hands pltrs (Rust):
    numbers as they are (pltrs (Rust) widens the interval *getter* gives,
    unless *ignore*); any other value as matplotlib's setter widens it with
    Python's ``min`` and ``max`` and assigns it into its box, raising what
    those comparisons and numpy's assignment raise.
    """
    if all(isinstance(end, numbers.Real) for end in (vmin, vmax)):
        return float(vmin), float(vmax), bool(ignore)
    if not ignore:
        oldmin, oldmax = getter()
        if oldmin < oldmax:
            vmin, vmax = min(vmin, vmax, oldmin), max(vmin, vmax, oldmax)
        else:
            vmin, vmax = max(vmin, vmax, oldmin), min(vmin, vmax, oldmax)
    return _numpy_values.element(vmin), _numpy_values.element(vmax), True


#: What matplotlib's ticks draw when no parameter says (``Tick.__init__``):
#: the first side's mark and label, the second side's mark.
_TICK_DEFAULTS = {'tick1On': True, 'tick2On': True, 'label1On': True,
                  'label2On': False}


#: What an axis has alike whether pltrs (Rust) holds it or not, which
#: `_serving_held` leaves alone: its Axes and figure, and how its
#: staleness follows its Axes' draws.
_COMMON_TO_HELD = frozenset([
    "axes", "_drawer", "_drawn_by_drawer", "__str__",
    "_readies_before_measured", "_before_measured"])


def _names_native_axis(axis_class, axes):
    """Whether an axis of *axis_class* made for *axes* is one pltrs (Rust)
    holds for it: named as one of its native axes (what is no Axes takes
    the names of a 2-D one, and fails as before)."""
    return axis_class.axis_name in getattr(axes, "_native_axis_names", ("x", "y"))


def _held_call(axis, name, native, args, kwargs, unwrap=False):
    """
    Call the method *name* for the held *axis*: matplotlib's function of
    that name (`._held_axis`), else what the classes after `Axis` have
    (`.Artist`'s, for the artist properties the package's axis classes
    keep in the native axis), else *native*, a helper of the package's
    own. *unwrap* takes matplotlib's ``draw`` without its rasterization
    wrapper, which the caller applies.
    """
    held = _held_axis.function(axis, name)
    if held is not None:
        return (held.__wrapped__ if unwrap else held)(axis, *args, **kwargs)
    inherited = getattr(super(Axis, axis), name, None)
    if inherited is not None:
        return inherited(*args, **kwargs)
    return native(axis, *args, **kwargs)


def _method_serving_held(name, native):
    """The method *name* of an axis class of the package, *native* for the
    axes pltrs (Rust) holds, matplotlib's own for a held axis."""
    if getattr(native, "_supports_rasterization", False):
        # The dispatch goes inside the rasterization wrapper, which the
        # painter of a held axis takes off (`._python_drawing`).
        unwrapped = native.__wrapped__

        @functools.wraps(unwrapped)
        def draw(self, *args, **kwargs):
            if self._held:
                return _held_call(self, name, unwrapped, args, kwargs, unwrap=True)
            return unwrapped(self, *args, **kwargs)
        return allow_rasterization(draw)

    if name == "__init__":
        @functools.wraps(native)
        def __init__(self, *args, **kwargs):
            axes = args[0] if args else kwargs.get("axes")
            if self._held or not _names_native_axis(type(self), axes):
                # Marked before anything else runs, a class of the
                # program's reaching here through its ``super()`` calls.
                self.__dict__["_held"] = True
                return _held_call(self, name, native, args, kwargs)
            return native(self, *args, **kwargs)
        return __init__

    @functools.wraps(native)
    def method(self, *args, **kwargs):
        if self._held:
            return _held_call(self, name, native, args, kwargs)
        return native(self, *args, **kwargs)
    # (What reads a setter's parameters looks through to *native*.)
    method._serves_held = True
    return method


def _attribute_serving_held(name, native):
    """The property *name* of an axis class of the package: *native* for
    the axes pltrs (Rust) holds, an attribute of the axis as matplotlib's
    is for a held one."""
    def refuse(self, action):
        raise AttributeError(
            f"property {name!r} of {type(self).__name__!r} object has no {action}")

    def fget(self):
        if self._held:
            return _held_axis.read(self, name)
        return native.fget(self)

    def fset(self, value):
        if self._held:
            _held_axis.write(self, name, value)
        elif native.fset is None:
            refuse(self, "setter")
        else:
            native.fset(self, value)

    def fdel(self):
        if self._held:
            _held_axis.delete(self, name)
        elif native.fdel is None:
            refuse(self, "deleter")
        else:
            native.fdel(self)

    for accessor, original in ((fget, native.fget), (fset, native.fset),
                               (fdel, native.fdel)):
        if original is not None:
            functools.update_wrapper(accessor, original)
    # A property the package's class can set is one of matplotlib's too
    # (``isDefault_majloc``), with its accessors; one it can only read
    # stands for a plain attribute of matplotlib's axis (``label``,
    # ``majorTicks``), which a held axis assigns and deletes.
    if native.fset is not None and native.fdel is None:
        fdel = None
    return property(fget, fset, fdel, native.__doc__)


def _serving_held(cls):
    """
    Have the methods and properties the axis class *cls* defines serve the
    axes pltrs (Rust) does not hold too (see `._held_axis`): each is
    pltrs' own for a native axis and matplotlib's for a held one, so that
    a class of the program's deriving from *cls* reaches matplotlib's
    through its own methods and its ``super()`` calls.
    """
    for name, member in list(vars(cls).items()):
        if name in _COMMON_TO_HELD:
            continue
        if isinstance(member, types.FunctionType):
            setattr(cls, name, _method_serving_held(name, member))
        elif type(member) is property:
            # (Not the deprecated attributes, properties of a class of their
            # own that warn as they are read.)
            setattr(cls, name, _attribute_serving_held(name, member))
    return cls


class Ticker:
    """
    A container for the objects defining tick position and format.

    Attributes
    ----------
    locator : `~matplotlib.ticker.Locator` subclass
        Determines the positions of the ticks.
    formatter : `~matplotlib.ticker.Formatter` subclass
        Determines the format of the tick labels.
    """
    # The tickers of an `Axis` stand for the locator and the formatter of one
    # of its tick levels, which pltrs (Rust) keeps; a ticker made alone
    # (``Ticker()``, as seaborn's scales make them) holds its own.

    def __init__(self):
        self._axis = None
        self._minor = False
        self._own = {"locator": None, "formatter": None}

    @classmethod
    def _of_axis(cls, axis, minor):
        """The ticker of the major (or *minor*) ticks of *axis*."""
        ticker = cls()
        ticker._axis = axis
        ticker._minor = minor
        return ticker

    def _replace(self, kind, helper):
        """Put *helper* in place of the current helper of its kind."""
        if self._axis is None:
            self._own[kind] = helper
            return
        _, token = _axis.helper(self._axis.axes._native, self._axis.axis_name,
                                kind, self._minor)
        _tick_helpers._install(self._axis, kind, self._minor, helper, token)

    def _current(self, kind):
        """The helper of *kind* in use."""
        if self._axis is None:
            return self._own[kind]
        return _tick_helpers.get(self._axis, kind, self._minor)

    @property
    def locator(self):
        return self._current("locator")

    @locator.setter
    def locator(self, locator):
        from .ticker import Locator
        if not isinstance(locator, Locator):
            raise TypeError('locator must be a subclass of '
                            'matplotlib.ticker.Locator')
        self._replace("locator", locator)

    @property
    def formatter(self):
        return self._current("formatter")

    @formatter.setter
    def formatter(self, formatter):
        from .ticker import Formatter
        if not isinstance(formatter, Formatter):
            raise TypeError('formatter must be a subclass of '
                            'matplotlib.ticker.Formatter')
        self._replace("formatter", formatter)


@_serving_held
class Axis(DrawnWith, Artist):
    """
    Base class for `.XAxis` and `.YAxis`.

    Attributes
    ----------
    isDefault_label : bool

    axes : `~matplotlib.axes.Axes`
        The `~.axes.Axes` to which the Axis belongs.
    major : `~matplotlib.axis.Ticker`
        Determines the major tick positions and their label format.
    minor : `~matplotlib.axis.Ticker`
        Determines the minor tick positions and their label format.
    callbacks : `~matplotlib.cbook.CallbackRegistry`

    label : `~matplotlib.text.Text`
        The axis label.
    labelpad : float
        The distance between the axis label and the tick labels.
        Defaults to :rc:`axes.labelpad`.
    offsetText : `~matplotlib.text.Text`
        A `.Text` object containing the data offset of the ticks (if any).
    pickradius : float
        The acceptance radius for containment tests. See also `.Axis.contains`.
    majorTicks : list of `.Tick`
        The major ticks.

        .. warning::

            Ticks are not guaranteed to be persistent. Various operations
            can create, delete and modify the Tick instances. There is an
            imminent risk that changes to individual ticks will not
            survive if you work on the figure further (including also
            panning/zooming on a displayed figure).

            Working on the individual ticks is a method of last resort.
            Use `.set_tick_params` instead if possible.

    minorTicks : list of `.Tick`
        The minor ticks.
    """

    def set_clip_path(self, path, transform=None):
        # docstring inherited: matplotlib's override has none.
        super().set_clip_path(path, transform)

    OFFSETTEXTPAD = 3
    axis_name = None
    #: Whether the axis is an axis of polar axes, which matplotlib names
    #: ``'theta'`` and ``'radius'`` (pltrs names it by its place, ``'x'``
    #: or ``'y'``).
    _polar_axis = False
    #: Whether the axis is being ticked with the program's helpers (see
    #: `._tick_updates`).
    _ticking = False
    #: Whether the axis is held: matplotlib's own, in Python, since pltrs
    #: (Rust) holds no axis of its name for its Axes (see `._held_axis`).
    _held = False
    _tick_class = None
    #: Whether pltrs (Rust) converts the values in units plotted along the
    #: axis itself, so that they pass as they are (the axes of 3-D axes).
    _native_units = False

    converter = _api.deprecate_privatize_attribute(
                    "3.10",
                    alternative="get_converter and set_converter methods"
                )

    @property
    def _converter(self):
        # matplotlib's attribute, which its ``converter`` reads: the axis'
        # converter, the one pltrs (Rust) applies (dates, categories) when
        # the program gave none (``_given_converter``).
        return self.get_converter()

    @_converter.setter
    def _converter(self, converter):
        self._given_converter = converter
        # None leaves the axis without one (for its getters), until the
        # axis takes one again (a conversion, an update of its units).
        self._converter_cleared = converter is None

    def __str__(self):
        return "{}({},{})".format(
            type(self).__name__, *self.axes.transAxes.transform((0, 0)))

    def _take_shared_tickers(self):
        """Hold the tickers of the axis this one shares, as matplotlib's
        ``sharex`` (``sharey``, ``sharez``) hands them over: those of the
        first Axes of the chain of Axes sharing it, so that every Axes of
        the chain holds the same `Ticker` objects."""
        if self.axis_name is None:
            return
        root, seen = self.axes, {id(self.axes)}
        # An Axes may share with itself (``subplot_mosaic`` shares the first
        # with the first, as matplotlib's does).
        while ((shared := _sharing.shared_from(root, self.axis_name)) is not None
               and id(shared) not in seen):
            root = shared
            seen.add(id(root))
        if root is not self.axes:
            source = getattr(root, f"{self.axis_name}axis")
            # (Shared natively, the axes tick with the same helpers: nothing
            # to adopt.)
            vars(self).update(major=source.major, minor=source.minor)

    def __init__(self, axes, *, pickradius=15, clear=True):
        """
        Parameters
        ----------
        axes : `~matplotlib.axes.Axes`
            The `~.axes.Axes` to which the created Axis belongs.
        pickradius : float
            The acceptance radius for containment tests. See also
            `.Axis.contains`.
        clear : bool, default: True
            Whether to clear the Axis on creation. This is not required, e.g.,  when
            creating an Axis as part of an Axes, as ``Axes.clear`` will call
            ``Axis.clear``.
            .. versionadded:: 3.8
        """
        # What matplotlib's constructor reads first of *axes*, and checks
        # before it clears the axis.
        axes.get_figure(root=False)
        self.pickradius = pickradius
        if clear and self.axis_name is None and not hasattr(self, "_init"):
            # matplotlib's `clear` starts with ``_init``, which only the
            # axes of a direction define: a base Axis cannot be cleared.
            raise AttributeError(
                f"{type(self).__name__!r} object has no attribute '_init'")
        super().__init__()
        self._axes = axes
        self.major = Ticker._of_axis(self, minor=False)
        self.minor = Ticker._of_axis(self, minor=True)
        self._take_shared_tickers()
        if _program_classes.takes_from_program(type(self), "get_view_interval"):
            # matplotlib's tick updates ask the program's view interval.
            _axis.set_program_view(axes._native, self.axis_name, True)
            from . import _tick_updates
            _tick_updates.install(axes)
        self.callbacks = cbook.CallbackRegistry(signals=["units"])
        #: The description pltrs (Rust) gave of the axis while its tick
        #: helpers tick it (see `._tick_helpers.drawing`).
        self._drawn_info = None
        self._ticks = {False: [], True: []}
        self._ticks_seen = {False: 1, True: 1}
        self._tick_kw = {False: {}, True: {}}
        self._axis_label = AxisLabel(self)
        self._offset_text = OffsetText(self)
        self._units = None
        self._category_units = None
        #: The scale object the axis was last given (see `_scale`).
        self._given_scale = None
        if mscale.scale_factory is not mscale._own_scale_factory:
            # matplotlib's axis makes its scale when made, through the
            # module's `scale_factory`, which the program replaced.
            self._scale  # noqa: B018
        self._given_converter = None
        #: The converter of the program's units pltrs (Rust) converts with
        #: (dates, categories), as the registry found it then.
        self._native_converter = None
        self._converter_is_explicit = False

    @property
    def axes(self):
        """The `~.axes.Axes` the axis belongs to."""
        return self._axes

    def _drawer(self):
        # The Axes draws its axes (see `._drawn_with`).
        return self._axes

    def _readies_before_measured(self):
        # A held axis is measured by its own `get_tightbbox`, which
        # matplotlib's Axes asks once it applied its aspect.
        return self._held

    def _before_measured(self):
        self._axes.apply_aspect()
        return False

    def _decouple(self, removed):
        # docstring inherited; pltrs keeps the axis its Axes, which draws
        # it: the Axes fails to draw where matplotlib's axis without its
        # Axes fails to draw itself (an Axes listing it took it out).
        axes = self._axes
        super()._decouple(removed)
        self._axes = axes
        _unusable.keep(axes, f"{self.axis_name}axis without its Axes", self,
                       type(self)._drawn_without_axes, measured=False)

    def _recouple(self):
        # docstring inherited
        super()._recouple()
        _unusable.drop(self._axes, f"{self.axis_name}axis without its Axes")

    def _drawn_without_axes(self):
        """Fail as matplotlib's draw of the axis fails once it has no Axes:
        a visible axis reads the view interval of its Axes for its ticks."""
        if self.get_visible():
            getattr(None, "viewLim")

    def _label_placed_at(self, pad):
        """Fail as matplotlib's axis fails to place its label at the pad
        *pad*, which is no number, where it draws: it converts it to pixels,
        ``pad * dpi / 72``."""
        if self.get_visible() and self.axes.axison:
            pad * self.figure.dpi / 72

    def _drawn_by_drawer(self):
        # The Axes leaves animated children out of its draws.
        return self.get_visible() and not self.get_animated()

    def set_animated(self, b):
        super().set_animated(b)
        if self.axes.name != "3d":
            # pltrs (Rust) draws the axis with its Axes, which leaves it out
            # while it is animated.
            _axis.set_animated(*self._args(), bool(self.get_animated()))

    def set_agg_filter(self, filter_func):
        super().set_agg_filter(filter_func)
        if self.axes.name != "3d":
            # pltrs (Rust) draws the axis with its Axes, through the filter.
            _axis.set_agg_filter(*self._args(), None if filter_func is None else
                                 _artist_effects.held_filter(self))

    #: The zorder of an axis by the ``axisbelow`` of its Axes (matplotlib's
    #: ``set_axisbelow`` sets it on the axes of the Axes).
    _AXISBELOW_ZORDER = {True: 0.5, "line": 1.5, False: 2.5}

    def get_zorder(self):
        """Return the zorder of the axis: the one set, else the one the
        ``axisbelow`` of its Axes gives it."""
        set_ = self.__dict__.get("_zorder_set")
        if set_ is not None:
            return set_
        return self._AXISBELOW_ZORDER[self.axes.get_axisbelow()]

    @_docstring.copy(Artist.set_zorder)
    def set_zorder(self, level):
        # docstring inherited
        if level is None:
            # The class' z-order (`.Artist`'s: the axis' is a property).
            level = Artist.zorder
        if level != self.get_zorder():
            self._zorder_set = level
            self.pchanged()
            self.stale = True

    zorder = property(get_zorder, set_zorder)

    @axes.setter
    def axes(self, axes):
        # `Artist`'s: an axis is of one Axes.
        Artist.axes.fset(self, axes)

    @property
    def figure(self):
        """The root `.Figure` of the axis' axes."""
        return self.axes.figure

    def _get_figure(self, root):
        """Return the `.Figure` or `.SubFigure` the axis is on."""
        return self.axes.get_figure(root=root)

    def get_clip_box(self):
        """Return the clipbox: that of the Axes' patch for its x and y axes
        unless set (matplotlib's ``Axes.clear`` clips those to it)."""
        if "_clipbox" in self.__dict__ or self.axis_name not in ("x", "y"):
            return super().get_clip_box()
        return _artist_clipping.patch_clip_box(self, self.axes)

    def get_clip_path(self):
        """Return the clip path: that of the Axes' patch for its x and y
        axes unless set, when the patch is no `.Rectangle`."""
        if "_clippath" in self.__dict__ or self.axis_name not in ("x", "y"):
            return super().get_clip_path()
        return _artist_clipping.patch_clip_path(self, self.axes)

    def _args(self):
        """The native axes and the axis name."""
        return self.axes._native, self.axis_name

    def _get_autoscale_on(self):
        """Return whether this Axis is autoscaled."""
        # matplotlib keeps the object it was given (``1``, ``'False'``).
        return _values.given_flag(self, "autoscale_on",
                                  _axes_base.get_autoscale_on(*self._args()))

    def _set_autoscale_on(self, b):
        """
        Set whether this Axis is autoscaled when drawing or by `.Axes.autoscale_view`.

        If b is None, then the value is not changed.

        Parameters
        ----------
        b : bool

        See Also
        --------
        matplotlib.axes.Axes.autoscale
        matplotlib.axes.Axes.set_autoscale_on
        matplotlib.axes.Axes.get_autoscalex_on
        matplotlib.axes.Axes.set_autoscalex_on
        matplotlib.axes.Axes.get_autoscaley_on
        matplotlib.axes.Axes.set_autoscaley_on
        """
        if b is not None:
            _axes_base.set_autoscale_on(*self._args(), bool(b))
            _values.remember(self, "autoscale_on", b)

    # --- Tick helpers --------------------------------------------------------

    def _default(self, minor, kind):
        # matplotlib keeps the object it was given (``1``, ``'False'``).
        return _values.given_flag(self, f"default_{kind}_{minor}",
                                  _axis.is_default_helper(*self._args(), kind, bool(minor)))

    def _set_default(self, minor, kind, value):
        """Count the major or *minor* tick helper *kind* as the scale's own,
        or not (the ``isDefault_*`` setters)."""
        _axis.set_default_helper(*self._args(), kind, bool(minor), bool(value))
        _values.remember(self, f"default_{kind}_{minor}", value)

    @property
    def isDefault_majloc(self):
        return self._default(False, "locator")

    @isDefault_majloc.setter
    def isDefault_majloc(self, value):
        self._set_default(False, "locator", value)

    @property
    def isDefault_majfmt(self):
        return self._default(False, "formatter")

    @isDefault_majfmt.setter
    def isDefault_majfmt(self, value):
        self._set_default(False, "formatter", value)

    @property
    def isDefault_minloc(self):
        return self._default(True, "locator")

    @isDefault_minloc.setter
    def isDefault_minloc(self, value):
        self._set_default(True, "locator", value)

    @property
    def isDefault_minfmt(self):
        return self._default(True, "formatter")

    @isDefault_minfmt.setter
    def isDefault_minfmt(self, value):
        self._set_default(True, "formatter", value)

    @property
    def isDefault_label(self):
        """Whether the label text was never set, so that the unit
        converter's label replaces it."""
        return _axis.is_default_label(*self._args())

    @isDefault_label.setter
    def isDefault_label(self, value):
        # matplotlib's field, which its unit handling reads.
        _axis.set_default_label(*self._args(), bool(value))

    @property
    def label_position(self):
        """The side the label is on (see `get_label_position`)."""
        return self.get_label_position()

    @label_position.setter
    def label_position(self, position):
        self.set_label_position(position)

    def _adopt_ticker(self, ticker, minor):
        """
        Tick with the helpers of *ticker*, which a program assigned to the
        axis as its major (or *minor*) `Ticker`, as matplotlib's axis reads
        its helpers from whatever object that is: the helpers a ticker made
        alone holds (ultraplot detaches an axis from its sharing group so),
        the ticker then standing for the axis' own, or those of another
        axis' ticker.
        """
        if self._held or not isinstance(ticker, Ticker):
            return
        if ticker._axis is None:
            helpers = [(kind, helper) for kind, helper in ticker._own.items()
                       if helper is not None]
            ticker._axis, ticker._minor = self, minor
        else:
            helpers = [(kind, helper) for kind in ("locator", "formatter")
                       if (helper := ticker._current(kind))
                       is not _tick_helpers.get(self, kind, minor)]
        for kind, helper in helpers:
            _tick_helpers.install(self, kind, minor, helper)
        self.stale = True

    def get_major_locator(self):
        """Get the locator of the major ticker."""
        return self.major.locator

    def get_minor_locator(self):
        """Get the locator of the minor ticker."""
        return self.minor.locator

    def get_major_formatter(self):
        """Get the formatter of the major ticker."""
        return self.major.formatter

    def get_minor_formatter(self):
        """Get the formatter of the minor ticker."""
        return self.minor.formatter

    def set_major_formatter(self, formatter):
        """
        Set the formatter of the major ticker.

        In addition to a `~matplotlib.ticker.Formatter` instance,
        this also accepts a ``str`` or function.

        For a ``str`` a `~matplotlib.ticker.StrMethodFormatter` is used.
        The field used for the value must be labeled ``'x'`` and the field used
        for the position must be labeled ``'pos'``.
        See the  `~matplotlib.ticker.StrMethodFormatter` documentation for
        more information.

        For a function, a `~matplotlib.ticker.FuncFormatter` is used.
        The function must take two inputs (a tick value ``x`` and a
        position ``pos``), and return a string containing the corresponding
        tick label.
        See the  `~matplotlib.ticker.FuncFormatter` documentation for
        more information.

        Parameters
        ----------
        formatter : `~matplotlib.ticker.Formatter`, ``str``, or function
        """
        self._set_formatter(formatter, minor=False)

    def set_minor_formatter(self, formatter):
        """
        Set the formatter of the minor ticker.

        In addition to a `~matplotlib.ticker.Formatter` instance,
        this also accepts a ``str`` or function.
        See `.Axis.set_major_formatter` for more information.

        Parameters
        ----------
        formatter : `~matplotlib.ticker.Formatter`, ``str``, or function
        """
        self._set_formatter(formatter, minor=True)

    def _set_formatter(self, formatter, minor):
        from . import ticker as mticker
        if isinstance(formatter, str):
            formatter = mticker.StrMethodFormatter(formatter)
        # Don't allow any other TickHelper to avoid easy-to-make errors,
        # like using a Locator instead of a Formatter.
        elif (callable(formatter) and
              not isinstance(formatter, mticker.TickHelper)):
            formatter = mticker.FuncFormatter(formatter)
        else:
            _api.check_isinstance(mticker.Formatter, formatter=formatter)
        if isinstance(formatter, mticker.FixedFormatter) and len(formatter.seq) > 0:
            locator = self.get_minor_locator() if minor else self.get_major_locator()
            if not (isinstance(locator, mticker.FixedLocator)
                    or isinstance(getattr(locator, 'base', None), mticker.FixedLocator)):
                _api.warn_external('FixedFormatter should only be used together '
                                   'with FixedLocator')
        formatter.set_axis(self)
        _tick_helpers.install(self, "formatter", minor, formatter)
        self.stale = True

    def set_major_locator(self, locator):
        """
        Set the locator of the major ticker.

        Parameters
        ----------
        locator : `~matplotlib.ticker.Locator`
        """
        self._set_locator(locator, minor=False)

    def set_minor_locator(self, locator):
        """
        Set the locator of the minor ticker.

        Parameters
        ----------
        locator : `~matplotlib.ticker.Locator`
        """
        self._set_locator(locator, minor=True)

    def _set_locator(self, locator, minor):
        from . import ticker as mticker
        _api.check_isinstance(mticker.Locator, locator=locator)
        locator.set_axis(self)
        _tick_helpers.install(self, "locator", minor, locator)
        self._locator_changed(minor)

    def _locator_changed(self, minor):
        """Tell the formatter which locator now supplies its ticks."""
        level = self.minor if minor else self.major
        level.formatter._set_locator(level.locator)
        self.stale = True

    def minorticks_on(self):
        """
        Display default minor ticks on the Axis, depending on the scale
        (`~.axis.Axis.get_scale`).

        Scales use specific minor locators:

        - log: `~.LogLocator`
        - symlog: `~.SymmetricalLogLocator`
        - asinh: `~.AsinhLocator`
        - logit: `~.LogitLocator`
        - default: `~.AutoMinorLocator`

        Displaying minor ticks may reduce performance; you may turn them off
        using `minorticks_off()` if drawing speed is a problem.
        """
        _axis.minorticks(*self._args(), True)
        self._locator_changed(True)

    def minorticks_off(self):
        """Remove minor ticks from the Axis."""
        _axis.minorticks(*self._args(), False)
        self._locator_changed(True)

    def get_remove_overlapping_locs(self):
        return _axis.get_remove_overlapping_locs(*self._args())

    def set_remove_overlapping_locs(self, val):
        _axis.set_remove_overlapping_locs(*self._args(), bool(val))

    remove_overlapping_locs = property(
        get_remove_overlapping_locs, set_remove_overlapping_locs,
        doc=('If minor ticker locations that overlap with major '
             'ticker locations should be trimmed.'))

    # --- Intervals -----------------------------------------------------------

    def _drawn_fields(self):
        """The fields of the description pltrs (Rust) is drawing the axis
        with, or None outside a draw."""
        if self._drawn_info is None:
            return None
        return _axis.info_fields(self._drawn_info)

    def _native_info(self):
        """What the axis' tick helpers know of it (an `AxisInfo`)."""
        if self._drawn_info is not None:
            return self._drawn_info
        return _axis.axis_info(*self._args())

    def get_view_interval(self):
        """Return the ``(min, max)`` view limits of this axis."""
        raise NotImplementedError('Derived must override')

    def set_view_interval(self, vmin, vmax, ignore=False):
        """
        Set the axis view limits.  This method is for internal use; Matplotlib
        users should typically use e.g. `~.Axes.set_xlim` or `~.Axes.set_ylim`.

        If *ignore* is False (the default), this method will never reduce the
        preexisting view limits, only expand them if *vmin* or *vmax* are not
        within them.  Moreover, the order of *vmin* and *vmax* does not matter;
        the orientation of the axis will not change.

        If *ignore* is True, the view limits will be set exactly to ``(vmin,
        vmax)`` in that order.
        """
        raise NotImplementedError('Derived must override')

    def get_data_interval(self):
        """Return the ``(min, max)`` data limits of this axis."""
        raise NotImplementedError('Derived must override')

    def set_data_interval(self, vmin, vmax, ignore=False):
        """
        Set the axis data limits.  This method is for internal use.

        If *ignore* is False (the default), this method will never reduce the
        preexisting data limits, only expand them if *vmin* or *vmax* are not
        within them.  Moreover, the order of *vmin* and *vmax* does not matter;
        the orientation of the axis will not change.

        If *ignore* is True, the data limits will be set exactly to ``(vmin,
        vmax)`` in that order.
        """
        raise NotImplementedError('Derived must override')

    def get_tick_space(self):
        """Return the estimated number of ticks that can fit on the axis."""
        # Must be overridden in the subclass
        raise NotImplementedError()

    def get_minpos(self):
        raise NotImplementedError()

    def get_inverted(self):
        """
        Return whether this Axis is oriented in the "inverse" direction.

        The "normal" direction is increasing to the right for the x-axis and to
        the top for the y-axis; the "inverse" direction is increasing to the
        left for the x-axis and to the bottom for the y-axis.
        """
        low, high = self.get_view_interval()
        return high < low

    def set_inverted(self, inverted):
        """
        Set whether this Axis is oriented in the "inverse" direction.

        The "normal" direction is increasing to the right for the x-axis and to
        the top for the y-axis; the "inverse" direction is increasing to the
        left for the x-axis and to the bottom for the y-axis.
        """
        _axis.set_inverted(*self._args(), bool(inverted))

    def _checked_limits(self, v0, v1):
        """
        The view limits *v0*, *v1* as numbers of the axis, warning as
        matplotlib's ``Axis._set_lim`` does about the ones it cannot take
        (non-positive limits on a log axis keep the current ones).
        """
        v0, v1 = (float(np.asarray(self.convert_units(v), dtype=float).squeeze())
                  for v in (v0, v1))
        if not (np.isfinite(v0) and np.isfinite(v1)):
            # Refused before anything else is said about them.
            raise ValueError("Axis limits cannot be NaN or Inf")
        name = self.axis_name
        if self.get_scale() == 'log' and (v0 <= 0 or v1 <= 0):
            old0, old1 = self.get_view_interval()
            if v0 <= 0:
                _api.warn_external(f"Attempt to set non-positive {name}lim on "
                                   f"a log-scaled axis will be ignored.")
                v0 = old0
            if v1 <= 0:
                _api.warn_external(f"Attempt to set non-positive {name}lim on "
                                   f"a log-scaled axis will be ignored.")
                v1 = old1
        if v0 == v1:
            _api.warn_external(
                f"Attempting to set identical low and high {name}lims "
                f"makes transformation singular; automatically expanding.")
        return v0, v1

    def _set_lim(self, v0, v1, *, emit=True, auto):
        """
        Set view limits.

        This method is a helper for the Axes ``set_xlim``, ``set_ylim``, and
        ``set_zlim`` methods.

        Parameters
        ----------
        v0, v1 : float
            The view limits.  (Passing *v0* as a (low, high) pair is not
            supported; normalization must occur in the Axes setters.)
        emit : bool, default: True
            Whether to notify observers of limit change.
        auto : bool or None, default: False
            Whether to turn on autoscaling of the x-axis. True turns on, False
            turns off, None leaves unchanged.
        """
        # Limits given in units set the axis' units first.
        self.axes._process_unit_info([(self.axis_name, (v0, v1))], convert=False)
        # matplotlib sets the limits of 2-D axes through ``viewLim``, which
        # applies the autoscaling pending (of the other axis too) with the
        # rcParams of now; those of 3-D axes have boxes of their own.
        if self.axes.name != "3d":
            self.axes._unstale_viewLim()
        if v0 is None or v1 is None:
            # The view as it is now, autoscaled first.
            old0, old1 = getattr(self.axes, f"get_{self.axis_name}lim")()
            v0 = old0 if v0 is None else v0
            v1 = old1 if v1 is None else v1
        given = [_converted_limit(self, v) for v in (v0, v1)]
        v0, v1 = self._checked_limits(v0, v1)
        _refuse_unfloatable_limits(self, *given)
        limits = _axes.set_lim(self.axes._native, self.axis_name, (v0, v1),
                               None if auto is None else bool(auto), bool(emit))
        self.stale = True
        return self._typed_limits(given, limits)

    def _typed_limits(self, given, limits):
        """The *limits* set from the values *given*, as matplotlib's
        ``_set_lim`` returns them: floats, but through the locators keeping
        their types, the numbers given (after their units), numpy floats
        where the axis changed them."""
        locator = self.get_major_locator()
        if not _keeps_limit_types(locator):
            return limits
        from .dates import DateLocator
        dates = isinstance(locator, DateLocator)
        return tuple(value if np.ndim(value) == 0 and value == limit
                     # A date locator moves a finite limit by days, a float.
                     else type(value + 0.0)(limit)
                     if dates and np.ndim(value) == 0 and np.isfinite(value)
                     else np.float64(limit)
                     for value, limit in zip(given, limits))

    def get_scale(self):
        """Return this Axis' scale (as a str)."""
        return _axes_base.get_scale(*self._args())

    @property
    def _scale(self):
        """The axis' scale as an object of `.scale`: the one it was set
        with, or one with the default options of the scale in use."""
        name = self.get_scale()
        given = self._given_scale
        if given is not None and given.name == name:
            return given
        scale = self.axes._default_axis_scale(self, name)
        if name not in ("function", "functionlog"):
            # Kept, as matplotlib's axis keeps the scale its clear made:
            # the same object each time, made once through the module's
            # ``scale_factory`` of the moment. (A colorbar's function
            # scale stands for pltrs (Rust)'s map, `_tick_updates`.)
            self._given_scale = scale
        return scale

    @_scale.setter
    def _scale(self, scale):
        # matplotlib's ``_scale`` is the attribute `_set_axes_scale` sets,
        # which programs set themselves (ultraplot's dual and shared
        # axes): the axis has the scale from then on, its tick helpers
        # and their default flags left as they were, and those of the axes
        # sharing it, which pltrs (Rust) gives the scale too. Those come
        # back last: an axis just joined to them takes theirs (ultraplot's
        # panels, then given their tickers as matplotlib's).
        axes = [self, *(axis for axis in self._get_shared_axis() if axis is not self)]
        helpers = [(axis, axis._tick_helpers()) for axis in axes]
        defaults = [(minor, kind, self._default(minor, kind))
                    for minor in (False, True) for kind in ("locator", "formatter")]
        self._given_scale = scale
        self._install_scale(scale)
        for axis, kept in helpers:
            axis._restore_tick_helpers(kept)
        for minor, kind, default in defaults:
            self._set_default(minor, kind, default)

    def _tick_helpers(self):
        """The major and minor locators and formatters, in the order
        `_restore_tick_helpers` takes them."""
        return (self.get_major_locator(), self.get_minor_locator(),
                self.get_major_formatter(), self.get_minor_formatter())

    def _restore_tick_helpers(self, helpers):
        """Give the axis the tick helpers *helpers* (`_tick_helpers`) it
        no longer has: a helper it still has is not set again, which would
        give it to the axes sharing the axis (an axis just joined to them
        holds its own until the program gives it theirs, ultraplot's
        panels)."""
        for setter, helper, current in zip(
                (self.set_major_locator, self.set_minor_locator,
                 self.set_major_formatter, self.set_minor_formatter), helpers,
                self._tick_helpers()):
            if current is not helper:
                setter(helper)

    def _install_scale(self, scale):
        """Have pltrs (Rust) draw the axis with the scale object *scale*;
        return whether it is a scale of the program's, whose transform
        pltrs (Rust) calls."""
        native = _native_scale_of(scale)
        if native is None:
            # pltrs (Rust) maps through it as `scale._program_scale` says,
            # holding it weakly (the figure holds it).
            _native_scale.set_python_scale(
                *self._args(), _program_classes.held(scale, self.axes.get_figure(root=True)))
        else:
            _native_scale.set_scale(*self._args(), *native)
        if native is None or scale.name in ("function", "functionlog"):
            # The scale's transform is the program's: matplotlib's tick
            # updates call it.
            from . import _tick_updates
            _tick_updates.install(self.axes)
        return native is None

    def _set_axes_scale(self, value, **kwargs):
        """
        Set this Axis' scale.

        Parameters
        ----------
        value : str or `.ScaleBase`
            The axis scale type to apply.  Valid string values are the names of scale
            classes ("linear", "log", "function",...).  These may be the names of any
            of the :ref:`built-in scales<builtin_scales>` or of any custom scales
            registered using `matplotlib.scale.register_scale`.

        **kwargs
            If *value* is a string, keywords are passed to the instantiation method of
            the respective class.
        """
        shared = self._get_shared_axis()
        for axis in shared:
            # Given before pltrs (Rust) changes the scale: the transform
            # trees it brings up to date after the change read it. As
            # matplotlib's, each shared axis makes a scale of its own from
            # a name, in the group's order, through the module's
            # ``scale_factory`` of the moment (which proplot and ultraplot
            # replace).
            axis._given_scale = (value if isinstance(value, mscale.ScaleBase)
                                 else mscale.scale_factory(value, axis, **kwargs))
        scale = self._given_scale
        # The scale installs its tick helpers itself, as matplotlib's do;
        # one of the program's may keep the axis' (seaborn's categorical
        # scale keeps the category locator).
        helpers = self._tick_helpers()
        programs = _native_scale_of(scale) is None
        if programs:
            old_default_lims = helpers[0].nonsingular(-np.inf, np.inf)
        if self._install_scale(scale):
            self._restore_tick_helpers(helpers)
            scale.set_default_locators_and_formatters(self)
            _axis.mark_default_helpers(*self._args())
        for axis in shared:
            axis.axes._update_transScale()
        if (programs and self.get_major_locator().nonsingular(-np.inf, np.inf)
                != old_default_lims):
            # As matplotlib's, autoscaled now with the scale's locator's
            # ``nonsingular`` (pltrs (Rust) does so for its own scales).
            self.axes.autoscale_view(
                **{f"scale{k}": k == self.axis_name for k in self.axes._axis_names})

    def get_transform(self):
        """Return the transform used in the Axis' scale"""
        return self._scale.get_transform()

    def limit_range_for_scale(self, vmin, vmax):
        """
        Return the range *vmin*, *vmax*, restricted to the domain supported by the
        current scale.
        """
        return self._scale.limit_range_for_scale(vmin, vmax, self.get_minpos())

    # --- Ticks ---------------------------------------------------------------

    def _tick_objects(self, minor, count):
        """The first *count* (at least one) ticks of a level, synced."""
        # (Compared as matplotlib's ``len(ticks) < numticks`` compares it.)
        if _MAX_TICK_OBJECTS < count:
            raise ValueError(f"{count} ticks are more than an axis can make "
                             f"(at most {_MAX_TICK_OBJECTS})")
        # Ticks past those matplotlib's axis had made: those asked for now,
        # or those a draw made since.
        made = max(count, _axis.ticks_made(*self._args(), minor))
        if made > self._ticks_seen[minor]:
            self._ask_tick_transforms()
        self._ticks_seen[minor] = max(self._ticks_seen[minor], made)
        ticks = self._ticks[minor]
        tick_class = self._tick_class or Tick
        while len(ticks) < max(count, 1):
            ticks.append(tick_class._of_axis(self, not minor, len(ticks)))
        for tick in ticks:
            tick._sync()
        return ticks

    def _ask_tick_transforms(self):
        """Ask the Axes for the transforms a new tick of the axis takes
        (matplotlib's ``Tick.__init__``), which set the positions of the
        spines of its sides first, making the ticks anew."""
        if self.axis_name in ("x", "y"):
            transform = getattr(self.axes, f"get_{self.axis_name}axis_transform")
            for which in ("tick1", "tick2", "grid"):
                transform(which=which)

    def _get_tick(self, major):
        """Return the default tick instance (a new tick of the axis' class
        at 0, outside the ticks the axis draws)."""
        if self._tick_class is None:
            raise NotImplementedError(
                f"The Axis subclass {self.__class__.__name__} must define "
                "_tick_class or reimplement _get_tick()")
        tick_kw = self._major_tick_kw if major else self._minor_tick_kw
        return self._tick_class(self.axes, 0, major=major, **tick_kw)

    @_values.reassignable
    def majorTicks(self):
        """The major ticks made so far, at least one: those of the locations
        the axis placed when drawn and those `get_major_ticks` listed, as
        matplotlib's tick list holds them."""
        return self._tick_list(False)

    @_values.reassignable
    def minorTicks(self):
        """The minor ticks made so far, at least one (see `majorTicks`)."""
        return self._tick_list(True)

    def _tick_list(self, minor):
        """
        The list of the ticks of a level, the axis' own (matplotlib's
        ``majorTicks`` and ``minorTicks``): filled up to the ticks made
        when it is first read and whenever the axis made ticks or was
        drawn since, as matplotlib's tick updates fill its list; in between
        it is as the program left it (a tick popped stays out).
        """
        made = _axis.ticks_made(*self._args(), minor)
        draws = _artist.draw_count(self.axes._native)
        listed = self.__dict__.setdefault("_tick_lists_filled", {})
        if listed.get(minor) != (made, draws):
            ticks = self._tick_objects(minor, made)
            # (Making the first tick of a level counts as one made.)
            listed[minor] = (_axis.ticks_made(*self._args(), minor), draws)
            return ticks
        ticks = self._ticks[minor]
        for tick in ticks:
            tick._sync()
        return ticks

    def get_major_ticks(self, numticks=None):
        r"""
        Return the list of major `.Tick`\s.

        .. warning::

            Ticks are not guaranteed to be persistent. Various operations
            can create, delete and modify the Tick instances. There is an
            imminent risk that changes to individual ticks will not
            survive if you work on the figure further (including also
            panning/zooming on a displayed figure).

            Working on the individual ticks is a method of last resort.
            Use `.set_tick_params` instead if possible.
        """
        if numticks is None:
            numticks = len(self.get_majorticklocs())
        return self._tick_objects(False, numticks)[:numticks]

    def get_minor_ticks(self, numticks=None):
        r"""
        Return the list of minor `.Tick`\s.

        .. warning::

            Ticks are not guaranteed to be persistent. Various operations
            can create, delete and modify the Tick instances. There is an
            imminent risk that changes to individual ticks will not
            survive if you work on the figure further (including also
            panning/zooming on a displayed figure).

            Working on the individual ticks is a method of last resort.
            Use `.set_tick_params` instead if possible.
        """
        if numticks is None:
            numticks = len(self.get_minorticklocs())
        return self._tick_objects(True, numticks)[:numticks]

    def clear(self):
        """
        Clear the axis.

        This resets axis properties to their default values:

        - the label
        - the scale
        - locators, formatters and ticks
        - major and minor grid
        - units
        - registered callbacks
        """
        self._retire_ticks()
        _axis.clear(*self._args())
        # Clear the callback registry for this axis, or it may "leak"
        self.callbacks = cbook.CallbackRegistry(signals=["units"])
        self.reset_ticks()
        self._given_scale = None
        self._forget_units()
        self.stale = True

    def _take_registered_linear(self):
        """
        Give the axis the tick helpers of the scale a program registered as
        ``'linear'`` in place of matplotlib's (ultraplot's), as matplotlib's
        clear sets the axis' scale by that name: an axis sharing another's
        takes the tickers of that one instead. pltrs (Rust) keeps mapping
        the axis linearly. Return whether the axis took them.
        """
        from . import scale as mscale
        from .axes import _sharing
        if _sharing.shared_from(self.axes, self.axis_name) is not None:
            return False
        scale = mscale.scale_factory("linear", self)
        self._given_scale = scale
        scale.set_default_locators_and_formatters(self)
        _axis.mark_default_helpers(*self._args())
        return True

    def _forget_units(self):
        """Forget the converter and units the program's Python side of the
        axis holds, as the axis' clear does (pltrs (Rust) forgets its own
        with the axis)."""
        self._given_converter = None
        self._converter_cleared = False
        self._native_converter = None
        self._converter_is_explicit = False
        self._units = None
        self._category_units = None
        self.__dict__.pop("_category_keys", None)
        self.__dict__.pop("_category_names_seen", None)
        self.__dict__.pop("_units_given", None)

    def set_default_intervals(self):
        """
        Set the default limits for the axis data and view interval if they
        have not been not mutated yet.
        """
        # pltrs (Rust) shows the default limits of the axis info of the axis'
        # converter whenever the axis has neither data nor a view of its own;
        # this gives it those of the converter and units in force.
        converter = self._given_converter
        if converter is not None and not _is_native_converter(converter):
            info = converter.axisinfo(self.units, self)
            if info is not None and info.default_limits is not None:
                _tick_helpers.use_axis_info(
                    self, munits.AxisInfo(), self._default_limits(info))
        self.stale = True

    def reset_ticks(self):
        """
        Re-initialize the major and minor Tick lists.

        Each list starts with a single fresh Tick.
        """
        self._retire_ticks()
        self._ticks = {False: [], True: []}
        #: How many ticks of each level matplotlib's axis made since its
        #: list was made anew (see `_tick_objects`).
        self._ticks_seen = {False: 0, True: 0}
        # Made anew, they take their transforms from the spines there now.
        _axis.forget_tick_spines(*self._args())
        _axis_artists.forget_tick_sides(self)

    def _retire_ticks(self):
        """Leave the ticks made so far as matplotlib's `clear` and
        `reset_ticks` leave the tick objects they drop, each keeping what
        it had (`.Tick._retire`), while the axis still has them."""
        for ticks in self.__dict__.get("_ticks", {}).values():
            for tick in ticks:
                tick._retire()
            ticks.clear()
        # The lists are filled anew when they are next read (`_tick_list`).
        self.__dict__.pop("_tick_lists_filled", None)

    def _update_ticks(self):
        """
        Update ticks (position and labels) using the current data interval of
        the axes.  Return the list of ticks that will be drawn.
        """
        from . import _tick_updates
        own = self.__dict__.get("_own_update")
        if own:
            # Called by the program's `_update_ticks` of the object, which
            # pltrs (Rust) ticks the axis through.
            return _tick_updates.own_update(self, *own)
        # Called by the program's `_update_ticks` itself: the axis is
        # ticked meanwhile as if it had none.
        placing = own is None and "_update_ticks" in self.__dict__
        if placing:
            self.__dict__["_own_update"] = ()
        try:
            _axis.place_ticks(*self._args())
        finally:
            if placing:
                del self.__dict__["_own_update"]
        # place_ticks already called the formatters for the visible levels.
        ticks = []
        for minor in (False, True):
            params = self._minor_tick_kw if minor else self._major_tick_kw
            if not _held_axis._tick_group_visible(params):
                continue
            locator = self.get_minor_locator() if minor else self.get_major_locator()
            if isinstance(locator, NullLocator):
                continue
            locs = self.get_ticklocs(minor=minor)
            ticks += self._tick_objects(minor, len(locs))[:len(locs)]
        if not ticks:
            return []
        self._moved_ticks()
        drawn = _tick_updates._drawn(self, [tick.get_loc() for tick in ticks])
        return [tick for tick, visible in zip(ticks, drawn) if visible]

    def _moved_ticks(self):
        """matplotlib's `_update_ticks` moves each tick it places, which
        makes the Axes stale (the ticks' stale callback)."""
        from .ticker import NullLocator
        if not (isinstance(self.get_major_locator(), NullLocator)
                and isinstance(self.get_minor_locator(), NullLocator)):
            self.axes.stale = True

    def get_ticklocs(self, *, minor=False):
        """
        Return this Axis' tick locations in data coordinates.

        The locations are not clipped to the current axis limits and hence
        may contain locations that are not visible in the output.

        Parameters
        ----------
        minor : bool, default: False
            True to return the minor tick directions,
            False to return the major tick directions.

        Returns
        -------
        array of tick locations
        """
        if self._drawn_info is not None and not minor:
            drawn = None if self._ticking else self._drawn_fields()[3]
            if drawn is not None and len(drawn):
                return drawn
            # The program's code ticking the axis reads its locator, as
            # matplotlib's does, and so does a helper the axis shares with
            # the axis being ticked (a twin's `.AutoMinorLocator`), whose
            # description holds no major ticks yet.
            return self.major.locator()
        if not minor and _program_classes.takes_from_program(
                type(self), "get_view_interval"):
            # matplotlib's locator asks the program's class for the view.
            return self.major.locator()
        locator = self.get_minor_locator() if minor else self.get_major_locator()
        if not minor and _program_classes.takes_from_program(type(locator), "__call__"):
            # matplotlib's answer is what the program's locator returns.
            return locator()
        locs = _axis.get_ticklocs(*self._args(), bool(minor))
        return _typed_locs(locator, locs, minor,
                           _axis.get_view_interval(*self._args()))

    def get_majorticklocs(self):
        """Return this Axis' major tick locations in data coordinates."""
        return self.get_ticklocs(minor=False)

    def get_minorticklocs(self):
        """Return this Axis' minor tick locations in data coordinates."""
        return self.get_ticklocs(minor=True)

    def get_majorticklabels(self):
        """
        Return this Axis' major tick labels, as a list of `~.text.Text`.

        .. warning::

            Ticks and their constituent parts, including tick labels, are not
            persistent. Various operations can create, delete, and modify the tick
            instances; see :ref:`axes-tick-objects`.

            You should generally use `.Axis.set_tick_params` / `.Axis.get_tick_params`
            to define and query tick styling; see :ref:`axes-ticks-styling`.
        """
        return self._ticklabels(minor=False)

    def get_minorticklabels(self):
        """
        Return this Axis' minor tick labels, as a list of `~.text.Text`.

        .. warning::

            Ticks and their constituent parts, including tick labels, are not
            persistent. Various operations can create, delete, and modify the tick
            instances; see :ref:`axes-tick-objects`.

            You should generally use `.Axis.set_tick_params` / `.Axis.get_tick_params`
            to define and query tick styling; see :ref:`axes-ticks-styling`.
        """
        return self._ticklabels(minor=True)

    def _ticklabels(self, minor):
        # matplotlib places the ticks (`_update_ticks`) to read their labels.
        _axis.place_ticks(*self._args())
        self._moved_ticks()
        ticks = self.get_minor_ticks() if minor else self.get_major_ticks()
        labels1 = [tick.label1 for tick in ticks if tick.label1.get_visible()]
        labels2 = [tick.label2 for tick in ticks if tick.label2.get_visible()]
        return labels1 + labels2

    def get_ticklabels(self, minor=False, which=None):
        """
        Get this Axis' tick labels.

        .. warning::

            Ticks and their constituent parts, including tick labels, are not
            persistent. Various operations can create, delete, and modify the tick
            instances; see :ref:`axes-tick-objects`.

            You should generally use `.Axis.set_tick_params` / `.Axis.get_tick_params`
            to define and query tick styling; see :ref:`axes-ticks-styling`.

        Parameters
        ----------
        minor : bool
           Whether to return the minor or the major ticklabels.

        which : None, ('minor', 'major', 'both')
           Overrides *minor*.

           Selects which ticklabels to return

        Returns
        -------
        list of `~matplotlib.text.Text`
        """
        if which is not None:
            if which == 'minor':
                return self.get_minorticklabels()
            elif which == 'major':
                return self.get_majorticklabels()
            elif which == 'both':
                return self.get_majorticklabels() + self.get_minorticklabels()
            else:
                _api.check_in_list(['major', 'minor', 'both'], which=which)
        if minor:
            return self.get_minorticklabels()
        return self.get_majorticklabels()

    def get_majorticklines(self):
        """
        Return this Axis' major tick lines as a list of `.Line2D`.

        .. warning::

            Ticks and their constituent parts, including tick lines, are not
            persistent. Various operations can create, delete, and modify the tick
            instances; see :ref:`axes-tick-objects`.

            You should generally use `.Axis.set_tick_params` / `.Axis.get_tick_params`
            to define and query tick styling; see :ref:`axes-ticks-styling`.
        """
        return self._ticklines(self.get_major_ticks())

    def get_minorticklines(self):
        """
        Return this Axis' minor tick lines as a list of `.Line2D`.

        .. warning::

            Ticks and their constituent parts, including tick lines, are not
            persistent. Various operations can create, delete, and modify the tick
            instances; see :ref:`axes-tick-objects`.

            You should generally use `.Axis.set_tick_params` / `.Axis.get_tick_params`
            to define and query tick styling; see :ref:`axes-ticks-styling`.
        """
        return self._ticklines(self.get_minor_ticks())

    @staticmethod
    def _ticklines(ticks):
        lines = []
        for tick in ticks:
            lines.append(tick.tick1line)
            lines.append(tick.tick2line)
        return cbook.silent_list('Line2D ticklines', lines)

    def get_ticklines(self, minor=False):
        """
        Return this Axis' tick lines as a list of `.Line2D`.

        .. warning::

            Ticks and their constituent parts, including tick lines, are not
            persistent. Various operations can create, delete, and modify the tick
            instances; see :ref:`axes-tick-objects`.

            You should generally use `.Axis.set_tick_params` / `.Axis.get_tick_params`
            to define and query tick styling; see :ref:`axes-ticks-styling`.
        """
        if minor:
            return self.get_minorticklines()
        return self.get_majorticklines()

    def get_gridlines(self):
        """
        Return this Axis' grid lines as a list of `.Line2D`.

        .. warning::

            Ticks and their constituent parts, including grid lines, are not
            persistent. Various operations can create, delete, and modify the tick
            instances; see :ref:`axes-tick-objects`.

            You should generally use `.Axis.set_tick_params` / `.Axis.get_tick_params`
            to define and query grid styling; see :ref:`axes-ticks-styling`.
        """
        ticks = self.get_major_ticks()
        return cbook.silent_list('Line2D gridline',
                                 [tick.gridline for tick in ticks])

    def get_ticks_direction(self, minor=False):
        """
        Return an array of this Axis' tick directions.

        Parameters
        ----------
        minor : bool, default: False
            True to return the minor tick directions,
            False to return the major tick directions.

        Returns
        -------
        array of tick directions
        """
        ticks = self.get_minor_ticks() if minor else self.get_major_ticks()
        return np.array([tick._tickdir for tick in ticks])

    def get_tick_padding(self):
        return _axis.get_tick_padding(*self._args())

    def _get_tick_label_size(self, axis_name):
        """Return the text size of tick labels for this Axis."""
        from .font_manager import FontProperties
        size = self._tick_kw[False].get(
            'labelsize', self._rc(f'{axis_name}tick.labelsize'))
        return FontProperties(size=size).get_size_in_points()

    @staticmethod
    def _rc(key):
        from . import rcParams
        return rcParams._get(key)

    def set_ticks(self, ticks, labels=None, *, minor=False, **kwargs):
        """
        Set this Axis' tick locations and optionally tick labels.

        If necessary, the view limits of the Axis are expanded so that all
        given ticks are visible.

        Parameters
        ----------
        ticks : 1D array-like
            Array of tick locations (either floats or in axis units). The axis
            `.Locator` is replaced by a `~.ticker.FixedLocator`.

            Pass an empty list (``set_ticks([])``) to remove all ticks.

            Some tick formatters will not label arbitrary tick positions;
            e.g. log formatters only label decade ticks by default. In
            such a case you can set a formatter explicitly on the axis
            using `.Axis.set_major_formatter` or provide formatted
            *labels* yourself.

        labels : list of str, optional
            Tick labels for each location in *ticks*; must have the same length as
            *ticks*. If set, the labels are used as is, via a `.FixedFormatter`.
            If not set, the labels are generated using the axis tick `.Formatter`.

        minor : bool, default: False
            If ``False``, set only the major ticks; if ``True``, only the minor ticks.

        **kwargs
            `.Text` properties for the labels. Using these is only allowed if
            you pass *labels*. In other cases, please use `~.Axes.tick_params`.

        Notes
        -----
        The mandatory expansion of the view limits is an intentional design
        choice to prevent the surprise of a non-visible tick. If you need
        other limits, you should set the limits explicitly after setting the
        ticks.
        """
        if labels is None and kwargs:
            first_key = next(iter(kwargs))
            raise ValueError(
                f"Incorrect use of keyword argument {first_key!r}. Keyword arguments "
                "other than 'minor' modify the text labels and can only be used if "
                "'labels' are passed as well.")
        # matplotlib converts the locations, then its FixedLocator checks
        # them.
        ticks = self.convert_units(ticks)
        values = np.asarray(ticks)
        _api.check_shape((None,), locs=values)
        if values.dtype.kind in "fiub" or not values.size:
            native = values.astype(float)
        else:
            from .axes._plotting._helpers import axis_values
            native = axis_values(ticks)
        _axis.set_ticks(*self._args(), native, bool(minor))
        if values.size and (values.dtype.kind in "iub" or values is ticks):
            # matplotlib's locator keeps the locations as given: ints, and
            # the very array of the program's, which it may change.
            from .ticker import FixedLocator
            locator = FixedLocator(values)
            _tick_helpers.adopt(self, locator if minor else self._as_major_locator(locator),
                                "locator", minor)
        self._locator_changed(minor)
        if labels is not None:
            self.set_ticklabels(labels, minor=minor, **kwargs)
        get_ticks = self.get_minor_ticks if minor else self.get_major_ticks
        return get_ticks(len(values))

    def _as_major_locator(self, locator):
        """*locator* as the axis' major locator holds it once
        `set_major_locator` gives it (a radial axis wraps it)."""
        return locator

    @staticmethod
    def _format_with_dict(tickd, x, pos):
        return tickd.get(x, "")

    def set_ticklabels(self, labels, *, minor=False, fontdict=None, **kwargs):
        r"""
        [*Discouraged*] Set this Axis' tick labels with list of string labels.

        .. admonition:: Discouraged

            The use of this method is discouraged, because of the dependency on
            tick positions. In most cases, you'll want to use
            ``Axes.set_[x/y/z]ticks(positions, labels)`` or ``Axis.set_ticks``
            instead.

            If you are using this method, you should always fix the tick
            positions before, e.g. by using `.Axis.set_ticks` or by explicitly
            setting a `~.ticker.FixedLocator`. Otherwise, ticks are free to
            move and the labels may end up in unexpected positions.

        Parameters
        ----------
        labels : sequence of str or of `.Text`\s
            Texts for labeling each tick location in the sequence set by
            `.Axis.set_ticks`; the number of labels must match the number of locations.
            The labels are used as is, via a `.FixedFormatter` (without further
            formatting).

        minor : bool
            If True, set minor ticks instead of major ticks.

        fontdict : dict, optional

            .. admonition:: Discouraged

               The use of *fontdict* is discouraged. Parameters should be passed as
               individual keyword arguments or using dictionary-unpacking
               ``set_ticklabels(..., **fontdict)``.

            A dictionary controlling the appearance of the ticklabels.
            The default *fontdict* is::

               {'fontsize': rcParams['axes.titlesize'],
                'fontweight': rcParams['axes.titleweight'],
                'verticalalignment': 'baseline',
                'horizontalalignment': loc}

        **kwargs
            Text properties.

            .. warning::

                This only sets the properties of the current ticks, which is
                only sufficient for static plots.

                Ticks are not guaranteed to be persistent. Various operations
                can create, delete and modify the Tick instances. There is an
                imminent risk that these settings can get lost if you work on
                the figure further (including also panning/zooming on a
                displayed figure).

                Use `.set_tick_params` instead if possible.

        Returns
        -------
        list of `.Text`\s
            For each tick, includes ``tick.label1`` if it is visible, then
            ``tick.label2`` if it is visible, in that order.
        """
        from . import ticker as mticker
        try:
            labels = [t.get_text() if hasattr(t, 'get_text') else t
                      for t in labels]
        except TypeError:
            raise TypeError(f"{labels=!r} must be a sequence") from None
        locator = (self.get_minor_locator() if minor
                   else self.get_major_locator())
        if not labels:
            formatter = mticker.NullFormatter()
        elif isinstance(getattr(locator, "base", locator), mticker.FixedLocator):
            fixed = getattr(locator, "base", locator)
            # Passing [] as a list of labels is often used as a way to
            # remove all tick labels, so only error for > 0 labels
            if len(fixed._locs) != len(labels) and len(labels) != 0:
                raise ValueError(
                    "The number of FixedLocator locations"
                    f" ({len(fixed._locs)}), usually from a call to"
                    " set_ticks, does not match"
                    f" the number of labels ({len(labels)}).")
            tickd = {loc: lab for loc, lab in zip(fixed._locs, labels)}
            func = functools.partial(self._format_with_dict, tickd)
            formatter = mticker.FuncFormatter(func)
        else:
            _api.warn_external(
                "set_ticklabels() should only be used with a fixed number of "
                "ticks, i.e. after set_ticks() or using a FixedLocator. "
                "Otherwise, ticks may be mislabeled.")
            formatter = mticker.FixedFormatter(labels)
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore",
                message="FixedFormatter should only be used together with FixedLocator")
            self._set_formatter(formatter, minor=minor)
        # matplotlib labels the ticks of the level as it returns them,
        # placing those of that level only, once.
        count = _axis.place_level(*self._args(), minor)
        ticks = (self.get_minor_ticks(count) if minor
                 else self.get_major_ticks(count))
        kwargs = {**(fontdict or {}), **kwargs}
        ret = []
        for tick in ticks:
            if kwargs:
                tick.label1._internal_update(kwargs)
                tick.label2._internal_update(kwargs)
            if tick.label1.get_visible():
                ret.append(tick.label1)
            if tick.label2.get_visible():
                ret.append(tick.label2)
        return ret

    def set_tick_params(self, which='major', reset=False, **kwargs):
        """
        Set appearance parameters for ticks, ticklabels, and gridlines.

        For documentation of keyword arguments, see
        :meth:`matplotlib.axes.Axes.tick_params`.

        See Also
        --------
        .Axis.get_tick_params
            View the current style settings for ticks, ticklabels, and
            gridlines.
        """
        _api.check_in_list(['major', 'minor', 'both'], which=which)
        kwtrans = self._translate_tick_params(kwargs)
        levels = [minor for minor in (False, True)
                  if which in ('minor' if minor else 'major', 'both')]
        for minor in levels:
            if reset:
                self._tick_kw[minor] = {}
                # The sides drawn, which the parameters no longer give.
                self.__dict__.setdefault("_switches_reset", set()).add(minor)
            self._tick_kw[minor].update(kwtrans)
        # The ticks are drawn with their axis, as a unit, so that their
        # zorder only orders them among themselves: it is kept, not drawn.
        native = {k: v for k, v in kwtrans.items() if k != 'zorder'}
        if native.get('tickdir', '') is None:
            # No direction: the rcParam's, as matplotlib's ticks take it
            # (`Tick._set_tickdir`), named after the tick's ``__name__``,
            # which the class' own name hides on the class itself.
            tick_name = next((cls.__dict__['__name__']
                              for cls in type.mro(self._tick_class or XTick)
                              if '__name__' in cls.__dict__), 'xtick')
            native['tickdir'] = self._rc(f"{tick_name}.direction")
        if 'labelsize' in native and native['labelsize'] is None:
            # No size: the labels' `set_fontsize(None)`, which takes
            # rcParams['font.size'] as it is now.
            native['labelsize'] = self._rc('font.size')
        for name in ('grid_linestyle', 'grid_ls'):
            if name in native:
                # As matplotlib's gridlines check it (`Line2D.set_linestyle`).
                mlines._check_linestyle(native[name])
        if 'grid_path_effects' in native:
            native['grid_path_effects'] = [
                effect._native_spec() for effect in native['grid_path_effects']]
        if 'grid_clip_box' in native:
            native['grid_clip_box'] = _artist_clipping.clip_box_spec(
                native['grid_clip_box'])
        if 'grid_clip_path' in native:
            native['grid_clip_path'] = _artist_clipping.clip_path_spec(
                native['grid_clip_path'])
        if reset:
            # matplotlib makes the ticks anew from the parameters left: a
            # tick's own defaults, and the grid of the rcParams. The ticks
            # it held keep what they had (`reset_ticks`).
            self.reset_ticks()
            for minor in levels:
                grid = (self._rc('axes.grid') and self._rc('axes.grid.which')
                        in ('both', 'minor' if minor else 'major'))
                _axis.set_tick_params(
                    *self._args(), 'minor' if minor else 'major', True,
                    {**_TICK_DEFAULTS, 'gridOn': grid, **native})
        else:
            _axis.set_tick_params(*self._args(), which, False, native)
            self._apply_to_held_ticks(levels, kwtrans)
        if not reset:
            # labelOn and labelcolor also apply to the offset text.
            if 'label1On' in kwtrans or 'label2On' in kwtrans:
                major = self._major_tick_kw
                self.offsetText.set_visible(major.get('label1On', False)
                                            or major.get('label2On', False))
        self.stale = True

    def get_tick_params(self, which='major'):
        """
        Get appearance parameters for ticks, ticklabels, and gridlines.

        .. versionadded:: 3.7

        Parameters
        ----------
        which : {'major', 'minor'}, default: 'major'
            The group of ticks for which the parameters are retrieved.

        Returns
        -------
        dict
            Properties for styling tick elements added to the axis.

        Notes
        -----
        This method returns the appearance parameters for styling *new*
        elements added to this axis and may be different from the values
        on current elements if they were modified directly by the user
        (e.g., via ``set_*`` methods on individual tick objects).

        Examples
        --------
        ::

            >>> ax.yaxis.set_tick_params(labelsize=30, labelcolor='red',
            ...                          direction='out', which='major')
            >>> ax.yaxis.get_tick_params(which='major')
            {'direction': 'out',
            'left': True,
            'right': False,
            'labelleft': True,
            'labelright': False,
            'gridOn': False,
            'labelsize': 30,
            'labelcolor': 'red'}
            >>> ax.yaxis.get_tick_params(which='minor')
            {'left': True,
            'right': False,
            'labelleft': True,
            'labelright': False,
            'gridOn': False}


        """
        _api.check_in_list(['major', 'minor'], which=which)
        kw = self._major_tick_kw if which == 'major' else self._minor_tick_kw
        return self._translate_tick_params(kw, reverse=True)

    @property
    def _major_tick_kw(self):
        """The keyword state of the major ticks: the sides with marks and
        labels and the grid, and the tick parameters set."""
        return self._tick_kw_of(minor=False)

    @property
    def _minor_tick_kw(self):
        """The keyword state of the minor ticks (see `_major_tick_kw`)."""
        return self._tick_kw_of(minor=True)

    def _tick_kw_of(self, minor):
        keys = ("tick1On", "tick2On", "label1On", "label2On", "gridOn")
        switches = dict(zip(keys, _axis.tick_switches(*self._args(), minor)))
        if minor in self.__dict__.get("_switches_reset", ()):
            # Since a reset, only the grid and the sides set again.
            switches = {key: value for key, value in switches.items()
                        if key == "gridOn" or key in self._tick_kw[minor]}
        given = self._tick_kw[minor]
        # In matplotlib's order (its reset sets the grid first, then the
        # sides, then the parameters set), each as given while pltrs (Rust)
        # holds its truth ("on", 1), as matplotlib keeps them; pltrs
        # (Rust)'s sides win.
        switches = {key: given[key] if key in given and _values._same_truth(given[key], switches[key])
                    else switches[key] for key in ("gridOn", *keys[:4]) if key in switches}
        return {**switches, **given, **switches}

    @classmethod
    def _translate_tick_params(cls, kw, reverse=False):
        """
        Translate the kwargs supported by `.Axis.set_tick_params` to kwargs
        supported by `.Tick._apply_params`.

        In particular, this maps axis specific names like 'top', 'left'
        to the generic tick1, tick2 logic of the axis. Additionally, there
        are some other name translations.

        Returns a new dict of translated kwargs.

        Note: Use reverse=True to translate from those supported by
        `.Tick._apply_params` back to those supported by
        `.Axis.set_tick_params`.
        """
        kw_ = {**kw}

        allowed_keys = [
            'size', 'width', 'color', 'tickdir', 'pad',
            'labelsize', 'labelcolor', 'labelfontfamily', 'zorder', 'gridOn',
            'tick1On', 'tick2On', 'label1On', 'label2On',
            'length', 'direction', 'left', 'bottom', 'right', 'top',
            'labelleft', 'labelbottom', 'labelright', 'labeltop',
            'labelrotation', 'labelrotation_mode',
            *_gridline_param_names]

        keymap = {
            # tick_params key -> axis key
            'length': 'size',
            'direction': 'tickdir',
            'rotation': 'labelrotation',
            'rotation_mode': 'labelrotation_mode',
            'left': 'tick1On',
            'bottom': 'tick1On',
            'right': 'tick2On',
            'top': 'tick2On',
            'labelleft': 'label1On',
            'labelbottom': 'label1On',
            'labelright': 'label2On',
            'labeltop': 'label2On',
        }
        if reverse:
            kwtrans = {}
            # (matplotlib's polar axes have axis names of their own, which
            # the keys of an x axis are not for.)
            is_x_axis = cls.axis_name == 'x' and not cls._polar_axis
            y_axis_keys = ['left', 'right', 'labelleft', 'labelright']
            for oldkey, newkey in keymap.items():
                if newkey in kw_:
                    if is_x_axis and oldkey in y_axis_keys:
                        continue
                    else:
                        kwtrans[oldkey] = kw_.pop(newkey)
        else:
            kwtrans = {
                newkey: kw_.pop(oldkey)
                for oldkey, newkey in keymap.items() if oldkey in kw_
            }
        if 'colors' in kw_:
            c = kw_.pop('colors')
            kwtrans['color'] = c
            kwtrans['labelcolor'] = c
        # Maybe move the checking up to the caller of this method.
        for key in kw_:
            if key not in allowed_keys:
                raise ValueError(
                    "keyword %s is not recognized; valid keywords are %s"
                    % (key, allowed_keys))
        kwtrans.update(kw_)
        return kwtrans

    def grid(self, visible=None, which='major', **kwargs):
        """
        Configure the grid lines.

        Parameters
        ----------
        visible : bool or None
            Whether to show the grid lines.  If any *kwargs* are supplied, it
            is assumed you want the grid on and *visible* will be set to True.

            If *visible* is *None* and there are no *kwargs*, this toggles the
            visibility of the lines.

        which : {'major', 'minor', 'both'}
            The grid lines to apply the changes on.

        **kwargs : `~matplotlib.lines.Line2D` properties
            Define the line properties of the grid, e.g.::

                grid(color='r', linestyle='-', linewidth=2)
        """
        if kwargs:
            if visible is None:
                visible = True
            elif not visible:  # something false-like but not None
                _api.warn_external('First parameter to grid() is false, '
                                   'but line properties are supplied. The '
                                   'grid will be enabled.')
                visible = True
        which = which.lower()
        _api.check_in_list(['major', 'minor', 'both'], which=which)
        gridkw = {f'grid_{name}': value for name, value in kwargs.items()}
        if which in ['minor', 'both']:
            gridkw['gridOn'] = (not self._minor_tick_kw['gridOn']
                                if visible is None else visible)
            self.set_tick_params(which='minor', **gridkw)
        if which in ['major', 'both']:
            gridkw['gridOn'] = (not self._major_tick_kw['gridOn']
                                if visible is None else visible)
            self.set_tick_params(which='major', **gridkw)

    def _native_ticks_position(self):
        # The ticks position of an x- or y-axis ("top", "bottom", "left",
        # "right", "default" or "unknown"); matplotlib's base Axis has no
        # get_ticks_position of its own.
        if self._ticks[False] or self._ticks[True]:
            # Individual ticks can override the visibility of marks and labels.
            return _held_axis.function(self, "get_ticks_position")(self)
        return _axis.get_ticks_position(*self._args())

    def _set_ticks_position(self, position):
        """Put the ticks where *position* says (natively checked)."""
        if self.__dict__.get("_switches_reset"):
            # After a reset, set_tick_params records which sides were set.
            return _held_axis.function(self, "set_ticks_position")(self, position)
        _axis.set_ticks_position(*self._args(), position)
        self._apply_to_held_ticks((False, True))
        self.stale = True

    def _tick_to(self, side):
        """Put the ticks and their labels (if shown) on *side*."""
        if self.__dict__.get("_switches_reset"):
            return _held_axis.function(self, f"tick_{side}")(self)
        _axis.tick_to(*self._args(), side)
        self._apply_to_held_ticks((False, True))

    def _apply_to_held_ticks(self, levels, params=()):
        """
        Have the ticks handed out of the *levels* (True for the minor
        ticks) read back the parameters just given, *params* among them,
        as matplotlib applies them to the ticks it holds
        (`.Tick._apply_params`).
        """
        for minor in levels:
            for tick in self._ticks[minor]:
                if "labelrotation_mode" in params:
                    # As given, not as its class makes it.
                    tick.__dict__["_rotation_mode_given"] = True
                tick._sync()

    # --- Label and offset text -----------------------------------------------

    @_values.reassignable
    def label(self):
        """The `.Text` object of the axis label."""
        return self._axis_label._synced()

    @_values.reassignable
    def offsetText(self):
        """The `.Text` object of the offset (or scale) of the ticks."""
        return self._offset_text._synced()

    def get_label(self):
        """
        [*Discouraged*] Return the axis label as a Text instance.

        .. admonition:: Discouraged

           This overrides `.Artist.get_label`, which is for legend labels, with a new
           semantic. It is recommended to use the attribute ``Axis.label`` instead.
        """
        return self.label

    def set_label(self, s):
        """Assigning legend labels is not supported. Raises RuntimeError."""
        raise RuntimeError(
            "A legend label cannot be assigned to an Axis. Did you mean to "
            "set the axis label via set_label_text()?")

    def get_offset_text(self):
        """Return the axis offsetText as a Text instance."""
        return self.offsetText

    def get_label_text(self):
        """Get the text of the label."""
        return self.label.get_text()

    def set_label_text(self, label, fontdict=None, **kwargs):
        """
        Set the text value of the axis label.

        Parameters
        ----------
        label : str
            Text string.
        fontdict : dict
            Text properties.

            .. admonition:: Discouraged

               The use of *fontdict* is discouraged. Parameters should be passed as
               individual keyword arguments or using dictionary-unpacking
               ``set_label_text(..., **fontdict)``.

        **kwargs
            Merged into fontdict.
        """
        text = self.label
        # The label counts as set (`isDefault_label`), even to its text.
        _axis.set_label_text(*self._args(), '' if label is None else str(label))
        text.set_text(label)
        if fontdict is not None:
            text.update(fontdict)
        text.update(kwargs)
        self.stale = True
        return text

    def _set_axes_label(self, label, fontdict, labelpad, loc, kwargs):
        """
        Label the axis as `.Axes.set_xlabel` and `.Axes.set_ylabel` do:
        *loc* places the label along the axis unless the keywords place it.
        """
        if labelpad is not None:
            self.labelpad = labelpad
        along = self.axis_name
        protected_kw = [along, 'horizontalalignment', 'ha']
        if {*kwargs} & {*protected_kw}:
            if loc is not None:
                raise TypeError(f"Specifying 'loc' is disallowed when any of "
                                f"its corresponding low level keyword "
                                f"arguments ({protected_kw}) are also "
                                f"supplied")
        else:
            names = (('left', 'center', 'right') if along == 'x'
                     else ('bottom', 'center', 'top'))
            loc = loc if loc is not None else self._rc(f'{along}axis.labellocation')
            _api.check_in_list(names, loc=loc)
            fraction = (0, 0.5, 1)[names.index(loc)]  # matplotlib's ints at the ends
            ha = ('left', 'center', 'right')[names.index(loc)]
            kwargs = {**kwargs, along: fraction, 'horizontalalignment': ha}
        return self.set_label_text(label, fontdict, **kwargs)

    @property
    def labelpad(self):
        """The distance between the axis label and the tick labels, in
        points (as given, as matplotlib keeps it)."""
        return _values.given(self, "labelpad", _axis.get_labelpad(*self._args()))

    @labelpad.setter
    def labelpad(self, pad):
        if not isinstance(pad, numbers.Real) and self.axes.name != "3d":
            # matplotlib keeps it, and fails to place the label with it
            # where it draws the axis.
            _values.keep(self, "labelpad", pad)
            _unusable.keep(self.axes, f"{self.axis_name}axis labelpad", pad,
                           self._label_placed_at, measured=False)
            return
        _axis.set_labelpad(*self._args(), float(pad))
        _values.remember(self, "labelpad", pad)
        _unusable.drop(self.axes, f"{self.axis_name}axis labelpad")

    @property
    def _autolabelpos(self):
        # matplotlib's flag: whether the label is placed beside the tick
        # labels, until `set_label_coords` places it.
        return "_label_transform" not in self.__dict__

    def set_label_coords(self, x, y, transform=None):
        """
        Set the coordinates of the label.

        By default, the x coordinate of the y label and the y coordinate of the
        x label are determined by the tick label bounding boxes, but this can
        lead to poor alignment of multiple labels if there are multiple Axes.

        You can also specify the coordinate system of the label with the
        transform.  If None, the default coordinate system will be the axes
        coordinate system: (0, 0) is bottom left, (0.5, 0.5) is center, etc.
        """
        from .transforms import Transform
        key = f"{self.axis_name}axis label coordinates"
        given = transform
        if transform is None:
            transform = self.axes.transAxes
        # The label's transform, as matplotlib gives it (`_axis_artists`).
        self._label_transform = transform
        try:
            fx, fy = float(x), float(y)
        except (TypeError, ValueError):
            fx = fy = None
        label = self.label
        if fx is None or not isinstance(transform, Transform):
            # matplotlib's label keeps them, and fails to place itself with
            # them where it is drawn or measured.
            _unusable.keep(self.axes, key, (x, y, transform), self._place_label_at)
            for name, value in (("x", x), ("y", y)):
                _values.keep(label, name, value)
        else:
            if given is not None:
                fx, fy = (transform - self.axes.transAxes).transform((fx, fy))
            _axis.set_label_coords(*self._args(), float(fx), float(fy))
            _unusable.drop(self.axes, key)
            for name, value in (("x", x), ("y", y)):
                _values.remember(label, name, value)
        self.stale = True

    def _place_label_at(self, kept):
        """Fail as matplotlib's label (with text) fails to place itself at
        the coordinates *kept*, ``(x, y, transform)``: they are read as
        floats, then mapped by the transform."""
        x, y, transform = kept
        if self.label.get_visible() and self.label.get_text():
            transform.transform((float(x), float(y)))

    def get_label_position(self):
        """
        Return the label position (top or bottom)
        """
        return _axis.get_label_position(*self._args())

    def set_label_position(self, position):
        """
        Set the label position (top or bottom)

        Parameters
        ----------
        position : {'top', 'bottom'}
        """
        raise NotImplementedError()

    # --- Visibility and layout -----------------------------------------------

    def get_visible(self):
        """Return whether the axis is drawn."""
        return _axis.get_visible(*self._args())

    def set_visible(self, b):
        """
        Set whether the axis is drawn: its ticks, labels and offset text.

        Parameters
        ----------
        b : bool
        """
        _axis.set_visible(*self._args(), bool(b))

    def get_in_layout(self):
        """Return whether layouts make room for the axis' texts."""
        return _axis.get_in_layout(*self._args())

    def set_in_layout(self, in_layout):
        """
        Set whether layouts make room for the axis' texts.

        Parameters
        ----------
        in_layout : bool
        """
        _axis.set_in_layout(*self._args(), bool(in_layout))

    def get_children(self):
        return [self.label, self.offsetText,
                *self.get_major_ticks(), *self.get_minor_ticks()]

    @allow_rasterization
    def draw(self, renderer):
        # docstring inherited
        super().draw(renderer)

    def get_gid(self):
        """Return the group id of the axis."""
        return _axis.get_gid(*self._args())

    def set_gid(self, gid):
        """
        Set the (group) id of the axis: SVG output names the group holding
        the axis' ticks and texts after it.

        Parameters
        ----------
        gid : str
        """
        _axis.set_gid(*self._args(), None if gid is None else str(gid))

    def get_tightbbox(self, renderer=None, *, for_layout_only=False):
        """
        Return a bounding box that encloses the axis. It only accounts
        tick labels, axis label, and offsetText.

        If *for_layout_only* is True, then the width of the label (if this
        is an x-axis) or the height of the label (if this is a y-axis) is
        collapsed to near zero.  This allows tight/constrained_layout to ignore
        too-long labels when doing their layout.
        """
        from .transforms import Bbox
        if ("_get_ticklabel_bboxes" in vars(self)
                or _program_classes.takes_from_program(type(self), "_get_ticklabel_bboxes")):
            return self._tightbbox_of_program_labels(renderer, for_layout_only)
        with _measured_by_given(renderer, self):
            extent = _axis.get_tightbbox(*self._args(), bool(for_layout_only))
        if extent is None:
            return None
        self._moved_ticks()
        x0, y0, x1, y1 = extent
        return Bbox([[x0, y0], [x1, y1]])

    def _measured_by_program(self):
        """Have pltrs (Rust) measure the axis' Axes through its
        `get_tightbbox`, which asks the axis as matplotlib's does: the
        program assigned the axis a method it measures itself with
        (`.artist._AXIS_MEASURING`)."""
        axes = self.axes
        if axes is not None and not vars(self).get("_held"):
            _python_drawing.draw_through_python(axes, measures=True)

    def _tightbbox_of_program_labels(self, renderer, for_layout_only):
        """matplotlib's `get_tightbbox` of an axis whose class gives the
        boxes of its tick labels (``_get_ticklabel_bboxes``, in its class
        or assigned on the axis: MetPy's `SkewXAxis` leaves out the labels
        beyond its skewed limits): the
        offset text, those boxes and the label, measured where they stand
        once the axis placed them, as matplotlib's places its ticks
        (``_update_ticks``), its label (``_update_label_position``) and its
        offset text (``_update_offset_text_position``) first."""
        from .transforms import Bbox
        # pltrs (Rust) places the axis' ticks, label and offset text as it
        # measures the axis.
        with _measured_by_given(renderer, self):
            _axis.get_tightbbox(*self._args(), bool(for_layout_only))
        if not self.get_visible() or for_layout_only and not self.get_in_layout():
            return None
        if renderer is None:
            renderer = self.get_figure(root=True)._get_renderer()
        ticks = self._update_ticks()
        tlb1, tlb2 = self._get_ticklabel_bboxes(ticks, renderer)
        bboxes = [*(text.get_window_extent(renderer)
                    for text in [self.offsetText] if text.get_visible()),
                  *tlb1, *tlb2]
        if self.label.get_visible():
            bb = self.label.get_window_extent(renderer)
            # Collapsed along the axis for a layout, as matplotlib's.
            if for_layout_only:
                if self.axis_name == "x" and bb.width > 0:
                    bb.x0 = (bb.x0 + bb.x1) / 2 - 0.5
                    bb.x1 = bb.x0 + 1.0
                if self.axis_name == "y" and bb.height > 0:
                    bb.y0 = (bb.y0 + bb.y1) / 2 - 0.5
                    bb.y1 = bb.y0 + 1.0
            bboxes.append(bb)
        bboxes = [b for b in bboxes if b._is_finite()]
        return Bbox.union(bboxes) if bboxes else None

    def get_pickradius(self):
        """Return the depth of the axis used by the picker."""
        return self._pickradius

    def set_pickradius(self, pickradius):
        """
        Set the depth of the axis used by the picker.

        Parameters
        ----------
        pickradius : float
            The acceptance radius for containment tests.
            See also `.Axis.contains`.
        """
        from numbers import Real
        if not isinstance(pickradius, Real) or pickradius < 0:
            raise ValueError("pick radius should be a distance")
        self._pickradius = pickradius

    pickradius = property(
        get_pickradius, set_pickradius, doc="The acceptance radius for "
        "containment tests. See also `.Axis.contains`.")

    # --- Units ---------------------------------------------------------------

    @property
    def units(self):
        """The units of the axis: the category data of a categorical axis,
        unless the program set others, else what `set_units` set."""
        if vars(self).get("_units_given") or not _axis.has_categories(*self._args()):
            return self._units
        units = self._shared_category_units()
        self._follow_category_units(units)
        keys = self._shared_category_keys()
        names = _axis.category_names(*self._args())
        units._mapping.clear()
        units._mapping.update((keys.get(name, name), index)
                              for index, name in enumerate(names))
        # The next category the program adds gets the next id.
        units._counter = itertools.count(len(names))
        self._category_names_seen = tuple(units._mapping)
        return units

    def _follow_category_units(self, units):
        """Hand pltrs (Rust) the names of the axis' category data *units*
        if the program changed them in place since the axis last saw them
        (``axis.units.update(names)``, a `.UnitData` it gave `set_units`),
        as matplotlib's converter converts with the object itself."""
        seen = vars(self).get("_category_names_seen")
        if seen is None or tuple(units._mapping) == seen:
            return
        names = sorted(units._mapping, key=units._mapping.get)
        _axis.set_categories(*self._args(), self._kept_category_names(names))

    @units.setter
    def units(self, units):
        from .category import UnitData
        self._units = units
        # Units other than category data replace those pltrs (Rust) keeps
        # with the categories, as matplotlib's attribute is replaced.
        self._units_given = not isinstance(units, UnitData)

    def _shared_category_units(self):
        """The category data of the axis, which the axes sharing it share,
        as in matplotlib."""
        if self._category_units is None:
            from .category import UnitData
            shared = self._get_shared_axis()
            units = next((axis._category_units for axis in shared
                          if axis._category_units is not None), UnitData())
            for axis in shared:
                axis._category_units = units
        return self._category_units

    def _shared_category_keys(self):
        """The category names given as bytes, by the name pltrs (Rust) keeps
        for them, so that they stay bytes; the axes sharing the axis share
        them."""
        keys = vars(self).get("_category_keys")
        if keys is None:
            shared = self._get_shared_axis()
            keys = next((vars(axis)["_category_keys"] for axis in shared
                         if "_category_keys" in vars(axis)), {})
            for axis in shared:
                axis._category_keys = keys
        return keys

    def have_units(self):
        return (self._given_converter is not None or self._units is not None
                or _axis.have_units(*self._args()))

    def get_units(self):
        """Return the units for axis."""
        return self.units

    def set_units(self, u):
        """
        Set the units for axis.

        Parameters
        ----------
        u : units tag

        Notes
        -----
        The units of any shared axis will also be updated.
        """
        if u == self.units:
            return
        from .category import UnitData
        if isinstance(u, UnitData):
            # The names of *u*, in its order, replace those pltrs (Rust)
            # placed on the axes sharing the axis, which share *u* as
            # their units.
            _axis.set_categories(*self._args(), self._kept_category_names(list(u._mapping)))
            for axis in self._get_shared_axis():
                axis._category_units = u
                axis._category_names_seen = tuple(u._mapping)
        elif isinstance(u, datetime.tzinfo):
            _set_native_zone(self, u)
        for axis in self._get_shared_axis():
            axis.units = u
            axis._update_axisinfo()
            # The artists keeping values in units convert them with the new
            # units first, as matplotlib's convert them when the Axes'
            # handler measures them for the data limits.
            if "_unit_artists" in axis.__dict__:
                _unit_values.units_changed(axis)
            axis.callbacks.process('units')

    def _get_shared_axis(self):
        """Return list of shared axis for current axis."""
        name = self.axis_name
        return [getattr(ax, f"{name}axis")
                for ax in self.axes._shared_axes[name].get_siblings(self.axes)]

    def update_units(self, data):
        """
        Introspect *data* for units converter and update the
        ``axis.get_converter`` instance if necessary. Return *True*
        if *data* is registered for unit conversion.
        """
        if self._converter_is_explicit:
            converter = self._given_converter
        else:
            converter = munits.registry.get_converter(data)
        if converter is None:
            return False
        if _is_native_converter(converter):
            from .category import StrCategoryConverter
            categories_set = False
            if not isinstance(converter, StrCategoryConverter):
                # The first date tells pltrs (Rust) all it needs: that the
                # axis shows dates (the others may be no dates at all, as
                # the timedeltas of a bar's (start, width) pair).
                data = _first_value(data)
            elif self.units is None:
                # matplotlib's converter gives an axis without units the
                # category data (`default_units`).
                self.__dict__.pop("_units_given", None)
                categories_set = True
            taken = self._take_native_converter(
                converter, lambda: self._update_native_units(data))
            if categories_set:
                # Which matplotlib's `set_units` makes the units of the
                # axes sharing the axis, telling their callbacks (the Axes'
                # handler converts the data of their lines again: values of
                # a converter replaced, a line of dates, are no categories).
                for axis in self._get_shared_axis():
                    axis.callbacks.process('units')
            if not isinstance(converter, StrCategoryConverter):
                # The zone of the first date is the unit of an axis
                # without one (pltrs (Rust) took it with the dates).
                default = converter.default_units(data, self)
                if default is not None and self.units is None:
                    self.set_units(default)
            self.stale = True
            return taken
        neednew = self._given_converter != converter
        self._set_converter(converter)
        default = self._given_converter.default_units(data, self)
        if default is not None and self.units is None:
            self.set_units(default)
        elif neednew:
            self._update_axisinfo()
        self.stale = True
        return True

    def _take_native_converter(self, converter, take):
        """
        Have pltrs (Rust) convert with *converter*, one of its converters,
        through *take* (whose result this returns), as matplotlib's axis
        takes it: in place of another, warning for one of an unrelated
        class, then having it check the axis' units.
        """
        current = self.get_converter()
        switching = current is not None and current != converter
        if switching:
            _warn_if_incompatible(current, converter)
        try:
            if switching and self.units is not None:
                # It fails on the axis' units before the units change.
                _check_native_units(converter, self.units)
            taken = take()
        except Exception:
            # matplotlib's axis takes the converter before it fails to take
            # the units.
            self._given_converter = converter
            raise
        if self._given_converter is not None:
            # It replaces the converter set before (a category converter set
            # by a conversion that failed), as matplotlib's does.
            self._given_converter = converter
        self._native_converter = converter
        self._converter_cleared = False
        return taken

    def _update_native_units(self, data):
        """Have pltrs (Rust), which converts dates and category names,
        take the units of *data*; whether *data* has units."""
        from .axes._plotting._helpers import _is_unicode_array, axis_values
        values = axis_values(data)
        if isinstance(values, list):
            if not _is_unicode_array(data):
                self._kept_category_names(data)
            if self._category_units is not None:
                self._follow_category_units(self._category_units)
        return _axis.update_units(*self._args(), values)

    def _kept_category_names(self, names):
        """The category names *names* as pltrs (Rust) takes them, those
        given as bytes decoded: they keep the type they were given in."""
        keys = self._shared_category_keys()
        taken = []
        for name in np.atleast_1d(np.array(names, dtype=object)).ravel():
            if isinstance(name, bytes):
                keys.setdefault(name.decode(), name)
                name = name.decode()
            taken.append(name)
        return taken

    def _update_axisinfo(self):
        """Give the axis the tick helpers, label and default limits its
        converter gives for its units, when the converter is one of the
        program's (pltrs (Rust) gives dates and categories theirs, once
        their converter took the units)."""
        if self.get_converter() is None:
            return
        if _is_native_converter(self._given_converter):
            _check_native_units(self.get_converter(), self.units)
            return
        info = self._given_converter.axisinfo(self.units, self)
        if info is None:
            return
        limits = self._default_limits(info)
        if self._limits_unchanged():
            # matplotlib's `set_default_intervals` asks the converter
            # again for the default limits.
            again = self._given_converter.axisinfo(self.units, self)
            limits = None if again is None else self._default_limits(again)
        _tick_helpers.use_axis_info(self, info, limits)

    def _limits_unchanged(self):
        """Whether neither the data nor the view limits along the axis
        changed since its Axes was made (matplotlib's ``mutatedx`` of
        ``dataLim`` and ``viewLim``)."""
        if self.axis_name not in ("x", "y"):
            return False
        mutated = "mutated" + self.axis_name
        return not (getattr(self.axes.dataLim, mutated)()
                    or getattr(self.axes.viewLim, mutated)())

    def _default_limits(self, info):
        """The default limits of the converter's axis info *info*, in axis
        numbers, or None."""
        if info.default_limits is None:
            return None
        low, high = self.convert_units(info.default_limits)
        return float(low), float(high)

    def convert_units(self, x):
        if munits._is_natively_supported(x):
            return x
        if self.__dict__.get("_converter_cleared") or (
                self._converter_is_explicit and self._given_converter is None):
            # A cleared axis needs a new converter before it can convert x.
            # An explicit None rejects a replacement.
            self._set_converter(munits.registry.get_converter(x))
            if self._given_converter is None:
                return x
        from . import category
        converter = self._given_converter
        kind = None if converter is not None else _axis.converter_kind(*self._args())
        if kind == "dates" and self._native_converter is not None:
            # The axis already has a date converter. Use it without making
            # a Python object for each date to check its type.
            return self._converted(self._native_converter, x)
        if converter is None and kind is None:
            converter = munits.registry.get_converter(x)
            if converter is None:
                return x
            if not _is_native_converter(converter):
                if self.__dict__.get("_converts_ahead"):
                    # An artist converting ahead of the draw
                    # (`._unit_values.units_changed`): the axis, which
                    # matplotlib has not asked yet, stays without one.
                    return self._converted(converter, x)
                self._set_converter(converter)
            elif isinstance(converter, category.StrCategoryConverter):
                if self.units is None:
                    self._set_converter(converter)
            else:
                # A conversion can select the date converter before update_units.
                self._native_converter = converter
        if self.units is None and isinstance(self.get_converter(), category.StrCategoryConverter):
            # Category names convert with the categories `update_units`
            # gives the axis: matplotlib's converter, set without them,
            # refuses them, whenever it is asked.
            return self._converted(self.get_converter(), x)
        from .axes._plotting._helpers import (
            _is_dates, _is_unicode_array, axis_values, convert_units)
        if kind == "dates" and not _is_dates(np.asarray(x, dtype=object)):
            # The axis' date converter converts what it is given, as
            # matplotlib's does: text parses as dates, not category names,
            # and what is no date (None among numbers) fails.
            return self._converted(self.get_converter(), x)
        if kind == "category" and not _is_unicode_array(x) and (
                not _category_names(x) or isinstance(axis_values(x), tuple)):
            # Nor does the category converter take dates for another
            # converter's, or anything else that is no category names.
            return self._converted(self.get_converter(), x)
        if _is_native_converter(converter):
            if converter is self._given_converter is not None and (
                    isinstance(converter, category.StrCategoryConverter)
                    != (_axis.converter_kind(*self._args()) == "category")):
                # A converter the axis took from a failed update (dates
                # given to a category axis) converts with the axis' units
                # itself, as matplotlib's does, where pltrs (Rust) kept the
                # other. One the registry gives an axis of none becomes
                # the axis' (pltrs (Rust)'s conversion takes it).
                return self._converted(converter, x)
            return convert_units(self.axes, self.axis_name, x)
        return self._converted(converter, x)

    def _converted(self, converter, x):
        """*x* converted by *converter* with the axis' units."""
        try:
            return converter.convert(x, self.units, self)
        except Exception as e:
            raise munits.ConversionError('Failed to convert value(s) to axis '
                                         f'units: {x!r}') from e

    def get_converter(self):
        """
        Get the unit converter for axis.

        Returns
        -------
        `~matplotlib.units.ConversionInterface` or None
        """
        if (self._given_converter is not None or self._converter_is_explicit
                or self.__dict__.get("_converter_cleared")):
            return self._given_converter
        kind = _axis.converter_kind(*self._args())
        if kind is None:
            return None
        if self._native_converter is not None:
            # The one the axis took, which the registry may have replaced
            # since (pandas registers its converters while it plots).
            return self._native_converter
        return munits.registry.get_converter(
            ["a"] if kind == "category" else [np.datetime64("2000-01-01")])

    def set_converter(self, converter):
        """
        Set the unit converter for axis.

        Parameters
        ----------
        converter : `~matplotlib.units.ConversionInterface`
        """
        self._set_converter(converter)
        self._converter_is_explicit = True
        # matplotlib's patches and texts convert with it where they draw.
        if "_unit_artists" in self.__dict__:
            _unit_values.units_changed(self)

    def _set_converter(self, converter):
        current = self.get_converter()
        if current is converter or current == converter:
            return
        if self._converter_is_explicit:
            raise RuntimeError("Axis already has an explicit converter set")
        _warn_if_incompatible(current, converter)
        kind = _native_converter_kind(converter)
        if kind is not None:
            _axis.set_converter(*self._args(), kind)
        self._given_converter = converter
        self._converter_cleared = False
        if self.axes.name != "3d":
            # matplotlib's collections convert their empty arrays with it.
            _empty_conversions.refresh(self.axes)

    def axis_date(self, tz=None):
        """
        Set up axis ticks and labels to treat data along this Axis as dates.

        Parameters
        ----------
        tz : str or `datetime.tzinfo`, default: :rc:`timezone`
            The timezone used to create date labels.
        """
        # By providing a sample datetime instance with the desired timezone,
        # the registered converter can be selected, and the "units" attribute,
        # which is the timezone, can be set.
        if isinstance(tz, str):
            import dateutil.tz
            tz = dateutil.tz.gettz(tz)
        self.update_units(datetime.datetime(2009, 1, 1, 0, 0, 0, 0, tz))


# What matplotlib's `XAxis` and `YAxis` define over the abstract `Axis`:
# the intervals and the label side of an axis of an Axes, which pltrs (Rust)
# keeps (read from the description it draws the axis with, while it draws
# it). No docstring: ``help`` shows that of `Axis` for the two classes, as
# matplotlib's do, which have none of their own.
@_serving_held
class _AxisOfAxes(Axis):

    def contains(self, mouseevent):
        # matplotlib's x- and y-axis read the event's position before
        # anything else (an event of no position fails there).
        if self._different_canvas(mouseevent):
            return False, {}
        mouseevent.x, mouseevent.y  # noqa: B018
        inside, details = super().contains(mouseevent)
        # matplotlib's test compares numpy numbers: a numpy bool.
        return np.bool_(inside), details

    @_interval_method("getter")
    def get_view_interval(self):
        # docstring inherited.
        fields = self._drawn_fields()
        if fields is not None:
            return np.array(fields[0])
        return np.array(_axis.get_view_interval(*self._args()))

    @_interval_method("setter")
    def set_view_interval(self, vmin, vmax, ignore=False):
        # docstring inherited.
        _axis.set_view_interval(
            *self._args(), *_interval_ends(self.get_view_interval, vmin, vmax, ignore))

    @_interval_method("getter")
    def get_data_interval(self):
        # docstring inherited.
        fields = self._drawn_fields()
        if fields is not None:
            return np.array(fields[1])
        return np.array(_axis.get_data_interval(*self._args()))

    @_interval_method("setter")
    def set_data_interval(self, vmin, vmax, ignore=False):
        # docstring inherited.
        _axis.set_data_interval(
            *self._args(), *_interval_ends(self.get_data_interval, vmin, vmax, ignore))

    def get_minpos(self):
        fields = self._drawn_fields()
        if fields is not None:
            return fields[2]
        # matplotlib reads it from the data limits, a numpy box.
        return np.float64(_axis.get_minpos(*self._args()))

    def get_tick_space(self):
        if self._drawn_info is not None:
            return _axis.info_tick_space(self._drawn_info)
        return _axis.get_tick_space(*self._args())

    def _set_label_side(self, position):
        """Put the axis label on the side *position* names."""
        _axis.set_label_position(*self._args(), position)
        self.stale = True


@_serving_held
class XAxis(_AxisOfAxes):
    __name__ = 'xaxis'
    axis_name = 'x'  #: Read-only name identifying the axis.
    _tick_class = XTick
    #: matplotlib's record of the offset text's side, which its draws no
    #: longer read (the side of the ticks places the text).
    offset_text_position = 'bottom'

    @property
    def _tick_position(self):
        # matplotlib's field: the side ('bottom' or 'top') the offset text
        # follows the ticks to, which programs set (proplot, ultraplot); as
        # assigned while it names the side it is drawn on.
        return _values.given(self, "_tick_position", _axis.get_offset_position(*self._args()),
                             same=lambda given, side: _offset_side(given) == side)

    @_tick_position.setter
    def _tick_position(self, position):
        _axis.set_offset_position(*self._args(), _offset_side(position))
        _values.remember(self, "_tick_position", position)
        self.stale = True

    def __init__(self, *args, **kwargs):
        # matplotlib's signature, whose ``_init`` the native axis did.
        super().__init__(*args, **kwargs)

    def set_label_position(self, position):
        """
        Set the label position (top or bottom)

        Parameters
        ----------
        position : {'top', 'bottom'}
        """
        _api.check_in_list(['top', 'bottom'], position=position)
        self._set_label_side(position)

    def set_ticks_position(self, position):
        """
        Set the ticks position.

        Parameters
        ----------
        position : {'top', 'bottom', 'both', 'default', 'none'}
            'both' sets the ticks to appear on both positions, but does not
            change the tick labels.  'default' resets the tick positions to
            the default: ticks on both positions, labels at bottom.  'none'
            can be used if you don't want any ticks. 'none' and 'both'
            affect only the ticks, not the labels.
        """
        _api.check_in_list(['top', 'bottom', 'both', 'default', 'none'],
                           position=position)
        self._set_ticks_position(position)

    def tick_top(self):
        """
        Move ticks and ticklabels (if present) to the top of the Axes.
        """
        self._tick_to("top")

    def tick_bottom(self):
        """
        Move ticks and ticklabels (if present) to the bottom of the Axes.
        """
        self._tick_to("bottom")

    def get_ticks_position(self):
        """
        Return the ticks position ("top", "bottom", "default", or "unknown").
        """
        return self._native_ticks_position()

    def contains(self, mouseevent):
        """Test whether the mouse event occurred in the x-axis."""
        return super().contains(mouseevent)

    def get_minpos(self):
        return super().get_minpos()

    def get_tick_space(self):
        # docstring inherited
        return super().get_tick_space()

    def set_default_intervals(self):
        # docstring inherited
        super().set_default_intervals()


@_serving_held
def _offset_side(tick_position):
    """The side matplotlib's x axis puts its offset text on for its field
    ``_tick_position``: the bottom for ``'bottom'``, else the top."""
    return 'bottom' if cbook._str_equal(tick_position, 'bottom') else 'top'


class YAxis(_AxisOfAxes):
    __name__ = 'yaxis'
    axis_name = 'y'  #: Read-only name identifying the axis.
    _tick_class = YTick
    #: matplotlib's record of the offset text's side, which its draws no
    #: longer read (`set_offset_position` places the text).
    offset_text_position = 'left'

    def __init__(self, *args, **kwargs):
        # matplotlib's signature, whose ``_init`` the native axis did.
        super().__init__(*args, **kwargs)

    def set_label_position(self, position):
        """
        Set the label position (left or right)

        Parameters
        ----------
        position : {'left', 'right'}
        """
        _api.check_in_list(['left', 'right'], position=position)
        self._set_label_side(position)

    def set_offset_position(self, position):
        """
        Parameters
        ----------
        position : {'left', 'right'}
        """
        _api.check_in_list(['left', 'right'], position=position)
        _axis.set_offset_position(*self._args(), position)
        self.stale = True

    def set_ticks_position(self, position):
        """
        Set the ticks position.

        Parameters
        ----------
        position : {'left', 'right', 'both', 'default', 'none'}
            'both' sets the ticks to appear on both positions, but does not
            change the tick labels.  'default' resets the tick positions to
            the default: ticks on both positions, labels at left.  'none'
            can be used if you don't want any ticks. 'none' and 'both'
            affect only the ticks, not the labels.
        """
        _api.check_in_list(['left', 'right', 'both', 'default', 'none'],
                           position=position)
        self._set_ticks_position(position)

    def tick_right(self):
        """
        Move ticks and ticklabels (if present) to the right of the Axes.
        """
        self._tick_to("right")

    def tick_left(self):
        """
        Move ticks and ticklabels (if present) to the left of the Axes.
        """
        self._tick_to("left")

    def get_ticks_position(self):
        """
        Return the ticks position ("left", "right", "default", or "unknown").
        """
        return self._native_ticks_position()

    def contains(self, mouseevent):
        # docstring inherited
        return super().contains(mouseevent)

    def get_minpos(self):
        return super().get_minpos()

    def get_tick_space(self):
        # docstring inherited
        return super().get_tick_space()

    def set_default_intervals(self):
        # docstring inherited
        super().set_default_intervals()



def _matplotlib_method(name, parameters):
    """matplotlib's private method *name* of an axis, which the package's
    classes have no use for themselves: a class of the program's calls it
    on a held axis (``super()._copy_tick_props(src, dest)``). Its
    signature is matplotlib's, that of *parameters* (a function taking
    them), which ``inspect`` reads through ``__wrapped__``."""
    def method(self, *args, **kwargs):
        return _held_axis.function(self, name)(self, *args, **kwargs)
    method.__name__ = name
    method.__wrapped__ = parameters
    return method


# matplotlib's private methods of every axis, and their parameters.
_AXIS_METHODS = {
    "_get_shared_axes": lambda self: None,
    "_get_axis_name": lambda self: None,
    "_set_scale": lambda self, value, **kwargs: None,
    "_nan_out_of_scale_range": lambda self, data: None,
    "_reset_major_tick_kw": lambda self: None,
    "_reset_minor_tick_kw": lambda self: None,
    "_set_artist_props": lambda self, a: None,
    "_get_ticklabel_bboxes": lambda self, ticks, renderer: None,
    "_copy_tick_props": lambda self, src, dest: None,
    "_set_tick_locations": lambda self, ticks, *, minor=False: None,
    "_get_tick_boxes_siblings": lambda self, renderer: None,
    "_update_label_position": lambda self, renderer: None,
    "_update_offset_text_position": lambda self, bboxes, bboxes2: None,
    "_get_ticks_position": lambda self: None,
}
# ... and those `XAxis` and `YAxis` define again.
_XY_METHODS = ("_init", "_update_label_position", "_update_offset_text_position")
for _name, _parameters in _AXIS_METHODS.items():
    setattr(Axis, _name, _matplotlib_method(_name, _parameters))
    getattr(Axis, _name).__qualname__ = f"Axis.{_name}"
for _class in (XAxis, YAxis):
    for _name in _XY_METHODS:
        setattr(_class, _name, _matplotlib_method(_name, _AXIS_METHODS.get(_name, lambda self: None)))
        getattr(_class, _name).__qualname__ = f"{_class.__name__}.{_name}"
del _name, _class, _parameters

cbook._set_module(__name__, Tick, XTick, YTick)
# What matplotlib's `Axis` and `Tick` inherit from `Artist`, which pltrs'
# classes define to reach the axis pltrs (Rust) draws.
cbook._inherited_methods(Axis, Artist, ["set_animated", "set_agg_filter"])
cbook._inherited_methods(Tick, Artist, ["set_visible", "set_agg_filter"])


# What matplotlib's module also has from its imports, which programs
# import from it.
import logging  # noqa: E402, F401
import warnings  # noqa: E402, F401
from numbers import Real  # noqa: E402, F401
from . import (  # noqa: E402, F401
    artist as martist, colors as mcolors, lines as mlines, scale as mscale,
    text as mtext, ticker as mticker, transforms as mtransforms)
from .ticker import NullLocator  # noqa: E402, F401
mpl = __import__(__name__.partition('.')[0])  # matplotlib's ``mpl``: the package
