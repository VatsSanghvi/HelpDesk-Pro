"""
The ticket pages: raise, list, open, move on, plus the Admin's categories and inbox.

A view checks who is asking and shows the result. What a step does to a ticket,
and who hears about it, is in vats/workflow.py.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Case, Count, F, IntegerField, Prefetch, Q, Value, When
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.cache import get_conditional_response
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from registration.decorators import adminnotallowed, admin_required, assigned_manager_required, viewer_required, viewernotallowed
from . import inbound, workflow
from .dashboard import typical_first_response
from .forms import (
    CategoryForm, DetailForm, NoteForm, SubcategoryForm, TicketApproveForm, TicketForm, TicketTransferForm, TicketUpdateForm,
)
from .mailer import one_delivery
from .models import Attachment, Category, Detail, InboundEmail, Notification, Subcategory, Ticket


def _sent(request):
    """What a form was filled in with, or None while it is only being shown."""
    return request.POST if request.method == 'POST' else None


def _sent_files(request):
    """The files that came with it, or None likewise."""
    return request.FILES if request.method == 'POST' else None


def _take(request, step, ticket, *args, done=''):
    """Take a step on a ticket and say how it went. True when it happened."""
    try:
        step(ticket, request.user, *args)
    except workflow.NotPossible as reason:
        messages.warning(request, str(reason))
        return False
    if done:
        messages.success(request, done)
    return True


def _tickets(count):
    return f'{count} ticket{"" if count == 1 else "s"}'


@login_required
@viewer_required
def ticket_create(request):
    form = TicketForm(_sent(request), _sent_files(request))
    if form.is_valid():
        ticket = form.save(commit=False)
        ticket.created_by = request.user
        workflow.raise_ticket(ticket, form.cleaned_data['files'])
        messages.success(request, f'{ticket.number} raised. You will get an email each time something changes.')
        return redirect('ticket_list')
    return render(request, 'vats/ticket_create.html', {'form': form})


def role_scoped_tickets(user):
    """The tickets this person may see, with the names each row prints."""
    return Ticket.objects.visible_to(user).with_names()


def ticket_list_context(request, tickets, status=None, page_title=None, my_view=False):
    """
    Shared context builder for every screen that renders the ticket table:
    status counts for the filter pills, search, the stat strip, pagination.
    """
    search = (request.GET.get('q') or '').strip()
    for word in search.split():
        tickets = tickets.filter(
            Q(number__icontains=word) | Q(title__icontains=word) | Q(problem_descp__icontains=word)
            | Q(assigned_to__first_name__icontains=word) | Q(assigned_to__last_name__icontains=word)
            | Q(created_by__first_name__icontains=word) | Q(created_by__last_name__icontains=word)
        )

    # Counts come off the role-scoped set before status filtering, so the pills
    # show totals rather than "7" next to the status you already picked.
    scoped = role_scoped_tickets(request.user)
    raw_counts = dict(scoped.order_by().values_list('status').annotate(n=Count('id')))
    # Django templates can't resolve a dict key containing a space, so
    # "In Progress" is exposed as "InProgress".
    counts = {(k or '').replace(' ', ''): v for k, v in raw_counts.items()}
    figures = scoped.figures()

    # What needs attention next comes first: tickets on the clock by deadline,
    # then untriaged ones longest-waiting first, then closed ones newest first.
    tickets = tickets.annotate(
        urgency=Case(
            When(status__in=Ticket.CLOSED_STATUSES, then=Value(2)),
            When(due_by__isnull=True, then=Value(1)),
            default=Value(0),
            output_field=IntegerField(),
        ),
    ).order_by(
        'urgency',
        Case(When(urgency=0, then=F('due_by'))),
        Case(When(urgency=1, then=F('created_at'))),
        '-created_at',
    )
    paginator = Paginator(tickets, 15)
    page_obj = paginator.get_page(request.GET.get('page'))

    return {
        'tickets': page_obj,
        'page_obj': page_obj,
        'paginator': paginator,
        'status': status,
        'page_title': page_title,
        'my_view': my_view,
        'search': search,
        'status_counts': counts,
        'stats': {
            'unassigned':   figures['unassigned'],
            'breached':     figures['overdue'],
            'first_response': typical_first_response(scoped),
            'resolution_rate': round(figures['closed'] / figures['total'] * 100, 1) if figures['total'] else None,
        },
    }


@login_required
def ticket_list(request):
    tickets = role_scoped_tickets(request.user)
    return render(request, 'vats/ticket_list.html', ticket_list_context(request, tickets))
    
@login_required
def notification_open(request, id):
    """
    Mark a notification read and go where it points.

    Read-on-click rather than read-on-view: opening the dropdown to look is
    not the same as having dealt with the thing.
    """
    notification = Notification.objects.filter(id=id, recipient=request.user).first()
    if not notification:
        messages.warning(request, 'That notification is not available.')
        return redirect('home')

    notification.is_read = True
    notification.save(update_fields=['is_read'])

    if notification.ticket_id:
        return redirect('ticket_detail', notification.ticket_id)
    return redirect('home')


@login_required
@require_POST
def notifications_mark_all_read(request):
    """Clear the badge in one go, returning the user to where they were."""
    Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)

    # Validate the referer before trusting it — an unchecked redirect back to
    # whatever the header says is an open-redirect vector.
    referer = request.META.get('HTTP_REFERER')
    if referer and url_has_allowed_host_and_scheme(
        referer, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(referer)
    return redirect('home')


@login_required
def my_tickets(request):
    """
    Personal actionable queue — distinct from the full role-wide table above.
    Admin   -> tickets waiting on their own approval decision
    Manager -> tickets assigned to them that are still open
    Viewer  -> tickets they raised that are still open
    """
    if request.user.role == "Admin":
        tickets = role_scoped_tickets(request.user).filter(status='Pending')
        title = 'Waiting for your approval'
    else:
        tickets = role_scoped_tickets(request.user).open()
        title = ('Your open tickets' if request.user.role == "Viewer"
                 else 'Open and assigned to you')

    return render(
        request, 'vats/ticket_list.html',
        ticket_list_context(request, tickets, page_title=title, my_view=True),
    )


# action: (who may take it, what happened, the step)
BULK_ACTIONS = {
    'reject':   ('Admin', 'rejected', workflow.reject),
    'complete': ('Manager', 'completed', lambda ticket, user: workflow.move(ticket, user, 'Completed')),
    'delete':   ('Admin', 'deleted', lambda ticket, user: ticket.delete()),
}


@login_required
@require_POST
def ticket_bulk_action(request):
    """One step on every ticked ticket. The same step, checks and emails as taking it one at a time."""
    next_view = request.POST.get('next')
    if next_view not in ('ticket_list', 'my_tickets'):
        next_view = 'ticket_list'
    ticked = [int(id) for id in request.POST.getlist('ticket_ids') if id.isdigit()]
    role, outcome, step = BULK_ACTIONS.get(request.POST.get('bulk_action'), (None, None, None))
    if not ticked or request.user.role != role:
        messages.warning(request, 'Nothing changed. Tick at least one ticket and choose an action.')
        return redirect(next_view)

    done, refused = 0, []
    with one_delivery():
        for ticket in role_scoped_tickets(request.user).filter(id__in=ticked):
            try:
                step(ticket, request.user)
                done += 1
            except workflow.NotPossible as reason:
                refused.append(reason)
    if done:
        messages.success(request, f'{_tickets(done)} {outcome}.')
    if refused:
        messages.warning(request, f'{_tickets(len(refused))} not {outcome}. {refused[0]}')
    return redirect(next_view)


@login_required
def ticket_list_status(request, status):
    tickets = role_scoped_tickets(request.user).filter(status=status)
    return render(
        request, 'vats/ticket_list.html',
        ticket_list_context(request, tickets, status=status),
    )


@login_required
def ticket_detail(request, id):
    ticket = get_object_or_404(Ticket.objects.with_names(), id=id)

    # Access is decided before anything is read from or written by the request:
    # only the person who raised it, the Manager it is assigned to, or an Admin.
    if not ticket.seen_by(request.user):
        messages.warning(request, 'You are not allowed to access this page.')
        return redirect('home')

    form = NoteForm(_sent(request), _sent_files(request))
    if form.is_valid():
        note = form.cleaned_data
        workflow.add_note(ticket, request.user, note['work_note'], only_it=note['only_it'], files=note['files'])
        return redirect('ticket_detail', id)        # so refreshing the page does not post it again

    history = ticket.Worknotes.visible_to(request.user).select_related('commented_by').prefetch_related(
        Prefetch('attachments', Attachment.objects.select_related('ticket')))
    return render(request, 'vats/ticket_detail.html', {
        'ticket': ticket, 'form': form,
        'files': ticket.attachments.filter(worknote=None),
        'history': history.order_by('-created_at', '-id'),
    })


# ── Files on a ticket ─────────────────────────────────────────────────────────

@login_required
def attachment_open(request, id):
    """
    Hands a file to someone who may see its ticket. This is the only way to one:
    the folder they are kept in is not served. A picture opens in the browser,
    anything else is downloaded, and neither can run as a page of this site.
    """
    attachment = get_object_or_404(Attachment.objects.select_related('ticket', 'worknote'), id=id)
    if not attachment.seen_by(request.user):
        raise Http404
    headers = {
        'Cache-Control': 'private, no-cache',       # the browser may keep it, but asks here each time
        'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; sandbox",
        'ETag': f'"file-{attachment.pk}"',
    }
    already_there = get_conditional_response(request, etag=headers['ETag'])
    if already_there:
        for name, value in headers.items():
            already_there[name] = value
        return already_there
    try:
        file = attachment.file.open('rb')
    except FileNotFoundError:
        messages.warning(request, f'{attachment.name} is no longer on the server.')
        return redirect('ticket_detail', attachment.ticket_id) if attachment.ticket_id else redirect('inbound_list')
    return FileResponse(file, as_attachment=not attachment.is_picture, filename=attachment.name,
                        content_type=attachment.content_type, headers=headers)


@login_required
@require_POST
def attachment_remove(request, id):
    attachment = get_object_or_404(Attachment.objects.select_related('ticket', 'worknote'), id=id)
    if not attachment.removable_by(request.user):
        raise Http404
    workflow.remove_file(attachment, request.user)
    messages.success(request, f'{attachment.name} removed.')
    return redirect('ticket_detail', attachment.ticket_id)


@login_required
@admin_required
def ticket_approve(request, id):
    """Triage: category, priority and manager, then the ticket is on the clock."""
    ticket = get_object_or_404(Ticket, id=id)
    if ticket.status != 'Pending':
        messages.warning(request, f'{ticket.number} is already {ticket.status}. Only a Pending ticket can be assigned.')
        return redirect('ticket_detail', id)
    form = TicketApproveForm(_sent(request), instance=ticket)
    if form.is_valid():
        ticket = form.save(commit=False)
        _take(request, workflow.assign, ticket, done=f'{ticket.number} assigned to {ticket.assigned_to.get_full_name()}.')
        return redirect('ticket_list')
    return render(request, 'vats/ticket_update.html', {'form': form, 'update_type': 'Assign'})


@login_required
@admin_required
@require_POST
def ticket_reject(request, id):
    _take(request, workflow.reject, get_object_or_404(Ticket, id=id),
          done='Ticket rejected. The person who raised it has been told.')
    return redirect('ticket_detail', id)


def _move(request, id, new_status):
    ticket = get_object_or_404(Ticket, id=id)
    if _take(request, workflow.move, ticket, new_status, done=f'{ticket.number} is now {new_status}.'):
        return redirect('ticket_list')
    return redirect('ticket_detail', id)


@login_required
@assigned_manager_required
@require_POST
def ticket_scoping(request, id):
    return _move(request, id, 'Scoping')


@login_required
@assigned_manager_required
@require_POST
def ticket_inprogress(request, id):
    return _move(request, id, 'In Progress')


@login_required
@assigned_manager_required
@require_POST
def ticket_completed(request, id):
    return _move(request, id, 'Completed')


@login_required
@adminnotallowed
@require_POST
def ticket_cancel(request, id):
    ticket = get_object_or_404(Ticket, id=id)
    _take(request, workflow.cancel, ticket, done=f'{ticket.number} cancelled.')
    return redirect('ticket_detail', id)


@login_required
@viewernotallowed
def ticket_update(request, id):
    """Change the priority or the owner of a ticket that is being worked on."""
    ticket = get_object_or_404(Ticket, id=id)
    form = TicketUpdateForm(_sent(request), instance=ticket)
    if form.is_valid():
        ticket.refresh_from_db()        # checking the form wrote the new values onto it; the step needs the old ones
        chosen = form.cleaned_data
        _take(request, workflow.update, ticket, chosen['priority'], chosen['assigned_to'], done=f'{ticket.number} updated.')
        return redirect('ticket_list')
    return render(request, 'vats/ticket_update.html', {'form': form, 'update_type': 'Update'})


@login_required
def ticket_transfer(request, id):
    """
    Hand a ticket to another Manager. Only the person it is assigned to, or
    an Admin, may do it. Afterwards it leaves the previous person's queue:
    responsibility moves with the ticket.
    """
    ticket = get_object_or_404(Ticket, id=id)
    allowed = request.user.role == "Admin" or (request.user.role == "Manager" and ticket.assigned_to == request.user)
    if not allowed or ticket.status not in workflow.NEXT_STATUS:
        messages.warning(request, 'This ticket cannot be transferred by you right now.')
        return redirect('home')

    form = TicketTransferForm(_sent(request), ticket=ticket)
    if form.is_valid():
        owner = form.cleaned_data['assigned_to']
        _take(request, workflow.update, ticket, ticket.priority, owner, form.cleaned_data['reason'].strip(),
              done=f'{ticket.number} transferred to {owner.get_full_name()}.')
        return redirect('ticket_detail', id) if request.user.role == "Admin" else redirect('ticket_list')
    return render(request, 'vats/ticket_transfer.html', {'form': form, 'ticket': ticket})


@login_required
def ticket_rate(request, id):
    ticket = get_object_or_404(Ticket, id=id)
    if ticket.created_by != request.user:
        messages.warning(request, 'You are not allowed to rate this ticket.')
    elif ticket.status != 'Completed':
        messages.warning(request, 'You can only rate a ticket once it is Completed.')
    elif request.method == 'POST':
        rating = request.POST.get('csat_rating', '')
        if rating in ('1', '2', '3', '4', '5'):
            ticket.csat_rating = int(rating)
            ticket.csat_feedback = request.POST.get('csat_feedback', '').strip()
            ticket.save()
            messages.success(request, 'Thanks for rating your support experience!')
        else:
            messages.warning(request, 'Choose a rating from 1 to 5, then send it again.')
    return redirect('ticket_detail', id)


@login_required
@admin_required
@require_POST
def ticket_delete(request, id):
    get_object_or_404(Ticket, id=id).delete()
    return redirect('ticket_list')


# ── Emails waiting for an Admin ───────────────────────────────────────────────

@login_required
@admin_required
def inbound_list(request):
    """Emails to the support mailbox that are waiting for an Admin's decision."""
    return render(request, 'vats/inbound_list.html', {
        'held': InboundEmail.objects.filter(status='Held').prefetch_related('attachments'),
    })


@login_required
@admin_required
@require_POST
def inbound_decide(request, id):
    held = InboundEmail.objects.filter(id=id, status='Held').first()
    if held and request.POST.get('decision') == 'accept':
        ticket = inbound.accept(held)
        messages.success(request, f'{ticket.number} created for {held.sender}.')
        return redirect('ticket_detail', ticket.id)
    if held:
        held.status = 'Dismissed'
        held.save()
        held.attachments.all().delete()
        messages.success(request, f'Email from {held.sender} dismissed.')
    return redirect('inbound_list')


# ── Categories: three levels, category > subcategory > detail ─────────────────

def _with_counts(things):
    """Categories or subcategories with the number of tickets filed under each."""
    return things.annotate(tickets=Count('ticket', distinct=True)).order_by('name')


def _delete_unused(request, thing):
    """Tickets keep their category for good: their history and the reports need it."""
    used = thing.ticket_set.count()
    if used:
        messages.warning(request, f'{thing.name} stays, because {_tickets(used)} use it.')
    else:
        thing.delete()
        messages.success(request, f'{thing.name} deleted.')


@login_required
@admin_required
def category_list(request):
    categories = _with_counts(Category.objects).annotate(subcategories=Count('subcategory', distinct=True))
    return render(request, 'vats/category_list.html', {'categories': categories})


@login_required
@admin_required
def category_create(request):
    form = CategoryForm(_sent(request))
    if form.is_valid():
        form.save()
        messages.success(request, 'Category created.')
        return redirect('category_list')
    return render(request, 'vats/category_create.html', {'form': form})


@login_required
@admin_required
@require_POST
def category_delete(request, id):
    _delete_unused(request, get_object_or_404(Category, id=id))
    return redirect('category_list')


@login_required
@admin_required
def subcategory_list(request, id):
    category = get_object_or_404(Category, id=id)
    return render(request, 'vats/subcategory_list.html', {
        'category': category, 'subcategories': _with_counts(category.subcategory_set),
    })


@login_required
@admin_required
def subcategory_create(request, id):
    category = get_object_or_404(Category, id=id)
    form = SubcategoryForm(_sent(request), initial={'category': category})
    if form.is_valid():
        form.save()
        messages.success(request, 'Subcategory created.')
        return redirect('subcategory_list', id)
    return render(request, 'vats/subcategory_create.html', {'form': form})


@login_required
@admin_required
@require_POST
def subcategory_delete(request, id):
    subcategory = get_object_or_404(Subcategory, id=id)
    category_id = subcategory.category_id
    _delete_unused(request, subcategory)
    return redirect('subcategory_list', category_id)


@login_required
@admin_required
def detail_list(request, id):
    subcategory = get_object_or_404(Subcategory, id=id)
    return render(request, 'vats/detail_list.html', {
        'subcategory': subcategory, 'details': subcategory.details.all(), 'form': DetailForm(),
    })


@login_required
@admin_required
def detail_create(request, id):
    subcategory = get_object_or_404(Subcategory, id=id)
    form = DetailForm(_sent(request))
    if form.is_valid():
        detail = form.save(commit=False)
        detail.subcategory = subcategory
        detail.save()
        messages.success(request, f'{detail.name} added under {subcategory.name}.')
    return redirect('detail_list', id)


@login_required
@admin_required
@require_POST
def detail_delete(request, id):
    detail = get_object_or_404(Detail, id=id)
    detail.delete()
    return redirect('detail_list', detail.subcategory_id)


# ── The next dropdown's choices, asked for by the ticket forms ────────────────

def _chosen(request, name):
    """The id picked in the dropdown before this one, or None while nothing is."""
    value = request.GET.get(name, '')
    return int(value) if value.isdigit() else None


@login_required
def load_subcategories(request):
    subcategories = Subcategory.objects.filter(category_id=_chosen(request, 'category')).order_by('name')
    return render(request, 'vats/subcategory_dropdown_list_options.html', {'subcategories': subcategories})


@login_required
def load_details(request):
    details = Detail.objects.filter(subcategory_id=_chosen(request, 'subcategory'))
    return render(request, 'vats/detail_dropdown_list_options.html', {'details': details})
