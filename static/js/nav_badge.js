// Unread count on the Groups link in the navbar (Phase 29H).
// Phase 33 B3: the user socket (ws/user/) says "unread.changed" and this file fetches at once.
// Socket up = poll every 120 s. Socket down = every 30 s, as before.
// Every fetch also sends the 'fluxion:unread' event, so the Groups list page can update its per-group numbers.
(function () {
    const badges = document.querySelectorAll('[data-nav-badge="groups"]');
    if (!badges.length) return;
    let live = false;
    let wait = null;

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
            document.dispatchEvent(new CustomEvent('fluxion:unread', { detail: data }));
        } catch (e) { /* offline: keep the old number */ }
    }

    function soon() {   // many pushes at once = one fetch
        clearTimeout(wait);
        wait = setTimeout(refresh, 250);
    }

    refresh();
    setInterval(function () { if (!live) refresh(); }, 30000);
    setInterval(function () { if (live) refresh(); }, 120000);
    document.addEventListener('visibilitychange', function () { if (!document.hidden) refresh(); });

    if (window.LiveSocket) {
        const sock = new LiveSocket('/ws/user/');
        window.fluxUserSocket = sock;
        sock.on('connect', function () { live = true; soon(); });   // after a reconnect: catch up
        sock.on('disconnect', function () { live = false; });
        sock.on('connect_error', function () { live = false; });
        sock.on('unread.changed', soon);
    }
})();
