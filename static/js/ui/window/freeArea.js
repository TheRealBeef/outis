/** The one owner of window geometry. shellRect() viewport minus the top bar and the switch-bar reserve: the dock
 * outer box. workspaceRect() shellRect() minus the four stripes (fullscreen, messenger pane, switch bar).
 * freeRect() workspaceRect() minus docked areas that reserve room (floating windows). Publishes --ws-l/t/w/h and
 * --free-l/t/w/h on :root (plus --ws-full-h = --ws-h + switch-bar strip). Size classes: data-window-size =
 * windowSize(key) (window_layout pref, else registry `size`). Recomputes on update() (dockColumns relayout end),
 * resize, layout prefs, top bar and switch-bar changes. */

import { windowByKey } from './registry.js';

export const SIZES = Object.freeze(['small', 'medium', 'large']);
export const DEFAULT_SIZE = 'medium';
export const EVENT = 'outis:free-area';
const PHONE_MAX = 768;
const MIN_W = 320;
const SAFE_INSET = 4;

let _dock = null;
let _last = null;
let _queued = false;
let _started = false;

function _root() { return document.documentElement; }
function _var(name) {
  try { return parseFloat(_root().style.getPropertyValue(name)) || 0; } catch (_) { return 0; }
}
function _phone() { return window.innerWidth <= PHONE_MAX; }
function _shown(el) {
  if (!el) return false;
  const cs = window.getComputedStyle(el);
  return cs.display !== 'none' && cs.visibility !== 'hidden';
}

function _topBarH() {
  const bar = document.getElementById('top-bar');
  if (!_shown(bar)) return 0;
  const r = bar.getBoundingClientRect();
  return r.height > 0 && r.top < 1 ? Math.round(r.bottom) : 0;
}

function _rect(l, t, r, b) {
  return { left: Math.round(l), top: Math.round(t), width: Math.max(0, Math.round(r - l)), height: Math.max(0, Math.round(b - t)) };
}

function _edges() {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const reserve = _phone() ? 0 : _var('--switch-bar-reserve');
  return { vw, vh, l: 0, r: vw, t: _topBarH(), b: vh - reserve, reserve };
}

/** Stripe and reserving dock-area sizes (px per edge). */
function _dockDims() {
  if (_phone()) return { stripes: { left: 0, right: 0, top: 0, bottom: 0 }, areas: { left: 0, right: 0, top: 0, bottom: 0 } };
  if (_dock) return _dock;
  const sL = _var('--stripe-left-w');
  const sR = _var('--stripe-right-inset');
  const sT = _var('--stripe-top-h');
  const sB = _var('--stripe-bottom-h');
  const lookout = Math.max(0, sR - sL);
  return {
    stripes: { left: sL, right: sR, top: sT, bottom: sB },
    areas: {
      left: Math.max(0, _var('--dockcol-left-w') - sL),
      right: Math.max(0, _var('--dockcol-right-w') + lookout - sR),
      top: Math.max(0, _var('--dockarea-top-h') - sT),
      bottom: Math.max(0, _var('--dockarea-bottom-h') - sB),
    },
  };
}

/** Viewport minus the top bar and switch-bar reserve. */
export function shellRect() {
  const e = _edges();
  return _rect(e.l, e.t, e.r, e.b);
}

/** Dock outer box for dockColumns.setSafeRectProvider ({left, top, right, bottom}). */
export function dockSafeRect() {
  const e = _edges();
  if (e.r - e.l <= 2 * SAFE_INSET) { e.l = 0; e.r = e.vw; }
  return { left: e.l + SAFE_INSET, top: e.t + SAFE_INSET, right: e.r - SAFE_INSET, bottom: e.b - SAFE_INSET };
}

/** Messenger popup bar (bottom right, over windows): floating windows end above it. */
function _messengerTop() {
  if (_phone() || !document.body?.classList?.contains?.('chat-messenger-on')) return Infinity;
  const m = document.getElementById('chat-messenger');
  if (!m || m.classList.contains('cm-pinned')) return Infinity;
  const bar = m.querySelector('.cm-bar');
  const r = bar?.getBoundingClientRect?.();
  return r && r.height > 0 ? Math.floor(r.top) : Infinity;
}

function _compute() {
  const e = _edges();
  const d = _dockDims();
  let l = e.l + d.stripes.left;
  let r = e.r - d.stripes.right;
  if (r - l < MIN_W) { l = e.l; r = e.r; }
  const t = e.t + d.stripes.top;
  const b = e.b - d.stripes.bottom;
  const ws = _rect(l, t, r, b);
  let fl = l + d.areas.left;
  let fr = r - d.areas.right;
  let ft = t + d.areas.top;
  let fb = b - d.areas.bottom;
  if (fr - fl < MIN_W) { fl = l; fr = r; }
  fb = Math.min(fb, _messengerTop());
  if (fb - ft < 200) { ft = t; fb = b; }
  return { ws, free: _rect(fl, ft, fr, fb), reserve: e.reserve };
}

/** Workspace: shellRect() minus stripes. */
export function workspaceRect() { return _compute().ws; }

/** Room for floating windows: workspaceRect() minus reserving docked areas. */
export function freeRect() { return _compute().free; }

function _publish(g) {
  const s = _root().style;
  const set = (n, v) => s.setProperty(n, v + 'px');
  set('--ws-l', g.ws.left); set('--ws-t', g.ws.top); set('--ws-w', g.ws.width); set('--ws-h', g.ws.height);
  set('--free-l', g.free.left); set('--free-t', g.free.top); set('--free-w', g.free.width); set('--free-h', g.free.height);
  set('--ws-full-h', g.ws.height + g.reserve);
}

/**
 * Recompute and publish now. dockColumns calls this at the end of relayout() with
 * `{ stripes: {left,right,top,bottom}, areas: {left,right,top,bottom} }` (px; stripes.right incl.
 * docked Lookout; areas = reserving docked area size beyond the stripe). null: phone / dock off,
 * read dockColumns' CSS vars. No argument: keep the last dims. Returns { ws, free }.
 */
export function update(dims) {
  if (typeof document === 'undefined') return null;
  if (dims && dims.stripes && dims.areas) _dock = { stripes: { ...dims.stripes }, areas: { ...dims.areas } };
  else if (dims === null) _dock = null;
  const g = _compute();
  const sig = JSON.stringify([g.ws, g.free, g.reserve]);
  if (_last && _last.sig === sig) return _last.g;
  _last = { sig, g };
  _publish(g);
  try { window.dispatchEvent(new CustomEvent(EVENT, { detail: { ws: g.ws, free: g.free } })); } catch (_) {}
  return g;
}

/** Coalesced update() on the next frame. */
export function schedule() {
  if (_queued || typeof requestAnimationFrame === 'undefined') return;
  _queued = true;
  requestAnimationFrame(() => { _queued = false; update(); });
}

/** Size class for a registry key: window_layout pref, else registry `size`, else medium. */
export function windowSize(key) {
  let v = null;
  try { v = window.odyDockAreas?.windowSize?.(key) || null; } catch (_) {}
  if (SIZES.includes(v)) return v;
  const def = windowByKey(key);
  return SIZES.includes(def?.size) ? def.size : DEFAULT_SIZE;
}

/** Set data-window-size on a window frame. Popups (registry `popup`) get none. */
export function applySize(frame, key) {
  if (!frame || !key) return null;
  const def = windowByKey(key);
  if (def && def.popup) return null;
  const size = windowSize(key);
  if (frame.dataset.windowSize !== size) frame.dataset.windowSize = size;
  return size;
}

/** `rect` ({left, top, width, height}) moved and shrunk to fit inside freeRect(). */
export function clampToFree(rect, gap = 8) {
  const f = freeRect();
  const width = Math.min(rect.width, Math.max(0, f.width - 2 * gap));
  const height = Math.min(rect.height, Math.max(0, f.height - 2 * gap));
  const left = Math.min(Math.max(rect.left, f.left + gap), f.left + f.width - gap - width);
  const top = Math.min(Math.max(rect.top, f.top + gap), f.top + f.height - gap - height);
  return { left: Math.round(left), top: Math.round(top), width: Math.round(width), height: Math.round(height) };
}

function _start() {
  if (_started || !document.body) return;
  _started = true;
  update();
  window.addEventListener('resize', schedule);
  window.addEventListener('outis:window-layout-prefs', schedule);
  window.addEventListener('outis:dock-layout', schedule);
  const mo = new MutationObserver(schedule);
  mo.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] });
  mo.observe(document.body, { attributes: true, attributeFilter: ['class'] });
  const bar = document.getElementById('top-bar');
  if (bar && window.ResizeObserver) new ResizeObserver(schedule).observe(bar);
}

if (typeof window !== 'undefined' && typeof document !== 'undefined' && typeof MutationObserver !== 'undefined') {
  window.odyFreeArea = { shellRect, workspaceRect, freeRect, update, windowSize, clampToFree };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _start);
  else _start();
}
