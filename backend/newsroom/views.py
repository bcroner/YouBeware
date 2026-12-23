from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from payments.models import LedgerEntry, Participant, Voucher
from payments.vocabulary import BusinessForm
from youbeware.errors import Conflict

from . import files, services
from .models import Challenge, Journalist, Media, Revision, Story
from .serializers import (
    AnswerInput,
    ApplicationSerializer,
    ChallengeInput,
    DraftSerializer,
    ProfileSerializer,
    RevisionInput,
)

PAGE = 20


def with_record(stories):
    return stories.select_related("journalist__user").annotate(
        n_versions=Count("revisions", distinct=True),
        n_corrections=Count("revisions", filter=Q(revisions__reason="correction"), distinct=True),
        n_open=Count("challenges", filter=Q(challenges__status="open"), distinct=True),
        n_answered=Count("challenges", filter=Q(challenges__status__in=["stands", "corrected"]), distinct=True),
    )


def card(story):
    return {
        "slug": story.slug,
        "kind": story.kind,
        "status": story.status,
        "title": story.title,
        "summary": story.summary,
        "price_mg": story.price_mg,
        "published_at": story.published_at,
        "journalist": {
            "slug": story.journalist.slug,
            "name": story.journalist.name,
            "monthly_price_mg": story.journalist.monthly_price_mg,
            "can_earn": story.journalist.can_earn,
        },
        "record": {
            "sources": len(story.sources),
            "corrections": story.n_corrections,
            "challenges_open": story.n_open,
            "challenges_answered": story.n_answered,
        },
    }


class Feed(APIView):
    """Newest first, always. Price, payments and popularity have no effect on the order."""

    def get(self, request):
        stories = with_record(Story.objects.filter(status=Story.Status.PUBLISHED))
        if (kind := request.query_params.get("kind")) in Story.Kind.values:
            stories = stories.filter(kind=kind)
        if words := request.query_params.get("q", "").replace("\x00", "").strip()[:100]:
            stories = stories.filter(
                Q(title__icontains=words) | Q(summary__icontains=words) | Q(journalist__name__icontains=words)
            )
        try:
            page = min(max(int(request.query_params.get("page", 1)), 1), 10_000)
        except ValueError:
            page = 1
        found = list(stories.order_by("-published_at", "-id")[(page - 1) * PAGE : page * PAGE + 1])
        return Response({"stories": [card(s) for s in found[:PAGE]], "more": len(found) > PAGE})


def find_public(slug):
    return get_object_or_404(with_record(Story.objects.exclude(status=Story.Status.DRAFT)), slug=slug)


class StoryPage(APIView):
    def get(self, request, slug):
        story = find_public(slug)
        if story.status == Story.Status.REMOVED:
            return Response(
                {"slug": story.slug, "status": "removed", "title": story.title, "removed_reason": story.removed_reason}
            )
        readable = services.can_read(request.user, story)
        shown = story.revisions.last()
        # Sources, disclosures and disputes are never behind the price.
        page = card(story) | {
            "readable": readable,
            "mine": services.is_author(request.user, story),
            "body": story.body if readable else None,
            "video_url": story.video_url if readable else None,
            "media": shown.snapshot["media"] if readable else [],
            "sources": story.sources,
            "conflicts": story.conflicts,
            "reply_sought": story.reply_sought,
            "version": shown.number,
        }
        return Response(page)


class Versions(APIView):
    def get(self, request, slug):
        story = find_public(slug)
        if story.status == Story.Status.REMOVED:
            raise Http404
        readable = services.can_read(request.user, story)
        versions = list(story.revisions.all())
        return Response(
            {
                "intact": services.chain_intact(versions),
                "versions": [
                    {
                        "number": v.number,
                        "reason": v.reason,
                        "label": v.get_reason_display(),
                        "note": v.note,
                        "created_at": v.created_at,
                        "hash": v.hash,
                        "title": v.snapshot["title"],
                        "body": v.snapshot["body"] if readable else None,
                    }
                    for v in reversed(versions)
                ],
            }
        )


def show_challenge(c, viewer):
    return {
        "id": c.pk,
        "reader": c.reader.username,
        "claim": c.claim,
        "evidence": c.evidence,
        "evidence_url": c.evidence_url,
        "version": c.revision_number,
        "status": c.status,
        "label": c.get_status_display(),
        "answer": c.answer,
        "created_at": c.created_at,
        "answered_at": c.answered_at,
        "can_answer": c.status == Challenge.Status.OPEN and services.is_author(viewer, c.story),
    }


class Challenges(APIView):
    @property
    def throttle_scope(self):
        return "challenge" if self.request.method == "POST" else None

    def get(self, request, slug):
        story = find_public(slug)
        shown = story.challenges.exclude(status=Challenge.Status.REMOVED).select_related("reader", "story__journalist")
        return Response([show_challenge(c, request.user) for c in shown])

    def post(self, request, slug):
        story = find_public(slug)
        if story.status != Story.Status.PUBLISHED:
            raise Conflict("This story has been removed.")
        if services.is_author(request.user, story):
            raise Conflict("Publish a correction instead of challenging your own story.")
        if not services.can_read(request.user, story):
            raise Conflict("Read the full story before you challenge it.")
        form = ChallengeInput(data=request.data)
        form.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                made = Challenge.objects.create(
                    story=story, reader=request.user, revision_number=story.n_versions, **form.validated_data
                )
        except IntegrityError:
            raise Conflict("Your earlier challenge to this story is still waiting for an answer.") from None
        return Response(show_challenge(made, request.user), status=201)


class Answer(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request, pk):
        mine = Challenge.objects.select_for_update().filter(story__journalist__user=request.user)
        challenge = get_object_or_404(mine, pk=pk)
        if challenge.status != Challenge.Status.OPEN:
            raise Conflict("You have already answered this challenge.")
        form = AnswerInput(data=request.data)
        form.is_valid(raise_exception=True)
        if form.validated_data["status"] == Challenge.Status.CORRECTED and not challenge.story.revisions.filter(
            number__gt=challenge.revision_number, reason=Revision.Reason.CORRECTION
        ).exists():
            raise Conflict("Publish the correction first, then mark this challenge as corrected.")
        challenge.status, challenge.answer = form.validated_data["status"], form.validated_data["answer"]
        challenge.answered_at = timezone.now()
        challenge.save()
        return Response(show_challenge(challenge, request.user))


class JournalistPage(APIView):
    def get(self, request, slug):
        shown = [Journalist.Status.APPROVED, Journalist.Status.SUSPENDED]
        person = get_object_or_404(Journalist.objects.select_related("user"), slug=slug, status__in=shown)
        stories = with_record(person.stories.filter(status=Story.Status.PUBLISHED))
        challenges = Challenge.objects.filter(story__journalist=person, story__status=Story.Status.PUBLISHED)
        tally = challenges.aggregate(
            open=Count("id", filter=Q(status="open")),
            stands=Count("id", filter=Q(status="stands")),
            corrected=Count("id", filter=Q(status="corrected")),
        )
        subscribed = renews = False
        if request.user.is_authenticated:
            me = Participant.for_user(request.user)
            subscribed = me.vouchers.filter(Voucher.in_force(), journalist__user=person.user).exists()
            renews = me.subscriptions.filter(journalist__user=person.user, renews=True).exists()
        return Response(
            {
                "slug": person.slug,
                "name": person.name,
                "username": person.user.username,
                "beat": person.beat,
                "bio": person.bio,
                "funding": person.funding,
                "status": person.status,
                "can_earn": person.can_earn,
                "monthly_price_mg": person.monthly_price_mg,
                "subscribed": subscribed,
                "renews": renews,
                "record": {
                    "stories": stories.count(),
                    "corrections": Revision.objects.filter(
                        story__journalist=person, story__status=Story.Status.PUBLISHED, reason="correction"
                    ).count(),
                    "challenges_open": tally["open"],
                    "challenges_stands": tally["stands"],
                    "challenges_corrected": tally["corrected"],
                    "removed": person.stories.filter(status=Story.Status.REMOVED).count(),
                },
                "stories": [card(s) for s in stories.order_by("-published_at", "-id")[:100]],
            }
        )


class MediaFile(APIView):
    def get(self, request, pk):
        media = get_object_or_404(Media.objects.select_related("story__journalist"), pk=pk)
        story = media.story
        if not services.can_read(request.user, story):
            raise Http404
        if not services.is_author(request.user, story):
            shown = story.revisions.last()
            if not shown or pk not in [m["id"] for m in shown.snapshot["media"]]:
                raise Http404
        return files.serve(request, media)

    def delete(self, request, pk):
        media = get_object_or_404(Media, pk=pk, story__journalist__user_id=request.user.pk)
        for version in media.story.revisions.all():
            if pk in [m["id"] for m in version.snapshot["media"]]:
                raise Conflict("Published media stays on the record.")
        media.file.delete(save=False)
        media.delete()
        return Response(status=204)


# --- The journalist's side --------------------------------------------------


class MyNewsroom(APIView):
    permission_classes = [IsAuthenticated]

    def me(self):
        return get_object_or_404(Journalist, user=self.request.user)

    def story(self, slug):
        return get_object_or_404(Story.objects.select_related("journalist"), journalist__user=self.request.user, slug=slug)

    @staticmethod
    def show(story):
        return DraftSerializer(story).data | {
            "slug": story.slug,
            "status": story.status,
            "removed_reason": story.removed_reason,
            "missing": services.missing(story),
            "media": [
                {"id": m.pk, "caption": m.caption, "content_type": m.content_type, "sha256": m.sha256}
                for m in story.media.all()
            ],
        }


class Newsroom(MyNewsroom):
    def get(self, request):
        forms = [{"value": v, "label": label} for v, label in BusinessForm.choices]
        person = Journalist.objects.filter(user=request.user).first()
        if person is None:
            return Response({"journalist": None, "business_forms": forms})
        earned = (
            LedgerEntry.objects.filter(account__participant__user=request.user, reason=LedgerEntry.Reason.EARNING)
            .aggregate(n=Sum("milligrams"))["n"]
            or 0
        )
        stories = with_record(person.stories.all()).order_by(F("published_at").desc(nulls_first=True), "-id")
        waiting = Challenge.objects.filter(story__journalist=person, status=Challenge.Status.OPEN).select_related("story")
        return Response(
            {
                "journalist": ApplicationSerializer(person).data
                | {
                    "slug": person.slug,
                    "status": person.status,
                    "label": person.get_status_display(),
                    "editor_note": person.editor_note,
                    "monthly_price_mg": person.monthly_price_mg,
                },
                "business_forms": forms,
                "earned_mg": earned,
                "stories": [card(s) for s in stories],
                "waiting": [{"id": c.pk, "claim": c.claim, "slug": c.story.slug, "title": c.story.title} for c in waiting],
            }
        )


class Application(MyNewsroom):
    @transaction.atomic
    def post(self, request):
        person = Journalist.objects.filter(user=request.user).first()
        if person and person.status not in (Journalist.Status.PENDING, Journalist.Status.DECLINED):
            raise Conflict("Your application has already been decided.")
        form = ApplicationSerializer(person, data=request.data)
        form.is_valid(raise_exception=True)
        participant = Participant.for_user(request.user)
        participant.business_form = form.validated_data.pop("business_form")
        participant.save(update_fields=["business_form"])
        form.save(user=request.user, status=Journalist.Status.PENDING)
        return Response(status=201)


class Profile(MyNewsroom):
    def patch(self, request):
        form = ProfileSerializer(self.me(), data=request.data, partial=True)
        form.is_valid(raise_exception=True)
        form.save()
        return Response(form.data)


class Drafts(MyNewsroom):
    def post(self, request):
        person = self.me()
        form = DraftSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        return Response(self.show(form.save(journalist=person)), status=201)


class Draft(MyNewsroom):
    def get(self, request, slug):
        return Response(self.show(self.story(slug)))

    @transaction.atomic
    def patch(self, request, slug):
        # Locked, so a slow save cannot land on a story that was just published.
        story = get_object_or_404(Story.objects.select_for_update(), journalist__user=request.user, slug=slug)
        if story.status != Story.Status.DRAFT:
            raise Conflict("This story is public. Publish a correction or an update instead.")
        form = DraftSerializer(story, data=request.data, partial=True)
        form.is_valid(raise_exception=True)
        return Response(self.show(form.save()))

    @transaction.atomic
    def delete(self, request, slug):
        story = get_object_or_404(Story.objects.select_for_update(), journalist__user=request.user, slug=slug)
        if story.status != Story.Status.DRAFT:
            raise Conflict("Published stories cannot be deleted.")
        stored = [m.file for m in story.media.all()]
        story.delete()
        transaction.on_commit(lambda: [f.storage.delete(f.name) for f in stored])
        return Response(status=204)


class Publish(MyNewsroom):
    def post(self, request, slug):
        return Response(self.show(services.publish(self.story(slug))))


class Revise(MyNewsroom):
    def post(self, request, slug):
        form = RevisionInput(data=request.data, partial=True)
        form.is_valid(raise_exception=True)
        changes = dict(form.validated_data)
        reason, note = changes.pop("reason", None), changes.pop("note", None)
        if not reason or not note:
            raise serializers.ValidationError({"note": "Say what you changed and why."})
        return Response(self.show(services.revise(self.story(slug), changes, reason, note)))


class Price(MyNewsroom):
    def put(self, request, slug):
        form = DraftSerializer(data={"price_mg": request.data.get("price_mg")}, partial=True)
        form.is_valid(raise_exception=True)
        story = self.story(slug)
        Story.objects.filter(pk=story.pk).update(price_mg=form.validated_data["price_mg"])
        return Response(status=204)


class Upload(MyNewsroom):
    def post(self, request, slug):
        story = self.story(slug)
        if story.status == Story.Status.REMOVED:
            raise Conflict("This story has been removed.")
        upload, caption = request.FILES.get("file"), str(request.data.get("caption", "")).strip()[:300]
        if upload is None:
            raise serializers.ValidationError({"file": "Choose a file."})
        if not caption:
            raise serializers.ValidationError({"caption": "Say what the picture or video shows."})
        kind, digest = files.inspect(upload)
        taken = (
            Media.objects.filter(sha256=digest, story__status=Story.Status.PUBLISHED)
            .exclude(story__journalist=story.journalist)
            .select_related("story__journalist")
            .first()
        )
        if taken:
            raise Conflict(f"{taken.story.journalist.name} already published this exact file. Post your own work.")
        upload.name = f"{digest[:16]}.{files.EXTENSIONS[kind]}"
        Media.objects.create(
            story=story, file=upload, content_type=kind, sha256=digest, caption=caption, size=upload.size
        )
        return Response(self.show(story), status=201)
