"""Data blending: join two of the user's datasets on a key column and save the result as a new dataset."""
import json
from datetime import datetime

import pandas as pd
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods

from core.limits import limit
from .models import Dataset
from .services import load_dataframe
from .sheets import _cache, _store

MAX_ROWS = 200_000


def _keys(series):
    """Compare keys as text, so 1, 1.0 and " 1 " match."""
    def text(value):
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        return str(value).strip()
    return series.map(text, na_action='ignore')


def join(left, right, left_key, right_key, how):
    if left_key not in left.columns or right_key not in right.columns:
        raise ValueError('Select a key column from each dataset.')
    a = left.assign(_key=_keys(left[left_key]))
    b = right.assign(_key=_keys(right[right_key])).dropna(subset=['_key']).drop(columns=[right_key])
    # count first: repeated keys on both sides can make a very large result
    matches = a['_key'].map(b['_key'].value_counts()).fillna(0)
    if not matches.sum():
        raise ValueError('No key values match.')
    total = int((matches.clip(lower=1) if how == 'left' else matches).sum())
    if total > MAX_ROWS:
        raise ValueError(f'The result has {total} rows. The limit is {MAX_ROWS}. Use a key with fewer repeats.')
    return a.merge(b, on='_key', how=how, suffixes=('', ' (2)')).drop(columns=['_key'])


@login_required
@require_http_methods(['GET', 'POST'])
@limit('blend', 20)
def blend(request):
    mine = Dataset.objects.filter(owner=request.user)
    if request.method == 'GET':
        return JsonResponse({'datasets': [{'id': d.id, 'name': d.original_filename,
                                           'columns': d.column_names} for d in mine]})
    try:
        data = json.loads(request.body)
        left = mine.get(pk=int(data['left']))
        right = mine.get(pk=int(data['right']))
        how = 'left' if data.get('how') == 'left' else 'inner'
        name = str(data.get('name') or '').strip()[:100] or 'Blended data'
        df = join(load_dataframe(left), load_dataframe(right), data['left_key'], data['right_key'], how)
        body = df.to_csv(index=False).encode('utf-8')
        if len(body) > settings.MAX_UPLOAD_SIZE:
            raise ValueError('The result is larger than 16 MB.')
        stored = f'{request.user.id}_{datetime.now():%Y%m%d_%H%M%S_%f}_blend.csv'
        df, info = _store(body, stored)
    except Dataset.DoesNotExist:
        return JsonResponse({'error': 'Dataset not found.'}, status=404)
    except (KeyError, TypeError, json.JSONDecodeError):
        return JsonResponse({'error': 'Select two datasets and their key columns.'}, status=400)
    except (ValueError, OSError) as error:
        return JsonResponse({'error': str(error)}, status=400)
    dataset = Dataset.objects.create(owner=request.user, filename=stored, original_filename=f'{name}.csv',
                                     file_size=len(body), **info)
    _cache(dataset, df)
    return JsonResponse({'id': dataset.id, 'rows': dataset.rows})
