import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import Storage from '../ui/boot/storage.js';
import sessionModule from './sessions.js';
import fileHandlerModule from './fileHandler.js?v=20261027b9';
import { bindMenuDismiss } from '../ui/window/escMenuStack.js';
import { startFieldsHtml, wireStartFields } from '../automations/queueFields.js';
import { icon } from '../ui/widgets/icons.js';
import { detailText, apiJson } from '../ui/boot/http.js';
import { clampLeft, PLACE_MARGIN } from '../ui/widgets/placement.js';

const CLOCK_SVG = icon('hourglass', { size: 14 });
let _panel = null;

const _el = id => document.getElementById(id);

function _sid() {
  try { return sessionModule.getCurrentSessionId() || ''; } catch (_) { return ''; }
}

function _incognito() { return !!_el('incognito-toggle')?.checked; }

function _hasText() { return !!(_el('message')?.value || '').trim(); }

function _syncButton() {
  const btn = _el('send-later-btn');
  if (!btn) return;
  btn.hidden = !_hasText() || _incognito();
}

/** Chat currently running (default "after" target): this one if it streams, else the first open one. */
function _runningChat() {
  const open = (sessionModule.getOpenSessionIds?.() || []).map(String);
  const sid = _sid();
  if (sid && open.includes(String(sid))) return sid;
  return open[0] || '';
}

function _route() {
  const sid = _sid();
  const sess = (sessionModule.getSessions?.() || []).find(s => String(s.id) === String(sid));
  const pending = sessionModule.getPendingChat?.() || null;
  return {
    model: sessionModule.getCurrentModel?.() || pending?.modelId || '',
    endpoint_url: sessionModule.getCurrentEndpointUrl?.() || pending?.url || '',
    endpoint_id: sess?.endpoint_id || pending?.endpointId || '',
  };
}

function _requestFields(sid) {
  let planState = 'auto';
  try { planState = window.__outisPlanStateForChat ? window.__outisPlanStateForChat(_sid() || sid) : 'auto'; } catch (_) {}
  const toggles = Storage.loadToggleState ? Storage.loadToggleState() : {};
  const web = !!_el('web-toggle')?.checked && !_el('web-toggle-btn')?.classList.contains('tool-off');
  const req = {
    plan_state: planState || 'auto',
    mode: (toggles.mode || 'chat') === 'agent' || (planState && planState !== 'auto') ? 'agent' : 'chat',
    allow_web_search: web ? 'true' : 'false',
    allow_bash: _el('bash-toggle')?.checked ? 'true' : 'false',
  };
  if (web && req.mode === 'chat') req.use_web = 'true';
  const ws = (Storage.KEYS && Storage.get(Storage.KEYS.WORKSPACE, '')) || '';
  if (ws) req.workspace = ws;
  try { if (window.personaChooser?.presetIdForSend) req.preset_id = window.personaChooser.presetIdForSend(); } catch (_) {}
  const route = _route();
  if (route.model) req.selected_model = route.model;
  if (route.endpoint_url) req.selected_endpoint_url = route.endpoint_url;
  if (route.endpoint_id) req.selected_endpoint_id = route.endpoint_id;
  return req;
}

async function _newChat(message) {
  const route = _route();
  if (!route.model || !route.endpoint_url) throw new Error('Pick a model for the new chat first.');
  const fd = new FormData();
  fd.append('name', (message.trim().split('\n')[0] || 'Queued chat').slice(0, 60));
  fd.append('endpoint_url', route.endpoint_url);
  fd.append('model', route.model);
  fd.append('skip_validation', 'true');
  if (route.endpoint_id) fd.append('endpoint_id', route.endpoint_id);
  const data = await apiJson('/api/session', { form: fd, fallback: 'The new chat could not be made.' });
  if (!data.id) throw new Error(detailText(data, 'The new chat could not be made.'));
  return data.id;
}

async function _queue(kind, start) {
  const input = _el('message');
  const message = input?.value || '';
  if (!message.trim()) throw new Error('Write the message first.');
  const here = _sid();
  if (kind === 'followup' && !here) throw new Error('This chat has not started yet; queue it as a new chat.');
  const sid = kind === 'new' ? await _newChat(message) : here;
  const req = _requestFields(sid);
  if (fileHandlerModule.getPendingCount?.()) {
    const ids = await fileHandlerModule.uploadPending({ sessionId: sid });
    if (!ids.length) throw new Error('The files did not upload; nothing was queued.');
    req.attachments = JSON.stringify(ids);
    const full = (fileHandlerModule.getLastOriginalIds?.() || []).filter(id => ids.includes(id));
    if (full.length) req.attachments_original = JSON.stringify(full);
  }
  const refs = window.contextRefs?.takeRefs ? window.contextRefs.takeRefs() : [];
  if (refs.length) req.refs = JSON.stringify(refs);
  let data;
  try {
    data = await apiJson('/api/queue', { body: { session_id: sid, kind, message, request: req, ...start }, fallback: 'Not queued.' });
  } catch (e) {
    if (refs.length) window.contextRefs?.restoreRefs?.(refs);
    throw e;
  }
  input.value = '';
  input.dispatchEvent(new Event('input', { bubbles: true }));
  try { uiModule.autoResize?.(input); } catch (_) {}
  if (kind === 'new') { try { sessionModule.loadSessions?.(); } catch (_) {} }
  return data.item;
}

function _close() {
  const p = _panel;
  _panel = null;
  if (p) { p._dismiss?.(); p.remove(); }
  const btn = _el('send-later-btn');
  if (btn) btn.setAttribute('aria-expanded', 'false');
}

function _open() {
  if (_panel) { _close(); return; }
  const btn = _el('send-later-btn');
  if (!btn) return;
  const here = _sid();
  const running = _runningChat();
  const panel = document.createElement('div');
  panel.className = 'overflow-menu send-later-panel';
  panel.id = 'send-later-panel';
  panel.setAttribute('role', 'dialog');
  panel.setAttribute('aria-label', 'Send later');
  panel.innerHTML = `
    <div class="send-later-title">Send later</div>
    <div class="send-later-kind" role="radiogroup" aria-label="Where it goes">
      <label><input type="radio" name="send-later-kind" value="followup"${here ? ' checked' : ' disabled'}> In this chat</label>
      <label><input type="radio" name="send-later-kind" value="new"${here ? '' : ' checked'}> As a new chat</label>
    </div>
    ${startFieldsHtml(running ? 'after_chat' : 'free', running || here, null, 'send-later')}
    <div class="send-later-note">Queued chats run one at a time; Automations &gt; Queue lists them.</div>
    <div class="send-later-actions">
      <button type="button" class="memory-toolbar-btn active" data-sl="queue">Queue</button>
      <button type="button" class="memory-toolbar-btn" data-sl="cancel">Cancel</button>
    </div>`;
  document.body.appendChild(panel);
  const r = btn.getBoundingClientRect();
  const w = Math.min(320, window.innerWidth - 2 * PLACE_MARGIN);
  panel.style.width = `${w}px`;
  panel.style.left = `${clampLeft(r.right - w, w)}px`;
  panel.style.bottom = `${Math.max(PLACE_MARGIN, window.innerHeight - r.top + 6)}px`;
  _panel = panel;
  btn.setAttribute('aria-expanded', 'true');
  const read = wireStartFields(panel, 'send-later');
  bindMenuDismiss(panel, () => { if (_panel === panel) _close(); },
    ev => !panel.contains(ev.target) && !btn.contains(ev.target));
  panel.querySelector('[data-sl="cancel"]').addEventListener('click', () => { _close(); btn.focus(); });
  panel.querySelector('[data-sl="queue"]').addEventListener('click', async (e) => {
    const go = e.currentTarget;
    go.disabled = true;
    try {
      const kind = panel.querySelector('input[name="send-later-kind"]:checked')?.value || 'followup';
      const item = await _queue(kind, read());
      _close();
      uiModule.showToast?.(`Queued${kind === 'new' ? ' as a new chat' : ''}: starts ${item?.start_text || 'later'}.`);
      _refreshChip();
      _el('message')?.focus();
    } catch (err) {
      go.disabled = false;
      uiModule.showToast?.(err.message || 'Not queued.');
    }
  });
  (panel.querySelector('input[name="send-later-kind"]:checked') || panel.querySelector('select'))?.focus();
}

async function _openQueueTab() {
  try {
    const m = await import('../automations/index.js?v=20261027b9');
    await m.openAutomations(null, { tab: 'queue' });
  } catch (_) {}
}

function _paintChip(sid, items) {
  const chip = _el('send-later-chip');
  if (!chip || String(sid || '') !== String(_sid() || '')) return;
  chip.hidden = !items.length;
  if (!items.length) return;
  const first = items[0];
  const text = first.status === 'running' ? 'Queued item running' : `Later: ${first.start_text}`;
  chip.querySelector('.send-later-chip-text').textContent = items.length > 1 ? `${text} (+${items.length - 1})` : text;
  chip.title = `${items.length} queued in this chat. Open Automations > Queue`;
  chip.setAttribute('aria-label', `${items.length} queued in this chat: ${text}. Open the queue`);
}

/** Chip from the queue route (switch, after queueing); the chat's autonomy poll keeps it fresh. */
async function _refreshChip() {
  const sid = _sid();
  let items = [];
  if (sid) {
    try {
      items = (await apiJson(`/api/queue/chat/${encodeURIComponent(sid)}`)).items || [];
    } catch (_) { items = []; }
  }
  _paintChip(sid, items);
}

export function init() {
  const btn = _el('send-later-btn');
  if (!btn || btn.dataset.wired) return;
  btn.dataset.wired = '1';
  btn.innerHTML = CLOCK_SVG;
  btn.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); _open(); });
  const input = _el('message');
  input?.addEventListener('input', _syncButton);
  _el('incognito-toggle')?.addEventListener('change', _syncButton);
  const chip = _el('send-later-chip');
  chip?.addEventListener('click', _openQueueTab);
  window.addEventListener('outis:chat-switched', () => { _close(); _refreshChip(); _syncButton(); });
  window.addEventListener('outis:autonomy', (e) => {
    const snap = e?.detail;
    if (snap && Array.isArray(snap.queued)) _paintChip(snap.session_id, snap.queued);
  });
  _syncButton();
  _refreshChip();
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
  else init();
}

export default { init };
