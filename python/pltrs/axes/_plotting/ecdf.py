"""
Empirical cumulative distribution functions: `~.Axes.ecdf`.
"""

import numpy as np

from ... import _docstring
from ... import _api, cbook, lines as mlines
from ..._native import plotting as _plotting
from ..._preprocess import _preprocess_data
from ... import _lazy_imports
from ..._program_classes import takes_any_from_program
from ._helpers import wrap

_composed_reference = _lazy_imports.module(globals(), "._composed_reference")


def _plain(x, weights):
    """Are the inputs nonempty numeric vectors with usable weights?"""
    def numbers(values):
        return (isinstance(values, np.ndarray) and values.ndim == 1
                and values.dtype.kind in "biuf" and values.size > 0)

    if not numbers(x):
        return False
    return weights is None or (
        numbers(weights) and weights.shape == x.shape and not np.ma.isMaskedArray(weights)
        and bool(np.isfinite(weights).all()) and weights.sum() != 0)


class EcdfMixin:
    """`ecdf`."""

    @_preprocess_data(replace_names=["x", "weights"], label_namer="x")
    @_docstring.interpd
    def ecdf(self, x, weights=None, *, complementary=False,
             orientation="vertical", compress=False, **kwargs):
        """
        Compute and plot the empirical cumulative distribution function of *x*.

        .. versionadded:: 3.8

        Parameters
        ----------
        x : 1d array-like
            The input data.  Infinite entries are kept (and move the relevant
            end of the ecdf from 0/1), but NaNs and masked values are errors.

        weights : 1d array-like or None, default: None
            The weights of the entries; must have the same shape as *x*.
            Weights corresponding to NaN data points are dropped, and then the
            remaining weights are normalized to sum to 1.  If unset, all
            entries have the same weight.

        complementary : bool, default: False
            Whether to plot a cumulative distribution function, which increases
            from 0 to 1 (the default), or a complementary cumulative
            distribution function, which decreases from 1 to 0.

        orientation : {"vertical", "horizontal"}, default: "vertical"
            Whether the entries are plotted along the x-axis ("vertical", the
            default) or the y-axis ("horizontal").  This parameter takes the
            same values as in `~.Axes.hist`.

        compress : bool, default: False
            Whether multiple entries with the same values are grouped together
            (with a summed weight) before plotting.  This is mainly useful if
            *x* contains many identical data points, to decrease the rendering
            complexity of the plot. If *x* contains no duplicate points, this
            has no effect and just uses some time and memory.

        Other Parameters
        ----------------
        data : indexable object, optional
            DATA_PARAMETER_PLACEHOLDER

        **kwargs
            Keyword arguments control the `.Line2D` properties:

            %(Line2D:kwdoc)s

        Returns
        -------
        `.Line2D`

        Notes
        -----
        The ecdf plot can be thought of as a cumulative histogram with one bin
        per data entry; i.e. it reports on the entire dataset without any
        arbitrary binning.

        If *x* contains NaNs or masked entries, either remove them first from
        the array (if they should not taken into account), or replace them by
        -inf or +inf (if they should be sorted at the beginning or the end of
        the array).
        """
        if takes_any_from_program(type(self), ('plot',)) or not _plain(x, weights):
            return _composed_reference.ecdf(self, x, weights, complementary=complementary,
                orientation=orientation, compress=compress, **kwargs)
        _api.check_in_list(["horizontal", "vertical"], orientation=orientation)
        if "drawstyle" in kwargs or "ds" in kwargs:
            raise TypeError("Cannot pass 'drawstyle' or 'ds' to ecdf()")
        if np.ma.getmask(x).any():
            raise ValueError("ecdf() does not support masked entries")
        if np.isnan(x).any():
            raise ValueError("ecdf() does not support NaNs")
        horizontal = orientation == "horizontal"
        if x.dtype == np.float64 and (weights is None or weights.dtype == np.float64):
            native = _plotting.ecdf(
                self._native, np.asarray(x), weights,
                (bool(complementary), horizontal, bool(compress)),
                mlines._native_kwargs(cbook.normalize_kwargs(kwargs, mlines.Line2D)))
            line = wrap(self, native, mlines.Line2D)
        else:
            # Converting to double before sorting can merge distinct integers.
            values, cdf = _composed_reference.ecdf_values(np.asarray(x), weights, compress)
            if complementary:
                values = np.concatenate((values, values[-1:]))
                cdf = np.concatenate(([1], 1 - cdf))
            else:
                values = np.concatenate((values[:1], values))
                cdf = np.concatenate(([0], cdf))
            coords = (cdf, values) if horizontal else (values, cdf)
            style = "steps-pre" if horizontal != bool(complementary) else "steps-post"
            line, = self.plot(*coords, drawstyle=style, **kwargs)
        # The sticky edges as matplotlib's list holds them.
        sticky = line.sticky_edges.y if orientation == "vertical" else line.sticky_edges.x
        sticky[:] = [0, 1]
        return line
