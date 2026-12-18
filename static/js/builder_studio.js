// Create Report and Create Board on the studio shell. Glue only:
// create_report.js and create_board.js keep all the logic.
//  1. Chart search (both pages).
//  2. Folding sections with one-line summaries (Create Board).
(function () {
    const $ = function (id) { return document.getElementById(id); };

    // ---- 1. search ----
    const search = $('pickerSearch');
    const count = $('pickerCount');
    const none = $('pickerNone');
    const items = Array.from(document.querySelectorAll('.chart-picker-item, .board-picker-item'));

    function filter() {
        const q = search ? search.value.trim().toLowerCase() : '';
        let shown = 0;
        items.forEach(function (item) {
            const title = (item.dataset.chartTitle || '').toLowerCase();
            const match = !q || title.indexOf(q) !== -1;
            item.hidden = !match;
            if (match) shown += 1;
        });
        if (count) {
            const total = items.length;
            const noun = total === 1 ? 'chart' : 'charts';
            count.textContent = q ? shown + ' of ' + total + ' ' + noun : total + ' ' + noun;
        }
        if (none) none.hidden = shown > 0 || !items.length;
    }

    if (items.length) {
        filter();
        if (search) search.addEventListener('input', filter);
    }

    // ---- 2. fold + summaries (board only) ----
    const side = document.querySelector('.bd-side');
    if (!side || !side.querySelector('.ls-head')) return;

    side.addEventListener('click', function (event) {
        const head = event.target.closest('.ls-head');
        if (!head || !side.contains(head)) return;
        const sec = head.closest('.live-section');
        const open = !sec.classList.contains('is-open');
        sec.classList.toggle('is-open', open);
        head.setAttribute('aria-expanded', open ? 'true' : 'false');
    });

    function put(id, text) {
        const node = $(id);
        if (node && node.textContent !== text) node.textContent = text;
    }

    function refresh() {
        const title = $('boardTitle') ? $('boardTitle').value.trim() : '';
        put('sumDetails', title || 'Untitled board');

        const picked = $('boardSlicerList') ? $('boardSlicerList').querySelectorAll('input:checked').length : 0;
        put('sumFilters', picked ? (picked === 1 ? '1 column' : picked + ' columns') : 'None');

        const tiles = $('boardLayoutList') ? $('boardLayoutList').querySelectorAll('.board-layout-row').length : 0;
        put('sumLayout', tiles ? (tiles === 1 ? '1 tile' : tiles + ' tiles') : 'No tiles');
    }

    refresh();
    side.addEventListener('input', refresh);
    side.addEventListener('change', refresh);
    side.addEventListener('click', function () { setTimeout(refresh, 0); });

    // create_board.js redraws these two lists itself (replaceChildren), with no event
    ['boardSlicerList', 'boardLayoutList'].forEach(function (id) {
        if ($(id)) new MutationObserver(refresh).observe($(id), { childList: true });
    });
})();
