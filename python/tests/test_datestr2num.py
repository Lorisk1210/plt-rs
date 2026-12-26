"""Strings read as dates: the values and errors of `dateutil`."""

import datetime

import dateutil.parser
import numpy as np
import pytest

from pltrs import dates


@pytest.mark.parametrize("text", [
    "0001-01-01", "1969-12-31 23:59:59.9", "2000-02-29", "2024-03-10T01:23",
    "9999-12-31T12:34:56.789012",
    # Not complete ISO dates without a zone:
    "1970-01-01T00:00:00.1234567890123456789", "2024-1-2", "20240102", "Jan 2 2024",
    "2024-01-02T03:04:05+01:00", "2024-01-02T03", " 2024-01-02"])
def test_a_date_is_the_one_dateutil_reads(text):
    expected = dates.date2num(dateutil.parser.parse(text))
    assert dates.datestr2num(text) == expected
    np.testing.assert_array_equal(
        dates.datestr2num([[text, "1970-01-02"]]), [[expected, 1]])


@pytest.mark.parametrize("text", ["0000-01-01", "2023-02-29", "2024-13-01", "2024-01-01T24:00",
                                  "2024-01-01T10:60", "2024-01-01T10:00:60", "NaT"])
def test_an_impossible_date_fails_as_in_dateutil(text):
    with pytest.raises(ValueError) as expected:
        dateutil.parser.parse(text)
    for given in (text, ["1970-01-01", text]):
        with pytest.raises(type(expected.value)) as actual:
            dates.datestr2num(given)
        assert str(actual.value) == str(expected.value)


def test_missing_fields_come_from_the_default():
    noon = datetime.datetime(1970, 1, 1, 12)
    assert dates.datestr2num("1970-01-01", noon) == .5
    np.testing.assert_array_equal(dates.datestr2num(["1970-01-01", "Jan 2"], noon), [.5, 1.5])
