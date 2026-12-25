// "Share to group" dialog for the My Charts modal (Phase 29B). charts.js calls FluxionGroupShare.attach(chart).
window.FluxionGroupShare = (function () {
    const meta = document.querySelector('meta[name="csrf-token"]');
    const csrf = meta ? meta.content : '';
    let current = null;
    let styled = false;

    const PERMS = [
        ['view', 'View only'],
        ['copy', 'Can make a copy (gets the data file too)'],
        ['edit', 'Can edit the original']
    ];

    async function send(url, method, body) {
        const response = await fetch(url, {
            method: method,
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
            body: body === undefined ? undefined : JSON.stringify(body)
        });
        let data = {};
        try { data = await response.json(); } catch (e) { /* non-JSON error page */ }
        if (!response.ok || !data.success) throw new Error(data.error || 'Server error (' + response.status + ')');
        return data;
    }

    function addStyle() {
        if (styled) return;
        styled = true;
        const st = document.createElement('style');
        st.textContent = [
            '.gs-overlay{position:fixed;inset:0;z-index:10000;background:rgba(16,32,26,.55);display:flex;align-items:center;justify-content:center;padding:1rem;}',
            '.gs-box{background:#fff;color:#10201A;border-radius:10px;max-width:560px;width:100%;max-height:90vh;overflow:auto;padding:1.5rem;box-shadow:0 16px 40px rgba(16,32,26,.18);font-family:Instrument Sans,sans-serif;}',
            '.gs-box h3{margin:0 0 .35rem;font-size:1.05rem;}',
            '.gs-note{font-size:.85rem;color:#55655F;margin:0 0 1rem;line-height:1.45;}',
            '.gs-row{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem;padding:.7rem 0;border-top:1px solid #E3E9E6;}',
            '.gs-name{flex:1 1 140px;font-weight:600;min-width:0;}',
            '.gs-name small{display:block;font-weight:400;color:#55655F;}',
            '.gs-box select,.gs-box button{font-family:inherit;font-size:.85rem;height:34px;border-radius:6px;border:1px solid #CBD6D1;background:#fff;padding:0 .7rem;cursor:pointer;}',
            '.gs-box button.gs-go{background:#1F9D6E;border-color:#1F9D6E;color:#fff;font-weight:600;}',
            '.gs-box button.gs-stop{color:#C4342C;border-color:#F6C6C2;}',
            '.gs-foot{display:flex;justify-content:flex-end;margin-top:1rem;}'
        ].join('');
        document.head.appendChild(st);
    }

    function close() {
        const o = document.getElementById('gsOverlay');
        if (o) o.remove();
    }

    function el(tag, cls, text) {
        const n = document.createElement(tag);
        if (cls) n.className = cls;
        if (text !== undefined) n.textContent = text;
        return n;
    }

    function renderRow(g, list) {
        const row = el('div', 'gs-row');
        const name = el('div', 'gs-name', g.name);
        name.appendChild(el('small', '', 'Your role: ' + g.role + (g.permission ? ' · shared' : '')));
        row.appendChild(name);
        if (!g.can_share) {
            row.appendChild(el('small', '', 'Viewers cannot share'));
            list.appendChild(row);
            return;
        }
        const sel = document.createElement('select');
        PERMS.forEach(function (p) {
            const o = document.createElement('option');
            o.value = p[0];
            o.textContent = p[1];
            if (p[0] === (g.permission || 'view')) o.selected = true;
            sel.appendChild(o);
        });
        const go = el('button', 'gs-go', g.permission ? 'Update' : 'Share');
        go.type = 'button';
        go.addEventListener('click', async function () {
            if (sel.value === 'copy' && !confirm('"Can make a copy" gives members their own copy of your whole data file, every row. Continue?')) return;
            if (sel.value === 'edit' && !confirm('"Can edit" lets members pick any column of your data for this chart, so they can see summaries of every column. Your data rows stay unchanged and you can restore old versions. Continue?')) return;
            go.disabled = true;
            try {
                await send('/share-chart-group/' + current.id, 'POST', { group_id: g.id, permission: sel.value });
                open();
            } catch (error) {
                alert(error.message);
                go.disabled = false;
            }
        });
        row.append(sel, go);
        if (g.permission) {
            const stop = el('button', 'gs-stop', 'Stop');
            stop.type = 'button';
            stop.addEventListener('click', async function () {
                stop.disabled = true;
                try {
                    await send('/unshare-chart-group/' + current.id, 'POST', { group_id: g.id });
                    open();
                } catch (error) {
                    alert(error.message);
                    stop.disabled = false;
                }
            });
            row.appendChild(stop);
        }
        list.appendChild(row);
    }

    async function open() {
        if (!current) return;
        addStyle();
        close();
        const overlay = el('div', 'gs-overlay');
        overlay.id = 'gsOverlay';
        overlay.addEventListener('click', function (e) { if (e.target === overlay) close(); });
        const box = el('div', 'gs-box');
        box.appendChild(el('h3', '', 'Share "' + current.title + '" to a group'));
        box.appendChild(el('p', 'gs-note', 'Group members see this chart. View only shows just the chart. A copy hands them their own copy of your data file. Edit lets them change its title, columns, options and row range (never your data rows); every change is saved in History.'));
        const list = el('div', '');
        list.appendChild(el('p', 'gs-note', 'Loading...'));
        box.appendChild(list);
        const foot = el('div', 'gs-foot');
        const done = el('button', '', 'Close');
        done.type = 'button';
        done.addEventListener('click', close);
        foot.appendChild(done);
        box.appendChild(foot);
        overlay.appendChild(box);
        document.body.appendChild(overlay);
        try {
            const data = await send('/chart-group-shares/' + current.id, 'GET');
            list.replaceChildren();
            if (!data.groups.length) {
                const p = el('p', 'gs-note', 'You are not in a group yet. ');
                const a = el('a', '', 'Create or join one');
                a.href = '/groups';
                p.appendChild(a);
                list.appendChild(p);
            }
            data.groups.forEach(function (g) { renderRow(g, list); });
        } catch (error) {
            list.replaceChildren(el('p', 'gs-note', 'Could not load your groups: ' + error.message));
        }
    }

    function attach(chart) {
        current = { id: chart.id, title: chart.title };
        if (document.getElementById('groupShareBtn')) return;
        const after = document.getElementById('shareChartBtn');
        if (!after) return;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.id = 'groupShareBtn';
        btn.className = 'btn btn-secondary';
        btn.textContent = 'Share to group';
        btn.addEventListener('click', open);
        after.after(btn);
    }

    return { attach: attach };
})();