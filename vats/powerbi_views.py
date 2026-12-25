"""
The data feed behind the Power BI report.

Power BI refreshes on its own, so it cannot sign in the way a person does. It
sends a shared key instead: POWERBI_API_KEY in .env, in an X-API-Key header or
as ?key=, which is what Power BI's own "Web API" sign-in adds.

    GET /api/v1/powerbi/tickets/

The feed is one flat row per ticket. Every verdict and duration comes from the
Ticket model, so the report and the website can never disagree. Times ending
in _local are on the company's clock (TIME_ZONE) and carry no offset, because
Power BI would otherwise shift them to the zone of whoever opens the report.

The key gives access to every ticket. Treat it like a password.
"""
import hmac

from django.conf import settings
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET

from .models import Ticket


def _utc(moment):
    return moment.isoformat() if moment else None


def _local(moment):
    return timezone.localtime(moment).replace(tzinfo=None).isoformat(timespec='seconds') if moment else None


def _name(record):
    return record.name if record else None


def _divided(seconds, by, digits):
    return None if seconds is None else round(seconds / by, digits)


def ticket_facts(t, as_of, address):
    """One ticket as the report reads it. Load the tickets with .with_names() first."""
    return {
        'ticket_number':        t.number,
        'title':                t.title,
        'url':                  f'{address}{t.pk}',
        'category':             _name(t.category),
        'subcategory':          _name(t.subcategory),
        'detail':               _name(t.detail),
        'business_area':        _name(t.customer),
        'product':              _name(t.product),
        'service':              _name(t.service),
        'source':               t.source,
        'priority':             t.priority,
        'status':               t.status,
        'created_by':           t.created_by.get_full_name(),
        'assigned_to':          t.assigned_to.get_full_name() if t.assigned_to else 'Unassigned',
        'assigned_to_role':     t.assigned_to.role if t.assigned_to else None,

        # Verdicts
        'is_open':              t.is_open(),
        'is_sla_breached':      t.is_sla_breached,          # open, and past its deadline
        'on_time':              t.on_time,                  # finished tickets only, else null
        'reply_on_time':        {'met': True, 'missed': False}.get(t.response_sla_state),
        'waiting_for':          t.sla_phase if t.is_open() else None,

        # Durations, counted the way deadlines are (working hours by default)
        'first_reply_minutes':  _divided(t.first_reply_seconds, 60, 0),
        'fix_hours':            _divided(t.turnaround_seconds, 3600, 2),
        'hours_left':           _divided(t.seconds_left, 3600, 2),     # open tickets, negative when late
        'late_by_hours':        _divided(t.late_by_seconds, 3600, 2),  # tickets finished late

        # Elapsed clock time
        'resolution_time_hours':     t.resolution_time_hours,
        'first_response_time_hours': t.first_response_time_hours,
        'age_hours':            t.age_hours,

        # Moments on the company's clock
        'as_of':                as_of,
        'raised_local':         _local(t.created_at),
        'assigned_local':       _local(t.assigned_at),
        'first_reply_local':    _local(t.first_response_at),
        'due_local':            _local(t.due_by),
        'finished_local':       _local(t.resolved_at),

        # The same moments in UTC
        'created_at':           _utc(t.created_at),
        'updated_at':           _utc(t.updated_at),
        'due_by':               _utc(t.due_by),
        'resolved_at':          _utc(t.resolved_at),
        'first_response_at':    _utc(t.first_response_at),

        'csat_rating':          t.csat_rating,
        'csat_feedback':        t.csat_feedback,
    }


@csrf_exempt
@require_GET
def powerbi_tickets_feed(request):
    """Every ticket, for whoever holds the key. No role filtering: this is the reporting feed."""
    provided_key = request.headers.get('X-API-Key') or request.GET.get('key', '')
    expected_key = getattr(settings, 'POWERBI_API_KEY', '')

    # compare_digest takes the same time however much of the key matches.
    if not expected_key or not hmac.compare_digest(provided_key.encode(), expected_key.encode()):
        return JsonResponse({'error': 'Invalid or missing API key'}, status=403)

    as_of = _local(timezone.now())
    address = request.build_absolute_uri(reverse('ticket_detail', args=[0])).removesuffix('0')
    return JsonResponse([ticket_facts(t, as_of, address) for t in Ticket.objects.with_names().order_by('pk')], safe=False)
