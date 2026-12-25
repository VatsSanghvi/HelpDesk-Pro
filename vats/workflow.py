"""
The steps a ticket goes through, and what follows from each one.

Every step saves the ticket, writes its history, and tells the people on the
ticket in the bell and by email. The pages, the bulk actions, the REST API and
the support mailbox all call these functions, so a step has the same effect
wherever it is taken from, and the email always agrees with the history.

Who may take a step is decided before it gets here (registration/decorators.py).
Whether the ticket is in a state that allows it is decided here.
"""
from typing import NamedTuple, Optional

from django.db import transaction
from django.utils import timezone
from django.utils.text import Truncator

from registration.models import User
from .attachments import names
from .mailer import ONLY_IT, send, ticket_mail
from .models import Attachment, Worknote, notify
from .sla import start_sla


class NotPossible(Exception):
    """The ticket is not in a state that allows this step. The message says why."""


class Change(NamedTuple):
    """One field that changed: a line in the history and a highlighted line in the email."""
    field: str
    old: Optional[str]
    new: str


class News(NamedTuple):
    """What one person is told: a line in the bell, and an email with the same news."""
    person: Optional[User]
    bell: str
    subject: str
    heading: str
    message: str
    kind: str = 'Status'


# What a Manager can move a ticket on to, one step at a time.
NEXT_STATUS = {'Assigned': 'Scoping', 'Scoping': 'In Progress', 'In Progress': 'Completed'}
# The same steps in words the person who raised the ticket understands.
IN_WORDS = {
    'Scoping': '{} is finding out what it needs.',
    'In Progress': '{} is working on it now.',
    'Completed': '{} finished work on it.',
}


def _save_and_tell(ticket, actor, news, changes=(), note='', files=(), only_it=False):
    """
    Save the step and its history together, then tell each person in `news`
    except the one who did it. With `only_it`, nobody outside IT gets the note
    or its files. Files are written last, so a step that fails leaves none behind.
    """
    with transaction.atomic():
        ticket.save()
        Worknote.objects.bulk_create([
            Worknote(ticket=ticket, type='Field', commented_by=actor, comment='',
                     field_name=change.field, old_value=change.old or 'None', new_value=change.new)
            for change in changes
        ])
        for item in news:
            notify(item.person, item.bell, kind=item.kind, ticket=ticket, actor=actor)
        if note or files:
            worknote = Worknote.objects.create(
                ticket=ticket, type='Comment', commented_by=actor, comment=note, only_it=only_it)
            Attachment.objects.keep(files, ticket=ticket, worknote=worknote, uploaded_by=actor)
    mails = []
    for item in news:
        if item.person and item.person != actor and item.person.is_active:
            may_read = item.person.is_it or not only_it
            mails.append(ticket_mail(ticket, item.person, item.subject, item.heading, item.message, changes,
                                     note=note if may_read else '', files=files if may_read else ()))
    send(mails)


def raise_ticket(ticket, files=()):
    """A new ticket: every Admin hears that it is waiting, and the person who raised it gets its number."""
    requester = ticket.created_by
    ticket.status = 'Pending'
    with transaction.atomic():
        ticket.save()
        Worknote.objects.create(ticket=ticket, type='Create', comment='', commented_by=requester)
        how = 'emailed in' if ticket.source == 'Email' else 'raised'
        for admin in User.objects.admins():
            notify(admin, f'{requester.get_full_name()} {how} {ticket.number} — awaiting triage',
                   kind='Assigned', ticket=ticket, actor=requester)
        Attachment.objects.keep(files, ticket=ticket, uploaded_by=requester, email=None)
    send([ticket_mail(
        ticket, requester, 'Received', 'We received your ticket',
        'An admin will review it and assign it. You will get an email each time something changes.')])
    return ticket


def assign(ticket, admin):
    """Triage. `ticket` already carries the category, priority and manager the Admin chose."""
    if ticket.status != 'Pending':
        raise NotPossible(f'{ticket.number} is {ticket.status}. Only a Pending ticket can be assigned.')
    manager = ticket.assigned_to
    ticket.status = 'Assigned'
    ticket.assigned_at = timezone.now()
    changes = [Change('Status', 'Pending', 'Assigned'),
               Change('Assigned to', None, manager.get_full_name()),
               Change('Priority', None, ticket.priority)]
    _save_and_tell(ticket, admin, [
        News(manager, f'{admin.get_full_name()} assigned you {ticket.number} ({ticket.priority} priority)',
             'Assigned to you', 'This ticket is yours',
             f'{admin.get_full_name()} assigned it to you.', kind='Assigned'),
        News(ticket.created_by, f'{ticket.number} was approved and assigned to {manager.get_full_name()}',
             f'Assigned to {manager.get_full_name()}', f'{manager.get_full_name()} has your ticket',
             'An admin reviewed it, set its priority and assigned it.'),
    ], changes)


def reject(ticket, admin):
    if ticket.status != 'Pending':
        raise NotPossible('Only a Pending ticket can be rejected.')
    ticket.status = 'Rejected'
    _save_and_tell(ticket, admin, [
        News(ticket.created_by, f'{ticket.number} was rejected by {admin.get_full_name()}',
             'Rejected', 'Your ticket was rejected',
             'An admin reviewed it and rejected it. If you still need help, raise a new one with more detail.'),
    ], [Change('Status', 'Pending', 'Rejected')])


def move(ticket, manager, new_status):
    """One step of the Manager's work. A ticket cannot jump ahead or be moved twice."""
    old = ticket.status
    if NEXT_STATUS.get(old) != new_status:
        raise NotPossible(f'{ticket.number} is {old}, so it cannot move to {new_status}.')
    ticket.status = new_status
    _save_and_tell(ticket, manager, [
        News(ticket.created_by, f'{ticket.number} moved to {new_status}', new_status,
             'Your ticket is completed' if new_status == 'Completed' else f'Your ticket is now {new_status}',
             IN_WORDS[new_status].format(manager.get_full_name())),
    ], [Change('Status', old, new_status)])


def cancel(ticket, person):
    """By the person who raised it, or by the Manager working on it."""
    if not ticket.is_open():
        raise NotPossible(f'{ticket.number} is already {ticket.status}.')
    old, ticket.status = ticket.status, 'Cancelled'
    if person != ticket.created_by and not ticket.first_response_at:
        ticket.first_response_at = timezone.now()       # IT did answer: with a cancellation
    who = person.get_full_name()
    bell = f'{ticket.number} was cancelled by {who}'
    _save_and_tell(ticket, person, [
        News(ticket.created_by, bell, 'Cancelled', 'Your ticket was cancelled',
             f'{who} cancelled it. If you still need help, raise a new one.'),
        # Whoever was working on it needs to know to stop.
        News(ticket.assigned_to, bell, 'Cancelled', 'This ticket was cancelled',
             f'{who} cancelled it, so there is nothing more to do.'),
    ], [Change('Status', old, 'Cancelled')])


def update(ticket, person, priority, owner, reason=''):
    """
    A new priority, a new owner, or both. Transfers come through here too.
    A new priority restarts the deadline; a new owner takes the ticket out of
    the previous person's queue. The reason for a transfer stays inside IT.
    """
    if ticket.status not in NEXT_STATUS:
        raise NotPossible(f'{ticket.number} is {ticket.status}, so it cannot be changed.')
    who, previous, changes, news = person.get_full_name(), ticket.assigned_to, [], []

    if priority != ticket.priority:
        changes.append(Change('Priority', ticket.priority, priority))
        ticket.priority = priority
        start_sla(ticket, ticket.assigned_at or timezone.now())

    if owner != previous:
        changes.append(Change('Assigned to', previous.get_full_name() if previous else None, owner.get_full_name()))
        ticket.assigned_to = owner
        moved = f'{ticket.number} was transferred to {owner.get_full_name()}'
        news = [
            News(owner, f'{who} transferred {ticket.number} to you', 'Transferred to you', 'This ticket is now yours',
                 f'{who} transferred it to you.', kind='Assigned'),
            News(previous, moved, f'Transferred to {owner.get_full_name()}', f'{owner.get_full_name()} has this ticket now',
                 f'{who} transferred it, so it has left your list.', kind='Assigned'),
            News(ticket.created_by, moved, f'Now with {owner.get_full_name()}', f'{owner.get_full_name()} has your ticket now',
                 f'{who} transferred it.'),
        ]
    elif changes:
        level = ticket.get_priority_display()
        bell = f'{who} changed the priority of {ticket.number} to {ticket.priority}'
        news = [
            News(ticket.created_by, bell, f'Priority {level}', f'Your ticket is now {level}',
                 f'{who} changed its priority, which also changes when it is due.'),
            News(owner, bell, f'Priority {level}', f'This ticket is now {level}',
                 f'{who} changed its priority, which also changes when it is due.'),
        ]
    if changes:
        _save_and_tell(ticket, person, news, changes, f'Transfer reason: {reason}' if reason else '', only_it=True)


def add_note(ticket, person, text, only_it=False, files=()):
    """
    A note from anyone on the ticket: words, files or both. The other side of
    the conversation hears about it. A note marked `only_it` goes to the Manager on
    the ticket and to the Admins who wrote one before; nobody outside IT can write
    or read one.
    """
    who = person.get_full_name()
    if text:
        what, did = 'Note', 'wrote on'
        bell = f'{who} commented on {ticket.number}: {Truncator(text).chars(61)}'
    else:
        what = 'A file' if len(files) == 1 else f'{len(files)} files'
        did = f'added {what.lower()} to'
        bell = f'{who} {did} {ticket.number}: {Truncator(names(files)).chars(90)}'
    if only_it and person.is_it:
        admins = User.objects.admins().filter(worknote__ticket=ticket, worknote__only_it=True)
        _save_and_tell(ticket, person, [
            News(member, bell, f'{ONLY_IT}, from {who}', f'{who} {did} this ticket, for IT only',
                 f'{ticket.created_by.get_full_name()} cannot see it.', kind='Comment')
            for member in dict.fromkeys([ticket.assigned_to, *admins])
        ], note=text, files=files, only_it=True)
        return
    _save_and_tell(ticket, person, [
        News(ticket.created_by, bell, f'{what} from {who}', f'{who} {did} your ticket', '', kind='Comment'),
        News(ticket.assigned_to, bell, f'{what} from {who}', f'{who} {did} this ticket', '', kind='Comment'),
    ], note=text, files=files)


def remove_file(attachment, person):
    """Takes a file off its ticket for good. The history keeps its name, where people could see the file."""
    with transaction.atomic():
        Worknote.objects.create(
            ticket=attachment.ticket, type='Field', commented_by=person, comment='', field_name='File',
            old_value=attachment.name, new_value='Removed',
            only_it=bool(attachment.worknote and attachment.worknote.only_it))
        attachment.delete()
