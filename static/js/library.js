// Library pages (My Charts, Reports, Boards): grid/list toggle, type chips, live count. Client-side only.
// Works next to the old search/sort code (charts.js, reports.js, boards.js): this file never touches inline styles.
(function () {
    var bar = document.querySelector('.lib-toolbar');
    var grid = document.querySelector('.charts-grid, .reports-grid');
    if (!bar || !grid) return;

    var noun = bar.getAttribute('data-noun') || 'item';
    var countEl = document.getElementById('libCount');
    var cards = function () { return Array.prototype.slice.call(grid.children).filter(function (c) { return c.hasAttribute('data-id'); }); };
    var hiddenByInline = function (c) { return c.style.display === 'none'; };

    function updateCount() {
        var all = cards(), shown = all.filter(function (c) { return !hiddenByInline(c) && !c.classList.contains('lib-hide'); }).length;
        if (countEl) {
            var word = noun + (all.length === 1 ? '' : 's');
            countEl.textContent = shown === all.length ? all.length + ' ' + word : shown + ' of ' + all.length + ' ' + word;
        }
        var none = grid.querySelector('.lib-none');
        if (!shown && all.length) {
            if (!none) {
                none = document.createElement('p');
                none.className = 'lib-none';
                none.textContent = 'Nothing matches your filters.';
                grid.appendChild(none);
            }
        } else if (none) {
            none.remove();
        }
    }

    // ---- grid / list ----
    var KEY = 'fx-lib-view';
    var btns = Array.prototype.slice.call(bar.querySelectorAll('.lib-view-btn'));
    function setView(v) {
        grid.classList.toggle('is-list', v === 'list');
        btns.forEach(function (b) { b.classList.toggle('active', b.getAttribute('data-view') === v); });
        try { localStorage.setItem(KEY, v); } catch (e) { /* private mode */ }
    }
    btns.forEach(function (b) { b.addEventListener('click', function () { setView(b.getAttribute('data-view')); }); });
    var saved = 'grid';
    try { saved = localStorage.getItem(KEY) || 'grid'; } catch (e) { /* ignore */ }
    setView(saved === 'list' ? 'list' : 'grid');

    // ---- type chips (My Charts only: cards carry data-type) ----
    var chips = document.getElementById('libChips');
    var active = '';
    if (chips) {
        var types = {};
        cards().forEach(function (c) {
            var t = c.getAttribute('data-type');
            if (!t) return;
            var tag = c.querySelector('.chart-type-tag');
            types[t] = types[t] || { label: tag ? tag.textContent.trim() : t, n: 0 };
            types[t].n++;
        });
        var keys = Object.keys(types).sort(function (a, b) { return types[b].n - types[a].n; });
        if (keys.length > 1) {
            var mk = function (value, label) {
                var b = document.createElement('button');
                b.type = 'button';
                b.className = 'lib-chip' + (value === '' ? ' active' : '');
                b.setAttribute('data-type', value);
                b.textContent = label;
                chips.appendChild(b);
            };
            mk('', 'All');
            keys.slice(0, 6).forEach(function (k) { mk(k, types[k].label); });
            chips.hidden = false;
            chips.addEventListener('click', function (e) {
                var b = e.target.closest('.lib-chip');
                if (!b) return;
                active = b.getAttribute('data-type');
                Array.prototype.forEach.call(chips.children, function (x) { x.classList.toggle('active', x === b); });
                cards().forEach(function (c) { c.classList.toggle('lib-hide', !!active && c.getAttribute('data-type') !== active); });
                updateCount();
            });
        }
    }

    // search / sort / delete are handled by the page script; recount after them
    ['input', 'change'].forEach(function (ev) { bar.addEventListener(ev, function () { setTimeout(updateCount, 0); }); });
    new MutationObserver(updateCount).observe(grid, { childList: true });
    updateCount();
})();
