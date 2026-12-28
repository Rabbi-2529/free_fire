from django.conf import settings
from django.db import models

from devices.models import Device


class SenderRule(models.Model):
    """
    Server-side rule that decides which SMS to keep and how to parse them.
    owner=null means a global default rule.
    """
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sender_rules",
        null=True,
        blank=True,
    )
    label = models.CharField(max_length=80)
    sender_contains = models.CharField(
        max_length=120, blank=True, help_text="Match if the sender contains this (blank = any sender)"
    )
    body_contains = models.CharField(
        max_length=120, blank=True, help_text="Optional: only match if body contains this"
    )
    otp_regex = models.CharField(
        max_length=200,
        blank=True,
        help_text=r"Regex with one capture group for the code. Blank = use default OTP detector.",
    )
    extract_links = models.BooleanField(default=True)
    priority = models.IntegerField(default=100, help_text="Lower = checked first")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["priority", "id"]

    def __str__(self):
        return f"{self.label} ({self.sender_contains or 'any'})"


class Message(models.Model):
    CATEGORY_CHOICES = [
        ("otp", "OTP code"),
        ("link", "Link"),
        ("both", "OTP + link"),
        ("other", "Other"),
    ]

    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="messages")
    client_msg_id = models.CharField(max_length=64, blank=True)
    content_hash = models.CharField(max_length=64, db_index=True)

    sender = models.CharField(max_length=120, db_index=True)
    body = models.TextField()
    sim_slot = models.IntegerField(default=0)

    received_at = models.DateTimeField(help_text="When the phone received the SMS")
    created_at = models.DateTimeField(auto_now_add=True)

    category = models.CharField(max_length=10, choices=CATEGORY_CHOICES, default="other", db_index=True)
    parsed_otp = models.CharField(max_length=32, blank=True)
    parsed_links = models.JSONField(default=list, blank=True)
    matched_rule = models.ForeignKey(
        SenderRule, on_delete=models.SET_NULL, null=True, blank=True, related_name="messages"
    )

    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ["-received_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["device", "content_hash"], name="uniq_device_content"
            )
        ]
        indexes = [models.Index(fields=["device", "-received_at"])]

    def __str__(self):
        return f"{self.sender}: {self.body[:40]}"
