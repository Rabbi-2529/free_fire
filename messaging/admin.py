from django.contrib import admin

from .models import Message, SenderRule


@admin.register(SenderRule)
class SenderRuleAdmin(admin.ModelAdmin):
    list_display = ("label", "owner", "sender_contains", "body_contains", "extract_links", "priority", "is_active")
    list_filter = ("is_active", "extract_links")
    search_fields = ("label", "sender_contains", "body_contains")


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("sender", "short_body", "category", "parsed_otp", "device", "received_at", "is_read")
    list_filter = ("category", "is_read", "device")
    search_fields = ("sender", "body", "parsed_otp")
    readonly_fields = ("content_hash", "created_at")

    @admin.display(description="Body")
    def short_body(self, obj):
        return obj.body[:60]
