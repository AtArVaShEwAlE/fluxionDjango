"""Push events to open group sockets (Phase 33 B3).
The HTTP views stay the source of truth. After a good write they call notify().
A failed push must never break the request: log a warning and move on."""
import logging
from datetime import timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.utils import timezone

logger = logging.getLogger(__name__)


def group_name(group_id):
    return f'group_{int(group_id)}'


def event_message(event, data):
    """The channel-layer message. type 'group.event' calls GroupConsumer.group_event."""
    return {'type': 'group.event', 'event': event, 'data': data or {}}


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


def notify_presence(group_id):
    try:
        notify(group_id, 'presence.changed', {'viewers': viewers(group_id)})
    except Exception:
        logger.warning('Presence push failed: group %s', group_id, exc_info=True)
