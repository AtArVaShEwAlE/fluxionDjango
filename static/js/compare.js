// Dashboard: compare datasets by date, and show the trend of one dataset
(function () {
    const box = document.getElementById('compareBox');
    const dialog = document.getElementById('trendDialog');
    const getJson = async (url, options) => (await fetch(url, options)).json();

    document.querySelectorAll('.js-trend-dataset').forEach(button => button.addEventListener('click', async () => {
        const result = await getJson(`/dataset-trend/${button.dataset.id}`).catch(() => null);
        dialog.querySelector('h3').textContent = button.dataset.name;
        const lines = result ? (result.success ? result.lines : [result.error]) : ['Could not load the trend.'];
        dialog.querySelector('ul').replaceChildren(...lines.map(line => Object.assign(document.createElement('li'), { textContent: line })));
        dialog.showModal();
    }));

    if (!box) return;
    box.innerHTML = '<div class="card-header"><h3 class="card-title">Compare datasets</h3></div>'
        + '<div id="cmpRows"></div><div class="cmp-actions">'
        + '<button type="button" class="btn btn-secondary btn-sm" id="cmpAdd">Add dataset</button>'
        + '<label><input type="checkbox" id="cmpIndex"> Start every line at 100</label>'
        + '<button type="button" class="btn btn-primary btn-sm" id="cmpRun">Compare</button></div>'
        + '<p id="cmpMessage" role="status"></p><ul id="cmpLines"></ul>'
        + '<button type="button" class="btn btn-primary btn-sm" id="cmpChart" hidden>Open chart</button>';
    const $ = id => document.getElementById(id);
    let datasets = [];
    let madeId = null;

    const fill = (select, list) => select.replaceChildren(...list.map(o => new Option(o, o)));

    function addRow() {
        const row = document.createElement('div');
        row.className = 'cmp-row';
        row.innerHTML = ['Dataset', 'Date column', 'Number column']
            .map(label => `<label>${label}<select class="form-select"></select></label>`).join('');
        const [set, date, value] = row.querySelectorAll('select');
        set.replaceChildren(...datasets.map(d => new Option(d.name, d.id)));
        const used = $('cmpRows').children.length;
        set.value = datasets[used % datasets.length].id;
        const load = async () => {
            const found = await getJson(`/dataset-columns/${set.value}`).catch(() => ({}));
            fill(date, found.dates || []);
            fill(value, found.numbers || []);
        };
        set.addEventListener('change', load);
        $('cmpRows').appendChild(row);
        load();
        $('cmpAdd').hidden = $('cmpRows').children.length >= 5;
    }

    getJson('/blend').then(data => {
        datasets = data.datasets;
        box.hidden = datasets.length < 2;
        if (!box.hidden) { addRow(); addRow(); }
    }).catch(() => { box.hidden = true; });

    $('cmpAdd').addEventListener('click', addRow);

    $('cmpRun').addEventListener('click', async function () {
        this.disabled = true;
        $('cmpChart').hidden = true;
        $('cmpLines').replaceChildren();
        $('cmpMessage').textContent = 'Comparing...';
        const items = Array.from($('cmpRows').children).map(row => {
            const [set, date, value] = row.querySelectorAll('select');
            return { id: set.value, date: date.value, value: value.value };
        });
        const result = await getJson('/compare', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ items, index: $('cmpIndex').checked })
        }).catch(() => ({ success: false, error: 'Could not compare.' }));
        this.disabled = false;
        $('cmpMessage').textContent = result.success ? 'Saved as "Comparison.csv" in your datasets.' : result.error;
        if (!result.success) return;
        madeId = result.id;
        $('cmpLines').replaceChildren(...result.lines.map(line => Object.assign(document.createElement('li'), { textContent: line })));
        $('cmpChart').hidden = false;
    });

    $('cmpChart').addEventListener('click', async () => {
        const loaded = await getJson(`/get-dataset/${madeId}`);
        if (!loaded.success) return;
        sessionStorage.setItem('currentDataset', JSON.stringify(loaded.data));
        window.location.href = '/create-chart';
    });
})();
