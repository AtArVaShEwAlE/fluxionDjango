// Unread count on the Groups link in the navbar (Phase 29H). Polls every 30 s while the tab is visible.
(function () {
    const badges = document.querySelectorAll('[data-nav-badge="groups"]');
    if (!badges.length) return;

    async function refresh() {
        if (document.hidden) return;
        try {
            const response = await fetch('/groups-unread-total', { headers: { 'Accept': 'application/json' } });
            if (!response.ok) return;
            const data = await response.json();
            if (!data.success) return;
            badges.forEach(function (b) {
                b.textContent = data.total > 99 ? '99+' : String(data.total);
                b.style.display = data.total > 0 ? 'inline-block' : 'none';
            });
        } catch (e) { /* offline: keep the old number */ }
    }

    refresh();
    setInterval(refresh, 30000);
    document.addEventListener('visibilitychange', function () { if (!document.hidden) refresh(); });
})();