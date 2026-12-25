# Changelog

Every entry here is written for interview storytelling, not just as a commit
log: what changed, why it mattered, and what problem it solved. Newest first.

## [v4.1] — 2026-12-25 — What buyers ask for first

**Why:** Three things a company expects from a help desk before it pays for
one: send a screenshot, set up its own name and hours, and hear about a
deadline before it is missed instead of after.

**Files on tickets**

- Choose files, paste a screenshot, or send them by email. The old way was a
  phone call: "can you tell me what the message says?"
- A file is somebody else's data, so nothing about it is trusted. Its ending
  must be on a short list and its first bytes must agree. On the disk it has a
  random name and no ending, no web address leads to that folder, and every
  opening checks again that this person may see the ticket.
- Files follow the rules of the note they came with: one on an "Only IT" note
  is never shown, named or served to the employee.
- Emails name the files but do not carry them, so a file never leaves the
  company's own server with an email.
- Signature logos in emails are left out. A picture counts as a logo when the
  text of the email shows it and it is small.

**Company settings**

- One page where an Admin puts in the name, logo, working hours, time zone and
  days off. These used to be lines in a file on the server, so a customer had
  to ask for every change.
- Choose a province and its public holidays are days off, this year and every
  year after. The dates are worked out, not typed in. They were checked against
  a public holiday library for all 13 provinces and territories over 35 years:
  4,130 dates, none different.
- Working hours can start on the half hour. Until now 08:30 was not possible.
- Deadlines already given do not move when the hours change, the same promise
  an SLA policy makes.
- Every page, email, export and the Power BI feed ask one place for these
  settings (`vats/company.py`), and it is read once for each page.
- Nine forms repeated the same lines for a field with its label, help and
  error. They share one template now, which also links each hint to its field
  for screen readers.

**Deadline warnings**

- The manager on a ticket hears when a quarter of its time is left. Once the
  deadline has passed, every Admin hears too. Until now a missed deadline was
  only noticed by someone who happened to look.
- Made so that people keep reading them. Each deadline is told about once, and
  whatever is found at the same moment is one email per person, the most urgent
  first. An Admin can switch the warnings off.
- An email names the moment ("due Fri 25 Dec, 15:00"), because a countdown is
  wrong by the time somebody reads it.
- `python manage.py background` is one program for the work that goes on when
  nobody has the site open: these warnings and the support mailbox. The
  settings page says so when it is not running, because nobody notices
  warnings that never come.

**Two flaws found in reading the mailbox**

- An email was marked as read before it was a ticket, so a crash in between
  lost it. Now it becomes a ticket completely or not at all, and is marked
  afterwards.
- The mail server did not have to prove who it was before it got the password.

**When something goes wrong**

- A missing page, a form that was open too long and a fault in the program each
  have a page that says what happened and what to do. A live site used to show
  the framework's bare text.
- A fault is written to the console with its time, on a live site too. Before,
  it left no trace there.
- With the site and the background program writing at the same time, SQLite could
  stop one of them halfway with "database is locked". Under a load far above any
  office's, approving a ticket failed 71 times out of 78. Now each waits for its
  turn, and the same test fails 0 times.

**Demo data and pictures**

- A demo ticket could say it was last updated hours before its latest note. The
  time now comes from its own history.
- `docs/screenshots/` shows the app as it looks today.

**Tests**

- 343, up from 239. For the warnings, every rule in the code was also broken on
  purpose to see that a test fails. That found two rules no test was watching.
- The new program was run against a real mail server, and picked up again by
  itself after the connection was cut.
- The running site was attacked over the network with the files, the logo and
  the settings: 56 attempts, none got through.

---

## [v4.0] — 2026-12-25 — Ready to show customers: true numbers, a new Power BI report, new emails

**Why:** The goal is now to sell HelpDesk Pro as a subscription, starting in
Canada. A client who checks one figure by hand and finds it wrong stops
trusting the rest, so the numbers came first, then everything a client sees.

**The numbers**

- **The on-time figure was wrong.** Power BI called a ticket late only while it
  was open and overdue, so a ticket finished two days late counted as fine. On
  fresh demo data the report said 90% on time and the truth was 75%.
- Open, on time and late are now decided in one place (`vats/querysets.py`).
  The website, the exports, the API and the report all use that answer.
- **Deadlines count working hours,** skipping nights, weekends and holidays, in
  the company's own time zone. A 4-hour ticket raised on Friday at 17:00 used
  to be late by 21:00 the same night.
- Reply and turnaround times show the typical (middle) value. In the demo data
  the average ticket takes about 14 hours, but the typical one takes 10:
  a few very long tickets pull the average up.

**The Power BI report, rebuilt**

- Six pages, each answering one question and led by a sentence worked out from
  the data: Overview, Today, Deadlines, Demand, Team, Satisfaction.
- Three colours. Orange appears only where something is late or under target.
- The demo data went from 30 tickets over 24 days to over 2,500 covering a year,
  with a real story in it, so trends have something to show.

**Emails**

- New design, and the field that changed stands first in a highlighted panel
  with the old value beside it.
- Bulk actions, notes, priority changes and tickets raised through the API used
  to send nothing. Every change now sends an email until the ticket is closed.
- Sending happens in the background. Approving a ticket used to wait for the
  mail server to answer, which takes a second or two, and is now instant.
- The made-up people in the demo data never get a real email, because somebody
  else could own their company's web address. For a demo, `EMAIL_ALL_TO` brings
  every email to one inbox instead.

**Reusable code**

- Every step a ticket can take lives in `vats/workflow.py`. The pages, the bulk
  actions, the API and the support mailbox call the same functions, which is
  what fixed the missing emails for good.
- With 10,000 tickets the ticket list opens about 4 times faster.

**Notes only IT can see**

- Every note is emailed now, so the IT team needed a place to talk that the
  employee does not read. One tick box, "Only IT can see this", keeps a note off
  the employee's page, bell, emails and API answers. Answering such an email
  keeps the answer inside IT too.
- The reason for a transfer is always kept inside IT. It used to be shown to the
  person who raised the ticket.

**Security and people**

- One sign-in page with one limit on wrong passwords, counted per person first,
  so one person's typing mistakes no longer lock out the whole office.
- Admins can edit any account and switch off the access of someone who leaves.
- Categories and people with tickets can no longer be deleted together with
  those tickets, and a ticket number is never used twice.
- Pages run only the site's own scripts, exports are safe to open in Excel, and
  a live site refuses to start with the example keys.

**Also**

- The dashboard fits a 1280-pixel laptop screen without cutting off columns.
- WhatsApp messages through Twilio are switched off and every trace of an
  account is gone. The code stays, commented, until a customer asks for it.
- 239 tests, up from 112. Four of them check the Power BI files against each
  other and against the feed, without needing Power BI.

---

## [v3.1] — 2026-11-16 — Stakeholder round one: email, transfer, TAT, third category level

**Why:** First review by the stakeholder. The requests were about the
basics of running a desk: get tickets in by email, tell people when a
ticket is assigned, let it move between people, and measure how long the
work took.

- **Tickets by email.** `fetch_mail` reads the support mailbox. A known
  sender's email becomes a Pending ticket and is confirmed by email; a reply
  carrying the ticket number becomes a note; anyone else is held for an
  Admin. The category is read from the email's wording when it names one.
- **Assignment emails** to the assignee and the requester, plus emails on
  transfer, rejection and cancellation. All ticket email now goes through
  one template and one helper.
- **Transfer** as its own action with an optional reason. Only the owner or
  an Admin can do it, and a Manager can no longer edit someone else's ticket.
- **Turnaround time** measured from assignment to completion in working
  hours (09:00 to 18:00, Monday to Friday, configurable), shown in minutes.
- **Third category level** (Detail), optional, with a category tree on the
  dashboard. The Admin can now set or correct the category at triage.
- **Dashboard:** per-person open, resolved, total and average TAT; tickets
  by status.
- Rejections are now recorded in the ticket history.
- 43 tests.

---

## [v3.0] — 2026-11-11 — Product redesign: the triage board

**Why:** The goal changed from "a portfolio project" to "something a business
would pay for". A buyer watching a demo should think two things in the first
ten seconds: *this team is in control* and *my staff could use this today*.
The previous UI was a tidy admin template (dark sidebar, white KPI cards,
tinted icon tiles) and said neither.

- Rebuilt every screen around one idea: an emergency-department triage board.
  Priority is a numbered square, and every open ticket carries a **waiting
  clock** showing how much of its SLA window is used.
- The Admin dashboard now opens with a sentence, not six KPI tiles, followed
  by open tickets most urgent first, tickets waiting for triage, and team
  workload with late counts per person.
- Employees get a dashboard that actually works for them: each ticket on a
  five-step progress line. (Before, the Viewer dashboard called an analytics
  API that Viewers are not allowed to use, so its cards stayed empty.)
- Navigation moved from a sidebar to a top bar, freeing the full width for
  the ticket table. The personal queue and status filters became controls on
  the ticket page rather than separate menu entries.
- Removed Bootstrap, jQuery, Popper and three CDNs. Fonts, icons, styles and
  Chart.js now ship with the app: it makes no outside requests.
- Works on a phone: ticket tables become stacked blocks through container
  queries, and the navigation collapses into a menu.
- The seed command now dates tickets relative to now (`seed_data --retime`),
  so a demo shows a working desk rather than 12 tickets a month overdue.
- The ticket list now opens in order of urgency: tickets on the clock by
  deadline, then untriaged ones longest-waiting first, then closed ones. It
  used to be newest-first, which buried breached tickets mid-page.
- Added a test suite (27 tests): the SLA clock, the dashboard summary, the
  list order, and every screen for every role.
- Fixed along the way: deleting a subcategory crashed on redirect; the SLA
  due time was shown in a different time offset from created and updated;
  assignee dropdowns listed email addresses instead of names.

Designed with the Impeccable plugin for Claude Code. The owner chose the
direction from five rendered options.

**Files touched:** `static/css/main.css` (rewritten), `static/js/app.js`,
`static/fonts/`, `static/vendor/`, every file in `templates/`,
`vats/dashboard.py` (new), `vats/models.py`, `vats/forms.py`,
`vats/templatetags/ui_extras.py`, `vats/context_processors.py`,
`vats/management/commands/seed_data.py`, `vats/tests.py`,
`registration/views.py`, `registration/forms.py`, `PRODUCT.md`, `DESIGN.md`.

---

## [v2.2] — 2026-09-03 — CSAT, First Response Time, My Tickets, Bulk Actions

**Why:** After analytics/SLA tracking (v2.1) was in place, the two obvious
gaps left were "did the customer actually think we did a good job?" (no
satisfaction signal existed) and "how fast did we actually start working on
this?" (only total resolution time was tracked, which hides a ticket that
sat untouched before someone picked it up).

- Added `csat_rating` (1-5) and `csat_feedback` to `Ticket`. The ticket
  creator can rate their experience once the ticket is marked Completed.
  Feeds a new "Avg CSAT Rating" dashboard KPI and the Power BI export.
- Added `first_response_at` / `first_response_time_hours` to `Ticket`,
  auto-stamped the first time a Manager moves a ticket past "Assigned"
  (mirrors the existing `resolved_at` auto-stamp pattern). Feeds a new
  "Avg First Response Time" dashboard KPI.
- Added a personal **My Tickets** queue (`/my_tickets/`), distinct from the
  full role-wide table: Admin sees tickets pending their approval, Manager
  sees their open assigned tickets, Viewer sees their own open tickets.
- Added **bulk actions** to the ticket list: Admin can bulk Reject or Delete
  selected tickets, Manager can bulk mark selected In-Progress tickets
  Completed.
- Tagged the pre-existing codebase `v2.1-pre-csat-frt` before this work
  started, so there's a clean git reference point for "before" in interviews.

**Files touched:** `vats/models.py`, `vats/views.py`, `vats/urls.py`,
`vats/serializers.py`, `vats/api_views.py`, `vats/powerbi_views.py`,
`templates/vats/ticket_detail.html`, `templates/vats/ticket_list.html`,
`templates/registration/home.html`, `templates/base.html`,
`vats/migrations/0002_*.py`.

---

## [v2.1] — Analytics Dashboard, SLA Tracking, REST API (retroactive entry)

**Why:** The original ticketing app had no way to answer "how are we doing?"
— no dashboard, no SLA concept, no API for exporting data anywhere. This
upgrade turned it from a pure CRUD ticketing tool into something with actual
reporting value, which is what makes it relevant to a Data/Business Analyst
role rather than just a web dev portfolio piece.

- Added Django REST Framework: full CRUD API, filtering, search, and CSV/
  Excel export endpoints (`vats/api_views.py`, `vats/serializers.py`).
- Added `due_by` (SLA deadline, auto-set from priority on creation) and
  `resolved_at` (auto-set on close) to `Ticket`, plus `is_sla_breached` and
  `resolution_time_hours` computed properties.
- Added a live analytics dashboard: KPI cards, 7-day ticket volume chart,
  priority breakdown, category breakdown, team workload (Chart.js).
- Added a dedicated flattened Power BI feed (`vats/powerbi_views.py`),
  authenticated with a shared secret key since Power BI's scheduled refresh
  can't use session cookies.
- Moved Twilio WhatsApp credentials out of hardcoded values in `models.py`
  into environment variables — the originals had been committed in plain
  text to a public repo.

**Note:** this upgrade happened before the current git history began (the
very first commit in this repo already contains it), so there's no git tag
for the true "before" state — only this written record and the original
project report ([`report/HelpDesk_Pro_Project_Report_Final.pdf`](report/HelpDesk_Pro_Project_Report_Final.pdf)) document it.

---

## [v1.0] — Original Ticketing App

Django ticketing system: three roles (Admin/Manager/Viewer), ticket
lifecycle (Pending → Assigned → Scoping → In Progress → Completed), work
notes as an audit trail, email notifications on create/status-change, and
Twilio WhatsApp alerts. No REST API, no analytics, no SLA concept.
