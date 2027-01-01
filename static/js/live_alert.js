// Live charts: ask the server for an email when a new point crosses a limit
(function () {
    const on = document.getElementById('alertOn');
    if (!on) return;
    const status = document.getElementById('alertStatus');
    let waitUntil = 0;
    window.fluxionLiveAlert = async function (point) {
        if (!on.checked || Date.now() < waitUntil) return;
        const hit = ['above', 'below'].map(rule => {
            const text = document.getElementById(rule === 'above' ? 'alertAbove' : 'alertBelow').value;
            const limit = Number(text);
            return text !== '' && (rule === 'above' ? point.value > limit : point.value < limit) ? { rule, limit } : null;
        }).find(Boolean);
        if (!hit) return;
        waitUntil = Date.now() + 10 * 60 * 1000;
        const result = await fetch('/live-alert', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ value: point.value, rule: hit.rule, limit: hit.limit })
        }).then(r => r.json()).catch(() => ({ error: 'Could not send the email.' }));
        status.textContent = result.success ? `Mail sent: ${point.value} is ${hit.rule} ${hit.limit}.` : result.error;
    };
})();
