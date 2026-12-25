"""
Who an email really goes to. The people in the demo data work for a made-up
company, so nothing may ever be sent to their addresses.

Run with:  python manage.py test
"""
from unittest import mock

from django.core.mail import EmailMessage
from django.test import SimpleTestCase, override_settings

from tickit import settings as site
from tickit.email_backend import DEMO_DOMAIN, EmailBackend

DOMAIN = DEMO_DOMAIN.removeprefix('@')


class OutgoingEmailTests(SimpleTestCase):

    def deliver(self, *people):
        """Send one email to each of `people`. Returns the (address, subject) pairs that reach the mail server."""
        reached = []
        with mock.patch('django.core.mail.backends.smtp.EmailBackend.send_messages',
                        side_effect=lambda mails: reached.extend(mails) or len(mails)):
            EmailBackend(host='mail.invalid').send_messages(
                [EmailMessage('[TKT000001] New ticket', 'Hello', to=[person]) for person in people])
        return [(mail.to, mail.cc, mail.bcc, mail.subject) for mail in reached]

    def test_people_in_the_demo_data_get_no_real_email(self):
        self.assertEqual(self.deliver(f'sarah.chen@{DOMAIN}', f'James.Wilson@{DOMAIN.upper()}'), [])

    def test_everyone_else_does(self):
        self.assertEqual(self.deliver(f'sarah.chen@{DOMAIN}', 'jo@company.com', f'jo@not{DOMAIN}'),
                         [(['jo@company.com'], [], [], '[TKT000001] New ticket'),
                          ([f'jo@not{DOMAIN}'], [], [], '[TKT000001] New ticket')])

    @override_settings(EMAIL_ALL_TO='me@example.com')
    def test_one_inbox_can_get_them_all_for_a_demo(self):
        self.assertEqual(self.deliver(f'sarah.chen@{DOMAIN}', 'jo@company.com'),
                         [(['me@example.com'], [], [], f'[TKT000001] New ticket (for sarah.chen@{DOMAIN})'),
                          (['me@example.com'], [], [], '[TKT000001] New ticket (for jo@company.com)')])

    def test_the_site_sends_through_it(self):
        # Asked of the file itself: while tests run, Django swaps in a mailbox of its own.
        self.assertEqual(site.EMAIL_BACKEND, f'{EmailBackend.__module__}.{EmailBackend.__name__}')
