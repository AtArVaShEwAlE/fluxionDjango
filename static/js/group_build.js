// Make / edit a report or board from charts shared to the group (Phase 29E).
(function () {
    const dataEl = document.getElementById('buildData');
    if (!dataEl) return;
    const data = JSON.parse(dataEl.textContent);
    const isBoard = data.kind === 'board';
    const meta = document.querySelector('meta[name="csrf-token"]');
    const csrf = meta ? meta.content : '';
    const byId = {};
    data.charts.forEach(function (c) { byId[c.id] = c; });

    // picked = [{id, size}] in display order
    let picked = isBoard
        ? (data.start.items || []).map(function (e) { return { id: e.chart_id, size: e.size || 'm' }; })
        : (data.start.chart_ids || []).map(function (i) { return { id: i, size: 'm' }; });
    picked = picked.filter(function (p) { return byId[p.id]; });

    const title = document.getElementById('gbTitle');
    const refresh = document.getElementById('gbRefresh');
    const pool = document.getElementById('gbPool');
    const box = document.getElementById('gbPicked');
    const msg = document.getElementById('gbMsg');
    title.value = data.start.title || '';
    if (refresh) refresh.value = String(data.start.refresh_seconds || 0);

    function el(tag, cls, text) {
        const n = document.createElement(tag);
        if (cls) n.className = cls;
        if (text !== undefined) n.textContent = text;
        return n;
    }
    function btn(label, fn) {
        const b = el('button', '', label);
        b.type = 'button';
        b.addEventListener('click', fn);
        return b;
    }
    function nameCell(c) {
        const n = el('div', 'gb-name', c.title);
        n.appendChild(el('small', '', c.type + ' · shared by ' + c.by));
        return n;
    }
    function isPicked(id) { return picked.some(function (p) { return p.id === id; }); }

    function draw() {
        pool.replaceChildren();
        box.replaceChildren();
        if (!data.charts.length) pool.appendChild(el('p', 'gb-empty', 'No charts are shared to this group yet. Ask members to share some.'));
        data.charts.forEach(function (c) {
            const row = el('div', 'gb-row');
            row.appendChild(nameCell(c));
            if (isPicked(c.id)) row.appendChild(el('small', '', 'Added'));
            else row.appendChild(btn('Add', function () { picked.push({ id: c.id, size: 'm' }); draw(); }));
            pool.appendChild(row);
        });
        if (!picked.length) box.appendChild(el('p', 'gb-empty', 'Nothing added yet.'));
        picked.forEach(function (p, i) {
            const row = el('div', 'gb-row');
            row.appendChild(nameCell(byId[p.id]));
            if (isBoard) {
                const sel = document.createElement('select');
                [['s', 'Small'], ['m', 'Medium'], ['l', 'Large']].forEach(function (o) {
                    const opt = document.createElement('option');
                    opt.value = o[0];
                    opt.textContent = o[1];
                    if (o[0] === p.size) opt.selected = true;
                    sel.appendChild(opt);
                });
                sel.addEventListener('change', function () { p.size = sel.value; });
                row.appendChild(sel);
            }
            const up = btn('Up', function () { picked.splice(i - 1, 0, picked.splice(i, 1)[0]); draw(); });
            const down = btn('Down', function () { picked.splice(i + 1, 0, picked.splice(i, 1)[0]); draw(); });
            up.disabled = i === 0;
            down.disabled = i === picked.length - 1;
            row.append(up, down, btn('Remove', function () { picked.splice(i, 1); draw(); }));
            box.appendChild(row);
        });
    }

    document.getElementById('gbSave').addEventListener('click', async function () {
        const save = this;
        msg.textContent = '';
        if (!picked.length) { msg.textContent = 'Add at least one chart.'; return; }
        const body = { id: data.start.id, title: title.value };
        if (isBoard) {
            body.items = picked.map(function (p) { return { chart_id: p.id, size: p.size }; });
            body.refresh_seconds = Number(refresh.value);
        } else {
            body.chart_ids = picked.map(function (p) { return p.id; });
        }
        save.disabled = true;
        try {
            const response = await fetch(data.save_url, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
                body: JSON.stringify(body)
            });
            let out = {};
            try { out = await response.json(); } catch (e) { /* non-JSON error page */ }
            if (!response.ok || !out.success) throw new Error(out.error || 'Server error (' + response.status + ')');
            window.location.href = out.url || data.back_url;
        } catch (error) {
            msg.textContent = error.message;
            save.disabled = false;
        }
    });

    draw();
})();
