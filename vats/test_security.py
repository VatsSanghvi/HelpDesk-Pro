"""
Regression tests for the security audit of December 2026.

Each class is one finding of the audit: the attack it describes must now be
refused, and the legitimate use of the same route must still work.

Run with:  python manage.py test
"""
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from registration.models import User
from vats.inbound import process_message
from vats.models import Category, Subcategory, Ticket, Worknote
from vats.tests import raw_email

PASSWORD = "Sup3r-secret-pass"


def make_user(email, role):
    user = User.objects.create_user("Test", role, email, PASSWORD)
    user.role = role
    user.save()
    return user


class SecurityFixture(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(name="Hardware")
        cls.subcategory = Subcategory.objects.create(category=cls.category, name="Laptop")
        cls.admin = make_user("admin@example.com", "Admin")
        cls.manager = make_user("manager@example.com", "Manager")
        cls.other_manager = make_user("other.manager@example.com", "Manager")
        cls.viewer = make_user("viewer@example.com", "Viewer")
        cls.other_viewer = make_user("other.viewer@example.com", "Viewer")

    def setUp(self):
        cache.clear()
        self.ticket = Ticket.objects.create(
            title="Laptop is dead", problem_descp="It will not start.", created_by=self.viewer,
            status="Assigned", priority="High", assigned_to=self.manager,
            category=self.category, subcategory=self.subcategory,
        )

    def as_user(self, user):
        client = Client()
        client.force_login(user)
        return client

    def reload(self):
        self.ticket.refresh_from_db()
        return self.ticket


class ApiWorkflowTests(SecurityFixture):
    """Finding 1: the REST API cannot change, delete or fake ticket data."""

    def url(self):
        return f"/api/v1/tickets/{self.ticket.id}/"

    def test_viewer_cannot_patch_status(self):
        response = self.as_user(self.viewer).patch(
            self.url(), {"status": "Completed", "priority": "Low"}, content_type="application/json")
        self.assertIn(response.status_code, (403, 405))
        self.assertEqual(self.reload().status, "Assigned")
        self.assertEqual(self.ticket.priority, "High")

    def test_viewer_cannot_delete(self):
        response = self.as_user(self.viewer).delete(self.url())
        self.assertIn(response.status_code, (403, 405))
        self.assertTrue(Ticket.objects.filter(id=self.ticket.id).exists())

    def test_manager_cannot_set_csat(self):
        response = self.as_user(self.manager).patch(
            self.url(), {"csat_rating": 5}, content_type="application/json")
        self.assertIn(response.status_code, (403, 405))
        self.assertIsNone(self.reload().csat_rating)

    def test_manager_cannot_create(self):
        response = self.as_user(self.manager).post("/api/v1/tickets/", {
            "title": "t", "problem_descp": "p", "category": self.category.id, "subcategory": self.subcategory.id,
        }, content_type="application/json")
        self.assertEqual(response.status_code, 403)

    def test_viewer_create_ignores_workflow_fields(self):
        response = self.as_user(self.viewer).post("/api/v1/tickets/", {
            "title": "New one", "problem_descp": "Help", "category": self.category.id,
            "subcategory": self.subcategory.id, "priority": "High", "status": "Completed",
            "csat_rating": 5, "assigned_to": self.manager.id,
        }, content_type="application/json")
        self.assertEqual(response.status_code, 201)
        ticket = Ticket.objects.get(id=response.json()["id"])
        self.assertEqual(ticket.status, "Pending")
        self.assertIsNone(ticket.priority)
        self.assertIsNone(ticket.csat_rating)
        self.assertIsNone(ticket.assigned_to)
        self.assertEqual(ticket.created_by, self.viewer)

    def test_reading_still_works_in_scope(self):
        self.assertEqual(self.as_user(self.viewer).get(self.url()).status_code, 200)
        self.assertEqual(self.as_user(self.other_viewer).get(self.url()).status_code, 404)


class CommentAccessTests(SecurityFixture):
    """Finding 2: only people on a ticket can comment on it."""

    def comment(self, user, text):
        return self.as_user(user).post(reverse("ticket_detail", args=[self.ticket.id]), {"work_note": text})

    def test_outsider_cannot_comment(self):
        self.comment(self.other_viewer, "injected")
        self.comment(self.other_manager, "injected")
        self.assertFalse(Worknote.objects.filter(comment="injected").exists())

    def test_people_on_the_ticket_can_comment(self):
        for user in (self.viewer, self.manager, self.admin):
            self.comment(user, f"note by {user.email}")
        self.assertEqual(Worknote.objects.filter(ticket=self.ticket, type="Comment").count(), 3)


class CancelAccessTests(SecurityFixture):
    """Finding 3: a Viewer can cancel only a ticket they raised."""

    def cancel(self, user):
        return self.as_user(user).post(reverse("ticket_cancel", args=[self.ticket.id]))

    def test_other_viewer_cannot_cancel(self):
        self.cancel(self.other_viewer)
        self.assertEqual(self.reload().status, "Assigned")

    def test_unassigned_manager_cannot_cancel(self):
        self.cancel(self.other_manager)
        self.assertEqual(self.reload().status, "Assigned")

    def test_requester_can_cancel(self):
        self.cancel(self.viewer)
        self.assertEqual(self.reload().status, "Cancelled")

    def test_cancel_needs_post(self):
        self.as_user(self.viewer).get(reverse("ticket_cancel", args=[self.ticket.id]))
        self.assertEqual(self.reload().status, "Assigned")


class StatusChangeTests(SecurityFixture):
    """Finding 4: only the assigned Manager moves a ticket, one step at a time."""

    def move(self, user, step):
        return self.as_user(user).post(reverse(step, args=[self.ticket.id]))

    def test_unassigned_manager_cannot_move(self):
        for step in ("ticket_scoping", "ticket_inprogress", "ticket_completed"):
            self.move(self.other_manager, step)
        self.assertEqual(self.reload().status, "Assigned")

    def test_cannot_skip_steps(self):
        self.move(self.manager, "ticket_completed")
        self.assertEqual(self.reload().status, "Assigned")

    def test_assigned_manager_moves_through_the_workflow(self):
        for step, status in (("ticket_scoping", "Scoping"), ("ticket_inprogress", "In Progress"),
                             ("ticket_completed", "Completed")):
            self.move(self.manager, step)
            self.assertEqual(self.reload().status, status)

    def test_status_change_needs_post(self):
        self.as_user(self.manager).get(reverse("ticket_scoping", args=[self.ticket.id]))
        self.assertEqual(self.reload().status, "Assigned")


class SpoofedEmailTests(SecurityFixture):
    """Finding 5: a forged From address cannot act as a user."""

    def test_spoofed_admin_reply_is_held(self):
        raw = raw_email("Admin <admin@example.com>", f"Re: [{self.ticket.number}] x", "spoofed note", verified=False)
        outcome, held = process_message(raw)
        self.assertEqual(outcome, "held")
        self.assertIn("could not be verified", held.reason)
        self.assertFalse(Worknote.objects.filter(comment="spoofed note").exists())

    def test_spoofed_new_ticket_is_held(self):
        outcome, _ = process_message(raw_email("viewer@example.com", "Need help", "Hello.", verified=False))
        self.assertEqual(outcome, "held")
        self.assertEqual(Ticket.objects.filter(source="Email").count(), 0)

    def test_forged_results_header_lower_down_is_ignored(self):
        # A sender can add their own Authentication-Results; only the top one,
        # from our provider, counts. Here the provider's says the check failed.
        forged = raw_email("viewer@example.com", "Need help", "Hello.", verified=False,
                           Authentication_Results="mx.google.com; dmarc=pass header.from=example.com")
        raw = b"Authentication-Results: mx.google.com; dkim=fail; dmarc=fail header.from=example.com\n" + forged
        self.assertEqual(process_message(raw)[0], "held")

    def test_pass_for_another_domain_is_not_enough(self):
        raw = raw_email("attacker@evil.test", "Need help", "Hello.")
        raw = raw.replace(b"From: attacker@evil.test", b"From: viewer@example.com", 1)
        self.assertEqual(process_message(raw)[0], "held")

    def test_header_from_another_provider_is_ignored(self):
        raw = raw_email("viewer@example.com", "Need help", "Hello.", verified=False,
                        Authentication_Results="attacker.example; dmarc=pass header.from=example.com")
        self.assertEqual(process_message(raw)[0], "held")

    def test_verified_sender_still_raises_ticket(self):
        self.assertEqual(process_message(raw_email("viewer@example.com", "Need help", "Hello."))[0], "ticket")

    @override_settings(SUPPORT_REQUIRE_SENDER_AUTH=False)
    def test_check_can_be_turned_off_for_local_testing(self):
        self.assertEqual(process_message(raw_email("viewer@example.com", "Need help", "Hi.", verified=False))[0], "ticket")


class ProfileEditTests(SecurityFixture):
    """Finding 6: a user can edit only their own name, or an Admin anyone's."""

    def test_viewer_cannot_rename_admin(self):
        self.as_user(self.viewer).post(reverse("profile_update", args=[self.admin.id]),
                                       {"first_name": "Hacked", "last_name": "X"})
        self.admin.refresh_from_db()
        self.assertNotEqual(self.admin.first_name, "Hacked")

    def test_user_can_rename_self_and_admin_anyone(self):
        self.as_user(self.viewer).post(reverse("profile_update", args=[self.viewer.id]),
                                       {"first_name": "Jim", "last_name": "W"})
        self.as_user(self.admin).post(reverse("user_update", args=[self.manager.id]),
                                      {"first_name": "Sara", "last_name": "C"})
        self.viewer.refresh_from_db()
        self.manager.refresh_from_db()
        self.assertEqual(self.viewer.first_name, "Jim")
        self.assertEqual(self.manager.first_name, "Sara")


class GetLinkCsrfTests(SecurityFixture):
    """Finding 7: nothing is changed or deleted by a plain GET link."""

    def test_admin_actions_refuse_get(self):
        admin = self.as_user(self.admin)
        pending = Ticket.objects.create(title="P", problem_descp="p", created_by=self.viewer, status="Pending")
        checks = [
            ("ticket_reject", pending.id), ("ticket_delete", self.ticket.id),
            ("category_delete", self.category.id), ("subcategory_delete", self.subcategory.id),
        ]
        for name, pk in checks:
            self.assertEqual(admin.get(reverse(name, args=[pk])).status_code, 405, name)
        pending.refresh_from_db()
        self.assertEqual(pending.status, "Pending")
        self.assertTrue(Ticket.objects.filter(id=self.ticket.id).exists())
        self.assertTrue(Category.objects.filter(id=self.category.id).exists())

    def test_post_without_csrf_token_is_refused(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(reverse("ticket_delete", args=[self.ticket.id])).status_code, 403)
        self.assertTrue(Ticket.objects.filter(id=self.ticket.id).exists())

    def test_buttons_are_forms_with_a_token(self):
        page = self.as_user(self.manager).get(reverse("ticket_detail", args=[self.ticket.id])).content.decode()
        self.assertIn(f'action="{reverse("ticket_scoping", args=[self.ticket.id])}"', page)
        self.assertIn("csrfmiddlewaretoken", page)
        self.assertNotIn(f'href="{reverse("ticket_scoping", args=[self.ticket.id])}"', page)


class SignedOutTests(SecurityFixture):
    """Finding 8: a signed-out visitor is sent to sign in, never to an error page."""

    def test_role_pages_redirect_to_login(self):
        client = Client()
        for url in (reverse("user_detail", args=[self.admin.id]), reverse("user_create"),
                    reverse("category_list"), reverse("ajax_load_subcategories")):
            response = client.get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertIn(reverse("login"), response["Location"])


@override_settings(LOGIN_MAX_ATTEMPTS=3)
class LoginThrottleTests(SecurityFixture):
    """Finding 10: repeated failed sign-ins are refused for a while."""

    def login(self, password):
        return Client().post(reverse("login"), {"username": "viewer@example.com", "password": password})

    def test_locks_after_too_many_failures(self):
        for _ in range(3):
            self.assertEqual(self.login("wrong").status_code, 200)
        response = self.login(PASSWORD)
        self.assertEqual(response.status_code, 429)
        self.assertContains(response, "Too many attempts", status_code=429)

    def test_correct_password_still_works_before_the_limit(self):
        self.login("wrong")
        self.assertEqual(self.login(PASSWORD).status_code, 302)

    def test_password_reset_is_limited(self):
        for _ in range(3):
            Client().post(reverse("password_reset"), {"email": "viewer@example.com"})
        response = Client().post(reverse("password_reset"), {"email": "viewer@example.com"})
        self.assertEqual(response.status_code, 429)


@override_settings(POWERBI_API_KEY="k" * 40)
class PowerBiKeyTests(SecurityFixture):
    """Finding 10: the Power BI feed takes its key from a header too."""

    def test_header_key(self):
        response = Client().get("/api/v1/powerbi/tickets/", HTTP_X_API_KEY="k" * 40)
        self.assertEqual(response.status_code, 200)

    def test_query_key_still_works(self):
        self.assertEqual(Client().get("/api/v1/powerbi/tickets/", {"key": "k" * 40}).status_code, 200)

    def test_wrong_key(self):
        self.assertEqual(Client().get("/api/v1/powerbi/tickets/", HTTP_X_API_KEY="nope").status_code, 403)
