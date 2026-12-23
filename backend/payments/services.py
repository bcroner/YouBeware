"""Everything that moves gold. Nothing else in the project may change a balance."""

from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from youbeware.errors import Conflict

from . import nomgr
from .models import (
    Account,
    GoldDeposit,
    LedgerEntry,
    Offer,
    Participant,
    Subscription,
    TradeEntity,
    Voucher,
    Withdrawal,
)
from .vocabulary import INTERVAL_DAYS, INTERVAL_NONE, OTHER_SERVICE

Reason = LedgerEntry.Reason


def split(milligrams):
    """The journalist's cut and the platform's. A fraction of a milligram goes to the journalist."""
    platform = milligrams * (10000 - settings.JOURNALIST_CUT_BPS) // 10000
    return milligrams - platform, platform


def vault_milligrams():
    """Gold that backs account balances: what is held, less what is waiting to be collected."""
    held = GoldDeposit.objects.aggregate(n=Sum("remaining_milligrams"))["n"] or 0
    leaving = Withdrawal.objects.filter(status=Withdrawal.Status.REQUESTED).aggregate(n=Sum("milligrams"))["n"] or 0
    return held - leaving


def _lock_accounts(*participants):
    """Lock in id order, so two payments between the same people cannot deadlock."""
    ids = [p.pk for p in participants]
    return {a.participant_id: a for a in Account.objects.select_for_update().filter(participant__in=ids).order_by("pk")}


def _post(account, reason, milligrams, **links):
    account.gold_milligram_balance += milligrams
    account.save(update_fields=["gold_milligram_balance"])
    LedgerEntry.objects.create(
        account=account, reason=reason, milligrams=milligrams, balance_after=account.gold_milligram_balance, **links
    )


# --- Payments -------------------------------------------------------------


def pay(payer, payee, kind, milligrams, key, story=None):
    """Queue an offer, then settle it. NOMGR is asked at both steps, as its queue does.

    The same key always means the same payment: sending it again returns the
    first result, or finishes a payment that was interrupted.
    """
    if payer == payee:
        raise Conflict("You cannot pay yourself.")

    offer = Offer.objects.filter(payer=payer, idempotency_key=key).first()
    if offer is None:
        try:
            offer = _enqueue(payer, payee, kind, milligrams, key, story)
        except IntegrityError:
            offer = Offer.objects.get(payer=payer, idempotency_key=key)

    if (offer.payee_id, offer.kind, offer.gives_gold_milligram_value, offer.story_id) != (
        payee.pk,
        kind,
        milligrams,
        story.pk if story else None,
    ):
        raise Conflict("That payment key was already used for a different payment.")
    return settle(offer) if offer.status == Offer.Status.QUEUED else offer


def _ask_nomgr(offer, balance):
    return nomgr.check(
        offer.nomgr_id,
        offer.gives_gold_milligram_value,
        vault_milligrams(),
        balance,
        offer.payer,
        [offer.payee, Participant.platform()],
    )


@transaction.atomic
def _enqueue(payer, payee, kind, milligrams, key, story):
    journalist_cut, platform_cut = split(milligrams)
    repeats = kind == Offer.Kind.SUBSCRIPTION
    offer = Offer.objects.create(
        nomgr_id=TradeEntity.mint(),
        kind=kind,
        payer=payer,
        payee=payee,
        story=story,
        gives_gold_milligram_value=milligrams,
        journalist_milligrams=journalist_cut,
        platform_milligrams=platform_cut,
        subscription_interval=settings.SUBSCRIPTION_DAYS if repeats else 0,
        interval_type=INTERVAL_DAYS if repeats else INTERVAL_NONE,
        idempotency_key=key,
    )
    balance = Account.objects.get(participant=payer).gold_milligram_balance
    return _refuse_unless_clear(offer, _ask_nomgr(offer, balance))


def _refuse_unless_clear(offer, verdict):
    return offer if verdict.clear else _refuse(offer, verdict.message)


def _refuse(offer, why):
    offer.status, offer.refusal = Offer.Status.REFUSED, why
    offer.save(update_fields=["status", "refusal"])
    return offer


@transaction.atomic
def settle(offer):
    platform = Participant.platform()
    # The accounts are locked before the offer is re-read, so whoever holds the
    # payer's account decides alone.
    accounts = _lock_accounts(offer.payer, offer.payee, platform)
    offer = Offer.objects.select_for_update(of=("self",)).select_related("payer", "payee", "story").get(pk=offer.pk)
    if offer.status != Offer.Status.QUEUED:
        return offer

    now = timezone.now()
    held = Voucher.objects.filter(Voucher.in_force(now), holder=offer.payer)
    if offer.kind == Offer.Kind.STORY and held.filter(story=offer.story).exists():
        return _refuse(offer, "You already own this story.")
    if offer.kind == Offer.Kind.SUBSCRIPTION and held.filter(journalist=offer.payee).exists():
        return _refuse(offer, "You already subscribe to this journalist.")

    payer = accounts[offer.payer_id]
    verdict = _ask_nomgr(offer, payer.gold_milligram_balance)
    if not verdict.clear:
        return _refuse(offer, verdict.message)

    _post(payer, Reason.PAYMENT, -offer.gives_gold_milligram_value, offer=offer)
    _post(accounts[offer.payee_id], Reason.EARNING, offer.journalist_milligrams, offer=offer)
    if offer.platform_milligrams:
        _post(accounts[platform.pk], Reason.PLATFORM, offer.platform_milligrams, offer=offer)

    offer.status, offer.settled_at = Offer.Status.SETTLED, now
    offer.save(update_fields=["status", "settled_at"])

    if offer.kind != Offer.Kind.TIP:
        subscribing = offer.kind == Offer.Kind.SUBSCRIPTION
        until = now + timedelta(days=settings.SUBSCRIPTION_DAYS) if subscribing else None
        Voucher.objects.create(
            nomgr_id=TradeEntity.mint(),
            offer=offer,
            holder=offer.payer,
            story=offer.story,
            journalist=offer.payee if subscribing else None,
            classification=OTHER_SERVICE,
            title=f"Subscription to {offer.payee}" if subscribing else offer.story.title,
            valid_start=now,
            valid_end=until,
            gold_milligram_value=offer.gives_gold_milligram_value,
        )
        if subscribing:
            Subscription.objects.update_or_create(
                reader=offer.payer,
                journalist=offer.payee,
                defaults={
                    "price_milligrams": offer.gives_gold_milligram_value,
                    "paid_until": until,
                    "renews": True,
                    "ended_because": "",
                },
            )
    return offer


def renew_due(now=None):
    """Charge subscriptions whose paid time has run out. Safe to run as often as you like."""
    now = now or timezone.now()
    renewed = ended = 0
    due = Subscription.objects.filter(renews=True, paid_until__lte=now).select_related("reader", "journalist__user")
    for sub in due:
        profile = sub.journalist.user.journalist
        if not profile.can_earn:
            why = "The journalist is no longer publishing here."
        elif not profile.monthly_price_mg:
            why = "The journalist stopped offering subscriptions."
        elif profile.monthly_price_mg > sub.price_milligrams:
            # A higher price needs a fresh yes from the reader.
            why = "The price went up. Subscribe again if you agree to it."
        else:
            offer = pay(
                sub.reader,
                sub.journalist,
                Offer.Kind.SUBSCRIPTION,
                profile.monthly_price_mg,
                f"renew:{sub.pk}:{sub.paid_until.isoformat()}",
            )
            if offer.status == Offer.Status.SETTLED:
                renewed += 1
                continue
            why = offer.refusal
        # Only end the period we looked at, in case the reader has just resubscribed.
        ended += Subscription.objects.filter(pk=sub.pk, paid_until=sub.paid_until).update(
            renews=False, ended_because=why
        )
    return renewed, ended


# --- The vault ------------------------------------------------------------


@transaction.atomic
def record_deposit(account, milligrams, reference, staff):
    account = Account.objects.select_for_update().get(pk=account.pk)
    deposit = GoldDeposit.objects.create(
        nomgr_id=TradeEntity.mint(),
        account=account,
        gold_milligram_value=milligrams,
        remaining_milligrams=milligrams,
        reference=reference,
        recorded_by=staff,
    )
    _post(account, Reason.DEPOSIT, milligrams, deposit=deposit)
    return deposit


@transaction.atomic
def request_withdrawal(participant, milligrams):
    account = _lock_accounts(participant)[participant.pk]
    if milligrams > account.gold_milligram_balance:
        raise Conflict("That is more gold than your account holds.")
    withdrawal = Withdrawal.objects.create(account=account, milligrams=milligrams)
    _post(account, Reason.WITHDRAWAL, -milligrams, withdrawal=withdrawal)
    return withdrawal


def _open_withdrawal(withdrawal):
    account = Account.objects.select_for_update().get(pk=withdrawal.account_id)
    withdrawal = Withdrawal.objects.select_for_update().get(pk=withdrawal.pk)
    if withdrawal.status != Withdrawal.Status.REQUESTED:
        raise Conflict("That withdrawal is already closed.")
    return account, withdrawal


def _close(withdrawal, status, by):
    withdrawal.status, withdrawal.closed_at, withdrawal.closed_by = status, timezone.now(), by
    withdrawal.save(update_fields=["status", "closed_at", "closed_by"])


@transaction.atomic
def cancel_withdrawal(withdrawal, by):
    account, withdrawal = _open_withdrawal(withdrawal)
    _close(withdrawal, Withdrawal.Status.CANCELLED, by)
    _post(account, Reason.RETURNED, withdrawal.milligrams, withdrawal=withdrawal)


@transaction.atomic
def deliver_withdrawal(withdrawal, by):
    """The gold has physically left the vault."""
    _, withdrawal = _open_withdrawal(withdrawal)
    need = withdrawal.milligrams
    for deposit in GoldDeposit.objects.select_for_update().filter(remaining_milligrams__gt=0).order_by("pk"):
        take = min(need, deposit.remaining_milligrams)
        deposit.remaining_milligrams -= take
        deposit.save(update_fields=["remaining_milligrams"])
        need -= take
        if not need:
            break
    if need:
        raise Conflict("The vault holds less gold than this withdrawal. Run `manage.py audit_ledger`.")
    _close(withdrawal, Withdrawal.Status.DELIVERED, by)


def audit():
    """Recompute the books from the entries. Returns a list of problems; empty means they balance."""
    problems = []
    for account in Account.objects.annotate(total=Sum("entries__milligrams")):
        if (account.total or 0) != account.gold_milligram_balance:
            problems.append(f"{account}: entries add to {account.total or 0}, balance is {account.gold_milligram_balance}")
    for offer in Offer.objects.annotate(total=Sum("entries__milligrams")).filter(status=Offer.Status.SETTLED):
        if offer.total != 0:
            problems.append(f"Offer {offer.nomgr_id}: entries add to {offer.total}, not zero")
    owed = Account.objects.aggregate(n=Sum("gold_milligram_balance"))["n"] or 0
    if owed != vault_milligrams():
        problems.append(f"Accounts hold {owed} mg but the vault backs {vault_milligrams()} mg")
    return problems
