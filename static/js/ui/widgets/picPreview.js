import { esc } from './escape.js';
import { placeNear } from './placement.js';
import { registerEscapeLayer } from '../window/escMenuStack.js';

const HOVER_MS = 220;
const V = { el: null, from: null, timer: 0, title: null, unEsc: null, gone: null, pressed: null };

/** Size of a `w` x `h` picture inside `max` [w, h]; never enlarged, no side under half the box height. */
function fitBox(w, h, [mw, mh]) {
  const s = Math.min(mw / w, mh / h, 1);
  const min = Math.min(mh / 2, w, h);
  return [Math.min(mw, Math.max(min, w * s)), Math.min(mh, Math.max(min, h * s))].map(Math.round);
}

/** `<img>` of `pic` {url, width?, height?} in its own shape within `max`, with the larger preview on hover.
 * Without a known size the class's CSS limits hold. */
export function picHtml(pic, { max, cls = '', alt = '', title = '', preview = true } = {}) {
  const known = pic.width > 0 && pic.height > 0;
  const [w, h] = known ? fitBox(pic.width, pic.height, max) : [];
  return `<img class="${cls}" src="${esc(pic.url)}" alt="${esc(alt)}"${title ? ` title="${esc(title)}"` : ''}${known ? ` style="width:${w}px;height:${h}px"` : ''}${preview ? ` data-pic-preview="${esc(pic.url)}"` : ''} loading="lazy">`;
}

function hidePicPreview() {
  clearTimeout(V.timer);
  V.unEsc?.();
  V.gone?.disconnect();
  if (V.title != null) V.from?.setAttribute('title', V.title);
  V.el?.remove();
  Object.assign(V, { el: null, from: null, title: null, unEsc: null, gone: null });
}

function _show(from) {
  const img = new Image();
  img.alt = '';
  img.addEventListener('load', () => {
    if (V.from !== from || !from.isConnected) return;
    const el = document.createElement('div');
    el.className = 'pic-preview';
    el.setAttribute('aria-hidden', 'true');
    el.append(img);
    V.title = from.getAttribute('title');
    if (V.title) {
      const words = document.createElement('div');
      words.textContent = V.title;
      el.append(words);
    }
    if (V.title != null) from.removeAttribute('title');
    document.body.append(el);
    V.el = el;
    placeNear(from, el, { side: 'right', align: 'center', gap: 8 });
    V.unEsc = registerEscapeLayer(hidePicPreview, () => !!V.el);
    V.gone = new ResizeObserver(() => { if (!from.isConnected) hidePicPreview(); });
    V.gone.observe(from);
  });
  img.src = from.dataset.picPreview;
}

function _arm(from, still) {
  if (from === V.from) return;
  hidePicPreview();
  V.from = from;
  V.timer = setTimeout(() => { if (still()) _show(from); else hidePicPreview(); }, HOVER_MS);
}

document.addEventListener('pointerover', (e) => {
  if (e.pointerType !== 'mouse') return;
  if (V.pressed && Math.hypot(e.clientX - V.pressed[0], e.clientY - V.pressed[1]) < 12) return;  // redrawn under a click
  V.pressed = null;
  const from = e.target.closest?.('[data-pic-preview]');
  if (from) _arm(from, () => from.matches(':hover'));
});
document.addEventListener('pointerout', (e) => {
  if (V.from && V.from.contains(e.target) && !V.from.contains(e.relatedTarget)) hidePicPreview();
});
document.addEventListener('focusin', (e) => {
  const at = e.target;
  if (!at.matches?.(':focus-visible')) return;
  const from = at.closest('[data-pic-preview]') || (at.matches('[data-pic-owner]') ? at.querySelector('[data-pic-preview]') : null);
  if (from) _arm(from, () => at.contains(document.activeElement));
  else hidePicPreview();
});
document.addEventListener('focusout', () => hidePicPreview());
document.addEventListener('scroll', () => { if (V.el) hidePicPreview(); }, { capture: true, passive: true });
document.addEventListener('pointerdown', (e) => { hidePicPreview(); V.pressed = [e.clientX, e.clientY]; }, true);
window.addEventListener('blur', () => hidePicPreview());
