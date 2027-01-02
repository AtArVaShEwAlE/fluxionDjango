// Dashboard: "Health" button on each dataset row. Shows problems and makes a clean copy.
(function () {
    const rows = document.querySelectorAll('.dm-table tbody tr');
    if (!rows.length) return;
    const el = (tag, text, style) => {
        const node = document.createElement(tag);
        if (text) node.textContent = text;
        if (style) node.style.cssText = style;
        return node;
    };

    function show(id, res) {
        const theme = getComputedStyle(document.body);
        const box = el('dialog', '', `margin:auto;border:1px solid #8886;border-radius:10px;padding:20px;width:min(440px,92vw);` +
            `background:${theme.backgroundColor};color:${theme.color}`);
        box.append(el('h3', `Data health: ${res.score}/100`, 'margin:0 0 12px'));
        if (!res.issues.length) box.append(el('p', 'No problems found.'));
        const list = el('div', '', 'max-height:50vh;overflow:auto');
        res.issues.forEach(issue => {
            const line = el('label', '', 'display:flex;gap:8px;margin:6px 0');
            const tick = el('input');
            tick.type = 'checkbox';
            tick.checked = issue.on;
            tick.disabled = !issue.id;
            tick.value = issue.id || '';
            line.append(tick, el('span', `${issue.text}: ${issue.count}`));
            list.append(line);
        });
        const bar = el('div', '', 'display:flex;gap:8px;justify-content:flex-end;margin-top:16px');
        const close = el('button', 'Close');
        close.className = 'btn-icon has-label';
        close.onclick = () => box.close();
        bar.append(close);
        if (res.issues.some(i => i.id)) {
            const fix = el('button', 'Make clean copy');
            fix.className = 'btn-icon has-label';
            fix.onclick = async () => {
                const fixes = Array.from(list.querySelectorAll('input:checked')).map(i => i.value);
                fix.disabled = true;
                const made = await (await fetch(`/data-health/${id}`, {
                    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ fixes })
                })).json().catch(() => ({ error: 'Could not clean the file.' }));
                if (made.success) return window.location.reload();
                fix.disabled = false;
                alert(made.error);
            };
            bar.append(fix);
        }
        box.append(list, bar);
        box.addEventListener('close', () => box.remove());
        document.body.append(box);
        box.showModal();
    }

    rows.forEach(row => {
        const view = row.querySelector('.js-view-dataset');
        if (!view) return;
        const button = view.cloneNode(false);
        button.classList.remove('js-view-dataset');
        button.textContent = 'Health';
        view.after(' ', button);
        view.parentElement.style.cssText += ';flex-wrap:wrap;white-space:normal;row-gap:6px';
        button.addEventListener('click', async () => {
            button.disabled = true;
            const res = await (await fetch(`/data-health/${view.dataset.id}`)).json().catch(() => ({}));
            button.disabled = false;
            if (res.success) show(view.dataset.id, res);
            else alert(res.error || 'Could not check the file.');
        });
    });
})();
