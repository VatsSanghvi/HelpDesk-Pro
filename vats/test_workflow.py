"""
The steps of a ticket, wherever they are taken from: what is refused, what is
kept, and what the support mailbox makes of awkward emails.

Run with:  python manage.py test
"""
from django.contrib.auth import get_user_model
from django.core import mail
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.urls import reverse

from vats.inbound import process_message
from vats.models import Detail, InboundEmail, Subcategory, Ticket
from vats.tests import Fixture, make_user, raw_email

User = get_user_model()


class StepTests(Fixture):

    def post(self, user, name, *args, **data):
        self.client.force_login(user)
        return self.client.post(reverse(name, args=args), data, follow=True)

    def triage(self, ticket, **data):
        return self.post(self.admin, "ticket_approve", ticket.id, **{
            "category": self.category.id, "subcategory": self.subcategory.id, "priority": "P1",
            "assigned_to": self.manager.id, **data})

    def test_a_finished_ticket_cannot_be_assigned_again(self):
        ticket = self.ticket("Done", status="Completed")
        response = self.triage(ticket)
        self.assertContains(response, "Only a Pending ticket can be assigned.")
        ticket.refresh_from_db()
        self.assertEqual((ticket.status, ticket.priority), ("Completed", "P2"))

    def test_a_finished_ticket_keeps_its_priority_and_owner(self):
        ticket = self.ticket("Done", status="Completed")
        self.post(self.admin, "ticket_update", ticket.id, priority="P4", assigned_to=self.manager.id)
        ticket.refresh_from_db()
        self.assertEqual(ticket.priority, "P2")

    def test_someone_who_left_cannot_be_given_a_ticket(self):
        gone = make_user("gone@example.com", "Manager", "Gone", "Already")
        User.objects.filter(pk=gone.pk).update(is_active=False)
        ticket = self.ticket("New", status="Pending")
        self.triage(ticket, assigned_to=gone.id)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, "Pending")

    def test_the_category_levels_must_belong_together(self):
        other = Subcategory.objects.create(category=type(self.category).objects.create(name="Network"), name="VPN")
        ticket = self.ticket("New", status="Pending")
        self.assertContains(self.triage(ticket, subcategory=other.id), "This subcategory is not under that category.")
        detail = Detail.objects.create(subcategory=other, name="Token")
        self.assertContains(self.triage(ticket, detail=detail.id), "This detail is not under that subcategory.")

    def test_bulk_actions_say_what_was_left_alone(self):
        new, busy = self.ticket("New", status="Pending"), self.ticket("Busy", status="In Progress")
        response = self.post(self.admin, "ticket_bulk_action", bulk_action="reject", ticket_ids=[new.id, busy.id])
        self.assertContains(response, "1 ticket rejected.")
        self.assertContains(response, "1 ticket not rejected. Only a Pending ticket can be rejected.")
        busy.refresh_from_db()
        self.assertEqual(busy.status, "In Progress")

    def test_refreshing_after_a_note_does_not_post_it_again(self):
        ticket = self.ticket("One")
        self.client.force_login(self.viewer)
        response = self.client.post(reverse("ticket_detail", args=[ticket.id]), {"work_note": "Any news?"})
        self.assertRedirects(response, reverse("ticket_detail", args=[ticket.id]))

    def test_a_requester_cancelling_is_not_a_reply_from_it(self):
        mine, theirs = self.ticket("Mine"), self.ticket("Theirs")
        self.post(self.viewer, "ticket_cancel", mine.id)
        self.post(self.manager, "ticket_cancel", theirs.id)
        mine.refresh_from_db()
        theirs.refresh_from_db()
        self.assertIsNone(mine.first_response_at)
        self.assertIsNotNone(theirs.first_response_at)

    def test_a_page_for_something_that_is_gone_is_not_found(self):
        self.client.force_login(self.admin)
        for name in ("ticket_detail", "ticket_approve", "ticket_update", "ticket_transfer", "ticket_rate",
                     "subcategory_list", "subcategory_create", "detail_list", "detail_create"):
            self.assertEqual(self.client.get(reverse(name, args=[99999])).status_code, 404, name)
        for name in ("ticket_delete", "ticket_reject", "category_delete", "subcategory_delete", "detail_delete"):
            self.assertEqual(self.client.post(reverse(name, args=[99999])).status_code, 404, name)

    def test_the_dropdowns_survive_nonsense(self):
        self.client.force_login(self.viewer)
        for value in ("", "abc", "1;drop"):
            self.assertEqual(self.client.get(reverse("ajax_load_subcategories"), {"category": value}).status_code, 200)
            self.assertEqual(self.client.get(reverse("ajax_load_details"), {"subcategory": value}).status_code, 200)

    def test_marking_notifications_read_needs_a_post(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("notifications_mark_all_read")).status_code, 405)


class SearchTests(Fixture):

    def found(self, words):
        self.client.force_login(self.admin)
        return {t.title for t in self.client.get(reverse("ticket_list"), {"q": words}).context["tickets"]}

    def test_words_and_names_find_a_ticket(self):
        self.ticket("Printer jam")
        self.ticket("Slow laptop")
        self.assertEqual(self.found("jam printer"), {"Printer jam"})
        self.assertEqual(self.found("sarah"), {"Printer jam", "Slow laptop"})
        self.assertEqual(self.found("Sarah Chen printer"), {"Printer jam"})
        self.assertEqual(self.found("sarah nobody"), set())


class KeptRecordsTests(Fixture):
    """Tickets and their history are never lost or mixed up as a side effect."""

    def test_a_category_in_use_cannot_be_deleted(self):
        ticket = self.ticket("One")
        self.client.force_login(self.admin)
        for name, thing in (("category_delete", self.category), ("subcategory_delete", self.subcategory)):
            response = self.client.post(reverse(name, args=[thing.id]), follow=True)
            self.assertContains(response, "stays, because 1 ticket")
            self.assertNotContains(response, reverse(name, args=[thing.id]))
        self.assertTrue(Ticket.objects.filter(pk=ticket.pk).exists())

    def test_an_unused_category_can(self):
        self.client.force_login(self.admin)
        self.client.post(reverse("category_delete", args=[self.category.id]))
        self.assertFalse(type(self.category).objects.exists())

    def test_deleting_a_person_never_deletes_their_tickets(self):
        self.ticket("One")
        with self.assertRaises(ProtectedError):
            self.viewer.delete()

    def test_a_ticket_number_is_never_used_twice(self):
        self.ticket("One")
        newest = self.ticket("Two")
        number = newest.number
        newest.delete()
        self.assertNotEqual(self.ticket("Three").number, number)

    def test_the_database_refuses_a_shared_number(self):
        one, two = self.ticket("One"), self.ticket("Two")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Ticket.objects.filter(pk=two.pk).update(number=one.number)


class AwkwardEmailTests(Fixture):
    """Emails arrive the way mail programs write them, not the way we would like."""

    def setUp(self):
        self.existing = self.ticket("Existing")
        mail.outbox = []

    def reply(self, body):
        process_message(raw_email("viewer@example.com", f"Re: [{self.existing.number}] In Progress", body))
        return self.existing.Worknotes.filter(type="Comment").last().comment

    def test_a_quote_heading_broken_over_two_lines_is_left_out(self):
        self.assertEqual(self.reply("Still broken.\n\nOn Fri, Dec 25, 2026 at 2:41 PM HelpDesk Pro <support@example.com>\n"
                                    "wrote:\n\n> Your ticket is now In Progress"), "Still broken.")

    def test_outlooks_line_above_the_quote_is_left_out(self):
        self.assertEqual(self.reply("Still broken.\n\n________________________________\nFrom: HelpDesk Pro\nSent: Friday"),
                         "Still broken.")

    def test_a_reply_tells_the_manager(self):
        self.reply("Still broken.")
        self.assertEqual([m.to for m in mail.outbox], [["manager@example.com"]])

    def test_an_unknown_character_set_is_read_as_well_as_possible(self):
        raw = raw_email("viewer@example.com", "Printer jam", "It is stuck.").replace(b'charset="utf-8"', b'charset="x-unknown"')
        outcome, ticket = process_message(raw)
        self.assertEqual((outcome, ticket.problem_descp), ("ticket", "It is stuck."))

    def test_an_email_that_is_only_html_becomes_plain_words(self):
        raw = raw_email("viewer@example.com", "Printer jam", "x").replace(b"text/plain", b"text/html").replace(
            b"\nx", b"\n<style>p{color:red}</style><p>Tray&nbsp;2 &amp; tray 3</p>")
        self.assertEqual(process_message(raw)[1].problem_descp, "Tray 2 & tray 3")

    def test_an_accepted_stranger_with_one_name_can_choose_a_password(self):
        _, held = process_message(raw_email("Madonna <madonna@elsewhere.com>", "Need help", "Hello."))
        self.client.force_login(self.admin)
        self.client.post(reverse("inbound_decide", args=[held.id]), {"decision": "accept"})
        self.assertEqual(InboundEmail.objects.get(pk=held.pk).status, "Accepted")
        self.client.logout()
        mail.outbox = []
        self.client.post(reverse("password_reset"), {"email": "madonna@elsewhere.com"})
        self.assertEqual([m.to for m in mail.outbox], [["madonna@elsewhere.com"]])
