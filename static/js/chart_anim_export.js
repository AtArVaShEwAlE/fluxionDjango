// Animated export (Phase 28C). Replays a chart's entrance animation off-screen and saves it
// as a looping GIF (own encoder, no library) or a WebM/MP4 video (MediaRecorder).
// Caller gives a source: { width, height, name, make() }. make() returns a fresh Chart.js config
// (FluxionChart.buildConfig) with the "Animation off" option removed, so the replay always moves.
window.FluxionAnim = (function () {
    const GIF_MAX_W = 800;
    const GIF_MAX_H = 600;
    const ANIM_MS = 2600;        // how long the replay is sampled (longest entrance is about 1.6 s)
    const FRAME_MS = 60;         // GIF sampling step (about 16 fps)
    const HOLD_CS = 150;         // last GIF frame stays 1.5 s before the loop restarts
    const VIDEO_MS = 3400;       // 2.2 s motion + hold
    const MIMES = ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm', 'video/mp4'];
    let busy = false;

    // ---------- GIF encoder ----------
    // Global palette: 255 colours by median cut over 5-bit colour bins (bin averages keep pure white exact).
    // Index 255 is "transparent": frames after the first only store pixels that changed.
    function buildPalette(frames) {
        const cnt = new Uint32Array(32768);
        const sr = new Uint32Array(32768);
        const sg = new Uint32Array(32768);
        const sb = new Uint32Array(32768);
        const stepF = frames.length > 12 ? 2 : 1;
        for (let f = 0; f < frames.length; f += stepF) {
            const d = frames[f];
            for (let p = 0; p < d.length; p += 12) {
                const k = ((d[p] >> 3) << 10) | ((d[p + 1] >> 3) << 5) | (d[p + 2] >> 3);
                cnt[k]++; sr[k] += d[p]; sg[k] += d[p + 1]; sb[k] += d[p + 2];
            }
        }
        let items = [];
        for (let k = 0; k < 32768; k++) {
            if (cnt[k]) items.push({ n: cnt[k], r: sr[k] / cnt[k], g: sg[k] / cnt[k], b: sb[k] / cnt[k] });
        }
        function range(box) {
            let rl = 255, rh = 0, gl = 255, gh = 0, bl = 255, bh = 0;
            box.forEach(function (c) {
                if (c.r < rl) rl = c.r; if (c.r > rh) rh = c.r;
                if (c.g < gl) gl = c.g; if (c.g > gh) gh = c.g;
                if (c.b < bl) bl = c.b; if (c.b > bh) bh = c.b;
            });
            const rr = rh - rl, gr = gh - gl, br = bh - bl;
            if (rr >= gr && rr >= br) return { ch: 'r', span: rr };
            return gr >= br ? { ch: 'g', span: gr } : { ch: 'b', span: br };
        }
        let boxes = [items];
        while (boxes.length < 255) {
            let best = -1, bestScore = 0, bestCh = 'r';
            boxes.forEach(function (box, i) {
                if (box.length < 2) return;
                const rg = range(box);
                let total = 0;
                box.forEach(function (c) { total += c.n; });
                const score = rg.span * Math.sqrt(total);
                if (score > bestScore) { bestScore = score; best = i; bestCh = rg.ch; }
            });
            if (best < 0) break;
            const box = boxes[best].slice().sort(function (a, b) { return a[bestCh] - b[bestCh]; });
            let total = 0;
            box.forEach(function (c) { total += c.n; });
            let acc = 0, cut = 1;
            for (let i = 0; i < box.length - 1; i++) {
                acc += box[i].n;
                cut = i + 1;
                if (acc >= total / 2) break;
            }
            boxes.splice(best, 1, box.slice(0, cut), box.slice(cut));
        }
        const pal = new Uint8Array(768);
        boxes.forEach(function (box, i) {
            let n = 0, r = 0, g = 0, b = 0;
            box.forEach(function (c) { n += c.n; r += c.r * c.n; g += c.g * c.n; b += c.b * c.n; });
            pal[i * 3] = Math.round(r / n);
            pal[i * 3 + 1] = Math.round(g / n);
            pal[i * 3 + 2] = Math.round(b / n);
        });
        return { pal: pal, size: boxes.length };
    }

    function indexFrames(frames, w, h, pal, size) {
        const cache = new Int16Array(32768).fill(-1);
        const nearest = function (r, g, b) {
            let best = 0, bd = Infinity;
            for (let i = 0; i < size; i++) {
                const dr = pal[i * 3] - r, dg = pal[i * 3 + 1] - g, db = pal[i * 3 + 2] - b;
                const d = dr * dr + dg * dg + db * db;
                if (d < bd) { bd = d; best = i; }
            }
            return best;
        };
        return frames.map(function (d) {
            const out = new Uint8Array(w * h);
            for (let p = 0, q = 0; q < out.length; p += 4, q++) {
                const k = ((d[p] >> 3) << 10) | ((d[p + 1] >> 3) << 5) | (d[p + 2] >> 3);
                let v = cache[k];
                if (v < 0) { v = nearest(d[p], d[p + 1], d[p + 2]); cache[k] = v; }
                out[q] = v;
            }
            return out;
        });
    }

    function lzw(pix, out) {
        const MIN = 8, CLEAR = 256, EOI = 257;
        const bytes = [];
        let cur = 0, bits = 0, size = MIN + 1, next = EOI + 1;
        const dict = new Map();
        function emit(code) {
            cur |= code << bits;
            bits += size;
            while (bits >= 8) { bytes.push(cur & 255); cur >>>= 8; bits -= 8; }
        }
        emit(CLEAR);
        let prefix = pix[0];
        for (let i = 1; i < pix.length; i++) {
            const k = pix[i];
            const key = (prefix << 8) | k;
            const hit = dict.get(key);
            if (hit !== undefined) { prefix = hit; continue; }
            emit(prefix);
            if (next === 4096) {
                emit(CLEAR);
                next = EOI + 1;
                size = MIN + 1;
                dict.clear();
            } else {
                if (next >= (1 << size)) size++;
                dict.set(key, next++);
            }
            prefix = k;
        }
        emit(prefix);
        emit(EOI);
        if (bits > 0) bytes.push(cur & 255);
        out.push(MIN);
        for (let i = 0; i < bytes.length; i += 255) {
            const n = Math.min(255, bytes.length - i);
            out.push(n);
            for (let j = 0; j < n; j++) out.push(bytes[i + j]);
        }
        out.push(0);
    }

    // frames: array of RGBA Uint8ClampedArray (w*h*4), delays: centiseconds per frame
    function encodeGif(frames, w, h, delays) {
        const pl = buildPalette(frames);
        const idx = indexFrames(frames, w, h, pl.pal, pl.size);
        const out = [];
        const u16 = function (v) { out.push(v & 255, (v >> 8) & 255); };
        'GIF89a'.split('').forEach(function (c) { out.push(c.charCodeAt(0)); });
        u16(w); u16(h);
        out.push(0xF7, 0, 0);
        for (let i = 0; i < 768; i++) out.push(pl.pal[i] || 0);
        out.push(0x21, 0xFF, 0x0B);
        'NETSCAPE2.0'.split('').forEach(function (c) { out.push(c.charCodeAt(0)); });
        out.push(3, 1, 0, 0, 0);

        const list = [];
        let prev = null;
        idx.forEach(function (cur, f) {
            const delay = delays[f] || 6;
            if (!prev) {
                list.push({ x: 0, y: 0, w: w, h: h, data: cur, delay: delay, first: true });
                prev = cur;
                return;
            }
            let x0 = w, y0 = h, x1 = -1, y1 = -1;
            for (let y = 0; y < h; y++) {
                const row = y * w;
                for (let x = 0; x < w; x++) {
                    if (cur[row + x] !== prev[row + x]) {
                        if (x < x0) x0 = x; if (x > x1) x1 = x;
                        if (y < y0) y0 = y; if (y > y1) y1 = y;
                    }
                }
            }
            if (x1 < 0) { list[list.length - 1].delay += delay; return; }   // identical: just hold longer
            const rw = x1 - x0 + 1, rh = y1 - y0 + 1;
            const data = new Uint8Array(rw * rh);
            for (let y = 0; y < rh; y++) {
                for (let x = 0; x < rw; x++) {
                    const a = (y0 + y) * w + x0 + x;
                    data[y * rw + x] = cur[a] === prev[a] ? 255 : cur[a];
                }
            }
            list.push({ x: x0, y: y0, w: rw, h: rh, data: data, delay: delay, first: false });
            prev = cur;
        });

        list.forEach(function (fr) {
            const cs = Math.max(2, Math.min(65535, fr.delay));
            out.push(0x21, 0xF9, 4, fr.first ? 0x04 : 0x05);
            u16(cs);
            out.push(255, 0);
            out.push(0x2C);
            u16(fr.x); u16(fr.y); u16(fr.w); u16(fr.h);
            out.push(0);
            lzw(fr.data, out);
        });
        out.push(0x3B);
        return new Uint8Array(out);
    }

    // ---------- helpers ----------
    function wantBg() {
        const X = window.FluxionExtras;
        return X && X.getExportBg ? X.getExportBg() : true;
    }

    function fileBase(name) {
        const s = String(name || 'chart').replace(/[^\w\- ]+/g, '').trim().replace(/\s+/g, '_').slice(0, 60);
        return s || 'chart';
    }

    function save(blob, filename) {
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
    }

    function even(n) { return Math.max(2, Math.round(n / 2) * 2); }

    // Fresh copy of the chart in a hidden fixed-size box. It starts animating as soon as it is made.
    function mount(src, w, h, dpr) {
        const host = document.createElement('div');
        host.style.cssText = 'position:fixed;left:-10000px;top:0;overflow:hidden;pointer-events:none;width:' + w + 'px;height:' + h + 'px;';
        const canvas = document.createElement('canvas');
        host.appendChild(canvas);
        document.body.appendChild(host);
        const config = src.make();
        config.options.devicePixelRatio = dpr;
        const chart = new window.Chart(canvas.getContext('2d'), config);
        return { chart: chart, canvas: canvas, dispose: function () { chart.destroy(); host.remove(); } };
    }

    // ---------- GIF ----------
    function runGif(src, cb) {
        const scale = Math.min(1, GIF_MAX_W / src.width, GIF_MAX_H / src.height);
        const w = Math.max(120, Math.round(src.width * scale));
        const h = Math.max(80, Math.round(src.height * scale));
        const view = mount(src, w, h, 1);
        const scratch = document.createElement('canvas');
        scratch.width = w;
        scratch.height = h;
        const sc = scratch.getContext('2d', { willReadFrequently: true });
        const frames = [];
        const times = [];
        const t0 = performance.now();
        let next = FRAME_MS;

        function grab(t) {
            sc.fillStyle = '#FFFFFF';
            sc.fillRect(0, 0, w, h);
            sc.drawImage(view.canvas, 0, 0, w, h);
            frames.push(sc.getImageData(0, 0, w, h).data);
            times.push(t);
        }
        function finish() {
            cb.onStatus('Encoding GIF...');
            const delays = times.map(function (t, i) {
                return i < times.length - 1 ? Math.max(2, Math.min(30, Math.round((times[i + 1] - t) / 10))) : HOLD_CS;
            });
            view.dispose();
            setTimeout(function () {
                try {
                    const bytes = encodeGif(frames, w, h, delays);
                    save(new Blob([bytes], { type: 'image/gif' }), fileBase(src.name) + '.gif');
                    cb.onDone();
                } catch (error) {
                    cb.onError('Could not make the GIF: ' + error.message);
                }
            }, 30);
        }
        function tick() {
            const t = performance.now() - t0;
            if (t >= ANIM_MS) { grab(t); finish(); return; }
            if (t >= next) {
                grab(t);
                next = t + FRAME_MS;
                cb.onStatus('Recording ' + Math.min(99, Math.round(t / ANIM_MS * 100)) + '%');
            }
            requestAnimationFrame(tick);
        }
        grab(0);
        requestAnimationFrame(tick);
    }

    // ---------- video ----------
    function runVideo(src, cb) {
        if (!window.MediaRecorder || !HTMLCanvasElement.prototype.captureStream) {
            cb.onError('Video recording is not supported in this browser. Use GIF.');
            return;
        }
        const dpr = Math.max(1, Math.min(2, 2400 / Math.max(src.width, src.height, 1)));
        const view = mount(src, Math.round(src.width), Math.round(src.height), dpr);
        const W = even(view.canvas.width);
        const H = even(view.canvas.height);
        const comp = document.createElement('canvas');
        comp.width = W;
        comp.height = H;
        const c = comp.getContext('2d', { alpha: false });
        const white = wantBg();
        let alive = true;
        let raf = 0;
        let stream = null;
        let rec = null;
        function paint() {
            if (!alive) return;
            c.fillStyle = white ? '#FFFFFF' : '#000000';   // video has no transparency
            c.fillRect(0, 0, W, H);
            c.drawImage(view.canvas, 0, 0, W, H);
            raf = requestAnimationFrame(paint);
        }
        function cleanup() {
            alive = false;
            cancelAnimationFrame(raf);
            if (stream) stream.getTracks().forEach(function (t) { t.stop(); });
            view.dispose();
        }
        let mime = '';
        for (let i = 0; i < MIMES.length; i++) {
            if (MediaRecorder.isTypeSupported(MIMES[i])) { mime = MIMES[i]; break; }
        }
        const bits = Math.round(Math.min(25e6, Math.max(8e6, W * H * 30 * 0.2)));
        try {
            paint();
            stream = comp.captureStream(30);
            rec = new MediaRecorder(stream, mime ? { mimeType: mime, videoBitsPerSecond: bits } : { videoBitsPerSecond: bits });
        } catch (error) {
            cleanup();
            cb.onError('Could not start recording: ' + error.message);
            return;
        }
        const chunks = [];
        rec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
        rec.onerror = function () { cleanup(); cb.onError('Recording failed'); };
        rec.onstop = function () {
            cleanup();
            const type = (rec.mimeType || mime || 'video/webm').split(';')[0];
            save(new Blob(chunks, { type: type }), fileBase(src.name) + (type.indexOf('mp4') !== -1 ? '.mp4' : '.webm'));
            cb.onDone();
        };
        rec.start(500);
        const t0 = performance.now();
        const timer = setInterval(function () {
            const t = performance.now() - t0;
            cb.onStatus('Recording ' + Math.min(99, Math.round(t / VIDEO_MS * 100)) + '%');
            if (t >= VIDEO_MS) {
                clearInterval(timer);
                if (rec.state !== 'inactive') rec.stop();
            }
        }, 150);
    }

    // kind: 'gif' | 'video'. cb: { onStatus(text), onDone(), onError(msg) }
    function run(kind, src, cb) {
        if (busy) return;
        if (!window.Chart || !window.FluxionChart) { cb.onError('Chart library not loaded'); return; }
        if (document.hidden) { cb.onError('Keep this tab open and visible while recording.'); return; }
        busy = true;
        const wrap = {
            onStatus: cb.onStatus || function () {},
            onDone: function () { busy = false; if (cb.onDone) cb.onDone(); },
            onError: function (m) { busy = false; if (cb.onError) cb.onError(m); }
        };
        try {
            if (kind === 'video') runVideo(src, wrap);
            else runGif(src, wrap);
        } catch (error) {
            wrap.onError('Export failed: ' + error.message);
        }
    }

    return { run: run, _encodeGif: encodeGif };
})();