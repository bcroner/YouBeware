"""Publishing rules. A story is changed in public by publishing a new version, and no other way."""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from payments.models import Voucher
from youbeware.errors import Conflict

from .models import Journalist, Revision, Story

PUBLIC_FIELDS = ["kind", "title", "summary", "body", "video_url", "sources", "conflicts", "reply_sought"]


def snapshot(story):
    record = {field: getattr(story, field) for field in PUBLIC_FIELDS}
    record["media"] = [
        {"id": m.pk, "sha256": m.sha256, "caption": m.caption, "content_type": m.content_type}
        for m in story.media.all()
    ]
    return record


def missing(story):
    """What still has to be filled in before this story may be published."""
    needs = {}
    if not story.summary.strip():
        needs["summary"] = "Write a one-paragraph summary."
    if not story.body.strip():
        needs["body"] = "Write the story."
    if not story.conflicts.strip():
        needs["conflicts"] = "Disclose any conflict of interest, or write that you have none."
    if not story.original_work:
        needs["original_work"] = "Confirm that this is your own original work."
    if story.kind == Story.Kind.REPORT:
        if not story.sources:
            needs["sources"] = "A report needs at least one source."
        if not story.reply_sought.strip():
            needs["reply_sought"] = (
                "Say how you asked the people in this story for their side, or that it accuses no one."
            )
    return needs


def _require_complete(story):
    if needs := missing(story):
        raise ValidationError(needs)
    if story.journalist.status != Journalist.Status.APPROVED:
        raise Conflict("An editor has to approve your application before you can publish.")


@transaction.atomic
def publish(story):
    story = Story.objects.select_for_update().get(pk=story.pk)
    if story.status != Story.Status.DRAFT:
        raise Conflict("This story is not a draft.")
    _require_complete(story)
    now = timezone.now()
    story.status, story.published_at = Story.Status.PUBLISHED, now
    story.save()
    Revision.objects.create(
        story=story, number=1, reason=Revision.Reason.FIRST, snapshot=snapshot(story), created_at=now
    )
    return story


@transaction.atomic
def revise(story, changes, reason, note):
    story = Story.objects.select_for_update().get(pk=story.pk)
    if story.status != Story.Status.PUBLISHED:
        raise Conflict("Only a published story can be corrected or updated.")
    for field, value in changes.items():
        setattr(story, field, value)
    _require_complete(story)
    last = story.revisions.last()
    new = snapshot(story)
    if new == last.snapshot:
        raise Conflict("Nothing has changed since the last version.")
    story.save()
    Revision.objects.create(
        story=story,
        number=last.number + 1,
        reason=reason,
        note=note,
        snapshot=new,
        previous_hash=last.hash,
    )
    return story


def chain_intact(revisions):
    """True if no stored version has been altered, removed or reordered."""
    previous = ""
    for number, revision in enumerate(revisions, start=1):
        if (revision.number, revision.previous_hash) != (number, previous) or revision.compute_hash() != revision.hash:
            return False
        previous = revision.hash
    return True


def is_author(user, story):
    return user.is_authenticated and story.journalist.user_id == user.pk


def can_read(user, story):
    """Whether this person may read the full text and see the media."""
    if is_author(user, story) or (user.is_authenticated and user.is_staff):
        return True
    if story.status != Story.Status.PUBLISHED:
        return False
    if not story.price_mg:
        return True
    if not user.is_authenticated:
        return False
    return Voucher.objects.filter(
        Voucher.in_force(),
        Q(story=story) | Q(journalist__user_id=story.journalist.user_id),
        holder__user=user,
    ).exists()
