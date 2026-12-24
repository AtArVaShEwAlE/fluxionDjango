// "Database" card on the dashboard (datasets/database.py).
(function () {
    const box = document.getElementById('dbBox');
    if (!box) return;
    const input = (id, label, type) => `<input type="${type || 'text'}" id="${id}" class="form-input" placeholder="${label}" aria-label="${label}" autocomplete="off">`;
    box.innerHTML = '<div class="card-header"><h3 class="card-title">Database</h3></div>'
        + '<p>Use a read-only database user. The password is not saved.</p>'
        + '<select id="dbKind" class="form-select" aria-label="Database type"><option value="postgresql">PostgreSQL</option><option value="mysql">MySQL</option></select>'
        + input('dbHost', 'Host') + input('dbPort', 'Port (optional)', 'number') + input('dbName', 'Database')
        + input('dbUser', 'User') + input('dbPassword', 'Password', 'password')
        + '<button type="button" class="btn btn-secondary btn-sm" id="dbList">Show tables</button>'
        + '<select id="dbTable" class="form-select" aria-label="Table" hidden></select>'
        + '<button type="button" class="btn btn-primary btn-sm" id="dbImport" hidden>Import table</button>'
        + '<p id="dbMessage" role="status"></p>';
    const $ = id => document.getElementById(id);

    async function send(button, table) {
        const meta = document.querySelector('meta[name="csrf-token"]');
        button.disabled = true;
        $('dbMessage').textContent = 'Connecting...';
        try {
            const res = await fetch('/database-import', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': meta ? meta.content : '' },
                body: JSON.stringify({ kind: $('dbKind').value, host: $('dbHost').value, port: $('dbPort').value,
                    database: $('dbName').value, user: $('dbUser').value, password: $('dbPassword').value, table: table })
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.error || 'The request failed. Try again.');
            if (table) return location.reload();
            $('dbTable').replaceChildren(...data.tables.map(t => new Option(t, t)));
            $('dbTable').hidden = $('dbImport').hidden = !data.tables.length;
            $('dbMessage').textContent = data.tables.length ? '' : 'No tables found.';
        } catch (error) {
            $('dbMessage').textContent = error.message;
        }
        button.disabled = false;
    }

    $('dbList').addEventListener('click', e => send(e.target, ''));
    $('dbImport').addEventListener('click', e => send(e.target, $('dbTable').value));
})();
