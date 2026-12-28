"""Device pairing + signed-request authentication tests."""
import json
import time

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.utils import timezone

from devices.auth import expected_signature
from devices.models import PAIRING_TTL, Device


def signed_headers(device, body: bytes, ts=None, sign=True):
    """Build the X-* headers a paired phone sends."""
    ts = int(time.time()) if ts is None else ts
    did = str(device.device_id)
    headers = {
        "HTTP_X_DEVICE_ID": did,
        "HTTP_X_API_KEY": device.api_key,
    }
    if sign:
        headers["HTTP_X_TIMESTAMP"] = str(ts)
        headers["HTTP_X_SIGNATURE"] = expected_signature(
            device.hmac_secret, did, str(ts), body
        )
    return headers


@override_settings(ALLOWED_HOSTS=["*"])
class PairingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="x")

    def _device_with_code(self):
        dev = Device.objects.create(owner=self.user, name="Phone 1")
        code = dev.new_pairing_code()
        return dev, code

    def test_pair_success_returns_secrets_and_marks_paired(self):
        dev, code = self._device_with_code()
        resp = self.client.post(
            "/api/pair/",
            data=json.dumps({"pairing_code": code, "model_name": "Pixel 7"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["device_id"], str(dev.device_id))
        self.assertEqual(data["api_key"], dev.api_key)
        self.assertEqual(data["hmac_secret"], dev.hmac_secret)

        dev.refresh_from_db()
        self.assertTrue(dev.is_paired)
        self.assertEqual(dev.pairing_code, "")
        self.assertEqual(dev.model_name, "Pixel 7")

    def test_pair_is_case_insensitive(self):
        dev, code = self._device_with_code()
        resp = self.client.post(
            "/api/pair/",
            data=json.dumps({"pairing_code": code.lower()}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 200)

    def test_pair_missing_code(self):
        resp = self.client.post(
            "/api/pair/", data=json.dumps({}), content_type="application/json"
        )
        self.assertEqual(resp.status_code, 400)

    def test_pair_invalid_code(self):
        resp = self.client.post(
            "/api/pair/",
            data=json.dumps({"pairing_code": "ZZZZ9999"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 404)

    def test_pair_expired_code(self):
        dev, code = self._device_with_code()
        dev.pairing_expires_at = timezone.now() - PAIRING_TTL
        dev.save(update_fields=["pairing_expires_at"])
        resp = self.client.post(
            "/api/pair/",
            data=json.dumps({"pairing_code": code}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 410)


@override_settings(ALLOWED_HOSTS=["*"])
class DeviceAuthTests(TestCase):
    """Auth is exercised through the lightweight /api/ping/ endpoint."""

    def setUp(self):
        self.user = User.objects.create_user("owner", password="x")
        self.device = Device.objects.create(
            owner=self.user, name="Phone 1", is_paired=True
        )

    def _ping(self, device=None, **header_overrides):
        device = device or self.device
        body = b""
        headers = signed_headers(device, body, sign=False)
        headers.update(header_overrides)
        return self.client.post("/api/ping/", data=body, content_type="application/json", **headers)

    def test_ping_with_valid_api_key(self):
        self.assertIsNone(self.device.last_seen)
        resp = self._ping()
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["ok"])
        self.device.refresh_from_db()
        self.assertIsNotNone(self.device.last_seen)  # touch() ran

    def test_missing_credentials(self):
        resp = self.client.post("/api/ping/", data=b"", content_type="application/json")
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.json()["code"], "auth_failed")

    def test_unknown_device(self):
        resp = self._ping(HTTP_X_DEVICE_ID="00000000-0000-0000-0000-000000000000")
        self.assertEqual(resp.status_code, 401)

    def test_bad_api_key(self):
        resp = self._ping(HTTP_X_API_KEY="not-the-key")
        self.assertEqual(resp.status_code, 401)

    def test_unpaired_device_rejected(self):
        self.device.is_paired = False
        self.device.save(update_fields=["is_paired"])
        resp = self._ping()
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()["code"], "not_paired")

    def test_disabled_device_rejected(self):
        self.device.is_active = False
        self.device.save(update_fields=["is_active"])
        resp = self._ping()
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()["code"], "disabled")

    def test_bad_signature_rejected(self):
        body = json.dumps({"sender": "X", "body": "hi"}).encode()
        headers = signed_headers(self.device, body)
        headers["HTTP_X_SIGNATURE"] = "deadbeef"
        resp = self.client.post(
            "/api/sms/", data=body, content_type="application/json", **headers
        )
        self.assertEqual(resp.status_code, 401)

    def test_expired_timestamp_rejected(self):
        body = json.dumps({"sender": "X", "body": "hi"}).encode()
        old = int(time.time()) - 10_000
        headers = signed_headers(self.device, body, ts=old)
        resp = self.client.post(
            "/api/sms/", data=body, content_type="application/json", **headers
        )
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.json()["code"], "expired")
