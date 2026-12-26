"""Charts shared to groups (Phase 29B): share / unshare, group view page, data, copy."""
import logging
import os
import secrets
import shutil
from datetime import datetime

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.text import get_valid_filename
from django.views.decorators.http import require_GET, require_POST

from charts.models import Chart
from charts.views import _run_chart
from datasets.models import Dataset
from datasets.services import delete_cache, load_dataframe, save_cache

from datasets import filestore
from . import activity, notify, services
from .models import PERM_COPY, PERMS, ChartShare, Membership

logger = logging.getLogger(__name__)

SHARE_ROLES = ('owner', 'admin', 'member')   # viewers cannot share
COPY_ROLES = ('owner', 'admin', 'member')    # viewers cannot copy


def _err(message, status=400):
    return JsonResponse({'success': False, 'error': message}, status=status)


def _body(request):
    import json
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


def _owned_chart(request, chart_id):
    return Chart.objects.filter(pk=chart_id, owner=request.user).first()


def _shared(request, group_id, chart_id):
    """(membership, share) when the user is in the group AND the chart is shared there. Else (None, None)."""
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return None, None
    share = (ChartShare.objects.select_related('chart', 'chart__dataset', 'shared_by')
             .filter(group_id=group_id, chart_id=chart_id).first())
    if share is None:
        return None, None
    return mine, share


# ---------- owner side ----------

@login_required
@require_GET
def chart_group_options(request, chart_id):
    chart = _owned_chart(request, chart_id)
    if chart is None:
        return _err('Not found', 404)
    current = {s.group_id: s.permission for s in chart.group_shares.all()}
    groups = [{
        'id': m.group_id, 'name': m.group.name, 'role': m.role,
        'can_share': m.role in SHARE_ROLES, 'permission': current.get(m.group_id),
    } for m in Membership.objects.filter(user=request.user).select_related('group').order_by('group__name')]
    return JsonResponse({'success': True, 'groups': groups})


@login_required
@require_POST
def share_chart_group(request, chart_id):
    chart = _owned_chart(request, chart_id)
    if chart is None:
        return _err('Not found', 404)
    data, error = _body(request)
    if error:
        return error
    group_id = _int(data.get('group_id'))
    permission = data.get('permission', 'view')
    if group_id is None:
        return _err('Pick a group')
    if not isinstance(permission, str) or permission not in PERMS:
        return _err('Pick a permission')
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    if mine.role not in SHARE_ROLES:
        return _err('Viewers cannot share charts', 403)
    share, created = ChartShare.objects.update_or_create(
        chart=chart, group=mine.group, defaults={'permission': permission, 'shared_by': request.user})
    if created:
        activity.log(mine.group, request.user, 'chart_shared', chart.title)
        notify.chart_shared(request, share)   # B4: only when created. A permission change sends nothing
    return JsonResponse({'success': True, 'created': created, 'permission': share.permission})


@login_required
@require_POST
def unshare_chart_group(request, chart_id):
    chart = _owned_chart(request, chart_id)
    if chart is None:
        return _err('Not found', 404)
    data, error = _body(request)
    if error:
        return error
    group_id = _int(data.get('group_id'))
    deleted, _ = ChartShare.objects.filter(chart=chart, group_id=group_id).delete()
    if not deleted:
        return _err('Not found', 404)
    activity.log(group_id, request.user, 'chart_unshared', chart.title)
    return JsonResponse({'success': True})


@login_required
@require_POST
def remove_share(request, group_id, share_id):
    """From the group page: the sharer, or a group owner or admin, can stop a share."""
    mine = services.get_membership(request.user, group_id)
    if mine is None:
        return _err('Not found', 404)
    share = ChartShare.objects.filter(pk=share_id, group_id=group_id).first()
    if share is None:
        return _err('Not found', 404)
    if share.shared_by_id != request.user.id and mine.role not in ('owner', 'admin'):
        return _err('You cannot remove that share', 403)
    activity.log(group_id, request.user, 'chart_unshared', share.chart.title)
    share.delete()
    return JsonResponse({'success': True})


# ---------- member side ----------

@login_required
def group_chart(request, group_id, chart_id):
    mine, share = _shared(request, group_id, chart_id)
    if share is None:
        raise Http404
    chart = share.chart
    payload = {
        'id': chart.id, 'title': chart.title, 'chart_type': chart.chart_type, 'config': chart.config,
        'data_url': reverse('group_chart_data', args=[group_id, chart_id]),
        'copy_url': reverse('group_chart_copy', args=[group_id, chart_id]),
    }
    return render(request, 'group_chart.html', {
        'group': mine.group, 'chart': chart, 'share': share, 'payload': payload,
        'can_copy': share.permission == PERM_COPY and chart.owner_id != request.user.id and mine.role in COPY_ROLES,
        'can_edit': share.permission == 'edit' and chart.owner_id != request.user.id and mine.role != 'viewer',
    })


@login_required
@require_GET
def group_chart_data(request, group_id, chart_id):
    """Summarised data only. The query comes from the saved config, never from the visitor."""
    mine, share = _shared(request, group_id, chart_id)
    if share is None:
        return _err('Not found', 404)
    return _run_chart(share.chart)


def clone_dataset(src, new_owner):
    """Independent copy of a dataset: new row, new raw file, new cache. Raises FileNotFoundError if the file is gone."""
    base = get_valid_filename(os.path.basename(src.original_filename))
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    new_name = f'{new_owner.id}_{stamp}_{secrets.token_hex(3)}_{base}'
    src_path = os.path.join(settings.UPLOAD_ROOT, os.path.basename(src.filename))
    if not filestore.restore(src_path):
        raise FileNotFoundError(src_path)
    os.makedirs(settings.UPLOAD_ROOT, exist_ok=True)
    new_path = os.path.join(settings.UPLOAD_ROOT, new_name)
    shutil.copyfile(src_path, new_path)
    try:
        ds = Dataset.objects.create(
            owner=new_owner, filename=new_name, original_filename=src.original_filename,
            file_size=src.file_size, rows=src.rows, columns=src.columns,
            column_names=list(src.column_names), data_types=dict(src.data_types),
            preview_data=list(src.preview_data), column_stats=dict(src.column_stats or {}))
    except Exception:
        os.remove(new_path)
        raise
    try:
        save_cache(ds, load_dataframe(src))   # keeps renamed / dropped columns exactly as the original
    except Exception:
        logger.warning('Could not copy cache of dataset %s', src.pk)
    return ds


@login_required
@require_POST
def group_chart_copy(request, group_id, chart_id):
    mine, share = _shared(request, group_id, chart_id)
    if share is None:
        return _err('Not found', 404)
    chart = share.chart
    if share.permission != PERM_COPY:
        return _err('The owner did not allow copies', 403)
    if mine.role not in COPY_ROLES:
        return _err('Viewers cannot make copies', 403)
    if chart.owner_id == request.user.id:
        return _err('This is already your chart')
    ds = None
    try:
        with transaction.atomic():
            ds = clone_dataset(chart.dataset, request.user)
            new = Chart.objects.create(
                owner=request.user, dataset=ds, title=f'{chart.title} (copy)'[:255],
                chart_type=chart.chart_type, config=dict(chart.config or {}))
    except FileNotFoundError:
        return _err('The data file is missing, so this chart cannot be copied', 404)
    except Exception as e:
        logger.exception('Error copying shared chart %s', chart_id)
        if ds is not None:   # database rolled back, so remove the files we already wrote
            try:
                os.remove(os.path.join(settings.UPLOAD_ROOT, ds.filename))
            except OSError:
                pass
            delete_cache(ds)
        return _err('Could not copy.', 500)
    activity.log(group_id, request.user, 'chart_copied', chart.title)
    return JsonResponse({'success': True, 'chart_id': new.id, 'url': reverse('charts')})