// Groups pages (Phase 29A). One click handler for every [data-act] button, plus the form buttons.
(function () {
    const meta = document.querySelector('meta[name="csrf-token"]');
    const csrf = meta ? meta.content : '';

    async function send(url, method, body) {
        const response = await fetch(url, {
            method: method,
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf },
            body: body === undefined ? undefined : JSON.stringify(body)
        });
        let data = {};
        try { data = await response.json(); } catch (e) { /* non-JSON error page */ }
        if (!response.ok || !data.success) throw new Error(data.error || 'Server error (' + response.status + ')');
        return data;
    }

    function gid() {
        const el = document.querySelector('[data-gid]');
        return el ? el.getAttribute('data-gid') : '';
    }

    // Runs fn, shows errors, disables the button while it works.
    async function run(btn, fn) {
        if (btn) btn.disabled = true;
        try {
            await fn();
        } catch (error) {
            alert(error.message);
            if (btn) btn.disabled = false;
        }
    }

    document.addEventListener('click', function (e) {
        const btn = e.target.closest('button');
        if (!btn) return;
        const act = btn.getAttribute('data-act');
        const userRow = btn.closest('[data-user]');
        const inviteRow = btn.closest('[data-invite]');

        if (btn.id === 'grCreate') {
            run(btn, async function () {
                const d = await send('/create-group', 'POST', {
                    name: document.getElementById('grName').value,
                    description: document.getElementById('grDesc').value
                });
                window.location.href = d.url;
            });
        } else if (btn.id === 'grJoinBtn') {
            run(btn, async function () {
                const d = await send('/join-group/' + btn.getAttribute('data-token'), 'POST', {});
                window.location.href = d.url;
            });
        } else if (btn.id === 'grLinkBtn') {
            run(btn, async function () {
                const d = await send('/group-invite-link/' + gid(), 'POST', { role: document.getElementById('grLinkRole').value });
                try { await navigator.clipboard.writeText(d.url); } catch (err) { /* link is listed below anyway */ }
                window.location.reload();
            });
        } else if (btn.id === 'grUserBtn') {
            run(btn, async function () {
                const d = await send('/group-invite-user/' + gid(), 'POST', {
                    username: document.getElementById('grUserName').value,
                    role: document.getElementById('grUserRole').value
                });
                alert(d.message || 'Invite sent');
                window.location.reload();
            });
        } else if (btn.id === 'grRename') {
            run(btn, async function () {
                await send('/update-group/' + gid(), 'POST', {
                    name: document.getElementById('grEditName').value,
                    description: document.getElementById('grEditDesc').value
                });
                window.location.reload();
            });
        } else if (act === 'accept' && inviteRow) {
            run(btn, async function () {
                const d = await send('/group-invite-accept/' + inviteRow.getAttribute('data-invite'), 'POST', {});
                window.location.href = d.url;
            });
        } else if (act === 'decline' && inviteRow) {
            run(btn, async function () {
                await send('/group-invite-decline/' + inviteRow.getAttribute('data-invite'), 'POST', {});
                window.location.reload();
            });
        } else if (act === 'remove' && userRow) {
            if (!confirm('Remove this member from the group?')) return;
            run(btn, async function () {
                await send('/group-member-remove/' + gid() + '/' + userRow.getAttribute('data-user'), 'DELETE');
                window.location.reload();
            });
        } else if (act === 'transfer' && userRow) {
            if (!confirm('Make this member the owner? You become an admin.')) return;
            run(btn, async function () {
                await send('/transfer-group/' + gid(), 'POST', { user_id: Number(userRow.getAttribute('data-user')) });
                window.location.reload();
            });
        } else if (act === 'leave') {
            if (!confirm('Leave this group?')) return;
            run(btn, async function () {
                await send('/leave-group/' + gid(), 'POST', {});
                window.location.href = '/groups';
            });
        } else if (act === 'delete-group') {
            if (!confirm('Delete this group for everyone? This cannot be undone.')) return;
            run(btn, async function () {
                await send('/delete-group/' + gid(), 'DELETE');
                window.location.href = '/groups';
            });
        } else if (act === 'revoke' && inviteRow) {
            run(btn, async function () {
                await send('/group-invite-revoke/' + gid() + '/' + inviteRow.getAttribute('data-invite'), 'POST', {});
                window.location.reload();
            });
        } else if (act === 'unshare-chart') {
            const row = btn.closest('[data-share]');
            if (!confirm('Stop sharing this chart with the group?')) return;
            run(btn, async function () {
                await send('/group-share-remove/' + gid() + '/' + row.getAttribute('data-share'), 'POST', {});
                window.location.reload();
            });
        } else if (act === 'copy-chart') {
            const row = btn.closest('[data-share]');
            if (!confirm('Make your own copy of this chart and its data file?')) return;
            run(btn, async function () {
                const d = await send('/group-chart-copy/' + gid() + '/' + row.getAttribute('data-chart'), 'POST', {});
                window.location.href = d.url;
            });
        } else if (act === 'remove-item') {
            const row = btn.closest('[data-item]');
            if (!confirm('Remove this from the group? The original charts are not deleted.')) return;
            run(btn, async function () {
                await send('/group-item-remove/' + gid() + '/' + row.getAttribute('data-kind') + '/' + row.getAttribute('data-item'), 'POST', {});
                window.location.reload();
            });
        } else if (act === 'copy') {
            const label = btn.textContent;
            navigator.clipboard.writeText(btn.getAttribute('data-url')).then(function () {
                btn.textContent = 'Copied';
                setTimeout(function () { btn.textContent = label; }, 1500);
            }).catch(function () { alert('Copy failed. Select the link and copy it by hand.'); });
        }
    });

    document.addEventListener('change', function (e) {
        const sel = e.target.closest('select[data-act="role"]');
        if (!sel) return;
        const row = sel.closest('[data-user]');
        run(sel, async function () {
            await send('/group-member-role/' + gid() + '/' + row.getAttribute('data-user'), 'POST', { role: sel.value });
            window.location.reload();
        });
    });
})();