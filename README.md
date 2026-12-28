# Free Fire Redeem — Android ⇄ Django SMS automation for shop2game top-ups

A dynamic, **two-way** system for **Free Fire / shop2game (Garena)** carrier-billing top-ups:

1. An **Android app** runs on a phone with a **physical SIM**. It reads incoming SMS
   (OTP codes, redeem links, and the carrier's confirmation prompts), queues them, and
   forwards each one to your server over a **signed HTTPS API**.
2. A **Django web application** receives them, **parses the OTP + links**, and — for the
   carrier-billing flow — **decides the confirmation reply** and tells the phone to
   **send it back by SMS** (e.g. reply `FF100` to short code `4003`).
3. You **register each device in the web app** and the Android app **pairs** with a
   QR / pairing code, so one dashboard serves **many phones / SIMs**.

```
Android phone (physical SIM)  ──signed POST (incoming SMS)──▶  Django API
   SmsReceiver → Room queue → WorkManager                      parse OTP+links,
   SmsSender (auto-reply)    ◀──reply cmd in response──        match reply rule
                             ──POST /api/sms/sent/ (logged)──▶  live dashboard
```

### The shop2game / Ooredoo flow this automates
1. On shop2game: Free Fire → player ID → product → pay with **Ooredoo** → *"an SMS was
   sent to your number, finalize by SMS"*.
2. Short code **4003** texts the SIM: *"…répondez … en envoyant **FF100**"*.
3. **This system auto-sends `FF100` back to 4003** (the keyword is captured from the
   message itself), instead of you typing it by hand.
4. 4003 replies *"…achat effectué avec succès…"* → shop2game shows **Paiement terminé**.

> Auto-reply is **opt-in per device** (it costs real carrier charges). A device only
> sends replies when you turn **Auto-reply ON** for it in the dashboard.

---

## Why this architecture

| Decision | Choice |
|---|---|
| Capture | OTP codes **+** redeem links, parsed server-side by per-sender rules |
| Transport | Phone POSTs over HTTPS; dashboard updates live via WebSocket (Channels) |
| Devices | Many phones/SIMs; registered in the web app, app pairs via code + API key |
| Security | Per-device API key **+** HMAC-SHA256 signature with timestamp (replay-proof) |
| Reliability | Offline Room queue on the phone + WorkManager retry with backoff |

---

## Backend (Django)

### Run locally (SQLite, in-memory realtime — zero extra services)

```powershell
cd E:\freefire
python -m pip install -r requirements.txt
Copy-Item .env.example .env        # then edit SECRET_KEY etc.
python manage.py migrate
python manage.py seed_rules        # default Garena/shop2game + catch-all rules
python manage.py createsuperuser   # your dashboard login
python manage.py runserver 0.0.0.0:8000
```

Open <http://127.0.0.1:8000/> → log in → **Devices → Add device** → a pairing QR/code appears.

> For live WebSocket updates in production, run under ASGI (Daphne/Uvicorn) instead of
> `runserver`. `runserver` serves the dashboard fine but the live feed needs ASGI.

### Project layout

```
config/        settings, urls, asgi (Channels), wsgi
devices/       Device model, pairing endpoint, API-key + HMAC auth
messaging/     Message + SenderRule models, OTP/link parser, ingest API
dashboard/     web UI (Bootstrap + DataTables), WebSocket consumer
templates/     dashboard HTML
android/        the Android client (see docs/ANDROID.md)
```

---

## API contract

All device endpoints are under `/api/`.

### `POST /api/pair/`  (once, during setup)
```json
{ "pairing_code": "ABCD2345", "model_name": "Pixel 7", "sim_number": "0170..." }
```
→ `{ "device_id": "...", "api_key": "...", "hmac_secret": "...", "name": "..." }`
The app stores these three secrets.

### `POST /api/sms/`  (every SMS; single or batch)
Headers on **every** signed request:
```
X-Device-Id : <device_id>
X-Api-Key   : <api_key>
X-Timestamp : <unix seconds>
X-Signature : hex HMAC-SHA256(hmac_secret, "<device_id>\n<timestamp>\n<sha256(body)>")
```
Body (batch form):
```json
{ "messages": [
  { "client_msg_id":"uuid", "sender":"Garena",
    "body":"Your code is 483921 https://shop2game.com/redeem/abc",
    "sim_slot":0, "received_at":1700000000 }
]}
```
→ per-message result: `stored` / `duplicate` / `ignored`, with extracted `otp` and `links`.

The ingest response also carries any **auto-reply commands** the server approved:
```json
{ "stored": 1,
  "replies": [ { "to": "4003", "text": "FF100", "sim_slot": 1, "in_reply_to": "uuid" } ],
  "results": [ ... ] }
```
The phone sends each reply by SMS (from the matching SIM) and then calls:

### `POST /api/sms/sent/`  (log an auto-reply it just sent)
```json
{ "to": "4003", "text": "FF100", "in_reply_to": "uuid", "status": "sent" }
```
→ stored as a `direction=out` message, shown in the dashboard feed.

### `POST /api/ping/`  (heartbeat → online status)

The signature binds the exact body + timestamp, so a leaked API key alone cannot replay
an old request, and requests older than `REQUEST_MAX_SKEW_SECONDS` (default 300s) are rejected.

---

## Parsing rules

`messaging.SenderRule` decides which SMS to keep and how to extract the code:

- `sender_contains` — match by sender (blank = any)
- `otp_regex` — custom regex with one capture group (blank = built-in detector that
  finds 4–8 digit codes, preferring ones next to words like *code / OTP / verification*)
- `extract_links` — pull all `http(s)://…` URLs out of the body

`manage.py seed_rules` creates **Garena**, **shop2game**, and a **catch-all** rule so
nothing is dropped. Edit rules in the dashboard (**Parse rules**) or Django admin.

### Auto-reply rules (`messaging.ReplyRule`)

Decide whether to auto-reply to an incoming SMS and with what:

- `sender_contains` — match the sender (e.g. `4003`)
- `trigger_regex` — body must match; a capture group holds the reply keyword, e.g.
  `envoyant\s+([A-Za-z0-9]+)` captures `FF100` / `FFWK`
- `reply_mode` — `capture` (use the captured group) or `fixed` (`reply_text`)
- `target_mode` — reply to `sender` or a fixed number

`seed_rules` also creates the **Ooredoo 4003** rule + a generic *"en envoyant &lt;code&gt;"*
fallback. Manage them under **Auto-reply** in the dashboard. **A reply is only sent when the
device has Auto-reply ON** (per-device toggle on the device page).

---

## Android app

See **[docs/ANDROID.md](docs/ANDROID.md)** for build + install steps.

**Important:** Google Play restricts `READ_SMS`/`RECEIVE_SMS` apps — this is built to be
**sideloaded onto your own phones**, not published to Play.

---

## Phase plan & status

| Phase | Scope | Status |
|---|---|---|
| 0 | Setup, design, API contract | ✅ |
| 1 | Django core: auth, Device model, pairing | ✅ |
| 2 | SMS ingest API (signed, dedupe, batch) | ✅ |
| 3 | Dashboard: devices, live feed, DataTables | ✅ |
| 4 | Android app: SMS receiver + forwarder | ✅ (source; build in Android Studio) |
| 5 | Pairing & security (API key + HMAC) | ✅ |
| 6 | OTP / link parsing rules | ✅ |
| 7 | Real-time (Channels WebSocket) | ✅ |
| 8 | Reliability: offline queue, WorkManager retry, boot | ✅ |
| 9 | Multi-device / dual-SIM | ✅ |
| 11 | **Two-way auto-reply** (carrier-billing confirm, e.g. FF100→4003), server-controlled, opt-in | ✅ |
| 10 | Production deploy (HTTPS, ASGI, signed APK) | ⏳ see docs/DEPLOY.md |

---

## Responsible use

This reads SMS on **your own SIM/phone** and auto-sends confirmation replies for **your own**
top-up purchases — the standard pattern for automating your own reseller top-up business.
Auto-reply is off by default and opt-in per device because each reply is a real, billed SMS.
Do not use it to read messages on phones you don't control, to receive other people's
verification codes, or to send SMS from SIMs that aren't yours.
