// Landing page (Phase 30): feature filter, card tilt, and the Groups demo tabs. Runs after landing.js, touches no old code.
(function () {
    var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    // ---------- feature filter ----------
    var grid = document.querySelector('#features .lx-grid');
    var bar = document.querySelector('.lx-filters');
    if (grid && bar) {
        var cards = Array.prototype.slice.call(grid.querySelectorAll('.lx-card'));
        var buttons = Array.prototype.slice.call(bar.querySelectorAll('.lx-filter'));
        var busy = null;

        function apply(cat) {
            clearTimeout(busy);
            var show = [], hide = [];
            cards.forEach(function (c) {
                var ok = cat === 'all' || c.getAttribute('data-cat') === cat;
                (ok ? show : hide).push(c);
            });
            hide.forEach(function (c) { if (!c.classList.contains('lx-off')) c.classList.add('lx-leave'); });
            busy = setTimeout(function () {
                hide.forEach(function (c) { c.classList.remove('lx-leave'); c.classList.add('lx-off'); });
                show.forEach(function (c, i) {
                    c.classList.remove('lx-off', 'lx-leave', 'lx-pop');
                    c.classList.add('lx-in');                 // already revealed: never stay hidden by the scroll reveal
                    c.style.setProperty('--pi', i);
                    void c.offsetWidth;                       // restart the pop animation
                    if (!reduce) c.classList.add('lx-pop');
                });
            }, hide.some(function (c) { return !c.classList.contains('lx-off'); }) && !reduce ? 190 : 0);
        }

        bar.addEventListener('click', function (e) {
            var b = e.target.closest('.lx-filter');
            if (!b) return;
            buttons.forEach(function (x) {
                var on = x === b;
                x.classList.toggle('active', on);
                x.setAttribute('aria-pressed', on ? 'true' : 'false');
            });
            apply(b.getAttribute('data-filter'));
        });

        // ---------- tilt + spotlight (pointer devices only) ----------
        if (!reduce && window.matchMedia && window.matchMedia('(hover: hover)').matches) {
            cards.forEach(function (c) {
                c.addEventListener('pointermove', function (e) {
                    var r = c.getBoundingClientRect();
                    var x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
                    c.style.setProperty('--mx', (x * 100).toFixed(1) + '%');
                    c.style.setProperty('--my', (y * 100).toFixed(1) + '%');
                    c.style.setProperty('--ry', ((x - .5) * 8).toFixed(2) + 'deg');
                    c.style.setProperty('--rx', ((.5 - y) * 6).toFixed(2) + 'deg');
                    c.classList.add('is-tilt');
                });
                c.addEventListener('pointerleave', function () {
                    c.classList.remove('is-tilt');
                    c.style.removeProperty('--rx');
                    c.style.removeProperty('--ry');
                });
            });
        }
    }

    // ---------- groups demo ----------
    var demo = document.querySelector('.lg-demo');
    if (demo) {
        var tabs = Array.prototype.slice.call(demo.querySelectorAll('.lg-tab'));
        var panels = Array.prototype.slice.call(demo.querySelectorAll('.lg-panel'));
        var names = tabs.map(function (t) { return t.getAttribute('data-lg-tab'); });
        var timer = null, idx = 0, stopped = false;

        function show(name) {
            idx = Math.max(0, names.indexOf(name));
            tabs.forEach(function (t) {
                var on = t.getAttribute('data-lg-tab') === name;
                t.classList.toggle('active', on);
                t.setAttribute('aria-selected', on ? 'true' : 'false');
            });
            panels.forEach(function (p) { p.classList.toggle('active', p.getAttribute('data-lg-panel') === name); });
        }
        function stop() { stopped = true; clearInterval(timer); }
        function start() {
            if (reduce || stopped) return;
            clearInterval(timer);
            timer = setInterval(function () { show(names[(idx + 1) % names.length]); }, 4800);
        }

        demo.addEventListener('click', function (e) {
            var t = e.target.closest('.lg-tab');
            if (!t) return;
            stop();                                           // a visitor who clicks is in control: no more auto-rotate
            show(t.getAttribute('data-lg-tab'));
        });
        demo.addEventListener('mouseenter', function () { clearInterval(timer); });
        demo.addEventListener('mouseleave', start);

        if ('IntersectionObserver' in window) {
            new IntersectionObserver(function (entries) {
                entries.forEach(function (en) { if (en.isIntersecting) start(); else clearInterval(timer); });
            }, { threshold: 0.35 }).observe(demo);
        } else {
            start();
        }
    }
})();
