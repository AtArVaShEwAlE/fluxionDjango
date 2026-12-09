// Groups UI (Phase 30): list search + group detail tabs. No server calls.
(function () {
    // ---- groups list: search ----
    var search = document.getElementById('glSearch');
    if (search) {
        var items = Array.prototype.slice.call(document.querySelectorAll('#glList .gl-item'));
        var count = document.getElementById('glCount');
        var none = document.getElementById('glNone');
        search.addEventListener('input', function () {
            var q = search.value.trim().toLowerCase(), shown = 0;
            items.forEach(function (el) {
                var ok = !q || el.getAttribute('data-name').indexOf(q) !== -1;
                el.style.display = ok ? '' : 'none';
                if (ok) shown++;
            });
            if (count) count.textContent = shown + ' group' + (shown === 1 ? '' : 's');
            if (none) none.hidden = shown !== 0;
        });
    }

    // ---- group detail: tabs, one panel at a time, #hash deep link ----
    var bar = document.getElementById('gdTabs');
    if (!bar) return;
    var tabs = Array.prototype.slice.call(bar.querySelectorAll('.gd-tab'));
    var panels = Array.prototype.slice.call(document.querySelectorAll('.gd-panel'));
    var first = tabs.length ? tabs[0].getAttribute('data-tab') : '';

    function has(name) {
        return panels.some(function (p) { return p.getAttribute('data-panel') === name; });
    }

    function show(name, push) {
        if (!has(name)) name = first;
        tabs.forEach(function (t) {
            var on = t.getAttribute('data-tab') === name;
            t.classList.toggle('active', on);
            t.setAttribute('aria-selected', on ? 'true' : 'false');
            if (on && t.scrollIntoView) t.scrollIntoView({ block: 'nearest', inline: 'center' });
        });
        panels.forEach(function (p) { p.hidden = p.getAttribute('data-panel') !== name; });
        if (push && location.hash !== '#' + name) history.replaceState(null, '', '#' + name);
    }

    bar.addEventListener('click', function (e) {
        var t = e.target.closest('.gd-tab');
        if (t) show(t.getAttribute('data-tab'), true);
    });
    window.addEventListener('hashchange', function () { show(location.hash.slice(1), false); });
    show(location.hash.slice(1), false);
})();
