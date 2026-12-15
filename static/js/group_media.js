// Group Media tab: upload files from this device, browse, open, download, rename, delete, folders. Text goes in with textContent only.
(function () {
    'use strict';
    const panel = document.querySelector('[data-panel="media"]');
    const root = document.querySelector('[data-gid]');
    if (!panel || !root) return;
    const gid = root.getAttribute('data-gid');
    const meta = document.querySelector('meta[name="csrf-token"]');
    const csrf = meta ? meta.content : '';
    const $ = id => document.getElementById(id);

    const VIEWABLE = ['image', 'gif', 'video'];      // shown in the full-screen viewer; PDFs open in a new tab
    const KINDS = [['all', 'All'], ['image', 'Images'], ['gif', 'GIFs'], ['video', 'Videos'], ['pdf', 'PDFs'], ['other', 'Other']];
    const state = { items: [], folders: [], folder: 'all', usage: null, canUpload: false, filter: 'all', loaded: false };   // folder: 'all' | 'none' | folder id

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

    async function api(url, method, body) {
        const headers = { 'X-CSRFToken': csrf };
        if (body !== undefined) headers['Content-Type'] = 'application/json';
        const response = await fetch(url, { method: method || 'GET', headers: headers, credentials: 'same-origin',
                                            body: body === undefined ? undefined : JSON.stringify(body) });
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
            if (state.folder === 'none' && it.folder_id != null) return false;
            if (typeof state.folder === 'number' && it.folder_id !== state.folder) return false;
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

    // ---------- folders (flat, one level) ----------
    function folderName(id) {
        const f = state.folders.find(function (x) { return x.id === id; });
        return f ? f.name : '';
    }

    function currentFolder() {
        return typeof state.folder === 'number' ? state.folders.find(function (x) { return x.id === state.folder; }) : null;
    }

    function renderFolders() {
        const bar = $('gmFolders');
        bar.hidden = !(state.folders.length || state.canUpload);
        bar.textContent = '';
        if (bar.hidden) return;
        const unfiled = state.items.filter(function (it) { return it.folder_id == null; }).length;
        function chip(key, label, n) {
            return h('button', { type: 'button', class: 'gm-chip' + (state.folder === key ? ' active' : ''), 'data-gm-folder': String(key), text: label + ' ' + n });
        }
        bar.append(h('span', { class: 'gr-sub gm-flabel', text: 'Folders' }), chip('all', 'All files', state.items.length));
        if (state.folders.length && unfiled !== state.items.length) bar.append(chip('none', 'No folder', unfiled));
        state.folders.forEach(function (f) {
            bar.append(chip(f.id, f.name, state.items.filter(function (it) { return it.folder_id === f.id; }).length));
        });
        if (state.canUpload) bar.append(h('button', { type: 'button', class: 'btn btn-secondary btn-sm', id: 'gmNewFolder', text: 'New folder' }));
        const open = currentFolder();
        if (open && open.can_manage) {
            bar.append(h('button', { type: 'button', class: 'btn btn-secondary btn-sm', 'data-gm-frename': '1', text: 'Rename folder' }),
                       h('button', { type: 'button', class: 'btn btn-danger btn-sm', 'data-gm-fdelete': '1', text: 'Delete folder' }));
        }
    }

    function sortFolders() {
        state.folders.sort(function (a, b) { return a.name.toLowerCase().localeCompare(b.name.toLowerCase()); });
    }

    async function newFolder() {
        const name = window.prompt('Folder name:');
        if (name === null || !name.trim()) return;
        try {
            const data = await api('/group-media-folder-create/' + gid, 'POST', { name: name });
            state.folders.push(data.folder);
            sortFolders();
            state.folder = data.folder.id;                    // open it, so the next upload lands inside
            render();
            say('Folder made.');
        } catch (err) {
            say(err.message, true);
        }
    }

    async function renameFolder() {
        const f = currentFolder();
        if (!f) return;
        const name = window.prompt('New name for this folder:', f.name);
        if (name === null || !name.trim() || name.trim() === f.name) return;
        try {
            const data = await api('/group-media-folder-rename/' + gid + '/' + f.id, 'POST', { name: name });
            Object.assign(f, data.folder);
            sortFolders();
            render();
            say('Folder renamed.');
        } catch (err) {
            say(err.message, true);
        }
    }

    async function deleteFolder() {
        const f = currentFolder();
        if (!f) return;
        const n = state.items.filter(function (it) { return it.folder_id === f.id; }).length;
        if (!window.confirm('Delete folder "' + f.name + '"?' + (n ? ' Its ' + n + ' file' + (n === 1 ? '' : 's') + ' will stay in the group, under "No folder".' : ''))) return;
        try {
            await api('/group-media-folder-delete/' + gid + '/' + f.id, 'POST', {});
            state.items.forEach(function (it) { if (it.folder_id === f.id) it.folder_id = null; });
            state.folders = state.folders.filter(function (x) { return x.id !== f.id; });
            state.folder = 'all';
            render();
            say('Folder deleted.');
        } catch (err) {
            say(err.message, true);
        }
    }

    async function moveFile(id, folderId) {
        const it = state.items.find(function (x) { return x.id === id; });
        if (!it) return;
        try {
            const data = await api('/group-media-move/' + gid + '/' + id, 'POST', { folder_id: folderId });
            Object.assign(it, data.item);
            say('Moved.');
        } catch (err) {
            say(err.message, true);
        }
        render();                                              // also puts the select back if the move failed
    }

    function card(it) {
        const open = h('a', { class: 'btn btn-secondary btn-sm', href: it.url, target: '_blank', rel: 'noopener', text: it.inline ? 'Open' : 'View info' });
        if (VIEWABLE.indexOf(it.kind) !== -1) open.setAttribute('data-gm-open', String(it.id));   // image, GIF, video open in the viewer
        const parts = [];
        if (it.inline) parts.push(open);
        parts.push(h('a', { class: 'btn btn-secondary btn-sm', href: it.url + '?download=1', download: it.name, text: 'Download' }));
        if (it.can_delete && state.folders.length) {
            const pick = h('select', { class: 'gr-select gm-move', 'aria-label': 'Move to folder for ' + it.name, 'data-gm-move': String(it.id) },
                h('option', { value: '', text: 'No folder' }),
                state.folders.map(function (f) { return h('option', { value: String(f.id), text: f.name }); }));
            pick.value = it.folder_id == null ? '' : String(it.folder_id);
            parts.push(pick);
        }
        if (it.can_delete) parts.push(h('button', { type: 'button', class: 'btn btn-secondary btn-sm', 'data-gm-rename': String(it.id), text: 'Rename' }));
        if (it.can_delete) parts.push(h('button', { type: 'button', class: 'btn btn-danger btn-sm', 'data-gm-delete': String(it.id), text: 'Delete' }));
        const pv = h('div', { class: 'gm-preview' }, preview(it));
        if (it.kind === 'image' || it.kind === 'gif') pv.setAttribute('data-gm-open', String(it.id));   // video keeps its own controls here
        const node = h('div', { class: 'gm-card', 'data-id': String(it.id), 'data-kind': it.kind },
            pv,
            h('div', { class: 'gm-info' },
                h('div', { class: 'gm-name', title: it.name, text: it.name }),
                h('div', { class: 'gr-sub', text: bytes(it.size) + ' · ' + it.by + ' · ' + when(it.at) + (folderName(it.folder_id) ? ' · in ' + folderName(it.folder_id) : '') }),
                h('div', { class: 'gm-acts' }, parts)));
        return node;
    }

    function render() {
        renderFolders();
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
            state.folders = data.folders || [];
            if (typeof state.folder === 'number' && !currentFolder()) state.folder = 'all';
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
            if (typeof state.folder === 'number') form.append('folder_id', String(state.folder));   // the open folder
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

    async function rename(id) {
        const it = state.items.find(function (x) { return x.id === id; });
        if (!it) return;
        const name = window.prompt('New name for this file:', it.name);
        if (name === null) return;
        const clean = name.trim();
        if (!clean || clean === it.name) return;
        try {
            const data = await api('/group-media-rename/' + gid + '/' + id, 'POST', { name: clean });
            Object.assign(it, data.item);                    // same object the viewer list points to
            render();
            if (lb.node && !lb.node.hidden) lbShow();
            say('Renamed.');
        } catch (err) {
            say(err.message, true);
        }
    }

    // ---------- full-screen viewer (image, GIF, video) ----------
    const lb = { node: null, list: [], index: 0, opener: null };

    function lbBuild() {
        lb.stage = h('div', { class: 'gm-lb-stage' });
        lb.title = h('div', { class: 'gm-lb-title' });
        lb.count = h('span', { class: 'gm-lb-count' });
        lb.rename = h('button', { type: 'button', class: 'gm-lb-btn', text: 'Rename' });
        lb.dl = h('a', { class: 'gm-lb-btn', text: 'Download' });
        lb.close = h('button', { type: 'button', class: 'gm-lb-btn', 'aria-label': 'Close viewer', text: 'Close' });
        lb.prev = h('button', { type: 'button', class: 'gm-lb-nav gm-lb-prev', 'aria-label': 'Previous file', text: '\u2039' });
        lb.next = h('button', { type: 'button', class: 'gm-lb-nav gm-lb-next', 'aria-label': 'Next file', text: '\u203A' });
        lb.node = h('div', { class: 'gm-lb', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'File viewer', hidden: '' },
            h('div', { class: 'gm-lb-bar' }, lb.title, lb.count, lb.rename, lb.dl, lb.close), lb.prev, lb.stage, lb.next);
        document.body.append(lb.node);
        lb.close.addEventListener('click', lbClose);
        lb.prev.addEventListener('click', function () { lbStep(-1); });
        lb.next.addEventListener('click', function () { lbStep(1); });
        lb.rename.addEventListener('click', function () { const it = lb.list[lb.index]; if (it) rename(it.id); });
        lb.node.addEventListener('click', function (e) { if (e.target === lb.node || e.target === lb.stage) lbClose(); });
        document.addEventListener('keydown', function (e) {
            if (lb.node.hidden) return;
            if (e.key === 'Escape') { e.preventDefault(); lbClose(); }
            else if (e.key === 'ArrowLeft') lbStep(-1);
            else if (e.key === 'ArrowRight') lbStep(1);
            else if (e.key === 'Tab') {                      // keep Tab inside the viewer
                const f = [].filter.call(lb.node.querySelectorAll('button, a[href]'), function (el) { return !el.hidden; });
                if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
                else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
            }
        });
    }

    function lbShow() {
        const it = lb.list[lb.index];
        lb.stage.textContent = '';                           // also drops the old <video>, so it stops playing
        if (!it) { lbClose(); return; }
        lb.title.textContent = it.name;
        lb.title.title = it.name;
        lb.count.textContent = (lb.index + 1) + ' / ' + lb.list.length;
        lb.dl.href = it.url + '?download=1';
        lb.dl.setAttribute('download', it.name);
        lb.rename.hidden = !it.can_delete;                   // same rule as delete: uploader or admin / owner
        lb.prev.hidden = lb.next.hidden = lb.list.length < 2;
        lb.stage.append(it.kind === 'video'
            ? h('video', { src: it.url, controls: '', playsinline: '' })
            : h('img', { src: it.url, alt: it.name }));
    }

    function lbStep(delta) {
        if (lb.list.length < 2) return;
        lb.index = (lb.index + delta + lb.list.length) % lb.list.length;
        lbShow();
    }

    function lbOpen(id) {
        const list = visible().filter(function (it) { return VIEWABLE.indexOf(it.kind) !== -1; });   // follows the filter, search and sort
        const index = list.findIndex(function (it) { return it.id === id; });
        if (index < 0) return;
        if (!lb.node) lbBuild();
        lb.list = list;
        lb.index = index;
        lb.opener = document.activeElement;
        lb.node.hidden = false;
        document.body.style.overflow = 'hidden';
        lbShow();
        lb.close.focus();
    }

    function lbClose() {
        if (!lb.node || lb.node.hidden) return;
        lb.node.hidden = true;
        lb.stage.textContent = '';
        document.body.style.overflow = '';
        if (lb.opener && lb.opener.focus) lb.opener.focus();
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
        $('gmFolders').addEventListener('click', function (e) {
            const chip = e.target.closest('[data-gm-folder]');
            if (chip) {
                const key = chip.getAttribute('data-gm-folder');
                state.folder = key === 'all' || key === 'none' ? key : Number(key);
                render();
                return;
            }
            if (e.target.closest('#gmNewFolder')) newFolder();
            else if (e.target.closest('[data-gm-frename]')) renameFolder();
            else if (e.target.closest('[data-gm-fdelete]')) deleteFolder();
        });
        $('gmGrid').addEventListener('change', function (e) {
            const pick = e.target.closest('[data-gm-move]');
            if (pick) moveFile(Number(pick.getAttribute('data-gm-move')), pick.value === '' ? null : Number(pick.value));
        });
        $('gmSearch').addEventListener('input', render);
        $('gmSort').addEventListener('change', render);
        $('gmGrid').addEventListener('click', function (e) {
            const view = e.target.closest('[data-gm-open]');
            if (view) {
                if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey) return;   // let "open in new tab" keep working
                e.preventDefault();
                lbOpen(Number(view.getAttribute('data-gm-open')));
                return;
            }
            const ren = e.target.closest('[data-gm-rename]');
            if (ren) { rename(Number(ren.getAttribute('data-gm-rename'))); return; }
            const del = e.target.closest('[data-gm-delete]');
            if (del) remove(Number(del.getAttribute('data-gm-delete')));
        });
        load();
    }

    document.addEventListener('DOMContentLoaded', init);
})();
