"""
The help desk's records: tickets and their history, the categories and SLA
policies that sort them, files, in-app notifications, emails waiting for
review, and the company all of it belongs to.

Times are stored in UTC. Templates show them in the company's TIME_ZONE by
themselves; Python code that prints one uses timezone.localtime().
"""
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from functools import cached_property
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from . import attachments
from .company import clock
from .holidays import PROVINCES, public_holidays
from .querysets import CLOSED_STATUSES, OPEN_STATUSES, AttachmentQuerySet, TicketQuerySet, WorknoteQuerySet
from .worktime import counted_seconds, deadline, duration_text, working_seconds


class Category(models.Model):

    name = models.CharField(_("Name"), max_length=50)

    class Meta:
        verbose_name = _("Category")
        verbose_name_plural = _("Categories")    # fixed typo from "Categorys"

    def __str__(self):
        return self.name


class Subcategory(models.Model):

    category = models.ForeignKey("vats.Category", on_delete=models.CASCADE)
    name = models.CharField(_("Name"), max_length=50)

    class Meta:
        verbose_name = _("Subcategory")
        verbose_name_plural = _("Subcategories")    # fixed typo from "Subcategorys"

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("Subcategory_detail", kwargs={"id": self.id})


class Detail(models.Model):
    """Third category level, under a subcategory: SAP -> MM, Microsoft -> Excel."""

    subcategory = models.ForeignKey("vats.Subcategory", related_name="details", on_delete=models.CASCADE)
    name = models.CharField(_("Name"), max_length=50)

    class Meta:
        verbose_name = _("Detail")
        verbose_name_plural = _("Details")
        ordering = ["name"]

    def __str__(self):
        return self.name


class Customer(models.Model):
    """A client organisation. Contacts (users) belong to one; an SLA policy can target it."""

    name = models.CharField(_("Name"), max_length=100, unique=True)

    class Meta:
        verbose_name = _("Customer")
        verbose_name_plural = _("Customers")
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    """Something a customer uses and raises tickets about. An SLA policy can target it."""

    name = models.CharField(_("Name"), max_length=100, unique=True)

    class Meta:
        verbose_name = _("Product")
        verbose_name_plural = _("Products")
        ordering = ["name"]

    def __str__(self):
        return self.name


class Service(models.Model):
    """A support service a ticket falls under. An SLA policy can target it."""

    name = models.CharField(_("Name"), max_length=100, unique=True)

    class Meta:
        verbose_name = _("Service")
        verbose_name_plural = _("Services")
        ordering = ["name"]

    def __str__(self):
        return self.name


def _hours_field(label, required=True):
    from decimal import Decimal
    from django.core.validators import MaxValueValidator, MinValueValidator
    return models.DecimalField(
        label, max_digits=6, decimal_places=2,
        null=not required, blank=not required,
        validators=[MinValueValidator(Decimal("0.25")), MaxValueValidator(Decimal("8760"))],
    )


class SlaPolicy(models.Model):
    """
    Response and resolution targets, per priority, for a slice of tickets.

    A policy applies to a ticket when every condition it sets matches; a blank
    condition matches anything. When several apply, the most specific wins
    (see vats/sla.py). With no matching policy, settings.SLA_HOURS is used.

    Response SLA: hours from the ticket being raised to a Manager's first
    response. Resolution SLA: hours from that first response to completion.
    """

    name = models.CharField(_("Name"), max_length=100)
    is_active = models.BooleanField(_("Active"), default=True)

    customer = models.ForeignKey("vats.Customer", verbose_name=_("Customer"), on_delete=models.CASCADE, null=True, blank=True)
    product  = models.ForeignKey("vats.Product",  verbose_name=_("Product"),  on_delete=models.CASCADE, null=True, blank=True)
    service  = models.ForeignKey("vats.Service",  verbose_name=_("Service"),  on_delete=models.CASCADE, null=True, blank=True)
    contact  = models.ForeignKey(
        "registration.User", verbose_name=_("Contact"), related_name="sla_policies",
        on_delete=models.CASCADE, null=True, blank=True,
    )

    p1_response_hours   = _hours_field(_("P1 Critical: response (hours)"), required=False)
    p1_resolution_hours = _hours_field(_("P1 Critical: resolution (hours)"))
    p2_response_hours   = _hours_field(_("P2 High: response (hours)"), required=False)
    p2_resolution_hours = _hours_field(_("P2 High: resolution (hours)"))
    p3_response_hours   = _hours_field(_("P3 Moderate: response (hours)"), required=False)
    p3_resolution_hours = _hours_field(_("P3 Moderate: resolution (hours)"))
    p4_response_hours   = _hours_field(_("P4 Low: response (hours)"), required=False)
    p4_resolution_hours = _hours_field(_("P4 Low: resolution (hours)"))

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    CONDITIONS = ("contact", "customer", "service", "product")   # also the tie-break order

    class Meta:
        verbose_name = _("SLA policy")
        verbose_name_plural = _("SLA policies")
        ordering = ["name"]

    def __str__(self):
        return self.name

    def targets(self, priority):
        """(response_hours, resolution_hours) for a priority, as Decimals; response may be None."""
        key = (priority or "").lower()
        if key not in ("p1", "p2", "p3", "p4"):
            return None, None
        return getattr(self, f"{key}_response_hours"), getattr(self, f"{key}_resolution_hours")

    @property
    def condition_count(self):
        return sum(1 for f in self.CONDITIONS if getattr(self, f"{f}_id"))

    @property
    def scope_text(self):
        parts = []
        for f in self.CONDITIONS:
            value = getattr(self, f)
            if value is not None:
                label = value.get_full_name() if f == "contact" else str(value)
                parts.append(f"{f.title()}: {label}")
        return " · ".join(parts) or "Everything (default)"


class Ticket(models.Model):
    OPEN_STATUSES = OPEN_STATUSES
    CLOSED_STATUSES = CLOSED_STATUSES

    # ── Status choices (UNCHANGED) ────────────────────────────────────────────
    status_choice = (
        ("Pending",     "Pending"),
        ("Assigned",    "Assigned"),
        ("Scoping",     "Scoping"),
        ("In Progress", "In Progress"),
        ("Completed",   "Completed"),
        ("Cancelled",   "Cancelled"),
        ("Rejected",    "Rejected"),
    )

    # ── Priority choices (UNCHANGED) ─────────────────────────────────────────
    # P1 is the most urgent. The labels follow the usual ITSM names.
    priority_choice = (
        ("P1", "P1 - Critical"),
        ("P2", "P2 - High"),
        ("P3", "P3 - Moderate"),
        ("P4", "P4 - Low"),
    )

    # ── Original fields (ALL UNCHANGED) ──────────────────────────────────────
    number       = models.CharField(_("Number"), max_length=50, null=True, blank=True, unique=True)
    # Category and subcategory are optional in the database because a ticket
    # raised by email arrives without them; the web form still requires both.
    # PROTECT: deleting a category or a person must never take tickets with it.
    category     = models.ForeignKey("vats.Category", on_delete=models.PROTECT, null=True, blank=True)
    subcategory  = models.ForeignKey("vats.Subcategory", on_delete=models.PROTECT, null=True, blank=True)
    detail       = models.ForeignKey(
        "vats.Detail", verbose_name=_("Detail"), on_delete=models.SET_NULL, null=True, blank=True,
        help_text="Optional third category level.",
    )
    # 150 so an email subject fits.
    title        = models.CharField(_("Title"), max_length=150)
    problem_descp = models.TextField(_("Problem Description"), max_length=500)
    created_by   = models.ForeignKey(
        "registration.User", related_name=_("Issues"), on_delete=models.PROTECT
    )
    priority     = models.CharField(
        _("Priority"), max_length=50, null=True, blank=True, choices=priority_choice
    )
    created_at   = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at   = models.DateTimeField(_("Updated at"), auto_now=True)
    assigned_to  = models.ForeignKey(
        "registration.User", related_name=_("Tasks"),
        on_delete=models.SET_NULL, null=True, blank=True
    )
    status       = models.CharField(
        _("Status"), max_length=50, choices=status_choice, null=True, blank=True
    )

    # ── NEW fields added in v2 ────────────────────────────────────────────────
    due_by       = models.DateTimeField(
        _("SLA Due By"), null=True, blank=True,
        help_text="Auto-set from priority when ticket is assigned. Shows on dashboard."
    )
    resolved_at  = models.DateTimeField(
        _("Resolved At"), null=True, blank=True,
        help_text="Auto-set when status changes to Completed or Cancelled."
    )

    # ── NEW fields added in v2.2 ──────────────────────────────────────────────
    first_response_at = models.DateTimeField(
        _("First Response At"), null=True, blank=True,
        help_text="Auto-set the first time IT acts on the ticket after it is assigned, or rejects or cancels it."
    )
    csat_rating  = models.PositiveSmallIntegerField(
        _("CSAT Rating"), null=True, blank=True,
        choices=[(i, str(i)) for i in range(1, 6)],
        help_text="1-5 satisfaction rating, submitted by the ticket creator once the ticket is Completed."
    )
    csat_feedback = models.TextField(
        _("CSAT Feedback"), max_length=500, null=True, blank=True,
        help_text="Optional free-text feedback submitted alongside the CSAT rating."
    )

    assigned_at  = models.DateTimeField(
        _("Assigned At"), null=True, blank=True,
        help_text="When an Admin first assigned the ticket. Turnaround time is measured from here.",
    )
    source       = models.CharField(
        _("Source"), max_length=10, default="Web", choices=(("Web", "Web"), ("Email", "Email")),
    )

    # ── Configurable SLA (v2.3) ───────────────────────────────────────────────
    # Customer comes from the contact who raised the ticket; product and
    # service are picked on the form and confirmed by the Admin at triage.
    customer     = models.ForeignKey("vats.Customer", verbose_name=_("Customer"), on_delete=models.SET_NULL, null=True, blank=True)
    product      = models.ForeignKey("vats.Product",  verbose_name=_("Product"),  on_delete=models.SET_NULL, null=True, blank=True)
    service      = models.ForeignKey("vats.Service",  verbose_name=_("Service"),  on_delete=models.SET_NULL, null=True, blank=True)
    sla_policy   = models.ForeignKey(
        "vats.SlaPolicy", verbose_name=_("SLA policy"), on_delete=models.SET_NULL, null=True, blank=True,
        help_text="The policy that set this ticket's targets. Empty means the default hours from settings.",
    )
    # The targets are copied onto the ticket at triage, so editing a policy
    # later never moves the deadlines of tickets already on the clock.
    response_hours   = models.DecimalField(_("Response target (hours)"), max_digits=6, decimal_places=2, null=True, blank=True)
    resolution_hours = models.DecimalField(_("Resolution target (hours)"), max_digits=6, decimal_places=2, null=True, blank=True)
    response_due_by  = models.DateTimeField(
        _("Response Due By"), null=True, blank=True,
        help_text="Response SLA deadline: raised time plus the response target.",
    )
    # The deadline IT was last warned about (vats/deadlines.py). A new deadline
    # is another moment, so it is warned about again.
    soon_told_for    = models.DateTimeField(null=True, blank=True, editable=False)
    late_told_for    = models.DateTimeField(null=True, blank=True, editable=False)

    objects = TicketQuerySet.as_manager()

    class Meta:
        verbose_name = _("Ticket")
        verbose_name_plural = _("Tickets")

    def __str__(self):
        return self.number or str(self.id)

    # ── save() — upgraded from original ──────────────────────────────────────
    def save(self, *args, **kwargs):
        # Customer follows the contact who raised the ticket, unless set.
        if not self.customer_id and self.created_by_id:
            self.customer_id = self.created_by.customer_id

        # ── SLA: start the clock when priority is first set (triage) ─────────
        # With a response target, due_by is the response deadline until the
        # first response, then the resolution deadline counted from it.
        # Without one, due_by is the resolution deadline from now, as before.
        if self.priority and not self.due_by:
            from .sla import start_sla
            start_sla(self, timezone.now())

        # ── NEW: stamp resolved_at when ticket is first completed/cancelled ───
        if self.status in CLOSED_STATUSES and not self.resolved_at:
            self.resolved_at = timezone.now()

        # ── NEW: stamp first_response_at the first time a Manager actually
        #    engages with the ticket (i.e. it leaves Pending/Assigned). A
        #    cancellation may be the requester's own, which is not a response:
        #    vats/workflow.py stamps it when IT is the one who cancels. ───────
        if self.status not in (None, 'Pending', 'Assigned', 'Cancelled') and not self.first_response_at:
            self.first_response_at = timezone.now()
            # Response SLA done: the resolution SLA starts now.
            if self.in_response_phase_until(self.first_response_at):
                self.due_by = deadline(self.first_response_at, self.resolution_hours)

        # ── WhatsApp messages through Twilio: switched off ────────────────────
        # Nobody uses it today and no account is stored. If a company asks for it,
        # take the comment marks off this block, the TWILIO_ lines in
        # tickit/settings.py and .env, and twilio in requirements.txt, then put
        # that company's own Twilio account in its .env.
        #
        # account_sid = settings.TWILIO_ACCOUNT_SID
        # auth_token  = settings.TWILIO_AUTH_TOKEN
        # from_number = settings.TWILIO_FROM_NUMBER
        # to_number   = settings.TWILIO_TO_NUMBER
        #
        # if account_sid and auth_token and from_number and to_number:
        #     try:
        #         from twilio.rest import Client
        #         client = Client(account_sid, auth_token)
        #         if self.status == 'Pending':
        #             body = 'Your ticket has been generated and the details have been mailed to you.'
        #         else:
        #             body = f'Your ticket {self.number} status has been changed to: {self.status}.'
        #         client.messages.create(body=body, from_=from_number, to=to_number)
        #     except Exception as e:
        #         # Don't crash the save if Twilio fails
        #         print(f"Twilio notification failed: {e}")

        super().save(*args, **kwargs)
        if not self.number:
            self.number = self._new_number()
            super().save(update_fields=['number'])

    def _new_number(self):
        """
        TKT000123, from the id the database just gave this ticket. The database
        never gives two tickets the same id, even when they arrive in the same
        moment or the newest one was deleted, so a number always means one ticket.
        """
        highest = (Ticket.objects.aggregate(top=models.Max('number'))['top'] or '')[3:]
        return f'TKT{max(self.pk, int(highest) + 1 if highest.isdigit() else 0):06d}'

    # ── What the ticket says about itself ────────────────────────────────────
    def seen_by(self, user):
        """Whoever raised it, the Manager it is assigned to, and every Admin."""
        return user.role == 'Admin' or user.pk in (self.created_by_id, self.assigned_to_id)

    def is_open(self):
        return self.status in OPEN_STATUSES

    @property
    def turnaround_seconds(self):
        """
        Turnaround time (TAT): working time from assignment to completion.
        Hours outside the working day and non-working days are not counted.
        None until a ticket is Completed.
        """
        if self.status != 'Completed' or not self.assigned_at or not self.resolved_at:
            return None
        return working_seconds(self.assigned_at, self.resolved_at)

    @property
    def turnaround_text(self):
        seconds = self.turnaround_seconds
        return '' if seconds is None else duration_text(seconds)

    @property
    def first_reply_seconds(self):
        """Raised to first response, counted the way the response target is."""
        if not self.first_response_at:
            return None
        return counted_seconds(self.created_at, self.first_response_at)

    # ── On time or late (the same rules as TicketQuerySet.figures) ────────────
    @property
    def on_time(self):
        """
        The verdict on finished work: True when it was completed by its
        deadline, False when it was completed late. None while the ticket is
        open, when it was cancelled or rejected, and when it had no deadline.
        """
        if self.status != 'Completed' or not self.due_by or not self.resolved_at:
            return None
        return self.resolved_at <= self.due_by

    @property
    def is_sla_breached(self):
        """Still open and past its deadline."""
        return bool(self.due_by and self.is_open() and timezone.now() > self.due_by)

    @property
    def is_late(self):
        """Missed its deadline, whether it is still open or was finished late."""
        return self.is_sla_breached or self.on_time is False

    @property
    def seconds_left(self):
        """Counted time until an open ticket's deadline, negative once it has passed."""
        if not self.due_by or not self.is_open():
            return None
        now = timezone.now()
        return counted_seconds(now, self.due_by) or -counted_seconds(self.due_by, now)

    @property
    def late_by_seconds(self):
        """How far past its deadline a ticket was finished, in counted time. None when it was on time."""
        return counted_seconds(self.due_by, self.resolved_at) if self.on_time is False else None

    @property
    def resolution_time_hours(self):
        """Hours from creation to resolution. Used for avg resolution time KPI."""
        if not self.resolved_at:
            return None
        delta = self.resolved_at - self.created_at
        return round(delta.total_seconds() / 3600, 2)

    @property
    def age_hours(self):
        """How old this ticket is in hours — useful for 'aging' report."""
        delta = timezone.now() - self.created_at
        return round(delta.total_seconds() / 3600, 2)

    @staticmethod
    def _duration_text(seconds):
        """Format a span as '2h 15m', or '18m' when under an hour."""
        seconds = int(abs(seconds))
        hours, minutes = divmod(seconds // 60, 60)
        if hours >= 24:
            # Hour precision is noise at this scale — nobody triages on
            # "92d 11h" differently than on "92d".
            return f"{hours // 24}d"
        if hours:
            return f"{hours}h {minutes}m" if minutes else f"{hours}h"
        return f"{minutes}m"

    @property
    def sla_state(self):
        """
        Drives the SLA column. One of:
          breached | critical | remaining | met | missed | suspended | no_sla | None

        Open tickets get a live countdown that sharpens as the deadline nears.
        Closed tickets get a verdict instead, because a countdown is
        meaningless on a ticket that is already finished — and Cancelled and
        Rejected are distinguished from "Completed late", since neither is a
        service failure.
        """
        if self.status == 'Rejected':
            return 'no_sla'          # never entered the queue, so never had an SLA
        if self.status == 'Cancelled':
            return 'suspended'       # the clock stopped, nobody failed
        if not self.due_by:
            return None
        if self.status == 'Completed':
            return {True: 'met', False: 'missed'}.get(self.on_time)

        now = timezone.now()
        if now > self.due_by:
            return 'breached'
        # An hour of working time: a ticket due at 09:30 on Monday is already
        # critical on Friday evening.
        return 'critical' if counted_seconds(now, self.due_by) <= 3600 else 'remaining'

    @property
    def sla_label(self):
        """Human text for the SLA column, matching the state."""
        state = self.sla_state
        if state is None:
            return ''
        # The column header already says "SLA State", so the cells drop the
        # redundant "SLA" prefix — that word cost ~40px on every row and said
        # nothing the header hadn't. The duration is the part that matters.
        if state == 'no_sla':
            return 'No SLA'
        if state == 'suspended':
            return 'Suspended'
        if state == 'met':
            return 'On time'
        if state == 'missed':
            over = (self.resolved_at - self.due_by).total_seconds()
            return f"Late (+{self._duration_text(over)})"

        seconds_left = (self.due_by - timezone.now()).total_seconds()
        if state == 'breached':
            return f"Breached (+{self._duration_text(seconds_left)})"
        if state == 'critical':
            return f"{self._duration_text(seconds_left)} left"
        return f"{self._duration_text(seconds_left)} remaining"

    @property
    def sla_icon(self):
        """Icon name in the sprite (templates/partials/icons.html) for the SLA state."""
        return {
            'breached':  'triangle-alert',
            'critical':  'alarm-clock',
            'remaining': 'clock',
            'met':       'circle-check',
            'missed':    'clock-alert',
            'suspended': 'circle-pause',
            'no_sla':    'ban',
        }.get(self.sla_state, 'clock')

    def in_response_phase_until(self, responded_at):
        """True while due_by still holds the response deadline (set by start_sla)."""
        return bool(
            self.response_due_by and self.resolution_hours is not None
            and self.due_by == self.response_due_by and responded_at
        )

    @property
    def sla_phase(self):
        """'response' while waiting on the first response, 'resolution' after, None with no clock."""
        if not self.due_by:
            return None
        if self.response_due_by and not self.first_response_at and self.due_by == self.response_due_by:
            return 'response'
        return 'resolution'

    @property
    def response_sla_state(self):
        """met | missed | breached | pending | None (no response target)."""
        if not self.response_due_by:
            return None
        if self.first_response_at:
            return 'met' if self.first_response_at <= self.response_due_by else 'missed'
        if not self.is_open():
            return None
        return 'breached' if timezone.now() > self.response_due_by else 'pending'

    @property
    def sla_window_hours(self):
        """Hours allowed for the clock now running: the response or resolution target."""
        if self.sla_phase == 'response' and self.response_hours is not None:
            return float(self.response_hours)
        if self.resolution_hours is not None:
            return float(self.resolution_hours)
        return settings.SLA_HOURS.get(self.priority)

    # The waiting clock's track is wider than the SLA window so that a breach
    # has somewhere to go: the window fills the first three quarters, and the
    # last quarter is overtime.
    SLA_TRACK_SPAN = 4 / 3

    @property
    def sla_clock(self):
        """
        Where an open ticket stands inside its SLA window, for the waiting
        clock. None for tickets with no running clock (untriaged, or closed —
        those get a verdict from sla_label instead).

        Returns:
          pct   0-100, the marker's position along the track
          tone  'ok' | 'soon' | 'late'
          used  share of the window consumed, as a whole percentage
        'soon' starts at the last quarter of the window or the last hour,
        whichever comes first, so a 72-hour ticket warns earlier than one hour
        out while a 4-hour ticket is not amber for most of its life.
        """
        state = self.sla_state
        if state not in ('remaining', 'critical', 'breached'):
            return None
        used = 1 - self.seconds_left / (float(self.sla_window_hours or 24) * 3600)
        tone = 'late' if state == 'breached' else 'soon' if used >= 0.75 or state == 'critical' else 'ok'
        pct = max(0.0, min(used / self.SLA_TRACK_SPAN, 1.0)) * 100
        return {'pct': round(pct, 1), 'tone': tone, 'used': max(0, round(used * 100))}

    @property
    def first_response_time_hours(self):
        """Hours from creation to first real Manager engagement. Support teams call this FRT."""
        if not self.first_response_at:
            return None
        delta = self.first_response_at - self.created_at
        return round(delta.total_seconds() / 3600, 2)


class Worknote(models.Model):
    """
    A ticket's history, one line at a time:
      type = "Create"  → ticket was opened
      type = "Comment" → someone added a work note
      type = "Field"   → a field was changed (field_name, old_value, new_value)
    """
    type_choice = (
        ("Create",  "Create"),
        ("Comment", "Comment"),
        ("Field",   "Field"),
    )

    ticket       = models.ForeignKey(
        "vats.Ticket", related_name="Worknotes", on_delete=models.CASCADE
    )
    type         = models.CharField(
        _("Type"), max_length=50, blank=True, null=True, choices=type_choice
    )
    comment      = models.TextField(_("Comments"))
    only_it      = models.BooleanField(
        _("Only IT can see this"), default=False,
        help_text="Kept from the person who raised the ticket: on the page, in the bell, by email and in the API.",
    )
    commented_by = models.ForeignKey("registration.User", on_delete=models.PROTECT)
    created_at   = models.DateTimeField(_("Created Date/Time"), auto_now_add=True)
    field_name   = models.CharField(_("Field name"), max_length=40, blank=True, null=True)
    old_value    = models.CharField(_("Old value"), max_length=150, blank=True, null=True)
    new_value    = models.CharField(_("new value"), max_length=150, blank=True, null=True)

    objects = WorknoteQuerySet.as_manager()

    class Meta:
        verbose_name = _("Worknote")
        verbose_name_plural = _("Worknotes")

    def __str__(self):
        return str(self.ticket.created_by) + " - " + str(self.type)

    def get_absolute_url(self):
        return reverse("Worknote_detail", kwargs={"id": self.id})


class Notification(models.Model):
    """
    In-app notifications for the topbar bell.

    Deliberately created only from real lifecycle events — assignment, status
    change, a new work note. Nothing is seeded, so an empty bell honestly
    means nothing has happened to your tickets yet.
    """
    kind_choice = (
        ("Assigned", "Assigned"),
        ("Status",   "Status"),
        ("Comment",  "Comment"),
        ("SLA",      "SLA"),
    )

    recipient  = models.ForeignKey(
        "registration.User", related_name="notifications", on_delete=models.CASCADE
    )
    actor      = models.ForeignKey(
        "registration.User", related_name="notifications_sent",
        null=True, blank=True, on_delete=models.SET_NULL,
        help_text="Who caused this. Null for system-generated events."
    )
    kind       = models.CharField(_("Kind"), max_length=20, choices=kind_choice, default="Status")
    text       = models.CharField(_("Text"), max_length=200)
    ticket     = models.ForeignKey(
        "vats.Ticket", related_name="notifications",
        null=True, blank=True, on_delete=models.CASCADE
    )
    is_read    = models.BooleanField(_("Read"), default=False)
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("Notification")
        verbose_name_plural = _("Notifications")
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.recipient} — {self.text[:40]}"

    @property
    def icon(self):
        """Icon name in the sprite for the bell dropdown."""
        return {
            "Assigned": "user-plus",
            "Status":   "history",
            "Comment":  "message-circle",
            "SLA":      "triangle-alert",
        }.get(self.kind, "bell")


def notify(recipient, text, kind="Status", ticket=None, actor=None):
    """
    Create a notification, skipping the case where someone would be told
    about their own action — being notified that you did the thing you just
    did is noise, not information.
    """
    if recipient is None:
        return None
    if actor is not None and recipient == actor:
        return None
    return Notification.objects.create(
        recipient=recipient, actor=actor, kind=kind, text=text, ticket=ticket
    )


class InboundEmail(models.Model):
    """
    An email to the support mailbox that could not become a ticket on its own:
    the sender has no account, or is outside the allowed company domain. It
    waits here for an Admin to accept (create the ticket) or dismiss.
    """
    status_choice = (("Held", "Held"), ("Accepted", "Accepted"), ("Dismissed", "Dismissed"))

    message_id  = models.CharField(max_length=255, unique=True)
    sender      = models.EmailField()
    sender_name = models.CharField(max_length=100, blank=True)
    subject     = models.CharField(max_length=255, blank=True)
    body        = models.TextField(blank=True)
    reason      = models.CharField(max_length=100, blank=True)
    status      = models.CharField(max_length=10, choices=status_choice, default="Held")
    ticket      = models.ForeignKey("vats.Ticket", null=True, blank=True, on_delete=models.SET_NULL)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-received_at"]

    def __str__(self):
        return f"{self.sender}: {self.subject[:40]}"


class Attachment(models.Model):
    """
    A file on a ticket: sent along when it was raised, or with a note
    (`worknote`). One on an email that waits for an Admin has no ticket yet.
    What is accepted is decided in vats/attachments.py.
    """
    ticket      = models.ForeignKey("vats.Ticket", related_name="attachments", null=True, blank=True, on_delete=models.CASCADE)
    worknote    = models.ForeignKey("vats.Worknote", related_name="attachments", null=True, blank=True, on_delete=models.CASCADE)
    email       = models.ForeignKey("vats.InboundEmail", related_name="attachments", null=True, blank=True, on_delete=models.CASCADE)
    file        = models.FileField(upload_to=attachments.disk_name)
    name        = models.CharField(max_length=100, help_text="What the file was called. On the disk it has a random name.")
    size        = models.PositiveIntegerField(help_text="In bytes.")
    uploaded_by = models.ForeignKey("registration.User", null=True, blank=True, on_delete=models.PROTECT)
    created_at  = models.DateTimeField(auto_now_add=True)

    objects = AttachmentQuerySet.as_manager()

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("attachment_open", args=[self.pk])

    def seen_by(self, user):
        """Whoever may see the ticket, unless it came with a note for IT. An Admin judges a waiting email's files."""
        if self.ticket is None:
            return user.role == 'Admin'
        return self.ticket.seen_by(user) and (user.is_it or not (self.worknote and self.worknote.only_it))

    def removable_by(self, user):
        """Whoever added it can take it back, and so can an Admin."""
        return self.ticket is not None and self.seen_by(user) and (user.role == 'Admin' or user.pk == self.uploaded_by_id)

    @property
    def content_type(self):
        return attachments.content_type(self.name)

    @property
    def is_picture(self):
        return attachments.ending(self.name) in attachments.PICTURES

    @property
    def has_preview(self):
        """The page shows the picture itself, unless that would make the page slow to load."""
        return self.is_picture and self.size <= 3 * attachments.MB

    @property
    def size_text(self):
        return attachments.size_text(self.size)


@receiver(post_delete, sender=Attachment)
def delete_from_disk(instance, **kwargs):
    """The file goes when its record does, but not before the database is sure."""
    transaction.on_commit(lambda: instance.file.delete(save=False), robust=True)


def logo_name(company, filename):
    """A new name for every logo, so a browser never shows an old one."""
    return f'company/{uuid4().hex}.{attachments.ending(filename)}'


class Company(models.Model):
    """
    The company this copy of the site is for. There is one row, made when an
    Admin first saves the settings page; until then .env decides. Read it with
    company() from vats/company.py.
    """
    DAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')

    name               = models.CharField(max_length=50)
    logo               = models.FileField(upload_to=logo_name, blank=True)
    opens              = models.PositiveSmallIntegerField(help_text="Minutes after midnight.")
    closes             = models.PositiveSmallIntegerField(help_text="Minutes after midnight.")
    work_days          = models.CharField(max_length=7, help_text="0 is Monday, 6 is Sunday: 01234.")
    province           = models.CharField(max_length=2, blank=True, help_text="Its public holidays are days off.")
    days_off           = models.TextField(blank=True, help_text="One on each line: 2027-12-27 Office closed")
    working_hours_only = models.BooleanField(default=True, help_text="Off: deadlines run day and night.")
    deadline_warnings  = models.BooleanField(default=True, help_text="IT hears when a deadline is near or missed.")
    time_zone          = models.CharField(max_length=50)
    changed_by         = models.ForeignKey("registration.User", null=True, on_delete=models.SET_NULL)
    changed_at         = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "companies"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.pk = 1                 # there is only one
        super().save(*args, **kwargs)

    @classmethod
    def current(cls):
        """What an Admin saved, or what .env says until then."""
        return cls.objects.select_related('changed_by').first() or cls(
            name=settings.EMAIL_FROM_NAME, time_zone=settings.TIME_ZONE,
            opens=settings.WORK_START_HOUR * 60, closes=settings.WORK_END_HOUR * 60,
            work_days=''.join(str(day) for day in sorted(settings.WORK_DAYS)),
            days_off='\n'.join(str(day) for day in settings.WORK_HOLIDAYS),
            working_hours_only=settings.SLA_WORKING_HOURS_ONLY,
        )

    @property
    def logo_address(self):
        """Where the browser gets the logo. Empty without one."""
        return f"{reverse('company_logo')}?{self.logo.name[-12:]}" if self.logo else ''

    # ── Working time (used by vats/worktime.py) ──────────────────────────────
    @cached_property
    def zone(self):
        return ZoneInfo(self.time_zone)

    def date_of(self, moment):
        """The date at that moment, on the company's clock."""
        return moment.astimezone(self.zone).date()

    @cached_property
    def _own_days_off(self):
        lines = (line.partition(' ') for line in self.days_off.splitlines())
        return {date.fromisoformat(day): name or 'Day off' for day, _, name in lines}

    def day_off(self, day):
        """What a day off is called. None for a weekend, which is not worked anyway, and for any other day."""
        return public_holidays(self.province, day.year).get(day) or self._own_days_off.get(day)

    def works_on(self, day):
        """Whether it is one of the working days of the week, holiday or not."""
        return str(day.weekday()) in self.work_days

    @cached_property
    def _working_days(self):
        return {}                   # a report over a year of tickets asks about the same days again and again

    def working_day(self, day):
        """(opening, closing) of a date as UTC moments, or None when nobody works."""
        if day not in self._working_days:
            hours = None
            if self.works_on(day) and not self.day_off(day):
                midnight = datetime.combine(day, time(0), tzinfo=self.zone)
                hours = tuple((midnight + timedelta(minutes=minutes)).astimezone(dt_timezone.utc)
                              for minutes in (self.opens, self.closes))
            self._working_days[day] = hours
        return self._working_days[day]

    def coming_days_off(self, today):
        """The days off in the next twelve months: (date, name, whether it changes a working day)."""
        days = (today + timedelta(days=number) for number in range(365))
        return [(day, self.day_off(day), self.works_on(day)) for day in days if self.day_off(day)]

    @property
    def hours_text(self):
        """'09:00 to 18:00, Monday to Friday, except public holidays in Ontario'."""
        days = [int(day) for day in self.work_days]
        if len(days) > 2 and days == list(range(days[0], days[-1] + 1)):
            names = f'{self.DAYS[days[0]]} to {self.DAYS[days[-1]]}'
        else:
            names = ', '.join(self.DAYS[day] for day in days)
        holidays = f', except public holidays in {PROVINCES[self.province]}' if self.province else ''
        return f'{clock(self.opens)} to {clock(self.closes)}, {names}{holidays}'


class BackgroundRun(models.Model):
    """
    When `python manage.py background` last looked at the deadlines. There is one
    row. The settings page reads it to say when that program is not running,
    because nobody would notice warnings that never come.
    """
    at = models.DateTimeField()

    @classmethod
    def note(cls):
        cls.objects.update_or_create(pk=1, defaults={'at': timezone.now()})

    @classmethod
    def last(cls):
        return cls.objects.values_list('at', flat=True).first()
