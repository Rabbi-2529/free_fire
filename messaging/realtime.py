"""Push new messages to the owner's live dashboard feed over Channels."""
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


def owner_group(owner_id) -> str:
    return f"owner_{owner_id}"


def broadcast_message(message):
    layer = get_channel_layer()
    if layer is None:
        return
    payload = {
        "id": message.id,
        "direction": message.direction,
        "device": message.device.name,
        "device_id": str(message.device.device_id),
        "sender": message.sender,
        "body": message.body,
        "sim_slot": message.sim_slot,
        "category": message.category,
        "otp": message.parsed_otp,
        "links": message.parsed_links,
        "received_at": message.received_at.isoformat(),
    }
    async_to_sync(layer.group_send)(
        owner_group(message.device.owner_id),
        {"type": "message.new", "data": payload},
    )


def broadcast_purchase(purchase):
    layer = get_channel_layer()
    if layer is None or purchase.owner_id is None:
        return
    payload = {
        "id": purchase.id,
        "pack": purchase.pack,
        "keyword": purchase.keyword,
        "sender": purchase.sender,
        "status": purchase.status,
        "status_label": purchase.get_status_display(),
        "device": purchase.device.name if purchase.device else "",
        "requested_at": purchase.requested_at.isoformat() if purchase.requested_at else None,
        "replied_at": purchase.replied_at.isoformat() if purchase.replied_at else None,
        "completed_at": purchase.completed_at.isoformat() if purchase.completed_at else None,
        "updated_at": purchase.updated_at.isoformat() if purchase.updated_at else None,
    }
    async_to_sync(layer.group_send)(
        owner_group(purchase.owner_id),
        {"type": "purchase.update", "data": payload},
    )


def broadcast_redeem(order):
    """Push a Redeem order status change to the owner's live Redeem page."""
    layer = get_channel_layer()
    if layer is None or order.owner_id is None:
        return
    payload = {
        "id": order.id,
        "player_id": order.player_id,
        "status": order.status,
        "status_label": order.get_status_display(),
        "confirmed_at": order.confirmed_at.isoformat() if order.confirmed_at else None,
    }
    async_to_sync(layer.group_send)(
        owner_group(order.owner_id),
        {"type": "redeem.update", "data": payload},
    )
