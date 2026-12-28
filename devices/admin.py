from django.contrib import admin

from .models import Device


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ("name", "device_id", "owner", "is_paired", "is_online", "sim_number", "last_seen")
    list_filter = ("is_paired", "is_active")
    search_fields = ("name", "device_id", "sim_number")
    readonly_fields = ("device_id", "api_key", "hmac_secret", "last_seen", "paired_at", "created_at")
