"""Save the forecast of a chart as a new dataset the person can chart, share or download."""
import json
import logging
from datetime import datetime

import pandas as pd
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from core.limits import limit
from .filters import clean_filters
from .models import Dataset
from .services import load_dataframe, run_query
from .sheets import _cache, _store

logger = logging.getLogger(__name__)


def forecast_table(result):
    """Chart series -> one row per period, marked actual or forecast."""
    values = {s['role']: s for s in result['series']}
    rows = []
    for i, label in enumerate(result['labels']):
        actual = values['actual']['values'][i]
        kind = 'forecast' if actual is None else 'actual'
        rows.append({
            'Period': label,
            values['actual']['column']: values['forecast']['values'][i] if actual is None else actual,
            'Type': kind,
            'Low estimate': values['low']['values'][i] if actual is None else None,
            'High estimate': values['high']['values'][i] if actual is None else None,
        })
    return pd.DataFrame(rows)


@login_required
@require_POST
@limit('forecast_save', 20)
def save_forecast(request, dataset_id):
    try:
        source = Dataset.objects.get(pk=dataset_id, owner=request.user)
        data = json.loads(request.body)
        spec = data['spec']
        if not isinstance(spec, dict) or not spec.get('forecast'):
            raise ValueError('Turn on Forecast first.')
        spec.pop('shape', None)
        if 'filters' in spec:   # never trust the raw list
            spec['filters'] = clean_filters(spec['filters'])
        table = forecast_table(run_query(load_dataframe(source), spec))
        name = str(data.get('name') or '').strip()[:100] or 'Forecast'
        body = table.to_csv(index=False).encode('utf-8')
        if len(body) > settings.MAX_UPLOAD_SIZE:
            raise ValueError('The result is larger than 16 MB.')
        stored = f'{request.user.id}_{datetime.now():%Y%m%d_%H%M%S_%f}_forecast.csv'
        df, info = _store(body, stored)
    except Dataset.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Dataset not found.'}, status=404)
    except (KeyError, TypeError, json.JSONDecodeError):
        return JsonResponse({'success': False, 'error': 'Invalid request.'}, status=400)
    except (ValueError, OSError) as error:
        return JsonResponse({'success': False, 'error': str(error)}, status=400)
    dataset = Dataset.objects.create(owner=request.user, filename=stored, original_filename=f'{name}.csv',
                                     file_size=len(body), **info)
    _cache(dataset, df)
    return JsonResponse({'success': True, 'id': dataset.id, 'name': dataset.original_filename, 'rows': dataset.rows})
