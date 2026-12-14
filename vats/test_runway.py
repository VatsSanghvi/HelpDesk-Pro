"""
The dashboard runway: where each open ticket lands, who sees it, and that
it changes nothing about the tickets themselves.
"""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from vats.dashboard import RUNWAY_STOPS, _runway, _runway_x
from vats.test_sla import PASSWORD, SlaFixture


class RunwayScaleTests(SlaFixture):
    def test_now_sits_at_the_second_stop(self):
        self.assertEqual(_runway_x(0), RUNWAY_STOPS[1][1])

    def test_scale_is_monotonic_and_clamped(self):
        points = [_runway_x(s) for s in (-99 * 3600, -3600, 0, 1800, 3600, 7200, 86400, 200 * 3600)]
        self.assertEqual(points, sorted(points))
        self.assertEqual(points[0], RUNWAY_STOPS[0][1])
        self.assertEqual(points[-1], RUNWAY_STOPS[-1][1])


class RunwayPlacementTests(SlaFixture):
    def clocked(self, priority, hours_left):
        ticket = self.triage(self.new_ticket(), priority)
        ticket.due_by = timezone.now() + timedelta(hours=hours_left)
        Ticket = type(ticket)
        Ticket.objects.filter(pk=ticket.pk).update(due_by=ticket.due_by)
        return ticket

    def build(self, tickets):
        tickets = sorted(tickets, key=lambda t: t.due_by)
        return _runway(tickets, {t.pk: t.sla_clock for t in tickets})

    def test_one_lane_per_priority_and_tones_follow_the_clock(self):
        late = self.clocked("P1", -1)
        fine = self.clocked("P4", 60)
        runway = self.build([late, fine])
        self.assertEqual([lane["priority"] for lane in runway["lanes"]], ["P1", "P2", "P3", "P4"])
        p1 = runway["lanes"][0]["chips"][0]
        p4 = runway["lanes"][3]["chips"][0]
        self.assertEqual(p1["tone"], "late")
        self.assertLess(p1["x"], runway["now_x"])
        self.assertEqual(p4["tone"], "ok")
        self.assertGreater(p4["x"], runway["now_x"])
        self.assertEqual(runway["count"], 2)

    def test_close_deadlines_in_one_lane_drop_a_row(self):
        a = self.clocked("P2", 2)
        b = self.clocked("P2", 2.05)
        lane = self.build([a, b])["lanes"][1]
        self.assertEqual(sorted(c["row"] for c in lane["chips"]), [0, 1])
        self.assertEqual(lane["rows"], 2)

    def test_building_the_runway_does_not_touch_tickets(self):
        ticket = self.clocked("P3", 5)
        before = type(ticket).objects.values().get(pk=ticket.pk)
        self.build([ticket])
        self.assertEqual(type(ticket).objects.values().get(pk=ticket.pk), before)


class RunwayAccessTests(SlaFixture):
    def test_admin_sees_the_runway_and_viewer_does_not(self):
        ticket = self.triage(self.new_ticket(), "P1")
        self.client.login(username=self.admin.email, password=PASSWORD)
        response = self.client.get(reverse("home"))
        self.assertContains(response, "Every open ticket, by its deadline")
        self.assertContains(response, reverse("ticket_detail", args=[ticket.id]))
        self.client.logout()
        self.client.login(username=self.viewer.email, password=PASSWORD)
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, "Every open ticket, by its deadline")
        self.assertIsNone(response.context["runway"])

    def test_manager_sees_only_their_own_tickets_on_it(self):
        mine = self.triage(self.new_ticket(), "P2")
        other = self.new_ticket(priority="P2", status="Assigned", assigned_to=self.admin)
        self.client.login(username=self.manager.email, password=PASSWORD)
        response = self.client.get(reverse("home"))
        chips = [c["ticket"].pk for lane in response.context["runway"]["lanes"] for c in lane["chips"]]
        self.assertIn(mine.pk, chips)
        self.assertNotIn(other.pk, chips)
