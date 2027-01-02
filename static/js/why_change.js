// Dashboard: "Why?" button. Explains the change between the last two full periods.
(function () {
    const el = (tag, text, style) => {
        const node = document.createElement(tag);
        if (text) node.textContent = text;
        if (style) node.style.cssText = style;
        return node;
    };
    const num = v => Math.round(v).toLocaleString('en-IN');
    const signed = v => (v > 0 ? '+' : '') + num(v);

    async function load(id, box, value) {
        const url = `/why-change/${id}` + (value ? `?value=${encodeURIComponent(value)}` : '');
        const res = await (await fetch(url)).json().catch(() => ({}));
        box.replaceChildren();
        if (!res.success) {
            box.append(el('p', res.error || 'Could not explain the change.'));
        } else {
            const pick = el('select');
            res.values.forEach(v => pick.add(new Option(v, v, false, v === res.value)));
            pick.onchange = () => load(id, box, pick.value);
            const move = res.change > 0 ? 'up' : res.change < 0 ? 'down' : 'flat';
            const pct = res.percent === null ? '' : ` ${Math.abs(res.percent).toFixed(1)}%`;
            box.append(pick,
                el('h3', `${res.value} ${move}${pct}`, 'margin:12px 0 4px'),
                el('p', `${res.before}: ${num(res.old)} → ${res.after}: ${num(res.new)}`, 'margin:0 0 12px'),
                el('p', `Number of rows (${res.rows[0]} → ${res.rows[1]}): ${signed(res.rows_effect)}`, 'margin:4px 0'),
                el('p', `Average ${res.value} per row: ${signed(res.average_effect)}`, 'margin:4px 0'));
            res.drivers.forEach(driver => {
                box.append(el('strong', `By ${driver.column}`, 'display:block;margin-top:12px'));
                driver.groups.forEach(g => box.append(el('div', `${g.name}: ${signed(g.change)}`)));
            });
        }
        const close = el('button', 'Close', 'display:block;margin:16px 0 0 auto');
        close.className = 'btn-icon has-label';
        close.onclick = () => box.closest('dialog').close();
        box.append(close);
    }

    document.querySelectorAll('.dm-table tbody tr').forEach(row => {
        const view = row.querySelector('.js-view-dataset');
        if (!view) return;
        const button = view.cloneNode(false);
        button.classList.remove('js-view-dataset');
        button.textContent = 'Why?';
        view.after(' ', button);
        button.addEventListener('click', async () => {
            const theme = getComputedStyle(document.body);
            const dialog = el('dialog', '', `margin:auto;border:1px solid #8886;border-radius:10px;padding:20px;` +
                `width:min(440px,92vw);background:${theme.backgroundColor};color:${theme.color}`);
            const box = el('div', 'Working…');
            dialog.append(box);
            dialog.addEventListener('close', () => dialog.remove());
            document.body.append(dialog);
            dialog.showModal();
            await load(view.dataset.id, box);
        });
    });
})();
