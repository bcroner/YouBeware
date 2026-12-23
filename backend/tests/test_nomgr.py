"""The parts of YouBeware that must agree with NOMGR's own source."""

import re

from django.conf import settings
from django.test import TestCase, override_settings

from payments import nomgr, vocabulary
from payments.models import Offer
from payments.services import pay
from payments.views import as_nomgr_offer

from .base import Fixture

HEADER = (settings.REPO_DIR / "third_party/NOMGR/NOMGR.hpp").read_text()


class Vocabulary(TestCase):
    def test_numbers_match_the_enum_in_nomgr(self):
        words = [w.strip() for w in re.search(r"enum vocabumalary \{(.*?)\}", HEADER, re.S)[1].split(",") if w.strip()]
        for form in vocabulary.BusinessForm:
            self.assertEqual(words[form.value], form.name)
        self.assertEqual(words[vocabulary.GOLD], "gold")
        self.assertEqual(words[vocabulary.OTHER_SERVICE], "other_service")


class Bridge(Fixture, TestCase):
    def ask(self, mg=100, vault=1000, account=1000):
        return nomgr.check(50, mg, vault, account, self.payer, [self.payee])

    def test_verdicts(self):
        self.assertTrue(self.ask().clear)
        self.assertEqual((self.ask(account=99).stage, self.ask(account=99).shortfall), ("account", 1))
        self.assertEqual(self.ask(vault=60).stage, "vault")

    def test_a_boycott_from_either_side_stops_the_trade(self):
        for who, whom in [(self.payer, self.payee), (self.payee, self.payer)]:
            who.bans.add(whom)
            self.assertEqual(self.ask().stage, "structural")
            who.bans.clear()
        self.assertTrue(self.ask().clear)

    def test_no_answer_means_no_payment(self):
        for bridge in ["/no/such/program", "/bin/true", "/bin/false"]:
            with override_settings(NOMGR_BRIDGE=bridge), self.assertRaises(nomgr.NomgrUnavailable):
                pay(self.payer, self.payee, "tip", 10, self.key())
        self.assertEqual(self.balance(self.payer), 1000)
        self.assertEqual(Offer.objects.count(), 0)

    def test_an_exported_offer_uses_only_fields_nomgr_has(self):
        struct = re.search(r"typedef struct Offer_tag \{(.*?)\} Offer;", HEADER, re.S)[1]
        fields = set(re.findall(r"(\w+);", struct))
        offer = pay(self.payer, self.payee, "subscription", 300, self.key())
        exported = as_nomgr_offer(offer)
        self.assertLessEqual(set(exported), fields)
        self.assertEqual(exported["gives_gold_milligram_value"], 300)
        self.assertEqual(exported["subscription_interval"], 30)
