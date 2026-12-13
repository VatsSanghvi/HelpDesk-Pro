"""
vats/models.py  —  HelpDesk Pro v2
Upgrades from original:
  1. Twilio credentials moved to settings.py (read from .env) — fixes the
     hardcoded API keys that were exposed in your public GitHub repo
  2. Added `due_by`      — SLA deadline auto-set from priority on creation
  3. Added `resolved_at` — timestamp when ticket first hits Completed/Cancelled
  4. Added `is_sla_breached` property — used by dashboard analytics
  5. Added `resolution_time_hours` property — avg resolution time for reports
  6. All existing field names UNCHANGED (problem_descp, priority choices, etc.)
  7. Existing Worknote model UNCHANGED — it already serves as your audit trail
"""
from urllib import request as urllib_request
from django.db import models
from django.forms import Textarea
from django.utils.translation import gettext as _
from django.urls import reverse
from datetime import timedelta
from django.utils import timezone
from django.conf import settings
import os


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
    number       = models.CharField(_("Number"), max_length=50, null=True, blank=True)
    # Category and subcategory are optional in the database because a ticket
    # raised by email arrives without them; the web form still requires both.
    category     = models.ForeignKey("vats.Category", on_delete=models.CASCADE, null=True, blank=True)
    subcategory  = models.ForeignKey("vats.Subcategory", on_delete=models.CASCADE, null=True, blank=True)
    detail       = models.ForeignKey(
        "vats.Detail", verbose_name=_("Detail"), on_delete=models.SET_NULL, null=True, blank=True,
        help_text="Optional third category level.",
    )
    # 150 so an email subject fits.
    title        = models.CharField(_("Title"), max_length=150)
    problem_descp = models.TextField(_("Problem Description"), max_length=500)
    created_by   = models.ForeignKey(
        "registration.User", related_name=_("Issues"), on_delete=models.CASCADE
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
        help_text="Auto-set the first time a Manager moves the ticket past 'Assigned' (Scoping/In Progress/Completed/Cancelled/Rejected)."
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

    class Meta:
        verbose_name = _("Ticket")
        verbose_name_plural = _("Tickets")

    def __str__(self):
        return self.number or str(self.id)

    # ── save() — upgraded from original ──────────────────────────────────────
    def save(self, *args, **kwargs):
        # Auto-generate ticket number (UNCHANGED from original)
        if not self.number:
            latest = Ticket.objects.all().order_by('number').last()
            if latest:
                number = int(latest.number[3:]) + 1
            else:
                number = 1
            str_zeros = "0" * (6 - len(str(number)))
            self.number = "TKT" + str_zeros + str(number)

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
        if self.status in ('Completed', 'Cancelled', 'Rejected') and not self.resolved_at:
            self.resolved_at = timezone.now()

        # ── NEW: stamp first_response_at the first time a Manager actually
        #    engages with the ticket (i.e. it leaves Pending/Assigned) ────────
        if self.status not in (None, 'Pending', 'Assigned') and not self.first_response_at:
            self.first_response_at = timezone.now()
            # Response SLA done: the resolution SLA starts now.
            if self.in_response_phase_until(self.first_response_at):
                self.due_by = self.first_response_at + timedelta(hours=float(self.resolution_hours))

        # ── Twilio WhatsApp notification (FIXED: credentials from settings) ───
        account_sid = getattr(settings, 'TWILIO_ACCOUNT_SID', '')
        auth_token  = getattr(settings, 'TWILIO_AUTH_TOKEN', '')
        from_number = getattr(settings, 'TWILIO_FROM_NUMBER', '')
        to_number   = getattr(settings, 'TWILIO_TO_NUMBER', '')

        if account_sid and auth_token and from_number and to_number:
            try:
                from twilio.rest import Client
                client = Client(account_sid, auth_token)
                if self.status == 'Pending':
                    body = 'Your ticket has been generated and the details have been mailed to you.'
                else:
                    body = f'Your ticket {self.number} status has been changed to: {self.status}.'
                client.messages.create(body=body, from_=from_number, to=to_number)
            except Exception as e:
                # Don't crash the save if Twilio fails
                print(f"Twilio notification failed: {e}")

        return super(Ticket, self).save(*args, **kwargs)

    # ── Original helper methods (UNCHANGED) ──────────────────────────────────
    def is_open(self):
        if self.status == 'Completed' or self.status == 'Cancelled':
            return False
        return True

    def get_created_at(self):
        date = self.created_at + timedelta(days=0, hours=5, minutes=30)
        return date

    def get_updated_at(self):
        date = self.updated_at + timedelta(days=0, hours=5, minutes=30)
        return date

    def get_assigned_at(self):
        return self.assigned_at + timedelta(hours=5, minutes=30) if self.assigned_at else None

    def get_started_at(self):
        """Start time: when a Manager first began working on the ticket."""
        return self.first_response_at + timedelta(hours=5, minutes=30) if self.first_response_at else None

    @property
    def turnaround_seconds(self):
        """
        Turnaround time (TAT): working time from assignment to completion.
        Hours outside the working day and non-working days are not counted.
        None until a ticket is Completed.
        """
        if self.status != 'Completed' or not self.assigned_at or not self.resolved_at:
            return None
        from .worktime import working_seconds
        return working_seconds(self.assigned_at, self.resolved_at)

    @property
    def turnaround_text(self):
        seconds = self.turnaround_seconds
        if seconds is None:
            return ''
        from .worktime import duration_text
        return duration_text(seconds)

    def get_due_by(self):
        """The SLA deadline in the same display offset as the other timestamps,
        so a ticket's created, updated and due times can be read together."""
        if not self.due_by:
            return None
        return self.due_by + timedelta(days=0, hours=5, minutes=30)

    def work_note_list(self):
        return Worknote.objects.filter(ticket=self).order_by('-created_at')

    # ── NEW computed properties for analytics dashboard ───────────────────────
    @property
    def is_sla_breached(self):
        """True if ticket is overdue and not yet resolved. Powers dashboard red badges."""
        if not self.due_by:
            return False
        if self.status in ('Completed', 'Cancelled', 'Rejected'):
            return False
        return timezone.now() > self.due_by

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
            if not self.resolved_at:
                return None
            return 'met' if self.resolved_at <= self.due_by else 'missed'

        seconds_left = (self.due_by - timezone.now()).total_seconds()
        if seconds_left < 0:
            return 'breached'
        return 'critical' if seconds_left <= 3600 else 'remaining'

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
        if self.status in ('Completed', 'Cancelled', 'Rejected'):
            return None
        return 'breached' if timezone.now() > self.response_due_by else 'pending'

    def get_response_due_by(self):
        return self.response_due_by + timedelta(hours=5, minutes=30) if self.response_due_by else None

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
        if self.sla_state not in ('remaining', 'critical', 'breached'):
            return None
        window = (self.sla_window_hours or 24) * 3600
        seconds_left = (self.due_by - timezone.now()).total_seconds()
        used = (window - seconds_left) / window
        if seconds_left < 0:
            tone = 'late'
        elif used >= 0.75 or seconds_left <= 3600:
            tone = 'soon'
        else:
            tone = 'ok'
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
    UNCHANGED from original.
    This already works as your audit trail:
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
    commented_by = models.ForeignKey("registration.User", on_delete=models.CASCADE)
    created_at   = models.DateTimeField(_("Created Date/Time"), auto_now_add=True)
    field_name   = models.CharField(_("Field name"), max_length=40, blank=True, null=True)
    old_value    = models.CharField(_("Old value"), max_length=40, blank=True, null=True)
    new_value    = models.CharField(_("new value"), max_length=40, blank=True, null=True)

    class Meta:
        verbose_name = _("Worknote")
        verbose_name_plural = _("Worknotes")

    def __str__(self):
        return str(self.ticket.created_by) + " - " + str(self.type)

    def get_absolute_url(self):
        return reverse("Worknote_detail", kwargs={"id": self.id})

    def get_created_at(self):
        date = self.created_at + timedelta(days=0, hours=5, minutes=30)
        return date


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

    def get_created_at(self):
        return self.created_at + timedelta(days=0, hours=5, minutes=30)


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

    def get_received_at(self):
        return self.received_at + timedelta(hours=5, minutes=30)
