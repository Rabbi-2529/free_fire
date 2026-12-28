import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# WebSocket routing (Channels) is wired up in a later phase.
application = get_asgi_application()
