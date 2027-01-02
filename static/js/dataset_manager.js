// Dashboard: search, filter and sort the dataset table, and view a file's rows
(function () {
    // make the dataset, then open it straight in Create chart (same hand-over as the Chart button)
    async function openSample(button, url) {
        button.disabled = true;
        try {
            const made = await (await fetch(url, { method: 'POST' })).json();
            const loaded = await (await fetch(`/get-dataset/${made.id}`)).json();
            if (!loaded.success) throw new Error('load failed');
            sessionStorage.setItem('currentDataset', JSON.stringify(loaded.data));
            window.location.href = '/create-chart';
        } catch (error) {
            button.disabled = false;
            alert('Could not open the sample data.');
        }
    }
    [['sampleBtn', '/sample-dataset'], ['randomBtn', '/sample-dataset?kind=random']].forEach(([id, url]) => {
        const button = document.getElementById(id);
        if (button) button.addEventListener('click', () => openSample(button, url));
    });
    const body = document.querySelector('.dm-table tbody');
    if (!body) return;
    const search = document.getElementById('dmSearch');
    const type = document.getElementById('dmType');
    const sort = document.getElementById('dmSort');
    const rows = Array.from(body.rows);
    const by = {
        new: (a, b) => b.dataset.time - a.dataset.time,
        old: (a, b) => a.dataset.time - b.dataset.time,
        name: (a, b) => a.dataset.name.localeCompare(b.dataset.name),
        rows: (a, b) => b.dataset.rows - a.dataset.rows
    };

    function apply() {
        const text = search.value.trim().toLowerCase();
        let shown = 0;
        rows.sort(by[sort.value]).forEach(row => {
            const match = row.dataset.name.toLowerCase().includes(text) && (!type.value || row.dataset.type === type.value);
            row.hidden = !match;
            shown += match;
            body.appendChild(row);
        });
        document.getElementById('dmShown').textContent = `${shown} of ${rows.length}`;
        document.getElementById('dmNone').hidden = shown > 0;
    }

    search.addEventListener('input', apply);
    type.addEventListener('change', apply);
    sort.addEventListener('change', apply);
    // "Auto board" button next to View on each row
    rows.forEach(row => {
        const view = row.querySelector('.js-view-dataset');
        if (!view) return;
        const auto = view.cloneNode(false);
        auto.classList.remove('js-view-dataset');
        auto.classList.add('js-auto-board');
        auto.textContent = 'Auto board';
        view.after(' ', auto);
    });
    body.addEventListener('click', async event => {
        const auto = event.target.closest('.js-auto-board');
        if (!auto) return;
        auto.disabled = true;
        auto.textContent = 'Building…';
        try {
            const res = await (await fetch(`/auto-board/${auto.dataset.id}`, { method: 'POST' })).json();
            if (!res.success) throw new Error(res.error);
            window.location.href = `/edit-board/${res.board_id}`;
        } catch (error) {
            auto.disabled = false;
            auto.textContent = 'Auto board';
            alert(error.message || 'Could not make the board.');
        }
    });
    body.addEventListener('click', event => {
        const button = event.target.closest('.js-view-dataset');
        if (button) window.openFileViewer({ id: button.dataset.id, filename: button.dataset.name });
    });
    apply();
})();
