// Phase 18B smart features. Loaded AFTER chart_render.js.
// chart_render.js calls FluxionExtras.prepare (reshape data) before building a
// config and FluxionExtras.apply (patch config + add plugins) after it.
// Without this file charts still render, just without the extras.
// Option keys match charts/options.py.
window.FluxionExtras = (function () {
    const SORT_OK = ['bar', 'hbar', 'pie', 'doughnut', 'stacked', 'combo'];
    const TOPN_OK = ['bar', 'hbar', 'pie', 'doughnut', 'stacked', 'combo', 'funnel'];
    const LAST_OK = ['line', 'area', 'scatter', 'stacked_area', 'dual_line', 'sparkline'];
    const REF_OK = ['bar', 'hbar', 'line', 'area', 'scatter', 'combo'];
    const TREND_OK = ['line', 'area', 'bar', 'scatter', 'combo'];
    const HI_OK = ['bar', 'hbar', 'line', 'area', 'scatter', 'combo', 'histogram'];
        const LOG_NO = ['stacked', 'histogram', 'radar', 'pie', 'doughnut', 'stacked_area', 'dual_line', 'bubble', 'waterfall', 'funnel', 'pareto', 'bullet', 'density', 'gantt'];
    const CURRENCY = { usd: 'USD', eur: 'EUR', inr: 'INR', gbp: 'GBP' };
    const PCT_NAME = /%|percent|pct/i;
    const COLORS = { avg: '#F59E0B', min: '#64748B', max: '#10201A', hiMax: '#157A56', hiMin: '#E5484D' };

    const FC = () => window.FluxionChart;
    const tok = () => FC().tokens;

    function num(v) {
        if (v === null || v === undefined || v === '') return null;
        const n = Number(v);
        return Number.isFinite(n) ? n : null;
    }

    // ---------- data: sort, top N ----------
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
        if (o.last_n && LAST_OK.indexOf(type) !== -1 && result && result.labels && result.labels.length > o.last_n && result.series) {
            const from = result.labels.length - o.last_n;
            return Object.assign({}, result, {
                labels: result.labels.slice(from),
                series: result.series.map(s => Object.assign({}, s, { values: s.values.slice(from) }))
            });
        }
        const doSort = o.sort && SORT_OK.indexOf(type) !== -1;
        const doTop = o.top_n && TOPN_OK.indexOf(type) !== -1;
        if (!doSort && !doTop) return result;
        if (!result || !result.labels || !result.series || !result.series.length) return result;

        const n = result.labels.length;
        const keyOf = function (i) {
            if (type === 'stacked') {
                return result.series.reduce((s, ser) => s + (num(ser.values[i]) || 0), 0);
            }
            return num(result.series[0].values[i]);
        };
        const byDesc = (a, b) => {
            const x = keyOf(a), y = keyOf(b);
            if (x === null && y === null) return 0;
            if (x === null) return 1;
            if (y === null) return -1;
            return y - x;
        };
        const byAsc = (a, b) => {
            const x = keyOf(a), y = keyOf(b);
            if (x === null && y === null) return 0;
            if (x === null) return 1;
            if (y === null) return -1;
            return x - y;
        };

        let idx = Array.from({ length: n }, (_, i) => i);
        let rest = [];
        if (doTop) {
            idx.sort(byDesc);
            rest = idx.slice(o.top_n);
            idx = idx.slice(0, o.top_n);
        }
        if (o.sort === 'asc') idx.sort(byAsc);
        else if (o.sort === 'desc' || doTop) idx.sort(byDesc);

        const labels = idx.map(i => result.labels[i]);
        const series = result.series.map(s => ({
            column: s.column,
            values: idx.map(i => s.values[i])
        }));
        const round = type === 'pie' || type === 'doughnut';
        if (round && rest.length) {
            const other = rest.reduce((s, i) => s + (num(result.series[0].values[i]) || 0), 0);
            labels.push('Other');
            series[0].values.push(other);
        }
        return Object.assign({}, result, { labels: labels, series: series });
    }

    // ---------- number formats ----------
    function makeFmt(mode, column) {
        const fc = FC();
        if (!mode || mode === 'auto') {
            if (column && PCT_NAME.test(column)) mode = 'percent';
            else return null;
        }
        if (mode === 'plain') return { tick: fc.fmtFull, full: fc.fmtFull };
        if (mode === 'percent') {
            return {
                tick: v => fc.fmtCompact(v) + '%',
                full: v => fc.fmtFull(v) + '%'
            };
        }
        const code = CURRENCY[mode];
        if (!code) return null;
        try {
            const full = new Intl.NumberFormat('en-US', { style: 'currency', currency: code, maximumFractionDigits: 2 });
            const compact = new Intl.NumberFormat('en-US', { style: 'currency', currency: code, notation: 'compact', maximumFractionDigits: 1 });
            return {
                tick: v => (Number.isFinite(Number(v)) ? compact.format(Number(v)) : String(v)),
                full: v => (Number.isFinite(Number(v)) ? full.format(Number(v)) : '-')
            };
        } catch (e) {
            return null;
        }
    }

    // ---------- canvas helpers ----------
    function roundRect(ctx, x, y, w, h, r) {
        ctx.beginPath();
        ctx.moveTo(x + r, y);
        ctx.arcTo(x + w, y, x + w, y + h, r);
        ctx.arcTo(x + w, y + h, x, y + h, r);
        ctx.arcTo(x, y + h, x, y, r);
        ctx.arcTo(x, y, x + w, y, r);
        ctx.closePath();
    }

    // anchor: 'center' | 'left' | 'right' on cx. Stays inside the canvas.
    function pill(chart, text, cx, cy, bg, fg, size, anchor) {
        const ctx = chart.ctx;
        ctx.save();
        ctx.font = '600 ' + size + 'px ' + tok().font;
        const w = ctx.measureText(text).width + 12;
        const h = size + 8;
        let x = anchor === 'left' ? cx : anchor === 'right' ? cx - w : cx - w / 2;
        x = Math.max(2, Math.min(x, chart.width - w - 2));
        const reg = chart.$fxBoxes || (chart.$fxBoxes = []);
        const clampY = v => Math.max(2, Math.min(v, chart.height - h - 2));
        let y = clampY(cy - h / 2);
        const free = yy => !reg.some(r => x < r.x + r.w && x + w > r.x && yy < r.y + r.h && yy + h > r.y);
        const base = y;
        [0, 1, -1, 2, -2, 3, -3].some(function (t) {
            const yy = clampY(base + t * (h + 3));
            if (free(yy)) { y = yy; return true; }
            return false;
        });
        reg.push({ x: x, y: y, w: w, h: h });
        ctx.fillStyle = bg;
        roundRect(ctx, x, y, w, h, h / 2);
        ctx.fill();
        ctx.fillStyle = fg;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(text, x + w / 2, y + h / 2 + 0.5);
        ctx.restore();
        return { x: x, y: y, w: w, h: h };
    }

    // remember a drawn text box so pills move out of its way
    function reserve(chart, cx, cy, tw, size, align, base) {
        const reg = chart.$fxBoxes || (chart.$fxBoxes = []);
        const x = align === 'center' ? cx - tw / 2 : align === 'left' ? cx : cx - tw;
        const y = base === 'bottom' ? cy - size : base === 'top' ? cy : cy - size / 2;
        reg.push({ x: x, y: y, w: tw, h: size });
    }

    const resetPlugin = {
        id: 'fxReset',
        beforeDatasetsDraw: function (chart) { chart.$fxBoxes = []; }
    };

    function numAt(ds, j) {
        const raw = ds.data[j];
        return num(raw && typeof raw === 'object' ? raw.y : raw);
    }

    function firstVisible(chart) {
        for (let i = 0; i < chart.data.datasets.length; i++) {
            if (chart.isDatasetVisible(i)) return i;
        }
        return -1;
    }

    function colorOf(ds, j, di) {
        if (typeof ds.hoverBackgroundColor === 'function') {
            try { return ds.hoverBackgroundColor({ dataIndex: j, datasetIndex: di }); } catch (e) { /* fall through */ }
        }
        if (Array.isArray(ds.backgroundColor)) return ds.backgroundColor[j];
        return typeof ds.backgroundColor === 'string' ? ds.backgroundColor : ds.borderColor;
    }

    function textOn(color) {
        if (typeof color !== 'string' || !/^#[0-9a-f]{6}$/i.test(color)) return '#FFFFFF';
        const n = parseInt(color.slice(1), 16);
        const lum = (0.299 * ((n >> 16) & 255) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255;
        return lum > 0.62 ? tok().ink : '#FFFFFF';
    }

    function alpha(hex, a) {
        if (typeof hex !== 'string' || !/^#[0-9a-f]{6}$/i.test(hex)) return hex;
        const n = parseInt(hex.slice(1), 16);
        return 'rgba(' + ((n >> 16) & 255) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + a + ')';
    }

    // ---------- plugins ----------
    function valueLabelsPlugin(o, F) {
        const size = o.font_size ? Math.max(10, o.font_size - 2) : 11;
        return {
            id: 'fxValueLabels',
            afterDatasetsDraw: function (chart) {
                const ctx = chart.ctx;
                const a = chart.chartArea;
                if (!a) return;
                const horiz = chart.options.indexAxis === 'y';
                ctx.save();
                ctx.font = '600 ' + size + 'px ' + tok().font;
                chart.data.datasets.forEach(function (ds, di) {
                    if (!chart.isDatasetVisible(di)) return;
                    const meta = chart.getDatasetMeta(di);
                    const kind = meta.type;
                    const stacked = !!(chart.options.scales && chart.options.scales.x && chart.options.scales.x.stacked);
                    let last = -1e9;

                    if (kind === 'pie' || kind === 'doughnut') {
                        const total = ds.data.reduce((s, v) => s + (num(v) || 0), 0);
                        if (!total) return;
                        meta.data.forEach(function (el, j) {
                            const v = num(ds.data[j]);
                            if (v === null) return;
                            const p = el.getProps(['x', 'y', 'startAngle', 'endAngle', 'innerRadius', 'outerRadius'], true);
                            if (p.endAngle - p.startAngle < 0.3) return;
                            const mid = (p.startAngle + p.endAngle) / 2;
                            const r = p.innerRadius ? (p.innerRadius + p.outerRadius) / 2 : p.outerRadius * 0.62;
                            ctx.fillStyle = textOn(colorOf(ds, j, di));
                            ctx.textAlign = 'center';
                            ctx.textBaseline = 'middle';
                            ctx.fillText(Math.round(v / total * 1000) / 10 + '%', p.x + Math.cos(mid) * r, p.y + Math.sin(mid) * r);
                        });
                        return;
                    }

                    meta.data.forEach(function (el, j) {
                        const v = numAt(ds, j);
                        if (v === null) return;
                        const txt = F.tick(v);
                        const tw = ctx.measureText(txt).width;
                        const p = el.getProps(['x', 'y', 'base', 'width', 'height'], true);
                        if (!Number.isFinite(p.x) || !Number.isFinite(p.y)) return;

                        if (kind === 'bar' && horiz) {
                            if (p.height < size - 2) return;
                            let x = v >= 0 ? p.x + 6 : p.x - 6;
                            let alignRight = v < 0;
                            let fill = chart.$ink || tok().ink;
                            if (v >= 0 && x + tw > chart.width - 4) { x = p.x - 6; alignRight = true; fill = '#FFFFFF'; }
                            ctx.fillStyle = fill;
                            ctx.textAlign = alignRight ? 'right' : 'left';
                            ctx.textBaseline = 'middle';
                            ctx.fillText(txt, x, p.y);
                            reserve(chart, x, p.y, tw, size, alignRight ? 'right' : 'left', 'middle');
                            return;
                        }
                        if (kind === 'bar' && stacked) {
                            if (Math.abs(p.base - p.y) < size + 4 || tw > p.width) return;
                            ctx.fillStyle = textOn(colorOf(ds, j, di));
                            ctx.textAlign = 'center';
                            ctx.textBaseline = 'middle';
                            ctx.fillText(txt, p.x, (p.y + p.base) / 2);
                            return;
                        }
                        if (p.x - tw / 2 < last + 6) return;
                        if (kind === 'bar') {
                            const neg = v < 0;
                            let y = neg ? p.y + 4 : p.y - 4;
                            let base = neg ? 'top' : 'bottom';
                            let fill = chart.$ink || tok().ink;
                            if (!neg && y - size < a.top - 2) { y = p.y + 4; base = 'top'; fill = '#FFFFFF'; }
                            ctx.fillStyle = fill;
                            ctx.textAlign = 'center';
                            ctx.textBaseline = base;
                            ctx.fillText(txt, p.x, y);
                            reserve(chart, p.x, y, tw, size, 'center', base);
                        } else {
                            let y = p.y - 9;
                            let base = 'bottom';
                            if (y - size < a.top - 4) { y = p.y + 9; base = 'top'; }
                            ctx.textAlign = 'center';
                            ctx.textBaseline = base;
                            ctx.lineWidth = 3;
                            ctx.strokeStyle = chart.$ink ? '#14201C' : '#FFFFFF';
                            ctx.strokeText(txt, p.x, y);
                            ctx.fillStyle = chart.$ink || tok().ink;
                            ctx.fillText(txt, p.x, y);
                            reserve(chart, p.x, y, tw, size, 'center', base);
                        }
                        last = p.x + tw / 2;
                    });
                });
                ctx.restore();
            }
        };
    }

    function stats(ds) {
        const vals = [];
        for (let j = 0; j < ds.data.length; j++) {
            const v = numAt(ds, j);
            if (v !== null) vals.push(v);
        }
        if (!vals.length) return null;
        return {
            avg: vals.reduce((s, v) => s + v, 0) / vals.length,
            min: Math.min.apply(null, vals),
            max: Math.max.apply(null, vals),
            count: vals.length
        };
    }

    function refLinesPlugin(o, F) {
        const NAMES = { avg: 'Avg', min: 'Min', max: 'Max' };
        return {
            id: 'fxRefLines',
            afterDatasetsDraw: function (chart) {
                const a = chart.chartArea;
                const i = firstVisible(chart);
                if (!a || i < 0) return;
                const st = stats(chart.data.datasets[i]);
                if (!st) return;
                const horiz = chart.options.indexAxis === 'y';
                const scale = horiz ? chart.scales.x : chart.scales.y;
                if (!scale) return;
                const ctx = chart.ctx;
                let prev = -1e9;
                o.ref_lines.forEach(function (key, n) {
                    const pos = scale.getPixelForValue(st[key]);
                    if (!Number.isFinite(pos)) return;
                    const color = COLORS[key];
                    ctx.save();
                    ctx.setLineDash([6, 4]);
                    ctx.lineWidth = 1.5;
                    ctx.strokeStyle = color;
                    ctx.beginPath();
                    if (horiz) {
                        if (pos < a.left || pos > a.right) { ctx.restore(); return; }
                        ctx.moveTo(pos, a.top);
                        ctx.lineTo(pos, a.bottom);
                    } else {
                        if (pos < a.top || pos > a.bottom) { ctx.restore(); return; }
                        ctx.moveTo(a.left, pos);
                        ctx.lineTo(a.right, pos);
                    }
                    ctx.stroke();
                    ctx.restore();
                    const text = NAMES[key] + ' ' + F.tick(st[key]);
                    if (horiz) {
                        pill(chart, text, pos, a.top + 12 + n * 24, color, '#FFFFFF', 11, 'center');
                    } else {
                        let cy = pos - 11;
                        if (Math.abs(cy - prev) < 22) cy = prev + 22;
                        prev = cy;
                        pill(chart, text, a.right - 4, cy, color, '#FFFFFF', 11, 'right');
                    }
                });
            }
        };
    }

    function trendPlugin(o, F) {
        return {
            id: 'fxTrend',
            afterDatasetsDraw: function (chart) {
                const i = firstVisible(chart);
                if (i < 0) return;
                const ds = chart.data.datasets[i];
                const xs = [];
                const ys = [];
                for (let j = 0; j < ds.data.length; j++) {
                    const y = numAt(ds, j);
                    if (y === null) continue;
                    const raw = ds.data[j];
                    const x = raw && typeof raw === 'object' && num(raw.x) !== null ? num(raw.x) : j;
                    xs.push(x);
                    ys.push(y);
                }
                const n = xs.length;
                if (n < 3) return;
                const sx = xs.reduce((s, v) => s + v, 0);
                const sy = ys.reduce((s, v) => s + v, 0);
                const sxx = xs.reduce((s, v) => s + v * v, 0);
                const sxy = xs.reduce((s, v, k) => s + v * ys[k], 0);
                const den = n * sxx - sx * sx;
                if (!den) return;
                const slope = (n * sxy - sx * sy) / den;
                const icpt = (sy - slope * sx) / n;
                const x0 = Math.min.apply(null, xs);
                const x1 = Math.max.apply(null, xs);
                const xs_ = chart.scales.x;
                const ysc = chart.scales.y;
                if (!xs_ || !ysc) return;
                const px0 = xs_.getPixelForValue(x0);
                const px1 = xs_.getPixelForValue(x1);
                const py0 = ysc.getPixelForValue(slope * x0 + icpt);
                const py1 = ysc.getPixelForValue(slope * x1 + icpt);
                if (![px0, px1, py0, py1].every(Number.isFinite)) return;
                const ctx = chart.ctx;
                ctx.save();
                ctx.setLineDash([7, 5]);
                ctx.lineWidth = 2;
                ctx.lineCap = 'round';
                ctx.strokeStyle = alpha('#10201A', 0.55);
                ctx.beginPath();
                ctx.moveTo(px0, py0);
                ctx.lineTo(px1, py1);
                ctx.stroke();
                ctx.restore();
                const unit = ds.data[0] && typeof ds.data[0] === 'object' && num(ds.data[0].x) !== null ? 'unit' : 'step';
                const text = (slope >= 0 ? '\u2197 +' : '\u2198 ') + F.tick(Math.round(slope * 10) / 10) + ' / ' + unit;
                pill(chart, text, px1, py1 - 16, '#10201A', '#FFFFFF', 11, 'right');
            }
        };
    }

    function highlightPlugin(o, F) {
        return {
            id: 'fxHighlight',
            afterDatasetsDraw: function (chart) {
                const i = firstVisible(chart);
                const a = chart.chartArea;
                if (i < 0 || !a) return;
                const ds = chart.data.datasets[i];
                const meta = chart.getDatasetMeta(i);
                let hi = -1, lo = -1;
                let count = 0;
                for (let j = 0; j < ds.data.length; j++) {
                    const v = numAt(ds, j);
                    if (v === null) continue;
                    count++;
                    if (hi < 0 || v > numAt(ds, hi)) hi = j;
                    if (lo < 0 || v < numAt(ds, lo)) lo = j;
                }
                if (count < 3 || hi === lo) return;
                const horiz = chart.options.indexAxis === 'y';
                const isBar = meta.type === 'bar';
                const ctx = chart.ctx;
                const size = 11;
                [['Max', hi, COLORS.hiMax], ['Min', lo, COLORS.hiMin]].forEach(function (item) {
                    const el = meta.data[item[1]];
                    if (!el) return;
                    const p = el.getProps(['x', 'y'], true);
                    if (!Number.isFinite(p.x) || !Number.isFinite(p.y)) return;
                    const v = numAt(ds, item[1]);
                    const color = item[2];
                    ctx.save();
                    ctx.fillStyle = alpha(color, 0.18);
                    ctx.beginPath();
                    ctx.arc(p.x, p.y, isBar ? 8 : 12, 0, Math.PI * 2);
                    ctx.fill();
                    ctx.lineWidth = 2.5;
                    ctx.strokeStyle = color;
                    ctx.fillStyle = '#FFFFFF';
                    ctx.beginPath();
                    ctx.arc(p.x, p.y, isBar ? 4 : 6, 0, Math.PI * 2);
                    ctx.fill();
                    ctx.stroke();
                    ctx.restore();
                    const text = item[0] + ' ' + F.tick(v);
                    if (horiz) {
                        const extra = o.value_labels ? 44 : 0;
                        pill(chart, text, p.x + 14 + extra, p.y, color, '#FFFFFF', size, 'left');
                    } else {
                        const lift = (isBar && o.value_labels) ? 34 : 20;
                        pill(chart, text, p.x, Math.max(p.y - lift, a.top - 2), color, '#FFFFFF', size, 'center');
                    }
                });
            }
        };
    }

    // ---------- 18C: centre total, insight caption, zoom/pan, hi-res export ----------
    const ZOOM_OK = ['line', 'area', 'scatter', 'bar', 'combo'];
    const COMBO_LINES = ['#F59E0B', '#2563EB', '#E5484D', '#7C3AED'];

    function centerTotalPlugin(o, F) {
        return {
            id: 'fxCenterTotal',
            afterDatasetsDraw: function (chart) {
                const meta = chart.getDatasetMeta(0);
                const ds = chart.data.datasets[0];
                if (!meta || !ds || !meta.data.length) return;
                let total = 0;
                meta.data.forEach(function (el, j) {
                    if (chart.getDataVisibility(j)) total += num(ds.data[j]) || 0;
                });
                const p = meta.data[0].getProps(['x', 'y', 'innerRadius'], true);
                if (!p.innerRadius) return;
                const ctx = chart.ctx;
                const big = Math.max(14, Math.min(30, p.innerRadius * 0.42));
                ctx.save();
                ctx.textAlign = 'center';
                ctx.textBaseline = 'middle';
                ctx.fillStyle = chart.$ink || tok().ink;
                ctx.font = '700 ' + big + 'px ' + tok().font;
                ctx.fillText(F.tick(total), p.x, p.y - big * 0.15);
                ctx.fillStyle = chart.$soft || tok().soft;
                ctx.font = '500 ' + Math.max(10, big * 0.42) + 'px ' + tok().font;
                ctx.fillText('Total', p.x, p.y + big * 0.75);
                ctx.restore();
            }
        };
    }

    function insightText(chart, type, F) {
        const labels = chart.data.labels || [];
        const sets = chart.data.datasets;
        const ds = sets[0];
        if (!ds) return '';
        const nameOf = function (j) {
            if (labels.length) return String(labels[j]);
            const raw = ds.data[j];
            return raw && raw.x !== undefined ? String(raw.x) : String(j + 1);
        };
        let vals = ds.data.map((v, j) => numAt(ds, j));
        if (type === 'stacked') {
            vals = ds.data.map(function (v, j) {
                return sets.reduce((s, d) => s + (numAt(d, j) || 0), 0);
            });
        }
        const idx = [];
        vals.forEach(function (v, j) { if (v !== null) idx.push(j); });
        if (!idx.length) return '';
        let hi = idx[0], lo = idx[0], sum = 0;
        idx.forEach(function (j) {
            if (vals[j] > vals[hi]) hi = j;
            if (vals[j] < vals[lo]) lo = j;
            sum += vals[j];
        });
        const parts = [];
        if (type === 'pie' || type === 'doughnut') {
            if (!sum) return '';
            const order = idx.slice().sort((a, b) => vals[b] - vals[a]);
            parts.push('Top: ' + nameOf(order[0]) + ' ' + Math.round(vals[order[0]] / sum * 1000) / 10 + '%');
            if (order.length >= 3) {
                parts.push('Top 2: ' + Math.round((vals[order[0]] + vals[order[1]]) / sum * 1000) / 10 + '%');
            }
            parts.push(order.length + ' slices');
        } else if (type === 'histogram') {
            parts.push('Most common: ' + nameOf(hi) + ' (' + F.full(vals[hi]) + ')');
            parts.push('Total ' + F.full(sum));
        } else if (type === 'radar') {
            parts.push('Strongest: ' + nameOf(hi) + ' ' + F.tick(vals[hi]));
            parts.push('Weakest: ' + nameOf(lo) + ' ' + F.tick(vals[lo]));
        } else {
            const word = type === 'stacked' ? ['Highest total', 'Lowest'] : ['Peak', 'Low'];
            parts.push(word[0] + ' ' + nameOf(hi) + ' ' + F.tick(vals[hi]));
            parts.push(word[1] + ' ' + nameOf(lo) + ' ' + F.tick(vals[lo]));
            parts.push('Avg ' + F.tick(sum / idx.length));
            if (idx.length >= 3 && vals[idx[0]] !== 0) {
                const first = vals[idx[0]];
                const last = vals[idx[idx.length - 1]];
                const pct = Math.round((last - first) / Math.abs(first) * 100);
                parts.push((pct >= 0 ? '\u2197 +' : '\u2198 ') + pct + '% first to last');
            }
        }
        return parts.join(' \u00B7 ');
    }

    function insightPlugin(o, F, type) {
        const size = 12;
        return {
            id: 'fxInsight',
            afterDraw: function (chart) {
                const text = insightText(chart, type, F);
                if (!text) return;
                const ctx = chart.ctx;
                ctx.save();
                ctx.font = '500 ' + size + 'px ' + tok().font;
                const maxW = chart.width - 24;
                const lines = [];
                let cur = '';
                text.split(' \u00B7 ').forEach(function (part) {
                    const t = cur ? cur + ' \u00B7 ' + part : part;
                    if (cur && ctx.measureText(t).width > maxW) {
                        lines.push(cur);
                        cur = part;
                    } else {
                        cur = t;
                    }
                });
                if (cur) lines.push(cur);
                const shown = lines.slice(0, 2);
                ctx.fillStyle = chart.$soft || tok().soft;
                ctx.textAlign = 'center';
                ctx.textBaseline = 'bottom';
                shown.forEach(function (line, i) {
                    let t = line;
                    while (t.length > 3 && ctx.measureText(t).width > maxW) t = t.slice(0, -2);
                    if (t !== line) t += '\u2026';
                    ctx.fillText(t, chart.width / 2, chart.height - 6 - (shown.length - 1 - i) * (size + 4));
                });
                ctx.restore();
            }
        };
    }

    // wheel / pinch zoom, drag pan, double-click or button reset
    function zoomPlugin() {
        const isZoomed = function (chart) {
            const z = chart.$fxZ;
            const x = chart.scales.x;
            return !!(z && z.full && x && (x.min > z.full.min + 1e-9 || x.max < z.full.max - 1e-9));
        };
        const setRange = function (chart, min, max) {
            const z = chart.$fxZ;
            const sx = chart.options.scales.x;
            if (z.cat) { min = Math.round(min); max = Math.round(max); }
            if (min <= z.full.min && max >= z.full.max) {
                sx.min = undefined;
                sx.max = undefined;
            } else {
                sx.min = Math.max(min, z.full.min);
                sx.max = Math.min(max, z.full.max);
            }
            chart.update('none');
        };
        const zoomAt = function (chart, px, factor) {
            const z = chart.$fxZ;
            const x = chart.scales.x;
            if (!z.full || !x) return;
            const c = x.getValueForPixel(px);
            if (!Number.isFinite(c)) return;
            const fullR = z.full.max - z.full.min;
            const minR = z.cat ? Math.min(3, fullR) : fullR / 40;
            const cur = x.max - x.min;
            if (!(cur > 0)) return;
            const r = Math.max(minR, Math.min(fullR, cur * factor));
            let nmin = c - (c - x.min) * (r / cur);
            let nmax = nmin + r;
            if (nmin < z.full.min) { nmax += z.full.min - nmin; nmin = z.full.min; }
            if (nmax > z.full.max) { nmin -= nmax - z.full.max; nmax = z.full.max; }
            setRange(chart, nmin, nmax);
        };
        const inArea = function (chart, px, py) {
            const a = chart.chartArea;
            return !!a && px >= a.left && px <= a.right && py >= a.top && py <= a.bottom;
        };
        const local = function (chart, e) {
            const r = chart.canvas.getBoundingClientRect();
            return { x: e.clientX - r.left, y: e.clientY - r.top };
        };
        const reset = function (chart) {
            const sx = chart.options.scales.x;
            sx.min = undefined;
            sx.max = undefined;
            chart.update('none');
        };
        return {
            id: 'fxZoom',
            afterInit: function (chart) {
                const z = { full: null, cat: false, pts: new Map(), pinch: 0, panned: 0, h: {} };
                chart.$fxZ = z;
                const cv = chart.canvas;
                z.cv = cv;
                cv.style.touchAction = 'pan-y';
                z.h.wheel = function (e) {
                    const p = local(chart, e);
                    if (!inArea(chart, p.x, p.y)) return;
                    e.preventDefault();
                    zoomAt(chart, p.x, e.deltaY < 0 ? 0.8 : 1.25);
                };
                z.h.down = function (e) {
                    z.pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
                    z.panned = 0;
                    z.pinch = 0;
                    try { cv.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
                };
                z.h.move = function (e) {
                    const prev = z.pts.get(e.pointerId);
                    if (!prev) return;
                    const now = { x: e.clientX, y: e.clientY };
                    z.pts.set(e.pointerId, now);
                    const x = chart.scales.x;
                    if (z.pts.size >= 2) {
                        const pts = Array.from(z.pts.values());
                        const d = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y);
                        const r = cv.getBoundingClientRect();
                        if (z.pinch && d > 0) zoomAt(chart, (pts[0].x + pts[1].x) / 2 - r.left, z.pinch / d);
                        z.pinch = d;
                        z.panned = 99;
                        return;
                    }
                    if (!isZoomed(chart) || !x) return;
                    const a = chart.chartArea;
                    const dx = now.x - prev.x;
                    z.panned += Math.abs(dx);
                    const dv = -dx * (x.max - x.min) / (a.right - a.left);
                    let nmin = x.min + dv, nmax = x.max + dv;
                    if (nmin < z.full.min) { nmax += z.full.min - nmin; nmin = z.full.min; }
                    if (nmax > z.full.max) { nmin -= nmax - z.full.max; nmax = z.full.max; }
                    setRange(chart, nmin, nmax);
                };
                z.h.up = function (e) {
                    const wasTap = z.panned < 4 && z.pts.size === 1;
                    z.pts.delete(e.pointerId);
                    z.pinch = 0;
                    if (wasTap && z.btn) {
                        const p = local(chart, e);
                        const b = z.btn;
                        if (p.x >= b.x && p.x <= b.x + b.w && p.y >= b.y && p.y <= b.y + b.h) reset(chart);
                    }
                };
                z.h.dbl = function () { reset(chart); };
                cv.addEventListener('wheel', z.h.wheel, { passive: false });
                cv.addEventListener('pointerdown', z.h.down);
                cv.addEventListener('pointermove', z.h.move);
                cv.addEventListener('pointerup', z.h.up);
                cv.addEventListener('pointercancel', z.h.up);
                cv.addEventListener('dblclick', z.h.dbl);
            },
            afterLayout: function (chart) {
                const z = chart.$fxZ;
                const x = chart.scales.x;
                if (z && !z.full && x && Number.isFinite(x.min) && Number.isFinite(x.max) && x.max > x.min) {
                    z.full = { min: x.min, max: x.max };
                    z.cat = x.type === 'category';
                }
            },
            afterDraw: function (chart) {
                const z = chart.$fxZ;
                const a = chart.chartArea;
                if (!z || !a) return;
                chart.canvas.style.cursor = isZoomed(chart) ? 'grab' : '';
                z.btn = null;
                if (isZoomed(chart)) {
                    z.btn = pill(chart, 'Reset zoom', a.right - 4, a.top + 12, '#10201A', '#FFFFFF', 11, 'right');
                }
            },
            afterDestroy: function (chart) {
                const z = chart.$fxZ;
                if (!z || !z.cv) return;
                const cv = z.cv;
                cv.removeEventListener('wheel', z.h.wheel);
                cv.removeEventListener('pointerdown', z.h.down);
                cv.removeEventListener('pointermove', z.h.move);
                cv.removeEventListener('pointerup', z.h.up);
                cv.removeEventListener('pointercancel', z.h.up);
                cv.removeEventListener('dblclick', z.h.dbl);
            }
        };
    }
    let exportBg = true;
    document.addEventListener('DOMContentLoaded', function () {
        const box = document.getElementById('exportWhiteBg');
        if (!box) return;
        exportBg = box.checked;
        box.addEventListener('change', function () { exportBg = box.checked; });
    });
    // read the checkbox at export time, never a stale copy
    function wantBg() {
        const box = document.getElementById('exportWhiteBg');
        return box ? box.checked : exportBg;
    }
    // Sharp copy of a chart on a white background (for PNG / PDF / board export).
    function hiResCanvas(chart, scale) {
        const dpr0 = chart.options.devicePixelRatio;
        const anim0 = chart.options.animation;
        const s = Math.max(1, Math.min(scale || 3, 8000 / Math.max(chart.width, chart.height, 1)));
        try {
            chart.options.devicePixelRatio = s;
            chart.options.animation = false;
            chart.resize();
            const out = document.createElement('canvas');
            out.width = chart.canvas.width;
            out.height = chart.canvas.height;
            const c = out.getContext('2d');
            if (wantBg()) {
                c.fillStyle = '#FFFFFF';
                c.fillRect(0, 0, out.width, out.height);
            }
            c.drawImage(chart.canvas, 0, 0);
            return out;
        } finally {
            chart.options.devicePixelRatio = dpr0 || window.devicePixelRatio || 1;
            chart.options.animation = anim0;
            chart.resize();
        }
    }

    // canvas.toDataURL() on a chart canvas now returns the sharp white-background PNG,
    // so every existing download button gets it with no change.
    function hiResPlugin() {
        return {
            id: 'fxHiRes',
            afterInit: function (chart) {
                const cv = chart.canvas;
                if (cv.$fxHi) return;
                cv.$fxHi = true;
                const orig = cv.toDataURL.bind(cv);
                cv.toDataURL = function (type) {
                    if (type === undefined || type === 'image/png') {
                        const cur = window.Chart && window.Chart.getChart ? window.Chart.getChart(cv) : null;
                        try { if (cur) return hiResCanvas(cur, 3).toDataURL('image/png'); } catch (e) { /* fall back */ }
                    }
                    return orig.apply(cv, arguments);
                };
            }
        };
    }

    function hiRes(canvas, scale) {
        const chart = window.Chart && window.Chart.getChart ? window.Chart.getChart(canvas) : null;
        if (!chart) return canvas;
        try { return hiResCanvas(chart, scale || 2); } catch (e) { return canvas; }
    }

    // soft glow behind scatter points (the scatter version of the bar gradient)
    function scatterGlowPlugin() {
        return {
            id: 'fxGlow',
            beforeDatasetsDraw: function (chart) {
                const ctx = chart.ctx;
                chart.data.datasets.forEach(function (ds, di) {
                    if (!chart.isDatasetVisible(di)) return;
                    const meta = chart.getDatasetMeta(di);
                    if (meta.data.length > 250) return;
                    const color = typeof ds.pointHoverBackgroundColor === 'string' ? ds.pointHoverBackgroundColor : '#1F9D6E';
                    const r = (ds.pointRadius || 6) * 2.6;
                    meta.data.forEach(function (el) {
                        const p = el.getProps(['x', 'y'], true);
                        if (!Number.isFinite(p.x) || !Number.isFinite(p.y)) return;
                        const g = ctx.createRadialGradient(p.x, p.y, 0, p.x, p.y, r);
                        g.addColorStop(0, alpha(color, 0.38));
                        g.addColorStop(1, alpha(color, 0));
                        ctx.fillStyle = g;
                        ctx.beginPath();
                        ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
                        ctx.fill();
                    });
                });
            }
        };
    }

    // ---------- entrance animation (saved option `entrance`) ----------
    // ---------- target line and chart background ----------
    function targetPlugin(o, valueKey) {
        return {
            id: 'fxTarget',
            afterDatasetsDraw: function (chart) {
                const scale = chart.scales[valueKey], a = chart.chartArea;
                if (!scale) return;
                const p = scale.getPixelForValue(o.target);
                const flat = valueKey === 'y';
                if (!Number.isFinite(p) || p < (flat ? a.top : a.left) || p > (flat ? a.bottom : a.right)) return;
                const c = chart.ctx;
                c.save();
                c.strokeStyle = chart.$ink || '#55655F';
                c.setLineDash([5, 4]);
                c.beginPath();
                if (flat) { c.moveTo(a.left, p); c.lineTo(a.right, p); }
                else { c.moveTo(p, a.top); c.lineTo(p, a.bottom); }
                c.stroke();
                c.restore();
            }
        };
    }

    function isDark(hex) {
        const n = parseInt(hex.slice(1), 16);
        return 0.299 * ((n >> 16) & 255) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255) < 140;
    }

    // paints the background; on a dark colour, turns text and grid light
    function backgroundPlugin(config, value) {
        const fill = value === 'light' ? '#FFFFFF' : value === 'dark' ? '#14201C' : value;
        const dark = isDark(fill);
        if (dark) {
            const ink = '#F1F7F4', soft = '#C3D2CC', line = 'rgba(255,255,255,0.14)';
            const plugins = config.options.plugins;
            if (plugins.title) plugins.title.color = ink;
            if (plugins.legend) plugins.legend.labels = Object.assign({}, plugins.legend.labels, { color: soft });
            Object.values(config.options.scales || {}).forEach(function (ax) {
                ax.ticks = Object.assign({}, ax.ticks, { color: soft, backdropColor: 'transparent' });
                ax.grid = Object.assign({}, ax.grid, { color: line });
                if (ax.angleLines) ax.angleLines = Object.assign({}, ax.angleLines, { color: line });
                if (ax.pointLabels) ax.pointLabels = Object.assign({}, ax.pointLabels, { color: soft });
                if (ax.title) ax.title = Object.assign({}, ax.title, { color: soft });
            });
        }
        return {
            id: 'fxBackground',
            beforeInit: function (chart) {
                if (dark) { chart.$ink = '#F1F7F4'; chart.$soft = '#C3D2CC'; }
            },
            beforeDraw: function (chart) {
                const c = chart.ctx;
                c.save();
                c.fillStyle = fill;
                c.fillRect(0, 0, chart.width, chart.height);
                c.restore();
            }
        };
    }

    const ENT_OK = ['bar', 'hbar', 'stacked', 'combo', 'histogram', 'line', 'area', 'radar', 'pie', 'doughnut', 'scatter'];
    // fade / draw: Chart.js own animation is off (duration 0); this plugin redraws the chart each frame
    // with rising opacity (fade) or a left-to-right reveal (draw). Skips when animation === false
    // (board refresh, hi-res export).
    function entrancePlugin(kind, dur) {
        return {
            id: 'fxEntrance',
            afterInit: function (chart) {
                if (chart.options.animation === false) return;
                const st = chart.$fxEnt = { t0: null, p: 0, done: false, on: false };
                const tick = function (t) {
                    if (chart.$fxDead || !chart.ctx) return;
                    if (st.t0 === null) st.t0 = t;
                    const x = Math.min(1, (t - st.t0) / dur);
                    st.p = 1 - Math.pow(1 - x, 3);
                    st.done = x >= 1;
                    try { chart.draw(); } catch (e) { st.done = true; }
                    if (!st.done) requestAnimationFrame(tick);
                };
                requestAnimationFrame(tick);
            },
            beforeDatasetsDraw: function (chart) {
                const st = chart.$fxEnt;
                if (!st || st.done || chart.options.animation === false || !chart.chartArea) return;
                const c = chart.ctx;
                c.save();
                st.on = true;
                if (kind === 'fade') {
                    c.globalAlpha = st.p;
                } else {
                    const a = chart.chartArea;
                    const pad = 14;
                    c.beginPath();
                    c.rect(a.left - pad, a.top - pad, (a.right - a.left + 2 * pad) * st.p, a.bottom - a.top + 2 * pad);
                    c.clip();
                }
            },
            afterDatasetsDraw: function (chart) {
                const st = chart.$fxEnt;
                if (st && st.on) {
                    chart.ctx.restore();
                    st.on = false;
                }
            },
            afterDestroy: function (chart) { chart.$fxDead = true; }
        };
    }

    // ---------- look (Phase 28B): soft shadow behind the data ----------
    function shadowPlugin() {
        return {
            id: 'fxShadow',
            beforeDatasetDraw: function (chart) {
                const c = chart.ctx;
                const k = chart.currentDevicePixelRatio || 1;   // shadow size ignores the canvas scale
                c.save();
                c.shadowColor = 'rgba(16,32,26,0.30)';
                c.shadowBlur = 12 * k;
                c.shadowOffsetY = 5 * k;
            },
            afterDatasetDraw: function (chart) { chart.ctx.restore(); }
        };
    }

    // Tables, treemap, Sankey, gauge... are drawn by their own plugin, not by datasets.
    // Wrap that plugin to give them the entrance animation and the soft shadow.
    const CANVAS = ['table', 'pivot', 'heatmap', 'boxplot', 'sankey', 'sunburst', 'marimekko', 'influencers', 'gauge', 'sparkline'];
    function wrapCanvas(config, o, animate) {
        const plugin = (config.plugins || [])[0];
        if (!plugin || !plugin.afterDraw) return;
        const draw = plugin.afterDraw;
        let start = null;
        plugin.afterDraw = function (chart) {
            const args = arguments, c = chart.ctx;
            let p = 1;
            if (animate && chart.options.animation !== undefined && !chart.$fxNoAnim) {
                if (start === null) start = performance.now();
                const x = Math.min(1, (performance.now() - start) / 900);
                p = 1 - Math.pow(1 - x, 3);
                if (p < 1) requestAnimationFrame(function () { if (chart.ctx) chart.draw(); });
            }
            c.save();
            if (o.shadow) {
                const k = chart.currentDevicePixelRatio || 1;
                c.shadowColor = 'rgba(16,32,26,0.22)';
                c.shadowBlur = 8 * k;
                c.shadowOffsetY = 3 * k;
            }
            if (p < 1 && o.entrance === 'draw') {
                c.beginPath();
                c.rect(0, 0, chart.width * p, chart.height);
                c.clip();
            } else if (p < 1) {
                c.globalAlpha = p;
                if (o.entrance === 'rise') c.translate(0, (1 - p) * 40);
                if (o.entrance === 'grow') {
                    c.translate(chart.width / 2, chart.height / 2);
                    c.scale(0.85 + 0.15 * p, 0.85 + 0.15 * p);
                    c.translate(-chart.width / 2, -chart.height / 2);
                }
            }
            try { draw.apply(this, args); } finally { c.restore(); }
        };
    }

    // ---------- config patch ----------
    function solidify(datasets) {
        datasets.forEach(function (ds) {
            if (typeof ds.hoverBackgroundColor === 'function' && typeof ds.backgroundColor === 'function') {
                ds.backgroundColor = ds.hoverBackgroundColor;
            } else if (ds.fill && typeof ds.backgroundColor === 'function') {
                ds.backgroundColor = alpha(ds.borderColor, 0.18);
            }
        });
    }

    function apply(config, result, type, o) {
        o = o || {};
        const opt = config.options || {};
        const plugins = opt.plugins || {};
        const scales = opt.scales || {};
        const round = type === 'pie' || type === 'doughnut';
        const radar = type === 'radar';
        const horiz = type === 'hbar';
        const valueKey = radar ? 'r' : horiz ? 'x' : 'y';
        const column = result && result.series && result.series[0] ? result.series[0].column : '';
        const tierA = !!(window.FluxionTierA && window.FluxionTierA.has(type));   // these build their own formats
        const fc = FC();

        const fmt = (type === 'histogram' || tierA) ? null : makeFmt(o.number_format, column);
        const F = fmt || { tick: fc.fmtCompact, full: fc.fmtFull };

        if (fmt) {
            if (!round && scales[valueKey] && scales[valueKey].ticks) {
                scales[valueKey].ticks.callback = v => fmt.tick(v);
            }
            const cb = plugins.tooltip && plugins.tooltip.callbacks;
            if (cb) {
                cb.label = function (ctx) {
                    if (round) {
                        const total = (ctx.dataset.data || []).reduce((s, v) => s + (Number(v) || 0), 0);
                        const pct = total ? Math.round(ctx.parsed / total * 1000) / 10 : 0;
                        return ' ' + ctx.label + ': ' + fmt.full(ctx.parsed) + ' (' + pct + '%)';
                    }
                    if (type === 'scatter') {
                        const raw = ctx.raw || {};
                        return ' (' + raw.x + ', ' + fmt.full(raw.y) + ')';
                    }
                    const p = ctx.parsed || {};
                    const v = radar ? p.r : (horiz ? p.x : p.y);
                    return ' ' + (ctx.dataset.label || '') + ': ' + fmt.full(v);
                };
            }
        }

        if (o.animate === false) opt.animation = false;
        let entPlugin = null;
        const canvas = CANVAS.indexOf(type) !== -1;
        const FX_OK = ENT_OK.concat(['stacked_area', 'dual_line', 'bubble', 'waterfall', 'funnel', 'pareto', 'bullet', 'density', 'gantt']);
        if (canvas && (o.shadow || o.entrance)) {
            wrapCanvas(config, o, !!o.entrance && o.animate !== false && !fc.internals.reduceMotion());
        }
        if (o.entrance && o.animate !== false && FX_OK.indexOf(type) !== -1 && !fc.internals.reduceMotion()) {
            if (o.entrance === 'rise') {
                opt.animation = { duration: 900, easing: 'easeOutBack' };
            } else if (o.entrance === 'fade' || (o.entrance === 'draw' && !round)) {
                opt.animation = { duration: 0 };
                entPlugin = entrancePlugin(o.entrance, 1100);
            }
        }
        if (o.gradient === false) solidify(config.data.datasets);

        if (o.log_scale && LOG_NO.indexOf(type) === -1 && scales[valueKey]) {
            const s = scales[valueKey];
            s.type = 'logarithmic';
            delete s.beginAtZero;
            s.ticks = Object.assign({}, s.ticks, {
                callback: function (v) {
                    const n = Number(v);
                    if (!(n > 0)) return '';
                    const m = n / Math.pow(10, Math.floor(Math.log10(n)));
                    const ok = [1, 2, 5].some(k => Math.abs(m - k) < 1e-6);
                    return ok ? F.tick(n) : '';
                }
            });
        }

        if (type === 'combo') {
            const custom = Array.isArray(o.series_colors) ? o.series_colors : [];
            config.data.datasets.forEach(function (ds, i) {
                if (i === 0) return;
                if (!custom[i]) {
                    const c = COMBO_LINES[(i - 1) % COMBO_LINES.length];
                    ds.borderColor = c;
                    ds.backgroundColor = c;
                    ds.pointBorderColor = c;
                    ds.pointHoverBackgroundColor = c;
                    ds.pointHoverBorderColor = alpha(c, 0.25);
                }
                if (o.second_axis) ds.yAxisID = 'y2';
            });
            if (o.second_axis && scales.y) {
                scales.y2 = {
                    type: 'linear', position: 'right', beginAtZero: true,
                    grid: { drawOnChartArea: false, drawTicks: false }, border: { display: false },
                    ticks: Object.assign({}, scales.y.ticks)
                };
            }
        }
        if (type === 'scatter') {
            config.data.datasets.forEach(function (ds) {
                const color = typeof ds.pointHoverBackgroundColor === 'string' ? ds.pointHoverBackgroundColor : '#1F9D6E';
                const many = ds.data.length > 150;
                ds.pointRadius = many ? 4 : 6.5;
                ds.pointHoverRadius = many ? 7 : 9;
                ds.backgroundColor = alpha(color, 0.88);
                ds.borderColor = '#FFFFFF';
                ds.borderWidth = 2;
            });
        }

        if (ENT_OK.indexOf(type) !== -1) {
            config.data.datasets.forEach(function (ds) {
                const kind = ds.type || config.type;
                if (kind === 'bar' && o.bar_radius !== undefined) {
                    ds.borderRadius = o.bar_radius;
                    ds.borderSkipped = (o.bar_radius && type !== 'stacked') ? 'start' : false;
                }
                if ((kind === 'line' || kind === 'radar') && o.line_width !== undefined) ds.borderWidth = o.line_width;
                if (o.point_style && (kind === 'line' || kind === 'radar' || kind === 'scatter')) {
                    if (o.point_style !== 'none') ds.pointStyle = o.point_style;
                    else if (kind !== 'scatter') ds.pointRadius = 0;
                }
            });
        }
        
        // ---------- style options: bars, lines, slices, area, grid ----------
        if (ENT_OK.indexOf(type) !== -1) {
            config.data.datasets.forEach(function (ds) {
                const kind = ds.type || config.type;
                if (kind === 'bar') {
                    if (o.bar_width !== undefined) ds.barPercentage = o.bar_width / 100;
                    if (o.bar_gap !== undefined) ds.categoryPercentage = 1 - o.bar_gap / 100;
                }
                if ((kind === 'line' || kind === 'radar') && o.line_style) {
                    if (o.line_style === 'dashed') ds.borderDash = [8, 6];
                    else if (o.line_style === 'dotted') ds.borderDash = [1, 6];
                    else if (kind === 'line') { ds.stepped = 'before'; ds.tension = 0; delete ds.cubicInterpolationMode; }
                }
                if (o.area_opacity !== undefined && (type === 'area' || type === 'radar')) {
                    const c = ds.borderColor, a = o.area_opacity / 100;
                    ds.backgroundColor = (type === 'radar' || o.gradient === false) ? alpha(c, a) : function (ctx) {
                        const area = ctx.chart && ctx.chart.chartArea;
                        if (!area || !Number.isFinite(area.bottom)) return alpha(c, a);
                        const g = ctx.chart.ctx.createLinearGradient(0, area.top, 0, area.bottom);
                        g.addColorStop(0, alpha(c, a));
                        g.addColorStop(1, alpha(c, a * 0.05));
                        return g;
                    };
                }
                if (round && o.slice_gap !== undefined) ds.spacing = o.slice_gap;
            });
        }
        if (type === 'doughnut' && o.hole_size !== undefined) opt.cutout = o.hole_size + '%';
        if (o.grid_style) {
            const dash = o.grid_style === 'dashed' ? [6, 5] : [2, 4];
            Object.values(scales).forEach(function (ax) {
                ax.border = Object.assign({}, ax.border, { dash: dash });
                if (ax.angleLines) ax.angleLines = Object.assign({}, ax.angleLines, { borderDash: dash });
            });
        }

        // ---------- colour by value (first series) ----------
        const TARGET_OK = ['bar', 'hbar', 'histogram', 'combo', 'line', 'area', 'scatter'];
        if (o.target !== undefined && TARGET_OK.indexOf(type) !== -1 && config.data.datasets[0]) {
            const ds = config.data.datasets[0];
            const above = o.color_above || '#1F9D6E', below = o.color_below || '#E5484D';
            const pick = v => (v >= o.target ? above : below);
            const values = ds.data.map(d => Number(d !== null && typeof d === 'object' ? d.y : d));
            const colors = values.map(pick);
            if ((ds.type || config.type) === 'bar') {
                ds.backgroundColor = colors;
                ds.hoverBackgroundColor = colors;
            } else if (type === 'scatter') {
                ds.backgroundColor = colors;
                ds.pointHoverBackgroundColor = colors;
            } else {
                ds.pointBorderColor = colors;
                ds.pointHoverBackgroundColor = colors;
                ds.segment = { borderColor: c => pick(c.p1.parsed.y) };
            }
        }

        if (o.insight) {
            opt.layout = opt.layout || {};
            opt.layout.padding = Object.assign({}, opt.layout.padding, { bottom: 38 });
        }

        const list = [];
        if (o.value_labels && !radar) list.push(valueLabelsPlugin(o, F));
        if (Array.isArray(o.ref_lines) && o.ref_lines.length && REF_OK.indexOf(type) !== -1) list.push(refLinesPlugin(o, F));
        if (o.trendline && TREND_OK.indexOf(type) !== -1) list.push(trendPlugin(o, F));
        if (o.highlight && HI_OK.indexOf(type) !== -1) list.push(highlightPlugin(o, F));
        if (o.center_total && type === 'doughnut') list.push(centerTotalPlugin(o, F));
        if (o.insight) list.push(insightPlugin(o, F, type));
        if (type === 'scatter' && o.gradient !== false) list.push(scatterGlowPlugin());
        if (o.zoom && ZOOM_OK.indexOf(type) !== -1) list.push(zoomPlugin());
        if (o.shadow && FX_OK.indexOf(type) !== -1) list.push(shadowPlugin());
        if (o.target !== undefined && TARGET_OK.indexOf(type) !== -1) list.push(targetPlugin(o, valueKey));
        // gauge, funnel, box plot etc. draw their own dark text: no dark background for them
        const DARK_OK = ENT_OK.concat(['waterfall', 'pareto', 'density']);
        const darkFill = o.background && o.background !== 'light' && isDark(o.background === 'dark' ? '#14201C' : o.background);
        if (o.background && (!darkFill || DARK_OK.indexOf(type) !== -1)) list.push(backgroundPlugin(config, o.background));
        list.push(hiResPlugin());
        if (entPlugin) list.push(entPlugin);
        config.plugins = (config.plugins || []).concat([resetPlugin], list);
    }

        return { prepare: prepare, apply: apply, hiRes: hiRes, makeFmt: makeFmt, getExportBg: wantBg };
})(); 