import Storage from '../boot/storage.js';
import { cowSvg } from '../theme/branding.js';
import { clamp } from './placement.js';

const COW_KEY = 'outis-toast-cow';
const TAIL = 10;
const TAIL_IN = 26;
const TAIL_MIN = 16;  // tail never closer to a corner
const BUBBLE_MAX = 360;
const EDGE = 16;
const EDGE_PHONE = 12;
const GAP = 8;
const PHONE_MAX = 768;
const COW_INSET = { desk: 20, phone: 16 };
// floaters behind the cow, never avoided
const BEHIND = new Set(['composer', 'cow', 'scroll']);


let _mem;
export function cowOn() { return _mem !== undefined ? _mem : Storage.get(COW_KEY) !== 'off'; }
export function setCowOn(on) {
  _mem = !!on;
  if (on) Storage.remove(COW_KEY);
  else Storage.set(COW_KEY, 'off');
  return _mem;
}
/** Storage event from another tab. */
export function cowStorageChanged(key) {
  if (key !== null && key !== COW_KEY) return false;
  _mem = undefined;
  return true;
}


const _meets = (a, b) => a.left < b.right && b.left < a.right;

/**
 * Bubble beside `anchor` (cow rect, viewport px): above it, reaching toward the screen middle, tail at the
 * cow. `floaters`: rects to keep clear (Lookout pane, question stack, messenger pill): moved beside one when
 * room, else above it. Returns { left, bottom (px from viewport bottom), tailX (px from bubble left), side }.
 */
export function bubbleLayout({ anchor, w, h, vw, vh, edge = EDGE, floaters = [] }) {
  const cx = (anchor.left + anchor.right) / 2;
  const side = cx < vw / 2 ? 'right' : 'left';
  const maxLeft = Math.max(edge, vw - edge - w);
  let left = clamp(side === 'right' ? cx - TAIL_IN : cx + TAIL_IN - w, edge, maxLeft);
  let bottom = Math.max(edge, vh - anchor.top + TAIL);
  for (const r of floaters) {
    const box = { left, right: left + w, top: vh - bottom - h, bottom: vh - bottom };
    if (!_meets(box, r) || !(r.top < box.bottom && box.top < r.bottom)) continue;
    const l = side === 'left' ? r.left - GAP - w : r.right + GAP;
    if (l >= edge && l + w <= vw - edge) { left = l; continue; }
    const up = Math.round(vh - r.top + GAP);
    if (vh - up - h >= edge) bottom = up;
  }
  const tailX = clamp(Math.round(cx - left), TAIL_MIN, Math.max(TAIL_MIN, w - TAIL_MIN));
  return { left: Math.round(left), bottom: Math.round(bottom), tailX, side };
}


function _vis(r, vw, vh) {
  return !!r && r.width > 0 && r.height > 0 && r.bottom > 0 && r.right > 0 && r.top < vh && r.left < vw;
}

/** Composer cow: { rect, shown } (shown = on top at its middle), or null when not laid out. */
function _cow(vw, vh) {
  const a = document.querySelector('#lookout-host:not([hidden]) .lookout-avatar');
  if (!a) return null;
  const r = a.getBoundingClientRect();
  if (!_vis(r, vw, vh)) return null;
  let shown = true;
  try {
    const x = (r.left + r.right) / 2, y = (r.top + r.bottom) / 2;
    const top = document.elementsFromPoint(x, y).find(n => !n.closest?.('#toast, #toast-cow-peek'));
    shown = !!top && (top === a || a.contains(top));
  } catch (_) { /* no hit testing: trust the layout */ }
  return { rect: r, shown };
}

function _floaters() {
  const out = [];
  try {
    for (const o of globalThis.floatStack?.obstacles?.() || []) if (!BEHIND.has(o.name) && o.rect) out.push(o.rect);
  } catch (_) { /* layout helper missing */ }
  const stack = document.getElementById('float-stack');
  if (stack && stack.children.length) {
    const r = stack.getBoundingClientRect();
    if (r.width && r.height) out.push(r);
  }
  return out;
}

let _peek = null;
function _peekEl() {
  if (_peek && _peek.isConnected) return _peek;
  _peek = document.createElement('div');
  _peek.id = 'toast-cow-peek';
  _peek.className = 'plan-tab toast-cow-peek';
  _peek.setAttribute('aria-hidden', 'true');
  _peek.innerHTML = '<span class="lookout-cow-box">' + cowSvg({ size: 46, cls: 'lookout-cow' }) + '</span>';
  document.body.appendChild(_peek);
  return _peek;
}

/** Peeking cow goes (bubble gone or cow back). */
export function hidePeek() { if (_peek) _peek.classList.remove('show'); }

/** Workspace box (freeArea.js publishes --ws-* on :root); viewport when missing. */
function _workspace(vw, vh) {
  const st = document.documentElement.style;
  const v = (n) => parseFloat(st.getPropertyValue(n));
  const l = v('--ws-l'), t = v('--ws-t'), w = v('--ws-w'), h = v('--ws-h');
  if (![l, t, w, h].every(Number.isFinite) || w <= 0 || h <= 0) return { left: 0, right: vw, bottom: vh };
  return { left: l, right: Math.min(vw, l + w), bottom: Math.min(vh, t + h) };
}

/** Where the cow sits: its own box, else the composer's top right (the tab's spot), else null. */
function _cowSpot(cow) {
  if (cow) return { right: cow.rect.right, bottom: cow.rect.bottom };
  const bar = document.querySelector('#chat-container > .chat-input-bar, .chat-input-bar');
  const r = bar?.getBoundingClientRect?.();
  if (!r || !r.width || !r.height || r.bottom <= 0 || r.top >= (globalThis.innerHeight || 0)) return null;
  return { right: r.right - ((globalThis.innerWidth || 0) <= PHONE_MAX ? COW_INSET.phone : COW_INSET.desk), bottom: r.top };
}

/** Peeking cow box at the cow's spot, else the workspace's bottom right; clear of floaters in its column. */
function _placePeek(cow, vw, vh, edge, right0, kbd) {
  const p = _peekEl();
  const w = p.offsetWidth || 68;
  const h = p.offsetHeight || 40;
  const spot = _cowSpot(cow);
  const ws = _workspace(vw, vh);
  const right = spot ? Math.max(0, Math.round(vw - spot.right)) : Math.max(edge, right0, Math.round(vw - ws.right + edge));
  let bottom = spot ? Math.max(0, Math.round(vh - spot.bottom)) : Math.round(vh - ws.bottom + edge + kbd);
  const span = { left: vw - right - w, right: vw - right };
  for (let pass = 0; pass < 2; pass++) {
    for (const r of _floaters()) {
      if (!_meets(span, r) || !(r.bottom > vh - bottom - h - GAP && r.top < vh - bottom)) continue;
      const need = Math.round(vh - r.top + GAP);
      if (vh - need - h >= edge) bottom = Math.max(bottom, need);
    }
  }
  p.style.right = `${right}px`;
  p.style.bottom = spot ? `${bottom}px` : `calc(${bottom}px + env(safe-area-inset-bottom, 0px))`;
  p.classList.toggle('toast-cow-face-left', vw - right - w / 2 > vw / 2);
  return { left: p.offsetLeft, right: p.offsetLeft + w, top: p.offsetTop, bottom: p.offsetTop + h };
}

/**
 * Lay out `el` as a bubble from the cow. False when the setting is off (caller places it classic).
 * `hi`: right end of the free columns (left of a docked Notes pane); `kbd`: on-screen keyboard height;
 * `avoid`: more rects to keep clear (open composer dock panels, menus).
 */
export function placeCow(el, { hi, kbd = 0, avoid = [] } = {}) {
  if (!el) return false;
  if (!cowOn()) {
    el.classList.remove('toast-cow', 'toast-cow-peeking', 'toast-cow-left', 'toast-cow-right');
    el.style.removeProperty('--toast-tail-x');
    hidePeek();
    return false;
  }
  const vw = globalThis.innerWidth || document.documentElement.clientWidth || 0;
  const vh = globalThis.innerHeight || 0;
  const edge = vw <= PHONE_MAX ? EDGE_PHONE : EDGE;
  const showing = el.classList.contains('show');
  el.classList.add('toast-cow');
  if (!showing) { hidePeek(); return true; }
  const cow = _cow(vw, vh);
  let anchor = cow && cow.shown ? cow.rect : null;
  if (!anchor) anchor = _placePeek(cow, vw, vh, edge, Math.round(vw - (Number.isFinite(hi) ? hi : vw)), kbd);
  const peeking = !(cow && cow.shown);
  if (_peek) _peek.classList.toggle('show', showing && peeking);
  el.classList.toggle('toast-cow-peeking', peeking);
  el.style.right = 'auto';
  el.style.maxWidth = `${clamp(vw - 2 * edge, 0, BUBBLE_MAX)}px`;
  el.style.left = `${edge}px`;
  const w = el.offsetWidth || Math.min(BUBBLE_MAX, vw - 2 * edge);
  const h = el.offsetHeight || 40;
  const at = bubbleLayout({ anchor, w, h, vw, vh, edge, floaters: [..._floaters(), ...avoid] });
  el.style.left = `${at.left}px`;
  el.style.setProperty('--toast-bottom', `${at.bottom}px`);
  el.style.setProperty('--toast-tail-x', `${at.tailX}px`);
  el.classList.toggle('toast-cow-left', at.side === 'left');
  el.classList.toggle('toast-cow-right', at.side === 'right');
  return true;
}

export default { cowOn, setCowOn, cowStorageChanged, bubbleLayout, placeCow, hidePeek };
