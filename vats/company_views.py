"""
The settings page, where an Admin puts in the company's own name, logo, hours
and days off, and the logo itself.
"""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.utils import timezone

from registration.decorators import admin_required

from . import attachments
from .company import company
from .forms import CompanyForm
from .models import BackgroundRun, Company


@login_required
@admin_required
def company_settings(request):
    # The form writes on the record it is given, so it gets one of its own:
    # what was typed and refused must not show up as the name on this page.
    form = CompanyForm(request.POST or None, request.FILES or None, instance=Company.current())
    if form.is_valid():
        form.save(request.user)
        messages.success(request, 'Settings saved. Tickets that already have a deadline keep it.')
        return redirect('company_settings')
    last_run = BackgroundRun.last()
    return render(request, 'vats/company_settings.html', {
        'form': form, 'coming': company().coming_days_off(timezone.localdate()),
        'last_run': last_run, 'running': bool(last_run) and last_run > timezone.now() - timedelta(hours=1),
    })


def company_logo(request):
    """The logo, for everyone: the sign-in page shows it too. Its address changes with it, so browsers may keep it."""
    logo = company().logo
    try:
        file = logo.open('rb')
    except (ValueError, FileNotFoundError):         # there is none, or it is no longer on the disk
        raise Http404
    return FileResponse(file, content_type=attachments.content_type(logo.name), headers={
        'Cache-Control': 'public, max-age=31536000, immutable', 'Content-Security-Policy': attachments.INERT,
    })
