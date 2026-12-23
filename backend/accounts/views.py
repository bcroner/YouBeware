from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from payments.models import Participant

from .models import User


def describe(user):
    site = {"journalist_cut_bps": settings.JOURNALIST_CUT_BPS, "subscription_days": settings.SUBSCRIPTION_DAYS}
    if not user.is_authenticated:
        return {"user": None, "site": site}
    profile = getattr(user, "journalist", None)
    return {
        "site": site,
        "user": {
            "username": user.username,
            "is_staff": user.is_staff,
            "balance_mg": Participant.for_user(user).account.gold_milligram_balance,
            "journalist": {"slug": profile.slug, "status": profile.status} if profile else None,
        }
    }


class RegisterSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["username", "email", "password"]
        extra_kwargs = {"password": {"write_only": True}, "email": {"required": True, "allow_blank": False}}

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("That username is taken.")
        return value

    def validate(self, data):
        try:
            validate_password(data["password"], User(username=data["username"], email=data["email"]))
        except DjangoValidationError as error:
            raise serializers.ValidationError({"password": error.messages})
        return data


class Credentials(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False)


@method_decorator(ensure_csrf_cookie, name="dispatch")
class Me(APIView):
    def get(self, request):
        return Response(describe(request.user))


# DRF only enforces CSRF for signed-in requests, so these two ask for it directly.
@method_decorator(csrf_protect, name="dispatch")
class Register(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        form = RegisterSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        with transaction.atomic():
            user = User.objects.create_user(**form.validated_data)
            Participant.for_user(user)
        login(request, user)
        return Response(describe(user), status=201)


@method_decorator(csrf_protect, name="dispatch")
class Login(APIView):
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        form = Credentials(data=request.data)
        form.is_valid(raise_exception=True)
        user = authenticate(request, **form.validated_data)
        if user is None:
            return Response({"detail": "That username and password do not match."}, status=400)
        login(request, user)
        return Response(describe(user))


class Logout(APIView):
    def post(self, request):
        logout(request)
        return Response(describe(request.user))
