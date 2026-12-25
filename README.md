# 🎫 HelpDesk Pro — IT Support Ticketing & Analytics System

A full-stack IT helpdesk and ticket management system built with **Django**, with two analytics surfaces on top of it: an in-application operational dashboard for the support team, and a six-page **Power BI** report for stakeholders. Role-based access control, a REST API, automated SLA tracking, and CSV/Excel export.

[![HelpDesk Pro in 30 seconds](brag-output/brag.jpg)](brag-output/brag.mp4)

**▶ [Watch the 30-second demo video](brag-output/brag.mp4)**: an employee raises a ticket, an Admin triages it and its SLA clock starts, the triage board and dashboard, and how the data flows from Django to Power BI. The Power BI pages in it are from the earlier version of the report.

> The Power BI report is stored in **PBIP format** — plain-text JSON, version-controlled in this repository alongside the Django source. Every visual, measure and theme change is reviewable as a diff.

---

## 🚀 Features

### Core
- **Role-Based Access Control** — Admin, Manager, Viewer, each with a different queryset and different permissions
- **Ticket Lifecycle Management** — 7 stages: Pending → Assigned → Scoping → In Progress → Completed (plus Cancelled, Rejected)
- **Work Notes & Audit Trail** — every status change and field update logged with actor and timestamp
- **Files on tickets** — choose a file, paste a screenshot with Ctrl+V, or send it by email. Pictures show on the page; PDF, Office and text files download. Only people who may see the ticket can open its files, and programs are refused
- **Notes only IT can see** — tick one box and a note stays inside the IT team: the person who raised the ticket does not get it on the page, by email or through the API. The reason for a transfer is always kept this way
- **Automated SLA Tracking** — response and resolution deadlines per priority (P1 to P4) from configurable SLA policies per customer, product, service or contact; breach flagged automatically
- **Deadline warnings** — the manager on a ticket hears when a quarter of its time is left, by email and in the bell. Once it is late, every Admin hears too. Each deadline is told about once, and an Admin can switch the warnings off
- **Email for every change** — the person who raised a ticket hears about each step until it is closed: status, priority, assignment, transfer and every note. What changed stands first, highlighted, with the old value beside it, so nobody has to open the ticket to find out
- **Tickets by email** — an email to the support mailbox becomes a ticket, with its files; a reply with the ticket number in its subject is added to that ticket; unknown senders wait for an Admin to accept or dismiss
- **Transfer** — the owner of a ticket (or an Admin) hands it to another Manager with an optional reason; the handover is recorded and emailed
- **Three category levels** — Category, Subcategory and an optional Detail, with counts at every level on the dashboard
- **Turnaround time (TAT)** — working time from assignment to completion, per ticket, and the typical time per person
- **Working-hours deadlines** — deadlines skip nights, weekends, the public holidays of your province and any other day you close, in the company's own time zone
- **Company settings** — an Admin puts in the company's name and logo, working hours, time zone and days off on one page. The name and logo then stand on every page, the sign-in page included, and the emails come from that name
- **People who leave** — an Admin switches their access off, their tickets and history stay, and the Admin is told what they still had open

### Analytics
- **In-app dashboard** — one sentence on what needs attention, every open ticket placed at its deadline, team workload, and charts by day, priority and category
- **Power BI report** — six pages, each led by a sentence that says what is going on *(see below)*
- **CSV & Excel export** — all active filters carry through to the download

### Technical
- **REST API** (`/api/v1/`) — read and create, filtering, search, pagination, analytics endpoints
- **Dedicated reporting endpoint** — flat denormalised JSON feed for BI tools, key-authenticated
- **Secure config** — all secrets in `.env`, never committed
- **Plain words when something goes wrong** — people read what happened and what to do next, and the details go to the server's log

---

## 🖥 The interface

![The Admin's dashboard: every open ticket placed at its deadline](docs/screenshots/dashboard.png)

The app is designed as a **control tower for IT work** (the "Runway" design, see `DESIGN.md`). Graphite ink on warm paper, one vermilion signal for time running out, and urgency drawn by weight of fill: solid ink is overdue, vermilion is the last quarter of a ticket's time, an outline is on track. Priority is a numbered square (P1 Critical, P2 High, P3 Moderate, P4 Low, dashed for Untriaged), and every open ticket carries a **countdown** against its SLA, set in condensed figures beside a gauge that fills as the window is used.

- **Dashboard, per role.** The Admin's opens with one sentence ("4 tickets are past their SLA deadline"), then the **deadline runway**: one lane per priority, every open ticket placed at its deadline, from overdue through "now" to three days out. Below it, the open tickets ordered by urgency, the tickets waiting for triage, and team workload. A Manager sees the same for their own queue. An employee sees each of their tickets on a five-step progress line.
- **Ticket list.** Status tabs with live counts, search, bulk actions, CSV and Excel export. On a narrow screen each row becomes a readable block instead of a table that scrolls sideways.
- **Ticket page.** Progress, description and the audit trail on the left, the facts on the right, and the next action for your role in the header.
- **Nothing loads from outside.** Fonts, icons, styles and charts ship with the app, so it runs on a locked-down network and sends no visitor data to third parties.

| A ticket, with the picture the employee sent along | The email they get, with the change highlighted |
|---|---|
| ![A ticket with its progress, files, notes and deadline](docs/screenshots/ticket.png) | ![An email that highlights what changed on the ticket](docs/screenshots/email.png) |

More pictures: [ticket list](docs/screenshots/tickets.png), [triage](docs/screenshots/triage.png), [what an employee sees](docs/screenshots/employee.png), [on a phone](docs/screenshots/phone.png), [a deadline warning](docs/screenshots/warning.png), [company settings](docs/screenshots/settings.png) and [the sign-in page](docs/screenshots/sign-in.png) with a customer's own name and logo. The company and its tickets are made up.

The reasoning behind the design is in [`docs/UI_PRODUCT_REDESIGN.md`](docs/UI_PRODUCT_REDESIGN.md); the rules it follows are in [`DESIGN.md`](DESIGN.md).

---

## 📊 Power BI Report

Made for people who never open the app: open it, click **Refresh**, and read the sentence at the top of each page. The sentence, the figures and the chart titles are all worked out from the data, so they change with it.

| Page | The question it answers |
|---|---|
| **Overview** | Do we finish on time, and if not, why? |
| **Today** | What needs attention right now? Ticket numbers open the ticket in the app |
| **Deadlines** | Where do we finish late, and by how much? |
| **Demand** | What do people ask for, and when? |
| **Team** | Who is doing what, and who has too much? |
| **Satisfaction** | Are people happy with the help they get? |

Choose a period, a business area or a priority once and it holds on every page. The report uses three colours: ink for the main thing, stone for the rest, and orange only for late or under target.

### How the data gets there

```
Django  →  /api/v1/powerbi/tickets/  →  Power Query  →  Tickets, Calendar and Period tables  →  154 DAX measures
           one row per ticket, needs a key    Import mode
```

Power BI never touches the database. The app decides once whether a ticket is open, on time or late, and the website, the exports and the report all use that answer, so their figures always agree.

### Selected DAX measures

```dax
On time % = DIVIDE([Finished on time] + 0, [Finished on time] + [Finished late])

Detail Overview =
VAR Cause = [Main cause]
VAR Area = [Most affected area]
RETURN
    IF(ISBLANK(Cause), "Nothing was finished late.",
        "Main cause: " & LOWER(Cause) & "." & IF(NOT ISBLANK(Area), " Most affected: " & Area & "."))
```

How to open it, connect it and change the target is in [`powerbi/README.md`](powerbi/README.md).

---

## 🛠 Tech Stack

| Layer | Technology |
|---|---|
| Backend | Python 3.13, Django 5.2 LTS |
| REST API | Django REST Framework 3.18, django-filter |
| Frontend | Django templates, a self-contained CSS design system (no framework), Chart.js 4 shipped with the app |
| Business Intelligence | Power BI Desktop (PBIP/PBIR), DAX, Power Query (M) |
| Database | SQLite |
| Notifications | Email (Gmail or any SMTP server), in-app bell. WhatsApp through Twilio is written but switched off |
| Data Export | openpyxl (Excel), Python `csv` |

---

## ⚙️ Setup

### 1. Clone
```bash
git clone https://github.com/VatsSanghvi/HelpDesk-Pro.git
cd HelpDesk-Pro
```

### 2. Virtual environment
```bash
python -m venv venv
venv\Scripts\activate          # Windows
source venv/bin/activate       # macOS / Linux
```

### 3. Dependencies
```bash
pip install -r requirements.txt
```

### 4. Environment variables
```bash
cp .env.example .env
```
Fill in the secret key, Gmail, and the `POWERBI_API_KEY` used by the reporting endpoint. The rest has sensible defaults for Canada. A live site (`DEBUG=False`) refuses to start while either key is still the example value.

### 5. Migrate and run
```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Visit http://localhost:8000, sign in, and open **Company settings** in the account menu to put in the company's name, logo, working hours and province. Until an Admin saves that page, the values in `.env` count.

The province adds its public holidays, worked out for every year. A company that keeps other days can choose "None" and list its own.

### 6. Demo data (optional)
```bash
python manage.py seed_data
```
Creates a fictional company with 23 users, 5 business areas, 7 SLA policies and a year of over 2,500 tickets, so every report has a trend to show. Thirty of them are hand-written, each showing one case (untriaged, waiting on a response, responded late, nearly due, breached, completed on time or late, cancelled, rejected, transferred, raised by email). `ID_passwords.txt` lists the sign-ins. These made-up people never get a real email; to see what they would get, set `EMAIL_ALL_TO` in `.env` to your own address.

Dates are relative to now, so rebuild the tickets shortly before a demo. This deletes the tickets that are there:
```bash
python manage.py seed_data --reset
```
Add `--showcase-only` for just the 30 hand-written tickets.

### 7. Test accounts with real inboxes (optional)
```bash
python manage.py create_test_users --password "ChooseOne#2026"
```
Creates one Admin, three Managers and one Viewer. Pass your own addresses with `--admin`, `--managers` and `--viewer`; only use addresses you own, because real email is sent to them.

### 8. Deadline warnings and tickets by email
This work has to go on when nobody has the site open. One program does it; keep it running beside the server, in a second terminal:
```bash
python manage.py background
```
Once a minute it warns the IT team about deadlines. To turn emails into tickets as well, fill in `SUPPORT_IMAP_USER` and `SUPPORT_IMAP_PASSWORD` in `.env` first (a Gmail address with IMAP on and a Google App Password), and set `SUPPORT_ALLOWED_DOMAINS` to your company domain to accept tickets only from it. An email that cannot be handled stays unread in the mailbox and is tried again.

**Company settings** says so when this program is not running. It replaces `python manage.py fetch_mail --every 60`, which still works but only reads the mailbox.

### 9. Tests
```bash
python manage.py test
```

### 10. Back up
Two things hold everything a company puts in: the database (`db.sqlite3`) and the folder with the files people add to tickets (`media/`, or `MEDIA_ROOT` in `.env`). Copy both at the same time.

---

## 📡 API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| GET / POST | `/api/v1/tickets/` | List (role-filtered), or create (Viewer only) |
| GET | `/api/v1/tickets/<id>/` | Detail with activity log and files (status changes go through the web workflow) |
| GET | `/api/v1/tickets/export/csv/` | Export filtered tickets as CSV |
| GET | `/api/v1/tickets/export/excel/` | Export filtered tickets as Excel |
| GET | `/api/v1/analytics/dashboard/` | KPI cards + chart data in one call |
| GET | `/api/v1/analytics/report/` | Date-range analytics report |
| GET | `/api/v1/powerbi/tickets/` | **Flat denormalised feed for Power BI** (key auth) |
| GET | `/api/v1/categories/` | Category list with ticket counts |
| GET | `/api/v1/users/managers/` | Active managers for assignment dropdowns |

---

## 👥 User Roles

| Role | Permissions |
|---|---|
| Admin | Create and edit users, switch off access, assign or reject tickets, manage categories and SLA policies, set the company's name, logo and hours, view all data |
| Manager | Handle assigned tickets (Scoping → In Progress → Completed), add work notes, including ones only IT can see |
| Viewer | Raise tickets, track own tickets, comment on own tickets |

---

## 📁 Project Structure

```
├── tickit/                   # Django project config (settings, URLs, security headers)
├── registration/             # Custom User model (email login, role field), people pages, sign-in limits
├── vats/                     # Core ticketing app
│   ├── models.py             # Ticket, Category, Subcategory, Worknote, SLA policies
│   ├── workflow.py           # Every step a ticket can take: saves it, writes its history, tells people
│   ├── mailer.py             # Builds and sends every ticket email
│   ├── sla.py  worktime.py   # Deadlines, and the working-hours arithmetic behind them
│   ├── deadlines.py          # Who is warned about a deadline, and that it happens once
│   ├── company.py            # Whose help desk this is: name, logo, hours and days off, for everything that asks
│   ├── holidays.py           # Public holidays of every province and territory, for any year
│   ├── querysets.py          # The one definition of open, on time and late
│   ├── api_views.py          # REST API and analytics
│   ├── powerbi_views.py      # The feed the Power BI report reads
│   ├── attachments.py        # Which files are accepted, and what they are
│   ├── exports.py            # CSV and Excel
│   └── mailbox.py  inbound.py    # Read the support mailbox, and what each email becomes
├── templates/                # Django templates: top band, dashboard, ticket pages, forms, emails/
├── static/
│   ├── css/main.css          # The design system: tokens, components, responsive rules
│   ├── js/                   # Menus, bulk selection, tooltips, dashboard charts — no framework
│   └── fonts/  vendor/       # Typeface and Chart.js, shipped with the app
├── PRODUCT.md  DESIGN.md     # Who the product is for, and the design system's rules
├── CLAUDE.md                 # Notes for Claude Code sessions (demo logins, database)
├── ID_passwords.txt          # Sign-ins for the fictional demo users (seed_data)
├── docs/
│   ├── INTERVIEW_CHEATSHEET.md    # Concepts, talking points, trade-offs
│   ├── UI_PRODUCT_REDESIGN.md     # The triage-board redesign write-up
│   ├── UI_REDESIGN.md             # The first redesign write-up
│   ├── CHANGELOG.md               # Full version history
│   ├── PROJECT_EVOLUTION.md       # Before/after/next summary table
│   ├── screenshots/               # The app as it looks today
│   ├── ui-product/                # Screenshots from the triage-board redesign
│   ├── ui-before/ ui-after/       # Screenshots from the first redesign
│   └── report/                    # Project report (.docx source + exported .pdf)
├── brag-output/                   # 30-second demo video, its shot plan, and the captures it is built from
└── powerbi/
    └── Ticketing Project Power BI File.pbip   # Power BI report (PBIP, version-controlled)
```

---

## 🔍 What building the report showed

The tickets are made up, but the problems the report uncovered in the app were real:

- **The on-time figure was wrong.** A late ticket stopped counting as late as soon as it was closed, so on fresh demo data the report said 90% when the true figure was 75%. The rule now lives in one place, with tests.
- **Averages hid the usual case.** One ticket that waits three weeks moves an average a lot. Reply and fix times are now medians, in working hours.
- **One total hides where the problem is.** In the demo data 85% of tickets finish on time, but hardware for Retail Banking is at 65%. The Deadlines page exists to make that visible.

---

## 🔐 Security

- **One sign-in page.** Five wrong passwords lock that email address for 15 minutes. A separate, higher limit per network address means one person's typing mistakes never lock out the whole office
- **Roles are checked twice,** in the pages and in the API. People only reach the tickets that concern them
- **Leaving means leaving.** Switching off someone's access signs them out at once
- **Only the site's own scripts run** (Content-Security-Policy), and nothing loads from outside
- **Files are checked and kept out of reach.** The first bytes of a file must match its ending. On the disk it has a random name, nothing serves that folder, and opening a file asks each time whether you may see its ticket. Files are not scanned for viruses
- **Safe exports.** Text that a spreadsheet would run as a formula is exported as plain text
- **Emails that claim to be from an employee** only count when the mail provider confirms the sender. Anything else waits for an Admin
- **The mail server proves who it is** before it gets the mailbox password
- **Keys live in `.env`,** which is never committed. A live site refuses to start with the example keys
- **The Power BI feed has its own key,** since scheduled refresh cannot complete an interactive sign-in

---

## 📄 Licence

© 2026 Vats Sanghvi. All rights reserved. HelpDesk Pro is proprietary software: no part of it may be copied, modified, distributed, hosted or sold without written permission. See [`LICENSE`](LICENSE).

---

*Built as a final-year project, extended with a REST API, an analytics dashboard, and a version-controlled Power BI reporting layer for portfolio use.*
