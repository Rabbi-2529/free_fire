import json

from channels.generic.websocket import AsyncWebsocketConsumer

from messaging.realtime import owner_group


class FeedConsumer(AsyncWebsocketConsumer):
    """Live feed of new messages for the logged-in owner."""

    async def connect(self):
        user = self.scope.get("user")
        if user is None or not user.is_authenticated:
            await self.close()
            return
        self.group = owner_group(user.id)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if hasattr(self, "group"):
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def message_new(self, event):
        await self.send(text_data=json.dumps({"type": "message", "data": event["data"]}))

    async def purchase_update(self, event):
        await self.send(text_data=json.dumps({"type": "purchase", "data": event["data"]}))

    async def redeem_update(self, event):
        await self.send(text_data=json.dumps({"type": "redeem", "data": event["data"]}))
