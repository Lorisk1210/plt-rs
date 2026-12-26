"""Week boundaries for recurring date ticks."""

import calendar
from datetime import datetime

from pltrs import dates


def test_weekly_rule_remembers_first_weekday():
    start = datetime(2024, 1, 1)
    end = datetime(2024, 2, 1)
    weekdays = [dates.SU, dates.MO]
    original = calendar.firstweekday()
    try:
        calendar.setfirstweekday(calendar.SUNDAY)
        rule = dates.rrulewrapper(dates.WEEKLY, dtstart=start, interval=2, byweekday=weekdays)
        monday = dates.rrulewrapper(dates.WEEKLY, dtstart=start, interval=2,
                                   byweekday=weekdays, wkst=dates.MO)
        calendar.setfirstweekday(calendar.MONDAY)
        assert [d.day for d in rule.between(start, end, inc=True)] == [1, 14, 15, 28, 29]
        assert [d.day for d in monday.between(start, end, inc=True)] == [1, 7, 15, 21, 29]
    finally:
        calendar.setfirstweekday(original)
