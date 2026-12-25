"""
The company settings page: who may use it, what each setting changes, and that
public holidays fall on the right days in every province.

Run with:  python manage.py test
"""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from django.core import mail
from django.db import connection
from django.test import SimpleTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from vats.company import company, forget
from vats.holidays import PROVINCES, public_holidays
from vats.models import Company, Ticket
from vats.test_attachments import BIG_PNG, PNG, FileFixture, upload
from vats.worktime import counted_seconds, deadline, working_seconds

TORONTO = ZoneInfo("America/Toronto")


def at(*moment, zone=TORONTO):
    return datetime(*moment, tzinfo=zone)


class HolidayTests(SimpleTestCase):

    def test_ontario_has_nine_and_they_move_with_the_year(self):
        self.assertEqual(public_holidays("ON", 2026), {
            date(2026, 1, 1): "New Year's Day", date(2026, 2, 16): "Family Day", date(2026, 4, 3): "Good Friday",
            date(2026, 5, 18): "Victoria Day", date(2026, 7, 1): "Canada Day", date(2026, 9, 7): "Labour Day",
            date(2026, 10, 12): "Thanksgiving", date(2026, 12, 25): "Christmas Day", date(2026, 12, 26): "Boxing Day"})
        self.assertEqual(
            sorted(public_holidays("ON", 2027)),
            [date(2027, *day) for day in ((1, 1), (2, 15), (3, 26), (5, 24), (7, 1), (9, 6), (10, 11), (12, 25), (12, 26))])

    def test_every_province_has_the_number_its_law_gives(self):
        self.assertEqual({code: len(public_holidays(code, 2027)) for code in PROVINCES}, {
            "AB": 9, "BC": 11, "MB": 9, "NB": 8, "NL": 6, "NS": 7, "NT": 11, "NU": 11, "ON": 9, "PE": 8, "QC": 8, "SK": 10, "YT": 11})

    def test_days_only_some_provinces_have(self):
        for day, name, provinces in (
            ((2, 15), None, "AB BC MB NB NS ON PE SK"),
            ((5, 24), None, "AB BC MB NT NU ON QC SK YT"),
            ((6, 21), "National Indigenous Peoples Day", "NT YT"),
            ((6, 24), None, "QC"),
            ((7, 9), "Nunavut Day", "NU"),
            ((8, 2), None, "BC NB NT NU SK"),
            ((8, 16), "Discovery Day", "YT"),
            ((9, 30), None, "BC MB NT NU PE YT"),
            ((10, 11), "Thanksgiving", "AB BC MB NT NU ON QC SK YT"),
            ((11, 11), "Remembrance Day", "AB BC NB NL NS NT NU PE SK YT"),
            ((12, 26), "Boxing Day", "ON"),
        ):
            with self.subTest(day):
                has = [code for code in PROVINCES if date(2027, *day) in public_holidays(code, 2027)]
                self.assertEqual(has, provinces.split())
                if name:
                    self.assertEqual({public_holidays(code, 2027)[date(2027, *day)] for code in has}, {name})

    def test_some_days_have_their_own_name(self):
        third_monday = date(2027, 2, 15)
        self.assertEqual([public_holidays(code, 2027)[third_monday] for code in ("ON", "MB", "NS", "PE")],
                         ["Family Day", "Louis Riel Day", "Heritage Day", "Islander Day"])

    def test_good_friday_follows_easter(self):
        for good_friday in ("2024-03-29", "2025-04-18", "2026-04-03", "2027-03-26", "2028-04-14", "2038-04-23"):
            day = date.fromisoformat(good_friday)
            self.assertEqual(public_holidays("SK", day.year).get(day), "Good Friday")

    def test_no_province_has_no_holidays(self):
        self.assertEqual(public_holidays("", 2027), {})


class CompanyFixture(FileFixture):

    def setUp(self):
        super().setUp()
        self.addCleanup(forget)
        self.page = reverse("company_settings")

    def values(self, **changes):
        data = {"name": "Acme IT", "opens": 9 * 60, "closes": 18 * 60, "work_days": ["0", "1", "2", "3", "4"],
                "province": "", "days_off": "", "working_hours_only": "on", "deadline_warnings": "on", "time_zone": "America/Toronto", **changes}
        return {name: value for name, value in data.items() if value is not None}

    def save(self, **changes):
        """An Admin saves the page. Returns the page they land on."""
        self.client.force_login(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.page, self.values(**changes), follow=True)


class SettingsPageTests(CompanyFixture):

    def test_only_an_admin_can_open_it(self):
        for person in (self.manager, self.viewer):
            self.client.force_login(person)
            self.assertRedirects(self.client.get(self.page), reverse("home"), fetch_redirect_response=False)
            self.client.post(self.page, self.values())
        self.client.logout()
        self.assertRedirects(self.client.get(self.page), f"{reverse('login')}?next={self.page}")
        self.assertFalse(Company.objects.exists())

    def test_admins_find_it_in_their_menu(self):
        for person, sees in ((self.admin, True), (self.manager, False), (self.viewer, False)):
            self.client.force_login(person)
            self.assertEqual(self.page in self.client.get(reverse("home")).content.decode(), sees)

    @override_settings(EMAIL_FROM_NAME="Acme Service Desk", WORK_START_HOUR=8, WORK_DAYS=(0, 1, 2, 3, 4, 5),
                       WORK_HOLIDAYS=(date(2027, 7, 1),), TIME_ZONE="America/Halifax")
    def test_it_starts_with_what_the_env_file_says(self):
        self.client.force_login(self.admin)
        form = self.client.get(self.page).context["form"]
        self.assertEqual(
            [form[name].value() for name in ("name", "opens", "closes", "work_days", "days_off", "time_zone")],
            ["Acme Service Desk", 8 * 60, 18 * 60, list("012345"), "2027-07-01", "America/Halifax"])
        self.assertFalse(Company.objects.exists())          # looking saves nothing

    def test_saving_it_again_changes_the_same_one(self):
        self.assertContains(self.save(), "Settings saved.")
        self.save(name="Acme Service Desk", closes=17 * 60)
        saved = Company.objects.get()
        self.assertEqual((saved.name, saved.closes, saved.changed_by), ("Acme Service Desk", 17 * 60, self.admin))
        self.assertContains(self.client.get(self.page), f"by {self.admin.get_full_name()}.")

    def test_what_is_refused_says_why_and_keeps_what_was_typed(self):
        for changes, reason in (
            (dict(name=" "), "This field is required."),
            (dict(closes=8 * 60), "Closing time must be after opening time."),
            (dict(work_days=[]), "Choose at least one working day."),
            (dict(days_off="2027-12-27\n27 December"), "Line 2 needs a date first, such as 2027-12-27."),
            (dict(days_off="2027-02-30 Office closed"), "Line 1 needs a date first, such as 2027-12-27."),
            (dict(time_zone="Mars/Olympus"), "Select a valid choice."),
            (dict(province="XX"), "Select a valid choice."),
        ):
            with self.subTest(reason):
                response = self.save(**{"name": "Typed name", **changes})
                self.assertContains(response, reason)
                self.assertFalse(Company.objects.exists())
                if "name" not in changes:
                    self.assertContains(response, 'value="Typed name"')
                    self.assertNotContains(response, "<span>Typed name</span>")        # the band still shows the real one

    def test_days_off_are_put_in_order(self):
        self.save(days_off="2027-12-27   Office closed\n\n2027-08-02 Civic Holiday\r\n2027-12-24\n2027-12-24")
        self.assertEqual(Company.objects.get().days_off, "2027-08-02 Civic Holiday\n2027-12-24\n2027-12-27 Office closed")

    def test_the_page_lists_the_coming_days_off(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(self.page), "No days off yet.")
        soon = timezone.localdate() + timedelta(days=30)
        self.assertContains(self.save(days_off=f"{soon} Moving day"), "Moving day")

    def test_the_list_holds_a_year_and_knows_which_days_change_nothing(self):
        self.save(province="ON", days_off="2027-12-27 Office closed\n2027-12-28\n2028-12-01 Too far away")
        self.assertEqual(company().coming_days_off(date(2027, 12, 1))[:5], [
            (date(2027, 12, 25), "Christmas Day", False), (date(2027, 12, 26), "Boxing Day", False),
            (date(2027, 12, 27), "Office closed", True), (date(2027, 12, 28), "Day off", True),
            (date(2028, 1, 1), "New Year's Day", False)])
        self.assertEqual(company().coming_days_off(date(2027, 12, 1))[-1], (date(2028, 10, 9), "Thanksgiving", True))


class WorkingTimeTests(CompanyFixture):

    def test_deadlines_skip_the_holidays_of_the_province(self):
        christmas_eve = at(2025, 12, 24, 16)                                    # a Wednesday, two hours before closing
        for province, due in (("", at(2025, 12, 25, 11)), ("AB", at(2025, 12, 26, 11)), ("ON", at(2025, 12, 29, 11))):
            with self.subTest(province):
                self.save(province=province)
                self.assertEqual(deadline(christmas_eve, 4), due)
                self.assertEqual(working_seconds(christmas_eve, due), 4 * 3600)

    def test_deadlines_skip_the_other_days_off(self):
        self.save(province="ON", days_off="2025-12-29 Office closed")
        self.assertEqual(deadline(at(2025, 12, 24, 16), 4), at(2025, 12, 30, 11))

    def test_a_day_can_start_and_end_on_the_half_hour(self):
        self.save(opens=8 * 60 + 30, closes=16 * 60 + 30)
        self.assertEqual(deadline(at(2026, 12, 21, 16), 1), at(2026, 12, 22, 9))
        self.assertEqual(company().hours_text, "08:30 to 16:30, Monday to Friday")

    def test_a_help_desk_can_be_open_until_midnight(self):
        self.save(opens=0, closes=24 * 60, work_days=[str(day) for day in range(7)])
        self.assertEqual(deadline(at(2026, 12, 26, 20), 6), at(2026, 12, 27, 2))
        self.assertEqual(company().hours_text, "00:00 to 24:00, Monday to Sunday")

    def test_deadlines_can_run_day_and_night(self):
        self.save(province="ON", working_hours_only=None)
        self.assertEqual(deadline(at(2025, 12, 24, 16), 12), at(2025, 12, 25, 4))
        self.assertEqual(counted_seconds(at(2025, 12, 24, 16), at(2025, 12, 25, 4)), 12 * 3600)

    def test_hours_are_counted_and_shown_on_the_clock_of_the_company(self):
        vancouver = ZoneInfo("America/Vancouver")
        ticket = self.ticket("Printer jam")
        Ticket.objects.filter(pk=ticket.pk).update(created_at=at(2026, 12, 21, 20, 15, zone=vancouver))
        self.save(time_zone="America/Vancouver")
        self.assertEqual(deadline(at(2026, 12, 21, 17, zone=vancouver), 2), at(2026, 12, 22, 10, zone=vancouver))
        self.assertContains(self.client.get(reverse("ticket_detail", args=[ticket.id])), "21 Dec 2026, 20:15")
        listed = self.client.get(f"/api/v1/tickets/{ticket.id}/").json()
        self.assertEqual(listed["created_at"], at(2026, 12, 21, 20, 15, zone=vancouver).isoformat())

    def test_deadlines_already_given_do_not_move(self):
        ticket = self.ticket("Printer jam")
        due = ticket.due_by
        self.assertIsNotNone(due)
        self.save(opens=6 * 60, closes=7 * 60, province="ON")
        ticket.refresh_from_db()
        self.assertEqual(ticket.due_by, due)

    def test_the_pages_say_which_hours_count(self):
        self.save(province="ON", opens=8 * 60)
        response = self.client.get(reverse("sla_policy_list"))
        self.assertContains(response, "Only working hours count: 08:00 to 18:00, Monday to Friday, except public holidays in Ontario.")
        self.assertContains(response, self.page)


@override_settings(EMAIL_FROM_ADDRESS="it@example.com")
class NameAndLogoTests(CompanyFixture):

    def test_the_name_is_on_every_page_and_email(self):
        self.save(name="Smith & Sons IT")
        for address in (reverse("home"), reverse("ticket_list")):
            self.assertContains(self.client.get(address), "Smith &amp; Sons IT</title>")
            self.assertContains(self.client.get(address), "<span>Smith &amp; Sons IT</span>")
        ticket = self.ticket("Printer jam")
        self.note(self.manager, ticket, words="On my way.")
        [message] = mail.outbox
        self.assertEqual(message.from_email, 'Smith & Sons IT <it@example.com>')
        self.assertIn("Smith &amp; Sons IT", message.alternatives[0][0])
        self.client.logout()
        self.assertContains(self.client.get(reverse("login")), "Smith &amp; Sons IT")

    def test_the_password_email_comes_from_the_company_too(self):
        self.save(name="Smith & Sons IT")
        self.client.logout()
        mail.outbox = []
        self.client.post(reverse("password_reset"), {"email": self.viewer.email})
        [message] = mail.outbox
        self.assertEqual((message.from_email, message.subject),
                         ("Smith & Sons IT <it@example.com>", "Choose a new password for Smith & Sons IT"))

    def test_a_logo_shows_to_everyone_even_before_they_sign_in(self):
        self.save(logo=upload("logo.png"))
        self.client.logout()
        address = company().logo_address
        self.assertContains(self.client.get(reverse("login")), f'src="{address}"')
        response = self.client.get(address)
        self.assertEqual((response["Content-Type"], b"".join(response.streaming_content)), ("image/png", PNG))
        self.assertIn("max-age=31536000", response["Cache-Control"])
        self.assertIn("sandbox", response["Content-Security-Policy"])
        response.close()

    def test_without_a_logo_the_product_mark_stays(self):
        self.save()
        self.assertEqual(company().logo_address, "")
        self.assertContains(self.client.get(reverse("home")), 'class="mark"')
        self.assertEqual(self.client.get(reverse("company_logo")).status_code, 404)

    def test_what_a_logo_may_be(self):
        for file, reason in (
            (upload("logo.svg", b"<svg onload='alert(1)'/>"), "Use a PNG, JPG or WebP picture."),
            (upload("logo.pdf", b"%PDF-1.7"), "Use a PNG, JPG or WebP picture."),
            (upload("logo.png", b"MZ\x90\x00"), "logo.png is not a real .png file"),
            (upload("logo.png", PNG + b"\x00" * 1024 * 1024), "The logo can be up to 1 MB."),
        ):
            with self.subTest(reason):
                self.assertContains(self.save(logo=file), reason)
        self.assertEqual(self.on_disk(), [])

    def test_a_new_logo_replaces_the_old_file_and_saving_keeps_it(self):
        self.save(logo=upload("logo.png"))
        first = company().logo_address
        self.save(name="Renamed")
        self.assertEqual(company().logo_address, first)
        self.save(logo=upload("new.png", BIG_PNG))
        self.assertNotEqual(company().logo_address, first)
        self.assertEqual([path.stat().st_size for path in self.on_disk()], [len(BIG_PNG)])
        self.save(remove_logo="on")
        self.assertEqual((company().logo_address, self.on_disk()), ("", []))


class ReadingTheSettingsTests(CompanyFixture):

    def test_they_are_read_once_for_each_page(self):
        self.save(province="ON")
        for _ in range(3):
            self.ticket("Printer jam")
        self.client.force_login(self.admin)
        with CaptureQueriesContext(connection) as queries:
            self.client.get(reverse("ticket_list"))
        self.assertEqual(sum("vats_company" in query["sql"] for query in queries), 1)

    def test_other_processes_see_a_change_at_their_next_page(self):
        self.save(name="Before")
        self.assertEqual(company().name, "Before")
        Company.objects.update(name="After")            # as another process would: nothing here is told
        self.assertContains(self.client.get(reverse("home")), "<span>After</span>")
