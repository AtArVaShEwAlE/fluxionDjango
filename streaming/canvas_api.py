"""Phase 31A: JSON API to save live sources and live canvases (no streaming here, see consumers.py)."""
import json
import re
from functools import wraps
from urllib.parse import urlparse

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods

from datasets.models import Dataset

from charts.options import clean_options
from .models import LiveCanvas, LivePanel, LiveSource

MAX_SOURCES_PER_USER = 20
MAX_CANVASES_PER_USER = 30
MAX_SOURCES_PER_CANVAS = 6
MAX_PANELS_PER_CANVAS = 12
MAX_FIELDS = 8
GRID_COLS = 12
GRID_MAX_Y = 200
GRID_MAX_H = 12
MIN_POLL, MAX_POLL = 1, 3600
MAX_JSON_CHARS = 2000

CHART_TYPES = {
    'bar', 'hbar', 'radar', 'line', 'area', 'sparkline', 'pie', 'doughnut', 'funnel', 'waterfall',
    'pareto', 'histogram', 'density', 'boxplot', 'scatter', 'gauge', 'table',
}                                                                   # same list as LiveCharts.SUPPORTED
SCHEMES = {'default', 'blue', 'purple', 'rainbow', 'cbsafe', 'ocean', 'sunset', 'pastel', 'mono',
           'forest', 'earth', 'berry', 'corporate', 'neon', 'contrast'}      # chart_render.js
CONTROL = re.compile(r'[\x00-\x1f\x7f]')


class Bad(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.msg = msg
        self.status = status


def api(*methods):
    """login required (anon -> 302 like other pages), allowed methods, Bad -> JSON error."""
    def deco(view):
        @login_required
        @require_http_methods(list(methods))
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            try:
                return view(request, *args, **kwargs)
            except Bad as exc:
                return JsonResponse({'error': exc.msg}, status=exc.status)
        return wrapper
    return deco


# ---------- small validators ----------

def _body(request):
    try:
        data = json.loads(request.body or b'{}')
    except ValueError:
        raise Bad('Invalid JSON')
    if not isinstance(data, dict):
        raise Bad('JSON object expected')
    return data


def _text(data, key, label, max_len, required=True):
    value = data.get(key)
    if value is None or value == '':
        if required:
            raise Bad(f'{label} is required')
        return ''
    if not isinstance(value, str):
        raise Bad(f'{label} must be text')
    value = value.strip()
    if required and not value:
        raise Bad(f'{label} is required')
    if len(value) > max_len:
        raise Bad(f'{label} is too long (max {max_len})')
    if CONTROL.search(value):
        raise Bad(f'{label} has control characters')
    return value


def _int(data, key, label, lo, hi, default=None):
    value = data.get(key, default)
    if value is None:
        raise Bad(f'{label} is required')
    if isinstance(value, bool) or not isinstance(value, int):
        raise Bad(f'{label} must be a whole number')
    if not lo <= value <= hi:
        raise Bad(f'{label} must be between {lo} and {hi}')
    return value


def _json_dict(data, key, label):
    value = data.get(key, {})
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise Bad(f'{label} must be an object')
    if len(json.dumps(value)) > MAX_JSON_CHARS:
        raise Bad(f'{label} is too large')
    return value


def _opt_id(data):
    value = data.get('id')
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise Bad('id must be a whole number')
    return value


def _clean_fields(raw, allowed_columns=None):
    if not isinstance(raw, list) or not raw:
        raise Bad('Add at least one value field')
    if len(raw) > MAX_FIELDS:
        raise Bad(f'Too many value fields (max {MAX_FIELDS})')
    out, names = [], set()
    for item in raw:
        if not isinstance(item, dict):
            raise Bad('Each value field must be an object')
        name = _text(item, 'name', 'Field name', 40)
        path = _text(item, 'path', 'Field path', 200)
        if name in names:
            raise Bad(f'Duplicate field name: {name}')
        if allowed_columns is not None and path not in allowed_columns:
            raise Bad(f'Unknown column: {path}')
        names.add(name)
        out.append({'name': name, 'path': path})
    return out


# ---------- sources ----------

def _clean_source(user, data):
    kind = data.get('kind')
    if kind not in ('api', 'dataset', 'sim'):
        raise Bad('kind must be api, dataset or sim')
    clean = {
        'name': _text(data, 'name', 'Name', 80),
        'kind': kind,
        'poll_seconds': _int(data, 'poll_seconds', 'Poll seconds', MIN_POLL, MAX_POLL, 3),
        'url': '', 'dataset': None, 'label_path': '',
    }
    if kind == 'sim':
        clean['value_fields'] = [{'name': 'value', 'path': 'value'}]
    elif kind == 'api':
        url = _text(data, 'url', 'URL', 500)
        try:
            parsed = urlparse(url)
            host = parsed.hostname
            parsed.port                                              # raises ValueError on a bad port
        except ValueError:
            raise Bad('URL is not valid')
        if parsed.scheme not in ('http', 'https') or not host:
            raise Bad('URL must start with http:// or https://')
        if parsed.username or parsed.password:
            raise Bad('Do not put a user name or password in the URL')
        clean['url'] = url
        clean['label_path'] = _text(data, 'label_path', 'Label path', 200, required=False)
        clean['value_fields'] = _clean_fields(data.get('value_fields'))
    else:
        dataset_id = _int(data, 'dataset_id', 'Dataset', 1, 2**31 - 1)
        dataset = Dataset.objects.filter(pk=dataset_id, owner=user).first()
        if dataset is None:
            raise Bad('Dataset not found')
        columns = set(dataset.column_names or [])
        label = _text(data, 'label_path', 'Label column', 200)
        if label not in columns:
            raise Bad(f'Unknown column: {label}')
        clean['dataset'] = dataset
        clean['label_path'] = label
        clean['value_fields'] = _clean_fields(data.get('value_fields'), columns)
    return clean


@api('GET')
def live_sources(request):
    rows = (LiveSource.objects.filter(owner=request.user).select_related('dataset')
            .annotate(n_panels=Count('panels')))
    return JsonResponse({'success': True, 'sources': [s.to_dict(s.n_panels) for s in rows]})


@api('POST')
def live_source_save(request):
    data = _body(request)
    source_id = _opt_id(data)
    if source_id is None:
        source = None
        if LiveSource.objects.filter(owner=request.user).count() >= MAX_SOURCES_PER_USER:
            raise Bad(f'Source limit reached (max {MAX_SOURCES_PER_USER})', 409)
    else:
        source = get_object_or_404(LiveSource, pk=source_id, owner=request.user)
    clean = _clean_source(request.user, data)

    dup = LiveSource.objects.filter(owner=request.user, name=clean['name'])
    if source is not None:
        dup = dup.exclude(pk=source.pk)
        used = set(source.panels.values_list('field', flat=True))
        missing = used - {f['name'] for f in clean['value_fields']}
        if missing:
            raise Bad('Field still used by a panel: ' + ', '.join(sorted(missing)), 409)
    if dup.exists():
        raise Bad('You already have a source with this name', 409)

    if source is None:
        source = LiveSource(owner=request.user)
    for key, value in clean.items():
        setattr(source, key, value)
    source.save()
    return JsonResponse({'success': True, 'source': source.to_dict()})


@api('DELETE')
def live_source_delete(request, source_id):
    source = get_object_or_404(LiveSource, pk=source_id, owner=request.user)
    count = source.panels.count()
    if count:
        raise Bad(f'This source feeds {count} panel(s). Remove them first.', 409)
    source.delete()
    return JsonResponse({'success': True})


# ---------- canvases ----------

def _clean_panels(user, raw):
    if not isinstance(raw, list):
        raise Bad('panels must be a list')
    if len(raw) > MAX_PANELS_PER_CANVAS:
        raise Bad(f'Too many panels (max {MAX_PANELS_PER_CANVAS})')
    ids = set()
    for item in raw:
        if isinstance(item, dict) and isinstance(item.get('source_id'), int) and not isinstance(item.get('source_id'), bool):
            ids.add(item['source_id'])
    sources = {s.id: s for s in LiveSource.objects.filter(owner=user, pk__in=ids)}
    out = []
    for item in raw:
        if not isinstance(item, dict):
            raise Bad('Each panel must be an object')
        source = sources.get(item.get('source_id'))
        if source is None:
            raise Bad('Unknown source in a panel')
        field = _text(item, 'field', 'Panel field', 40)
        if field not in {f['name'] for f in source.value_fields}:
            raise Bad(f'Source "{source.name}" has no field "{field}"')
        chart_type = item.get('chart_type')
        if chart_type not in CHART_TYPES:
            raise Bad('Unknown chart type')
        scheme = item.get('scheme') or 'default'
        if scheme not in SCHEMES:
            raise Bad('Unknown colour scheme')
        x = _int(item, 'x', 'Grid x', 0, GRID_COLS - 1, 0)
        w = _int(item, 'w', 'Grid width', 1, GRID_COLS, 6)
        if x + w > GRID_COLS:
            raise Bad(f'Panel is too wide for the {GRID_COLS}-column grid')
        out.append({
            'source': source, 'field': field, 'chart_type': chart_type, 'scheme': scheme,
            'title': _text(item, 'title', 'Panel title', 120, required=False),
            'max_points': _int(item, 'max_points', 'Max points', 5, 100, 20),
            'options': clean_options(_json_dict(item, 'options', 'Panel options')),
            'grid_x': x, 'grid_w': w,
            'grid_y': _int(item, 'y', 'Grid y', 0, GRID_MAX_Y, 0),
            'grid_h': _int(item, 'h', 'Grid height', 1, GRID_MAX_H, 4),
        })
    if len({p['source'].id for p in out}) > MAX_SOURCES_PER_CANVAS:
        raise Bad(f'Too many different sources on one canvas (max {MAX_SOURCES_PER_CANVAS})')
    return out


@api('GET')
def live_canvases(request):
    rows = LiveCanvas.objects.filter(owner=request.user).annotate(n_panels=Count('panels'))
    return JsonResponse({'success': True, 'canvases': [
        {'id': c.id, 'title': c.title, 'panels_count': c.n_panels, 'updated_at': c.updated_at.isoformat()}
        for c in rows]})


@api('GET')
def live_canvas(request, canvas_id):
    canvas = get_object_or_404(LiveCanvas, pk=canvas_id, owner=request.user)
    panels = list(canvas.panels.all())
    source_ids = {p.source_id for p in panels}
    sources = LiveSource.objects.filter(pk__in=source_ids).select_related('dataset')
    return JsonResponse({'success': True, 'canvas': canvas.to_dict(panels),
                         'sources': [s.to_dict() for s in sources]})


@api('POST')
def live_canvas_save(request):
    data = _body(request)
    canvas_id = _opt_id(data)
    title = _text(data, 'title', 'Title', 120)
    settings_json = _json_dict(data, 'settings', 'Settings')
    panels = _clean_panels(request.user, data.get('panels', []))

    if canvas_id is None:
        if LiveCanvas.objects.filter(owner=request.user).count() >= MAX_CANVASES_PER_USER:
            raise Bad(f'Canvas limit reached (max {MAX_CANVASES_PER_USER})', 409)
        canvas = LiveCanvas(owner=request.user)
    else:
        canvas = get_object_or_404(LiveCanvas, pk=canvas_id, owner=request.user)

    with transaction.atomic():
        canvas.title = title
        canvas.config = settings_json
        canvas.save()
        canvas.panels.all().delete()
        LivePanel.objects.bulk_create(
            [LivePanel(canvas=canvas, position=i, **p) for i, p in enumerate(panels)])
    return JsonResponse({'success': True, 'canvas': canvas.to_dict()})


@api('DELETE')
def live_canvas_delete(request, canvas_id):
    canvas = get_object_or_404(LiveCanvas, pk=canvas_id, owner=request.user)
    canvas.delete()
    return JsonResponse({'success': True})
