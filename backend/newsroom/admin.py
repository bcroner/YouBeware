from django import forms
from django.contrib import admin

from .models import Challenge, Journalist, Story


@admin.register(Journalist)
class JournalistAdmin(admin.ModelAdmin):
    """Editors decide who may publish. What a journalist wrote about themselves stays as they wrote it."""

    list_display = ["name", "beat", "status", "applied_at"]
    list_filter = ["status"]
    fields = ["name", "user", "beat", "bio", "funding", "work_samples", "status", "editor_note"]
    readonly_fields = ["name", "user", "beat", "bio", "funding", "work_samples"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class RemovalForm(forms.ModelForm):
    class Meta:
        model = Story
        fields = ["removed_reason"]

    def clean_removed_reason(self):
        if not self.cleaned_data["removed_reason"].strip():
            raise forms.ValidationError("Give the public a reason. Saving removes the story.")
        return self.cleaned_data["removed_reason"]


@admin.register(Story)
class StoryAdmin(admin.ModelAdmin):
    """Editors cannot rewrite a story. They can remove one, with a reason the public sees."""

    form = RemovalForm
    list_display = ["title", "journalist", "status", "published_at"]
    list_filter = ["status", "kind"]
    search_fields = ["title"]
    fields = ["title", "journalist", "status", "summary", "body", "sources", "removed_reason"]
    readonly_fields = ["title", "journalist", "status", "summary", "body", "sources"]

    def get_queryset(self, request):
        return super().get_queryset(request).exclude(status=Story.Status.DRAFT)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        obj.status = Story.Status.REMOVED
        obj.save(update_fields=["status", "removed_reason"])


@admin.register(Challenge)
class ChallengeAdmin(admin.ModelAdmin):
    """For abuse. The words stay read-only; only the status can change."""

    list_display = ["claim", "story", "reader", "status", "created_at"]
    list_filter = ["status"]
    fields = ["story", "reader", "claim", "evidence", "evidence_url", "answer", "status"]
    readonly_fields = ["story", "reader", "claim", "evidence", "evidence_url", "answer"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
