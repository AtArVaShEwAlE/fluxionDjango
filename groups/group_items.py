"""Reports and boards in groups (Phase 29E).

Two sources per item: SHARED (an owner shares a report/board of their own, view only) and
MADE (group owner or admin builds one from charts that members shared to THIS group).
Everyone in the group can open, download and copy the group link. Non-member = 404.
"""
import json
import logging

from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from charts.board_models import BOARD_MAX_ITEMS
from charts.dashboards import clean_items, clean_refresh, clean_title
from charts.models import Chart, Report
from charts.board_models import Dashboard
from charts.slicers import board_slicer_options
from charts.views import _filters_from_request, _run_chart

from . import activity, notify, services
from .models import ChartShare, GroupBoard, GroupReport, Membership

logger = logging.getLogger(__name__)

SHARE_ROLES = ('owner', 'admin', 'member')   # viewers cannot share
BUILD_ROLES = ('owner', 'admin')             # who may make a report / board inside the group
MODELS = {'report': GroupReport, 'board': GroupBoard}
SOURCES = {'report': Report, 'board': Dashboard}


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


def _src(item, kind):
    return item.report if kind == 'report' else item.board


def item_title(item, kind):
    src = _src(item, kind)
    return src.title if src is not None else (item.title or 'Untitled')


def resolve(item, kind):
    """[(chart, size, shared_by_name)] in saved order. Only charts still allowed:
    shared item  -> the source owner's own charts that still exist;
    made item    -> charts that are STILL shared to this group (an unshared chart drops out)."""
    src = _src(item, kind)
    if kind == 'report':
        raw = src.chart_ids if src is not None else item.chart_ids
        entries = [(_int(i), 'm') for i in (raw or [])]
    else:
        raw = src.items if src is not None else item.items
        entries = [(_int(e.get('chart_id')), e.get('size', 'm')) for e in (raw or []) if isinstance(e, dict)]
    ids = [i for i, _ in entries if i is not None]
    if src is not None:
        found = {c.id: (c, None) for c in Chart.objects.filter(owner_id=src.owner_id, id__in=ids)}
    else:
        found = {s.chart_id: (s.chart, s.shared_by.username)
                 for s in ChartShare.objects.filter(group_id=item.group_id, chart_id__in=ids)
                 .select_related('chart', 'shared_by')}
    return [(found[i][0], size, found[i][1]) for i, size in entries if i in found]


def drop_shares(group_id, user_id):
    """User left or was removed: their shared reports and boards leave the group too.
    Items made in the group stay (they belong to the group)."""
    GroupReport.objects.filter(group_id=group_id, created_by_id=user_id, report__isnull=False).delete()
    GroupBoard.objects.filter(group_id=group_id, created_by_id=user_id, board__isnull=False).delete()
    from . import live_boards
    live_boards.drop_shares(group_id, user_id)


def can_manage(item, role, user):
    return item.created_by_id == user.id or role in BUILD_ROLES


def group_list(group, kind, user, role):
    """Rows for the group page cards."""
    rel = 'report' if kind == 'report' else 'board'
    out = []
    for it in MODELS[kind].objects.filter(group=group).select_related(rel, 'created_by'):
        shared = _src(it, kind) is not None
        out.append({
            'id': it.id, 'kind': kind, 'title': item_title(it, kind),
            'source': 'shared' if shared else 'made',
            'by': it.created_by.username if it.created_by_id else 'a former member',
            'count': len(resolve(it, kind)),
            'can_remove': can_manage(it, role, user),
            'can_edit': (not shared) and can_manage(it, role, user),
            'public': bool(it.public_token),
            'can_public': (it.created_by_id == user.id) if shared else role in BUILD_ROLES,
        })
    return out


def _get(request, group_id, kind, pk):
    """(membership, item) or (None, None): not a member, wrong group, or missing = same answer."""
    if kind not in MODELS:
        return None, None
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return None, None
    rel = 'report' if kind == 'report' else 'board'
    item = MODELS[kind].objects.select_related(rel, 'created_by').filter(pk=pk, group_id=group_id).first()
    if item is None:
        return None, None
    return mine, item


# ---------- owner side: share my report / board to a group ----------

def _mine(request, kind, pk):
    if kind not in SOURCES:
        return None
    return SOURCES[kind].objects.filter(pk=pk, owner=request.user).first()


@login_required
@require_GET
def item_group_options(request, kind, pk):
    obj = _mine(request, kind, pk)
    if obj is None:
        return _err('Not found', 404)
    field = 'report' if kind == 'report' else 'board'
    current = set(MODELS[kind].objects.filter(**{field: obj}).values_list('group_id', flat=True))
    groups = [{'id': m.group_id, 'name': m.group.name, 'role': m.role,
               'can_share': m.role in SHARE_ROLES, 'shared': m.group_id in current}
              for m in Membership.objects.filter(user=request.user).select_related('group').order_by('group__name')]
    return JsonResponse({'success': True, 'groups': groups})


@login_required
@require_POST
def share_item_group(request, kind, pk):
    obj = _mine(request, kind, pk)
    if obj is None:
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
    field = 'report' if kind == 'report' else 'board'
    try:
        row, created = MODELS[kind].objects.get_or_create(
            group=mine.group, **{field: obj}, defaults={'created_by': request.user})
    except IntegrityError:
        created = False
    if created:
        activity.log(mine.group, request.user, f'{kind}_shared', obj.title)
        notify.item_shared(request, kind, row)   # B4: mail the other members, only when new
    return JsonResponse({'success': True, 'created': created})


@login_required
@require_POST
def unshare_item_group(request, kind, pk):
    obj = _mine(request, kind, pk)
    if obj is None:
        return _err('Not found', 404)
    data, error = _body(request)
    if error:
        return error
    field = 'report' if kind == 'report' else 'board'
    deleted, _ = MODELS[kind].objects.filter(group_id=_int(data.get('group_id')), **{field: obj}).delete()
    if not deleted:
        return _err('Not found', 404)
    return JsonResponse({'success': True})


@login_required
@require_POST
def item_remove(request, group_id, kind, pk):
    """Stop a share, or delete an item made in the group. Creator, group owner or admin."""
    mine, item = _get(request, group_id, kind, pk)
    if item is None:
        return _err('Not found', 404)
    if not can_manage(item, mine.role, request.user):
        return _err('You cannot remove that', 403)
    activity.log(group_id, request.user, 'item_removed', item_title(item, kind), kind)
    item.delete()
    return JsonResponse({'success': True})


# ---------- build inside the group (owner / admin) ----------

def _pickable(group_id):
    return [{'id': s.chart_id, 'title': s.chart.title, 'type': s.chart.chart_type, 'by': s.shared_by.username}
            for s in ChartShare.objects.filter(group_id=group_id).select_related('chart', 'shared_by')
            .order_by('chart__title')]


@login_required
def group_build(request, group_id, kind, pk=None):
    if kind not in MODELS:
        raise Http404
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        raise Http404
    start = {'id': None, 'title': '', 'chart_ids': [], 'items': [], 'refresh_seconds': 0}
    if pk is None:
        if mine.role not in BUILD_ROLES:
            raise Http404
    else:
        _, item = _get(request, group_id, kind, pk)
        if item is None or _src(item, kind) is not None or not can_manage(item, mine.role, request.user):
            raise Http404
        keep = {c.id for c, _, _ in resolve(item, kind)}   # drop charts no longer shared, so Save never fails on them
        start = {'id': item.id, 'title': item.title,
                 'chart_ids': [i for i in (getattr(item, 'chart_ids', []) or []) if i in keep],
                 'items': [e for e in (getattr(item, 'items', []) or []) if e.get('chart_id') in keep],
                 'refresh_seconds': getattr(item, 'refresh_seconds', 0)}
    return render(request, 'group_build.html', {
        'group': mine.group, 'kind': kind,
        'build_json': {'group_id': group_id, 'kind': kind, 'start': start, 'charts': _pickable(group_id),
                       'save_url': reverse('group_item_save', args=[group_id, kind]),
                       'back_url': reverse('group_detail', args=[group_id])},
    })


@login_required
@require_POST
def item_save(request, group_id, kind):
    if kind not in MODELS:
        return _err('Not found', 404)
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    data, error = _body(request)
    if error:
        return error
    item_id = _int(data.get('id')) if data.get('id') is not None else None
    item = None
    if item_id is not None:
        _, item = _get(request, group_id, kind, item_id)
        if item is None:
            return _err('Not found', 404)
        if _src(item, kind) is not None:
            return _err('A shared item cannot be edited here', 403)
        if not can_manage(item, mine.role, request.user):
            return _err('You cannot edit that', 403)
    elif mine.role not in BUILD_ROLES:
        return _err('Only the group owner or an admin can make one', 403)

    allowed = set(ChartShare.objects.filter(group_id=group_id).values_list('chart_id', flat=True))
    title = clean_title(data.get('title'), default='Untitled Report' if kind == 'report' else 'Untitled Board')
    if kind == 'report':
        raw = data.get('chart_ids')
        if not isinstance(raw, list) or not raw:
            return _err('Select at least one chart')
        if len(raw) > BOARD_MAX_ITEMS:
            return _err(f'At most {BOARD_MAX_ITEMS} charts')
        ids, seen = [], set()
        for v in raw:
            i = _int(v)
            if i is None:
                return _err('Invalid chart ids')
            if i not in allowed:
                return _err('Only charts shared to this group can be used', 403)
            if i not in seen:
                ids.append(i)
                seen.add(i)
        fields = {'title': title, 'chart_ids': ids}
    else:
        items, problem = clean_items(data.get('items'), allowed)
        if problem:
            return _err(problem[0], problem[1])
        fields = {'title': title, 'items': items, 'refresh_seconds': clean_refresh(data.get('refresh_seconds'))}
    if item is None:
        item = MODELS[kind].objects.create(group_id=group_id, created_by=request.user, **fields)
        activity.log(group_id, request.user, f'{kind}_made', fields['title'])
    else:
        for k, v in fields.items():
            setattr(item, k, v)
        item.save()
    return JsonResponse({'success': True, 'id': item.id, 'url': reverse('group_detail', args=[group_id])})


# ---------- member side: open, data ----------

@login_required
def group_report(request, group_id, item_id):
    mine, item = _get(request, group_id, 'report', item_id)
    if item is None:
        raise Http404
    rows = resolve(item, 'report')
    payload = {
        'title': item_title(item, 'report'), 'chart_count': len(rows),
        'charts': [{'id': c.id, 'title': c.title, 'chart_type': c.chart_type, 'config': c.config, 'by': by,
                    'data_url': reverse('group_report_data', args=[group_id, item.id, c.id])}
                   for c, _, by in rows],
    }
    return render(request, 'group_report.html', {
        'group': mine.group, 'item': item, 'report': payload,
        'can_manage': can_manage(item, mine.role, request.user),
        'can_edit': _src(item, 'report') is None and can_manage(item, mine.role, request.user),
        'source': 'shared' if item.report_id else 'made',
        'by': item.created_by.username if item.created_by_id else 'a former member'})


def _slicer_board(item):
    """The source Dashboard when members may use its filters (owner turned slicers_public on), else None."""
    b = item.board
    if b is not None and b.slicers_public and (b.slicers or []):
        return b
    return None


@login_required
def group_board(request, group_id, item_id):
    mine, item = _get(request, group_id, 'board', item_id)
    if item is None:
        raise Http404
    rows = resolve(item, 'board')
    sb = _slicer_board(item)
    src = item.board
    payload = {
        'id': item.id, 'title': item_title(item, 'board'),
        'refresh_seconds': src.refresh_seconds if src is not None else item.refresh_seconds,
        'tiles': [{'chart_id': c.id, 'size': size, 'title': c.title, 'chart_type': c.chart_type,
                   'config': c.config, 'data_url': reverse('group_board_data', args=[group_id, item.id, c.id])}
                  for c, size, _ in rows],
        'slicers': (sb.slicers or []) if sb else [],
        'slicer_url': reverse('group_board_slicers', args=[group_id, item.id]) if sb else '',
    }
    return render(request, 'group_board.html', {
        'group': mine.group, 'item': item, 'board_json': payload,
        'can_manage': can_manage(item, mine.role, request.user),
        'can_edit': src is None and can_manage(item, mine.role, request.user),
        'source': 'shared' if item.board_id else 'made',
        'by': item.created_by.username if item.created_by_id else 'a former member'})


def _chart_of(item, kind, chart_id):
    for c, _, _ in resolve(item, kind):
        if c.id == chart_id:
            return c
    return None


@login_required
@require_GET
def group_report_data(request, group_id, item_id, chart_id):
    mine, item = _get(request, group_id, 'report', item_id)
    chart = _chart_of(item, 'report', chart_id) if item is not None else None
    if chart is None:
        return _err('Not found', 404)
    return _run_chart(chart)   # saved query only, never the visitor's


@login_required
@require_GET
def group_board_data(request, group_id, item_id, chart_id):
    mine, item = _get(request, group_id, 'board', item_id)
    chart = _chart_of(item, 'board', chart_id) if item is not None else None
    if chart is None:
        return _err('Not found', 404)
    sb = _slicer_board(item)
    filters = _filters_from_request(request, set(sb.slicers or [])) if sb else []
    return _run_chart(chart, filters)


@login_required
@require_GET
def group_board_slicers(request, group_id, item_id):
    mine, item = _get(request, group_id, 'board', item_id)
    if item is None:
        return _err('Not found', 404)
    sb = _slicer_board(item)
    return JsonResponse({'success': True, 'slicers': board_slicer_options(sb) if sb else []})
