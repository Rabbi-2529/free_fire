import io
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import qrcode
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import close_old_connections
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from devices.models import Device
from messaging.models import (
    LookupJob,
    Message,
    PlayerLookup,
    Purchase,
    RedeemOrder,
    ReplyRule,
    SenderRule,
)


def _owned_device(request, device_id):
    return get_object_or_404(Device, device_id=device_id, owner=request.user)


def _pairing_payload(request, device):
    server = f"{request.scheme}://{request.get_host()}"
    return json.dumps({"server": server, "code": device.pairing_code})


# ---------------- Home ----------------
@login_required
def home(request):
    devices = Device.objects.filter(owner=request.user)
    messages = Message.objects.filter(device__owner=request.user)
    recent = messages.select_related("device")[:15]
    ctx = {
        "device_count": devices.count(),
        "online_count": sum(1 for d in devices if d.is_online),
        "msg_count": messages.count(),
        "otp_count": messages.filter(category__in=["otp", "both"]).count(),
        "unread_count": messages.filter(is_read=False).count(),
        "recent": recent,
    }
    return render(request, "dashboard/home.html", ctx)


# ---------------- Purchases (live, reconstructed from carrier SMS) ----------------
@login_required
def purchase_list(request):
    purchases = Purchase.objects.filter(owner=request.user).select_related("device")
    counts = {
        "all": purchases.count(),
        "success": purchases.filter(status="success").count(),
        "open": purchases.filter(status__in=["requested", "replied"]).count(),
        "failed": purchases.filter(status="failed").count(),
    }
    return render(
        request,
        "dashboard/purchase_list.html",
        {"purchases": purchases[:200], "counts": counts},
    )


# ---------------- Devices ----------------
@login_required
def device_list(request):
    devices = Device.objects.filter(owner=request.user)
    return render(request, "dashboard/device_list.html", {"devices": devices})


@login_required
def device_create(request):
    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()
        sim_number = (request.POST.get("sim_number") or "").strip()
        if name:
            device = Device.objects.create(owner=request.user, name=name, sim_number=sim_number)
            device.new_pairing_code()
            return redirect("dashboard:device_pair", device_id=device.device_id)
    return render(request, "dashboard/device_form.html", {})


@login_required
def device_detail(request, device_id):
    device = _owned_device(request, device_id)
    msgs = Message.objects.filter(device=device)[:25]
    return render(request, "dashboard/device_detail.html", {"device": device, "messages": msgs})


@login_required
def device_pair(request, device_id):
    device = _owned_device(request, device_id)
    if not device.pairing_valid():
        device.new_pairing_code()
    return render(
        request,
        "dashboard/device_pair.html",
        {"device": device, "payload": _pairing_payload(request, device)},
    )


@login_required
def device_pair_qr(request, device_id):
    device = _owned_device(request, device_id)
    img = qrcode.make(_pairing_payload(request, device))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return HttpResponse(buf.getvalue(), content_type="image/png")


@login_required
@require_POST
def device_regen_code(request, device_id):
    device = _owned_device(request, device_id)
    device.new_pairing_code()
    return redirect("dashboard:device_pair", device_id=device.device_id)


@login_required
@require_POST
def device_rotate_keys(request, device_id):
    device = _owned_device(request, device_id)
    device.rotate_keys()
    device.new_pairing_code()  # phone must re-pair to pick up new secrets
    return redirect("dashboard:device_pair", device_id=device.device_id)


@login_required
@require_POST
def device_toggle(request, device_id):
    device = _owned_device(request, device_id)
    device.is_active = not device.is_active
    device.save(update_fields=["is_active"])
    return redirect("dashboard:device_detail", device_id=device.device_id)


@login_required
@require_POST
def device_toggle_autoreply(request, device_id):
    device = _owned_device(request, device_id)
    device.auto_reply_enabled = not device.auto_reply_enabled
    device.save(update_fields=["auto_reply_enabled"])
    return redirect("dashboard:device_detail", device_id=device.device_id)


@login_required
@require_POST
def device_delete(request, device_id):
    device = _owned_device(request, device_id)
    device.delete()
    return redirect("dashboard:device_list")


# ---------------- Messages ----------------
@login_required
def message_list(request):
    devices = Device.objects.filter(owner=request.user)
    return render(request, "dashboard/message_list.html", {"devices": devices})


@login_required
def message_data(request):
    """Server-side DataTables endpoint."""
    qs = Message.objects.filter(device__owner=request.user).select_related("device")

    # Filters
    device_id = request.GET.get("device")
    if device_id:
        qs = qs.filter(device__device_id=device_id)
    category = request.GET.get("category")
    if category:
        qs = qs.filter(category=category)

    total = qs.count()

    search = request.GET.get("search[value]", "").strip()
    if search:
        qs = qs.filter(
            Q(sender__icontains=search)
            | Q(body__icontains=search)
            | Q(parsed_otp__icontains=search)
        )
    filtered = qs.count()

    columns = ["received_at", "device__name", "sender", "category", "parsed_otp", "body"]
    order_col = request.GET.get("order[0][column]")
    order_dir = request.GET.get("order[0][dir]", "desc")
    if order_col is not None:
        try:
            field = columns[int(order_col)]
            prefix = "" if order_dir == "asc" else "-"
            qs = qs.order_by(f"{prefix}{field}")
        except (ValueError, IndexError):
            pass

    try:
        start = int(request.GET.get("start", 0))
        length = int(request.GET.get("length", 25))
    except ValueError:
        start, length = 0, 25
    length = min(length, 200)

    rows = []
    for m in qs[start:start + length]:
        rows.append(
            {
                "id": m.id,
                "direction": m.direction,
                "received_at": timezone.localtime(m.received_at).strftime("%Y-%m-%d %H:%M"),
                "device": m.device.name,
                "sender": m.sender,
                "category": m.category,
                "otp": m.parsed_otp,
                "links": m.parsed_links,
                "body": m.body,
                "is_read": m.is_read,
            }
        )

    return JsonResponse(
        {
            "draw": int(request.GET.get("draw", 1)),
            "recordsTotal": total,
            "recordsFiltered": filtered,
            "data": rows,
        }
    )


@login_required
@require_POST
def message_mark_read(request, pk):
    m = get_object_or_404(Message, pk=pk, device__owner=request.user)
    m.is_read = True
    m.save(update_fields=["is_read"])
    return JsonResponse({"ok": True})


# ---------------- Rules ----------------
@login_required
def rule_list(request):
    rules = SenderRule.objects.filter(Q(owner=request.user) | Q(owner__isnull=True))
    return render(request, "dashboard/rule_list.html", {"rules": rules})


@login_required
def rule_edit(request, pk=None):
    rule = None
    if pk:
        rule = get_object_or_404(SenderRule, pk=pk, owner=request.user)
    if request.method == "POST":
        data = request.POST
        values = dict(
            label=(data.get("label") or "").strip(),
            sender_contains=(data.get("sender_contains") or "").strip(),
            body_contains=(data.get("body_contains") or "").strip(),
            otp_regex=(data.get("otp_regex") or "").strip(),
            extract_links=bool(data.get("extract_links")),
            priority=int(data.get("priority") or 100),
            is_active=bool(data.get("is_active")),
        )
        if values["label"]:
            if rule:
                for k, v in values.items():
                    setattr(rule, k, v)
                rule.save()
            else:
                SenderRule.objects.create(owner=request.user, **values)
            return redirect("dashboard:rule_list")
    return render(request, "dashboard/rule_form.html", {"rule": rule})


@login_required
@require_POST
def rule_delete(request, pk):
    rule = get_object_or_404(SenderRule, pk=pk, owner=request.user)
    rule.delete()
    return redirect("dashboard:rule_list")


# ---------------- Reply rules (auto-reply) ----------------
@login_required
def reply_rule_list(request):
    rules = ReplyRule.objects.filter(Q(owner=request.user) | Q(owner__isnull=True))
    return render(request, "dashboard/reply_rule_list.html", {"rules": rules})


@login_required
def reply_rule_edit(request, pk=None):
    rule = None
    if pk:
        rule = get_object_or_404(ReplyRule, pk=pk, owner=request.user)
    if request.method == "POST":
        data = request.POST
        values = dict(
            label=(data.get("label") or "").strip(),
            sender_contains=(data.get("sender_contains") or "").strip(),
            trigger_regex=(data.get("trigger_regex") or "").strip(),
            reply_mode=data.get("reply_mode") or "capture",
            capture_group=int(data.get("capture_group") or 1),
            reply_text=(data.get("reply_text") or "").strip(),
            target_mode=data.get("target_mode") or "sender",
            target_number=(data.get("target_number") or "").strip(),
            priority=int(data.get("priority") or 100),
            is_active=bool(data.get("is_active")),
        )
        if values["label"] and values["trigger_regex"]:
            if rule:
                for k, v in values.items():
                    setattr(rule, k, v)
                rule.save()
            else:
                ReplyRule.objects.create(owner=request.user, **values)
            return redirect("dashboard:reply_rule_list")
    return render(request, "dashboard/reply_rule_form.html", {"rule": rule})


@login_required
@require_POST
def reply_rule_delete(request, pk):
    rule = get_object_or_404(ReplyRule, pk=pk, owner=request.user)
    rule.delete()
    return redirect("dashboard:reply_rule_list")


# ---------------- Redeem orders ----------------
# Region-specific Free Fire packages + payment methods (from the live sites).
REDEEM_REGIONS = {
    "dz": {
        "label": "Algeria (shop2game)",
        "url": "https://shop2game.com/",
        "packages": [
            "💎 100", "💎 210", "💎 310", "💎 520", "💎 1,060", "💎 2,180", "💎 5,600",
            "Weekly Subscription", "Monthly Subscription", "Booyah Pass",
        ],
        "payments": [["ooredoo", "Ooredoo"], ["djezzy", "Djezzy"], ["mobilis", "Mobilis"]],
    },
    "sg": {
        "label": "Singapore (garena.sg)",
        "url": "https://shop.garena.sg/?app=100067",
        "packages": [
            "💎 25", "💎 100", "💎 310", "💎 520", "💎 1,060", "💎 2,180", "💎 5,600", "💎 11,500",
            "Weekly Membership", "Monthly Membership", "Weekly Lite",
        ],
        "payments": [
            ["shopeepay", "ShopeePay"], ["garena_shells", "Garena Shells"],
            ["paypal", "PayPal"], ["visa_mc", "Visa / Mastercard"], ["razer_gold", "Razer Gold Wallet"],
        ],
    },
}


@login_required
def redeem_list(request):
    orders = RedeemOrder.objects.filter(owner=request.user)
    status = request.GET.get("status")
    if status in dict(RedeemOrder.STATUS_CHOICES):
        orders = orders.filter(status=status)
    counts = {
        "all": RedeemOrder.objects.filter(owner=request.user).count(),
        "pending": RedeemOrder.objects.filter(owner=request.user, status="pending").count(),
        "confirmed": RedeemOrder.objects.filter(owner=request.user, status="confirmed").count(),
    }
    return render(
        request,
        "dashboard/redeem_list.html",
        {"orders": orders, "counts": counts, "active_status": status or "all"},
    )


@login_required
def redeem_edit(request, pk=None):
    order = None
    if pk:
        order = get_object_or_404(RedeemOrder, pk=pk, owner=request.user)
    if request.method == "POST":
        data = request.POST
        player_id = (data.get("player_id") or "").strip()
        status = data.get("status") or "pending"
        region = data.get("region") if data.get("region") in dict(RedeemOrder.REGION_CHOICES) else "dz"
        payment_method = data.get("payment_method") or ""
        if payment_method not in dict(RedeemOrder.PAYMENT_CHOICES):
            payment_method = ""
        values = dict(
            region=region,
            player_id=player_id,
            player_name=(data.get("player_name") or "").strip(),
            pack=(data.get("pack") or "").strip(),
            amount=(data.get("amount") or "").strip(),
            note=(data.get("note") or "").strip(),
            payment_method=payment_method,
            status=status,
        )
        if player_id:
            if order:
                was_confirmed = order.status == "confirmed"
                for k, v in values.items():
                    setattr(order, k, v)
                if status == "confirmed" and not was_confirmed:
                    order.confirmed_at = timezone.now()
                elif status != "confirmed":
                    order.confirmed_at = None
                order.save()
            else:
                order = RedeemOrder(owner=request.user, **values)
                if status == "confirmed":
                    order.confirmed_at = timezone.now()
                order.save()
            # Remember a confirmed nickname so future look-ups for this ID are
            # instant (and survive the top-up site's bot-protection).
            if player_id and values["player_name"]:
                PlayerLookup.objects.update_or_create(
                    player_id=player_id,
                    defaults={"region": region, "nickname": values["player_name"]},
                )
            return redirect("dashboard:redeem_list")
    return render(
        request,
        "dashboard/redeem_form.html",
        {
            "order": order,
            "regions": REDEEM_REGIONS,
            "region_choices": RedeemOrder.REGION_CHOICES,
            "current_region": order.region if order else "dz",
        },
    )


# Background worker for nickname look-ups. Running off the request thread
# keeps web workers free while a headless browser (seconds) does its thing.
# A small bounded pool reuses the existing process — no Celery, no extra
# worker process to run. Delivery is by polling redeem_lookup_status.
_LOOKUP_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="ff-lookup")


def _run_ff_lookup(player_id, region, timeout=40):
    """Run the best-effort nickname lookup in a subprocess.

    Isolating Playwright in its own process keeps its sync API away from the
    ASGI event loop and contains any browser crash. Returns the parsed JSON.
    """
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "messaging.ff_lookup", player_id, region],
            capture_output=True, text=True, timeout=timeout, cwd=str(settings.BASE_DIR),
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timeout", "detail": "lookup timed out"}
    except Exception as exc:  # pragma: no cover - defensive
        return {"ok": False, "error": "error", "detail": str(exc)}
    for line in reversed((proc.stdout or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                pass
    return {"ok": False, "error": "error", "detail": (proc.stderr or "")[:200]}


def _run_lookup_job(job_id):
    """Background task: resolve a LookupJob and record the outcome.

    Runs in a worker thread, so it opens and closes its own DB connection.
    """
    try:
        job = LookupJob.objects.get(pk=job_id)
    except LookupJob.DoesNotExist:
        return
    try:
        result = _run_ff_lookup(job.player_id, job.region)
        if result.get("ok") and result.get("nickname"):
            PlayerLookup.objects.update_or_create(
                player_id=job.player_id,
                defaults={
                    "region": job.region,
                    "nickname": result["nickname"],
                    "open_id": result.get("open_id", "") or "",
                    "img_url": result.get("img_url", "") or "",
                },
            )
            job.status, job.nickname, job.error = "done", result["nickname"], ""
        else:
            job.status, job.error = "failed", (result.get("error") or "error")[:40]
        job.save(update_fields=["status", "nickname", "error", "updated_at"])
    finally:
        close_old_connections()


def _enqueue_lookup(job):
    """Submit a job to the background pool (patched out in tests)."""
    _LOOKUP_POOL.submit(_run_lookup_job, job.id)


@login_required
@require_POST
def redeem_lookup(request):
    """Start (or reuse) a nickname look-up for a player ID.

    Returns immediately: 'done' straight away on a cache hit, otherwise
    'pending' with a job id — the page then polls redeem_lookup_status. The
    top-up site is bot-protected, so a live attempt often ends 'failed'
    (captcha) and the page just leaves the already-opened site for a human.
    """
    player_id = (request.POST.get("player_id") or "").strip()
    region = request.POST.get("region") or "dz"
    if not player_id.isdigit():
        return JsonResponse(
            {"ok": False, "status": "error", "error": "invalid"}, status=400
        )

    cached = PlayerLookup.objects.filter(player_id=player_id).first()
    if cached and cached.nickname:
        return JsonResponse(
            {"ok": True, "status": "done", "nickname": cached.nickname,
             "img_url": cached.img_url, "source": "cache"}
        )

    # Reuse a recent pending job for this user+id instead of launching another
    # browser on an impatient double-click.
    recent = timezone.now() - timedelta(seconds=60)
    job = LookupJob.objects.filter(
        owner=request.user, player_id=player_id, status="pending", created_at__gte=recent
    ).first()
    if job is None:
        job = LookupJob.objects.create(owner=request.user, player_id=player_id, region=region)
        _enqueue_lookup(job)
    return JsonResponse({"ok": True, "status": "pending", "job_id": job.id})


@login_required
def redeem_lookup_status(request):
    """Poll target: current state of a look-up for this user + player id."""
    player_id = (request.GET.get("player_id") or "").strip()
    job_id = request.GET.get("job_id")
    qs = LookupJob.objects.filter(owner=request.user, player_id=player_id)
    if job_id:
        qs = qs.filter(pk=job_id)
    job = qs.first()
    if job is None:
        cached = PlayerLookup.objects.filter(player_id=player_id).first()
        if cached and cached.nickname:
            return JsonResponse({"ok": True, "status": "done", "nickname": cached.nickname, "source": "cache"})
        return JsonResponse({"ok": False, "status": "unknown"})
    data = {"ok": job.status != "failed", "status": job.status}
    if job.status == "done":
        data["nickname"] = job.nickname
    elif job.status == "failed":
        data["error"] = job.error
    return JsonResponse(data)


@login_required
@require_POST
def redeem_set_status(request, pk):
    order = get_object_or_404(RedeemOrder, pk=pk, owner=request.user)
    status = request.POST.get("status")
    if status in dict(RedeemOrder.STATUS_CHOICES):
        order.status = status
        order.confirmed_at = timezone.now() if status == "confirmed" else None
        order.save(update_fields=["status", "confirmed_at"])
    return redirect("dashboard:redeem_list")


@login_required
@require_POST
def redeem_delete(request, pk):
    order = get_object_or_404(RedeemOrder, pk=pk, owner=request.user)
    order.delete()
    return redirect("dashboard:redeem_list")
