"""
The shared rules every figure comes from: working time, deadlines, what counts
as open, on time or late, and who can see which ticket. The website, exports,
REST API and Power BI feed all read these, so they are tested once, here.
"""
import random
from datetime import date, datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from registration.models import User
from vats.models import Category, Customer, SlaPolicy, Subcategory, Ticket
from vats.sla import start_sla
from vats.worktime import add_working_hours, counted_seconds, deadline, working_seconds

PASSWORD = "Str0ng!Passw0rd"
TORONTO = ZoneInfo("America/Toronto")
OFFICE = dict(TIME_ZONE="America/Toronto", WORK_START_HOUR=9, WORK_END_HOUR=18, WORK_DAYS=(0, 1, 2, 3, 4),
              WORK_HOLIDAYS=(), SLA_WORKING_HOURS_ONLY=True)


def at(year, month, day, hour=0, minute=0):
    """A moment on the office clock in Toronto."""
    return datetime(year, month, day, hour, minute, tzinfo=TORONTO)


@override_settings(**OFFICE)
class WorkingHoursTests(TestCase):
    """5 October 2026 is a Monday."""

    def test_a_deadline_skips_the_night_and_the_weekend(self):
        self.assertEqual(add_working_hours(at(2026, 10, 9, 17), 2), at(2026, 10, 12, 10))      # Fri 17:00 -> Mon 10:00
        self.assertEqual(add_working_hours(at(2026, 10, 5, 17, 30), 1), at(2026, 10, 6, 9, 30))

    def test_time_outside_the_working_day_does_not_count(self):
        self.assertEqual(add_working_hours(at(2026, 10, 10, 12), 1), at(2026, 10, 12, 10))     # raised on Saturday
        self.assertEqual(add_working_hours(at(2026, 10, 5, 6), 1), at(2026, 10, 5, 10))        # raised before opening
        self.assertEqual(add_working_hours(at(2026, 10, 5, 22), 1), at(2026, 10, 6, 10))       # raised after closing

    def test_a_full_day_ends_at_closing_time_not_the_next_morning(self):
        self.assertEqual(add_working_hours(at(2026, 10, 5, 9), 9), at(2026, 10, 5, 18))

    def test_long_targets_run_over_several_days(self):
        self.assertEqual(add_working_hours(at(2026, 10, 5, 9), 48), at(2026, 10, 12, 12))      # 5 days and 3 hours

    @override_settings(WORK_HOLIDAYS=(date(2026, 10, 12),))
    def test_holidays_do_not_count(self):
        self.assertEqual(add_working_hours(at(2026, 10, 9, 17), 2), at(2026, 10, 13, 10))      # Thanksgiving Monday
        self.assertEqual(working_seconds(at(2026, 10, 12, 9), at(2026, 10, 12, 18)), 0)

    def test_clock_changes_do_not_move_the_working_day(self):
        # Clocks go back an hour on Sunday 1 November 2026 in Toronto.
        self.assertEqual(add_working_hours(at(2026, 10, 30, 17), 2), at(2026, 11, 2, 10))
        self.assertEqual(working_seconds(at(2026, 10, 30, 17), at(2026, 11, 2, 10)), 2 * 3600)

    def test_adding_and_measuring_agree(self):
        rnd = random.Random(7)
        for _ in range(400):
            start = at(2026, 1, 1) + timedelta(minutes=rnd.randrange(0, 365 * 24 * 60))
            hours = rnd.choice([0.25, 1, 2.5, 4, 9, 12, 24, 48, 72])
            self.assertAlmostEqual(working_seconds(start, add_working_hours(start, hours)), hours * 3600, delta=1)

    def test_nothing_is_counted_backwards(self):
        self.assertEqual(working_seconds(at(2026, 10, 5, 12), at(2026, 10, 5, 10)), 0)

    def test_round_the_clock_when_the_setting_is_off(self):
        with override_settings(SLA_WORKING_HOURS_ONLY=False):
            self.assertEqual(deadline(at(2026, 10, 9, 17), 2), at(2026, 10, 9, 19))
            self.assertEqual(counted_seconds(at(2026, 10, 9, 17), at(2026, 10, 9, 19)), 7200)
        self.assertEqual(deadline(at(2026, 10, 9, 17), 2), at(2026, 10, 12, 10))
        self.assertEqual(counted_seconds(at(2026, 10, 9, 17), at(2026, 10, 12, 10)), 7200)


class RuleData(TestCase):
    @classmethod
    def setUpTestData(cls):
        def person(first, role, customer=None):
            user = User.objects.create_user(first, "Person", f"{first.lower()}@example.com", PASSWORD)
            user.role, user.customer = role, customer
            user.save()
            return user
        cls.bank = Customer.objects.create(name="Retail Banking")
        cls.admin, cls.agent = person("Ada", "Admin"), person("Max", "Manager")
        cls.other_agent = person("Mia", "Manager")
        cls.viewer, cls.other_viewer = person("Vic", "Viewer", cls.bank), person("Val", "Viewer")
        cls.category = Category.objects.create(name="Hardware")
        cls.sub = Subcategory.objects.create(name="Laptop", category=cls.category)

    def ticket(self, **fields):
        """A ticket exactly as described: written straight to the table, so save() adds nothing."""
        base = dict(title="Laptop will not start", problem_descp="It is dead.", category=self.category, subcategory=self.sub,
                    created_by=self.viewer, status="Pending")
        moments = {k: fields.pop(k) for k in ("created_at", "updated_at") if k in fields}
        base.update(fields)
        base.setdefault("customer", base["created_by"].customer)
        ticket = Ticket(**base)
        ticket.number = f"TKT{Ticket.objects.count() + 1:06d}"
        Ticket.objects.bulk_create([ticket])
        ticket = Ticket.objects.get(number=ticket.number)
        if moments:
            Ticket.objects.filter(pk=ticket.pk).update(**moments)
            ticket.refresh_from_db()
        return ticket


class OnTimeRuleTests(RuleData):
    """On time is judged on finished tickets; an open one is only ever overdue or not."""

    def setUp(self):
        self.now = timezone.now()
        self.hour = timedelta(hours=1)

    def finished(self, due, done, status="Completed"):
        return self.ticket(status=status, assigned_to=self.agent, priority="P2", due_by=due, resolved_at=done)

    def test_a_ticket_finished_after_its_deadline_is_late(self):
        late = self.finished(self.now - 2 * self.hour, self.now - self.hour)
        self.assertIs(late.on_time, False)
        self.assertTrue(late.is_late)
        self.assertFalse(late.is_sla_breached)       # that word is for tickets still open

    def test_a_ticket_finished_by_its_deadline_is_on_time(self):
        self.assertIs(self.finished(self.now, self.now - self.hour).on_time, True)
        self.assertIs(self.finished(self.now, self.now).on_time, True)       # exactly on the deadline still counts

    def test_only_finished_work_gets_a_verdict(self):
        overdue = self.ticket(status="In Progress", priority="P2", due_by=self.now - self.hour)
        self.assertIsNone(overdue.on_time)
        self.assertTrue(overdue.is_late)
        self.assertIsNone(self.finished(self.now - 2 * self.hour, self.now, status="Cancelled").on_time)
        self.assertIsNone(self.finished(self.now - 2 * self.hour, self.now, status="Rejected").on_time)
        self.assertIsNone(self.ticket(status="Completed", resolved_at=self.now).on_time)     # it never had a deadline

    def test_a_rejected_ticket_is_not_open(self):
        for status, is_open in (("Pending", True), ("Assigned", True), ("Scoping", True), ("In Progress", True),
                                ("Completed", False), ("Cancelled", False), ("Rejected", False)):
            self.assertIs(Ticket(status=status).is_open(), is_open, status)


class FiguresTests(RuleData):
    """The database's count and the ticket's own verdict must never disagree."""

    def setUp(self):
        rnd, self.now = random.Random(3), timezone.now()
        for i in range(120):
            status = rnd.choice([s for s, _ in Ticket.status_choice])
            closed = status in Ticket.CLOSED_STATUSES
            raised = self.now - timedelta(hours=rnd.randrange(10, 900))
            replied = raised + timedelta(hours=rnd.random() * 4) if status not in ("Pending", "Assigned") else None
            self.ticket(
                status=status, created_at=raised, created_by=rnd.choice([self.viewer, self.other_viewer]),
                assigned_to=None if status in ("Pending", "Rejected") else rnd.choice([self.agent, self.other_agent]),
                priority=None if status == "Pending" else rnd.choice(["P1", "P2", "P3", "P4"]),
                due_by=None if status == "Pending" or rnd.random() < .1 else self.now + timedelta(hours=rnd.randrange(-60, 60)),
                first_response_at=replied,
                resolved_at=self.now - timedelta(hours=rnd.randrange(0, 40)) if closed else None,
                csat_rating=rnd.choice([None, 3, 5]) if status == "Completed" else None,
            )

    def test_figures_match_the_tickets_one_by_one(self):
        tickets = list(Ticket.objects.all())
        figures = Ticket.objects.figures(self.now)
        self.assertEqual(figures["total"], 120)
        self.assertEqual(figures["open"], sum(t.is_open() for t in tickets))
        self.assertEqual(figures["closed"], sum(not t.is_open() for t in tickets))
        self.assertEqual(figures["untriaged"], sum(t.status == "Pending" for t in tickets))
        self.assertEqual(figures["overdue"], sum(t.is_sla_breached for t in tickets))
        self.assertEqual(figures["on_time"], sum(t.on_time is True for t in tickets))
        self.assertEqual(figures["late"], sum(t.on_time is False for t in tickets))
        rated = [t.csat_rating for t in tickets if t.csat_rating]
        self.assertEqual(figures["rated"], len(rated))
        self.assertAlmostEqual(figures["avg_csat"], sum(rated) / len(rated))
        judged = figures["on_time"] + figures["late"]
        self.assertAlmostEqual(figures["on_time_pct"], round(100 * figures["on_time"] / judged, 1))
        self.assertGreater(figures["late"], 0)

    def test_average_times_match_the_tickets(self):
        tickets = list(Ticket.objects.all())
        for key, name in (("avg_first_response", "first_response_time_hours"), ("avg_resolution", "resolution_time_hours")):
            hours = [getattr(t, name) for t in tickets if getattr(t, name) is not None]
            self.assertAlmostEqual(Ticket.objects.figures(self.now)[key], sum(hours) / len(hours), delta=.05)

    def test_an_empty_desk_has_no_percentages(self):
        figures = Ticket.objects.none().figures()
        self.assertEqual((figures["total"], figures["on_time_pct"], figures["avg_csat"], figures["avg_first_response"]),
                         (0, None, None, None))

    def test_each_role_sees_its_own_tickets(self):
        everyone = Ticket.objects.all()
        self.assertEqual(everyone.visible_to(self.admin).count(), 120)
        self.assertEqual(set(everyone.visible_to(self.agent)), {t for t in everyone if t.assigned_to_id == self.agent.pk})
        self.assertEqual(set(everyone.visible_to(self.viewer)), {t for t in everyone if t.created_by_id == self.viewer.pk})
        self.assertEqual(set(everyone.open()) | set(everyone.closed()), set(everyone))

    def test_counting_takes_one_query(self):
        with self.assertNumQueries(1):
            Ticket.objects.figures()


@override_settings(**OFFICE)
class WorkingHoursDeadlineTests(RuleData):
    """Deadlines on the ticket itself, from the moment it is raised to its last step."""

    def setUp(self):
        self.policy = SlaPolicy.objects.create(name="Standard", **{
            f"p{n}_{kind}_hours": value for n, (r, s) in enumerate(((1, 6), (2, 12), (4, 24), (8, 48)), start=1)
            for kind, value in (("response", r), ("resolution", s))})

    def test_both_deadlines_are_set_in_working_hours(self):
        ticket = self.ticket(created_at=at(2026, 10, 9, 17), priority="P2")          # Friday 17:00
        start_sla(ticket, at(2026, 10, 9, 17, 5))
        self.assertEqual(ticket.response_due_by, at(2026, 10, 12, 10))
        self.assertEqual(ticket.due_by, at(2026, 10, 12, 10))
        ticket.first_response_at = at(2026, 10, 12, 9, 30)
        start_sla(ticket, at(2026, 10, 12, 9, 30))
        self.assertEqual(ticket.due_by, at(2026, 10, 13, 12, 30))                    # 12 working hours later

    def test_reply_and_turnaround_are_measured_the_same_way(self):
        ticket = self.ticket(created_at=at(2026, 10, 9, 17), assigned_at=at(2026, 10, 12, 9), first_response_at=at(2026, 10, 12, 9, 30),
                             resolved_at=at(2026, 10, 13, 10), status="Completed", priority="P2",
                             due_by=at(2026, 10, 13, 12, 30), assigned_to=self.agent)
        self.assertEqual(ticket.first_reply_seconds, 90 * 60)
        self.assertEqual(ticket.turnaround_seconds, 10 * 3600)

    def test_the_clock_uses_working_time(self):
        now = timezone.now()
        due = add_working_hours(now, 3)
        ticket = self.ticket(status="Scoping", priority="P2", first_response_at=now - timedelta(minutes=1), due_by=due,
                             resolution_hours=12, response_hours=2, response_due_by=now)
        self.assertAlmostEqual(ticket.sla_clock["used"], 75, delta=1)

    def test_a_new_priority_moves_the_deadline(self):
        self.client.force_login(self.agent)
        raised = timezone.now() - timedelta(days=1)
        ticket = self.ticket(status="Assigned", assigned_to=self.agent, priority="P4", created_at=raised, assigned_at=raised)
        start_sla(ticket, raised)
        ticket.save()
        before = ticket.due_by
        self.client.post(reverse("ticket_update", args=[ticket.pk]), {
            "title": ticket.title, "problem_descp": ticket.problem_descp, "category": self.category.pk,
            "subcategory": self.sub.pk, "priority": "P1", "assigned_to": self.agent.pk})
        ticket.refresh_from_db()
        self.assertEqual(ticket.priority, "P1")
        self.assertEqual(ticket.resolution_hours, 6)
        self.assertEqual(ticket.due_by, add_working_hours(raised, 1))
        self.assertLess(ticket.due_by, before)


class ReportedFigureTests(RuleData):
    """The API, exports and Power BI feed say what the tickets say."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.emily = User.objects.create_user("Émilie", "Tremblay", "emilie@example.com", PASSWORD)

    def setUp(self):
        self.now = timezone.now()
        hour = timedelta(hours=1)
        done = dict(status="Completed", assigned_to=self.agent, priority="P2", created_at=self.now - 30 * hour,
                    assigned_at=self.now - 29 * hour, first_response_at=self.now - 28 * hour)
        self.ontime = self.ticket(title="Finished on time", due_by=self.now, resolved_at=self.now - hour, csat_rating=5, **done)
        self.late = self.ticket(title="Finished late", due_by=self.now - 2 * hour, resolved_at=self.now - hour, **done)
        self.overdue = self.ticket(title="Open and overdue", status="In Progress", assigned_to=self.agent, priority="P1",
                                   due_by=self.now - hour, created_at=self.now - 9 * hour, first_response_at=self.now - 8 * hour)
        self.rejected = self.ticket(title="Out of scope", status="Rejected", resolved_at=self.now - hour, created_at=self.now - 3 * hour)
        self.new = self.ticket(title='=HYPERLINK("http://bad.example","Click")', status="Pending", created_by=self.emily)

    def test_compliance_counts_work_finished_late(self):
        self.client.force_login(self.admin)
        report = self.client.get("/api/v1/analytics/report/").json()
        row = next(r for r in report["sla_compliance"] if r["manager"] == "Max Person")
        self.assertEqual((row["on_time"], row["finished_late"], row["overdue"], row["compliance_pct"]), (1, 1, 1, 50.0))
        self.assertEqual(report["summary"]["open"], 2)

    def test_a_report_for_given_dates_covers_whole_local_days(self):
        self.client.force_login(self.admin)
        Ticket.objects.filter(pk=self.new.pk).update(created_at=at(2026, 3, 31, 23, 30))
        with override_settings(**OFFICE):
            total = lambda start, end: self.client.get(f"/api/v1/analytics/report/?start={start}&end={end}").json()["summary"]["total"]
            self.assertEqual(total("2026-03-31", "2026-03-31"), 1)
            self.assertEqual(total("2026-04-01", "2026-04-01"), 0)
            self.assertEqual(self.client.get("/api/v1/analytics/report/?start=nonsense").status_code, 200)

    def test_dashboard_numbers_and_no_ticket_counted_twice(self):
        self.client.force_login(self.admin)
        data = self.client.get("/api/v1/analytics/dashboard/").json()
        self.assertEqual({k: data["kpis"][k] for k in ("total", "open", "resolved", "pending", "sla_breached")},
                         {"total": 5, "open": 2, "resolved": 3, "pending": 1, "sla_breached": 1})
        self.assertEqual(data["kpis"]["on_time_pct"], 50.0)
        week = data["charts"]["daily_volume"]
        self.assertEqual(len(week), 7)
        self.assertEqual(sum(d["open"] + d["resolved"] + d["pending"] for d in week), 5)
        self.assertEqual(data["charts"]["priority_dist"], {"P1": 1, "P2": 2, "null": 2})

    def test_one_very_long_ticket_does_not_distort_the_typical_time(self):
        # The dashboard shows the middle value, as the Power BI report does.
        monday = at(2026, 10, 12, 9)
        for hours in (1, 2, 60):
            self.ticket(title=f"{hours} h", status="Completed", assigned_to=self.other_agent, created_at=monday, assigned_at=monday,
                        first_response_at=monday, resolved_at=add_working_hours(monday, hours))
        self.client.force_login(self.other_agent)
        with mock.patch("django.utils.timezone.now", return_value=at(2026, 10, 30, 9)):
            context = self.client.get("/").context
        self.assertEqual(context["turnaround"], "2 h")

    def test_a_manager_only_gets_their_own_numbers(self):
        self.client.force_login(self.other_agent)
        self.assertEqual(self.client.get("/api/v1/analytics/dashboard/").json()["kpis"]["total"], 0)

    def export(self, kind):
        self.client.force_login(self.admin)
        return self.client.get(f"/api/v1/tickets/export/{kind}/")

    def csv_rows(self):
        import csv, io
        return list(csv.DictReader(io.StringIO(self.export("csv").content.decode("utf-8-sig"))))

    def test_exports_flag_every_missed_deadline(self):
        rows = {r["Title"]: r for r in self.csv_rows()}
        self.assertEqual((rows["Finished on time"]["SLA Breached"], rows["Finished late"]["SLA Breached"],
                          rows["Open and overdue"]["SLA Breached"], rows["Out of scope"]["SLA Breached"]), ("No", "Yes", "Yes", "No"))

    def test_exported_text_cannot_run_as_a_formula(self):
        self.assertIn("'=HYPERLINK", self.export("csv").content.decode("utf-8-sig"))
        import io, openpyxl
        sheet = openpyxl.load_workbook(io.BytesIO(self.export("excel").content)).active
        cell = next(c for row in sheet.iter_rows() for c in row if "HYPERLINK" in str(c.value))
        self.assertEqual(cell.data_type, "s")

    def test_exported_times_are_all_local_and_names_keep_their_accents(self):
        Ticket.objects.filter(pk=self.late.pk).update(
            created_at=at(2026, 1, 15, 10), updated_at=at(2026, 1, 16, 11), due_by=at(2026, 1, 16, 12), resolved_at=at(2026, 1, 16, 13))
        with override_settings(**OFFICE):
            response = self.export("csv")
            row = next(r for r in self.csv_rows() if r["Title"] == "Finished late")
        self.assertTrue(response.content.startswith(b"\xef\xbb\xbf"))           # tells Excel the file is UTF-8
        self.assertIn("Émilie Tremblay", response.content.decode("utf-8-sig"))
        self.assertEqual([row[k] for k in ("Created At", "Updated At", "SLA Due By", "Resolved At")],
                         ["2026-01-15 10:00", "2026-01-16 11:00", "2026-01-16 12:00", "2026-01-16 13:00"])

    def test_both_exports_hold_the_same_rows(self):
        import io, openpyxl
        sheet = openpyxl.load_workbook(io.BytesIO(self.export("excel").content)).active
        rows = list(sheet.iter_rows(values_only=True))
        self.assertEqual(len(rows), 6)
        self.assertEqual(list(rows[0]), list(self.csv_rows()[0]))

    def feed(self):
        with override_settings(POWERBI_API_KEY="test-key"):
            return {r["title"]: r for r in self.client.get("/api/v1/powerbi/tickets/", headers={"X-API-Key": "test-key"}).json()}

    def test_the_feed_gives_the_same_verdicts(self):
        rows = self.feed()
        self.assertEqual({t: (r["is_open"], r["on_time"], r["is_sla_breached"]) for t, r in rows.items() if not t.startswith("=")}, {
            "Finished on time": (False, True, False), "Finished late": (False, False, False),
            "Open and overdue": (True, None, True), "Out of scope": (False, None, False)})
        self.assertEqual(rows["Finished late"]["business_area"], "Retail Banking")

    def test_the_feed_measures_in_working_time_and_local_time(self):
        Ticket.objects.filter(pk=self.late.pk).update(
            created_at=at(2026, 10, 9, 17), assigned_at=at(2026, 10, 12, 9), first_response_at=at(2026, 10, 12, 9, 30),
            response_due_by=at(2026, 10, 12, 9),
            resolved_at=at(2026, 10, 13, 10))
        with override_settings(**OFFICE):
            row = self.feed()["Finished late"]
        self.assertEqual((row["first_reply_minutes"], row["fix_hours"], row["reply_on_time"]), (90, 10, False))
        self.assertEqual((row["raised_local"], row["finished_local"]), ("2026-10-09T17:00:00", "2026-10-13T10:00:00"))
        self.assertEqual((row["hours_left"], row["url"]), (None, f"http://testserver/ticket_detail/{self.late.pk}"))
        self.assertRegex(row["as_of"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")

    @override_settings(SLA_WORKING_HOURS_ONLY=False)
    def test_the_feed_says_how_late_each_ticket_is(self):
        rows = self.feed()
        self.assertEqual((rows["Finished late"]["late_by_hours"], rows["Finished on time"]["late_by_hours"]), (1.0, None))
        self.assertAlmostEqual(rows["Open and overdue"]["hours_left"], -1, places=1)

    def test_the_feed_does_not_query_per_ticket(self):
        with self.assertNumQueries(2):          # the company's settings, and all tickets at once
            self.feed()
