"""Compare datestr2num on sequences with dateutil on each string."""

import datetime
import decimal

import dateutil.parser
import numpy as np
import pytest

from pltrs import dates


def test_iso_dates_keep_shape_and_microsecond_precision():
    strings = np.array([["1969-12-31T23:59:59.999999999", "2000-02-29", "0001-01-01"],
                        ["1970-01-01 01:23", "2000-02-29", "9999-12-31T12:34:56"]]).T
    expected = [[dates.datestr2num(s) for s in row] for row in strings]
    np.testing.assert_array_equal(dates.datestr2num(strings), expected)


def test_datestr2num_uses_dateutil_day_order(monkeypatch):
    monkeypatch.setattr(dateutil.parser.DEFAULTPARSER.info, "dayfirst", True)
    assert dates.datestr2num(["1970-02-01"])[0] == 1


@pytest.mark.parametrize("replace_info", [True, False])
def test_datestr2num_uses_custom_date_validation(monkeypatch, replace_info):
    class Calendar(dateutil.parser.parserinfo):
        def validate(self, result):
            return result.year >= 2000 and super().validate(result)

    parser = dateutil.parser.DEFAULTPARSER
    if replace_info:
        monkeypatch.setattr(parser, "info", Calendar())
    else:
        monkeypatch.setitem(vars(parser.info), "validate", Calendar().validate)
    with pytest.raises(ValueError):
        dates.datestr2num(["2000-01-01", "1999-12-31"])


def test_datestr2num_keeps_dateutil_decimal_errors():
    with decimal.localcontext(prec=1), pytest.raises(decimal.InvalidOperation):
        dates.datestr2num(["1970-01-01", "1970-01-01T00:59"])


@pytest.mark.filterwarnings("error")
def test_long_fraction_truncates_without_a_time_zone_warning():
    stamp = "1970-01-01T00:00:00.1234567890123456789"
    assert dates.datestr2num([stamp])[0] == dates.datestr2num(stamp)


def test_datestr2num_offsets_and_defaults():
    strings = ["1970-01-01T01:00+01:00", "1969-12-31T19:00-05:00"]
    np.testing.assert_array_equal(dates.datestr2num(strings), [0, 0])
    noon = datetime.datetime(1970, 1, 1, 12)
    np.testing.assert_array_equal(dates.datestr2num(["1970-01-01", "Jan 2"], noon), [0.5, 1.5])


@pytest.mark.parametrize("invalid", ["0000-01-01", "2023-02-29", "2024-01-01T24:00", "NaT"])
def test_datestr2num_keeps_dateutil_errors(invalid):
    with pytest.raises(ValueError) as expected:
        dateutil.parser.parse(invalid)
    with pytest.raises(type(expected.value)) as actual:
        dates.datestr2num(["1970-01-01", invalid])
    assert str(actual.value) == str(expected.value)
