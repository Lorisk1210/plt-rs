"""
Numerical Python functions written for compatibility with MATLAB
commands with the same names (matplotlib's ``mlab``): spectral estimates,
detrending and kernel density estimation.

pltrs (Rust) computes them (``pltrs::mlab``); the functions here keep matplotlib's
signatures and defaults.

Spectral functions
------------------
`cohere`
    Coherence (normalized cross spectral density)
`csd`
    Cross spectral density using Welch's average periodogram
`detrend`
    Remove the mean or best fit line from an array
`psd`
    Power spectral density using Welch's average periodogram
`specgram`
    Spectrogram (spectrum over segments of time)
`complex_spectrum`
    Return the complex-valued frequency spectrum of a signal
`magnitude_spectrum`
    Return the magnitude of the frequency spectrum of a signal
`angle_spectrum`
    Return the angle (wrapped phase) of the frequency spectrum of a signal
`phase_spectrum`
    Return the phase (unwrapped angle) of the frequency spectrum of a signal
`detrend_mean`
    Remove the mean from a line.
`detrend_linear`
    Remove the best fit line from a line.
`detrend_none`
    Return the original line.
"""

import functools
from numbers import Integral, Number

import numpy as np

from . import _docstring
from . import _api, cbook
from ._native import mlab as _mlab



def window_hanning(x):
    """
    Return *x* times the Hanning (or Hann) window of len(*x*).

    See Also
    --------
    window_none : Another window algorithm.
    """
    return np.hanning(len(x))*x


def window_none(x):
    """
    No window function; simply return *x*.

    See Also
    --------
    window_hanning : Another window algorithm.
    """
    return x


def detrend(x, key=None, axis=None):
    """
    Return *x* with its trend removed.

    Parameters
    ----------
    x : array or sequence
        Array or sequence containing the data.

    key : {'default', 'constant', 'mean', 'linear', 'none'} or function
        The detrending algorithm to use. 'default', 'mean', and 'constant' are
        the same as `detrend_mean`. 'linear' is the same as `detrend_linear`.
        'none' is the same as `detrend_none`. The default is 'mean'. See the
        corresponding functions for more details regarding the algorithms. Can
        also be a function that carries out the detrend operation.

    axis : int
        The axis along which to do the detrending.

    See Also
    --------
    detrend_mean : Implementation of the 'mean' algorithm.
    detrend_linear : Implementation of the 'linear' algorithm.
    detrend_none : Implementation of the 'none' algorithm.
    """
    if key is None or key in ['constant', 'mean', 'default']:
        return detrend(x, key=detrend_mean, axis=axis)
    elif key == 'linear':
        return detrend(x, key=detrend_linear, axis=axis)
    elif key == 'none':
        return detrend(x, key=detrend_none, axis=axis)
    elif callable(key):
        x = np.asarray(x)
        if axis is not None and axis + 1 > x.ndim:
            raise ValueError(f'axis(={axis}) out of bounds')
        if (axis is None and x.ndim == 0) or (not axis and x.ndim == 1):
            return key(x)
        if (key is _NATIVE_LINEAR and isinstance(axis, Integral)
                and -x.ndim <= axis < x.ndim and x.shape[axis] > 1
                and _computed_natively(x, axis)):
            # Fit one signal per row. Like apply_along_axis, keep the
            # samples of each signal contiguous in the result.
            signals = np.moveaxis(x, axis, -1)
            rows = signals.reshape(-1, signals.shape[-1])
            result = _detrend(rows, "linear", 1)
            return np.moveaxis(result.reshape(signals.shape), -1, axis)
        # try to use the 'axis' argument if the function supports it,
        # otherwise use apply_along_axis to do it
        try:
            return key(x, axis=axis)
        except TypeError:
            return np.apply_along_axis(key, axis=axis, arr=x)
    else:
        raise ValueError(
            f"Unknown value for key: {key!r}, must be one of: 'default', "
            f"'constant', 'mean', 'linear', or a function")


def detrend_mean(x, axis=None):
    """
    Return *x* minus the mean(*x*).

    Parameters
    ----------
    x : array or sequence
        Array or sequence containing the data
        Can have any dimensionality

    axis : int
        The axis along which to take the mean.  See `numpy.mean` for a
        description of this argument.

    See Also
    --------
    detrend_linear : Another detrend algorithm.
    detrend_none : Another detrend algorithm.
    detrend : A wrapper around all the detrend algorithms.
    """
    x = np.asarray(x)

    if axis is not None and axis+1 > x.ndim:
        raise ValueError('axis(=%s) out of bounds' % axis)

    if _computed_natively(x, axis):
        return _detrend(x, "mean", axis)
    return x - x.mean(axis, keepdims=True)


def detrend_none(x, axis=None):
    """
    Return *x*: no detrending.

    Parameters
    ----------
    x : any object
        An object containing the data

    axis : int
        This parameter is ignored.
        It is included for compatibility with detrend_mean

    See Also
    --------
    detrend_mean : Another detrend algorithm.
    detrend_linear : Another detrend algorithm.
    detrend : A wrapper around all the detrend algorithms.
    """
    return x


def detrend_linear(y):
    """
    Return *x* minus best fit line; 'linear' detrending.

    Parameters
    ----------
    y : 0-D or 1-D array or sequence
        Array or sequence containing the data

    See Also
    --------
    detrend_mean : Another detrend algorithm.
    detrend_none : Another detrend algorithm.
    detrend : A wrapper around all the detrend algorithms.
    """
    y = np.asarray(y)

    if y.ndim > 1:
        raise ValueError('y cannot have ndim > 1')

    # short-circuit 0-D array.
    if not y.ndim:
        return np.array(0., dtype=y.dtype)

    # numpy warns of the slope of one value (0 / 0).
    if y.size > 1 and _computed_natively(y, None):
        return _detrend(y, "linear", None)
    x = np.arange(y.size, dtype=float)

    C = np.cov(x, y, bias=1)
    b = C[0, 1]/C[0, 0]

    a = y.mean() - b*x.mean()
    return y - (b*x + a)


# A program can replace the public detrend_linear function.
_NATIVE_LINEAR = detrend_linear

#: The detrend functions pltrs (Rust) implements, by the name it knows them by.
_DETREND_FUNCTIONS = {detrend_none: "none", detrend_mean: "mean",
                      detrend_linear: "linear"}


def _detrend_name(key):
    """The pltrs (Rust) name of the detrend method *key*, or None for a function
    pltrs (Rust) does not know (or an invalid key)."""
    if key is None or cbook._str_equal(key, "default") or cbook._str_equal(
            key, "constant") or cbook._str_equal(key, "mean"):
        return "mean"
    if cbook._str_equal(key, "linear") or cbook._str_equal(key, "none"):
        return key
    if callable(key):
        return _DETREND_FUNCTIONS.get(key)
    return None


def _computed_natively(x, axis):
    """Whether pltrs (Rust) detrends the array *x* along *axis* as numpy's
    arithmetic does in matplotlib's: finite integers or doubles, at least
    one, along an integer axis (or all of them). Anything else (other
    dtypes, NaN, nothing, an axis of no integer) is computed with numpy, for
    its result types, errors and warnings."""
    return ((x.dtype.kind in "iu" or x.dtype == np.float64) and x.size > 0
            and (axis is None or isinstance(axis, Integral))
            and bool(np.isfinite(x).all()))


def _detrend(x, name, axis):
    """*x* (an array-like of any dtype) detrended by pltrs (Rust)'s *name*."""
    x = np.asarray(x)
    return _mlab.detrend(np.asarray(x, dtype=float), name, axis).astype(
        np.result_type(x.dtype, float), copy=False)


def _signal(x):
    """The ``(re, im)`` form of the signal *x* for the native functions."""
    if np.iscomplexobj(x):
        return np.ascontiguousarray(x.real, float), np.ascontiguousarray(x.imag, float)
    return np.asarray(x, float), None


def _window_spec(window, nfft, dtype):
    """The native form of the window *window* of segments of *nfft*."""
    if window is None or window is window_hanning:
        return "hanning"
    if window is window_none:
        return "none"
    if not np.iterable(window):
        window = window(np.ones(nfft, dtype))
    return np.real(np.asarray(window))


def _detrend_spec(detrend_func):
    """The native form of the detrend method *detrend_func*."""
    if detrend_func is None:
        return "none"
    name = _detrend_name(detrend_func)
    if name is not None:
        return name
    if callable(detrend_func):
        return detrend_func
    raise ValueError(
        f"Unknown value for key: {detrend_func!r}, must be one of: 'default', "
        f"'constant', 'mean', 'linear', or a function")


def _spectral_helper(x, y=None, NFFT=None, Fs=None, detrend_func=None,
                     window=None, noverlap=None, pad_to=None,
                     sides=None, scale_by_freq=None, mode=None):
    """
    Private helper implementing the common parts between the psd, csd,
    spectrogram and complex, magnitude, angle, and phase spectrums.
    """
    # pltrs (Rust) computes the spectrum; matplotlib's computation gives it
    # for arguments pltrs (Rust) cannot take as they are, and runs for its
    # errors where pltrs (Rust) refuses them (see `.axes._plotting.spectral`).
    from . import _mlab_reference
    from .axes._plotting.spectral import _as_matplotlib, _plain
    signals = (x,) if y is None or y is x else (x, y)

    def reference():
        return _mlab_reference.spectral_helper(x, y, NFFT, Fs, detrend_func, window,
                                               noverlap, pad_to, sides, scale_by_freq,
                                               mode)

    if not (_plain(signals, (NFFT, noverlap, pad_to), Fs, window)
            and all(np.isfinite(signal).all() for signal in signals)):
        # Computed as matplotlib computes it, which pltrs (Rust) does not
        # for such arguments (nor with numpy's warnings of what is no
        # finite number).
        return reference()
    return _as_matplotlib(
        lambda: _native_spectral_helper(x, y, NFFT, Fs, detrend_func, window,
                                        noverlap, pad_to, sides, scale_by_freq, mode),
        reference, True)


def _native_spectral_helper(x, y, NFFT, Fs, detrend_func, window, noverlap,
                            pad_to, sides, scale_by_freq, mode):
    """`_spectral_helper` as pltrs (Rust) computes it."""
    # The checks for if y is x are so that we can use the same function to
    # implement the core of psd(), csd(), and spectrogram() without doing
    # extra calculations.  We return the unaveraged Pxy, freqs, and t.
    same_data = y is None or y is x
    if Fs is None:
        Fs = 2
    if noverlap is None:
        noverlap = 0
    if NFFT is None:
        NFFT = 256
    if not (0 <= noverlap < NFFT):
        raise ValueError('noverlap must be less than NFFT')
    if mode is None or mode == 'default':
        mode = 'psd'
    _api.check_in_list(
        ['default', 'psd', 'complex', 'magnitude', 'angle', 'phase'],
        mode=mode)
    if not same_data and mode != 'psd':
        raise ValueError("x and y must be equal if mode is not 'psd'")
    x = np.asarray(x)
    if sides is None:
        sides = 'default'
    _api.check_in_list(['default', 'onesided', 'twosided'], sides=sides)
    if pad_to is None:
        pad_to = NFFT
    if mode != 'psd':
        scale_by_freq = False
    elif scale_by_freq is None:
        scale_by_freq = True
    options = {
        "NFFT": NFFT, "Fs": Fs, "noverlap": noverlap, "pad_to": pad_to,
        "sides": sides, "scale_by_freq": scale_by_freq,
        "detrend": _detrend_spec(detrend_func),
        "window": _window_spec(window, NFFT, x.dtype),
    }
    (re, im), freqs, t = _mlab.spectral_helper(
        _signal(x), None if same_data else _signal(np.asarray(y)), options, mode)
    result = re + 1j * im if mode in ('psd', 'complex') else re
    # matplotlib's spectra are laid out frequency first (its transform keeps
    # the Fortran order of the segment view), which decides how numpy sums
    # them, as in the segment mean of `csd`.
    return np.asfortranarray(result), freqs, t


def _single_spectrum_helper(
        mode, x, Fs=None, window=None, pad_to=None, sides=None):
    """
    Private helper implementing the commonality between the complex, magnitude,
    angle, and phase spectrums.
    """
    _api.check_in_list(['complex', 'magnitude', 'angle', 'phase'], mode=mode)

    if pad_to is None:
        pad_to = len(x)

    spec, freqs, _ = _spectral_helper(x=x, y=None, NFFT=len(x), Fs=Fs,
                                      detrend_func=detrend_none, window=window,
                                      noverlap=0, pad_to=pad_to,
                                      sides=sides,
                                      scale_by_freq=False,
                                      mode=mode)
    if mode != 'complex':
        spec = spec.real

    if spec.ndim == 2 and spec.shape[1] == 1:
        spec = spec[:, 0]

    return spec, freqs


_docstring.interpd.register(
    Spectral="""\
Fs : float, default: 2
    The sampling frequency (samples per time unit).  It is used to calculate
    the Fourier frequencies, *freqs*, in cycles per time unit.

window : callable or ndarray, default: `.window_hanning`
    A function or a vector of length *NFFT*.  To create window vectors see
    `.window_hanning`, `.window_none`, `numpy.blackman`, `numpy.hamming`,
    `numpy.bartlett`, `scipy.signal`, `scipy.signal.get_window`, etc.  If a
    function is passed as the argument, it must take a data segment as an
    argument and return the windowed version of the segment.

sides : {'default', 'onesided', 'twosided'}, optional
    Which sides of the spectrum to return. 'default' is one-sided for real
    data and two-sided for complex data. 'onesided' forces the return of a
    one-sided spectrum, while 'twosided' forces two-sided.""",

    Single_Spectrum="""\
pad_to : int, optional
    The number of points to which the data segment is padded when performing
    the FFT.  While not increasing the actual resolution of the spectrum (the
    minimum distance between resolvable peaks), this can give more points in
    the plot, allowing for more detail. This corresponds to the *n* parameter
    in the call to `~numpy.fft.fft`.  The default is None, which sets *pad_to*
    equal to the length of the input signal (i.e. no padding).""",

    PSD="""\
pad_to : int, optional
    The number of points to which the data segment is padded when performing
    the FFT.  This can be different from *NFFT*, which specifies the number
    of data points used.  While not increasing the actual resolution of the
    spectrum (the minimum distance between resolvable peaks), this can give
    more points in the plot, allowing for more detail. This corresponds to
    the *n* parameter in the call to `~numpy.fft.fft`. The default is None,
    which sets *pad_to* equal to *NFFT*

NFFT : int, default: 256
    The number of data points used in each block for the FFT.  A power 2 is
    most efficient.  This should *NOT* be used to get zero padding, or the
    scaling of the result will be incorrect; use *pad_to* for this instead.

detrend : {'none', 'mean', 'linear'} or callable, default: 'none'
    The function applied to each segment before fft-ing, designed to remove
    the mean or linear trend.  Unlike in MATLAB, where the *detrend* parameter
    is a vector, in Matplotlib it is a function.  The :mod:`~matplotlib.mlab`
    module defines `.detrend_none`, `.detrend_mean`, and `.detrend_linear`,
    but you can use a custom function as well.  You can also use a string to
    choose one of the functions: 'none' calls `.detrend_none`. 'mean' calls
    `.detrend_mean`. 'linear' calls `.detrend_linear`.

scale_by_freq : bool, default: True
    Whether the resulting density values should be scaled by the scaling
    frequency, which gives density in units of 1/Hz.  This allows for
    integration over the returned frequency values.  The default is True for
    MATLAB compatibility.""")


@_docstring.interpd
def psd(x, NFFT=None, Fs=None, detrend=None, window=None,
        noverlap=None, pad_to=None, sides=None, scale_by_freq=None):
    r"""
    Compute the power spectral density.

    The power spectral density :math:`P_{xx}` by Welch's average
    periodogram method.  The vector *x* is divided into *NFFT* length
    segments.  Each segment is detrended by function *detrend* and
    windowed by function *window*.  *noverlap* gives the length of
    the overlap between segments.  The :math:`|\mathrm{fft}(i)|^2`
    of each segment :math:`i` are averaged to compute :math:`P_{xx}`.

    If len(*x*) < *NFFT*, it will be zero padded to *NFFT*.

    Parameters
    ----------
    x : 1-D array or sequence
        Array or sequence containing the data

    %(Spectral)s

    %(PSD)s

    noverlap : int, default: 0 (no overlap)
        The number of points of overlap between segments.

    Returns
    -------
    Pxx : 1-D array
        The values for the power spectrum :math:`P_{xx}` (real valued)

    freqs : 1-D array
        The frequencies corresponding to the elements in *Pxx*

    References
    ----------
    Bendat & Piersol -- Random Data: Analysis and Measurement Procedures, John
    Wiley & Sons (1986)

    See Also
    --------
    specgram
        `specgram` differs in the default overlap; in not returning the mean of
        the segment periodograms; and in returning the times of the segments.

    magnitude_spectrum : returns the magnitude spectrum.

    csd : returns the spectral density between two signals.
    """
    Pxx, freqs = csd(x=x, y=None, NFFT=NFFT, Fs=Fs, detrend=detrend,
                     window=window, noverlap=noverlap, pad_to=pad_to,
                     sides=sides, scale_by_freq=scale_by_freq)
    return Pxx.real, freqs


@_docstring.interpd
def csd(x, y, NFFT=None, Fs=None, detrend=None, window=None,
        noverlap=None, pad_to=None, sides=None, scale_by_freq=None):
    """
    Compute the cross-spectral density.

    The cross spectral density :math:`P_{xy}` by Welch's average
    periodogram method.  The vectors *x* and *y* are divided into
    *NFFT* length segments.  Each segment is detrended by function
    *detrend* and windowed by function *window*.  *noverlap* gives
    the length of the overlap between segments.  The product of
    the direct FFTs of *x* and *y* are averaged over each segment
    to compute :math:`P_{xy}`, with a scaling to correct for power
    loss due to windowing.

    If len(*x*) < *NFFT* or len(*y*) < *NFFT*, they will be zero
    padded to *NFFT*.

    Parameters
    ----------
    x, y : 1-D arrays or sequences
        Arrays or sequences containing the data

    %(Spectral)s

    %(PSD)s

    noverlap : int, default: 0 (no overlap)
        The number of points of overlap between segments.

    Returns
    -------
    Pxy : 1-D array
        The values for the cross spectrum :math:`P_{xy}` before scaling (real
        valued)

    freqs : 1-D array
        The frequencies corresponding to the elements in *Pxy*

    References
    ----------
    Bendat & Piersol -- Random Data: Analysis and Measurement Procedures, John
    Wiley & Sons (1986)

    See Also
    --------
    psd : equivalent to setting ``y = x``.
    """
    if NFFT is None:
        NFFT = 256
    Pxy, freqs, _ = _spectral_helper(x=x, y=y, NFFT=NFFT, Fs=Fs,
                                     detrend_func=detrend, window=window,
                                     noverlap=noverlap, pad_to=pad_to,
                                     sides=sides, scale_by_freq=scale_by_freq,
                                     mode='psd')

    if Pxy.ndim == 2:
        if Pxy.shape[1] > 1:
            Pxy = Pxy.mean(axis=1)
        else:
            Pxy = Pxy[:, 0]
    return Pxy, freqs


complex_spectrum = functools.partial(_single_spectrum_helper, "complex")
complex_spectrum.__doc__ = "Compute the complex-valued frequency spectrum of *x*."
magnitude_spectrum = functools.partial(_single_spectrum_helper, "magnitude")
magnitude_spectrum.__doc__ = (
    "Compute the magnitude (absolute value) of the frequency spectrum of *x*.")
angle_spectrum = functools.partial(_single_spectrum_helper, "angle")
angle_spectrum.__doc__ = (
    "Compute the angle of the frequency spectrum (wrapped phase spectrum) of *x*.")
phase_spectrum = functools.partial(_single_spectrum_helper, "phase")
phase_spectrum.__doc__ = (
    "Compute the phase of the frequency spectrum (unwrapped phase spectrum) of *x*.")


@_docstring.interpd
def specgram(x, NFFT=None, Fs=None, detrend=None, window=None,
             noverlap=None, pad_to=None, sides=None, scale_by_freq=None,
             mode=None):
    """
    Compute a spectrogram.

    Compute and plot a spectrogram of data in *x*.  Data are split into
    *NFFT* length segments and the spectrum of each section is
    computed.  The windowing function *window* is applied to each
    segment, and the amount of overlap of each segment is
    specified with *noverlap*.

    Parameters
    ----------
    x : array-like
        1-D array or sequence.

    %(Spectral)s

    %(PSD)s

    noverlap : int, default: 128
        The number of points of overlap between blocks.
    mode : str, default: 'psd'
        What sort of spectrum to use:
            'psd'
                Returns the power spectral density.
            'complex'
                Returns the complex-valued frequency spectrum.
            'magnitude'
                Returns the magnitude spectrum.
            'angle'
                Returns the phase spectrum without unwrapping.
            'phase'
                Returns the phase spectrum with unwrapping.

    Returns
    -------
    spectrum : array-like
        2D array, columns are the periodograms of successive segments.

    freqs : array-like
        1-D array, frequencies corresponding to the rows in *spectrum*.

    t : array-like
        1-D array, the times corresponding to midpoints of segments
        (i.e the columns in *spectrum*).

    See Also
    --------
    psd : differs in the overlap and in the return values.
    complex_spectrum : similar, but with complex valued frequencies.
    magnitude_spectrum : similar single segment when *mode* is 'magnitude'.
    angle_spectrum : similar to single segment when *mode* is 'angle'.
    phase_spectrum : similar to single segment when *mode* is 'phase'.

    Notes
    -----
    *detrend* and *scale_by_freq* only apply when *mode* is set to 'psd'.

    """
    if noverlap is None:
        noverlap = 128  # default in _spectral_helper() is noverlap = 0
    if NFFT is None:
        NFFT = 256  # same default as in _spectral_helper()
    if len(x) <= NFFT:
        _api.warn_external("Only one segment is calculated since parameter "
                           f"NFFT (={NFFT}) >= signal length (={len(x)}).")

    spec, freqs, t = _spectral_helper(x=x, y=None, NFFT=NFFT, Fs=Fs,
                                      detrend_func=detrend, window=window,
                                      noverlap=noverlap, pad_to=pad_to,
                                      sides=sides,
                                      scale_by_freq=scale_by_freq,
                                      mode=mode)

    if mode != 'complex':
        spec = spec.real  # Needed since helper implements generically

    return spec, freqs, t


@_docstring.interpd
def cohere(x, y, NFFT=256, Fs=2, detrend=detrend_none, window=window_hanning,
           noverlap=0, pad_to=None, sides='default', scale_by_freq=None):
    r"""
    The coherence between *x* and *y*.  Coherence is the normalized
    cross spectral density:

    .. math::

        C_{xy} = \frac{|P_{xy}|^2}{P_{xx}P_{yy}}

    Parameters
    ----------
    x, y
        Array or sequence containing the data

    %(Spectral)s

    %(PSD)s

    noverlap : int, default: 0 (no overlap)
        The number of points of overlap between segments.

    Returns
    -------
    Cxy : 1-D array
        The coherence vector.
    freqs : 1-D array
            The frequencies for the elements in *Cxy*.

    See Also
    --------
    :func:`psd`, :func:`csd` :
        For information about the methods used to compute :math:`P_{xy}`,
        :math:`P_{xx}` and :math:`P_{yy}`.
    """
    if len(x) < 2 * NFFT:
        raise ValueError(
            "Coherence is calculated by averaging over *NFFT* length "
            "segments.  Your signal is too short for your choice of *NFFT*.")
    Pxx, f = psd(x, NFFT, Fs, detrend, window, noverlap, pad_to, sides,
                 scale_by_freq)
    Pyy, f = psd(y, NFFT, Fs, detrend, window, noverlap, pad_to, sides,
                 scale_by_freq)
    Pxy, f = csd(x, y, NFFT, Fs, detrend, window, noverlap, pad_to, sides,
                 scale_by_freq)
    Cxy = np.abs(Pxy) ** 2 / (Pxx * Pyy)
    return Cxy, f


def _kde_covariance(dataset, factor, num_dp):
    """Compute the covariance of a `GaussianKDE` of *dataset*, with the
    bandwidth *factor*, as matplotlib does, for numpy's errors and warnings
    with data that are no finite numbers."""
    data_covariance = np.atleast_2d(np.cov(dataset, rowvar=1, bias=False))
    data_inv_cov = np.linalg.inv(data_covariance)
    covariance = data_covariance * factor ** 2
    data_inv_cov / factor ** 2
    np.sqrt(np.linalg.det(2 * np.pi * covariance)) * num_dp


class GaussianKDE:
    """
    Representation of a kernel-density estimate using Gaussian kernels.

    Parameters
    ----------
    dataset : array-like
        Datapoints to estimate from. In case of univariate data this is a 1-D
        array, otherwise a 2D array with shape (# of dims, # of data).
    bw_method : {'scott', 'silverman'} or float or callable, optional
        The method used to calculate the estimator bandwidth.  If a
        float, this will be used directly as `!kde.factor`.  If a
        callable, it should take a `GaussianKDE` instance as only
        parameter and return a float. If None (default), 'scott' is used.

    Attributes
    ----------
    dataset : ndarray
        The dataset passed to the constructor.
    dim : int
        Number of dimensions.
    num_dp : int
        Number of datapoints.
    factor : float
        The bandwidth factor, obtained from `~GaussianKDE.covariance_factor`, with which
        the covariance matrix is multiplied.
    covariance : ndarray
        The covariance matrix of *dataset*, scaled by the calculated bandwidth
        (`!kde.factor`).
    inv_cov : ndarray
        The inverse of *covariance*.

    Methods
    -------
    kde.evaluate(points) : ndarray
        Evaluate the estimated pdf on a provided set of points.
    kde(points) : ndarray
        Same as kde.evaluate(points)
    """

    def __init__(self, dataset, bw_method=None):
        self.dataset = np.atleast_2d(dataset)
        if not np.array(self.dataset).size > 1:
            raise ValueError("`dataset` input should have multiple elements.")

        self.dim, self.num_dp = np.array(self.dataset).shape

        if bw_method is None:
            pass
        elif cbook._str_equal(bw_method, 'scott'):
            self.covariance_factor = self.scotts_factor
        elif cbook._str_equal(bw_method, 'silverman'):
            self.covariance_factor = self.silverman_factor
        elif isinstance(bw_method, Number):
            self._bw_method = 'use constant'
            self.covariance_factor = lambda: bw_method
        elif callable(bw_method):
            self._bw_method = bw_method
            self.covariance_factor = lambda: self._bw_method(self)
        else:
            raise ValueError("`bw_method` should be 'scott', 'silverman', a "
                             "scalar or a callable")

        self.factor = self.covariance_factor()
        dataset = np.asarray(self.dataset)
        if not (dataset.dtype.kind in "biuf" and np.isfinite(dataset).all()):
            _kde_covariance(self.dataset, self.factor, self.num_dp)
        self._native = _mlab.gaussian_kde(
            np.asarray(self.dataset, dtype=float), float(self.factor))
        self.covariance, self.inv_cov, self.norm_factor = _mlab.kde_covariance(
            self._native)

    def scotts_factor(self):
        # A numpy float, as matplotlib's ``np.power`` gives it.
        return np.float64(_mlab.bandwidth_factor("scott", self.dim, self.num_dp))

    def silverman_factor(self):
        return np.float64(_mlab.bandwidth_factor("silverman", self.dim, self.num_dp))

    #  Default method to calculate bandwidth, can be overwritten by subclass
    covariance_factor = scotts_factor

    def evaluate(self, points):
        """
        Evaluate the estimated pdf on a set of points.

        Parameters
        ----------
        points : (# of dimensions, # of points)-array
            Alternatively, a (# of dimensions,) vector can be passed in and
            treated as a single point.

        Returns
        -------
        (# of points,)-array
            The values at each point.

        Raises
        ------
        ValueError : if the dimensionality of the input points is different
                     than the dimensionality of the KDE.

        """
        points = np.atleast_2d(points)
        if points.dtype.kind not in "biuf":
            # matplotlib's estimate subtracts the points from the data
            # first (once their dimension is checked), failing as numpy
            # fails on what is no number.
            dim, num_m = points.shape
            if dim == self.dim and num_m:
                if num_m >= self.num_dp:
                    self.dataset[:, 0, np.newaxis] - points
                else:
                    self.dataset - points[:, 0, np.newaxis]
        result = _mlab.kde_evaluate(self._native, np.asarray(points, dtype=float))
        if isinstance(points, np.ma.MaskedArray):
            result = self._estimate_of_masked(points, result)
        return result

    __call__ = evaluate

    def _estimate_of_masked(self, points, result):
        """*result*, the estimate at the masked array *points* (2-D), as
        matplotlib's arithmetic leaves it: its loop over the data (as many
        points as data or more) keeps the estimate masked where a point is;
        its loop over fewer points stores the estimate of each masked one in
        a float array, numpy converting it to NaN with its warning."""
        masked = np.ma.getmaskarray(points).any(axis=0)
        if points.shape[1] >= self.num_dp:
            return np.ma.masked_array(result, mask=masked)
        for index in np.flatnonzero(masked):
            result[index] = np.ma.masked
        return result


# What matplotlib's module also has from its imports, which programs
# import from it.
import sys  # noqa: E402, F401
