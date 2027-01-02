"""Why did a total change? Compare the last two full periods and find which groups caused it."""
import pandas as pd
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from core.limits import limit
from .models import Dataset
from .services import load_dataframe
from .suggest import NOT_ADDITIVE, profile

PERIODS = {'M': 'month', 'W': 'week', 'D': 'day'}


def explain(df, value=None):
    dates, nums, cats = profile(df)
    values = [n for n in nums if not NOT_ADDITIVE.search(str(n))]
    if not dates or not values:
        raise ValueError('This needs a date column and a number column that can be added (for example Sales).')
    values.sort(key=lambda n: -abs(float(nums[n].sum())))   # biggest column first, usually the main measure
    if value not in values:
        value = values[0]
    date = next(iter(dates))
    d = pd.DataFrame({'when': pd.to_datetime(dates[date], errors='coerce'), 'value': nums[value]})
    for col, series in cats.items():
        d[f'c:{col}'] = series.fillna('(empty)')
    d = d.dropna(subset=['when', 'value'])

    for code, word in PERIODS.items():
        period = d.when.dt.to_period(code)
        found = sorted(period.unique())
        # the newest period is left out when the data stops before its end
        if found and found[-1].end_time.normalize() > d.when.max().normalize():
            found = found[:-1]
        if len(found) >= 3 or (code == 'D' and len(found) >= 2):
            break
    if len(found) < 2:
        raise ValueError('This needs at least two full periods of data.')
    before, after = d[period == found[-2]], d[period == found[-1]]
    old, new = float(before.value.sum()), float(after.value.sum())
    change = new - old

    drivers = []
    for col in cats:
        key = f'c:{col}'
        delta = after.groupby(key).value.sum().sub(before.groupby(key).value.sum(), fill_value=0)
        same_way = delta[delta * change > 0].sort_values(key=abs, ascending=False)
        if same_way.empty:
            continue
        # a good explanation: one group holds much of the movement
        focus = abs(same_way.iloc[0]) / delta.abs().sum()
        drivers.append({'column': str(col), 'focus': float(focus),
                        'groups': [{'name': str(k), 'change': float(v)} for k, v in same_way.head(3).items()]})
    drivers.sort(key=lambda x: -x['focus'])

    # total = rows x average, so the change splits exactly into these two parts
    n0, n1 = len(before), len(after)
    avg0 = old / n0 if n0 else 0
    rows_effect = (n1 - n0) * avg0
    return {'value': str(value), 'values': [str(v) for v in values], 'period': PERIODS[code],
            'before': str(found[-2]), 'after': str(found[-1]), 'old': old, 'new': new,
            'change': change, 'percent': change / abs(old) * 100 if old else None,
            'rows': [n0, n1], 'rows_effect': rows_effect, 'average_effect': change - rows_effect,
            'drivers': drivers[:3]}


@login_required
@require_GET
@limit('why_change', 60)
def why_change(request, dataset_id):
    dataset = Dataset.objects.filter(pk=dataset_id, owner=request.user).first()
    if dataset is None:
        return JsonResponse({'success': False, 'error': 'Dataset not found.'}, status=404)
    try:
        result = explain(load_dataframe(dataset), request.GET.get('value'))
    except (ValueError, OSError) as error:
        return JsonResponse({'success': False, 'error': str(error)}, status=400)
    return JsonResponse({'success': True, **result})
