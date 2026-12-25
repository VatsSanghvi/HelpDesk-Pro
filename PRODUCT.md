# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Primary buyer and user: the in-house IT team of a small or mid-sized company
(roughly 20-500 employees). Confirmed by the owner.

Three roles use the product, each with a different job:

- **Admin** (IT lead): triages every new ticket, sets priority, assigns it to
  an agent, rejects what is out of scope, manages users and categories, and
  watches SLA health across the whole queue.
- **Manager** (IT agent; the code and UI call this role "Manager"): works the
  tickets assigned to them through Scoping, In Progress and Completed, and
  records work notes, including ones only IT can see.
- **Viewer** (employee): raises a ticket, follows its progress, comments on
  it, and rates the resolution.

## Product Purpose

HelpDesk Pro is an internal IT helpdesk: employees raise tickets, the IT team
triages and resolves them against SLA deadlines, and the IT lead sees service
health at a glance. The owner is turning it from a portfolio project into a
product to sell to businesses; success means a business evaluating it sees a
finished, trustworthy tool rather than a student project.

## Positioning

SLA accountability and reporting are built in, not add-ons: every ticket gets
a deadline from its priority, breaches are flagged automatically, every change
is written to an audit trail, and the same data feeds an in-app dashboard, CSV
and Excel export, a REST API, and a Power BI report.

## Operating Context

- Desktop browser at a work desk is the main setting; agents keep the ticket
  queue open through the working day.
- Ticket lifecycle: Pending, Assigned, Scoping, In Progress, Completed, plus
  Cancelled and Rejected.
- Priority is empty until an Admin triages the ticket ("Untriaged").
- Priorities P1 Critical, P2 High, P3 Moderate, P4 Low. Each has a response SLA (raised to first response) and a resolution SLA (first response to completion), set by Admin-managed SLA policies per customer, product, service or contact.
- An email goes out when a ticket is raised and each time it changes (status,
  priority, person or note), with the change highlighted at the top.
- The IT team is warned about deadlines by email and in the bell: the manager
  when a quarter of a ticket's time is left, every Admin once it is late.
- A second program beside the site (`python manage.py background`) sends those
  warnings and reads the support mailbox.
- A separate six-page Power BI report reads a key-authenticated feed. It uses
  the app's own colours and the same figures.

## Capabilities and Constraints

- Django 5.2 server-rendered templates and plain CSS in `static/css/main.css`,
  with no CSS framework and no JS build step. Fonts, icons and Chart.js 4 ship
  with the app; pages make no outside requests.
- Role-based access: each role sees a different queryset and navigation.
- Dashboard KPIs and charts load from `/api/v1/analytics/dashboard/` after
  page load.
- Ticket list has status tabs, search, bulk actions, CSV and Excel export.
- Single-tenant: one company per installation. No sign-up, plans or billing.
  An Admin puts in the company's name, logo, working hours, time zone,
  province (for its public holidays) and other days off on one page.
- **Decided by the owner:** sold as a subscription, monthly or yearly. Each
  company gets its own private copy, hosted by the owner, with updates
  included. Customers never receive the code. Nothing billing-related is
  designed or built yet.
- First customers are expected in Canada: Canadian time zones and phone numbers
  are the defaults.

## Brand Commitments

- Product name: **HelpDesk Pro**.
- No logo, wordmark or brand assets beyond the name have been made binding.
- A customer's own name and logo take the place of ours on every page. Only the
  foot of the sign-in page keeps "HelpDesk Pro".

## Evidence on Hand

- Seeded demo dataset for a fictional company, Vats Financial Services
  (`python manage.py seed_data`): 5 categories, 23 users, 30 hand-written tickets covering
  every SLA case, over 2,500 more covering a year, and 7 SLA policies.
- 30-second demo video of the triage-board interface, with its shot plan and source captures: `brag-output/`.
- Screenshots of the app as it looks today: `docs/screenshots/`. Older
  versions: `docs/ui-before/`, `docs/ui-after/`, `docs/ui-product/`.
- No customers, testimonials, benchmarks or published pricing exist. Future
  work must not invent them.

## Product Principles

1. The queue is the product: what needs attention next must be obvious
   without reading every row.
2. SLA state is never ambiguous: on time, at risk, late and breached are
   distinct at a glance.
3. Each role sees only what its job needs.
4. Every change is traceable to a person and a time.
5. Honest states: untriaged, unassigned and no-data are shown as what they
   are, never as blanks.
