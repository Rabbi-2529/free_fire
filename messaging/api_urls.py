from django.urls import path

from . import api_views

urlpatterns = [
    path("sms/", api_views.ingest_sms, name="api_ingest_sms"),
    path("ping/", api_views.ping, name="api_ping"),
]
