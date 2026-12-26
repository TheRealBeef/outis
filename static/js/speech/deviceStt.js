const IDLE_MS = 5 * 60 * 1000;
export const TARGET_RATE = 16000;

let _worker = null;
let _ready = null;
let _readyKey = '';
let _seq = 0;
let _idle = null;
const _pending = new Map();
let _onProgress = null;

export function workerUrl() { return '/static/js/speech/sttWorker.js'; }

function _arm() {
  clearTimeout(_idle);
  _idle = setTimeout(dispose, IDLE_MS);
}

function _spawn() {
  if (_worker) return _worker;
  _worker = new Worker(workerUrl(), { type: 'module' });
  _worker.onmessage = (e) => {
    const m = e.data || {};
    if (m.type === 'progress') { if (_onProgress) _onProgress(m); return; }
    if (m.type === 'result' || (m.type === 'error' && m.id != null)) {
      const p = _pending.get(m.id);
      if (!p) return;
      _pending.delete(m.id);
      if (m.type === 'result') p.resolve(m.text); else p.reject(new Error(m.message));
    }
  };
  _worker.onerror = (e) => {
    const err = new Error((e && e.message) || 'On-device speech engine crashed.');
    _pending.forEach(p => p.reject(err));
    _pending.clear();
    dispose();
  };
  return _worker;
}

/** Load ``model`` once; resolves the backend used (webgpu | wasm). ``onProgress`` gets file progress. */
export function prepare(model, backend, onProgress) {
  _onProgress = onProgress || null;
  _arm();
  const key = `${model}|${backend}`;
  if (_ready && _readyKey === key) return _ready;
  const w = _spawn();
  _readyKey = key;
  _ready = new Promise((resolve, reject) => {
    const onMsg = (e) => {
      const m = e.data || {};
      if (m.type === 'ready') { w.removeEventListener('message', onMsg); resolve(m.backend); }
      else if (m.type === 'error' && m.id == null) { w.removeEventListener('message', onMsg); reject(new Error(m.message)); }
    };
    w.addEventListener('message', onMsg);
    w.postMessage({ type: 'load', model, backend });
  });
  _ready.catch(() => { _ready = null; _readyKey = ''; });
  return _ready;
}

/** Transcribe 16 kHz mono Float32Array. */
export function transcribe(audio, { model, backend, language = '' } = {}) {
  _arm();
  const w = _spawn();
  const id = ++_seq;
  return new Promise((resolve, reject) => {
    _pending.set(id, { resolve, reject });
    w.postMessage({ type: 'run', id, audio, model, backend, language });
  });
}

export function busy() { return _pending.size > 0; }

export function dispose() {
  clearTimeout(_idle);
  if (_worker) { try { _worker.terminate(); } catch (_) { /* gone */ } }
  _worker = null;
  _ready = null;
  _readyKey = '';
}

/** Recorded blob -> 16 kHz mono Float32Array. */
export async function decodeTo16k(blob) {
  const buf = await blob.arrayBuffer();
  const Ctx = globalThis.AudioContext || globalThis.webkitAudioContext;
  const ctx = new Ctx();
  try {
    const audio = await ctx.decodeAudioData(buf.slice(0));
    const frames = Math.max(1, Math.ceil(audio.duration * TARGET_RATE));
    const off = new OfflineAudioContext(1, frames, TARGET_RATE);
    const src = off.createBufferSource();
    src.buffer = audio;
    src.connect(off.destination);
    src.start();
    const out = await off.startRendering();
    return out.getChannelData(0);
  } finally {
    try { ctx.close(); } catch (_) { /* closed */ }
  }
}

export default { prepare, transcribe, dispose, busy, decodeTo16k, TARGET_RATE };
