// Live Board panel on the studio shell. Glue only: live_board.js keeps all board logic.
//  1. Sections fold open and closed.
//  2. A closed section shows a one-line summary.
//  3. Editing a source or a panel opens the section that holds its form.
(function () {
    const side = document.querySelector('.lb-side');
    if (!side) return;
    const $ = function (id) { return document.getElementById(id); };

    function section(key) { return side.querySelector('[data-section="' + key + '"]'); }

    function setOpen(sec, open) {
        if (!sec) return;
        sec.classList.toggle('is-open', open);
        const head = sec.querySelector('.ls-head');
        if (head) head.setAttribute('aria-expanded', open ? 'true' : 'false');
    }

    // ---- 1. fold ----
    side.addEventListener('click', function (event) {
        const head = event.target.closest('.ls-head');
        if (!head || !side.contains(head)) return;
        const sec = head.closest('.live-section');
        setOpen(sec, !sec.classList.contains('is-open'));
    });

    // ---- 2. summaries ----
    function selected(select) {
        if (!select || select.selectedIndex < 0) return '';
        return select.options[select.selectedIndex].text.trim();
    }

    function boardText() {
        return selected($('lbCanvasSelect')) || '(unsaved board)';
    }

    function sourcesText() {
        const n = $('lbSourceList').querySelectorAll('.lb-tag').length;
        if (!n) return 'None yet';
        return n === 1 ? '1 source' : n + ' sources';
    }

    function panelText() {
        if ($('lbPCancel') && !$('lbPCancel').hidden) return 'Editing a panel';
        const type = selected($('lbPType'));
        const scheme = selected($('lbPScheme')).toLowerCase();
        return type && scheme ? type + ', ' + scheme : 'New panel';
    }

    function put(id, text) {
        const node = $(id);
        if (node && node.textContent !== text) node.textContent = text;
    }

    function refresh() {
        put('sumBoard', boardText());
        put('sumSources', sourcesText());
        put('sumPanel', panelText());
    }

    refresh();
    side.addEventListener('input', refresh);
    side.addEventListener('change', refresh);
    side.addEventListener('click', function () { setTimeout(refresh, 0); });

    // live_board.js refills these lists and selects itself, with no event
    const lists = ['lbCanvasSelect', 'lbSourceList', 'lbPType', 'lbPScheme'];
    lists.forEach(function (id) {
        if ($(id)) new MutationObserver(refresh).observe($(id), { childList: true });
    });

    // ---- 3. open the section that holds the form ----
    if ($('lbSForm')) {
        new MutationObserver(function () {
            if (!$('lbSForm').hidden) setOpen(section('sources'), true);
        }).observe($('lbSForm'), { attributes: true, attributeFilter: ['hidden'] });
    }
    if ($('lbPCancel')) {
        new MutationObserver(function () {
            refresh();
            if (!$('lbPCancel').hidden) setOpen(section('panel'), true);
        }).observe($('lbPCancel'), { attributes: true, attributeFilter: ['hidden'] });
    }
})();
