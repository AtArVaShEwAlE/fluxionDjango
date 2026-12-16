"""Push events to open sockets (Phase 33 B3).
The HTTP views stay the source of truth. After a good write they call notify().
A failed push must never break the request: log a warning and move on.

Two kinds of socket:
- group socket  (ws/group/<id>/): one page of one group. Gets every group event.
- user socket   (ws/user/): one per open tab, any page. Gets 'unread.changed' for the navbar and the Groups list."""
import logging
from datetime import timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone

logger = logging.getLogger(__name__)

UNREAD_EVENTS = ('activity.new', 'chat.message')   # events that change somebody's unread count


def group_name(group_id):
    return f'group_{int(group_id)}'


def user_group_name(user_id):
    return f'user_{int(user_id)}'


def event_message(event, data):
    """The channel-layer message. type 'group.event' calls GroupConsumer.group_event."""
    return {'type': 'group.event', 'event': event, 'data': data or {}}


def user_event_message(event, data):
    return {'type': 'user.event', 'event': event, 'data': data or {}}


def kick_message(user_id=None):
    """user_id None = everybody in the group."""
    return {'type': 'group.kick', 'user_id': user_id}


def viewers(group_id):
    """Who is online now: [{username, chart_id}]. No 'you' flag: one message goes to everyone."""
    from .discuss import PRESENCE_TTL
    from .models import GroupPresence
    cutoff = timezone.now() - timedelta(seconds=PRESENCE_TTL)
    rows = (GroupPresence.objects.filter(group_id=group_id, last_seen__gte=cutoff)
            .select_related('user').order_by('user__username'))
    return [{'username': r.user.username, 'chart_id': r.chart_id} for r in rows]


def notify(group_id, event, data=None):
    try:
        layer = get_channel_layer()
        if layer is None:
            return
        async_to_sync(layer.group_send)(group_name(group_id), event_message(event, data))
    except Exception:
        logger.warning('Push failed: group %s, event %s', group_id, event, exc_info=True)
    if event in UNREAD_EVENTS:
        _notify_members(group_id)


def _notify_members(group_id):
    """Tell every member's user sockets that their unread numbers may have changed."""
    try:
        layer = get_channel_layer()
        if layer is None:
            return
        from .models import Membership
        ids = list(Membership.objects.filter(group_id=group_id).values_list('user_id', flat=True))
        if not ids:
            return
        message = user_event_message('unread.changed', {'group_id': int(group_id)})

        async def send_all():
            for user_id in ids:
                await layer.group_send(user_group_name(user_id), message)
        async_to_sync(send_all)()
    except Exception:
        logger.warning('Unread push failed: group %s', group_id, exc_info=True)


def notify_presence(group_id):
    try:
        notify(group_id, 'presence.changed', {'viewers': viewers(group_id)})
    except Exception:
        logger.warning('Presence push failed: group %s', group_id, exc_info=True)


def kick(group_id, user_id=None):
    """Close the group sockets of one user (or of everybody) after a removal, leave or delete."""
    try:
        layer = get_channel_layer()
        if layer is None:
            return
        async_to_sync(layer.group_send)(group_name(group_id), kick_message(user_id))
    except Exception:
        logger.warning('Kick failed: group %s, user %s', group_id, user_id, exc_info=True)
