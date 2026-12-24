// "My palettes" in the Customise panel. Saved on the server (charts/palettes.py).
// A used palette is copied into chart_options.series_colors, so shared views need no lookup.
(function () {
    const $ = id => document.getElementById(id);
    if (!$('palEditor')) return;
    const MAX = 10;

    function message(text) { $('palMessage').textContent = text; }

    function colors() {
        return Array.from($('palEditor').querySelectorAll('input')).map(i => i.value);
    }

    function draw(list) {
        $('palEditor').replaceChildren(...list.slice(0, MAX).map(function (c, i) {
            const input = document.createElement('input');
            input.type = 'color';
            input.value = c.toLowerCase();
            input.setAttribute('aria-label', 'Palette colour ' + (i + 1));
            return input;
        }));
    }

    async function send(url, method, body) {
        const meta = document.querySelector('meta[name="csrf-token"]');
        const res = await fetch(url, {
            method: method,
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': meta ? meta.content : '' },
            body: body ? JSON.stringify(body) : undefined
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || 'The request failed. Try again.');
        return data;
    }

    function button(label, onClick) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn btn-secondary btn-sm';
        b.textContent = label;
        b.addEventListener('click', onClick);
        return b;
    }

    function item(p) {
        const row = document.createElement('div');
        row.className = 'pal-item';
        const name = document.createElement('span');
        name.className = 'pal-name';
        name.textContent = p.name;
        const swatches = document.createElement('span');
        p.colors.forEach(function (c) {
            const s = document.createElement('span');
            s.className = 'pal-swatch';
            s.style.background = c;
            swatches.appendChild(s);
        });
        row.append(name, swatches,
            button('Use', function () {
                draw(p.colors);
                $('palName').value = p.name;
                FluxionOptionsPanel.setColors(p.colors);
            }),
            button('Delete', async function () {
                if (!confirm('Delete the palette "' + p.name + '"?')) return;
                try { await send('/palettes/' + p.id, 'DELETE'); await load(); message('Palette deleted.'); }
                catch (e) { message(e.message); }
            }));
        return row;
    }

    async function load() {
        const data = await send('/palettes', 'GET');
        $('palList').replaceChildren(...data.palettes.map(item));
    }

    $('palAdd').addEventListener('click', () => { if (colors().length < MAX) draw(colors().concat('#888888')); });
    $('palRemove').addEventListener('click', () => { if (colors().length > 1) draw(colors().slice(0, -1)); });
    $('palApply').addEventListener('click', () => FluxionOptionsPanel.setColors(colors()));
    $('palClear').addEventListener('click', () => FluxionOptionsPanel.setColors([]));
    $('palSave').addEventListener('click', async function () {
        try {
            await send('/palettes', 'POST', { name: $('palName').value, colors: colors() });
            await load();
            message('Palette saved.');
        } catch (e) { message(e.message); }
    });

    const schemes = (window.FluxionChart && window.FluxionChart.colorSchemes) || {};
    draw(schemes.default || ['#1f9d6e']);
    load().catch(e => message(e.message));
})();
