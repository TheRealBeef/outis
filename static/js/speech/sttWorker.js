const ROUTE = '/api/speech/assets';
let _tf = null;
let _asr = null;
let _key = '';

async function runtime() {
  if (_tf) return _tf;
  const origin = self.location.origin;
  const tf = await import(`${origin}${ROUTE}/runtime/transformers.min.js`);
  tf.env.allowRemoteModels = false;
  tf.env.allowLocalModels = true;
  tf.env.localModelPath = `${ROUTE}/models/`;
  tf.env.useBrowserCache = true;
  const wasm = tf.env.backends && tf.env.backends.onnx && tf.env.backends.onnx.wasm;
  if (wasm) {
    wasm.wasmPaths = `${origin}${ROUTE}/runtime/`;
    wasm.numThreads = 1;
    wasm.proxy = false;
  }
  _tf = tf;
  return tf;
}

function post(msg) { self.postMessage(msg); }

const _files = new Map();
const _fetch = self.fetch.bind(self);
self.fetch = async (input, init) => {
  const url = new URL(typeof input === 'string' ? input : input.url, self.location.href);
  if (url.origin !== self.location.origin) throw new TypeError(`Blocked: speech files load only from this server (${url.origin})`);
  const res = await _fetch(input, init);
  if (!url.pathname.startsWith(ROUTE) || !res.ok || !res.body) return res;
  const total = Number(res.headers.get('content-length')) || 0;
  _files.set(url.pathname, [0, total]);
  let loaded = 0;
  const counter = new TransformStream({
    transform(chunk, ctrl) {
      loaded += chunk.byteLength;
      _files.set(url.pathname, [loaded, total]);
      let l = 0, t = 0;
      _files.forEach(([a, b]) => { l += a; t += b; });
      post({ type: 'progress', file: url.pathname.split('/').pop(), loaded: l, total: t });
      ctrl.enqueue(chunk);
    },
  });
  return new Response(res.body.pipeThrough(counter), { status: res.status, statusText: res.statusText, headers: res.headers });
};

let _loading = null;

function load(model, backend) {
  const key = `${model}|${backend}`;
  if (_asr && _key === key) return Promise.resolve(backend);
  if (_loading && _loading.key === key) return _loading.promise;
  const promise = _load(model, backend).finally(() => { if (_loading && _loading.promise === promise) _loading = null; });
  _loading = { key, promise };
  return promise;
}

async function _load(model, backend) {
  const tf = await runtime();
  try {
    _asr = await tf.pipeline('automatic-speech-recognition', model, { device: backend, dtype: 'q8' });
  } catch (err) {
    if (backend !== 'webgpu') throw err;
    // WebGPU adapter refused: same files on WebAssembly
    _asr = await tf.pipeline('automatic-speech-recognition', model, { device: 'wasm', dtype: 'q8' });
    backend = 'wasm';
  }
  _key = `${model}|${backend}`;
  return backend;
}

self.onmessage = async (e) => {
  const msg = e.data || {};
  try {
    if (msg.type === 'load') {
      const backend = await load(msg.model, msg.backend || 'wasm');
      post({ type: 'ready', backend });
    } else if (msg.type === 'run') {
      if (!_asr) await load(msg.model, msg.backend || 'wasm');
      const opts = { chunk_length_s: 30, stride_length_s: 5 };
      if (msg.language && /whisper/.test(msg.model || '')) { opts.language = msg.language; opts.task = 'transcribe'; }
      const out = await _asr(msg.audio, opts);
      const text = Array.isArray(out) ? out.map(o => o.text).join(' ') : (out && out.text) || '';
      post({ type: 'result', id: msg.id, text: text.trim() });
    }
  } catch (err) {
    post({ type: 'error', id: msg.id, message: String((err && err.message) || err) });
  }
};
