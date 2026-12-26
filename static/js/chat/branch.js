import { apiJson } from '../ui/boot/http.js';
const API = '/api/session/';

function _sid() {
  return window.sessionModule?.getCurrentSessionId?.() || '';
}

/** Bubble position: saved id, else index from end. */
export function branchPoint(msgEl) {
  if (msgEl?.dataset?.dbId) return { message_id: msgEl.dataset.dbId };
  const box = document.getElementById('chat-history');
  const users = box ? Array.from(box.querySelectorAll('.msg.msg-user:not(.msg-user-steer):not(.msg-user-queued)')) : [];
  const after = users.filter(u => msgEl.compareDocumentPosition(u) & Node.DOCUMENT_POSITION_FOLLOWING).length;
  return { anchor: msgEl.classList.contains('msg-user') ? 'user' : 'ai', users_after: after };
}

export async function branchFrom(msgEl, { empty = false } = {}) {
  const sid = _sid();
  if (!sid || (!msgEl && !empty)) return null;
  try {
    const out = await apiJson(`${API}${encodeURIComponent(sid)}/branch`, { body: empty ? { empty: true } : branchPoint(msgEl) });
    await window.sessionModule?.loadSessions?.();
    await window.sessionModule?.selectSession?.(out.id);
    window.uiModule?.showToast?.(`Branched: ${out.name}`);
    return out;
  } catch (err) {
    window.uiModule?.showToast?.('Branch failed: ' + err.message);
    return null;
  }
}

export async function saveAnswerToNotebook(msgEl) {
  const sid = _sid();
  if (!sid || !msgEl) return null;
  const body = msgEl.dataset.dbId
    ? { message_id: msgEl.dataset.dbId }
    : { text: msgEl.dataset.raw || msgEl.querySelector('.body')?.innerText || '' };
  try {
    const { page } = await apiJson(`${API}${encodeURIComponent(sid)}/save-answer`, { body });
    const open = () => window.libraryModule?.openPage?.(page.path, page.id);
    const openReplay = { kind: 'open-page', args: { path: page.path, id: page.id } };
    if (!page.job) {
      window.uiModule?.showToast?.(`Saved to wiki: ${page.title}`, { duration: 6000, action: 'Open', onAction: open, replay: openReplay });
      return page;
    }
    window.uiModule?.undoToastFor?.(`Saved to wiki: ${page.title}`, async () => {
      try {
        const u = await apiJson('/api/vault/undo', { body: { job: page.job } });
        window.uiModule?.showToast?.(u.conflicts ? 'The page was changed since; left as it is' : 'Wiki page removed');
      } catch (e) { window.uiModule?.showToast?.('Could not undo: ' + (e.message || e)); }
    }, {
      replay: { kind: 'vault-undo', args: { job: page.job } },
      extraActions: [{ label: 'Open', onAction: open, replay: openReplay }],
    });
    return page;
  } catch (err) {
    window.uiModule?.showToast?.('Save failed: ' + err.message);
    return null;
  }
}

// ── "Branched from" link above the chat ─────────────────────────

export function clearBranchLink() {
  document.getElementById('branch-link')?.remove();
}

export async function refreshBranchLink(sid = _sid()) {
  clearBranchLink();
  if (!sid) return;
  let info = null;
  try {
    info = (await apiJson(`${API}${encodeURIComponent(sid)}/branch-info`)).branch_of;
  } catch (_) { return; }
  if (!info || _sid() !== sid) return;
  const box = document.getElementById('chat-history');
  if (!box) return;
  const bar = document.createElement('div');
  bar.id = 'branch-link';
  bar.className = 'branch-link';
  const label = document.createElement('span');
  label.textContent = 'Branched from ';
  bar.appendChild(label);
  if (info.exists) {
    const a = document.createElement('a');
    a.href = `#session-${info.session_id}`;
    a.textContent = info.name || 'the original chat';
    a.addEventListener('click', (e) => {
      e.preventDefault();
      window.sessionModule?.selectSession?.(info.session_id);
    });
    bar.appendChild(a);
  } else {
    const gone = document.createElement('span');
    gone.textContent = `${info.name || 'a chat'} (deleted)`;
    bar.appendChild(gone);
  }
  box.parentNode.insertBefore(bar, box);
}

const chatBranch = { branchPoint, branchFrom, saveAnswerToNotebook, refreshBranchLink, clearBranchLink };
export default chatBranch;
