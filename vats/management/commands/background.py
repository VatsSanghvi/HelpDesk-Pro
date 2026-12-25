"""
The work that has to go on when nobody has the site open. Keep it running
beside the site, on the same server:

    python manage.py background              # a round every minute
    python manage.py background --every 0    # one round, for a scheduler

Each round warns the IT team about deadlines (vats/deadlines.py) and, when .env
names a support mailbox, turns new emails into tickets (vats/inbound.py).
"""
from contextlib import closing

from django.conf import settings

from vats.deadlines import check_deadlines
from vats.mailbox import Mailbox
from vats.management.rounds import RoundsCommand
from vats.models import BackgroundRun


class Command(RoundsCommand):
    help = 'Warn about deadlines and read the support mailbox, every minute until it is stopped.'
    every = 60

    def handle(self, *args, **options):
        with closing(Mailbox(self.stdout.write)) as mailbox:
            jobs, watching = [self.warn], 'the deadlines'
            if mailbox.is_set_up():
                jobs.append(mailbox.check)
                watching += f' and {settings.SUPPORT_IMAP_USER}'
            if options['every'] > 0:
                self.stdout.write(f'Watching {watching}. Press Ctrl+C to stop.')
            self.rounds(options['every'], *jobs)

    def warn(self):
        people = check_deadlines()
        BackgroundRun.note()
        if people:
            self.stdout.write(f'Deadline warnings sent to {people} {"person" if people == 1 else "people"}.')
