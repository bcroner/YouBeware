from django.contrib import admin, messages

from youbeware.errors import Conflict

from . import services
from .models import Account, GoldDeposit, LedgerEntry, Offer, Participant, Withdrawal


class ReadOnly(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Participant)
class ParticipantAdmin(ReadOnly):
    list_display = ["__str__", "nomgr_id", "business_form"]
    search_fields = ["user__username"]


@admin.register(Account)
class AccountAdmin(ReadOnly):
    list_display = ["__str__", "nomgr_id", "gold_milligram_balance"]
    search_fields = ["participant__user__username"]


@admin.register(Offer)
class OfferAdmin(ReadOnly):
    list_display = ["nomgr_id", "kind", "status", "payer", "payee", "gives_gold_milligram_value", "created_at"]
    list_filter = ["kind", "status"]


@admin.register(LedgerEntry)
class LedgerAdmin(ReadOnly):
    list_display = ["id", "account", "reason", "milligrams", "balance_after", "created_at"]
    list_filter = ["reason"]


@admin.register(GoldDeposit)
class GoldDepositAdmin(ReadOnly):
    """Staff add a deposit once the gold is in the vault. It cannot be edited afterwards."""

    list_display = ["reference", "account", "gold_milligram_value", "remaining_milligrams", "recorded_by", "deposit_date"]
    fields = ["account", "gold_milligram_value", "reference"]
    autocomplete_fields = ["account"]

    def has_add_permission(self, request):
        return admin.ModelAdmin.has_add_permission(self, request)

    def save_model(self, request, obj, form, change):
        made = services.record_deposit(obj.account, obj.gold_milligram_value, obj.reference, request.user)
        obj.pk, obj.nomgr_id = made.pk, made.nomgr_id
        obj._state.adding = False


@admin.register(Withdrawal)
class WithdrawalAdmin(ReadOnly):
    list_display = ["id", "account", "milligrams", "status", "requested_at", "closed_by"]
    list_filter = ["status"]
    actions = ["mark_delivered", "cancel"]

    def _each(self, request, queryset, work):
        # Closing a withdrawal moves gold, so viewing rights are not enough.
        if not request.user.has_perm("payments.change_withdrawal"):
            self.message_user(request, "You do not have permission to close withdrawals.", messages.ERROR)
            return
        for withdrawal in queryset:
            try:
                work(withdrawal, request.user)
            except Conflict as error:
                self.message_user(request, f"Withdrawal {withdrawal.pk}: {error.detail}", messages.ERROR)

    @admin.action(description="Mark delivered: the gold has left the vault")
    def mark_delivered(self, request, queryset):
        self._each(request, queryset, services.deliver_withdrawal)

    @admin.action(description="Cancel and return the gold to the account")
    def cancel(self, request, queryset):
        self._each(request, queryset, services.cancel_withdrawal)
