# Android client — build & install

The app lives in `android/`. It is a standard Android Studio project (Kotlin, Gradle KTS).

## Build

1. Open `E:\freefire\android` in **Android Studio** (Giraffe/Koala or newer).
2. On first sync, Studio downloads Gradle 8.9 and the Android SDK components, and creates
   `local.properties` (with your `sdk.dir`) and the Gradle wrapper jar automatically.
   - If building from the command line, first run `gradle wrapper` once, then
     `./gradlew assembleDebug` (APK at `app/build/outputs/apk/debug/app-debug.apk`).
3. Connect your phone via USB (USB debugging on) and **Run**, or build an APK and copy it.

**Min Android 7.0 (API 24), target API 34.** Package id: `com.thingbd.smsgateway`.

## Install & pair

1. Sideload the APK onto the phone with the physical SIM (enable *Install unknown apps*).
2. Open the app → **Grant SMS permission** (Allow RECEIVE_SMS + READ_SMS + **SEND_SMS**,
   READ_PHONE_STATE for dual-SIM, and notifications on Android 13+).
3. In the web dashboard: **Devices → Add device**, which shows a QR + pairing code.
4. In the app, enter the **Server URL** (e.g. `https://your-domain`) and the **pairing
   code** (or paste the QR's JSON text into the code box), then tap **Pair**.
5. Tap **Test connection** — the device should show **Online** in the dashboard.

Send yourself a test SMS containing a code/link; it appears in the live feed within seconds.

## Auto-reply (two-way)

To automate the carrier confirmation step (reply `FF100` to `4003`):

1. In the dashboard, open the device → **Enable auto-reply** (confirm the charges warning).
2. Make sure an **Auto-reply rule** matches (the seeded Ooredoo `4003` rule does).
3. When 4003 texts *"…en envoyant FF100"*, the phone forwards it, the server returns the
   reply command, and the app **sends `FF100` back from the same SIM**, then logs it
   (shown as a `↗ sent` row in the feed).

Auto-reply is **off** until you enable it per device — each reply is a real, billed SMS.
The reply keyword is taken from the incoming message, so new products (FFWK, FF210, …)
work without code changes.

## Keeping it alive (important on real phones)

Android aggressively kills background apps. On the forwarding phone:

- **Disable battery optimization** for Free Fire Redeem (Settings → Apps → Free Fire Redeem →
  Battery → *Unrestricted*). On Xiaomi/Oppo/Vivo/Samsung also enable *Autostart* and
  lock the app in recents.
- Keep the phone on Wi-Fi or data. SMS that arrive offline are **queued** and sent
  automatically when the network returns (WorkManager + Room queue).
- A periodic 15-minute heartbeat keeps the dashboard's online status fresh and flushes
  any stragglers.

## How it works internally

| File | Role |
|---|---|
| `SmsReceiver.kt` | Receives `SMS_RECEIVED`, reassembles multipart, queues to Room |
| `db/QueueDb.kt` | Room offline queue (survives reboot / no network) |
| `ForwardWorker.kt` | WorkManager job: batch-POSTs the queue, sends approved auto-replies, retries with backoff |
| `SmsSender.kt` | Sends the auto-reply SMS from the correct SIM (SmsManager + subscription) |
| `HeartbeatWorker.kt` | Periodic ping + flush |
| `ApiClient.kt` | OkHttp + HMAC signing (matches `devices/auth.py`) |
| `Crypto.kt` | HMAC-SHA256 signature identical to the server's |
| `Prefs.kt` | Stores server URL + pairing secrets |
| `MainActivity.kt` | Permissions + pairing UI + status |

## Optional upgrades

- **QR scanning**: add ZXing/ML-Kit to scan the pairing QR instead of typing the code.
- **Foreground service**: for even stickier delivery, promote forwarding to a
  `FOREGROUND_SERVICE_DATA_SYNC` service with a persistent notification.
- **FCM**: add Firebase if you later want the server to push commands back to the phone.
