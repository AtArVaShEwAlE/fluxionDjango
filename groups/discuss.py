"""Comments, activity feed and presence for groups (Phase 29D).

Everything is scoped by membership (not a member = 404). Comments need the chart to be shared to THAT group.
Viewers read but do not post. Presence is a heartbeat table, not Channels: it works on any host and any number
of processes; polling every few seconds is cheap at group size.
"""
import json
import re
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from . import notify
from . import activity, push, services
from .models import ChartComment, ChartShare, CommentMention, GroupActivity, GroupPresence, Membership

MAX_COMMENT = 2000
PAGE = 100
FEED_PAGE = 30
RATE_PER_MIN = 10
PRESENCE_TTL = 45   # seconds without a heartbeat = offline
POST_ROLES = ('owner', 'admin', 'member')


def _err(message, status=400):
    return JsonResponse({'success': False, 'error': message}, status=status)


def _body(request):
    try:
        data = json.loads(request.body or '{}')
    except ValueError:
        return None, _err('Invalid JSON')
    if not isinstance(data, dict):
        return None, _err('Invalid JSON')
    return data, None


def _int(value, default=None):
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _shared(request, group_id, chart_id):
    """(membership, share) or (None, None): not a member / chart not shared here = same answer."""
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return None, None
    share = ChartShare.objects.select_related('chart').filter(group_id=group_id, chart_id=chart_id).first()
    return (mine, share) if share else (None, None)


def _comment_dict(c, mine):
    can_delete = c.author_id == mine.user_id or mine.role in ('owner', 'admin')
    return {'id': c.id, 'by': c.author.username if c.author_id else 'a former member', 'mine': c.author_id == mine.user_id,
            'can_delete': can_delete, 'can_edit': c.author_id == mine.user_id and mine.role in POST_ROLES,
            'body': c.body, 'at': c.created_at.isoformat(),
            'edited_at': c.edited_at.isoformat() if c.edited_at else None}


@login_required
@require_GET
def comments_list(request, group_id, chart_id):
    mine, share = _shared(request, group_id, chart_id)
    if share is None:
        return _err('Not found', 404)
    after = _int(request.GET.get('after'), 0) or 0
    rows = ChartComment.objects.filter(group_id=group_id, chart_id=chart_id, id__gt=after).select_related('author')[:PAGE]
    return JsonResponse({'success': True, 'can_post': mine.role in POST_ROLES,
                         'comments': [_comment_dict(c, mine) for c in rows]})


@login_required
@require_POST
def comment_add(request, group_id, chart_id):
    mine, share = _shared(request, group_id, chart_id)
    if share is None:
        return _err('Not found', 404)
    if mine.role not in POST_ROLES:
        return _err('Viewers cannot comment', 403)
    data, error = _body(request)
    if error:
        return error
    text = data.get('body')
    text = text.strip() if isinstance(text, str) else ''
    if not text:
        return _err('Write something first')
    if len(text) > MAX_COMMENT:
        return _err(f'At most {MAX_COMMENT} characters')
    recent = ChartComment.objects.filter(author=request.user, created_at__gte=timezone.now() - timedelta(minutes=1)).count()
    if recent >= RATE_PER_MIN:
        return _err('Slow down a little. Try again in a minute.', 429)
    c = ChartComment.objects.create(chart=share.chart, group=mine.group, author=request.user, body=text)
    activity.log(mine.group, request.user, 'comment_added', share.chart.title)
    notify.mentioned(request, c, notify.mention_ids(mine.group, request.user, text))   # B4: all are new on a new comment
    push.notify(group_id, 'comment.added', {'chart_id': share.chart_id, 'id': c.id})   # B3: open chart pages fetch it
    names = {n.rstrip('.') for n in re.findall(r'(?<![\w@])@([\w.@+-]{1,150})', text)}
    if names:   # @username of another member of this group = an unread mention for them
        hit = (Membership.objects.filter(group=mine.group, user__username__in=list(names)[:10])
               .exclude(user=request.user).values_list('user_id', flat=True))
        CommentMention.objects.bulk_create([CommentMention(comment=c, user_id=u) for u in hit], ignore_conflicts=True)
    return JsonResponse({'success': True, 'comment': _comment_dict(c, mine)})

@login_required
@require_POST
def comment_edit(request, group_id, comment_id):
    """Only the author edits, and only while still allowed to post. Admins can delete but not rewrite."""
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    c = ChartComment.objects.select_related('author').filter(pk=comment_id, group_id=group_id).first()
    if c is None:
        return _err('Not found', 404)
    if c.author_id != request.user.id:
        return _err('Only the author can edit a comment', 403)
    if mine.role not in POST_ROLES:
        return _err('Viewers cannot comment', 403)
    data, error = _body(request)
    if error:
        return error
    text = data.get('body')
    text = text.strip() if isinstance(text, str) else ''
    if not text:
        return _err('Write something first')
    if len(text) > MAX_COMMENT:
        return _err(f'At most {MAX_COMMENT} characters')
    if text != c.body:
        c.body = text
        c.edited_at = timezone.now()
        c.save(update_fields=['body', 'edited_at'])
        push.notify(group_id, 'comment.edited', {'chart_id': c.chart_id, 'id': c.id})   # B3
        old_ids = set(CommentMention.objects.filter(comment=c).values_list('user_id', flat=True))   # B4: mail only NEW mentions
        notify.mentioned(request, c, [u for u in notify.mention_ids(mine.group, request.user, text) if u not in old_ids])
        names = {n.rstrip('.') for n in re.findall(r'(?<![\w@])@([\w.@+-]{1,150})', text)}
        if names:   # a NEW @username gets a mention. Names already mentioned are ignored (unique pair), so no repeat ping
            hit = (Membership.objects.filter(group=mine.group, user__username__in=list(names)[:10])
                   .exclude(user=request.user).values_list('user_id', flat=True))
            CommentMention.objects.bulk_create([CommentMention(comment=c, user_id=u) for u in hit], ignore_conflicts=True)
    return JsonResponse({'success': True, 'comment': _comment_dict(c, mine)})


@login_required
@require_POST
def comment_delete(request, group_id, comment_id):
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    c = ChartComment.objects.filter(pk=comment_id, group_id=group_id).first()
    if c is None:
        return _err('Not found', 404)
    if c.author_id != request.user.id and mine.role not in ('owner', 'admin'):
        return _err('You cannot delete that comment', 403)
    chart_id = c.chart_id
    c.delete()
    push.notify(group_id, 'comment.deleted', {'chart_id': chart_id, 'id': comment_id})   # B3
    return JsonResponse({'success': True})


@login_required
@require_GET
def activity_list(request, group_id):
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    qs = GroupActivity.objects.filter(group_id=group_id).select_related('actor')
    before = _int(request.GET.get('before'))
    if before:
        qs = qs.filter(id__lt=before)
    rows = list(qs[:FEED_PAGE + 1])
    return JsonResponse({'success': True, 'items': [activity.render(r) for r in rows[:FEED_PAGE]],
                         'has_more': len(rows) > FEED_PAGE})


@login_required
@require_POST
def presence(request, group_id):
    """Heartbeat + who is online, in one call. Body: {chart_id?: number, leave?: true}."""
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    data, error = _body(request)
    if error:
        return error
    old = GroupPresence.objects.filter(group_id=group_id, user=request.user).first()
    was_on = old is not None and old.last_seen >= timezone.now() - timedelta(seconds=PRESENCE_TTL)
    changed = False   # B3: push only when who-is-where changes, not on every heartbeat
    if data.get('leave') is True:
        GroupPresence.objects.filter(group_id=group_id, user=request.user).delete()
        changed = old is not None
    else:
        chart_id = _int(data.get('chart_id'))
        if chart_id is not None and not ChartShare.objects.filter(group_id=group_id, chart_id=chart_id).exists():
            chart_id = None   # only charts shared to this group are a place to be
        GroupPresence.objects.update_or_create(group_id=group_id, user=request.user,
                                               defaults={'chart_id': chart_id, 'last_seen': timezone.now()})
        changed = (not was_on) or old.chart_id != chart_id
    if changed:
        push.notify_presence(group_id)
    cutoff = timezone.now() - timedelta(seconds=PRESENCE_TTL)
    rows = GroupPresence.objects.filter(group_id=group_id, last_seen__gte=cutoff).select_related('user').order_by('user__username')
    return JsonResponse({'success': True, 'viewers': [
        {'username': r.user.username, 'you': r.user_id == request.user.id, 'chart_id': r.chart_id} for r in rows]})
