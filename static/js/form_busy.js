// Normal page forms: stop double submit and show progress. JS-handled forms call preventDefault, so they are skipped.
(function () {
    document.addEventListener('submit', function (e) {
        var form = e.target;
        if (e.defaultPrevented || form.method !== 'post' || form.target) return;
        if (form.dataset.busy) { e.preventDefault(); return; }
        var btn = e.submitter || form.querySelector('[type="submit"]');
        form.dataset.busy = '1';
        if (!btn) return;
        var label = btn.innerHTML;
        btn.setAttribute('aria-busy', 'true');
        btn.style.opacity = '0.7';
        btn.textContent = 'Please wait…';
        // Back button restores the page from cache: reset the button.
        window.addEventListener('pageshow', function () {
            delete form.dataset.busy;
            btn.removeAttribute('aria-busy');
            btn.style.opacity = '';
            btn.innerHTML = label;
        }, { once: false });
    });
})();
