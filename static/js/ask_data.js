// Dashboard: "Ask" button, and one "More" menu that holds the extra row buttons.
(function () {
    document.querySelectorAll('.dm-table tbody tr').forEach(row => {
        const view = row.querySelector('.js-view-dataset');
        if (!view) return;
        const make = text => {
            const button = view.cloneNode(false);
            button.classList.remove('js-view-dataset');
            button.textContent = text;
            return button;
        };
        const ask = make('Ask');
        ask.addEventListener('click', async () => {
            const question = prompt('Ask about this data. Example: total Sales by Region');
            if (!question) return;
            ask.disabled = true;
            ask.textContent = 'Thinking…';
            try {
                const res = await (await fetch(`/ask/${view.dataset.id}`, {
                    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question })
                })).json();
                if (!res.success) throw new Error(res.error);
                window.location.href = `/create-chart?edit=${res.chart_id}`;
            } catch (error) {
                alert(error.message || 'Could not answer.');
                ask.disabled = false;
                ask.textContent = 'Ask';
            }
        });
        const menu = document.createElement('details');
        menu.style.cssText = 'display:inline-block;vertical-align:middle';
        const head = document.createElement('summary');
        head.className = make('').className;
        head.textContent = 'More ▾';
        head.style.cssText = 'list-style:none;cursor:pointer';
        const list = document.createElement('div');
        list.style.cssText = 'display:flex;flex-direction:column;gap:6px;margin-top:6px;align-items:stretch';
        list.append(ask);
        // the other scripts put their buttons after View; move them into the menu
        view.parentElement.querySelectorAll('button').forEach(button => {
            if (['Why?', 'Health', 'Auto board', 'Trend'].includes(button.textContent.trim())) list.append(button);
        });
        menu.append(head, list);
        view.after(' ', menu);
    });
})();
