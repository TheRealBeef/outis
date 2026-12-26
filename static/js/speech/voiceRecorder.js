/** Composer mic: record, then speech to text on this device or the server (static/js/speech/engines.js). */

import { loadPrefs, probeCaps, probeCapsFull, chooseStt, describe } from './engines.js';
import { throwIfNotOk } from '../ui/boot/http.js';
import { clamp } from '../ui/widgets/placement.js';

export const MIC_STATES = ['idle', 'starting', 'listening', 'transcribing', 'error'];
const STEPS = {
  idle: { press: 'starting' },
  starting: { granted: 'listening', denied: 'error', fail: 'error', cancel: 'idle' },
  listening: { stop: 'transcribing', cancel: 'idle', fail: 'error' },
  transcribing: { done: 'idle', fail: 'error', cancel: 'idle' },
  error: { press: 'starting', reset: 'idle' },
};

/** Next state; unknown events keep the state. */
export function micStep(state, event) {
  const next = (STEPS[state] || {})[event];
  return next || state;
}

const PARTIAL_EVERY_MS = 2500;
const LEVEL_FRAME_MS = 80;

let _state = 'idle';
let _choice = null;
let _stats = null;
let _pref = null;
let _sttProvider = 'disabled';
let _rec = null;
let _hooks = {};
let _partial = '';
let _progress = null;
let _errorText = '';

function _setState(event) {
  _state = micStep(_state, event);
  _render();
  return _state;
}

export function getState() { return _state; }
export function getChoice() { return _choice; }


export async function refreshSttProvider() {
  try {
    const res = await fetch('/api/stt/stats', { credentials: 'same-origin' });
    _stats = res.ok ? await res.json() : null;
    let caps = probeCaps();
    if (_stats && _stats.enabled) {
      _pref = await loadPrefs();
      if ((_stats.device_models || []).length) caps = await probeCapsFull(_stats.device_models);
    }
    _choice = chooseStt(_pref, _stats, caps);
    _sttProvider = _choice.engine === 'none' ? ((_stats && _stats.enabled) ? 'attach' : 'disabled') : _choice.engine;
  } catch (e) {
    console.warn('STT engine check failed:', e);
  }
  if (window._updateSendBtnIcon) window._updateSendBtnIcon();
  _bindHold();
  return _choice;
}

export function micMode() { return (_pref && _pref.mic_mode) || 'toggle'; }


function _btn() { return document.querySelector('.send-btn'); }

function _status() {
  let box = document.getElementById('mic-status');
  if (box) return box;
  const top = document.querySelector('.chat-input-top');
  if (!top) return null;
  box = document.createElement('div');
  box.id = 'mic-status';
  box.className = 'mic-status';
  box.hidden = true;
  box.setAttribute('role', 'status');
  box.setAttribute('aria-live', 'polite');
  box.innerHTML = '<span class="mic-level" aria-hidden="true"><span class="mic-level-fill"></span></span>'
    + '<span class="mic-status-text"></span><span class="mic-partial"></span>'
    + '<span class="mic-engine"></span>';
  top.insertBefore(box, top.firstChild);
  return box;
}

function _render() {
  const btn = _btn();
  if (btn) {
    btn.dataset.mic = _state;
    btn.classList.toggle('recording', _state === 'listening');
    btn.classList.toggle('mic-busy', _state === 'starting' || _state === 'transcribing');
  }
  const box = _status();
  if (!box) return;
  const show = _state !== 'idle';
  box.hidden = !show;
  box.dataset.state = _state;
  if (!show) return;
  const text = box.querySelector('.mic-status-text');
  const partial = box.querySelector('.mic-partial');
  const engine = box.querySelector('.mic-engine');
  let label = '';
  if (_state === 'starting') label = 'Starting the microphone…';
  else if (_state === 'listening') label = micMode() === 'hold' ? 'Listening, release to stop' : 'Listening, tap stop when done';
  else if (_state === 'transcribing') {
    label = _progress && _progress.pct < 100
      ? `Loading the speech model ${_progress.pct}% (first use only)`
      : 'Transcribing…';
  } else if (_state === 'error') label = _errorText;
  text.textContent = label;
  partial.textContent = _state === 'listening' && _partial ? `“${_partial}”` : '';
  engine.textContent = _choice ? describe(_choice) : '';
}

function _level(v) {
  const box = document.getElementById('mic-status');
  if (box) box.style.setProperty('--mic-level', String(clamp(v, 0, 1)));
}

function _fail(msg, showError) {
  _errorText = msg;
  _setState('fail');
  if (showError) showError(msg);
  setTimeout(() => { if (_state === 'error') { _setState('reset'); _resetButton(); } }, 6000);
}

function _resetButton() {
  const btn = _btn();
  if (btn) { btn.classList.remove('recording', 'mic-busy'); btn.dataset.mode = ''; delete btn.dataset.mic; }
  if (window._updateSendBtnIcon) setTimeout(window._updateSendBtnIcon, 50);
}


function _mime() {
  const MR = globalThis.MediaRecorder;
  if (!MR || typeof MR.isTypeSupported !== 'function') return '';
  return ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4'].find(t => MR.isTypeSupported(t)) || '';
}

function _ext(mime) {
  if (mime.includes('ogg')) return 'ogg';
  if (mime.includes('mp4')) return 'm4a';
  return 'webm';
}

function _stopTracks() {
  if (!_rec) return;
  clearInterval(_rec.timer);
  clearInterval(_rec.partialTimer);
  try { _rec.stream.getTracks().forEach(t => t.stop()); } catch (_) { /* gone */ }
  try { if (_rec.ctx) _rec.ctx.close(); } catch (_) { /* closed */ }
}

async function _device() { return import('./deviceStt.js'); }

async function _prepareDevice() {
  const m = await _device();
  const backend = await m.prepare(_choice.model, _choice.backend, (p) => {
    if (p.total) {
      _progress = { pct: Math.min(100, Math.round((p.loaded / p.total) * 100)), file: p.file };
      _render();
    }
  });
  if (backend && backend !== _choice.backend) _choice = { ..._choice, backend };
  _progress = null;
  return m;
}

function _schedulePartial() {
  if (!_rec || _choice.engine !== 'device') return;
  let running = false;
  _rec.partialTimer = setInterval(async () => {
    if (running || !_rec || _state !== 'listening' || !_rec.chunks.length) return;
    running = true;
    try {
      const m = await _device();
      const audio = await m.decodeTo16k(new Blob(_rec.chunks, { type: _rec.mime || 'audio/webm' }));
      const text = await m.transcribe(audio, { model: _choice.model, backend: _choice.backend, language: (_stats && _stats.language) || '' });
      if (_state === 'listening' && text) { _partial = text; _render(); }
    } catch (_) { /* partial only */ } finally { running = false; }
  }, PARTIAL_EVERY_MS);
}

function insertTranscription(text, showToast) {
  if (!text) return;
  const input = document.getElementById('message');
  if (!input) return;
  const existing = input.value.trim();
  input.value = existing ? existing + ' ' + text : text;
  input.dispatchEvent(new Event('input', { bubbles: true }));
  input.focus();
  if (showToast) showToast('Transcribed');
}

async function _transcribeServer(blob, ext) {
  const form = new FormData();
  form.append('file', blob, `audio.${ext}`);
  let res;
  try {
    res = await fetch('/api/stt/transcribe', { method: 'POST', credentials: 'same-origin', body: form });
  } catch (_) {
    throw new Error('The server is unreachable. Check the connection and try again.');
  }
  await throwIfNotOk(res, 'Transcription failed');
  return ((await res.json()).text || '').trim();
}

async function _finish(onFileCreated, showToast, showError) {
  const rec = _rec;
  const blob = new Blob(rec.chunks, { type: rec.mime || 'audio/webm' });
  const ext = _ext(rec.mime || 'audio/webm');
  const attach = () => {
    if (onFileCreated) onFileCreated(new File([blob], `voice-message-${Date.now()}.${ext}`, { type: blob.type }));
  };
  _rec = null;
  if (!_choice || _choice.engine === 'none') {
    attach();
    _setState('done');
    _resetButton();
    return;
  }
  try {
    let text = '';
    if (_choice.engine === 'device') {
      const m = await _prepareDevice();
      _render();
      const audio = await m.decodeTo16k(blob);
      text = await m.transcribe(audio, { model: _choice.model, backend: _choice.backend, language: (_stats && _stats.language) || '' });
    } else {
      text = await _transcribeServer(blob, ext);
    }
    if (text) insertTranscription(text, showToast);
    else if (showToast) showToast('No speech heard');
    _setState('done');
    _resetButton();
  } catch (e) {
    console.error('STT error:', e);
    attach();
    _fail(`${e.message || 'Transcription failed.'} The recording is attached instead.`, showError);
  }
}

export function startRecording(onFileCreated, showToast, showError) {
  _hooks = { onFileCreated, showToast, showError };
  if (_state === 'error') _setState('reset');
  if (_state !== 'idle') return;
  _partial = '';
  _progress = null;
  _setState('press');
  if (!window.isSecureContext) return _fail('The microphone needs HTTPS (or localhost).', showError), _resetButton();
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return _fail('This browser has no microphone access.', showError), _resetButton();
  if (_choice && _choice.engine === 'device') _prepareDevice().catch(() => { /* reported at stop */ });
  navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } })
    .then(stream => {
      if (_state !== 'starting') { stream.getTracks().forEach(t => t.stop()); return; }
      const mime = _mime();
      let recorder;
      try {
        recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
      } catch (e) {
        stream.getTracks().forEach(t => t.stop());
        _fail('This browser cannot record audio: ' + e.message, showError);
        _resetButton();
        return;
      }
      _rec = { stream, recorder, chunks: [], mime: recorder.mimeType || mime, startedAt: Date.now() };
      recorder.ondataavailable = (e) => { if (e.data && e.data.size > 0 && _rec) _rec.chunks.push(e.data); };
      recorder.onstop = () => { _stopTracks(); _level(0); if (_rec) _finish(onFileCreated, showToast, showError); };
      try {
        const Ctx = globalThis.AudioContext || globalThis.webkitAudioContext;
        const ctx = new Ctx();
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 512;
        ctx.createMediaStreamSource(stream).connect(analyser);
        const data = new Uint8Array(analyser.fftSize);
        _rec.ctx = ctx;
        _rec.timer = setInterval(() => {
          analyser.getByteTimeDomainData(data);
          let peak = 0;
          for (let i = 0; i < data.length; i++) peak = Math.max(peak, Math.abs(data[i] - 128));
          _level(peak / 64);
        }, LEVEL_FRAME_MS);
      } catch (_) { /* meter only */ }
      recorder.start(1000);
      _setState('granted');
      _schedulePartial();
    })
    .catch(error => {
      if (error && error.name === 'NotAllowedError') _fail('Microphone permission denied. Allow it in the browser\'s site settings.', showError);
      else if (error && error.name === 'NotFoundError') _fail('No microphone found.', showError);
      else _fail('Microphone error: ' + ((error && error.message) || error), showError);
      _resetButton();
    });
}

export function stopRecording() {
  if (_state === 'starting') { _setState('cancel'); _resetButton(); return; }
  if (_state !== 'listening' || !_rec) { if (_state !== 'transcribing') _resetButton(); return; }
  _setState('stop');
  try { _rec.recorder.stop(); } catch (_) { _stopTracks(); _finish(_hooks.onFileCreated, _hooks.showToast, _hooks.showError); }
}

export function getIsRecording() {
  return _state === 'starting' || _state === 'listening';
}


let _holdBound = false;
function _bindHold() {
  if (_holdBound) return;
  const btn = _btn();
  if (!btn) return;
  _holdBound = true;
  btn.addEventListener('pointerdown', (e) => {
    if (micMode() !== 'hold' || btn.dataset.mode !== 'mic' || e.button > 0) return;
    e.preventDefault();
    btn.dataset.holding = '1';
    try { btn.setPointerCapture(e.pointerId); } catch (_) { /* no capture */ }
    btn.classList.add('recording');
    btn.dataset.mode = 'recording';
    startRecording(_hooks.onFileCreated, _hooks.showToast, _hooks.showError);
  });
  const release = () => {
    if (btn.dataset.holding !== '1') return;
    delete btn.dataset.holding;
    btn.dataset.holdReleased = String(Date.now());
    stopRecording();
  };
  btn.addEventListener('pointerup', release);
  btn.addEventListener('pointercancel', release);
}

/** True when a click right after a hold release should be ignored. */
export function swallowClick() {
  const btn = _btn();
  const t = btn && Number(btn.dataset.holdReleased || 0);
  return micMode() === 'hold' && (getIsRecording() || (t && Date.now() - t < 600));
}

/** Attach / toast / error callbacks for push to talk (no click to pass them). */
export function setHooks(onFileCreated, showToast, showError) {
  _hooks = { onFileCreated, showToast, showError };
}

export function init() {
  _state = 'idle';
  refreshSttProvider();
}

const voiceRecorderModule = {
  startRecording,
  stopRecording,
  getIsRecording,
  getState,
  getChoice,
  micMode,
  swallowClick,
  setHooks,
  init,
  refreshSttProvider,
  get _sttProvider() { return _sttProvider; },
  set _sttProvider(v) { _sttProvider = v; },
};

export default voiceRecorderModule;
