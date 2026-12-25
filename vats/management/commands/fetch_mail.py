"""
Read the support mailbox: unread emails become tickets, notes or held emails.

    python manage.py fetch_mail              # once
    python manage.py fetch_mail --every 5    # again every 5 seconds

`python manage.py background` does this too, and also warns about deadlines.
Needs SUPPORT_IMAP_USER and SUPPORT_IMAP_PASSWORD in .env (for Gmail: turn on
IMAP and use a Google App Password).
"""
from contextlib import closing

from django.core.management.base import CommandError

from vats.mailbox import Mailbox
from vats.management.rounds import RoundsCommand


class Command(RoundsCommand):
    help = 'Read the support mailbox: unread emails become tickets, notes or held emails.'

    def handle(self, *args, **options):
        if not Mailbox.is_set_up():
            raise CommandError('Set SUPPORT_IMAP_USER and SUPPORT_IMAP_PASSWORD in .env first.')
        with closing(Mailbox(self.stdout.write)) as mailbox:
            self.rounds(options['every'], mailbox.check)
