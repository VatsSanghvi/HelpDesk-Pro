"""
Which SLA policy applies to a ticket, and starting its clock.

Matching: a policy applies when every condition it sets (contact, customer,
service, product) equals the ticket's; a blank condition matches anything.

Precedence when several apply:
  1. The policy with the most conditions set wins (most specific).
  2. On a tie, the one whose conditions rank higher wins, in the order
     Contact > Customer > Service > Product.
  3. Still tied (only possible with identical conditions, which the form
     refuses): the oldest policy.
With no matching active policy, settings.SLA_HOURS gives the resolution
hours and there is no response target, which is how tickets worked before.

Every target is counted by vats/worktime.py: in working hours, unless
SLA_WORKING_HOURS_ONLY is off.
"""
from decimal import Decimal

from django.conf import settings
from django.db.models import Q

from .worktime import deadline

CONDITIONS = ("contact", "customer", "service", "product")


def ticket_keys(ticket):
    """The ticket's value for each condition, as ids (None when unset)."""
    customer_id = ticket.customer_id
    if not customer_id and ticket.created_by_id:
        customer_id = ticket.created_by.customer_id
    return {
        "contact": ticket.created_by_id,
        "customer": customer_id,
        "service": ticket.service_id,
        "product": ticket.product_id,
    }


def rank(policy):
    """Sort key: higher is more specific. Ties broken by the oldest policy."""
    present = tuple(bool(getattr(policy, f"{f}_id")) for f in CONDITIONS)
    return (sum(present), present, -policy.pk)


def matching_policies(ticket):
    from .models import SlaPolicy
    qs = SlaPolicy.objects.filter(is_active=True)
    for field, value in ticket_keys(ticket).items():
        condition = Q(**{f"{field}__isnull": True})
        if value:
            condition |= Q(**{f"{field}_id": value})
        qs = qs.filter(condition)
    return sorted(qs, key=rank, reverse=True)


def policy_for(ticket):
    policies = matching_policies(ticket)
    return policies[0] if policies else None


def start_sla(ticket, now):
    """
    Pick the policy, copy its targets onto the ticket and set the deadlines.
    Runs at triage, and again if the priority changes while the ticket is open.
    """
    policy = policy_for(ticket)
    response = resolution = None
    if policy:
        response, resolution = policy.targets(ticket.priority)
    if resolution is None:
        policy, response = None, None
        hours = settings.SLA_HOURS
        resolution = Decimal(str(hours.get(ticket.priority, 24)))

    ticket.sla_policy = policy
    ticket.response_hours = response
    ticket.resolution_hours = resolution

    if response is not None:
        # The response clock runs from the moment the ticket was raised.
        raised = ticket.created_at or now
        ticket.response_due_by = deadline(raised, response)
        if ticket.first_response_at:
            ticket.due_by = deadline(ticket.first_response_at, resolution)
        else:
            ticket.due_by = ticket.response_due_by
    else:
        ticket.response_due_by = None
        ticket.due_by = deadline(now, resolution)
