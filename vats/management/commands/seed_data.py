"""
Demo data for a fictional company, Vats Financial Services (VFS). Nothing
here is real: every person, email address and ticket is made up.

    python manage.py seed_data            # first run: builds everything
    python manage.py seed_data --reset    # before a demo: rebuild the tickets dated from now
    python manage.py seed_data --reset --showcase-only    # just the 30 hand-written tickets

Builds:
  - 5 categories with subcategories, 1 Admin, 5 Managers, 17 Viewers
  - 5 business areas (customers), 5 products, 3 services and 7 SLA policies
    (one switched off)
  - 30 showcase tickets, each written to show one case: untriaged, rejected,
    cancelled, waiting on a response (on time, nearly due, breached),
    being worked (on time, nearly due, breached, responded late),
    and completed (on time, resolved late, responded late, both late),
    across P1 to P4, with ratings, a transfer, files and two emailed tickets
  - about 2,500 more covering the last year (_demo_history.py), so the
    reports and the Power BI pages have a trend to show
  - The audit trail, notifications and an email inbox to match

Ticket dates are relative to the moment the command runs, so the SLA clocks
read the same way whenever it is run. Data ages: run with --reset shortly
before showing the app.
"""
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.contrib.auth.hashers import make_password
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.core.management.color import no_style
from django.db import connection, transaction
from django.utils import timezone

from registration.models import User
from tickit.email_backend import DEMO_DOMAIN
from vats.company import company
from vats.deadlines import Alert
from vats.models import (
    Attachment, Category, Customer, InboundEmail, Notification, Product, Service, SlaPolicy,
    Subcategory, Ticket, Worknote,
)
from vats.sla import policy_for, ticket_keys
from vats.worktime import add_working_hours, counted_seconds, deadline, working_seconds

from ._demo_history import history


# Response and resolution hours for P1..P4, in that order.
POLICIES = (
    # name, conditions, ((P1 resp, res), (P2 ...), (P3 ...), (P4 ...)), active
    ('Standard', {}, ((1, 6), (2, 12), (4, 24), (8, 48)), True),
    ('Wealth Management', {'customer': 'Wealth Management'}, ((0.5, 4), (1, 8), (2, 16), (4, 36)), True),
    ('Wealth Management on Bloomberg', {'customer': 'Wealth Management', 'product': 'Bloomberg Terminal'},
     ((0.25, 2), (0.5, 4), (1, 8), (2, 24)), True),
    ('Trading floor', {'service': 'Trading Floor Support'}, ((0.25, 2), (0.5, 6), (1, 12), (4, 24)), True),
    ('SAP Finance month-end', {'product': 'SAP Finance'}, ((0.5, 4), (1, 8), (2, 12), (4, 24)), True),
    ('VIP: David Nguyen (CFO)', {'contact': 'david.nguyen@vatsfinancial.com'}, ((0.25, 2), (0.25, 4), (0.5, 8), (1, 12)), True),
    ('Retail Banking weekend cover', {'customer': 'Retail Banking'}, ((2, 8), (4, 16), (8, 32), (12, 72)), False),
)

# The people. Everyone signs in with PASSWORD; ID_passwords.txt lists them.
PASSWORD = 'VFS@2026Secure'
ADMIN = ('Alex', 'Thompson')                                    # admin@vatsfinancial.com
MANAGERS = (('Sarah', 'Chen'), ('Michael', 'Ross'), ('Priya', 'Nair'), ('Liam', 'Murphy'), ('Aisha', 'Khan'))
VIEWERS = {
    'Wealth Management': (('James', 'Wilson'), ('Emily', 'Zhang'), ('Daniel', 'Okafor'), ('Sofia', 'Rossi')),
    'Retail Banking': (('Robert', 'Patel'), ('Jessica', 'Kim'), ('Olivia', 'Grant'), ('Marcus', 'Bell'), ('Hannah', 'Clarke')),
    'Executive Office': (('David', 'Nguyen'), ('Claire', 'Dubois')),
    'Operations': (('Nina', 'Kowalski'), ('Omar', 'Farouk'), ('Lucas', 'Martin')),
    'Finance': (('Grace', 'Liu'), ('Noah', 'Tremblay'), ('Fatima', 'Siddiqui')),
}
SHOWCASE_VIEWERS = ('James', 'Emily', 'Robert', 'Jessica', 'David')

PRODUCTS = ('Bloomberg Terminal', 'Salesforce CRM', 'SAP Finance', 'Microsoft 365', 'Dealer Board')
SERVICES = ('Trading Floor Support', 'Standard IT Support', 'Access Management')

# Viewers by index, from SHOWCASE_VIEWERS: 0 James and 1 Emily (Wealth
# Management), 2 Robert and 3 Jessica (Retail Banking), 4 David (Executive
# Office, VIP policy).
# Managers by index: 0 Sarah Chen, 1 Michael Ross, 2 Priya Nair.
#
# Timing is given as shares of the ticket's own SLA windows, so the outcome
# holds whichever policy applies:
#   resp  share of the response window used before the first response
#         (open tickets with no response yet: used so far)
#   res   share of the resolution window used: so far if open, in total if closed
#   days  how many days ago a closed ticket was raised
#
# `file` is something in demo_files/ that was sent along with the ticket, or
# with a note: (who, text, file).
FILES = Path(__file__).with_name('demo_files')
TICKETS = [
    # ── Untriaged ─────────────────────────────────────────────────────────
    dict(case='Untriaged, just raised', viewer=3, cat='Software & Applications', sub='Microsoft Office 365',
         product='Microsoft 365', status='Pending', age_min=25,
         title='Teams meetings drop after about 10 minutes',
         descp='Every Teams call I join drops after roughly ten minutes and I have to rejoin. It happens on the office network and at home. I have client calls all afternoon.'),
    dict(case='Untriaged, raised by email', viewer=2, cat='Network & Connectivity', sub='Email & Outlook',
         status='Pending', age_min=190, source='Email', file='outlook-folders.png',
         title='Shared mailbox retail-ops@ not showing in Outlook',
         descp='The Retail Operations shared mailbox disappeared from my Outlook folder list this morning. Colleagues can still see it. I need it to answer branch queries.'),
    dict(case='Untriaged for most of a day', viewer=1, cat='Data & Reporting', sub='Power BI & Reports',
         status='Pending', age_min=20 * 60,
         title='Access to the Q4 client revenue dashboard',
         descp='I need view access to the Q4 Client Revenue dashboard in Power BI for the quarterly review. My manager has approved it.'),

    # ── Closed without an SLA ─────────────────────────────────────────────
    dict(case='Rejected at triage (no SLA)', viewer=2, cat='Hardware', sub='Monitors & Peripherals',
         status='Rejected', days=4,
         title='Request for a 49-inch curved monitor',
         descp='I would like a 49-inch curved monitor to replace my two current screens.',
         notes=[('admin', 'Rejected: not covered by the standard equipment policy. Please raise it with Facilities as a purchase request.')]),
    dict(case='Cancelled by the requester (clock suspended)', viewer=0, manager=1, cat='Software & Applications',
         sub='Salesforce CRM', product='Salesforce CRM', priority='P3', status='Cancelled', days=3, resp=0.4, res=0.2,
         title='Salesforce report export fails with a timeout',
         descp='Exporting the Pipeline by Advisor report to Excel fails with a timeout error.',
         notes=[('mgr', 'Looking into the export limits on that report.'),
                ('viewer', 'It works from Chrome, so it was my old browser. Cancelling, thanks.')]),

    # ── Waiting on a first response ───────────────────────────────────────
    dict(case='Response clock running, on time', viewer=2, manager=2, cat='Network & Connectivity', sub='WiFi & LAN',
         service='Standard IT Support', priority='P3', status='Assigned', resp=0.3,
         title='WiFi drops in meeting room 4B',
         descp='Laptops lose the WiFi connection every few minutes in meeting room 4B on floor 4. Other rooms are fine.'),
    dict(case='Response nearly due', viewer=1, manager=1, cat='Hardware', sub='Trading Terminals',
         service='Trading Floor Support', priority='P2', status='Assigned', resp=0.85,
         title='Second trading screen flickering on desk W-14',
         descp='The right-hand screen on my trading desk flickers every few seconds. It makes the order book hard to read.'),
    dict(case='Response SLA breached', viewer=3, manager=0, cat='Security & Access', sub='Data Access Permissions',
         priority='P2', status='Assigned', resp=1.6,
         title='Access to the Retail Lending audit folder',
         descp='Internal audit starts tomorrow and I still cannot open the Retail Lending audit folder on the shared drive. Access was requested last week.'),
    dict(case='Low priority, plenty of time', viewer=2, manager=2, cat='Hardware', sub='Printers & Scanners',
         priority='P4', status='Assigned', resp=0.2,
         title='Floor 3 printer toner running low',
         descp='The floor 3 printer is warning that the black toner is low. Not urgent yet.'),
    dict(case='Raised by email, triaged', viewer=3, manager=1, cat='Network & Connectivity', sub='Email & Outlook',
         priority='P3', status='Assigned', resp=0.5, source='Email',
         title='Out-of-office reply not sending',
         descp='I set my automatic reply in Outlook but people who email me do not receive it.'),

    # ── Responded, being worked ───────────────────────────────────────────
    dict(case='VIP contact policy beats the product policy', viewer=4, manager=0, cat='Software & Applications',
         sub='SAP Finance', product='SAP Finance', priority='P2', status='Scoping', resp=0.4, res=0.15,
         title='Cannot approve invoices in SAP before the board meeting',
         descp='The approve button is greyed out on my invoice queue in SAP. Twelve invoices need sign-off before the board meeting.',
         notes=[('mgr', 'Checking your approval role in SAP. Looks like it expired with the quarter-end role refresh.')]),
    dict(case='Customer plus product policy, on time', viewer=0, manager=1, cat='Software & Applications',
         sub='Bloomberg Terminal', product='Bloomberg Terminal', priority='P2', status='In Progress', resp=0.6, res=0.35,
         title='Bloomberg Excel add-in not refreshing prices',
         descp='The Bloomberg add-in in Excel stopped refreshing live prices. My client valuation sheets show yesterday\'s close.',
         notes=[('mgr', 'Add-in was disabled by the last Office update. Re-registering it on your machine now.')]),
    dict(case='Service policy, resolution nearly due', viewer=2, manager=1, cat='Hardware', sub='Trading Terminals',
         product='Dealer Board', service='Trading Floor Support', priority='P2', status='In Progress', resp=0.5, res=0.88,
         title='Dealer board phone line dead on desk R-07',
         descp='The direct line on the dealer board at desk R-07 has no dial tone. Clients are calling the backup number.',
         notes=[('mgr', 'Line card fault confirmed. Replacement card is on its way from the vendor.')]),
    dict(case='Product policy, resolution SLA breached', viewer=3, manager=2, cat='Software & Applications',
         sub='SAP Finance', product='SAP Finance', priority='P3', status='In Progress', resp=0.7, res=1.25,
         file='upload-error.png', title='Month-end journal upload template rejected',
         descp='SAP rejects the month-end journal upload template with "Field BUKRS not allowed". The same file worked last month.',
         notes=[('viewer', 'Here is the log of the upload, in case it helps.', 'journal-upload.txt'),
                ('mgr', 'Template changed after the SAP patch. Waiting on the finance systems team for the new layout.')]),
    dict(case='Responded late, resolution on time', viewer=2, manager=0, cat='Data & Reporting', sub='Excel & Macros',
         priority='P4', status='In Progress', resp=1.8, res=0.3,
         title='Branch report macro runs very slowly',
         descp='The weekly branch performance macro now takes 40 minutes instead of 5.',
         notes=[('mgr', 'Sorry for the slow pickup. The macro recalculates the whole workbook on every row; rewriting that loop.')]),
    dict(case='P1 major incident, on time', viewer=1, manager=1, cat='Software & Applications', sub='Bloomberg Terminal',
         product='Bloomberg Terminal', priority='P1', status='In Progress', resp=0.5, res=0.5,
         title='Bloomberg terminals down for the whole Wealth desk',
         descp='No Bloomberg terminal on the Wealth Management floor can connect. Advisors cannot quote prices to clients.',
         notes=[('mgr', 'Major incident opened. Bloomberg confirms a B-Unit server fault; they are failing over.'),
                ('mgr', 'Half of the terminals are back. Watching the rest.')]),
    dict(case='VIP, responded late and resolution breached', viewer=4, manager=2, cat='Hardware', sub='Laptop & Desktop',
         priority='P3', status='Scoping', resp=1.3, res=1.1,
         title='Laptop dock not charging in the CFO office',
         descp='My laptop does not charge when docked in my office. It works with the travel charger.',
         notes=[('mgr', 'Dock firmware is out of date. Ordering a replacement dock in case the update does not fix it.')]),
    dict(case='Transferred between managers', viewer=3, manager=0, transfer_from=2, cat='Network & Connectivity',
         sub='VPN & Remote Access', service='Standard IT Support', priority='P3', status='In Progress', resp=0.3, res=0.4,
         title='VPN disconnects every 30 minutes at home',
         descp='When I work from home the VPN drops roughly every 30 minutes and I lose my session in the core banking app.',
         notes=[('mgr', 'Picking this up from Priya. Collecting the VPN client logs.'),
                ('it', 'Two other people at home had the same fault this week. If the logs show the old VPN client, we should update the whole department.')]),

    # ── Completed ─────────────────────────────────────────────────────────
    dict(case='On time, rated 5', viewer=0, manager=0, cat='Hardware', sub='Laptop & Desktop', priority='P2',
         status='Completed', days=2, resp=0.3, res=0.5, csat=5, feedback='Fixed before my client meeting. Thank you!',
         title='Laptop not turning on after Windows update',
         descp='My laptop stopped booting after last night\'s Windows update. The screen stays black.',
         notes=[('mgr', 'Rolled back the update from recovery mode. Laptop boots normally.')]),
    dict(case='On time, rated 5', viewer=2, manager=2, cat='Security & Access', sub='Password Reset',
         service='Access Management', priority='P3', status='Completed', days=3, resp=0.2, res=0.25, csat=5,
         title='Locked out of email and VPN after password change',
         descp='I changed my password yesterday and now email and VPN both reject it.',
         notes=[('mgr', 'Cleared the cached credentials and reset the password. Confirmed sign-in works.')]),
    dict(case='On time, rated 4', viewer=3, manager=0, cat='Security & Access', sub='MFA & Token Setup',
         service='Access Management', priority='P2', status='Completed', days=5, resp=0.5, res=0.6, csat=4,
         title='MFA app lost after phone replacement',
         descp='I replaced my phone and the authenticator app did not move across. I cannot sign in to anything.',
         notes=[('mgr', 'Identity verified by video call. MFA re-registered on the new phone.')]),
    dict(case='VIP, on time, rated 5', viewer=4, manager=1, cat='Software & Applications', sub='Microsoft Office 365',
         product='Microsoft 365', priority='P3', status='Completed', days=6, resp=0.3, res=0.4, csat=5,
         title='Outlook crashes when opening PDF attachments',
         descp='Outlook closes every time I open a PDF attachment.',
         notes=[('mgr', 'Corrupt PDF preview handler. Repaired Office and reset the default PDF app.')]),
    dict(case='On time, not rated', viewer=1, manager=2, cat='Data & Reporting', sub='SharePoint & OneDrive',
         priority='P4', status='Completed', days=8, resp=0.6, res=0.7,
         title='Project site access for the new advisory team',
         descp='Please give the four new advisors edit access to the Advisory Projects SharePoint site.',
         notes=[('mgr', 'Added the advisory team group with edit rights.')]),
    dict(case='P1 major incident, resolved on time', viewer=2, manager=1, cat='Hardware', sub='Trading Terminals',
         product='Dealer Board', service='Trading Floor Support', priority='P1', status='Completed', days=9,
         resp=0.4, res=0.6, csat=5,
         title='Dealer board outage on the Retail trading floor',
         descp='All dealer boards on the Retail trading floor lost their lines at market open.',
         notes=[('mgr', 'Carrier fault at the exchange gateway. Switched to the backup circuit.'),
                ('mgr', 'Primary circuit restored by the carrier. Monitoring for an hour before closing.')]),
    dict(case='Responded on time, resolved late', viewer=3, manager=2, cat='Software & Applications', sub='SAP Finance',
         product='SAP Finance', priority='P2', status='Completed', days=11, resp=0.5, res=1.4, csat=2,
         feedback='Took much longer than promised during month-end.',
         title='SAP cost centre report missing October postings',
         descp='The cost centre actuals report in SAP is missing every posting from October.',
         notes=[('mgr', 'Postings stuck in a failed background job. Waiting on the SAP basis team to rerun it.')]),
    dict(case='Responded on time, resolved late', viewer=0, manager=1, cat='Network & Connectivity', sub='Video Conferencing',
         service='Standard IT Support', priority='P3', status='Completed', days=13, resp=0.4, res=1.15, csat=3,
         title='Meeting room 6A camera not detected',
         descp='The room camera in 6A is not detected by Teams or Zoom.',
         notes=[('mgr', 'USB extender failed. Replacement part took longer to arrive than expected.')]),
    dict(case='Responded late, resolved on time', viewer=2, manager=2, cat='Hardware', sub='Mobile Devices',
         priority='P3', status='Completed', days=15, resp=1.5, res=0.5, csat=4,
         title='Company iPhone not receiving MFA text messages',
         descp='My company iPhone stopped receiving the MFA text messages this morning.',
         notes=[('mgr', 'Carrier had blocked short-code messages on the account. Unblocked.')]),
    dict(case='Responded late and resolved late, rated 1', viewer=1, manager=0, cat='Data & Reporting',
         sub='Database Access', priority='P2', status='Completed', days=18, resp=1.3, res=1.6, csat=1,
         feedback='No updates for a whole day, then fixed late.',
         title='Read access to the client holdings database',
         descp='I need read access to the client holdings database for the annual suitability review.',
         notes=[('mgr', 'Access needed sign-off from the data owner, who was away. Granted now.')]),
    dict(case='On time, rated 4', viewer=3, manager=0, cat='Data & Reporting', sub='Power BI & Reports',
         priority='P4', status='Completed', days=21, resp=0.5, res=0.3, csat=4,
         title='New KPI dashboard for branch performance',
         descp='Please build a dashboard showing weekly branch sales against target.',
         notes=[('mgr', 'Dashboard published and shared with the branch managers group.')]),
    dict(case='VIP, on time, rated 5', viewer=4, manager=1, cat='Hardware', sub='Monitors & Peripherals',
         priority='P4', status='Completed', days=24, resp=0.2, res=0.4, csat=5,
         title='Second monitor not detected after office move',
         descp='After moving offices my second monitor is not detected.',
         notes=[('mgr', 'Replaced the DisplayPort cable. Both screens working.')]),
]

HELD_EMAILS = [
    dict(sender='alex.morgan@example.net', name='Alex Morgan', status='Held', hours=2,
         subject='Cannot log in to the client portal',
         body='Hello, I am a client of VFS and cannot log in to the portal since yesterday.',
         reason='Sender is outside the company domain'),
    dict(sender='sam.lee@vatsfinancial.com', name='Sam Lee', status='Held', hours=5,
         subject='Printer on floor 2 jammed',
         body='The floor 2 printer has a paper jam that I cannot clear.',
         reason='Sender has no account'),
    dict(sender='offers@promo-mailer.example', name='Promo Mailer', status='Dismissed', hours=30,
         subject='Your monthly software deals',
         body='This month only: 20% off selected licences.',
         reason='Sender is outside the company domain'),
]


RECENT = timedelta(days=14)     # older news is not worth a notification or an inbox row


@contextmanager
def dates_as_given():
    """Let new rows keep the dates they are given instead of being stamped with the current time."""
    fields = [model._meta.get_field(name) for model, name in (
        (Ticket, 'created_at'), (Ticket, 'updated_at'), (Worknote, 'created_at'),
        (Attachment, 'created_at'), (Notification, 'created_at'), (InboundEmail, 'received_at'))]
    stamps = [(field.auto_now, field.auto_now_add) for field in fields]
    for field in fields:
        field.auto_now = field.auto_now_add = False
    try:
        yield
    finally:
        for field, (now, now_add) in zip(fields, stamps):
            field.auto_now, field.auto_now_add = now, now_add


def counted_before(end, hours):
    """The moment from which `hours` of counted time run up to `end` (deadline() backwards)."""
    early, late = end - timedelta(days=90), end
    while late - early > timedelta(seconds=1):
        middle = early + (late - early) / 2
        if counted_seconds(middle, end) >= hours * 3600:
            early = middle
        else:
            late = middle
    return early


def part_way(start, end, share):
    """The moment `share` of the working time from `start` to `end` has passed. Nobody writes a note at 4 am."""
    return min(end, add_working_hours(start, working_seconds(start, end) / 3600 * share))


def morning(now, days, minutes):
    """`minutes` after 09:00 on the working day that is `days` ago, or the last one before it."""
    day = timezone.localtime(now - timedelta(days=days)).replace(hour=9, minute=0, second=0, microsecond=0)
    while not working_seconds(day, day + timedelta(hours=1)):
        day -= timedelta(days=1)
    return day + timedelta(minutes=minutes)


class Command(BaseCommand):
    help = 'Seeds the database with Vats Financial Services IT Helpdesk demo data'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset', '--retime', action='store_true', dest='reset',
            help='Delete every ticket, notification, inbox email and SLA setup, and any user '
                 'outside the demo accounts, then rebuild them dated from now.',
        )
        parser.add_argument(
            '--showcase-only', action='store_true',
            help='Build only the 30 hand-written tickets, without the year of history behind them.',
        )

    def handle(self, *args, **options):
        self.stdout.write('Making the demo data of Vats Financial Services')
        with timezone.override(company().zone), transaction.atomic():
            self.create_categories()
            self.create_users()
            if options['reset']:
                self.reset()
            self.create_sla_setup()
            if Ticket.objects.exists():
                self.stdout.write('Tickets already exist. Run with --reset to rebuild them dated from now.')
            else:
                self.create_tickets(with_history=not options['showcase_only'])
                self.create_inbox()

        self.stdout.write(self.style.SUCCESS('\nDone.'))
        self.stdout.write(f'Sign-ins (password for all: {PASSWORD}), see ID_passwords.txt:\n')
        self.stdout.write('  Admin    admin@vatsfinancial.com')
        self.stdout.write('  Manager  sarah.chen@vatsfinancial.com')
        self.stdout.write('  Viewer   james.wilson@vatsfinancial.com')

    def reset(self):
        self.stdout.write('Clearing tickets, inbox, notifications and SLA setup...')
        Notification.objects.all().delete()
        InboundEmail.objects.all().delete()
        Ticket.objects.all().delete()          # work notes and files go with them
        # Count from 1 again, so that the next ticket raised follows on from the new ones.
        with connection.cursor() as cursor:
            for sql in connection.ops.sequence_reset_by_name_sql(no_style(), [{'table': Ticket._meta.db_table, 'column': 'id'}]):
                cursor.execute(sql)
        SlaPolicy.objects.all().delete()
        Customer.objects.all().delete()
        Product.objects.all().delete()
        Service.objects.all().delete()
        extra = User.objects.exclude(email__endswith=DEMO_DOMAIN)
        if extra.exists():
            self.stdout.write(f'  Removed {extra.count()} non-demo user(s)')
            extra.delete()

    # ── Categories ────────────────────────────────────────────────

    def create_categories(self):
        self.stdout.write('Creating categories...')

        data = {
            'Hardware': [
                'Laptop & Desktop',
                'Printers & Scanners',
                'Mobile Devices',
                'Monitors & Peripherals',
                'Trading Terminals',
            ],
            'Software & Applications': [
                'Microsoft Office 365',
                'Bloomberg Terminal',
                'Salesforce CRM',
                'SAP Finance',
                'Internal Portals',
            ],
            'Network & Connectivity': [
                'VPN & Remote Access',
                'WiFi & LAN',
                'Email & Outlook',
                'Video Conferencing',
                'Internet Access',
            ],
            'Security & Access': [
                'Password Reset',
                'Account Lockout',
                'New User Provisioning',
                'MFA & Token Setup',
                'Data Access Permissions',
            ],
            'Data & Reporting': [
                'Power BI & Reports',
                'Excel & Macros',
                'Database Access',
                'Data Export Requests',
                'SharePoint & OneDrive',
            ],
        }

        self.categories = {}
        self.subcategories = {}

        for cat_name, subs in data.items():
            cat, created = Category.objects.get_or_create(name=cat_name)
            self.categories[cat_name] = cat
            self.subcategories[cat_name] = []
            for sub_name in subs:
                sub, _ = Subcategory.objects.get_or_create(category=cat, name=sub_name)
                self.subcategories[cat_name].append(sub)
            self.stdout.write(f'  {cat_name} ({len(subs)} subcategories)')

    # ── Users ─────────────────────────────────────────────────────

    def create_users(self):
        self.stdout.write('Creating users...')
        password = make_password(PASSWORD)          # hashed once: it is slow on purpose

        def person(names, role, email=None, **extra):
            first, last = names
            email = email or f'{first}.{last}{DEMO_DOMAIN}'.lower()
            user, _ = User.objects.get_or_create(email=email, defaults=dict(
                first_name=first, last_name=last, role=role, password=password, **extra))
            return user

        self.admin = person(ADMIN, 'Admin', f'admin{DEMO_DOMAIN}', is_staff=True, is_superuser=True)
        self.managers = [person(names, 'Manager', phone_number=f'416555{100 + i:04d}') for i, names in enumerate(MANAGERS)]
        self.viewers, phone = {}, 200
        for area, people in VIEWERS.items():
            self.viewers[area] = []
            for names in people:
                self.viewers[area].append(person(names, 'Viewer', phone_number=f'416555{phone:04d}'))
                phone += 1
        self.stdout.write(f'  1 Admin, {len(self.managers)} Managers, {sum(map(len, self.viewers.values()))} Viewers')

    # ── SLA setup ─────────────────────────────────────────────────

    def create_sla_setup(self):
        self.stdout.write('Customers, products, services and SLA policies...')
        customers = {}
        for name, people in self.viewers.items():
            customers[name], _ = Customer.objects.get_or_create(name=name)
            User.objects.filter(pk__in=[p.pk for p in people], customer__isnull=True).update(customer=customers[name])
            for person in people:
                person.refresh_from_db()
        products = {name: Product.objects.get_or_create(name=name)[0] for name in PRODUCTS}
        services = {name: Service.objects.get_or_create(name=name)[0] for name in SERVICES}
        lookups = {'customer': customers, 'product': products, 'service': services}

        for name, conditions, targets, active in POLICIES:
            values = {'is_active': active}
            for field, key in conditions.items():
                values[field] = User.objects.get(email=key) if field == 'contact' else lookups[field][key]
            for level, (response, resolution) in zip(('p1', 'p2', 'p3', 'p4'), targets):
                values[f'{level}_response_hours'] = Decimal(str(response))
                values[f'{level}_resolution_hours'] = Decimal(str(resolution))
            SlaPolicy.objects.get_or_create(name=name, defaults=values)
            self.stdout.write(f'  {name}{"" if active else " (off)"}')
        self.products, self.services = products, services

    # ── Tickets ───────────────────────────────────────────────────

    def create_tickets(self, with_history):
        self.stdout.write('Creating tickets...')
        now = timezone.now()
        everyone = {p.first_name: p for people in self.viewers.values() for p in people}
        self.showcase_viewers = [everyone[name] for name in SHOWCASE_VIEWERS]
        self.managers_by_name = {m.first_name: m for m in self.managers}
        self.policy_cache = {}
        category = {(c, s.name): s for c, subs in self.subcategories.items() for s in subs}

        plans = [self.plan(spec, now) for spec in TICKETS]
        if with_history:
            plans += [self.plan_history(spec, now) for spec in history(now)]
        # Raised order, so ticket numbers rise with time like a real desk.
        plans.sort(key=lambda p: p['raised'])

        tickets, notes, events, emails = [], [], [], []
        for number, plan in enumerate(plans, start=1):
            plan['subcategory'] = category[plan['cat'], plan['sub']]
            ticket, its_notes, its_events = self.build(plan, f'TKT{number:06d}', now)
            tickets.append(ticket)
            notes += [Worknote(ticket=ticket, commented_by=author, created_at=when, **{'comment': '', **values})
                      for author, when, values in sorted(its_notes, key=lambda n: n[1])]
            events += [Notification(recipient=recipient, actor=actor, kind=kind, text=text[:200], ticket=ticket,
                                    # Older news has been read; the last day is still unread.
                                    created_at=when, is_read=(now - when) > timedelta(hours=24))
                       for recipient, actor, kind, text, when in its_events
                       if recipient and recipient != actor and now - when < RECENT]
            if ticket.source == 'Email' and now - ticket.created_at < RECENT:
                emails.append(InboundEmail(
                    message_id=f'<demo-{ticket.number.lower()}{DEMO_DOMAIN}>', sender=ticket.created_by.email,
                    sender_name=ticket.created_by.get_full_name(), subject=ticket.title, body=ticket.problem_descp,
                    status='Accepted', ticket=ticket, received_at=ticket.created_at))
        with dates_as_given():
            for model, rows in ((Ticket, tickets), (Worknote, notes), (Notification, events), (InboundEmail, emails)):
                model.objects.bulk_create(rows, batch_size=500)
            for plan, ticket in zip(plans, tickets):
                self.add_files(plan, ticket)
        self.stdout.write(f'  {len(tickets):,} tickets')

    def add_files(self, plan, ticket):
        """What was sent along with a showcase ticket, and with its notes."""
        came_with = [(plan.get('file'), dict(uploaded_by=ticket.created_by, created_at=ticket.created_at))]
        for who, text, *file in plan.get('notes', []):
            if file:
                note = ticket.Worknotes.get(comment=text)
                came_with.append((file[0], dict(worknote=note, uploaded_by=note.commented_by, created_at=note.created_at)))
        for name, where in came_with:
            if name:
                Attachment.objects.keep([ContentFile((FILES / name).read_bytes(), name=name)], ticket=ticket, **where)

    def policy(self, viewer, spec):
        """The policy a ticket would get, looked up once for each combination of conditions."""
        probe = Ticket(created_by=viewer, customer=viewer.customer, product=self.products.get(spec.get('product')),
                       service=self.services.get(spec.get('service')))
        key = tuple(ticket_keys(probe).values())
        if key not in self.policy_cache:
            self.policy_cache[key] = policy_for(probe)
        return self.policy_cache[key]

    def plan(self, spec, now):
        """Work out every moment of one showcase ticket from its spec."""
        viewer = self.showcase_viewers[spec['viewer']]
        plan = {**spec, 'viewer_user': viewer, 'manager_user': self.managers[spec['manager']] if 'manager' in spec else None}
        if 'transfer_from' in spec:
            plan['first_manager'] = self.managers[spec['transfer_from']]
        status = spec['status']

        if status == 'Pending':
            plan['raised'] = plan['last'] = now - timedelta(minutes=spec['age_min'])
            return plan
        if status == 'Rejected':
            plan['raised'] = morning(now, spec['days'], 40)
            plan['closed'] = plan['last'] = plan['raised'] + timedelta(minutes=95)
            return plan

        plan['policy'] = self.policy(viewer, spec)
        R, S = (float(hours) for hours in plan['policy'].targets(spec['priority']))
        if status == 'Assigned':                      # waiting on a first response
            plan['raised'], plan['responded'] = counted_before(now, R * spec['resp']), None
        elif status in ('Scoping', 'In Progress'):    # responded, being worked
            plan['responded'] = counted_before(now, S * spec['res'])
            plan['raised'] = counted_before(plan['responded'], R * spec['resp'])
        else:                                         # Completed or Cancelled
            plan['raised'] = morning(now, spec['days'], (spec['days'] * 37) % 240)
            plan['responded'] = deadline(plan['raised'], R * spec['resp'])
            plan['closed'] = deadline(plan['responded'], S * spec['res'])
        return self.finish_plan(plan, R, S, now)

    def plan_history(self, spec, now):
        """One ticket of the year behind the showcase, as far as it has got by now."""
        people = self.viewers[spec['area']]
        viewer = people[int(spec['requester'] * len(people))]
        plan = {**spec, 'viewer_user': viewer, 'manager_user': self.managers_by_name[spec['manager']]}
        raised = plan['raised']
        if spec['status'] == 'Rejected':
            plan['closed'] = plan['last'] = deadline(raised, .8)
            plan['notes'] = [('admin', 'Rejected: this is not something the IT team provides. Please ask your manager.')]
            if plan['closed'] > now:
                plan.update(status='Pending', last=raised)
            return plan

        plan['policy'] = self.policy(viewer, spec)
        R, S = (float(hours) for hours in plan['policy'].targets(spec['priority']))
        responded = deadline(raised, R * spec['resp'])
        closed = deadline(responded, S * spec['res'])
        plan.update(responded=responded, closed=closed)
        if spec['status'] == 'Cancelled':
            plan['notes'] = [('viewer', 'This is working again, so I am cancelling it. Thanks.')]
        else:
            plan['notes'] = [('mgr', text) for text in spec['notes']]
        if closed > now:                              # still open: rewind it to this moment
            plan.update(closed=None, csat=None, feedback=None)
            if responded > now:
                plan.update(responded=None, status='Assigned', notes=[])
            else:
                worked = counted_seconds(responded, now) / 3600 / (S * spec['res'])
                plan.update(status='Scoping' if worked < .3 else 'In Progress', notes=plan['notes'][:1])
        plan = self.finish_plan(plan, R, S, now)
        if plan['assigned'] > now:                    # nobody has looked at it yet
            plan.update(status='Pending', last=raised)
        return plan

    def finish_plan(self, plan, R, S, now):
        """Triage time, last change and targets, from the moments already worked out."""
        raised, responded = plan['raised'], plan['responded']
        waited = (counted_seconds(raised, responded) if responded else R * 3600) / 3600
        plan['assigned'] = deadline(raised, min(8 / 60, waited * .3))
        if plan.get('closed'):
            plan['last'] = plan['closed']
        else:
            since, share = (responded, .7) if responded else (min(plan['assigned'], now), .3)
            plan['last'] = since + (now - since) * share
        plan['R'], plan['S'] = R, S
        return plan

    def build(self, plan, number, now):
        """The ticket, its work notes and its notifications, not saved yet."""
        viewer, manager, admin, status = plan['viewer_user'], plan['manager_user'], self.admin, plan['status']
        ticket = Ticket(
            number=number, category=plan['subcategory'].category, subcategory=plan['subcategory'],
            product=self.products.get(plan.get('product')), service=self.services.get(plan.get('service')),
            title=plan['title'], problem_descp=plan['descp'], created_by=viewer, customer=viewer.customer,
            status=status, source=plan.get('source', 'Web'), created_at=plan['raised'], updated_at=plan['last'],
        )
        notes = [(viewer, plan['raised'], dict(type='Create'))]
        events = []                                   # (recipient, actor, kind, text, when)

        def changed(who, when, field, old, new):
            notes.append((who, when, dict(type='Field', field_name=field, old_value=old, new_value=new)))

        if status == 'Pending':
            events.append((admin, viewer, 'Assigned', f'{viewer.get_full_name()} raised {number} — awaiting triage', plan['raised']))
        elif status == 'Rejected':
            ticket.resolved_at = plan['closed']
            changed(admin, plan['closed'], 'Status', 'Pending', 'Rejected')
            notes += [(admin, plan['closed'], dict(type='Comment', comment=text)) for _, text in plan.get('notes', [])]
            events.append((viewer, admin, 'Status', f'{number} was rejected at triage', plan['closed']))
        else:
            responded, a = plan['responded'], plan['assigned']
            first_manager = plan.get('first_manager', manager)
            ticket.priority, ticket.assigned_to, ticket.assigned_at = plan['priority'], manager, a
            ticket.sla_policy, ticket.first_response_at = plan['policy'], responded
            ticket.response_hours, ticket.resolution_hours = Decimal(str(plan['R'])), Decimal(str(plan['S']))
            ticket.response_due_by = deadline(plan['raised'], plan['R'])
            ticket.due_by = deadline(responded, plan['S']) if responded else ticket.response_due_by

            changed(admin, a, 'Status', 'Pending', 'Assigned')
            changed(admin, a, 'Assigned to', 'None', first_manager.get_full_name())
            changed(admin, a, 'Priority', 'None', plan['priority'])
            events += [
                (first_manager, admin, 'Assigned', f'{admin.get_full_name()} assigned you {number} ({plan["priority"]} priority)', a),
                (viewer, admin, 'Status', f'{number} was approved and assigned to {first_manager.get_full_name()}', a),
            ]
            if first_manager != manager:
                t = part_way(a, responded, 0.5) if responded else a + timedelta(minutes=5)
                changed(admin, t, 'Assigned to', first_manager.get_full_name(), manager.get_full_name())
                notes.append((admin, t, dict(type='Comment', only_it=True,
                                             comment=f'Transfer reason: {first_manager.first_name} is on leave this week.')))
                events += [(manager, admin, 'Assigned', f'{admin.get_full_name()} transferred {number} to you', t),
                           (first_manager, admin, 'Assigned', f'{number} was transferred to {manager.get_full_name()}', t)]
            if responded:
                changed(manager, responded, 'Status', 'Assigned', 'Scoping')
                events.append((viewer, manager, 'Status', f'{manager.get_full_name()} started work on {number}', responded))
            end = plan.get('closed') or now
            texts = plan.get('notes', [])
            for i, (who, text, *_) in enumerate(texts):
                start = responded or a
                when = part_way(start, end, (i + 1) / (len(texts) + 1))
                notes.append((viewer if who == 'viewer' else manager, when, dict(type='Comment', comment=text, only_it=who == 'it')))
            if status in ('In Progress', 'Completed') and responded:
                changed(manager, part_way(responded, end, 0.2), 'Status', 'Scoping', 'In Progress')
            if status == 'Completed':
                ticket.resolved_at, ticket.csat_rating, ticket.csat_feedback = plan['closed'], plan.get('csat'), plan.get('feedback')
                changed(manager, plan['closed'], 'Status', 'In Progress', 'Completed')
                events.append((viewer, manager, 'Status', f'{number} is completed. Rate how it was handled.', plan['closed']))
            if status == 'Cancelled':
                ticket.resolved_at = plan['closed']
                changed(viewer, plan['closed'], 'Status', 'Scoping', 'Cancelled')
                events.append((manager, viewer, 'Status', f'{viewer.get_full_name()} cancelled {number}', plan['closed']))
            if ticket.is_sla_breached:
                # Told at the time, so `background` only sends what is news while the demo runs.
                ticket.late_told_for = ticket.due_by
                events += [(person, None, 'SLA', Alert(ticket, late=True).bell, ticket.due_by) for person in (manager, admin)]
        return ticket, notes, events

    def create_inbox(self):
        now = timezone.now()
        with dates_as_given():
            InboundEmail.objects.bulk_create(InboundEmail(
                message_id=f'<demo-held-{i}@example.invalid>', sender=mail['sender'], sender_name=mail['name'],
                subject=mail['subject'], body=mail['body'], reason=mail['reason'], status=mail['status'],
                received_at=now - timedelta(hours=mail['hours'])) for i, mail in enumerate(HELD_EMAILS))
        self.stdout.write(f'{len(HELD_EMAILS)} emails in the inbox')
