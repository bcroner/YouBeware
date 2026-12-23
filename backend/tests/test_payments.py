import threading
from datetime import timedelta
from unittest import skipUnless

from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from payments import services
from payments.models import GoldDeposit, LedgerEntry, Offer, Participant, Subscription, Voucher, Withdrawal

from .base import Fixture


class Paying(Fixture, TestCase):
    def buy(self, story, user=None, key=None, mg=None):
        return self.client_for(user or self.reader).post(
            f"/api/payments/stories/{story.slug}/buy",
            {"milligrams": story.price_mg if mg is None else mg, "key": key or self.key()},
        )

    def test_buying_a_story_pays_both_cuts_and_opens_it(self):
        story = self.published(price_mg=101)
        page = f"/api/stories/{story.slug}"
        self.assertIsNone(self.client_for(self.reader).get(page).json()["body"])
        self.assertEqual(self.buy(story).status_code, 201)
        self.assertEqual(self.balance(self.payer), 899)
        self.assertEqual(self.balance(self.payee), 86)  # 85% of 101 is 85.85
        self.assertEqual(self.balance(Participant.platform()), 15)
        self.assertEqual(self.client_for(self.reader).get(page).json()["body"], "The full text.")
        self.assertIsNone(self.client_for().get(page).json()["body"])
        self.assertBooksBalance()

    def test_same_key_charges_once(self):
        story, key = self.published(price_mg=100), self.key()
        first, second = self.buy(story, key=key), self.buy(story, key=key)
        self.assertEqual(first.json(), second.json())
        self.assertEqual(self.balance(self.payer), 900)

    def test_same_key_for_something_else_is_a_conflict(self):
        key = self.key()
        services.pay(self.payer, self.payee, "tip", 10, key)
        self.assertEqual(self.buy(self.published(price_mg=100), key=key).status_code, 409)

    def test_owning_it_already_does_not_charge_again(self):
        story = self.published(price_mg=100)
        self.buy(story)
        self.assertEqual(self.buy(story).status_code, 402)
        self.assertEqual(self.balance(self.payer), 900)

    def test_a_changed_price_is_never_charged_unseen(self):
        self.assertEqual(self.buy(self.published(price_mg=100), mg=90).status_code, 409)

    def test_too_little_gold(self):
        answer = self.buy(self.published(price_mg=1500))
        self.assertEqual(answer.status_code, 402)
        self.assertIn("short by 500 mg", answer.json()["detail"])
        self.assertEqual(self.balance(self.payer), 1000)
        self.assertBooksBalance()

    def test_an_interrupted_payment_finishes_on_retry(self):
        key = self.key()
        services._enqueue(self.payer, self.payee, "tip", 50, key, None)
        self.assertEqual(self.balance(self.payer), 1000)
        self.assertEqual(services.pay(self.payer, self.payee, "tip", 50, key).status, "settled")
        self.assertEqual(self.balance(self.payer), 950)

    def test_the_second_check_catches_gold_spent_while_queued(self):
        first = services._enqueue(self.payer, self.payee, "tip", 800, self.key(), None)
        second = services._enqueue(self.payer, self.payee, "tip", 800, self.key(), None)
        self.assertEqual(services.settle(first).status, "settled")
        self.assertEqual(services.settle(second).status, "refused")
        self.assertBooksBalance()

    def test_who_cannot_be_paid(self):
        self.assertEqual(self.buy(self.published(price_mg=5), user=self.writer).status_code, 409)
        self.journalist.status = "suspended"
        self.journalist.save()
        tip = self.client_for(self.reader).post(
            f"/api/payments/journalists/{self.journalist.slug}/tip", {"milligrams": 5, "key": self.key()}
        )
        self.assertEqual(tip.status_code, 409)

    def test_bad_amounts(self):
        for mg in [0, -5, 1.5, "abc", 10**30]:
            tip = self.client_for(self.reader).post(
                f"/api/payments/journalists/{self.journalist.slug}/tip", {"milligrams": mg, "key": self.key()}
            )
            self.assertEqual(tip.status_code, 400, mg)

    def test_split_always_adds_up(self):
        for bps in [0, 1, 3333, 8500, 10000]:
            with override_settings(JOURNALIST_CUT_BPS=bps):
                for mg in [1, 2, 7, 99, 10**12]:
                    writer, site = services.split(mg)
                    self.assertEqual(writer + site, mg)
                    self.assertGreaterEqual(min(writer, site), 0)

    def test_receipts_are_private(self):
        offer = services.pay(self.payer, self.payee, "tip", 10, self.key())
        url = f"/api/payments/offers/{offer.nomgr_id}"
        self.assertEqual(self.client_for(self.reader).get(url).status_code, 200)
        self.assertEqual(self.client_for(self.editor).get(url).status_code, 404)
        self.assertEqual(self.client_for().get(url).status_code, 403)

    def test_ledger_cannot_be_rewritten(self):
        entry = LedgerEntry.objects.first()
        for change in (entry.save, entry.delete):
            with self.assertRaises(TypeError):
                change()


class Subscribing(Fixture, TestCase):
    def setUp(self):
        super().setUp()
        self.url = f"/api/payments/journalists/{self.journalist.slug}/subscribe"
        self.story = self.published(price_mg=100)

    def subscribe(self):
        return self.client_for(self.reader).post(self.url, {"milligrams": 300, "key": self.key()})

    def body(self):
        return self.client_for(self.reader).get(f"/api/stories/{self.story.slug}").json()["body"]

    def expire(self):
        past = timezone.now() - timedelta(minutes=1)
        Voucher.objects.update(valid_end=past)
        Subscription.objects.update(paid_until=past)

    def test_opens_paid_stories_until_it_runs_out(self):
        self.assertEqual(self.subscribe().status_code, 201)
        self.assertIsNotNone(self.body())
        self.expire()
        self.assertIsNone(self.body())

    def test_renews_once_per_period(self):
        self.subscribe()
        self.assertEqual(services.renew_due(), (0, 0))
        self.expire()
        self.assertEqual(services.renew_due(), (1, 0))
        self.assertEqual(services.renew_due(), (0, 0))
        self.assertEqual(self.balance(self.payer), 400)
        self.assertIsNotNone(self.body())

    def test_ends_when_gold_runs_out(self):
        self.subscribe()
        services.request_withdrawal(self.payer, 600)
        self.expire()
        self.assertEqual(services.renew_due(), (0, 1))
        self.assertIn("short by 200", Subscription.objects.get().ended_because)
        self.assertBooksBalance()

    def test_a_price_rise_needs_a_new_yes(self):
        self.subscribe()
        self.expire()
        self.journalist.monthly_price_mg = 301
        self.journalist.save()
        self.assertEqual(services.renew_due(), (0, 1))
        self.assertEqual(self.balance(self.payer), 700)

    def test_cancel_keeps_paid_time_and_undo_is_free(self):
        self.subscribe()
        self.client_for(self.reader).delete(self.url)
        self.assertIsNotNone(self.body())
        self.assertEqual(self.subscribe().status_code, 200)
        self.assertEqual(self.balance(self.payer), 700)
        self.client_for(self.reader).delete(self.url)
        self.expire()
        self.assertEqual(services.renew_due(), (0, 0))


class VaultRules(Fixture, TestCase):
    def test_withdrawal_delivered(self):
        services.record_deposit(self.payer.account, 500, "R-2", self.editor)
        out = services.request_withdrawal(self.payer, 1200)
        self.assertBooksBalance()
        services.deliver_withdrawal(out, self.editor)
        self.assertEqual(list(GoldDeposit.objects.order_by("pk").values_list("remaining_milligrams", flat=True)), [0, 300])
        self.assertBooksBalance()
        with self.assertRaises(Exception):
            services.cancel_withdrawal(out, self.editor)

    def test_withdrawal_limits_and_cancelling(self):
        mine, other = self.client_for(self.reader), self.client_for(self.writer)
        self.assertEqual(mine.post("/api/payments/withdrawals", {"milligrams": 1001}).status_code, 409)
        self.assertEqual(mine.post("/api/payments/withdrawals", {"milligrams": 400}).status_code, 201)
        url = f"/api/payments/withdrawals/{Withdrawal.objects.get().pk}/cancel"
        self.assertEqual(other.post(url).status_code, 404)
        self.assertEqual(mine.post(url).status_code, 204)
        self.assertEqual(self.balance(self.payer), 1000)
        self.assertBooksBalance()

    def test_blocking_stops_payment(self):
        writer = self.client_for(self.writer)
        self.assertEqual(writer.put("/api/payments/blocks/rita").status_code, 204)
        tip = {"milligrams": 5, "key": self.key()}
        url = f"/api/payments/journalists/{self.journalist.slug}/tip"
        self.assertEqual(self.client_for(self.reader).post(url, tip).status_code, 402)
        writer.delete("/api/payments/blocks/rita")
        self.assertEqual(self.client_for(self.reader).post(url, tip | {"key": self.key()}).status_code, 201)

    def test_audit_notices_tampering(self):
        self.payer.account.__class__.objects.filter(pk=self.payer.account.pk).update(gold_milligram_balance=9999)
        self.assertEqual(len(services.audit()), 2)


@skipUnless(connection.vendor == "postgresql", "needs real row locks: run with DATABASE_URL=postgres://...")
class AtTheSameTime(Fixture, TransactionTestCase):
    def together(self, *jobs):
        gate, errors = threading.Barrier(len(jobs)), []

        def run(job):
            try:
                gate.wait()
                job()
            except Exception as error:  # noqa: BLE001
                errors.append(error)
            finally:
                connection.close()

        threads = [threading.Thread(target=run, args=(job,)) for job in jobs]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])

    def test_twelve_payments_cannot_overspend(self):
        self.together(*[lambda k=self.key(): services.pay(self.payer, self.payee, "tip", 300, k) for _ in range(12)])
        self.assertEqual(Offer.objects.filter(status="settled").count(), 3)
        self.assertEqual(self.balance(self.payer), 100)
        self.assertBooksBalance()

    def test_a_double_click_charges_once(self):
        key = self.key()
        self.together(*[lambda: services.pay(self.payer, self.payee, "tip", 100, key)] * 8)
        self.assertEqual(self.balance(self.payer), 900)

    def test_two_tabs_buy_a_story_once(self):
        story = self.published(price_mg=100)
        self.together(
            *[lambda k=self.key(): services.pay(self.payer, self.payee, "story", 100, k, story) for _ in range(6)]
        )
        self.assertEqual(self.balance(self.payer), 900)

    def test_paying_each_other_does_not_deadlock(self):
        services.record_deposit(self.payee.account, 1000, "R-9", self.editor)
        pairs = [(self.payer, self.payee), (self.payee, self.payer)] * 6
        self.together(*[lambda a=a, b=b, k=self.key(): services.pay(a, b, "tip", 50, k) for a, b in pairs])
        self.assertEqual(Offer.objects.filter(status="settled").count(), 12)
        self.assertBooksBalance()
