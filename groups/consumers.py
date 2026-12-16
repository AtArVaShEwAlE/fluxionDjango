"""Group socket (Phase 33 B3). Push only: the browser sends nothing here.
Roles, limits and checks stay in the HTTP views, so there is no second copy of the rules."""
import logging

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from . import push

logger = logging.getLogger(__name__)


class GroupConsumer(AsyncJsonWebsocketConsumer):
    """One instance per browser tab. Messages out: {"event": str, "data": dict}."""

    async def connect(self):
        user = self.scope.get('user')
        group_id = self.scope['url_route']['kwargs']['group_id']
        if user is None or not user.is_authenticated or not await self.is_member(user, group_id):
            await self.close()          # closed before accept -> HTTP 403 (not a member = same answer)
            return
        self.user = user
        self.group_id = group_id
        self.channel_group = push.group_name(group_id)
        await self.channel_layer.group_add(self.channel_group, self.channel_name)
        await self.accept()
        await self.send_json({'event': 'ready', 'data': {'username': user.username}})

    async def disconnect(self, code):
        if not hasattr(self, 'channel_group'):
            return
        await self.channel_layer.group_discard(self.channel_group, self.channel_name)
        try:
            viewers = await self.drop_presence()
            if viewers is not None:     # tab closed = offline at once, no wait for PRESENCE_TTL
                await self.channel_layer.group_send(
                    self.channel_group, push.event_message('presence.changed', {'viewers': viewers}))
        except Exception:
            logger.warning('Presence cleanup failed: group %s', self.group_id, exc_info=True)

    async def receive_json(self, content, **kwargs):
        return                          # nothing to receive: all writes go through the HTTP views

    async def group_event(self, message):
        await self.send_json({'event': message['event'], 'data': message['data']})

    async def group_kick(self, message):
        """Removed, left or group deleted. Code 4403 tells live_socket.js not to retry."""
        target = message.get('user_id')
        if target is None or target == self.user.id:
            await self.close(code=4403)

    @database_sync_to_async
    def is_member(self, user, group_id):
        from . import services
        return services.get_membership(user, group_id) is not None

    @database_sync_to_async
    def drop_presence(self):
        """Delete this user's presence row. Returns the new viewers list, or None if there was no row."""
        from .models import GroupPresence
        count, _ = GroupPresence.objects.filter(group_id=self.group_id, user=self.user).delete()
        return push.viewers(self.group_id) if count else None


class UserConsumer(AsyncJsonWebsocketConsumer):
    """One per open tab, on every page. Only 'unread.changed' goes out. The browser sends nothing."""

    async def connect(self):
        user = self.scope.get('user')
        if user is None or not user.is_authenticated:
            await self.close()
            return
        self.user_group = push.user_group_name(user.id)
        await self.channel_layer.group_add(self.user_group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        if hasattr(self, 'user_group'):
            await self.channel_layer.group_discard(self.user_group, self.channel_name)

    async def receive_json(self, content, **kwargs):
        return

    async def user_event(self, message):
        await self.send_json({'event': message['event'], 'data': message['data']})
