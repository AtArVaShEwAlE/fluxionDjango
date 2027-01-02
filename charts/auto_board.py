"""One click: make KPI cards, the best charts and an editable board from a dataset."""
import logging

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from datasets.models import Dataset
from datasets.services import load_dataframe
from datasets.suggest import NOT_ADDITIVE, profile, suggest

from .board_models import Dashboard
from .models import Chart
from .views import _build_config

logger = logging.getLogger(__name__)
KPI_CARDS, MAIN_CHARTS = 2, 4


def plan(df):
    """List of (title, chart type, x column, y columns, board size, date bucket)."""
    dates, nums, _ = profile(df)
    out = []
    if dates:
        date = next(iter(dates))
        when = dates[date].dropna()
        days = (when.max() - when.min()).days if hasattr(when.max() - when.min(), 'days') else 0
        bucket = 'month' if days > 70 else 'week' if days > 21 else None
        # a card shows a total, so only columns where a total has a meaning
        for name in [n for n in nums if not NOT_ADDITIVE.search(str(n))][:KPI_CARDS]:
            title = f'{name} per {bucket}' if bucket else f'{name} trend'
            out.append((title, 'sparkline', date, [name], 's', bucket))
    seen, charts = set(), 0
    for idea in suggest(df, limit=20):
        # skip look-alikes: area after line, doughnut after pie
        family = {'area': 'line', 'doughnut': 'pie'}.get(idea['type'], idea['type'])
        if family in seen or family in ('table', 'stacked'):   # stacked mixes units
            continue
        # do not show the same two columns twice as bar and pie
        same = (idea['x'], tuple(idea['ys']))
        if family in ('bar', 'pie') and same in seen:
            continue
        seen.update([family, same] if family in ('bar', 'pie') else [family])
        names = ' and '.join(str(c) for c in idea['ys'])
        title = f"{names} by {idea['x']}" if names else f"Spread of {idea['x']}"
        out.append((title, idea['type'], idea['x'], idea['ys'], 'm', None))
        charts += 1
        if charts == MAIN_CHARTS:
            break
    return out


@login_required
@require_POST
def auto_board(request, dataset_id):
    dataset = Dataset.objects.filter(pk=dataset_id, owner=request.user).first()
    if dataset is None:
        return JsonResponse({'success': False, 'error': 'Dataset not found'}, status=404)
    try:
        wanted = plan(load_dataframe(dataset))
        if not wanted:
            return JsonResponse({'success': False,
                                 'error': 'This file has no columns that make a useful chart.'}, status=400)
        with transaction.atomic():
            items = []
            for title, kind, x, ys, size, bucket in wanted:
                y = ys[0] if ys else None
                chart = Chart.objects.create(
                    owner=request.user, dataset=dataset, title=title[:255], chart_type=kind,
                    config=_build_config({'x_axis': x, 'y_axis': y, 'y_axes': ys,
                                          'label_column': x, 'value_column': y, 'bucket': bucket}))
                items.append({'chart_id': chart.id, 'size': size})
            name = dataset.original_filename.rsplit('.', 1)[0]
            board = Dashboard.objects.create(owner=request.user, title=f'{name} overview'[:255], items=items)
    except Exception:
        logger.exception('Auto board failed for dataset %s', dataset.pk)
        return JsonResponse({'success': False, 'error': 'Could not make the board.'}, status=500)
    return JsonResponse({'success': True, 'board_id': board.id})
