// Boards page: "Live boards" tab (Phase 31). Saved live boards come from /live-canvases; Run / Edit open the
// Live Board page, so there is no separate page for saved live boards. Text goes in with textContent only.
(function () {
    'use strict';
    const pane = document.getElementById('tabLive');
    if (!pane) return;
    const $ = id => document.getElementById(id);
    const meta = document.querySelector('meta[name="csrf-token"]');
    const csrf = meta ? meta.content : '';

    let boards = [];            // [{id, title, panels_count, updated_at}]
    let loaded = false;
    let active = 'boards';

    const ICON = {
        pulse: '<path d="M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2"/>',
        play: '<path d="M6 3 20 12 6 21z"/>',
        edit: '<path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/><path d="m15 5 4 4"/>',
        share: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
        trash: '<path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/><path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/><line x1="10" x2="10" y1="11" y2="17"/><line x1="14" x2="14" y1="11" y2="17"/>'
    };

    function svg(kind, size) {
        const node = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        node.setAttribute('viewBox', '0 0 24 24');
        node.setAttribute('fill', 'none');
        node.setAttribute('stroke', 'currentColor');
        node.setAttribute('stroke-width', size ? '1.6' : '1.8');
        node.setAttribute('stroke-linecap', 'round');
        node.setAttribute('stroke-linejoin', 'round');
        node.setAttribute('aria-hidden', 'true');
        if (size) { node.setAttribute('width', size); node.setAttribute('height', size); }
        node.innerHTML = ICON[kind];          // fixed markup from this file, never user text
        return node;
    }

    function h(tag, props) {
        const node = document.createElement(tag);
        Object.keys(props || {}).forEach(function (key) {
            if (key === 'class') node.className = props[key];
            else if (key === 'text') node.textContent = props[key];
            else node.setAttribute(key, props[key]);
        });
        for (let i = 2; i < arguments.length; i++) { if (arguments[i]) node.append(arguments[i]); }
        return node;
    }

    function say(text, bad) {
        const node = $('liveMsg');
        node.textContent = text || '';
        node.classList.toggle('live-bad', !!bad);
    }

    async function api(url, method) {
        const options = { method: method || 'GET', headers: { 'X-CSRFToken': csrf }, credentials: 'same-origin' };
        let response;
        let data = {};
        try { response = await fetch(url, options); } catch (err) { throw new Error('Network error'); }
        try { data = await response.json(); } catch (err) { /* not JSON */ }
        if (!response.ok || data.success === false) throw new Error(data.error || ('Request failed (' + response.status + ')'));
        return data;
    }

    function runUrl(id) { return '/live-board?canvas=' + id + '&run=1'; }
    function editUrl(id) { return '/live-board?canvas=' + id; }

    // ---------- cards ----------
    function sizeOf(width) { return width >= 12 ? 'l' : (width >= 6 ? 'm' : 's'); }

    async function drawThumb(card, id) {
        try {
            const grid = card.querySelector('.report-thumb-grid');
            if (!grid || !window.FluxionThumbs) return;
            const data = await api('/live-canvas/' + id);
            const tiles = (data.canvas.panels || []).map(function (p) { return { type: p.chart_type, size: sizeOf(p.w) }; });
            if (tiles.length) window.FluxionThumbs.board(grid, tiles, card.querySelector('.report-thumb-more'));
        } catch (err) {
            /* the faint icon stays */
        }
    }

    function makeCard(b) {
        const act = (kind, label, extra) => Object.assign({ class: 'report-act', title: label, 'aria-label': label }, extra || {});
        const run = h('a', act('play', 'Run', { href: runUrl(b.id), class: 'report-act has-label' }), svg('play'), h('span', { class: 'act-label', text: 'Run' }));
        const edit = h('a', act('edit', 'Edit this live board (add or remove charts)', { href: editUrl(b.id) }), svg('edit'));
        const share = h('button', act('share', 'Share to group', { type: 'button', 'data-live-share': '1', 'data-id': String(b.id), 'data-title': b.title }), svg('share'));
        const del = h('button', act('trash', 'Delete', { type: 'button', class: 'report-act report-act-danger', 'data-live-delete': String(b.id) }), svg('trash'));
        const more = h('span', { class: 'report-thumb-more' });
        more.hidden = true;
        const card = h('div', { class: 'report-card live-card', 'data-id': String(b.id), 'data-title': b.title.toLowerCase(), 'data-name': b.title, 'data-date': b.updated_at || '' },
            h('a', { class: 'report-thumb', href: runUrl(b.id), 'aria-label': 'Run ' + b.title },
                h('div', { class: 'report-thumb-grid' }),
                h('div', { class: 'report-thumb-icon' }, svg('pulse', 24)),
                more),
            h('div', { class: 'report-card-info' },
                h('h3', { class: 'report-title', title: b.title, text: b.title }),
                h('div', { class: 'report-card-row' },
                    h('div', { class: 'report-meta' },
                        h('span', { class: 'report-chart-count', text: b.panels_count + ' live chart' + (b.panels_count === 1 ? '' : 's') }),
                        h('span', { class: 'report-date', text: (b.updated_at || '').slice(0, 10) })),
                    h('div', { class: 'report-acts' }, run, edit, share, del))));
        return card;
    }

    function render() {
        const grid = $('liveGrid');
        grid.textContent = '';
        boards.forEach(function (b) { grid.append(makeCard(b)); });
        const none = boards.length === 0;
        $('liveEmpty').hidden = !none;
        $('liveToolbar').hidden = none;
        grid.hidden = none;
        $('tabLiveN').textContent = String(boards.length);
        applyFilters();
        if (window.FluxionThumbs) {
            grid.querySelectorAll('.report-card').forEach(function (card) {
                window.FluxionThumbs.whenVisible(card, function () { drawThumb(card, Number(card.dataset.id)); });
            });
        }
        updateCount();
    }

    function applyFilters() {
        const grid = $('liveGrid');
        const query = $('liveSearchInput').value.trim().toLowerCase();
        const cards = Array.prototype.slice.call(grid.querySelectorAll('.report-card'));
        cards.forEach(function (card) { card.style.display = card.dataset.title.indexOf(query) !== -1 ? '' : 'none'; });
        const sort = $('liveSortSelect').value;
        cards.sort(function (a, b) {
            if (sort === 'title-asc') return a.dataset.title.localeCompare(b.dataset.title);
            if (sort === 'title-desc') return b.dataset.title.localeCompare(a.dataset.title);
            const da = new Date(a.dataset.date), db = new Date(b.dataset.date);
            return sort === 'date-asc' ? da - db : db - da;
        });
        cards.forEach(function (card) { grid.append(card); });
    }

    function updateCount() {
        const count = $('libCount');
        if (!count) return;
        if (active === 'live') count.textContent = boards.length + ' live board' + (boards.length === 1 ? '' : 's');
        else {
            const n = document.querySelectorAll('#boardsGrid .report-card').length;
            count.textContent = n ? n + ' board' + (n === 1 ? '' : 's') : '';
        }
    }

    // ---------- load / delete ----------
    async function load() {
        say('Loading...');
        try {
            const data = await api('/live-canvases');
            boards = data.canvases || [];
            loaded = true;
            say('');
            render();
        } catch (err) {
            say('Could not load live boards: ' + err.message, true);
        }
    }

    async function remove(id) {
        const board = boards.find(function (b) { return b.id === id; });
        if (!board) return;
        if (!window.confirm('Delete live board "' + board.title + '"?\n\nThis removes the board and its panels. Your sources are kept, and it is removed from any group it was shared to.')) return;
        const card = document.querySelector('#liveGrid .report-card[data-id="' + id + '"]');
        if (card) { card.style.opacity = '0.5'; card.style.pointerEvents = 'none'; }
        try {
            await api('/live-canvas-delete/' + id, 'DELETE');
            boards = boards.filter(function (b) { return b.id !== id; });
            render();
            say('Live board deleted.');
        } catch (err) {
            if (card) { card.style.opacity = '1'; card.style.pointerEvents = 'auto'; }
            say(err.message, true);
        }
    }

    // ---------- tabs ----------
    function show(name) {
        active = name === 'live' ? 'live' : 'boards';
        document.querySelectorAll('#libTabs .lib-tab').forEach(function (t) { t.classList.toggle('active', t.dataset.tab === active); t.setAttribute('aria-selected', t.dataset.tab === active ? 'true' : 'false'); });
        $('tabBoards').hidden = active !== 'boards';
        pane.hidden = active !== 'live';
        $('newBoardBtn').hidden = active !== 'boards';
        $('newLiveBtn').hidden = active !== 'live';
        if (window.history && window.history.replaceState) window.history.replaceState(null, '', active === 'live' ? '#live' : window.location.pathname + window.location.search);
        if (active === 'live' && !loaded) load();
        updateCount();
    }

    document.addEventListener('DOMContentLoaded', function () {
        $('libTabs').addEventListener('click', function (e) {
            const tab = e.target.closest('.lib-tab');
            if (tab) show(tab.dataset.tab);
        });
        $('liveSearchInput').addEventListener('input', applyFilters);
        $('liveSortSelect').addEventListener('change', applyFilters);
        pane.addEventListener('click', function (e) {
            const del = e.target.closest('[data-live-delete]');
            if (del) remove(Number(del.getAttribute('data-live-delete')));
        });
        window.addEventListener('hashchange', function () { show(window.location.hash === '#live' ? 'live' : 'boards'); });
        show(window.location.hash === '#live' ? 'live' : 'boards');
        if (!loaded) {                       // load in the background so the tab shows its number
            api('/live-canvases').then(function (data) {
                if (loaded) return;
                boards = data.canvases || [];
                loaded = true;
                say('');
                render();
            }).catch(function () { /* the tab loads again when opened */ });
        }
    });
})();
