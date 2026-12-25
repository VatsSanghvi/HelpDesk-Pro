"""
Every email about a ticket is built and sent here, so the design, the subject
and the failure handling are the same everywhere.

The subject always starts with the ticket number in square brackets. That is
what lets a reply to any of these emails find its way back to the ticket.
"""
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Thread

from django.conf import settings
from django.core.mail import EmailMultiAlternatives, get_connection
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.text import Truncator

from .attachments import names
from .company import company, sender
from .models import Ticket

log = logging.getLogger(__name__)

SMTP = 'tickit.email_backend.EmailBackend'
# Starts the subject of an email that nobody outside IT gets. It is also how
# vats/inbound.py knows that an answer to it must stay inside IT.
ONLY_IT = 'Only for IT'
SHORT = 'D j M, H:i'
LIST_LENGTH = 25
_collected = ContextVar('collected_emails', default=None)


def moment(value, form='D j M Y, H:i T'):
    """A time on the company's clock. The full form names the zone: the reader may be anywhere."""
    return date_format(timezone.localtime(value, company().zone), form)


def _facts(ticket, person):
    """What the email says about the ticket, as (label, value). Empty values are left out."""
    due = 'First reply due' if ticket.sla_phase == 'response' else 'Due'
    category = ' / '.join(str(level) for level in (ticket.category, ticket.subcategory, ticket.detail) if level)
    facts = [
        ('Status', ticket.status),
        ('Assigned to', ticket.assigned_to.get_full_name() if ticket.assigned_to else 'Not assigned yet'),
        ('Priority', ticket.get_priority_display()),
        (due, moment(ticket.due_by) if ticket.due_by and ticket.is_open() else ''),
        ('Time taken', ticket.turnaround_text),
        ('Category', category),
        ('Raised by', ticket.created_by.get_full_name() if person != ticket.created_by else ''),
        ('Raised', moment(ticket.created_at)),
    ]
    return [(label, value) for label, value in facts if value]


def _who_reads_an_answer(ticket, person, subject):
    """Said at the end of each email. Empty when no mailbox turns answers into notes."""
    if not settings.SUPPORT_IMAP_USER:
        return ''
    if subject.startswith(ONLY_IT):
        return 'A reply stays inside IT.'
    if person == ticket.created_by:
        return 'Reply to this email to add a note to it.'
    return f'A reply goes to {ticket.created_by.get_full_name()} as a note.'


def _address(page, *args):
    """The full address of a page, for a link. Empty when .env does not say where the site is."""
    return f'{settings.SITE_URL}{reverse(page, args=args)}' if settings.SITE_URL else ''


def _readable(field, value):
    """'P2' is written as 'P2 - High', the way the facts write it."""
    return dict(Ticket.priority_choice).get(value, value) if field == 'Priority' else value


def _mail(person, subject, template, context, **headers):
    """An email in both forms, from templates/emails/<template>.html and .txt."""
    mail = EmailMultiAlternatives(
        subject,
        render_to_string(f'emails/{template}.txt', context),
        from_email=sender(),
        to=[person.email],
        reply_to=[settings.SUPPORT_IMAP_USER] if settings.SUPPORT_IMAP_USER else None,
        # Asks out-of-office replies not to answer, which would otherwise add notes to the ticket.
        headers={'Auto-Submitted': 'auto-generated', 'X-Auto-Response-Suppress': 'All', **headers},
    )
    mail.attach_alternative(render_to_string(f'emails/{template}.html', context), 'text/html')
    return mail


def ticket_mail(ticket, person, subject, heading, message, changes=(), note='', files=(), deadline=()):
    """
    One email to one person about `ticket`. `changes` (field, old, new), `note`
    and `files` are what the step did: they stand first, in a highlighted panel.
    A warning has its `deadline` there instead (label, moment, time left).
    Files are named, never sent along: whoever opens one signs in first.
    """
    changed = [{'label': c.field, 'value': _readable(c.field, c.new), 'old': _readable(c.field, c.old)} for c in changes]
    named = {c.field for c in changes} | ({'Due', 'First reply due'} if deadline else set())
    facts = [fact for fact in _facts(ticket, person) if fact[0] not in named]
    # Whoever wrote the description only needs it back once, to check that it and its files arrived.
    description = '' if (changes or note or files) and person == ticket.created_by else ticket.problem_descp
    sent_along = names(ticket.attachments.filter(worknote=None)) if description else ''
    if sent_along:
        facts.append(('Files', sent_along))
    context = {
        'ticket': ticket, 'heading': heading, 'message': message,
        'changed': changed, 'note': note, 'files': names(files), 'facts': facts, 'description': description,
        'deadline': dict(zip(('label', 'value', 'left'), deadline)),
        'link': _address('ticket_detail', ticket.pk),
        'link_text': 'Rate how it went' if ticket.status == 'Completed' and person == ticket.created_by else 'Open the ticket',
        'answer': _who_reads_an_answer(ticket, person, subject),
        'why': ('you raised this ticket' if person == ticket.created_by else
                'you are an Admin' if person.role == 'Admin' else 'you work on this ticket'),
    }
    # A title can hold anything a person typed. On one line it cannot add a header.
    title = Truncator(' '.join(ticket.title.split())).chars(80)
    # Mail programs keep emails that share a reference in one conversation.
    reference = f'<{ticket.number}.{ticket.created_at:%Y%m%d%H%M%S}@helpdesk-pro>'
    return _mail(person, f'[{ticket.number}] {subject}: {title}', 'ticket', context, References=reference)


def list_mail(person, heading, sections):
    """
    One email to someone in IT about several tickets. `sections` holds (title,
    [(ticket, what to say about it)]), the most urgent first: that one is highlighted.
    """
    def row(ticket, words):
        owner = ticket.assigned_to.get_full_name() if ticket.assigned_to else 'Not assigned'
        facts = [words, ticket.number, ticket.get_priority_display()] + ([owner] if person.role == 'Admin' else [])
        return {'title': ticket.title, 'facts': facts, 'link': _address('ticket_detail', ticket.pk)}

    return _mail(person, heading, 'tickets', {
        'heading': heading, 'link': _address('home'),
        'sections': [{'title': title, 'rows': [row(*line) for line in lines[:LIST_LENGTH]], 'more': len(lines[LIST_LENGTH:])}
                     for title, lines in sections if lines],
        'why': 'you are an Admin' if person.role == 'Admin' else 'you work on these tickets',
    })


def send(mails):
    """
    Hand the emails to the mail server. Never raises: a mail server problem
    must not undo the step that caused the emails, so it is logged instead.

    Signing in to a mail server takes a second or more. Over SMTP that happens
    in the background, once for all of them, so nobody waits for it.
    """
    collected = _collected.get()
    if collected is not None:
        collected.extend(mails)
    elif not mails:
        return
    elif settings.EMAIL_BACKEND == SMTP:
        Thread(target=_deliver, args=(mails,), name='ticket-emails').start()
    else:
        _deliver(mails)


@contextmanager
def one_delivery(all_or_nothing=False):
    """
    Everything sent inside this block goes out together, over one connection to
    the mail server. With `all_or_nothing`, an error in the block means none of it does.
    """
    mails = []
    token = _collected.set(mails)
    try:
        yield
    except BaseException:
        if all_or_nothing:
            mails.clear()
        raise
    finally:
        _collected.reset(token)
        send(mails)


def _deliver(mails):
    connection = get_connection()
    try:
        connection.open()
        for mail in mails:
            try:
                connection.send_messages([mail])
            except Exception as error:      # noqa: BLE001 - one bad address must not stop the others
                log.error('Email "%s" was not sent: %s', mail.subject, error)
    except Exception as error:              # noqa: BLE001 - see send()
        log.error('%d ticket email(s) were not sent. The mail server said: %s', len(mails), error)
    finally:
        connection.close()
