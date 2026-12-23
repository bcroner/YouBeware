from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, TestCase, override_settings

from accounts.models import User
from newsroom import services
from newsroom.models import Challenge, Journalist, Media, Revision, Story
from payments.services import audit, pay

from .base import Fixture

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(200))


class Publishing(Fixture, TestCase):
    def setUp(self):
        super().setUp()
        self.me = self.client_for(self.writer)

    def test_a_report_needs_its_evidence(self):
        new = self.me.post("/api/newsroom/stories", {"title": "Bare", "kind": "report"}, format="json").json()
        answer = self.me.post(f"/api/newsroom/stories/{new['slug']}/publish")
        self.assertEqual(answer.status_code, 400)
        self.assertEqual(
            set(answer.json()["fields"]),
            {"summary", "body", "conflicts", "original_work", "sources", "reply_sought"},
        )

    def test_opinion_needs_no_sources_but_still_discloses(self):
        self.assertEqual(services.missing(self.draft(kind="opinion", sources=[], reply_sought="")), {})
        self.assertIn("conflicts", services.missing(self.draft(kind="opinion", conflicts=" ")))

    def test_anonymous_sources_must_be_explained(self):
        sources = [{"kind": "anonymous", "description": "someone"}]
        answer = self.me.post("/api/newsroom/stories", {"title": "x", "sources": sources}, format="json")
        self.assertEqual(answer.status_code, 400)
        self.assertIn("anonymous", answer.json()["detail"])

    def test_links_must_be_web_links(self):
        for bad in ["javascript:alert(1)", "ftp://x.example/a"]:
            answer = self.me.post("/api/newsroom/stories", {"title": "x", "video_url": bad}, format="json")
            self.assertEqual(answer.status_code, 400, bad)

    def test_only_approved_journalists_publish(self):
        draft = self.draft()
        Journalist.objects.update(status="pending")
        self.assertEqual(self.me.post(f"/api/newsroom/stories/{draft.slug}/publish").status_code, 409)

    def test_drafts_are_private(self):
        draft = self.draft()
        for user in (None, self.reader, self.editor):
            self.assertEqual(self.client_for(user).get(f"/api/stories/{draft.slug}").status_code, 404)
        self.assertEqual(self.client_for(self.reader).get(f"/api/newsroom/stories/{draft.slug}").status_code, 404)
        self.assertEqual(self.client_for().get("/api/stories").json()["stories"], [])

    def test_no_silent_edits(self):
        story = self.published()
        url = f"/api/newsroom/stories/{story.slug}"
        self.assertEqual(self.me.patch(url, {"body": "different"}, format="json").status_code, 409)
        self.assertEqual(self.me.delete(url).status_code, 409)
        self.assertEqual(self.me.post(f"{url}/versions", {"body": "new"}, format="json").status_code, 400)
        fix = {"body": "Fixed text.", "reason": "correction", "note": "The date was wrong."}
        self.assertEqual(self.me.post(f"{url}/versions", fix, format="json").status_code, 200)
        self.assertEqual(self.me.post(f"{url}/versions", fix, format="json").status_code, 409)
        history = self.client_for().get(f"/api/stories/{story.slug}/versions").json()
        self.assertTrue(history["intact"])
        self.assertEqual([v["body"] for v in history["versions"]], ["Fixed text.", "The full text."])

    def test_tampering_with_history_shows(self):
        story = self.published()
        services.revise(story, {"body": "b2"}, "update", "More detail added.")
        first = story.revisions.first()
        Revision.objects.filter(pk=first.pk).update(snapshot=first.snapshot | {"body": "rewritten"})
        self.assertFalse(self.client_for().get(f"/api/stories/{story.slug}/versions").json()["intact"])

    def test_a_paid_story_never_leaks_its_text(self):
        story = self.published(price_mg=50, body="SECRET-TEXT")
        services.revise(story, {"body": "SECRET-TEXT 2"}, "update", "More detail added.")
        for path in ["", "/versions", "/challenges"]:
            self.assertNotIn(b"SECRET", self.client_for(self.reader).get(f"/api/stories/{story.slug}{path}").content)
        self.assertNotIn(b"SECRET", self.client_for().get("/api/stories").content)
        self.assertEqual(len(self.client_for().get(f"/api/stories/{story.slug}").json()["sources"]), 1)

    def test_removed_stories_leave_a_reason(self):
        story = self.published()
        Story.objects.filter(pk=story.pk).update(status="removed", removed_reason="Court order 12.")
        page = self.client_for().get(f"/api/stories/{story.slug}").json()
        self.assertEqual(page["removed_reason"], "Court order 12.")
        self.assertNotIn("body", page)

    def test_paying_does_not_move_a_story_up(self):
        old, new = self.published(title="Old", price_mg=10), self.published(title="New")
        pay(self.payer, self.payee, "story", 10, self.key(), old)
        order = [s["slug"] for s in self.client_for().get("/api/stories").json()["stories"]]
        self.assertEqual(order, [new.slug, old.slug])


class Challenging(Fixture, TestCase):
    def test_the_whole_exchange(self):
        story = self.published()
        reader, writer = self.client_for(self.reader), self.client_for(self.writer)
        url, words = f"/api/stories/{story.slug}/challenges", {"claim": "The date", "evidence": "The log says 6."}
        self.assertEqual(self.client_for().post(url, words).status_code, 403)
        self.assertEqual(writer.post(url, words).status_code, 409)
        made = reader.post(url, words)
        self.assertEqual(made.status_code, 201)
        self.assertEqual(reader.post(url, words).status_code, 409)

        answer = f"/api/challenges/{made.json()['id']}/answer"
        agreed = {"status": "corrected", "answer": "You are right, thank you."}
        self.assertEqual(reader.post(answer, agreed).status_code, 404)
        self.assertEqual(writer.post(answer, agreed).status_code, 409)  # nothing corrected yet
        services.revise(story, {"body": "6 March"}, "correction", "Wrong date before.")
        self.assertEqual(writer.post(answer, agreed).status_code, 200)
        self.assertEqual(writer.post(answer, agreed).status_code, 409)
        record = self.client_for().get(f"/api/journalists/{self.journalist.slug}").json()["record"]
        self.assertEqual((record["corrections"], record["challenges_corrected"]), (1, 1))

    def test_you_must_be_able_to_read_it(self):
        story = self.published(price_mg=10)
        words = {"claim": "c", "evidence": "e"}
        answer = self.client_for(self.reader).post(f"/api/stories/{story.slug}/challenges", words)
        self.assertEqual(answer.status_code, 409)


class Uploads(Fixture, TestCase):
    def upload(self, story, data=PNG, name="a.png", user=None):
        return self.client_for(user or self.writer).post(
            f"/api/newsroom/stories/{story.slug}/media", {"file": SimpleUploadedFile(name, data), "caption": "A road"}
        )

    def test_content_decides_the_type(self):
        self.assertEqual(self.upload(self.draft(), b"<script>alert(1)</script>").status_code, 400)
        answer = self.upload(self.draft(), PNG, "page.html")
        self.assertEqual(answer.json()["media"][0]["content_type"], "image/png")

    def test_paid_media_is_guarded_and_ranges_work(self):
        story = self.draft(price_mg=10)
        url = f"/api/media/{self.upload(story).json()['media'][0]['id']}"
        reader = self.client_for(self.reader)
        self.assertEqual(reader.get(url).status_code, 404)
        services.publish(story)
        self.assertEqual(reader.get(url).status_code, 404)
        pay(self.payer, self.payee, "story", 10, self.key(), story)
        self.assertEqual(b"".join(reader.get(url).streaming_content), PNG)
        for wanted, got in [("bytes=0-3", PNG[:4]), ("bytes=200-", PNG[200:]), ("bytes=-5", PNG[-5:])]:
            part = reader.get(url, headers={"range": wanted})
            self.assertEqual((part.status_code, b"".join(part.streaming_content)), (206, got))
        self.assertEqual(reader.get(url, headers={"range": "bytes=9999-"}).status_code, 416)
        self.assertEqual(self.client_for(self.writer).delete(url).status_code, 409)

    def test_someone_elses_footage_is_refused(self):
        story = self.draft()
        self.upload(story)
        services.publish(story)
        other = User.objects.create_user("olga", password="x")
        person = Journalist.objects.create(user=other, name="Olga Demo", beat="b", bio="b", funding="f", status="approved")
        copy = Story.objects.create(journalist=person, title="Copy")
        answer = self.upload(copy, user=other)
        self.assertEqual(answer.status_code, 409)
        self.assertIn("Walt Demo already published", answer.json()["detail"])

    def test_deleting_a_draft_deletes_its_files(self):
        story = self.draft()
        self.upload(story)
        stored = Media.objects.get().file
        with self.captureOnCommitCallbacks(execute=True):
            self.client_for(self.writer).delete(f"/api/newsroom/stories/{story.slug}")
        self.assertFalse(stored.storage.exists(stored.name))


class Accounts(Fixture, TestCase):
    def test_register_apply_and_get_approved(self):
        new = Client()
        body = {"username": "nina", "email": "n@example.com", "password": "correct-horse-9"}
        self.assertEqual(new.post("/api/auth/register", body, "application/json").status_code, 201)
        self.assertEqual(new.get("/api/auth/me").json()["user"]["balance_mg"], 0)
        form = {"name": "Nina", "beat": "b", "bio": "b", "funding": "f", "work_samples": "w", "business_form": 8}
        self.assertEqual(new.post("/api/newsroom/application", form, "application/json").status_code, 201)
        person = Journalist.objects.get(user__username="nina")
        self.assertEqual((person.status, person.user.participant.natural_person), ("pending", False))
        # Applying cannot approve you.
        new.post("/api/newsroom/application", form | {"status": "approved"}, "application/json")
        person.refresh_from_db()
        self.assertEqual(person.status, "pending")

    def test_weak_or_taken(self):
        for body in [{"username": "z", "email": "z@example.com", "password": "123"},
                     {"username": "RITA", "email": "z@example.com", "password": "correct-horse-9"}]:  # fmt: skip
            self.assertEqual(Client().post("/api/auth/register", body, "application/json").status_code, 400)

    def test_login_needs_a_csrf_token(self):
        strict = Client(enforce_csrf_checks=True)
        answer = strict.post("/api/auth/login", {"username": "rita", "password": "x"}, "application/json")
        self.assertEqual(answer.status_code, 403)

    def test_admin_pages_open_and_work(self):
        root = User.objects.create_superuser("root", password="x")
        site = Client()
        site.force_login(root)
        story = self.published()
        for page in ["", "newsroom/journalist/", f"newsroom/story/{story.pk}/change/", "newsroom/challenge/",
                     "payments/golddeposit/add/", "payments/withdrawal/", "payments/offer/", "payments/ledgerentry/",
                     "payments/account/", "payments/participant/"]:  # fmt: skip
            self.assertEqual(site.get(f"/admin/{page}").status_code, 200, page)
        account = self.payer.account
        site.post("/admin/payments/golddeposit/add/",
                  {"account": account.pk, "gold_milligram_value": 250, "reference": "R-7"})  # fmt: skip
        self.assertEqual(self.balance(self.payer), 1250)
        self.assertEqual(site.post(f"/admin/newsroom/story/{story.pk}/change/", {"removed_reason": ""}).status_code, 200)
        site.post(f"/admin/newsroom/story/{story.pk}/change/", {"removed_reason": "Privacy of a child."})
        story.refresh_from_db()
        self.assertEqual(story.status, "removed")
        self.assertBooksBalance()


class Demo(TestCase):
    @override_settings(DEBUG=True)
    def test_demo_data_loads(self):
        call_command("seed_demo", verbosity=0)
        self.assertEqual(Challenge.objects.count(), 1)
        self.assertEqual(audit(), [])
