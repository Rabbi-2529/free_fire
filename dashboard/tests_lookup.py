"""Tests for the async Redeem nickname-lookup (cache, job queue, status, cache-on-save).

The live browser path is not exercised here (it hits a bot-protected external
site); _run_ff_lookup is mocked so the background runner is deterministic.
"""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from messaging.models import LookupJob, PlayerLookup, RedeemOrder


class RedeemLookupTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("lu", password="pw-12345")
        self.client.force_login(self.user)
        self.url = reverse("dashboard:redeem_lookup")
        self.status_url = reverse("dashboard:redeem_lookup_status")

    # ---- POST /redeem/lookup/ ----

    def test_cache_hit_returns_done_without_a_job(self):
        PlayerLookup.objects.create(player_id="555", region="dz", nickname="CachedGuy")
        with mock.patch("dashboard.views._enqueue_lookup") as enq:
            resp = self.client.post(self.url, {"player_id": "555", "region": "dz"})
            enq.assert_not_called()
        data = resp.json()
        self.assertEqual(data["status"], "done")
        self.assertEqual(data["nickname"], "CachedGuy")
        self.assertEqual(data["source"], "cache")
        self.assertFalse(LookupJob.objects.exists())

    def test_miss_queues_a_pending_job(self):
        with mock.patch("dashboard.views._enqueue_lookup") as enq:
            resp = self.client.post(self.url, {"player_id": "777", "region": "dz"})
            enq.assert_called_once()
        data = resp.json()
        self.assertEqual(data["status"], "pending")
        job = LookupJob.objects.get(pk=data["job_id"])
        self.assertEqual(job.status, "pending")
        self.assertEqual(job.owner, self.user)

    def test_duplicate_request_reuses_recent_pending_job(self):
        with mock.patch("dashboard.views._enqueue_lookup") as enq:
            self.client.post(self.url, {"player_id": "777", "region": "dz"})
            self.client.post(self.url, {"player_id": "777", "region": "dz"})
            self.assertEqual(enq.call_count, 1)  # second one reused the job
        self.assertEqual(LookupJob.objects.filter(player_id="777").count(), 1)

    def test_non_numeric_id_is_rejected(self):
        resp = self.client.post(self.url, {"player_id": "abc"})
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(resp.json()["ok"])

    # ---- background runner ----

    def test_runner_success_marks_done_and_caches(self):
        job = LookupJob.objects.create(owner=self.user, player_id="777", region="dz")
        with mock.patch(
            "dashboard.views._run_ff_lookup",
            return_value={"ok": True, "nickname": "LiveGuy", "open_id": "x", "img_url": ""},
        ):
            from dashboard.views import _run_lookup_job
            _run_lookup_job(job.id)
        job.refresh_from_db()
        self.assertEqual(job.status, "done")
        self.assertEqual(job.nickname, "LiveGuy")
        self.assertTrue(PlayerLookup.objects.filter(player_id="777", nickname="LiveGuy").exists())

    def test_runner_captcha_marks_failed_and_does_not_cache(self):
        job = LookupJob.objects.create(owner=self.user, player_id="888", region="dz")
        with mock.patch(
            "dashboard.views._run_ff_lookup",
            return_value={"ok": False, "error": "captcha"},
        ):
            from dashboard.views import _run_lookup_job
            _run_lookup_job(job.id)
        job.refresh_from_db()
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.error, "captcha")
        self.assertFalse(PlayerLookup.objects.filter(player_id="888").exists())

    # ---- GET /redeem/lookup/status/ ----

    def test_status_reports_pending_then_done(self):
        job = LookupJob.objects.create(owner=self.user, player_id="777", region="dz")
        r1 = self.client.get(self.status_url, {"player_id": "777"}).json()
        self.assertEqual(r1["status"], "pending")
        job.status, job.nickname = "done", "LiveGuy"
        job.save()
        r2 = self.client.get(self.status_url, {"player_id": "777"}).json()
        self.assertEqual(r2["status"], "done")
        self.assertEqual(r2["nickname"], "LiveGuy")

    def test_status_is_scoped_to_owner(self):
        other = get_user_model().objects.create_user("other", password="pw-12345")
        LookupJob.objects.create(owner=other, player_id="777", region="dz", status="done", nickname="NotYours")
        r = self.client.get(self.status_url, {"player_id": "777"}).json()
        self.assertEqual(r["status"], "unknown")  # not this user's job

    # ---- cache-on-save ----

    def test_saving_order_with_name_populates_cache(self):
        self.client.post(
            reverse("dashboard:redeem_create"),
            {"region": "dz", "player_id": "999", "player_name": "SavedNick",
             "payment_method": "ooredoo", "status": "pending"},
        )
        self.assertTrue(RedeemOrder.objects.filter(player_id="999").exists())
        self.assertEqual(PlayerLookup.objects.get(player_id="999").nickname, "SavedNick")
