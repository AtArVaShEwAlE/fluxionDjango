// Small live previews for list cards (Reports now, Boards next). Draws a real chart, but calm and tiny:
// no legend, title, axes, tooltips or hover. Loads only when a card is near the screen, 3 jobs at a time.
window.FluxionPreview = (function () {
    const PARALLEL = 3;
    const tasks = [];
    let active = 0;

    function quietConfig(cfg) {
        const o = cfg.options = cfg.options || {};
        o.animation = false;
        o.events = [];
        o.layout = { padding: 2 };
        o.plugins = o.plugins || {};
        ['legend', 'title', 'subtitle', 'tooltip'].forEach(function (k) {
            o.plugins[k] = Object.assign({}, o.plugins[k], { display: false });
        });
        o.plugins.tooltip.enabled = false;
        Object.keys(o.scales || {}).forEach(function (k) { o.scales[k].display = false; });
        return cfg;
    }

    function pump() {
        while (active < PARALLEL && tasks.length) {
            const item = tasks.shift();
            active++;
            Promise.resolve().then(item.task).catch(function () {}).then(function () {
                active--;
                item.done();
                pump();
            });
        }
    }

    // run an async task later, PARALLEL at a time; resolves when the task has finished
    function enqueue(task) {
        return new Promise(function (done) {
            tasks.push({ task: task, done: done });
            pump();
        });
    }

    // fetch the chart's data and draw it into the canvas. chart = { id, chart_type, config }
    async function draw(canvas, chart) {
        const response = await fetch('/chart-data/' + chart.id);
        const result = await response.json();
        if (!response.ok || !result.success) throw new Error(result.error || 'no data');
        const config = chart.config || {};
        const options = Object.assign({}, config.chart_options || {}, { animate: false, show_title: false });
        const cfg = quietConfig(window.FluxionChart.buildConfig(
            result, chart.chart_type, config.color_scheme,
            { maintainAspectRatio: false, options: options, chartTitle: '' }
        ));
        return new window.Chart(canvas.getContext('2d'), cfg);
    }

    // call fn once, when el is near the screen
    function whenVisible(el, fn) {
        if (!('IntersectionObserver' in window)) { fn(); return; }
        const observer = new IntersectionObserver(function (entries) {
            if (!entries.some(function (e) { return e.isIntersecting; })) return;
            observer.disconnect();
            fn();
        }, { rootMargin: '250px' });
        observer.observe(el);
    }

    return { quietConfig: quietConfig, enqueue: enqueue, draw: draw, whenVisible: whenVisible };
})();