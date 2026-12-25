"""
Configurable SLA policies: matching, precedence, the response and resolution
clocks, the Admin-only setup pages, and what a Viewer cannot influence.
"""
import tempfile
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.db.models import Max
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from registration.models import User
from vats.attachments import refusal
from vats.deadlines import check_deadlines
from vats.forms import SlaPolicyForm
from vats.models import (
    Attachment, Category, Customer, Notification, Product, Service, SlaPolicy, Subcategory, Ticket,
)
from vats.sla import matching_policies, policy_for

PASSWORD = "Sup3r-secret-pass"


def make_user(email, role, customer=None):
    user = User.objects.create_user("Test", role, email, PASSWORD)
    user.role = role
    user.customer = customer
    user.save()
    return user


def targets(p1=(1, 4), p2=(2, 12), p3=(4, 24), p4=(8, 72)):
    out = {}
    for level, (resp, res) in (("p1", p1), ("p2", p2), ("p3", p3), ("p4", p4)):
        out[f"{level}_response_hours"] = None if resp is None else Decimal(str(resp))
        out[f"{level}_resolution_hours"] = Decimal(str(res))
    return out


@override_settings(SLA_WORKING_HOURS_ONLY=False)
class SlaFixture(TestCase):
    """Deadlines run day and night here, so exact hours can be checked at any
    time of day. Working-hours deadlines are tested in test_rules.py."""

    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(name="Hardware")
        cls.subcategory = Subcategory.objects.create(category=cls.category, name="Laptop")
        cls.acme = Customer.objects.create(name="Acme")
        cls.globex = Customer.objects.create(name="Globex")
        cls.terminal = Product.objects.create(name="Terminal")
        cls.trading = Service.objects.create(name="Trading support")
        cls.admin = make_user("admin@example.com", "Admin")
        cls.manager = make_user("manager@example.com", "Manager")
        cls.viewer = make_user("viewer@example.com", "Viewer", customer=cls.acme)
        cls.other_viewer = make_user("other@example.com", "Viewer")

    def policy(self, name, **kwargs):
        values = targets()
        values.update(kwargs.pop("hours", {}))
        return SlaPolicy.objects.create(name=name, **values, **kwargs)

    def new_ticket(self, creator=None, priority=None, status="Pending", **fields):
        return Ticket.objects.create(
            title="Broken", problem_descp="It broke.", created_by=creator or self.viewer,
            category=self.category, subcategory=self.subcategory,
            priority=priority, status=status, **fields,
        )

    def triage(self, ticket, priority="P1"):
        ticket.priority = priority
        ticket.status = "Assigned"
        ticket.assigned_to = self.manager
        ticket.save()
        ticket.refresh_from_db()
        return ticket


class NoPolicyTests(SlaFixture):
    """Without policies the app behaves exactly as it did before."""

    @override_settings(SLA_HOURS={"P1": 4, "P2": 8, "P3": 24, "P4": 72})
    def test_default_hours_and_no_response_clock(self):
        before = timezone.now()
        ticket = self.triage(self.new_ticket(), "P3")
        self.assertIsNone(ticket.sla_policy)
        self.assertIsNone(ticket.response_due_by)
        self.assertEqual(ticket.resolution_hours, Decimal("24"))
        self.assertAlmostEqual((ticket.due_by - before).total_seconds(), 24 * 3600, delta=5)
        self.assertEqual(ticket.sla_phase, "resolution")
        self.assertEqual(ticket.sla_window_hours, 24)

        # First response does not move the deadline when there is no response target.
        due = ticket.due_by
        ticket.status = "Scoping"
        ticket.save()
        self.assertEqual(ticket.due_by, due)

    def test_inactive_policy_is_ignored(self):
        self.policy("Off", is_active=False)
        self.assertIsNone(self.triage(self.new_ticket()).sla_policy)


class ResponseThenResolutionTests(SlaFixture):

    def test_response_clock_runs_from_raised_then_resolution_from_first_response(self):
        policy = self.policy("Standard", hours=targets(p1=(1, 6)))
        ticket = self.new_ticket()
        Ticket.objects.filter(pk=ticket.pk).update(created_at=timezone.now() - timedelta(minutes=20))
        ticket.refresh_from_db()

        ticket = self.triage(ticket, "P1")
        self.assertEqual(ticket.sla_policy, policy)
        self.assertEqual(ticket.response_due_by, ticket.created_at + timedelta(hours=1))
        self.assertEqual(ticket.due_by, ticket.response_due_by)
        self.assertEqual(ticket.sla_phase, "response")
        self.assertEqual(ticket.sla_window_hours, 1.0)
        self.assertEqual(ticket.response_sla_state, "pending")

        ticket.status = "Scoping"
        ticket.save()
        ticket.refresh_from_db()
        self.assertEqual(ticket.due_by, ticket.first_response_at + timedelta(hours=6))
        self.assertEqual(ticket.sla_phase, "resolution")
        self.assertEqual(ticket.sla_window_hours, 6.0)
        self.assertEqual(ticket.response_sla_state, "met")

        # Later moves do not restart the resolution clock.
        due = ticket.due_by
        ticket.status = "In Progress"
        ticket.save()
        self.assertEqual(ticket.due_by, due)

    def test_late_response_is_recorded_and_resolution_still_starts(self):
        self.policy("Standard", hours=targets(p1=(1, 6)))
        ticket = self.triage(self.new_ticket())
        overdue = timezone.now() - timedelta(minutes=5)
        Ticket.objects.filter(pk=ticket.pk).update(response_due_by=overdue, due_by=overdue)
        ticket.refresh_from_db()
        self.assertEqual(ticket.response_sla_state, "breached")
        self.assertTrue(ticket.is_sla_breached)

        ticket.status = "Scoping"
        ticket.save()
        self.assertEqual(ticket.response_sla_state, "missed")
        self.assertFalse(ticket.is_sla_breached)
        self.assertGreater(ticket.due_by, timezone.now())

    def test_completed_straight_from_assigned_is_met(self):
        self.policy("Standard")
        ticket = self.triage(self.new_ticket())
        ticket.status = "Completed"
        ticket.save()
        self.assertEqual(ticket.sla_state, "met")
        self.assertEqual(ticket.response_sla_state, "met")

    def test_policy_without_response_target_for_a_priority(self):
        self.policy("No response for low", hours=targets(p4=(None, 48)))
        ticket = self.triage(self.new_ticket(), "P4")
        self.assertIsNone(ticket.response_due_by)
        self.assertEqual(ticket.resolution_hours, Decimal("48"))

    def test_editing_a_policy_does_not_move_running_deadlines(self):
        policy = self.policy("Standard")
        ticket = self.triage(self.new_ticket())
        due = ticket.due_by
        policy.p1_response_hours = Decimal("10")
        policy.save()
        ticket.title = "Still broken"
        ticket.save()
        ticket.refresh_from_db()
        self.assertEqual(ticket.due_by, due)
        self.assertEqual(ticket.response_hours, Decimal("1"))


class PrecedenceTests(SlaFixture):

    def test_customer_comes_from_the_contact(self):
        self.assertEqual(self.new_ticket().customer, self.acme)
        self.assertIsNone(self.new_ticket(creator=self.other_viewer).customer)

    def test_non_matching_condition_excludes_policy(self):
        self.policy("Globex", customer=self.globex)
        self.policy("Terminal", product=self.terminal)
        self.assertEqual(matching_policies(self.new_ticket()), [])

    def test_most_specific_wins(self):
        self.policy("Default")
        self.policy("Acme", customer=self.acme)
        best = self.policy("Acme on terminal", customer=self.acme, product=self.terminal)
        ticket = self.new_ticket(product=self.terminal)
        self.assertEqual(policy_for(ticket), best)

    def test_tie_order_contact_customer_service_product(self):
        product = self.policy("Product", product=self.terminal)
        service = self.policy("Service", service=self.trading)
        customer = self.policy("Customer", customer=self.acme)
        contact = self.policy("Contact", contact=self.viewer)
        ticket = self.new_ticket(product=self.terminal, service=self.trading)
        self.assertEqual(matching_policies(ticket), [contact, customer, service, product])

    def test_ticket_records_the_policy_and_its_targets(self):
        self.policy("Default")
        vip = self.policy("VIP", contact=self.viewer, hours=targets(p1=(0.25, 2)))
        ticket = self.triage(self.new_ticket())
        self.assertEqual(ticket.sla_policy, vip)
        self.assertEqual(ticket.response_hours, Decimal("0.25"))
        self.assertEqual(ticket.resolution_hours, Decimal("2"))


class PolicyFormTests(SlaFixture):

    def data(self, **extra):
        data = {"name": "P", "is_active": "on", **{k: str(v) for k, v in targets().items()}}
        data.update(extra)
        return data

    def test_duplicate_active_conditions_are_refused(self):
        self.policy("Acme", customer=self.acme)
        form = SlaPolicyForm(self.data(customer=self.acme.pk))
        self.assertFalse(form.is_valid())
        self.assertIn("already covers exactly these conditions", form.non_field_errors()[0])
        # Same conditions are fine when the new one is switched off.
        off = self.data(customer=self.acme.pk)
        off.pop("is_active")
        self.assertTrue(SlaPolicyForm(off).is_valid())

    def test_response_longer_than_resolution_is_refused(self):
        form = SlaPolicyForm(self.data(p1_response_hours="10", p1_resolution_hours="4"))
        self.assertFalse(form.is_valid())
        self.assertIn("p1_response_hours", form.errors)

    def test_hours_must_be_positive(self):
        form = SlaPolicyForm(self.data(p4_resolution_hours="0"))
        self.assertFalse(form.is_valid())


class SetupPageAccessTests(SlaFixture):

    def setUp(self):
        self.policy_obj = self.policy("Standard")

    def urls(self):
        return [
            reverse("sla_policy_list"), reverse("sla_policy_create"),
            reverse("sla_policy_edit", args=[self.policy_obj.id]),
            reverse("sla_item_list", args=["customers"]), reverse("sla_item_create", args=["products"]),
            reverse("sla_item_edit", args=["customers", self.acme.id]),
        ]

    def test_admin_can_open_every_page(self):
        self.client.force_login(self.admin)
        for url in self.urls():
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_manager_and_viewer_are_turned_away(self):
        for user in (self.manager, self.viewer):
            self.client.force_login(user)
            for url in self.urls():
                with self.subTest(role=user.role, url=url):
                    response = self.client.get(url)
                    self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
            response = self.client.post(reverse("sla_policy_delete", args=[self.policy_obj.id]))
            self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
            response = self.client.post(reverse("sla_policy_create"), {"name": "Sneaky", **{k: "1" for k in targets()}})
            self.assertRedirects(response, reverse("home"), fetch_redirect_response=False)
        self.assertTrue(SlaPolicy.objects.filter(pk=self.policy_obj.pk).exists())
        self.assertFalse(SlaPolicy.objects.filter(name="Sneaky").exists())

    def test_signed_out_goes_to_login(self):
        self.client.logout()
        for url in self.urls():
            with self.subTest(url=url):
                self.assertIn(reverse("login"), self.client.get(url).url)

    def test_delete_needs_post(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("sla_policy_delete", args=[self.policy_obj.id])).status_code, 405)
        self.assertEqual(self.client.get(reverse("sla_item_delete", args=["customers", self.acme.id])).status_code, 405)

    def test_unknown_kind_is_404(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("sla_item_list", args=["users"])).status_code, 404)

    def test_admin_creates_policy_and_assigns_contacts(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("sla_policy_create"), {
            "name": "Globex gold", "is_active": "on", "customer": self.globex.pk,
            **{k: str(v) for k, v in targets(p1=(0.5, 3)).items()},
        })
        self.assertRedirects(response, reverse("sla_policy_list"), fetch_redirect_response=False)
        self.assertTrue(SlaPolicy.objects.filter(name="Globex gold", customer=self.globex).exists())

        response = self.client.post(reverse("sla_item_edit", args=["customers", self.globex.id]),
                                    {"name": "Globex", "contacts": [self.other_viewer.pk]})
        self.assertEqual(response.status_code, 302)
        self.other_viewer.refresh_from_db()
        self.assertEqual(self.other_viewer.customer, self.globex)
        ticket = self.triage(self.new_ticket(creator=self.other_viewer))
        self.assertEqual(ticket.sla_policy.name, "Globex gold")

    def test_policy_list_escapes_names(self):
        self.client.force_login(self.admin)
        self.policy("<script>alert(1)</script>", customer=self.globex)
        content = self.client.get(reverse("sla_policy_list")).content.decode()
        self.assertNotIn("<script>alert(1)</script>", content)


class ViewerCannotSteerSlaTests(SlaFixture):

    def test_viewer_cannot_set_customer_policy_or_deadlines(self):
        vip = self.policy("VIP", customer=self.globex, hours=targets(p1=(0.25, 1)))
        self.client.force_login(self.viewer)
        self.client.post(reverse("ticket_create"), {
            "category": self.category.pk, "subcategory": self.subcategory.pk,
            "title": "Help", "problem_descp": "Please.",
            "customer": self.globex.pk, "sla_policy": vip.pk, "priority": "P1",
            "due_by": "2030-01-01 00:00", "response_due_by": "2030-01-01 00:00",
        })
        ticket = Ticket.objects.get(title="Help")
        self.assertEqual(ticket.customer, self.acme)
        self.assertIsNone(ticket.sla_policy)
        self.assertIsNone(ticket.priority)
        self.assertIsNone(ticket.due_by)
        self.assertIsNone(ticket.response_due_by)

    def test_viewer_cannot_change_own_customer_from_profile(self):
        self.client.force_login(self.viewer)
        self.client.post(reverse("profile_update", args=[self.viewer.pk]),
                         {"first_name": "T", "last_name": "V", "customer": self.globex.pk})
        self.viewer.refresh_from_db()
        self.assertEqual(self.viewer.customer, self.acme)

    def test_viewer_does_not_see_policy_name(self):
        self.policy("Secret tier")
        ticket = self.triage(self.new_ticket())
        self.client.force_login(self.viewer)
        content = self.client.get(reverse("ticket_detail", args=[ticket.id])).content.decode()
        self.assertNotIn("Secret tier", content)
        self.assertIn("Response due", content)


class DemoDataTests(TestCase):
    """The demo seed shows every SLA case, and --reset rebuilds it cleanly."""

    SHOWCASE = 30

    def seed(self, *args):
        from io import StringIO
        from django.core.management import call_command
        said = StringIO()
        with self.captureOnCommitCallbacks(execute=True):
            call_command("seed_data", *args, stdout=said)
        return said.getvalue()

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.enterContext(self.settings(MEDIA_ROOT=folder.name))
        self.folder = Path(folder.name)

    def test_the_late_tickets_were_already_warned_about(self):
        self.seed("--showcase-only")
        late, before = Ticket.objects.overdue(), Notification.objects.filter(kind="SLA")
        texts = list(before.values_list("text", flat=True))
        self.assertEqual(len(texts), 2 * len(late))             # the Manager and the Admin
        for ticket in late:
            self.assertEqual(sum(ticket.number in text and "ate since" in text for text in texts), 2)
        check_deadlines()
        self.assertFalse(Notification.objects.filter(kind="SLA", text__contains="late").exclude(text__in=texts).exists())

    def test_a_ticket_was_last_updated_by_the_latest_line_of_its_history(self):
        self.seed("--showcase-only")
        for ticket in Ticket.objects.annotate(latest=Max("Worknotes__created_at")):
            self.assertEqual(ticket.updated_at, ticket.latest, ticket)

    def test_some_tickets_carry_files_and_a_reset_leaves_none_behind(self):
        for args in (["--showcase-only"], ["--reset", "--showcase-only"]):
            self.seed(*args)
            files = Attachment.objects.all()
            self.assertEqual({(f.name, refusal(ContentFile(f.file.read(), f.name))) for f in files},
                             {("outlook-folders.png", ""), ("upload-error.png", ""), ("journal-upload.txt", "")})
            self.assertEqual({f.uploaded_by for f in files}, {f.ticket.created_by for f in files})
            self.assertEqual(sum(path.is_file() for path in self.folder.rglob("*")), 3)

    def test_every_case_is_present(self):
        self.seed("--showcase-only")
        tickets = list(Ticket.objects.all())
        self.assertEqual(len(tickets), self.SHOWCASE)
        self.assertEqual({t.priority for t in tickets if t.priority}, {"P1", "P2", "P3", "P4"})
        self.assertEqual({t.status for t in tickets},
                         {"Pending", "Assigned", "Scoping", "In Progress", "Completed", "Cancelled", "Rejected"})
        self.assertTrue({"pending", "breached", "met", "missed"} <= {t.response_sla_state for t in tickets})
        self.assertTrue({"remaining", "critical", "breached", "met", "missed", "suspended", "no_sla"}
                        <= {t.sla_state for t in tickets})
        used = {t.sla_policy.name for t in tickets if t.sla_policy}
        self.assertEqual(used, set(SlaPolicy.objects.filter(is_active=True).values_list("name", flat=True)))
        self.assertTrue(SlaPolicy.objects.filter(is_active=False).exists())
        self.assertTrue(Ticket.objects.filter(source="Email").exists())
        self.assertTrue(Ticket.objects.exclude(csat_rating=None).exists())

    def test_reset_rebuilds_and_drops_non_demo_users(self):
        self.seed("--showcase-only")
        User.objects.create_user("Real", "Person", "someone@gmail.com", PASSWORD)
        self.seed("--reset", "--showcase-only")
        self.assertEqual(Ticket.objects.count(), self.SHOWCASE)
        self.assertFalse(User.objects.exclude(email__endswith="@vatsfinancial.com").exists())
        self.assertEqual(SlaPolicy.objects.count(), 7)
        last = Ticket.objects.order_by("number").last()
        raised = Ticket.objects.create(title="Raised in the demo", problem_descp="-", created_by=last.created_by,
                                       category=last.category, subcategory=last.subcategory)
        self.assertEqual(raised.number, f"TKT{self.SHOWCASE + 1:06d}")      # follows on, however often it was reset

    def test_what_it_prints_works_in_a_plain_windows_window(self):
        said = self.seed("--showcase-only") + self.seed("--reset", "--showcase-only")
        self.assertEqual(said, said.encode("ascii", "ignore").decode())

    def test_the_year_of_history_is_possible_and_tells_its_story(self):
        self.seed()
        now, tickets = timezone.now(), list(Ticket.objects.order_by("number"))
        self.assertGreater(len(tickets), 2000)
        raised = [t.created_at for t in tickets]
        self.assertEqual(raised, sorted(raised))                      # numbers rise with time
        self.assertEqual(len({t.number for t in tickets}), len(tickets))
        for ticket in tickets:
            moments = [m for m in (ticket.created_at, ticket.assigned_at, ticket.first_response_at, ticket.resolved_at) if m]
            self.assertEqual(moments, sorted(moments), ticket.number)
            self.assertLessEqual(max(moments), now)
        recent, before = (Ticket.objects.filter(resolved_at__gte=now - timedelta(days=a), resolved_at__lt=now - timedelta(days=b)).figures()
                          for a, b in ((91, 0), (182, 91)))
        self.assertLess(recent["on_time_pct"], 90)                    # the laptop refresh
        self.assertGreater(before["on_time_pct"], 90)
        self.assertTrue(10 < Ticket.objects.open().count() < 60)

    def test_the_sign_in_list_names_every_demo_user(self):
        self.seed("--showcase-only")
        listed = (settings.BASE_DIR / "ID_passwords.txt").read_text(encoding="utf-8")
        for user in User.objects.all():
            self.assertIn(f"{user.role}\t{user.email}", listed)
            self.assertTrue(user.check_password(listed.split("Password for everyone: ")[1].split()[0]))
