"""
Best-effort Free Fire nickname lookup from the shop2game top-up site.

shop2game's lookup API (POST /api/auth/player_id_login) returns the player's
nickname, but the whole site sits behind DataDome bot-protection. A real
browser session that clears DataDome's transparent JS challenge can call the
API; when DataDome escalates to its slider captcha we cannot proceed. So this
is *best effort*: it returns the nickname when it can, and a structured error
("captcha" / "timeout" / ...) when it can't, so the caller can fall back to
opening the site for a human.

Run standalone (used as a subprocess by the Django view so Playwright's sync
API never collides with the ASGI event loop):

    python -m messaging.ff_lookup <player_id> [region]

Prints a single JSON object to stdout:
    {"ok": true,  "nickname": "...", "open_id": "...", "img_url": "..."}
    {"ok": false, "error": "captcha|timeout|not_found|unavailable|error", "detail": "..."}
"""
from __future__ import annotations

import json
import sys

# shop2game serves the MENA (Algeria/"dz") Free Fire shop. The SG shop is a
# different host/API, so for now only the shop2game path is automated; other
# regions report "unavailable" and the caller falls back to opening the site.
_SHOP2GAME = {
    "url": "https://shop2game.com/",
    "api": "/api/auth/player_id_login",
    "app_id": 100067,
    "region": "ME",
    "platform": 8,
}


def lookup(player_id: str, region: str = "dz") -> dict:
    player_id = (player_id or "").strip()
    if not player_id.isdigit():
        return {"ok": False, "error": "error", "detail": "player_id must be numeric"}
    if region != "dz":
        return {"ok": False, "error": "unavailable", "detail": f"region {region} not automated"}

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"ok": False, "error": "unavailable", "detail": "playwright not installed"}

    cfg = _SHOP2GAME
    try:
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(headless=True)
            except Exception as exc:
                return {"ok": False, "error": "unavailable", "detail": f"browser: {exc}"}
            ctx = browser.new_context(
                locale="en-US",
                timezone_id="Africa/Algiers",
                viewport={"width": 1280, "height": 900},
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/161.0.0.0 Safari/537.36"
                ),
            )
            page = ctx.new_page()
            try:
                page.goto(cfg["url"], wait_until="domcontentloaded", timeout=25000)
            except Exception as exc:
                browser.close()
                return {"ok": False, "error": "timeout", "detail": f"goto: {exc}"}

            # Give DataDome's transparent JS challenge a moment to set its cookie.
            page.wait_for_timeout(3500)

            # Call the lookup API from the page context so it carries whatever
            # cookies (incl. datadome) the session has established.
            result = page.evaluate(
                """async ({api, body}) => {
                    try {
                        const r = await fetch(api, {
                            method: 'POST',
                            headers: {'Content-Type': 'application/json'},
                            body: JSON.stringify(body),
                            credentials: 'include',
                        });
                        const text = await r.text();
                        let data = null;
                        try { data = JSON.parse(text); } catch (e) {}
                        return {status: r.status, data: data, raw: text.slice(0, 300)};
                    } catch (e) {
                        return {status: 0, data: null, raw: String(e)};
                    }
                }""",
                {
                    "api": cfg["api"],
                    "body": {
                        "app_id": cfg["app_id"],
                        "id_login": True,
                        "login_id": player_id,
                        "platform": cfg["platform"],
                        "region": cfg["region"],
                    },
                },
            )
            browser.close()

        data = result.get("data") or {}
        status = result.get("status")

        # DataDome challenge: 403 with a captcha-delivery URL, or a body that
        # carries a {"url": "...captcha-delivery..."}.
        if status == 403 or (isinstance(data, dict) and "captcha-delivery" in str(data.get("url", ""))):
            return {"ok": False, "error": "captcha", "detail": "datadome challenge"}

        nickname = data.get("nickname") if isinstance(data, dict) else None
        if nickname:
            return {
                "ok": True,
                "nickname": nickname,
                "open_id": data.get("open_id", ""),
                "img_url": data.get("img_url", ""),
            }
        if isinstance(data, dict) and data.get("error"):
            # e.g. an invalid / non-existent player id
            return {"ok": False, "error": "not_found", "detail": str(data.get("error"))}
        return {"ok": False, "error": "error", "detail": result.get("raw", "")[:200]}
    except Exception as exc:
        return {"ok": False, "error": "error", "detail": str(exc)}


def main(argv):
    if not argv:
        print(json.dumps({"ok": False, "error": "error", "detail": "usage: ff_lookup <player_id> [region]"}))
        return 2
    player_id = argv[0]
    region = argv[1] if len(argv) > 1 else "dz"
    print(json.dumps(lookup(player_id, region), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
