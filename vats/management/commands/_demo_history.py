"""
A made-up year of tickets for the demo company, behind the 30 hand-written ones.

The year tells one story, so the reports have something to find: work is on
time until a laptop refresh starts three months ago, then hardware tickets
pile up and run late, most of all for Retail Banking. Dates are relative to
the moment the command runs, and the same dice are thrown every time, so the
story is the same whenever it is told (seed 80 was picked for its clear story).
"""
import random
from datetime import datetime, time, timedelta

from django.utils import timezone

from vats.worktime import working_seconds

# Tickets raised in each of the last 12 full months, oldest first, then the
# pace of the current month if it ran to its end.
MONTHLY = (176, 214, 196, 212, 205, 209, 218, 201, 207, 238, 251, 246, 226)
REFRESH_MONTHS = 4                       # the laptop refresh: this month and the three before it

PRIORITIES = {'P1': 4, 'P2': 24, 'P3': 48, 'P4': 24}
AREAS = {'Retail Banking': 30, 'Wealth Management': 24, 'Operations': 20, 'Finance': 17, 'Executive Office': 7}
CATEGORIES = {'Software & Applications': 30, 'Hardware': 21, 'Security & Access': 21,
              'Network & Connectivity': 17, 'Data & Reporting': 11}
REFRESH_HARDWARE = 34                    # the weight of Hardware during the refresh
LATE = {'Hardware': .085, 'Software & Applications': .072, 'Network & Connectivity': .06,
        'Security & Access': .04, 'Data & Reporting': .055}
REFRESH_LATE = .25                       # one hardware ticket in four, during the refresh
AREA_LATE = {'Retail Banking': 1.4, 'Executive Office': .35}

# Who handles what, by first name: everyone takes anything, some take more of it.
TEAM = {'Sarah': 22, 'Michael': 21, 'Priya': 21, 'Liam': 18, 'Aisha': 18}
SPECIALITY = {'Hardware': {'Liam': 40}, 'Security & Access': {'Aisha': 40}, 'Network & Connectivity': {'Priya': 34},
              'Software & Applications': {'Michael': 30}, 'Data & Reporting': {'Sarah': 44}}

PRODUCT = {'Microsoft Office 365': 'Microsoft 365', 'Bloomberg Terminal': 'Bloomberg Terminal',
           'Salesforce CRM': 'Salesforce CRM', 'SAP Finance': 'SAP Finance', 'Trading Terminals': 'Dealer Board'}
SERVICE = {'Trading Terminals': 'Trading Floor Support', 'Password Reset': 'Access Management',
           'Account Lockout': 'Access Management', 'New User Provisioning': 'Access Management',
           'MFA & Token Setup': 'Access Management', 'Data Access Permissions': 'Access Management'}

# (title, what the employee wrote) by category and subcategory.
ISSUES = {
    'Hardware': {
        'Laptop & Desktop': [
            ('Laptop will not wake from sleep', 'The screen stays black when I open the lid. I have to hold the power button to restart it.'),
            ('Battery drains in under two hours', 'My laptop used to last most of the day on battery. It now dies before lunch.'),
            ('Laptop is very slow after start-up', 'It takes about ten minutes before I can open anything in the morning.'),
            ('Docking station stopped working', 'Nothing connects when I dock my laptop: no screens, no keyboard and no network.'),
        ],
        'Monitors & Peripherals': [
            ('Keyboard keys sticking', 'Several keys on my keyboard stick or repeat. Please send a replacement.'),
            ('Monitor has a line down the middle', 'There is a thin vertical line on my left monitor. It is there with any laptop.'),
            ('Headset microphone not working', 'People cannot hear me on calls. The headset works for sound only.'),
        ],
        'Printers & Scanners': [
            ('Printer jams on every second page', 'The printer beside the kitchen jams on almost every job today.'),
            ('Scan to email not arriving', 'I scan to my own email address and nothing arrives, not even in the junk folder.'),
        ],
        'Mobile Devices': [
            ('Work phone will not charge', 'My work phone no longer charges with any cable.'),
            ('Email missing on new work phone', 'My new phone is set up but the company mailbox does not appear.'),
        ],
        'Trading Terminals': [
            ('Dealer board handset has no sound', 'The left handset on my dealer board has no sound in either direction.'),
            ('Trading desk screen goes blank', 'The top screen on my desk goes blank for a few seconds several times an hour.'),
        ],
    },
    'Software & Applications': {
        'Microsoft Office 365': [
            ('Excel closes when opening a large file', 'Excel closes without an error when I open the monthly workbook.'),
            ('Teams will not share my screen', 'When I share my screen in Teams, others see only a black window.'),
            ('Word documents open as read-only', 'Every document from the shared folder opens as read-only since this morning.'),
            ('Outlook search finds nothing', 'Search in Outlook returns no results, even for emails I received today.'),
        ],
        'Bloomberg Terminal': [
            ('Bloomberg login loops back to the start', 'After I confirm on the B-Unit, Bloomberg goes back to the login screen.'),
            ('Bloomberg alerts not arriving', 'My price alerts stopped arriving after the weekend update.'),
        ],
        'Salesforce CRM': [
            ('Cannot save a client note in Salesforce', 'Saving a note on a client record gives an unknown error.'),
            ('Duplicate client records in Salesforce', 'One of my clients now appears three times with different phone numbers.'),
            ('Salesforce dashboard will not load', 'My morning dashboard spins and never finishes loading.'),
        ],
        'SAP Finance': [
            ('SAP session times out while posting', 'I get logged out in the middle of posting and lose what I entered.'),
            ('Vendor missing from the SAP list', 'A vendor we paid last month is no longer in the list.'),
            ('Cannot print a purchase order from SAP', 'The print preview is empty for every purchase order.'),
        ],
        'Internal Portals': [
            ('Expense form will not submit', 'The submit button on the expense form does nothing when I click it.'),
            ('Leave portal shows the wrong balance', 'My balance did not change after my last leave request was approved.'),
        ],
    },
    'Network & Connectivity': {
        'VPN & Remote Access': [
            ('VPN will not connect from home', 'The VPN stops at 80 percent and then times out. My home internet works.'),
            ('Remote desktop very slow', 'There is a delay of several seconds on every click when I work remotely.'),
        ],
        'WiFi & LAN': [
            ('No WiFi on the third floor', 'Nobody at our desks on the third floor can connect to the office WiFi.'),
            ('Network socket at my desk is dead', 'My desk socket stopped working after the furniture was moved.'),
        ],
        'Email & Outlook': [
            ('Emails to a client keep bouncing', 'Every email to one client comes back with a delivery error.'),
            ('Mailbox is full', 'I can no longer send email because my mailbox is full.'),
        ],
        'Video Conferencing': [
            ('No sound in the large meeting room', 'People on the call can hear us but we cannot hear them.'),
            ('Meeting room screen will not connect', 'The screen shows no signal with any laptop we try.'),
        ],
        'Internet Access': [
            ('A supplier website is blocked', 'I need a supplier website for work and it is blocked for me.'),
        ],
    },
    'Security & Access': {
        'Password Reset': [
            ('Forgot my password after a holiday', 'I am back from leave and cannot remember my password.'),
            ('Password reset link has expired', 'The reset link in my email says that it has expired.'),
        ],
        'Account Lockout': [
            ('Account locked after several attempts', 'My account is locked and I have a client call in half an hour.'),
            ('Account keeps locking by itself', 'My account locks several times a day although I type the right password.'),
        ],
        'New User Provisioning': [
            ('New starter needs an account on Monday', 'A new colleague starts on Monday and needs an account, email and our shared folders.'),
            ('Temporary account for an auditor', 'Our auditor needs an account for two weeks with read access only.'),
        ],
        'MFA & Token Setup': [
            ('Sign-in codes are not accepted', 'The six-digit code from my phone is refused every time.'),
            ('Need a hardware token', 'I do not have a work phone, so I need a token for signing in.'),
        ],
        'Data Access Permissions': [
            ('Access to the team folder', 'I moved to a new team and cannot open their shared folder.'),
            ('Remove access for a former colleague', 'A colleague left last week and still appears in our folder permissions.'),
        ],
    },
    'Data & Reporting': {
        'Power BI & Reports': [
            ('Report shows last week\'s numbers', 'The sales report has not refreshed since last week.'),
            ('Add a filter by branch to a report', 'Please add a branch filter to our weekly report.'),
        ],
        'Excel & Macros': [
            ('Macro stops with an error', 'The month-end macro stops at the third step with an error message.'),
            ('Pivot table not updating', 'The pivot table keeps the old values after I refresh it.'),
        ],
        'Database Access': [
            ('Read access to the reporting database', 'I need to read the reporting database for a one-off analysis.'),
        ],
        'Data Export Requests': [
            ('Export of closed accounts', 'Please export the accounts closed last quarter to a spreadsheet.'),
        ],
        'SharePoint & OneDrive': [
            ('OneDrive stopped syncing', 'OneDrive shows a red cross and my files have not synced since yesterday.'),
            ('Restore a deleted SharePoint file', 'Someone deleted our project plan. Can it be restored?'),
        ],
    },
}
REFRESH_ISSUES = [
    ('Replacement laptop has not arrived', 'My replacement laptop was due on Monday and I have heard nothing since.'),
    ('Files missing on my new laptop', 'I moved to the new laptop today and my Documents folder is empty.'),
    ('New laptop is missing my software', 'Three of the programs I use every day are not installed on the new laptop.'),
    ('New laptop will not join the network', 'The new laptop connects to WiFi at home but not in the office.'),
    ('Old laptop still waiting to be collected', 'I have had my new laptop for two weeks and the old one is still at my desk.'),
]

NOTES = {
    'Hardware': ['Checked it at the desk. A part needs replacing and it is ordered.', 'Swapped the unit and tested it with the user.',
                 'Updated the drivers and firmware. Watching it for an hour.'],
    'Software & Applications': ['Reproduced it on a test machine. Repairing the installation now.', 'Cleared the local cache and reset the profile.',
                                'The last update caused this. Rolled it back for this user.'],
    'Network & Connectivity': ['The access point needed a restart. The signal is back to normal.', 'Collected the logs and changed the connection profile.',
                               'A cable had come loose in the floor cabinet. Reconnected it.'],
    'Security & Access': ['Checked who they are and reset the account.', 'The data owner approved it. Access is in place.',
                          'Removed an old saved password that kept locking the account.'],
    'Data & Reporting': ['The overnight refresh had failed. Ran it again and checked the totals.', 'Made the change and asked the user to check the figures.',
                         'Restored it from yesterday\'s backup.'],
}
LATE_NOTES = {
    'Hardware': ['The replacement is out of stock. The supplier expects it this week.', 'Three laptops arrived today for nine people. Going by the date raised.'],
    None: ['Waiting for the vendor to answer.', 'This needs a change outside office hours, so it will take longer than promised.'],
}
FEEDBACK = {
    5: ['Quick and friendly. Thank you!', 'Solved in one call.', 'Great help, thank you.'],
    4: ['Good service, thanks.', 'Fixed, though I had to ask once for an update.'],
    3: ['It works now, but it took a while.', 'Fine in the end.'],
    2: ['Took much longer than promised.', 'I had to ask for updates twice.'],
    1: ['Nobody told me about the delay.', 'I could not work properly for days.'],
}


def _pick(dice, weights):
    return dice.choices(list(weights), list(weights.values()))[0]


def _month_start(day, back):
    months = day.year * 12 + day.month - 1 - back
    return day.replace(year=months // 12, month=months % 12 + 1, day=1)


def _moment(day, hours):
    """`hours` after midnight on a date, on the company's clock."""
    return timezone.make_aware(datetime.combine(day, time.min) + timedelta(hours=hours))


def _raised(dice, months_back, now):
    """When each ticket of one month was raised: mostly in office hours, a few on weekends."""
    today = timezone.localdate(now)
    first, following = _month_start(today, months_back), _month_start(today, months_back - 1)
    days = [first + timedelta(days=n) for n in range((following - first).days)]
    weights = [1 if working_seconds(_moment(day, 0), _moment(day, 24)) else .08 for day in days]
    for day in dice.choices(days, weights, k=MONTHLY[-1 - months_back]):
        moment = _moment(day, dice.triangular(7.5, 18, 10))
        if moment < now - timedelta(minutes=10):         # the rest of this month has not happened yet
            yield moment


def history(now, seed=80):
    """One dict per ticket: who, what, when it was raised, and how much of each target it used."""
    dice = random.Random(seed)
    for back in reversed(range(len(MONTHLY))):
        refresh = back < REFRESH_MONTHS
        for raised in _raised(dice, back, now):
            category = _pick(dice, {**CATEGORIES, 'Hardware': REFRESH_HARDWARE} if refresh else CATEGORIES)
            area, hardware = _pick(dice, AREAS), category == 'Hardware'
            subcategory = dice.choice(list(ISSUES[category]))
            if hardware and refresh and dice.random() < .45:
                subcategory = 'Laptop & Desktop'
                title, text = dice.choice(REFRESH_ISSUES)
            else:
                title, text = dice.choice(ISSUES[category][subcategory])

            chance = LATE[category] if not refresh else REFRESH_LATE if hardware else LATE[category] * 1.2
            late = dice.random() < chance * AREA_LATE.get(area, .95)
            slow_reply = dice.random() < (.09 if refresh else .05)
            fate = dice.random()
            rating = max(1, min(5, round(dice.gauss(3 if late else 4.55, .75)))) if dice.random() < .36 else None
            notes = [dice.choice(NOTES[category])]
            if late:
                notes.insert(0, dice.choice(LATE_NOTES.get(category, LATE_NOTES[None])))
            yield dict(
                raised=raised, area=area, cat=category, sub=subcategory, title=title, descp=text,
                product=PRODUCT.get(subcategory), service=SERVICE.get(subcategory, 'Standard IT Support'),
                source='Email' if dice.random() < .12 else 'Web', priority=_pick(dice, PRIORITIES),
                manager=_pick(dice, {**TEAM, **SPECIALITY[category]}), requester=dice.random(),
                status='Cancelled' if fate < .018 else 'Rejected' if fate < .032 else 'Completed',
                resp=dice.uniform(1.05, 2) if slow_reply else dice.betavariate(1.4, 3.6),
                res=dice.uniform(1.05, 1.9) if late else dice.betavariate(2, 2.6) * .98,
                csat=rating, feedback=dice.choice(FEEDBACK[rating]) if rating and dice.random() < .3 else None,
                notes=notes,
            )
