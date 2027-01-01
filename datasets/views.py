import json
import logging
import os
import re
from datetime import datetime

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.db.models import Count
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django.utils import timezone
from django.utils.http import content_disposition_header
from core.limits import limit
from . import filestore
from .models import Dataset
from .safety import check_shape, check_zip, safe_csv
from charts.queries import SHAPE_TYPES, spec_from_chart
from .filters import clean_filters
from .services import _py
from .suggest import suggest
import pandas as pd
from .services import (allowed_file, analyze_dataframe, clean_dataframe, delete_cache,
                       load_dataframe, read_dataframe, run_query, save_cache)

logger = logging.getLogger(__name__)


def _owned_dataset(request, dataset_id):
    """Return (dataset, None) or (None, 403 response). Missing id -> 404."""
    dataset = get_object_or_404(Dataset, pk=dataset_id)
    if dataset.owner_id != request.user.id:
        return None, JsonResponse({'error': 'Unauthorized'}, status=403)
    return dataset, None


def _source(dataset):
    """Where a dataset came from, read from its stored file name."""
    made = re.match(r'^\d+_\d{8}_\d{6}_\d+_(forecast|blend|sheet|db|compare)\.csv$', dataset.filename)
    if made:
        return {'db': 'database'}.get(made[1], made[1])
    return 'csv' if dataset.filename.lower().endswith('.csv') else 'excel'


@login_required
def dashboard(request):
    # order_by is needed: Django drops the model's default order when it counts charts
    recent = request.user.datasets.annotate(n_charts=Count('charts')).order_by('-upload_date')[:200]
    recent_activity = [
        {
            'icon': '📊',
            'name': d.original_filename,
            'text': f'Uploaded "{d.original_filename}"',
                        'time': timezone.localtime(d.upload_date).strftime('%d %b %Y, %I:%M %p'),
            'id': d.id,
            'rows': d.rows,
            'columns': d.columns,
            'charts': d.n_charts,
            'type': _source(d),
            'stamp': int(d.upload_date.timestamp()),
        }
        for d in recent
    ]
    return render(request, 'dashboard.html', {'recent_activity': recent_activity})


@login_required
@require_POST
@limit('upload', 60)
def upload_file(request):
    try:
        file = request.FILES.get('file')
        if not file or not file.name:
            return JsonResponse({'success': False, 'error': 'No file selected'}, status=400)
        if not allowed_file(file.name):
            return JsonResponse({'success': False,
                                 'error': 'Invalid file type. Please upload CSV or Excel files.'}, status=400)
        if file.size > settings.MAX_UPLOAD_SIZE:
            return JsonResponse({'success': False, 'error': 'File size exceeds 16MB limit.'}, status=413)

        stem, ext = os.path.basename(file.name).rsplit('.', 1)
        ext = ext.lower()
        stem = re.sub(r'[^-\w.]', '', stem.strip().replace(' ', '_'))[:100].strip('.') or 'file'
        filename = f'{stem}.{ext}'
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')   # microseconds: no overwrite
        unique_filename = f'{request.user.id}_{timestamp}_{filename}'
        os.makedirs(settings.UPLOAD_ROOT, exist_ok=True)
        filepath = os.path.join(settings.UPLOAD_ROOT, unique_filename)

        with open(filepath, 'wb') as out:
            for chunk in file.chunks():
                out.write(chunk)

        try:
            check_zip(filepath)
        except ValueError as error:
            os.remove(filepath)
            return JsonResponse({'success': False, 'error': str(error)}, status=400)
        try:
            df = read_dataframe(filepath, ext)
        except Exception as read_error:
            os.remove(filepath)
            logger.exception('Error reading uploaded file')
            return JsonResponse({'success': False, 'error': 'Error reading file.'}, status=400)

        if df.empty:
            os.remove(filepath)
            return JsonResponse({'success': False, 'error': 'The uploaded file is empty'}, status=400)

        try:
            check_shape(df)
        except ValueError as error:
            os.remove(filepath)
            return JsonResponse({'success': False, 'error': str(error)}, status=400)

        info = analyze_dataframe(df)
        dataset = Dataset.objects.create(
            owner=request.user,
            filename=unique_filename,
            original_filename=filename,
            file_size=os.path.getsize(filepath),
            **info,
        )
        try:
            save_cache(dataset,clean_dataframe(df))
        except Exception:
            logger.exception('Could not write cache for dataset %s',dataset.pk)
        return JsonResponse({'success': True, 'data': dataset.to_dict()})

    except Exception as e:
        logger.exception('Fatal error in upload_file')
        return JsonResponse({'success': False, 'error': 'Error processing file.'}, status=500)


@login_required
@require_POST
def clean_dataset(request, dataset_id):
    """Rename and/or drop columns. Updates stored metadata only; the raw file
    on disk stays untouched, so Download still gives the original."""
    dataset, error = _owned_dataset(request, dataset_id)
    if error:
        return error
    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)

    try:
        rename_map = data.get('rename', {})   # {old_name: new_name}
        drop_cols = set(data.get('drop', []))

        columns = dataset.column_names
        data_types = dataset.data_types
        preview = dataset.preview_data
        stats = dataset.column_stats or {}

        def final_name(col):
            return (rename_map.get(col, col) or col).strip() or col

        kept = [c for c in columns if c not in drop_cols]
        new_columns = [final_name(c) for c in kept]

        if not new_columns:
            return JsonResponse({'success': False, 'error': 'Cannot drop every column'}, status=400)
        if len(new_columns) != len(set(new_columns)):
            return JsonResponse({'success': False,
                                 'error': 'Column names must be unique after rename'}, status=400)
        
        try:
            df = load_dataframe(dataset)
            df = df[kept]
            df.columns = new_columns
            save_cache(dataset, df)
        except Exception:
            logger.exception('Cache update failed for dataset %s', dataset.pk)
            delete_cache(dataset)
            
        dataset.column_names = new_columns
        dataset.data_types = {final_name(c): data_types.get(c) for c in kept}
        dataset.preview_data = [{final_name(c): row.get(c, '') for c in kept} for row in preview]
        dataset.column_stats = {final_name(c): stats[c] for c in kept if c in stats}
        dataset.columns = len(new_columns)
        dataset.save()

        return JsonResponse({'success': True, 'data': dataset.to_dict()})
    except Exception as e:
        logger.exception('Error cleaning dataset')
        return JsonResponse({'success': False, 'error': 'Error cleaning dataset.'}, status=500)


@login_required
@require_GET
def download_dataset(request, dataset_id):
    dataset, error = _owned_dataset(request, dataset_id)
    if error:
        return error
    filepath = os.path.join(settings.UPLOAD_ROOT, dataset.filename)
    if not filestore.restore(filepath):
        return JsonResponse({'error': 'File not found'}, status=404)
    if dataset.filename.lower().endswith('.csv'):
        with open(filepath, 'rb') as handle:
            body = safe_csv(handle.read())
        response = HttpResponse(body, content_type='application/octet-stream')
        response['Content-Disposition'] = content_disposition_header(True, dataset.original_filename)
        return response
    return FileResponse(open(filepath, 'rb'), as_attachment=True,
                        filename=dataset.original_filename,
                        content_type='application/octet-stream')


@login_required
@require_GET
def get_dataset_columns(request, dataset_id):
    dataset, error = _owned_dataset(request, dataset_id)
    if error:
        return error
    return JsonResponse({
        'success': True,
        'columns': dataset.column_names,
        'dataset_name': dataset.original_filename,
    })

@login_required
@require_POST
def dataset_data(request, dataset_id):
    """Aggregated data for the chart builder. Never returns raw full data."""
    dataset, error = _owned_dataset(request, dataset_id)
    if error:
        return error
    try:
        spec = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    try:
        if isinstance(spec, dict) and isinstance(spec.get('chart_type'), str) and spec['chart_type'] in SHAPE_TYPES:
            cfg = spec.get('config')   # new chart types: the server builds the query from type + columns
            spec = spec_from_chart(spec['chart_type'], cfg if isinstance(cfg, dict) else {})
        if isinstance(spec, dict) and 'filters' in spec:   # builder filters: never trust the raw list
            spec['filters'] = clean_filters(spec['filters'])
        result = run_query(load_dataframe(dataset), spec)
    except ValueError as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=400)
    except FileNotFoundError:
        return JsonResponse({'success': False, 'error': 'Dataset file is missing'}, status=404)
    except Exception as e:
        logger.exception('Error querying dataset %s', dataset_id)
        return JsonResponse({'success': False, 'error': 'Error querying data.'}, status=500)
    return JsonResponse({'success': True, **result})



@login_required
@require_GET
def get_dataset(request, dataset_id):
    dataset, error = _owned_dataset(request, dataset_id)
    if error:
        return error 
    return JsonResponse({'success': True, 'data': dataset.to_dict()})


@login_required
@require_GET
def chart_suggestions(request, dataset_id):
    dataset, error = _owned_dataset(request, dataset_id)
    if error:
        return error
    try:
        ideas = suggest(load_dataframe(dataset))
    except Exception:
        logger.exception('Suggestions failed for dataset %s', dataset.pk)
        ideas = []   # the page keeps its simple suggestions
    return JsonResponse({'success': True, 'ideas': ideas})


@login_required
@require_http_methods(['DELETE'])
def delete_dataset(request, dataset_id):
    """Deletes the dataset, its saved charts (cascade) and its files (signal)."""
    dataset, error = _owned_dataset(request, dataset_id)
    if error:
        return error
    charts_deleted = dataset.charts.count()
    dataset.delete()
    return JsonResponse({'success': True, 'charts_deleted': charts_deleted,
                         'message': 'Dataset deleted successfully!'})


ROWS_PAGE_MAX = 100


@login_required
@require_GET
def dataset_rows(request, dataset_id):
    """One page of the dataset for the 'View file' window: row numbers + values. Owner only."""
    dataset, error = _owned_dataset(request, dataset_id)
    if error:
        return error
    try:
        page = max(1, int(request.GET.get('page', 1)))
        size = max(1, min(int(request.GET.get('size', 50)), ROWS_PAGE_MAX))
    except ValueError:
        return JsonResponse({'success': False, 'error': 'Bad page'}, status=400)
    try:
        df = load_dataframe(dataset)
    except FileNotFoundError:
        return JsonResponse({'success': False, 'error': 'Dataset file is missing'}, status=404)
    except Exception as e:
        logger.exception('Error reading dataset %s', dataset_id)
        return JsonResponse({'success': False, 'error': 'Error reading data.'}, status=500)

    def cell(value):
        value = _py(value)
        return value[:200] if isinstance(value, str) else value

    def kind(col):
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            return 'date'
        return 'number' if pd.api.types.is_numeric_dtype(df[col]) else 'text'

    total = len(df)
    start = (page - 1) * size
    chunk = df.iloc[start:start + size]
    rows = [[start + i + 1] + [cell(v) for v in row]
            for i, row in enumerate(chunk.itertuples(index=False, name=None))]
    return JsonResponse({'success': True, 'columns': [str(c) for c in df.columns],
                         'types': {str(c): kind(c) for c in df.columns}, 'rows': rows,
                         'page': page, 'size': size, 'total': total,
                         'pages': max(1, -(-total // size))})