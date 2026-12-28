from django.contrib import admin

from .models import (
    LookupJob,
    Message,
    PlayerLookup,
    Purchase,
    RedeemOrder,
    ReplyRule,
    SenderRule,
)


@admin.register(SenderRule)
class SenderRuleAdmin(admin.ModelAdmin):
    list_display = ("label", "owner", "sender_contains", "body_contains", "extract_links", "priority", "is_active")
    list_filter = ("is_active", "extract_links")
    search_fields = ("label", "sender_contains", "body_contains")


@admin.register(ReplyRule)
class ReplyRuleAdmin(admin.ModelAdmin):
    list_display = ("label", "owner", "sender_contains", "reply_mode", "target_mode", "priority", "is_active")
    list_filter = ("is_active", "reply_mode", "target_mode")
    search_fields = ("label", "sender_contains", "trigger_regex")


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("sender", "short_body", "direction", "category", "parsed_otp", "device", "received_at", "is_read")
    list_filter = ("direction", "category", "is_read", "device")
    search_fields = ("sender", "body", "parsed_otp")
    readonly_fields = ("content_hash", "created_at")

    @admin.display(description="Body")
    def short_body(self, obj):
        return obj.body[:60]


@admin.register(Purchase)
class PurchaseAdmin(admin.ModelAdmin):
    list_display = ("pack", "keyword", "sender", "status", "owner", "device", "requested_at", "replied_at", "completed_at")
    list_filter = ("status", "device")
    search_fields = ("pack", "keyword", "sender")
    readonly_fields = ("created_at", "updated_at")


@admin.register(RedeemOrder)
class RedeemOrderAdmin(admin.ModelAdmin):
    list_display = ("player_id", "player_name", "region", "pack", "amount", "payment_method", "status", "owner", "created_at", "confirmed_at")
    list_filter = ("status", "region", "payment_method")
    search_fields = ("player_id", "player_name", "pack", "note")
    readonly_fields = ("created_at",)


@admin.register(PlayerLookup)
class PlayerLookupAdmin(admin.ModelAdmin):
    list_display = ("player_id", "nickname", "region", "updated_at")
    list_filter = ("region",)
    search_fields = ("player_id", "nickname")
    readonly_fields = ("updated_at",)


@admin.register(LookupJob)
class LookupJobAdmin(admin.ModelAdmin):
    list_display = ("player_id", "status", "nickname", "error", "owner", "created_at")
    list_filter = ("status", "region")
    search_fields = ("player_id", "nickname")
    readonly_fields = ("created_at", "updated_at")
