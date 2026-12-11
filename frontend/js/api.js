// All network access goes through here. Errors are normalised to ApiError.
import { hooks } from './hooks.js';

export class ApiError extends Error {
  constructor(message, status, code) { super(message); this.status = status; this.code = code; }
}

export async function request(path, opts = {}, timeoutMs = 60000) {
  for (const h of hooks.beforeRequest) opts = (await h(opts, path)) || opts;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  let res;
  try {
    res = await fetch('/api' + path, { ...opts, signal: ctrl.signal });
  } catch (e) {
    throw new ApiError(e.name === 'AbortError' ? 'Request timed out' : 'Network error', 0, 'network');
  } finally { clearTimeout(timer); }
  let data = null;
  const ct = res.headers.get('content-type') || '';
  try { data = ct.includes('json') ? await res.json() : await res.text(); } catch (e) { data = null; }
  if (!res.ok) {
    let d = data && typeof data === 'object' ? data : {};
    if (d.detail && typeof d.detail === 'object') d = d.detail; // FastAPI HTTPException wrapping
    const code = d.error || (res.status === 503 ? 'key_not_set' : 'http_' + res.status);
    const msg = d.message || (typeof d.detail === 'string' ? d.detail : '') || ('HTTP ' + res.status);
    for (const h of hooks.onError) { try { h(res.status, path, code); } catch (e) { /* ignore */ } }
    throw new ApiError(msg, res.status, code);
  }
  return data;
}

export const json = (body) => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

export const api = {
  health: () => request('/health', {}, 8000),
  config: () => request('/config', {}, 8000),
  samples: () => request('/samples', {}, 10000),
  workers: () => request('/workers', {}, 10000),
  worker: (id) => request(`/workers/${id}`, {}, 10000),
  createWorker: (w) => request('/workers', json(w), 15000),
  // low-level helpers for feature modules (all go through hooks.beforeRequest)
  request,
  get: (path, timeoutMs = 20000) => request(path, {}, timeoutMs),
  post: (path, body, timeoutMs = 30000) => request(path, json(body), timeoutMs),
  postForm: (path, formData, timeoutMs = 60000) => request(path, { method: 'POST', body: formData }, timeoutMs),
  transcribe: (blob, language, filename, workerId, autoDetect) => {
    const fd = new FormData();
    fd.append('audio', blob, filename || 'recording.webm');
    fd.append('language', language);
    if (workerId != null) fd.append('worker_id', String(workerId));
    if (autoDetect) fd.append('auto_detect', 'true');   // langdetect:
    return request('/transcribe', { method: 'POST', body: fd }, 90000);
  },
  extract: (worker_id, transcript, language) => request('/extract', json({ worker_id, transcript, language }), 60000),
  tts: (text, language) => request('/tts', json({ text, language }), 60000),
  saveEntry: (entry) => request('/entries', json(entry), 20000),
  entries: (id) => request(`/workers/${id}/entries`, {}, 15000),
  summary: (id) => request(`/workers/${id}/summary`, {}, 15000),
  complaintSummary: (id, ol) => request(`/workers/${id}/complaint/summary?official_language=${encodeURIComponent(ol)}`, {}, 30000),
  complaintUrl: (id, ol) => `/api/workers/${id}/complaint?official_language=${encodeURIComponent(ol)}`,
};
