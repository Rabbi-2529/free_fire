import hashlib
from datetime import datetime, timezone as dt_timezone

from django.db import IntegrityError
from django.db.models import Q
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from devices.auth import DeviceAuthError, authenticate_device

from .models import Message, SenderRule
from .parsing import parse_message
from .realtime import broadcast_message


def _parse_received_at(value):
    """Accept unix seconds (int/str) or ISO-8601; default to now."""
    if value in (None, ""):
        return timezone.now()
    try:
        return datetime.fromtimestamp(float(value), tz=dt_timezone.utc)
    except (ValueError, OSError, TypeError):
        pass
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=dt_timezone.utc)
        return dt
    except ValueError:
        return timezone.now()


def _hash(device, client_msg_id, sender, body, received_at):
    basis = client_msg_id or f"{sender}|{body}|{received_at.isoformat()}"
    return hashlib.sha256(f"{device.device_id}|{basis}".encode()).hexdigest()


def _owner_rules(owner_id):
    return Q(owner_id=owner_id) | Q(owner__isnull=True)


def _ingest_one(device, rules, item):
    sender = (item.get("sender") or item.get("address") or "").strip()
    body = item.get("body") or item.get("message") or ""
    if not body:
        return {"status": "skipped", "reason": "empty body"}

    sim_slot = int(item.get("sim_slot", item.get("sim", 0)) or 0)
    received_at = _parse_received_at(item.get("received_at") or item.get("timestamp"))
    client_msg_id = (item.get("client_msg_id") or item.get("id") or "")[:64]
    content_hash = _hash(device, client_msg_id, sender, body, received_at)

    existing = Message.objects.filter(device=device, content_hash=content_hash).first()
    if existing:
        return {"status": "duplicate", "message_id": existing.id}

    parsed = parse_message(sender, body, rules)
    if not parsed["keep"]:
        return {"status": "ignored", "reason": "no matching rule"}

    try:
        msg = Message.objects.create(
            device=device,
            client_msg_id=client_msg_id,
            content_hash=content_hash,
            sender=sender,
            body=body,
            sim_slot=sim_slot,
            received_at=received_at,
            category=parsed["category"],
            parsed_otp=parsed["otp"],
            parsed_links=parsed["links"],
            matched_rule=parsed["matched_rule"],
        )
    except IntegrityError:
        existing = Message.objects.filter(device=device, content_hash=content_hash).first()
        return {"status": "duplicate", "message_id": existing.id if existing else None}

    broadcast_message(msg)
    return {
        "status": "stored",
        "message_id": msg.id,
        "category": msg.category,
        "otp": msg.parsed_otp,
        "links": msg.parsed_links,
    }


@api_view(["POST"])
def ingest_sms(request):
    """
    Phone posts one SMS or a batch.

    Single : {"sender": "...", "body": "...", "sim_slot": 0, "received_at": 1700000000, "client_msg_id": "..."}
    Batch  : {"messages": [ {...}, {...} ]}
    """
    try:
        device = authenticate_device(request)
    except DeviceAuthError as e:
        return Response({"detail": e.detail, "code": e.code}, status=e.status)

    device.touch()

    data = request.data
    items = data.get("messages") if isinstance(data, dict) and "messages" in data else [data]
    if not isinstance(items, list):
        return Response({"detail": "Expected an object or a 'messages' list."}, status=400)
    if len(items) > 200:
        return Response({"detail": "Too many messages in one batch (max 200)."}, status=400)

    rules = list(
        SenderRule.objects.filter(is_active=True)
        .filter(_owner_rules(device.owner_id))
        .order_by("priority", "id")
    )

    results = [_ingest_one(device, rules, it if isinstance(it, dict) else {}) for it in items]
    stored = sum(1 for r in results if r["status"] == "stored")
    return Response({"received": len(items), "stored": stored, "results": results})


@api_view(["POST"])
def ping(request):
    """Lightweight heartbeat so the dashboard shows the phone as online."""
    try:
        device = authenticate_device(request)
    except DeviceAuthError as e:
        return Response({"detail": e.detail, "code": e.code}, status=e.status)
    device.touch()
    return Response({"ok": True, "server_time": int(timezone.now().timestamp())})
