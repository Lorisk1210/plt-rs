"""
Matplotlib provides sophisticated date plotting capabilities, standing on the
shoulders of python :mod:`datetime` (matplotlib's ``dates``).

Matplotlib represents dates using floating point numbers specifying the number
of days since a default epoch of 1970-01-01 UTC; for example,
1970-01-01, 06:00 is the floating point number 0.25. The epoch can be changed
with `set_epoch` or :rc:`date.epoch`.

pltrs (Rust) numbers the dates and converts the numbers back (``pltrs::dates``);
Python's `datetime` objects and numpy's ``datetime64`` arrays come in and
out here, with their time zones.
"""

import datetime
import re

import numpy as np

from . import _api, _tick_state, cbook, ticker, units
from ._date_locators import (  # noqa: F401  (matplotlib's dates defines them)
    MO, TU, WE, TH, FR, SA, SU, YEARLY, MONTHLY, WEEKLY, DAILY, HOURLY,
    MINUTELY, SECONDLY, MICROSECONDLY, HOURS_PER_DAY, MIN_PER_HOUR,
    SEC_PER_MIN, MONTHS_PER_YEAR, DAYS_PER_WEEK, DAYS_PER_MONTH,
    DAYS_PER_YEAR, MINUTES_PER_DAY, SEC_PER_HOUR, SEC_PER_DAY, SEC_PER_WEEK,
    MUSECONDS_PER_DAY, AutoDateLocator, DateLocator, DayLocator,
    HourLocator, MicrosecondLocator, MinuteLocator, MonthLocator,
    RRuleLocator, SecondLocator, WeekdayLocator, YearLocator, rrulewrapper)
from ._native import dates as _dates

from dateutil.relativedelta import relativedelta  # noqa: F401  (matplotlib's dates has it)
from dateutil.rrule import rrule  # noqa: F401  (matplotlib's dates has it)
import dateutil  # noqa: F401  (matplotlib's dates has it)

__all__ = ('datestr2num', 'date2num', 'num2date', 'num2timedelta', 'drange',
           'set_epoch', 'get_epoch', 'DateFormatter', 'ConciseDateFormatter',
           'AutoDateFormatter',
           'DateLocator', 'RRuleLocator', 'AutoDateLocator', 'YearLocator',
           'MonthLocator', 'WeekdayLocator', 'DayLocator', 'HourLocator',
           'MinuteLocator', 'SecondLocator', 'MicrosecondLocator',
           'MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU',
           'YEARLY', 'MONTHLY', 'WEEKLY', 'DAILY',
           'HOURLY', 'MINUTELY', 'SECONDLY', 'MICROSECONDLY',
           'DateConverter', 'ConciseDateConverter', 'rrulewrapper', 'UTC')

_UNIX_EPOCH = datetime.datetime(1970, 1, 1)
_UNIX_ORDINAL = _UNIX_EPOCH.toordinal()
EPOCH_OFFSET = float(_UNIX_ORDINAL)
# EPOCH_OFFSET is not used by matplotlib

MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, SATURDAY, SUNDAY = (
    MO, TU, WE, TH, FR, SA, SU)
WEEKDAYS = (MONDAY, TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, SATURDAY, SUNDAY)

UTC = datetime.timezone.utc
_UNIX_EPOCH_UTC = _UNIX_EPOCH.replace(tzinfo=UTC)


def _rc(key):
    """The rcParam *key* (imported when first needed)."""
    from . import rcParams
    return rcParams._get(key)


def _get_tzinfo(tz=None):
    """
    Generate `~datetime.tzinfo` from a string or return `~datetime.tzinfo`.
    If None, retrieve the preferred timezone from the rcParams dictionary.
    """
    tz = _rc('timezone') if tz is None else tz
    if tz == 'UTC':
        return UTC
    if isinstance(tz, str):
        import dateutil.tz
        tzinfo = dateutil.tz.gettz(tz)
        if tzinfo is None:
            raise ValueError(f"{tz} is not a valid timezone as parsed by"
                             " dateutil.tz.gettz.")
        return tzinfo
    if isinstance(tz, datetime.tzinfo):
        return tz
    raise TypeError(f"tz must be string or tzinfo subclass, not {tz!r}.")


def _reset_epoch_test_example():
    """
    Reset the Matplotlib date epoch so it can be set again.

    Only for use in tests and examples.
    """
    _dates.reset_epoch()


def set_epoch(epoch):
    """
    Set the epoch (origin for dates) for datetime calculations.

    The default epoch is :rc:`date.epoch`.

    If microsecond accuracy is desired, the date being plotted needs to be
    within approximately 70 years of the epoch. Matplotlib internally
    represents dates as days since the epoch, so floating point dynamic
    range needs to be within a factor of 2^52.

    `~.dates.set_epoch` must be called before any dates are converted
    (i.e. near the import section) or a RuntimeError will be raised.

    See also :doc:`/gallery/ticks/date_precision_and_epochs`.

    Parameters
    ----------
    epoch : str
        valid UTC date parsable by `numpy.datetime64` (do not include
        timezone).

    """
    _dates.set_epoch(str(epoch))


def get_epoch():
    """
    Get the epoch used by `.dates`.

    Returns
    -------
    epoch : str
        String for the epoch (parsable by `numpy.datetime64`).
    """
    return _dates.get_epoch()


def _dt64_to_ordinalf(d):
    """
    Convert a `numpy.ndarray` of np.datetime64 to
    Gregorian date as UTC float relative to the epoch (see `.get_epoch`).
    Roundoff is float64 precision.  Practically: microseconds for dates
    between 290301 BC, 294241 AD, milliseconds for larger dates
    (see `numpy.datetime64`).
    """
    # numpy splits the instants into whole seconds and nanoseconds, with
    # its own rounding and range (finer units than nanoseconds lose the
    # rest); pltrs (Rust) numbers them.
    dseconds = d.astype('datetime64[s]')
    extra = (d - dseconds).astype('timedelta64[ns]')
    return _dates.instants_to_num(np.ascontiguousarray(dseconds.view(np.int64)),
                                  np.ascontiguousarray(extra.view(np.int64)),
                                  np.ascontiguousarray(np.isnat(d)))


def _unpack_dates(d):
    """Get UTC dates from pandas without making a Timestamp for each date."""
    import sys
    import types

    pd = sys.modules.get('pandas')
    # Read only classes that pandas has already loaded.
    if (type(pd) is types.ModuleType
            and (type(d) is vars(pd).get('DatetimeIndex')
                 or type(d) is vars(pd).get('Series'))
            and type(d.dtype) is vars(pd).get('DatetimeTZDtype')
            and d.size and 'to_numpy' not in vars(d)
            and type(d).to_numpy is pd.Index.to_numpy):
        from zoneinfo import ZoneInfo
        # Other zones can run user code when pandas creates each Timestamp.
        zone = type(d.dtype.tz)
        if zone is datetime.timezone or zone is ZoneInfo:
            utc = d.to_numpy(dtype=f'datetime64[{d.dtype.unit}]')
            # Use full years inside the nanosecond range. Local time can
            # overflow at either end. NaT also fails these comparisons.
            if utc.min() >= np.datetime64('1678') and utc.max() < np.datetime64('2262'):
                # The object path drops fractions of a microsecond.
                return utc.astype('datetime64[us]', copy=False)
    return cbook._unpack_to_numpy(d)


def date2num(d):
    """
    Convert datetime objects to Matplotlib dates.

    Parameters
    ----------
    d : `datetime.datetime` or `numpy.datetime64` or sequences of these

    Returns
    -------
    float or sequence of floats
        Number of days since the epoch.  See `.get_epoch` for the
        epoch, which can be changed by :rc:`date.epoch` or `.set_epoch`.  If
        the epoch is "1970-01-01T00:00:00" (default) then noon Jan 1 1970
        ("1970-01-01T12:00:00") returns 0.5.

    Notes
    -----
    The Gregorian calendar is assumed; this is not universal practice.
    For details see the module docstring.
    """
    # Pass whole Unix seconds and nanoseconds separately, as in
    # _dt64_to_ordinalf. Rust subtracts the configured epoch.
    if type(d) is datetime.date:
        days = d.toordinal() - _UNIX_ORDINAL
        return np.float64(_dates.instant_to_num(days * 86_400, 0))
    if type(d) is datetime.datetime:
        if d.tzinfo is None:
            delta = d - _UNIX_EPOCH
        else:
            delta = d.astimezone(UTC) - _UNIX_EPOCH_UTC
        seconds = delta.days * 86_400 + delta.seconds
        return np.float64(_dates.instant_to_num(seconds, delta.microseconds * 1000))

    # Unpack in case of e.g. Pandas or xarray object
    d = _unpack_dates(d)

    # make an iterable, but save state to unpack later:
    iterable = np.iterable(d)
    if not iterable:
        # matplotlib wraps a scalar before it reads the mask.
        if isinstance(d, np.ndarray) and not np.ma.isMaskedArray(d):
            d = np.atleast_1d(d)
        else:
            d = [d]

    masked = np.ma.is_masked(d)
    mask = np.ma.getmask(d)
    d = np.asarray(d)

    # convert to datetime64 arrays, if not already:
    if not np.issubdtype(d.dtype, np.datetime64):
        # datetime arrays
        if not d.size:
            # deals with an empty array...
            return d
        tzi = getattr(d[0], 'tzinfo', None)
        if tzi is not None:
            # make datetime naive:
            d = [dt.astimezone(UTC).replace(tzinfo=None) for dt in d]
            d = np.asarray(d)
        d = d.astype('datetime64[us]')

    numbers = _dt64_to_ordinalf(d)
    if masked:
        numbers = _masked_ordinalf(d, numbers, mask)
    return numbers if iterable else numbers[0]


def _masked_ordinalf(d, numbers, mask):
    """
    The date numbers *numbers* of the instants *d* under *mask*, as
    matplotlib's ``_dt64_to_ordinalf`` computes them on a masked array:
    numpy's masked arithmetic keeps its first operand where the mask is
    set, which leaves the instant's seconds since 1970 there rather than
    days (NaN for NaT, as everywhere).
    """
    hidden = np.broadcast_to(mask, d.shape) & ~np.isnat(d)
    seconds = d.astype('datetime64[s]').view(np.int64).astype(np.float64)
    return np.ma.masked_array(np.where(hidden, seconds, numbers), mask=mask)


def _axis_zone(values):
    """
    The zone of *values*, dates, as pltrs (Rust) takes it for the unit of
    the axis they are along: that of the first finite one
    (`DateConverter.default_units`); None for a naive one.
    """
    tz = DateConverter.default_units(values, None)
    if tz is None:
        return None
    from ._date_locators import _native_tz
    return _native_tz(tz)


def _counted_values(x):
    """The dates *x* as an array of doubles, those that are numpy floats
    narrower than a double rounded to the microseconds they count in their
    own precision, as matplotlib's `num2date` counts them (it reads the
    values of an array as Python floats)."""
    values = np.asarray(x, dtype=float)
    if isinstance(x, np.ndarray) and x.ndim:
        return values
    items = np.asarray(x, dtype=object).ravel()
    if not any(isinstance(v, np.floating) and v.itemsize < 8 for v in items):
        return values
    return np.array([
        float(np.round(v * MUSECONDS_PER_DAY)) / MUSECONDS_PER_DAY
        if isinstance(v, np.floating) and v.itemsize < 8 else float(v)
        for v in items]).reshape(values.shape)


def _date_result(x, shape, converted):
    """Return a scalar or nested lists with None at each masked position."""
    if np.ma.isMaskedArray(x):
        result = np.ma.array(converted, dtype=object, mask=x.mask)
    elif np.iterable(x):
        result = np.array(converted, dtype=object)
    else:
        return converted[0]
    return result.reshape(shape).tolist()


def num2date(x, tz=None):
    """
    Convert Matplotlib dates to `~datetime.datetime` objects.

    Parameters
    ----------
    x : float or sequence of floats
        Number of days (fraction part represents hours, minutes, seconds)
        since the epoch.  See `.get_epoch` for the
        epoch, which can be changed by :rc:`date.epoch` or `.set_epoch`.
    tz : str or `~datetime.tzinfo`, default: :rc:`timezone`
        Timezone of *x*. If a string, *tz* is passed to `dateutil.tz`.

    Returns
    -------
    `~datetime.datetime` or sequence of `~datetime.datetime`
        Dates are returned in timezone *tz*.

        If *x* is a sequence, a sequence of `~datetime.datetime` objects will
        be returned.

    Notes
    -----
    The Gregorian calendar is assumed; this is not universal practice.
    For details, see the module docstring.
    """
    tz = _get_tzinfo(tz)
    kind = np.asarray(x).dtype.kind
    if kind not in 'biuf':
        # matplotlib multiplies each value by the microseconds of a day.
        np.vectorize(lambda value: value * MUSECONDS_PER_DAY, otypes="O")(x)
    values = _counted_values(x)
    # (Its error writes a number as it was given: an int without ``.0``.)
    dates = [datetime.datetime(*date, *time, tzinfo=UTC).astimezone(tz)
             for date, time in _dates.num_to_utc(values.ravel(), kind in 'iu')]
    return _date_result(x, values.shape, dates)


def num2timedelta(x):
    """
    Convert number of days to a `~datetime.timedelta` object.

    If *x* is a sequence, a sequence of `~datetime.timedelta` objects will
    be returned.

    Parameters
    ----------
    x : float, sequence of floats
        Number of days. The fraction part represents hours, minutes, seconds.

    Returns
    -------
    `datetime.timedelta` or list[`datetime.timedelta`]
    """
    if not _plain_days(x):
        # matplotlib's own conversion, value by value.
        return np.vectorize(
            lambda days: datetime.timedelta(days=days), otypes="O")(x).tolist()
    values = np.asarray(x, dtype=float)
    deltas = [datetime.timedelta(microseconds=int(us))
              for us in _dates.num_to_timedelta(values.ravel())]
    return _date_result(x, values.shape, deltas)


def _plain_days(x):
    """Whether the native conversion agrees with `datetime.timedelta`."""
    # numpy passes the original objects in a sequence to timedelta.
    # For numeric arrays it passes Python numbers instead.
    if isinstance(x, (list, tuple)):
        return False
    values = np.asarray(x)
    if values.dtype.kind not in 'biuf':
        return False
    if isinstance(x, np.generic) and not isinstance(x, np.float64):
        return False
    # A Python timedelta can hold more days than a signed 64-bit count
    # of microseconds. Let Python handle longer or nonfinite durations.
    max_days = np.iinfo(np.int64).max // MUSECONDS_PER_DAY
    return bool((np.abs(values, dtype=float) <= max_days).all())


def datestr2num(d, default=None):
    """
    Convert a date string to a datenum using `dateutil.parser.parse`.

    Parameters
    ----------
    d : str or sequence of str
        The dates to convert.

    default : datetime.datetime, optional
        The default date to use when fields are missing in *d*.
    """
    import dateutil.parser
    if isinstance(d, str):
        dt = _parse_date(d, default)
        return date2num(dt)
    else:
        if default is not None:
            d = [date2num(_parse_date(s, default))
                 for s in d]
            return np.asarray(d)
        d = np.asarray(d)
        if not d.size:
            return d
        return date2num(np.vectorize(_parse_date)(d))


#: A complete ISO date, alone or with a time and no time zone.
_ISO_DATE = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"(?:[ T](?:[01][0-9]|2[0-3]):[0-9]{2}(?::[0-9]{2}(?:\.[0-9]{1,6})?)?)?")


def _parse_date(s, default=None):
    """The date `dateutil.parser.parse` reads from *s*. Python reads the
    same from a complete ISO date, in a tenth of the time."""
    if default is None and isinstance(s, str) and _ISO_DATE.fullmatch(s):
        try:
            return datetime.datetime.fromisoformat(s)
        except ValueError:
            pass  # No such date, which dateutil says in its own words.
    return dateutil.parser.parse(s, default=default)


def drange(dstart, dend, delta):
    """
    Return a sequence of equally spaced Matplotlib dates.

    The dates start at *dstart* and reach up to, but not including *dend*.
    They are spaced by *delta*.

    Parameters
    ----------
    dstart, dend : `~datetime.datetime`
        The date limits.
    delta : `datetime.timedelta`
        Spacing of the dates.

    Returns
    -------
    `numpy.array`
        A list floats representing Matplotlib dates.

    """
    f1 = date2num(dstart)
    f2 = date2num(dend)
    step = delta.total_seconds() / SEC_PER_DAY

    # calculate the difference between dend and dstart in times of delta
    num = int(np.ceil((f2 - f1) / step))

    # calculate end of the interval which will be generated
    dinterval_end = dstart + num * delta

    # ensure, that an half open interval will be generated [dstart, dend)
    if dinterval_end >= dend:
        # if the endpoint is greater than or equal to dend,
        # just subtract one delta
        dinterval_end -= delta
        num -= 1

    f2 = date2num(dinterval_end)  # new float-endpoint
    return np.linspace(f1, f2, num + 1)


def _wrap_in_tex(text):
    """*text* set in TeX's math mode, as usetex date labels are."""
    return _dates.wrap_in_tex(text)


class DateFormatter(ticker.Formatter):
    """
    Format a tick (in days since the epoch) with a
    `~datetime.datetime.strftime` format string.
    """

    def __init__(self, fmt, tz=None, *, usetex=None):
        """
        Parameters
        ----------
        fmt : str
            `~datetime.datetime.strftime` format string
        tz : str or `~datetime.tzinfo`, default: :rc:`timezone`
            Ticks timezone. If a string, *tz* is passed to `dateutil.tz`.
        usetex : bool, default: :rc:`text.usetex`
            To enable/disable the use of TeX's math mode for rendering the
            results of the formatter.
        """
        self.tz = _get_tzinfo(tz)
        self.fmt = fmt
        self._usetex = _rc('text.usetex') if usetex is None else usetex

    def __call__(self, x, pos=0):
        result = num2date(x, self.tz).strftime(self.fmt)
        return _wrap_in_tex(result) if self._usetex else result

    def set_tzinfo(self, tz):
        self.tz = _get_tzinfo(tz)


class ConciseDateFormatter(ticker.Formatter):
    """
    A `.Formatter` which attempts to figure out the best format to use for the
    date, and to make it as compact as possible, but still be complete. This is
    most useful when used with the `AutoDateLocator`::

    >>> locator = AutoDateLocator()
    >>> formatter = ConciseDateFormatter(locator)

    Parameters
    ----------
    locator : `.ticker.Locator`
        Locator that this axis is using.

    tz : str or `~datetime.tzinfo`, default: :rc:`timezone`
        Ticks timezone, passed to `.dates.num2date`.

    formats : list of 6 strings, optional
        Format strings for 6 levels of tick labelling: mostly years,
        months, days, hours, minutes, and seconds.  Strings use
        the same format codes as `~datetime.datetime.strftime`.  Default is
        ``['%Y', '%b', '%d', '%H:%M', '%H:%M', '%S.%f']``

    zero_formats : list of 6 strings, optional
        Format strings for tick labels that are "zeros" for a given tick
        level.  For instance, if most ticks are months, ticks around 1 Jan 2005
        will be labeled "Dec", "2005", "Feb".  The default is
        ``['', '%Y', '%b', '%b-%d', '%H:%M', '%H:%M']``

    offset_formats : list of 6 strings, optional
        Format strings for the 6 levels that is applied to the "offset"
        string found on the right side of an x-axis, or top of a y-axis.
        Combined with the tick labels this should completely specify the
        date.  The default is::

            ['', '%Y', '%Y-%b', '%Y-%b-%d', '%Y-%b-%d', '%Y-%b-%d %H:%M']

    show_offset : bool, default: True
        Whether to show the offset or not.

    usetex : bool, default: :rc:`text.usetex`
        To enable/disable the use of TeX's math mode for rendering the results
        of the formatter.

    Examples
    --------
    See :doc:`/gallery/ticks/date_concise_formatter`

    .. plot::

        import datetime
        import matplotlib.dates as mdates

        base = datetime.datetime(2005, 2, 1)
        dates = np.array([base + datetime.timedelta(hours=(2 * i))
                          for i in range(732)])
        N = len(dates)
        np.random.seed(19680801)
        y = np.cumsum(np.random.randn(N))

        fig, ax = plt.subplots(constrained_layout=True)
        locator = mdates.AutoDateLocator()
        formatter = mdates.ConciseDateFormatter(locator)
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(formatter)

        ax.plot(dates, y)
        ax.set_title('Concise Date Formatter')

    """

    offset_string = _api.deprecate_privatize_attribute(
        "3.11", alternative="get_offset()"
    )
    _offset_string = _tick_state.ticked('')
    formats = _tick_state.editable(mutable=True)
    zero_formats = _tick_state.editable(mutable=True)
    offset_formats = _tick_state.editable(mutable=True)
    show_offset = _tick_state.editable()

    def __init__(self, locator, tz=None, formats=None, offset_formats=None,
                 zero_formats=None, show_offset=True, *, usetex=None):
        """
        Autoformat the date labels.  The default format is used to form an
        initial string, and then redundant elements are removed.
        """
        self._locator = locator
        self._tz = tz
        self.defaultfmt = '%Y'
        # there are 6 levels with each level getting a specific format
        # 0: mostly years,  1: months,  2: days,
        # 3: hours, 4: minutes, 5: seconds
        if formats:
            if len(formats) != 6:
                raise ValueError('formats argument must be a list of '
                                 '6 format strings (or None)')
            self.formats = formats
        else:
            self.formats = ['%Y',  # ticks are mostly years
                            '%b',          # ticks are mostly months
                            '%d',          # ticks are mostly days
                            '%H:%M',       # hrs
                            '%H:%M',       # min
                            '%S.%f',       # secs
                            ]
        # fmt for zeros ticks at this level.  These are
        # ticks that should be labeled w/ info the level above.
        # like 1 Jan can just be labelled "Jan".  02:02:00 can
        # just be labeled 02:02.
        if zero_formats:
            if len(zero_formats) != 6:
                raise ValueError('zero_formats argument must be a list of '
                                 '6 format strings (or None)')
            self.zero_formats = zero_formats
        elif formats:
            # use the users formats for the zero tick formats
            self.zero_formats = [''] + self.formats[:-1]
        else:
            # make the defaults a bit nicer:
            self.zero_formats = [''] + self.formats[:-1]
            self.zero_formats[3] = '%b-%d'

        if offset_formats:
            if len(offset_formats) != 6:
                raise ValueError('offset_formats argument must be a list of '
                                 '6 format strings (or None)')
            self.offset_formats = offset_formats
        else:
            self.offset_formats = ['',
                                   '%Y',
                                   '%Y-%b',
                                   '%Y-%b-%d',
                                   '%Y-%b-%d',
                                   '%Y-%b-%d %H:%M']
        self._offset_string = ''
        self.show_offset = show_offset
        self._usetex = _rc('text.usetex') if usetex is None else usetex

    def __call__(self, x, pos=None):
        formatter = DateFormatter(self.defaultfmt, self._tz,
                                  usetex=self._usetex)
        return formatter(x, pos=pos)

    def format_ticks(self, values):
        tickdatetime = [num2date(value, tz=self._tz) for value in values]
        tickdate = np.array([tdt.timetuple()[:6] for tdt in tickdatetime])

        # basic algorithm:
        # 1) only display a part of the date if it changes over the ticks.
        # 2) don't display the smaller part of the date if:
        #    it is always the same or if it is the start of the
        #    year, month, day etc.
        # fmt for most ticks at this level
        fmts = self.formats
        # format beginnings of days, months, years, etc.
        zerofmts = self.zero_formats
        # offset fmt are for the offset in the upper left of the
        # or lower right of the axis.
        offsetfmts = self.offset_formats
        show_offset = self.show_offset

        # determine the level we will label at:
        # mostly 0: years,  1: months,  2: days,
        # 3: hours, 4: minutes, 5: seconds, 6: microseconds
        for level in range(5, -1, -1):
            unique = np.unique(tickdate[:, level])
            if len(unique) > 1:
                # if 1 is included in unique, the year is shown in ticks
                if level < 2 and np.any(unique == 1):
                    show_offset = False
                break
            elif level == 0:
                # all tickdate are the same, so only micros might be different
                # set to the most precise (6: microseconds doesn't exist...)
                level = 5

        # level is the basic level we will label at.
        # now loop through and decide the actual ticklabels
        zerovals = [0, 1, 1, 0, 0, 0, 0]
        labels = [''] * len(tickdate)
        for nn in range(len(tickdate)):
            if level < 5:
                if tickdate[nn][level] == zerovals[level]:
                    fmt = zerofmts[level]
                else:
                    fmt = fmts[level]
            else:
                # special handling for seconds + microseconds
                if (tickdatetime[nn].second == tickdatetime[nn].microsecond
                        == 0):
                    fmt = zerofmts[level]
                else:
                    fmt = fmts[level]
            labels[nn] = tickdatetime[nn].strftime(fmt)

        # special handling of seconds and microseconds:
        # strip extra zeros and decimal if possible.
        # this is complicated by two factors.  1) we have some level-4 strings
        # here (i.e. 03:00, '0.50000', '1.000') 2) we would like to have the
        # same number of decimals for each string (i.e. 0.5 and 1.0).
        if level >= 5:
            trailing_zeros = min(
                (len(s) - len(s.rstrip('0')) for s in labels if '.' in s),
                default=None)
            if trailing_zeros:
                for nn in range(len(labels)):
                    if '.' in labels[nn]:
                        labels[nn] = labels[nn][:-trailing_zeros].rstrip('.')

        if show_offset:
            # set the offset string:
            if (self._locator.axis and
                    self._locator.axis.__name__ in ('xaxis', 'yaxis')
                    and self._locator.axis.get_inverted()):
                self._offset_string = tickdatetime[0].strftime(offsetfmts[level])
            else:
                self._offset_string = tickdatetime[-1].strftime(offsetfmts[level])
            if self._usetex:
                self._offset_string = _wrap_in_tex(self._offset_string)
        else:
            self._offset_string = ''

        if self._usetex:
            return [_wrap_in_tex(l) for l in labels]
        else:
            return labels

    def get_offset(self):
        return self._offset_string

    def format_data_short(self, value):
        return num2date(value, tz=self._tz).strftime('%Y-%m-%d %H:%M:%S')


class AutoDateFormatter(ticker.Formatter):
    """
    A `.Formatter` which attempts to figure out the best format to use.  This
    is most useful when used with the `AutoDateLocator`.

    `.AutoDateFormatter` has a ``.scaled`` dictionary that maps tick scales (the
    interval in days between one major tick) to format strings; this dictionary
    defaults to ::

        self.scaled = {
            DAYS_PER_YEAR: rcParams['date.autoformatter.year'],
            DAYS_PER_MONTH: rcParams['date.autoformatter.month'],
            1: rcParams['date.autoformatter.day'],
            1 / HOURS_PER_DAY: rcParams['date.autoformatter.hour'],
            1 / MINUTES_PER_DAY: rcParams['date.autoformatter.minute'],
            1 / SEC_PER_DAY: rcParams['date.autoformatter.second'],
            1 / MUSECONDS_PER_DAY: rcParams['date.autoformatter.microsecond'],
        }

    The formatter uses the format string corresponding to the lowest key in
    the dictionary that is greater or equal to the current scale.  Dictionary
    entries can be customized::

        locator = AutoDateLocator()
        formatter = AutoDateFormatter(locator)
        formatter.scaled[1/(24*60)] = '%M:%S' # only show min and sec

    Custom callables can also be used instead of format strings.  The following
    example shows how to use a custom format function to strip trailing zeros
    from decimal seconds and adds the date to the first ticklabel::

        def my_format_function(x, pos=None):
            x = matplotlib.dates.num2date(x)
            if pos == 0:
                fmt = '%D %H:%M:%S.%f'
            else:
                fmt = '%H:%M:%S.%f'
            label = x.strftime(fmt)
            label = label.rstrip("0")
            label = label.rstrip(".")
            return label

        formatter.scaled[1/(24*60)] = my_format_function
    """

    _formatter = _tick_state.ticked()
    scaled = _tick_state.editable(mutable=True)
    defaultfmt = _tick_state.editable()

    def __init__(self, locator, tz=None, defaultfmt='%Y-%m-%d', *,
                 usetex=None):
        """
        Autoformat the date labels.

        Parameters
        ----------
        locator : `.ticker.Locator`
            Locator that this axis is using.

        tz : str or `~datetime.tzinfo`, default: :rc:`timezone`
            Ticks timezone. If a string, *tz* is passed to `dateutil.tz`.

        defaultfmt : str
            The default format to use if none of the values in ``self.scaled``
            are greater than the unit returned by ``locator._get_unit()``.

        usetex : bool, default: :rc:`text.usetex`
            To enable/disable the use of TeX's math mode for rendering the
            results of the formatter. If any entries in ``self.scaled`` are set
            as functions, then it is up to the customized function to enable or
            disable TeX's math mode itself.
        """
        self._locator = locator
        self._tz = tz
        self.defaultfmt = defaultfmt
        self._formatter = DateFormatter(self.defaultfmt, tz)
        self._usetex = _rc('text.usetex') if usetex is None else usetex
        self.scaled = {
            DAYS_PER_YEAR: _rc('date.autoformatter.year'),
            DAYS_PER_MONTH: _rc('date.autoformatter.month'),
            1: _rc('date.autoformatter.day'),
            1 / HOURS_PER_DAY: _rc('date.autoformatter.hour'),
            1 / MINUTES_PER_DAY: _rc('date.autoformatter.minute'),
            1 / SEC_PER_DAY: _rc('date.autoformatter.second'),
            1 / MUSECONDS_PER_DAY: _rc('date.autoformatter.microsecond')
        }

    def _set_locator(self, locator):
        self._locator = locator

    def __call__(self, x, pos=None):
        try:
            locator_unit_scale = float(self._locator._get_unit())
        except AttributeError:
            locator_unit_scale = 1
        # Pick the first scale which is greater than the locator unit.
        fmt = next((fmt for scale, fmt in sorted(self.scaled.items())
                    if scale >= locator_unit_scale),
                   self.defaultfmt)

        if isinstance(fmt, str):
            self._formatter = DateFormatter(fmt, self._tz, usetex=self._usetex)
            result = self._formatter(x, pos)
        elif callable(fmt):
            result = fmt(x, pos)
        else:
            raise TypeError(f'Unexpected type passed to {self!r}.')

        return result


class DateConverter(units.ConversionInterface):
    """
    Converter for `datetime.date` and `datetime.datetime` data, or for
    date/time data represented as it would be converted by `date2num`.

    The 'unit' tag for such data is None or a `~datetime.tzinfo` instance.
    """

    def __init__(self, *, interval_multiples=True):
        self._interval_multiples = interval_multiples
        super().__init__()

    def axisinfo(self, unit, axis):
        """
        Return the `~matplotlib.units.AxisInfo` for *unit*.

        *unit* is a `~datetime.tzinfo` instance or None.
        The *axis* argument is required but not used.
        """
        tz = unit

        majloc = AutoDateLocator(tz=tz,
                                 interval_multiples=self._interval_multiples)
        majfmt = AutoDateFormatter(majloc, tz=tz)
        datemin = datetime.date(1970, 1, 1)
        datemax = datetime.date(1970, 1, 2)

        return units.AxisInfo(majloc=majloc, majfmt=majfmt, label='',
                              default_limits=(datemin, datemax))

    @staticmethod
    def convert(value, unit, axis):
        """
        If *value* is not already a number or sequence of numbers, convert it
        with `date2num`.

        The *unit* and *axis* arguments are not used.
        """
        return date2num(value)

    @staticmethod
    def default_units(x, axis):
        """
        Return the `~datetime.tzinfo` instance of *x* or of its first element,
        or None
        """
        if isinstance(x, np.ndarray):
            x = x.ravel()

        try:
            x = cbook._safe_first_finite(x)
        except (TypeError, StopIteration):
            pass

        try:
            return x.tzinfo
        except AttributeError:
            pass
        return None


class ConciseDateConverter(DateConverter):
    # docstring inherited

    def __init__(self, formats=None, zero_formats=None, offset_formats=None,
                 show_offset=True, *, interval_multiples=True):
        self._formats = formats
        self._zero_formats = zero_formats
        self._offset_formats = offset_formats
        self._show_offset = show_offset
        self._interval_multiples = interval_multiples
        super().__init__()

    def axisinfo(self, unit, axis):
        # docstring inherited
        tz = unit
        majloc = AutoDateLocator(tz=tz,
                                 interval_multiples=self._interval_multiples)
        majfmt = ConciseDateFormatter(majloc, tz=tz, formats=self._formats,
                                      zero_formats=self._zero_formats,
                                      offset_formats=self._offset_formats,
                                      show_offset=self._show_offset)
        datemin = datetime.date(1970, 1, 1)
        datemax = datetime.date(1970, 1, 2)
        return units.AxisInfo(majloc=majloc, majfmt=majfmt, label='',
                              default_limits=(datemin, datemax))


class _SwitchableDateConverter:
    """
    Helper converter-like object that generates and dispatches to
    temporary ConciseDateConverter or DateConverter instances based on
    :rc:`date.converter` and :rc:`date.interval_multiples`.
    """

    @staticmethod
    def _get_converter():
        converter_cls = {
            "concise": ConciseDateConverter, "auto": DateConverter}[
                _rc("date.converter")]
        interval_multiples = _rc("date.interval_multiples")
        return converter_cls(interval_multiples=interval_multiples)

    def axisinfo(self, *args, **kwargs):
        return self._get_converter().axisinfo(*args, **kwargs)

    def default_units(self, *args, **kwargs):
        return self._get_converter().default_units(*args, **kwargs)

    def convert(self, *args, **kwargs):
        return self._get_converter().convert(*args, **kwargs)


units.registry[np.datetime64] = \
    units.registry[datetime.date] = \
    units.registry[datetime.datetime] = \
    _SwitchableDateConverter()


cbook._set_module(
    __name__, AutoDateLocator, DateLocator, DayLocator, HourLocator,
    MicrosecondLocator, MinuteLocator, MonthLocator, RRuleLocator,
    SecondLocator, WeekdayLocator, YearLocator, rrulewrapper)


# What matplotlib's module also has from its imports, which programs
# import from it.
import functools  # noqa: E402, F401
import logging  # noqa: E402, F401
mpl = __import__(__name__.partition('.')[0])  # matplotlib's ``mpl``: the package
