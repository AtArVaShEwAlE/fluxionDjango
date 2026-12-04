cd E:\fluxion_django
function Swap($path, $old, $new) {
    $full = (Resolve-Path $path).Path
    $text = [System.IO.File]::ReadAllText($full)
    $nl = if ($text.Contains("`r`n")) { "`r`n" } else { "`n" }
    $old = $old -replace "`r?`n", $nl
    $new = $new -replace "`r?`n", $nl
    if ($text.Contains($new)) { "SKIP  $path  (already applied)"; return }
    $n = ([regex]::Matches($text, [regex]::Escape($old))).Count
    if ($n -ne 1) { $head = $old.Substring(0, [Math]::Min(45, $old.Length)).Trim(); "SKIP  $path  (matches: $n)  $head"; return }
    [System.IO.File]::WriteAllText($full, $text.Replace($old, $new), (New-Object System.Text.UTF8Encoding($false)))
    "OK    $path"
}
function Rx($path, $pattern, $replacement, $marker) {
    $full = (Resolve-Path $path).Path
    $text = [System.IO.File]::ReadAllText($full)
    $nl = if ($text.Contains("`r`n")) { "`r`n" } else { "`n" }
    $replacement = $replacement -replace "`r?`n", $nl
    if ($text.Contains($marker)) { "SKIP  $path  (already applied)"; return }
    $n = [regex]::Matches($text, $pattern).Count
    if ($n -ne 1) { "SKIP  $path  (matches: $n)  regex"; return }
    [System.IO.File]::WriteAllText($full, [regex]::Replace($text, $pattern, $replacement.Replace('$', '$$')), (New-Object System.Text.UTF8Encoding($false)))
    "OK    $path"
}
Swap 'charts\options.py' @'
import re

'@ @'
import math
import re

'@
Swap 'charts\options.py' @'
MAX_LAST_N = 200
'@ @'
MAX_LAST_N = 200
MAX_ROW = 10_000_000
'@
Swap 'charts\options.py' @'
    colors = _colors(raw.get('series_colors'))
'@ @'
    for key in ('row_from', 'row_to'):   # Customise: Rows from / to (1-based row numbers)
        value = raw.get(key)
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= MAX_ROW:
            out[key] = value
    if 'row_from' in out and 'row_to' in out and out['row_to'] < out['row_from']:
        del out['row_to']
    for key in ('x_min', 'x_max'):   # density: value range
        value = raw.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and abs(value) <= 1e15:
            out[key] = float(value)
    colors = _colors(raw.get('series_colors'))
'@
Swap 'charts\queries.py' @'
def spec_from_chart(chart_type, config):
'@ @'
def spec_from_chart(chart_type, config):
    """Saved chart -> query spec. Adds the Customise row range (Rows from / to) to every chart."""
    spec = _spec_core(chart_type, config)
    options = config.get('chart_options') if isinstance(config, dict) else None
    if isinstance(options, dict):
        for key in ('row_from', 'row_to'):
            value = options.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                spec[key] = value
    return spec


def _spec_core(chart_type, config):
'@
Swap 'charts\queries.py' @'
    if not x:
        raise ValueError('Chart config is incomplete')
    if chart_type == 'density':
        return {'x': x, 'shape': 'density'}
'@ @'
    if chart_type == 'density':   # one or more number columns (old charts: the X column)
        cols = ys or ([x] if x else [])
        if not cols:
            raise ValueError('Chart config is incomplete')
        return {'shape': 'density', 'series': [{'column': c} for c in cols]}
    if not x:
        raise ValueError('Chart config is incomplete')
'@
Swap 'datasets\services.py' @'
def run_query(df, spec):
'@ @'
def _row_range(df, spec):
    """Customise 'Rows from / to': 1-based row numbers, inclusive. Missing side = start / end."""
    def num(value):
        if value is None or isinstance(value, bool):
            return None
        try:
            n = int(value)
        except (TypeError, ValueError):
            return None
        return n if n >= 1 else None

    start, end = num(spec.get('row_from')), num(spec.get('row_to'))
    if start is None and end is None:
        return df
    if start is not None and end is not None and end < start:
        raise ValueError('Rows: "to" must be at least "from"')
    return df.iloc[(start or 1) - 1:end]


def run_query(df, spec):
'@
Swap 'datasets\services.py' @'
    if spec.get('shape') == 'gauge':   # a gauge has no X, so it runs before the X check
'@ @'
    df = _row_range(df, spec)   # Customise: Rows from / to

    if spec.get('shape') in ('gauge', 'density'):   # no single X column, so these run before the X check
'@
Rx 'datasets\shapes.py' @'
(?s)def _density\(df, x, spec\):.*?(?=\n\n\ndef _gantt\()
'@ @'
def _density(df, x, spec):
    """Smooth distribution of one or more numeric columns on a shared grid."""
    series = spec.get('series')
    cols = []
    if isinstance(series, list) and series:
        for item in series[:MAX_DENSITY_COLUMNS]:
            col = item.get('column') if isinstance(item, dict) else None
            if not isinstance(col, str) or col not in df.columns:
                raise ValueError(f'Unknown column: {col}')
            cols.append(col)
    elif isinstance(x, str) and x in df.columns:
        cols = [x]
    if not cols:
        raise ValueError('Choose at least one number column')
    samples, used, sampled = [], {}, False
    for col in cols:
        arr = _numeric(df, col).to_numpy()
        arr = arr[np.isfinite(arr)]
        if len(arr) < 2:
            raise ValueError(f"Column '{col}' needs at least 2 numbers for a density plot")
        used[col] = len(arr)
        if len(arr) > MAX_DENSITY_SAMPLE:
            arr = np.random.default_rng(0).choice(arr, MAX_DENSITY_SAMPLE, replace=False)
            sampled = True
        samples.append(arr)
    widths = []
    for col, arr in zip(cols, samples):
        std = float(arr.std(ddof=1))
        q75, q25 = np.percentile(arr, [75, 25])
        iqr = float(q75 - q25)
        spread = min(std, iqr / 1.34) if iqr > 0 else std
        if not np.isfinite(spread) or spread <= 0:
            raise ValueError(f"Column '{col}' needs at least 2 different values for a density plot")
        widths.append(0.9 * spread * len(arr) ** -0.2)   # Silverman's rule of thumb
    low = min(float(a.min()) - 3 * b for a, b in zip(samples, widths))
    high = max(float(a.max()) + 3 * b for a, b in zip(samples, widths))
    grid = np.linspace(low, high, DENSITY_POINTS)
    out = []
    for col, arr, bw in zip(cols, samples, widths):
        z = (grid[:, None] - arr[None, :]) / bw
        dens = np.exp(-0.5 * z * z).sum(axis=1) / (len(arr) * bw * np.sqrt(2 * np.pi))
        out.append({'name': col, 'column': col, 'agg': 'density', 'values': [_sig(d) for d in dens]})
    return {
        'labels': [_sig(g) for g in grid],
        'series': out,
        'meta': {'mode': 'density', 'rows_in': len(df), 'x': cols[0], 'columns': cols,
                 'values_used': used[cols[0]], 'sampled': sampled, 'bandwidth': _sig(widths[0])},
    }
'@ 'MAX_DENSITY_COLUMNS):'
Swap 'datasets\shapes.py' @'
MAX_DENSITY_SAMPLE = 5000
'@ @'
MAX_DENSITY_SAMPLE = 5000
MAX_DENSITY_COLUMNS = 6
'@
Swap 'datasets\views.py' @'
from charts.queries import SHAPE_TYPES, spec_from_chart
'@ @'
from charts.queries import SHAPE_TYPES, spec_from_chart
from .services import _py
import pandas as pd
'@
Swap 'datasets\views.py' @'
                         'message': 'Dataset deleted successfully!'})
'@ @'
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
        return JsonResponse({'success': False, 'error': f'Error reading data: {e}'}, status=500)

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
'@
Swap 'datasets\urls.py' @'
    path('get-dataset/<int:dataset_id>', views.get_dataset, name='get_dataset'),
'@ @'
    path('get-dataset/<int:dataset_id>', views.get_dataset, name='get_dataset'),
    path('dataset-rows/<int:dataset_id>', views.dataset_rows, name='dataset_rows'),
'@
Swap 'static\js\chart_extras.js' @'
    const TOPN_OK = ['bar', 'hbar', 'pie', 'doughnut', 'stacked', 'combo'];
'@ @'
    const TOPN_OK = ['bar', 'hbar', 'pie', 'doughnut', 'stacked', 'combo', 'funnel'];
'@
Swap 'static\js\chart_extras.js' @'
    const LAST_OK = ['line', 'area', 'scatter'];
'@ @'
    const LAST_OK = ['line', 'area', 'scatter', 'stacked_area', 'dual_line', 'sparkline'];
'@
Swap 'static\js\chart_extras.js' @'
    function prepare(result, type, o) {
        o = o || {};
'@ @'
    // Show-top-N for the newer chart types (they are not "sort by the first series" charts)
    const TIER_TOP = ['gantt', 'bubble', 'stacked_area'];
    function prepareTier(result, type, o) {
        const n = o.top_n;
        if (!n || !result || !Array.isArray(result.series) || !result.series.length) return result;
        const num = v => (typeof v === 'number' && Number.isFinite(v) ? v : 0);
        const keep = idxs => Object.assign({}, result, {
            labels: idxs.map(i => result.labels[i]),
            series: result.series.map(s => Object.assign({}, s, { values: idxs.map(i => s.values[i]) }))
        });
        if (type === 'gantt') {   // first N tasks (already in start order)
            return result.labels.length > n ? keep(Array.from({ length: n }, (_, i) => i)) : result;
        }
        if (type === 'bubble') {   // the N biggest bubbles, original order kept
            if (result.labels.length <= n) return result;
            const sizes = (result.series[1] || { values: [] }).values;
            const order = Array.from({ length: result.labels.length }, (_, i) => i)
                .sort((a, b) => num(sizes[b]) - num(sizes[a])).slice(0, n).sort((a, b) => a - b);
            return keep(order);
        }
        if (result.series.length <= n) return result;   // stacked area: keep the N series with the biggest totals
        const total = s => s.values.reduce((sum, v) => sum + num(v), 0);
        const best = result.series.map((s, i) => i).sort((a, b) => total(result.series[b]) - total(result.series[a])).slice(0, n).sort((a, b) => a - b);
        return Object.assign({}, result, { series: best.map(i => result.series[i]) });
    }

    function prepare(result, type, o) {
        o = o || {};
        if (TIER_TOP.indexOf(type) !== -1) result = prepareTier(result, type, o);
'@
Swap 'static\js\chart_extras.js' @'
                series: result.series.map(s => ({ column: s.column, values: s.values.slice(from) }))
'@ @'
                series: result.series.map(s => Object.assign({}, s, { values: s.values.slice(from) }))
'@
Swap 'static\js\chart_tier_a.js' @'
datasets: [bar('Increase', up, pal[0]), bar('Decrease', down, RED), bar('Total', total, pal[2] || INK)] },
'@ @'
datasets: [bar('Increase', up, (o.series_colors || [])[0] || pal[0]), bar('Decrease', down, (o.series_colors || [])[1] || RED), bar('Total', total, (o.series_colors || [])[2] || '#334155')] },
'@
Rx 'static\js\chart_tier_a.js' @'
(?s)    // ---------- density ----------.*?(?=\n    // ---------- Gantt ----------)
'@ @'
    // ---------- density (one or more columns on a shared grid) ----------
    function density(result, name, opts, o) {
        const k = K();
        const pal = k.palette(name, o.series_colors);
        const curve = o.smooth === false ? 0 : 0.4;
        const multi = result.series.length > 1;
        const xName = multi ? 'Value' : ((result.meta && result.meta.x) || result.series[0].column);
        const has = v => v !== undefined && v !== null && Number.isFinite(Number(v));
        const datasets = result.series.map(function (s, i) {
            const c = pal[i % pal.length];
            const pts = result.labels.map((x, j) => ({ x: Number(x), y: s.values[j] }));
            return Object.assign({ label: s.column, data: pts }, k.lineStyle(c, curve, 100, true),
                { pointRadius: 0, pointHoverRadius: 5, pointHitRadius: 10 });
        });
        const xScale = { type: 'linear', grid: k.noGrid, border: k.noBorder,
            ticks: Object.assign({}, k.tick(), { callback: v => numText(v) }), title: axisTitle(xName) };
        if (has(o.x_min)) xScale.min = Number(o.x_min);   // Customise: value range
        if (has(o.x_max)) xScale.max = Number(o.x_max);
        return shell(result, opts, {
            type: 'line',
            data: { datasets: datasets },
            legend: multi,
            interaction: { mode: 'nearest', axis: 'x', intersect: false },
            tooltip: k.tooltip({
                title: items => (items.length ? xName + ': ' + numText(items[0].parsed.x) : ''),
                label: ctx => ' ' + (ctx.dataset.label || 'Density') + ': ' + Number(ctx.parsed.y.toPrecision(3))
            }),
            scales: {
                x: xScale,
                y: { beginAtZero: true, grid: k.grid, border: k.noBorder, ticks: Object.assign({}, k.tick(), { callback: v => numText(v) }), title: axisTitle('Density') }
            }
        });
    }
'@ 'o.x_min'
Swap 'static\js\chart_options.js' @'
    const TOPN_OK = ['bar', 'hbar', 'pie', 'doughnut', 'stacked', 'combo'];
'@ @'
    const TOPN_OK = ['bar', 'hbar', 'pie', 'doughnut', 'stacked', 'combo', 'funnel', 'gantt', 'bubble', 'stacked_area'];
'@
Swap 'static\js\chart_options.js' @'
    const LAST_OK = ['line', 'area', 'scatter'];
'@ @'
    const LAST_OK = ['line', 'area', 'scatter', 'stacked_area', 'dual_line', 'sparkline'];
'@
Swap 'static\js\chart_options.js' @'
    function renderColors() {
'@ @'
    // colour shown in a picker before the user changes it (matches what the chart really uses)
    function defaultColor(i, pal) {
        const type = cfg.getType();
        if (type === 'waterfall') return [pal[0], '#E5484D', '#334155'][i] || pal[0];
        if ((type === 'pareto' || type === 'dual_line') && i === 1) return '#F59E0B';
        return pal[i % pal.length];
    }

    function renderColors() {
'@
Swap 'static\js\chart_options.js' @'
            input.value = toHex(custom[i] || pal[i % pal.length]);
'@ @'
            input.value = toHex(custom[i] || defaultColor(i, pal));
'@
Swap 'static\js\chart_options.js' @'
        show('spark', type === 'sparkline');
'@ @'
        show('spark1', type === 'sparkline');
        show('spark2', type === 'sparkline');
        show('spark3', type === 'sparkline');
        show('xrange', type === 'density');
'@
Swap 'static\js\chart_options.js' @'
        $('optSparkMinMax').checked = state.spark_minmax === true;
'@ @'
        $('optSparkMinMax').checked = state.spark_minmax === true;
        $('optRowFrom').value = state.row_from || '';
        $('optRowTo').value = state.row_to || '';
        $('optXMin').value = state.x_min === undefined ? '' : state.x_min;
        $('optXMax').value = state.x_max === undefined ? '' : state.x_max;
'@
Swap 'static\js\chart_options.js' @'
        unflag('optSparkHeader', 'spark_header');
'@ @'
        unflag('optSparkHeader', 'spark_header');
        const readRow = (id, key) => { const v = parseInt($(id).value, 10); if (Number.isFinite(v) && v >= 1) state[key] = v; else delete state[key]; };
        listen('optRowFrom', 'change', () => readRow('optRowFrom', 'row_from'));
        listen('optRowTo', 'change', () => readRow('optRowTo', 'row_to'));
        const readRange = (id, key) => { const el = $(id); const v = Number(el.value); if (el.value !== '' && Number.isFinite(v)) state[key] = v; else delete state[key]; };
        listen('optXMin', 'change', () => readRange('optXMin', 'x_min'));
        listen('optXMax', 'change', () => readRange('optXMax', 'x_max'));
'@
Swap 'static\js\create_chart.js' @'
let lastResult = null;   // last server result: option changes re-render without a refetch
'@ @'
let lastResult = null;   // last server result: option changes re-render without a refetch
let lastRowKey = '';     // row range of that result: a new range needs a new fetch

function rowKey() {
    const o = (window.FluxionOptionsPanel && FluxionOptionsPanel.get()) || {};
    return (o.row_from || '') + '-' + (o.row_to || '');
}
'@
Swap 'static\js\create_chart.js' @'
    if (lastResult && currentChart) createChart(lastResult);
'@ @'
    if (lastResult && currentChart) {
        if (rowKey() !== lastRowKey) handleUpdateChart();   // row range changed: ask the server again
        else createChart(lastResult);
    }
'@
Swap 'static\js\create_chart.js' @'
async function fetchChartData() {
'@ @'
async function fetchChartData() {
    lastRowKey = rowKey();
'@
Swap 'static\js\create_chart.js' @'
function buildQuerySpec() {
'@ @'
function buildQuerySpec() {
    const spec = buildQuerySpecCore();
    const o = (window.FluxionOptionsPanel && FluxionOptionsPanel.get()) || {};
    if (spec.chart_type) {   // the server builds the query: send the Customise options too (row range)
        spec.config.chart_options = o;
    } else {
        if (o.row_from) spec.row_from = o.row_from;
        if (o.row_to) spec.row_to = o.row_to;
    }
    return spec;
}

function buildQuerySpecCore() {
'@
Swap 'static\js\create_chart.js' @'
    xAxisSelect.closest('.field-group').style.display = FluxionTypes.noX(selectedChartType) ? 'none' : 'block';
'@ @'
    xAxisSelect.closest('.field-group').style.display = (FluxionTypes.noX(selectedChartType) || FluxionTypes.usesLabelValue(selectedChartType)) ? 'none' : 'block';
'@
Swap 'static\js\create_chart.js' @'
        isValid = xAxisSelect.value !== '' && ys.length > 0 && ys.every(c => c !== '') && new Set(ys).size === ys.length;
'@ @'
        isValid = (FluxionTypes.noX(selectedChartType) || xAxisSelect.value !== '') && ys.length > 0 && ys.every(c => c !== '') && new Set(ys).size === ys.length;
'@
Swap 'static\js\create_chart.js' @'
            const savedYs = (Array.isArray(config.y_axes) && config.y_axes.length) ? config.y_axes : [config.y_axis || ''];
'@ @'
            const savedYs = (Array.isArray(config.y_axes) && config.y_axes.length) ? config.y_axes : [config.y_axis || (selectedChartType === 'density' ? config.x_axis : '') || ''];
'@
Swap 'static\js\create_chart.js' @'
    document.getElementById('datasetName').textContent = currentDataset.filename;
'@ @'
    document.getElementById('datasetName').textContent = currentDataset.filename;
    if (window.FluxionGuide) FluxionGuide.renderSuggestions(currentDataset);
'@
Swap 'static\js\create_chart.js' @'
    syncYSlots();
    updateMultiYVisibility();
    syncWidgetFields();
'@ @'
    syncYSlots();
    updateMultiYVisibility();
    syncWidgetFields();
    if (window.FluxionGuide) FluxionGuide.showGuide(selectedChartType);
'@
Swap 'templates\create_chart.html' @'
<h4 id="datasetName">Dataset Name</h4>
'@ @'
<div class="dataset-title-row">
                    <h4 id="datasetName">Dataset Name</h4>
                    <button type="button" class="btn btn-secondary btn-sm" id="viewFileBtn">View file</button>
                </div>
'@
Swap 'templates\create_chart.html' @'
<div class="chart-title-section">
'@ @'
<div class="chart-guide" id="chartGuide" hidden>
                <div class="chart-guide-head"><strong id="guideTitle"></strong><span>about this chart</span></div>
                <dl>
                    <dt>What it shows</dt><dd id="guideWhat"></dd>
                    <dt>Data to use</dt><dd id="guideData"></dd>
                    <dt>Tip</dt><dd id="guideTip"></dd>
                </dl>
            </div>
            <div class="chart-suggest" id="chartSuggest" hidden>
                <h5>Suggested charts for your columns (click one to try it)</h5>
                <div class="chart-suggest-list" id="chartSuggestList"></div>
            </div>

            <div class="chart-title-section">
'@
Swap 'templates\create_chart.html' @'
                            <div data-opt="spark">
                                <label class="opt-check"><input type="checkbox" id="optSparkHeader"> Show value on top</label>
                                <label class="opt-check"><input type="checkbox" id="optSparkPoints"> Show points</label>
                                <label class="opt-check"><input type="checkbox" id="optSparkMinMax"> Mark highest and lowest</label>
                            </div>
'@ @'
                            <label class="opt-check" data-opt="spark1"><input type="checkbox" id="optSparkHeader"> Show value on top</label>
                            <label class="opt-check" data-opt="spark2"><input type="checkbox" id="optSparkPoints"> Show points</label>
                            <label class="opt-check" data-opt="spark3"><input type="checkbox" id="optSparkMinMax"> Mark highest and lowest</label>
'@
Swap 'templates\create_chart.html' @'
                            <input type="number" id="optLastN" class="form-input" min="3" max="200" placeholder="All">
                        </div>
'@ @'
                            <input type="number" id="optLastN" class="form-input" min="3" max="200" placeholder="All">
                        </div>
                        <div class="opt-group" data-opt="rows">
                            <label for="optRowFrom">Rows from / to (row numbers)</label>
                            <input type="number" id="optRowFrom" class="form-input" min="1" step="1" placeholder="First row">
                            <input type="number" id="optRowTo" class="form-input" min="1" step="1" placeholder="Last row" style="margin-top: 0.4rem;">
                        </div>
                        <div class="opt-group" data-opt="xrange">
                            <label for="optXMin">Value range (min / max)</label>
                            <input type="number" id="optXMin" class="form-input" step="any" placeholder="Min">
                            <input type="number" id="optXMax" class="form-input" step="any" placeholder="Max" style="margin-top: 0.4rem;">
                        </div>
'@
Swap 'templates\create_chart.html' @'
<script src="{% static 'js/create_chart.js' %}"></script>
'@ @'
<script src="{% static 'js/chart_guide.js' %}"></script>
<script src="{% static 'js/file_viewer.js' %}"></script>
<script src="{% static 'js/create_chart.js' %}"></script>
'@
Swap 'templates\faq.html' @'
            <button type="button" class="fq-chip" data-cat="data" aria-pressed="false">Data &amp; privacy</button>
'@ @'
            <button type="button" class="fq-chip" data-cat="data" aria-pressed="false">Data &amp; privacy</button>
            <button type="button" class="fq-chip" data-cat="types" aria-pressed="false">Chart types</button>
'@
Swap 'templates\faq.html' @'
<script src="{% static 'js/faq.js' %}"></script>
'@ @'
<script src="{% static 'js/chart_guide.js' %}"></script>
<script src="{% static 'js/faq.js' %}"></script>
'@
Swap 'static\css\create_chart.css' @'
    padding: 1rem 2rem;
    border: 1.5px solid var(--pa-border);
'@ @'
    padding: 0.55rem 0.9rem;
    border: 1.5px solid var(--pa-border);
'@
Swap 'static\css\create_chart.css' @'
    color: var(--pa-ink-soft);
    min-width: 120px;
'@ @'
    color: var(--pa-ink-soft);
    min-width: 92px;
'@
Rx 'static\css\create_chart.css' @'
\z
'@ @'


/* Phase 20B: grouped chart types, guide card, suggestions, View file */
body.page-app .chart-type-grid.chart-type-groups {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(270px, 1fr));
    gap: 1rem 1.5rem;
    justify-content: stretch;
    text-align: left;
}

body.page-app .chart-type-group h6 {
    margin: 0 0 0.5rem;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    color: var(--pa-ink-soft);
}

body.page-app .chart-type-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
}

body.page-app .chart-type-btn .icon-lg {
    width: 26px;
    height: 26px;
}

body.page-app .chart-type-btn .icon-lg svg {
    width: 100%;
    height: 100%;
}

body.page-app .chart-type-btn span {
    margin-top: 0.25rem;
    font-size: 0.8rem;
}

body.page-app .dataset-title-row {
    display: flex;
    align-items: center;
    justify-content: center;
    flex-wrap: wrap;
    gap: 0.75rem;
    margin-bottom: 0.4rem;
}

body.page-app .dataset-title-row h4 {
    margin: 0;
}

body.page-app .chart-guide {
    margin-top: 1rem;
    padding: 0.9rem 1.1rem;
    background: var(--pa-accent-soft);
    border-left: 4px solid var(--pa-accent);
    border-radius: 10px;
}

body.page-app .chart-guide[hidden],
body.page-app .chart-suggest[hidden] {
    display: none;
}

body.page-app .chart-guide-head {
    display: flex;
    align-items: baseline;
    gap: 0.6rem;
    margin-bottom: 0.4rem;
    color: var(--pa-accent-dark);
}

body.page-app .chart-guide-head span {
    font-size: 0.8rem;
    color: var(--pa-ink-soft);
}

body.page-app .chart-guide dl {
    display: grid;
    grid-template-columns: max-content 1fr;
    gap: 0.25rem 1rem;
    margin: 0;
    font-size: 0.9rem;
}

body.page-app .chart-guide dt {
    font-weight: 700;
    color: var(--pa-ink);
}

body.page-app .chart-guide dd {
    margin: 0;
    color: var(--pa-ink-soft);
}

body.page-app .chart-suggest {
    margin-top: 1rem;
}

body.page-app .chart-suggest h5 {
    margin: 0 0 0.5rem;
    font-size: 0.9rem;
    font-weight: 700;
    color: var(--pa-ink);
}

body.page-app .chart-suggest-list {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem;
}

body.page-app .suggest-chip {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 0.1rem;
    padding: 0.45rem 0.8rem;
    background: #ffffff;
    border: 1.5px solid var(--pa-border);
    border-radius: 10px;
    font-family: inherit;
    text-align: left;
    cursor: pointer;
    transition: all 0.15s ease;
}

body.page-app .suggest-chip:hover {
    border-color: var(--pa-accent);
    transform: translateY(-1px);
}

body.page-app .suggest-chip strong {
    font-size: 0.85rem;
    color: var(--pa-accent-dark);
}

body.page-app .suggest-chip span {
    font-size: 0.78rem;
    color: var(--pa-ink-soft);
}

/* View file window */
.fv-modal[hidden] { display: none; }

.fv-modal {
    position: fixed;
    inset: 0;
    z-index: 10000;
    display: flex;
    align-items: center;
    justify-content: center;
}

.fv-overlay {
    position: absolute;
    inset: 0;
    background: rgba(16, 32, 26, 0.55);
}

.fv-panel {
    position: relative;
    display: flex;
    flex-direction: column;
    width: min(1100px, 94vw);
    max-height: 88dvh;
    background: #ffffff;
    border-radius: 14px;
    box-shadow: 0 24px 60px rgba(16, 32, 26, 0.3);
    overflow: hidden;
}

.fv-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0.9rem 1.25rem;
    border-bottom: 1px solid #E3E9E6;
}

.fv-title { margin: 0; font-size: 1.05rem; }

.fv-close {
    border: none;
    background: none;
    font-size: 1.6rem;
    line-height: 1;
    cursor: pointer;
    color: #55655F;
}

.fv-bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.75rem;
    padding: 0.6rem 1.25rem;
    background: #F6F9F7;
    border-bottom: 1px solid #E3E9E6;
    font-size: 0.85rem;
}

.fv-field { display: flex; align-items: center; gap: 0.4rem; margin: 0; }
.fv-field .form-select, .fv-field .form-input { width: auto; padding: 0.35rem 0.5rem; }
.fv-field .form-input { width: 90px; }
.fv-info { margin-left: auto; color: #55655F; }

.fv-body { overflow: auto; flex: 1; }
.fv-msg { padding: 2rem; text-align: center; color: #55655F; }

.fv-table { border-collapse: separate; border-spacing: 0; width: max-content; min-width: 100%; font-size: 0.85rem; }

.fv-table th {
    position: sticky;
    top: 0;
    z-index: 2;
    padding: 0.5rem 0.75rem;
    text-align: left;
    background: #F6F9F7;
    border-bottom: 1px solid #E3E9E6;
    white-space: nowrap;
}

.fv-table td {
    padding: 0.4rem 0.75rem;
    border-bottom: 1px solid #EEF2F0;
    max-width: 260px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.fv-table .fv-rownum {
    position: sticky;
    left: 0;
    z-index: 1;
    background: #F6F9F7;
    color: #55655F;
    text-align: right;
    font-variant-numeric: tabular-nums;
    border-right: 1px solid #E3E9E6;
}

.fv-table th.fv-rownum { z-index: 3; }
.fv-table tr.fv-hit td { background: #FFF6D6; }
.fv-table tr.fv-hit td.fv-rownum { background: #FFE9A3; }

.fv-badge {
    margin-left: 0.4rem;
    padding: 0.05rem 0.4rem;
    border-radius: 6px;
    font-size: 0.68rem;
    font-weight: 700;
    background: #E3E9E6;
    color: #55655F;
}

.fv-badge.fv-number { background: #E6F5EF; color: #157A56; }
.fv-badge.fv-date { background: #E8EEFF; color: #3B5BDB; }

'@ 'Phase 20B: grouped chart types'
Swap 'tools\test_registry.py' @'
w = max(len(r[1]) for r in rows)
'@ @'
guide = read('static', 'js', 'chart_guide.js')
check('chart_guide.js exists', guide is not None, True)
check('chart_guide.js has a text for every chart type', sorted(set(ENABLED) - set(re.findall(r"^\s+(\w+): \['", guide or '', re.M))), [])
w = max(len(r[1]) for r in rows)
'@
Swap 'tools\test_routes.py' @'
        check('dataset-data widget value', js(r).get('meta', {}).get('value'), 30)
'@ @'
        check('dataset-data widget value', js(r).get('meta', {}).get('value'), 30)
        # ---- Phase 20B: view file + row range ----
        r = A.get(f'/dataset-rows/{ds}?page=1&size=2')
        check('dataset-rows owner', r.status_code, 200)
        check('dataset-rows total', js(r).get('total'), 3)
        check('dataset-rows page size', len(js(r).get('rows', [])), 2)
        check('dataset-rows row numbers', [row[0] for row in js(r).get('rows', [])], [[1, 2]])
        check('dataset-rows page 2 starts at row 3', [row[0] for row in js(A.get(f'/dataset-rows/{ds}?page=2&size=2')).get('rows', [])], [[3]])
        check('dataset-rows bad page', A.get(f'/dataset-rows/{ds}?page=x').status_code, 400)
        check('B dataset-rows', B.get(f'/dataset-rows/{ds}').status_code, [403, 404])
        check('anon dataset-rows', anon.get(f'/dataset-rows/{ds}').status_code, 302)
        tid20, _ = p11_save('bar', x_axis='name', y_axis='sales', chart_options={'row_from': 2, 'row_to': 3})
        check('row range chart labels', p11_data(tid20).get('labels'), [['b', 'c']])
        check('row range chart values', p11_data(tid20).get('series', [{}])[0].get('values'), [[20, 30]])
        r = jpost(A, f'/dataset-data/{ds}', {'x': 'name', 'series': [{'column': 'sales'}], 'row_from': 2})
        check('dataset-data row_from', js(r).get('labels'), [['b', 'c']])
'@
Swap 'tools\test_shapes.py' @'
check('spec density needs only x', spec_from_chart('density', {'x_axis': 'v'}), {'x': 'v', 'shape': 'density'})
'@ @'
check('spec density takes the X column (old charts)', spec_from_chart('density', {'x_axis': 'v'}), {'shape': 'density', 'series': [{'column': 'v'}]})
'@
Swap 'tools\test_shapes.py' @'
for t in ('stacked_area', 'bubble', 'waterfall', 'funnel', 'pareto', 'bullet', 'dual_line', 'gantt', 'density'):
'@ @'
for t in ('stacked_area', 'bubble', 'waterfall', 'funnel', 'pareto', 'bullet', 'dual_line', 'gantt'):
'@
Swap 'tools\check_all.ps1' @'
python tools\test_widgets.py 2>$null | Select-String 'FAIL|checks,'
'@ @'
python tools\test_widgets.py 2>$null | Select-String 'FAIL|checks,'
python tools\test_rows.py 2>$null | Select-String 'FAIL|checks,'
'@