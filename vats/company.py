"""
The company this copy of the site is for. Every page, email and deadline asks
here for its name, logo, working hours and days off.
"""
from email.utils import formataddr
from threading import local

from django.conf import settings
from django.core.signals import request_started, setting_changed
from django.db.models.signals import post_delete, post_save
from django.utils import timezone

_kept = local()


def company():
    """What an Admin saved on the settings page, or what .env says until then. Read once per request."""
    if not hasattr(_kept, 'company'):
        from .models import Company         # models need the working hours, so this cannot be at the top
        _kept.company = Company.current()
    return _kept.company


def sender():
    """Who every email comes from: the company's name with the address in .env."""
    return formataddr((company().name, settings.EMAIL_FROM_ADDRESS or 'webmaster@localhost'))


def clock(minutes):
    """510 -> '08:30'."""
    return f'{minutes // 60:02d}:{minutes % 60:02d}'


def forget(**kwargs):
    """Read it again next time: at every new request, and after a change."""
    _kept.__dict__.clear()


request_started.connect(forget)
setting_changed.connect(forget)
post_save.connect(forget, sender='vats.Company')
post_delete.connect(forget, sender='vats.Company')


def company_time(get_response):
    """Middleware: every time on a page is written on the company's own clock."""
    def middleware(request):
        with timezone.override(company().zone):
            return get_response(request)
    return middleware
