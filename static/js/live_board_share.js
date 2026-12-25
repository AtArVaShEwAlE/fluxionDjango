// "Share to group" for a saved live board (Phase 31D). View only: members watch it run.
(function () {
    const button = document.getElementById('lbShare');          // Live Board page
    const meta = document.querySelector('meta[name="csrf-token"]');
    const csrf = meta ? meta.content : '';
    let styled = false;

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

    function el(tag, cls, text) {
        const node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function addStyle() {
        if (styled) return;
        styled = true;
        const st = document.createElement('style');
        st.textContent = [
            '.lbs-overlay{position:fixed;inset:0;z-index:10000;background:rgba(16,32,26,.55);display:flex;align-items:center;justify-content:center;padding:1rem;}',
            '.lbs-box{background:#fff;color:#10201A;border-radius:14px;max-width:520px;width:100%;max-height:90vh;overflow:auto;padding:1.5rem;box-shadow:0 20px 50px rgba(0,0,0,.25);font-family:Instrument Sans,sans-serif;}',
            '.lbs-box h3{margin:0 0 .35rem;font-size:1.15rem;}',
            '.lbs-note{font-size:.85rem;color:#55655F;margin:0 0 1rem;line-height:1.45;}',
            '.lbs-row{display:flex;flex-wrap:wrap;align-items:center;gap:.5rem;padding:.7rem 0;border-top:1px solid #E3E9E6;}',
            '.lbs-name{flex:1 1 140px;font-weight:600;min-width:0;}',
            '.lbs-name small{display:block;font-weight:400;color:#55655F;}',
            '.lbs-box button{font-family:inherit;font-size:.85rem;height:34px;border-radius:9px;border:1px solid #CBD6D1;background:#fff;padding:0 .7rem;cursor:pointer;}',
            '.lbs-box button.lbs-go{background:#1F9D6E;border-color:#1F9D6E;color:#fff;font-weight:600;}',
            '.lbs-box button.lbs-stop{color:#C4342C;border-color:#F6C6C2;}',
            '.lbs-foot{display:flex;justify-content:flex-end;margin-top:1rem;}'
        ].join('');
        document.head.appendChild(st);
    }

    function close() {
        const o = document.getElementById('lbsOverlay');
        if (o) o.remove();
    }

    async function open(id, title) {
        addStyle();
        close();
        const overlay = el('div', 'lbs-overlay');
        overlay.id = 'lbsOverlay';
        overlay.addEventListener('click', function (e) { if (e.target === overlay) close(); });
        const box = el('div', 'lbs-box');
        box.appendChild(el('h3', '', 'Share "' + title + '" to a group'));
        box.appendChild(el('p', 'lbs-note', 'Group members can watch this board run live. While it runs they see the live numbers of every source on it (an API address is never shown). They cannot change anything. Stopping the share or leaving the group removes it.'));
        const list = el('div', '');
        list.appendChild(el('p', 'lbs-note', 'Loading...'));
        box.appendChild(list);
        const foot = el('div', 'lbs-foot');
        const done = el('button', '', 'Close');
        done.type = 'button';
        done.addEventListener('click', close);
        foot.appendChild(done);
        box.appendChild(foot);
        overlay.appendChild(box);
        document.body.appendChild(overlay);
        try {
            const data = await send('/live-board-group-shares/' + id, 'GET');
            list.replaceChildren();
            if (!data.groups.length) {
                const p = el('p', 'lbs-note', 'You are not in a group yet. ');
                const a = el('a', '', 'Create or join one');
                a.href = '/groups';
                p.appendChild(a);
                list.appendChild(p);
            }
            data.groups.forEach(function (g) {
                const row = el('div', 'lbs-row');
                const name = el('div', 'lbs-name', g.name);
                name.appendChild(el('small', '', 'Your role: ' + g.role + (g.shared ? ' · shared' : '')));
                row.appendChild(name);
                if (!g.can_share) {
                    row.appendChild(el('small', '', 'Viewers cannot share'));
                } else if (g.shared) {
                    const stop = el('button', 'lbs-stop', 'Stop sharing');
                    stop.type = 'button';
                    stop.addEventListener('click', async function () {
                        stop.disabled = true;
                        try { await send('/unshare-live-board-group/' + id, 'POST', { group_id: g.id }); open(id, title); }
                        catch (error) { alert(error.message); stop.disabled = false; }
                    });
                    row.appendChild(stop);
                } else {
                    const go = el('button', 'lbs-go', 'Share');
                    go.type = 'button';
                    go.addEventListener('click', async function () {
                        go.disabled = true;
                        try { await send('/share-live-board-group/' + id, 'POST', { group_id: g.id }); open(id, title); }
                        catch (error) { alert(error.message); go.disabled = false; }
                    });
                    row.appendChild(go);
                }
                list.appendChild(row);
            });
        } catch (error) {
            list.replaceChildren(el('p', 'lbs-note', 'Could not load your groups: ' + error.message));
        }
    }

    if (button) {
        button.addEventListener('click', function () {
            const id = window.LiveBoard && window.LiveBoard.canvasId();
            if (id === null || id === undefined) { alert('Save the board first, then share it.'); return; }
            open(id, window.LiveBoard.title() || 'Live board');
        });
    }

    document.addEventListener('click', function (e) {              // Boards page cards
        const card = e.target.closest('[data-live-share]');
        if (!card) return;
        e.preventDefault();
        open(Number(card.getAttribute('data-id')), card.getAttribute('data-title') || 'Live board');
    });
})();
