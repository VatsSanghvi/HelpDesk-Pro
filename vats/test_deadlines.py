"""
Warnings about deadlines, and the program that sends them: who hears what, that
each deadline is told about once, and that one broken email or a lost connection
does not stop the rest.

Run with:  python manage.py test
"""
import imaplib
import ssl
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from io import StringIO
from unittest import mock

from django.conf import settings
from django.core import mail
from django.core.management import CommandError, call_command
from django.db.utils import ConnectionHandler
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from vats import deadlines
from vats.company import forget
from vats.deadlines import check_deadlines
from vats.inbound import process_message
from vats.mailer import SHORT, moment
from vats.models import BackgroundRun, Company, InboundEmail, Notification, Ticket, Worknote
from vats.test_emails import EmailFixture, highlighted, html_of
from vats.tests import make_user, raw_email


class WarningFixture(EmailFixture):

    def check(self):
        """One round. Returns the emails it sent, by recipient."""
        mail.outbox = []
        check_deadlines()
        self.assertEqual(len(mail.outbox), len({m.to[0] for m in mail.outbox}), "someone got two emails in one round")
        return {m.to[0]: m for m in mail.outbox}

    def later(self, **time):
        """The clock some time from now."""
        return mock.patch("django.utils.timezone.now", return_value=timezone.now() + timedelta(**time))

    def change(self, ticket, **fields):
        Ticket.objects.filter(pk=ticket.pk).update(**fields)
        ticket.refresh_from_db()
        return ticket


class WhoHearsWhatTests(WarningFixture):

    def test_the_manager_hears_when_a_quarter_of_the_time_is_left(self):
        ticket = self.ticket("Printer jam", used=0.8)                       # P2: 12 hours, so 2 h 24 min are left
        due, in_full = moment(ticket.due_by, SHORT), moment(ticket.due_by)
        sent = self.check()
        self.assertEqual(set(sent), {"manager@example.com"})
        message = sent["manager@example.com"]
        self.assertEqual(message.subject, f"[{ticket.number}] Only for IT, due {due}: Printer jam")
        self.assertRegex(highlighted(message), rf"^Due {in_full} 2 h 2[34] min left$")
        self.assertRegex(message.body, rf"\nDue: {in_full} \(2 h 2[34] min left\)\n")
        self.assertEqual(message.body.count(in_full), 1)                    # not again among the facts
        self.assertNotIn("WHAT CHANGED", message.body)
        for text in (message.body, html_of(message)):
            self.assertIn("This ticket is due soon", text)
            self.assertIn("because you work on this ticket", text)
        bell = Notification.objects.get()
        self.assertEqual((bell.recipient, bell.kind, bell.ticket), (self.manager, "SLA", ticket))
        self.assertEqual(bell.text, f"Due {due}: Printer jam ({ticket.number})")

    def test_nobody_hears_before_that(self):
        self.ticket("Printer jam", used=0.7)
        # Half an hour left of one hour. The site already calls that short, but the Manager only just got it.
        now = timezone.now()
        due = now + timedelta(minutes=30)
        self.change(self.ticket("One hour to answer", priority="P1"), created_at=now - timedelta(minutes=30),
                    due_by=due, response_due_by=due, response_hours=1, resolution_hours=6)
        self.assertEqual(self.check(), {})

    def test_when_it_is_late_every_admin_hears_too(self):
        boss = make_user("boss@example.com", "Admin", "Omar", "Haddad")
        gone = make_user("gone@example.com", "Admin", "Nina", "Left")
        type(gone).objects.filter(pk=gone.pk).update(is_active=False)
        ticket = self.ticket("Printer jam", used=1.25)
        sent = self.check()
        self.assertEqual(set(sent), {"manager@example.com", "admin@example.com", boss.email})
        for message in sent.values():
            self.assertEqual(message.subject,
                             f"[{ticket.number}] Only for IT, late since {moment(ticket.due_by, SHORT)}: Printer jam")
            self.assertEqual(highlighted(message), f"Late since {moment(ticket.due_by)}")
            self.assertIn("This ticket is late", message.body)
            self.assertIn("Assigned to: Sarah Chen", message.body)
        self.assertIn("because you work on this ticket", sent["manager@example.com"].body)
        self.assertIn("because you are an Admin", sent["admin@example.com"].body)

    def test_a_first_reply_has_its_own_words(self):
        ticket = self.ticket("Printer jam", used=0.9)
        due = moment(ticket.due_by, SHORT)
        self.change(ticket, response_due_by=ticket.due_by, response_hours=12, resolution_hours=24)
        message = self.check()["manager@example.com"]
        self.assertEqual(message.subject, f"[{ticket.number}] Only for IT, first reply due {due}: Printer jam")
        self.assertIn("The first reply is due soon", message.body)
        self.assertIn("Moving it to Scoping counts as the first reply.", message.body)
        self.assertEqual(message.body.count(moment(ticket.due_by)), 1)
        with self.later(hours=4):
            message = self.check()["manager@example.com"]
        self.assertEqual(message.subject, f"[{ticket.number}] Only for IT, first reply late since {due}: Printer jam")
        self.assertIn("The first reply is late", message.body)
        self.take(self.manager, "ticket_scoping", ticket)                   # that was the reply: a new deadline starts
        self.assertEqual(self.check(), {})

    @override_settings(TIME_ZONE="America/Toronto")
    def test_times_are_on_the_companys_clock(self):
        ticket = self.change(self.ticket("Printer jam"), created_at=datetime(2026, 12, 25, 8, 0, tzinfo=dt_timezone.utc),
                             due_by=datetime(2026, 12, 25, 20, 0, tzinfo=dt_timezone.utc))
        with mock.patch("django.utils.timezone.now", return_value=datetime(2026, 12, 25, 18, 50, tzinfo=dt_timezone.utc)):
            message = self.check()["manager@example.com"]
        self.assertEqual(message.subject, f"[{ticket.number}] Only for IT, due Fri 25 Dec, 15:00: Printer jam")
        self.assertEqual(highlighted(message), "Due Fri 25 Dec 2026, 15:00 EST 1 h 10 min left")

    @override_settings(SLA_WORKING_HOURS_ONLY=True, WORK_DAYS=tuple(range(7)), WORK_START_HOUR=0, WORK_END_HOUR=24)
    def test_working_time_is_called_that(self):
        self.ticket("Printer jam", used=0.8)
        self.assertRegex(highlighted(self.check()["manager@example.com"]), r" 2 h 2[34] min of working time left$")

    def test_admins_step_in_when_no_manager_has_the_ticket(self):
        self.change(self.ticket("Nobody has it", used=0.8), assigned_to=None)
        self.assertEqual(set(self.check()), {"admin@example.com"})
        for change in (dict(is_active=False), dict(is_active=True, role="Viewer")):
            with self.subTest(change):
                type(self.other).objects.filter(pk=self.other.pk).update(**change)
                self.ticket("Their manager left", used=0.8, manager=self.other)
                self.assertEqual(set(self.check()), {"admin@example.com"})

    def test_tickets_without_a_running_deadline_are_left_alone(self):
        self.ticket("Not triaged", status="Pending")
        for status in ("Completed", "Cancelled", "Rejected"):
            self.ticket(status, status=status, used=1.5)
        self.assertEqual(self.check(), {})

    @override_settings(SUPPORT_IMAP_USER="it@example.com", SUPPORT_REQUIRE_SENDER_AUTH=False)
    def test_a_reply_to_a_warning_stays_inside_it(self):
        ticket = self.ticket("Printer jam", used=1.5)
        message = self.check()["manager@example.com"]
        self.assertIn("A reply stays inside IT.", message.body)
        process_message(raw_email("manager@example.com", f"Re: {message.subject}", "Waiting for a part."))
        note = Worknote.objects.get(ticket=ticket, type="Comment")
        self.assertEqual((note.comment, note.only_it), ("Waiting for a part.", True))


class OnlyOnceTests(WarningFixture):

    def test_each_deadline_is_told_about_once(self):
        self.ticket("Printer jam", used=0.8)
        self.assertEqual(set(self.check()), {"manager@example.com"})
        self.assertEqual(self.check(), {})
        with self.later(hours=3):                                           # now it is late: that is news again, once
            self.assertEqual(set(self.check()), {"manager@example.com", "admin@example.com"})
            self.assertEqual(self.check(), {})
        self.assertEqual(Notification.objects.filter(kind="SLA").count(), 3)

    def test_a_new_deadline_is_a_new_one_to_tell_about(self):
        ticket = self.ticket("Printer jam", used=0.8)
        self.check()
        self.change(ticket, due_by=ticket.due_by + timedelta(minutes=1))
        self.assertEqual(set(self.check()), {"manager@example.com"})

    def test_what_happens_after_the_look_still_counts(self):
        for what, in_between in (
            ("another program told them", lambda ticket: self.check()),
            ("the ticket was finished", lambda ticket: self.change(ticket, status="Completed")),
            ("it got a new deadline", lambda ticket: self.change(ticket, due_by=ticket.due_by + timedelta(days=1))),
        ):
            with self.subTest(what):
                ticket = self.ticket("Printer jam", used=0.8)
                seen = list(deadlines._new_alerts())
                self.assertEqual([alert.ticket for alert in seen], [ticket])
                in_between(ticket)
                with mock.patch("vats.deadlines._new_alerts", return_value=seen):
                    self.assertEqual(self.check(), {})

    def test_when_the_email_cannot_be_made_it_is_tried_again(self):
        self.ticket("Printer jam", used=0.8)
        with mock.patch("vats.deadlines.ticket_mail", side_effect=RuntimeError("broken template")):
            self.assertRaises(RuntimeError, check_deadlines)
        self.assertEqual(Notification.objects.count(), 0)
        self.assertEqual(set(self.check()), {"manager@example.com"})

    def test_it_can_be_switched_off(self):
        self.addCleanup(forget)
        settings = Company.current()
        self.assertTrue(settings.deadline_warnings)
        settings.deadline_warnings = False
        settings.save()
        self.ticket("Printer jam", used=1.5)
        self.assertEqual(self.check(), {})
        self.assertEqual(Notification.objects.count(), 0)
        settings.deadline_warnings = True
        settings.save()
        self.assertEqual(len(self.check()), 2)


class SeveralAtOnceTests(WarningFixture):

    @override_settings(SITE_URL="https://help.example.com")
    def test_one_person_gets_one_email(self):
        late, soon = self.ticket("Printer <b>jam</b>", used=1.25), self.ticket("VPN drops", used=0.8, priority="P1")
        other = self.ticket("New monitor", used=1.5, manager=self.other)
        sent = self.check()
        self.assertEqual({address: message.subject for address, message in sent.items()}, {
            "manager@example.com": "1 ticket is late, 1 is due soon",
            "admin@example.com": "2 tickets are late",
            "other@example.com": f"[{other.number}] Only for IT, late since {moment(other.due_by, SHORT)}: New monitor"})

        message = sent["manager@example.com"]
        self.assertEqual(highlighted(message), f"Late Printer <b>jam</b> Late since {moment(late.due_by, SHORT)}"
                                               f" · {late.number} · P2 - High")
        for ticket in (late, soon):
            for text in (message.body, html_of(message)):
                self.assertIn(f"https://help.example.com{reverse('ticket_detail', args=[ticket.id])}", text)
        for text in (message.body, strip_tags(html_of(message))):
            self.assertIn(f"Due {moment(soon.due_by, SHORT)} · {soon.number} · P1 - Critical", text)
            self.assertNotIn(other.number, text)
        self.assertIn("&lt;b&gt;jam", html_of(message))
        self.assertIn("Sarah Chen", sent["admin@example.com"].body)         # an Admin needs to know whose it is
        self.assertNotIn("Sarah Chen", message.body)

        for person, words in ((self.manager, message.subject), (self.admin, "2 tickets are late")):
            bell = Notification.objects.get(recipient=person)
            self.assertEqual((bell.kind, bell.text, bell.ticket), ("SLA", words, None))

    def test_a_very_long_list_is_cut(self):
        for number in range(30):
            self.ticket(f"Ticket {number}", used=1.5)
        message = self.check()["admin@example.com"]
        self.assertEqual(message.subject, "30 tickets are late")
        self.assertIn("and 5 more", message.body)
        self.assertEqual(html_of(message).count("Late since"), 25)

    def test_the_most_urgent_comes_first(self):
        self.ticket("Six hours late", used=1.5)
        self.ticket("Twelve hours late", used=2)
        body = self.check()["admin@example.com"].body
        self.assertLess(body.index("Twelve hours late"), body.index("Six hours late"))

    def test_when_nothing_is_late_what_is_due_soon_stands_out(self):
        self.ticket("Printer jam", used=0.8)
        self.ticket("VPN drops", used=0.8)
        message = self.check()["manager@example.com"]
        self.assertEqual(message.subject, "2 tickets are due soon")
        self.assertRegex(highlighted(message), r"^Printer jam Due .+ VPN drops Due ")


class FakeMailbox:
    """As much of a mail server as the program uses."""
    emails, read, down, opened = {}, set(), False, 0

    def __init__(self, host, ssl_context=None, timeout=None):
        assert ssl_context and ssl_context.check_hostname and ssl_context.verify_mode == ssl.CERT_REQUIRED, \
            "the password would go to anyone who answers"
        assert timeout, "one dead connection would stop everything"
        if FakeMailbox.down:
            raise OSError("no route to host")
        FakeMailbox.opened += 1

    def login(self, user, password): pass
    def select(self, name): pass
    def logout(self): pass

    def uid(self, command, *arguments):
        if FakeMailbox.down:
            raise imaplib.IMAP4.abort("connection lost")
        if command == "search":
            return "OK", [b" ".join(sorted(FakeMailbox.emails.keys() - FakeMailbox.read))]
        number = arguments[0]
        if command == "store" or "PEEK" not in arguments[1]:                # a plain fetch marks an email as read too
            FakeMailbox.read.add(number)
        if number not in FakeMailbox.emails:
            return "OK", [None]
        return "OK", [b"7 (FLAGS (\\Seen))", (b"1 (BODY[] {9}", FakeMailbox.emails[number]), b")"]


@override_settings(SUPPORT_IMAP_USER="it@example.com", SUPPORT_IMAP_PASSWORD="secret", SUPPORT_REQUIRE_SENDER_AUTH=False)
class BackgroundTests(WarningFixture):

    def setUp(self):
        super().setUp()
        FakeMailbox.emails = {b"1": raw_email("viewer@example.com", "Screen flickers", "Since this morning.")}
        FakeMailbox.read, FakeMailbox.down, FakeMailbox.opened = set(), False, 0
        for patch in (mock.patch("imaplib.IMAP4_SSL", FakeMailbox), mock.patch("time.sleep", self.next_round),
                      mock.patch("vats.management.rounds.close_old_connections")):
            patch.start()
            self.addCleanup(patch.stop)
        self.rounds, self.waited = [], None

    def next_round(self, seconds):
        """Stands in for waiting: does what the test prepared, or stops the program."""
        self.waited = seconds
        if not self.rounds:
            raise KeyboardInterrupt
        self.rounds.pop(0)()

    def run_it(self, command="background", **options):
        out, err = StringIO(), StringIO()
        call_command(command, stdout=out, stderr=err, **options)
        self.assertTrue((out.getvalue() + err.getvalue()).isascii())        # a Windows console prints it too
        return out.getvalue(), err.getvalue()

    def arrived(self, title="Screen flickers"):
        return Ticket.objects.filter(title=title, source="Email").count()

    def warned(self):
        return Notification.objects.filter(kind="SLA").exists()

    @staticmethod
    def switch(down):
        def turn():
            FakeMailbox.down = down
        return turn

    def test_it_reads_the_mailbox_and_watches_the_deadlines(self):
        self.ticket("Printer jam", used=0.8)
        out, err = self.run_it()
        self.assertEqual((self.arrived(), self.warned(), FakeMailbox.read), (1, True, {b"1"}))
        self.assertEqual((self.waited, err), (60, ""))

    def test_without_a_mailbox_it_only_watches_the_deadlines(self):
        self.ticket("Printer jam", used=0.8)
        with override_settings(SUPPORT_IMAP_USER=""):
            self.run_it(every=0)
        self.assertEqual((FakeMailbox.opened, self.warned(), self.waited), (0, True, None))

    def test_a_mailbox_that_cannot_be_reached_does_not_stop_the_warnings(self):
        self.ticket("Printer jam", used=0.8)
        FakeMailbox.down = True
        out, err = self.run_it()
        self.assertTrue(self.warned())
        self.assertIn("no route to host", err)
        self.assertNotIn("Traceback", err)
        with self.assertRaises(CommandError):                               # a scheduler sees that the round failed
            self.run_it(every=0)

    def test_a_failure_in_the_warnings_does_not_stop_the_mailbox(self):
        failing = mock.patch("vats.management.commands.background.check_deadlines", side_effect=RuntimeError("no such table"))
        with failing, self.assertLogs("vats.management.rounds", "ERROR") as logs:
            self.run_it()
        self.assertIn("no such table", logs.output[0])
        self.assertEqual((self.arrived(), BackgroundRun.last()), (1, None))

    def test_it_connects_again_after_a_lost_connection(self):
        FakeMailbox.emails, later = {}, FakeMailbox.emails
        self.rounds = [self.switch(down=True), self.switch(down=False), lambda: FakeMailbox.emails.update(later)]
        out, err = self.run_it()
        self.assertEqual((self.arrived(), FakeMailbox.opened), (1, 2))
        self.assertIn("connection lost", err)

    def test_an_email_that_breaks_stays_unread_and_the_next_one_goes_on(self):
        FakeMailbox.emails[b"2"] = raw_email("viewer@example.com", "Keyboard is stuck", "Two keys.", "<m2@mail>")

        def breaks(raw):
            if b"flickers" in raw:
                raise ValueError("no such character")
            return process_message(raw)
        with mock.patch("vats.mailbox.process_message", breaks), self.assertLogs("vats.mailbox", "ERROR") as logs:
            self.rounds = [lambda: None, lambda: None]
            self.run_it()
        self.assertEqual((self.arrived("Keyboard is stuck"), FakeMailbox.read), (1, {b"2"}))
        self.assertEqual(len(logs.output), 1)                               # said once, tried again every round
        self.assertIn("no such character", logs.output[0])
        self.run_it(every=0)
        self.assertEqual((self.arrived(), FakeMailbox.read), (1, {b"1", b"2"}))

    def test_an_email_is_handled_completely_or_not_at_all(self):
        broken = mock.patch.object(InboundEmail.objects, "create", side_effect=RuntimeError("the disk is full"))
        with broken, self.assertLogs("vats.mailbox", "ERROR"):
            self.run_it(every=0)
        self.assertEqual((self.arrived(), Notification.objects.count(), mail.outbox, FakeMailbox.read), (0, 0, [], set()))
        self.run_it(every=0)
        self.assertEqual((self.arrived(), [m.to for m in mail.outbox]), (1, [["viewer@example.com"]]))

    def test_an_email_deleted_in_the_meantime_is_skipped(self):
        with mock.patch.object(FakeMailbox, "uid", side_effect=lambda command, *_: (
                "OK", [b"5"] if command == "search" else [None])):
            self.assertEqual(self.run_it(every=0)[1], "")

    def test_it_follows_a_change_of_the_settings(self):
        self.addCleanup(forget)
        Company.current().save()
        self.ticket("Printer jam", used=0.8)
        Company.objects.update(deadline_warnings=False)
        forget()

        def an_admin_switches_it_on():
            self.assertFalse(self.warned())
            Company.objects.update(deadline_warnings=True)                  # from another program: no signal arrives here
        self.rounds = [an_admin_switches_it_on]
        self.run_it()
        self.assertTrue(self.warned())

    def test_the_old_command_still_reads_the_mailbox_alone(self):
        self.ticket("Printer jam", used=0.8)
        self.run_it("fetch_mail")
        self.assertEqual((self.arrived(), self.warned(), self.waited), (1, False, None))
        with override_settings(SUPPORT_IMAP_USER=""), self.assertRaises(CommandError):
            self.run_it("fetch_mail")

    def test_the_settings_page_says_when_it_is_not_running(self):
        self.client.force_login(self.admin)

        def page():
            return self.client.get(reverse("company_settings"))
        self.assertContains(page(), "No warnings go out: the background program is not running.")
        self.run_it(every=0)
        self.assertNotContains(page(), "is not running")
        BackgroundRun.objects.update(at=datetime(2026, 1, 15, 15, 0, tzinfo=dt_timezone.utc))
        with override_settings(TIME_ZONE="America/Toronto"):
            self.assertContains(page(), "It last ran on 15 Jan 2026, 10:00.")


class TwoProgramsTests(SimpleTestCase):
    """The site and the background program write to the same database file."""

    def test_the_second_waits_for_the_first(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            database = ConnectionHandler({"default": {}, "file": {**settings.DATABASES["default"], "NAME": f"{folder}/two.sqlite3"}})

            def add_one(_):
                connection = database["file"]            # each thread gets its own
                connection.set_autocommit(False, force_begin_transaction_with_broken_autocommit=True)     # as atomic() does
                with connection.cursor() as cursor:
                    [number] = cursor.execute("SELECT number FROM tickets").fetchone()
                    time.sleep(0.1)
                    cursor.execute("UPDATE tickets SET number = %s", [number + 1])
                connection.commit()
                connection.close()

            with database["file"].cursor() as cursor:
                cursor.execute("CREATE TABLE tickets AS SELECT 0 AS number")
            with ThreadPoolExecutor(2) as programs:
                list(programs.map(add_one, range(2)))       # raises what a program raised
            with database["file"].cursor() as cursor:
                self.assertEqual(cursor.execute("SELECT number FROM tickets").fetchone(), (2,))
            database["file"].close()
