"""Live boards shared to groups (Phase 31D). View only: members watch the board run, nobody but the
owner can change it. Non-member = 404 (same answer as missing)."""
import json

from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from streaming.models import LiveCanvas

from . import activity, notify, services
from .models import GroupLiveBoard, Membership

SHARE_ROLES = ('owner', 'admin', 'member')     # viewers cannot share
MANAGE_ROLES = ('owner', 'admin')              # may remove anybody's live board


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


def _int(value):
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _mine(request, canvas_id):
    return LiveCanvas.objects.filter(pk=canvas_id, owner=request.user).first()


def drop_shares(group_id, user_id):
    """Member left or was removed: the live boards they shared leave the group too."""
    GroupLiveBoard.objects.filter(group_id=group_id, created_by_id=user_id).delete()


def group_list(group, user, role):
    """Rows for the 'Live boards' tab of the group page."""
    rows = []
    for item in (GroupLiveBoard.objects.filter(group=group)
                 .select_related('canvas', 'created_by').prefetch_related('canvas__panels')):
        rows.append({
            'id': item.id,
            'title': item.canvas.title,
            'count': len(item.canvas.panels.all()),
            'by': item.created_by.username if item.created_by_id else 'a former member',
            'can_remove': item.created_by_id == user.id or role in MANAGE_ROLES,
        })
    return rows


# ---------- owner side: share my saved live board ----------

@login_required
@require_GET
def live_board_group_options(request, canvas_id):
    canvas = _mine(request, canvas_id)
    if canvas is None:
        return _err('Not found', 404)
    current = set(GroupLiveBoard.objects.filter(canvas=canvas).values_list('group_id', flat=True))
    groups = [{'id': m.group_id, 'name': m.group.name, 'role': m.role,
               'can_share': m.role in SHARE_ROLES, 'shared': m.group_id in current}
              for m in Membership.objects.filter(user=request.user).select_related('group').order_by('group__name')]
    return JsonResponse({'success': True, 'groups': groups})


@login_required
@require_POST
def share_live_board_group(request, canvas_id):
    canvas = _mine(request, canvas_id)
    if canvas is None:
        return _err('Not found', 404)
    data, error = _body(request)
    if error:
        return error
    group_id = _int(data.get('group_id'))
    if group_id is None:
        return _err('Pick a group')
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    if mine.role not in SHARE_ROLES:
        return _err('Viewers cannot share', 403)
    try:
        row, created = GroupLiveBoard.objects.get_or_create(
            group=mine.group, canvas=canvas, defaults={'created_by': request.user})
    except IntegrityError:
        created = False
    if created:
        activity.log(mine.group, request.user, 'live_shared', canvas.title)
        notify.item_shared(request, 'live', row)   # B4: mail the other members, only when new
    return JsonResponse({'success': True, 'created': created})


@login_required
@require_POST
def unshare_live_board_group(request, canvas_id):
    canvas = _mine(request, canvas_id)
    if canvas is None:
        return _err('Not found', 404)
    data, error = _body(request)
    if error:
        return error
    group_id = _int(data.get('group_id'))
    deleted, _ = GroupLiveBoard.objects.filter(group_id=group_id, canvas=canvas).delete()
    if not deleted:
        return _err('Not found', 404)
    activity.log(group_id, request.user, 'live_unshared', canvas.title)
    return JsonResponse({'success': True})


# ---------- group side ----------

def _item(request, group_id, item_id):
    """(membership, item) or (None, None): not a member, wrong group or missing all look the same."""
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return None, None
    item = (GroupLiveBoard.objects.select_related('canvas', 'created_by')
            .filter(pk=item_id, group_id=group_id).first())
    return (mine, item) if item is not None else (None, None)


@login_required
@require_POST
def live_remove(request, group_id, item_id):
    mine, item = _item(request, group_id, item_id)
    if item is None:
        return _err('Not found', 404)
    if item.created_by_id != request.user.id and mine.role not in MANAGE_ROLES:
        return _err('You cannot remove that', 403)
    title = item.canvas.title
    item.delete()
    activity.log(group_id, request.user, 'live_removed', title)
    return JsonResponse({'success': True})


@login_required
@require_GET
def group_live_board(request, group_id, item_id):
    mine, item = _item(request, group_id, item_id)
    if item is None:
        raise Http404
    panels = list(item.canvas.panels.select_related('source'))
    board = {
        'group_id': group_id,
        'item_id': item.id,
        'title': item.canvas.title,
        'by': item.created_by.username if item.created_by_id else 'a former member',
        # only what the page needs: never the source URL or dataset
        'sources': {str(p.source_id): p.source.name for p in panels},
        'panels': [{'source_id': p.source_id, 'field': p.field, 'chart_type': p.chart_type, 'scheme': p.scheme,
                    'title': p.title, 'max_points': p.max_points, 'options': p.options, 'x': p.grid_x, 'y': p.grid_y,
                    'w': p.grid_w, 'h': p.grid_h} for p in panels],
    }
    return render(request, 'group_live_board.html', {'group': mine.group, 'item': item, 'board_json': board,
                                                       'by': board['by']})
