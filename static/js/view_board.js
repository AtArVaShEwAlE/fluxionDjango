// Board view page: tile grid, manual refresh, optional auto-refresh

const boardEl = document.getElementById('boardData');
const boardData = boardEl ? JSON.parse(boardEl.textContent) : null;

const tiles = [];          // {spec, canvas, note, chart, token}
let refreshing = false;
let pending = false;        // a refresh was asked for while one was running
let activeFilters = [];     // slicers: [{c, v} | {c, min, max}]
let lastRefresh = 0;
let cross = null;           // cross-filter: {c, value, chartId}, set by a click on a chart

const CROSS_TYPES = ['bar', 'hbar', 'pie', 'doughnut', 'line', 'area', 'radar', 'funnel'];

// The column a click on this tile filters by, or '' when clicks do nothing.
function crossColumn(tile) {
    const cfg = tile.spec.config || {};
    const col = cfg.x_axis;
    if (!col || !CROSS_TYPES.includes(tile.spec.chart_type) || (cfg.bucket && cfg.bucket !== 'none')) return '';
    // public boards: the server accepts only the owner's filter columns
    const isPublic = !String(tile.spec.data_url || '/chart-data/').startsWith('/chart-data/');
    return !isPublic || (boardData.slicers || []).includes(col) ? col : '';
}

// Slicers plus the cross-filter. The clicked chart itself is not filtered by its own click.
function filtersFor(tile) {
    if (!cross || cross.chartId === tile.spec.chart_id) return activeFilters;
    return [{ c: cross.c, v: [cross.value] }].concat(activeFilters.filter(f => f.c !== cross.c));
}

function setCross(next) {
    cross = next;
    let chip = document.getElementById('crossChip');
    if (!chip) {
        chip = document.createElement('button');
        chip.type = 'button';
        chip.id = 'crossChip';
        chip.className = 'board-filter-clear';
        chip.addEventListener('click', () => setCross(null));
        document.getElementById('boardGrid').before(chip);
    }
    chip.hidden = !cross;
    chip.textContent = cross ? `${cross.c}: ${cross.value}  \u00D7` : '';
    refreshAll(false);
}

document.addEventListener('DOMContentLoaded', initBoard);

function initBoard() {
    const grid = document.getElementById('boardGrid');
    const refreshBtn = document.getElementById('refreshBoardBtn');
    if (!boardData || !grid) return;

    const specs = boardData.tiles || [];
    if (specs.length === 0) {
        const empty = document.createElement('div');
        empty.className = 'board-empty';
        empty.textContent = 'No charts left in this board. They may have been deleted - edit the board to add some.';
        grid.appendChild(empty);
        setStatus('0 charts');
        if (refreshBtn) refreshBtn.disabled = true;
        return;
    }

    specs.forEach(spec => tiles.push(buildTile(grid, spec)));

    if (refreshBtn) refreshBtn.addEventListener('click', () => refreshAll(true));
    initFilters();
    refreshAll(true);

    const secs = boardData.refresh_seconds || 0;
    if (secs > 0) {
        setInterval(() => {
            if (!document.hidden) refreshAll(false);   // skip while tab hidden
        }, secs * 1000);
        document.addEventListener('visibilitychange', () => {
            // back on the tab after a long wait: refresh now, not at next tick
            if (!document.hidden && Date.now() - lastRefresh >= secs * 1000) refreshAll(false);
        });
    }
}

function buildTile(grid, spec) {
    const size = ['s', 'm', 'l'].includes(spec.size) ? spec.size : 'm';

    const tile = document.createElement('article');
    tile.className = `board-tile board-tile-${size}`;

    const heading = document.createElement('h4');
    heading.textContent = spec.title;
    heading.title = spec.title;

    const wrap = document.createElement('div');
    wrap.className = 'board-tile-canvas';
    const canvas = document.createElement('canvas');
    wrap.appendChild(canvas);

    const note = document.createElement('p');
    note.className = 'board-tile-note';
    note.hidden = true;

    tile.append(heading, wrap, note);
    grid.appendChild(tile);
    return { spec: spec, canvas: canvas, note: note, chart: null, token: 0 };
}

function showNote(tile, text) {
    tile.note.textContent = text;
    tile.note.hidden = !text;
}

// Returns true when the tile shows fresh data. Failure keeps the old chart.
async function loadTile(tile, animate) {
    const myToken = ++tile.token;
    let result;
    try {
        const base = tile.spec.data_url || `/chart-data/${tile.spec.chart_id}`;
        const filters = filtersFor(tile);
        const response = await fetch(filters.length ? base + '?f=' + encodeURIComponent(JSON.stringify(filters)) : base);
        result = await response.json();
        if (!response.ok || !result.success) {
            throw new Error(result.error || `Server error (${response.status})`);
        }
    } catch (error) {
        if (myToken === tile.token) showNote(tile, 'Could not load this chart: ' + error.message);
        return false;
    }
    if (myToken !== tile.token) return true;   // a newer load took over

    try {
        const cfg = tile.spec.config || {};
        const config = FluxionChart.buildConfig(result, tile.spec.chart_type, cfg.color_scheme, {
            maintainAspectRatio: false,
            options: cfg.chart_options,
            chartTitle: tile.spec.title
        });
        if (!animate) config.options.animation = false;
        const column = crossColumn(tile);
        if (column) {
            config.options.onHover = (e, els) => { e.native.target.style.cursor = els.length ? 'pointer' : 'default'; };
            config.options.onClick = (e, els, chart) => {
                if (!els.length) return;
                const value = String(chart.data.labels[els[0].index]);
                if (value === 'Other') return;   // a group of small values, not a real one
                const same = cross && cross.c === column && cross.value === value;
                setCross(same ? null : { c: column, value: value, chartId: tile.spec.chart_id });
            };
        }
        if (tile.chart) tile.chart.destroy();
        tile.chart = new Chart(tile.canvas.getContext('2d'), config);
        showNote(tile, '');
    } catch (error) {
        console.error('Error drawing chart:', error);
        showNote(tile, 'Could not draw this chart: ' + error.message);
        return false;
    }
    return true;
}

async function refreshAll(animate) {
    if (refreshing) {
        pending = true;
        return;
    }
    refreshing = true;

    const refreshBtn = document.getElementById('refreshBoardBtn');
    if (refreshBtn) {
        refreshBtn.disabled = true;
        refreshBtn.textContent = 'Refreshing...';
    }

    const results = await Promise.all(tiles.map(tile => loadTile(tile, animate)));

    refreshing = false;
    lastRefresh = Date.now();
    if (refreshBtn) {
        refreshBtn.disabled = false;
        refreshBtn.textContent = 'Refresh';
    }

    const failed = results.filter(ok => !ok).length;
    let status = `${tiles.length} chart${tiles.length !== 1 ? 's' : ''} \u00B7 ${refreshLabel()} \u00B7 Updated ${new Date().toLocaleTimeString()}`;
    if (failed) status += ` \u00B7 ${failed} failed`;
    if (activeFilters.length) status += ` \u00B7 ${activeFilters.length} filter${activeFilters.length !== 1 ? 's' : ''}`;
    setStatus(status);
    if (pending) {
        pending = false;
        refreshAll(false);
    }
}

function refreshLabel() {
    const secs = boardData.refresh_seconds || 0;
    if (!secs) return 'manual refresh';
    return secs < 60 ? `auto-refresh every ${secs} sec` : `auto-refresh every ${secs / 60} min`;
}

function setStatus(text) {
    const el = document.getElementById('boardStatus');
    if (el) el.textContent = text;
}


// ---------- Slicers (board filters) ----------
async function initFilters() {
    const bar = document.getElementById('boardFilters');
    if (!bar || !boardData.slicer_url || !(boardData.slicers || []).length) return;
    let options = [];
    try {
        const response = await fetch(boardData.slicer_url);
        const data = await response.json();
        if (!response.ok || !data.success) throw new Error(data.error || `Server error (${response.status})`);
        options = data.slicers || [];
    } catch (error) {
        console.error('Could not load filters:', error);
        return;
    }
    if (!options.length) return;

    const state = {};
    const resets = [];
    const clearBtn = document.createElement('button');
    clearBtn.type = 'button';
    clearBtn.className = 'board-filter-clear';
    clearBtn.textContent = 'Clear filters';
    clearBtn.hidden = true;

    function apply() {
        activeFilters = [];
        options.forEach(function (opt) {
            const s = state[opt.column];
            if (!s) return;
            if (opt.type === 'text' && s.values.size) activeFilters.push({ c: opt.column, v: Array.from(s.values) });
            if (opt.type === 'number' && (s.min !== null || s.max !== null)) activeFilters.push({ c: opt.column, min: s.min, max: s.max });
        });
        clearBtn.hidden = activeFilters.length === 0;
        refreshAll(false);
    }

    options.forEach(function (opt) {
        const s = opt.type === 'text' ? { values: new Set() } : { min: null, max: null };
        state[opt.column] = s;
        const box = document.createElement('details');
        box.className = 'board-slicer';
        const summary = document.createElement('summary');
        const title = document.createElement('span');
        title.textContent = opt.column;
        const badge = document.createElement('span');
        badge.className = 'board-slicer-badge';
        badge.hidden = true;
        summary.append(title, badge);
        const body = document.createElement('div');
        body.className = 'board-slicer-body';
        const refreshBadge = function () {
            const count = opt.type === 'text' ? s.values.size : ((s.min !== null ? 1 : 0) + (s.max !== null ? 1 : 0));
            badge.textContent = opt.type === 'text' ? String(count) : '\u2713';
            badge.hidden = count === 0;
        };
        if (opt.type === 'text') {
            const checks = [];
            (opt.values || []).forEach(function (value) {
                const label = document.createElement('label');
                label.className = 'board-slicer-option';
                const input = document.createElement('input');
                input.type = 'checkbox';
                input.addEventListener('change', function () {
                    if (input.checked) s.values.add(value); else s.values.delete(value);
                    refreshBadge();
                    apply();
                });
                const text = document.createElement('span');
                text.textContent = value;
                label.append(input, text);
                body.appendChild(label);
                checks.push(input);
            });
            if (opt.more) {
                const more = document.createElement('p');
                more.className = 'board-slicer-note';
                more.textContent = 'Showing the 100 most common values';
                body.appendChild(more);
            }
            resets.push(function () {
                s.values.clear();
                checks.forEach(c => { c.checked = false; });
                refreshBadge();
            });
        } else {
            const make = function (key, placeholder) {
                const input = document.createElement('input');
                input.type = 'number';
                input.step = 'any';
                input.className = 'board-slicer-number';
                input.placeholder = placeholder;
                input.addEventListener('change', function () {
                    const v = input.value === '' ? null : Number(input.value);
                    s[key] = (v !== null && Number.isFinite(v)) ? v : null;
                    refreshBadge();
                    apply();
                });
                return input;
            };
            const lo = make('min', 'Min ' + opt.min);
            const hi = make('max', 'Max ' + opt.max);
            body.append(lo, hi);
            resets.push(function () {
                s.min = null;
                s.max = null;
                lo.value = '';
                hi.value = '';
                refreshBadge();
            });
        }
        box.append(summary, body);
        bar.appendChild(box);
    });
    clearBtn.addEventListener('click', function () {
        resets.forEach(fn => fn());
        apply();
    });
    bar.appendChild(clearBtn);
    bar.hidden = false;
    document.addEventListener('click', function (e) {
        bar.querySelectorAll('details[open]').forEach(function (d) { if (!d.contains(e.target)) d.open = false; });
    });
}