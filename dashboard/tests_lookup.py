"""Tests for the Redeem nickname-lookup endpoint (cache + validation paths).

The live path hits a bot-protected external site, so it is not exercised here;
these cover the cache hit, input validation, and the cache-on-save behaviour.
"""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from messaging.models import PlayerLookup, RedeemOrder


class RedeemLookupTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("lu", password="pw-12345")
        self.client.force_login(self.user)
        self.url = reverse("dashboard:redeem_lookup")

    def test_cache_hit_returns_nickname_without_browser(self):
        PlayerLookup.objects.create(player_id="555", region="dz", nickname="CachedGuy")
        # If this path tried the live lookup it would spawn a browser; assert it
        # does not by failing the subprocess helper if called.
        with mock.patch("dashboard.views._run_ff_lookup") as live:
            resp = self.client.post(self.url, {"player_id": "555", "region": "dz"})
            live.assert_not_called()
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["nickname"], "CachedGuy")
        self.assertEqual(data["source"], "cache")

    def test_non_numeric_id_is_rejected(self):
        resp = self.client.post(self.url, {"player_id": "abc"})
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(resp.json()["ok"])

    def test_live_success_is_cached(self):
        with mock.patch(
            "dashboard.views._run_ff_lookup",
            return_value={"ok": True, "nickname": "LiveGuy", "open_id": "x", "img_url": ""},
        ):
            resp = self.client.post(self.url, {"player_id": "777", "region": "dz"})
        self.assertEqual(resp.json()["nickname"], "LiveGuy")
        self.assertTrue(PlayerLookup.objects.filter(player_id="777", nickname="LiveGuy").exists())

    def test_live_captcha_falls_through_without_caching(self):
        with mock.patch(
            "dashboard.views._run_ff_lookup",
            return_value={"ok": False, "error": "captcha"},
        ):
            resp = self.client.post(self.url, {"player_id": "888", "region": "dz"})
        data = resp.json()
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"], "captcha")
        self.assertFalse(PlayerLookup.objects.filter(player_id="888").exists())

    def test_saving_order_with_name_populates_cache(self):
        self.client.post(
            reverse("dashboard:redeem_create"),
            {"region": "dz", "player_id": "999", "player_name": "SavedNick",
             "payment_method": "ooredoo", "status": "pending"},
        )
        self.assertTrue(RedeemOrder.objects.filter(player_id="999").exists())
        self.assertEqual(
            PlayerLookup.objects.get(player_id="999").nickname, "SavedNick"
        )
