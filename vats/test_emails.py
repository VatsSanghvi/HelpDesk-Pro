"""
The emails a ticket sends: who gets one at each step, that the thing that
changed stands out, and that nothing written in a ticket can break the email.

Run with:  python manage.py test
"""
import re
from html import unescape
from unittest import mock

from django.core import mail
from django.test import override_settings
from django.urls import reverse
from django.utils.html import strip_tags

from registration.models import User
from vats.models import Ticket
from vats.tests import Fixture, make_user


def html_of(message):
    return message.alternatives[0].content


def highlighted(message):
    """The words inside the highlighted panel, on one line. Empty when there is no panel."""
    panel = re.search(r'<table[^>]*class="changed".*?</table>', html_of(message), re.DOTALL)
    return " ".join(unescape(strip_tags(panel.group(0))).split()) if panel else ""


class EmailFixture(Fixture):
    def setUp(self):
        self.other = make_user("other@example.com", "Manager", "Priya", "Nair")
        mail.outbox = []

    def take(self, user, step, ticket, **data):
        """Take a step on a ticket as `user`. Returns the emails it sent, by recipient."""
        mail.outbox = []
        self.client.force_login(user)
        self.client.post(reverse(step, args=[ticket.id]), data)
        self.assertEqual(len(mail.outbox), len({m.to[0] for m in mail.outbox}), "someone got two emails for one step")
        return {m.to[0]: m for m in mail.outbox}

    def bulk(self, user, action, *tickets):
        mail.outbox = []
        self.client.force_login(user)
        self.client.post(reverse("ticket_bulk_action"), {"bulk_action": action, "ticket_ids": [t.id for t in tickets]})
        return mail.outbox


class WhatChangedTests(EmailFixture):
    """The field that changed is the one thing highlighted."""

    def test_a_new_status(self):
        ticket = self.ticket("Printer jam", status="Scoping")
        message = self.take(self.manager, "ticket_inprogress", ticket)["viewer@example.com"]
        self.assertEqual(message.subject, f"[{ticket.number}] In Progress: Printer jam")
        self.assertEqual(highlighted(message), "What changed Status In Progress was Scoping")
        self.assertIn("Status: In Progress (was Scoping)", message.body)

    def test_triage_changes_three_things(self):
        ticket = self.ticket("Printer jam", status="Pending")
        sent = self.take(self.admin, "ticket_approve", ticket, category=self.category.id,
                         subcategory=self.subcategory.id, priority="P2", assigned_to=self.manager.id)
        self.assertEqual(sent["manager@example.com"].subject, f"[{ticket.number}] Assigned to you: Printer jam")
        self.assertEqual(sent["viewer@example.com"].subject, f"[{ticket.number}] Assigned to Sarah Chen: Printer jam")
        for message in sent.values():
            self.assertEqual(highlighted(message),
                             "What changed Status Assigned was Pending Assigned to Sarah Chen Priority P2 - High")

    def test_a_new_priority(self):
        ticket = self.ticket("Printer jam", priority="P3")
        sent = self.take(self.admin, "ticket_update", ticket, priority="P1", assigned_to=self.manager.id)
        self.assertEqual(set(sent), {"viewer@example.com", "manager@example.com"})
        for message in sent.values():
            self.assertEqual(highlighted(message), "What changed Priority P1 - Critical was P3 - Moderate")

    def test_a_new_owner(self):
        ticket = self.ticket("Printer jam")
        sent = self.take(self.admin, "ticket_transfer", ticket, assigned_to=self.other.id, reason="Needs network access")
        self.assertEqual(set(sent), {"viewer@example.com", "manager@example.com", "other@example.com"})
        self.assertIn("Assigned to Priya Nair was Sarah Chen", highlighted(sent["viewer@example.com"]))
        self.assertIn("Needs network access", html_of(sent["other@example.com"]))

    def test_a_new_owner_and_priority_are_one_email(self):
        ticket = self.ticket("Printer jam", priority="P3")
        sent = self.take(self.admin, "ticket_update", ticket, priority="P1", assigned_to=self.other.id)
        self.assertIn("Priority P1 - Critical was P3 - Moderate", highlighted(sent["viewer@example.com"]))
        self.assertIn("Assigned to Priya Nair was Sarah Chen", highlighted(sent["viewer@example.com"]))

    def test_a_note_is_shown_where_the_change_would_be(self):
        ticket = self.ticket("Printer jam")
        sent = self.take(self.manager, "ticket_detail", ticket, work_note="The part arrives Monday.")
        self.assertEqual(set(sent), {"viewer@example.com"})
        self.assertIn("The part arrives Monday.", highlighted(sent["viewer@example.com"]))
        self.assertIn("The part arrives Monday.", sent["viewer@example.com"].body)
        sent = self.take(self.viewer, "ticket_detail", ticket, work_note="Thanks, I will be in.")
        self.assertEqual(set(sent), {"manager@example.com"})

    def test_the_email_agrees_with_the_history(self):
        ticket = self.ticket("Printer jam", status="Assigned")
        self.take(self.manager, "ticket_scoping", ticket)
        self.assertEqual(ticket.Worknotes.values_list("field_name", "old_value", "new_value").last(),
                         ("Status", "Assigned", "Scoping"))

    def test_nothing_is_highlighted_when_a_ticket_is_new(self):
        self.client.force_login(self.viewer)
        self.client.post(reverse("ticket_create"), {
            "category": self.category.id, "subcategory": self.subcategory.id,
            "title": "Printer jam", "problem_descp": "Paper stuck in tray 2."})
        [message] = mail.outbox
        self.assertEqual(message.subject, f"[{Ticket.objects.get().number}] Received: Printer jam")
        self.assertEqual(highlighted(message), "")
        self.assertIn("Paper stuck in tray 2.", html_of(message))


class WhoIsToldTests(EmailFixture):
    """The person who raised a ticket hears about every step until it is closed."""

    def test_every_step_reaches_the_requester(self):
        steps = [("Assigned", "ticket_scoping", self.manager), ("Scoping", "ticket_inprogress", self.manager),
                 ("In Progress", "ticket_completed", self.manager), ("Assigned", "ticket_cancel", self.manager),
                 ("Pending", "ticket_reject", self.admin)]
        for status, step, user in steps:
            with self.subTest(step=step):
                self.assertIn("viewer@example.com", self.take(user, step, self.ticket("One", status=status)))

    def test_bulk_actions_email_like_single_ones(self):
        rejected = self.bulk(self.admin, "reject", self.ticket("One", status="Pending"), self.ticket("Two", status="Pending"))
        self.assertEqual([m.to for m in rejected], [["viewer@example.com"]] * 2)
        self.assertEqual(highlighted(rejected[0]), "What changed Status Rejected was Pending")
        completed = self.bulk(self.manager, "complete", self.ticket("Three", status="In Progress"))
        self.assertEqual(highlighted(completed[0]), "What changed Status Completed was In Progress")

    def test_a_ticket_raised_through_the_api_is_confirmed_too(self):
        self.client.force_login(self.viewer)
        self.client.post("/api/v1/tickets/", {"title": "From a script", "problem_descp": "Help", "category": self.category.id,
                                              "subcategory": self.subcategory.id}, content_type="application/json")
        self.assertEqual(mail.outbox[0].to, ["viewer@example.com"])
        self.assertTrue(self.admin.notifications.filter(ticket__title="From a script").exists())

    def test_nobody_is_told_about_what_they_did_themselves(self):
        self.assertEqual(set(self.take(self.viewer, "ticket_cancel", self.ticket("One"))), {"manager@example.com"})

    def test_people_who_left_get_no_email(self):
        User.objects.filter(pk=self.viewer.pk).update(is_active=False)
        self.assertEqual(self.take(self.manager, "ticket_scoping", self.ticket("One")), {})


class EmailContentTests(EmailFixture):

    def one(self, title="Printer jam", **ticket):
        return self.take(self.manager, "ticket_scoping", self.ticket(title, status="Assigned", **ticket))["viewer@example.com"]

    @override_settings(EMAIL_FROM_NAME="Acme IT", EMAIL_FROM_ADDRESS="it@acme.example")
    def test_it_comes_from_the_help_desk_by_name(self):
        self.assertEqual(self.one().from_email, "Acme IT <it@acme.example>")

    def test_automatic_replies_are_not_answered(self):
        """An out-of-office reply to one of our emails must not start a loop."""
        self.assertEqual(self.one().extra_headers["Auto-Submitted"], "auto-generated")

    @override_settings(SITE_URL="https://help.acme.example")
    def test_it_links_to_the_ticket(self):
        message = self.one()
        ticket = Ticket.objects.get()
        link = f"https://help.acme.example{reverse('ticket_detail', args=[ticket.id])}"
        self.assertIn(f'href="{link}"', html_of(message))
        self.assertIn(link, message.body)

    @override_settings(SITE_URL="")
    def test_no_link_without_a_site_address(self):
        self.assertNotIn("href=", html_of(self.one()))

    @override_settings(SUPPORT_IMAP_USER="support@acme.example")
    def test_it_offers_a_reply_only_when_the_mailbox_is_read(self):
        message = self.one()
        self.assertEqual(message.reply_to, ["support@acme.example"])
        self.assertIn("Reply to this email", message.body)
        with override_settings(SUPPORT_IMAP_USER=""):
            message = self.one("Another")
            self.assertEqual(message.reply_to, [])
            self.assertNotIn("Reply to this email", message.body + html_of(message))

    def test_times_name_the_company_time_zone(self):
        with override_settings(TIME_ZONE="America/Halifax"):
            self.assertRegex(self.one().body, r"\d\d:\d\d A[SD]T")

    def test_what_people_type_cannot_break_out(self):
        message = self.one('<script>alert(1)</script> & "quotes"')
        self.assertNotIn("<script>", html_of(message))
        self.assertIn('<script>alert(1)</script> & "quotes"', message.body)

    def test_a_line_break_in_a_title_cannot_add_headers(self):
        message = self.one("Printer\r\nBcc: someone@example.com")
        self.assertEqual(message.subject.count("\n") + message.subject.count("\r"), 0)
        self.assertEqual(message.recipients(), ["viewer@example.com"])

    def test_it_loads_nothing_from_outside(self):
        """Pictures from the internet are blocked in most inboxes, so the design uses none."""
        self.assertNotRegex(html_of(self.one()), r"<img|url\(|<link")

    def test_a_mail_server_problem_never_stops_the_ticket(self):
        ticket = self.ticket("One", status="Assigned")
        self.client.force_login(self.manager)
        with mock.patch("django.core.mail.backends.locmem.EmailBackend.send_messages", side_effect=OSError("down")), \
                self.assertLogs("vats.mailer", "ERROR"):
            self.client.post(reverse("ticket_scoping", args=[ticket.id]))
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "Scoping")

    def test_the_password_reset_email_has_the_same_design(self):
        self.client.post(reverse("password_reset"), {"email": "viewer@example.com"})
        [message] = mail.outbox
        self.assertIn("/reset/", message.body)
        self.assertIn("/reset/", html_of(message))
        self.assertIn("HelpDesk Pro", html_of(message))
