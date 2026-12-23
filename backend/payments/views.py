from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from newsroom.models import Journalist, Story
from youbeware.errors import Conflict

from . import services
from .models import Offer, Participant, Subscription, Voucher, Withdrawal
from .nomgr import NomgrUnavailable
from .vocabulary import GOLD

MOST_MG = 10**12  # a tonne of gold, far inside NOMGR's 64-bit range


def stamp(moment):
    """NOMGR times are 64-bit integers; 0 means open-ended."""
    return int(moment.timestamp()) if moment else 0


def as_nomgr_offer(offer):
    """The payment as a NOMGR Offer, field for field."""
    voucher = getattr(offer, "voucher", None)
    return {
        "id": offer.nomgr_id,
        "participants_offering": [offer.payer.nomgr_id],
        "participants_require": [offer.payee.nomgr_id, Participant.platform().nomgr_id],
        "gives_classifications": [GOLD],
        "gives_gold_milligram_value": offer.gives_gold_milligram_value,
        "receives": [voucher.nomgr_id] if voucher else [],
        "receives_classifications": [voucher.classification] if voucher else [],
        "receives_voucher_counts": [1] if voucher else [],
        "receives_gold_milligram_value": voucher.gold_milligram_value if voucher else 0,
        "valid_start": stamp(offer.created_at),
        "valid_end": stamp(voucher.valid_end) if voucher else 0,
        "subscription_interval": offer.subscription_interval,
        "interval_type": offer.interval_type,
        "intervals": 1 if offer.subscription_interval else 0,
    }


def describe(offer):
    return {
        "id": offer.nomgr_id,
        "kind": offer.kind,
        "status": offer.status,
        "refusal": offer.refusal,
        "paid_mg": offer.gives_gold_milligram_value,
        "journalist_mg": offer.journalist_milligrams,
        "platform_mg": offer.platform_milligrams,
        "created_at": offer.created_at,
        "nomgr_offer": as_nomgr_offer(offer),
    }


class Payment(serializers.Serializer):
    milligrams = serializers.IntegerField(min_value=1, max_value=MOST_MG)
    key = serializers.UUIDField()


class Amount(serializers.Serializer):
    milligrams = serializers.IntegerField(min_value=1, max_value=MOST_MG)


class PayView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "pay"

    def pay(self, request, journalist, kind, price=None, story=None):
        form = Payment(data=request.data)
        form.is_valid(raise_exception=True)
        milligrams = form.validated_data["milligrams"]
        if not journalist.can_earn:
            raise Conflict("This journalist cannot receive payments at the moment.")
        if price is not None and milligrams != price:
            raise Conflict(f"The price is now {price:,} mg. Check it and try again.")
        try:
            offer = services.pay(
                Participant.for_user(request.user),
                Participant.for_user(journalist.user),
                kind,
                milligrams,
                str(form.validated_data["key"]),
                story,
            )
        except NomgrUnavailable as error:
            return Response({"detail": str(error)}, status=503)
        if offer.status == Offer.Status.REFUSED:
            return Response({"detail": offer.refusal, "offer": describe(offer)}, status=402)
        return Response({"offer": describe(offer)}, status=201)


class BuyStory(PayView):
    def post(self, request, slug):
        story = get_object_or_404(Story.objects.select_related("journalist__user"), slug=slug, status=Story.Status.PUBLISHED)
        if not story.price_mg:
            raise Conflict("This story is free to read.")
        return self.pay(request, story.journalist, Offer.Kind.STORY, story.price_mg, story)


class Tip(PayView):
    def post(self, request, slug):
        return self.pay(request, get_object_or_404(Journalist, slug=slug), Offer.Kind.TIP)


class Subscribe(PayView):
    def _existing(self, request, journalist):
        return Subscription.objects.filter(
            reader=Participant.for_user(request.user), journalist=Participant.for_user(journalist.user)
        ).first()

    def post(self, request, slug):
        journalist = get_object_or_404(Journalist, slug=slug)
        if not journalist.monthly_price_mg:
            raise Conflict("This journalist does not offer subscriptions.")
        sub = self._existing(request, journalist)
        if sub and not sub.renews and sub.paid_until > timezone.now():
            # Already paid for: turn renewal back on, take nothing.
            sub.renews, sub.ended_because = True, ""
            sub.save(update_fields=["renews", "ended_because"])
            return Response({"offer": None}, status=200)
        return self.pay(request, journalist, Offer.Kind.SUBSCRIPTION, journalist.monthly_price_mg)

    def delete(self, request, slug):
        sub = self._existing(request, get_object_or_404(Journalist, slug=slug))
        if sub:
            sub.renews, sub.ended_because = False, "You cancelled it."
            sub.save(update_fields=["renews", "ended_because"])
        return Response(status=204)


class Receipt(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, nomgr_id):
        me = Participant.for_user(request.user)
        offer = get_object_or_404(Offer.objects.select_related("payer", "payee", "voucher"), nomgr_id=nomgr_id)
        if me.pk not in (offer.payer_id, offer.payee_id):
            return Response({"detail": "No such payment."}, status=404)
        return Response(describe(offer))


class Wallet(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        me = Participant.for_user(request.user)
        entries = me.account.entries.select_related("offer__payee__user", "offer__story")[:100]
        subs = me.subscriptions.select_related("journalist__user__journalist").order_by("-paid_until")
        owned = me.vouchers.filter(Voucher.in_force(), story__isnull=False).select_related("story").order_by("-id")
        return Response(
            {
                "balance_mg": me.account.gold_milligram_balance,
                "account_id": me.account.nomgr_id,
                "entries": [
                    {
                        "id": e.pk,
                        "reason": e.reason,
                        "label": e.get_reason_display(),
                        "about": e.offer and (e.offer.story.title if e.offer.story else f"{e.offer.get_kind_display()}, {e.offer.payee}"),
                        "offer_id": e.offer and e.offer.nomgr_id,
                        "milligrams": e.milligrams,
                        "balance_after": e.balance_after,
                        "created_at": e.created_at,
                    }
                    for e in entries
                ],
                "subscriptions": [
                    {
                        "slug": s.journalist.user.journalist.slug,
                        "name": s.journalist.user.journalist.name,
                        "price_mg": s.price_milligrams,
                        "paid_until": s.paid_until,
                        "renews": s.renews,
                        "ended_because": s.ended_because,
                    }
                    for s in subs
                ],
                "stories": [{"slug": v.story.slug, "title": v.story.title} for v in owned],
                "withdrawals": [
                    {"id": w.pk, "milligrams": w.milligrams, "status": w.status, "requested_at": w.requested_at}
                    for w in me.account.withdrawals.order_by("-id")[:20]
                ],
                "blocked": list(me.bans.filter(user__isnull=False).values_list("user__username", flat=True)),
            }
        )


class Withdrawals(APIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "pay"

    def post(self, request):
        form = Amount(data=request.data)
        form.is_valid(raise_exception=True)
        services.request_withdrawal(Participant.for_user(request.user), form.validated_data["milligrams"])
        return Response(status=201)


class CancelWithdrawal(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        mine = Withdrawal.objects.filter(account__participant__user=request.user)
        services.cancel_withdrawal(get_object_or_404(mine, pk=pk), request.user)
        return Response(status=204)


class Block(APIView):
    """A NOMGR boycott: neither person can pay the other while it stands."""

    permission_classes = [IsAuthenticated]

    def _other(self, username):
        return get_object_or_404(Participant, user__username=username)

    def put(self, request, username):
        me, other = Participant.for_user(request.user), self._other(username)
        if me == other:
            raise Conflict("You cannot block yourself.")
        me.bans.add(other)
        return Response(status=204)

    def delete(self, request, username):
        Participant.for_user(request.user).bans.remove(self._other(username))
        return Response(status=204)
