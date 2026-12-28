from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("messaging.api_urls")),
    path("api/", include("devices.api_urls")),
    # dashboard routes are wired up in a later phase.
]
