import shutil
import tempfile
import uuid

from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient

from accounts.models import User
from newsroom import services as news
from newsroom.models import Journalist, Story
from payments import services as money
from payments.models import Account, Participant


class Fixture:
    """A reader with 1,000 mg, an approved journalist, and an editor."""

    def setUp(self):
        super().setUp()
        cache.clear()
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, True)
        settings = override_settings(MEDIA_ROOT=media, SECURE_SSL_REDIRECT=False)
        settings.enable()
        self.addCleanup(settings.disable)
        self.editor = User.objects.create_user("ed", password="x", is_staff=True)
        self.reader = User.objects.create_user("rita", password="x")
        self.writer = User.objects.create_user("walt", password="x")
        self.journalist = Journalist.objects.create(
            user=self.writer, name="Walt Demo", beat="Roads", bio="b", funding="Readers", work_samples="w",
            status="approved", monthly_price_mg=300,
        )  # fmt: skip
        self.payer, self.payee = Participant.for_user(self.reader), Participant.for_user(self.writer)
        money.record_deposit(self.payer.account, 1000, "R-1", self.editor)

    def client_for(self, user=None):
        client = APIClient()
        if user:
            client.force_login(user)
        return client

    def balance(self, participant):
        return Account.objects.get(participant=participant).gold_milligram_balance

    def assertBooksBalance(self):
        self.assertEqual(money.audit(), [])

    def draft(self, **changes):
        fields = {
            "kind": "report", "title": "Potholes", "summary": "s", "body": "The full text.", "conflicts": "None.",
            "reply_sought": "Accuses no one.", "original_work": True,
            "sources": [{"kind": "document", "description": "d", "url": "", "why_anonymous": ""}],
        }  # fmt: skip
        return Story.objects.create(journalist=self.journalist, **(fields | changes))

    def published(self, **changes):
        return news.publish(self.draft(**changes))

    @staticmethod
    def key():
        return str(uuid.uuid4())
