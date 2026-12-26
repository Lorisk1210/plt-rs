"""A formatter follows the locator installed by tick shortcuts."""

from datetime import datetime

import pytest

from pltrs.dates import AutoDateFormatter, HourLocator, date2num
from pltrs.figure import Figure
from pltrs.ticker import AutoMinorLocator, Formatter, NullLocator


@pytest.mark.parametrize("minor", [False, True])
def test_fixed_dates_replace_the_hourly_locator(minor):
    axis = Figure().subplots().xaxis
    dates = date2num([datetime(2024, 7, 1, 12), datetime(2024, 7, 2, 18)])
    locator = HourLocator()
    formatter = AutoDateFormatter(locator)
    if minor:
        axis.set_minor_locator(locator)
        axis.set_minor_formatter(formatter)
    else:
        axis.set_major_locator(locator)
        axis.set_major_formatter(formatter)
    axis.set_ticks(dates, minor=minor)
    labels = axis.get_ticklabels(minor=minor)
    assert [label.get_text() for label in labels] == ["2024-07-01", "2024-07-02"]


def test_minor_formatter_follows_locator_switches():
    seen = []

    class RecordingFormatter(Formatter):
        def _set_locator(self, locator):
            seen.append(locator)

    axis = Figure().subplots().xaxis
    axis.set_minor_formatter(RecordingFormatter())
    axis.minorticks_off()
    disabled = axis.get_minor_locator()
    axis.minorticks_on()
    enabled = axis.get_minor_locator()
    assert isinstance(disabled, NullLocator)
    assert isinstance(enabled, AutoMinorLocator)
    assert seen == [disabled, enabled]
