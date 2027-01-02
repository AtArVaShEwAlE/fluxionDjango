// Dataset page: tabs, health, why, trend, ask, auto board.
(function () {
    const page = document.querySelector('.dp');
    const id = page.dataset.id;
    const $ = i => document.getElementById(i);
    const el = (tag, cls, ...kids) => {
        const node = document.createElement(tag);
        if (cls) node.className = cls;
        node.append(...kids);
        return node;
    };
    const card = (title, ...kids) => el('div', 'dp-card', el('h2', '', title), ...kids);
    const num = v => Math.round(v).toLocaleString('en-IN');
    const signed = v => (v > 0 ? '+' : '') + num(v);
    const get = async (url, options) => {
        const res = await (await fetch(url, options)).json().catch(() => ({}));
        if (!res.success) throw new Error(res.error || 'Something went wrong. Try again.');
        return res;
    };
    const post = (url, body) => get(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
    const fail = error => { $('dpError').textContent = error.message; $('dpError').hidden = false; };

    // a button that waits for the server and cannot be pressed twice
    async function busy(button, work) {
        const label = button.textContent;
        button.disabled = true;
        button.textContent = 'Working…';
        $('dpError').hidden = true;
        try { await work(); } catch (error) { fail(error); }
        button.disabled = false;
        button.textContent = label;
    }

    async function health(box) {
        const res = await get(`/data-health/${id}`);
        const list = card('Problems found');
        res.issues.forEach(issue => {
            const tick = el('input');
            tick.type = 'checkbox';
            tick.checked = issue.on;
            tick.disabled = !issue.id;
            tick.value = issue.id || '';
            list.append(el('label', 'dp-line', el('span', '', tick, ` ${issue.text}`), el('span', '', String(issue.count))));
        });
        if (!res.issues.length) list.append(el('p', 'dp-soft', 'No problems found.'));
        if (res.issues.some(i => i.id)) {
            const fix = el('button', 'btn btn-primary', 'Make clean copy');
            fix.onclick = () => busy(fix, async () => {
                const fixes = Array.from(list.querySelectorAll('input:checked')).map(i => i.value);
                const made = await post(`/data-health/${id}`, { fixes });
                window.location.href = `/data/${made.id}`;
            });
            list.append(el('p', 'dp-soft', 'Your file is not changed. You get a new, clean copy.'), fix);
        }
        box.replaceChildren(card('Health score', el('p', 'dp-big', `${res.score}/100`)), list);
    }

    async function why(box, value) {
        const res = await get(`/why-change/${id}` + (value ? `?value=${encodeURIComponent(value)}` : ''));
        const pick = el('select', 'form-select');
        res.values.forEach(v => pick.add(new Option(v, v, false, v === res.value)));
        pick.onchange = () => why(box, pick.value).catch(fail);
        const move = res.change > 0 ? 'up' : res.change < 0 ? 'down' : 'flat';
        const pct = res.percent === null ? '' : ` ${Math.abs(res.percent).toFixed(1)}%`;
        const line = (name, text) => el('div', 'dp-line', el('span', '', name), el('span', '', text));
        const grid = el('div', 'dp-grid', card('Where it comes from',
            line(`Number of rows (${res.rows[0]} → ${res.rows[1]})`, signed(res.rows_effect)),
            line(`Average ${res.value} per row`, signed(res.average_effect))));
        res.drivers.forEach(driver => {
            const top = Math.max(...driver.groups.map(g => Math.abs(g.change))) || 1;
            const box2 = card(`By ${driver.column}`);
            driver.groups.forEach(g => {
                const bar = el('div', 'dp-bar' + (g.change < 0 ? ' down' : ''));
                bar.style.width = `${Math.abs(g.change) / top * 100}%`;
                box2.append(line(g.name, signed(g.change)), bar);
            });
            grid.append(box2);
        });
        box.replaceChildren(card('Column', pick),
            card(`${res.value} ${move}${pct}`, el('p', 'dp-soft', `${res.before}: ${num(res.old)} → ${res.after}: ${num(res.new)}`)),
            grid);
    }

    const tile = (label, value, sub) => el('div', 'dp-tile',
        el('span', 'dp-label', label), el('strong', '', value), el('span', 'dp-label', sub || ''));
    const badge = percent => {
        const way = percent === null || Math.abs(percent) < 3 ? 'flat' : percent > 0 ? 'up' : 'down';
        const text = way === 'flat' ? 'About the same' : `${way === 'up' ? '▲' : '▼'} ${Math.abs(percent).toFixed(0)}%`;
        return el('span', `dp-badge ${way}`, text);
    };
    // small column chart: one column for each period, the latest one is dark
    function spark(c) {
        const top = Math.max(...c.points.map(Math.abs)) || 1;
        const row = el('div', 'dp-spark');
        c.points.forEach((v, i) => {
            const column = el('i', v < 0 ? 'down' : '');
            column.style.height = `${Math.max(3, Math.abs(v) / top * 100)}%`;
            column.title = `${c.labels[i]}: ${num(v)}`;
            row.append(column);
        });
        return el('div', '', row, el('div', 'dp-line dp-label', el('span', '', c.labels[0]), el('span', '', c.labels[c.labels.length - 1])));
    }

    async function trend(box) {
        const res = await get(`/dataset-trend/${id}`);
        const cards = res.cards.map(c => el('div', 'dp-card',
            el('div', 'dp-title', el('h2', '', c.name), badge(c.percent)),
            el('p', 'dp-soft', `Went from about ${num(c.start)} at the start to about ${num(c.end)} at the end.`),
            spark(c),
            el('div', 'dp-tiles',
                tile('Latest', num(c.latest.value), c.latest.at),
                tile('Before that', num(c.previous.value), c.previous.at),
                tile('Highest', num(c.high.value), c.high.at),
                tile('Lowest', num(c.low.value), c.low.at))));
        if (!cards.length) cards.push(card('Trend', el('p', 'dp-soft', 'Too little data for a trend.')));
        box.replaceChildren(el('p', 'dp-soft dp-note', res.note), ...cards);
    }

    // buttons to pick the chart type. These types all draw the same two columns.
    const GROUPED = { bar: 'Bar', hbar: 'Horizontal bar', line: 'Line', area: 'Area', pie: 'Pie', doughnut: 'Doughnut', pareto: 'Pareto' };
    function typePicker(spec) {
        const row = el('div', 'dp-chips');
        if (!GROUPED[spec.chart_type]) return row;   // scatter and histogram have no other choice
        Object.entries(GROUPED).forEach(([type, name]) => {
            const button = el('button', 'dp-chip' + (type === spec.chart_type ? ' on' : ''), name);
            button.type = 'button';
            button.setAttribute('aria-pressed', type === spec.chart_type);
            button.onclick = () => {
                spec.chart_type = type;
                row.querySelectorAll('button').forEach(other => {
                    other.classList.toggle('on', other === button);
                    other.setAttribute('aria-pressed', other === button);
                });
            };
            row.append(button);
        });
        return el('div', '', el('p', 'dp-soft dp-note', 'Chart type'), row);
    }

    function answerCard(res, make) {
        const view = res.view;
        const out = el('div', 'dp-card', el('h2', '', res.title));
        res.only.forEach(text => out.append(el('span', 'dp-badge flat', `Only ${text}`)));
        if (view.tiles.length) out.append(el('div', 'dp-tiles', ...view.tiles.map(t => tile(t.label, t.value, t.sub))));
        else res.lines.forEach(text => out.append(el('p', 'dp-answer', text)));
        const top = Math.max(...view.bars.map(b => Math.abs(b.value)), 0) || 1;
        view.bars.forEach(b => {
            const bar = el('div', 'dp-bar' + (b.value < 0 ? ' down' : ''));
            bar.style.width = `${Math.abs(b.value) / top * 100}%`;
            out.append(el('div', 'dp-line', el('span', '', b.name),
                el('span', '', b.text, b.share ? el('span', 'dp-label', `  ${b.share}`) : '')), el('div', 'dp-track', bar));
        });
        if (view.more) out.append(el('p', 'dp-soft', `and ${view.more} more`));
        if (view.note) out.append(el('p', 'dp-hint', view.note));
        out.append(typePicker(res.spec), make);
        return out;
    }

    const loaders = { health, why, trend };
    const loaded = new Set();
    function show() {
        const wanted = location.hash.slice(1);
        const name = document.querySelector(`.dp-tabs [data-tab="${CSS.escape(wanted)}"]`) ? wanted : 'health';
        document.querySelectorAll('.dp-tabs button').forEach(b => b.classList.toggle('on', b.dataset.tab === name));
        document.querySelectorAll('.dp-panel').forEach(p => { p.hidden = p.id !== name; });
        $('dpError').hidden = true;
        if (!loaders[name] || loaded.has(name)) return;
        loaded.add(name);
        const box = $(name);
        box.replaceChildren(el('p', 'dp-soft', 'Working…'));
        loaders[name](box).catch(error => box.replaceChildren(card('Not available', el('p', 'dp-soft', error.message))));
    }
    document.querySelectorAll('.dp-tabs button').forEach(b => b.addEventListener('click', () => {
        history.replaceState(null, '', `#${b.dataset.tab}`);
        show();
    }));
    window.addEventListener('hashchange', show);
    show();

    $('dpAsk').addEventListener('submit', event => {
        event.preventDefault();
        $('dpAnswer').replaceChildren();   // never leave an old answer under a new question
        busy(event.target.querySelector('button'), async () => {
            const res = await post(`/ask/${id}`, { question: $('dpQuestion').value });
            const make = el('button', 'btn btn-primary', 'Make chart');
            make.type = 'button';
            make.addEventListener('click', () => busy(make, async () => {
                const made = await post(`/ask-chart/${id}`, { spec: res.spec });
                window.location.href = `/create-chart?edit=${made.chart_id}`;
            }));
            $('dpAnswer').replaceChildren(answerCard(res, make));
        });
    });
    document.querySelectorAll('.dp-chip').forEach(chip => chip.addEventListener('click', () => {
        $('dpQuestion').value = chip.textContent;
        $('dpQuestion').focus();
    }));
    $('dpBoard').addEventListener('click', event => busy(event.target, async () => {
        const res = await post(`/auto-board/${id}`);
        window.location.href = `/edit-board/${res.board_id}`;
    }));
    $('dpChart').addEventListener('click', event => busy(event.target, async () => {
        const res = await get(`/get-dataset/${id}`);
        sessionStorage.setItem('currentDataset', JSON.stringify(res.data));
        window.location.href = '/create-chart';
    }));
})();
