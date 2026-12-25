"""
Reading the support mailbox. What each email becomes is decided in
vats/inbound.py; here it is fetched, and marked read once it is safely in.
"""
import imaplib
import logging
import ssl

from django.conf import settings

from .inbound import process_message

log = logging.getLogger(__name__)
TIME_LIMIT = 30     # seconds to wait for the mail server


class Mailbox:
    """
    One connection that stays open between checks, so checking often does not
    mean signing in often. After an error the next check makes a new one.
    """

    def __init__(self, say):
        self.say = say
        self.connection = None
        self.broken = set()         # emails that failed, so the log says it once

    @staticmethod
    def is_set_up():
        return bool(settings.SUPPORT_IMAP_USER and settings.SUPPORT_IMAP_PASSWORD)

    def check(self):
        """Every unread email becomes a ticket, a note or a held email."""
        try:
            if not self.connection:
                self._connect()
            self.connection.select('INBOX')         # every time, or it does not show what came in since
            _, found = self.connection.uid('search', None, 'UNSEEN')
            for number in found[0].split():
                self._take_in(number)
        except (imaplib.IMAP4.error, OSError) as error:
            self.close()
            raise ConnectionError(f'The mailbox could not be read: {error}') from error

    def _connect(self):
        # The default context checks that this is the real mail server before the password goes out.
        self.connection = imaplib.IMAP4_SSL(
            settings.SUPPORT_IMAP_HOST, ssl_context=ssl.create_default_context(), timeout=TIME_LIMIT)
        self.connection.login(settings.SUPPORT_IMAP_USER, settings.SUPPORT_IMAP_PASSWORD)
        self.say(f'Connected to {settings.SUPPORT_IMAP_USER}.')

    def _take_in(self, number):
        # PEEK leaves it unread. An email that fails stays that way: it is tried
        # again at every check, and anyone who opens the mailbox can see it.
        _, parts = self.connection.uid('fetch', number, '(BODY.PEEK[])')
        raw = next((part[1] for part in parts if isinstance(part, tuple)), None)
        if raw is None:             # deleted since the search
            return
        try:
            outcome, thing = process_message(raw)
        except Exception:           # noqa: BLE001 - one bad email must not keep the others waiting
            if number not in self.broken:
                self.broken.add(number)
                log.exception('An email could not be handled. It stays unread in the mailbox.')
            return
        self.connection.uid('store', number, '+FLAGS', '(\\Seen)')
        self.say(f'Email {outcome}: {thing or "nothing to do"}')

    def close(self):
        connection, self.connection = self.connection, None
        try:
            if connection:
                connection.logout()
        except (imaplib.IMAP4.error, OSError):      # it was already gone
            pass
