"""
Notes that only the IT team can read. Whatever road a note could take to the
person who raised the ticket (page, bell, email, API, an answer by email), one
marked "Only IT can see this" must not take it.

Run with:  python manage.py test
"""
from django.core import mail
from django.test import override_settings
from django.urls import reverse

from vats.inbound import process_message
from vats.models import Notification
from vats.test_emails import EmailFixture, highlighted
from vats.tests import raw_email

WORDS = "Third time this month, check the account"


class OnlyItNoteTests(EmailFixture):

    def setUp(self):
        super().setUp()
        self.jam = self.ticket("Printer jam", status="Scoping")

    def write(self, user, words=WORDS, only_it=True):
        """Post a note on the ticket page. Returns the emails it sent, by recipient."""
        return self.take(user, "ticket_detail", self.jam, work_note=words, **({"only_it": "on"} if only_it else {}))

    def answer(self, person, message, words):
        """Answer one of our emails, the way a mail program does."""
        mail.outbox = []
        process_message(raw_email(person, f"Re: {message.subject}", words, message_id=f"<{words}>"))
        return {m.to[0] for m in mail.outbox}

    def reads(self, user, words=WORDS):
        self.client.force_login(user)
        return words in self.client.get(reverse("ticket_detail", args=[self.jam.id])).content.decode()

    def test_the_employee_never_hears_of_it(self):
        self.assertEqual(self.write(self.manager), {})
        self.assertFalse(self.reads(self.viewer))
        self.assertFalse(Notification.objects.filter(recipient=self.viewer).exists())

    def test_the_it_team_reads_it_and_sees_that_it_is_theirs(self):
        self.write(self.manager)
        self.write(self.manager, "Ordinary note", only_it=False)
        for user in (self.manager, self.admin):
            self.assertTrue(self.reads(user))
            page = self.client.get(reverse("ticket_detail", args=[self.jam.id]))
            self.assertContains(page, "Only IT</span>", count=1)

    def test_the_api_follows_the_same_rule(self):
        self.write(self.manager)
        for user, expected in ((self.viewer, []), (self.manager, [(WORDS, True)]), (self.admin, [(WORDS, True)])):
            self.client.force_login(user)
            notes = self.client.get(f"/api/v1/tickets/{self.jam.id}/").json()["worknotes"]
            self.assertEqual([(n["comment"], n["only_it"]) for n in notes if n["type"] == "Comment"], expected)

    def test_an_employee_cannot_hide_a_note(self):
        self.assertEqual(set(self.write(self.viewer)), {"manager@example.com"})
        self.assertTrue(self.reads(self.viewer))
        self.assertNotContains(self.client.get(reverse("ticket_detail", args=[self.jam.id])), "Only IT")

    def test_the_manager_hears_about_an_admins_note(self):
        sent = self.write(self.admin)
        self.assertEqual(set(sent), {"manager@example.com"})
        message = sent["manager@example.com"]
        self.assertEqual(message.subject, f"[{self.jam.number}] Only for IT, from Alex Admin: Printer jam")
        self.assertEqual(highlighted(message), WORDS)

    def test_a_note_on_a_ticket_nobody_has_yet(self):
        self.jam = self.ticket("New", status="Pending")
        type(self.jam).objects.filter(pk=self.jam.pk).update(assigned_to=None)
        self.assertEqual(self.write(self.admin), {})
        self.assertTrue(self.reads(self.admin))
        self.assertFalse(self.reads(self.viewer))

    def test_a_conversation_by_email_stays_inside_it(self):
        message = self.write(self.admin)["manager@example.com"]
        self.assertEqual(self.answer("manager@example.com", message, "Agreed, I will ask."), {"admin@example.com"})
        self.assertFalse(self.reads(self.viewer, "Agreed, I will ask."))
        self.assertTrue(self.reads(self.admin, "Agreed, I will ask."))

    def test_an_answer_to_an_ordinary_email_reaches_the_employee(self):
        self.jam.title = "Only for IT, please"
        self.jam.save()
        message = self.write(self.viewer, "Any news?", only_it=False)["manager@example.com"]
        self.assertEqual(self.answer("manager@example.com", message, "Coming at 2 pm."), {"viewer@example.com"})
        self.assertTrue(self.reads(self.viewer, "Coming at 2 pm."))

    def test_an_employee_who_was_forwarded_the_email_cannot_write_a_hidden_note(self):
        message = self.write(self.admin)["manager@example.com"]
        self.answer("viewer@example.com", message, "What is this about?")
        self.assertTrue(self.reads(self.viewer, "What is this about?"))

    def test_the_reason_for_a_transfer_stays_inside_it(self):
        sent = self.take(self.admin, "ticket_transfer", self.jam, assigned_to=self.other.id, reason=WORDS)
        self.assertEqual(set(sent), {"viewer@example.com", "manager@example.com", "other@example.com"})
        self.assertIn(WORDS, highlighted(sent["other@example.com"]))
        self.assertIn("Assigned to Priya Nair", highlighted(sent["viewer@example.com"]))
        for text in (sent["viewer@example.com"].body, sent["viewer@example.com"].alternatives[0].content):
            self.assertNotIn(WORDS, text)
        self.assertFalse(self.reads(self.viewer))
        self.assertTrue(self.reads(self.other))

    @override_settings(SUPPORT_IMAP_USER="support@example.com")
    def test_each_email_says_who_reads_an_answer(self):
        sent = self.write(self.admin)
        self.assertIn("A reply stays inside IT.", sent["manager@example.com"].body)
        sent = self.write(self.viewer, "Any news?", only_it=False)
        self.assertIn("A reply goes to James Wilson as a note.", sent["manager@example.com"].body)
        sent = self.write(self.manager, "Coming at 2 pm.", only_it=False)
        self.assertIn("Reply to this email to add a note to it.", sent["viewer@example.com"].body)
