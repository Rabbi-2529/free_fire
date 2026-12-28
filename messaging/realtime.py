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
