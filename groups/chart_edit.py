"""Edit rights on shared charts (Phase 29C) + revision history.

A member may change title, columns, options and row range of a chart shared to their group with
permission "edit". Never the data rows. Every change is a ChartRevision (who, what). Restore copies an old
state back. No locking: a stale save gets a 409 warning and may overwrite on purpose ("force").
"""
import json
import logging

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from charts.dashboards import clean_title
from charts.models import Chart
from charts.queries import spec_from_chart
from charts.views import _build_config
from datasets.filters import clean_filters, column_options
from datasets.services import load_dataframe, run_query

from . import activity, services
from .models import PERM_EDIT, ChartRevision, ChartShare

logger = logging.getLogger(__name__)

EDIT_ROLES = ('owner', 'admin', 'member')   # viewers never edit
KEEP_REVISIONS = 60
RAW_SPEC_KEYS = ('x', 'sort', 'histogram', 'bins', 'date_bucket', 'top_n', 'other', 'row_from', 'row_to', 'forecast')


def _err(message, status=400, **extra):
    return JsonResponse({'success': False, 'error': message, **extra}, status=status)


def _body(request):
    try:
        data = json.loads(request.body or '{}')
    except ValueError:
        return None, _err('Invalid JSON')
    if not isinstance(data, dict):
        return None, _err('Invalid JSON')
    return data, None


# ---------- history core (also used by charts.views.update_chart for the owner) ----------

def snapshot(chart):
    return {'title': chart.title, 'chart_type': chart.chart_type, 'config': dict(chart.config or {})}


def version(chart):
    """Token the editor sends back on save. Changes whenever a recorded revision is added."""
    last = chart.revisions.order_by('-id').values_list('id', flat=True).first()
    return f'r{last or 0}'


def conflict(chart, data):
    """None when the save may go ahead, else a 409 response. force=true skips the check."""
    if data.get('force') is True:
        return None
    base = data.get('base_version')
    if not isinstance(base, str) or not base or base == version(chart):
        return None
    last = chart.revisions.exclude(kind='base').select_related('changed_by').order_by('-id').first()
    who = last.changed_by.username if last and last.changed_by_id else 'Someone'
    return _err(f'{who} changed this chart after you opened it.', 409, conflict=True)


def _changes(before, after):
    names = []
    if before['title'] != after['title']:
        names.append('title')
    if before['chart_type'] != after['chart_type']:
        names.append('chart type')
    b, a = before['config'], after['config']
    for key in sorted(set(b) | set(a)):
        if key == 'chart_options':
            bo, ao = b.get(key) or {}, a.get(key) or {}
            names += [f'option {k}' for k in sorted(set(bo) | set(ao)) if bo.get(k) != ao.get(k)]
        elif (b.get(key) or None) != (a.get(key) or None):   # missing and empty count as the same
            names.append(key)
    if not names:
        return 'No visible change'
    text = ', '.join(names[:8])
    return text + (f' and {len(names) - 8} more' if len(names) > 8 else '')


def record(chart, user, before, kind='edit', summary=None):
    """Write a revision after a change. Only when history matters: the chart is shared with edit rights, or
    already has history. The first record also stores the state before the change (kind 'base')."""
    has = chart.revisions.exists()
    if not has and not chart.group_shares.filter(permission=PERM_EDIT).exists():
        return None
    if not has:
        ChartRevision.objects.create(chart=chart, changed_by=chart.owner, kind='base', title=before['title'],
                                     chart_type=before['chart_type'], config=before['config'], summary='Version before tracked changes')
    after = snapshot(chart)
    rev = ChartRevision.objects.create(chart=chart, changed_by=user, kind=kind, title=after['title'],
                                       chart_type=after['chart_type'], config=after['config'], summary=summary or _changes(before, after))
    old = list(chart.revisions.exclude(kind='base').order_by('-id').values_list('id', flat=True)[KEEP_REVISIONS:])
    if old:
        ChartRevision.objects.filter(pk__in=old).delete()
    return rev


# ---------- who may edit ----------

def _editor(request, group_id, chart_id):
    """(share, None) or (None, error response). Not a member / not shared = 404, no edit right = 403."""
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return None, _err('Not found', 404)
    share = (ChartShare.objects.select_related('chart', 'chart__dataset')
             .filter(group_id=group_id, chart_id=chart_id).first())
    if share is None:
        return None, _err('Not found', 404)
    if share.chart.owner_id == request.user.id:
        return None, _err('This is your chart. Edit it from My Charts.')
    if share.permission != PERM_EDIT:
        return None, _err('The owner did not allow editing', 403)
    if mine.role not in EDIT_ROLES:
        return None, _err('Viewers cannot edit', 403)
    return share, None


def _target(request, chart_id, group_id=None):
    """(chart, error): the owner on their own chart (group_id None), or an editor through a group."""
    if group_id is None:
        chart = Chart.objects.select_related('dataset').filter(pk=chart_id, owner=request.user).first()
        return (chart, None) if chart else (None, _err('Not found', 404))
    share, error = _editor(request, group_id, chart_id)
    return (share.chart, None) if share else (None, error)


def editor_chart_dict(chart):
    """Everything the builder needs, but no raw rows: preview is empty."""
    ds = chart.dataset.to_dict()
    ds['preview'] = []
    return {'id': chart.id, 'title': chart.title, 'chart_type': chart.chart_type, 'config': chart.config,
            'dataset': ds, 'version': version(chart)}


# ---------- editor endpoints ----------

@login_required
@require_GET
def group_chart_edit_data(request, group_id, chart_id):
    share, error = _editor(request, group_id, chart_id)
    if error:
        return error
    return JsonResponse({'success': True, 'chart': editor_chart_dict(share.chart)})


def _clean_raw_spec(chart, body):
    """Spec from the builder, cut down to known keys. Raw (row level) output only for scatter charts."""
    spec = {k: body[k] for k in RAW_SPEC_KEYS if k in body}
    series = []
    for s in body.get('series') or []:
        if isinstance(s, dict) and isinstance(s.get('column'), str):
            item = {'column': s['column']}
            if isinstance(s.get('agg'), str):
                item['agg'] = s['agg']
            series.append(item)
    spec['series'] = series
    flt = clean_filters(body.get('filters'))
    if flt:
        spec['filters'] = flt
    if body.get('raw') is True and chart.chart_type == 'scatter':
        spec['raw'] = True
    return spec


@login_required
@require_POST
def group_chart_query(request, group_id, chart_id):
    """Aggregated preview for the builder. The chart type is fixed to the saved one."""
    share, error = _editor(request, group_id, chart_id)
    if error:
        return error
    body, error = _body(request)
    if error:
        return error
    chart = share.chart
    try:
        if 'chart_type' in body:
            cfg = body.get('config') if isinstance(body.get('config'), dict) else {}
            spec = spec_from_chart(chart.chart_type, cfg)
        else:
            spec = _clean_raw_spec(chart, body)
        result = run_query(load_dataframe(chart.dataset), spec)
    except ValueError as e:
        return _err(str(e))
    except FileNotFoundError:
        return _err('Dataset file is missing', 404)
    except Exception as e:
        logger.exception('Error in group chart query %s', chart_id)
        return _err('Error building chart data.', 500)
    return JsonResponse({'success': True, **result})


@login_required
@require_http_methods(['PUT', 'POST'])
def group_chart_update(request, group_id, chart_id):
    share, error = _editor(request, group_id, chart_id)
    if error:
        return error
    data, error = _body(request)
    if error:
        return error
    chart = share.chart
    stale = conflict(chart, data)
    if stale:
        return stale
    old = chart.config or {}
    config = _build_config(data, old.get('chart_options'), old.get('filters'), old.get('calc_fields'))
    cols = set(chart.dataset.column_names or [])
    used = [config.get('x_axis'), config.get('y_axis'), config.get('value_column'), config.get('label_column'),
            *(config.get('y_axes') or []), *(f.get('c') for f in config.get('filters') or [])]
    bad = sorted({c for c in used if c and c not in cols})
    if bad:
        return _err('Unknown column: ' + ', '.join(str(b) for b in bad))
    before = snapshot(chart)
    chart.title = clean_title(data.get('title'), default=chart.title)
    chart.config = config   # chart type and dataset never change here
    chart.save()
    rev = record(chart, request.user, before)
    activity.log(group_id, request.user, 'chart_edited', chart.title, rev.summary if rev else '')
    return JsonResponse({'success': True, 'chart_id': chart.id, 'version': version(chart),
                         'message': 'Chart updated successfully!'})


# ---------- history + restore (owner on their chart, or an editor through a group) ----------

def _history(request, chart_id, group_id=None):
    chart, error = _target(request, chart_id, group_id)
    if error:
        return error
    latest = chart.revisions.order_by('-id').values_list('id', flat=True).first()
    rows = [{'id': r.id, 'kind': r.kind, 'summary': r.summary, 'at': r.created_at.isoformat(),
             'by': r.changed_by.username if r.changed_by_id else 'a former member', 'current': r.id == latest}
            for r in chart.revisions.select_related('changed_by')[:KEEP_REVISIONS + 1]]
    return JsonResponse({'success': True, 'revisions': rows})


def _restore(request, chart_id, rev_id, group_id=None):
    chart, error = _target(request, chart_id, group_id)
    if error:
        return error
    rev = chart.revisions.filter(pk=rev_id).first()
    if rev is None:
        return _err('Not found', 404)
    latest = chart.revisions.order_by('-id').values_list('id', flat=True).first()
    if rev.id == latest:
        return _err('That is already the current version')
    before = snapshot(chart)
    chart.title = rev.title
    chart.chart_type = rev.chart_type or chart.chart_type
    chart.config = dict(rev.config or {})
    chart.save()
    record(chart, request.user, before, kind='restore', summary=f'Restored version #{rev.id}')
    if group_id is not None:
        activity.log(group_id, request.user, 'chart_restored', chart.title)
    return JsonResponse({'success': True, 'version': version(chart)})


@login_required
@require_GET
def chart_revisions(request, chart_id):
    return _history(request, chart_id)


@login_required
@require_GET
def group_chart_revisions(request, group_id, chart_id):
    return _history(request, chart_id, group_id)


@login_required
@require_POST
def chart_restore(request, chart_id, rev_id):
    return _restore(request, chart_id, rev_id)


@login_required
@require_POST
def group_chart_restore(request, group_id, chart_id, rev_id):
    return _restore(request, chart_id, rev_id, group_id)



@login_required
@require_GET
def group_chart_column_options(request, group_id, chart_id):
    """Values to pick from for a filter: text -> distinct values, number -> min and max. Editors only."""
    share, error = _editor(request, group_id, chart_id)
    if error:
        return error
    col = request.GET.get('column', '')
    if col not in set(share.chart.dataset.column_names or []):
        return _err('Unknown column')
    try:
        return JsonResponse({'success': True, **column_options(load_dataframe(share.chart.dataset), col)})
    except FileNotFoundError:
        return _err('Dataset file is missing', 404)