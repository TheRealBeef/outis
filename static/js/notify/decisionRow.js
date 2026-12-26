// Shared decision footer (src/notify/needs_you.py, core/snooze.py, core/exceptions.py StaleDecision). Decide later
// on any Needs-you item (one length for every kind), Bring back, Dismiss (+ Undo where the source restores), and
// the stale rule: an answer the server refuses with 409 {"code": "stale"} shows "Already changed" in place, then
// the card leaves.

import { apiJson } from '../ui/boot/http.js';
import { el } from '../ui/widgets/dom.js';
import { icon } from '../ui/widgets/icons.js';
import { fmtDate, fmtTime } from '../ui/widgets/fmtTime.js';

const API = '/api/needs-you';
export const DECIDE_LATER_LABEL = 'Decide later';
export const STALE_TEXT = 'Already changed';
export const STALE_CODE = 'stale';
export const DECISION_STALE_SHOW_MS = 2500;

function _refresh() {
  try { window.dispatchEvent(new CustomEvent('outis:needs-you-refresh')); } catch (_) { /* no window */ }
}


/** "Thu 20 Nov, 14:05" for an epoch-seconds `until`; '' when none. */
export function backLabel(until) {
  if (!until) return '';
  return `${fmtDate(until, { weekday: 'short' })}, ${fmtTime(until)}`;
}

/** "Later · back Thu 20 Nov, 14:05" line for a snoozed row. */
export function laterLine(until) {
  return el('span', 'decision-later-line', until ? `Later · back ${backLabel(until)}` : 'Later');
}

/** True for the server's stale refusal (HTTP 409, code "stale"). */
export function isStale(err) {
  return !!err && Number(err.status) === 409 && err.data?.code === STALE_CODE;
}

/** POST Decide later -> {source, id, key, title, until, at}. */
export function later(source, id) {
  return apiJson(`${API}/later`, { method: 'POST', body: { source, id }, fallback: 'Could not put it off' });
}

/** Bring back now (also the Undo of Decide later) -> {woke}. */
export async function wake(source, id) {
  const out = await apiJson(`${API}/wake`, { method: 'POST', body: { source, id }, fallback: 'Could not bring it back' });
  _refresh();
  return out;
}

/** Per-item Dismiss (sources that have one) -> {dismissed, restorable}. */
export async function dismiss(source, id) {
  const out = await apiJson(`${API}/dismiss`, { method: 'POST', body: { source, id }, fallback: 'Could not dismiss' });
  _refresh();
  return out;
}

/** Per-item Apply (sources registered with one) -> {applied, restorable}. */
export async function apply(source, id) {
  const out = await apiJson(`${API}/apply`, { method: 'POST', body: { source, id }, fallback: 'Could not apply' });
  _refresh();
  return out;
}

/** Undo of Dismiss or Apply (sources registered with a restore) -> {restored}. */
export async function restore(source, id) {
  const out = await apiJson(`${API}/restore`, { method: 'POST', body: { source, id }, fallback: 'Could not bring it back' });
  _refresh();
  return out;
}

function _restoreLater(source, id) {
  return () => { restore(source, id).catch((err) => window.uiModule?.showToast?.(err?.message || 'Could not bring it back', { kind: 'error' })); };
}

/** Text button that applies an `appliable` item: the row leaves, toast "Applied" with Undo when `restorable`. */
export function applyButton({ source, id, title = '', restorable = false, rowSel = '[data-decision-row]' } = {}) {
  const b = el('button', { class: 'btn btn-sm decision-apply', type: 'button', 'aria-label': `Apply ${title || 'item'}` }, 'Apply');
  b.addEventListener('click', async (e) => {
    e.stopPropagation();
    const row = b.closest(rowSel);
    b.disabled = true;
    try {
      const out = await apply(source, id);
      row?.remove();
      if (restorable && out?.restorable !== false) {
        window.uiModule?.undoToastFor?.('Applied', _restoreLater(source, id), { duration: 6000, source: 'needs-you' });
      } else window.uiModule?.showToast?.('Applied');
    } catch (err) {
      if (isStale(err) && row) { closeStale(row, err.message || STALE_TEXT); return; }
      b.disabled = false;
      window.uiModule?.showToast?.(err?.message || 'Could not apply', { kind: 'error' });
    }
  });
  return b;
}

/** One Dismiss for every Needs-you item whose source has one (link rows and cards alike). `compact`: icon button,
 * else a text button. The closest `rowSel` leaves at once; toast "Dismissed" with Undo when the item is
 * `restorable`. An item that went meanwhile closes through closeStale. */
export function dismissButton({ source, id, title = '', restorable = false, compact = false, rowSel = '[data-decision-row]', onLeave } = {}) {
  const b = compact
    ? el('button', { class: 'needs-you-dismiss decision-dismiss', type: 'button', title: 'Dismiss',
      'aria-label': `Dismiss ${title || 'item'}`, html: icon('x', { size: 10 }) })
    : el('button', { class: 'memory-toolbar-btn decision-dismiss', type: 'button', title: 'Off Needs you; nothing is undone',
      'aria-label': `Dismiss ${title || 'item'}` }, 'Dismiss');
  b.addEventListener('click', async (e) => {
    e.stopPropagation();
    e.preventDefault();
    const row = b.closest(rowSel);
    b.disabled = true;
    try {
      const out = await dismiss(source, id);
      if (onLeave) onLeave(out); else row?.remove();
      const undo = restorable && out?.restorable !== false ? _restoreLater(source, id) : null;
      if (undo) window.uiModule?.undoToastFor?.('Dismissed', undo, { duration: 6000, source: 'needs-you' });
      else window.uiModule?.showToast?.('Dismissed');
    } catch (err) {
      if (isStale(err) && row) { closeStale(row, err.message || STALE_TEXT); return; }
      b.disabled = false;
      window.uiModule?.showToast?.(err?.message || 'Could not dismiss', { kind: 'error' });
    }
  });
  return b;
}

/**
 * Card / row shows "Already changed" (or `text`) in place for DECISION_STALE_SHOW_MS, then leaves.
 * `onClosed` runs after it left; Needs you refreshes.
 */
export function closeStale(cardEl, text = STALE_TEXT, { onClosed, ms = DECISION_STALE_SHOW_MS } = {}) {
  if (!cardEl) return;
  cardEl.classList.add('decision-stale');
  cardEl.querySelectorAll('button, input, select, textarea').forEach((b) => { b.disabled = true; });
  let line = cardEl.querySelector(':scope > .decision-stale-line');
  if (!line) {
    line = el('div', 'decision-stale-line');
    line.setAttribute('role', 'status');
    cardEl.appendChild(line);
  }
  line.textContent = text || STALE_TEXT;
  setTimeout(() => {
    cardEl.remove();
    _refresh();
    onClosed?.();
  }, Math.max(0, ms));
}

/**
 * Decide later button. `compact`: icon button (link rows), else a text button (cards).
 * Click: POST later; `onLeave(out)` (default: the closest `rowSel` leaves); toast "Back <time> · Undo" (= wake).
 * A stale item closes the row through closeStale.
 */
export function laterButton({ source, id, title = '', compact = false, rowSel = '[data-decision-row]', onLeave, onError } = {}) {
  const b = compact
    ? el('button', { class: 'needs-you-dismiss decision-later', type: 'button', title: DECIDE_LATER_LABEL,
      'aria-label': `${DECIDE_LATER_LABEL}: ${title || 'this'}`, html: icon('alarm-clock', { size: 14 }) })
    : el('button', { class: 'memory-toolbar-btn decision-later', type: 'button', title: 'Off Needs you for a few days' },
      DECIDE_LATER_LABEL);
  b.addEventListener('click', async (e) => {
    e.stopPropagation();
    e.preventDefault();
    const row = b.closest(rowSel);
    b.disabled = true;
    try {
      const out = await later(source, id);
      if (onLeave) onLeave(out); else row?.remove();
      _refresh();
      window.uiModule?.undoToastFor?.(`Back ${backLabel(out.until)}`, () => { wake(source, id).catch(() => {}); },
        { duration: 6000, source: 'needs-you' });
    } catch (err) {
      if (isStale(err) && row) { closeStale(row, err.message || STALE_TEXT); return; }
      b.disabled = false;
      if (onError) onError(err); else window.uiModule?.showToast?.(err?.message || 'Could not put it off', { kind: 'error' });
    }
  });
  return b;
}

export default { laterButton, dismissButton, applyButton, later, wake, dismiss, apply, restore, isStale, closeStale, laterLine, backLabel };
