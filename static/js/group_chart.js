// Read-only chart page for a chart shared to a group (Phase 29B).
(function () {
    const meta = document.querySelector('meta[name="csrf-token"]');
    const csrf = meta ? meta.content : '';
    const el = document.getElementById('grChartData');
    if (!el) return;
    const info = JSON.parse(el.textContent);

    async function draw() {
        const canvas = document.getElementById('grChart');
        let result;
        try {
            const response = await fetch(info.data_url);
            result = await response.json();
            if (!response.ok || !result.success) throw new Error(result.error || 'Server error (' + response.status + ')');
        } catch (error) {
            const msg = document.createElement('p');
            msg.textContent = 'Could not load this chart: ' + error.message;
            msg.style.textAlign = 'center';
            canvas.parentElement.replaceChildren(msg);
            return;
        }
        const cfg = info.config || {};
        new Chart(canvas.getContext('2d'), FluxionChart.buildConfig(result, info.chart_type, cfg.color_scheme, {
            maintainAspectRatio: false, options: cfg.chart_options, chartTitle: info.title
        }));
    }

    const copyBtn = document.getElementById('grCopyBtn');
    if (copyBtn) {
        copyBtn.addEventListener('click', async function () {
            if (!confirm('Make your own copy of this chart and its data file?')) return;
            copyBtn.disabled = true;
            try {
                const response = await fetch(info.copy_url, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf }, body: '{}' });
                const data = await response.json().catch(function () { return {}; });
                if (!response.ok || !data.success) throw new Error(data.error || 'Server error (' + response.status + ')');
                window.location.href = data.url;
            } catch (error) {
                alert(error.message);
                copyBtn.disabled = false;
            }
        });
    }

    document.addEventListener('DOMContentLoaded', draw);
})();