// Style controls for live charts (live page and live board). Same option names as the saved
// charts, so LiveCharts hands them straight to FluxionChart.buildConfig.
window.LiveOptions = (function () {
    const AXIS = ['bar', 'hbar', 'line', 'area', 'scatter', 'radar', 'histogram', 'waterfall', 'pareto', 'density', 'boxplot'];
    const TARGET = ['bar', 'hbar', 'line', 'area', 'scatter', 'histogram'];
    // [option key, label, chart types, choices | 'number' | 'target', min, max]
    const FIELDS = [
        ['line_style', 'Line style', ['line', 'area', 'radar'],
            [['', 'Solid'], ['dashed', 'Dashed'], ['dotted', 'Dotted'], ['stepped', 'Stepped']]],
        ['grid_style', 'Grid style', AXIS, [['', 'Solid'], ['dashed', 'Dashed'], ['dotted', 'Dotted']]],
        ['bar_width', 'Bar width % (10-100)', ['bar', 'hbar', 'histogram'], 'number', 10, 100],
        ['bar_gap', 'Space between bars % (0-80)', ['bar', 'hbar', 'histogram'], 'number', 0, 80],
        ['hole_size', 'Hole size % (0-85)', ['doughnut'], 'number', 0, 85],
        ['slice_gap', 'Space between slices (0-20)', ['pie', 'doughnut'], 'number', 0, 20],
        ['area_opacity', 'Area opacity % (5-100)', ['area', 'radar'], 'number', 5, 100],
        ['target', 'Colour by target value', TARGET, 'target']
    ];

    function el(tag, props, children) {
        const node = Object.assign(document.createElement(tag), props || {});
        (children || []).forEach(c => node.append(c));
        return node;
    }

    function options(select, choices) {
        select.replaceChildren(...choices.map(c => el('option', { value: c[0], textContent: c[1] })));
    }

    function mount(box, onChange) {
        let state = {};
        let type = 'line';
        let saved = [];
        const rows = {};
        const inputs = {};

        function changed() { if (onChange) onChange(get()); }

        function put(key, value) {
            if (value === '' || value === undefined) delete state[key];
            else state[key] = value;
            changed();
        }

        function row(key, label, controls) {
            rows[key] = el('div', { className: 'control-group' },
                [el('label', { className: 'control-label', textContent: label })].concat(controls));
            box.append(rows[key]);
        }

        function color(key, label) {
            const input = el('input', { type: 'color' });
            input.setAttribute('aria-label', label);
            input.addEventListener('input', () => put(key, input.value));
            inputs[key] = input;
            return el('div', {}, [input, ' ' + label]);
        }

        FIELDS.forEach(function (f) {
            const key = f[0];
            let input;
            if (Array.isArray(f[3])) {
                input = el('select', { className: 'form-select' });
                options(input, f[3]);
                input.addEventListener('change', () => put(key, input.value));
            } else {
                input = el('input', { type: 'number', className: 'form-control', placeholder: 'Default', step: f[3] === 'target' ? 'any' : '1' });
                input.addEventListener('change', function () {
                    let v = input.value === '' ? '' : Number(input.value);
                    if (v !== '' && f[3] === 'number') {
                        v = Math.max(f[4], Math.min(f[5], Math.round(v)));
                        input.value = v;
                    }
                    put(key, v);
                });
            }
            input.setAttribute('aria-label', f[1]);
            inputs[key] = input;
            row(key, f[1], f[3] === 'target'
                ? [input, color('color_above', 'At or above target'), color('color_below', 'Below target')]
                : [input]);
        });

        const bg = el('select', { className: 'form-select' });
        options(bg, [['', 'None'], ['light', 'Light'], ['dark', 'Dark'], ['custom', 'Custom colour']]);
        const bgColor = el('input', { type: 'color', value: '#ffffff' });
        bgColor.setAttribute('aria-label', 'Background colour');
        function readBg() {
            bgColor.hidden = bg.value !== 'custom';
            put('background', bg.value === 'custom' ? bgColor.value : bg.value);
        }
        bg.addEventListener('change', readBg);
        bgColor.addEventListener('input', readBg);
        row('background', 'Chart background', [bg, bgColor]);

        const palette = el('select', { className: 'form-select' });
        palette.addEventListener('change', function () {
            if (palette.value === 'current') return;
            const found = saved.find(p => String(p.id) === palette.value);
            put('series_colors', found ? found.colors.slice() : '');
        });
        row('series_colors', 'My palette', [palette]);

        function showPalette() {
            const mine = state.series_colors ? JSON.stringify(state.series_colors) : '';
            const found = saved.find(p => JSON.stringify(p.colors) === mine);
            const choices = [['', 'None (use the scheme)']].concat(saved.map(p => [String(p.id), p.name]));
            if (mine && !found) choices.push(['current', 'Colours of this chart']);
            options(palette, choices);
            palette.value = !mine ? '' : found ? String(found.id) : 'current';
        }

        function setType(t) {
            type = t;
            FIELDS.forEach(f => { rows[f[0]].hidden = f[2].indexOf(t) === -1; });
            rows.background.hidden = rows.series_colors.hidden = t === 'table' || t === 'sparkline';
        }

        function set(value) {
            state = Object.assign({}, value);
            FIELDS.forEach(f => { inputs[f[0]].value = state[f[0]] === undefined ? '' : state[f[0]]; });
            inputs.color_above.value = state.color_above || '#1f9d6e';
            inputs.color_below.value = state.color_below || '#e5484d';
            const b = state.background || '';
            bg.value = b.charAt(0) === '#' ? 'custom' : b;
            bgColor.value = b.charAt(0) === '#' ? b : '#ffffff';
            bgColor.hidden = b.charAt(0) !== '#';
            showPalette();
        }

        function get() { return Object.assign({}, state); }

        set({});
        setType(type);
        fetch('/palettes', { credentials: 'same-origin' })
            .then(r => r.ok ? r.json() : { palettes: [] })
            .then(d => { saved = d.palettes; showPalette(); })
            .catch(function () { /* palettes are optional */ });

        return { get: get, set: set, setType: setType };
    }

    return { mount: mount };
})();
