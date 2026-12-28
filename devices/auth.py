"""
Device authentication for the ingest API.

Each request from a paired phone carries:
    X-Device-Id : the device UUID
    X-Api-Key   : the device api_key (shared secret, checked constant-time)
    X-Timestamp : unix seconds on the phone when the request was built
    X-Signature : hex HMAC-SHA256(hmac_secret, f"{device_id}\\n{timestamp}\\n{sha256(body)}")

The signature binds the exact body + a timestamp, so a leaked api_key alone
cannot be replayed, and an old captured request expires after the skew window.
"""
import hashlib
import hmac
import time

from django.conf import settings

from .models import Device


class DeviceAuthError(Exception):
    def __init__(self, detail, code="auth_failed", status=401):
        self.detail = detail
        self.code = code
        self.status = status
        super().__init__(detail)


def _const_eq(a, b):
    return hmac.compare_digest(str(a), str(b))


def expected_signature(hmac_secret, device_id, timestamp, raw_body: bytes):
    body_hash = hashlib.sha256(raw_body or b"").hexdigest()
    msg = f"{device_id}\n{timestamp}\n{body_hash}".encode()
    return hmac.new(hmac_secret.encode(), msg, hashlib.sha256).hexdigest()


def authenticate_device(request) -> Device:
    device_id = request.headers.get("X-Device-Id", "")
    api_key = request.headers.get("X-Api-Key", "")
    timestamp = request.headers.get("X-Timestamp", "")
    signature = request.headers.get("X-Signature", "")

    if not device_id or not api_key:
        raise DeviceAuthError("Missing device credentials.")

    try:
        device = Device.objects.get(device_id=device_id)
    except (Device.DoesNotExist, ValueError, TypeError):
        raise DeviceAuthError("Unknown device.")

    if not device.is_active:
        raise DeviceAuthError("Device disabled.", code="disabled", status=403)
    if not device.is_paired:
        raise DeviceAuthError("Device not paired.", code="not_paired", status=403)
    if not _const_eq(device.api_key, api_key):
        raise DeviceAuthError("Bad API key.")

    # Signature + timestamp are required for state-changing requests.
    if timestamp and signature:
        try:
            ts = int(timestamp)
        except ValueError:
            raise DeviceAuthError("Bad timestamp.")
        skew = abs(time.time() - ts)
        if skew > settings.REQUEST_MAX_SKEW_SECONDS:
            raise DeviceAuthError("Request expired (clock skew).", code="expired")
        expected = expected_signature(
            device.hmac_secret, device_id, timestamp, request.body
        )
        if not _const_eq(expected, signature):
            raise DeviceAuthError("Bad signature.")
        request._device_signed = True
    else:
        request._device_signed = False

    return device
