// Group Media tab: upload files from this device, browse, open, download, delete. Text goes in with textContent only.
(function () {
    'use strict';
    const panel = document.querySelector('[data-panel="media"]');
    const root = document.querySelector('[data-gid]');
    if (!panel || !root) return;
    const gid = root.getAttribute('data-gid');
    const meta = document.querySelector('meta[name="csrf-token"]');
    const csrf = meta ? meta.content : '';
    const $ = id => document.getElementById(id);

    const KINDS = [['all', 'All'], ['image', 'Images'], ['gif', 'GIFs'], ['video', 'Videos'], ['pdf', 'PDFs'], ['other', 'Other']];
    const state = { items: [], usage: null, canUpload: false, filter: 'all', loaded: false };

    function h(tag, props) {
        const node = document.createElement(tag);
        Object.keys(props || {}).forEach(function (key) {
            if (key === 'class') node.className = props[key];
            else if (key === 'text') node.textContent = props[key];
            else node.setAttribute(key, props[key]);
        });
        for (let i = 2; i < arguments.length; i++) {
            [].concat(arguments[i]).forEach(function (kid) { if (kid) node.append(kid); });   // a child may be an array of nodes
        }
        return node;
    }

    function bytes(n) {
        if (n < 1024) return n + ' B';
        if (n < 1024 * 1024) return (n / 1024).toFixed(n < 10240 ? 1 : 0) + ' KB';
        if (n < 1024 * 1024 * 1024) return (n / 1024 / 1024).toFixed(n < 10485760 ? 1 : 0) + ' MB';
        return (n / 1024 / 1024 / 1024).toFixed(1) + ' GB';
    }

    function when(iso) {
        const d = new Date(iso);
        return isNaN(d) ? '' : d.toLocaleDateString([], { day: 'numeric', month: 'short', year: 'numeric' });
    }

    function ext(name) {
        const m = /\.([A-Za-z0-9]{1,5})$/.exec(name);
        return m ? m[1].toUpperCase() : 'FILE';
    }

    async function api(url, method) {
        const response = await fetch(url, { method: method || 'GET', headers: { 'X-CSRFToken': csrf }, credentials: 'same-origin' });
        let data = {};
        try { data = await response.json(); } catch (e) { /* non-JSON error page */ }
        if (!response.ok || !data.success) throw new Error(data.error || 'Server error (' + response.status + ')');
        return data;
    }

    function say(text, bad) {
        const node = $('gmMsg');
        node.textContent = text || '';
        node.classList.toggle('gm-bad', !!bad);
    }

    // ---------- list ----------
    function setUsage(usage) {
        state.usage = usage;
        $('gmUsage').textContent = usage ? usage.files + ' file' + (usage.files === 1 ? '' : 's') + ' · ' + bytes(usage.used) + ' of ' + bytes(usage.max_group) : '';
        const badge = document.querySelector('.gd-n-media');
        if (badge) badge.textContent = usage ? String(usage.files) : '';
    }

    function visible() {
        const q = $('gmSearch').value.trim().toLowerCase();
        const list = state.items.filter(function (it) {
            return (state.filter === 'all' || it.kind === state.filter) && it.name.toLowerCase().indexOf(q) !== -1;
        });
        const sort = $('gmSort').value;
        list.sort(function (a, b) {
            if (sort === 'name') return a.name.localeCompare(b.name);
            if (sort === 'size') return b.size - a.size;
            if (sort === 'old') return new Date(a.at) - new Date(b.at);
            return new Date(b.at) - new Date(a.at);
        });
        return list;
    }

    function preview(it) {
        if (it.kind === 'image' || it.kind === 'gif') return h('img', { src: it.url, alt: it.name, loading: 'lazy' });
        if (it.kind === 'video') return h('video', { src: it.url, controls: '', preload: 'metadata', playsinline: '' });
        return h('div', { class: 'gm-icon gm-icon-' + it.kind, text: it.kind === 'pdf' ? 'PDF' : ext(it.name) });
    }

    function card(it) {
        const open = h('a', { class: 'btn btn-secondary btn-sm', href: it.url, target: '_blank', rel: 'noopener', text: it.inline ? 'Open' : 'View info' });
        const parts = [];
        if (it.inline) parts.push(open);
        parts.push(h('a', { class: 'btn btn-secondary btn-sm', href: it.url + '?download=1', download: it.name, text: 'Download' }));
        if (it.can_delete) parts.push(h('button', { type: 'button', class: 'btn btn-danger btn-sm', 'data-gm-delete': String(it.id), text: 'Delete' }));
        const node = h('div', { class: 'gm-card', 'data-id': String(it.id), 'data-kind': it.kind },
            h('div', { class: 'gm-preview' }, preview(it)),
            h('div', { class: 'gm-info' },
                h('div', { class: 'gm-name', title: it.name, text: it.name }),
                h('div', { class: 'gr-sub', text: bytes(it.size) + ' · ' + it.by + ' · ' + when(it.at) }),
                h('div', { class: 'gm-acts' }, parts)));
        return node;
    }

    function render() {
        const chips = $('gmChips');
        chips.textContent = '';
        KINDS.forEach(function (k) {
            const n = k[0] === 'all' ? state.items.length : state.items.filter(function (it) { return it.kind === k[0]; }).length;
            if (k[0] !== 'all' && n === 0) return;
            chips.append(h('button', { type: 'button', class: 'gm-chip' + (state.filter === k[0] ? ' active' : ''), 'data-kind': k[0], text: k[1] + ' ' + n }));
        });
        const grid = $('gmGrid');
        grid.textContent = '';
        const list = visible();
        list.forEach(function (it) { grid.append(card(it)); });
        $('gmEmpty').hidden = state.items.length > 0 || !state.loaded;
        $('gmNone').hidden = !(state.items.length > 0 && list.length === 0);
        $('gmTools').hidden = state.items.length === 0;
    }

    async function load() {
        try {
            const data = await api('/group-media/' + gid);
            state.items = data.items;
            state.canUpload = data.can_upload;
            state.loaded = true;
            setUsage(data.usage);
            $('gmDrop').hidden = !data.can_upload;
            $('gmViewer').hidden = data.can_upload;
            render();
        } catch (err) {
            say('Could not load files: ' + err.message, true);
        }
    }

    // ---------- upload (one request per file, with progress) ----------
    function sendFile(file, row) {
        return new Promise(function (resolve) {
            const form = new FormData();
            form.append('file', file);
            const xhr = new XMLHttpRequest();
            xhr.open('POST', '/group-media-upload/' + gid);
            xhr.setRequestHeader('X-CSRFToken', csrf);
            xhr.upload.onprogress = function (e) {
                if (e.lengthComputable) row.bar.style.width = Math.round(e.loaded / e.total * 100) + '%';
            };
            xhr.onload = function () {
                let data = {};
                try { data = JSON.parse(xhr.responseText); } catch (e) { /* non-JSON error page */ }
                if (xhr.status >= 200 && xhr.status < 300 && data.success) {
                    row.bar.style.width = '100%';
                    row.status.textContent = 'Done';
                    state.items.unshift(data.item);
                    setUsage(data.usage);
                    render();
                    setTimeout(function () { row.node.remove(); }, 1500);
                } else {
                    row.node.classList.add('gm-failed');
                    row.status.textContent = data.error || ('Upload failed (' + xhr.status + ')');
                }
                resolve();
            };
            xhr.onerror = function () { row.node.classList.add('gm-failed'); row.status.textContent = 'Network error'; resolve(); };
            xhr.send(form);
        });
    }

    let uploading = false;
    async function upload(files) {
        const list = Array.prototype.slice.call(files);
        if (!list.length || uploading) return;
        say('');
        uploading = true;
        const maxFile = state.usage ? state.usage.max_file : Infinity;
        const queue = $('gmQueue');
        const rows = list.map(function (file) {              // every file shows up in the queue at once
            const bar = h('div', { class: 'gm-bar-fill' });
            const status = h('span', { class: 'gr-sub', text: bytes(file.size) + ' · waiting' });
            const node = h('div', { class: 'gm-q' }, h('div', { class: 'gm-q-name', text: file.name }), status, h('div', { class: 'gm-bar' }, bar));
            queue.append(node);
            return { file: file, node: node, bar: bar, status: status };
        });
        for (const row of rows) {
            if (row.file.size === 0) { row.node.classList.add('gm-failed'); row.status.textContent = 'The file is empty'; continue; }
            if (row.file.size > maxFile) { row.node.classList.add('gm-failed'); row.status.textContent = 'Too big (max ' + bytes(maxFile) + ')'; continue; }
            row.status.textContent = 'Uploading...';
            await sendFile(row.file, row);
        }
        uploading = false;
    }

    async function remove(id) {
        const it = state.items.find(function (x) { return x.id === id; });
        if (!it || !window.confirm('Delete "' + it.name + '" for everyone in the group?')) return;
        try {
            const data = await api('/group-media-delete/' + gid + '/' + id, 'POST');
            state.items = state.items.filter(function (x) { return x.id !== id; });
            setUsage(data.usage);
            render();
            say('Deleted.');
        } catch (err) {
            say(err.message, true);
        }
    }

    // ---------- wiring ----------
    function init() {
        $('gmPick').addEventListener('click', function () { $('gmFile').click(); });
        $('gmFile').addEventListener('change', function (e) { upload(e.target.files).then(function () { e.target.value = ''; }); });
        const drop = $('gmDrop');
        ['dragenter', 'dragover'].forEach(function (name) { drop.addEventListener(name, function (e) { e.preventDefault(); drop.classList.add('over'); }); });
        ['dragleave', 'drop'].forEach(function (name) { drop.addEventListener(name, function (e) { e.preventDefault(); drop.classList.remove('over'); }); });
        drop.addEventListener('drop', function (e) { if (e.dataTransfer) upload(e.dataTransfer.files); });
        $('gmChips').addEventListener('click', function (e) {
            const chip = e.target.closest('.gm-chip');
            if (chip) { state.filter = chip.getAttribute('data-kind'); render(); }
        });
        $('gmSearch').addEventListener('input', render);
        $('gmSort').addEventListener('change', render);
        $('gmGrid').addEventListener('click', function (e) {
            const del = e.target.closest('[data-gm-delete]');
            if (del) remove(Number(del.getAttribute('data-gm-delete')));
        });
        load();
    }

    document.addEventListener('DOMContentLoaded', init);
})();
