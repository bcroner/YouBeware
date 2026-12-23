import hashlib
import json
import secrets

from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

PRICE_CAP = [MaxValueValidator(10**12)]


def unique_slug(text):
    return f"{slugify(text)[:70].strip('-') or 'story'}-{secrets.token_hex(3)}"


class Journalist(models.Model):
    """An independent journalist's public profile. Editors approve it before anything can be published."""

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for review"
        APPROVED = "approved", "Approved"
        DECLINED = "declined", "Declined"
        SUSPENDED = "suspended", "Suspended"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="journalist")
    slug = models.SlugField(max_length=90, unique=True, editable=False)
    name = models.CharField(max_length=80)
    beat = models.CharField(max_length=80)
    bio = models.TextField(max_length=2000)
    funding = models.TextField(max_length=2000, help_text="Who pays for this work, shown on every profile.")
    work_samples = models.TextField(max_length=2000, help_text="Seen by editors only.")
    monthly_price_mg = models.PositiveBigIntegerField(default=0, validators=PRICE_CAP)
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)
    editor_note = models.TextField(blank=True, help_text="Shown to the journalist.")
    applied_at = models.DateTimeField(default=timezone.now, editable=False)

    @property
    def can_earn(self):
        return self.status == self.Status.APPROVED and self.user.is_active

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self.name)
        super().save(*args, **kwargs)


class Story(models.Model):
    class Kind(models.TextChoices):
        REPORT = "report", "Report"
        ANALYSIS = "analysis", "Analysis"
        OPINION = "opinion", "Opinion"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        REMOVED = "removed", "Removed"

    journalist = models.ForeignKey(Journalist, on_delete=models.PROTECT, related_name="stories")
    slug = models.SlugField(max_length=90, unique=True, editable=False)
    status = models.CharField(max_length=10, choices=Status, default=Status.DRAFT)
    kind = models.CharField(max_length=10, choices=Kind, default=Kind.REPORT)
    title = models.CharField(max_length=200)
    summary = models.TextField(max_length=600, blank=True)
    body = models.TextField(max_length=200_000, blank=True)
    video_url = models.URLField(max_length=300, blank=True)
    sources = models.JSONField(default=list, blank=True)
    conflicts = models.TextField(max_length=2000, blank=True)
    reply_sought = models.TextField(max_length=2000, blank=True)
    original_work = models.BooleanField(default=False)
    price_mg = models.PositiveBigIntegerField(default=0, validators=PRICE_CAP)
    created_at = models.DateTimeField(default=timezone.now, editable=False)
    published_at = models.DateTimeField(null=True, editable=False)
    removed_reason = models.TextField(blank=True, help_text="Shown to the public in place of the story.")

    class Meta:
        ordering = ["-published_at", "-id"]
        verbose_name_plural = "stories"

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self.title)
        super().save(*args, **kwargs)


class Media(models.Model):
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="media")
    file = models.FileField(upload_to="stories/%Y/%m")
    content_type = models.CharField(max_length=40)
    sha256 = models.CharField(max_length=64)
    caption = models.CharField(max_length=300)
    size = models.PositiveBigIntegerField()

    class Meta:
        ordering = ["id"]
        verbose_name_plural = "media"


class Revision(models.Model):
    """One published version of a story. Never edited: each carries the hash of the one before it."""

    class Reason(models.TextChoices):
        FIRST = "first", "First published"
        CORRECTION = "correction", "Correction"
        UPDATE = "update", "Update"

    story = models.ForeignKey(Story, on_delete=models.PROTECT, related_name="revisions")
    number = models.PositiveIntegerField()
    reason = models.CharField(max_length=10, choices=Reason)
    note = models.TextField(max_length=1000, blank=True)
    snapshot = models.JSONField()
    created_at = models.DateTimeField(default=timezone.now)
    previous_hash = models.CharField(max_length=64, blank=True)
    hash = models.CharField(max_length=64)

    class Meta:
        ordering = ["number"]
        constraints = [models.UniqueConstraint(fields=["story", "number"], name="one_revision_per_number")]

    def compute_hash(self):
        record = {
            "previous": self.previous_hash,
            "story": self.story_id,
            "number": self.number,
            "reason": self.reason,
            "note": self.note,
            "at": self.created_at.isoformat(),
            "snapshot": self.snapshot,
        }
        text = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return hashlib.sha256(text.encode()).hexdigest()

    def save(self, *args, **kwargs):
        if self.pk:
            raise TypeError("Published versions are never changed. Publish a new one.")
        self.hash = self.compute_hash()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise TypeError("Published versions are never deleted.")


class Challenge(models.Model):
    """A reader disputes a specific claim, in public. The journalist answers in public."""

    class Status(models.TextChoices):
        OPEN = "open", "Waiting for an answer"
        STANDS = "stands", "Journalist stands by it"
        CORRECTED = "corrected", "Story corrected"
        REMOVED = "removed", "Removed by an editor"

    story = models.ForeignKey(Story, on_delete=models.PROTECT, related_name="challenges")
    reader = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="challenges")
    revision_number = models.PositiveIntegerField()
    claim = models.CharField(max_length=500)
    evidence = models.TextField(max_length=3000)
    evidence_url = models.URLField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status, default=Status.OPEN)
    answer = models.TextField(max_length=3000, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    answered_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["story", "reader"], condition=models.Q(status="open"), name="one_open_challenge_per_reader"
            )
        ]
