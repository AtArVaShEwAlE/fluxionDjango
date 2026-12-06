// Filters for the chart builder (Phase 29G): narrow the rows a chart uses. Up to 3.
// Text column -> tick the values to keep. Number column -> min and max.
// FluxionFilters.get() returns [{c, v:[...]} | {c, min, max}], the same shape the server saves and cleans.
window.FluxionFilters = (function () {
    const MAX = 3;
    const rows = [];
    const cache = {};
    let columns = [];
    let urlFor = null;      // (column) -> url that returns that column's values
    let onChange = function () {};
    let root = null;
    let addBtn = null;

    function el(tag, cls, text) {
        const n = document.createElement(tag);
        if (cls) n.className = cls;
        if (text !== undefined) n.textContent = text;
        return n;
    }

    function addStyle() {
        if (document.getElementById('fxFilterStyle')) return;
        const st = document.createElement('style');
        st.id = 'fxFilterStyle';
        st.textContent = [
            '.fx-frow{border:1px solid #3a3a3a;border-radius:8px;padding:.6rem;margin-bottom:.6rem;}',
            '.fx-frow-head{display:flex;gap:.4rem;align-items:center;}',
            '.fx-frow-head select{flex:1;min-width:0;}',
            '.fx-vals{max-height:150px;overflow:auto;margin-top:.5rem;font-size:.85rem;}',
            '.fx-vals label{display:flex;gap:.4rem;align-items:center;padding:.1rem 0;cursor:pointer;}',
            '.fx-note{font-size:.8rem;opacity:.7;margin:.4rem 0 0;}',
            '.fx-num{display:flex;gap:.4rem;margin-top:.5rem;}',
            '.fx-num input{flex:1;min-width:0;}'
        ].join('');
        document.head.appendChild(st);
    }

    function changed() {
        refreshAdd();
        onChange();
    }

    function refreshAdd() {
        if (addBtn) addBtn.disabled = rows.length >= MAX || !columns.length;
    }

    async function options(col) {
        if (cache[col]) return cache[col];
        const response = await fetch(urlFor(col));
        let data = {};
        try { data = await response.json(); } catch (e) { /* non-JSON error page */ }
        if (!response.ok || !data.success) throw new Error(data.error || 'Server error (' + response.status + ')');
        cache[col] = data;
        return data;
    }

    function removeRow(row) {
        rows.splice(rows.indexOf(row), 1);
        row.el.remove();
        changed();
    }

    function number(input) {
        const n = parseFloat(input.value);
        return isFinite(n) ? n : null;
    }

    async function fill(row) {
        row.area.replaceChildren();
        row.kind = null;
        if (!row.select.value) return;
        const col = row.select.value;
        row.area.appendChild(el('p', 'fx-note', 'Loading values...'));
        let opt;
        try {
            opt = await options(col);
        } catch (e) {
            if (row.select.value !== col) return;
            row.area.replaceChildren(el('p', 'fx-note', 'Could not load values: ' + e.message));
            return;
        }
        if (row.select.value !== col) return;   // user picked another column meanwhile
        row.area.replaceChildren();
        if (opt.type === 'number') {
            row.kind = 'number';
            const wrap = el('div', 'fx-num');
            row.min = document.createElement('input');
            row.max = document.createElement('input');
            [row.min, row.max].forEach(function (i, idx) {
                i.type = 'number';
                i.step = 'any';
                i.className = 'form-input';
                i.placeholder = (idx ? 'Max ' : 'Min ') + (idx ? opt.max : opt.min);
                i.addEventListener('input', changed);
                wrap.appendChild(i);
            });
            if (row.saved && row.saved.min != null) row.min.value = row.saved.min;
            if (row.saved && row.saved.max != null) row.max.value = row.saved.max;
            row.area.appendChild(wrap);
        } else {
            row.kind = 'text';
            const keep = new Set((row.saved && row.saved.v) || []);
            const values = Array.from(new Set(opt.values.concat(Array.from(keep))));   // saved values stay even if the list is cut
            const wrap = el('div', 'fx-vals');
            row.checks = [];
            values.forEach(function (v) {
                const label = el('label');
                const cb = document.createElement('input');
                cb.type = 'checkbox';
                cb.value = v;
                cb.checked = keep.has(v);
                cb.addEventListener('change', changed);
                label.append(cb, document.createTextNode(' ' + v));
                wrap.appendChild(label);
                row.checks.push(cb);
            });
            row.area.appendChild(wrap);
            row.area.appendChild(el('p', 'fx-note', opt.more ? 'Tick the values to keep. Only the first 100 values are listed.' : 'Tick the values to keep. Nothing ticked = no filter.'));
        }
        row.saved = null;
        changed();
    }

    function addRow(saved) {
        if (rows.length >= MAX || !root) return null;
        const row = { saved: saved || null, kind: null, checks: [], min: null, max: null };
        row.el = el('div', 'fx-frow');
        const head = el('div', 'fx-frow-head');
        row.select = document.createElement('select');
        row.select.className = 'form-select';
        row.select.appendChild(new Option('Pick a column...', ''));
        columns.forEach(function (c) { row.select.appendChild(new Option(c, c)); });
        if (saved && columns.indexOf(saved.c) >= 0) row.select.value = saved.c;
        row.select.addEventListener('change', function () { row.saved = null; fill(row).then(changed); });
        const del = el('button', 'btn btn-secondary btn-sm', 'Remove');
        del.type = 'button';
        del.addEventListener('click', function () { removeRow(row); });
        head.append(row.select, del);
        row.area = el('div');
        row.el.append(head, row.area);
        root.appendChild(row.el);
        rows.push(row);
        fill(row);
        refreshAdd();
        return row;
    }

    return {
        // columns: names of the dataset columns; optionsUrl(column) -> url; change: called after any edit
        init: function (cols, optionsUrl, change) {
            addStyle();
            root = document.getElementById('filterList');
            addBtn = document.getElementById('filterAddBtn');
            if (!root || !addBtn) return;
            columns = cols || [];
            urlFor = optionsUrl;
            onChange = change || function () {};
            if (!addBtn.getAttribute('data-bound')) {
                addBtn.setAttribute('data-bound', '1');
                addBtn.addEventListener('click', function () { addRow(null); changed(); });
            }
            rows.splice(0).forEach(function (r) { r.el.remove(); });
            Object.keys(cache).forEach(function (k) { delete cache[k]; });
            refreshAdd();
        },
        load: function (list) {
            rows.splice(0).forEach(function (r) { r.el.remove(); });
            (Array.isArray(list) ? list : []).slice(0, MAX).forEach(function (f) { addRow(f); });
            refreshAdd();
        },
        get: function () {
            const out = [];
            rows.forEach(function (row) {
                const col = row.select.value;
                if (!col) return;
                if (row.kind === 'text') {
                    const v = row.checks.filter(function (c) { return c.checked; }).map(function (c) { return c.value; });
                    if (v.length) out.push({ c: col, v: v });
                } else if (row.kind === 'number') {
                    const lo = number(row.min), hi = number(row.max);
                    if (lo !== null || hi !== null) out.push({ c: col, min: lo, max: hi });
                } else if (row.saved) {   // values still loading: keep what was saved
                    out.push(row.saved);
                }
            });
            return out;
        }
    };
})();
