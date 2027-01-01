"""Turns a date column + one value column into actual + forecast series."""
import warnings

import pandas as pd

from .forecast import MIN_POINTS, forecast

PERIODS = (3, 6, 12)
# bucket: (pandas period code, values in one season)
BUCKETS = [('day', 'D', 7), ('week', 'W', 52), ('month', 'M', 12), ('quarter', 'Q', 4), ('year', 'Y', None)]


def _pick_bucket(dates):
    """Coarse enough for the data spacing, and for a long history coarser to cut noise."""
    days = pd.Series(dates.dt.normalize().unique()).sort_values()
    gap = days.diff().median().days if len(days) > 1 else 1
    span = (days.iloc[-1] - days.iloc[0]).days
    by_gap = 4 if gap >= 300 else 3 if gap >= 80 else 2 if gap >= 25 else 1 if gap >= 6 else 0
    by_span = 2 if span >= 270 else 1 if span >= 70 else 0
    return BUCKETS[max(by_gap, by_span)], gap


def group_periods(dates, values, bucket, code, agg, gap):
    """One value per period with no holes; half-filled first and last periods are dropped from totals."""
    how = {'avg': 'mean'}.get(agg, agg)
    grouped = values.groupby(dates.dt.to_period(code)).agg(how).sort_index()
    # a half month at the start or end looks like a sudden drop
    if agg in ('sum', 'count') and bucket != 'day' and len(grouped) > 2:
        slack = pd.Timedelta(days=max(gap, 1))
        if dates.max() < grouped.index[-1].end_time - slack:
            grouped = grouped.iloc[:-1]
        if dates.min() > grouped.index[0].start_time + slack:
            grouped = grouped.iloc[1:]
    full = grouped.reindex(pd.period_range(grouped.index[0], grouped.index[-1], freq=grouped.index.freq))
    return full.fillna(0) if agg in ('sum', 'count') else full.interpolate()


def run_forecast(df, x, spec):
    periods = spec.get('forecast')
    if periods not in PERIODS:
        raise ValueError('Forecast length must be 3, 6 or 12')
    items = spec.get('series')
    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        raise ValueError('Forecast works with one Y column')
    column, agg = items[0].get('column'), items[0].get('agg') or 'sum'
    if column not in df.columns:
        raise ValueError(f'Unknown column: {column}')
    if agg not in ('sum', 'avg', 'count', 'min', 'max'):
        raise ValueError(f'Bad aggregation: {agg}')
    if pd.api.types.is_numeric_dtype(df[x]):
        raise ValueError('Forecast needs a date column on the X axis')

    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        dates = pd.to_datetime(df[x], errors='coerce')
    values = df[column] if agg == 'count' else pd.to_numeric(df[column], errors='coerce')
    keep = dates.notna() & values.notna()
    dates, values = dates[keep], values[keep]
    if len(dates) == 0 or keep.sum() < len(df) * 0.5:
        raise ValueError('Forecast needs a date column on the X axis and numbers on the Y axis')

    (bucket, code, season), gap = _pick_bucket(dates)
    full = group_periods(dates, values, bucket, code, agg, gap)
    if len(full) < MIN_POINTS:
        raise ValueError(f'Forecast needs at least {MIN_POINTS} {bucket}s of data; this file has {len(full)}')

    result = forecast(full.to_numpy(), periods, season)
    n = len(result['values'])
    past = [round(float(v), 4) for v in full]
    future = pd.period_range(full.index[-1] + 1, periods=n, freq=full.index.freq)
    blank = [None] * (len(past) - 1)
    last = past[-1]   # the dashed line and the range start at the last real point

    def series(name, role, data):
        return {'name': name, 'column': name, 'agg': agg, 'role': role, 'values': data}

    def label(period):
        return str(period.start_time.date()) if code == 'W' else str(period)

    return {
        'labels': [label(p) for p in full.index] + [label(p) for p in future],
        'series': [series(column, 'actual', past + [None] * n),
                   series('Forecast' if result['error_pct'] is None else f"Forecast (test error {result['error_pct']}%)", 'forecast', blank + [last] + result['values']),
                   series('Low estimate', 'low', blank + [last] + result['low']),
                   series('High estimate', 'high', blank + [last] + result['high'])],
        'meta': {'mode': 'grouped', 'rows_in': len(df), 'x': x, 'date_bucket': bucket, 'groups': len(past) + n,
                 'truncated': False, 'other': False,
                 'forecast': {'method': result['method'], 'error_pct': result['error_pct'], 'periods': n}},
    }
