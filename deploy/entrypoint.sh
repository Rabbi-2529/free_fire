#!/usr/bin/env sh
set -e

# Wait for the database, then migrate, seed and collect static.
python manage.py migrate --noinput
python manage.py seed_rules
python manage.py collectstatic --noinput

# ASGI server (handles both HTTP and WebSocket / Channels).
exec daphne -b 0.0.0.0 -p 8001 config.asgi:application
