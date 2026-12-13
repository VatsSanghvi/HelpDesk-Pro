"""
vats/management/commands/seed_data.py

Demo data for a fictional company, Vats Financial Services (VFS). Nothing
here is real: every person, email address and ticket is made up.

    python manage.py seed_data            # first run: builds everything
    python manage.py seed_data --reset    # before a demo: rebuild the tickets dated from now

Builds:
  - 5 categories with subcategories, 1 Admin, 3 Managers, 5 Viewers
  - 3 customers, 5 products, 3 services and 7 SLA policies (one switched off)
  - 30 tickets, each written to show one case: untriaged, rejected,
    cancelled, waiting on a response (on time, nearly due, breached),
    being worked (on time, nearly due, breached, responded late),
    and completed (on time, resolved late, responded late, both late),
    across P1 to P4, with ratings, a transfer and two emailed tickets
  - The audit trail, notifications and an email inbox to match

Ticket dates are relative to the moment the command runs, so the SLA clocks
read the same way whenever it is run. Data ages: run with --reset shortly
before showing the app.
"""
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.test.utils import override_settings
from django.utils import timezone

from registration.models import User
from vats.models import (
    Category, Customer, InboundEmail, Notification, Product, Service, SlaPolicy,
    Subcategory, Ticket, Worknote,
)
from vats.sla import policy_for

DEMO_DOMAIN = '@vatsfinancial.com'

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

CUSTOMERS = {
    'Wealth Management': ['james.wilson@vatsfinancial.com', 'emily.zhang@vatsfinancial.com'],
    'Retail Banking': ['robert.patel@vatsfinancial.com', 'jessica.kim@vatsfinancial.com'],
    'Executive Office': ['david.nguyen@vatsfinancial.com'],
}
PRODUCTS = ('Bloomberg Terminal', 'Salesforce CRM', 'SAP Finance', 'Microsoft 365', 'Dealer Board')
SERVICES = ('Trading Floor Support', 'Standard IT Support', 'Access Management')

# Viewers by index: 0 James and 1 Emily (Wealth Management), 2 Robert and
# 3 Jessica (Retail Banking), 4 David (Executive Office, VIP policy).
# Managers by index: 0 Sarah Chen, 1 Michael Ross, 2 Priya Nair.
#
# Timing is given as shares of the ticket's own SLA windows, so the outcome
# holds whichever policy applies:
#   resp  share of the response window used before the first response
#         (open tickets with no response yet: used so far)
#   res   share of the resolution window used: so far if open, in total if closed
#   days  how many days ago a closed ticket was raised
TICKETS = [
    # ── Untriaged ─────────────────────────────────────────────────────────
    dict(case='Untriaged, just raised', viewer=3, cat='Software & Applications', sub='Microsoft Office 365',
         product='Microsoft 365', status='Pending', age_min=25,
         title='Teams meetings drop after about 10 minutes',
         descp='Every Teams call I join drops after roughly ten minutes and I have to rejoin. It happens on the office network and at home. I have client calls all afternoon.'),
    dict(case='Untriaged, raised by email', viewer=2, cat='Network & Connectivity', sub='Email & Outlook',
         status='Pending', age_min=190, source='Email',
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
         title='Month-end journal upload template rejected',
         descp='SAP rejects the month-end journal upload template with "Field BUKRS not allowed". The same file worked last month.',
         notes=[('mgr', 'Template changed after the SAP patch. Waiting on the finance systems team for the new layout.')]),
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
         notes=[('mgr', 'Picking this up from Priya. Collecting the VPN client logs.')]),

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


class Command(BaseCommand):
    help = 'Seeds the database with Vats Financial Services IT Helpdesk demo data'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset', '--retime', action='store_true', dest='reset',
            help='Delete every ticket, notification, inbox email and SLA setup, and any user '
                 'outside the demo accounts, then rebuild them dated from now.',
        )

    def handle(self, *args, **kwargs):
        self.stdout.write('\n🏢  Vats Financial Services — IT HelpDesk — Seeding demo data...\n')
        with transaction.atomic(), override_settings(TWILIO_ACCOUNT_SID=''):
            self.create_categories()
            self.create_users()
            if kwargs.get('reset'):
                self.reset()
            self.create_sla_setup()
            if Ticket.objects.exists():
                self.stdout.write('🎫  Tickets already exist. Run with --reset to rebuild them dated from now.')
            else:
                self.create_tickets()
                self.create_inbox()

        self.stdout.write(self.style.SUCCESS('\n✅  Done! Database seeded successfully.\n'))
        self.stdout.write('Sign-ins (password for all: VFS@2026Secure), see ID_passwords.txt:\n')
        self.stdout.write('  Admin   → admin@vatsfinancial.com\n')
        self.stdout.write('  Manager → sarah.chen@vatsfinancial.com\n')
        self.stdout.write('  Viewer  → james.wilson@vatsfinancial.com\n')

    def reset(self):
        self.stdout.write('🧹  Clearing tickets, inbox, notifications and SLA setup...')
        Notification.objects.all().delete()
        InboundEmail.objects.all().delete()
        Ticket.objects.all().delete()          # work notes go with them
        SlaPolicy.objects.all().delete()
        Customer.objects.all().delete()
        Product.objects.all().delete()
        Service.objects.all().delete()
        extra = User.objects.exclude(email__endswith=DEMO_DOMAIN)
        if extra.exists():
            self.stdout.write(f'   ✓ Removed {extra.count()} non-demo user(s)')
            extra.delete()

    # ── Categories ────────────────────────────────────────────────

    def create_categories(self):
        self.stdout.write('📁  Creating categories...')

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
            self.stdout.write(f'   ✓ {cat_name} ({len(subs)} subcategories)')

    # ── Users ─────────────────────────────────────────────────────

    def create_users(self):
        self.stdout.write('👥  Creating users...')

        managers_data = [
            {'email': 'sarah.chen@vatsfinancial.com',    'first_name': 'Sarah',   'last_name': 'Chen',     'phone_number': '4161234567'},
            {'email': 'michael.ross@vatsfinancial.com',  'first_name': 'Michael', 'last_name': 'Ross',     'phone_number': '4162345678'},
            {'email': 'priya.nair@vatsfinancial.com',    'first_name': 'Priya',   'last_name': 'Nair',     'phone_number': '4163456789'},
        ]

        viewers_data = [
            {'email': 'james.wilson@vatsfinancial.com',  'first_name': 'James',   'last_name': 'Wilson',   'phone_number': '4164567890'},
            {'email': 'emily.zhang@vatsfinancial.com',   'first_name': 'Emily',   'last_name': 'Zhang',    'phone_number': '4165678901'},
            {'email': 'robert.patel@vatsfinancial.com',  'first_name': 'Robert',  'last_name': 'Patel',    'phone_number': '4166789012'},
            {'email': 'jessica.kim@vatsfinancial.com',   'first_name': 'Jessica', 'last_name': 'Kim',      'phone_number': '4167890123'},
            {'email': 'david.nguyen@vatsfinancial.com',  'first_name': 'David',   'last_name': 'Nguyen',   'phone_number': '4168901234'},
        ]

        # Admin
        if not User.objects.filter(email='admin@vatsfinancial.com').exists():
            User.objects.create_superuser(
                email='admin@vatsfinancial.com',
                password='VFS@2026Secure',
                first_name='Alex',
                last_name='Thompson',
            )
            u = User.objects.get(email='admin@vatsfinancial.com')
            u.role = 'Admin'
            u.save()
            self.stdout.write('   ✓ Admin: admin@vatsfinancial.com')

        self.managers = []
        for m in managers_data:
            if not User.objects.filter(email=m['email']).exists():
                u = User.objects.create_user(
                    email=m['email'],
                    password='VFS@2026Secure',
                    first_name=m['first_name'],
                    last_name=m['last_name'],
                    phone_number=m['phone_number'],
                    role='Manager',
                )
            else:
                u = User.objects.get(email=m['email'])
            self.managers.append(u)
            self.stdout.write(f'   ✓ Manager: {m["email"]}')

        self.viewers = []
        for v in viewers_data:
            if not User.objects.filter(email=v['email']).exists():
                u = User.objects.create_user(
                    email=v['email'],
                    password='VFS@2026Secure',
                    first_name=v['first_name'],
                    last_name=v['last_name'],
                    phone_number=v['phone_number'],
                    role='Viewer',
                )
            else:
                u = User.objects.get(email=v['email'])
            self.viewers.append(u)
            self.stdout.write(f'   ✓ Viewer:  {v["email"]}')

    # ── SLA setup ─────────────────────────────────────────────────

    def create_sla_setup(self):
        self.stdout.write('⏱  Customers, products, services and SLA policies...')
        customers = {}
        for name, emails in CUSTOMERS.items():
            customers[name], _ = Customer.objects.get_or_create(name=name)
            User.objects.filter(email__in=emails, customer__isnull=True).update(customer=customers[name])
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
            self.stdout.write(f'   ✓ {name}{"" if active else " (off)"}')
        self.products, self.services = products, services

    # ── Tickets ───────────────────────────────────────────────────

    def create_tickets(self):
        self.stdout.write('🎫  Creating tickets...')
        now = timezone.now()
        self.admin = User.objects.get(email='admin@vatsfinancial.com')
        for user in self.viewers + self.managers:
            user.refresh_from_db()                    # pick up the customer set above

        plans = [self.plan(spec, now) for spec in TICKETS]
        # Raised order, so ticket numbers rise with time like a real desk.
        plans.sort(key=lambda p: p['raised'])
        for plan in plans:
            self.build(plan, now)
        self.stdout.write(f'   ✓ {len(plans)} tickets')

    def plan(self, spec, now):
        """Work out every timestamp for one ticket from its spec."""
        plan = dict(spec)
        plan['viewer_user'] = self.viewers[spec['viewer']]
        plan['manager_user'] = self.managers[spec['manager']] if 'manager' in spec else None
        status = spec['status']

        if status == 'Pending':
            plan['raised'] = now - timedelta(minutes=spec['age_min'])
            plan['last'] = plan['raised']
            return plan
        if status == 'Rejected':
            plan['raised'] = (now - timedelta(days=spec['days'])).replace(hour=4, minute=10)
            plan['closed'] = plan['raised'] + timedelta(minutes=95)
            plan['last'] = plan['closed']
            return plan

        # The policy this ticket will get, so its windows are known.
        probe = Ticket(created_by=plan['viewer_user'], customer=plan['viewer_user'].customer,
                       product=self.products.get(spec.get('product')),
                       service=self.services.get(spec.get('service')), priority=spec['priority'])
        policy = policy_for(probe)
        response_h, resolution_h = (float(h) for h in policy.targets(spec['priority']))
        R, S = timedelta(hours=response_h), timedelta(hours=resolution_h)

        if status == 'Assigned':                      # waiting on a first response
            plan['raised'] = now - R * spec['resp']
            plan['responded'] = None
            plan['last'] = plan['raised'] + (now - plan['raised']) * 0.3
        elif status in ('Scoping', 'In Progress'):    # responded, being worked
            plan['responded'] = now - S * spec['res']
            plan['raised'] = plan['responded'] - R * spec['resp']
            plan['last'] = plan['responded'] + (now - plan['responded']) * 0.7
        else:                                         # Completed or Cancelled
            raised = (now - timedelta(days=spec['days'])).replace(hour=4, minute=0, second=0, microsecond=0)
            plan['raised'] = raised + timedelta(minutes=(spec['days'] * 37) % 240)
            plan['responded'] = plan['raised'] + R * spec['resp']
            plan['closed'] = plan['responded'] + S * spec['res']
            plan['last'] = plan['closed']
        first_touch = plan['responded'] or now
        plan['assigned'] = plan['raised'] + min(timedelta(minutes=8), (first_touch - plan['raised']) * 0.3)
        plan['policy'], plan['R'], plan['S'] = policy, R, S
        return plan

    def build(self, plan, now):
        viewer, manager, admin = plan['viewer_user'], plan['manager_user'], self.admin
        status = plan['status']
        ticket = Ticket(
            category=self.categories[plan['cat']],
            subcategory=next(s for s in self.subcategories[plan['cat']] if s.name == plan['sub']),
            product=self.products.get(plan.get('product')), service=self.services.get(plan.get('service')),
            title=plan['title'], problem_descp=plan['descp'], created_by=viewer,
            status='Pending', source=plan.get('source', 'Web'),
        )
        ticket.save()                                 # number and customer, no clock yet
        notes = [(viewer, plan['raised'], dict(type='Create'))]
        events = []                                   # (recipient, actor, kind, text, when)

        fields = dict(created_at=plan['raised'], status=status)
        if status == 'Pending':
            events.append((admin, viewer, 'Assigned', f'{viewer.get_full_name()} raised {ticket.number} — awaiting triage', plan['raised']))
        elif status == 'Rejected':
            fields.update(resolved_at=plan['closed'])
            notes += [(admin, plan['closed'], dict(type='Field', field_name='Status', old_value='Pending', new_value='Rejected'))]
            notes += [(admin, plan['closed'], dict(type='Comment', comment=text)) for _, text in plan.get('notes', [])]
            events.append((viewer, admin, 'Status', f'{ticket.number} was rejected at triage', plan['closed']))
        else:
            R, S, responded = plan['R'], plan['S'], plan.get('responded')
            response_due = plan['raised'] + R
            due = responded + S if responded else response_due
            first_manager = self.managers[plan['transfer_from']] if 'transfer_from' in plan else manager
            fields.update(
                priority=plan['priority'], assigned_to=manager, assigned_at=plan['assigned'],
                sla_policy=plan['policy'], response_hours=Decimal(str(R.total_seconds() / 3600)),
                resolution_hours=Decimal(str(S.total_seconds() / 3600)),
                response_due_by=response_due, due_by=due, first_response_at=responded,
            )
            a = plan['assigned']
            notes += [
                (admin, a, dict(type='Field', field_name='Status', old_value='Pending', new_value='Assigned')),
                (admin, a, dict(type='Field', field_name='Assigned to', old_value='None', new_value=first_manager.get_full_name())),
                (admin, a, dict(type='Field', field_name='Priority', old_value='None', new_value=plan['priority'])),
            ]
            events += [
                (first_manager, admin, 'Assigned', f'{admin.get_full_name()} assigned you {ticket.number} ({plan["priority"]} priority)', a),
                (viewer, admin, 'Status', f'{ticket.number} was approved and assigned to {first_manager.get_full_name()}', a),
            ]
            if 'transfer_from' in plan:
                t = a + (responded - a) * 0.5 if responded else a + timedelta(minutes=5)
                notes += [(admin, t, dict(type='Field', field_name='Assigned to', old_value=first_manager.get_full_name(), new_value=manager.get_full_name())),
                          (admin, t, dict(type='Comment', comment=f'Transfer reason: {first_manager.first_name} is on leave this week.'))]
                events += [(manager, admin, 'Assigned', f'{admin.get_full_name()} transferred {ticket.number} to you', t),
                           (first_manager, admin, 'Assigned', f'{ticket.number} was transferred to {manager.get_full_name()}', t)]
            if responded:
                notes.append((manager, responded, dict(type='Field', field_name='Status', old_value='Assigned', new_value='Scoping')))
                events.append((viewer, manager, 'Status', f'{manager.get_full_name()} started work on {ticket.number}', responded))
            end = plan.get('closed') or now
            texts = plan.get('notes', [])
            for i, (who, text) in enumerate(texts):
                start = responded or a
                when = start + (end - start) * ((i + 1) / (len(texts) + 1))
                author = viewer if who == 'viewer' else manager
                notes.append((author, when, dict(type='Comment', comment=text)))
            if status in ('In Progress', 'Completed') and responded:
                notes.append((manager, responded + (end - responded) * 0.2,
                              dict(type='Field', field_name='Status', old_value='Scoping', new_value='In Progress')))
            if status == 'Completed':
                fields.update(resolved_at=plan['closed'], csat_rating=plan.get('csat'), csat_feedback=plan.get('feedback'))
                notes.append((manager, plan['closed'], dict(type='Field', field_name='Status', old_value='In Progress', new_value='Completed')))
                events.append((viewer, manager, 'Status', f'{ticket.number} is completed. Rate how it was handled.', plan['closed']))
            if status == 'Cancelled':
                fields.update(resolved_at=plan['closed'])
                notes.append((viewer, plan['closed'], dict(type='Field', field_name='Status', old_value='Scoping', new_value='Cancelled')))
                events.append((manager, viewer, 'Status', f'{viewer.get_full_name()} cancelled {ticket.number}', plan['closed']))
            if not responded and now > response_due:
                events.append((manager, None, 'SLA', f'{ticket.number} has breached its response SLA', response_due))
            elif responded and status in ('Scoping', 'In Progress') and now > due:
                events.append((manager, None, 'SLA', f'{ticket.number} has breached its resolution SLA', due))

        fields['updated_at'] = plan['last']
        Ticket.objects.filter(pk=ticket.pk).update(**fields)
        for author, when, values in sorted(notes, key=lambda n: n[1]):
            note = Worknote.objects.create(ticket=ticket, commented_by=author, comment=values.pop('comment', ''), **values)
            Worknote.objects.filter(pk=note.pk).update(created_at=when)
        for recipient, actor, kind, text, when in events:
            if recipient is None or recipient == actor:
                continue
            n = Notification.objects.create(recipient=recipient, actor=actor, kind=kind, text=text[:200], ticket=ticket)
            # Older news has been read; the last day is still unread.
            Notification.objects.filter(pk=n.pk).update(created_at=when, is_read=(now - when) > timedelta(hours=24))

        if plan.get('source') == 'Email':
            mail = InboundEmail.objects.create(
                message_id=f'<demo-{ticket.number.lower()}@vatsfinancial.com>', sender=viewer.email,
                sender_name=viewer.get_full_name(), subject=plan['title'], body=plan['descp'],
                status='Accepted', ticket=ticket)
            InboundEmail.objects.filter(pk=mail.pk).update(received_at=plan['raised'])

    def create_inbox(self):
        now = timezone.now()
        for i, mail in enumerate(HELD_EMAILS):
            row = InboundEmail.objects.create(
                message_id=f'<demo-held-{i}@example.invalid>', sender=mail['sender'], sender_name=mail['name'],
                subject=mail['subject'], body=mail['body'], reason=mail['reason'], status=mail['status'])
            InboundEmail.objects.filter(pk=row.pk).update(received_at=now - timedelta(hours=mail['hours']))
        self.stdout.write(f'📥  {len(HELD_EMAILS)} emails in the inbox')
