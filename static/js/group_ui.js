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

    // ---- group detail: 4 tabs, a second row for the pages inside a tab, one panel at a time, #hash deep link ----
    var bar = document.getElementById('gdTabs');
    if (!bar) return;
    var tops = Array.prototype.slice.call(bar.querySelectorAll('.gd-top'));
    var subs = Array.prototype.slice.call(document.querySelectorAll('#gdSubs .gd-sub'));
    var tabs = Array.prototype.slice.call(document.querySelectorAll('#gdSubs .gd-sub-tab'));
    var panels = Array.prototype.slice.call(document.querySelectorAll('.gd-panel'));
    var first = tabs.length ? tabs[0].getAttribute('data-tab') : '';
    var lastIn = {};   // tab group -> last page opened in it

    function has(name) {
        return panels.some(function (p) { return p.getAttribute('data-panel') === name; });
    }

    function groupOf(name) {
        for (var i = 0; i < tabs.length; i++) {
            if (tabs[i].getAttribute('data-tab') === name) return tabs[i].closest('.gd-sub').getAttribute('data-sub');
        }
        return '';
    }

    function firstIn(group) {
        for (var i = 0; i < tabs.length; i++) {
            if (tabs[i].closest('.gd-sub').getAttribute('data-sub') === group) return tabs[i].getAttribute('data-tab');
        }
        return first;
    }

    function show(name, push) {
        if (!has(name)) name = first;
        var group = groupOf(name);
        lastIn[group] = name;
        tops.forEach(function (t) {
            var on = t.getAttribute('data-group') === group;
            t.classList.toggle('active', on);
            t.setAttribute('aria-selected', on ? 'true' : 'false');
        });
        // the second row only shows for a tab that has more than one page
        subs.forEach(function (s) {
            s.hidden = s.getAttribute('data-sub') !== group || s.querySelectorAll('.gd-sub-tab').length < 2;
        });
        tabs.forEach(function (t) {
            var on = t.getAttribute('data-tab') === name;
            t.classList.toggle('active', on);
            t.setAttribute('aria-selected', on ? 'true' : 'false');
            if (on && !t.closest('[hidden]') && t.scrollIntoView) t.scrollIntoView({ block: 'nearest', inline: 'center' });
        });
        panels.forEach(function (p) { p.hidden = p.getAttribute('data-panel') !== name; });
        if (push && location.hash !== '#' + name) history.replaceState(null, '', '#' + name);
    }

    bar.addEventListener('click', function (e) {
        var t = e.target.closest('.gd-top');
        if (!t) return;
        var group = t.getAttribute('data-group');
        show(lastIn[group] || firstIn(group), true);
    });
    var subBox = document.getElementById('gdSubs');
    if (subBox) subBox.addEventListener('click', function (e) {
        var t = e.target.closest('.gd-sub-tab');
        if (t) show(t.getAttribute('data-tab'), true);
    });
    window.addEventListener('hashchange', function () { show(location.hash.slice(1), false); });
    show(location.hash.slice(1), false);
})();
