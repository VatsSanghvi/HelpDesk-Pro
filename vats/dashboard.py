"""
Dashboard context, one shape per role.

The dashboard answers "what needs me now" before it shows any totals, so the
lists here are ordered by urgency and built on the server: they are the page,
not a widget that loads afterwards. Only the charts further down the page are
fetched from the analytics API.
"""
from collections import defaultdict
from datetime import timedelta
from statistics import median

from django.db.models import Avg, Count, Q
from django.urls import reverse
from django.utils import timezone

from registration.models import User
from .models import InboundEmail, Ticket
from .querysets import CLOSED_STATUSES, OPEN_STATUSES
from .worktime import counted_seconds, duration_text, working_seconds

RECENT_DAYS = 90    # typical times and the rating cover this long, so they move when the service does
BOARD_ROWS = 7      # open tickets shown before "All tickets"; keeps the figures row in the first screen
TRIAGE_ROWS = 4     # untriaged tickets shown before "and N more"

# The runway: every open ticket on the clock, placed by how long it has left.
# The scale is piecewise so the next hour gets as much room as the next two
# days: (seconds left, % across the runway). Overdue tickets sit left of now.
RUNWAY_STOPS = (
    (-3 * 3600, 2), (0, 12), (3600, 28), (4 * 3600, 48), (24 * 3600, 78), (72 * 3600, 98),
)
RUNWAY_TICKS = ((5, 'Overdue'), (28, '1 hour'), (48, '4 hours'), (78, '24 hours'), (98, '3 days'))
RUNWAY_LANES = ('P1', 'P2', 'P3', 'P4')
RUNWAY_GAP = 11     # % two chips in one lane keep apart, a chip's width on a laptop, before the second drops a row


def _plural(count, singular, plural=None):
    return singular if count == 1 else (plural or singular + 's')


def _typical(seconds):
    """
    The middle value as text, or None. A few tickets that wait for weeks pull an
    average far away from what most people experience, but not the middle. The
    Power BI report does the same, so both show the same times.
    """
    return duration_text(median(seconds)) if seconds else None


def typical_first_response(tickets):
    """Typical time to a first response over the last RECENT_DAYS, as text, or None."""
    since = timezone.now() - timedelta(days=RECENT_DAYS)
    return _typical([counted_seconds(raised, replied) for raised, replied in
                       tickets.filter(first_response_at__gte=since).values_list('created_at', 'first_response_at')])


def _recent_turnarounds(tickets):
    """Working seconds from assignment to completion, per person, over the last RECENT_DAYS."""
    since, by_person = timezone.now() - timedelta(days=RECENT_DAYS), defaultdict(list)
    done = tickets.filter(status='Completed', resolved_at__gte=since, assigned_at__isnull=False)
    for person, assigned, finished in done.values_list('assigned_to_id', 'assigned_at', 'resolved_at'):
        by_person[person].append(working_seconds(assigned, finished))
    return by_person


def _category_tree(tickets):
    """Ticket counts by category, subcategory and detail, largest first."""
    tree = {}
    rows = tickets.order_by().values_list('category__name', 'subcategory__name', 'detail__name').annotate(n=Count('pk'))
    for category, subcategory, detail, n in rows:
        cat = tree.setdefault(category or 'No category yet', {'count': 0, 'subs': {}})
        cat['count'] += n
        if subcategory:
            sub = cat['subs'].setdefault(subcategory, {'count': 0, 'details': {}})
            sub['count'] += n
            if detail:
                sub['details'][detail] = sub['details'].get(detail, 0) + n
    largest_first = lambda items: sorted(items, key=lambda kv: (-kv[1]['count'], kv[0]))
    return [
        {'name': name, 'count': cat['count'], 'subs': [
            {'name': sub_name, 'count': sub['count'], 'details': sorted(sub['details'].items(), key=lambda kv: -kv[1])}
            for sub_name, sub in largest_first(cat['subs'].items())
        ]}
        for name, cat in largest_first(tree.items())
    ]


def _headline(late, soon, untriaged, open_count, mine=False):
    """
    One sentence, worst news first. `mine` words it for a personal queue
    ("2 of your tickets") instead of the whole desk ("2 tickets").
    """
    def subject(count):
        return f"{count} of your tickets" if mine else f"{count} {_plural(count, 'ticket')}"

    if late:
        verb, its = ('is', 'its') if late == 1 else ('are', 'their')
        return f"{subject(late)} {verb} past {its} SLA deadline"
    if untriaged:
        verb = 'is' if untriaged == 1 else 'are'
        return f"{untriaged} new {_plural(untriaged, 'ticket')} {verb} waiting for triage"
    if soon:
        verb, its = ('is', 'its') if soon == 1 else ('are', 'their')
        return f"{subject(soon)} {verb} close to {its} SLA deadline"
    if open_count == 1:
        return "Your one open ticket is on time" if mine else "The one open ticket is on time"
    if open_count:
        return f"All {open_count} of your open tickets are on time" if mine else f"All {open_count} open tickets are on time"
    return "No open tickets"


def _runway_x(seconds_left):
    """Where a deadline sits across the runway, as a percentage of its width."""
    stops = RUNWAY_STOPS
    if seconds_left <= stops[0][0]:
        return stops[0][1]
    for (s0, x0), (s1, x1) in zip(stops, stops[1:]):
        if seconds_left <= s1:
            return round(x0 + (seconds_left - s0) / (s1 - s0) * (x1 - x0), 1)
    return stops[-1][1]


def _runway(clocked, clocks):
    """
    One lane per priority, each open ticket a chip at its deadline. Chips that
    would overlap drop to the next row of their lane. Tone follows the waiting
    clock: late (overdue), soon (last quarter of its time) or ok.
    """
    now = timezone.now()
    lanes = []
    for priority in RUNWAY_LANES:
        placed, chips = [], []
        for t in clocked:
            if t.priority != priority or not clocks.get(t.pk):
                continue
            seconds_left = (t.due_by - now).total_seconds()
            x = _runway_x(seconds_left)
            row = 0
            while any(r == row and abs(px - x) < RUNWAY_GAP for px, r in placed):
                row += 1
            placed.append((x, row))
            number = (t.number or '')[3:].lstrip('0') or str(t.pk)
            chips.append({
                'ticket': t,
                'x': x,
                'row': row,
                'tone': clocks[t.pk]['tone'],
                'number': number,
                'phase': 'Response' if t.sla_phase == 'response' else 'Resolution',
                'beyond': seconds_left > RUNWAY_STOPS[-1][0],
            })
        lanes.append({
            'priority': priority,
            'chips': chips,
            'rows': max([r for _, r in placed], default=0) + 1,
        })
    return {
        'lanes': lanes,
        'ticks': [{'x': x, 'label': label} for x, label in RUNWAY_TICKS],
        'now_x': RUNWAY_STOPS[1][1],
        'count': sum(len(lane['chips']) for lane in lanes),
    }


def build_dashboard(user):
    scoped = Ticket.objects.visible_to(user)
    open_tickets = list(scoped.open().with_names())
    figures = scoped.figures()

    # Tickets with a running clock, most urgent first. Untriaged tickets have
    # no deadline yet, so they are listed separately rather than sorted last.
    clocked = sorted((t for t in open_tickets if t.due_by), key=lambda t: t.due_by)
    clocks = {t.pk: t.sla_clock for t in clocked}
    late = [t for t in clocked if clocks[t.pk] and clocks[t.pk]['tone'] == 'late']
    soon = [t for t in clocked if clocks[t.pk] and clocks[t.pk]['tone'] == 'soon']
    untriaged = sorted((t for t in open_tickets if t.status == 'Pending'), key=lambda t: t.created_at)

    by_status = dict(scoped.order_by().values_list('status').annotate(n=Count('pk')))
    turnarounds = _recent_turnarounds(scoped)
    ratings = scoped.filter(resolved_at__gte=timezone.now() - timedelta(days=RECENT_DAYS)).aggregate(
        average=Avg('csat_rating'), rated=Count('csat_rating'))

    context = {
        'recent_days': RECENT_DAYS,
        'turnaround': _typical([seconds for person in turnarounds.values() for seconds in person]),
        'first_response': typical_first_response(scoped),
        'avg_csat': None if ratings['average'] is None else round(ratings['average'], 1),
        'rated_count': ratings['rated'],
        'statuses': [{'status': name, 'count': by_status.get(name, 0)} for name in OPEN_STATUSES + CLOSED_STATUSES],
        'total_count': figures['total'],
        'category_tree': _category_tree(scoped) if user.role in ('Admin', 'Manager') else [],
        'board': clocked[:BOARD_ROWS],
        'board_more': max(0, len(clocked) - BOARD_ROWS),
        'open_count': len(open_tickets),
        'late_count': len(late),
        'soon_count': len(soon),
        'untriaged_count': len(untriaged),
        'runway': _runway(clocked, clocks) if user.role in ('Admin', 'Manager') else None,
    }

    if user.role == 'Admin':
        context['headline'] = _headline(len(late), len(soon), len(untriaged), len(open_tickets))
        # The sentences under the headline are also the shortcuts: on a phone
        # the triage panel is a long scroll away, the sentence about it is not.
        parts = []
        if late and untriaged:
            verb = 'is' if len(untriaged) == 1 else 'are'
            parts.append({
                'text': f"{len(untriaged)} new {_plural(len(untriaged), 'ticket')} {verb} waiting for triage.",
                'url': reverse('ticket_list_status', args=['Pending']),
            })
        if open_tickets:
            parts.append({
                'text': f"{len(open_tickets)} {'is' if len(open_tickets) == 1 else 'are'} open in total.",
                'url': reverse('ticket_list'),
            })
        else:
            parts.append({'text': "New tickets appear here as soon as someone raises one."})
        context['lede_parts'] = parts
        context['untriaged'] = untriaged[:TRIAGE_ROWS]
        context['untriaged_more'] = max(0, len(untriaged) - TRIAGE_ROWS)

        load = {row['assigned_to']: row for row in scoped.order_by().values('assigned_to').annotate(
            total=Count('pk'), open=Count('pk', filter=Q(status__in=OPEN_STATUSES)),
            resolved=Count('pk', filter=Q(status='Completed')))}
        late_by_person = defaultdict(int)
        for ticket in late:
            late_by_person[ticket.assigned_to_id] += 1
        team = [{
            'user': person,
            **{key: load.get(person.pk, {}).get(key, 0) for key in ('total', 'open', 'resolved')},
            'late': late_by_person[person.pk],
            'turnaround': _typical(turnarounds.get(person.pk)),
        } for person in User.objects.managers().order_by('first_name')]
        context['team'] = sorted(team, key=lambda m: -m['open'])
        context['held_count'] = InboundEmail.objects.filter(status='Held').count()

    elif user.role == 'Manager':
        context['headline'] = _headline(len(late), len(soon), 0, len(open_tickets), mine=True)
        if open_tickets:
            context['lede_parts'] = [{
                'text': (
                    f"{len(open_tickets)} {_plural(len(open_tickets), 'ticket')} "
                    f"{'is' if len(open_tickets) == 1 else 'are'} assigned to you and still open."
                ),
                'url': reverse('my_tickets'),
            }]
        else:
            context['lede_parts'] = [{'text': "Tickets appear here when an Admin assigns them to you."}]
        context['stages'] = [
            {'status': name, 'count': by_status.get(name, 0)}
            for name in ('Assigned', 'Scoping', 'In Progress')
        ]
        context['resolved_count'] = figures['closed']

    else:  # Viewer
        mine_open = sorted(open_tickets, key=lambda t: t.created_at, reverse=True)
        count = len(mine_open)
        if count:
            context['headline'] = f"You have {count} open {_plural(count, 'ticket')}"
            context['lede_parts'] = [{'text': "Each one shows where it stands and when it is due. You will get an email when its status changes."}]
        else:
            context['headline'] = "You have no open tickets"
            context['lede_parts'] = [{'text': "Something not working? Raise a ticket and the IT team will pick it up."}]
        context['my_open'] = mine_open
        context['my_closed'] = list(scoped.closed().order_by('-updated_at')[:5])

    return context
