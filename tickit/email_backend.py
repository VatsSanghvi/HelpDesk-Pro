"""
The way out for every email the site sends, ticket news and password links alike.

The people in the demo data work for a made-up company, so nothing is ever sent
to their addresses: somebody else could own that domain. For a demo,
EMAIL_ALL_TO brings every email to one inbox you can open instead.
"""
from django.conf import settings
from django.core.mail.backends import smtp

DEMO_DOMAIN = '@vatsfinancial.com'      # the company made by `python manage.py seed_data`


def _real(addresses):
    return [address for address in addresses if not address.lower().endswith(DEMO_DOMAIN)]


def _readdressed(mail):
    """`mail`, going to whoever may really get it. Without anybody left it is not sent."""
    if settings.EMAIL_ALL_TO:
        mail.subject = f'{mail.subject} (for {", ".join(mail.recipients())})'
        mail.to, mail.cc, mail.bcc = [settings.EMAIL_ALL_TO], [], []
    else:
        mail.to, mail.cc, mail.bcc = _real(mail.to), _real(mail.cc), _real(mail.bcc)
    return mail


class EmailBackend(smtp.EmailBackend):

    def send_messages(self, email_messages):
        mails = [mail for mail in map(_readdressed, email_messages) if mail.recipients()]
        return super().send_messages(mails) if mails else 0
