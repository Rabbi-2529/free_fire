# Deploying Free Fire Redeem (production, with HTTPS)

The app is an ASGI (Channels) project, so it runs under **Daphne**, not plain
WSGI — that's what makes the live Purchases feed and auto-confirm update in
real time. This guide uses Docker: **Postgres + Redis + Daphne + Caddy**, with
Caddy fetching a free HTTPS certificate automatically.

HTTPS is **required**: the phone authenticates with an API key in a request
header, which must never travel over plain HTTP.

---

## What you need

1. **A Linux server** (VPS) with a public IP — any 1 GB+ box (DigitalOcean,
   Hetzner, Linode, a VPS from your host, etc.). Ubuntu 22.04+ is fine.
2. **Docker + Docker Compose** installed on it.
3. **A domain name** (e.g. `redeem.example.com`) with an **A record pointing at
   the server's IP**. Ports **80** and **443** open in the firewall.

If you don't have a domain yet, you can still run the plain-HTTP stack
(`docker-compose.yml`) for testing on the LAN, but do **not** pair real phones
to it — the API key would be unencrypted.

---

## Steps

```bash
# 1. Get the code onto the server
git clone https://github.com/Rabbi-2529/free_fire.git
cd free_fire/deploy

# 2. Create the production env file and edit it
cp ../.env.production.example ../.env.production
nano ../.env.production
```

Set these in `.env.production`:

| Key | Value |
| --- | --- |
| `SECRET_KEY` | a long random string (see below) |
| `DEBUG` | `False` |
| `DOMAIN` | your domain, e.g. `redeem.example.com` |
| `ALLOWED_HOSTS` | same domain |
| `DB_PASSWORD` | a strong database password |
| `DATABASE_URL` | `postgres://freefire:<DB_PASSWORD>@db:5432/freefire` |
| `CHANNEL_BACKEND` | `redis` |
| `REDIS_URL` | `redis://redis:6379/0` |

Generate a secret key:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

```bash
# 3. Launch (Caddy gets the HTTPS cert automatically)
docker compose -f docker-compose.prod.yml up -d --build

# 4. Create your dashboard login
docker compose -f docker-compose.prod.yml exec web python manage.py createsuperuser
```

Open `https://your-domain.com/` → log in → you're live.

---

## After it's up

- **Pair a phone:** dashboard → Devices → New device → open the **Free Fire
  Redeem** Android app and scan/enter the code. The app will post SMS to
  `https://your-domain.com/api/sms/`.
- **Turn on auto-reply** per device (Devices → toggle) so carrier confirmations
  (`FF100` → `4003`) are answered automatically.
- **Verify real-time:** the Purchases page header should show a green **live**
  dot (not "reconnecting") — that confirms WebSockets work end to end.

## Operations

```bash
# Logs
docker compose -f docker-compose.prod.yml logs -f web

# Update to a new version
git pull && docker compose -f docker-compose.prod.yml up -d --build

# Back up the database
docker compose -f docker-compose.prod.yml exec db pg_dump -U freefire freefire > backup_$(date +%F).sql
```

> **Note on backups:** there is no automated DB backup yet. Schedule the
> `pg_dump` above (e.g. a daily cron) so you don't lose order history.

---

## Plain-HTTP variant (testing only)

`docker-compose.yml` runs the same stack behind Nginx on port 80 with no TLS —
useful for a quick local/LAN test. Don't pair production phones to it.
