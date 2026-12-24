// Google Sheets import and refresh, on the dashboard (datasets/sheets.py).
(function () {
    const box = document.getElementById('sheetImport');
    if (!box) return;
    box.innerHTML = '<div class="card-header"><h3 class="card-title">Google Sheets</h3></div>'
        + '<p>Set the sheet to "Anyone with the link can view", then paste its link.</p>'
        + '<input type="url" id="sheetUrl" class="form-input" placeholder="https://docs.google.com/spreadsheets/d/...">'
        + '<input type="text" id="sheetName" class="form-input" maxlength="100" placeholder="Dataset name (optional)">'
        + '<button type="button" class="btn btn-primary btn-sm" id="sheetAdd">Import sheet</button>'
        + '<p id="sheetMessage" role="status"></p><div id="sheetList"></div>';
    const $ = id => document.getElementById(id);

    async function post(url, body) {
        const meta = document.querySelector('meta[name="csrf-token"]');
        const res = await fetch(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': meta ? meta.content : '' },
            body: JSON.stringify(body || {})
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || 'The request failed. Try again.');
        return data;
    }

    async function run(button, work) {
        button.disabled = true;
        $('sheetMessage').textContent = 'Getting the sheet...';
        try {
            await work();
            location.reload();   // the dataset list and counts come from the server
        } catch (error) {
            $('sheetMessage').textContent = error.message;
            button.disabled = false;
        }
    }

    $('sheetAdd').addEventListener('click', e => run(e.target,
        () => post('/sheets', { url: $('sheetUrl').value, name: $('sheetName').value })));

    fetch('/sheets').then(r => r.json()).then(data => data.sheets.forEach(function (sheet) {
        const row = document.createElement('p');
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn btn-secondary btn-sm';
        button.textContent = 'Refresh';
        button.addEventListener('click', () => run(button, () => post('/refresh-sheet/' + sheet.id)));
        row.append(`${sheet.name} (${sheet.rows} rows) `, button);
        $('sheetList').append(row);
    })).catch(function () { /* the list is optional */ });
})();
