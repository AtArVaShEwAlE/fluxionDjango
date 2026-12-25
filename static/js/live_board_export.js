// Live Board export: PNG, JPEG, PDF (still), GIF and video (recorded from the running board).
// The whole board (title bar + every panel) is drawn onto ONE canvas from the panel canvases.
// Needs: window.LiveBoard (live_board.js), FluxionAnim._encodeGif (chart_anim_export.js), LiveRecorder (live_record.js).
window.LiveBoardExport = (function () {
    'use strict';

    const HEAD = 44;                 // title bar height in css px
    const GIF_MAX_W = 720, GIF_MAX_H = 560, GIF_FPS = 5, GIF_SECONDS = [5, 10, 15];
    const VIDEO_MAX_W = 1920, VIDEO_MAX_H = 1080;
    const STILL_MAX_PX = 6000;       // longest side of a PNG / JPEG / PDF
    const INK = '#10201A', SOFT = '#55655F', BORDER = '#BABEBC';

    const $ = id => document.getElementById(id);
    let busy = null;                 // null | 'gif' | 'video' | 'still'
    let recorder = null;

    // ---------- reading the page ----------
    function api() { return window.LiveBoard; }

    function layoutInfo() {
        const grid = $('lbGrid');
        const g = grid.getBoundingClientRect();
        const cards = Array.prototype.map.call(grid.querySelectorAll('.lb-panel'), function (card) {
            const r = card.getBoundingClientRect();
            const canvas = card.querySelector('.lb-canvas-wrap canvas');
            const c = canvas ? canvas.getBoundingClientRect() : r;
            const title = card.querySelector('.lb-panel-title');
            return {
                x: r.left - g.left, y: r.top - g.top, w: r.width, h: r.height,
                cx: c.left - g.left, cy: c.top - g.top, cw: c.width, ch: c.height,
                canvas: canvas, title: title ? title.textContent : ''
            };
        });
        return { width: Math.max(1, g.width), height: Math.max(1, g.height), cards: cards };
    }

    function fileBase() {
        const raw = (api().title() || 'live-board').trim() || 'live-board';
        return raw.replace(/[\\/:*?"<>|]+/g, '_').slice(0, 80);
    }

    function stamp() {
        const d = new Date();
        const p = n => String(n).padStart(2, '0');
        return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes());
    }

    // ---------- drawing ----------
    function roundRect(ctx, x, y, w, h, r) {
        ctx.beginPath();
        if (ctx.roundRect) { ctx.roundRect(x, y, w, h, r); return; }
        ctx.moveTo(x + r, y);
        ctx.arcTo(x + w, y, x + w, y + h, r);
        ctx.arcTo(x + w, y + h, x, y + h, r);
        ctx.arcTo(x, y + h, x, y, r);
        ctx.arcTo(x, y, x + w, y, r);
        ctx.closePath();
    }

    // Draws the board into ctx. s = canvas pixels per css pixel. fill: false = transparent background (PNG only).
    function drawBoard(ctx, info, s, fill) {
        ctx.setTransform(s, 0, 0, s, 0, 0);
        ctx.clearRect(0, 0, info.width, info.height + HEAD);
        if (fill) {
            ctx.fillStyle = '#FFFFFF';
            ctx.fillRect(0, 0, info.width, info.height + HEAD);
        }
        ctx.textBaseline = 'middle';
        ctx.fillStyle = INK;
        ctx.font = '700 18px Instrument Sans, Arial, sans-serif';
        ctx.textAlign = 'left';
        ctx.fillText(api().title() || 'Live board', 12, HEAD / 2, info.width * 0.6);
        ctx.fillStyle = SOFT;
        ctx.font = '12px Instrument Sans, Arial, sans-serif';
        ctx.textAlign = 'right';
        ctx.fillText(stamp(), info.width - 12, HEAD / 2);
        ctx.textAlign = 'left';

        info.cards.forEach(function (c) {
            const y = c.y + HEAD;
            roundRect(ctx, c.x, y, c.w, c.h, 10);
            if (fill) { ctx.fillStyle = '#FFFFFF'; ctx.fill(); }
            ctx.strokeStyle = BORDER;
            ctx.lineWidth = 1;
            ctx.stroke();
            ctx.fillStyle = INK;
            ctx.font = '600 13px Instrument Sans, Arial, sans-serif';
            ctx.fillText(c.title, c.x + 12, y + 18, c.w - 24);
            if (c.canvas && c.canvas.width > 0 && c.canvas.height > 0) ctx.drawImage(c.canvas, c.cx, c.cy + HEAD, c.cw, c.ch);
        });
    }

    function makeCanvas(w, h) {
        const canvas = document.createElement('canvas');
        canvas.width = Math.max(1, Math.round(w));
        canvas.height = Math.max(1, Math.round(h));
        return canvas;
    }

    function setScale(n) {
        api().controllers().forEach(function (c) { if (c) c.setScale(n); });
    }

    // ---------- helpers ----------
    function save(blob, name) {
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = name;
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
    }

    function toBlob(canvas, type, quality) {
        return new Promise(function (resolve) { canvas.toBlob(resolve, type, quality); });
    }

    function checkReady(needLive) {
        if (!api().panelCount()) return 'Add a panel first.';
        if (!api().hasData()) return 'Press Start first. The charts are empty.';
        if (needLive && !api().running()) return 'Press Start first. GIF and video record the live board.';
        return '';
    }

    // ---------- still images ----------
    async function stillCanvas(whiteBg) {
        const info = layoutInfo();
        const s = Math.max(1, Math.min(3, STILL_MAX_PX / Math.max(info.width, info.height + HEAD)));
        setScale(s);
        try {
            const canvas = makeCanvas(info.width * s, (info.height + HEAD) * s);
            drawBoard(canvas.getContext('2d'), info, s, whiteBg);
            return canvas;
        } finally {
            setScale(0);
        }
    }

    function loadPdfLib() {
        return new Promise(function (resolve, reject) {
            if (window.jspdf) { resolve(); return; }
            const script = document.createElement('script');
            script.src = 'https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js';
            script.onload = function () { resolve(); };
            script.onerror = function () { reject(new Error('Could not load the PDF tool. Check your connection.')); };
            document.head.appendChild(script);
        });
    }

    async function exportStill(kind, whiteBg) {
        const name = fileBase();
        if (kind === 'png') {
            const canvas = await stillCanvas(whiteBg);
            save(await toBlob(canvas, 'image/png'), name + '.png');
        } else if (kind === 'jpeg') {
            const canvas = await stillCanvas(true);
            save(await toBlob(canvas, 'image/jpeg', 0.92), name + '.jpg');
        } else {
            const canvas = await stillCanvas(true);
            await loadPdfLib();
            const jsPDF = window.jspdf.jsPDF;
            const pdf = new jsPDF({ orientation: canvas.width >= canvas.height ? 'landscape' : 'portrait', unit: 'px', format: [canvas.width, canvas.height] });
            pdf.addImage(canvas.toDataURL('image/png'), 'PNG', 0, 0, canvas.width, canvas.height);
            pdf.save(name + '.pdf');
        }
    }

    // ---------- GIF (recorded live) ----------
    function recordGif(seconds, cb) {
        const info = layoutInfo();
        const s = Math.min(1, GIF_MAX_W / info.width, GIF_MAX_H / (info.height + HEAD));
        const canvas = makeCanvas(info.width * s, (info.height + HEAD) * s);
        const ctx = canvas.getContext('2d', { willReadFrequently: true });
        const frames = [];
        const total = Math.round(seconds * GIF_FPS);
        const t0 = performance.now();
        const timer = setInterval(function () {
            drawBoard(ctx, info, s, true);
            frames.push(ctx.getImageData(0, 0, canvas.width, canvas.height).data);
            cb.onStatus('Recording GIF ' + Math.min(seconds, Math.floor((performance.now() - t0) / 1000)) + ' / ' + seconds + ' s');
            if (frames.length >= total) {
                clearInterval(timer);
                cb.onStatus('Building the GIF...');
                setTimeout(function () {
                    try {
                        const delay = Math.round(100 / GIF_FPS);
                        const delays = frames.map(function (_f, i) { return i === frames.length - 1 ? 100 : delay; });
                        const bytes = window.FluxionAnim._encodeGif(frames, canvas.width, canvas.height, delays);
                        cb.onDone(new Blob([bytes], { type: 'image/gif' }), 'gif');
                    } catch (error) {
                        cb.onError('GIF failed: ' + error.message);
                    }
                }, 30);
            }
        }, Math.round(1000 / GIF_FPS));
        return { cancel: function () { clearInterval(timer); } };
    }

    // ---------- video (recorded live) ----------
    function recordVideo(cb) {
        const info = layoutInfo();
        const s = Math.min(2, VIDEO_MAX_W / info.width, VIDEO_MAX_H / (info.height + HEAD));
        const W = Math.round(info.width * s), H = Math.round((info.height + HEAD) * s);
        const canvas = makeCanvas(W, H);
        const ctx = canvas.getContext('2d');
        setScale(Math.max(window.devicePixelRatio || 1, s));       // sharp chart pixels while recording
        let raf = 0, alive = true;
        function loop() {
            if (!alive) return;
            drawBoard(ctx, info, s, true);
            raf = requestAnimationFrame(loop);
        }
        function end() { alive = false; cancelAnimationFrame(raf); setScale(0); }
        loop();
        const rec = window.LiveRecorder.start({
            canvas: canvas, width: W, height: H, whiteBg: function () { return true; },
            onTime: cb.onTime, onWarn: cb.onWarn,
            onError: function (m) { end(); cb.onError(m); },
            onDone: function (blob, ext) { end(); cb.onDone(blob, ext); }
        });
        if (!rec) { end(); return null; }
        return rec;
    }

    // ---------- UI glue ----------
    function say(text, bad) {
        const node = $('lbExportMsg');
        node.textContent = text || '';
        node.classList.toggle('lb-bad', !!bad);
    }

    function setBusy(kind) {
        busy = kind;
        $('lbExportFmt').disabled = !!kind;
        $('lbExportSecs').disabled = !!kind;
        const btn = $('lbExportBtn');
        if (kind === 'video') { btn.disabled = false; btn.textContent = 'Stop and save'; }
        else { btn.disabled = !!kind; btn.textContent = 'Export'; }
    }

    function fmtChanged() {
        const fmt = $('lbExportFmt').value;
        $('lbExportSecs').hidden = fmt !== 'gif';
        $('lbWhiteWrap').hidden = fmt !== 'png';
    }

    function done(blob, ext) {
        save(blob, fileBase() + '.' + ext);
        say('Saved ' + fileBase() + '.' + ext, false);
        recorder = null;
        setBusy(null);
    }

    function fail(message) {
        say(message, true);
        recorder = null;
        setBusy(null);
    }

    async function onExport() {
        if (busy === 'video') { if (recorder) recorder.stop(); return; }
        if (busy) return;
        const fmt = $('lbExportFmt').value;
        const live = fmt === 'gif' || fmt === 'video';
        const problem = checkReady(live);
        if (problem) { say(problem, true); return; }
        if (live && document.hidden) { say('Keep this tab open and visible while recording.', true); return; }
        say('');
        try {
            if (fmt === 'gif') {
                setBusy('gif');
                recorder = recordGif(Number($('lbExportSecs').value), { onStatus: function (t) { say(t); }, onDone: done, onError: fail });
            } else if (fmt === 'video') {
                if (!window.LiveRecorder || !window.LiveRecorder.supported()) { say('Video recording is not supported in this browser.', true); return; }
                setBusy('video');
                recorder = recordVideo({
                    onTime: function (sec) { say('Recording video ' + sec + ' s (max ' + window.LiveRecorder.MAX_SECONDS + ' s). Press Stop and save.'); },
                    onWarn: function (m) { say(m, true); },
                    onDone: done, onError: fail
                });
                if (!recorder) setBusy(null);
            } else {
                setBusy('still');
                await exportStill(fmt, $('lbWhite').checked);
                say('Saved ' + fileBase() + '.' + (fmt === 'jpeg' ? 'jpg' : fmt));
                setBusy(null);
            }
        } catch (error) {
            fail('Export failed: ' + error.message);
        }
    }

    function init() {
        $('lbExportBtn').addEventListener('click', onExport);
        $('lbExportFmt').addEventListener('change', fmtChanged);
        fmtChanged();
    }

    document.addEventListener('DOMContentLoaded', init);
    return { _drawBoard: drawBoard, _layoutInfo: layoutInfo, GIF_SECONDS: GIF_SECONDS };
})();
