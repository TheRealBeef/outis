import { parseTime } from './fmtTime.js';

const TICK_MS = 1000;
const _els = new Set();
let _timer = null;

/** "12s", "3m 4s", "1h 5m"; past 48 h days, "319 d 7 h" (the run-history duration style). */
export function fmtElapsed(ms) {
  if (ms == null || isNaN(ms)) return '';
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${s % 60}s`;
  const h = Math.floor(m / 60);
  if (h < 48) return `${h}h ${m % 60}m`;
  return `${Math.floor(h / 24)} d ${h % 24} h`;
}

/** ms epoch of a `data-since` / `data-until` value (number or ISO); NaN when unreadable. */
export function toMs(v) {
  if (v == null || v === '') return NaN;
  if (typeof v === 'number') return v;
  const s = String(v);
  if (/^\d+$/.test(s)) return Number(s);
  const d = parseTime(s);
  return d ? d.getTime() : NaN;
}

/** Elapsed ms of a counter now (frozen at `data-until` when set). */
export function elapsedOf(el, now = Date.now()) {
  const since = toMs(el?.dataset?.since);
  if (isNaN(since)) return NaN;
  const until = toMs(el.dataset.until);
  return (isNaN(until) ? now : until) - since;
}

function _paint(el, now) {
  const t = fmtElapsed(elapsedOf(el, now));
  if (t && el.textContent !== t) el.textContent = t;
}

function _live(el) {
  return !!el?.isConnected && el.dataset?.since != null && el.dataset.until == null;
}

function _tick() {
  // no server, no claim: a running clock stands still (connectionLine.js)
  const hidden = document.hidden || document.documentElement.classList.contains('connection-lost');
  const now = Date.now();
  for (const el of [..._els]) {
    if (!_live(el)) { if (el?.isConnected && el.dataset?.since != null) _paint(el, now); _els.delete(el); continue; }
    if (!hidden) _paint(el, now);
  }
  if (!_els.size) _stop();
}

function _stop() {
  if (_timer) { clearInterval(_timer); _timer = null; }
}

/** Register a counter: painted now; ticks while live, painted once and dropped when frozen. */
export function add(el) {
  if (!el?.dataset) return;
  _paint(el, Date.now());
  if (el.dataset.until != null || el.dataset.since == null) return;
  _els.add(el);
  if (!_timer) _timer = setInterval(_tick, TICK_MS);
}

/** Unregister a counter (the clock stops when none is left). */
export function remove(el) {
  _els.delete(el);
  if (!_els.size) _stop();
}

/** Register every counter under `root` matching `selector`. */
export function scan(root, selector = '[data-since]') {
  if (!root?.querySelectorAll) return;
  if (root.matches?.(selector)) add(root);
  root.querySelectorAll(selector).forEach(add);
}

/** Unregister every counter under `root` matching `selector` (left as drawn). */
export function drop(root, selector = '[data-since]') {
  if (!root?.querySelectorAll) return;
  root.querySelectorAll(selector).forEach(remove);
}

/** Counters ticking now; whether the interval runs (tests, diagnostics). */
export function size() { return _els.size; }
export function running() { return !!_timer; }

export default { add, remove, scan, drop, size, running, fmtElapsed, elapsedOf, toMs };
