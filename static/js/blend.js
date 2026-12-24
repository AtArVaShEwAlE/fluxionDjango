// "Blend data" card on the dashboard (datasets/blend.py).
(function () {
    const box = document.getElementById('blendBox');
    if (!box) return;
    const field = (id, label) => `<label>${label}<select id="${id}" class="form-select"></select></label>`;
    box.innerHTML = '<div class="card-header"><h3 class="card-title">Blend data</h3></div>'
        + field('blendLeft', 'First dataset') + field('blendLeftKey', 'Key column')
        + field('blendRight', 'Second dataset') + field('blendRightKey', 'Key column')
        + field('blendHow', 'Rows to keep')
        + '<input type="text" id="blendName" class="form-input" maxlength="100" placeholder="New dataset name (optional)">'
        + '<button type="button" class="btn btn-primary btn-sm" id="blendRun">Blend</button>'
        + '<p id="blendMessage" role="status"></p>';
    const $ = id => document.getElementById(id);
    const fill = (select, list) => select.replaceChildren(...list.map(o => new Option(o[1], o[0])));
    let datasets = [];

    function columns(side) {
        const found = datasets.find(d => String(d.id) === $(side).value);
        fill($(side + 'Key'), (found ? found.columns : []).map(c => [c, c]));
    }

    fill($('blendHow'), [['inner', 'Only rows that match'], ['left', 'All rows of the first dataset']]);
    ['blendLeft', 'blendRight'].forEach(side => $(side).addEventListener('change', () => columns(side)));

    fetch('/blend').then(r => r.json()).then(data => {
        datasets = data.datasets;
        box.hidden = datasets.length < 2;
        ['blendLeft', 'blendRight'].forEach((side, i) => {
            fill($(side), datasets.map(d => [d.id, d.name]));
            if (datasets[i]) $(side).value = datasets[i].id;
            columns(side);
        });
    }).catch(() => { box.hidden = true; });

    $('blendRun').addEventListener('click', async function () {
        const meta = document.querySelector('meta[name="csrf-token"]');
        this.disabled = true;
        $('blendMessage').textContent = 'Blending...';
        try {
            const res = await fetch('/blend', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': meta ? meta.content : '' },
                body: JSON.stringify({ left: $('blendLeft').value, right: $('blendRight').value,
                    left_key: $('blendLeftKey').value, right_key: $('blendRightKey').value,
                    how: $('blendHow').value, name: $('blendName').value })
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok) throw new Error(data.error || 'The request failed. Try again.');
            location.reload();
        } catch (error) {
            $('blendMessage').textContent = error.message;
            this.disabled = false;
        }
    });
})();
