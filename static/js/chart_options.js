// Customise panel for the chart builder. Owns the chart_options object.
// State holds only what the user changed. Anything untouched stays at renderer defaults.
// Keys match charts/options.py. Server cleans again on save.
window.FluxionOptionsPanel = (function () {
    const ROUND = ['pie', 'doughnut'];
    const TABLES = ['table', 'pivot', 'heatmap', 'boxplot', 'sankey', 'sunburst', 'marimekko', 'influencers', 'gauge'];
    const SMOOTH = ['line', 'area', 'combo', 'stacked_area', 'dual_line', 'density', 'sparkline'];
    const LABEL_NO = ['radar', 'stacked_area', 'dual_line', 'bubble', 'waterfall', 'funnel', 'pareto', 'bullet', 'density', 'gantt', 'sparkline'];
    const HI_OK = ['bar', 'hbar', 'line', 'area', 'scatter', 'combo', 'histogram'];
    const TREND_OK = ['line', 'area', 'bar', 'scatter', 'combo'];
    const REF_OK = ['bar', 'hbar', 'line', 'area', 'scatter', 'combo'];
    const SORT_OK = ['bar', 'hbar', 'pie', 'doughnut', 'stacked', 'combo'];
    const TOPN_OK = ['bar', 'hbar', 'pie', 'doughnut', 'stacked', 'combo', 'funnel', 'gantt', 'bubble', 'stacked_area'];
    const LAST_OK = ['line', 'area', 'scatter', 'stacked_area', 'dual_line', 'sparkline'];
    const LOG_NO = ['stacked', 'histogram', 'radar', 'pie', 'doughnut', 'stacked_area', 'dual_line', 'bubble', 'waterfall', 'funnel', 'pareto', 'bullet', 'density', 'gantt', 'sparkline'];
    const GRAD_OK = ['bar', 'hbar', 'combo', 'histogram', 'area', 'pareto', 'sparkline'];
    const ZOOM_OK = ['line', 'area', 'scatter', 'bar', 'combo'];
    const ENT_OK = ['bar', 'hbar', 'stacked', 'combo', 'histogram', 'line', 'area', 'radar', 'pie', 'doughnut', 'scatter'];
    // entrance + soft shadow also work on these (chart_extras.js)
    const FX_OK = ENT_OK.concat(['stacked_area', 'dual_line', 'bubble', 'waterfall', 'funnel', 'pareto', 'bullet', 'density', 'gantt', 'sparkline'], TABLES);
    const BAR_T = ['bar', 'hbar', 'stacked', 'combo', 'histogram'];
    const LINE_T = ['line', 'area', 'combo', 'radar', 'scatter'];
    // one-click looks: each sets only these keys (Default clears them)
    const LOOK_KEYS = ['bar_radius', 'line_width', 'point_style', 'shadow', 'gradient', 'font_size'];
    const LOOKS = {
        default: {},
        clean: { bar_radius: 2, line_width: 2, point_style: 'none', gradient: false },
        soft: { bar_radius: 14, line_width: 3, point_style: 'circle', shadow: true },
        bold: { bar_radius: 0, line_width: 5, point_style: 'rect', gradient: false, font_size: 14 }
    };
    const MAX_COLORS = 10;
    // number boxes: [input id, option key, min, max]
    const NUMS = [['optBarWidth', 'bar_width', 10, 100], ['optBarGap', 'bar_gap', 0, 80],
        ['optHoleSize', 'hole_size', 0, 85], ['optSliceGap', 'slice_gap', 0, 20],
        ['optAreaOpacity', 'area_opacity', 5, 100]];

    let state = {}; 
    let cfg = null;
    let ready = false;
    let colorSig = '';
    let timer = null;

    const $ = id => document.getElementById(id);

    function copy(o) {
        return JSON.parse(JSON.stringify(o || {}));
    }

    function changed() {
        clearTimeout(timer);
        timer = setTimeout(function () {
            if (cfg && cfg.onChange) cfg.onChange();
        }, 50);
    }

    function setOrDelete(key, value) {
        if (value === '' || value === undefined || value === null) delete state[key];
        else state[key] = value;
    }

    function listen(id, eventName, handler) {
        $(id).addEventListener(eventName, function (e) {
            handler(e);
            changed();
        });
    }

    function toHex(color) {
        return /^#[0-9a-f]{6}$/i.test(color) ? color.toLowerCase() : '#000000';
    }

    function palette() {
        const schemes = (window.FluxionChart && window.FluxionChart.colorSchemes) || {};
        return schemes[cfg.getScheme()] || schemes.default || ['#1F9D6E'];
    }

    function sig() {
        return [cfg.getType(), cfg.getScheme(), cfg.getSeriesNames().join('\u0001'),
                JSON.stringify(state.series_colors || null)].join('|');
    }

    // colour shown in a picker before the user changes it (matches what the chart really uses)
    function defaultColor(i, pal) {
        const type = cfg.getType();
        if (type === 'waterfall') return [pal[0], '#E5484D', '#334155'][i] || pal[0];
        if ((type === 'pareto' || type === 'dual_line') && i === 1) return '#F59E0B';
        return pal[i % pal.length];
    }

    function renderColors() {
        const box = $('optColors');
        const pal = palette();
        const custom = state.series_colors || [];
        box.replaceChildren();
        cfg.getSeriesNames().slice(0, MAX_COLORS).forEach(function (name, i) {
            const row = document.createElement('label');
            row.className = 'opt-color-row';
            const input = document.createElement('input');
            input.type = 'color';
            input.value = toHex(custom[i] || defaultColor(i, pal));
            const text = document.createElement('span');
            text.textContent = name;
            input.addEventListener('input', function () {
                state.series_colors = Array.from(box.querySelectorAll('input')).map(x => x.value);
                colorSig = sig();
                changed();
            });
            row.appendChild(input);
            row.appendChild(text);
            box.appendChild(row);
        });
    }

    function show(name, on) {
        const el = document.querySelector('#customisePanel [data-opt="' + name + '"]');
        if (el) el.style.display = on ? '' : 'none';
    }

    function applyVisibility() {
        const type = cfg.getType();
        const round = ROUND.indexOf(type) !== -1;
        show('axes', !round && !TABLES.includes(type) && type !== 'radar' && type !== 'sparkline');
        show('grid', !round && !TABLES.includes(type) && type !== 'sparkline');
        show('smooth', SMOOTH.indexOf(type) !== -1);
        show('colors', !round);
        show('legend', !TABLES.includes(type) && type !== 'sparkline');
        show('vlabels', LABEL_NO.indexOf(type) === -1 && !TABLES.includes(type));
        show('highlight', HI_OK.indexOf(type) !== -1);
        show('trend', TREND_OK.indexOf(type) !== -1);
        ['forecast', 'insights'].forEach(k => show(k, type === 'line' || type === 'area'));
        show('reflines', REF_OK.indexOf(type) !== -1);
        show('sort', SORT_OK.indexOf(type) !== -1);
        show('topn', TOPN_OK.indexOf(type) !== -1);
        show('lastn', LAST_OK.indexOf(type) !== -1);
        show('log', LOG_NO.indexOf(type) === -1 && !TABLES.includes(type));
        show('gradient', GRAD_OK.indexOf(type) !== -1);
        show('axis2', type === 'combo');
        show('total', type === 'doughnut');
        show('zoom', ZOOM_OK.indexOf(type) !== -1);
        show('spark1', type === 'sparkline');
        show('spark2', type === 'sparkline');
        show('spark3', type === 'sparkline');
        show('xrange', type === 'density');
        show('entrance', FX_OK.indexOf(type) !== -1);
        show('look', ENT_OK.indexOf(type) !== -1);
        show('barradius', BAR_T.indexOf(type) !== -1);
        show('linewidth', LINE_T.indexOf(type) !== -1);
        show('pointstyle', LINE_T.indexOf(type) !== -1);
        show('shadow', FX_OK.indexOf(type) !== -1);
        show('linestyle', ['line', 'area', 'combo', 'radar'].indexOf(type) !== -1);
        show('gridstyle', !round && !TABLES.includes(type) && type !== 'sparkline');
        show('barwidth', BAR_T.indexOf(type) !== -1);
        show('bargap', BAR_T.indexOf(type) !== -1);
        show('holesize', type === 'doughnut');
        show('slicegap', round);
        show('areaopacity', type === 'area' || type === 'radar');
        show('background', true);
        // these draw dark text themselves, so a dark background is not offered
        const darkOk = FX_OK.indexOf(type) !== -1 && ENT_OK.concat(['waterfall', 'pareto', 'density']).indexOf(type) !== -1;
        const darkOption = document.querySelector('#optBackground option[value="dark"]');
        if (darkOption) darkOption.disabled = !darkOk;
        show('target', ['bar', 'hbar', 'histogram', 'combo', 'line', 'area', 'scatter'].indexOf(type) !== -1);
        show('palettes', true);
        hideEmptySections();
    }

    // a section with no usable control is hidden (no empty headings)
    function hideEmptySections() {
        document.querySelectorAll('#customisePanel .opt-section').forEach(function (section) {
            const usable = Array.from(section.querySelectorAll('input, select, button')).some(function (el) {
                for (let n = el; n && n !== section; n = n.parentElement) {
                    if (n.style.display === 'none' && n.id !== 'optBackgroundColor') return false;
                }
                return el.id !== 'optBackgroundColor';
            });
            section.style.display = usable ? '' : 'none';
        });
    }

    function syncControls() {
        const legend = state.legend || {};
        $('optShowTitle').checked = state.show_title === true;
        $('optTitleText').value = state.title_text || '';
        $('optLegendShow').value = typeof legend.show === 'boolean' ? String(legend.show) : '';
        $('optLegendPosition').value = legend.position || 'bottom';
        $('optXTitle').value = state.x_title || '';
        $('optYTitle').value = state.y_title || '';
        $('optGrid').checked = state.grid !== false;
        $('optSmooth').checked = state.smooth !== false;
        $('optFontSize').value = state.font_size || '';
        const refs = state.ref_lines || [];
        $('optValueLabels').checked = state.value_labels === true;
        $('optHighlight').checked = state.highlight === true;
        $('optTrend').checked = state.trendline === true;
        $('optLog').checked = state.log_scale === true;
        $('optForecast').value = state.forecast || '';
        $('optUnusual').checked = state.unusual === true;
        $('optGoal').value = typeof state.goal === 'number' ? state.goal : '';
        $('optWhatIf').value = state.what_if || 0;
        $('optWhatIfText').textContent = `${state.what_if || 0}%`;
        $('optRefAvg').checked = refs.indexOf('avg') !== -1;
        $('optRefMin').checked = refs.indexOf('min') !== -1;
        $('optRefMax').checked = refs.indexOf('max') !== -1;
        $('optSort').value = state.sort || '';
        $('optTopN').value = state.top_n || '';
        $('optLastN').value = state.last_n || '';
        $('optNumFormat').value = state.number_format || 'auto';
        $('optGradient').checked = state.gradient !== false;
        $('optAnimate').checked = state.animate !== false;
        $('optEntrance').value = state.entrance || '';
        $('optBarRadius').value = state.bar_radius === undefined ? '' : state.bar_radius;
        $('optLineWidth').value = state.line_width === undefined ? '' : state.line_width;
        $('optPointStyle').value = state.point_style || '';
        $('optShadow').checked = state.shadow === true;
        $('optLineStyle').value = state.line_style || '';
        $('optGridStyle').value = state.grid_style || '';
        NUMS.forEach(n => { $(n[0]).value = state[n[1]] === undefined ? '' : state[n[1]]; });
        const bg = state.background || '';
        $('optBackground').value = bg.charAt(0) === '#' ? 'custom' : bg;
        $('optBackgroundColor').value = bg.charAt(0) === '#' ? bg : '#ffffff';
        $('optBackgroundColor').style.display = bg.charAt(0) === '#' ? '' : 'none';
        $('optTarget').value = state.target === undefined ? '' : state.target;
        $('optColorAbove').value = state.color_above || '#1f9d6e';
        $('optColorBelow').value = state.color_below || '#e5484d';
        $('optAxis2').checked = state.second_axis === true;
        $('optTotal').checked = state.center_total === true;
        $('optInsight').checked = state.insight === true;
        $('optZoom').checked = state.zoom === true;
        $('optSparkHeader').checked = state.spark_header !== false;
        $('optSparkPoints').checked = state.spark_points === true;
        $('optSparkMinMax').checked = state.spark_minmax === true;
        $('optRowFrom').value = state.row_from || '';
        $('optRowTo').value = state.row_to || '';
        $('optXMin').value = state.x_min === undefined ? '' : state.x_min;
        $('optXMax').value = state.x_max === undefined ? '' : state.x_max;
        applyVisibility();
        colorSig = sig();
        renderColors();
    }

    function readLegend() {
        const show = $('optLegendShow').value;
        const position = $('optLegendPosition').value;
        const legend = {};
        if (show === 'true') legend.show = true;
        if (show === 'false') legend.show = false;
        if (position !== 'bottom') legend.position = position;
        if (Object.keys(legend).length) state.legend = legend;
        else delete state.legend;
    }

    function readFont(clamp) {
        const el = $('optFontSize');
        if (el.value === '') {
            delete state.font_size;
            return;
        }
        const n = parseInt(el.value, 10);
        if (!Number.isFinite(n)) return;
        if (n >= 10 && n <= 24) {
            state.font_size = n;
        } else if (clamp) {
            const c = Math.min(24, Math.max(10, n));
            el.value = c;
            state.font_size = c;
        }
    }

    function bind() {
        listen('optShowTitle', 'change', e => { if (e.target.checked) state.show_title = true; else delete state.show_title; });
        listen('optTitleText', 'input', e => setOrDelete('title_text', e.target.value.trim()));
        listen('optLegendShow', 'change', readLegend);
        listen('optLegendPosition', 'change', readLegend);
        listen('optXTitle', 'input', e => setOrDelete('x_title', e.target.value.trim()));
        listen('optYTitle', 'input', e => setOrDelete('y_title', e.target.value.trim()));
        listen('optGrid', 'change', e => { if (e.target.checked) delete state.grid; else state.grid = false; });
        listen('optSmooth', 'change', e => { if (e.target.checked) delete state.smooth; else state.smooth = false; });
        const flag = (id, key) => listen(id, 'change', e => { if (e.target.checked) state[key] = true; else delete state[key]; });
        flag('optValueLabels', 'value_labels');
        flag('optHighlight', 'highlight');
        flag('optTrend', 'trendline');
        flag('optLog', 'log_scale');
        flag('optUnusual', 'unusual');
        listen('optGoal', 'change', e => { const n = Number(e.target.value); if (e.target.value !== '' && Number.isFinite(n)) state.goal = n; else delete state.goal; });
        listen('optWhatIf', 'input', e => { const n = Number(e.target.value); if (n) state.what_if = n; else delete state.what_if; $('optWhatIfText').textContent = `${n}%`; });
        listen('optForecast', 'change', e => { if (e.target.value) state.forecast = Number(e.target.value); else delete state.forecast; });
        flag('optAxis2', 'second_axis');
        flag('optTotal', 'center_total');
        flag('optInsight', 'insight');
        flag('optZoom', 'zoom');
        flag('optSparkPoints', 'spark_points');
        flag('optSparkMinMax', 'spark_minmax');
        const unflag = (id, key) => listen(id, 'change', e => { if (e.target.checked) delete state[key]; else state[key] = false; });
        unflag('optGradient', 'gradient');
        unflag('optAnimate', 'animate');
        unflag('optSparkHeader', 'spark_header');
        const readRow = (id, key) => { const v = parseInt($(id).value, 10); if (Number.isFinite(v) && v >= 1) state[key] = v; else delete state[key]; };
        listen('optRowFrom', 'change', () => readRow('optRowFrom', 'row_from'));
        listen('optRowTo', 'change', () => readRow('optRowTo', 'row_to'));
        const readRange = (id, key) => { const el = $(id); const v = Number(el.value); if (el.value !== '' && Number.isFinite(v)) state[key] = v; else delete state[key]; };
        listen('optXMin', 'change', () => readRange('optXMin', 'x_min'));
        listen('optXMax', 'change', () => readRange('optXMax', 'x_max'));
        const readRefs = () => {
            const r = [];
            if ($('optRefAvg').checked) r.push('avg');
            if ($('optRefMin').checked) r.push('min');
            if ($('optRefMax').checked) r.push('max');
            if (r.length) state.ref_lines = r; else delete state.ref_lines;
        };
        ['optRefAvg', 'optRefMin', 'optRefMax'].forEach(id => listen(id, 'change', readRefs));
        listen('optEntrance', 'change', e => setOrDelete('entrance', e.target.value));
        listen('optPointStyle', 'change', e => setOrDelete('point_style', e.target.value));
        listen('optShadow', 'change', e => { if (e.target.checked) state.shadow = true; else delete state.shadow; });
        const readInt = (id, key, lo, hi, clamp) => {
            const el = $(id);
            if (el.value === '') { delete state[key]; return; }
            const n = parseInt(el.value, 10);
            if (!Number.isFinite(n)) return;
            if (n >= lo && n <= hi) state[key] = n;
            else if (clamp) { const c = Math.min(hi, Math.max(lo, n)); el.value = c; state[key] = c; }
        };
        listen('optBarRadius', 'input', () => readInt('optBarRadius', 'bar_radius', 0, 20, false));
        listen('optBarRadius', 'change', () => readInt('optBarRadius', 'bar_radius', 0, 20, true));
        listen('optLineWidth', 'input', () => readInt('optLineWidth', 'line_width', 1, 6, false));
        listen('optLineWidth', 'change', () => readInt('optLineWidth', 'line_width', 1, 6, true));
        listen('optLineStyle', 'change', e => setOrDelete('line_style', e.target.value));
        listen('optGridStyle', 'change', e => setOrDelete('grid_style', e.target.value));
        NUMS.forEach(n => {
            listen(n[0], 'input', () => readInt(n[0], n[1], n[2], n[3], false));
            listen(n[0], 'change', () => readInt(n[0], n[1], n[2], n[3], true));
        });
        const readBackground = () => {
            const v = $('optBackground').value;
            $('optBackgroundColor').style.display = v === 'custom' ? '' : 'none';
            setOrDelete('background', v === 'custom' ? $('optBackgroundColor').value : v);
        };
        listen('optBackground', 'change', readBackground);
        listen('optBackgroundColor', 'input', readBackground);
        listen('optTarget', 'input', () => readRange('optTarget', 'target'));
        listen('optColorAbove', 'input', e => { state.color_above = e.target.value; });
        listen('optColorBelow', 'input', e => { state.color_below = e.target.value; });
        document.querySelectorAll('#customisePanel [data-look]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                const look = LOOKS[btn.getAttribute('data-look')] || {};
                LOOK_KEYS.forEach(k => { delete state[k]; });
                Object.keys(look).forEach(k => { state[k] = look[k]; });
                syncControls();
                changed();
            });
        });
        listen('optNumFormat', 'change', e => setOrDelete('number_format', e.target.value === 'auto' ? '' : e.target.value));
        const readTop = clamp => {
            const el = $('optTopN');
            if (el.value === '') { delete state.top_n; return; }
            const n = parseInt(el.value, 10);
            if (!Number.isFinite(n)) return;
            if (n >= 3 && n <= 20) state.top_n = n;
            else if (clamp) { const c = Math.min(20, Math.max(3, n)); el.value = c; state.top_n = c; }
        };
        listen('optTopN', 'input', () => readTop(false));
        listen('optTopN', 'change', () => readTop(true));
        const readLast = clamp => {
            const el = $('optLastN');
            if (el.value === '') { delete state.last_n; return; }
            const n = parseInt(el.value, 10);
            if (!Number.isFinite(n)) return;
            if (n >= 3 && n <= 200) state.last_n = n;
            else if (clamp) { const c = Math.min(200, Math.max(3, n)); el.value = c; state.last_n = c; }
        };
        listen('optLastN', 'input', () => readLast(false));
        listen('optLastN', 'change', () => readLast(true));
        listen('optFontSize', 'input', () => readFont(false));
        listen('optFontSize', 'change', () => readFont(true));
        listen('optColorsReset', 'click', () => {
            delete state.series_colors;
            colorSig = sig();
            renderColors();
        });
        listen('optReset', 'click', () => {
            state = {};
            syncControls();
        });
    }

    // cfg: { getType, getScheme, getSeriesNames, onChange }
    function init(config) {
        cfg = config;
        if (ready || !$('customisePanel')) return;
        bind();
        ready = true;
        syncControls();
    }

    function load(opts) {
        state = (opts && typeof opts === 'object' && !Array.isArray(opts)) ? copy(opts) : {};
        if (ready) syncControls();
    }

    // Call when type, scheme or Y columns may have changed. Cheap when nothing changed.
    function refresh() {
        if (!ready) return;
        applyVisibility();
        const s = sig();
        if (s !== colorSig) {
            colorSig = s;
            renderColors();
        }
    }

    function get() {
        return copy(state);
    }

    // used by the saved palettes (chart_palettes.js); empty list = back to the scheme
    function setColors(list) {
        if (list && list.length) state.series_colors = list.slice(0, MAX_COLORS);
        else delete state.series_colors;
        if (!ready) return;
        colorSig = sig();
        renderColors();
        changed();
    }

    return { init: init, load: load, refresh: refresh, get: get, setColors: setColors };
})();