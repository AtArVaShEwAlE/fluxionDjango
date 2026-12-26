// Chart thumbnails: a small drawn picture for every chart type, so a card shows WHICH chart it is.
// Pure SVG: no data and no server requests. Also builds the report mosaic and the board layout picture.
window.FluxionThumbs = (function () {
    // one soft colour set per chart group. All groups use the brand green; tables stay slate.
    const SETS = {
        compare:  { a: '#1F9D6E', b: '#6FC1A3', c: '#BFE5D5', bg: '#EAF7F1' },
        trend:    { a: '#1F9D6E', b: '#6FC1A3', c: '#BFE5D5', bg: '#EAF7F1' },
        parts:    { a: '#1F9D6E', b: '#6FC1A3', c: '#BFE5D5', bg: '#EAF7F1' },
        spread:   { a: '#1F9D6E', b: '#6FC1A3', c: '#BFE5D5', bg: '#EAF7F1' },
        relation: { a: '#1F9D6E', b: '#6FC1A3', c: '#BFE5D5', bg: '#EAF7F1' },
        plan:     { a: '#1F9D6E', b: '#6FC1A3', c: '#BFE5D5', bg: '#EAF7F1' },
        tables:   { a: '#475569', b: '#94A3B8', c: '#E2E8F0', bg: '#F4F6F9' },
        flow:     { a: '#1F9D6E', b: '#6FC1A3', c: '#BFE5D5', bg: '#EAF7F1' }
    };
    const GROUP = {
        bar: 'compare', hbar: 'compare', stacked: 'compare', combo: 'compare', radar: 'compare', bullet: 'compare',
        line: 'trend', area: 'trend', stacked_area: 'trend', dual_line: 'trend', sparkline: 'trend',
        pie: 'parts', doughnut: 'parts', funnel: 'parts', waterfall: 'parts', pareto: 'parts',
        histogram: 'spread', density: 'spread', boxplot: 'spread',
        scatter: 'relation', bubble: 'relation', influencers: 'relation',
        gantt: 'plan', gauge: 'plan',
        table: 'tables', pivot: 'tables', heatmap: 'tables',
        sankey: 'flow', sunburst: 'flow', marimekko: 'flow'
    };
    const INK = '#334155';
    const BASE = 84;

    // ---------- tiny drawing helpers (all return SVG text) ----------
    const n = v => Math.round(v * 10) / 10;
    function rect(x, y, w, h, fill, rx, extra) {
        return '<rect x="' + n(x) + '" y="' + n(y) + '" width="' + n(w) + '" height="' + n(h) + '" rx="' + (rx || 0) + '" fill="' + fill + '"' + (extra || '') + '/>';
    }
    function line(x1, y1, x2, y2, stroke, w, extra) {
        return '<line x1="' + n(x1) + '" y1="' + n(y1) + '" x2="' + n(x2) + '" y2="' + n(y2) + '" stroke="' + stroke + '" stroke-width="' + (w || 1) + '" stroke-linecap="round"' + (extra || '') + '/>';
    }
    function circle(cx, cy, r, fill, extra) {
        return '<circle cx="' + n(cx) + '" cy="' + n(cy) + '" r="' + n(r) + '" fill="' + fill + '"' + (extra || '') + '/>';
    }
    function path(d, fill, stroke, w, extra) {
        return '<path d="' + d + '" fill="' + (fill || 'none') + '"' +
            (stroke ? ' stroke="' + stroke + '" stroke-width="' + (w || 2) + '" stroke-linecap="round" stroke-linejoin="round"' : '') + (extra || '') + '/>';
    }
    function poly(points, fill, stroke, w, extra) {
        return '<polygon points="' + points.map(p => n(p[0]) + ',' + n(p[1])).join(' ') + '" fill="' + fill + '"' +
            (stroke ? ' stroke="' + stroke + '" stroke-width="' + (w || 1) + '" stroke-linejoin="round"' : '') + (extra || '') + '/>';
    }
    // 0 degrees = top, clockwise
    function pt(cx, cy, r, deg) {
        const a = (deg - 90) * Math.PI / 180;
        return [cx + r * Math.cos(a), cy + r * Math.sin(a)];
    }
    function xy(p) { return n(p[0]) + ' ' + n(p[1]); }
    function wedge(cx, cy, r0, r1, d0, d1, fill) {
        const big = d1 - d0 > 180 ? 1 : 0;
        const p1 = pt(cx, cy, r1, d0), p2 = pt(cx, cy, r1, d1);
        let d;
        if (r0 <= 0) {
            d = 'M' + cx + ' ' + cy + ' L' + xy(p1) + ' A' + r1 + ' ' + r1 + ' 0 ' + big + ' 1 ' + xy(p2) + ' Z';
        } else {
            const p3 = pt(cx, cy, r0, d1), p4 = pt(cx, cy, r0, d0);
            d = 'M' + xy(p1) + ' A' + r1 + ' ' + r1 + ' 0 ' + big + ' 1 ' + xy(p2) + ' L' + xy(p3) + ' A' + r0 + ' ' + r0 + ' 0 ' + big + ' 0 ' + xy(p4) + ' Z';
        }
        return path(d, fill, '#FFFFFF', 1.4);
    }
    // smooth curve through points (Catmull-Rom as cubic Beziers); lead = 'M' or 'L'
    function curve(pts, lead) {
        let d = (lead || 'M') + xy(pts[0]);
        for (let i = 0; i < pts.length - 1; i++) {
            const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
            const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
            const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
            d += ' C' + xy(c1) + ' ' + xy(c2) + ' ' + xy(p2);
        }
        return d;
    }
    function grid(s) {
        return line(20, 30, 142, 30, s.c, 1) + line(20, 48, 142, 48, s.c, 1) + line(20, 66, 142, 66, s.c, 1) + line(20, BASE, 142, BASE, s.b, 1.4);
    }
    function xs(count, from, to) {
        const out = [];
        for (let i = 0; i < count; i++) out.push(from + (to - from) * i / (count - 1));
        return out;
    }
    function series(ys, from, to) {
        const x = xs(ys.length, from, to);
        return ys.map((y, i) => [x[i], y]);
    }
    function dots(pts, s, r) {
        return pts.map(p => circle(p[0], p[1], r || 3.2, '#FFFFFF', ' stroke="' + s + '" stroke-width="2"')).join('');
    }
    function band(x1, y1a, y1b, x2, y2a, y2b, fill, extra) {
        const xm = (x1 + x2) / 2;
        return path('M' + x1 + ' ' + y1a + ' C' + xm + ' ' + y1a + ' ' + xm + ' ' + y2a + ' ' + x2 + ' ' + y2a + ' L' + x2 + ' ' + y2b + ' C' + xm + ' ' + y2b + ' ' + xm + ' ' + y1b + ' ' + x1 + ' ' + y1b + ' Z', fill, null, 0, extra);
    }

    // ---------- one drawing per chart type ----------
    const DRAW = {
        bar: s => grid(s) + [30, 46, 36, 58, 42].map((h, i) => rect(28 + i * 22, BASE - h, 15, h, i === 3 ? s.a : s.b, 3)).join(''),

        hbar: s => line(24, 14, 24, BASE, s.b, 1.4) + [96, 74, 58, 38].map((w, i) => rect(26, 18 + i * 16, w, 11, i === 0 ? s.a : s.b, 3)).join(''),

        stacked: s => {
            let out = grid(s);
            [[20, 14, 10], [28, 16, 8], [16, 20, 14], [24, 12, 16]].forEach(function (col, i) {
                let y = BASE;
                col.forEach(function (h, j) {
                    y -= h;
                    out += rect(30 + i * 28, y, 20, h, [s.a, s.b, s.c][j], 2, ' stroke="#FFFFFF" stroke-width="1"');
                });
            });
            return out;
        },

        combo: s => {
            const pts = [[39, 52], [67, 38], [95, 44], [123, 26]];
            return grid(s) + [26, 40, 32, 50].map((h, i) => rect(30 + i * 28, BASE - h, 18, h, s.c, 3)).join('') +
                path(curve(pts), null, s.a, 3) + dots(pts, s.a);
        },

        radar: s => {
            const cx = 80, cy = 52, R = 34;
            const ring = f => Array.from({ length: 5 }, (_, i) => pt(cx, cy, R * f, i * 72));
            const data = [0.95, 0.6, 0.82, 0.5, 0.72].map((f, i) => pt(cx, cy, R * f, i * 72));
            let out = poly(ring(1), 'none', s.b, 1.2) + poly(ring(0.66), 'none', s.c, 1) + poly(ring(0.33), 'none', s.c, 1);
            ring(1).forEach(p => { out += line(cx, cy, p[0], p[1], s.c, 1); });
            return out + poly(data, s.a, s.a, 2, ' fill-opacity="0.28"') + data.map(p => circle(p[0], p[1], 2.8, s.a)).join('');
        },

        bullet: s => {
            let out = '';
            [22, 46, 70].forEach(function (y, i) {
                out += rect(26, y - 8, 112, 16, s.c, 3) + rect(26, y - 8, 70, 16, s.b, 3, ' fill-opacity="0.45"');
                out += rect(26, y - 2.5, [88, 62, 100][i], 5, s.a, 2.5);
                const tx = [104, 86, 94][i];
                out += line(tx, y - 9, tx, y + 9, INK, 2.2);
            });
            return out;
        },

        line: s => {
            const pts = series([64, 50, 56, 34, 42, 22], 24, 138);
            return grid(s) + path(curve(pts), null, s.a, 3) + dots(pts, s.a);
        },

        area: s => {
            const pts = series([64, 50, 56, 34, 42, 22], 24, 138);
            return grid(s) + path(curve(pts) + ' L138 ' + BASE + ' L24 ' + BASE + ' Z', s.b, null, 0, ' fill-opacity="0.5"') + path(curve(pts), null, s.a, 3);
        },

        stacked_area: s => {
            const x = xs(6, 22, 142);
            const y1 = [70, 64, 68, 58, 62, 56], y2 = [54, 46, 52, 40, 44, 36], y3 = [34, 28, 34, 22, 26, 20];
            const P = ys => ys.map((y, i) => [x[i], y]);
            const layer = (top, bottom, fill) => path(curve(P(top)) + ' ' + curve(P(bottom).reverse(), 'L') + ' Z', fill);
            return grid(s) + path(curve(P(y1)) + ' L142 ' + BASE + ' L22 ' + BASE + ' Z', s.a) + layer(y2, y1, s.b) + layer(y3, y2, s.c);
        },

        dual_line: s => {
            const a = series([62, 48, 54, 36, 40, 24], 26, 134), b = series([40, 52, 34, 46, 30, 38], 26, 134);
            return grid(s) + line(20, 20, 20, BASE, s.a, 1.6) + line(142, 20, 142, BASE, s.b, 1.6) +
                [30, 48, 66].map(y => line(20, y, 24, y, s.a, 1.4) + line(138, y, 142, y, s.b, 1.4)).join('') +
                path(curve(a), null, s.a, 3) + path(curve(b), null, s.b, 3, ' stroke-dasharray="1 0"') + dots(a, s.a, 2.8) + dots(b, s.b, 2.8);
        },

        sparkline: s => {
            const pts = series([62, 54, 60, 46, 52, 38, 42], 22, 102);
            return line(22, 70, 102, 70, s.c, 1.2) + path(curve(pts), null, s.a, 3) + circle(102, 42, 5, s.a) + circle(102, 42, 9, s.a, ' fill-opacity="0.2"') +
                rect(112, 30, 32, 16, s.c, 8) + rect(118, 36, 20, 4, s.a, 2) + rect(112, 52, 24, 4, s.b, 2) + rect(112, 60, 16, 4, s.c, 2);
        },

        pie: s => {
            const cx = 80, cy = 50, r = 34;
            return wedge(cx, cy, 0, r, 0, 144, s.a) + wedge(cx, cy, 0, r, 144, 234, s.b) + wedge(cx, cy, 0, r, 234, 300, s.c) + wedge(cx, cy, 0, r, 300, 360, s.a).replace('fill="' + s.a + '"', 'fill="' + s.a + '" fill-opacity="0.45"');
        },

        doughnut: s => {
            const cx = 80, cy = 50;
            return wedge(cx, cy, 19, 34, 0, 144, s.a) + wedge(cx, cy, 19, 34, 144, 234, s.b) + wedge(cx, cy, 19, 34, 234, 300, s.c) +
                wedge(cx, cy, 19, 34, 300, 360, s.a).replace('fill="' + s.a + '"', 'fill="' + s.a + '" fill-opacity="0.45"') +
                rect(70, 46, 20, 4, s.a, 2) + rect(73, 53, 14, 3, s.b, 1.5);
        },

        funnel: s => {
            const w = [112, 88, 64, 40, 28], fills = [s.a, s.b, s.b, s.c];
            let out = '';
            for (let i = 0; i < 4; i++) {
                const y = 16 + i * 18;
                out += poly([[80 - w[i] / 2, y], [80 + w[i] / 2, y], [80 + w[i + 1] / 2, y + 15], [80 - w[i + 1] / 2, y + 15]], fills[i], null, 0, i === 2 ? ' fill-opacity="0.7"' : '');
            }
            return out;
        },

        waterfall: s => grid(s) +
            line(42, 36, 48, 36, s.b, 1.2, ' stroke-dasharray="2 2"') + line(64, 22, 70, 22, s.b, 1.2, ' stroke-dasharray="2 2"') +
            line(86, 40, 92, 40, s.b, 1.2, ' stroke-dasharray="2 2"') + line(108, 26, 114, 26, s.b, 1.2, ' stroke-dasharray="2 2"') +
            rect(26, 36, 16, 48, s.a, 3) + rect(48, 22, 16, 14, s.b, 3) + rect(70, 22, 16, 18, s.c, 3, ' stroke="' + s.b + '" stroke-width="1.2"') +
            rect(92, 26, 16, 14, s.b, 3) + rect(114, 26, 16, 58, s.a, 3),

        pareto: s => {
            const pts = [[35.5, 60], [57.5, 44], [79.5, 32], [101.5, 25], [123.5, 22]];
            return grid(s) + [52, 36, 26, 16, 10].map((h, i) => rect(28 + i * 22, BASE - h, 15, h, i === 0 ? s.a : s.b, 3)).join('') +
                line(22, 34, 142, 34, s.a, 1.2, ' stroke-dasharray="3 3" stroke-opacity="0.6"') + path(curve(pts), null, s.a, 2.6) + dots(pts, s.a, 2.8);
        },

        histogram: s => grid(s) + [8, 20, 34, 50, 44, 30, 16, 8].map((h, i) => rect(24 + i * 14.5, BASE - h, 14, h, i === 3 || i === 4 ? s.a : s.b, 1.5, ' stroke="#FFFFFF" stroke-width="0.8"')).join(''),

        density: s => line(18, BASE, 146, BASE, s.b, 1.4) +
            path('M18 84 C40 84 46 28 70 28 C94 28 100 84 122 84 Z', s.a, s.a, 2, ' fill-opacity="0.3"') +
            path('M44 84 C66 84 78 46 100 46 C122 46 128 84 146 84 Z', s.b, s.b, 2, ' fill-opacity="0.35"'),

        boxplot: s => {
            const boxes = [[38, 66, 58, 48, 40, 28], [80, 74, 64, 54, 42, 24], [122, 70, 62, 56, 48, 36]];
            let out = line(18, BASE, 142, BASE, s.b, 1.4);
            boxes.forEach(function (b) {
                const x = b[0];
                out += line(x, b[5], x, b[1], s.a, 1.6) + line(x - 6, b[5], x + 6, b[5], s.a, 1.6) + line(x - 6, b[1], x + 6, b[1], s.a, 1.6) +
                    rect(x - 12, b[4], 24, b[2] - b[4], s.c, 3, ' stroke="' + s.a + '" stroke-width="1.6"') + line(x - 12, b[3], x + 12, b[3], s.a, 2.8);
            });
            return out + circle(80, 12, 2.6, 'none', ' stroke="' + s.a + '" stroke-width="1.6"') + circle(122, 78, 2.6, 'none', ' stroke="' + s.a + '" stroke-width="1.6"');
        },

        scatter: s => {
            const pts = [[30, 70], [38, 62], [46, 66], [54, 52], [60, 58], [70, 46], [78, 50], [86, 38], [94, 44], [104, 30], [112, 36], [122, 24], [132, 28], [48, 44], [100, 56]];
            return grid(s) + line(26, 72, 136, 22, s.a, 1.5, ' stroke-dasharray="4 3" stroke-opacity="0.7"') +
                pts.map((p, i) => circle(p[0], p[1], 3.3, i % 3 === 0 ? s.a : s.b, ' fill-opacity="0.9"')).join('');
        },

        bubble: s => grid(s) +
            circle(44, 60, 16, s.b, ' fill-opacity="0.6"') + circle(76, 42, 10, s.a, ' fill-opacity="0.75"') + circle(106, 58, 20, s.c, ' fill-opacity="0.9" stroke="' + s.b + '" stroke-width="1.2"') +
            circle(120, 30, 8, s.a, ' fill-opacity="0.75"') + circle(62, 72, 7, s.b, ' fill-opacity="0.85"') + circle(92, 26, 6, s.c, ' stroke="' + s.b + '" stroke-width="1"'),

        influencers: s => {
            let out = line(80, 12, 80, 88, s.b, 1.4);
            [[22, 52], [38, 34], [54, -42], [70, -20]].forEach(function (r) {
                const w = Math.abs(r[1]);
                out += r[1] > 0 ? rect(80, r[0] - 6, w, 12, s.a, 3) : rect(80 - w, r[0] - 6, w, 12, s.b, 3);
                out += rect(r[1] > 0 ? 24 : 112, r[0] - 2, 18, 4, s.c, 2);
            });
            return out;
        },

        gantt: s => {
            let out = [46, 70, 94, 118].map(x => line(x, 14, x, BASE, s.c, 1)).join('') + line(20, BASE, 142, BASE, s.b, 1.4);
            [[30, 42, s.a], [48, 52, s.b], [72, 38, s.a], [94, 40, s.b]].forEach(function (b, i) {
                out += rect(b[0], 18 + i * 16, b[1], 10, b[2], 5);
            });
            return out + line(88, 12, 88, BASE, INK, 1.4, ' stroke-dasharray="3 3"');
        },

        gauge: s => {
            const cx = 80, cy = 70, r = 40, end = 270 + 0.7 * 180;
            const tip = pt(cx, cy, r - 14, end);
            return path('M' + xy(pt(cx, cy, r, 270)) + ' A' + r + ' ' + r + ' 0 0 1 ' + xy(pt(cx, cy, r, 90)), null, s.c, 12) +
                path('M' + xy(pt(cx, cy, r, 270)) + ' A' + r + ' ' + r + ' 0 0 1 ' + xy(pt(cx, cy, r, end)), null, s.a, 12) +
                line(cx, cy, tip[0], tip[1], INK, 3) + circle(cx, cy, 5.5, INK) + rect(66, 80, 28, 7, s.c, 3.5);
        },

        table: s => {
            let out = rect(22, 18, 116, 14, s.a, 3);
            [30, 72, 112].forEach((x, i) => { out += rect(x, 23, [22, 18, 16][i], 4, '#FFFFFF', 2, ' fill-opacity="0.9"'); });
            for (let r = 0; r < 4; r++) {
                const y = 34 + r * 13.5;
                if (r % 2 === 0) out += rect(22, y, 116, 12.5, s.c, 0, ' fill-opacity="0.55"');
                [30, 72, 112].forEach((x, i) => { out += rect(x, y + 4, [22, 18, 14][(i + r) % 3], 4, s.b, 2); });
            }
            return out + rect(22, 18, 116, 70, 'none', 3, ' stroke="' + s.b + '" stroke-width="1.2"');
        },

        pivot: s => {
            const X = [22, 52, 80, 108, 138], Y = [18, 32, 46, 60, 74];
            let out = rect(22, 18, 116, 14, s.a, 3) + rect(22, 32, 30, 28, s.c, 0) + rect(108, 32, 30, 28, s.b, 0, ' fill-opacity="0.45"') + rect(22, 60, 116, 14, s.b, 0);
            for (let c = 1; c < 4; c++) out += line(X[c], 18, X[c], 74, '#FFFFFF', 1.4);
            for (let r = 1; r < 4; r++) out += line(22, Y[r], 138, Y[r], '#FFFFFF', 1.4);
            for (let r = 0; r < 4; r++) for (let c = 0; c < 4; c++) {
                const light = r === 0 || r === 3;
                out += rect(X[c] + 6, Y[r] + 5, c === 0 ? 16 : 14, 4, light ? '#FFFFFF' : s.b, 2, light ? ' fill-opacity="0.85"' : '');
            }
            return out + rect(22, 18, 116, 56, 'none', 3, ' stroke="' + s.b + '" stroke-width="1.2"');
        },

        heatmap: s =>
            rect(20, 16, 62, 70, s.a, 4) + rect(84, 16, 56, 38, s.b, 4) + rect(84, 56, 34, 30, s.c, 4) +
            rect(120, 56, 20, 14, s.a, 4, ' fill-opacity="0.55"') + rect(120, 72, 20, 14, s.b, 4, ' fill-opacity="0.8"') +
            rect(28, 24, 24, 5, '#FFFFFF', 2.5, ' fill-opacity="0.8"') + rect(92, 24, 20, 5, '#FFFFFF', 2.5, ' fill-opacity="0.8"'),

        sankey: s => {
            const f = ' fill-opacity="0.6"';
            return band(34, 18, 30, 126, 18, 30, s.b, f) + band(34, 30, 48, 126, 46, 64, s.a, ' fill-opacity="0.5"') +
                band(34, 54, 64, 126, 30, 40, s.c, ' fill-opacity="0.95"') + band(34, 64, 70, 126, 72, 78, s.b, f) + band(34, 74, 82, 126, 78, 86, s.c, ' fill-opacity="0.95"') +
                rect(26, 18, 8, 30, s.a, 2) + rect(26, 54, 8, 16, s.a, 2) + rect(26, 74, 8, 8, s.a, 2) +
                rect(126, 18, 8, 22, s.a, 2) + rect(126, 46, 8, 18, s.a, 2) + rect(126, 72, 8, 14, s.a, 2);
        },

        sunburst: s => {
            const cx = 80, cy = 50;
            let out = '';
            [[0, 130, s.a], [130, 230, s.b], [230, 360, s.c]].forEach(r => { out += wedge(cx, cy, 13, 27, r[0], r[1], r[2]); });
            [[0, 70, s.b], [70, 130, s.c], [130, 190, s.a], [190, 230, s.c], [230, 300, s.b], [300, 360, s.a]].forEach(r => { out += wedge(cx, cy, 29, 42, r[0], r[1], r[2]).replace('stroke-width="1.4"', 'stroke-width="1.4" fill-opacity="0.8"'); });
            return out + circle(cx, cy, 9, '#FFFFFF');
        },

        marimekko: s => {
            const widths = [38, 26, 30, 20], shares = [[0.5, 0.3, 0.2], [0.3, 0.45, 0.25], [0.6, 0.25, 0.15], [0.25, 0.35, 0.4]];
            let out = '', x = 22;
            widths.forEach(function (w, i) {
                let y = BASE;
                shares[i].forEach(function (sh, j) {
                    const h = 66 * sh;
                    y -= h;
                    out += rect(x, y, w, h, [s.a, s.b, s.c][j], 0, ' stroke="#FFFFFF" stroke-width="1.5"');
                });
                x += w + 2;
            });
            return out;
        }
    };

    function setFor(type) {
        return SETS[GROUP[type] || 'compare'];
    }

    function svg(type) {
        const s = setFor(type);
        const draw = DRAW[type] || DRAW.bar;
        return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 100" preserveAspectRatio="xMidYMid meet" aria-hidden="true" focusable="false">' +
            '<rect width="160" height="100" fill="' + s.bg + '"/>' + draw(s) + '</svg>';
    }

    // ---------- fill helpers used by the pages ----------
    // My Charts: the whole preview area is one thumbnail
    function fillCard(el, type) {
        if (!el || !type) return;
        const wrap = document.createElement('span');
        wrap.className = 'thumb-art';
        wrap.innerHTML = svg(type);
        el.style.background = setFor(type).bg;
        el.appendChild(wrap);
        el.classList.add('has-art');
    }

    // A real picture saved with the chart (css/chart_thumbs.css). Laid over the drawn one only after it has loaded,
    // so a missing or broken picture never leaves a hole.
    function addReal(el, src) {
        if (!el || !src) return;
        const img = new Image();
        img.className = 'thumb-real';
        img.alt = '';
        img.decoding = 'async';
        img.onload = function () {
            el.appendChild(img);
            el.classList.add('has-real');
        };
        img.src = src;
    }

    function tile(type, span, real) {
        const el = document.createElement('span');
        el.className = 'report-tile';
        el.style.background = setFor(type).bg;
        if (span) el.style.gridColumn = 'span ' + span;
        el.innerHTML = '<span class="thumb-art">' + svg(type) + '</span>';
        if (real) addReal(el, real);
        return el;
    }

    // Reports: up to 4 chart thumbnails (1 big, 2 side by side, 3 with a wide third, 4 as a 2x2)
    function mosaic(grid, items, moreEl) {
        const shown = items.slice(0, 4);
        grid.className = 'report-thumb-grid is-' + shown.length;
        shown.forEach(it => grid.appendChild(tile(it.type, 0, it.thumb)));
        showMore(moreEl, items.length - shown.length);
    }

    // Boards: the real layout on the 12-column board grid (S = 4, M = 6, L = 12 columns), 2 rows at most
    function board(grid, items, moreEl) {
        const shown = [];
        let rows = 1, used = 0;
        for (let i = 0; i < items.length; i++) {
            const span = items[i].size === 's' ? 4 : items[i].size === 'l' ? 12 : 6;
            if (used + span > 12) { rows++; used = 0; }
            if (rows > 2) break;
            used += span;
            shown.push({ type: items[i].type, span: span, thumb: items[i].thumb });
        }
        grid.className = 'report-thumb-grid is-board';
        shown.forEach(it => grid.appendChild(tile(it.type, it.span, it.thumb)));
        showMore(moreEl, items.length - shown.length);
    }

    function showMore(el, count) {
        if (!el) return;
        el.textContent = count > 0 ? '+' + count : '';
        el.hidden = count <= 0;
    }

    // call fn once, when el is near the screen
    function whenVisible(el, fn) {
        if (!('IntersectionObserver' in window)) { fn(); return; }
        const observer = new IntersectionObserver(function (entries) {
            if (!entries.some(e => e.isIntersecting)) return;
            observer.disconnect();
            fn();
        }, { rootMargin: '250px' });
        observer.observe(el);
    }

    return { svg: svg, fillCard: fillCard, addReal: addReal, mosaic: mosaic, board: board, whenVisible: whenVisible, types: Object.keys(DRAW) };
})();