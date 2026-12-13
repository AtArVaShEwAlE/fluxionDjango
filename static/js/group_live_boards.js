// Group page, Live boards tab: remove a shared live board (Phase 31D).
(function () {
    const meta = document.querySelector('meta[name="csrf-token"]');
    const csrf = meta ? meta.content : '';
    const root = document.querySelector('[data-gid]');
    if (!root) return;
    document.addEventListener('click', async function (e) {
        const btn = e.target.closest('[data-live-remove]');
        if (!btn) return;
        if (!confirm('Remove this live board from the group? The board itself is not deleted.')) return;
        btn.disabled = true;
        try {
            const response = await fetch('/group-live-remove/' + root.getAttribute('data-gid') + '/' + btn.getAttribute('data-live-remove'), {
                method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf }, body: '{}' });
            let data = {};
            try { data = await response.json(); } catch (err) { /* non-JSON */ }
            if (!response.ok || !data.success) throw new Error(data.error || 'Server error (' + response.status + ')');
            window.location.hash = '#liveboards';
            window.location.reload();
        } catch (error) {
            alert(error.message);
            btn.disabled = false;
        }
    });
})();
