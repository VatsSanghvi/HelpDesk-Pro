# HelpDesk Pro — Interview Cheat Sheet

Read this in the 5 minutes before an interview. Every answer here is short on
purpose — say the short version first, then only go deeper if they ask a
follow-up. This file gets a new entry at the bottom every time we ship a new
feature, so re-skim it before each interview even if you've read it before.

---

## 30-second elevator pitch (say this if asked "tell me about a project")

> "I built HelpDesk Pro, a full-stack IT ticketing system — Django backend,
> role-based access for Admins, Managers, and Viewers, with a REST API
> underneath two analytics surfaces: an in-app dashboard for the support team,
> and a six-page Power BI report for stakeholders. It's built the way a real
> internal support tool would be — SLA deadlines calculated automatically in
> working hours, an audit trail and an email for every change, and CSV/Excel
> export for ad-hoc analysis."

**Why two dashboards?** This is the follow-up, and it's your best answer in the
whole project — have it ready:

> "They're for different people. Admins and Managers live inside the ticketing
> tool all day, so their dashboard is *in* the app — they're already logged in.
> But a stakeholder who just wants to know if we're hitting SLA shouldn't need
> an account in an internal IT system. Power BI publishes to them directly.
> Same REST layer feeding both, two different audiences."

---

## Core concepts — say it in one line

| Term | One-line definition | How to answer if asked |
|---|---|---|
| **SLA** (Service Level Agreement) | A promised time limit to resolve a ticket, based on how urgent it is. | "There are two promises per priority: how fast we answer and how fast we fix it. On the standard policy a Critical ticket gets a reply in 1 working hour and a fix in 6; a Low one gets 8 and 48. A company can set its own per customer, product or person." |
| **SLA Breach** | A ticket that missed its promised deadline. | "I keep two cases apart: open and already overdue, which needs action today, and finished late, which counts against the on-time figure. Mixing them up is what made my first report wrong." |
| **KPI** (Key Performance Indicator) | A single number that tells you how the operation is doing at a glance. | "The report leads with one: the share of tickets finished on time, against a 90% target. Next to it are open tickets, first reply, time to fix and the rating." |
| **CSAT** (Customer Satisfaction) | A 1-5 rating the customer gives after their ticket is resolved. | "Once a ticket is marked Completed, the person who raised it can rate their experience 1 to 5 and leave optional feedback. I average that, and the report shows how many people rated, because 4.2 from 270 people means more than 4.2 from three." |
| **First Response Time (FRT)** | How long it took before a support agent actually engaged with the ticket — not just got assigned to it. | "I measure the working time from the ticket being raised to the first time a Manager starts on it. I show the median, because one ticket that waited over a long weekend would distort an average." |
| **Turnaround / Time to fix** | Working time from assignment to completion. | "Nights and weekends don't count, so it's fair to the team. The typical ticket takes about 10 working hours. The average says 14, because a few very long ones pull it up." |
| **Median vs average** | The middle value, against the sum divided by the count. | "I use medians for times, since a few extreme tickets move an average but not the middle." |
| **RBAC** (Role-Based Access Control) | Different users see and can do different things based on their role. | "I have three roles — Admin, Manager, Viewer — each with a different queryset and different permissions enforced both in the views and the API." |
| **REST API** | A standard way for other programs (or a frontend) to read/write your data over HTTP. | "I built mine with Django REST Framework — full CRUD on tickets, filtering, search, and dedicated analytics endpoints." |
| **CRUD** | Create, Read, Update, Delete — the four basic things any data-backed app needs to do. | "Every entity — tickets, categories, users — supports all four, with role checks on each." |
| **ORM** (Object-Relational Mapper) | Lets you write Python instead of raw SQL to talk to the database. | "I use Django's ORM — models like `Ticket` map directly to database tables, and querysets like `Ticket.objects.filter(...)` generate the SQL for me." |
| **Foreign Key** | A field that links one database table to a row in another table. | "A Ticket has a foreign key to Category, Subcategory, and to the User who created it and the User it's assigned to." |
| **Migration** | A versioned, auto-generated script that changes the database schema safely. | "Whenever I add a model field, Django's `makemigrations` generates a migration file, and `migrate` applies it — so the schema stays in sync with the code, with a full history of every change." |
| **Audit Trail** | A permanent log of who changed what and when. | "My `Worknote` model logs every status change, comment, and field update on a ticket with a timestamp and the user who made it." |
| **Serializer** (DRF term) | Converts a Python/database object into JSON for the API, and back. | "I have separate serializers for the ticket list view (compact) and the ticket detail view (includes the full worknote history)." |

---

## Power BI / data terms

| Term | One-line definition | How to answer if asked |
|---|---|---|
| **Power BI** | Microsoft's business intelligence tool for turning raw data into interactive dashboards. | "I built a dedicated flat JSON feed so Power BI's Web connector can pull ticket data straight from my Django backend and refresh on demand." |
| **DAX** | The formula language Power BI uses for calculated fields (like Excel formulas, but for dashboards). | "Every figure is a measure, so it recalculates for whatever the reader filters to. The chart titles are measures too: 'Hardware: 59% of late tickets' rewrites itself when the filter changes." |
| **Data refresh** | Re-pulling the latest data from the source into the report. | "Since my feed hits the live database, refreshing in Power BI instantly reflects any new or updated tickets." |
| **Drillthrough** | Clicking a chart element to jump to a detail page filtered to just that item. | ⚠️ **Not built — do not claim it.** If asked: "Not needed here: the ticket numbers on the Today page are links that open the ticket itself in the app." |
| **Cross-filtering** | Clicking a bar in one visual filters every other visual on the page. | "It's on by default in Power BI, and I left it on — clicking a category filters the whole page to that category." |
| **Slicer** | An on-canvas filter control the user interacts with. | "Three at the top of each page: period, business area and priority. They're synced, so you choose once and it holds on every page. I cut it from five to keep the pages calm; status and assignee have pages of their own now." |
| **Semantic model** | The data layer underneath a Power BI report: tables, relationships and measures. | "A Tickets table from my API, plus a Calendar and a small Period table. Tickets link to the Calendar twice: by the day they were raised, which is the active link, and by the day they were finished, which measures switch on with `USERELATIONSHIP`. There are 154 measures; most of them write the headings and labels." |
| **PBIP** | Power BI Project format — saves the report as plain-text JSON instead of a binary .pbix. | "It means the dashboard is version-controlled in Git next to the Django code, and every visual change is a reviewable diff." |
| **Flat/denormalized data** | Data with foreign keys already resolved into plain readable values, instead of IDs. | "My Power BI feed flattens `category`, `assigned_to`, etc. into plain text, since Power BI's JSON parser handles flat data far better than nested objects." |

---

## ⚠️ The honesty trap — read this every time

**The data is made up.** The company, the people and all of the 2,500-plus tickets come from
a script (`seed_data`). The trends in the report are ones that script put there
on purpose. So never say "I found that hardware was late at a real company."

**Say this instead, and say it before they ask:**

> "The company is fictional. I generated a year of realistic tickets, with a
> problem hidden in them, to prove the report would lead someone to it. What's
> real is the model, the measures and the habit of checking them against the
> raw data."

**Do that check yourself once, so it's true when you say it (5 minutes):**
click **Refresh** in Power BI, then on the Tickets page click **Excel**. Filter
Status to Completed, and Resolved At to after today's date three months ago (on
25 December, that is after 25 September). Divide the tickets with "No" under SLA
Breached by all of them. It should match **Finished on time** on the Overview.

Volunteering this is a *strong* move. Interviewers remember candidates who are
exact about what they did and didn't do — it reads as trustworthy, not weak.

---

## Power BI — how to talk about it

**If they ask what's in the report:**
> "Six pages, and each one answers a question. Overview: do we finish on time,
> and if not, why? Today: what needs attention right now? Then Deadlines,
> Demand, Team and Satisfaction for the detail. Each page opens with one
> sentence worked out from the data, so a manager gets the answer before
> looking at a single chart."

**Your strongest answer — the number that was wrong:**
> "My first version said 90% of tickets were finished on time. A check against
> the raw tickets gave 75%. The formula only looked at tickets that were
> *open* and overdue, so a ticket finished two days late counted as fine
> the moment it was closed. I moved the rule into one place that the website,
> the exports and Power BI all share, and wrote tests for it. The lesson was
> that a dashboard can look perfect and still be wrong, so I check it against
> the raw data."

Why this lands: it's a data-quality story with a number, a cause and a fix.
That is the job of an analyst.

**Second strong answer — walk through the finding:**
> "On-time work is about 85%, under the 90% target, and it was 92% the quarter
> before. The Overview says why: hardware is more than half of the late
> tickets, and requests for it are up by about half since a laptop refresh
> started. Go one level deeper and hardware for Retail Banking is only 65% on
> time. So the action isn't 'work faster', it's 'look at the laptop refresh in
> that one department'."

Practise clicking through it: Overview, then Deadlines, then choose Retail
Banking. The figures move a little with the date, so read them off the screen.

**Third strong answer — designing for the reader:**
> "I use three colours. Dark for the main thing, stone for the rest, and orange
> only where something is late or under target. If everything is colourful,
> nothing stands out. Here your eye goes straight to the problem."

**If they ask about the calendar table:**
> "A period on the report counts back from the date of the data, not from
> today's date, so an old copy still compares fair periods. 'Was' always means
> the same length of time just before."

**If they ask why PBIP instead of .pbix:**
> "A .pbix is a binary blob — you can't diff it, so a dashboard in Git is just
> an opaque file that changes size. PBIP writes the report as plain-text JSON,
> so the report lives in the same repo as the Django code and every change is
> reviewable."

**If they push on trade-offs:**
> "Import mode, not DirectQuery — so the report shows data as of the last
> refresh, not live. For a dataset this size that's the right call; DirectQuery
> would put a query on my Django API for every visual interaction. If this were
> millions of tickets I'd revisit it."

---

## Likely follow-up questions

**"What was the hardest part of this project?"**
> "Getting every screen to give the same answer. 'Open' and 'late' were worked out in several places, each slightly different, so the website said 16 open tickets and Power BI said 17. I moved the definition into one place that everything calls, and now they can't disagree."

**"How would you scale this to more users?"**
> "Today it's SQLite, and with 10,000 tickets the dashboard still opens in well under a second. For a bigger company I'd move to PostgreSQL. The code goes through Django's ORM, so that's mostly a settings change plus testing. Each customer gets their own copy, so one company's growth never slows down another."

**"Why did you separate the Power BI endpoint from the main API?"**
> "The main API uses session-based auth, which Power BI's scheduled refresh can't use interactively. So I built a separate flat endpoint secured with a single key from environment variables, meant specifically for reporting tools."

**"Did you use AI to build this?"**
> "Yes, Claude Code, and the commit history says so. I decided what it should do and for whom, set the rules, and checked the results. I can walk you through any part of it."

Say the last sentence only once you have clicked through every page yourself.

**"What would you add next?"**
> "Hosting. Each customer gets their own copy, so next is a set-up that takes minutes instead of an afternoon, on PostgreSQL with a backup every night. After that, signing in with the company's own Microsoft account, because no IT team wants one more password to manage."

**"How do you make sure nobody gets the same warning twice?"**
> "Each ticket remembers which deadline it was last warned about. The program marks the ticket and writes the message in one database step, and the mark only succeeds once. So even if two copies run at the same moment, one of them finds the deadline already taken. When the priority changes there's a new deadline, and that one counts again."

The word for this is **idempotent**: doing it twice has the same effect as doing it once.

**"Tell me about a problem you found before your users did."**
> "I added a second program that writes to the same database as the website, so I ran both at full speed to see what happens. Approving a ticket failed 71 times out of 78 with 'database is locked'. SQLite lets a transaction start by reading, and then refuses its write if another program got there first. In a real office it would have been a rare, random error, the kind support can never reproduce. One setting makes each program wait for its turn. The same test then ran without a single failure, and it's an automatic test now."

Why this lands: you went looking, you have a number before and after, and you can say why it happened.

**"Which rule did you find hardest to get right?"**
> "What counts as a working day. I wanted a customer to choose their province and get the right public holidays for any year. Easter moves, Victoria Day is the Monday before 25 May, and Yukon has a day nobody else has. I wrote the rules down once and compared 35 years of dates for all 13 provinces and territories with a public library: over 4,000 dates, no differences."

---

## The UI redesign — how to talk about it

*This is the story of the first redesign (September 2026). The look has changed
twice since, and Bootstrap is gone. The thinking still holds, so tell it as "my
first redesign".*

If they ask about the redesign, **do not say "I made it look nicer."** That
invites "so, a colour change?" Lead with a problem you found and fixed.
Screenshots to pull up: `docs/ui-before/03-ticket-list.png` next to
`docs/ui-after/03-ticket-list.png`.

**Your strongest answer — the badge collision:**
> "Status and priority badges shared one visual language — both were tinted
> pills. In a dense table they sit in adjacent columns, so a red 'Rejected'
> status and a red 'High' priority read as the same kind of object. I split
> them by shape rather than by adding more colours: statuses became outlined
> pills with a dot, priorities became solid chips with a directional rank
> glyph. Now they can't be confused even where they share a hue — and because
> the glyph carries the rank, it still works for a colour-blind user."

Why this lands: it's a *systems* answer. You identified an ambiguity, and
solved it with structure instead of reaching for another colour.

**Your second answer — untriaged as a real state:**
> "Priority is null until an Admin triages a ticket, so a freshly-raised
> ticket genuinely has no priority. The old UI rendered that as a bare
> em-dash, which reads as 'no data' rather than 'not decided yet' — you
> couldn't tell an untriaged ticket from a rendering glitch while scanning.
> I gave it its own treatment: an 'Untriaged' chip with a dashed border,
> because dashed signals provisional. It's a real state in the data model
> that had no visual representation."

Why this lands: you found a gap between the **data model** and its **visual
representation**. That's analyst thinking, not decoration. Point at
TKT000010 and TKT000015 in the before screenshot — they show the bare dash.

**If they ask how you produced the design:**
> "I used Google Stitch to generate a design system from a written brief, then
> hand-ported the *tokens* — colour, type scale, spacing, elevation — into the
> stylesheet rather than its markup. Stitch emits standalone Tailwind; my app
> is Django templates with Bootstrap, so the markup wouldn't transfer. Porting
> tokens meant the change was one stylesheet rewrite plus four small template
> edits instead of a rebuild."

**If they push on trade-offs** (good sign — they're testing honesty):
> "Rows got slightly taller. Priority chips carry more padding and long
> category names wrap, so the table shows about 19 rows a screen instead of
> 25. For a tool someone scans for eight hours that's a real cost, and I'd
> revisit it if density mattered more than badge clarity."

Never claim it was free. Naming the trade-off you accepted is what separates
someone who designed a thing from someone who decorated one.

---

## Recently added (most recent first)

Keep this section updated every time a feature ships — it's your "what's new"
answer if an interviewer has seen this project before or asks what you've
been working on lately.

- **2026-12-25** — Built what buyers ask for first. Files on tickets, checked
  by their content and served only to people who may see the ticket. A settings
  page with the company's name, logo, working hours and province, which brings
  its public holidays. Warnings by email before a deadline is missed, sent by
  a program that runs beside the site. Found and fixed a flaw that could lose
  an email. The test count went from 239 to 343.

- **2026-12-25** — Got it ready to show customers. Found and fixed a wrong
  on-time figure (90% reported, 75% true), rebuilt the Power BI report as six
  question-led pages in three colours, and generated a year of demo tickets.
  Redesigned the ticket emails so the field that changed stands out, and made
  every change send one. Added notes that only the IT team can see. Moved every
  ticket step into one shared module, closed the security gaps an audit found,
  and took the test count from 112 to 239.
  Full list in `docs/CHANGELOG.md`.

- **2026-09-11** — Rebuilt the Power BI report end to end. Went from three
  pages of unfiltered visuals on the stock theme to four pages on a shared
  1280×720 grid — Overview, SLA & Aging, Category Deep-Dive, and a new Agent
  Workload page — with five slicers repeated on every page so the report
  filters as one. Fixed a broken theme registration that meant the custom
  palette had never actually loaded, removed an accidental drillthrough
  filter that had turned the landing page into a drillthrough target, and
  converted a table that was rendering headers with no rows. Audited the
  source data and found `csat_rating` / `first_response_at` empty on all 32
  tickets, so those visuals came out rather than shipping blank — see the
  honesty-trap section above. Report is stored in PBIP format and
  version-controlled in the repo.

- **2026-11-11** — Product redesign. Rebuilt every screen as a "triage
  board": priority as a numbered square and a waiting clock on every open
  ticket showing how much of its SLA window is used. The dashboard leads with
  a sentence instead of KPI tiles, employees get a progress line per ticket,
  and navigation moved to a top bar. Removed Bootstrap, jQuery and all CDNs,
  so the app makes no outside requests. Added 27 tests. Write-up in
  `docs/UI_PRODUCT_REDESIGN.md`.

- **2026-09-09** — Full UI redesign. Rebuilt the badge matrix so status and
  priority can't be confused (outlined pills vs solid chips with rank
  glyphs), gave untriaged priority a real visual state instead of a bare
  em-dash, replaced the flat 14px type scale with a proper hierarchy, moved
  from corporate blue to slate + teal, and swapped 20 emoji for Material
  Symbols. Design system generated with Google Stitch, tokens hand-ported
  into `main.css`. Before/after in `docs/ui-before/` and `docs/ui-after/`;
  full write-up in `docs/UI_REDESIGN.md`.

- **2026-09-03** — Added CSAT rating (1-5 + feedback) captured from the
  ticket creator once a ticket is Completed, and First Response Time
  (time until a Manager first actively engages with a ticket, not just gets
  assigned it). Both now feed the analytics dashboard KPIs and the Power BI
  export. Added a personal "My Tickets" queue (distinct from the full
  all-tickets table) for every role, and bulk actions (reject/delete for
  Admin, mark-completed for Manager) on the ticket list.
