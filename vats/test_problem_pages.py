"""
What people see when something goes wrong: what happened in plain words, and
a way on. Without these pages a live site shows the framework's bare text.
"""
import logging
import os
import subprocess
import sys
from unittest import mock

from django.conf import settings
from django.template.loader import render_to_string
from django.test import Client, RequestFactory, TestCase
from django.views.defaults import server_error

from registration.models import User
from vats.company import company, forget

PASSWORD = "Sup3r-secret-pass"


class ProblemPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.viewer = User.objects.create_user("Vera", "Viewer", "viewer@example.com", PASSWORD)

    def setUp(self):
        self.addCleanup(forget)
        self.client.force_login(self.viewer)
        for name in ("django.request", "django.security.csrf"):       # what the server's log would say
            logger = logging.getLogger(name)
            self.addCleanup(logger.setLevel, logger.level)
            logger.setLevel(logging.CRITICAL)

    def assertWayOn(self, response, status, *words):
        page = response.content.decode()
        self.assertEqual(response.status_code, status)
        for text in (*words, 'href="/"', "Open the dashboard"):
            self.assertIn(text, page)

    def test_a_page_that_is_not_there_or_not_for_you(self):
        here = company()
        here.name = "Northern Lights"
        here.save()
        for address in ("/ticket_detail/99999", "/no-such-page"):
            response = self.client.get(address)
            self.assertWayOn(response, 404, "Page not found", "Northern Lights")
            self.assertNotIn(address, response.content.decode())

    def test_a_form_that_was_open_while_someone_signed_in(self):
        response = Client(enforce_csrf_checks=True).post("/login/", {"username": "a@example.com", "password": "x"})
        self.assertWayOn(response, 403, "This page is out of date", "reload")
        self.assertNotIn("CSRF", response.content.decode())

    def test_a_mistake_in_the_program(self):
        client = Client(raise_request_exception=False)
        client.force_login(self.viewer)
        with mock.patch("vats.views.role_scoped_tickets", side_effect=RuntimeError("secret detail")):
            response = client.get("/ticket_list/")
        self.assertWayOn(response, 500, "Something went wrong")
        self.assertNotIn("secret detail", response.content.decode())

    def test_the_page_for_a_mistake_needs_nothing_that_can_fail(self):
        with self.assertNumQueries(0):
            self.assertEqual(server_error(RequestFactory().get("/")).status_code, 500)
        self.assertIn("/static/css/main.css", render_to_string("500.html"))

    def test_a_live_site_writes_a_mistake_down(self):
        code = "import django, logging; django.setup(); logging.getLogger('django.request').error('Internal Server Error: /x')"
        env = {**os.environ, "DJANGO_SETTINGS_MODULE": "tickit.settings", "SECRET_KEY": "s" * 50, "POWERBI_API_KEY": "", "DEBUG": "False"}
        said = subprocess.run([sys.executable, "-c", code], cwd=settings.BASE_DIR, env=env, capture_output=True, text=True)
        self.assertRegex(said.stderr, r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ERROR Internal Server Error: /x\s*$")
