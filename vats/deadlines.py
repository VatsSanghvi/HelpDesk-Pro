"""
Warns the IT team about deadlines: while there is still time, and once one has
passed. `python manage.py background` looks once a minute.

  due soon   a quarter of the time is left: the Manager who has the ticket
  late       the deadline has passed: that Manager, and every Admin

When no active Manager has the ticket, the Admins hear both. The person who
raised it hears neither. Each deadline is told about once; a first reply or a new
priority brings a new one. However much is found in one round, a person gets one
email for it.
"""
from collections import defaultdict
from typing import NamedTuple

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from django.utils.text import Truncator, capfirst

from registration.models import User
from .company import company
from .mailer import ONLY_IT, SHORT, list_mail, moment, send, ticket_mail
from .models import Ticket, notify
from .worktime import duration_text

SOON = 75       # percent of the time used up


class Alert(NamedTuple):
    """One deadline that somebody should hear about."""
    ticket: Ticket
    late: bool

    @property
    def first_reply(self):
        return self.ticket.sla_phase == 'response'

    @property
    def words(self):
        """'due Fri 25 Dec, 15:00' or 'first reply late since Fri 25 Dec, 15:00'."""
        what = f"{'late since' if self.late else 'due'} {moment(self.ticket.due_by, SHORT)}"
        return f'first reply {what}' if self.first_reply else what

    @property
    def bell(self):
        title = Truncator(' '.join(self.ticket.title.split())).chars(100)
        return f'{capfirst(self.words)}: {title} ({self.ticket.number})'

    @property
    def time_left(self):
        counted = ' of working time' if company().working_hours_only else ''
        return f'{duration_text(self.ticket.seconds_left)}{counted} left'


def check_deadlines():
    """One look at every open ticket. Returns how many people were told something."""
    alerts = list(_new_alerts()) if company().deadline_warnings else []
    if not alerts:
        return 0
    admins, told, mails = list(User.objects.admins()), defaultdict(list), []
    with transaction.atomic():
        for alert in alerts:
            if claim(alert.ticket, 'late_told_for' if alert.late else 'soon_told_for'):
                for person in _who_hears(alert, admins):
                    told[person].append(alert)
        for person, theirs in told.items():
            mails.append(_tell(person, *theirs) if len(theirs) == 1 else _tell_about_several(person, theirs))
    send(mails)
    return len(mails)


def _new_alerts():
    """The deadlines that are near or missed and that nobody has been told about, the most urgent first."""
    now = timezone.now()
    untold = (Q(due_by__lt=now) & ~Q(late_told_for=F('due_by'))) | (Q(due_by__gte=now) & ~Q(soon_told_for=F('due_by')))
    for ticket in Ticket.objects.open().filter(untold).with_names().order_by('due_by'):
        clock = ticket.sla_clock
        if clock['tone'] == 'late' or clock['used'] >= SOON:
            yield Alert(ticket, clock['tone'] == 'late')


def claim(ticket, field):
    """
    Mark this deadline as told about. False when another program just did, or
    when the ticket was finished or given a new deadline since it was read.
    """
    return bool(Ticket.objects.open().filter(pk=ticket.pk, due_by=ticket.due_by)
                .exclude(**{field: ticket.due_by}).update(**{field: ticket.due_by}))


def _who_hears(alert, admins):
    owner = alert.ticket.assigned_to
    manager = [owner] if owner and owner.is_active and owner.is_it else []
    return dict.fromkeys(manager + admins) if alert.late else manager or admins


def _tell(person, alert):
    """About one ticket: the usual email about it, with the deadline highlighted."""
    ticket, late = alert
    state = 'late' if late else 'due soon'
    notify(person, alert.bell, kind='SLA', ticket=ticket)
    return ticket_mail(
        ticket, person, f'{ONLY_IT}, {alert.words}',
        f'The first reply is {state}' if alert.first_reply else f'This ticket is {state}',
        'Moving it to Scoping counts as the first reply.' if alert.first_reply else '',
        deadline=('Late since', moment(ticket.due_by), '') if late else ('Due', moment(ticket.due_by), alert.time_left))


def _tell_about_several(person, alerts):
    late = [(alert.ticket, capfirst(alert.words)) for alert in alerts if alert.late]
    soon = [(alert.ticket, capfirst(alert.words)) for alert in alerts if not alert.late]
    heading = _in_a_sentence(len(late), len(soon))
    notify(person, heading, kind='SLA')         # without a ticket it opens the dashboard, which lists them
    return list_mail(person, heading, [('Late', late), ('Due soon', soon)])


def _in_a_sentence(late, soon):
    """'2 tickets are late, 1 is due soon'."""
    parts = []
    for count, state in ((late, 'late'), (soon, 'due soon')):
        if count:
            tickets = '' if parts else ' ticket' if count == 1 else ' tickets'
            parts.append(f"{count}{tickets} {'is' if count == 1 else 'are'} {state}")
    return ', '.join(parts)
