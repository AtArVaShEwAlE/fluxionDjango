// Group report page (Phase 29E): draws every chart, per-chart PNG, whole-report PDF, copy group link.
(function () {
    const dataEl = document.getElementById('report-data');
    if (!dataEl) return;
    const report = JSON.parse(dataEl.textContent);
    const instances = [];

    async function renderOne(chart, index) {
        const canvas = document.getElementById('reportChart' + index);
        if (!canvas) return;
        let result;
        try {
            const response = await fetch(chart.data_url);
            result = await response.json();
            if (!response.ok || !result.success) throw new Error('Server error (' + response.status + ')');
        } catch (error) {
            console.error('Error loading chart data:', error);
            const msg = document.createElement('p');
            msg.textContent = 'Could not load this chart.';
            msg.className = 'gi-note';
            canvas.parentElement.replaceChildren(msg);
            return;
        }
        instances[index] = new Chart(canvas.getContext('2d'), FluxionChart.buildConfig(
            result, chart.chart_type, chart.config.color_scheme,
            { maintainAspectRatio: false, options: chart.config.chart_options, chartTitle: chart.title }));
    }

    // Copy of the canvas on a white (or transparent) background.
    function snapshot(canvas) {
        const white = document.getElementById('exportWhiteBg');
        const out = document.createElement('canvas');
        out.width = canvas.width;
        out.height = canvas.height;
        const ctx = out.getContext('2d');
        if (!white || white.checked) {
            ctx.fillStyle = '#ffffff';
            ctx.fillRect(0, 0, out.width, out.height);
        }
        ctx.drawImage(canvas, 0, 0);
        return out;
    }

    function savePng(index, title) {
        const canvas = document.getElementById('reportChart' + index);
        if (!canvas || !instances[index]) return;
        const link = document.createElement('a');
        link.download = (title || 'chart') + '.png';
        link.href = snapshot(canvas).toDataURL('image/png');
        link.click();
    }

    function buildPdf() {
        const { jsPDF } = window.jspdf;
        let pdf = null;
        (report.charts || []).forEach(function (chart, index) {
            const canvas = document.getElementById('reportChart' + index);
            if (!canvas || !instances[index]) return;
            const snap = snapshot(canvas);
            const opts = { orientation: 'landscape', unit: 'px', format: [snap.width, snap.height] };
            if (!pdf) pdf = new jsPDF(opts); else pdf.addPage([snap.width, snap.height], 'landscape');
            pdf.addImage(snap.toDataURL('image/png'), 'PNG', 0, 0, snap.width, snap.height);
        });
        if (!pdf) { alert('No charts to download yet.'); return; }
        pdf.save((report.title || 'report') + '.pdf');
    }

    function savePdf() {
        if (window.jspdf) { buildPdf(); return; }
        const script = document.createElement('script');
        script.src = 'https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js';
        script.onload = buildPdf;
        script.onerror = function () { alert('Could not load the PDF tool. Check your connection.'); };
        document.head.appendChild(script);
    }

    document.addEventListener('click', function (e) {
        const png = e.target.closest('[data-png]');
        if (png) { savePng(Number(png.getAttribute('data-png')), png.getAttribute('data-title')); return; }
        if (e.target.closest('#giPdfBtn')) { savePdf(); return; }
        const link = e.target.closest('#giLinkBtn');
        if (link) {
            const label = link.textContent;
            navigator.clipboard.writeText(link.getAttribute('data-url')).then(function () {
                link.textContent = 'Copied';
                setTimeout(function () { link.textContent = label; }, 1500);
            }).catch(function () { alert('Copy failed. Copy the address from the browser bar.'); });
        }
    });

    document.addEventListener('DOMContentLoaded', function () {
        (report.charts || []).forEach(function (chart, index) { renderOne(chart, index); });
    });
})();
