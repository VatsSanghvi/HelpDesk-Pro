"""
Working-time arithmetic, shared by deadlines, turnaround and every report.

A ticket assigned at 17:50 and completed at 09:10 next morning took 20 working
minutes, not 15 hours, and a 2-hour target given at 17:00 on a Friday runs out
at 10:00 on Monday. Which hours and days count is the company's own choice
(Company.working_day), read on its own clock, so clock changes are handled.
"""
from datetime import timedelta

from .company import company


def working_seconds(start, end):
    """Seconds between two moments that fall inside working hours."""
    if not start or not end or end <= start:
        return 0
    here = company()
    total, day, last = 0, here.date_of(start), here.date_of(end)
    while day <= last:
        hours = here.working_day(day)
        if hours:
            total += max(0, (min(end, hours[1]) - max(start, hours[0])).total_seconds())
        day += timedelta(days=1)
    return int(total)


def add_working_hours(start, hours):
    """The moment `hours` working hours after `start`."""
    here = company()
    left, day = timedelta(hours=float(hours)), here.date_of(start)
    while True:
        window = here.working_day(day)
        if window:
            begin = max(start, window[0])
            if begin < window[1]:
                if left <= window[1] - begin:
                    return begin + left
                left -= window[1] - begin
        day += timedelta(days=1)


def deadline(start, hours):
    """When a target of `hours` given at `start` runs out."""
    if company().working_hours_only:
        return add_working_hours(start, hours)
    return start + timedelta(hours=float(hours))


def counted_seconds(start, end):
    """Time between two moments as a deadline counts it: working time, or every hour."""
    if company().working_hours_only:
        return working_seconds(start, end)
    return int(max(0, (end - start).total_seconds())) if start and end else 0


def duration_text(seconds):
    """'10 min', '2 h 15 min', '3 h'. Under a minute reads as 'under 1 min'."""
    minutes = int(seconds // 60)
    if minutes < 1:
        return 'under 1 min'
    hours, minutes = divmod(minutes, 60)
    if not hours:
        return f'{minutes} min'
    return f'{hours} h {minutes} min' if minutes else f'{hours} h'
