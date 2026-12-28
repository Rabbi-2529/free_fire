"""
Reconstruct real top-up purchases from the carrier SMS flow.

The Ooredoo/shop2game carrier-billing conversation looks like:

  in  (4003): "Pour confirmer l'achat de Free Fire 100 Diamond, repondez ...
               en envoyant FF100 au 4003"          -> Purchase(requested)
  out (4003): "FF100"                               -> Purchase(replied)
  in  (4003): "Votre achat de Free Fire 100 Diamond a ete effectue avec
               succes."                             -> Purchase(success)

None of these SMS carry the Player ID, so a Purchase is a standalone, live
record of what the carrier actually did — not linked to a RedeemOrder.

All functions are best-effort and never raise into the ingest path.
"""
import re
import unicodedata
from datetime import timedelta

from django.utils import timezone

from .models import Purchase
from .realtime import broadcast_purchase

# How long after a confirmation request a success/reply can still belong to it.
MATCH_WINDOW_MINUTES = 180

_PACK_RE = re.compile(
    r"achat\s+de\s+(.+?)(?:\s+a\s+[eé]t[eé]|\s+en\s+envoyant|\s+r[eé]pond|[,\.]|$)",
    re.IGNORECASE,
)
_KEYWORD_RE = re.compile(r"envoyant\s+([A-Za-z0-9]+)", re.IGNORECASE)

_SUCCESS_HINTS = ("succes", "effectue avec succes", "a bien ete", "complete")
_FAILURE_HINTS = ("echou", "echec", "annul", "refus", "insuffisant", "expir")


def _norm(text: str) -> str:
    """Lower-case and strip accents, so 'succès' == 'succes'."""
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def _pack(body: str) -> str:
    m = _PACK_RE.search(body or "")
    return m.group(1).strip() if m else ""


def _keyword(body: str) -> str:
    m = _KEYWORD_RE.search(body or "")
    return m.group(1).strip() if m else ""


def _recent_open(device, within_minutes=MATCH_WINDOW_MINUTES):
    cutoff = timezone.now() - timedelta(minutes=within_minutes)
    qs = Purchase.objects.filter(
        status__in=["requested", "replied"], created_at__gte=cutoff
    )
    if device is not None:
        qs = qs.filter(device=device)
    return qs.order_by("-created_at")


def classify_incoming(body: str) -> str:
    """Return 'success', 'failed', 'requested', or '' for an incoming SMS body."""
    n = _norm(body)
    if "achat" not in n and "freefire" not in n.replace(" ", ""):
        # Not obviously a top-up SMS; only treat clear success/failure otherwise.
        pass
    if any(h in n for h in _SUCCESS_HINTS):
        return "success"
    if any(h in n for h in _FAILURE_HINTS):
        return "failed"
    if "envoyant" in n or ("confirmer" in n and "achat" in n):
        return "requested"
    return ""


def track_incoming(message):
    """Called for every stored incoming Message. Best-effort; never raises."""
    try:
        body = message.body
        kind = classify_incoming(body)
        if not kind:
            return None
        device = message.device
        owner_id = device.owner_id if device else None
        ts = message.received_at

        if kind == "requested":
            p = Purchase.objects.create(
                owner_id=owner_id, device=device,
                pack=_pack(body), keyword=_keyword(body), sender=message.sender,
                status="requested", requested_at=ts,
            )
            broadcast_purchase(p)
            return p

        # success / failed -> complete the most recent open purchase, else record anew
        p = _recent_open(device).first()
        if p is None:
            p = Purchase(owner_id=owner_id, device=device, sender=message.sender)
        p.status = kind
        p.completed_at = ts
        if not p.pack:
            p.pack = _pack(body)
        p.save()
        broadcast_purchase(p)
        return p
    except Exception:
        return None


def track_reply(device, to, text, ts):
    """Called when the app auto-sends a confirmation keyword. Best-effort."""
    try:
        keyword = (text or "").strip()
        if not keyword:
            return None
        p = (
            _recent_open(device)
            .filter(status="requested")
            .filter(keyword__iexact=keyword)
            .first()
        )
        if p is None:
            # No matching request captured — still record that we replied.
            owner_id = device.owner_id if device else None
            p = Purchase(owner_id=owner_id, device=device, sender=to, keyword=keyword)
        p.status = "replied"
        p.replied_at = ts
        if not p.keyword:
            p.keyword = keyword
        p.save()
        broadcast_purchase(p)
        return p
    except Exception:
        return None
