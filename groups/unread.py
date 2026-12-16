"""Unread badges and @mentions (Phase 29F). Counts are per member: your own actions never count, and
nothing from before you joined counts. All endpoints are member-only (not a member = 404)."""
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from . import services
from .models import (ChartComment, ChartReadState, ChartShare, CommentMention, GroupActivity, GroupMessage,
                     GroupReadState, Membership)

def _err(message, status=400):
    return JsonResponse({'success': False, 'error': message}, status=status)


def counts(user, mine):
    """{'activity': n, 'chat': n, 'charts': {chart_id: {'comments': n, 'mentions': n}}}."""
    gid = mine.group_id
    state = GroupReadState.objects.filter(group_id=gid, user=user).first()
    seen = state.activity_seen_id if state else 0
    activity = (GroupActivity.objects.filter(group_id=gid, id__gt=seen, created_at__gte=mine.joined_at)
                .exclude(actor=user).count())
    chat_seen = state.chat_seen_id if state else 0
    chat = (GroupMessage.objects.filter(group_id=gid, id__gt=chat_seen, created_at__gte=mine.joined_at)
            .exclude(author=user).count())
    shared = set(ChartShare.objects.filter(group_id=gid).values_list('chart_id', flat=True))
    seen_by_chart = dict(ChartReadState.objects.filter(group_id=gid, user=user).values_list('chart_id', 'seen_comment_id'))
    charts = {}
    rows = (ChartComment.objects.filter(group_id=gid, created_at__gte=mine.joined_at)
            .exclude(author=user).values_list('chart_id', 'id'))
    for chart_id, comment_id in rows:
        if chart_id in shared and comment_id > seen_by_chart.get(chart_id, 0):
            charts.setdefault(chart_id, {'comments': 0, 'mentions': 0})['comments'] += 1
    for chart_id in (CommentMention.objects.filter(user=user, read=False, comment__group_id=gid)
                     .values_list('comment__chart_id', flat=True)):
        if chart_id in shared:
            charts.setdefault(chart_id, {'comments': 0, 'mentions': 0})['mentions'] += 1
    return {'activity': activity, 'chat': chat, 'charts': charts}


def totals(user, memberships):
    """{group_id: unread count} for the groups list page."""
    out = {}
    for m in memberships:
        c = counts(user, m)
        out[m.group_id] = c['activity'] + c['chat'] + sum(v['comments'] for v in c['charts'].values())
    return out


@login_required
@require_GET
def group_unread(request, group_id):
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    c = counts(request.user, mine)
    return JsonResponse({'success': True, 'activity': c['activity'], 'chat': c['chat'],
                         'charts': {str(k): v for k, v in c['charts'].items()},
                         'mentions': sum(v['mentions'] for v in c['charts'].values())})


@login_required
@require_POST
def activity_seen(request, group_id):
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    latest = GroupActivity.objects.filter(group_id=group_id).order_by('-id').values_list('id', flat=True).first() or 0
    GroupReadState.objects.update_or_create(group_id=group_id, user=request.user, defaults={'activity_seen_id': latest})
    return JsonResponse({'success': True})


@login_required
@require_POST
def chart_seen(request, group_id, chart_id):
    mine = services.get_membership(request.user, group_id)
    if mine is None or not ChartShare.objects.filter(group_id=group_id, chart_id=chart_id).exists():
        return _err('Not found', 404)
    latest = (ChartComment.objects.filter(group_id=group_id, chart_id=chart_id).order_by('-id')
              .values_list('id', flat=True).first() or 0)
    ChartReadState.objects.update_or_create(group_id=group_id, user=request.user, chart_id=chart_id,
                                            defaults={'seen_comment_id': latest})
    CommentMention.objects.filter(user=request.user, comment__group_id=group_id, comment__chart_id=chart_id).update(read=True)
    return JsonResponse({'success': True})

@login_required
@require_GET
def groups_unread_total(request):
    """Unread count over all my groups, for the navbar badge."""
    memberships = list(Membership.objects.filter(user=request.user).select_related('group'))
    by_group = totals(request.user, memberships)   # B3: the Groups list page uses the per-group numbers
    return JsonResponse({'success': True, 'total': sum(by_group.values()),
                         'by_group': {str(k): v for k, v in by_group.items()}})