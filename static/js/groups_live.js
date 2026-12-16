// Groups list page (Phase 33 B3): per-group "N new" numbers update at once.
// nav_badge.js fetches /groups-unread-total after every push and sends the 'fluxion:unread' event.
(function () {
    const list = document.getElementById('glList');
    if (!list) return;

    function apply(byGroup) {
        list.querySelectorAll('.gl-item[data-gid]').forEach(function (item) {
            const n = Number(byGroup[item.getAttribute('data-gid')] || 0);
            let badge = item.querySelector('.gl-unread');
            if (n > 0) {
                if (!badge) {
                    const top = item.querySelector('.gl-top');
                    if (!top) return;
                    badge = document.createElement('span');
                    badge.className = 'gl-unread';
                    top.appendChild(badge);
                }
                badge.textContent = n + ' new';
            } else if (badge) {
                badge.remove();
            }
        });
    }

    document.addEventListener('fluxion:unread', function (e) {
        if (e.detail && e.detail.by_group) apply(e.detail.by_group);
    });
})();
