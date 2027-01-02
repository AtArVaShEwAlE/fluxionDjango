// Landing page (Phase 30): feature grid (reveal, filter, tilt) + Groups demo tabs. Runs after landing.js, touches no old code.
(function () {
    var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    var fine = window.matchMedia && window.matchMedia('(hover: hover) and (pointer: fine)').matches;

    // ---------- feature grid ----------
    var grid = document.querySelector('#features .lf-grid');
    var bar = document.querySelector('#features .lf-filters');
    if (grid) {
        var cards = Array.prototype.slice.call(grid.querySelectorAll('.lf-card'));
        var current = 'all';
        var timer = null;
        document.documentElement.classList.add('lf-js');

        function cols() {
            var n = getComputedStyle(grid).gridTemplateColumns.split(' ').length;
            return n > 0 ? n : 1;
        }
        function visible() { return cards.filter(function (c) { return !c.classList.contains('lf-off'); }); }
        function reveal(c) {
            var i = visible().indexOf(c);
            c.style.setProperty('--i', i < 0 ? 0 : i % cols());
            c.classList.add('lf-in');
            setTimeout(function () { c.classList.add('lf-done'); }, 1000);
        }

        // reveal on scroll
        if ('IntersectionObserver' in window && !reduce) {
            var io = new IntersectionObserver(function (entries) {
                entries.forEach(function (en) {
                    if (en.isIntersecting) { reveal(en.target); io.unobserve(en.target); }
                });
            }, { threshold: 0.12, rootMargin: '0px 0px -40px 0px' });
            cards.forEach(function (c) { io.observe(c); });
        } else {
            cards.forEach(function (c) { c.classList.add('lf-in', 'lf-done'); });
        }

        // filter
        function apply(cat) {
            clearTimeout(timer);
            current = cat;
            var show = [], hide = [];
            cards.forEach(function (c) {
                var ok = cat === 'all' || c.getAttribute('data-cat') === cat;
                (ok ? show : hide).push(c);
            });
            var leaving = hide.filter(function (c) { return !c.classList.contains('lf-off'); });
            if (!reduce) leaving.forEach(function (c) { c.classList.add('lf-leave'); });
            timer = setTimeout(function () {
                hide.forEach(function (c) { c.classList.remove('lf-leave', 'lf-pop'); c.classList.add('lf-off'); });
                show.forEach(function (c) { c.classList.remove('lf-off', 'lf-leave', 'lf-pop'); });
                show.forEach(function (c, i) {
                    c.style.setProperty('--i', i % cols());
                    c.classList.add('lf-in', 'lf-done');          // revealed cards never go back to hidden
                });
                if (!reduce) {
                    void grid.offsetWidth;                          // restart the pop animation
                    show.forEach(function (c) {
                        c.classList.add('lf-pop');
                        c.addEventListener('animationend', function done(e) {
                            if (e.animationName !== 'lf-pop') return;
                            c.classList.remove('lf-pop');
                            c.removeEventListener('animationend', done);
                        });
                    });
                }
            }, (!reduce && leaving.length) ? 190 : 0);
        }
        if (bar) {
            var buttons = Array.prototype.slice.call(bar.querySelectorAll('.lf-filter'));
            bar.addEventListener('click', function (e) {
                var b = e.target.closest('.lf-filter');
                if (!b) return;
                buttons.forEach(function (x) {
                    var on = x === b;
                    x.classList.toggle('active', on);
                    x.setAttribute('aria-pressed', on ? 'true' : 'false');
                });
                apply(b.getAttribute('data-filter'));
            });
        }

        // tilt + spotlight: events on the still outer card, transform on the inner .lf-in
        if (fine && !reduce) {
            cards.forEach(function (c) {
                var raf = 0, px = 0, py = 0;
                function paint() {
                    raf = 0;
                    var r = c.getBoundingClientRect();
                    var x = Math.min(1, Math.max(0, (px - r.left) / r.width));
                    var y = Math.min(1, Math.max(0, (py - r.top) / r.height));
                    c.style.setProperty('--mx', (x * 100).toFixed(1) + '%');
                    c.style.setProperty('--my', (y * 100).toFixed(1) + '%');
                    c.style.setProperty('--ry', ((x - .5) * 7).toFixed(2) + 'deg');
                    c.style.setProperty('--rx', ((.5 - y) * 5).toFixed(2) + 'deg');
                }
                c.addEventListener('pointerenter', function (e) { if (e.pointerType === 'mouse') c.classList.add('is-hover'); });
                c.addEventListener('pointermove', function (e) {
                    if (e.pointerType !== 'mouse') return;
                    px = e.clientX; py = e.clientY;
                    if (!raf) raf = requestAnimationFrame(paint);
                });
                c.addEventListener('pointerleave', function () {
                    c.classList.remove('is-hover');
                    c.style.setProperty('--rx', '0deg');
                    c.style.setProperty('--ry', '0deg');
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

// Phone: feature tiles show only a title. A tap opens the description in a bottom sheet.
(function () {
    var grid = document.querySelector('#features .lf-grid');
    if (!grid || !window.HTMLDialogElement) return;
    var phone = window.matchMedia('(max-width: 640px)');
    var sheet = document.createElement('dialog');
    sheet.className = 'lf-sheet';
    sheet.innerHTML = '<h3></h3><p></p><button type="button">Close</button>';
    document.body.appendChild(sheet);
    function open(card) {
        sheet.querySelector('h3').textContent = card.querySelector('h3').textContent;
        sheet.querySelector('p').textContent = card.querySelector('p').textContent;
        sheet.showModal();
    }
    // tiles act as buttons on phones only
    function mode() {
        grid.querySelectorAll('.lf-card').forEach(function (card) {
            if (phone.matches) { card.setAttribute('tabindex', '0'); card.setAttribute('role', 'button'); }
            else { card.removeAttribute('tabindex'); card.removeAttribute('role'); }
        });
        if (!phone.matches && sheet.open) sheet.close();
    }
    grid.addEventListener('click', function (e) {
        var card = e.target.closest('.lf-card');
        if (card && phone.matches) open(card);
    });
    grid.addEventListener('keydown', function (e) {
        var card = e.target.closest('.lf-card');
        if (card && phone.matches && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); open(card); }
    });
    sheet.addEventListener('click', function (e) { if (e.target === sheet || e.target.tagName === 'BUTTON') sheet.close(); });
    phone.addEventListener('change', mode);
    mode();
})();
