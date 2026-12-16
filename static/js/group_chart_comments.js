// Comments + who is viewing, on the group chart page (Phase 29G). Same endpoints as the dialog on the group page.
(function () {
    const box = document.getElementById('grComments');
    if (!box) return;
    const gid = box.getAttribute('data-group');
    const cid = box.getAttribute('data-chart');
    const meta = document.querySelector('meta[name="csrf-token"]');
    const csrf = meta ? meta.content : '';
    const list = document.getElementById('grcList');
    const form = document.getElementById('grcForm');
    const input = document.getElementById('grcInput');
    const post = document.getElementById('grcPost');
    const msg = document.getElementById('grcMsg');
    const viewing = document.getElementById('grcViewing');
    let last = 0;
    let polling = false;   // one fetch at a time
    let again = false;     // a push came during a fetch: fetch once more
    let live = false;      // socket up = slow poll
    let editing = 0;       // open edit boxes. No list reload while one is open
    let dirty = false;     // someone edited a comment while we were editing
    let myName = '';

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

    function draw(c) {
        if (list.querySelector('[data-id="' + c.id + '"]')) return;   // a push and a reply can bring the same comment
        const row = el('div', 'gr-row');
        row.setAttribute('data-id', c.id);
        const main = el('div', 'gr-row-main');
        main.appendChild(el('strong', '', c.by));
        const when = el('span', 'gr-sub', ' · ' + ago(c.at) + (c.edited_at ? ' · edited' : ''));
        main.appendChild(when);
        const body = el('div', '', c.body);
        body.style.whiteSpace = 'pre-wrap';
        body.style.wordBreak = 'break-word';
        main.appendChild(body);
        row.appendChild(main);
        if (c.can_delete) {
            const del = el('button', 'btn btn-danger btn-sm', 'Delete');
            del.type = 'button';
            del.addEventListener('click', async function () {
                if (!confirm('Delete this comment?')) return;
                try { await send('/group-comment-delete/' + gid + '/' + c.id, 'POST', {}); row.remove(); }
                catch (e) { msg.textContent = e.message; }
            });
            const acts = el('div', 'gr-row-acts');
            if (c.can_edit) {
                const edit = el('button', 'btn btn-secondary btn-sm', 'Edit');
                edit.type = 'button';
                edit.addEventListener('click', function () { startEdit(c, body, when, edit); });
                acts.appendChild(edit);
            }
            acts.appendChild(del);
            row.appendChild(acts);
        }
        list.appendChild(row);
        last = Math.max(last, c.id);
    }

    function startEdit(c, body, when, editBtn) {
        const box = el('textarea', 'gr-input');
        box.maxLength = 2000;
        box.rows = 3;
        box.value = c.body;
        const bar = el('div');
        bar.style.cssText = 'display:flex;gap:0.5rem;margin-top:0.4rem';
        const save = el('button', 'btn btn-primary btn-sm', 'Save');
        save.type = 'button';
        const cancel = el('button', 'btn btn-secondary btn-sm', 'Cancel');
        cancel.type = 'button';
        bar.appendChild(save);
        bar.appendChild(cancel);
        body.style.display = 'none';
        editBtn.style.display = 'none';
        body.parentNode.appendChild(box);
        body.parentNode.appendChild(bar);
        box.focus();
        editing++;
        function close() {
            box.remove();
            bar.remove();
            body.style.display = '';
            editBtn.style.display = '';
            editing = Math.max(0, editing - 1);
            if (!editing && dirty) { dirty = false; reloadAll(); }
        }
        cancel.addEventListener('click', close);
        save.addEventListener('click', async function () {
            const text = box.value.trim();
            if (!text) { msg.textContent = 'Write something first'; return; }
            if (text === c.body) { close(); return; }
            save.disabled = true;
            msg.textContent = '';
            try {
                const data = await send('/group-comment-edit/' + gid + '/' + c.id, 'POST', { body: text });
                c.body = data.comment.body;
                c.edited_at = data.comment.edited_at;
                body.textContent = c.body;
                when.textContent = ' · ' + ago(c.at) + ' · edited';
                close();
            } catch (e) {
                msg.textContent = e.message;
                save.disabled = false;
            }
        });
    }

    async function poll(first) {
        if (polling) { again = true; return; }
        polling = true;
        try {
            const data = await send('/group-comments/' + gid + '/' + cid + '?after=' + last, 'GET');
            data.comments.forEach(draw);
            if (first) {
                if (!data.comments.length) list.appendChild(el('p', 'gr-sub', 'No comments yet.'));
                if (!data.can_post) { form.hidden = true; msg.textContent = 'Viewers can read but not comment.'; }
            } else if (data.comments.length) {
                const empty = list.querySelector('p.gr-sub');
                if (empty) empty.remove();
            }
            if (data.comments.length) send('/group-chart-seen/' + gid + '/' + cid, 'POST', {}).catch(function () { /* badge only */ });
        } catch (e) {
            if (first) list.appendChild(el('p', 'gr-sub', 'Could not load comments: ' + e.message));
        }
        polling = false;
        if (again) { again = false; poll(false); }
    }

    function dropRow(id) {
        const row = list.querySelector('[data-id="' + id + '"]');
        if (row) row.remove();
        if (!list.querySelector('.gr-row') && !list.querySelector('p.gr-sub')) list.appendChild(el('p', 'gr-sub', 'No comments yet.'));
    }

    async function reloadAll() {   // after an edit by someone else: draw the list again
        try {
            const data = await send('/group-comments/' + gid + '/' + cid + '?after=0', 'GET');
            list.replaceChildren();
            last = 0;
            data.comments.forEach(draw);
            if (!data.comments.length) list.appendChild(el('p', 'gr-sub', 'No comments yet.'));
        } catch (e) { /* the next push or poll tries again */ }
    }

    function showViewers(viewers) {   // each: {username, chart_id, you}
        const others = viewers.filter(function (v) { return !v.you && String(v.chart_id) === String(cid); });
        viewing.textContent = others.length ? 'Also viewing: ' + others.map(function (v) { return v.username; }).join(', ') : '';
    }

    async function beat() {
        try {
            const data = await send('/group-presence/' + gid, 'POST', { chart_id: Number(cid) });
            showViewers(data.viewers);
        } catch (e) { /* offline: try again next time */ }
    }

    post.addEventListener('click', async function () {
        const text = input.value.trim();
        if (!text) return;
        post.disabled = true;
        msg.textContent = '';
        try {
            const data = await send('/group-comment-add/' + gid + '/' + cid, 'POST', { body: text });
            const empty = list.querySelector('p.gr-sub');
            if (empty) empty.remove();
            if (!list.querySelector('[data-id="' + data.comment.id + '"]')) draw(data.comment);
            input.value = '';
        } catch (e) { msg.textContent = e.message; }
        post.disabled = false;
    });

    window.addEventListener('pagehide', function () {
        try { send('/group-presence/' + gid, 'POST', { leave: true }); } catch (e) { /* page is closing */ }
    });

    poll(true);
    send('/group-chart-seen/' + gid + '/' + cid, 'POST', {}).catch(function () { /* badge only */ });
    beat();
    // Phase 33 B3: push from the group socket. Socket up = poll every 60 s. Socket down = every 5 s.
    setInterval(function () { if (!document.hidden && !live) poll(false); }, 5000);
    setInterval(function () { if (!document.hidden && live) poll(false); }, 60000);
    setInterval(beat, 20000);   // the heartbeat stays: it writes where this user is
    if (window.LiveSocket) {
        const sock = new LiveSocket('/ws/group/' + gid + '/');
        const here = function (d) { return d && String(d.chart_id) === String(cid); };
        sock.on('ready', function (d) { myName = (d && d.username) || ''; });
        sock.on('connect', function () { live = true; poll(false); beat(); });   // after a reconnect: catch up
        sock.on('disconnect', function () { live = false; });
        sock.on('connect_error', function () { live = false; });
        sock.on('forbidden', function () { window.location.href = '/groups'; });   // removed from the group, or it was deleted
        sock.on('comment.added', function (d) { if (here(d)) poll(false); });
        sock.on('comment.deleted', function (d) { if (here(d)) dropRow(d.id); });
        sock.on('comment.edited', function (d) { if (!here(d)) return; if (editing) dirty = true; else reloadAll(); });
        sock.on('presence.changed', function (d) {
            showViewers(((d && d.viewers) || []).map(function (v) {
                return { username: v.username, chart_id: v.chart_id, you: v.username === myName };
            }));
        });
    }
})();