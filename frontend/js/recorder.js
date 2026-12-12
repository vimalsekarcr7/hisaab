// MediaRecorder wrapper: start(), stop() -> {blob, mime, ext, ms}. Max 30 s.
const MAX_MS = 30000;

function pickMime() {
  if (typeof MediaRecorder === 'undefined') return '';
  const c = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4', 'audio/aac'];
  for (const m of c) { try { if (MediaRecorder.isTypeSupported(m)) return m; } catch (e) { /* next */ } }
  return '';
}
const extFor = (m) => (m.includes('webm') ? 'webm' : m.includes('ogg') ? 'ogg' : m.includes('mp4') ? 'm4a' : m.includes('aac') ? 'aac' : 'webm');

export class Recorder {
  constructor({ onTick, onAuto, onLevel } = {}) {
    this.onTick = onTick; this.onAuto = onAuto; this.onLevel = onLevel;
    this.rec = null; this.stream = null; this.chunks = []; this.t0 = 0;
    this.state = 'idle'; this.cancelled = false;
  }
  static supported() { return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && typeof MediaRecorder !== 'undefined'); }

  async start() {
    if (this.state !== 'idle') return;
    this.state = 'starting'; this.cancelled = false;
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } })   // voice-speed: steady level on quiet laptop / tablet mics;
    } catch (e) { this.state = 'idle'; throw e; }
    if (this.cancelled) { this._release(); this.state = 'idle'; return; }
    const mime = pickMime();
    this.mime = mime;
    this.rec = new MediaRecorder(this.stream, mime ? { mimeType: mime } : undefined);
    this.chunks = [];
    this.rec.ondataavailable = (e) => { if (e.data && e.data.size) this.chunks.push(e.data); };
    this.rec.start(250);
    this.t0 = Date.now(); this.state = 'recording';
    this._levelSetup();
    this.timer = setInterval(() => {
      const ms = Date.now() - this.t0;
      if (this.onTick) this.onTick(ms);
      if (ms >= MAX_MS && this.onAuto) this.onAuto();
    }, 100);
  }

  _levelSetup() {
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC || !this.onLevel) return;
      this.ac = new AC();
      const src = this.ac.createMediaStreamSource(this.stream);
      this.an = this.ac.createAnalyser(); this.an.fftSize = 256;
      src.connect(this.an);
      const buf = new Uint8Array(this.an.frequencyBinCount);
      const loop = () => {
        if (this.state !== 'recording') return;
        this.an.getByteTimeDomainData(buf);
        let peak = 0; for (const v of buf) peak = Math.max(peak, Math.abs(v - 128));
        this.onLevel(Math.min(1, peak / 64));
        this.raf = requestAnimationFrame(loop);
      };
      loop();
    } catch (e) { /* level meter is optional */ }
  }

  _release() {
    clearInterval(this.timer); cancelAnimationFrame(this.raf);
    if (this.stream) this.stream.getTracks().forEach((t) => t.stop());
    if (this.ac) { try { this.ac.close(); } catch (e) { /* ignore */ } }
    this.stream = null; this.ac = null;
  }

  cancel() {
    this.cancelled = true;
    if (this.rec && this.state === 'recording') { this.rec.ondataavailable = null; try { this.rec.stop(); } catch (e) { /* ignore */ } }
    this._release(); this.state = 'idle';
  }

  stop() {
    return new Promise((resolve) => {
      if (this.state === 'starting') { this.cancelled = true; return resolve(null); }
      if (this.state !== 'recording' || !this.rec) return resolve(null);
      const ms = Date.now() - this.t0;
      const mime = this.rec.mimeType || this.mime || 'audio/webm';
      this.rec.onstop = () => {
        this._release(); this.state = 'idle';
        const blob = new Blob(this.chunks, { type: mime });
        resolve({ blob, mime, ext: extFor(mime), ms });
      };
      this.state = 'stopping';
      try { this.rec.stop(); } catch (e) { this._release(); this.state = 'idle'; resolve(null); }
    });
  }
}
