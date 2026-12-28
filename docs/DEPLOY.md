# Production deploy (Phase 10)

The phone needs a **public HTTPS** endpoint, and the live dashboard needs **ASGI**.

## 1. Server prep

```bash
sudo apt install python3-venv nginx
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
pip install psycopg2-binary channels-redis daphne   # production extras
```

`.env`:
```
SECRET_KEY=<long-random>
DEBUG=False
ALLOWED_HOSTS=your-domain.com
DATABASE_URL=postgres://user:pass@127.0.0.1:5432/freefire
CHANNEL_BACKEND=redis
REDIS_URL=redis://127.0.0.1:6379/0
```

```bash
python manage.py migrate
python manage.py seed_rules
python manage.py collectstatic --noinput
python manage.py createsuperuser
```

## 2. Run under ASGI (Daphne) for WebSockets

```bash
daphne -b 127.0.0.1 -p 8001 config.asgi:application
```
Put it behind systemd so it restarts on boot (same pattern as your other Django apps).

## 3. Nginx + HTTPS

```nginx
server {
    server_name your-domain.com;
    location /static/ { alias /path/to/freefire/staticfiles/; }
    location / {
        proxy_pass http://127.0.0.1:8001;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;       # WebSocket upgrade
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```
Then `sudo certbot --nginx -d your-domain.com` for TLS. HTTPS is required: the Android
app signs requests but the API key still travels in a header, so never run it over plain HTTP.

## 4. Android

- Set the app's **Server URL** to `https://your-domain.com`.
- Build a **signed release APK** (Android Studio → Build → Generate Signed Bundle/APK)
  and sideload it onto each forwarding phone. Do **not** publish to Google Play
  (SMS-permission policy).

## 5. Scaling to many phones

- Each phone = one `Device` row, paired separately.
- Redis channel layer lets multiple dashboard tabs / processes share the live feed.
- The ingest endpoint is stateless and batches up to 200 messages per request.

## Checklist

- [ ] `DEBUG=False`, real `SECRET_KEY`, `ALLOWED_HOSTS` set
- [ ] PostgreSQL + Redis running
- [ ] Daphne under systemd, Nginx proxying WebSockets, TLS via certbot
- [ ] `collectstatic` run
- [ ] Each phone: battery optimization disabled, autostart enabled, release APK installed
