"""Compare datasets by date, and summarise the trend of one dataset."""
import json
import warnings
from datetime import datetime

import pandas as pd
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from core.limits import limit
from .forecast_series import BUCKETS, _pick_bucket, group_periods
from .models import Dataset
from .services import load_dataframe
from .sheets import _cache, _store
from .trends import describe, relations, facts


def _dates(series):
    if pd.api.types.is_numeric_dtype(series):
        return None
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        dates = pd.to_datetime(series, errors='coerce')
    return dates if dates.notna().mean() > 0.8 else None


def _column_kinds(df):
    dates = [c for c in df.columns if _dates(df[c]) is not None]
    numbers = [c for c in df.columns if c not in dates and pd.api.types.is_numeric_dtype(df[c])]
    return dates, numbers


def _frame(request, dataset_id):
    return Dataset.objects.get(pk=dataset_id, owner=request.user)


def combine(parts):
    """parts: list of (name, dates, values). Returns one table on a shared period, and the period name."""
    picks = [_pick_bucket(dates) for _, dates, _ in parts]
    level = max(BUCKETS.index(bucket) for bucket, _ in picks)
    bucket, code, _ = BUCKETS[level]
    columns = {}
    for (name, dates, values), (_, gap) in zip(parts, picks):
        series = group_periods(dates, values, bucket, code, 'sum', gap)
        series.index = [str(p.start_time.date()) if code == 'W' else str(p) for p in series.index]
        columns[name] = series
    return pd.DataFrame(columns).sort_index(), bucket


def _fail(message, status=400):
    return JsonResponse({'success': False, 'error': message}, status=status)


@login_required
def columns(request, dataset_id):
    try:
        dates, numbers = _column_kinds(load_dataframe(_frame(request, dataset_id)))
    except Dataset.DoesNotExist:
        return _fail('Dataset not found.', 404)
    except (ValueError, OSError) as error:
        return _fail(str(error))
    return JsonResponse({'success': True, 'dates': dates, 'numbers': numbers})


@login_required
def trend(request, dataset_id):
    try:
        df = load_dataframe(_frame(request, dataset_id))
        dates, numbers = _column_kinds(df)
        if not dates or not numbers:
            return _fail('A trend needs a date column and a number column.')
        lines, note, cards = [], '', []
        for column in numbers[:4]:
            parsed, values = _dates(df[dates[0]]), pd.to_numeric(df[column], errors='coerce')
            keep = parsed.notna() & values.notna()
            table, bucket = combine([(column, parsed[keep], values[keep])])
            note = f'Totals for each {bucket}, by {dates[0]}.'
            lines += describe(column, table[column])
            card = facts(column, table[column])
            if card:
                cards.append(card)
    except Dataset.DoesNotExist:
        return _fail('Dataset not found.', 404)
    except (ValueError, OSError, IndexError) as error:
        return _fail(str(error))
    return JsonResponse({'success': True, 'lines': [note] + lines, 'note': note, 'cards': cards})


@login_required
@require_POST
@limit('compare', 20)
def compare(request):
    try:
        data = json.loads(request.body)
        items = data['items']
        if not isinstance(items, list) or not 2 <= len(items) <= 5:
            raise ValueError('Choose 2 to 5 datasets.')
        parts = []
        for item in items:
            dataset = _frame(request, int(item['id']))
            df = load_dataframe(dataset)
            if item['date'] not in df.columns or item['value'] not in df.columns:
                raise ValueError('Choose a date column and a number column for each dataset.')
            dates, values = _dates(df[item['date']]), pd.to_numeric(df[item['value']], errors='coerce')
            if dates is None:
                raise ValueError(f"{item['date']} is not a date column.")
            keep = dates.notna() & values.notna()
            if not keep.any():
                raise ValueError(f"{item['value']} has no numbers.")
            name = f"{item['value']} ({dataset.original_filename.rsplit('.', 1)[0]})"[:80]
            while name in [p[0] for p in parts]:
                name += ' 2'
            parts.append((name, dates[keep], values[keep]))
        table, bucket = combine(parts)
        if len(table.dropna()) < 2:
            raise ValueError('These datasets do not cover the same dates.')
        lines = [f'Totals for each {bucket}.']
        for name in table.columns:
            lines += describe(name, table[name])
        lines += relations(table)
        if data.get('index') is True:   # every line starts at 100, so different sizes can be compared
            first = table.dropna().iloc[0]
            if (first == 0).any():
                raise ValueError('Cannot start at 100: a first value is zero.')
            table = (table / first * 100).round(2)
        body = table.rename_axis('Period').reset_index().to_csv(index=False).encode('utf-8')
        if len(body) > settings.MAX_UPLOAD_SIZE:
            raise ValueError('The result is larger than 16 MB.')
        stored = f'{request.user.id}_{datetime.now():%Y%m%d_%H%M%S_%f}_compare.csv'
        df, info = _store(body, stored)
    except Dataset.DoesNotExist:
        return _fail('Dataset not found.', 404)
    except (KeyError, TypeError, json.JSONDecodeError):
        return _fail('Invalid request.')
    except (ValueError, OSError) as error:
        return _fail(str(error))
    name = str(data.get('name') or '').strip()[:100] or 'Comparison'
    saved = Dataset.objects.create(owner=request.user, filename=stored, original_filename=f'{name}.csv',
                                   file_size=len(body), **info)
    _cache(saved, df)
    return JsonResponse({'success': True, 'id': saved.id, 'lines': lines})
