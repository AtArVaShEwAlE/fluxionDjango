"""Group chat (Phase 30). One chat per group. Member-only (not a member = 404). Viewers read, do not post.
Polling like presence: no Channels, works on any host. Messages are plain text; the browser escapes them."""
import json
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from . import push, services
from .models import GroupMessage, GroupReadState

MAX_LEN = 2000
PAGE = 50
NEW_LIMIT = 200
RATE_PER_MIN = 20
KEEP = 2000
POST_ROLES = ('owner', 'admin', 'member')


def _err(message, status=400):
    return JsonResponse({'success': False, 'error': message}, status=status)


def _int(value, default=None):
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _dict(m, mine):
    return {'id': m.id, 'by': m.author.username if m.author_id else 'a former member',
            'mine': m.author_id == mine.user_id,
            'can_delete': m.author_id == mine.user_id or mine.role in ('owner', 'admin'),
            'body': m.body, 'at': m.created_at.isoformat()}


@login_required
@require_GET
def messages_list(request, group_id):
    """No params = latest page. ?after=ID = newer than ID. ?before=ID = older page."""
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    qs = GroupMessage.objects.filter(group_id=group_id).select_related('author')
    after = _int(request.GET.get('after'))
    before = _int(request.GET.get('before'))
    has_more = False
    if after is not None:
        rows = list(qs.filter(id__gt=after).order_by('id')[:NEW_LIMIT])
    else:
        if before:
            qs = qs.filter(id__lt=before)
        rows = list(qs.order_by('-id')[:PAGE + 1])
        has_more = len(rows) > PAGE
        rows = list(reversed(rows[:PAGE]))
    return JsonResponse({'success': True, 'can_post': mine.role in POST_ROLES, 'has_more': has_more,
                         'messages': [_dict(m, mine) for m in rows]})


@login_required
@require_POST
def message_send(request, group_id):
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    if mine.role not in POST_ROLES:
        return _err('Viewers cannot post', 403)
    try:
        data = json.loads(request.body or '{}')
    except ValueError:
        return _err('Invalid JSON')
    text = data.get('body') if isinstance(data, dict) else None
    text = text.strip() if isinstance(text, str) else ''
    if not text:
        return _err('Write something first')
    if len(text) > MAX_LEN:
        return _err(f'At most {MAX_LEN} characters')
    recent = GroupMessage.objects.filter(author=request.user, created_at__gte=timezone.now() - timedelta(minutes=1)).count()
    if recent >= RATE_PER_MIN:
        return _err('Slow down a little. Try again in a minute.', 429)
    m = GroupMessage.objects.create(group=mine.group, author=request.user, body=text)
    if GroupMessage.objects.filter(group_id=group_id).count() > KEEP + 200:   # keep the table small
        old = list(GroupMessage.objects.filter(group_id=group_id).order_by('-id').values_list('id', flat=True)[KEEP:])
        GroupMessage.objects.filter(pk__in=old).delete()
    GroupReadState.objects.update_or_create(group_id=group_id, user=request.user, defaults={'chat_seen_id': m.id})
    push.notify(group_id, 'chat.message', {'id': m.id})   # B3: tell open sockets. They fetch with ?after=
    return JsonResponse({'success': True, 'message': _dict(m, mine)})


@login_required
@require_POST
def message_delete(request, group_id, message_id):
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    m = GroupMessage.objects.filter(pk=message_id, group_id=group_id).first()
    if m is None:
        return _err('Not found', 404)
    if m.author_id != request.user.id and mine.role not in ('owner', 'admin'):
        return _err('You cannot delete that message', 403)
    m.delete()
    push.notify(group_id, 'chat.deleted', {'id': message_id})
    return JsonResponse({'success': True})


@login_required
@require_POST
def chat_seen(request, group_id):
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    latest = GroupMessage.objects.filter(group_id=group_id).order_by('-id').values_list('id', flat=True).first() or 0
    GroupReadState.objects.update_or_create(group_id=group_id, user=request.user, defaults={'chat_seen_id': latest})
    return JsonResponse({'success': True})
