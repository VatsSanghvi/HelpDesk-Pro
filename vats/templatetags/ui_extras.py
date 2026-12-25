"""
Small presentation helpers for the templates.
"""
from django import template
from django.conf import settings
from django.utils.html import format_html

register = template.Library()

# Six tinted pairs, all readable against their own background.
AVATAR_BUCKETS = 6

# Triage rank shown inside the priority square. The number carries the rank
# independently of the colour, so it survives colour blindness and print.
PRIORITY_RANK = {"P1": 1, "P2": 2, "P3": 3, "P4": 4}
PRIORITY_NAME = {"P1": "Critical", "P2": "High", "P3": "Moderate", "P4": "Low"}

# The linear part of the lifecycle. Cancelled and Rejected are exits, not steps.
LIFECYCLE = ("Pending", "Assigned", "Scoping", "In Progress", "Completed")


@register.filter
def avatar_class(user):
    """
    Deterministic avatar colour for a user.

    Hashing the email means a given person is always the same colour, on every
    page and every session — which is what makes an avatar useful for scanning
    a column rather than just decorative. Using the email rather than the
    display name keeps the colour stable if someone is renamed.
    """
    if not user:
        return "av-0"
    key = (getattr(user, "email", "") or str(user)).lower()
    return f"av-{sum(key.encode()) % AVATAR_BUCKETS}"


@register.simple_tag
def icon(name, extra=""):
    """Inline reference to a symbol in the sprite (templates/partials/icons.html)."""
    classes = f"i {extra}".strip()
    return format_html(
        '<svg class="{}" aria-hidden="true" focusable="false"><use href="#i-{}"/></svg>',
        classes, name,
    )


@register.filter
def initials(user):
    if not user:
        return ""
    first = (getattr(user, "first_name", "") or "")[:1]
    last = (getattr(user, "last_name", "") or "")[:1]
    return (first + last).upper()


@register.filter
def display_name(user):
    """'Sarah Chen', or nothing for nobody."""
    return user.get_full_name() if user else ""


@register.filter
def email_address(address):
    """In a narrow column an address breaks after the @, never inside a word."""
    name, at, domain = (address or "").partition("@")
    return format_html("{}{}<wbr>{}", name, at, domain)


@register.filter
def can_remove(file, user):
    return file.removable_by(user)


@register.filter
def priority_rank(priority):
    return PRIORITY_RANK.get(priority, "")


@register.filter
def priority_name(priority):
    """'P1' -> 'Critical'. The square already shows the P-number."""
    return PRIORITY_NAME.get(priority, priority or "")


@register.filter
def slug_status(status):
    """'In Progress' -> 'in-progress', for class names."""
    return (status or "").lower().replace(" ", "-")


@register.simple_tag
def lifecycle(ticket):
    """
    The five lifecycle steps with a state each: done, current or todo.
    A Cancelled or Rejected ticket keeps the steps it reached before it left.
    """
    status = ticket.status
    if status in LIFECYCLE:
        at = LIFECYCLE.index(status)
    elif status == "Rejected":
        at = 0          # rejected at triage, never left Pending
    else:
        # Cancelled: it was at least Assigned if someone owned it.
        at = 1 if ticket.assigned_to_id else 0
    closed_early = status in ("Cancelled", "Rejected")
    steps = []
    for index, name in enumerate(LIFECYCLE):
        if status == "Completed" or index < at:
            state = "done"
        elif index == at:
            state = "stopped" if closed_early else "current"
        else:
            state = "todo"
        steps.append({"name": name, "state": state})
    return steps


@register.simple_tag
def sla_windows():
    """Hours allowed per priority, for explaining what a priority commits to."""
    # The catch-all policy (no conditions) is what most tickets get; without
    # one, the default hours from settings apply and there is no response target.
    from vats.models import SlaPolicy
    default = SlaPolicy.objects.filter(
        is_active=True, customer__isnull=True, product__isnull=True,
        service__isnull=True, contact__isnull=True,
    ).order_by("pk").first()
    windows = []
    for name in PRIORITY_RANK:
        response, resolution = default.targets(name) if default else (None, settings.SLA_HOURS.get(name))
        windows.append({"priority": name, "rank": PRIORITY_RANK[name],
                        "hours": resolution, "response": response})
    return windows


@register.simple_tag
def help_desk_name():
    """The name emails come from, which a company can set to its own."""
    return settings.EMAIL_FROM_NAME


@register.simple_tag
def hour_unit():
    """What a target's hours are: working hours, unless deadlines run day and night."""
    return "working hours" if settings.SLA_WORKING_HOURS_ONLY else "hours"


@register.simple_tag
def counted_hours():
    """One sentence on which hours count towards a deadline."""
    if not settings.SLA_WORKING_HOURS_ONLY:
        return "Deadlines run day and night, every day."
    from vats.worktime import working_hours_text
    return f"Only working hours count: {working_hours_text()}."


@register.simple_tag
def query_with(request, **changes):
    """Current query string with some keys replaced; empty values drop the key."""
    query = request.GET.copy()
    for key, value in changes.items():
        if value in (None, ""):
            query.pop(key, None)
        else:
            query[key] = value
    encoded = query.urlencode()
    return f"?{encoded}" if encoded else "?"


NAV_SECTIONS = {
    "dashboard": {"home"},
    "tickets": {
        "ticket_list", "ticket_list_status", "my_tickets", "ticket_detail",
        "ticket_create", "ticket_update", "ticket_approve",
    },
    "users": {"user_list", "user_list_role", "user_detail", "user_create", "user_update"},
    "categories": {"category_list", "category_create", "subcategory_list", "subcategory_create"},
    "sla": {"sla_policy_list", "sla_policy_create", "sla_policy_edit", "sla_item_list", "sla_item_create", "sla_item_edit"},
}


@register.simple_tag
def nav_section(request):
    """Which top-level navigation item the current page belongs to."""
    match = getattr(request, "resolver_match", None)
    name = getattr(match, "url_name", "") or ""
    for section, names in NAV_SECTIONS.items():
        if name in names:
            return section
    return ""


@register.filter
def ago(moment):
    """Compact age: '35 min ago', '2 h ago', '3 days ago'. One unit, no more."""
    if not moment:
        return ""
    from django.utils import timezone
    seconds = max(0, (timezone.now() - moment).total_seconds())
    if seconds < 90:
        return "just now"
    minutes = seconds / 60
    if minutes < 60:
        return f"{round(minutes)}\u00a0min ago"
    hours = minutes / 60
    if hours < 24:
        return f"{round(hours)}\u00a0h ago"
    days = round(hours / 24)
    return "yesterday" if days == 1 else f"{days}\u00a0days ago"


@register.filter
def is_unset(value):
    """True for the ways the audit trail records "there was no value before"."""
    return value in (None, "", "None")


@register.filter
def lead_figure(sentence):
    """
    Wrap a sentence's leading number so the headline can draw it as a figure.
    "12 tickets are past..." -> "<span class="head-n">12</span> tickets are past..."
    A sentence that does not open with a number is returned unchanged.
    """
    import re
    match = re.match(r"^(\d+)(\s.*)$", str(sentence), re.S)
    if not match:
        return sentence
    return format_html('<span class="head-n">{}</span>{}', match.group(1), match.group(2))


@register.filter
def hours(value):
    """Decimal hours without trailing zeros: 4.00 -> '4', 0.50 -> '0.5'."""
    if value is None or value == "":
        return ""
    text = f"{value:f}" if hasattr(value, "as_tuple") else str(value)
    return text.rstrip("0").rstrip(".") if "." in text else text
