// Smoke run of the NEW live shapes (table, box plot) with stubs, no browser. Prints JSON for tools/test_live.py.
const fs = require('fs');
const path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', 'static', 'js', 'live_charts.js'), 'utf8');

function run(type, points, max) {
    let seen = null;
    global.window = {
        FluxionChart: { buildConfig: function (result) { seen = result; return { data: { labels: [], datasets: [] }, options: { scales: {} } }; },
                        getColors: () => ['#000'], fmtCompact: String, tokens: { font: 'x' } },
        Chart: function () { this.destroy = function () {}; },
        matchMedia: null
    };
    global.document = {};
    eval(src);   // defines window.LiveCharts
    const canvas = { getContext: () => ({}) };
    const ctl = window.LiveCharts.create(canvas);
    ctl.setType(type);
    ctl.setMax(max);
    points.forEach(p => ctl.push(Object.assign({}, p)));
    return seen;
}

const vals = [10, 12, 11, 13, 12, 14, 11, 50];
const pts = vals.map((v, i) => ({ label: 'L' + (i + 1), value: v }));
const box = run('boxplot', pts, 20);
const win = run('boxplot', pts, 5);
const tab = run('table', pts, 3);
console.log(JSON.stringify({
    box: { labels: box.labels, stats: box.series.map(s => s.values[0]), outliers: box.meta.outliers },
    window5: { labels: win.labels, stats: win.series.map(s => s.values[0]), outliers: win.meta.outliers },
    table3: { labels: tab.labels, cols: tab.series.map(s => s.name), label: tab.series[0].values, value: tab.series[1].values }
}));