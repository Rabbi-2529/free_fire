from django.urls import path

from . import api_views

urlpatterns = [
    path("pair/", api_views.pair_device, name="api_pair"),
]
