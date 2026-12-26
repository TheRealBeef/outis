/** System review issues block. Open tracked points (R#) with Clear (left out of later
 * reviews; toast Undo), and the Cleared list with Restore. Data: GET /api/lookout/review (issues, cleared). */

import { fmtDate } from '../ui/widgets/fmtTime.js';

const SHOWN = 6;

let _all = false;
let _showCleared = false;
let _hooks = { render: () => {}, reload: async () => {}, post: null, toast: () => {}, undoToast: null,
  esc: s => String(s ?? '') };

export function initIssues(hooks) { _hooks = { ..._hooks, ...hooks }; }

function _meta(r) {
  const bits = [r.kind || '', `since ${r.first || '?'}`, `seen ${Number(r.seen) || 1}x`];
  if (r.back) bits.push(`back since you cleared it ${r.back}`);
  return bits.filter(Boolean).join(' · ');
}

function _row(r, cleared) {
  const esc = _hooks.esc;
  const id = esc(r.id);
  const by = r.cleared_by === 'agent' ? 'the agent' : 'you';
  const sub = cleared
    ? `Cleared ${esc(fmtDate(r.cleared_at) || String(r.cleared_at || '').slice(0, 10))} by ${by}`
      + (Number(r.cleared_seen) ? ` · came up ${Number(r.cleared_seen)}x since` : '')
    : esc(_meta(r));
  const btn = cleared
    ? `<button type="button" class="lookout-dismiss lookout-issue-restore" data-issue="${id}">Restore</button>`
    : `<button type="button" class="lookout-dismiss lookout-issue-clear" data-issue="${id}" title="Leave this out of later reviews">Clear</button>`;
  return `<div class="lookout-card lookout-review-issue" data-issue="${id}">`
    + `<div class="lookout-meta">${id} · ${sub}</div>`
    + `<div class="lookout-text">${esc(r.title || '')}</div>`
    + `<div class="lookout-actions">${btn}</div></div>`;
}

export function issuesHtml(review) {
  const open = (review && review.issues) || [];
  const cleared = (review && review.cleared) || [];
  if (!open.length && !cleared.length) return '';
  let html = '<div class="lookout-review-issues">';
  if (open.length) {
    html += `<div class="lookout-lead">Issues (${open.length} open)</div>`
      + (_all ? open : open.slice(0, SHOWN)).map(r => _row(r, false)).join('');
    if (open.length > SHOWN) {
      html += `<button type="button" class="lookout-dismiss lookout-issues-toggle">${_all ? 'Show fewer' : `Show all ${open.length}`}</button>`;
    }
  }
  if (cleared.length) {
    html += `<button type="button" class="lookout-dismiss lookout-issues-cleared-toggle" aria-expanded="${_showCleared}">`
      + `${_showCleared ? 'Hide cleared' : `Cleared (${cleared.length})`}</button>`;
    if (_showCleared) html += cleared.map(r => _row(r, true)).join('');
  }
  return html + '</div>';
}

async function _send(path, ids) {
  return _hooks.post(path, { ids });
}

async function _clear(id, btn) {
  btn.disabled = true;
  let out;
  try { out = await _send('/api/lookout/review/issues/clear', [id]); } catch (e) {
    btn.disabled = false;
    _hooks.toast(e.userMessage || 'Lookout could not clear it.');
    return;
  }
  await _hooks.reload();
  if (!(out && out.cleared || []).length) return;
  window.dispatchEvent(new CustomEvent('outis:needs-you-refresh'));
  const undo = async () => {
    try { await _send('/api/lookout/review/issues/restore', [id]); } catch (e) { _hooks.toast(e.userMessage || 'Lookout could not undo.'); }
    await _hooks.reload();
    window.dispatchEvent(new CustomEvent('outis:needs-you-refresh'));
  };
  if (_hooks.undoToast) _hooks.undoToast(`Cleared ${id}: left out of later reviews`, undo);
  else _hooks.toast(`Cleared ${id}`);
}

async function _restore(id, btn) {
  btn.disabled = true;
  try { await _send('/api/lookout/review/issues/restore', [id]); } catch (e) {
    btn.disabled = false;
    _hooks.toast(e.userMessage || 'Lookout could not restore it.');
    return;
  }
  _hooks.toast(`Restored ${id}: back in the next review`);
  await _hooks.reload();
  window.dispatchEvent(new CustomEvent('outis:needs-you-refresh'));
}

/** True when the click was ours. */
export function issuesClick(btn) {
  if (btn.classList.contains('lookout-issues-toggle')) { _all = !_all; _hooks.render(); return true; }
  if (btn.classList.contains('lookout-issues-cleared-toggle')) { _showCleared = !_showCleared; _hooks.render(); return true; }
  if (btn.classList.contains('lookout-issue-clear')) { _clear(btn.dataset.issue, btn); return true; }
  if (btn.classList.contains('lookout-issue-restore')) { _restore(btn.dataset.issue, btn); return true; }
  return false;
}
