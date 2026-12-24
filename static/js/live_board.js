// Live Board: builder (sources, panels, save) + runtime (one socket, one chart per panel).
// All text goes in with textContent / createTextNode, never innerHTML, so user text cannot inject markup.
(function () {
    'use strict';

    const $ = id => document.getElementById(id);
    const TYPE_LABELS = {
        bar: 'Bar', hbar: 'Horizontal bar', radar: 'Radar', line: 'Line', area: 'Area', sparkline: 'Sparkline',
        pie: 'Pie', doughnut: 'Doughnut', funnel: 'Funnel', waterfall: 'Waterfall', pareto: 'Pareto',
        histogram: 'Histogram', density: 'Density', boxplot: 'Box plot', scatter: 'Scatter', gauge: 'Gauge', table: 'Table'
    };
    const SCHEMES = [['default', 'Default green'], ['blue', 'Blue tones'], ['purple', 'Purple tones'],
                     ['rainbow', 'Rainbow'], ['cbsafe', 'Colour-blind safe'], ['ocean', 'Ocean'], ['sunset', 'Sunset'], ['pastel', 'Pastel'], ['mono', 'Mono'],
        ['forest', 'Forest'], ['earth', 'Earth'], ['berry', 'Berry'], ['corporate', 'Corporate'], ['neon', 'Neon'], ['contrast', 'High contrast']];
    const WIDTHS = [[3, 'Quarter'], [4, 'Third'], [6, 'Half'], [8, 'Two thirds'], [12, 'Full width']];
    const HEIGHTS = [[3, 'Short'], [4, 'Medium'], [5, 'Tall'], [6, 'Taller']];
    const MAX_FIELDS = 8;
    const MIN_W = 2, MIN_H = 2, MAX_H = 12;      // resize limits (server allows 1..12 columns, 1..12 rows)
    const KIND_LABELS = { sim: 'demo', api: 'API', dataset: 'dataset' };

    const DATASETS = JSON.parse($('lbDatasets').textContent || '[]');

    const state = {
        sources: [],            // saved sources from the server
        canvases: [],           // saved boards (id, title)
        canvas: { id: null, title: '', panels: [] },
        dirty: false,
        editPanel: -1,          // index of the panel being edited, -1 = adding
        editSource: null,       // id of the source being edited, null = new
        fieldRows: [],          // [{name, path}] in the source form
        controllers: [],        // LiveCharts controller per panel (same index as panels)
        running: false,
        runs: {}                // source_id -> {state, msg, errors}
    };
    let socket = null;

    // ---------- tiny helpers ----------
    function h(tag, props) {
        const node = document.createElement(tag);
        Object.keys(props || {}).forEach(function (key) {
            const value = props[key];
            if (key === 'class') node.className = value;
            else if (key === 'text') node.textContent = value;
            else if (key.indexOf('on') === 0) node.addEventListener(key.slice(2), value);
            else node.setAttribute(key, value);
        });
        for (let i = 2; i < arguments.length; i++) {
            [].concat(arguments[i]).forEach(function (kid) { if (kid !== null && kid !== undefined) node.append(kid); });
        }
        return node;
    }

    function csrfToken() {
        const input = document.querySelector('input[name=csrfmiddlewaretoken]');
        return input ? input.value : '';
    }

    async function api(url, method, body) {
        const options = { method: method || 'GET', headers: { 'X-CSRFToken': csrfToken() }, credentials: 'same-origin' };
        if (body !== undefined) {
            options.headers['Content-Type'] = 'application/json';
            options.body = JSON.stringify(body);
        }
        let response;
        let data = {};
        try { response = await fetch(url, options); } catch (err) { throw new Error('Network error'); }
        try { data = await response.json(); } catch (err) { /* not JSON */ }
        if (!response.ok || data.success === false) throw new Error(data.error || ('Request failed (' + response.status + ')'));
        return data;
    }

    function say(id, message, bad) {
        const node = $(id);
        node.textContent = message || '';
        node.classList.toggle('lb-bad', !!bad);
    }

    function fill(select, options, selected) {
        select.textContent = '';
        options.forEach(function (o) { select.append(h('option', { value: String(o[0]), text: o[1] })); });
        if (selected !== undefined && selected !== null) select.value = String(selected);
    }

    function sourceById(id) {
        return state.sources.find(function (s) { return s.id === id; }) || null;
    }

    function setDirty(on) {
        state.dirty = on;
        $('lbDirty').hidden = !on;
    }

    // ---------- layout: flow panels left to right on a 12-column grid ----------
    // Packs panels in array order: each one goes to the spot with the lowest top edge (leftmost on a tie),
    // so a short panel never leaves a hole under it when its neighbour is tall. No overlap. y is in row units.
    function layout(panels) {
        const floor = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0];      // bottom edge of each of the 12 columns
        panels.forEach(function (p) {
            let bestX = 0, bestY = Infinity;
            for (let x = 0; x + p.w <= 12; x++) {
                let top = 0;
                for (let c = x; c < x + p.w; c++) top = Math.max(top, floor[c]);
                if (top < bestY) { bestY = top; bestX = x; }
            }
            p.x = bestX;
            p.y = bestY;
            for (let c = bestX; c < bestX + p.w; c++) floor[c] = bestY + p.h;
        });
    }

    // ---------- status bar + chips ----------
    function setStatus(kind, text) {
        $('lbDot').className = 'status-dot' + (kind ? ' ' + kind : '');
        $('lbStatus').textContent = text;
    }

    function usedSourceIds() {
        const seen = [];
        state.canvas.panels.forEach(function (p) { if (seen.indexOf(p.source_id) === -1) seen.push(p.source_id); });
        return seen;
    }

    function renderChips() {
        const box = $('lbChips');
        box.textContent = '';
        usedSourceIds().forEach(function (sid) {
            const src = sourceById(sid);
            const run = state.runs[sid];
            let label = src ? src.name : ('source ' + sid);
            let cls = 'lb-chip';
            if (run) {
                if (run.state === 'finished') { label += ': finished' + (run.msg ? ' (' + run.msg + ')' : ''); cls += ' finished'; }
                else if (run.errors > 0) { label += ': running, ' + run.errors + ' problem(s)'; cls += ' warn'; }
                else if (run.state === 'running') { label += ': running'; cls += ' running'; }
                else if (run.state === 'lost') { label += ': connection lost'; cls += ' warn'; }
                else { label += ': starting'; }
            }
            box.append(h('span', { class: cls, title: run && run.msg ? run.msg : '', text: label }));
        });
    }

    function refreshButtons() {
        $('lbStart').disabled = state.running;
        $('lbStop').disabled = !state.running;
    }

    // ---------- grid of panels ----------
    function panelTitle(p) {
        const src = sourceById(p.source_id);
        return p.title || ((src ? src.name : 'Missing source') + ' / ' + p.field);
    }

    function clamp(n, lo, hi) { return Math.max(lo, Math.min(hi, n)); }

    function gridEl() { return $('lbGrid'); }

    function makeCard(p) {
        // buttons look the panel up by object, not by index, because drag changes the order
        return h('div', { class: 'lb-panel' },
            h('div', { class: 'lb-panel-head' },
                h('button', { type: 'button', class: 'lb-grip', text: '::', title: 'Drag to move' }),
                h('span', { class: 'lb-panel-title', text: panelTitle(p) }),
                h('button', { type: 'button', text: 'Edit', onclick: function () { editPanel(state.canvas.panels.indexOf(p)); } }),
                h('button', { type: 'button', text: 'Remove', onclick: function () { removePanel(state.canvas.panels.indexOf(p)); } })),
            h('div', { class: 'lb-canvas-wrap' }, h('canvas')),
            h('span', { class: 'lb-resize', title: 'Drag to resize' }));
    }

    // card must already be inside the grid (Chart.js measures it)
    function mountCard(card, p) {
        bindMove(card.querySelector('.lb-grip'), card, p);
        bindResize(card.querySelector('.lb-resize'), card, p);
        const ctl = window.LiveCharts.create(card.querySelector('canvas'));
        ctl.setType(p.chart_type);
        ctl.setScheme(p.scheme);
        ctl.setOptions(p.options);
        ctl.setMax(p.max_points);
        ctl.setSpeed(500);
        return ctl;
    }

    // push w / h of every panel to its card (same order as the array)
    function applyGeometry() {
        gridEl().classList.add('lb-packed');
        const cards = gridEl().children;
        state.canvas.panels.forEach(function (p, i) {
            if (!cards[i]) return;
            cards[i].style.gridColumn = (p.x + 1) + ' / span ' + p.w;
            cards[i].style.gridRow = (p.y + 1) + ' / span ' + p.h;
            cards[i].style.setProperty('--h', String(p.h));
        });
    }

    function renderGrid() {
        state.controllers.forEach(function (ctl) { if (ctl) ctl.clear(); });
        state.controllers = [];
        const grid = gridEl();
        grid.textContent = '';
        const panels = state.canvas.panels;
        $('lbEmpty').hidden = panels.length > 0;
        panels.forEach(function (p, index) {
            const card = makeCard(p);
            grid.append(card);
            state.controllers[index] = mountCard(card, p);
        });
        applyGeometry();
        renderChips();
    }

    // move panel `from` to slot `to`: array, controllers and card move together, charts keep their points
    function movePanel(from, to) {
        const panels = state.canvas.panels;
        if (from === to || from < 0 || to < 0 || from >= panels.length || to >= panels.length) return;
        const editing = state.editPanel === -1 ? null : panels[state.editPanel];
        const cards = [].slice.call(gridEl().children);
        gridEl().insertBefore(cards[from], from < to ? cards[to].nextSibling : cards[to]);
        panels.splice(to, 0, panels.splice(from, 1)[0]);
        state.controllers.splice(to, 0, state.controllers.splice(from, 1)[0]);
        state.editPanel = editing ? panels.indexOf(editing) : -1;
        layout(panels);
        applyGeometry();
        setDirty(true);
        window.dispatchEvent(new window.Event('resize'));
    }

    function bindMove(grip, card, p) {
        grip.addEventListener('pointerdown', function (e) {
            if (e.pointerType === 'mouse' && e.button !== 0) return;
            e.preventDefault();
            if (grip.setPointerCapture) grip.setPointerCapture(e.pointerId);
            let target = null;
            card.classList.add('lb-dragging');
            function mark(next) {
                if (next === target) return;
                if (target) target.classList.remove('lb-drop');
                target = next;
                if (target) target.classList.add('lb-drop');
            }
            function over(ev) {
                const el = document.elementFromPoint(ev.clientX, ev.clientY);
                const hit = el && el.closest ? el.closest('.lb-panel') : null;
                mark(hit && hit !== card && hit.parentNode === gridEl() ? hit : null);
            }
            function finish(ev) {
                grip.removeEventListener('pointermove', over);
                grip.removeEventListener('pointerup', finish);
                grip.removeEventListener('pointercancel', finish);
                card.classList.remove('lb-dragging');
                const dropOn = ev.type === 'pointerup' ? target : null;
                mark(null);
                if (dropOn) movePanel(state.canvas.panels.indexOf(p), [].indexOf.call(gridEl().children, dropOn));
            }
            grip.addEventListener('pointermove', over);
            grip.addEventListener('pointerup', finish);
            grip.addEventListener('pointercancel', finish);
        });
    }

    function bindResize(handle, card, p) {
        handle.addEventListener('pointerdown', function (e) {
            if (e.pointerType === 'mouse' && e.button !== 0) return;
            e.preventDefault();
            if (handle.setPointerCapture) handle.setPointerCapture(e.pointerId);
            const grid = gridEl();
            const gap = parseFloat(window.getComputedStyle(grid).columnGap) || 12;
            const colStep = (grid.getBoundingClientRect().width - 11 * gap) / 12 + gap;   // one column + one gap
            const rowGap = parseFloat(window.getComputedStyle(grid).rowGap) || 12;
            const rowStep = (card.getBoundingClientRect().height + rowGap) / p.h;         // one row unit + one gap in px
            const x0 = e.clientX, y0 = e.clientY, w0 = p.w, h0 = p.h;
            card.classList.add('lb-resizing');
            function move(ev) {
                const w = clamp(Math.round(w0 + (ev.clientX - x0) / colStep), MIN_W, 12);
                const rows = clamp(Math.round(h0 + (ev.clientY - y0) / rowStep), MIN_H, MAX_H);
                if (w === p.w && rows === p.h) return;
                p.w = w;
                p.h = rows;
                layout(state.canvas.panels);
                applyGeometry();
                setDirty(true);
            }
            function finish() {
                handle.removeEventListener('pointermove', move);
                handle.removeEventListener('pointerup', finish);
                handle.removeEventListener('pointercancel', finish);
                card.classList.remove('lb-resizing');
                window.dispatchEvent(new window.Event('resize'));
            }
            handle.addEventListener('pointermove', move);
            handle.addEventListener('pointerup', finish);
            handle.addEventListener('pointercancel', finish);
        });
    }

    // ---------- sources list + form ----------
    function renderSources() {
        const list = $('lbSourceList');
        list.textContent = '';
        if (!state.sources.length) list.append(h('li', {}, h('span', { class: 'lb-name', text: 'No sources yet' })));
        state.sources.forEach(function (s) {
            list.append(h('li', {},
                h('span', { class: 'lb-name', text: s.name, title: s.name }),
                h('span', { class: 'lb-tag', text: KIND_LABELS[s.kind] || s.kind }),
                h('button', { type: 'button', class: 'btn btn-secondary btn-sm', text: 'Edit', onclick: function () { openSourceForm(s); } }),
                h('button', { type: 'button', class: 'btn btn-secondary btn-sm', text: 'Delete', onclick: function () { deleteSource(s); } })));
        });
        fill($('lbPSource'), state.sources.map(function (s) { return [s.id, s.name]; }));
        fillPanelFields();
    }

    function datasetById(id) {
        return DATASETS.find(function (d) { return d.id === Number(id); }) || null;
    }

    function kindChanged() {
        const kind = $('lbSKind').value;
        $('lbSApi').hidden = kind !== 'api';
        $('lbSData').hidden = kind !== 'dataset';
        $('lbSFieldsWrap').hidden = kind === 'sim';
        $('lbSFieldHelp').textContent = kind === 'api' ? 'Name shown on panels, and the dot path to the number, e.g. data.amount'
            : 'Name shown on panels, and the numeric column';
        if (kind === 'dataset') datasetChanged();
        renderFieldRows();
    }

    function datasetChanged() {
        const ds = datasetById($('lbSDataset').value);
        const columns = ds ? ds.columns : [];
        fill($('lbSLabelCol'), columns.map(function (c) { return [c, c]; }));
    }

    function renderFieldRows() {
        const kind = $('lbSKind').value;
        const box = $('lbSFields');
        box.textContent = '';
        const ds = datasetById($('lbSDataset').value);
        state.fieldRows.forEach(function (row, i) {
            const name = h('input', { type: 'text', class: 'form-control', maxlength: '40', placeholder: 'Name', value: row.name,
                                      oninput: function (e) { row.name = e.target.value; } });
            let path;
            if (kind === 'dataset') {
                path = h('select', { class: 'form-select', onchange: function (e) { row.path = e.target.value; } });
                fill(path, (ds ? ds.columns : []).map(function (c) { return [c, c]; }), row.path || undefined);
                if (!row.path && ds && ds.columns.length) row.path = path.value;
            } else {
                path = h('input', { type: 'text', class: 'form-control', maxlength: '200', placeholder: 'data.amount', value: row.path,
                                    oninput: function (e) { row.path = e.target.value; } });
            }
            const remove = h('button', { type: 'button', class: 'btn btn-secondary btn-sm', text: 'x', title: 'Remove field',
                                         onclick: function () { state.fieldRows.splice(i, 1); renderFieldRows(); } });
            box.append(h('div', { class: 'lb-field-row' }, name, path, remove));
        });
        $('lbSFieldAdd').disabled = state.fieldRows.length >= MAX_FIELDS;
    }

    function openSourceForm(source) {
        state.editSource = source ? source.id : null;
        say('lbSMsg', '');
        $('lbSName').value = source ? source.name : '';
        $('lbSKind').value = source ? source.kind : 'sim';
        $('lbSPoll').value = source ? source.poll_seconds : 3;
        $('lbSUrl').value = source ? source.url : '';
        $('lbSLabel').value = source && source.kind === 'api' ? source.label_path : '';
        $('lbSSample').hidden = true;
        fill($('lbSDataset'), DATASETS.map(function (d) { return [d.id, d.name]; }), source && source.dataset_id ? source.dataset_id : undefined);
        datasetChanged();
        if (source && source.kind === 'dataset' && source.label_path) $('lbSLabelCol').value = source.label_path;
        state.fieldRows = source && source.kind !== 'sim'
            ? source.value_fields.map(function (f) { return { name: f.name, path: f.path }; })
            : [{ name: '', path: '' }];
        $('lbSForm').hidden = false;
        kindChanged();
    }

    function closeSourceForm() {
        $('lbSForm').hidden = true;
        state.editSource = null;
    }

    async function saveSource() {
        const kind = $('lbSKind').value;
        const body = { name: $('lbSName').value, kind: kind, poll_seconds: Number($('lbSPoll').value) };
        if (state.editSource !== null) body.id = state.editSource;
        if (kind === 'api') {
            body.url = $('lbSUrl').value;
            body.label_path = $('lbSLabel').value;
        } else if (kind === 'dataset') {
            body.dataset_id = Number($('lbSDataset').value);
            body.label_path = $('lbSLabelCol').value;
        }
        if (kind !== 'sim') {
            body.value_fields = state.fieldRows
                .filter(function (r) { return r.name.trim() || r.path.trim(); })
                .map(function (r) { return { name: r.name.trim(), path: r.path.trim() }; });
        }
        try {
            await api('/live-source-save', 'POST', body);
            await loadSources();
            closeSourceForm();
            say('lbBoardMsg', 'Source saved.');
        } catch (err) {
            say('lbSMsg', err.message, true);
        }
    }

    async function deleteSource(source) {
        if (!window.confirm('Delete source "' + source.name + '"?')) return;
        try {
            await api('/live-source-delete/' + source.id, 'DELETE');
            await loadSources();
            say('lbBoardMsg', 'Source deleted.');
        } catch (err) {
            say('lbBoardMsg', err.message, true);
        }
    }

    function testApi() {
        const url = $('lbSUrl').value.trim();
        const box = $('lbSSample');
        box.hidden = false;
        if (!url) { box.textContent = 'Type the URL first.'; return; }
        box.textContent = 'Testing...';
        socket.emit('test_api_endpoint', { api_url: url });
    }

    // ---------- panels ----------
    function fillPanelFields(selected) {
        const src = sourceById(Number($('lbPSource').value));
        fill($('lbPField'), (src ? src.value_fields : []).map(function (f) { return [f.name, f.name]; }), selected);
    }

    function resetPanelForm() {
        state.editPanel = -1;
        styleForm.set({});
        styleForm.setType($('lbPType').value);
        $('lbPAdd').textContent = 'Add panel';
        $('lbPCancel').hidden = true;
        $('lbPTitle').value = '';
        $('lbPMax').value = 20;
        say('lbPMsg', '');
    }

    let styleForm = null;   // the Style controls of the panel form (live_options.js)

    function ensureOption(select, value, unit) {
        const v = String(value);
        if (![].some.call(select.options, function (o) { return o.value === v; })) select.append(h('option', { value: v, text: v + ' ' + unit }));
    }

    function editPanel(index) {
        if (index < 0) return;
        const p = state.canvas.panels[index];
        state.editPanel = index;
        $('lbPSource').value = String(p.source_id);
        fillPanelFields(p.field);
        $('lbPType').value = p.chart_type;
        $('lbPScheme').value = p.scheme;
        styleForm.set(p.options);
        styleForm.setType(p.chart_type);
        $('lbPTitle').value = p.title;
        ensureOption($('lbPW'), p.w, 'columns');
        ensureOption($('lbPH'), p.h, 'rows');
        $('lbPW').value = String(p.w);
        $('lbPH').value = String(p.h);
        $('lbPMax').value = p.max_points;
        $('lbPAdd').textContent = 'Update panel';
        $('lbPCancel').hidden = false;
        say('lbPMsg', '');
    }

    function removePanel(index) {
        if (index < 0) return;
        const panels = state.canvas.panels;
        if (state.controllers[index]) state.controllers[index].clear();
        state.controllers.splice(index, 1);
        gridEl().children[index].remove();
        panels.splice(index, 1);
        if (state.editPanel === index) resetPanelForm();
        else if (state.editPanel > index) state.editPanel -= 1;
        layout(panels);
        applyGeometry();
        $('lbEmpty').hidden = panels.length > 0;
        renderChips();
        setDirty(true);
    }

    function submitPanel() {
        const sourceId = Number($('lbPSource').value);
        if (!sourceById(sourceId)) { say('lbPMsg', 'Add a source first.', true); return; }
        const field = $('lbPField').value;
        if (!field) { say('lbPMsg', 'Pick a field.', true); return; }
        const max = Math.round(Number($('lbPMax').value));
        if (!(max >= 5 && max <= 100)) { say('lbPMsg', 'Points shown must be 5 to 100.', true); return; }
        if (state.editPanel === -1 && state.canvas.panels.length >= 12) { say('lbPMsg', 'A board holds at most 12 panels.', true); return; }
        const panel = {
            source_id: sourceId, field: field, chart_type: $('lbPType').value, scheme: $('lbPScheme').value, options: styleForm.get(),
            title: $('lbPTitle').value.trim(), max_points: max, w: Number($('lbPW').value), h: Number($('lbPH').value), x: 0, y: 0
        };
        const sources = usedSourceIds();
        const adds = state.editPanel === -1 || state.canvas.panels[state.editPanel].source_id !== sourceId;
        if (adds && sources.indexOf(sourceId) === -1 && sources.length >= 6) {
            say('lbPMsg', 'A board can use at most 6 different sources.', true);
            return;
        }
        const editing = state.editPanel !== -1;
        const index = editing ? state.editPanel : state.canvas.panels.length;
        const old = editing ? state.canvas.panels[index] : null;
        const grid = gridEl();
        if (!editing) {                                   // add: only the new card is built, other charts keep their points
            state.canvas.panels.push(panel);
            resetPanelForm();
            layout(state.canvas.panels);
            const card = makeCard(panel);
            grid.append(card);
            state.controllers[index] = mountCard(card, panel);
            $('lbEmpty').hidden = true;
        } else if (old.source_id === panel.source_id && old.field === panel.field
                   && old.chart_type === panel.chart_type && old.max_points === panel.max_points) {
            old.title = panel.title;                      // look only: same chart object, points stay
            old.scheme = panel.scheme;
            old.options = panel.options;
            old.w = panel.w;
            old.h = panel.h;
            resetPanelForm();
            layout(state.canvas.panels);
            grid.children[index].querySelector('.lb-panel-title').textContent = panelTitle(old);
            state.controllers[index].setScheme(old.scheme);
            state.controllers[index].setOptions(old.options);
        } else {                                          // data changed: rebuild this one panel only
            if (state.controllers[index]) state.controllers[index].clear();
            state.canvas.panels[index] = panel;
            resetPanelForm();
            layout(state.canvas.panels);
            const card = makeCard(panel);
            grid.replaceChild(card, grid.children[index]);
            state.controllers[index] = mountCard(card, panel);
        }
        applyGeometry();
        renderChips();
        setDirty(true);
        window.dispatchEvent(new window.Event('resize'));
        if (state.running) ensureStarted();
    }

    // ---------- boards: load / save / delete ----------
    async function loadSources() {
        const data = await api('/live-sources');
        state.sources = data.sources;
        renderSources();
        renderGrid();
    }

    function renderCanvasSelect() {
        const options = [['', state.canvas.id === null ? '(unsaved board)' : '(new board)']]
            .concat(state.canvases.map(function (c) { return [c.id, c.title + ' (' + c.panels_count + ')']; }));
        fill($('lbCanvasSelect'), options, state.canvas.id === null ? '' : state.canvas.id);
        $('lbTitle').value = state.canvas.title;
    }

    async function loadCanvasList() {
        const data = await api('/live-canvases');
        state.canvases = data.canvases;
        renderCanvasSelect();
    }

    function newBoard() {
        stopAll();
        state.canvas = { id: null, title: 'My live board', panels: [] };
        state.runs = {};
        resetPanelForm();
        renderCanvasSelect();
        renderGrid();
        setDirty(false);
        say('lbBoardMsg', '');
    }

    async function openBoard(id) {
        stopAll();
        const data = await api('/live-canvas/' + id);
        state.canvas = {
            id: data.canvas.id, title: data.canvas.title,
            panels: data.canvas.panels.map(function (p) {
                return { source_id: p.source_id, field: p.field, chart_type: p.chart_type, scheme: p.scheme, title: p.title,
                         max_points: p.max_points, options: p.options, w: p.w, h: p.h, x: p.x, y: p.y };
            })
        };
        state.runs = {};
        resetPanelForm();
        layout(state.canvas.panels);
        renderCanvasSelect();
        renderGrid();
        setDirty(false);
        say('lbBoardMsg', '');
    }

    async function saveBoard() {
        const title = $('lbTitle').value.trim();
        state.canvas.title = title;
        try {
            const body = { title: title, panels: state.canvas.panels.map(function (p) {
                return { source_id: p.source_id, field: p.field, chart_type: p.chart_type, scheme: p.scheme, title: p.title,
                         max_points: p.max_points, options: p.options, x: p.x, y: p.y, w: p.w, h: p.h };
            }) };
            if (state.canvas.id !== null) body.id = state.canvas.id;
            const data = await api('/live-canvas-save', 'POST', body);
            state.canvas.id = data.canvas.id;
            await loadCanvasList();
            setDirty(false);
            say('lbBoardMsg', 'Board saved.');
        } catch (err) {
            say('lbBoardMsg', err.message, true);
        }
    }

    async function deleteBoard() {
        if (state.canvas.id === null) { newBoard(); return; }
        if (!window.confirm('Delete board "' + state.canvas.title + '"?')) return;
        try {
            await api('/live-canvas-delete/' + state.canvas.id, 'DELETE');
            await loadCanvasList();
            newBoard();
            say('lbBoardMsg', 'Board deleted.');
        } catch (err) {
            say('lbBoardMsg', err.message, true);
        }
    }

    // ---------- runtime ----------
    function startSource(sid) {
        state.runs[sid] = { state: 'starting', msg: '', errors: 0 };
        socket.emit('start_source', { source_id: sid });
    }

    function ensureStarted() {
        usedSourceIds().forEach(function (sid) {
            const run = state.runs[sid];
            if (!run || run.state === 'lost') startSource(sid);
        });
        renderChips();
    }

    function startAll() {
        const ids = usedSourceIds();
        if (!ids.length) { say('lbRunMsg', 'Add a panel first.', true); return; }
        say('lbRunMsg', '');
        state.running = true;
        state.runs = {};
        ids.forEach(startSource);
        setStatus('streaming', 'Streaming');
        refreshButtons();
        renderChips();
    }

    function stopAll() {
        Object.keys(state.runs).forEach(function (sid) { socket.emit('stop_source', { source_id: Number(sid) }); });
        state.running = false;
        state.runs = {};
        setStatus(socket && socket.connected ? 'connected' : '', socket && socket.connected ? 'Connected' : 'Disconnected');
        refreshButtons();
        renderChips();
    }

    // from the Boards page "Run": start as soon as the socket is up (the connect handler starts every source)
    function autoRun() {
        if (!usedSourceIds().length) return;
        if (socket.connected) { startAll(); return; }
        state.running = true;
        state.runs = {};
        setStatus('streaming', 'Starting...');
        refreshButtons();
    }

    function allFinished() {
        const ids = usedSourceIds();
        return ids.length > 0 && ids.every(function (sid) { return state.runs[sid] && state.runs[sid].state === 'finished'; });
    }

    function onPoint(msg) {
        if (!msg || !msg.data) return;
        const run = state.runs[msg.source_id];
        if (!run) return;                                   // late point of a stopped run
        run.state = 'running';
        const values = msg.data.v || {};
        state.canvas.panels.forEach(function (p, index) {
            if (p.source_id !== msg.source_id) return;
            const value = values[p.field];
            const ctl = state.controllers[index];
            if (ctl && typeof value === 'number' && isFinite(value)) ctl.push({ label: String(msg.data.label), value: value });
        });
    }

    function wireSocket() {
        socket = window.io();
        socket.on('connect', function () {
            setStatus(state.running ? 'streaming' : 'connected', state.running ? 'Streaming' : 'Connected');
            if (state.running) { state.runs = {}; usedSourceIds().forEach(startSource); renderChips(); }   // resume after a drop
        });
        socket.on('connect_error', function () { setStatus('', 'Disconnected, retrying...'); });
        socket.on('disconnect', function () {
            setStatus('', 'Disconnected, retrying...');
            Object.keys(state.runs).forEach(function (sid) { state.runs[sid].state = 'lost'; });
            renderChips();
        });
        socket.on('source_started', function (msg) {
            if (state.runs[msg.source_id]) state.runs[msg.source_id].state = 'running';
            renderChips();
        });
        socket.on('source_point', onPoint);
        socket.on('source_error', function (msg) {
            const run = msg && state.runs[msg.source_id];
            if (run) { run.errors += 1; run.msg = msg.message; if (run.state === 'starting') run.state = 'error'; }
            else say('lbRunMsg', msg && msg.message ? msg.message : 'Error', true);
            renderChips();
        });
        socket.on('source_finished', function (msg) {
            const run = state.runs[msg.source_id];
            if (!run) return;
            run.state = 'finished';
            run.msg = msg.reason || '';
            if (allFinished()) {
                state.running = false;
                setStatus('connected', 'Finished');
                refreshButtons();
            }
            renderChips();
        });
        socket.on('source_stopped', function () { /* nothing to do, UI already updated */ });
        socket.on('error', function (msg) { say('lbRunMsg', msg && msg.message ? msg.message : 'Error', true); });
        socket.on('api_test_success', function (msg) {
            let text;
            try { text = JSON.stringify(msg.sample_data, null, 2); } catch (err) { text = String(msg.sample_data); }
            $('lbSSample').hidden = false;
            $('lbSSample').textContent = text.length > 1500 ? text.slice(0, 1500) + '\n...' : text;
        });
        socket.on('api_test_failed', function (msg) {
            $('lbSSample').hidden = false;
            $('lbSSample').textContent = msg && msg.message ? msg.message : 'Test failed';
        });
    }

    function setSideHidden(hidden) {
        $('lbLayout').classList.toggle('lb-side-hidden', hidden);
        $('lbSideToggle').textContent = hidden ? 'Show settings' : 'Hide settings';
        try { window.localStorage.setItem('lbSideHidden', hidden ? '1' : '0'); } catch (err) { /* storage blocked */ }
        window.dispatchEvent(new window.Event('resize'));      // charts re-measure their new width
    }

    // ---------- init ----------
    function init() {
        const groups = $('lbPType');
        window.LiveCharts.GROUPS.forEach(function (group) {
            const og = h('optgroup', { label: group[0] });
            group[1].forEach(function (type) { og.append(h('option', { value: type, text: TYPE_LABELS[type] || type })); });
            groups.append(og);
        });
        fill($('lbPScheme'), SCHEMES);
        styleForm = window.LiveOptions.mount($('lbStyleBox'));
        styleForm.setType(groups.value);
        groups.addEventListener('change', function () { styleForm.setType(groups.value); });
        fill($('lbPW'), WIDTHS, 6);
        fill($('lbPH'), HEIGHTS, 4);

        $('lbSourceAdd').addEventListener('click', function () { openSourceForm(null); });
        $('lbSCancel').addEventListener('click', closeSourceForm);
        $('lbSSave').addEventListener('click', saveSource);
        $('lbSKind').addEventListener('change', function () {
            state.fieldRows = $('lbSKind').value === 'sim' ? [] : [{ name: '', path: '' }];
            kindChanged();
        });
        $('lbSDataset').addEventListener('change', function () {
            datasetChanged();
            state.fieldRows.forEach(function (r) { r.path = ''; });
            renderFieldRows();
        });
        $('lbSFieldAdd').addEventListener('click', function () {
            if (state.fieldRows.length < MAX_FIELDS) { state.fieldRows.push({ name: '', path: '' }); renderFieldRows(); }
        });
        $('lbSTest').addEventListener('click', testApi);

        $('lbPSource').addEventListener('change', function () { fillPanelFields(); });
        $('lbPAdd').addEventListener('click', submitPanel);
        $('lbPCancel').addEventListener('click', resetPanelForm);

        $('lbSave').addEventListener('click', saveBoard);
        $('lbNew').addEventListener('click', function () {
            if (state.dirty && !window.confirm('Discard unsaved changes?')) return;
            newBoard();
        });
        $('lbDelete').addEventListener('click', deleteBoard);
        $('lbCanvasSelect').addEventListener('change', function (e) {
            if (state.dirty && !window.confirm('Discard unsaved changes?')) { renderCanvasSelect(); return; }
            if (e.target.value === '') newBoard(); else openBoard(Number(e.target.value)).catch(function (err) { say('lbBoardMsg', err.message, true); });
        });
        $('lbTitle').addEventListener('input', function (e) { state.canvas.title = e.target.value; setDirty(true); });

        $('lbSideToggle').addEventListener('click', function () { setSideHidden(!$('lbLayout').classList.contains('lb-side-hidden')); });
        try { if (window.localStorage.getItem('lbSideHidden') === '1') setSideHidden(true); } catch (err) { /* storage blocked */ }
        $('lbStart').addEventListener('click', startAll);
        $('lbStop').addEventListener('click', stopAll);
        $('lbClear').addEventListener('click', function () { state.controllers.forEach(function (c) { if (c) c.clear(); }); });
        window.addEventListener('beforeunload', function (e) { if (state.dirty) { e.preventDefault(); e.returnValue = ''; } });

        window.LiveBoard = {                       // read-only hook for live_board_export.js
            controllers: function () { return state.controllers; },
            title: function () { return state.canvas.title; },
            canvasId: function () { return state.canvas.id; },
            panelCount: function () { return state.canvas.panels.length; },
            running: function () { return state.running; },
            hasData: function () { return state.controllers.some(function (c) { return c && c.hasData(); }); }
        };

        wireSocket();
        refreshButtons();
        newBoard();
        Promise.all([loadSources(), loadCanvasList()]).then(function () {
            const wanted = Number(new URLSearchParams(window.location.search).get('canvas'));
            const first = state.canvases.find(function (c) { return c.id === wanted; }) || state.canvases[0];
            if (first) {
                return openBoard(first.id).then(function () {
                    if (new URLSearchParams(window.location.search).get('run') === '1' && first.id === wanted) autoRun();
                });
            }
        }).catch(function (err) { say('lbBoardMsg', err.message, true); });
    }

    document.addEventListener('DOMContentLoaded', init);
})();
