"""
Public holidays in Canada, by province and territory, for any year.

These are the days the law gives most employees. What a company adds itself
(Easter Monday, the Civic Holiday in Ontario, the Monday after a holiday that
falls on a weekend) goes under "Other days off" on the settings page.
"""
from datetime import date, timedelta
from functools import lru_cache

PROVINCES = {
    'AB': 'Alberta', 'BC': 'British Columbia', 'MB': 'Manitoba', 'NB': 'New Brunswick',
    'NL': 'Newfoundland and Labrador', 'NS': 'Nova Scotia', 'NT': 'Northwest Territories', 'NU': 'Nunavut',
    'ON': 'Ontario', 'PE': 'Prince Edward Island', 'QC': 'Quebec', 'SK': 'Saskatchewan', 'YT': 'Yukon',
}
MONDAY = 0


def _nth_monday(year, month, n):
    first = date(year, month, 1)
    return first + timedelta(days=(MONDAY - first.weekday()) % 7 + 7 * (n - 1))


def _good_friday(year):
    """Two days before Easter Sunday, which Meeus's formula finds for any year."""
    a, b, c = year % 19, year // 100, year % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return date(year, f // 31, f % 31 + 1) - timedelta(days=2)


def _victoria_day(year):
    """The Monday before 25 May."""
    return date(year, 5, 24) - timedelta(days=date(year, 5, 24).weekday())


# (the day in a given year, its name, where it is a holiday, where it has another name).
# In Quebec the employer picks Good Friday or Easter Monday; this uses Good Friday.
EVERYWHERE = ' '.join(PROVINCES)
RULES = (
    (lambda year: date(year, 1, 1), "New Year's Day", EVERYWHERE, {}),
    (lambda year: _nth_monday(year, 2, 3), 'Family Day', 'AB BC MB NB NS ON PE SK',
     {'MB': 'Louis Riel Day', 'NS': 'Heritage Day', 'PE': 'Islander Day'}),
    (_good_friday, 'Good Friday', EVERYWHERE, {}),
    (_victoria_day, 'Victoria Day', 'AB BC MB NT NU ON QC SK YT', {'QC': "National Patriots' Day"}),
    (lambda year: date(year, 6, 21), 'National Indigenous Peoples Day', 'NT YT', {}),
    (lambda year: date(year, 6, 24), 'Quebec National Holiday', 'QC', {}),
    (lambda year: date(year, 7, 1), 'Canada Day', EVERYWHERE, {'NL': 'Memorial Day'}),
    (lambda year: date(year, 7, 9), 'Nunavut Day', 'NU', {}),
    (lambda year: _nth_monday(year, 8, 1), 'Civic Holiday', 'BC NB NT NU SK',
     {'BC': 'B.C. Day', 'NB': 'New Brunswick Day', 'SK': 'Saskatchewan Day'}),
    (lambda year: _nth_monday(year, 8, 3), 'Discovery Day', 'YT', {}),
    (lambda year: _nth_monday(year, 9, 1), 'Labour Day', EVERYWHERE, {}),
    (lambda year: date(year, 9, 30), 'National Day for Truth and Reconciliation', 'BC MB NT NU PE YT', {'MB': 'Orange Shirt Day'}),
    (lambda year: _nth_monday(year, 10, 2), 'Thanksgiving', 'AB BC MB NT NU ON QC SK YT', {}),
    (lambda year: date(year, 11, 11), 'Remembrance Day', 'AB BC NB NL NS NT NU PE SK YT', {}),
    (lambda year: date(year, 12, 25), 'Christmas Day', EVERYWHERE, {}),
    (lambda year: date(year, 12, 26), 'Boxing Day', 'ON', {}),
)


@lru_cache(maxsize=128)
def public_holidays(province, year):
    """The holidays of a province in a year, as {date: name}. None without a province."""
    return {day(year): other_names.get(province, name)
            for day, name, where, other_names in RULES if province and province in where.split()}
