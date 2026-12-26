"""
The interactive side of a figure: the observers of its Axes (matplotlib's
``Figure.add_axobserver``), functions called with the figure whenever its
Axes change (one is added, removed or made current), which the toolbars
use to keep their views; the release of the mouse an Axes grabs when it is
removed; the current Axes (``Figure.gca``, ``sca``), which subfigures
share with their root figure; the hit test of a figure (``contains``);
and, for a root figure, picking, its Axes, and drawing single artists
onto the canvas for blitting (``Figure.draw_artist``).
"""

from . import _handles, cbook
from ._native import figure as _figure
from .axes import Axes


class InteractionMixin:
    """
    The Axes observers, the current Axes and the hit test of `.Figure` and
    `.SubFigure`; a subfigure shares the observers and the current Axes of
    its root figure, as in matplotlib.
    """

    @property
    def _axobservers(self):
        """The `.CallbackRegistry` of the observers."""
        root = self.get_figure(root=True)
        registry = root.__dict__.get("_axobserver_registry")
        if registry is None:
            registry = cbook.CallbackRegistry()
            root.__dict__["_axobserver_registry"] = registry
        return registry

    def _axes_changed(self):
        """Call the observers: the Axes of the figure changed."""
        self._axobservers.process("_axes_change_event", self)

    def sca(self, a):
        """Set the current Axes to be *a* and return *a*."""
        root = self.get_figure(root=True)
        if a not in root.axes:
            # matplotlib's stack of the figure's Axes holds those added.
            raise ValueError("Axes has not been added yet")
        _figure.sca(root._native, a._native)
        self._axes_changed()
        return a

    def _current_axes(self):
        """Return the current Axes without creating a subplot."""
        root = self.get_figure(root=True)
        return _handles.wrap(_figure.current_axes(root._native), Axes, root)

    def gca(self):
        """
        Get the current Axes.

        If there is currently no Axes on this Figure, a new one is created
        using `.Figure.add_subplot`.  (To test whether there is currently an
        Axes on a Figure, check whether ``figure.axes`` is empty.  To test
        whether there is currently a Figure on the pyplot figure stack, check
        whether `.pyplot.get_fignums()` is empty.)
        """
        ax = self._current_axes()
        return ax if ax is not None else self.add_subplot()

    def _axes_removed(self, ax):
        """
        Tell the observers that *ax* was removed and release the mouse if
        *ax* grabs it (matplotlib's ``_remove_axes``).
        """
        self._axes_changed()
        self.get_figure(root=True).canvas.release_mouse(ax)

    def _forget_axobservers(self):
        """Drop the observers (`.Figure.clear` without *keep_observers*)."""
        self.get_figure(root=True).__dict__.pop("_axobserver_registry", None)

    def contains(self, mouseevent):
        """
        Test whether the mouse event occurred on the figure.

        Returns
        -------
            bool, {}
        """
        if self._different_canvas(mouseevent):
            return False, {}
        inside = self.bbox.contains(mouseevent.x, mouseevent.y)
        return inside, {}


class RootFigureMixin:
    """What only a root `.Figure` has of a figure's interactive side:
    adding observers of its Axes, picking, its Axes, and drawing an artist
    alone."""

    def add_axobserver(self, func):
        """Whenever the Axes state change, ``func(self)`` will be called."""
        # Connect a wrapper lambda and not func itself, to avoid it being
        # weakref-collected.
        self._axobservers.connect("_axes_change_event", lambda arg: func(arg))

    def pick(self, mouseevent):
        if not self.canvas.widgetlock.locked():
            super().pick(mouseevent)

    @property
    def axes(self):
        """
        List of Axes in the Figure. You can access and modify the Axes in the
        Figure through this list.

        Do not modify the list itself. Instead, use `~Figure.add_axes`,
        `~.Figure.add_subplot` or `~.Figure.delaxes` to add or remove an Axes.

        Note: The `.Figure.axes` property and `~.Figure.get_axes` method are
        equivalent.
        """
        return self._listed_axes()

    get_axes = axes.fget

    def draw_artist(self, a):
        """
        Draw `.Artist` *a* only.
        """
        a.draw(self.canvas.get_renderer())
