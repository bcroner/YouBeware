from urllib.parse import urlsplit

from rest_framework import serializers

from payments.vocabulary import BusinessForm

from .models import Challenge, Journalist, Revision, Story


def web_address(value):
    if value and urlsplit(value).scheme not in ("http", "https"):
        raise serializers.ValidationError("Links must start with http:// or https://.")
    return value


class SourceSerializer(serializers.Serializer):
    KINDS = {
        "document": "Document",
        "on_record": "Named person, on the record",
        "first_hand": "Seen or filmed by the journalist",
        "data": "Data",
        "anonymous": "Anonymous person",
    }
    kind = serializers.ChoiceField(choices=list(KINDS.items()))
    description = serializers.CharField(max_length=500)
    url = serializers.URLField(max_length=300, required=False, allow_blank=True, default="", validators=[web_address])
    why_anonymous = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")

    def validate(self, data):
        if data["kind"] == "anonymous" and not data["why_anonymous"].strip():
            raise serializers.ValidationError("Tell readers why this source is anonymous and how they know.")
        if data["kind"] != "anonymous":
            data["why_anonymous"] = ""
        return dict(data)


class DraftSerializer(serializers.ModelSerializer):
    sources = SourceSerializer(many=True, required=False)
    video_url = serializers.URLField(max_length=300, required=False, allow_blank=True, validators=[web_address])

    class Meta:
        model = Story
        fields = [
            "kind", "title", "summary", "body", "video_url", "sources",
            "conflicts", "reply_sought", "original_work", "price_mg",
        ]  # fmt: skip

    def validate_sources(self, value):
        if len(value) > 50:
            raise serializers.ValidationError("List up to 50 sources.")
        return [dict(item) for item in value]


class RevisionInput(DraftSerializer):
    reason = serializers.ChoiceField(choices=[Revision.Reason.CORRECTION, Revision.Reason.UPDATE])
    note = serializers.CharField(max_length=1000, min_length=10)

    class Meta(DraftSerializer.Meta):
        # Price is not part of the story, and original work was already confirmed.
        fields = [f for f in DraftSerializer.Meta.fields if f not in ("price_mg", "original_work")] + ["reason", "note"]


class ApplicationSerializer(serializers.ModelSerializer):
    business_form = serializers.ChoiceField(choices=BusinessForm.choices, write_only=True)

    class Meta:
        model = Journalist
        fields = ["name", "beat", "bio", "funding", "work_samples", "business_form"]


class ProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = Journalist
        fields = ["beat", "bio", "funding", "monthly_price_mg"]


class ChallengeInput(serializers.ModelSerializer):
    evidence_url = serializers.URLField(max_length=300, required=False, allow_blank=True, validators=[web_address])

    class Meta:
        model = Challenge
        fields = ["claim", "evidence", "evidence_url"]


class AnswerInput(serializers.Serializer):
    status = serializers.ChoiceField(choices=[Challenge.Status.STANDS, Challenge.Status.CORRECTED])
    answer = serializers.CharField(max_length=3000, min_length=10)
