// Screenshot deterrent for every page that shows charts (loaded from partials/chart_scripts.html).
// A website cannot truly block screenshots: phone cameras, OS tools and screen recorders cannot be
// detected. This blurs the charts when the usual ways of capturing the screen are used, hides them in
// print, and blocks right-click / drag on charts. Download PNG / PDF / Save image still work: they read the
// canvas pixels, not the screen, and a CSS blur never changes canvas pixels.
// Developer opt-out (so DevTools clicks do not blur your charts): localStorage.setItem('fxNoGuard', '1')
(function () {
    if (window.FluxionGuard) return;
    try { if (window.localStorage.getItem('fxNoGuard') === '1') return; } catch (e) { /* storage blocked: keep the guard on */ }

    const root = document.documentElement;
    let hold = 0;

    const style = document.createElement('style');
    style.textContent =
        'canvas{-webkit-user-select:none;user-select:none;-webkit-touch-callout:none;}' +
        'html.fx-shield canvas{filter:blur(28px) !important;}' +
        '@media print{canvas{display:none !important;}}';
    document.head.appendChild(style);

    function release() {
        clearTimeout(hold);
        if (document.hasFocus() && !document.hidden) root.classList.remove('fx-shield');
    }

    // ms > 0: blur now, clear after ms. ms = 0: blur until the page is focused again.
    function shield(ms) {
        root.classList.add('fx-shield');
        clearTimeout(hold);
        if (ms) hold = setTimeout(release, ms);
    }

    function wipeClipboard() {
        // PrintScreen puts the screen image in the clipboard; replace it with a blank text
        try { if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(' ').catch(function () {}); } catch (e) { /* no permission */ }
    }

    function onKey(e) {
        const printScreen = e.key === 'PrintScreen' || e.key === 'Snapshot' || e.code === 'PrintScreen';
        const snip = e.metaKey && e.shiftKey && /^(KeyS|Digit3|Digit4|Digit5)$/.test(e.code || '');   // Win+Shift+S, Cmd+Shift+3/4/5
        if (printScreen || snip) {
            shield(1500);
            wipeClipboard();
        }
    }

    document.addEventListener('keydown', onKey, true);
    document.addEventListener('keyup', onKey, true);
    window.addEventListener('blur', function () { shield(0); });
    window.addEventListener('focus', function () { clearTimeout(hold); hold = setTimeout(release, 250); });
    document.addEventListener('visibilitychange', function () { if (document.hidden) shield(0); else release(); });
    window.addEventListener('beforeprint', function () { shield(0); });
    window.addEventListener('afterprint', release);

    document.addEventListener('contextmenu', function (e) {
        if (e.target && e.target.closest && e.target.closest('canvas')) e.preventDefault();
    });
    document.addEventListener('dragstart', function (e) {
        if (e.target && e.target.tagName === 'CANVAS') e.preventDefault();
    });

    window.FluxionGuard = { shield: shield, release: release };
})();