"""Tests for the Redeem dashboard views + payment_method field."""
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from messaging.models import RedeemOrder


@override_settings(ALLOWED_HOSTS=["*"])
class RedeemViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="x")
        self.other = User.objects.create_user("other", password="x")
        self.client.force_login(self.user)

    def _order(self, owner=None, **kw):
        defaults = dict(player_id="14339081935", pack="💎 100", status="pending")
        defaults.update(kw)
        return RedeemOrder.objects.create(owner=owner or self.user, **defaults)

    # --- access control ---
    def test_list_requires_login(self):
        self.client.logout()
        resp = self.client.get(reverse("dashboard:redeem_list"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login/", resp.url)

    def test_list_only_shows_own_orders(self):
        self._order(player_id="111")
        self._order(owner=self.other, player_id="999")
        resp = self.client.get(reverse("dashboard:redeem_list"))
        self.assertEqual(resp.status_code, 200)
        ids = [o.player_id for o in resp.context["orders"]]
        self.assertEqual(ids, ["111"])
        self.assertEqual(resp.context["counts"]["all"], 1)

    # --- create ---
    def test_create_order(self):
        resp = self.client.post(reverse("dashboard:redeem_create"), {
            "player_id": "14339081935",
            "player_name": "حسام",
            "pack": "💎 530",
            "amount": "US$5",
            "payment_method": "ooredoo",
            "status": "pending",
            "note": "test",
        })
        self.assertRedirects(resp, reverse("dashboard:redeem_list"))
        o = RedeemOrder.objects.get(owner=self.user)
        self.assertEqual(o.player_id, "14339081935")
        self.assertEqual(o.player_name, "حسام")
        self.assertEqual(o.pack, "💎 530")
        self.assertEqual(o.payment_method, "ooredoo")

    def test_create_requires_player_id(self):
        resp = self.client.post(reverse("dashboard:redeem_create"), {
            "player_id": "", "pack": "💎 100", "status": "pending",
        })
        self.assertEqual(resp.status_code, 200)  # re-render, no redirect
        self.assertEqual(RedeemOrder.objects.count(), 0)

    def test_form_exposes_regions(self):
        resp = self.client.get(reverse("dashboard:redeem_create"))
        regions = resp.context["regions"]
        self.assertIn("💎 100", regions["dz"]["packages"])
        self.assertIn("Booyah Pass", regions["dz"]["packages"])
        self.assertIn("💎 11,500", regions["sg"]["packages"])
        self.assertIn(["ooredoo", "Ooredoo"], regions["dz"]["payments"])
        self.assertIn(["paypal", "PayPal"], regions["sg"]["payments"])
        self.assertEqual(resp.context["current_region"], "dz")

    # --- region ---
    def test_region_defaults_to_algeria(self):
        self.client.post(reverse("dashboard:redeem_create"), {
            "player_id": "700", "status": "pending",
        })
        self.assertEqual(RedeemOrder.objects.get(owner=self.user).region, "dz")

    def test_region_singapore_accepted(self):
        self.client.post(reverse("dashboard:redeem_create"), {
            "player_id": "701", "region": "sg", "payment_method": "paypal", "status": "pending",
        })
        o = RedeemOrder.objects.get(owner=self.user)
        self.assertEqual(o.region, "sg")
        self.assertEqual(o.payment_method, "paypal")

    def test_invalid_region_falls_back_to_algeria(self):
        self.client.post(reverse("dashboard:redeem_create"), {
            "player_id": "702", "region": "mars", "status": "pending",
        })
        self.assertEqual(RedeemOrder.objects.get(owner=self.user).region, "dz")

    # --- payment_method validation ---
    def test_invalid_payment_method_stored_blank(self):
        self.client.post(reverse("dashboard:redeem_create"), {
            "player_id": "500", "payment_method": "bitcoin", "status": "pending",
        })
        self.assertEqual(RedeemOrder.objects.get(owner=self.user).payment_method, "")

    def test_each_valid_payment_method_accepted(self):
        methods = ["ooredoo", "djezzy", "mobilis", "shopeepay", "paypal", "visa_mc", "razer_gold"]
        for i, method in enumerate(methods):
            self.client.post(reverse("dashboard:redeem_create"), {
                "player_id": f"id{i}", "payment_method": method, "status": "pending",
            })
        stored = set(RedeemOrder.objects.values_list("payment_method", flat=True))
        self.assertEqual(stored, set(methods))

    # --- confirmed_at lifecycle ---
    def test_create_confirmed_sets_confirmed_at(self):
        self.client.post(reverse("dashboard:redeem_create"), {
            "player_id": "600", "status": "confirmed",
        })
        o = RedeemOrder.objects.get(owner=self.user)
        self.assertEqual(o.status, "confirmed")
        self.assertIsNotNone(o.confirmed_at)

    def test_edit_to_confirmed_then_back_toggles_confirmed_at(self):
        o = self._order(status="pending")
        self.assertIsNone(o.confirmed_at)
        self.client.post(reverse("dashboard:redeem_edit", args=[o.pk]), {
            "player_id": o.player_id, "status": "confirmed",
        })
        o.refresh_from_db()
        self.assertIsNotNone(o.confirmed_at)
        self.client.post(reverse("dashboard:redeem_edit", args=[o.pk]), {
            "player_id": o.player_id, "status": "pending",
        })
        o.refresh_from_db()
        self.assertIsNone(o.confirmed_at)

    def test_set_status_confirmed(self):
        o = self._order()
        resp = self.client.post(reverse("dashboard:redeem_set_status", args=[o.pk]), {"status": "confirmed"})
        self.assertRedirects(resp, reverse("dashboard:redeem_list"))
        o.refresh_from_db()
        self.assertEqual(o.status, "confirmed")
        self.assertIsNotNone(o.confirmed_at)

    def test_set_status_ignores_bad_value(self):
        o = self._order()
        self.client.post(reverse("dashboard:redeem_set_status", args=[o.pk]), {"status": "nonsense"})
        o.refresh_from_db()
        self.assertEqual(o.status, "pending")

    # --- delete + isolation ---
    def test_delete_order(self):
        o = self._order()
        self.client.post(reverse("dashboard:redeem_delete", args=[o.pk]))
        self.assertFalse(RedeemOrder.objects.filter(pk=o.pk).exists())

    def test_cannot_touch_other_users_order(self):
        o = self._order(owner=self.other)
        self.assertEqual(self.client.post(reverse("dashboard:redeem_delete", args=[o.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("dashboard:redeem_set_status", args=[o.pk]), {"status": "confirmed"}).status_code, 404)
        self.assertTrue(RedeemOrder.objects.filter(pk=o.pk).exists())

    # --- status filter ---
    def test_status_filter(self):
        self._order(player_id="p1", status="pending")
        self._order(player_id="c1", status="confirmed")
        resp = self.client.get(reverse("dashboard:redeem_list"), {"status": "confirmed"})
        ids = [o.player_id for o in resp.context["orders"]]
        self.assertEqual(ids, ["c1"])
        self.assertEqual(resp.context["counts"]["pending"], 1)
        self.assertEqual(resp.context["counts"]["confirmed"], 1)

    def test_str(self):
        o = self._order(player_id="777", pack="💎 100")
        self.assertIn("777", str(o))
