// Group page extras (Phase 29D): activity feed, who is online, and a comment dialog per chart.
// Live-ish by polling (presence every 20 s, open comments every 5 s, feed every 30 s). No websocket needed.
(function () {
    const panel = document.getElementById('grActivity');
    if (!panel) return;
    const gid = panel.getAttribute('data-group');
    const meta = document.querySelector('meta[name="csrf-token"]');
    const csrf = meta ? meta.content : '';
    let openChart = null;       // chart id of the open comment dialog
    let chartNames = {};        // chart id -> title, for "viewing" labels

    document.querySelectorAll('[data-discuss]').forEach(function (b) {
        chartNames[b.getAttribute('data-discuss')] = b.getAttribute('data-title');
    });

    async function send(url, method, body) {
        const response = await fetch(url, {
            method: method,
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
            body: body === undefined ? undefined : JSON.stringify(body),
            keepalive: true
        });
        let data = {};
        try { data = await response.json(); } catch (e) { /* non-JSON error page */ }
        if (!response.ok || !data.success) throw new Error(data.error || 'Server error (' + response.status + ')');
        return data;
    }

    function el(tag, cls, text) {
        const n = document.createElement(tag);
        if (cls) n.className = cls;
        if (text !== undefined) n.textContent = text;
        return n;
    }

    function ago(iso) {
        const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
        if (s < 60) return 'just now';
        if (s < 3600) return Math.floor(s / 60) + ' min ago';
        if (s < 86400) return Math.floor(s / 3600) + ' h ago';
        return new Date(iso).toLocaleDateString();
    }

    // ---------- presence ----------
    let viewers = [];
    const onlineEl = document.getElementById('grOnline');

    function drawOnline() {
        if (onlineEl) {
            const names = viewers.map(function (v) { return v.you ? 'You' : v.username; });
            onlineEl.textContent = names.length ? 'Online now: ' + names.join(', ') : '';
        }
        const here = document.getElementById('grViewing');
        if (here && openChart !== null) {
            const others = viewers.filter(function (v) { return !v.you && String(v.chart_id) === String(openChart); });
            here.textContent = others.length ? 'Also viewing: ' + others.map(function (v) { return v.username; }).join(', ') : '';
        }
    }

    async function beat() {
        try {
            const data = await send('/group-presence/' + gid, 'POST', { chart_id: openChart });
            viewers = data.viewers;
            drawOnline();
        } catch (e) { /* offline or signed out: try again next time */ }
    }

    // ---------- activity ----------
    const feed = document.getElementById('grFeed');
    const moreBtn = document.getElementById('grFeedMore');
    let oldest = null;

    function addItems(items) {
        items.forEach(function (it) {
            const row = el('div', 'gr-feed-row');
            row.appendChild(el('strong', '', it.by));
            row.appendChild(document.createTextNode(' ' + it.text + ' '));
            row.appendChild(el('span', 'gr-sub', ago(it.at)));
            feed.appendChild(row);
            oldest = it.id;
        });
    }

    async function loadFeed(more) {
        try {
            const data = await send('/group-activity/' + gid + (more && oldest ? '?before=' + oldest : ''), 'GET');
            if (!more) { feed.replaceChildren(); oldest = null; }
            addItems(data.items);
            if (!feed.children.length) feed.appendChild(el('p', 'gr-sub', 'Nothing yet.'));
            moreBtn.hidden = !data.has_more;
        } catch (e) {
            if (!more) { feed.replaceChildren(el('p', 'gr-sub', 'Could not load activity.')); }
        }
    }
    moreBtn.addEventListener('click', function () { loadFeed(true); });

    // ---------- comments dialog ----------
    let timer = null;
    let dialogOff = null;       // removes the push handlers of the open dialog

    function closeDialog() {
        const o = document.getElementById('gcOverlay');
        if (o) o.remove();
        clearInterval(timer);
        if (dialogOff) { dialogOff(); dialogOff = null; }
        openChart = null;
        beat();
    }

    function addStyle() {
        if (document.getElementById('gcStyle')) return;
        const st = document.createElement('style');
        st.id = 'gcStyle';
        st.textContent = [
            '.gc-overlay{position:fixed;inset:0;z-index:10000;background:rgba(16,32,26,.55);display:flex;align-items:center;justify-content:center;padding:1rem;}',
            '.gc-box{background:#fff;color:#10201A;border-radius:14px;max-width:560px;width:100%;max-height:90vh;display:flex;flex-direction:column;padding:1.25rem;box-shadow:0 20px 50px rgba(0,0,0,.25);font-family:Instrument Sans,sans-serif;}',
            '.gc-box h3{margin:0 0 .25rem;font-size:1.1rem;}',
            '.gc-sub{font-size:.8rem;color:#55655F;margin:0 0 .75rem;min-height:1.1em;}',
            '.gc-list{flex:1;overflow:auto;min-height:120px;border-top:1px solid #E3E9E6;}',
            '.gc-c{padding:.6rem 0;border-bottom:1px solid #E3E9E6;font-size:.9rem;line-height:1.4;}',
            '.gc-c small{display:block;color:#55655F;margin-bottom:.15rem;}',
            '.gc-c p{margin:0;white-space:pre-wrap;word-break:break-word;}',
            '.gc-c button{float:right;border:0;background:none;color:#C4342C;cursor:pointer;font-size:.8rem;}',
            '.gc-new{display:flex;gap:.5rem;margin-top:.75rem;}',
            '.gc-new textarea{flex:1;min-height:56px;border:1px solid #CBD6D1;border-radius:9px;padding:.5rem;font:inherit;resize:vertical;}',
            '.gc-box button.gc-btn{font-family:inherit;border-radius:9px;border:1px solid #CBD6D1;background:#fff;padding:0 .9rem;cursor:pointer;}',
            '.gc-msg{color:#C4342C;font-size:.8rem;min-height:1.1em;margin:.35rem 0 0;}',
            '.gc-foot{display:flex;justify-content:flex-end;margin-top:.5rem;}'
        ].join('');
        document.head.appendChild(st);
    }

    async function openDialog(chartId, title) {
        addStyle();
        const old = document.getElementById('gcOverlay');
        if (old) old.remove();
        clearInterval(timer);
        if (dialogOff) { dialogOff(); dialogOff = null; }
        send('/group-chart-seen/' + gid + '/' + chartId, 'POST', {}).then(loadUnread).catch(function () { /* badge only */ });
        openChart = chartId;
        beat();
        const overlay = el('div', 'gc-overlay');
        overlay.id = 'gcOverlay';
        overlay.addEventListener('click', function (e) { if (e.target === overlay) closeDialog(); });
        const box = el('div', 'gc-box');
        box.appendChild(el('h3', '', 'Discuss “' + title + '”'));
        const viewing = el('p', 'gc-sub');
        viewing.id = 'grViewing';
        box.appendChild(viewing);
        const list = el('div', 'gc-list');
        box.appendChild(list);
        const msg = el('p', 'gc-msg');
        const form = el('div', 'gc-new');
        const input = document.createElement('textarea');
        input.maxLength = 2000;
        input.placeholder = 'Write a comment';
        const send1 = el('button', 'gc-btn', 'Post');
        send1.type = 'button';
        form.append(input, send1);
        box.append(form, msg);
        const foot = el('div', 'gc-foot');
        const done = el('button', 'gc-btn', 'Close');
        done.type = 'button';
        done.style.height = '34px';
        done.addEventListener('click', closeDialog);
        foot.appendChild(done);
        box.appendChild(foot);
        overlay.appendChild(box);
        document.body.appendChild(overlay);

        let last = 0;
        let editing = 0;    // open edit boxes. No list reload while one is open
        let dirty = false;  // someone edited a comment while we were editing
        function draw(c) {
            if (list.querySelector('[data-id="' + c.id + '"]')) return;   // a push and a reply can bring the same comment
            const row = el('div', 'gc-c');
            if (c.can_delete) {
                const del = el('button', '', 'Delete');
                del.type = 'button';
                del.addEventListener('click', async function () {
                    if (!confirm('Delete this comment?')) return;
                    try { await send('/group-comment-delete/' + gid + '/' + c.id, 'POST', {}); row.remove(); }
                    catch (e) { msg.textContent = e.message; }
                });
                row.appendChild(del);
            }
            const when = el('small', '', c.by + ' · ' + ago(c.at) + (c.edited_at ? ' · edited' : ''));
            row.appendChild(when);
            const text = el('p', '', c.body);
            row.appendChild(text);
            if (c.can_edit) {
                const edit = el('button', '', 'Edit');
                edit.type = 'button';
                edit.style.color = '#1F9D6E';
                edit.style.marginRight = '0.6rem';
                edit.addEventListener('click', function () { startEdit(c, row, text, when, edit); });
                row.insertBefore(edit, when);
            }
            row.setAttribute('data-id', c.id);
            list.appendChild(row);
            last = Math.max(last, c.id);
        }
        function startEdit(c, row, text, when, editBtn) {
            const box = document.createElement('textarea');
            box.maxLength = 2000;
            box.value = c.body;
            box.style.cssText = 'width:100%;min-height:56px;border:1px solid #CBD6D1;border-radius:9px;padding:.5rem;font:inherit;resize:vertical;margin-top:.25rem;box-sizing:border-box';
            const bar = el('div');
            bar.style.cssText = 'display:flex;gap:.5rem;margin-top:.4rem';
            const btnCss = 'float:none;color:#10201A;border:1px solid #CBD6D1;background:#fff;border-radius:9px;padding:0 .9rem;height:30px;font-size:.85rem;cursor:pointer;margin:0';
            const save = el('button', '', 'Save');
            save.type = 'button';
            save.style.cssText = btnCss;
            const cancel = el('button', '', 'Cancel');
            cancel.type = 'button';
            cancel.style.cssText = btnCss;
            bar.append(save, cancel);
            text.style.display = 'none';
            editBtn.style.display = 'none';
            row.append(box, bar);
            box.focus();
            editing++;
            function close() {
                box.remove();
                bar.remove();
                text.style.display = '';
                editBtn.style.display = '';
                editing = Math.max(0, editing - 1);
                if (!editing && dirty) { dirty = false; reloadAll(); }
            }
            cancel.addEventListener('click', close);
            save.addEventListener('click', async function () {
                const body = box.value.trim();
                if (!body) { msg.textContent = 'Write something first'; return; }
                if (body === c.body) { close(); return; }
                save.disabled = true;
                msg.textContent = '';
                try {
                    const data = await send('/group-comment-edit/' + gid + '/' + c.id, 'POST', { body: body });
                    c.body = data.comment.body;
                    c.edited_at = data.comment.edited_at;
                    text.textContent = c.body;
                    when.textContent = c.by + ' · ' + ago(c.at) + ' · edited';
                    close();
                } catch (e) {
                    msg.textContent = e.message;
                    save.disabled = false;
                }
            });
        }

        async function poll(first) {
            try {
                const data = await send('/group-comments/' + gid + '/' + chartId + '?after=' + last, 'GET');
                const stick = list.scrollTop + list.clientHeight >= list.scrollHeight - 40;
                if (data.comments.length) { const empty = list.querySelector('p.gc-sub'); if (empty) empty.remove(); }   // the 'No comments yet' note
                data.comments.forEach(draw);
                if (!first && data.comments.length) send('/group-chart-seen/' + gid + '/' + chartId, 'POST', {}).then(loadUnread).catch(function () { /* badge only */ });
                if (first && !data.comments.length) list.appendChild(el('p', 'gc-sub', 'No comments yet.'));
                if (first && !data.can_post) { form.hidden = true; msg.textContent = 'Viewers can read but not comment.'; }
                if (first || stick) list.scrollTop = list.scrollHeight;
            } catch (e) {
                if (first) list.appendChild(el('p', 'gc-sub', 'Could not load comments: ' + e.message));
            }
        }
        async function reloadAll() {   // someone else edited a comment: draw the list again
            try {
                const data = await send('/group-comments/' + gid + '/' + chartId + '?after=0', 'GET');
                const top = list.scrollTop;
                list.replaceChildren();
                last = 0;
                data.comments.forEach(draw);
                if (!data.comments.length) list.appendChild(el('p', 'gc-sub', 'No comments yet.'));
                list.scrollTop = top;
            } catch (e) { /* the next push or poll tries again */ }
        }
        send1.addEventListener('click', async function () {
            const text = input.value.trim();
            if (!text) return;
            send1.disabled = true;
            msg.textContent = '';
            try {
                const data = await send('/group-comment-add/' + gid + '/' + chartId, 'POST', { body: text });
                const empty = list.querySelector('.gc-sub');
                if (empty) empty.remove();
                if (!list.querySelector('[data-id="' + data.comment.id + '"]')) draw(data.comment);
                input.value = '';
                list.scrollTop = list.scrollHeight;
            } catch (e) { msg.textContent = e.message; }
            send1.disabled = false;
        });
        document.addEventListener('keydown', function esc(e) {
            if (e.key === 'Escape') { document.removeEventListener('keydown', esc); closeDialog(); }
        });
        await poll(true);
        timer = setInterval(function () { poll(false); beat(); }, 5000);
        const sk = window.fluxGroupSocket;   // B3: push for this chart while the dialog is open
        if (sk) {
            const onAdded = function (d) { if (d && String(d.chart_id) === String(chartId)) poll(false); };
            const onDeleted = function (d) {
                if (!d || String(d.chart_id) !== String(chartId)) return;
                const gone = list.querySelector('[data-id="' + d.id + '"]');
                if (gone) gone.remove();
            };
            sk.on('comment.added', onAdded);
            const onEdited = function (d) {
                if (!d || String(d.chart_id) !== String(chartId)) return;
                if (editing) dirty = true; else reloadAll();
            };
            sk.on('comment.deleted', onDeleted);
            sk.on('comment.edited', onEdited);
            dialogOff = function () { sk.off('comment.added', onAdded); sk.off('comment.deleted', onDeleted); sk.off('comment.edited', onEdited); };
        }
    }

    document.addEventListener('click', function (e) {
        const b = e.target.closest('[data-discuss]');
        if (b) openDialog(b.getAttribute('data-discuss'), b.getAttribute('data-title'));
    });


    // ---------- unread badges + mentions ----------
    const newEl = document.getElementById('grActivityNew');
    let seenTimer = null;

    async function loadUnread() {
        try {
            const data = await send('/group-unread/' + gid, 'GET');
            if (newEl) newEl.textContent = data.activity ? '· ' + data.activity + ' new' : '';
            document.querySelectorAll('[data-discuss]').forEach(function (b) {
                const c = data.charts[b.getAttribute('data-discuss')] || { comments: 0, mentions: 0 };
                b.textContent = 'Discuss' + (c.comments ? ' (' + c.comments + ' new)' : '') + (c.mentions ? ' @' : '');
            });
            if (data.activity && !seenTimer) {   // badge stays visible a few seconds, then counts as read
                seenTimer = setTimeout(async function () {
                    seenTimer = null;
                    if (document.hidden) return;
                    try { await send('/group-activity-seen/' + gid, 'POST', {}); } catch (e) { /* try again later */ }
                }, 6000);
            }
        } catch (e) { /* offline: keep old badges */ }
    }

    // ---------- public link of a report / board ----------
    document.addEventListener('click', async function (e) {
        const b = e.target.closest('[data-public-link]');
        if (!b) return;
        const url = '/group-item-public/' + gid + '/' + b.getAttribute('data-public-link') + '/' + b.getAttribute('data-id');
        const on = b.getAttribute('data-on') === '1';
        try {
            if (!on) {
                if (!confirm('Turn on a public link? ANYONE who has the link can see every chart in this item, without logging in. Charts shared by members are included. You can turn it off any time.')) return;
                const data = await send(url, 'POST', { enable: true });
                b.setAttribute('data-on', '1');
                b.textContent = 'Public link: on';
                prompt('Public link (copy it):', data.url);
            } else if (confirm('The public link is ON. Turn it OFF now?\n\nOK = turn off. Cancel = show the link.')) {
                await send(url, 'POST', { enable: false });
                b.setAttribute('data-on', '0');
                b.textContent = 'Public link';
            } else {
                const data = await send(url, 'POST', { enable: true });
                prompt('Public link (copy it):', data.url);
            }
        } catch (error) { alert(error.message); }
    });

    // ---------- Phase 33 B3: group socket (push) ----------
    // One socket for the page. group_chat.js reuses it through window.fluxGroupSocket.
    let myName = '';
    let liveG = false;   // socket up = slow poll
    function tick() {
        if (!document.hidden && (!oldest || feed.children.length <= 30)) loadFeed(false);
        loadUnread();
    }
    let refreshTimer = null;
    function refresh() {   // many pushes at once = one fetch
        clearTimeout(refreshTimer);
        refreshTimer = setTimeout(tick, 250);
    }
    if (window.LiveSocket) {
        const sock = new LiveSocket('/ws/group/' + gid + '/');
        window.fluxGroupSocket = sock;
        sock.on('ready', function (d) { myName = (d && d.username) || ''; });
        sock.on('presence.changed', function (d) {
            viewers = ((d && d.viewers) || []).map(function (v) {
                return { username: v.username, chart_id: v.chart_id, you: v.username === myName };
            });
            drawOnline();
        });
        sock.on('connect', function () { liveG = true; beat(); refresh(); });   // after a reconnect: heartbeat + catch up
        sock.on('disconnect', function () { liveG = false; });
        sock.on('connect_error', function () { liveG = false; });
        sock.on('forbidden', function () { window.location.href = '/groups'; });   // removed from the group, or it was deleted
        sock.on('activity.new', refresh);
        sock.on('comment.added', function (d) { if (!d || String(d.chart_id) !== String(openChart)) refresh(); });   // open dialog handles its own chart
    }

    // ---------- start ----------
    loadFeed();
    beat();
    setInterval(beat, 20000);
    setInterval(function () { if (!liveG) tick(); }, 30000);    // B3: socket up = every 120 s instead
    setInterval(function () { if (liveG) tick(); }, 120000);
    window.addEventListener('pagehide', function () {
        try { send('/group-presence/' + gid, 'POST', { leave: true }); } catch (e) { /* page is closing */ }
    });
})();
