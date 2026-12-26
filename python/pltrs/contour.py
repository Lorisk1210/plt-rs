"""
Classes to support contour plotting and labelling for the Axes class
(matplotlib's ``contour``).

pltrs (Rust) makes the contour sets: a `ContourSet` wraps the native
contour set (``self._contour``) and, as the `.Collection` it is in
matplotlib, the collection drawing its contours (``self._native``).
"""

import functools
import math
import operator
from numbers import Integral, Real

import numpy as np
from numpy import ma

from . import _docstring, _lazy_imports, colorizer as mcolorizer
from . import (_api, _blocking_input, _handles, _mirrors, _qualnames, _values,
               artist as martist, cbook, collections as mcoll, colors as mcolors,
               lines as mlines)
from ._native import artist as _artist, contour as _contour
from .backend_bases import MouseButton
from .path import Path

_contour_arguments = _lazy_imports.module(globals(), "._contour_arguments")
_contour_setters = _lazy_imports.module(globals(), "._contour_setters")
_contour_chunks = _lazy_imports.module(globals(), "._contour_chunks")
_contour_reference = _lazy_imports.module(globals(), "._contour_reference")
_own_state = _lazy_imports.module(globals(), "._own_state")
_collection_state = _lazy_imports.module(globals(), "._collection_state")


def _contour_labeler_event_handler(cs, inline, inline_spacing, event):
    """matplotlib's handler of the events of ``clabel(manual=True)``."""
    canvas = cs.axes.get_figure(root=True).canvas
    is_button = event.name == "button_press_event"
    is_key = event.name == "key_press_event"
    # Quit (even if not in infinite mode; this is consistent with
    # MATLAB and sometimes quite useful, but will require the user to
    # test how many points were actually returned before using data).
    if (is_button and event.button == MouseButton.MIDDLE
            or is_key and event.key in ["escape", "enter"]):
        canvas.stop_event_loop()
    # Pop last click.
    elif (is_button and event.button == MouseButton.RIGHT
          or is_key and event.key in ["backspace", "delete"]):
        # Unfortunately, if one is doing inline labels, then there is currently
        # no way to fix the broken contour - once humpty-dumpty is broken, he
        # can't be put back together.  In inline mode, this does nothing.
        if not inline:
            cs.pop_label()
            canvas.draw()
    # Add new click.
    elif (is_button and event.button == MouseButton.LEFT
          # On macOS/gtk, some keys return None.
          or is_key and event.key is not None):
        if cs.axes.contains(event)[0]:
            cs.add_label_near(event.x, event.y, transform=False,
                              inline=inline, inline_spacing=inline_spacing)
            canvas.draw()


def _spacing_number(spacing):
    """The spacing of inline labels pltrs (Rust) holds: the one given when
    it is a number (the labels' cuts fail on others where matplotlib's do,
    see `ContourLabeler._split_path_and_get_label_rotation`)."""
    return float(spacing) if isinstance(spacing, Real) else 0.0


def _level_indices(indices, count):
    """Whether *indices* are indices of some of *count* levels, as
    pltrs (Rust) takes them."""
    if not np.iterable(indices):
        return False
    values = np.atleast_1d(indices)
    return (values.size > 0 and values.dtype.kind in "iu"
            and bool(((values >= -count) & (values < count)).all()))


def _label_texts(fmt, levels):
    """
    The ``(level, text)`` pairs of the labels of *levels* written with
    *fmt*, a `.Formatter` (asked as matplotlib's ``get_text`` asks it, with
    every labelled level) or a ``%`` template object other than a string.
    """
    if callable(getattr(fmt, "format_ticks", None)):
        return [(float(lev), str(fmt.format_ticks([*levels, lev])[-1]))
                for lev in levels]
    return [(float(lev), str(fmt % lev)) for lev in levels]



def _warn_as_locating(line, labelwidth):
    """
    Issue the warnings numpy issues where matplotlib's ``locate_label``
    measures how straight each block of *line* is (a vertex that is no
    finite number makes its products and differences invalid); pltrs
    (Rust) finds the place itself.
    """
    ctr_size = len(line)
    n_blocks = int(np.ceil(ctr_size / labelwidth)) if labelwidth > 1 else 1
    block_size = ctr_size if n_blocks == 1 else int(labelwidth)
    xx = np.resize(line[:, 0], (n_blocks, block_size))
    yy = np.resize(line[:, 1], (n_blocks, block_size))
    yfirst, ylast = yy[:, :1], yy[:, -1:]
    xfirst, xlast = xx[:, :1], xx[:, -1:]
    (yfirst - yy) * (xlast - xfirst) - (xfirst - xx) * (ylast - yfirst)  # noqa: B018
    np.hypot(xlast - xfirst, ylast - yfirst)

class ContourLabeler:
    """Mixin to provide labelling capability to `.ContourSet`."""

    def clabel(self, levels=None, *,
               fontsize=None, inline=True, inline_spacing=5, fmt=None,
               colors=None, use_clabeltext=False, manual=False,
               rightside_up=True, zorder=None):
        """
        Label a contour plot.

        Adds labels to line contours in this `.ContourSet` (which inherits from
        this mixin class).

        Parameters
        ----------
        levels : array-like, optional
            A list of level values, that should be labeled. The list must be
            a subset of ``cs.levels``. If not given, all levels are labeled.

        fontsize : str or float, default: :rc:`font.size`
            Size in points or relative size e.g., 'small', 'x-large'.
            See `.Text.set_size` for accepted string values.

        colors : :mpltype:`color` or colors or None, default: None
            The label colors:

            - If *None*, the color of each label matches the color of
              the corresponding contour.

            - If one string color, e.g., *colors* = 'r' or *colors* =
              'red', all labels will be plotted in this color.

            - If a tuple of colors (string, float, RGB, etc), different labels
              will be plotted in different colors in the order specified.

        inline : bool, default: True
            If ``True`` the underlying contour is removed where the label is
            placed.

        inline_spacing : float, default: 5
            Space in pixels to leave on each side of label when placing inline.

            This spacing will be exact for labels at locations where the
            contour is straight, less so for labels on curved contours.

        fmt : `.Formatter` or str or callable or dict, optional
            How the levels are formatted:

            - If a `.Formatter`, it is used to format all levels at once, using
              its `.Formatter.format_ticks` method.
            - If a str, it is interpreted as a %-style format string.
            - If a callable, it is called with one level at a time and should
              return the corresponding label.
            - If a dict, it should directly map levels to labels.

            The default is to use a standard `.ScalarFormatter`.

        manual : bool or iterable, default: False
            If ``True``, contour labels will be placed manually using
            mouse clicks. Click the first button near a contour to
            add a label, click the second button (or potentially both
            mouse buttons at once) to finish adding labels. The third
            button can be used to remove the last label added, but
            only if labels are not inline. Alternatively, the keyboard
            can be used to select label locations (enter to end label
            placement, delete or backspace act like the third mouse button,
            and any other key will select a label location).

            *manual* can also be an iterable object of (x, y) tuples.
            Contour labels will be created as if mouse is clicked at each
            (x, y) position.

        rightside_up : bool, default: True
            If ``True``, label rotations will always be plus
            or minus 90 degrees from level.

        use_clabeltext : bool, default: False
            If ``True``, use `.Text.set_transform_rotates_text` to ensure that
            label rotation is updated whenever the Axes aspect changes.

        zorder : float or None, default: ``(2 + contour.get_zorder())``
            zorder of the contour labels.

        Returns
        -------
        labels
            A list of `.Text` instances for the labels.

            Note: The returned Text instances should not be individually
            removed or have their geometry modified, e.g. by changing text or font size.
            If you need such a modification, remove the entire
            `.ContourSet` and recreate it.
        """
        if self.filled:
            _api.warn_deprecated(
                "3.11",
                message="clabel() is not designed to be used with filled contours and "
                        "may result in inconsistent plots. Applying clabel() to filled "
                        "contours is thus deprecated since %(since)s. If you need "
                        "labels with filled contours, instead draw contour lines "
                        "using contour() in addition to contourf() and add the labels "
                        "to the contour lines."
            )
        if levels is not None:
            levlabs = list(levels)
            if sum(lev in levlabs for lev in self.levels) < len(levlabs):
                raise ValueError(f"Specified levels {levlabs} don't match "
                                 f"available levels {self.levels}")
        fmt_given, fontsize_given = fmt, fontsize
        if isinstance(fmt, dict):
            fmt = [(float(level), str(text)) for level, text in fmt.items()]
        elif fmt is not None and (
                not callable(fmt) or callable(getattr(fmt, "format_ticks", None))):
            # A template too: matplotlib writes the levels, numpy floats,
            # with ``%``.
            labelled = self.levels if levels is None else [
                lev for lev in self.levels if lev in list(levels)]
            fmt = _label_texts(fmt, labelled)
        # Labels at the positions given, or placed by clicks (none yet), or
        # wherever they fit (None).
        interactive = False
        if np.iterable(manual):
            positions = [(float(self.axes.convert_xunits(x)),
                          float(self.axes.convert_yunits(y))) for x, y in manual]
        elif manual:
            positions, interactive = [], True
        else:
            positions = None
        if isinstance(fontsize, str):
            from .font_manager import FontProperties
            fontsize = FontProperties(size=fontsize).get_size_in_points()
        self._keep_label_setup(fmt_given, levels, fontsize_given, colors,
                               (manual, rightside_up, zorder, use_clabeltext))
        # matplotlib's clabel makes the lists of the labels' levels and
        # positions (`labelLevelList`, `labelXYs`), absent before.
        self._label_lists_made = True
        if colors is not None:
            from .colors import to_rgba_array
            colors = [tuple(c) for c in to_rgba_array(colors)]
        _contour.clabel(
            self._contour,
            (None if levels is None else [float(lev) for lev in levels],
             None if fontsize is None else float(fontsize), bool(inline),
             _spacing_number(inline_spacing), colors, positions),
            _values.numpy_argument(fmt),
            (bool(rightside_up), None if zorder is None else float(zorder),
                  bool(use_clabeltext)), self._splitter(inline_spacing))
        self._labelled_all_levels = levels is None
        self._type_placed_labels()
        if not interactive:
            # matplotlib's: every label of the set.
            return cbook.silent_list('text.Text', self.labelTexts)
        print('Select label locations manually using first mouse button.')
        print('End manual selection with second mouse button.')
        if not inline:
            print('Remove last label by clicking third mouse button.')
        _blocking_input.blocking_input_loop(
            self.axes.get_figure(root=True),
            ["button_press_event", "key_press_event"],
            timeout=-1, handler=functools.partial(
                _contour_labeler_event_handler,
                self, inline, inline_spacing))
        return cbook.silent_list('text.Text', self.labelTexts)

    def _keep_label_setup(self, fmt, levels, fontsize, colors, label_args):
        """
        Keep what matplotlib's `clabel` sets on the set before it places
        the labels, which `add_label` labels with (pltrs (Rust) keeps its
        own for the labels it places): the format, the labelled levels'
        indices and colour values, the font, the z-order, and what the
        colours map with.
        """
        from . import cm, font_manager, ticker
        if fmt is None:
            fmt = ticker.ScalarFormatter(useOffset=False)
            fmt.create_dummy_axis()
        self.labelFmt = fmt
        manual, rightside_up, zorder, use_clabeltext = label_args
        self._use_clabeltext = use_clabeltext
        self.labelManual = manual
        self.rightside_up = rightside_up
        self._clabel_zorder = 2 + self.get_zorder() if zorder is None else zorder
        self.labelIndiceList = (list(range(len(self.cvalues))) if levels is None else
                                [i for i, lev in enumerate(self.levels) if lev in list(levels)])
        self._label_font_props = font_manager.FontProperties(size=fontsize)
        if colors is None:
            self.labelMappable = self
            self.labelCValueList = np.take(self.cvalues, self.labelIndiceList)
        else:
            num_levels = len(self.labelIndiceList)
            colors = cbook._resize_sequence(mcolors.to_rgba_array(colors), num_levels)
            self.labelMappable = cm.ScalarMappable(
                cmap=mcolors.ListedColormap(colors), norm=mcolors.NoNorm())
            self.labelCValueList = list(range(num_levels))

    def _splitter(self, spacing):
        """What pltrs (Rust) calls for each label it places: matplotlib's
        `_split_path_and_get_label_rotation` on the line as a `.Path`, with
        the *spacing* given (pltrs (Rust) holds a number for it)."""
        def split(vertices, codes, idx, screen_pos, lw, _held_spacing):
            return self._split_path_and_get_label_rotation(
                Path(vertices, codes), idx, screen_pos, lw, spacing)
        return split

    def _split_path_and_get_label_rotation(self, path, idx, screen_pos, lw, spacing=5):
        """
        Prepare for insertion of a label at index *idx* of *path*.

        Parameters
        ----------
        path : Path
            The path where the label will be inserted, in data space.
        idx : int
            The vertex index after which the label will be inserted.
        screen_pos : (float, float)
            The position where the label will be inserted, in screen space.
        lw : float
            The label width, in screen space.
        spacing : float
            Extra spacing around the label, in screen space.

        Returns
        -------
        path : Path
            The path, broken so that the label can be drawn over it.
        angle : float
            The rotation of the label.

        Notes
        -----
        Both tasks are done together to avoid calculating path lengths
        multiple times, which is relatively costly. pltrs (Rust) computes
        them.
        """
        # matplotlib widens the cut by the spacing, which fails for what is
        # no number, then floors the indices of its ends, NaN for NaN.
        if not isinstance(spacing, Real):
            _ = -spacing
        elif math.isnan(spacing):
            raise ValueError("cannot convert float NaN to integer")
        rotation, (vertices, codes) = _contour.split_path(
            self._contour, path, int(idx), tuple(map(float, screen_pos)),
            (float(lw), float(spacing)))
        return rotation, Path(vertices, codes)

    def add_label_near(self, x, y, inline=True, inline_spacing=5,
                       transform=None):
        """
        Add a label near the point ``(x, y)``.

        Parameters
        ----------
        x, y : float
            The approximate location of the label.
        inline : bool, default: True
            If *True* remove the segment of the contour beneath the label.
        inline_spacing : int, default: 5
            Space in pixels to leave on each side of label when placing
            inline. This spacing will be exact for labels at locations where
            the contour is straight, less so for labels on curved contours.
        transform : `.Transform` or `False`, default: ``self.axes.transData``
            A transform applied to ``(x, y)`` before labeling.  The default
            causes ``(x, y)`` to be interpreted as data coordinates.  `False`
            is a synonym for `.IdentityTransform`; i.e. ``(x, y)`` should be
            interpreted as display coordinates.
        """
        if transform is None:
            transform = self.axes.transData
        if transform:
            x = self.axes.convert_xunits(x)
            y = self.axes.convert_yunits(y)
            x, y = transform.transform((x, y))
        if not _contour_reference.is_point(x, y):
            # matplotlib finds no line nearest to a point that is no
            # number, and indexes the lines with the None it found.
            paths = self.get_paths()
            nearest, _, _ = _contour_reference.nearest_contour(
                paths, self.get_transform(), (x, y), self.labelIndiceList)
            _ = paths[nearest]
        _contour.add_label_near(self._contour, (float(x), float(y)),
                                bool(inline), _spacing_number(inline_spacing),
                                self._splitter(inline_spacing))
        self._type_placed_labels()

    def pop_label(self, index=-1):
        """Defaults to removing last label, but any index can be supplied"""
        # (An index as `list.pop` takes it, before it looks at the list.)
        index = operator.index(index)
        count = len(self.labelTexts)
        if not count:
            raise IndexError("pop from empty list")
        if not -count <= index < count:
            raise IndexError("pop index out of range")
        _contour.pop_label(self._contour, index % count)

    @_own_state.kept_once_read(told_by=lambda self: self._labels_made())
    def labelTexts(self):
        """The label `.Text` instances."""
        from .text import Text
        return _handles.wrap_all(_contour.label_texts(self._contour), Text,
                                 self._figure)

    def _type_placed_labels(self):
        """Have the labels pltrs (Rust) placed read their position and
        colour back as matplotlib's `add_label` makes them: the numpy
        floats of the point it inverts into data coordinates and of the
        colour its mappable gives."""
        from .text import _remember_position
        adopted = self.__dict__.get("_adopted_labels", {})
        for text in self.labelTexts:
            if "_typed_label" in text.__dict__ or _artist.id(text._native) in adopted:
                continue
            text._typed_label = True
            _remember_position(text, tuple(map(np.float64, text.get_position())))
            _values.remember(text, "color", tuple(map(np.float64, text.get_color())))

    @_own_state.kept_once_read(told_by=lambda self: self._labels_made())
    def labelXYs(self):
        """The display positions of the labels: numpy floats, as
        matplotlib's placement computes them, or as given to `add_label`."""
        self._check_label_lists("labelXYs")
        adopted = self.__dict__.get("_adopted_labels", {})
        return [adopted[key][0] if key in adopted else (np.float64(x), np.float64(y))
                for key, (x, y) in zip(self._label_ids(),
                                       _contour.label_positions(self._contour))]

    def _check_label_lists(self, name):
        """Refuse *name*, a list matplotlib's `clabel` makes, before it."""
        if "_label_lists_made" not in self.__dict__:
            raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")

    def _labels_made(self):
        """What tells the labels the set has now from those it had: their
        ids, in order (matplotlib's lists of labels grow as `clabel` and
        `add_label` add to them)."""
        return tuple(self._label_ids())

    def _label_ids(self):
        """The ids of the label texts, in order."""
        return [_artist.id(text) for text in _contour.label_texts(self._contour)]

    @_own_state.kept_once_read(told_by=lambda self: self._labels_made())
    def labelCValues(self):
        """The colour values (`cvalues`) of the levels of the labels, or as
        given to `add_label`."""
        # Those the labels were made with, whatever was assigned since.
        index = {level: i for i, level in enumerate(_contour.get_levels(self._contour))}
        # Numpy scalars, as matplotlib takes them (``np.take``).
        cvalues = np.asarray(self._held_cvalues())
        adopted = self.__dict__.get("_adopted_labels", {})
        return [adopted[key][1] if key in adopted else cvalues[index[level]]
                for key, level in zip(self._label_ids(),
                                      _contour.label_text_levels(self._contour))]

    @_own_state.kept_once_read(told_by=lambda self: self._labels_made())
    def labelLevelList(self):
        """The levels the last `clabel` labelled: the set's levels when it
        labelled them all, else a list of those it labelled, as matplotlib
        keeps them."""
        self._check_label_lists("labelLevelList")
        if self.__dict__.get("_labelled_all_levels"):
            return _contour.get_levels(self._contour)
        return [np.float64(level) for level in _contour.label_levels(self._contour)]

    def print_label(self, linecontour, labelwidth):
        """Return whether a contour is long enough to hold a label."""
        if not (_contour_reference.is_line(linecontour) and isinstance(labelwidth, Real)):
            return _contour_reference.print_label(linecontour, labelwidth)
        fits = _contour.print_label(
            np.asarray(linecontour, dtype=float).reshape(-1, 2), float(labelwidth))
        # matplotlib's answer is numpy's but where the number of points
        # settles it (``len(linecontour) > 10 * labelwidth``).
        return fits if len(linecontour) > 10 * labelwidth else np.bool_(fits)

    def too_close(self, x, y, lw):
        """Return whether a label is already near this location."""
        if not all(isinstance(value, Real) for value in (x, y, lw)):
            return _contour_reference.too_close(self.labelXYs, x, y, lw)
        return _contour.too_close(self._contour, (float(x), float(y)), float(lw))

    def get_text(self, lev, fmt):
        """Get the text of the label."""
        if isinstance(lev, str):
            return lev
        elif isinstance(fmt, dict):
            return fmt.get(lev, '%1.3f')
        elif callable(getattr(fmt, "format_ticks", None)):
            return fmt.format_ticks([*self.labelLevelList, lev])[-1]
        elif callable(fmt):
            return fmt(lev)
        else:
            return fmt % lev

    def locate_label(self, linecontour, labelwidth):
        """
        Find good place to draw a label (relatively flat part of the contour).
        """
        if not (_contour_reference.is_line(linecontour)
                and _contour_reference.is_point(labelwidth)):
            return _contour_reference.locate_label(self, linecontour, labelwidth)
        line = np.asarray(linecontour, dtype=float).reshape(-1, 2)
        if not np.isfinite(line).all():
            _warn_as_locating(line, float(labelwidth))
        x, y, index = _contour.locate_label(self._contour, line, float(labelwidth))
        # matplotlib's: points of the line's own array, a numpy index.
        number = np.asarray(linecontour).dtype.type
        return number(x), number(y), np.int64(index)

    def add_label(self, x, y, rotation, lev, cvalue):
        """Add a contour label, respecting whether *use_clabeltext* was set."""
        level = self._labelled_level(x, y, rotation, lev, cvalue)
        if level is not None:
            # pltrs (Rust) labels the level as the last `clabel` labels it.
            _contour.add_label(self._contour, (float(x), float(y)), float(rotation),
                               level)
            self._type_placed_labels()
            return
        # matplotlib's own label: a text of any level and colour.
        from .text import Text
        data_x, data_y = self.axes.transData.inverted().transform((x, y))
        t = Text(
            data_x, data_y,
            text=self.get_text(lev, self.labelFmt),
            rotation=rotation,
            horizontalalignment='center', verticalalignment='center',
            zorder=self._clabel_zorder,
            color=self.labelMappable.to_rgba(cvalue, alpha=self.get_alpha()),
            fontproperties=self._label_font_props,
            clip_box=self.axes.bbox)
        if self._use_clabeltext:
            data_rotation, = self.axes.transData.inverted().transform_angles(
                [rotation], [[x, y]])
            t.set(rotation=data_rotation, transform_rotates_text=True)
        self.axes.add_artist(t)
        position = tuple(value if isinstance(value, Real) else np.nan for value in (x, y))
        _contour.adopt_label(self._contour, t._native, position,
                             lev if isinstance(lev, Real) else np.nan)
        self.__dict__.setdefault("_adopted_labels", {})[_artist.id(t._native)] = (
            (x, y), cvalue)

    def _labelled_level(self, x, y, rotation, lev, cvalue):
        """The index of the level *lev* when pltrs (Rust) makes the label
        as matplotlib's `add_label` would: at a point and rotation that
        are numbers, of a level the last `clabel` labelled, in its colour;
        else None."""
        if not ("labelFmt" in self.__dict__
                and all(isinstance(value, Real) for value in (x, y, rotation, lev))):
            return None
        for k, index in enumerate(self.labelIndiceList):
            if self.levels[index] == lev:
                return index if self.labelCValueList[k] == cvalue else None
        return None

    def labels(self, inline, inline_spacing):
        _contour.place_labels(self._contour, bool(inline),
                              _spacing_number(inline_spacing), self._splitter(inline_spacing))

    def remove(self):
        super().remove()

    def _remove_natively(self):
        _contour.remove(self._contour)


class _Bands(_mirrors.Mirroring):
    """The bands of a hatched filled `ContourSet`, which pltrs (Rust)
    draws with a collection each: the set's setters change the first
    (``self._native``), whose look this gives the others, as matplotlib's
    set is one collection drawing its bands one by one."""

    def push(self, artist):
        _contour.share_first_band_look(artist._contour)


_docstring.interpd.register(contour_set_attributes=r"""
Attributes
----------
levels : array
    The values of the contour levels.

layers : array
    Same as levels for line contours; half-way between
    levels for filled contours.  See ``ContourSet._process_colors``.
""")

_docstring.interpd.register(contour_doc="""
`.contour` and `.contourf` draw contour lines and filled contours,
respectively.  Except as noted, function signatures and return values
are the same for both versions.

Parameters
----------
X, Y : array-like, optional
    The coordinates of the values in *Z*.

    *X* and *Y* must both be 2D with the same shape as *Z* (e.g.
    created via `numpy.meshgrid`), or they must both be 1-D such
    that ``len(X) == N`` is the number of columns in *Z* and
    ``len(Y) == M`` is the number of rows in *Z*.

    *X* and *Y* must both be ordered monotonically.

    If not given, they are assumed to be integer indices, i.e.
    ``X = range(N)``, ``Y = range(M)``.

Z : (M, N) array-like
    The height values over which the contour is drawn.  Color-mapping is
    controlled by *cmap*, *norm*, *vmin*, and *vmax*.

levels : int or array-like, optional
    Determines the number and positions of the contour lines / regions.

    If an int *n*, use `~matplotlib.ticker.MaxNLocator`, which tries to
    automatically choose no more than *n+2* "nice" contour level boundaries
    between the minimum and maximum numeric values of *Z*. These boundaries
    define where lines are drawn (for `contour`) or where filled regions
    are separated (for `contourf`).

    If not given, a reasonable default is chosen; for linear scales,
    *n*=7 is the default.

    If array-like, draw contour lines at the specified levels.
    The values must be in increasing order.

    If not specified, a reasonable default is automatically chosen. For
    linear scales, this corresponds to *levels=7*. For logarithmic
    scales, `~matplotlib.ticker.LogLocator` is used instead.

Returns
-------
`~.contour.QuadContourSet`

Other Parameters
----------------
corner_mask : bool, default: :rc:`contour.corner_mask`
    Enable/disable corner masking, which only has an effect if *Z* is
    a masked array.  If ``False``, any quad touching a masked point is
    masked out.  If ``True``, only the triangular corners of quads
    nearest those points are always masked out, other triangular
    corners comprising three unmasked points are contoured as usual.

colors : :mpltype:`color` or list of :mpltype:`color`, optional
    The colors of the levels, i.e. the lines for `.contour` and the
    areas for `.contourf`.

    The sequence is cycled for the levels in ascending order. If the
    sequence is shorter than the number of levels, it's repeated.

    As a shortcut, a single color may be used in place of one-element lists, i.e.
    ``'red'`` instead of ``['red']`` to color all levels with the same color.

    .. versionchanged:: 3.10
        Previously a single color had to be expressed as a string, but now any
        valid color format may be passed.

    By default (value *None*), the colormap specified by *cmap*
    will be used.

alpha : float, default: 1
    The alpha blending value, between 0 (transparent) and 1 (opaque).

%(cmap_doc)s

    This parameter is ignored if *colors* is set.

%(norm_doc)s

    This parameter is ignored if *colors* is set.

%(vmin_vmax_doc)s

    If *vmin* or *vmax* are not given, the default color scaling is based on
    *levels*.

    This parameter is ignored if *colors* is set.

%(colorizer_doc)s

    This parameter is ignored if *colors* is set.

origin : {*None*, 'upper', 'lower', 'image'}, default: None
    Determines the orientation and exact position of *Z* by specifying
    the position of ``Z[0, 0]``.  This is only relevant, if *X*, *Y*
    are not given.

    - *None*: ``Z[0, 0]`` is at X=0, Y=0 in the lower left corner.
    - 'lower': ``Z[0, 0]`` is at X=0.5, Y=0.5 in the lower left corner.
    - 'upper': ``Z[0, 0]`` is at X=N+0.5, Y=0.5 in the upper left
      corner.
    - 'image': Use the value from :rc:`image.origin`.

extent : (x0, x1, y0, y1), optional
    If *origin* is not *None*, then *extent* is interpreted as in
    `.imshow`: it gives the outer pixel boundaries. In this case, the
    position of Z[0, 0] is the center of the pixel, not a corner. If
    *origin* is *None*, then (*x0*, *y0*) is the position of Z[0, 0],
    and (*x1*, *y1*) is the position of Z[-1, -1].

    This argument is ignored if *X* and *Y* are specified in the call
    to contour.

locator : ticker.Locator subclass, optional
    The locator is used to determine the contour levels if they
    are not given explicitly via *levels*.
    Defaults to `~.ticker.MaxNLocator`.

extend : {'neither', 'both', 'min', 'max'}, default: 'neither'
    Determines the ``contourf``-coloring of values that are outside the
    *levels* range.

    If 'neither', values outside the *levels* range are not colored.
    If 'min', 'max' or 'both', color the values below, above or below
    and above the *levels* range.

    Values below ``min(levels)`` and above ``max(levels)`` are mapped
    to the under/over values of the `.Colormap`. Note that most
    colormaps do not have dedicated colors for these by default, so
    that the over and under values are the edge values of the colormap.
    You may want to set these values explicitly using
    `.Colormap.set_under` and `.Colormap.set_over`.

    .. note::

        An existing `.QuadContourSet` does not get notified if
        properties of its colormap are changed. Therefore, an explicit
        call `~.ContourSet.changed()` is needed after modifying the
        colormap. The explicit call can be left out, if a colorbar is
        assigned to the `.QuadContourSet` because it internally calls
        `~.ContourSet.changed()`.

    Example::

        x = np.arange(1, 10)
        y = x.reshape(-1, 1)
        h = x * y

        cs = plt.contourf(h, levels=[10, 30, 50],
            colors=['#808080', '#A0A0A0', '#C0C0C0'], extend='both')
        cs.cmap.set_over('red')
        cs.cmap.set_under('blue')
        cs.changed()

xunits, yunits : registered units, optional
    Override axis units by specifying an instance of a
    :class:`matplotlib.units.ConversionInterface`.

antialiased : bool, optional
    Enable antialiasing, overriding the defaults.  For
    filled contours, the default is *False*.  For line contours,
    it is taken from :rc:`lines.antialiased`.

nchunk : int >= 0, optional
    If 0, no subdivision of the domain.  Specify a positive integer to
    divide the domain into subdomains of *nchunk* by *nchunk* quads.
    Chunking reduces the maximum length of polygons generated by the
    contouring algorithm which reduces the rendering workload passed
    on to the backend and also requires slightly less RAM.  It can
    however introduce rendering artifacts at chunk boundaries depending
    on the backend, the *antialiased* flag and value of *alpha*.

linewidths : float or array-like, default: :rc:`contour.linewidth`
    *Only applies to* `.contour`.

    The line width of the contour lines.

    If a number, all levels will be plotted with this linewidth.

    If a sequence, the levels in ascending order will be plotted with
    the linewidths in the order specified.

    If None, this falls back to :rc:`lines.linewidth`.

linestyles : {*None*, 'solid', 'dashed', 'dashdot', 'dotted'}, optional
    *Only applies to* `.contour`.

    If *linestyles* is *None*, the default is 'solid' unless the lines are
    monochrome. In that case, negative contours will instead take their
    linestyle from the *negative_linestyles* argument.

    *linestyles* can also be an iterable of the above strings specifying a set
    of linestyles to be used. If this iterable is shorter than the number of
    contour levels it will be repeated as necessary.

negative_linestyles : {*None*, 'solid', 'dashed', 'dashdot', 'dotted'}, \
                       optional
    *Only applies to* `.contour`.

    If *linestyles* is *None* and the lines are monochrome, this argument
    specifies the line style for negative contours.

    If *negative_linestyles* is *None*, the default is taken from
    :rc:`contour.negative_linestyle`.

    *negative_linestyles* can also be an iterable of the above strings
    specifying a set of linestyles to be used. If this iterable is shorter than
    the number of contour levels it will be repeated as necessary.

hatches : list[str], optional
    *Only applies to* `.contourf`.

    A list of cross hatch patterns to use on the filled areas.
    If None, no hatching will be added to the contour.

algorithm : {'mpl2005', 'mpl2014', 'serial', 'threaded'}, optional
    Which contouring algorithm to use to calculate the contour lines and
    polygons. The algorithms are implemented in
    `ContourPy <https://github.com/contourpy/contourpy>`_, consult the
    `ContourPy documentation <https://contourpy.readthedocs.io>`_ for
    further information.

    The default is taken from :rc:`contour.algorithm`.

clip_path : `~matplotlib.patches.Patch` or `.Path` or `.TransformedPath`
    Set the clip path.  See `~matplotlib.artist.Artist.set_clip_path`.

    .. versionadded:: 3.8

data : indexable object, optional
    DATA_PARAMETER_PLACEHOLDER

rasterized : bool, optional
    *Only applies to* `.contourf`.
    Rasterize the contour plot when drawing vector graphics.  This can
    speed up rendering and produce smaller files for large data sets.
    See also :doc:`/gallery/misc/rasterization_demo`.


Notes
-----
1. `.contourf` differs from the MATLAB version in that it does not draw
   the polygon edges. To draw edges, add line contours with calls to
   `.contour`.

2. `.contourf` fills intervals that are closed at the top; that is, for
   boundaries *z1* and *z2*, the filled region is::

      z1 < Z <= z2

   except for the lowest interval, which is closed on both sides (i.e.
   it includes the lowest value).

3. `.contour` and `.contourf` use a `marching squares
   <https://en.wikipedia.org/wiki/Marching_squares>`_ algorithm to
   compute contour locations.  More information can be found in
   `ContourPy documentation <https://contourpy.readthedocs.io>`_.
""" % _docstring.interpd.params)


@_docstring.interpd
@_mirrors.pushing
class ContourSet(ContourLabeler, mcoll.Collection):
    """
    Store a set of contour lines or filled regions.

    User-callable method: `~.Axes.clabel`

    Parameters
    ----------
    ax : `~matplotlib.axes.Axes`

    levels : [level0, level1, ..., leveln]
        A list of floating point numbers indicating the contour levels.

    allsegs : [level0segs, level1segs, ...]
        List of all the polygon segments for all the *levels*.
        For contour lines ``len(allsegs) == len(levels)``, and for
        filled contour regions ``len(allsegs) = len(levels)-1``. The lists
        should look like ::

            level0segs = [polygon0, polygon1, ...]
            polygon0 = [[x0, y0], [x1, y1], ...]

    allkinds : ``None`` or [level0kinds, level1kinds, ...]
        Optional list of all the polygon vertex kinds (code types), as
        described and used in Path. This is used to allow multiply-
        connected paths such as holes within filled polygons.
        If not ``None``, ``len(allkinds) == len(allsegs)``. The lists
        should look like ::

            level0kinds = [polygon0kinds, ...]
            polygon0kinds = [vertexcode0, vertexcode1, ...]

        If *allkinds* is not ``None``, usually all polygons for a
        particular contour level are grouped together so that
        ``level0segs = [polygon0]`` and ``level0kinds = [polygon0kinds]``.

    **kwargs
        Keyword arguments are as described in the docstring of
        `~.Axes.contour`.

    %(contour_set_attributes)s
    """

    def __init__(self, ax, *args,
                 levels=None, filled=False, linewidths=None, linestyles=None,
                 hatches=(None,), alpha=None, origin=None, extent=None,
                 cmap=None, colors=None, norm=None, vmin=None, vmax=None,
                 colorizer=None, extend='neither', antialiased=None, nchunk=0,
                 locator=None, transform=None, negative_linestyles=None,
                 **kwargs):
        """
        Draw contour lines or filled regions, depending on
        whether keyword arg *filled* is ``False`` (default) or ``True``.

        Call signature::

            ContourSet(ax, levels, allsegs, [allkinds], **kwargs)

        Parameters
        ----------
        ax : `~matplotlib.axes.Axes`
            The `~.axes.Axes` object to draw on.

        levels : [level0, level1, ..., leveln]
            A list of floating point numbers indicating the contour
            levels.

        allsegs : [level0segs, level1segs, ...]
            List of all the polygon segments for all the *levels*.
            For contour lines ``len(allsegs) == len(levels)``, and for
            filled contour regions ``len(allsegs) = len(levels)-1``. The lists
            should look like ::

                level0segs = [polygon0, polygon1, ...]
                polygon0 = [[x0, y0], [x1, y1], ...]

        allkinds : [level0kinds, level1kinds, ...], optional
            Optional list of all the polygon vertex kinds (code types), as
            described and used in Path. This is used to allow multiply-
            connected paths such as holes within filled polygons.
            If not ``None``, ``len(allkinds) == len(allsegs)``. The lists
            should look like ::

                level0kinds = [polygon0kinds, ...]
                polygon0kinds = [vertexcode0, vertexcode1, ...]

            If *allkinds* is not ``None``, usually all polygons for a
            particular contour level are grouped together so that
            ``level0segs = [polygon0]`` and ``level0kinds = [polygon0kinds]``.

        **kwargs
            Keyword arguments are as described in the docstring of
            `~.Axes.contour`.
        """
        from .axes import _failed_calls
        from .axes._plotting.contours import _contour_look, _style
        kwargs = {**cbook._given_keywords(ContourSet.__init__, locals(),
                                          exclude=("levels", "filled")), **kwargs}
        # matplotlib's collection takes the alpha first, checking it.
        martist._check_array_alpha(kwargs.get("alpha"))
        _contour_arguments.check_made(kwargs)
        # Kept and checked as matplotlib's set does, which only a set
        # contouring a grid places with (nor contours in chunks).
        origin = kwargs.pop("origin", None)
        extent = kwargs.pop("extent", None)
        nchunk = kwargs.pop("nchunk", 0)
        _api.check_in_list([None, 'lower', 'upper', 'image'], origin=origin)
        _contour_arguments.check_extent(extent)
        if origin == 'image':
            from . import rcParams
            origin = rcParams['image.origin']
        levels, allsegs, *rest = args
        allkinds = rest[0] if rest else None
        if allkinds is None:
            allkinds = [[None] * len(segs) for segs in allsegs]
        # Check lengths of levels and allsegs.
        if filled:
            if len(allsegs) != len(levels) - 1:
                raise ValueError('must be one less number of segments as '
                                 'levels')
        else:
            if len(allsegs) != len(levels):
                raise ValueError('must be same number of segments as levels')
        # Check length of allkinds.
        if len(allkinds) != len(allsegs):
            raise ValueError('allkinds has different length to allsegs')
        segments = [[Path(seg, kind) for seg, kind in zip(segs, kinds)]
                    for segs, kinds in zip(allsegs, allkinds)]
        _contour_arguments.check_axes(ax, quad=False)
        _contour_setters.given(self, kwargs, filled)
        with _failed_calls.leaving_nothing(ax):
            look = _contour_look(ax, kwargs)
            native = _contour.contour_segments(
                ax._native, bool(filled), [float(level) for level in levels],
                segments, *look[:2])
            _handles.adopt(self, _contour.get_collections(native)[0], ax.figure)
            self._set_contour(native, ax.figure)
            _style(self, look, kwargs)
        self.origin, self.extent, self.nchunk = origin, extent, nchunk
        # matplotlib makes a path of the segments of each level, also of
        # none (see `get_paths`).
        self._paths_of_segments = True

    @classmethod
    def _from_contour(cls, contour, axes):
        """The object around the native contour set *contour* of *axes*."""
        collections = _contour.get_collections(contour)
        cs = _handles.wrap(collections[0], cls, axes.figure)
        cs._take_contour(contour, axes)
        return cs

    def _take_contour(self, contour, axes):
        """Make the set, wrapping its first collection already, the object
        of the native contour set *contour* of *axes*."""
        self._set_contour(contour, axes.figure)
        self._attach_native_mapping()

    def _set_contour(self, contour, figure):
        """Make the set wrap the native contour set *contour* of
        *figure*, whose object it then is too (the set is one child of its
        axes, as in matplotlib)."""
        self._contour = contour
        figure._figure._artists[_artist.id(contour)] = self
        if len(_contour.get_collections(contour)) > 1:
            _mirrors.attach(self, _Bands())

    def _native_clim(self):
        if not hasattr(self, "_contour"):
            return (None, None)
        return _contour.get_clim(self._contour)

    def _native_cmap(self):
        if not hasattr(self, "_contour"):
            return None
        return _contour.get_cmap(self._contour)

    def _native_array(self):
        if not hasattr(self, "_contour"):
            return None
        return cbook.safe_masked_invalid(self.cvalues, copy=True)

    def _attach_native_mapping(self, cmap=None, norm=None, colorizer=None):
        # Explicit colors are indexed through a NoNorm (matplotlib's
        # ``_process_colors``).
        if hasattr(self, "_contour") and _contour.get_cvalues(self._contour)[1]:
            if colorizer is None:
                norm = mcolors.NoNorm()
            else:
                colorizer.norm = mcolors.NoNorm()
        super()._attach_native_mapping(cmap, norm, colorizer)

    @_own_state.kept_once_read
    def levels(self):
        """The contour levels."""
        return _contour.get_levels(self._contour)

    @property
    def _levels(self):
        """The levels with the extended ends added, -1e250 and 1e250 (1e-250
        on a log scale), as matplotlib's ``_process_levels`` keeps them."""
        levels = list(self.levels)
        lower, upper = ((1e-250, 1e250) if isinstance(self.norm, mcolors.LogNorm)
                        else (-1e250, 1e250))
        if self.extend in ('both', 'min'):
            levels.insert(0, lower)
        if self.extend in ('both', 'max'):
            levels.append(upper)
        return np.asarray(levels)

    # matplotlib reads the layers and the extremes of the data only while it
    # makes the set: one assigned is read back alone.
    @_own_state.kept_once_read
    def layers(self):
        """The values the levels or bands are coloured by."""
        return _contour.get_layers(self._contour)

    # matplotlib reads the levels, the colour values, whether the set is
    # filled and its extensions again only in its later methods (labels,
    # `changed`, a colorbar made after): one assigned is read back there.
    @_own_state.kept_once_read
    def cvalues(self):
        """The values the levels or bands are mapped to colours by: the
        layers, or indices into explicitly given colours (a list of
        integers, as matplotlib's ``_process_colors`` makes them)."""
        return self._held_cvalues()

    def _held_cvalues(self):
        """The colour values pltrs (Rust) holds (`cvalues`)."""
        values, indexed = _contour.get_cvalues(self._contour)
        return [int(value) for value in values] if indexed else values

    @_values.assignable
    def filled(self):
        """Whether the contours are filled."""
        return _contour.get_state(self._contour)[0]

    @_values.assignable
    def zmin(self):
        """The smallest value of the data."""
        return np.float64(_contour.get_state(self._contour)[1])

    @_values.assignable
    def zmax(self):
        """The largest value of the data."""
        return np.float64(_contour.get_state(self._contour)[2])

    @_values.assignable
    def extend(self):
        """Which ends the colors extend: 'neither', 'both', 'min' or 'max'
        (as given; any other value extends neither end)."""
        return self.__dict__.get("_extend", _contour.get_state(self._contour)[3])


    def _keep_locator(self, given, levels):
        """Keep matplotlib's ``locator`` field: the locator *given*, else,
        for *levels* given as a count or not at all, the one matplotlib's
        set chooses them with (``_ensure_locator_exists``)."""
        from . import ticker
        if given is None and (levels is None or isinstance(levels, Integral)):
            if self.logscale:
                given = ticker.LogLocator(numticks=levels)
            else:
                given = ticker.MaxNLocator((7 if levels is None else levels) + 1, min_n_ticks=1)
        self.locator = given
    @property
    def _contour_generator(self):
        """
        The contour generator matplotlib keeps, shared with the contour
        sets made from this one: contourpy's for a `QuadContourSet` (where
        contourpy is importable), the ``_tri`` extension's for a
        `.TriContourSet`.
        """
        return self._generator._matplotlib_generator()

    def get_paths(self):
        """Return the paths: one compound path per level or band."""
        # The set's own list of its own paths, as matplotlib's ``_paths``
        # (`._own_state`): what a program changes of them is drawn (astropy's
        # ``transform_contour_set_inplace`` moves the lines of a contour set
        # into another coordinate system so).
        return _own_state.hand_out(self, _collection_state.PATHS)

    def _read_paths(self):
        # docstring inherited
        native = _contour.get_paths(self._contour)
        # The levels a contour generator found no line of share one empty
        # path (matplotlib's ``_make_paths_from_contour_generator``).
        empty = None if self.__dict__.get("_paths_of_segments") else Path(np.empty((0, 2)))
        paths = [Path(vertices, codes) if empty is None or len(vertices) else empty
                 for vertices, codes in native]
        return paths

    allsegs = property(lambda self: [
        [subp.vertices for subp in p._iter_connected_components()]
        for p in self.get_paths()])
    allkinds = property(lambda self: [
        [subp.codes for subp in p._iter_connected_components()]
        for p in self.get_paths()])

    def get_linewidth(self):
        # The line widths of the levels (of the collection, for filled
        # contours).
        return super().get_linewidth()

    def _read_linewidth(self):
        # docstring inherited
        if self.filled:
            return super()._read_linewidth()
        # The widths given, which pltrs (Rust) holds one per level, as
        # matplotlib broadcasts them against the dash patterns of the line
        # styles (``_bcast_lwls``; one per level until a style is set).
        native = np.asarray(_contour.get_linewidths(self._contour))
        widths = np.atleast_1d(_values.given(self, "linewidth", native,
                                             same=_values.same_cycled))
        dashes = len(self._given_linestyles())
        if len(widths) == dashes or not dashes:
            return widths
        return list(widths) * (dashes // math.gcd(dashes, len(widths)))

    def set_linewidth(self, lw):
        # The line widths of the levels (of the collection's edges, for
        # filled contours).
        if lw is None:
            lw = self._get_default_linewidth()
        lw = np.atleast_1d(lw)
        if self.filled or lw.dtype.kind not in 'biuf':
            # Widths that are no numbers the collection keeps, as
            # matplotlib's does, failing where it draws them.
            super().set_linewidth(lw)
            return
        # matplotlib scales the dash patterns by the widths, failing on
        # widths that are no numbers.
        self._bcast_lwls(lw, [mlines._get_dash_pattern(style)
                              for style in self._given_linestyles()])
        _contour.set_linewidths(self._contour, [float(w) for w in lw])
        _values.remember(self, "linewidth", lw)
        _own_state.drop(self, "linewidths")

    def _take_linewidth(self, widths):
        # docstring inherited
        if self.filled:
            super()._take_linewidth(widths)
        else:
            _contour.set_linewidths(self._contour, [float(width) for width in widths])

    get_linewidth.__doc__ = mcoll.Collection.get_linewidth.__doc__
    set_linewidth.__doc__ = mcoll.Collection.set_linewidth.__doc__

    @property
    def hatches(self):
        """The hatch patterns cycled over the bands of a filled set, as
        given (matplotlib's attribute, which its draws read)."""
        return self.__dict__["_hatches_given"]

    @hatches.setter
    def hatches(self, hatches):
        made = "_hatches_given" in self.__dict__
        self._hatches_given = hatches
        if made and np.iterable(hatches) and not isinstance(hatches, str):
            # Assigned once the set is made: its draws hatch so.
            _contour.set_hatches(self._contour,
                                 [None if h is None else str(h) for h in hatches])
            self.stale = True

    def get_hatch(self):
        # The hatching pattern of the set as a collection: none until one is
        # set (the bands' are `hatches`).
        return self.__dict__.get("_collection_hatch")

    get_hatch.__doc__ = mcoll.Collection.get_hatch.__doc__

    def set_hatch(self, hatch):
        # The hatching pattern of the set as a collection, which the bands
        # of a hatched filled set replace with theirs as they are drawn.
        if self._bands_hatched():
            from . import hatch as mhatch
            mhatch._validate_hatch_pattern(hatch)
            self.stale = True
        else:
            super().set_hatch(hatch)
        self._collection_hatch = hatch

    def _array_set(self):
        # docstring inherited: the bands of a hatched filled set, which
        # matplotlib draws one by one, each map their value of the array.
        super()._array_set()
        if (self._mapped is not None and "_hatches_given" in self.__dict__
                and self._bands_hatched()):
            _contour.set_band_values(
                self._contour, np.ma.filled(np.ravel(self._mapped).astype(float), np.nan),
                self._mapped.dtype.kind in "iub")

    def _bands_hatched(self):
        """Whether the set is drawn band by band, each with its hatch."""
        return self.filled and any(hatch is not None for hatch in self.hatches)

    set_hatch.__doc__ = mcoll.Collection.set_hatch.__doc__

    def get_facecolor(self):
        """
        Return the face colors.

        A hatched filled set, which matplotlib draws band by band, mapping
        each band's value on its own, keeps the face of the band it drew
        last once drawn, until its mapping changes.
        """
        faces = super().get_facecolor()
        values = mcolorizer._array_of(self)
        hatched = self._bands_hatched()
        if (not hatched or values is None or len(values) < 2 or len(faces) != 1
                or not np.allclose(faces, self.to_rgba(values[:1], self.get_alpha()))):
            return faces
        if _artist.draw_count(self._native) > self.__dict__.get("_mapped_at_draw", 0):
            values = values[-1:]
        return self.to_rgba(values, self.get_alpha())

    def get_edgecolor(self):
        # The edge colors: those of the levels for line contours until
        # others are set, none for filled contours.
        return super().get_edgecolor()

    get_edgecolor.__doc__ = mcoll.Collection.get_edgecolor.__doc__

    def set_edgecolor(self, c):
        # The edge color(s) of the contours: a color or a sequence of
        # colors, cycled over the paths of the levels or bands; ``'none'``,
        # ``'face'`` or None as for any `.Collection`.
        if c is None or isinstance(c, str) and c.lower() in ("none", "face"):
            super().set_edgecolor(c)
            return
        _contour.set_edgecolors(
            self._contour, [tuple(rgba) for rgba in mcolors.to_rgba_array(c)])

    set_edgecolor.__doc__ = mcoll.Collection.set_edgecolor.__doc__

    def get_transform(self):
        """Return the `.Transform` instance used by this ContourSet."""
        return super().get_transform()

    def _transform_for_none(self):
        # matplotlib's set takes None for its Axes' data coordinates, which
        # its `get_transform` puts in its place (when drawn, too).
        return None if self.axes is None else self.axes.transData

    @martist.allow_rasterization
    def draw(self, renderer):
        # docstring inherited
        super().draw(renderer)

    def find_nearest_contour(self, x, y, indices=None, pixel=True):
        """
        Find the point in the contour plot that is closest to ``(x, y)``.

        This method does not support filled contours.

        Parameters
        ----------
        x, y : float
            The reference point.
        indices : list of int or None, default: None
            Indices of contour levels to consider.  If None (the default), all
            levels are considered.
        pixel : bool, default: True
            If *True*, measure distance in pixel (screen) space, which is
            useful for manual contour labeling; else, measure distance in axes
            space.

        Returns
        -------
        path : int
            The index of the path that is closest to ``(x, y)``.  Each path corresponds
            to one contour level.
        subpath : int
            The index within that closest path of the subpath that is closest to
            ``(x, y)``.  Each subpath corresponds to one unbroken contour line.
        index : int
            The index of the vertices within that subpath that are closest to
            ``(x, y)``.
        xmin, ymin : float
            The point in the contour plot that is closest to ``(x, y)``.
        d2 : float
            The squared distance from ``(xmin, ymin)`` to ``(x, y)``.
        """
        if not (_contour_reference.is_point(x, y)
                and (indices is None or _level_indices(indices, len(self.levels)))):
            from .transforms import IdentityTransform
            if self.filled:
                raise ValueError("Method does not support filled contours")
            return _contour_reference.find_nearest_contour(
                self.get_paths(), self.get_transform() if pixel else IdentityTransform(),
                x, y, indices)
        if indices is not None:
            indices = [int(i) for i in np.atleast_1d(indices)]
        nearest = _contour.find_nearest_contour(
            self._contour, (float(x), float(y)), indices, bool(pixel))
        if nearest is None:
            return (None, None, None, None, None, None)
        level, segment, index, (xmin, ymin), d2 = nearest
        # matplotlib's: numpy's numbers but for the level's index.
        return (level, np.int64(segment), np.int64(index), np.float64(xmin),
                np.float64(ymin), np.float64(d2))

    def _can_reuse_legend_styles(self, filled, getters):
        from inspect import getattr_static
        from types import FunctionType
        from ._program_classes import from_program
        from .tri import TriContourSet

        # A subclass can change a getter on each attribute lookup. A
        # custom color mapping can change the styles during a color read.
        if type(self) not in (ContourSet, QuadContourSet, TriContourSet):
            return False
        mapping = vars(self).get("_colorizer")
        # These norms map values in Rust (colors/mapping.rs).
        native_norms = (mcolors.Normalize, mcolors.NoNorm, mcolors.BoundaryNorm,
                        mcolors.LogNorm, mcolors.SymLogNorm, mcolors.AsinhNorm,
                        mcolors.PowerNorm, mcolors.TwoSlopeNorm, mcolors.CenteredNorm)
        if (type(mapping) is not mcolorizer.Colorizer
                or type(mapping.norm) not in native_norms
                or type(mapping.cmap) not in (mcolors.ListedColormap,
                                              mcolors.LinearSegmentedColormap)):
            return False
        if filled:
            hatches = vars(self).get("_hatches_given")
            if type(hatches) not in (list, tuple) or any(h is not None for h in hatches):
                return False
        else:
            # The plural getters call the singular ones. Edges can use faces.
            getters += ("get_linewidth", "get_linestyle", "get_facecolor")

        # Inspect only plain functions. A descriptor or a callable object
        # can run program code when we read its attributes.
        return all(type(getter) is FunctionType and not from_program(getter)
                   for name in getters
                   for getter in (getattr_static(self, name, None),
                                  vars(mcoll.Collection).get(name)))

    def _check_legend_styles(self):
        filled = self.filled
        if filled:
            count = len(self.get_paths())
            getters = ("get_facecolor",)
        else:
            count = len(self.levels)
            getters = ("get_edgecolor", "get_linewidths", "get_linestyles")
        reuse = count > 1 and self._can_reuse_legend_styles(filled, getters)
        # Index in matplotlib's order so a short array fails at the
        # first missing style, before we ask for the next one.
        styles = {}
        for idx in range(count):
            for name in getters:
                if not reuse:
                    getattr(self, name)()[idx]
                    continue
                if idx == 0:
                    styles[name] = getattr(self, name)()
                    # Indexing an array subclass can change other styles.
                    reuse = type(styles[name]) in (np.ndarray, list)
                styles[name][idx]

    def legend_elements(self, variable_name='x', str_format=str):
        """
        Return a list of artists and labels suitable for passing through
        to `~.Axes.legend` which represent this ContourSet.

        The labels have the form "0 < x <= 1" stating the data ranges which
        the artists represent.

        Parameters
        ----------
        variable_name : str
            The string used inside the inequality used on the labels.
        str_format : function: float -> str
            Function used to format the numbers in the labels.

        Returns
        -------
        artists : list[`.Artist`]
            A list of the artists.
        labels : list[str]
            A list of the labels.
        """
        from .lines import Line2D
        from .patches import Rectangle
        self._check_legend_styles()
        entries, labels = _contour.legend_elements(
            self._contour, str(variable_name), str_format)
        artists = []
        for kind, color, *style in entries:
            if kind == "line":
                linewidth, dashes = style
                # matplotlib's line is given the row of the edge colours.
                artists.append(Line2D([], [], color=np.asarray(color, float),
                                      linewidth=linewidth,
                                      linestyle=dashes))
            else:
                (hatch,) = style
                artists.append(Rectangle((0, 0), 1, 1, facecolor=color, hatch=hatch))
        return artists, labels

    def changed(self):
        if hasattr(self, "_contour"):
            # matplotlib's ``changed`` scales the norm to the levels and
            # maps the contour values again, which fails for limits the
            # norm cannot take.
            self.norm.autoscale_None(self.levels)
            _contour.set_mapping(self._contour, self.cmap, self.norm,
                                 self._norm_replaced())
            self._mapped = self._native_array()
            self.to_rgba(self._mapped)
            self._mapped_at_draw = _artist.draw_count(self._native)
            # The labels take the set's alpha and their colours anew.
            alphas = np.broadcast_to(self.get_alpha(), len(self.cvalues))
            for label, cv, alpha in zip(self.labelTexts, self.labelCValues, alphas):
                label.set_alpha(alpha)
                label.set_color(self.labelMappable.to_rgba(cv))
        super(mcoll.Collection, self).changed()

    def _mapping_changed(self):
        # docstring inherited: `changed` hands pltrs (Rust) the mapping of
        # the contour set itself (``_contour.set_mapping``), the explicit
        # colours' `.NoNorm` included, not that of a plain collection.
        pass

    alpha = property(lambda self: self.get_alpha())
    linestyles = property(lambda self: self.__dict__.get("_orig_linestyles"))


class _ContourGenerator:
    """
    What a contour set was generated from, kept as ``_generator``: the
    *field* pltrs (Rust) contours again, at other levels, when the contour
    set is passed to ``contour`` or ``contourf`` (the arguments of the
    native ``contour`` before the levels), and the generator matplotlib
    keeps for it (``_contour_generator``), made when first asked for.
    """

    def __init__(self, *field):
        self.field = field
        self._matplotlib = None

    def _make_matplotlib(self):
        """
        The contourpy generator matplotlib makes for the field, or None
        where contourpy is not importable: the generator matplotlib keeps
        is contourpy's object, which only contourpy can make. pltrs
        (Rust) computes and draws the contours either way.
        """
        try:
            import contourpy
        except ImportError:
            return None
        field, generation = self.field
        x, y, z, algorithm, corner_mask = _contour_chunks.generator_arguments(field, generation)
        return contourpy.contour_generator(
            x, y, z, name=algorithm, corner_mask=corner_mask,
            line_type=contourpy.LineType.SeparateCode,
            fill_type=contourpy.FillType.OuterCode, chunk_size=generation[1])

    def check_chunks(self, nchunk, data):
        """Fail as contourpy fails to make matplotlib's generator for the
        field of the values *data* (as given) in chunks of *nchunk*, which
        pltrs (Rust) does not hold (no whole number of none or more, see
        `._contour_arguments.held_chunks`), contourpy installed or not."""
        _contour_chunks.check(*self.field, nchunk, data)

    def _matplotlib_generator(self):
        """matplotlib's generator for the field, made the first time; this
        generator where none can be made."""
        if self._matplotlib is None:
            self._matplotlib = self._make_matplotlib() or self
        return self._matplotlib

    def __getstate__(self):
        # matplotlib's generators cannot be pickled: they are made again.
        return {**self.__dict__, "_matplotlib": None}


@_docstring.interpd
class QuadContourSet(ContourSet):
    """
    Create and store a set of contour lines or filled regions.

    This class is typically not instantiated directly by the user but by
    `~.Axes.contour` and `~.Axes.contourf`.

    %(contour_set_attributes)s
    """

    # matplotlib's class takes ContourSet's constructor.
    @_qualnames.named_as("ContourSet.__init__")
    def __init__(self, ax, *args,
                 levels=None, filled=False, linewidths=None, linestyles=None,
                 hatches=(None,), alpha=None, origin=None, extent=None,
                 cmap=None, colors=None, norm=None, vmin=None, vmax=None,
                 colorizer=None, extend='neither', antialiased=None, nchunk=0,
                 locator=None, transform=None, negative_linestyles=None,
                 **kwargs):
        # matplotlib's contour sets contour their arguments as
        # ``contour``/``contourf`` do, and add themselves to *ax*.
        """
        Draw contour lines or filled regions, depending on
        whether keyword arg *filled* is ``False`` (default) or ``True``.

        Call signature::

            ContourSet(ax, levels, allsegs, [allkinds], **kwargs)

        Parameters
        ----------
        ax : `~matplotlib.axes.Axes`
            The `~.axes.Axes` object to draw on.

        levels : [level0, level1, ..., leveln]
            A list of floating point numbers indicating the contour
            levels.

        allsegs : [level0segs, level1segs, ...]
            List of all the polygon segments for all the *levels*.
            For contour lines ``len(allsegs) == len(levels)``, and for
            filled contour regions ``len(allsegs) = len(levels)-1``. The lists
            should look like ::

                level0segs = [polygon0, polygon1, ...]
                polygon0 = [[x0, y0], [x1, y1], ...]

        allkinds : [level0kinds, level1kinds, ...], optional
            Optional list of all the polygon vertex kinds (code types), as
            described and used in Path. This is used to allow multiply-
            connected paths such as holes within filled polygons.
            If not ``None``, ``len(allkinds) == len(allsegs)``. The lists
            should look like ::

                level0kinds = [polygon0kinds, ...]
                polygon0kinds = [vertexcode0, vertexcode1, ...]

            If *allkinds* is not ``None``, usually all polygons for a
            particular contour level are grouped together so that
            ``level0segs = [polygon0]`` and ``level0kinds = [polygon0kinds]``.

        **kwargs
            Keyword arguments are as described in the docstring of
            `~.Axes.contour`.
        """
        kwargs = {**cbook._given_keywords(QuadContourSet.__init__, locals(),
                                          exclude=("levels", "filled")), **kwargs}
        if levels is not None:
            kwargs["levels"] = levels
        from .axes import _failed_calls
        _contour_arguments.check_axes(ax, quad=True)
        _contour_setters.given(self, kwargs, filled)
        with _failed_calls.leaving_nothing(ax):
            ax._contour(filled, args, kwargs, made=self)

    def _process_args(self, *args, corner_mask=None, algorithm=None, **kwargs):
        """
        Process args and kwargs.
        """
        # matplotlib's step of the constructor: the field contoured, that of
        # another set (at its levels) or the grid of ``[X, Y,] Z``, checked,
        # kept as the set's generator (``_contour_generator``); the other
        # keywords are given back.
        if args and isinstance(args[0], QuadContourSet):
            self._generator = args[0]._generator
            self._algorithm = args[0]._algorithm
            self._corner_mask = args[0]._corner_mask
            return kwargs
        self._algorithm, self._corner_mask = _generation_settings(algorithm, corner_mask)
        fn = 'contourf' if self.filled else 'contour'
        z, mask, x, y, _ = _contour_args(fn, args, kwargs)
        extent = None if self.extent is None else tuple(map(float, self.extent))
        chunks = _contour_arguments.held_chunks(self.nchunk) or 0
        self._generator = _ContourGenerator(
            (z, mask, x, y, (self.origin, extent)), (self._corner_mask, chunks, self._algorithm))
        return kwargs


def _generation_settings(algorithm, corner_mask):
    """The algorithm and corner masking a contour set keeps (its
    ``_algorithm`` and ``_corner_mask``) for those given, None for the
    defaults: :rc:`contour.algorithm` (validated), and
    :rc:`contour.corner_mask` unless the algorithm is mpl2005, which has no
    corner masking."""
    from . import rcParams
    algorithm = rcParams['contour.algorithm'] if algorithm is None else algorithm
    rcParams.validate['contour.algorithm'](algorithm)
    if corner_mask is None:
        corner_mask = False if algorithm == "mpl2005" else rcParams['contour.corner_mask']
    return algorithm, corner_mask


def _contour_args(fn, args, kwargs):
    """
    The field and levels of ``contour``/``contourf``'s positional
    arguments ``[X, Y,] Z [, levels]``, checked as matplotlib checks them:
    ``(z, mask, x, y, levels)``.
    """
    nargs = len(args)
    if 0 < nargs <= 2:
        z, *args = args
        z = ma.asarray(z)
        x = y = None
    elif 2 < nargs <= 4:
        x, y, z_orig, *args = args
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        z = ma.asarray(z_orig)
        if z.ndim != 2:
            raise TypeError(f"Input z must be 2D, not {z.ndim}D")
        if z.shape[0] < 2 or z.shape[1] < 2:
            raise TypeError(f"Input z must be at least a (2, 2) shaped array, "
                            f"but has shape {z.shape}")
        Ny, Nx = z.shape
        if x.ndim != y.ndim:
            raise TypeError(f"Number of dimensions of x ({x.ndim}) and y "
                            f"({y.ndim}) do not match")
        if x.ndim == 1:
            if x.shape[0] != Nx:
                raise TypeError(f"Length of x ({x.shape[0]}) must match number of "
                                f"columns in z ({Nx})")
            if y.shape[0] != Ny:
                raise TypeError(f"Length of y ({y.shape[0]}) must match number of "
                                f"rows in z ({Ny})")
        elif x.ndim == 2:
            if x.shape != z.shape:
                raise TypeError(
                    f"Shapes of x {x.shape} and z {z.shape} do not match")
            if y.shape != z.shape:
                raise TypeError(
                    f"Shapes of y {y.shape} and z {z.shape} do not match")
        else:
            raise TypeError(f"Inputs x and y must be 1D or 2D, not {x.ndim}D")
    else:
        raise _api.nargs_error(fn, takes="from 1 to 4", given=nargs)
    if z.ndim != 2:
        raise TypeError(f"Input z must be 2D, not {z.ndim}D")
    if z.shape[0] < 2 or z.shape[1] < 2:
        raise TypeError(f"Input z must be at least a (2, 2) shaped array, "
                        f"but has shape {z.shape}")
    levels = kwargs.pop("levels", None)
    if levels is None and args:
        levels = args[0]
    if np.issubdtype(z.dtype, bool) and levels is None:
        levels = [0, .5, 1] if fn == "contourf" else [.5]
    if np.iscomplexobj(z):
        # matplotlib takes the extremes of complex data as floats (its
        # zmax and zmin) before contourpy casts the field, each cast
        # warning that it discards the imaginary part.
        ma.masked_invalid(z, copy=False).max().astype(float)
        ma.masked_invalid(z, copy=False).min().astype(float)
    z = ma.masked_invalid(z.astype(float), copy=False)
    if levels is not None and not isinstance(levels, Integral):
        levels = np.asarray(levels, np.float64)
        if fn == "contourf" and len(levels) < 2:
            raise ValueError("Filled contours require at least 2 levels.")
        if len(levels) > 1 and np.min(np.diff(levels)) <= 0.0:
            raise ValueError("Contour levels must be increasing")
    mask = ma.getmask(z)
    return (np.ma.filled(z, np.nan).astype(float),
            None if mask is ma.nomask or not mask.any() else np.asarray(mask, bool),
            x, y, levels)



# What matplotlib's module also has from its imports, which programs
# import from it.
from contextlib import ExitStack  # noqa: E402, F401
from . import (  # noqa: E402, F401
    artist, cm, font_manager, patches as mpatches, ticker, transforms as mtransforms)
from .lines import Line2D  # noqa: E402, F401
from .text import Text  # noqa: E402, F401
mpl = __import__(__name__.partition('.')[0])  # matplotlib's ``mpl``: the package
