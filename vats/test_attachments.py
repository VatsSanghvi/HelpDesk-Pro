"""
Files on tickets: what is accepted, who can open one, and that a file goes
where its ticket goes, including away.

Run with:  python manage.py test
"""
import tempfile
from email.message import EmailMessage
from pathlib import Path

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse

from vats import workflow
from vats.inbound import process_message
from vats.models import Attachment, InboundEmail, Notification, Ticket, Worknote
from vats.test_emails import EmailFixture, highlighted
from vats.tests import make_user

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa75\x81\x84\x00\x00\x00\x00IEND\xaeB`\x82")
PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF"
PROGRAM = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff" + b"\x00" * 64


def upload(name="error.png", content=PNG, content_type="application/octet-stream"):
    return SimpleUploadedFile(name, content, content_type)


class FileFixture(EmailFixture):
    """Files are written to a real folder that is thrown away after each test."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.enterContext(self.settings(MEDIA_ROOT=folder.name))
        self.folder = Path(folder.name)

    def on_disk(self):
        return [path for path in self.folder.rglob("*") if path.is_file()]

    def note(self, user, ticket, *files, words="", only_it=False):
        """Post a note with files on the ticket page. Returns the page people land on."""
        mail.outbox = []
        self.client.force_login(user)
        return self.client.post(reverse("ticket_detail", args=[ticket.id]), {
            "work_note": words, "files": files, **({"only_it": "on"} if only_it else {})}, follow=True)

    def raise_with(self, *files, **data):
        self.client.force_login(self.viewer)
        return self.client.post(reverse("ticket_create"), {
            "category": self.category.id, "subcategory": self.subcategory.id, "title": "Printer jam",
            "problem_descp": "Tray 2 is stuck.", "files": files, **data}, follow=True)

    def open(self, user, attachment, **headers):
        """What the browser gets when `user` opens the file."""
        self.client.force_login(user)
        response = self.client.get(reverse("attachment_open", args=[attachment.id]), headers=headers)
        if response.streaming:
            response.body = b"".join(response.streaming_content)
        response.close()
        return response

    def remove(self, user, attachment):
        self.client.force_login(user)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("attachment_remove", args=[attachment.id]), follow=True)


class AddingFilesTests(FileFixture):

    def test_files_sent_with_a_new_ticket(self):
        response = self.raise_with(upload("error.png"), upload("steps.pdf", PDF))
        ticket = Ticket.objects.get(title="Printer jam")
        self.assertContains(response, f"{ticket.number} raised.")
        self.assertEqual([(f.name, f.size, f.uploaded_by, f.worknote) for f in ticket.attachments.all()],
                         [("error.png", len(PNG), self.viewer, None), ("steps.pdf", len(PDF), self.viewer, None)])
        self.assertEqual(sorted(path.read_bytes() for path in self.on_disk()), sorted([PNG, PDF]))

    def test_on_the_disk_a_file_has_a_random_name_and_no_ending(self):
        self.raise_with(upload("error.png"), upload("error.png"))
        names = [path.name for path in self.on_disk()]
        self.assertEqual(len(set(names)), 2)
        for name in names:
            self.assertRegex(name, r"^[0-9a-f]{32}$")

    def test_the_confirmation_names_the_files_and_does_not_carry_them(self):
        mail.outbox = []
        self.raise_with(upload("error.png"), upload("steps.pdf", PDF))
        [message] = [m for m in mail.outbox if m.to == ["viewer@example.com"]]
        self.assertIn("Files: error.png, steps.pdf", message.body)
        self.assertIn("error.png, steps.pdf", message.alternatives[0].content)
        self.assertEqual(message.attachments, [])

    def test_a_note_with_a_file(self):
        ticket = self.ticket("Printer jam")
        page = self.note(self.viewer, ticket, upload("tray.png"), words="It looks like this.")
        self.assertContains(page, "It looks like this.")
        self.assertContains(page, "tray.png")
        [note] = ticket.Worknotes.filter(type="Comment")
        self.assertEqual([f.name for f in note.attachments.all()], ["tray.png"])
        [message] = mail.outbox
        self.assertEqual(message.to, ["manager@example.com"])
        self.assertEqual(highlighted(message), "It looks like this. Files: tray.png")
        self.assertIn("Files: tray.png", message.body)

    def test_a_file_needs_no_words(self):
        ticket = self.ticket("Printer jam")
        self.note(self.viewer, ticket, upload("tray.png"), upload("log.txt", b"Paper jam"))
        self.assertEqual(ticket.Worknotes.get(type="Comment").comment, "")
        [message] = mail.outbox
        self.assertIn("James Wilson added 2 files to this ticket", message.body)
        self.assertEqual(highlighted(message), "Files: tray.png, log.txt")
        self.assertEqual(Notification.objects.get(recipient=self.manager).text,
                         f"James Wilson added 2 files to {ticket.number}: tray.png, log.txt")

    def test_neither_words_nor_files_is_not_a_note(self):
        ticket = self.ticket("Printer jam")
        self.assertContains(self.note(self.viewer, ticket, words="   "), "Write a note or add a file first.")
        self.assertFalse(ticket.Worknotes.filter(type="Comment").exists())

    def test_the_ticket_page_shows_where_each_file_came_from(self):
        self.raise_with(upload("error.png"))
        ticket = Ticket.objects.get(title="Printer jam")
        page = self.note(self.viewer, ticket, upload("log.txt", b"Paper jam"), words="The log.").content.decode()
        self.assertLess(page.index("error.png"), page.index('id="activity-title"'))
        self.assertGreater(page.index("log.txt"), page.index('id="activity-title"'))

    def test_the_api_lists_them(self):
        ticket = self.ticket("Printer jam")
        self.note(self.viewer, ticket, upload("tray.png"))
        [entry] = self.client.get(f"/api/v1/tickets/{ticket.id}/").json()["attachments"]
        file = Attachment.objects.get()
        self.assertEqual((entry["name"], entry["size"], entry["worknote"]), ("tray.png", len(PNG), file.worknote_id))
        self.assertTrue(entry["url"].endswith(reverse("attachment_open", args=[file.id])))


class WhatIsAcceptedTests(FileFixture):

    ACCEPTED = {
        "a.png": PNG, "a.PNG": PNG, "a png called.jpg": PNG, "a.jpg": b"\xff\xd8\xff\xe0JFIF", "a.jpeg": b"\xff\xd8\xff\xe1Exif", "a.gif": b"GIF89a..",
        "a.webp": b"RIFF\x10\x00\x00\x00WEBPVP8 ", "a.heic": b"\x00\x00\x00\x18ftypheic\x00\x00", "a.pdf": PDF,
        "a.docx": b"PK\x03\x04word", "a.xlsx": b"PK\x03\x04xl", "a.pptx": b"PK\x03\x04ppt",
        "with a password.xlsx": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1....",
        "a.txt": "Écran noir".encode(), "a.log": "10:41 error 809".encode("utf-16"), "a.csv": b"a,b\n1,2",
    }
    REFUSED = {
        "setup.exe": PROGRAM, "page.html": b"<script>alert(1)</script>", "drawing.svg": b"<svg onload='alert(1)'/>",
        "macro.docm": b"PK\x03\x04word", "files.zip": b"PK\x03\x04", "run.bat": b"del *.*", "noending": b"hello", ".png": PNG,
        # The ending is allowed, but the file is something else.
        "photo.png": PROGRAM, "notes.txt": PROGRAM, "report.pdf": b"<html>", "letter.docx": PROGRAM, "x.jpg": b"<svg/>",
        "empty.txt": b"",
    }

    def test_everyday_files_are_accepted(self):
        for name, content in self.ACCEPTED.items():
            with self.subTest(name):
                ticket = self.ticket("Printer jam")
                self.note(self.viewer, ticket, upload(name, content))
                self.assertEqual([f.name for f in ticket.attachments.all()], [name])

    def test_anything_else_is_refused_and_named(self):
        for name, content in self.REFUSED.items():
            with self.subTest(name):
                ticket = self.ticket("Printer jam")
                page = self.note(self.viewer, ticket, upload(name, content), words="Look at this")
                self.assertContains(page, name)
                # Nothing was kept, and what the person typed is still in the box.
                self.assertFalse(ticket.Worknotes.filter(type="Comment").exists())
                self.assertContains(page, "Look at this</textarea>")
        self.assertEqual(self.on_disk(), [])
        self.assertEqual(mail.outbox, [])

    def test_a_refused_file_keeps_the_ticket_form_as_it_was_typed(self):
        page = self.raise_with(upload("setup.exe", PROGRAM))
        self.assertContains(page, "setup.exe cannot be added.")
        self.assertContains(page, "Tray 2 is stuck.")
        self.assertFalse(Ticket.objects.exists())

    @override_settings(ATTACHMENT_MAX_MB=1)
    def test_a_file_that_is_too_large(self):
        ticket = self.ticket("Printer jam")
        page = self.note(self.viewer, ticket, upload("scan.pdf", PDF + b" " * 1_600_000))
        self.assertContains(page, "scan.pdf is 1.5 MB. A file can be up to 1 MB.")
        self.assertFalse(ticket.attachments.exists())

    def test_too_many_files(self):
        ticket = self.ticket("Printer jam")
        page = self.note(self.viewer, ticket, *[upload(f"{n}.png") for n in range(6)])
        self.assertContains(page, "Add up to 5 files at a time.")
        self.assertFalse(ticket.attachments.exists())

    @override_settings(ATTACHMENT_MAX_MB=1)
    def test_a_request_far_too_large_is_refused_before_it_is_read(self):
        ticket = self.ticket("Printer jam")
        response = self.note(self.viewer, ticket, *[upload(f"{n}.pdf", PDF + b" " * 1_500_000) for n in range(5)])
        self.assertContains(response, "Go back and send up to 5 files of 1 MB each.", status_code=413)
        self.assertFalse(ticket.Worknotes.filter(type="Comment").exists())

    def test_a_name_cannot_carry_anything_but_a_name(self):
        for given, kept in (("..\\..\\windows\\evil.png", "evil.png"), ("../../etc/evil.png", "evil.png"),
                            ("photo\u202egnp.png", "photognp.png"), ("a\r\nSet-Cookie: x.png", "aSet-Cookie: x.png"),
                            ("x" * 300 + ".png", "x" * 96 + ".png"), ("reçu \"mai\".png", "reçu \"mai\".png")):
            with self.subTest(given):
                ticket = self.ticket("Printer jam")
                workflow.add_note(ticket, self.viewer, "", files=[upload(given)])
                [file] = ticket.attachments.all()
                self.assertEqual(file.name, kept)
                header = self.open(self.viewer, file).headers["Content-Disposition"]
                self.assertNotRegex(header, r"[\r\n]")


class WhoCanOpenTests(FileFixture):

    def setUp(self):
        super().setUp()
        self.jam = self.ticket("Printer jam")
        self.stranger = make_user("someone@example.com", "Viewer", "Some", "One")

    def added(self, user, **options):
        self.note(user, self.jam, upload("salary.png"), **options)
        return Attachment.objects.latest("id")

    def test_the_people_on_the_ticket_and_admins(self):
        file = self.added(self.viewer)
        for user in (self.viewer, self.manager, self.admin):
            response = self.open(user, file)
            self.assertEqual((response.status_code, response.body), (200, PNG))

    def test_nobody_else(self):
        file = self.added(self.viewer)
        for user in (self.stranger, self.other):
            self.assertEqual(self.open(user, file).status_code, 404)
        self.client.logout()
        address = reverse("attachment_open", args=[file.id])
        self.assertRedirects(self.client.get(address), f"{reverse('login')}?next={address}")

    def test_not_a_manager_who_handed_the_ticket_on(self):
        file = self.added(self.viewer)
        workflow.update(self.jam, self.admin, self.jam.priority, self.other)
        self.assertEqual(self.open(self.manager, file).status_code, 404)
        self.assertEqual(self.open(self.other, file).status_code, 200)

    def test_a_file_on_a_note_for_it_stays_inside_it(self):
        file = self.added(self.manager, words="Third time this month", only_it=True)
        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.open(self.viewer, file).status_code, 404)
        self.assertNotContains(self.client.get(reverse("ticket_detail", args=[self.jam.id])), "salary.png")
        self.assertEqual(self.client.get(f"/api/v1/tickets/{self.jam.id}/").json()["attachments"], [])
        for user in (self.manager, self.admin):
            self.assertEqual(self.open(user, file).status_code, 200)
            self.assertContains(self.client.get(reverse("ticket_detail", args=[self.jam.id])), "salary.png")

    def test_an_employee_cannot_hide_a_file(self):
        file = self.added(self.viewer, only_it=True)
        self.assertFalse(file.worknote.only_it)
        self.assertEqual(self.open(self.viewer, file).status_code, 200)


class HandingAFileBackTests(FileFixture):

    def given(self, name, content):
        ticket = self.ticket("Printer jam")
        self.note(self.viewer, ticket, upload(name, content, "text/html"))
        return ticket.attachments.get()

    def test_a_picture_opens_and_everything_else_downloads(self):
        for name, content, content_type, shown in (
                ("a.png", PNG, "image/png", True), ("a.pdf", PDF, "application/pdf", False),
                ("a.txt", b"<script>alert(1)</script>", "text/plain", False),
                ("a.heic", b"\x00\x00\x00\x18ftypheic", "image/heic", False)):
            with self.subTest(name):
                response = self.open(self.viewer, self.given(name, content))
                # The type comes from the ending, never from what the sender said it was.
                self.assertEqual(response.headers["Content-Type"], content_type)
                self.assertEqual(response.headers["Content-Disposition"],
                                 f'{"inline" if shown else "attachment"}; filename="{name}"')
                self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
                self.assertIn("default-src 'none'", response.headers["Content-Security-Policy"])
                self.assertIn("sandbox", response.headers["Content-Security-Policy"])
                self.assertEqual(response.headers["Cache-Control"], "private, no-cache")

    def test_a_file_the_browser_already_has_is_not_sent_again(self):
        file = self.given("a.png", PNG)
        tag = self.open(self.viewer, file).headers["ETag"]
        self.assertEqual(self.open(self.viewer, file, if_none_match=tag).status_code, 304)
        # Having it is not enough: access is checked every time.
        self.assertEqual(self.open(self.other, file, if_none_match=tag).status_code, 404)

    def test_a_file_missing_from_the_disk_is_said_plainly(self):
        file = self.given("a.png", PNG)
        for path in self.on_disk():
            path.unlink()
        self.client.force_login(self.viewer)
        page = self.client.get(reverse("attachment_open", args=[file.id]), follow=True)
        self.assertRedirects(page, reverse("ticket_detail", args=[file.ticket_id]))
        self.assertContains(page, "a.png is no longer on the server.")


class GoingAwayTests(FileFixture):

    def setUp(self):
        super().setUp()
        self.jam = self.ticket("Printer jam")

    def added(self, user, **options):
        self.note(user, self.jam, upload("salary.png"), **options)
        return Attachment.objects.latest("id")

    def test_whoever_added_it_can_take_it_back(self):
        file = self.added(self.viewer)
        page = self.remove(self.viewer, file)
        self.assertRedirects(page, reverse("ticket_detail", args=[self.jam.id]))
        self.assertFalse(Attachment.objects.exists())
        self.assertEqual(self.on_disk(), [])
        # The history still says that there was one, and who took it away.
        self.assertContains(page, "Removed the file")
        line = self.jam.Worknotes.get(type="Field")
        self.assertEqual((line.field_name, line.old_value, line.new_value, line.commented_by),
                         ("File", "salary.png", "Removed", self.viewer))

    def test_an_admin_can_and_others_cannot(self):
        file = self.added(self.viewer)
        for user in (self.manager, self.other):
            self.assertEqual(self.remove(user, file).status_code, 404)
        self.assertEqual(self.client.get(reverse("attachment_remove", args=[file.id])).status_code, 405)
        self.assertTrue(Attachment.objects.exists())
        self.remove(self.admin, file)
        self.assertFalse(Attachment.objects.exists())

    def test_removing_a_file_from_a_note_for_it_is_not_told_to_the_employee(self):
        file = self.added(self.manager, only_it=True)
        self.remove(self.manager, file)
        self.client.force_login(self.viewer)
        self.assertNotContains(self.client.get(reverse("ticket_detail", args=[self.jam.id])), "salary.png")

    def test_a_deleted_ticket_takes_its_files_along(self):
        self.added(self.viewer)
        other = self.ticket("Other")
        self.note(self.viewer, other, upload())
        self.client.force_login(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("ticket_delete", args=[self.jam.id]))
        self.assertEqual(len(self.on_disk()), 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("ticket_bulk_action"), {"bulk_action": "delete", "ticket_ids": [other.id]})
        self.assertEqual(self.on_disk(), [])


def email_with(*parts, subject="Printer jam", body="It is stuck.", sender="James <viewer@example.com>", verified=True,
               label="inline"):
    """
    An email as a mail program writes it. Each part is (name, content, type,
    shown in the text). Most programs label the shown ones "inline", but not all.
    """
    message = EmailMessage()
    domain = sender.rsplit("@", 1)[-1].rstrip(">")
    if verified:
        message["Authentication-Results"] = f"mx.google.com; dkim=pass header.i=@{domain}; dmarc=pass header.from={domain}"
    message["From"], message["To"], message["Subject"] = sender, "support@example.com", subject
    message["Message-ID"] = f"<{abs(hash((subject, body, parts)))}@mail>"
    message.set_content(body or "\n")
    inline = [part for part in parts if part[3]]
    if inline:
        message.add_alternative("<p>" + body + "".join(f'<img src="cid:{n}">' for n, _ in enumerate(inline)) + "</p>", subtype="html")
        html = message.get_payload()[1]
        for number, (name, content, content_type, _) in enumerate(inline):
            html.add_related(content, *content_type.split("/"), cid=f"<{number}>", filename=name, disposition=label)
    for name, content, content_type, is_inline in parts:
        if not is_inline:
            message.add_attachment(content, *content_type.split("/"), filename=name)
    return message.as_bytes()


BIG_PNG = PNG + b"\x00" * 40_000


class FilesByEmailTests(FileFixture):

    def names(self, ticket):
        return [f.name for f in ticket.attachments.all()]

    def test_files_on_an_email_go_on_its_ticket(self):
        outcome, ticket = process_message(email_with(("error.png", PNG, "image/png", False), ("a.pdf", PDF, "application/pdf", False)))
        self.assertEqual((outcome, self.names(ticket)), ("ticket", ["error.png", "a.pdf"]))
        self.assertEqual({f.uploaded_by for f in ticket.attachments.all()}, {self.viewer})
        self.assertEqual(ticket.problem_descp, "It is stuck.")

    def test_files_on_a_reply_go_on_the_note(self):
        jam = self.ticket("Printer jam")
        mail.outbox = []
        process_message(email_with(("tray.png", PNG, "image/png", False), subject=f"Re: [{jam.number}] In Progress", body=""))
        [note] = jam.Worknotes.filter(type="Comment")
        self.assertEqual((note.comment, [f.name for f in note.attachments.all()]), ("", ["tray.png"]))
        self.assertEqual(highlighted(mail.outbox[0]), "Files: tray.png")

    def test_a_pasted_screenshot_is_kept_and_a_signature_logo_is_not(self):
        for label in ("inline", "attachment"):
            with self.subTest(label):
                _, ticket = process_message(email_with(
                    ("image001.png", BIG_PNG, "image/png", True), ("logo.png", PNG, "image/png", True), body=label, label=label))
                self.assertEqual(self.names(ticket), ["image001.png"])
                self.assertEqual(ticket.problem_descp, label)

    def test_a_small_picture_that_was_attached_is_kept(self):
        _, ticket = process_message(email_with(("icon.png", PNG, "image/png", False)))
        self.assertEqual(self.names(ticket), ["icon.png"])

    def test_the_same_picture_in_every_reply_is_added_once(self):
        _, ticket = process_message(email_with(("image001.png", BIG_PNG, "image/png", True)))
        for words in ("Any news?", "Hello?"):
            process_message(email_with(("image001.png", BIG_PNG, "image/png", True), subject=f"Re: [{ticket.number}]", body=words))
        self.assertEqual(self.names(ticket), ["image001.png"])
        self.assertEqual(ticket.Worknotes.filter(type="Comment").count(), 2)

    def test_a_file_that_is_left_out_is_said_so(self):
        _, ticket = process_message(email_with(("setup.exe", PROGRAM, "application/octet-stream", False), ("a.pdf", PDF, "application/pdf", False)))
        self.assertEqual(self.names(ticket), ["a.pdf"])
        self.assertIn("setup.exe cannot be added.", ticket.problem_descp)
        process_message(email_with(("run.bat", b"del", "application/octet-stream", False), subject=f"Re: [{ticket.number}]", body="Here"))
        self.assertIn("run.bat cannot be added.", ticket.Worknotes.get(type="Comment").comment)

    def test_a_held_email_keeps_its_files_for_the_admin(self):
        _, held = process_message(email_with(("id.png", PNG, "image/png", False), sender="new@elsewhere.com"))
        [file] = held.attachments.all()
        self.assertIsNone(file.uploaded_by)
        for user in (self.manager, self.viewer):
            self.assertEqual(self.open(user, file).status_code, 404)
        self.assertEqual(self.open(self.admin, file).status_code, 200)
        self.assertContains(self.client.get(reverse("inbound_list")), "id.png")

        self.client.post(reverse("inbound_decide", args=[held.id]), {"decision": "accept"})
        ticket = InboundEmail.objects.get(pk=held.pk).ticket
        self.assertEqual([(f.name, f.uploaded_by) for f in ticket.attachments.all()], [("id.png", ticket.created_by)])

    def test_dismissing_an_email_deletes_its_files(self):
        _, held = process_message(email_with(("id.png", PNG, "image/png", False), sender="new@elsewhere.com"))
        self.client.force_login(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("inbound_decide", args=[held.id]), {"decision": "dismiss"})
        self.assertFalse(Attachment.objects.exists())
        self.assertEqual(self.on_disk(), [])

    def test_a_strangers_email_about_a_ticket_adds_nothing_to_it(self):
        jam = self.ticket("Printer jam")
        process_message(email_with(("tray.png", PNG, "image/png", False), subject=f"Re: [{jam.number}]", verified=False))
        self.assertFalse(jam.attachments.exists())
        self.assertFalse(Worknote.objects.filter(ticket=jam, type="Comment").exists())
