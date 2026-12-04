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
Rx 'datasets\shapes.py' @'
(?s)def _density\(df, x, spec\):.*?(?=\r?\n\r?\n\r?\ndef _gantt\()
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
Rx 'static\js\chart_tier_a.js' @'
(?s)    // ---------- density ----------.*?(?=\r?\n    // ---------- Gantt ----------)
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