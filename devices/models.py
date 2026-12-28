import secrets
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

ONLINE_WINDOW = timedelta(minutes=2)
PAIRING_TTL = timedelta(minutes=15)


def _token(nbytes=24):
    return secrets.token_urlsafe(nbytes)


def _pairing_code():
    # Short, human-typeable, unambiguous characters.
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


class Device(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="devices"
    )
    name = models.CharField(max_length=80, help_text="e.g. 'Robi SIM - Phone 1'")
    device_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    # Secrets handed to the phone at pairing time.
    api_key = models.CharField(max_length=64, default=_token, editable=False)
    hmac_secret = models.CharField(max_length=64, default=_token, editable=False)

    sim_number = models.CharField(max_length=32, blank=True)
    model_name = models.CharField(max_length=80, blank=True, help_text="Reported by the phone")

    # Pairing
    pairing_code = models.CharField(max_length=16, blank=True, db_index=True)
    pairing_expires_at = models.DateTimeField(null=True, blank=True)
    is_paired = models.BooleanField(default=False)
    paired_at = models.DateTimeField(null=True, blank=True)

    is_active = models.BooleanField(default=True)
    # Safety: the phone only auto-sends SMS replies when this is explicitly on.
    auto_reply_enabled = models.BooleanField(
        default=False, help_text="Allow this phone to auto-send SMS replies (carrier charges apply)"
    )
    last_seen = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.device_id})"

    # --- pairing lifecycle ---
    def new_pairing_code(self):
        self.pairing_code = _pairing_code()
        self.pairing_expires_at = timezone.now() + PAIRING_TTL
        self.is_paired = False
        self.save(update_fields=["pairing_code", "pairing_expires_at", "is_paired"])
        return self.pairing_code

    def pairing_valid(self):
        return bool(
            self.pairing_code
            and self.pairing_expires_at
            and timezone.now() <= self.pairing_expires_at
        )

    def complete_pairing(self, model_name="", sim_number=""):
        self.is_paired = True
        self.paired_at = timezone.now()
        self.pairing_code = ""
        self.pairing_expires_at = None
        if model_name:
            self.model_name = model_name[:80]
        if sim_number:
            self.sim_number = sim_number[:32]
        self.save()

    def rotate_keys(self):
        self.api_key = _token()
        self.hmac_secret = _token()
        self.save(update_fields=["api_key", "hmac_secret"])

    def touch(self):
        self.last_seen = timezone.now()
        self.save(update_fields=["last_seen"])

    @property
    def is_online(self):
        return bool(self.last_seen and timezone.now() - self.last_seen <= ONLINE_WINDOW)
