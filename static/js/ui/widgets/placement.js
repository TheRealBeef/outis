import { isPhone } from '../boot/viewport.js';

/** Viewport edge margin (px) for every placed popover. */
export const PLACE_MARGIN = 8;
const DEFAULT_GAP = 4;
const MIN_CAP = 40;

/** `n` kept within [lo, hi]; lo wins when lo > hi. Numeric clamp for any caller. */
export function clamp(n, lo, hi) {
  return Math.max(lo, Math.min(n, hi));
}

/** `left` clamped so a `w`-wide box stays inside the viewport. */
export function clampLeft(left, w, margin = PLACE_MARGIN) {
  const vw = window.innerWidth;
  return clamp(left, margin, vw - margin - w);
}

/** `top` clamped so an `h`-tall box stays inside the viewport. */
export function clampTop(top, h, margin = PLACE_MARGIN) {
  const vh = window.innerHeight;
  return clamp(top, margin, vh - margin - h);
}

/** Anchor as {left, top, right, bottom, point}. */
export function anchorRect(anchor) {
  if (!anchor) return null;
  if (typeof anchor.getBoundingClientRect === 'function') {
    const r = anchor.getBoundingClientRect();
    return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, point: false };
  }
  if (typeof anchor.left === 'number' && typeof anchor.top === 'number') {
    const right = typeof anchor.right === 'number' ? anchor.right : anchor.left + (anchor.width || 0);
    const bottom = typeof anchor.bottom === 'number' ? anchor.bottom : anchor.top + (anchor.height || 0);
    return { left: anchor.left, top: anchor.top, right, bottom, point: false };
  }
  if (typeof anchor.x === 'number' && typeof anchor.y === 'number') {
    return { left: anchor.x, top: anchor.y, right: anchor.x, bottom: anchor.y, point: true };
  }
  return null;
}

function _shown(node) {
  if (!node || !node.getClientRects().length) return null;
  const cs = getComputedStyle(node);
  if (cs.display === 'none' || cs.visibility === 'hidden') return null;
  const r = node.getBoundingClientRect();
  return r.width && r.height ? r : null;
}

/** Bar hidden under something else (sheet, menu): its top strip shows no part of it. */
function _covered(bar, r, el) {
  if (typeof document.elementsFromPoint !== 'function') return false;
  const y = Math.min(r.bottom - 1, r.top + Math.min(12, r.height / 2));
  const xs = [r.left + r.width * 0.25, r.left + r.width * 0.5, r.left + r.width * 0.75];
  return xs.every((x) => {
    const top = document.elementsFromPoint(x, y).find(n => !(el && el.contains(n)));
    return !!top && !bar.contains(top) && !top.contains(bar);
  });
}

/**
 * Phone: top (px) of the bottom Chat bar / composer below `belowY`, else Infinity.
 * Bars holding `el` or the anchor (top above `belowY`) do not count.
 */
export function chatBarTop(el = null, belowY = -Infinity) {
  if (typeof document === 'undefined' || !isPhone()) return Infinity;
  const body = document.body;
  const bars = body && body.classList.contains('chat-messenger-on')
    ? [document.getElementById('chat-messenger')]
    : [document.getElementById('attach-strip'), ...document.querySelectorAll('.chat-input-bar')];
  let top = Infinity;
  for (const bar of bars) {
    if (!bar || (el && (bar.contains(el) || el.contains(bar)))) continue;
    const r = _shown(bar);
    if (!r || r.top < belowY || _covered(bar, r, el)) continue;
    top = Math.min(top, r.top);
  }
  return top;
}

/** Bottom of the visible area: the on-screen keyboard's top when one is up (unzoomed only). */
export function visibleBottom() {
  const vh = window.innerHeight;
  const vv = window.visualViewport;
  if (!vv || Math.abs((vv.scale || 1) - 1) > 0.01) return vh;
  return Math.min(vh, Math.round(vv.offsetTop + vv.height));
}

/**
 * Pure placement maths. `a` anchor rect, `size` {w, h}, `view` {vw, vh, floor, ceiling}.
 * Returns {left, top, side, maxHeight} (maxHeight null when uncapped).
 */
export function computePlacement(a, size, view, opts = {}) {
  const margin = opts.margin ?? PLACE_MARGIN;
  const gap = opts.gap ?? (a.point ? 0 : DEFAULT_GAP);
  const flip = opts.flip !== false;
  const align = opts.align || 'start';
  const dx = opts.dx || 0;
  const dy = opts.dy || 0;
  const { vw, vh } = view;
  const T = Math.max(margin, view.ceiling ?? -Infinity);
  const B = Math.min(vh, view.floor ?? Infinity) - margin;
  const R = vw - margin;
  let { w, h } = size;
  let maxHeight = null;
  const side = opts.side || 'below';
  const vertical = side === 'below' || side === 'above';
  const opposite = { below: 'above', above: 'below', right: 'left', left: 'right' }[side] || 'above';
  const room = {
    below: B - (a.bottom + gap),
    above: (a.top - gap) - T,
    right: R - (a.right + gap),
    left: (a.left - gap) - margin,
  };
  const need = vertical ? h : w;
  let chosen = side;
  if (opts.keepSide && room[opts.keepSide] !== undefined) chosen = opts.keepSide;
  else if (flip && need > room[side]) {
    if (need <= room[opposite] || room[opposite] > room[side]) chosen = opposite;
  }
  if (opts.capHeight === 'viewport' || (opts.capHeight && !vertical)) {
    if (h > B - T) { h = Math.max(MIN_CAP, B - T); maxHeight = h; }
  } else if (opts.capHeight && h > room[chosen]) {
    h = Math.max(MIN_CAP, room[chosen]);
    maxHeight = h;
  }
  const along = (lo, hi, len) => (align === 'end' ? hi - len : align === 'center' ? lo + (hi - lo) / 2 - len / 2 : lo);
  let left;
  let top;
  if (vertical) {
    top = chosen === 'below' ? a.bottom + gap : a.top - gap - h;
    left = along(a.left, a.right, w) + dx;
  } else {
    left = chosen === 'right' ? a.right + gap : a.left - gap - w;
    top = along(a.top, a.bottom, h) + dy;
  }
  top += vertical ? dy : 0;
  top = Math.max(T, opts.slide === false ? top : Math.min(top, B - h));
  left = Math.max(margin, Math.min(left + (vertical ? 0 : dx), R - w));
  return { left: Math.round(left), top: Math.round(top), side: chosen, maxHeight };
}

/**
 * Place fixed-position `el` next to `anchor`, fully on screen.
 * opts: side 'below'|'above'|'right'|'left', align 'start'|'end'|'center', gap, margin,
 * flip (default true), keepSide (reuse the side from the last call), dx, dy,
 * capHeight (true: cap to the chosen side's room; 'viewport': cap to the screen),
 * floor / ceiling (extra bottom / top limits, px), avoidChatBar (phone, default true),
 * slide (default true; false: never pushed up off the anchor, caller trims overflow).
 */
export function placeNear(anchor, el, opts = {}) {
  const a = anchorRect(anchor);
  if (!el || !a) return null;
  if (opts.capHeight && el._placeCapped) {
    el.style.maxHeight = '';
    el.style.overflowY = '';
    el._placeCapped = false;
  }
  el.style.left = '0px';
  if (el.style.right) el.style.right = 'auto';
  const size = { w: el.offsetWidth, h: el.offsetHeight };
  let floor = Math.min(opts.floor ?? Infinity, visibleBottom());
  if (opts.avoidChatBar !== false) floor = Math.min(floor, chatBarTop(el, a.bottom));
  const keepSide = opts.keepSide && el.dataset ? el.dataset.placeSide : undefined;
  const p = computePlacement(a, size, {
    vw: window.innerWidth, vh: window.innerHeight, floor, ceiling: opts.ceiling,
  }, { ...opts, keepSide });
  el.style.left = p.left + 'px';
  el.style.top = p.top + 'px';
  if (el.style.bottom) el.style.bottom = 'auto';
  if (p.maxHeight != null) {
    el.style.maxHeight = p.maxHeight + 'px';
    el.style.overflowY = 'auto';
    el._placeCapped = true;
  }
  if (el.dataset) el.dataset.placeSide = p.side;
  return p;
}
