"""Chart preview pictures (Phase 33).

One small PNG per chart, drawn by the browser from the live chart canvas when the chart is saved, so it shows the
real data. Files live in UPLOAD_ROOT/chart_thumbs (private: every read goes through a check). A chart with no
picture yet keeps the drawn type picture (chart_thumbs.js), so old charts still look fine.
"""
import base64
import binascii
import json
import os
import struct
import tempfile

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.http import Http404, HttpResponse, JsonResponse
from django.utils.cache import get_conditional_response
from django.utils.http import http_date
from django.views.decorators.http import require_GET, require_POST

PREFIX = 'data:image/png;base64,'
MAX_BYTES = 150_000
MAX_W, MAX_H = 640, 400
PNG_SIG = b'\x89PNG\r\n\x1a\n'


# ---------- storage ----------

def folder():
    return os.path.join(settings.UPLOAD_ROOT, 'chart_thumbs')


def path_for(chart_id):
    return os.path.join(folder(), f'{int(chart_id)}.png')


def exists(chart_id):
    return os.path.isfile(path_for(chart_id))


def clean_png(data_url):
    """The bytes of a small, real PNG, or None. Checks prefix, base64, size, signature and the width and height."""
    if not isinstance(data_url, str) or not data_url.startswith(PREFIX):
        return None
    if len(data_url) > MAX_BYTES * 4 // 3 + 100:
        return None
    try:
        raw = base64.b64decode(data_url[len(PREFIX):], validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(raw) > MAX_BYTES or len(raw) < 33 or not raw.startswith(PNG_SIG) or raw[12:16] != b'IHDR':
        return None
    width, height = struct.unpack('>II', raw[16:24])
    if not (0 < width <= MAX_W and 0 < height <= MAX_H):
        return None
    return raw


def save(chart_id, raw):
    """Write to a temp file, then swap it in, so a reader never sees half a picture."""
    os.makedirs(folder(), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder(), suffix='.tmp')
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(raw)
        os.replace(tmp, path_for(chart_id))
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def remove(chart_id):
    try:
        os.remove(path_for(chart_id))
    except OSError:
        pass


@receiver(post_delete, sender='charts.Chart', dispatch_uid='chart_thumb_gone')
def _chart_deleted(sender, instance, **kwargs):
    remove(instance.pk)


# ---------- views ----------

def _err(message, status=400):
    return JsonResponse({'success': False, 'error': message}, status=status)


def _store(request, chart):
    try:
        data = json.loads(request.body or '{}')
    except ValueError:
        return _err('Invalid JSON')
    if not isinstance(data, dict):
        return _err('Invalid JSON')
    raw = clean_png(data.get('image'))
    if raw is None:
        return _err('Not a valid small PNG')
    save(chart.id, raw)
    return JsonResponse({'success': True})


def _serve(request, chart_id):
    path = path_for(chart_id)
    try:
        stat = os.stat(path)
    except OSError:
        raise Http404
    response = get_conditional_response(request, last_modified=int(stat.st_mtime))
    if response is None:
        with open(path, 'rb') as handle:
            response = HttpResponse(handle.read(), content_type='image/png')
        response['Last-Modified'] = http_date(stat.st_mtime)
    response['Cache-Control'] = 'private, max-age=0, must-revalidate'
    response['X-Content-Type-Options'] = 'nosniff'
    return response


def _group_chart(request, group_id, chart_id):
    """(membership, share) when the user is in the group and the chart is shared there, else (None, None)."""
    from groups import services
    from groups.models import ChartShare
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return None, None
    share = ChartShare.objects.select_related('chart').filter(group_id=group_id, chart_id=chart_id).first()
    return (mine, share) if share else (None, None)


@login_required
@require_POST
def chart_thumb_save(request, chart_id):
    from .models import Chart
    chart = Chart.objects.filter(pk=chart_id, owner=request.user).first()
    if chart is None:
        return _err('Not found', 404)
    return _store(request, chart)


@login_required
@require_GET
def chart_thumb(request, chart_id):
    from .models import Chart
    if not Chart.objects.filter(pk=chart_id, owner=request.user).exists():
        raise Http404
    return _serve(request, chart_id)


@login_required
@require_POST
def group_chart_thumb_save(request, group_id, chart_id):
    """The owner, or a member who may edit this shared chart (edit permission, not a viewer)."""
    mine, share = _group_chart(request, group_id, chart_id)
    if share is None:
        return _err('Not found', 404)
    chart = share.chart
    if chart.owner_id != request.user.id and not (share.permission == 'edit' and mine.role != 'viewer'):
        return _err('You cannot change this chart', 403)
    return _store(request, chart)


@login_required
@require_GET
def group_chart_thumb(request, group_id, chart_id):
    mine, share = _group_chart(request, group_id, chart_id)
    if share is None:
        raise Http404
    return _serve(request, chart_id)
