"""End-to-end browser tests for the Redeem flow, driven with Playwright.

Run with:  python manage.py test dashboard.tests_e2e

Uses StaticLiveServerTestCase, so Django starts its own server against an
isolated test database — these tests do not touch db.sqlite3 and do not
need the dev server or any pre-existing user.

Requires the `playwright` package and its Chromium browser:
    python -m pip install playwright
    python -m playwright install chromium
If either is missing the tests skip instead of failing.
"""
from __future__ import annotations

import os
import unittest

# Playwright's sync API runs its own event loop in the calling thread, which
# trips Django's async-safety guard when the test then makes sync ORM calls.
# This is the documented escape hatch for driving the sync API from tests.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "1")

from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase

try:
    from playwright.sync_api import sync_playwright
    _HAS_PLAYWRIGHT = True
except ImportError:  # pragma: no cover
    _HAS_PLAYWRIGHT = False

USERNAME = "e2e_user"
PASSWORD = "e2e-pass-12345"


@unittest.skipUnless(_HAS_PLAYWRIGHT, "playwright is not installed")
class RedeemFlowTests(StaticLiveServerTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        try:
            cls._pw = sync_playwright().start()
            cls.browser = cls._pw.chromium.launch(headless=True)
        except Exception as exc:  # browser binary missing, etc.
            super().tearDownClass()
            raise unittest.SkipTest(f"could not launch chromium: {exc}")

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls._pw.stop()
        finally:
            super().tearDownClass()

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username=USERNAME, password=PASSWORD
        )
        self.context = self.browser.new_context()
        # Keep the test hermetic: the Redeem button opens the external top-up
        # site in a popup. Abort anything that isn't our own live server.
        self.context.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(self.live_server_url)
                else route.abort()
            ),
        )
        self.page = self.context.new_page()

    def tearDown(self):
        self.context.close()

    def _login(self):
        self.page.goto(f"{self.live_server_url}/accounts/login/")
        self.page.fill("input[name=username]", USERNAME)
        self.page.fill("input[name=password]", PASSWORD)
        self.page.press("input[name=password]", "Enter")
        self.page.wait_for_load_state("networkidle")

    def test_region_switch_repopulates_pack_and_payment(self):
        self._login()
        self.page.goto(f"{self.live_server_url}/redeem/new/")
        self.page.wait_for_selector("#rg-form")

        self.page.select_option("#rg-region", "dz")
        self.page.wait_for_timeout(150)
        dz_pay = self.page.locator("#rg-payment option").all_inner_texts()

        self.page.select_option("#rg-region", "sg")
        self.page.wait_for_timeout(150)
        sg_pay = self.page.locator("#rg-payment option").all_inner_texts()

        # Algeria uses carrier billing; Singapore uses wallets/cards.
        self.assertIn("Ooredoo", dz_pay)
        self.assertIn("ShopeePay", sg_pay)
        self.assertNotEqual(dz_pay, sg_pay)

    def test_create_redeem_order_appears_in_list(self):
        from messaging.models import RedeemOrder

        player_id = "987654321"
        self._login()
        self.page.goto(f"{self.live_server_url}/redeem/new/")
        self.page.wait_for_selector("#rg-form")

        self.page.select_option("#rg-region", "dz")
        self.page.wait_for_timeout(150)
        self.page.fill("#rg-player-id", player_id)
        self.page.fill("input[name=player_name]", "E2E Tester")

        pack_vals = self.page.locator("#rg-pack option").evaluate_all(
            "els => els.map(e => e.value).filter(v => v)"
        )
        if pack_vals:
            self.page.select_option("#rg-pack", pack_vals[0])
        self.page.fill("input[name=amount]", "US$1")
        self.page.select_option("#rg-payment", "ooredoo")
        self.page.select_option("select[name=status]", "pending")

        self.page.click("#rg-redeem")
        self.page.wait_for_url("**/redeem/**")
        self.page.wait_for_load_state("networkidle")

        # It shows on the page...
        self.assertIn(player_id, self.page.locator("body").inner_text())
        # ...and it was actually persisted as a pending order for this user.
        order = RedeemOrder.objects.get(player_id=player_id, owner=self.user)
        self.assertEqual(order.status, "pending")
        self.assertEqual(order.payment_method, "ooredoo")
        self.assertEqual(order.region, "dz")
