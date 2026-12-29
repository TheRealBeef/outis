// Page review chat (src/vault/page_review.py). A normal agent chat
// bound to one wiki page: opened from the page's More menu or the Tell / Ask box, listed under the page ("Review
// chat: N messages · last …"), never in the Chats lists. Server text: textContent only.

import { agoShort } from '../chat/chatNav.js';
import { styledConfirm } from '../ui/widgets/ui.js?v=20261027b9';
import { minimize as modalMinimize } from '../ui/window/modalManager.js';
import { applyEdgeDock } from '../ui/window/modalSnap.js';
import { apiJson } from '../ui/boot/http.js';

export const KICKOFF = 'Review this page with me: ask me what you need to know first.';
const PHONE_MAX = 768;

function _api(path, body) {
  return apiJson(`${window.location.origin}/api/vault${path}`, body === undefined ? {} : { method: 'POST', body });
}

/** "3 messages · last 2 h" for a summary's latest chat. */
export function reviewLine(latest, now = Date.now()) {
  if (!latest) return '';
  const n = Number(latest.messages) || 0;
  const ago = agoShort(latest.last_message_at, now);
  return `${n} message${n === 1 ? '' : 's'}${ago ? `, ${ago}${ago === 'now' ? '' : ' ago'}` : ''}`;
}

/** The window holding the page makes room: docked beside the chat on desktop, minimized on phones. */
function _leaveForChat(modal) {
  if (!modal) return;
  if (window.innerWidth <= PHONE_MAX) {
    if (modal.id) { try { modalMinimize(modal.id); } catch (_) { /* not a managed window */ } }
    return;
  }
  try {
    if (modal.classList.contains('tool-fullscreen')) window.toolWindows?.exitFullscreen?.(modal, { remember: false });
    const areas = window.odyDockAreas;
    if (areas?.isDocked?.(modal)) return;
    const chat = areas?.chatArea?.() || null;
    applyEdgeDock(modal, chat === 'right' ? 'left' : 'right', { transient: true });
  } catch (_) { /* no dock areas: stays floating */ }
}

async function _show(sid, { kickoff = false, from = null } = {}) {
  const sessions = await import('../chat/sessions.js');
  try { await sessions.loadSessions?.(); } catch (_) { /* list refresh only */ }
  await sessions.selectSession(sid, { showLoading: true });
  _leaveForChat(from?.closest?.('.modal'));
  if (kickoff) window.chatModule?.sendKeepingDraft?.(typeof kickoff === 'string' ? kickoff : KICKOFF);
  else requestAnimationFrame(() => { try { document.getElementById('message')?.focus({ preventScroll: true }); } catch (_) {} });
}

/** Resume the page's review chat or start one (an old / finished one is offered back). */
export async function openPageReview({ path = '', id = '', from = null, fresh = false } = {}) {
  let out = await _api('/page-review', { path, id, new: fresh });
  if (out.offer) {
    const o = out.offer;
    const pick = await styledConfirm(
      `The last review chat of this page (${reviewLine(o)}) is ${o.finished ? 'finished' : 'old'}. Continue it or start a new one?`,
      { title: 'Review chat', confirmText: 'Start a new one', alternateText: 'Continue', cancelText: 'Cancel' });
    if (!pick) return null;
    if (pick === 'alternate') { await _show(o.session_id, { from }); return o.session_id; }
    out = await _api('/page-review', { path, id, new: true });
  }
  await _show(out.session_id, { kickoff: out.created ? (out.kickoff || true) : false, from });
  return out.session_id;
}

/** "Review chat: N messages · last …  Open" under the page header; hidden when the page has none. */
export async function mountReviewLine(host, { path = '', id = '' } = {}) {
  if (!host) return;
  let s;
  try { s = await _api(`/page-review?${new URLSearchParams(id ? { id } : { path })}`); } catch (_) { host.hidden = true; return; }
  if (!host.isConnected) return;
  if (!s.latest) { host.hidden = true; host.replaceChildren(); return; }
  host.hidden = false;
  const label = document.createElement('span');
  label.className = 'vault-review-chat-text';
  label.textContent = `Review chat: ${reviewLine(s.latest)}`;
  const open = document.createElement('button');
  open.type = 'button';
  open.className = 'vault-review-chat-open';
  open.textContent = 'Open';
  open.title = `Open the review chat "${s.latest.name}"`;
  open.addEventListener('click', () => _show(s.latest.session_id, { from: host }).catch(() => {}));
  host.replaceChildren(label, open);
}

export default { openPageReview, mountReviewLine, reviewLine, KICKOFF };
