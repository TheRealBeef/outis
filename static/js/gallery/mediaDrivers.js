import { throwIfNotOk } from '../ui/boot/http.js';
import { clamp } from '../ui/widgets/placement.js';


export const STEP_FALLBACK_S = 1 / 30;
export const SPEEDS = [0.25, 0.5, 1, 2];
const SVG_MAX_BYTES = 16 * 1024 * 1024;
const RASTER_MAX_FRAMES = 2000;
const SVG_FRAME_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:";

/** Kind from mime / name / url: 'svg' | 'video' | 'raster'. */
export function mediaKind({ mime = '', name = '', url = '' } = {}) {
  const m = String(mime || '').toLowerCase();
  let u = String(url || '');
  try { u = decodeURIComponent(u); } catch { /* raw */ }
  const n = `${name || ''} ${u}`.toLowerCase();
  if (m === 'image/svg+xml' || /\.svg\b/.test(n)) return 'svg';
  if (m.startsWith('video/') || /\.(mp4|webm|mov|m4v|ogv)\b/.test(n)) return 'video';
  return 'raster';
}

/** Natural size of SVG text: width / height attributes, else the viewBox, else 800 x 600. */
export function svgSize(text) {
  const head = (String(text || '').match(/<svg\b[^>]*>/i) || [''])[0];
  const attr = (k) => { const m = head.match(new RegExp(`\\s${k}\\s*=\\s*["']\\s*([\\d.]+)(px)?\\s*["']`, 'i')); return m ? parseFloat(m[1]) : 0; };
  let w = attr('width'), h = attr('height');
  const vb = head.match(/\sviewBox\s*=\s*["']\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)/i);
  if (vb && (!w || !h)) {
    const vw = parseFloat(vb[1]), vh = parseFloat(vb[2]);
    if (w && !h) h = w * vh / vw;
    else if (h && !w) w = h * vw / vh;
    else { w = vw; h = vh; }
  }
  return { width: Math.round(w) || 800, height: Math.round(h) || 600 };
}

/** srcdoc of the SVG frame: own CSP (no scripts, no outside loads), the SVG filling the page. */
export function svgFrameDoc(text) {
  const svg = String(text || '').replace(/^\s*<\?xml[^>]*\?>/i, '').replace(/<!DOCTYPE[^>]*>/i, '');
  return `<!DOCTYPE html><html><head><meta http-equiv="Content-Security-Policy" content="${SVG_FRAME_CSP}">`
    + '<style>html,body{margin:0;height:100%;overflow:hidden;background:transparent}'
    + 'body>svg{display:block;width:100%;height:100%}</style></head><body>' + svg + '</body></html>';
}

function _smil(svg) {
  return svg ? [...svg.querySelectorAll('animate, animateTransform, animateMotion, set')] : [];
}

/** Length (s) of a frame document's animations: one pass of each (finite repeats counted). */
export function animLength(doc) {
  let end = 0;
  for (const a of doc.getAnimations()) {
    const t = a.effect?.getComputedTiming?.();
    if (!t) continue;
    const per = Number(t.duration) || 0;
    const reps = Number.isFinite(t.iterations) ? t.iterations : 1;
    end = Math.max(end, ((Number(t.delay) || 0) + per * reps) / 1000);
  }
  for (const s of _smil(doc.querySelector('svg'))) {
    try {
      const d = s.getSimpleDuration();
      const rep = Number(s.getAttribute('repeatCount'));
      end = Math.max(end, (s.getStartTime() || 0) + d * (Number.isFinite(rep) && rep > 0 ? rep : 1));
    } catch { /* indefinite */ }
  }
  return end;
}

/** Put a frame document's animations at t seconds, paused. */
export function seekDoc(doc, t) {
  for (const a of doc.getAnimations()) {
    if (a.playState !== 'paused') a.pause();
    a.currentTime = t * 1000;
  }
  const svg = doc.querySelector('svg');
  if (svg && _smil(svg).length && svg.pauseAnimations) {
    svg.pauseAnimations();
    svg.setCurrentTime(t);
  }
}

const _SMIL_PROPS = new Set(['fill', 'stroke', 'opacity', 'fill-opacity', 'stroke-opacity', 'stroke-width',
  'stroke-dashoffset', 'stroke-dasharray', 'visibility', 'display', 'stop-color', 'stop-opacity', 'color']);

/** Write a paused frame document's animated state into the markup (CSS: commitStyles; SMIL: animVal / computed
 *  style / CTM), drop the animations; returns the SVG text of that frame. */
export function bakeDoc(doc) {
  const svg = doc.querySelector('svg');
  if (!svg) return '';
  const view = doc.defaultView;
  const baked = [];
  for (const s of _smil(svg)) {
    const el = s.targetElement || s.parentElement;
    if (!el) continue;
    const tag = s.localName;
    if (tag === 'animateMotion') {
      const p = el.parentElement;
      try {
        const m = p.getCTM().inverse().multiply(el.getCTM());
        baked.push([el, 'transform', `matrix(${m.a} ${m.b} ${m.c} ${m.d} ${m.e} ${m.f})`]);
      } catch { /* not rendered */ }
      continue;
    }
    const name = s.getAttribute('attributeName') || '';
    if (!name) continue;
    const anim = el[name];
    if (name === 'transform' && anim?.animVal) {
      const m = anim.animVal.consolidate?.()?.matrix;
      baked.push([el, 'transform', m ? `matrix(${m.a} ${m.b} ${m.c} ${m.d} ${m.e} ${m.f})` : '']);
    } else if (anim && anim.animVal !== undefined) {
      const v = anim.animVal;
      baked.push([el, name, typeof v === 'object' && v !== null ? String(v.valueAsString ?? v.value ?? '') : String(v)]);
    } else if (_SMIL_PROPS.has(name)) {
      baked.push([el, name, view.getComputedStyle(el).getPropertyValue(name)]);
    } else if (name === 'href' || name === 'xlink:href') {
      baked.push([el, 'href', el.href?.animVal ?? el.getAttribute('href') ?? '']);
    }
  }
  for (const a of doc.getAnimations()) {
    try { a.commitStyles(); } catch { /* target gone */ }
  }
  for (const [el, k, v] of baked) {
    if (v === '') el.removeAttribute(k); else el.setAttribute(k, v);
  }
  for (const s of _smil(svg)) s.remove();
  const stop = doc.createElementNS('http://www.w3.org/2000/svg', 'style');
  stop.textContent = '*{animation:none!important;transition:none!important}';
  svg.appendChild(stop);
  for (const a of doc.getAnimations()) a.cancel();
  return new XMLSerializer().serializeToString(svg);
}

function _canvas(w, h) {
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(w));
  c.height = Math.max(1, Math.round(h));
  return c;
}

function _loadImg(src) {
  return new Promise((resolve, reject) => {
    const im = new Image();
    im.onload = () => resolve(im);
    im.onerror = () => reject(new Error('image failed'));
    im.src = src;
  });
}

/** Canvas of SVG text drawn at w x h. */
export async function svgTextToCanvas(text, w, h) {
  const url = URL.createObjectURL(new Blob([text], { type: 'image/svg+xml' }));
  try {
    const im = await _loadImg(url);
    const c = _canvas(w, h);
    c.getContext('2d').drawImage(im, 0, 0, c.width, c.height);
    return c;
  } finally { URL.revokeObjectURL(url); }
}

function _clock(drv) {
  let raf = 0, last = 0;
  const tick = (now) => {
    if (!drv.playing) return;
    const dt = last ? (now - last) / 1000 : 0;
    last = now;
    let t = drv.time + dt * drv.rate;
    if (t >= drv.duration) {
      if (drv.loop) t = drv.duration > 0 ? t % drv.duration : 0;
      else { t = drv.duration; drv.playing = false; }
    }
    drv._show(t);
    if (drv.playing) raf = requestAnimationFrame(tick);
  };
  drv.play = () => {
    if (!drv.duration) return;
    if (drv.time >= drv.duration - 1e-6) drv._show(0);
    drv.playing = true; last = 0;
    cancelAnimationFrame(raf); raf = requestAnimationFrame(tick);
  };
  drv.pause = () => { drv.playing = false; cancelAnimationFrame(raf); };
  drv.seek = (t) => drv._show(clamp(Number(t) || 0, 0, drv.duration || 0));
  drv.setRate = (r) => { drv.rate = Number(r) || 1; };
  drv.setLoop = (on) => { drv.loop = !!on; };
  const destroy = drv.destroy;
  drv.destroy = () => { drv.pause(); destroy?.(); };
}

/** SVG driver. `host` gets the frame (it must be in the page for the frame to load). */
export async function svgDriver(url, host) {
  const res = await fetch(url, { credentials: 'same-origin' });
  await throwIfNotOk(res, 'could not load');
  const text = await res.text();
  if (text.length > SVG_MAX_BYTES) throw new Error('SVG too big to play here');
  const { width, height } = svgSize(text);
  const doc = svgFrameDoc(text);
  const fr = await new Promise((resolve, reject) => {
    const f = document.createElement('iframe');
    f.setAttribute('sandbox', 'allow-same-origin');  // no allow-scripts: the SVG's scripts / handlers never run
    f.setAttribute('tabindex', '-1');
    f.setAttribute('aria-hidden', 'true');
    f.className = 'mv-svg-frame';
    f.style.width = `${width}px`;
    f.style.height = `${height}px`;
    f.addEventListener('load', () => resolve(f), { once: true });
    f.addEventListener('error', () => reject(new Error('frame failed')), { once: true });
    f.srcdoc = doc;
    host.prepend(f);
  });
  const fdoc = fr.contentDocument;
  if (!fdoc) throw new Error('SVG frame not readable');
  const inner = _rasterInside(fdoc);
  const duration = animLength(fdoc);
  if (!duration && inner) {
    fr.remove();
    return rasterDriver(inner.url, host, { mime: inner.mime, name: 'inner' });
  }
  const drv = {
    kind: 'svg', el: fr, width, height, duration, fps: null, frames: 0, seekable: duration > 0, note: '',
    time: 0, playing: false, rate: 1, loop: false, doc,
    _show(t) { drv.time = t; seekDoc(fdoc, t); },
    frameAt: () => null,
    async grab({ probe = null } = {}) {
      const g = await new Promise((resolve, reject) => {
        const f = document.createElement('iframe');
        f.setAttribute('sandbox', 'allow-same-origin');
        f.setAttribute('aria-hidden', 'true');
        f.style.cssText = `position:fixed;left:-${width + 50}px;top:0;width:${width}px;height:${height}px;border:0;visibility:hidden`;
        f.addEventListener('load', () => resolve(f), { once: true });
        f.addEventListener('error', () => reject(new Error('frame failed')), { once: true });
        f.srcdoc = doc;
        document.body.appendChild(f);
      });
      try {
        seekDoc(g.contentDocument, drv.time);
        await new Promise(r => requestAnimationFrame(() => r()));
        const text2 = bakeDoc(g.contentDocument);
        let probed = null;
        if (probe) {
          await new Promise(r => requestAnimationFrame(() => r()));
          try { probed = probe(g.contentDocument); } catch { probed = null; }
        }
        const c = await svgTextToCanvas(text2, width, height);
        c.probed = probed;
        return c;
      } finally { g.remove(); }
    },
    destroy() { fr.remove(); },
  };
  _clock(drv);
  drv._show(0);
  return drv;
}

function _rasterInside(fdoc) {
  const imgs = fdoc.querySelectorAll('svg image');
  for (const im of imgs) {
    const href = im.getAttribute('href') || im.getAttribute('xlink:href') || '';
    const m = href.match(/^data:(image\/(?:webp|gif|png));base64,/i);
    if (m) return { url: href, mime: m[1].toLowerCase() };
  }
  return null;
}

async function _bytes(url) {
  if (url.startsWith('data:')) {
    const b64 = url.slice(url.indexOf(',') + 1);
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return { data: out, type: (url.match(/^data:([^;,]+)/) || [])[1] || '' };
  }
  const res = await fetch(url, { credentials: 'same-origin' });
  await throwIfNotOk(res, 'could not load');
  const blob = await res.blob();
  return { data: new Uint8Array(await blob.arrayBuffer()), type: blob.type };
}

/** Raster driver: ImageDecoder frames (seek / step / grab), else an <img> that plays and replays only. */
export async function rasterDriver(url, host, { mime = '' } = {}) {
  const { data, type } = await _bytes(url);
  const kindType = (mime || type || '').toLowerCase();
  if (kindType.startsWith('video/')) return videoDriver(url, host);
  if (kindType === 'image/svg+xml') return svgDriver(url, host);
  const Dec = window.ImageDecoder;
  let ok = false;
  try { ok = !!Dec && kindType.startsWith('image/') && await Dec.isTypeSupported(kindType); } catch { ok = false; }
  if (ok) {
    const dec = new Dec({ data, type: kindType });
    await dec.tracks.ready;
    await dec.completed;
    const count = Math.min(dec.tracks.selectedTrack?.frameCount || 1, RASTER_MAX_FRAMES);
    if (count > 1) return _decoded(dec, count, host);
    dec.close();
  }
  return _plainImg(url, host, data, kindType, !!Dec);
}

async function _decoded(dec, count, host) {
  const starts = [];
  let t = 0, width = 0, height = 0;
  for (let i = 0; i < count; i++) {
    const { image } = await dec.decode({ frameIndex: i });
    if (!i) { width = image.displayWidth; height = image.displayHeight; }
    starts.push(t);
    t += (image.duration || 100000) / 1e6;
    image.close();
  }
  const duration = t;
  const canvas = _canvas(width, height);
  canvas.className = 'mv-raster';
  host.prepend(canvas);
  const ctx = canvas.getContext('2d');
  let shown = -1, want = 0, busy = false;
  const frameAt = (s) => {
    let lo = 0, hi = starts.length - 1;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (starts[mid] <= s + 1e-9) lo = mid; else hi = mid - 1; }
    return lo;
  };
  const paint = async () => {
    if (busy) return;
    busy = true;
    try {
      while (shown !== want) {
        const i = want;
        const { image } = await dec.decode({ frameIndex: i });
        ctx.clearRect(0, 0, width, height);
        ctx.drawImage(image, 0, 0, width, height);
        image.close();
        shown = i;
      }
    } finally { busy = false; }
  };
  const avg = duration / count;
  const drv = {
    kind: 'raster', el: canvas, width, height, duration, fps: avg > 0 ? 1 / avg : null, frames: count, starts,
    seekable: true, note: '', time: 0, playing: false, rate: 1, loop: false,
    _show(s) { drv.time = s; want = frameAt(s); paint(); },
    frameAt,
    async grab() {
      await paint();
      const c = _canvas(width, height);
      c.getContext('2d').drawImage(canvas, 0, 0);
      return c;
    },
    destroy() { canvas.remove(); try { dec.close(); } catch { /* closed */ } },
  };
  _clock(drv);
  drv._show(0);
  return drv;
}

async function _plainImg(url, host, data, type, hasDecoder) {
  const blobUrl = URL.createObjectURL(new Blob([data], { type: type || 'image/png' }));
  const im = await _loadImg(blobUrl);
  im.className = 'mv-raster';
  im.alt = '';
  im.draggable = false;
  host.prepend(im);
  const animated = /gif|webp|png/.test(type) && !hasDecoder;
  const width = im.naturalWidth, height = im.naturalHeight;
  const drv = {
    kind: animated ? 'raster-plain' : 'still', el: im, width, height, duration: 0, fps: null, frames: 0,
    seekable: false, replayOnly: animated,
    note: animated ? 'Frame controls need a browser that decodes frames (ImageDecoder): play and replay only.' : '',
    time: 0, playing: animated, rate: 1, loop: true,
    play() {}, pause() {}, seek() {}, setRate() {}, setLoop() {}, frameAt: () => null,
    replay() {
      const n = drv.el.cloneNode();
      n.src = blobUrl;
      drv.el.replaceWith(n);
      drv.el = n;
    },
    async grab() {
      const c = _canvas(width, height);
      c.getContext('2d').drawImage(drv.el, 0, 0, width, height);
      return c;
    },
    destroy() { drv.el.remove(); URL.revokeObjectURL(blobUrl); },
  };
  return drv;
}

/** Video driver: native element, custom controls (frame step 1/30 s: the frame rate is not readable). */
export async function videoDriver(url, host) {
  const v = document.createElement('video');
  v.className = 'mv-video';
  v.preload = 'auto';
  v.playsInline = true;
  v.muted = false;
  v.src = url;
  host.prepend(v);
  await new Promise((resolve, reject) => {
    if (v.readyState >= 1) { resolve(); return; }
    v.addEventListener('loadedmetadata', resolve, { once: true });
    v.addEventListener('error', () => reject(new Error('video failed to load')), { once: true });
  });
  if (!Number.isFinite(v.duration)) {
    await new Promise((resolve) => {
      const done = () => { v.removeEventListener('durationchange', check); resolve(); };
      const check = () => { if (Number.isFinite(v.duration)) done(); };
      v.addEventListener('durationchange', check);
      setTimeout(done, 3000);
      v.currentTime = 1e7;
    });
    v.currentTime = 0;
  }
  const drv = {
    kind: 'video', el: v, width: v.videoWidth || 640, height: v.videoHeight || 360,
    duration: Number.isFinite(v.duration) ? v.duration : 0, fps: null, frames: 0, seekable: true, note: '',
    get time() { return v.currentTime; },
    get playing() { return !v.paused && !v.ended; },
    rate: 1, loop: false,
    play() { if (v.ended) v.currentTime = 0; return v.play().catch(() => {}); },
    pause() { v.pause(); },
    seek(t) { v.currentTime = clamp(Number(t) || 0, 0, drv.duration || 0); },
    setRate(r) { drv.rate = Number(r) || 1; v.playbackRate = drv.rate; },
    setLoop(on) { drv.loop = !!on; v.loop = drv.loop; },
    frameAt: () => null,
    async grab() {
      const c = _canvas(drv.width, drv.height);
      c.getContext('2d').drawImage(v, 0, 0, c.width, c.height);
      return c;
    },
    destroy() { v.pause(); v.removeAttribute('src'); v.load(); v.remove(); },
  };
  return drv;
}

/** Driver for a media item {url, mime, name}. */
export function openDriver(item, host) {
  const kind = mediaKind(item);
  if (kind === 'svg') return svgDriver(item.url, host);
  if (kind === 'video') return videoDriver(item.url, host);
  return rasterDriver(item.url, host, { mime: item.mime });
}
