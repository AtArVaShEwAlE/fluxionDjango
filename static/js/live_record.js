// Live chart video recording. A fixed-size composite canvas (white fill if "White background" is on)
// is redrawn every frame from the live canvas and recorded with MediaRecorder.
// Sharp video needs three things: (1) the live canvas itself drawn at a high pixel ratio
// (LiveCharts.setScale, done by the caller), (2) a composite that never changes size while recording,
// (3) a high video bitrate (the browser default is far too low and smears thin lines and text).
window.LiveRecorder = (function () {
    const MIMES = ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm', 'video/mp4'];
    const MAX_SECONDS = 180;
    const FPS = 30;

    function supported() {
        return !!(window.MediaRecorder && HTMLCanvasElement.prototype.captureStream);
    }

    function pickMime() {
        for (let i = 0; i < MIMES.length; i++) {
            if (MediaRecorder.isTypeSupported(MIMES[i])) return MIMES[i];
        }
        return '';
    }

    function even(n) {
        return Math.max(2, Math.round(n / 2) * 2);
    }

    // o: canvas, width, height (final video pixels), whiteBg(), onTime(sec), onWarn(msg), onError(msg), onDone(blob, ext)
    // returns { stop() } or null when recording cannot start (onError was called)
    function start(o) {
        if (!supported()) {
            o.onError('Video recording is not supported in this browser');
            return null;
        }
        const W = even(o.width);
        const H = even(o.height);
        const comp = document.createElement('canvas');
        comp.width = W;
        comp.height = H;
        const c = comp.getContext('2d', { alpha: false });
        c.imageSmoothingEnabled = true;
        c.imageSmoothingQuality = 'high';

        let alive = true;
        let raf = 0;
        let timer = 0;
        let stream = null;

        function paint() {
            if (!alive) return;
            c.fillStyle = o.whiteBg() ? '#FFFFFF' : '#000000';   // video has no transparency: "off" gives black
            c.fillRect(0, 0, W, H);
            c.drawImage(o.canvas, 0, 0, W, H);
            raf = requestAnimationFrame(paint);
        }

        function onVisibility() {
            if (document.hidden) o.onWarn('Tab is hidden: the browser slows drawing, the video may freeze. Keep this tab open.');
        }

        function cleanup() {
            alive = false;
            cancelAnimationFrame(raf);
            clearInterval(timer);
            document.removeEventListener('visibilitychange', onVisibility);
            if (stream) stream.getTracks().forEach(t => t.stop());
        }

        const mime = pickMime();
        const bits = Math.round(Math.min(25e6, Math.max(8e6, W * H * FPS * 0.2)));
        let rec;
        try {
            paint();
            stream = comp.captureStream(FPS);
            rec = new MediaRecorder(stream, mime ? { mimeType: mime, videoBitsPerSecond: bits } : { videoBitsPerSecond: bits });
        } catch (error) {
            cleanup();
            o.onError('Could not start recording: ' + error.message);
            return null;
        }

        const chunks = [];
        rec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
        rec.onerror = function () {
            cleanup();
            o.onError('Recording failed');
        };
        rec.onstop = function () {
            cleanup();
            const type = (rec.mimeType || mime || 'video/webm').split(';')[0];
            o.onDone(new Blob(chunks, { type: type }), type.indexOf('mp4') !== -1 ? 'mp4' : 'webm');
        };

        const api = {
            stop: function () { if (rec.state !== 'inactive') rec.stop(); }
        };
        document.addEventListener('visibilitychange', onVisibility);
        rec.start(1000);
        const t0 = performance.now();
        timer = setInterval(function () {
            const sec = Math.floor((performance.now() - t0) / 1000);
            o.onTime(sec);
            if (sec >= MAX_SECONDS) api.stop();
        }, 250);
        return api;
    }

    return { supported: supported, start: start, MAX_SECONDS: MAX_SECONDS };
})();