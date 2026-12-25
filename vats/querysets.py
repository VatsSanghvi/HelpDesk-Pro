"""
Every question the app asks about a set of tickets, in one place.

The dashboard, ticket list, navigation, REST API and exports all use these, so
a figure means the same thing wherever it is shown, and the database does the
counting instead of the app loading every ticket to count it.
"""
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Q, QuerySet
from django.utils import timezone

from .attachments import clean_name

OPEN_STATUSES = ('Pending', 'Assigned', 'Scoping', 'In Progress')
CLOSED_STATUSES = ('Completed', 'Cancelled', 'Rejected')


def _average_gap(end, start):
    return Avg(ExpressionWrapper(F(end) - F(start), output_field=DurationField()))


def _hours(gap):
    return None if gap is None else round(gap.total_seconds() / 3600, 1)


class WorknoteQuerySet(QuerySet):

    def visible_to(self, user):
        """A note marked for IT is kept from everyone else, wherever a ticket's history is shown."""
        return self if user.is_it else self.filter(only_it=False)


class AttachmentQuerySet(QuerySet):

    def visible_to(self, user):
        """Files follow the note they came with (Attachment.seen_by says the same about one file)."""
        return self if user.is_it else self.exclude(worknote__only_it=True)

    def keep(self, files, **where):
        """
        Put files that passed the checks where they belong. One that waited with
        a held email is on the disk already, so only its record moves.
        """
        for file in files:
            attachment = file if isinstance(file, self.model) else self.model(
                file=file, name=clean_name(file.name), size=file.size)
            for field, value in where.items():
                setattr(attachment, field, value)
            attachment.save()


class TicketQuerySet(QuerySet):

    def visible_to(self, user):
        """The one place role visibility is decided: Admin sees everything,
        Manager what is assigned to them, Viewer what they raised."""
        if user.role == 'Admin':
            return self.all()
        if user.role == 'Manager':
            return self.filter(assigned_to=user)
        return self.filter(created_by=user)

    def with_names(self):
        """Loads the records a ticket's row prints, in the same query."""
        return self.select_related('category', 'subcategory', 'detail', 'created_by', 'assigned_to',
                                   'customer', 'product', 'service')

    def open(self):
        return self.filter(status__in=OPEN_STATUSES)

    def closed(self):
        return self.filter(status__in=CLOSED_STATUSES)

    def overdue(self, now=None):
        """Still open, and past the deadline."""
        return self.open().filter(due_by__lt=now or timezone.now())

    def figures(self, now=None):
        """
        The headline figures, in one query. On time is judged on finished
        tickets that had a deadline (see Ticket.on_time); an open ticket past
        its deadline is counted under overdue instead.
        """
        def count(**conditions):
            return Count('pk', filter=Q(**conditions))

        row = self.order_by().aggregate(
            total=Count('pk'),
            open=count(status__in=OPEN_STATUSES),
            closed=count(status__in=CLOSED_STATUSES),
            untriaged=count(status='Pending'),
            unassigned=count(status__in=OPEN_STATUSES, assigned_to__isnull=True),
            completed=count(status='Completed'),
            overdue=count(status__in=OPEN_STATUSES, due_by__lt=now or timezone.now()),
            on_time=count(status='Completed', resolved_at__lte=F('due_by')),
            late=count(status='Completed', resolved_at__gt=F('due_by')),
            rated=Count('csat_rating'),
            avg_csat=Avg('csat_rating'),
            avg_first_response=_average_gap('first_response_at', 'created_at'),
            avg_resolution=_average_gap('resolved_at', 'created_at'),
        )
        judged = row['on_time'] + row['late']
        row['on_time_pct'] = round(100 * row['on_time'] / judged, 1) if judged else None
        row['avg_first_response'] = _hours(row['avg_first_response'])
        row['avg_resolution'] = _hours(row['avg_resolution'])
        return row
