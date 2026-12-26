import { apiJson } from '../ui/boot/http.js';
import { el } from '../ui/widgets/dom.js';
import { chipHtml, mount as mountChips, runAction } from '../ui/widgets/statusChip.js';
import ticker from '../ui/widgets/ticker.js';

async function _openChat(sid) {
  const m = await import('../chat/sessions.js');
  await m.selectSession(sid);
}

async function _openInRunning(key) {
  const m = await import('../running/index.js');
  m.openRunning({ view: 'running', focus: key });
}

function _chatName(sid, rec) {
  try {
    const s = (window.sessionModule?.getSessions?.() || []).find(x => String(x.id) === String(sid));
    if (s?.name) return s.name;
  } catch (_) { /* sessions not loaded */ }
  return rec.title || 'Chat';
}

/** Wakeup records out of a GET /api/status answer (pure; tests). */
export function wakeupRecords(out) {
  return (Array.isArray(out?.records) ? out.records : []).filter(r => r && r.kind === 'wakeup');
}

/** Fill ``group`` (.automations-group) from the owner's status records. */
export async function renderWakeups(group) {
  if (!group) return;
  let waiting = [];
  try { waiting = wakeupRecords(await apiJson('/api/status')); } catch (_) { waiting = []; }
  const rows = group.querySelector('.automations-group-rows');
  const count = group.querySelector('.automations-group-count');
  group.hidden = !waiting.length;
  if (rows) ticker.drop(rows, '.status-elapsed');
  if (group.hidden || !rows) return;
  if (count) count.textContent = String(waiting.length);
  rows.replaceChildren();
  for (const r of waiting) {
    const row = el('div', 'automation-card wakeup-row');
    row.setAttribute('role', 'listitem');
    row.dataset.wakeupId = r.id;
    row.dataset.statusKey = r.key;
    row.appendChild(el('span', 'wakeup-row-chat', _chatName(r.session_id, r)));
    const chip = el('span', 'wakeup-row-when');
    chip.innerHTML = chipHtml(r, { action: false, progress: true });
    row.appendChild(chip);
    if (r.title && r.title !== 'Continuation') row.appendChild(el('span', 'wakeup-row-note', r.title));
    const cancel = el('button', 'memory-toolbar-btn', 'Cancel');
    cancel.type = 'button';
    cancel.addEventListener('click', async () => {
      cancel.disabled = true;
      try { await runAction({ action: 'cancel', kind: 'wakeup', id: r.id }); }
      catch (_) { cancel.disabled = false; return; }
      renderWakeups(group);
    });
    const open = el('button', 'memory-toolbar-btn', 'Open chat');
    open.type = 'button';
    open.addEventListener('click', () => _openChat(r.session_id));
    const inRunning = el('button', 'memory-toolbar-btn', 'In Running');
    inRunning.type = 'button';
    inRunning.title = 'Show this wakeup in the Running window';
    inRunning.addEventListener('click', () => _openInRunning(r.key));
    row.append(cancel, open, inRunning);
    rows.appendChild(row);
  }
  mountChips(rows);
}

export default { renderWakeups, wakeupRecords };
