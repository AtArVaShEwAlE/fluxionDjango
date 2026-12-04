// "Copy group link" button on group board / report pages (Phase 29E).
(function () {
    const btn = document.getElementById('giLinkBtn');
    if (!btn) return;
    btn.addEventListener('click', function () {
        const label = btn.textContent;
        navigator.clipboard.writeText(btn.getAttribute('data-url')).then(function () {
            btn.textContent = 'Copied';
            setTimeout(function () { btn.textContent = label; }, 1500);
        }).catch(function () { alert('Copy failed. Copy the address from the browser bar.'); });
    });
})();
