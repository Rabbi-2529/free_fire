"""Tests for the live Purchase tracker (reconstructed from carrier SMS)."""
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from devices.models import Device
from messaging.models import Message, Purchase, RedeemOrder
from messaging.purchases import classify_incoming, track_incoming, track_reply

REQUEST_SMS = "Pour confirmer l'achat de Free Fire 100 Diamond, repondez a ce message en envoyant FF100 au 4003"
SUCCESS_SMS = "Votre achat de Free Fire 100 Diamond a ete effectue avec succes."
SUCCESS_520_SMS = "Votre achat de Free Fire 520 Diamond a ete effectue avec succes."
FAIL_SMS = "Votre achat de Free Fire 100 Diamond a echoue. Solde insuffisant."


class ClassifyTests(TestCase):
    def test_request(self):
        self.assertEqual(classify_incoming(REQUEST_SMS), "requested")

    def test_success(self):
        self.assertEqual(classify_incoming(SUCCESS_SMS), "success")

    def test_failed(self):
        self.assertEqual(classify_incoming(FAIL_SMS), "failed")

    def test_unrelated(self):
        self.assertEqual(classify_incoming("Your verification code is 1234"), "")


class TrackTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="x")
        self.device = Device.objects.create(owner=self.user, name="Phone 1", is_paired=True)

    def _msg(self, body, sender="4003"):
        return Message(device=self.device, sender=sender, body=body, received_at=timezone.now())

    def test_request_creates_purchase(self):
        p = track_incoming(self._msg(REQUEST_SMS))
        self.assertIsNotNone(p)
        self.assertEqual(p.status, "requested")
        self.assertEqual(p.keyword, "FF100")
        self.assertIn("Free Fire 100 Diamond", p.pack)
        self.assertEqual(p.owner, self.user)

    def test_full_lifecycle_request_reply_success(self):
        track_incoming(self._msg(REQUEST_SMS))
        track_reply(self.device, "4003", "FF100", timezone.now())
        p = Purchase.objects.get()
        self.assertEqual(p.status, "replied")
        self.assertIsNotNone(p.replied_at)
        track_incoming(self._msg(SUCCESS_SMS))
        p.refresh_from_db()
        self.assertEqual(p.status, "success")
        self.assertIsNotNone(p.completed_at)
        self.assertEqual(Purchase.objects.count(), 1)  # same purchase, not a new one

    def test_success_without_request_is_still_recorded(self):
        p = track_incoming(self._msg(SUCCESS_SMS))
        self.assertEqual(p.status, "success")
        self.assertEqual(Purchase.objects.count(), 1)

    def test_failed_completes_open_purchase(self):
        track_incoming(self._msg(REQUEST_SMS))
        p = track_incoming(self._msg(FAIL_SMS))
        self.assertEqual(p.status, "failed")
        self.assertEqual(Purchase.objects.count(), 1)

    def test_reply_without_request_is_recorded(self):
        p = track_reply(self.device, "4003", "FF210", timezone.now())
        self.assertEqual(p.status, "replied")
        self.assertEqual(p.keyword, "FF210")

    def test_unrelated_sms_creates_nothing(self):
        self.assertIsNone(track_incoming(self._msg("Your verification code is 1234")))
        self.assertEqual(Purchase.objects.count(), 0)


class RedeemAutoConfirmTests(TestCase):
    """A successful carrier purchase auto-confirms the matching pending order."""
    def setUp(self):
        self.user = User.objects.create_user("owner", password="x")
        self.device = Device.objects.create(owner=self.user, name="Phone 1", is_paired=True)

    def _msg(self, body, sender="4003"):
        return Message(device=self.device, sender=sender, body=body, received_at=timezone.now())

    def _order(self, pack="💎 100", status="pending"):
        return RedeemOrder.objects.create(owner=self.user, player_id="14339081935", pack=pack, status=status)

    def test_success_confirms_pending_order(self):
        o = self._order()
        track_incoming(self._msg(SUCCESS_SMS))
        o.refresh_from_db()
        self.assertEqual(o.status, "confirmed")
        self.assertIsNotNone(o.confirmed_at)
        self.assertIn("auto", o.note.lower())

    def test_matches_by_diamond_count(self):
        o100 = self._order(pack="💎 100")
        o520 = self._order(pack="💎 520")
        track_incoming(self._msg(SUCCESS_520_SMS))
        o100.refresh_from_db(); o520.refresh_from_db()
        self.assertEqual(o520.status, "confirmed")
        self.assertEqual(o100.status, "pending")  # untouched

    def test_failed_marks_order_failed(self):
        o = self._order()
        track_incoming(self._msg(FAIL_SMS))
        o.refresh_from_db()
        self.assertEqual(o.status, "failed")

    def test_no_pending_order_is_noop(self):
        o = self._order(status="confirmed")
        track_incoming(self._msg(SUCCESS_SMS))
        o.refresh_from_db()
        self.assertEqual(o.status, "confirmed")  # unchanged, nothing crashed

    def test_other_users_order_untouched(self):
        other = User.objects.create_user("other", password="x")
        o = RedeemOrder.objects.create(owner=other, player_id="1", pack="💎 100", status="pending")
        track_incoming(self._msg(SUCCESS_SMS))
        o.refresh_from_db()
        self.assertEqual(o.status, "pending")


@override_settings(ALLOWED_HOSTS=["*"])
class PurchaseViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="x")
        self.other = User.objects.create_user("other", password="x")
        self.client.force_login(self.user)

    def test_requires_login(self):
        self.client.logout()
        resp = self.client.get(reverse("dashboard:purchase_list"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login/", resp.url)

    def test_lists_only_own_with_counts(self):
        Purchase.objects.create(owner=self.user, pack="A", status="success")
        Purchase.objects.create(owner=self.user, pack="B", status="requested")
        Purchase.objects.create(owner=self.other, pack="C", status="success")
        resp = self.client.get(reverse("dashboard:purchase_list"))
        self.assertEqual(resp.status_code, 200)
        packs = sorted(p.pack for p in resp.context["purchases"])
        self.assertEqual(packs, ["A", "B"])
        self.assertEqual(resp.context["counts"]["all"], 2)
        self.assertEqual(resp.context["counts"]["success"], 1)
        self.assertEqual(resp.context["counts"]["open"], 1)
