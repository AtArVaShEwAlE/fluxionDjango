// Live Chart panel on the studio shell. Glue only: live_data.js keeps all stream logic.
//  1. Sections fold open and closed.
//  2. A closed section shows a one-line summary of its settings.
(function () {
    const side = document.querySelector('.live-side');
    if (!side) return;
    const $ = function (id) { return document.getElementById(id); };

    // ---- 1. fold ----
    side.addEventListener('click', function (event) {
        const head = event.target.closest('.ls-head');
        if (!head || !side.contains(head)) return;
        const section = head.closest('.live-section');
        const open = !section.classList.contains('is-open');
        section.classList.toggle('is-open', open);
        head.setAttribute('aria-expanded', open ? 'true' : 'false');
    });

    // ---- 2. summaries ----
    function selected(select) {
        if (!select || select.selectedIndex < 0) return '';
        return select.options[select.selectedIndex].text.trim();
    }

    function host(url) {
        try { return new URL(url).host; } catch (e) { return url; }
    }

    function sourceText() {
        const kind = $('dataSource').value;
        if (kind === 'dataset') return $('datasetSelect').value ? selected($('datasetSelect')) : 'Choose a dataset';
        if (kind === 'api') return $('apiUrl').value.trim() ? host($('apiUrl').value.trim()) : 'No URL yet';
        return 'Simulated data';
    }

    function chartText() {
        return selected($('liveChartType')) + ', ' + selected($('liveColorScheme')).toLowerCase();
    }

    function streamText() {
        return $('updateInterval').value + ' ms, ' + $('maxDataPoints').value + ' points, ' + selected($('animationSpeed')).toLowerCase();
    }

    function put(id, text) {
        const node = $(id);
        if (node && node.textContent !== text) node.textContent = text;
    }

    function refresh() {
        put('sumSource', sourceText());
        put('sumChart', chartText());
        put('sumStream', streamText());
    }

    refresh();
    side.addEventListener('input', refresh);
    side.addEventListener('change', refresh);
    // live_data.js fills some fields from buttons (API examples) without firing events
    side.addEventListener('click', function () { setTimeout(refresh, 0); });
})();
