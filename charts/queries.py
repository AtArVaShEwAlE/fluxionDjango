from datasets.filters import clean_filters

def compact_filters(raw):
    """Filters from the builder ([{'c','v'}|{'c','min','max'}]) -> cleaned, saved the same compact way."""
    out = []
    for f in clean_filters(raw):
        if 'values' in f:
            out.append({'c': f['column'], 'v': f['values']})
        else:
            out.append({'c': f['column'], 'min': f['min'], 'max': f['max']})
    return out

def clean_y_axes(value):
    """List of unique, non-empty column names (order kept). Anything else -> []."""
    if not isinstance(value, list):
        return []
    cols = []
    for item in value:
        if isinstance(item, str) and item and item not in cols:
            cols.append(item)
    return cols

def spec_from_chart(chart_type, config):
    """Saved chart -> query spec. Adds the Customise row range (Rows from / to) to every chart."""
    spec = _spec_core(chart_type, config)
    if isinstance(config, dict) and config.get('calc_fields'):
        spec['calc'] = config['calc_fields']
    flt = clean_filters(config.get('filters')) if isinstance(config, dict) else []
    if flt:   # chart-level filters (Phase 29G); board slicers are added on top in charts/views.py
        spec['filters'] = flt
    options = config.get('chart_options') if isinstance(config, dict) else None
    if isinstance(options, dict):
        for key in ('row_from', 'row_to'):
            value = options.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                spec[key] = value
        if chart_type in ('line', 'area') and options.get('forecast'):
            spec['forecast'] = options['forecast']
    return spec


def _spec_core(chart_type, config):
    """Saved-chart config -> query spec. Old configs (only y_axis) keep rendering."""
    config = config or {}
    if chart_type in SHAPE_TYPES:
        return _shape_spec(chart_type, config)
    if chart_type == 'histogram':   # one numeric column, no Y
        x = config.get('x_axis')
        if not x:
            raise ValueError('Chart config is incomplete')
        return {'x': x, 'histogram': True}
    if chart_type in ('pie', 'doughnut'):
        x, y = config.get('label_column'), config.get('value_column')
        ys = [y] if y else []
    else:
        x = config.get('x_axis')
        ys = clean_y_axes(config.get('y_axes'))
        if not ys and config.get('y_axis'):
            ys = [config['y_axis']]
    if not x or not ys:
        raise ValueError('Chart config is incomplete')
    if chart_type == 'scatter':
        return {'x': x, 'series': [{'column': ys[0]}], 'raw': True}
    return {'x': x, 'series': [{'column': c, 'agg': 'sum'} for c in ys], 'sort': 'none'}


SHAPE_TYPES = {'influencers','boxplot', 'sankey', 'sunburst', 'marimekko', 'table', 'pivot', 'heatmap', 'stacked_area', 'bubble', 'waterfall', 'funnel', 'pareto', 'bullet',
               'dual_line', 'density', 'gantt', 'gauge', 'sparkline'}
NEEDS_TWO = {'bubble', 'bullet', 'dual_line', 'gantt'}


def _shape_spec(chart_type, config):
    """Phase 19 types. bubble: Y + size. bullet: actual + target. gantt: start + end."""
    x = config.get('x_axis')
    ys = clean_y_axes(config.get('y_axes'))
    if not ys and config.get('y_axis'):
        ys = [config['y_axis']]
    if chart_type in WIDGET_TYPES:
        return _widget_spec(chart_type, config, x, ys)
    if chart_type == 'influencers':   # X = the target number to explain
        if not x:
            raise ValueError('Chart config is incomplete')
        return {'shape': 'influencers', 'x': x}
    if chart_type == 'table':   # any columns, no X
        if not ys:
            raise ValueError('Chart config is incomplete')
        return {'shape': 'table', 'series': [{'column': c} for c in ys]}
    if chart_type == 'boxplot':   # X = groups, Y = numbers
        if not x or not ys:
            raise ValueError('Chart config is incomplete')
        return {'shape': 'boxplot', 'x': x, 'series': [{'column': ys[0]}]}
    if chart_type == 'sankey':   # X = source, Y1 = target, Y2 = value
        if not x or len(ys) < 2:
            raise ValueError('Chart config is incomplete')
        return {'shape': 'sankey', 'x': x, 'series': [{'column': ys[0]}, {'column': ys[1]}]}
    if chart_type in ('pivot', 'heatmap', 'sunburst', 'marimekko'):   # X = rows, Y1 = columns, Y2 = value
        if not x or len(ys) < 2:
            raise ValueError('Chart config is incomplete')
        agg = config.get('agg') if config.get('agg') in WIDGET_AGGS else 'sum'
        return {'shape': 'pivot', 'x': x, 'series': [{'column': ys[0]}, {'column': ys[1]}], 'agg': agg}   
    if chart_type == 'density':   # one or more number columns (old charts: the X column)
        cols = ys or ([x] if x else [])
        if not cols:
            raise ValueError('Chart config is incomplete')
        return {'shape': 'density', 'series': [{'column': c} for c in cols]}
    if not x:
        raise ValueError('Chart config is incomplete')
    if len(ys) < (2 if chart_type in NEEDS_TWO else 1):
        raise ValueError('Chart config is incomplete')
    if chart_type == 'stacked_area':
        return {'x': x, 'series': [{'column': c, 'agg': 'sum'} for c in ys], 'sort': 'none'}
    if chart_type in ('bullet', 'dual_line'):
        return {'x': x, 'series': [{'column': c, 'agg': 'sum'} for c in ys[:2]], 'sort': 'none'}
    if chart_type == 'funnel':
        return {'x': x, 'series': [{'column': ys[0], 'agg': 'sum'}], 'sort': 'value_desc'}
    if chart_type in ('waterfall', 'pareto'):
        return {'x': x, 'series': [{'column': ys[0], 'agg': 'sum'}], 'shape': chart_type}
    return {'x': x, 'series': [{'column': c} for c in ys[:2]], 'shape': chart_type}   # bubble, gantt


# ---------- Phase 20: widgets (gauge, sparkline) ----------
WIDGET_TYPES = {'gauge', 'sparkline'}
WIDGET_AGGS = ('sum', 'avg', 'count', 'min', 'max')
WIDGET_BUCKETS = ('none', 'day', 'week', 'month', 'quarter', 'year')


def _finite(value):
    """Finite number from a number or numeric text, else None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if n == n and abs(n) <= 1e15 else None   # drops NaN, inf and huge values


def widget_config(data):
    """Whitelist of the extra settings a gauge / sparkline saves in Chart.config. Bad values are dropped."""
    out = {}
    if data.get('agg') in WIDGET_AGGS:
        out['agg'] = data['agg']
    if data.get('bucket') in WIDGET_BUCKETS:
        out['bucket'] = data['bucket']
    for key in ('gauge_min', 'gauge_max'):
        n = _finite(data.get(key))
        if n is not None:
            out[key] = n
    return out


def _widget_spec(chart_type, config, x, ys):
    agg = config.get('agg') if config.get('agg') in WIDGET_AGGS else 'sum'
    bucket = config.get('bucket') if config.get('bucket') in WIDGET_BUCKETS else 'none'
    if not ys:
        raise ValueError('Chart config is incomplete')
    if chart_type == 'sparkline':
        if not x:
            raise ValueError('Chart config is incomplete')
        return {'x': x, 'series': [{'column': ys[0], 'agg': agg}], 'date_bucket': bucket, 'sort': 'x_asc'}
    return {'shape': 'gauge', 'series': [{'column': ys[0]}], 'agg': agg,
            'gauge_min': config.get('gauge_min'), 'gauge_max': config.get('gauge_max')}
