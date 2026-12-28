import hashlib
from datetime import datetime, timezone as dt_timezone

from django.db import IntegrityError
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from devices.auth import DeviceAuthError, authenticate_device

from .models import Message, ReplyRule, SenderRule
from .parsing import evaluate_reply, parse_message
from .purchases import track_incoming, track_reply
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


def _ingest_one(device, rules, reply_rules, item):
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
    track_incoming(msg)  # update the live Purchases panel (best-effort)
    result = {
        "status": "stored",
        "message_id": msg.id,
        "category": msg.category,
        "otp": msg.parsed_otp,
        "links": msg.parsed_links,
    }

    # Decide an auto-reply (only if this device is allowed to send).
    if device.auto_reply_enabled and reply_rules:
        decision = evaluate_reply(sender, body, reply_rules)
        if decision:
            result["reply"] = {
                "to": decision["to"],
                "text": decision["text"],
                "sim_slot": msg.sim_slot,
                "in_reply_to": client_msg_id,
                "message_id": msg.id,
            }
    return result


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

    # Load the owner's rules once (global + owner-scoped), ordered.
    rules = list(
        SenderRule.objects.filter(is_active=True)
        .filter(models_q_owner(device.owner_id))
        .order_by("priority", "id")
    )
    reply_rules = []
    if device.auto_reply_enabled:
        reply_rules = list(
            ReplyRule.objects.filter(is_active=True)
            .filter(models_q_owner(device.owner_id))
            .order_by("priority", "id")
        )

    results = [_ingest_one(device, rules, reply_rules, it if isinstance(it, dict) else {}) for it in items]
    stored = sum(1 for r in results if r["status"] == "stored")
    replies = [r["reply"] for r in results if "reply" in r]
    return Response({"received": len(items), "stored": stored, "replies": replies, "results": results})


@api_view(["POST"])
def record_sent_reply(request):
    """
    The phone calls this right after it sends an auto-reply SMS, so the reply
    is logged (direction=out) and shown in the dashboard.

    Body: {"to": "4003", "text": "FF100", "in_reply_to": "<client_msg_id>", "status": "sent"}
    """
    try:
        device = authenticate_device(request)
    except DeviceAuthError as e:
        return Response({"detail": e.detail, "code": e.code}, status=e.status)
    device.touch()

    to = (request.data.get("to") or "").strip()
    text = request.data.get("text") or ""
    if not to or not text:
        return Response({"detail": "to and text required."}, status=400)

    in_reply_to = (request.data.get("in_reply_to") or "")[:64]
    status_txt = request.data.get("status", "sent")
    client_msg_id = f"out-{in_reply_to or to}-{hashlib.sha256(text.encode()).hexdigest()[:8]}"
    content_hash = _hash(device, client_msg_id, to, text, timezone.now())

    existing = Message.objects.filter(device=device, content_hash=content_hash).first()
    if existing:
        return Response({"status": "duplicate", "message_id": existing.id})

    msg = Message.objects.create(
        device=device,
        direction="out",
        client_msg_id=client_msg_id,
        content_hash=content_hash,
        sender=to,
        body=text if status_txt == "sent" else f"[{status_txt}] {text}",
        sim_slot=int(request.data.get("sim_slot", 0) or 0),
        received_at=timezone.now(),
        category="other",
    )
    broadcast_message(msg)
    if status_txt == "sent":
        track_reply(device, to, text, msg.received_at)  # mark the purchase as replied
    return Response({"status": "logged", "message_id": msg.id})


@api_view(["POST"])
def ping(request):
    """Lightweight heartbeat so the dashboard shows the phone as online."""
    try:
        device = authenticate_device(request)
    except DeviceAuthError as e:
        return Response({"detail": e.detail, "code": e.code}, status=e.status)
    device.touch()
    return Response({"ok": True, "server_time": int(timezone.now().timestamp())})


def models_q_owner(owner_id):
    from django.db.models import Q

    return Q(owner_id=owner_id) | Q(owner__isnull=True)
