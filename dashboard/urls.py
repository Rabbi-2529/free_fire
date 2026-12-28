from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("accounts/login/", auth_views.LoginView.as_view(template_name="dashboard/login.html"), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),

    path("", views.home, name="home"),

    # Purchases (live, from carrier SMS)
    path("purchases/", views.purchase_list, name="purchase_list"),

    # Devices
    path("devices/", views.device_list, name="device_list"),
    path("devices/new/", views.device_create, name="device_create"),
    path("devices/<uuid:device_id>/", views.device_detail, name="device_detail"),
    path("devices/<uuid:device_id>/pair/", views.device_pair, name="device_pair"),
    path("devices/<uuid:device_id>/pair/qr.png", views.device_pair_qr, name="device_pair_qr"),
    path("devices/<uuid:device_id>/regen/", views.device_regen_code, name="device_regen_code"),
    path("devices/<uuid:device_id>/rotate/", views.device_rotate_keys, name="device_rotate_keys"),
    path("devices/<uuid:device_id>/toggle/", views.device_toggle, name="device_toggle"),
    path("devices/<uuid:device_id>/autoreply/", views.device_toggle_autoreply, name="device_toggle_autoreply"),
    path("devices/<uuid:device_id>/delete/", views.device_delete, name="device_delete"),

    # Messages
    path("messages/", views.message_list, name="message_list"),
    path("messages/data/", views.message_data, name="message_data"),
    path("messages/<int:pk>/read/", views.message_mark_read, name="message_mark_read"),

    # Rules
    path("rules/", views.rule_list, name="rule_list"),
    path("rules/new/", views.rule_edit, name="rule_create"),
    path("rules/<int:pk>/edit/", views.rule_edit, name="rule_edit"),
    path("rules/<int:pk>/delete/", views.rule_delete, name="rule_delete"),

    # Redeem orders
    path("redeem/", views.redeem_list, name="redeem_list"),
    path("redeem/new/", views.redeem_edit, name="redeem_create"),
    path("redeem/lookup/", views.redeem_lookup, name="redeem_lookup"),
    path("redeem/lookup/status/", views.redeem_lookup_status, name="redeem_lookup_status"),
    path("redeem/<int:pk>/edit/", views.redeem_edit, name="redeem_edit"),
    path("redeem/<int:pk>/status/", views.redeem_set_status, name="redeem_set_status"),
    path("redeem/<int:pk>/delete/", views.redeem_delete, name="redeem_delete"),

    # Auto-reply rules
    path("reply-rules/", views.reply_rule_list, name="reply_rule_list"),
    path("reply-rules/new/", views.reply_rule_edit, name="reply_rule_create"),
    path("reply-rules/<int:pk>/edit/", views.reply_rule_edit, name="reply_rule_edit"),
    path("reply-rules/<int:pk>/delete/", views.reply_rule_delete, name="reply_rule_delete"),
]
