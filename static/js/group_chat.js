// Group chat tab (Phase 30). Polling, no websockets. Text goes in with textContent only.
(function () {
    var root = document.querySelector('.container[data-gid]');
    var panel = document.querySelector('[data-panel="chat"]');
    if (!root || !panel) return;

    var gid = root.getAttribute('data-gid');
    var meta = document.querySelector('meta[name="csrf-token"]');
    var csrf = meta ? meta.content : '';
    var thread = document.getElementById('gcThread');
    var box = document.getElementById('gcMsgs');
    var more = document.getElementById('gcMore');
    var input = document.getElementById('gcInput');
    var sendBtn = document.getElementById('gcSend');
    var errEl = document.getElementById('gcErr');
    var badge = document.querySelector('.gd-n-chat');
    var me = (document.querySelector('.nv-menu-name') || {}).textContent || '';

    var all = [];            // messages, ascending id
    var known = {};          // id -> true
    var hasMore = false;
    var unread = 0;
    var polling = false;
    var again = false;       // a push came while a poll was running: poll once more
    var live = false;        // socket up = slow poll
    var seenSent = 0;

    function api(url, method, body) {
        return fetch(url, {
            method: method || 'GET',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
            body: body === undefined ? undefined : JSON.stringify(body)
        }).then(function (r) {
            return r.json().catch(function () { return {}; }).then(function (d) {
                if (!r.ok || !d.success) throw new Error(d.error || 'Server error (' + r.status + ')');
                return d;
            });
        });
    }

    function active() { return !panel.hidden; }
    function lastId() { return all.length ? all[all.length - 1].id : 0; }
    function nearBottom() { return thread.scrollHeight - thread.scrollTop - thread.clientHeight < 90; }
    function toBottom() { thread.scrollTop = thread.scrollHeight; }
    function setBadge(n) {
        unread = n;
        if (badge) badge.textContent = n > 0 ? (n > 99 ? '99+' : String(n)) : '';
    }
    function markSeen() {
        var id = lastId();
        if (!id || id === seenSent) return;
        seenSent = id;
        api('/group-chat-seen/' + gid, 'POST', {}).catch(function () { seenSent = 0; });
    }

    function dayKey(d) { return d.getFullYear() + '-' + d.getMonth() + '-' + d.getDate(); }
    function dayLabel(d) {
        var now = new Date(), y = new Date(now.getTime() - 86400000);
        if (dayKey(d) === dayKey(now)) return 'Today';
        if (dayKey(d) === dayKey(y)) return 'Yesterday';
        return d.toLocaleDateString([], { day: 'numeric', month: 'short', year: d.getFullYear() === now.getFullYear() ? undefined : 'numeric' });
    }
    function hue(name) {
        var h = 0;
        for (var i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) % 360;
        return Math.round(h / 47);
    }

    function textNode(body) {
        var span = document.createElement('div');
        span.className = 'gc-text';
        body.split(/(@[\w.@+-]+)/).forEach(function (part) {
            if (/^@[\w.@+-]+$/.test(part)) {
                var m = document.createElement('span');
                m.className = 'gc-mention';
                m.textContent = part;
                span.appendChild(m);
            } else if (part) {
                span.appendChild(document.createTextNode(part));
            }
        });
        return span;
    }

    function render() {
        box.replaceChildren();
        if (!all.length) {
            var p = document.createElement('p');
            p.className = 'gc-empty';
            p.textContent = 'No messages yet. Say hello.';
            box.appendChild(p);
            return;
        }
        var prev = null, prevDay = '';
        all.forEach(function (m) {
            var d = new Date(m.at), key = dayKey(d);
            if (key !== prevDay) {
                var sep = document.createElement('div');
                sep.className = 'gc-day';
                var s = document.createElement('span');
                s.textContent = dayLabel(d);
                sep.appendChild(s);
                box.appendChild(sep);
                prevDay = key;
                prev = null;
            }
            var first = !prev || prev.by !== m.by || (d - new Date(prev.at)) > 5 * 60000;
            var row = document.createElement('div');
            row.className = 'gc-msg' + (m.mine ? ' mine' : '') + (first ? ' first' : '');
            row.setAttribute('data-id', m.id);
            if (!m.mine) {
                var av = document.createElement('span');
                av.className = 'gc-av' + (first ? '' : ' ghost');
                av.style.setProperty('--h', hue(m.by));
                av.textContent = m.by.slice(0, 1).toUpperCase();
                row.appendChild(av);
            }
            var bub = document.createElement('div');
            bub.className = 'gc-bubble';
            if (first && !m.mine) {
                var nm = document.createElement('div');
                nm.className = 'gc-name';
                nm.textContent = m.by;
                bub.appendChild(nm);
            }
            bub.appendChild(textNode(m.body));
            var mt = document.createElement('div');
            mt.className = 'gc-meta';
            var tm = document.createElement('span');
            tm.textContent = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
            mt.appendChild(tm);
            if (m.can_delete) {
                var del = document.createElement('button');
                del.type = 'button';
                del.className = 'gc-del';
                del.title = 'Delete message';
                del.setAttribute('aria-label', 'Delete message');
                del.textContent = '\u00d7';
                del.addEventListener('click', function () { remove(m.id); });
                mt.appendChild(del);
            }
            bub.appendChild(mt);
            row.appendChild(bub);
            box.appendChild(row);
            prev = m;
        });
        if (more) more.hidden = !hasMore;
    }

    function add(list) {
        var fresh = list.filter(function (m) { return !known[m.id]; });
        fresh.forEach(function (m) { known[m.id] = true; all.push(m); });
        all.sort(function (a, b) { return a.id - b.id; });
        return fresh;
    }

    function remove(id) {
        if (!confirm('Delete this message?')) return;
        api('/group-chat-delete/' + gid + '/' + id, 'POST', {}).then(function () {
            all = all.filter(function (m) { return m.id !== id; });
            delete known[id];
            render();
        }).catch(function (e) { alert(e.message); });
    }

    function loadFirst() {
        return api('/group-messages/' + gid).then(function (d) {
            add(d.messages);
            hasMore = d.has_more;
            render();
            toBottom();
            if (active()) markSeen();
        }).catch(function (e) {
            box.replaceChildren();
            var p = document.createElement('p');
            p.className = 'gc-empty';
            p.textContent = 'Could not load chat: ' + e.message;
            box.appendChild(p);
        });
    }

    function poll() {
        if (polling) { again = true; return; }
        if (document.hidden || !known) return;
        polling = true;
        api('/group-messages/' + gid + '?after=' + lastId()).then(function (d) {
            var wasBottom = nearBottom();
            var fresh = add(d.messages);
            if (!fresh.length) return;
            render();
            var theirs = fresh.filter(function (m) { return !m.mine; }).length;
            if (active()) {
                if (wasBottom) toBottom();
                markSeen();
            } else if (theirs) {
                setBadge(unread + theirs);
            }
        }).catch(function () { /* next tick retries */ }).then(function () {
            polling = false;
            if (again) { again = false; poll(); }
        });
    }

    if (more) {
        more.addEventListener('click', function () {
            if (!all.length) return;
            var before = all[0].id, h = thread.scrollHeight;
            more.disabled = true;
            api('/group-messages/' + gid + '?before=' + before).then(function (d) {
                add(d.messages);
                hasMore = d.has_more;
                render();
                thread.scrollTop = thread.scrollHeight - h;
            }).catch(function (e) { alert(e.message); }).then(function () { more.disabled = false; });
        });
    }

    function send() {
        if (!input) return;
        var text = input.value.trim();
        if (!text) return;
        sendBtn.disabled = true;
        errEl.textContent = '';
        api('/group-message-send/' + gid, 'POST', { body: text }).then(function (d) {
            input.value = '';
            input.style.height = '';
            add([d.message]);
            render();
            toBottom();
            seenSent = d.message.id;
        }).catch(function (e) { errEl.textContent = e.message; }).then(function () { sendBtn.disabled = false; input.focus(); });
    }
    if (sendBtn) sendBtn.addEventListener('click', send);
    if (input) {
        input.addEventListener('keydown', function (e) {
            if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
        });
        input.addEventListener('input', function () {
            input.style.height = 'auto';
            input.style.height = Math.min(input.scrollHeight, 140) + 'px';
        });
    }

    // when the Chat tab opens: clear badge, jump down, mark read
    new MutationObserver(function () {
        if (active()) { setBadge(0); toBottom(); markSeen(); if (input) input.focus({ preventScroll: true }); }
    }).observe(panel, { attributes: true, attributeFilter: ['hidden'] });

    // start: initial unread count for the tab badge, then the thread
    api('/group-unread/' + gid).then(function (d) { if (!active()) setBadge(d.chat || 0); }).catch(function () {});
    loadFirst();
    // Phase 33 B3: push from the group socket (made in group_live.js). Socket up = poll every 60 s. Down = every 5 s.
    setInterval(function () { if (!live) poll(); }, 5000);
    setInterval(function () { if (live) poll(); }, 60000);
    var sock = window.fluxGroupSocket;
    if (sock) {
        live = !!sock.connected;
        sock.on('connect', function () { live = true; poll(); });   // poll once: catch what we missed while down
        sock.on('disconnect', function () { live = false; });
        sock.on('connect_error', function () { live = false; });
        sock.on('chat.message', function () { poll(); });
        sock.on('chat.deleted', function (d) {
            if (!d || !known[d.id]) return;
            all = all.filter(function (m) { return m.id !== d.id; });
            delete known[d.id];
            render();
        });
    }
    document.addEventListener('visibilitychange', function () { if (!document.hidden) poll(); });
})();
