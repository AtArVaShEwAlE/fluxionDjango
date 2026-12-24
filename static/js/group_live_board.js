// Group live board (Phase 31D): read-only. One socket; the server runs ONE shared poller per source.
// Text goes in with textContent only.
(function () {
    'use strict';
    const dataEl = document.getElementById('glbData');
    if (!dataEl) return;
    const board = JSON.parse(dataEl.textContent);
    const $ = id => document.getElementById(id);

    const state = { watching: false, wanted: true, controllers: [], runs: {}, lastSeq: {} };
    let socket = null;

    function h(tag, props, ...kids) {
        const node = document.createElement(tag);
        Object.keys(props || {}).forEach(function (key) {
            if (key === 'class') node.className = props[key];
            else if (key === 'text') node.textContent = props[key];
            else node.setAttribute(key, props[key]);
        });
        kids.forEach(function (kid) { if (kid) node.append(kid); });
        return node;
    }

    function setStatus(kind, text) {
        $('lbDot').className = 'status-dot' + (kind ? ' ' + kind : '');
        $('lbStatus').textContent = text;
    }

    function buttons() {
        $('lbStart').disabled = !socket || !socket.connected || state.watching;
        $('lbStop').disabled = !state.watching;
    }

    function renderChips() {
        const box = $('lbChips');
        box.textContent = '';
        Object.keys(board.sources).forEach(function (sid) {
            const run = state.runs[sid];
            let label = board.sources[sid];
            let cls = 'lb-chip';
            if (run && run.state === 'finished') { label += ': finished' + (run.msg ? ' (' + run.msg + ')' : ''); cls += ' finished'; }
            else if (run && run.errors > 0) { label += ': ' + run.errors + ' problem(s)'; cls += ' warn'; }
            else if (run && run.state === 'running') { label += ': live'; cls += ' running'; }
            box.append(h('span', { class: cls, title: run && run.msg ? run.msg : '', text: label }));
        });
    }

    // same packing as the builder (live_board.js layout): lowest free spot, leftmost on a tie, no holes under short panels
    function packBoard() {
        const grid = $('lbGrid');
        grid.classList.add('lb-packed');
        const floor = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0];
        board.panels.forEach(function (p, index) {
            let bestX = 0, bestY = Infinity;
            for (let x = 0; x + p.w <= 12; x++) {
                let top = 0;
                for (let c = x; c < x + p.w; c++) top = Math.max(top, floor[c]);
                if (top < bestY) { bestY = top; bestX = x; }
            }
            for (let c = bestX; c < bestX + p.w; c++) floor[c] = bestY + p.h;
            const card = grid.children[index];
            card.style.gridColumn = (bestX + 1) + ' / span ' + p.w;
            card.style.gridRow = (bestY + 1) + ' / span ' + p.h;
        });
    }

    function renderGrid() {
        const grid = $('lbGrid');
        $('lbEmpty').hidden = board.panels.length > 0;
        board.panels.forEach(function (p, index) {
            const canvas = document.createElement('canvas');
            const title = p.title || ((board.sources[String(p.source_id)] || 'Source') + ' / ' + p.field);
            const card = h('div', { class: 'lb-panel' },
                h('div', { class: 'lb-panel-head' }, h('span', { class: 'lb-panel-title', text: title })),
                h('div', { class: 'lb-canvas-wrap' }, canvas));
            card.style.setProperty('--h', String(p.h));
            grid.append(card);
            const ctl = window.LiveCharts.create(canvas);
            ctl.setType(p.chart_type);
            ctl.setScheme(p.scheme);
            ctl.setOptions(p.options);
            ctl.setMax(p.max_points);
            ctl.setSpeed(500);
            state.controllers[index] = ctl;
        });
        packBoard();
        renderChips();
    }

    function watch() {
        state.wanted = true;
        $('lbRunMsg').textContent = '';
        socket.emit('watch_board', { group_id: board.group_id, item_id: board.item_id });
    }

    function onPoint(msg) {
        if (!msg || !msg.data || !state.watching) return;
        const sid = String(msg.source_id);
        if (typeof msg.seq === 'number') {                       // the server numbers points: drop one we already drew
            if (msg.seq <= (state.lastSeq[sid] || 0)) return;
            state.lastSeq[sid] = msg.seq;
        }
        state.runs[sid] = Object.assign({ errors: 0, msg: '' }, state.runs[sid], { state: 'running' });
        const values = msg.data.v || {};
        board.panels.forEach(function (p, index) {
            if (p.source_id !== msg.source_id) return;
            const value = values[p.field];
            const ctl = state.controllers[index];
            if (ctl && typeof value === 'number' && isFinite(value)) ctl.push({ label: String(msg.data.label), value: value });
        });
    }

    function wire() {
        socket = window.io();
        socket.on('connect', function () {
            setStatus('connected', 'Connected');
            buttons();
            if (state.wanted) watch();                           // first load, and again after a dropped connection
        });
        socket.on('connect_error', function () { setStatus('', 'Disconnected, retrying...'); });
        socket.on('disconnect', function () {
            state.watching = false;
            setStatus('', 'Disconnected, retrying...');
            buttons();
        });
        socket.on('board_watching', function (msg) {
            state.watching = true;
            state.lastSeq = {};
            (msg.sources || []).forEach(function (sid) { state.runs[String(sid)] = { state: 'running', errors: 0, msg: '' }; });
            setStatus('streaming', 'Watching live');
            buttons();
            renderChips();
        });
        socket.on('board_unwatched', function () {
            state.watching = false;
            setStatus('connected', 'Paused');
            buttons();
        });
        socket.on('board_error', function (msg) {
            state.watching = false;
            state.wanted = false;
            $('lbRunMsg').textContent = msg && msg.message ? msg.message : 'Could not open this board.';
            setStatus('', 'Not watching');
            buttons();
        });
        socket.on('source_point', onPoint);
        socket.on('source_error', function (msg) {
            const sid = String(msg && msg.source_id);
            const run = state.runs[sid] || (state.runs[sid] = { state: 'running', errors: 0, msg: '' });
            run.errors += 1;
            run.msg = msg.message || '';
            renderChips();
        });
        socket.on('source_finished', function (msg) {
            const sid = String(msg.source_id);
            state.runs[sid] = Object.assign({ errors: 0 }, state.runs[sid], { state: 'finished', msg: msg.reason || '' });
            renderChips();
        });
        socket.on('error', function (msg) { $('lbRunMsg').textContent = msg && msg.message ? msg.message : 'Error'; });
    }

    window.LiveBoard = {                                         // read-only hook for live_board_export.js
        controllers: function () { return state.controllers; },
        title: function () { return board.title; },
        panelCount: function () { return board.panels.length; },
        running: function () { return state.watching; },
        hasData: function () { return state.controllers.some(function (c) { return c && c.hasData(); }); },
        canvasId: function () { return null; }
    };

    document.addEventListener('DOMContentLoaded', function () {
        renderGrid();
        wire();
        $('lbStart').addEventListener('click', watch);
        $('lbStop').addEventListener('click', function () {
            state.wanted = false;
            socket.emit('unwatch_board', {});
        });
        $('lbClear').addEventListener('click', function () { state.controllers.forEach(function (c) { if (c) c.clear(); }); });
        window.addEventListener('pagehide', function () { try { socket.emit('unwatch_board', {}); } catch (e) { /* closing */ } });
        buttons();
    });
})();
