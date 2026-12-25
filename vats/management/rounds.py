"""A command that does its work once, or in rounds until somebody stops it."""
import logging
import sys
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from vats.company import forget

log = logging.getLogger(__name__)


class RoundsCommand(BaseCommand):

    every = 0       # seconds to wait between two rounds, unless --every says otherwise

    def add_arguments(self, parser):
        parser.add_argument('--every', type=int, default=self.every, metavar='SECONDS',
                            help=f'Seconds to wait between two rounds. 0 does one round. Default: {self.every}.')

    def rounds(self, seconds, *jobs):
        """Do each job, wait, and start again. One that fails is reported and tried again in the next round."""
        # A Windows console cannot print every character an email subject can
        # hold (emoji, for one). Never let printing a line stop the program.
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.reconfigure(errors='replace')
            except (AttributeError, ValueError):
                pass
        try:
            while True:
                close_old_connections()     # the database may have been restarted since
                forget()                    # and an Admin may have changed the settings
                all_done = all([self._do(job) for job in jobs])
                if seconds <= 0:
                    break
                time.sleep(seconds)
        except KeyboardInterrupt:
            self.stdout.write('Stopped.')
            return
        if not all_done:
            raise CommandError('Not everything could be done. The reason is above.')

    def _do(self, job):
        try:
            job()
            return True
        except ConnectionError as error:    # expected now and then
            self.stderr.write(f'{time.strftime("%H:%M:%S")} {error}')
        except Exception:                   # noqa: BLE001 - the other jobs, and the next round, must go on
            log.exception('Something went wrong. It is tried again in the next round.')
        return False
