"""Public "anyone with the link" view of a group report or board (Phase 29F).

Who may switch it on: a shared item -> only the member who shared it (it is their report/board);
an item made in the group -> group owner or admin. Public pages show aggregated chart data only, never slicers,
never who shared what. Turning it off or deleting the item kills the link at once.
"""
import json
import secrets

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from charts.views import _run_chart

from . import activity
from .group_items import BUILD_ROLES, MODELS, _get, _src, item_title, resolve


def _err(message, status=400):
    return JsonResponse({'success': False, 'error': message}, status=status)


def _item_by_token(kind, token):
    if kind not in MODELS or not isinstance(token, str) or not token:
        return None
    rel = 'report' if kind == 'report' else 'board'
    return MODELS[kind].objects.select_related(rel).filter(public_token=token).first()


def _url(request, kind, token):
    name = 'public_group_report' if kind == 'report' else 'public_group_board'
    return request.build_absolute_uri(reverse(name, args=[token]))


@login_required
@require_POST
def item_public(request, group_id, kind, pk):
    mine, item = _get(request, group_id, kind, pk)
    if item is None:
        return _err('Not found', 404)
    shared = _src(item, kind) is not None
    allowed = item.created_by_id == request.user.id if shared else mine.role in BUILD_ROLES
    if not allowed:
        return _err('You cannot change the public link of this item', 403)
    try:
        data = json.loads(request.body or '{}')
    except ValueError:
        return _err('Invalid JSON')
    if not isinstance(data, dict):
        return _err('Invalid JSON')
    if data.get('enable') is True:
        if not item.public_token:
            item.public_token = secrets.token_urlsafe(24)
            item.save(update_fields=['public_token'])
            activity.log(group_id, request.user, 'public_on', item_title(item, kind), kind)
        return JsonResponse({'success': True, 'enabled': True, 'url': _url(request, kind, item.public_token)})
    if item.public_token:
        item.public_token = None
        item.save(update_fields=['public_token'])
        activity.log(group_id, request.user, 'public_off', item_title(item, kind), kind)
    return JsonResponse({'success': True, 'enabled': False, 'url': ''})


def _rows(item, kind):
    return resolve(item, kind)


@require_GET
def public_report(request, token):
    item = _item_by_token('report', token)
    if item is None:
        raise Http404
    rows = _rows(item, 'report')
    payload = {'title': item_title(item, 'report'), 'chart_count': len(rows),
               'charts': [{'id': c.id, 'title': c.title, 'chart_type': c.chart_type, 'config': c.config, 'by': None,
                           'data_url': reverse('public_group_data', args=['report', token, c.id])}
                          for c, _, _ in rows]}
    return render(request, 'group_report.html', {'public': True, 'group': None, 'item': item, 'report': payload})


@require_GET
def public_board(request, token):
    item = _item_by_token('board', token)
    if item is None:
        raise Http404
    rows = _rows(item, 'board')
    src = item.board
    payload = {'id': item.id, 'title': item_title(item, 'board'),
               'refresh_seconds': src.refresh_seconds if src is not None else item.refresh_seconds,
               'tiles': [{'chart_id': c.id, 'size': size, 'title': c.title, 'chart_type': c.chart_type,
                          'config': c.config, 'data_url': reverse('public_group_data', args=['board', token, c.id])}
                         for c, size, _ in rows],
               'slicers': [], 'slicer_url': ''}
    return render(request, 'group_board.html', {'public': True, 'group': None, 'item': item, 'board_json': payload})


@require_GET
def public_data(request, kind, token, chart_id):
    item = _item_by_token(kind, token)
    if item is None:
        return _err('Not found', 404)
    for c, _, _ in _rows(item, kind):
        if c.id == chart_id:
            return _run_chart(c)   # saved query only
    return _err('Not found', 404)
