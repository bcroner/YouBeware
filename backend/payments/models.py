"""NOMGR's trade records, stored in a database.

Names follow NOMGR.hpp so a record here can be read against the struct it came
from. All gold is a whole number of milligrams.
"""

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import IntegrityError, models, transaction
from django.db.models import Q
from django.utils import timezone

from .vocabulary import NATURAL_PERSON_FORMS, BusinessForm


class TradeEntity(models.Model):
    """NOMGR's ID_Pool. Participants, accounts, offers, vouchers and deposits share one series."""

    @classmethod
    def mint(cls):
        # create_market() takes 0 and 1 for the state and its account.
        return cls.objects.create().pk + 1


class Participant(models.Model):
    nomgr_id = models.BigIntegerField(unique=True, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="participant"
    )
    # True for YouBeware itself, null for everyone else, so there can only be one.
    is_platform = models.BooleanField(null=True, unique=True, editable=False)
    business_form = models.IntegerField(choices=BusinessForm, default=BusinessForm.individual)
    bans = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="banned_by")

    @property
    def natural_person(self):
        return self.business_form in NATURAL_PERSON_FORMS

    def __str__(self):
        return self.user.username if self.user else "YouBeware"

    @classmethod
    def _get_or_open(cls, defaults=None, **who):
        found = cls.objects.select_related("account").filter(**who).first()
        if found:
            return found
        try:
            with transaction.atomic():
                made = cls.objects.create(nomgr_id=TradeEntity.mint(), **who, **(defaults or {}))
                Account.objects.create(nomgr_id=TradeEntity.mint(), participant=made)
                return made
        except IntegrityError:  # someone else opened it a moment ago
            return cls.objects.select_related("account").get(**who)

    @classmethod
    def for_user(cls, user):
        return cls._get_or_open(user=user)

    @classmethod
    def platform(cls):
        return cls._get_or_open(is_platform=True, defaults={"business_form": BusinessForm.c_corp})


class Account(models.Model):
    nomgr_id = models.BigIntegerField(unique=True, editable=False)
    participant = models.OneToOneField(Participant, on_delete=models.PROTECT, related_name="account")
    gold_milligram_balance = models.BigIntegerField(default=0, editable=False)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(gold_milligram_balance__gte=0), name="account_never_negative")
        ]

    def __str__(self):
        return f"{self.participant}'s account"


class GoldDeposit(models.Model):
    """Physical gold received into the vault. Withdrawals draw deposits down, oldest first."""

    nomgr_id = models.BigIntegerField(unique=True, editable=False)
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="deposits")
    gold_milligram_value = models.BigIntegerField(validators=[MinValueValidator(1)])
    remaining_milligrams = models.BigIntegerField(editable=False)
    reference = models.CharField(max_length=200, unique=True, help_text="Receipt or bar number. Each can be used once.")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, editable=False)
    deposit_date = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(remaining_milligrams__gte=0, remaining_milligrams__lte=models.F("gold_milligram_value")),
                name="deposit_remaining_in_range",
            )
        ]

    def __str__(self):
        return f"{self.gold_milligram_value} mg, {self.reference}"


class Offer(models.Model):
    """One payment: the payer gives gold and receives a voucher, or nothing for a tip."""

    class Kind(models.TextChoices):
        STORY = "story", "Story"
        SUBSCRIPTION = "subscription", "Subscription"
        TIP = "tip", "Tip"

    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        SETTLED = "settled", "Settled"
        REFUSED = "refused", "Refused"

    nomgr_id = models.BigIntegerField(unique=True, editable=False)
    kind = models.CharField(max_length=12, choices=Kind)
    status = models.CharField(max_length=8, choices=Status, default=Status.QUEUED)
    refusal = models.CharField(max_length=200, blank=True)
    payer = models.ForeignKey(Participant, on_delete=models.PROTECT, related_name="offers_made")
    payee = models.ForeignKey(Participant, on_delete=models.PROTECT, related_name="offers_received")
    story = models.ForeignKey("newsroom.Story", null=True, on_delete=models.PROTECT, related_name="offers")
    gives_gold_milligram_value = models.BigIntegerField(validators=[MinValueValidator(1)])
    journalist_milligrams = models.BigIntegerField()
    platform_milligrams = models.BigIntegerField()
    subscription_interval = models.PositiveIntegerField(default=0)
    interval_type = models.PositiveSmallIntegerField(default=0)
    idempotency_key = models.CharField(max_length=80)
    created_at = models.DateTimeField(default=timezone.now)
    settled_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["payer", "idempotency_key"], name="one_offer_per_key"),
            models.CheckConstraint(
                condition=Q(
                    gives_gold_milligram_value=models.F("journalist_milligrams") + models.F("platform_milligrams"),
                    journalist_milligrams__gte=0,
                    platform_milligrams__gte=0,
                    gives_gold_milligram_value__gt=0,
                ),
                name="offer_split_adds_up",
            ),
        ]


class Voucher(models.Model):
    """The right to read: one story for good, or everything by a journalist until valid_end."""

    nomgr_id = models.BigIntegerField(unique=True, editable=False)
    offer = models.OneToOneField(Offer, on_delete=models.PROTECT, related_name="voucher")
    holder = models.ForeignKey(Participant, on_delete=models.PROTECT, related_name="vouchers")
    story = models.ForeignKey("newsroom.Story", null=True, on_delete=models.PROTECT, related_name="vouchers")
    journalist = models.ForeignKey(Participant, null=True, on_delete=models.PROTECT, related_name="+")
    classification = models.IntegerField()
    title = models.CharField(max_length=250)
    valid_start = models.DateTimeField()
    valid_end = models.DateTimeField(null=True)
    gold_milligram_value = models.BigIntegerField()

    @staticmethod
    def in_force(at=None):
        at = at or timezone.now()
        return Q(valid_start__lte=at) & (Q(valid_end__isnull=True) | Q(valid_end__gt=at))


class Subscription(models.Model):
    reader = models.ForeignKey(Participant, on_delete=models.PROTECT, related_name="subscriptions")
    journalist = models.ForeignKey(Participant, on_delete=models.PROTECT, related_name="subscribers")
    price_milligrams = models.BigIntegerField()
    paid_until = models.DateTimeField()
    renews = models.BooleanField(default=True)
    ended_because = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["reader", "journalist"], name="one_subscription_each")]


class Withdrawal(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"

    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="withdrawals")
    milligrams = models.BigIntegerField(validators=[MinValueValidator(1)])
    status = models.CharField(max_length=10, choices=Status, default=Status.REQUESTED)
    requested_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True)
    closed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")


class LedgerEntry(models.Model):
    """Append-only. Every change to a balance has exactly one of these beside it."""

    class Reason(models.TextChoices):
        DEPOSIT = "deposit", "Gold deposited"
        PAYMENT = "payment", "Payment made"
        EARNING = "earning", "Journalist's cut"
        PLATFORM = "platform", "Platform's cut"
        WITHDRAWAL = "withdrawal", "Withdrawal requested"
        RETURNED = "returned", "Withdrawal cancelled"

    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="entries")
    reason = models.CharField(max_length=10, choices=Reason)
    milligrams = models.BigIntegerField()
    balance_after = models.BigIntegerField()
    offer = models.ForeignKey(Offer, null=True, on_delete=models.PROTECT, related_name="entries")
    deposit = models.ForeignKey(GoldDeposit, null=True, on_delete=models.PROTECT, related_name="+")
    withdrawal = models.ForeignKey(Withdrawal, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-id"]

    def save(self, *args, **kwargs):
        if self.pk:
            raise TypeError("Ledger entries are never changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise TypeError("Ledger entries are never deleted.")
