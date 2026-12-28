"""Ingest API + two-way auto-reply tests (signed requests end to end)."""
import json
import time

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from devices.auth import expected_signature
from devices.models import Device
from messaging.models import Message, ReplyRule, SenderRule


@override_settings(ALLOWED_HOSTS=["*"])
class IngestApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="x")
        self.device = Device.objects.create(
            owner=self.user, name="Phone 1", is_paired=True
        )

    # --- helpers ---
    def _post(self, path, payload, device=None, ts=None, sign=True):
        device = device or self.device
        body = json.dumps(payload).encode()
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
        return self.client.post(path, data=body, content_type="application/json", **headers)

    def _reply_rule(self):
        return ReplyRule.objects.create(
            owner=self.user,
            label="Ooredoo 4003",
            sender_contains="4003",
            trigger_regex=r"envoyant\s+([A-Za-z0-9]+)",
            reply_mode="capture",
            target_mode="sender",
        )

    # --- ingest ---
    def test_single_message_is_stored_and_parsed(self):
        resp = self._post("/api/sms/", {
            "sender": "Garena",
            "body": "code 483921 https://shop2game.com/r/abc",
            "client_msg_id": "m1",
        })
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["stored"], 1)
        self.assertEqual(data["results"][0]["category"], "both")

        msg = Message.objects.get(device=self.device)
        self.assertEqual(msg.direction, "in")
        self.assertEqual(msg.parsed_otp, "483921")
        self.assertEqual(msg.parsed_links, ["https://shop2game.com/r/abc"])

    def test_duplicate_client_msg_id_not_stored_twice(self):
        payload = {"sender": "X", "body": "code 1234", "client_msg_id": "dup"}
        self.assertEqual(self._post("/api/sms/", payload).json()["stored"], 1)
        second = self._post("/api/sms/", payload).json()
        self.assertEqual(second["stored"], 0)
        self.assertEqual(second["results"][0]["status"], "duplicate")
        self.assertEqual(Message.objects.filter(device=self.device).count(), 1)

    def test_batch_ingest(self):
        resp = self._post("/api/sms/", {"messages": [
            {"sender": "A", "body": "code 1111", "client_msg_id": "a"},
            {"sender": "B", "body": "code 2222", "client_msg_id": "b"},
        ]})
        self.assertEqual(resp.json()["received"], 2)
        self.assertEqual(resp.json()["stored"], 2)

    def test_message_ignored_when_rules_present_and_none_match(self):
        SenderRule.objects.create(owner=self.user, label="Garena", sender_contains="Garena")
        resp = self._post("/api/sms/", {"sender": "4003", "body": "code 1234", "client_msg_id": "x"})
        self.assertEqual(resp.json()["stored"], 0)
        self.assertEqual(resp.json()["results"][0]["status"], "ignored")

    def test_unauthenticated_rejected(self):
        resp = self.client.post(
            "/api/sms/",
            data=json.dumps({"sender": "X", "body": "hi"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 401)

    # --- two-way auto-reply ---
    def test_no_reply_when_autoreply_disabled(self):
        self._reply_rule()  # rule exists, but device flag is off
        resp = self._post("/api/sms/", {
            "sender": "4003",
            "body": "repondez en envoyant FF100",
            "client_msg_id": "r1",
        })
        self.assertEqual(resp.json()["replies"], [])

    def test_reply_returned_when_autoreply_enabled(self):
        self.device.auto_reply_enabled = True
        self.device.save(update_fields=["auto_reply_enabled"])
        self._reply_rule()
        resp = self._post("/api/sms/", {
            "sender": "4003",
            "body": "Pour confirmer, repondez en envoyant FF100",
            "client_msg_id": "r2",
        })
        replies = resp.json()["replies"]
        self.assertEqual(len(replies), 1)
        self.assertEqual(replies[0]["to"], "4003")
        self.assertEqual(replies[0]["text"], "FF100")
        self.assertEqual(replies[0]["in_reply_to"], "r2")

    def test_success_message_triggers_no_reply(self):
        self.device.auto_reply_enabled = True
        self.device.save(update_fields=["auto_reply_enabled"])
        self._reply_rule()
        resp = self._post("/api/sms/", {
            "sender": "4003",
            "body": "Votre achat a ete effectue avec succes",
            "client_msg_id": "r3",
        })
        self.assertEqual(resp.json()["replies"], [])

    # --- sent-reply logging ---
    def test_record_sent_reply_logs_outgoing(self):
        resp = self._post("/api/sms/sent/", {
            "to": "4003", "text": "FF100", "in_reply_to": "r2", "status": "sent",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "logged")
        out = Message.objects.get(device=self.device, direction="out")
        self.assertEqual(out.sender, "4003")
        self.assertEqual(out.body, "FF100")

    def test_record_sent_reply_requires_to_and_text(self):
        resp = self._post("/api/sms/sent/", {"to": "4003"})
        self.assertEqual(resp.status_code, 400)
