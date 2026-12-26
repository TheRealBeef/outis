import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { clamp } from '../ui/widgets/placement.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { trapTab } from '../ui/widgets/focusTrap.js';
import { openDriver, SPEEDS, STEP_FALLBACK_S } from './mediaDrivers.js';
import { boxFrom, composePoint, deliverPoint, pointTarget, secs, NOTE_MAX } from './mediaPoint.js';

const SWIPE_PX = 60;
const ZOOM_MIN = 0.25, ZOOM_MAX = 8;
let _open = null;

const _ib = (act, name, title, extra = '') =>
  `<button type="button" class="btn btn-ghost btn-sm btn-icon mv-btn" data-mv="${act}" title="${esc(title)}" aria-label="${esc(title)}"${extra}>${icon(name, { size: 16 })}</button>`;

function _shell(item) {
  const root = document.createElement('div');
  root.className = 'media-viewer';
  root.setAttribute('role', 'dialog');
  root.setAttribute('aria-modal', 'true');
  root.setAttribute('aria-label', `Media viewer: ${item.name || 'media'}`);
  root.tabIndex = -1;
  root.innerHTML = `
    <div class="mv-head">
      <span class="mv-title" title="${esc(item.name || '')}">${esc(item.name || 'Media')}</span>
      <span class="mv-kind" aria-live="polite"></span>
      <span class="mv-spacer"></span>
      <span class="mv-set" hidden>
        ${_ib('prev', 'chevron-left', 'Previous (Page Up)')}
        <span class="mv-pos" aria-live="polite"></span>
        ${_ib('next', 'chevron-right', 'Next (Page Down)')}
      </span>
      ${_ib('zoom-out', 'zoom-out', 'Zoom out (-)')}
      <button type="button" class="btn btn-ghost btn-sm mv-btn mv-zoom" data-mv="fit" title="Fit (0)">Fit</button>
      ${_ib('zoom-in', 'zoom-in', 'Zoom in (+)')}
      ${_ib('fullscreen', 'maximize', 'Fullscreen (F)', ' aria-pressed="false"')}
      ${_ib('close', 'x', 'Close (Esc)')}
    </div>
    <div class="mv-stage">
      <div class="mv-media"><svg class="mv-marks" aria-hidden="true"></svg></div>
      <div class="mv-msg" role="status"></div>
    </div>
    <div class="mv-bar mv-transport" hidden>
      ${_ib('play', 'play', 'Play (Space)', ' aria-pressed="false"')}
      ${_ib('replay', 'rotate-ccw', 'Replay from the start')}
      ${_ib('back', 'step-back', 'Previous frame (Left)')}
      ${_ib('fwd', 'step-forward', 'Next frame (Right)')}
      <input type="range" class="mv-scrub" min="0" max="1" step="0.001" value="0" aria-label="Position">
      <span class="mv-time">0.00 / 0.00 s</span>
      <select class="mv-speed" aria-label="Speed" title="Speed">
        ${SPEEDS.map(s => `<option value="${s}"${s === 1 ? ' selected' : ''}>${s}x</option>`).join('')}
      </select>
      ${_ib('loop', 'repeat', 'Loop', ' aria-pressed="false"')}
    </div>
    <div class="mv-bar mv-point">
      ${_ib('box', 'square-dashed', 'Draw a box on the frame', ' aria-pressed="false"')}
      ${_ib('arrow', 'move-up-right', 'Draw an arrow on the frame', ' aria-pressed="false"')}
      ${_ib('clear', 'eraser', 'Clear the marks')}
      <input type="text" class="styled-prompt-input mv-note" maxlength="${NOTE_MAX}" placeholder="What should the agent look at here?" aria-label="Note for the agent">
      <button type="button" class="btn btn-primary btn-sm mv-btn mv-send" data-mv="point" title="Put this frame, your marks and note in the chat's message box">${icon('send', { size: 14 })}<span>Point out to the agent</span></button>
      <span class="mv-count" aria-live="polite"></span>
    </div>
    <div class="mv-limit" hidden></div>`;
  return root;
}

/** Open the viewer on `item` (one of `set.items`, when given); resolves to the controller {root, driver, close, go}. */
export async function openMediaViewer(item, set = {}) {
  if (!item?.url) return null;
  const items = Array.isArray(set.items) && set.items.length > 1 ? set.items : [item];
  let index = Math.max(0, items.length > 1 ? (set.index ?? items.indexOf(item)) : 0);
  let loads = 0;
  if (_open) _open.close();
  const root = _shell(item);
  document.body.appendChild(root);
  const $ = (s) => root.querySelector(s);
  const stage = $('.mv-stage'), media = $('.mv-media'), marksSvg = $('.mv-marks'), msg = $('.mv-msg');
  const scrub = $('.mv-scrub'), timeEl = $('.mv-time'), playBtn = root.querySelector('[data-mv="play"]');
  const note = $('.mv-note'), countEl = $('.mv-count');
  const S = { drv: null, zoom: 1, px: 0, py: 0, tool: '', box: null, arrow: null, drawing: null, scrubbing: false,
    raf: 0, sent: 0, target: null, closed: false, sig: '' };
  const prevFocus = document.activeElement;

  const ctl = { root, get driver() { return S.drv; }, close, go };
  _open = ctl;
  const unEsc = registerEscapeLayer(() => close(), () => root.isConnected);
  const unTrap = trapTab(root, root);
  msg.textContent = 'Loading…';

  function close() {
    if (S.closed) return;
    S.closed = true;
    cancelAnimationFrame(S.raf);
    ro.disconnect();
    unEsc(); unTrap();
    document.removeEventListener('keydown', onKey, true);
    document.removeEventListener('fullscreenchange', onFs);
    if (document.fullscreenElement === root) document.exitFullscreen?.().catch(() => {});
    try { S.drv?.destroy(); } catch { /* gone */ }
    root.remove();
    if (_open === ctl) _open = null;
    try { prevFocus?.focus?.({ preventScroll: true }); } catch { /* detached */ }
  }

  function fitScale() {
    const d = S.drv;
    if (!d) return 1;
    const r = stage.getBoundingClientRect();
    return Math.max(0.01, Math.min((r.width - 16) / d.width, (r.height - 16) / d.height));
  }
  function place() {
    if (!S.drv) return;
    const s = fitScale() * S.zoom;
    media.style.transform = `translate(-50%, -50%) translate(${S.px}px, ${S.py}px) scale(${s})`;
    $('.mv-zoom').textContent = S.zoom === 1 ? 'Fit' : `${Math.round(S.zoom * 100)}%`;
    root.classList.toggle('mv-zoomed', S.zoom > 1);
  }
  function zoomBy(f) {
    S.zoom = clamp(S.zoom * f, ZOOM_MIN, ZOOM_MAX);
    if (S.zoom <= 1) { S.px = 0; S.py = 0; }
    place();
  }
  const ro = new ResizeObserver(() => place());
  ro.observe(stage);

  const step = () => {
    const d = S.drv;
    if (d?.frames && d.starts) return null;
    return d?.fps ? 1 / d.fps : STEP_FALLBACK_S;
  };
  function stepBy(dir) {
    const d = S.drv;
    if (!d?.seekable) return;
    d.pause();
    if (d.starts) {
      const i = clamp(d.frameAt(d.time) + dir, 0, d.starts.length - 1);
      d.seek(d.starts[i]);
    } else d.seek(d.time + dir * step());
  }
  function togglePlay() {
    const d = S.drv;
    if (!d?.duration) return;
    if (d.playing) d.pause(); else d.play();
  }
  function replay() {
    const d = S.drv;
    if (!d) return;
    if (d.replayOnly) { d.replay(); return; }
    d.seek(0); d.play();
  }
  function seekTo(t) { S.drv?.seekable && S.drv.seek(t); }

  function paintUi() {
    const d = S.drv;
    if (d && d.duration) {
      const t = d.time;
      const frame = d.starts ? ` · frame ${d.frameAt(t) + 1} / ${d.frames}` : '';
      const sig = `${t.toFixed(3)}|${d.playing}`;
      if (sig !== S.sig) {
        S.sig = sig;
        if (!S.scrubbing) scrub.value = String(t);
        timeEl.textContent = `${t.toFixed(2)} / ${secs(d.duration)}${frame}`;
        playBtn.innerHTML = icon(d.playing ? 'pause' : 'play', { size: 16 });
        playBtn.setAttribute('aria-pressed', d.playing ? 'true' : 'false');
        playBtn.title = d.playing ? 'Pause (Space)' : 'Play (Space)';
        playBtn.setAttribute('aria-label', playBtn.title);
      }
    }
    if (!S.closed) S.raf = requestAnimationFrame(paintUi);
  }

  function drawMarks() {
    const d = S.drv;
    if (!d) return;
    const parts = [];
    if (S.box) parts.push(`<rect class="mv-mark" x="${S.box[0]}" y="${S.box[1]}" width="${S.box[2]}" height="${S.box[3]}"/>`);
    if (S.arrow) {
      const [x1, y1, x2, y2] = S.arrow;
      const a = Math.atan2(y2 - y1, x2 - x1), h = Math.max(d.width, d.height) / 60;
      const p = (k) => `${x2 - h * Math.cos(a + k)},${y2 - h * Math.sin(a + k)}`;
      parts.push(`<line class="mv-mark" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/><polygon class="mv-mark mv-mark-head" points="${x2},${y2} ${p(-0.45)} ${p(0.45)}"/>`);
    }
    marksSvg.innerHTML = parts.join('');
    root.querySelector('[data-mv="clear"]').disabled = !(S.box || S.arrow);
  }
  function setTool(t) {
    S.tool = S.tool === t ? '' : t;
    for (const k of ['box', 'arrow']) root.querySelector(`[data-mv="${k}"]`).setAttribute('aria-pressed', S.tool === k ? 'true' : 'false');
    root.classList.toggle('mv-marking', !!S.tool);
    if (S.tool) S.drv?.pause();
  }
  function toMedia(e) {
    const r = media.getBoundingClientRect(), d = S.drv;
    return [(e.clientX - r.left) / r.width * d.width, (e.clientY - r.top) / r.height * d.height];
  }

  stage.addEventListener('pointerdown', (e) => {
    if (!S.drv || e.button > 0) return;
    if (S.tool) {
      const [x, y] = toMedia(e);
      S.drawing = { x, y };
      stage.setPointerCapture?.(e.pointerId);
      e.preventDefault();
    } else if (S.zoom > 1) {
      S.drawing = { pan: true, sx: e.clientX - S.px, sy: e.clientY - S.py };
      stage.setPointerCapture?.(e.pointerId);
    } else if (items.length > 1) S.drawing = { swipe: true, sx: e.clientX, sy: e.clientY };
  });
  stage.addEventListener('pointermove', (e) => {
    const g = S.drawing;
    if (!g || g.swipe) return;
    if (g.pan) { S.px = e.clientX - g.sx; S.py = e.clientY - g.sy; place(); return; }
    const [x, y] = toMedia(e), d = S.drv;
    if (S.tool === 'box') S.box = boxFrom(g.x, g.y, x, y, d.width, d.height) || S.box;
    else S.arrow = [g.x, g.y, clamp(x, 0, d.width), clamp(y, 0, d.height)].map(Math.round);
    drawMarks();
  });
  const endDraw = () => { S.drawing = null; };
  stage.addEventListener('pointerup', (e) => {
    const g = S.drawing;
    S.drawing = null;
    if (!g?.swipe) return;
    const dx = e.clientX - g.sx;
    if (Math.abs(dx) > SWIPE_PX && Math.abs(dx) > 2 * Math.abs(e.clientY - g.sy)) go(dx < 0 ? 1 : -1);
  });
  stage.addEventListener('pointercancel', endDraw);
  stage.addEventListener('wheel', (e) => {
    if (!S.drv) return;
    e.preventDefault();
    zoomBy(e.deltaY < 0 ? 1.15 : 1 / 1.15);
  }, { passive: false });

  async function pointOut() {
    const d = S.drv;
    if (!d) return;
    const text = note.value.trim();
    if (!S.box && !S.arrow && !text) {
      window.uiModule?.showToast?.('Draw a box or an arrow, or type a note first');
      return;
    }
    d.pause();
    const sendBtn = $('.mv-send');
    sendBtn.disabled = true;
    try {
      const target = await pointTarget(item.origin || '', S.target);
      if (!target) return;
      S.target = target;
      const pt = await composePoint(d, item, { box: S.box, arrow: S.arrow, note: text, n: S.sent + 1 });
      const got = await deliverPoint(pt);
      if (!got.ok) {
        window.uiModule?.showToast?.(got.why === 'images' ? 'That message already holds as many pictures as it can carry; send it first'
          : 'That message already holds 8 items; send it first');
        return;
      }
      S.sent += 1;
      S.box = null; S.arrow = null; note.value = '';
      drawMarks();
      countEl.textContent = `${S.sent} in the message`;
      window.uiModule?.showToast?.(`Frame added to ${target.name || 'the message box'}: it goes with your next message`
        + (got.dropped ? ' (no close-up: the message is near its picture limit)' : ''));
    } catch (err) {
      window.uiModule?.showError?.('Could not point it out: ' + (err?.message || err));
    } finally { sendBtn.disabled = false; }
  }

  function toggleFs() {
    if (document.fullscreenElement === root) { document.exitFullscreen?.().catch(() => {}); return; }
    const p = root.requestFullscreen?.();
    if (p?.catch) p.catch(() => window.uiModule?.showToast?.('Fullscreen is not allowed here'));
  }
  function onFs() {
    const on = document.fullscreenElement === root;
    const b = root.querySelector('[data-mv="fullscreen"]');
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
    b.innerHTML = icon(on ? 'minimize' : 'maximize', { size: 16 });
    b.title = on ? 'Exit fullscreen (F)' : 'Fullscreen (F)';
    b.setAttribute('aria-label', b.title);
    requestAnimationFrame(place);
  }
  document.addEventListener('fullscreenchange', onFs);

  root.addEventListener('click', (e) => {
    const b = e.target.closest('[data-mv]');
    if (!b || b.disabled) return;
    const act = b.dataset.mv;
    if (act === 'close') close();
    else if (act === 'prev') go(-1);
    else if (act === 'next') go(1);
    else if (act === 'play') togglePlay();
    else if (act === 'replay') replay();
    else if (act === 'back') stepBy(-1);
    else if (act === 'fwd') stepBy(1);
    else if (act === 'loop') {
      const on = b.getAttribute('aria-pressed') !== 'true';
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      S.drv?.setLoop(on);
    } else if (act === 'zoom-in') zoomBy(1.25);
    else if (act === 'zoom-out') zoomBy(0.8);
    else if (act === 'fit') { S.zoom = 1; S.px = 0; S.py = 0; place(); }
    else if (act === 'fullscreen') toggleFs();
    else if (act === 'box' || act === 'arrow') setTool(act);
    else if (act === 'clear') { S.box = null; S.arrow = null; drawMarks(); }
    else if (act === 'point') pointOut();
  });
  scrub.addEventListener('input', () => { S.scrubbing = true; S.drv?.pause(); seekTo(Number(scrub.value)); });
  scrub.addEventListener('change', () => { S.scrubbing = false; });
  $('.mv-speed').addEventListener('change', (e) => S.drv?.setRate(Number(e.target.value)));
  note.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); pointOut(); } });

  function onKey(e) {
    if (!root.isConnected || e.defaultPrevented) return;
    if (document.querySelector('.styled-confirm-overlay, #chat-picker')) return;
    const tag = (e.target?.tagName || '').toLowerCase();
    if ((tag === 'input' && e.target.type !== 'range') || tag === 'textarea' || tag === 'select') return;
    const k = e.key;
    let done = true;
    if (k === ' ' && tag !== 'button') togglePlay();
    else if ((k === 'ArrowLeft' || k === 'ArrowRight') && tag !== 'input') {
      const dir = k === 'ArrowLeft' ? -1 : 1;
      if (e.shiftKey && S.drv?.seekable) { S.drv.pause(); S.drv.seek(S.drv.time + dir); }
      else if (S.drv?.seekable) stepBy(dir);
      else go(dir);
    } else if (k === 'PageUp' || k === 'PageDown') go(k === 'PageUp' ? -1 : 1); else if (k === 'Home') seekTo(0);
    else if (k === 'End') seekTo(S.drv?.duration || 0);
    else if (k === 'f' || k === 'F') toggleFs();
    else if (k === '+' || k === '=') zoomBy(1.25);
    else if (k === '-') zoomBy(0.8);
    else if (k === '0') { S.zoom = 1; S.px = 0; S.py = 0; place(); }
    else done = false;
    if (done) { e.preventDefault(); e.stopPropagation(); } else if (k !== 'Tab' && k !== 'Escape') e.stopPropagation();
  }
  document.addEventListener('keydown', onKey, true);
  root.focus({ preventScroll: true });

  /** Another file of the set, in the same overlay (fullscreen and focus stay). Ends don't wrap. */
  function go(dir) {
    const to = clamp(index + dir, 0, items.length - 1);
    if (to === index || S.closed) return null;
    index = to;
    item = items[index];
    return load();
  }

  function paintSet() {
    if (items.length < 2) return;
    $('.mv-set').hidden = false;
    $('.mv-pos').textContent = `${index + 1} / ${items.length}`;
    root.querySelector('[data-mv="prev"]').disabled = index === 0;
    root.querySelector('[data-mv="next"]').disabled = index === items.length - 1;
  }

  async function load() {
  const run = ++loads;
  cancelAnimationFrame(S.raf);
  if (S.drv) { const old = S.drv; S.drv = null; try { old.destroy(); } catch { /* gone */ } old.el?.remove?.(); }
  Object.assign(S, { zoom: 1, px: 0, py: 0, box: null, arrow: null, drawing: null, sig: '' });
  marksSvg.innerHTML = '';
  $('.mv-transport').hidden = true;
  $('.mv-limit').hidden = true;
  const title = $('.mv-title');
  title.textContent = item.name || 'Media'; title.title = item.name || '';
  root.setAttribute('aria-label', `Media viewer: ${item.name || 'media'}`);
  $('.mv-kind').textContent = '';
  msg.textContent = 'Loading…';
  paintSet();
  let drv;
  try {
    drv = await openDriver(item, media);
  } catch (err) {
    if (run === loads) msg.textContent = `Could not open: ${err?.message || err}`;
    return ctl;
  }
  if (S.closed || run !== loads) { drv.destroy(); drv.el?.remove?.(); return ctl; }
  S.drv = drv;
  const d = S.drv;
  if (d.el.parentNode !== media) media.insertBefore(d.el, marksSvg);  // never move a frame: it would reload
  media.style.width = `${d.width}px`;
  media.style.height = `${d.height}px`;
  marksSvg.setAttribute('viewBox', `0 0 ${d.width} ${d.height}`);
  msg.textContent = '';
  root.dataset.kind = d.kind;
  const kindWord = { svg: 'SVG animation', raster: 'Animation', 'raster-plain': 'Animation', video: 'Video', still: 'Image' }[d.kind] || '';
  $('.mv-kind').textContent = [d.duration ? `${kindWord} · ${secs(d.duration)}` : (d.kind === 'svg' ? 'SVG' : kindWord),
    `${d.width} x ${d.height}`].filter(Boolean).join(' · ');
  if (d.duration || d.replayOnly) {
    $('.mv-transport').hidden = false;
    scrub.max = String(d.duration || 0);
    scrub.step = String(d.starts ? 0.001 : (step() || STEP_FALLBACK_S) / 4);
    for (const k of ['back', 'fwd']) root.querySelector(`[data-mv="${k}"]`).disabled = !d.seekable;
    scrub.disabled = !d.seekable;
    $('.mv-speed').disabled = !d.seekable;
    root.querySelector('[data-mv="play"]').disabled = !d.seekable;
    root.querySelector('[data-mv="loop"]').disabled = !d.seekable;
  }
  if (d.note) { const l = $('.mv-limit'); l.textContent = d.note; l.hidden = false; }
  drawMarks();
  place();
  const reduce = !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  if (d.duration && !reduce && item.autoplay !== false) d.play();
  S.raf = requestAnimationFrame(paintUi);
  return ctl;
  }
  return load();
}

/** The open viewer's controller, or null. */
export function openViewer() { return _open; }

if (typeof window !== 'undefined') window.mediaViewer = { open: openMediaViewer, current: openViewer };
