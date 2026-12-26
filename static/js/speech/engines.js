import { apiJson } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';

export const ENGINES = ['auto', 'device', 'server'];
export const MIC_MODES = ['toggle', 'hold'];
export const ASSET_ROUTE = '/api/speech/assets';
export const BROWSER_MODEL_CACHE = 'transformers-cache';
const LOCAL_KEY = 'outis.speech.device';
const DEFAULT_PREF = { stt_engine: 'auto', tts_engine: 'auto', stt_device_model: '', mic_mode: 'toggle', tts_device_voice: '' };

const NO_SERVER_STT = 'The server has no speech-to-text engine (Settings > Voice, Speech to text: Server engine).';
const NO_SERVER_TTS = 'The server has no text-to-speech engine (Settings > Voice, Text to speech: Server engine).';

export const WHERE = {
  device: 'Audio stays on this device.',
  server: 'Audio goes to your Outis server only.',
  none: '',
};

function _readLocal() {
  const v = Storage.getJSON(LOCAL_KEY, null); return v && typeof v === 'object' ? v : null;
}

/** User pref (all devices) with this device's override on top. */
export async function loadPrefs() {
  let user = {};
  try {
    const r = await fetch('/api/prefs/speech', { credentials: 'same-origin' });
    if (r.ok) { const d = await r.json(); user = (d && (d.value ?? d)) || {}; }
  } catch (_) { /* offline: defaults */ }
  if (!user || typeof user !== 'object' || Array.isArray(user)) user = {};
  const local = _readLocal();
  return { ...DEFAULT_PREF, ...pick(user), ...(local ? pick(local) : {}), deviceOnly: !!local };
}

function pick(o) {
  const out = {};
  for (const k of Object.keys(DEFAULT_PREF)) if (typeof o[k] === 'string') out[k] = o[k];
  return out;
}

/** Save for every device of this user, or for this device only. */
export async function savePrefs(pref, { deviceOnly = false } = {}) {
  const clean = pick(pref);
  if (deviceOnly) {
    Storage.setJSON(LOCAL_KEY, clean);
    return clean;
  }
  Storage.remove(LOCAL_KEY);
  await apiJson('/api/prefs/speech', { method: 'PUT', body: { value: clean }, fallback: 'Could not save' });
  return clean;
}

export function probeCaps() {
  const g = typeof globalThis === 'object' ? globalThis : {};
  const nav = g.navigator || {};
  return {
    secure: !!g.isSecureContext,
    mic: !!(nav.mediaDevices && nav.mediaDevices.getUserMedia),
    recorder: typeof g.MediaRecorder === 'function',
    wasm: typeof g.WebAssembly === 'object',
    worker: typeof g.Worker === 'function',
    webgpu: !!nav.gpu,
    speechSynthesis: !!g.speechSynthesis,
    cachedModels: [],
  };
}

/** WebGPU with a usable adapter (``navigator.gpu`` alone can be a stub). */
export async function hasWebGpuAdapter() {
  try {
    const gpu = globalThis.navigator && navigator.gpu;
    if (!gpu) return false;
    return !!(await gpu.requestAdapter());
  } catch (_) { return false; }
}

/** probeCaps plus the async checks (adapter, browser-cached models). */
export async function probeCapsFull(modelIds) {
  const caps = probeCaps();
  caps.webgpu = caps.webgpu && await hasWebGpuAdapter();
  caps.cachedModels = await cachedModels(modelIds || []);
  return caps;
}

/** Browser-cached model ids (Cache Storage, filled on first load). */
export async function cachedModels(ids) {
  const out = [];
  try {
    if (!globalThis.caches) return out;
    const cache = await caches.open(BROWSER_MODEL_CACHE);
    for (const id of ids || []) {
      const hit = await cache.match(new URL(`${ASSET_ROUTE}/models/${id}/onnx/decoder_model_merged_quantized.onnx`, location.origin).href);
      if (hit) out.push(id);
    }
  } catch (_) { /* no cache */ }
  return out;
}

/** OS voices that run on the device; network voices (Chrome's "Google ...") are left out. */
export function localVoices(synth = globalThis.speechSynthesis) {
  try { return (synth ? synth.getVoices() : []).filter(v => v && v.localService === true); } catch (_) { return []; }
}

function _deviceModel(pref, stats) {
  const have = (stats && stats.device_models) || [];
  if (pref.stt_device_model && have.includes(pref.stt_device_model)) return pref.stt_device_model;
  if (stats && have.includes(stats.device_default)) return stats.device_default;
  return have[0] || '';
}

/**
 * STT engine for this device. ``stats`` = /api/stt/stats; returns
 * {engine: device|server|none, model, backend, fellBack, reason, where}.
 */
export function chooseStt(pref, stats, caps) {
  pref = { ...DEFAULT_PREF, ...(pref || {}) };
  stats = stats || {};
  caps = caps || {};
  if (stats.enabled === false || stats.provider === 'disabled') return _none('Speech to text is off in Settings > Voice.');
  if (!caps.mic || !caps.secure) {
    return _none(caps.secure === false ? 'The microphone needs HTTPS (or localhost).' : 'This browser has no microphone access.');
  }
  const model = _deviceModel(pref, stats);
  const deviceOk = !!(model && caps.wasm && caps.worker);
  const serverOk = stats.available === true;
  const noServer = stats.server_reason || NO_SERVER_STT;
  const backend = caps.webgpu ? 'webgpu' : 'wasm';
  const device = (fellBack = false, reason = '') => ({ engine: 'device', model, backend, fellBack, reason, where: WHERE.device });
  const server = (fellBack = false, reason = '') => ({ engine: 'server', model: stats.model || '', backend: '', fellBack, reason, where: WHERE.server });
  const whyNoDevice = !model
    ? 'No on-device model on this server yet (Settings > Voice > On-device models).'
    : 'This browser cannot run on-device models.';
  if (pref.stt_engine === 'device') {
    if (deviceOk) return device();
    if (serverOk) return server(true, whyNoDevice);
    return _none(whyNoDevice);
  }
  if (pref.stt_engine === 'server') {
    if (serverOk) return server();
    if (deviceOk) return device(true, noServer);
    return _none(noServer);
  }
  const cached = (caps.cachedModels || []).includes(model);
  if (deviceOk && (caps.webgpu || cached)) return device();
  if (serverOk) return server(false, deviceOk ? 'No WebGPU here: the server is faster.' : whyNoDevice);
  if (deviceOk) return device();
  return _none(whyNoDevice + ' The server has no engine either.');
}

/** TTS engine for this device. ``stats`` = /api/tts/stats; ``voices`` = localVoices(). */
export function chooseTts(pref, stats, voices, caps) {
  pref = { ...DEFAULT_PREF, ...(pref || {}) };
  stats = stats || {};
  caps = caps || {};
  if (stats.enabled === false || stats.provider === 'disabled') return _none('Text to speech is off in Settings > Voice.');
  const deviceOk = !!(caps.speechSynthesis && voices && voices.length);
  const serverOk = stats.server === true;
  const noServer = stats.server_reason || NO_SERVER_TTS;
  const whyNoDevice = caps.speechSynthesis ? 'This device has no offline voice installed.' : 'This browser cannot speak.';
  const device = (fellBack = false, reason = '') => ({ engine: 'device', fellBack, reason, where: WHERE.device });
  const server = (fellBack = false, reason = '') => ({ engine: 'server', fellBack, reason, where: WHERE.server });
  if (pref.tts_engine === 'server') {
    if (serverOk) return server();
    if (deviceOk) return device(true, noServer);
    return _none(noServer);
  }
  if (deviceOk) return device();
  if (serverOk) return server(pref.tts_engine === 'device', whyNoDevice);
  return _none(whyNoDevice + ' The server has no engine either.');
}

function _none(reason) {
  return { engine: 'none', model: '', backend: '', fellBack: false, reason, where: '' };
}

/** One-line description: "On this device (whisper-base, WebGPU). Audio stays on this device." */
export function describe(choice) {
  if (!choice || choice.engine === 'none') return choice && choice.reason ? choice.reason : 'Off';
  const where = choice.engine === 'device' ? 'On this device' : 'On the server';
  const bits = [choice.model, choice.backend === 'webgpu' ? 'WebGPU' : (choice.backend === 'wasm' ? 'WebAssembly' : '')].filter(Boolean);
  const head = where + (bits.length ? ` (${bits.join(', ')})` : '');
  return `${head}. ${choice.where}${choice.fellBack && choice.reason ? ` Fell back: ${choice.reason}` : ''}`;
}

export default { ENGINES, MIC_MODES, loadPrefs, savePrefs, probeCaps, probeCapsFull, hasWebGpuAdapter, cachedModels, localVoices, chooseStt, chooseTts, describe };
