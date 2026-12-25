// History dialog for the chart builder (Phase 29C). Works in edit mode: the owner on their chart, or a group
// member editing a chart shared with edit rights. Uses editingChartId / editGroupId from create_chart.js.
(function () {
    const btn = document.getElementById('historyBtn');
    if (!btn) return;
    const meta = document.querySelector('meta[name="csrf-token"]');
    const csrf = meta ? meta.content : '';
    let styled = false;

    async function send(url, method) {
        const response = await fetch(url, { method: method, headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf }, body: method === 'POST' ? '{}' : undefined });
        let data = {};
        try { data = await response.json(); } catch (e) { /* non-JSON error page */ }
        if (!response.ok || !data.success) throw new Error(data.error || 'Server error (' + response.status + ')');
        return data;
    }

    function addStyle() {
        if (styled || document.getElementById('chStyle')) return;
        styled = true;
        const st = document.createElement('style');
        st.id = 'chStyle';
        st.textContent = [
            '.ch-overlay{position:fixed;inset:0;z-index:10000;background:rgba(16,32,26,.55);display:flex;align-items:center;justify-content:center;padding:1rem;}',
            '.ch-box{background:#fff;color:#10201A;border-radius:14px;max-width:560px;width:100%;max-height:90vh;overflow:auto;padding:1.5rem;box-shadow:0 20px 50px rgba(0,0,0,.25);font-family:Instrument Sans,sans-serif;}',
            '.ch-box h3{margin:0 0 .35rem;font-size:1.15rem;}',
            '.ch-note{font-size:.85rem;color:#55655F;margin:0 0 1rem;line-height:1.45;}',
            '.ch-row{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem;padding:.7rem 0;border-top:1px solid #E3E9E6;}',
            '.ch-main{flex:1 1 200px;min-width:0;font-weight:600;font-size:.9rem;}',
            '.ch-main small{display:block;font-weight:400;color:#55655F;}',
            '.ch-box button{font-family:inherit;font-size:.85rem;height:34px;border-radius:9px;border:1px solid #CBD6D1;background:#fff;padding:0 .7rem;cursor:pointer;}',
            '.ch-foot{display:flex;justify-content:flex-end;margin-top:1rem;}'
        ].join('');
        document.head.appendChild(st);
    }

    function el(tag, cls, text) {
        const n = document.createElement(tag);
        if (cls) n.className = cls;
        if (text !== undefined) n.textContent = text;
        return n;
    }

    function close() {
        const o = document.getElementById('chOverlay');
        if (o) o.remove();
    }

    function urls() {
        if (editGroupId) {
            return {
                list: '/group-chart-revisions/' + editGroupId + '/' + editingChartId,
                restore: function (id) { return '/group-chart-restore/' + editGroupId + '/' + editingChartId + '/' + id; }
            };
        }
        return {
            list: '/chart-revisions/' + editingChartId,
            restore: function (id) { return '/chart-restore/' + editingChartId + '/' + id; }
        };
    }

    async function open() {
        if (!editingChartId) return;
        addStyle();
        close();
        const overlay = el('div', 'ch-overlay');
        overlay.id = 'chOverlay';
        overlay.addEventListener('click', function (e) { if (e.target === overlay) close(); });
        const box = el('div', 'ch-box');
        box.appendChild(el('h3', '', 'Chart history'));
        box.appendChild(el('p', 'ch-note', 'Who changed what. Restore brings an older version back as a new change, so nothing is lost. Unsaved edits on this page are dropped.'));
        const list = el('div', '');
        list.appendChild(el('p', 'ch-note', 'Loading...'));
        box.appendChild(list);
        const foot = el('div', 'ch-foot');
        const done = el('button', '', 'Close');
        done.type = 'button';
        done.addEventListener('click', close);
        foot.appendChild(done);
        box.appendChild(foot);
        overlay.appendChild(box);
        document.body.appendChild(overlay);
        const u = urls();
        try {
            const data = await send(u.list, 'GET');
            list.replaceChildren();
            if (!data.revisions.length) list.appendChild(el('p', 'ch-note', 'No tracked changes yet. History starts with the first save after this chart is shared with edit rights.'));
            data.revisions.forEach(function (r) {
                const row = el('div', 'ch-row');
                const main = el('div', 'ch-main', r.summary || 'Change');
                main.appendChild(el('small', '', (r.kind === 'restore' ? 'Restored' : r.kind === 'base' ? 'Saved' : 'Changed') + ' by ' + r.by + ' · ' + new Date(r.at).toLocaleString() + (r.current ? ' · current' : '')));
                row.appendChild(main);
                if (!r.current) {
                    const go = el('button', '', 'Restore');
                    go.type = 'button';
                    go.addEventListener('click', async function () {
                        if (!confirm('Restore this version? The chart changes for everyone who can see it.')) return;
                        go.disabled = true;
                        try {
                            await send(u.restore(r.id), 'POST');
                            window.location.reload();
                        } catch (error) {
                            alert(error.message);
                            go.disabled = false;
                        }
                    });
                    row.appendChild(go);
                }
                list.appendChild(row);
            });
        } catch (error) {
            list.replaceChildren(el('p', 'ch-note', 'Could not load history: ' + error.message));
        }
    }

    btn.addEventListener('click', open);
})();
