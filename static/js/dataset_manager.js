// Dashboard: search, filter and sort the dataset table, and view a file's rows
(function () {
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
    body.addEventListener('click', event => {
        const button = event.target.closest('.js-view-dataset');
        if (button) window.openFileViewer({ id: button.dataset.id, filename: button.dataset.name });
    });
    apply();
})();
