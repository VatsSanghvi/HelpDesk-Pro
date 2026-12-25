"""
Working-time arithmetic, shared by deadlines, turnaround and every report.

A ticket assigned at 17:50 and completed at 09:10 next morning took 20 working
minutes, not 15 hours, and a 2-hour target given at 17:00 on a Friday runs out
at 10:00 on Monday. The working day, week and holidays come from settings and
are read on the company's own clock (TIME_ZONE), so clock changes are handled.
"""
from datetime import datetime, time, timedelta, timezone as dt_timezone
from functools import lru_cache

from django.conf import settings
from django.utils import timezone


@lru_cache(maxsize=4096)        # a report over a year of tickets asks about the same few hundred days
def _window(day, opens, closes, work_days, holidays, zone):
    if day.weekday() not in work_days or day in holidays:
        return None
    midnight = datetime.combine(day, time(0), tzinfo=zone)
    return tuple((midnight + timedelta(hours=hour)).astimezone(dt_timezone.utc) for hour in (opens, closes))


def _working_day(day):
    """(opening, closing) of a date as UTC moments, or None on a day off."""
    return _window(day, settings.WORK_START_HOUR, settings.WORK_END_HOUR, settings.WORK_DAYS,
                   settings.WORK_HOLIDAYS, timezone.get_default_timezone())


def _local_date(moment):
    return moment.astimezone(timezone.get_default_timezone()).date()


def working_seconds(start, end):
    """Seconds between two moments that fall inside working hours."""
    if not start or not end or end <= start:
        return 0
    total, day, last = 0, _local_date(start), _local_date(end)
    while day <= last:
        hours = _working_day(day)
        if hours:
            total += max(0, (min(end, hours[1]) - max(start, hours[0])).total_seconds())
        day += timedelta(days=1)
    return int(total)


def add_working_hours(start, hours):
    """The moment `hours` working hours after `start`."""
    left, day = timedelta(hours=float(hours)), _local_date(start)
    while True:
        window = _working_day(day)
        if window:
            begin = max(start, window[0])
            if begin < window[1]:
                if left <= window[1] - begin:
                    return begin + left
                left -= window[1] - begin
        day += timedelta(days=1)


def deadline(start, hours):
    """When a target of `hours` given at `start` runs out."""
    if settings.SLA_WORKING_HOURS_ONLY:
        return add_working_hours(start, hours)
    return start + timedelta(hours=float(hours))


def counted_seconds(start, end):
    """Time between two moments as a deadline counts it: working time, or every hour."""
    if settings.SLA_WORKING_HOURS_ONLY:
        return working_seconds(start, end)
    return int(max(0, (end - start).total_seconds())) if start and end else 0


DAY_NAMES = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')


def working_hours_text():
    """'09:00 to 18:00, Monday to Friday', for explaining what a target counts."""
    days = sorted(settings.WORK_DAYS)
    if days == list(range(days[0], days[-1] + 1)) and len(days) > 2:
        names = f'{DAY_NAMES[days[0]]} to {DAY_NAMES[days[-1]]}'
    else:
        names = ', '.join(DAY_NAMES[day] for day in days)
    return f'{settings.WORK_START_HOUR:02d}:00 to {settings.WORK_END_HOUR:02d}:00, {names}'


def duration_text(seconds):
    """'10 min', '2 h 15 min', '3 h'. Under a minute reads as 'under 1 min'."""
    minutes = int(seconds // 60)
    if minutes < 1:
        return 'under 1 min'
    hours, minutes = divmod(minutes, 60)
    if not hours:
        return f'{minutes} min'
    return f'{hours} h {minutes} min' if minutes else f'{hours} h'
