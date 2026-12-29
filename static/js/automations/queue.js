import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { typeName } from '../agent/chatType.js';
import { emptyHtml, errorHtml, loadingHtml, friendlyError } from '../ui/widgets/panelStates.js';
import { esc, icon, relTime } from './util.js';
import { startFieldsHtml, wireStartFields } from './queueFields.js';
import { upgradeDateFields } from '../ui/widgets/dateField.js';
import { apiJson } from '../ui/boot/http.js';
import { bindWork } from '../ui/widgets/statusChip.js';
import { renderOvernight, stopOvernight } from './overnightQueue.js';

const API = '/api/queue';
const KIND_TEXT = { new: 'New chat', followup: 'Follow-up' };

let _root = null;
let _data = null;
let _editing = null;
let _timer = null;
let _drag = null;

function _tz() {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch (_) { return ''; }
}

function _call(path, method = 'GET', body = undefined) {
  return apiJson(`${API}${path}`, { method, body, fallback: 'Queue request failed' });
}


function _statusChip(item) {
  const bad = item.status === 'failed' || item.status === 'attention' || item.status === 'interrupted';
  return `<span class="automation-chip automation-state-chip${bad ? ' is-bad' : ''}" data-state="${esc(item.status)}">${esc(item.status_text)}</span>`;
}

function _btn(act, label, iconName, extra = '') {
  return `<button type="button" class="memory-toolbar-btn" data-q-act="${act}" ${extra}>${iconName ? icon(iconName, 10) : ''}<span>${esc(label)}</span></button>`;
}

function _editorHtml(item) {
  return `<div class="queue-edit">
    <label class="queue-edit-label">Message
      <textarea class="automation-form-input automation-form-textarea queue-edit-message" rows="3">${esc(item.message)}</textarea></label>
    ${startFieldsHtml(item.start_kind, item.start_session_id || item.session_id, item.start_at, 'queue-edit')}
    <div class="queue-row-actions">${_btn('save', 'Save', 'check')}${_btn('cancel-edit', 'Cancel', 'x')}</div>
  </div>`;
}

function _rowHtml(item, index, total, live) {
  const queued = item.status === 'queued';
  const running = item.status === 'running';
  const meta = [esc(KIND_TEXT[item.kind] || item.kind)];
  if (queued) meta.push(esc(item.start_text));
  if (running && item.started_at) meta.push(`started ${esc(relTime(item.started_at))}`);
  if (!live && item.finished_at) meta.push(esc(relTime(item.finished_at)));
  if (item.files) meta.push(`${item.files} file${item.files === 1 ? '' : 's'}`);
  if (item.plan_state && item.plan_state !== 'auto') meta.push(esc(typeName(item.plan_state)));
  const acts = [];
  if (queued) {
    acts.push(_btn('up', 'Up', '', `aria-label="Move up"${index === 0 ? ' disabled' : ''}`));
    acts.push(_btn('down', 'Down', '', `aria-label="Move down"${index === total - 1 ? ' disabled' : ''}`));
    acts.push(_btn('edit', 'Edit', 'edit'));
    acts.push(_btn('run', 'Run now', 'run'));
    acts.push(_btn('remove', 'Remove', 'trash'));
  } else if (running) {
    acts.push(_btn('stop', 'Stop', 'stop'));
  } else {
    if (['failed', 'attention', 'interrupted', 'cancelled'].includes(item.status)) acts.push(_btn('run', 'Run again', 'refresh'));
    acts.push(_btn('remove', 'Remove', 'trash'));
  }
  acts.push(_btn('open', 'Open chat', 'chat'));
  const note = item.reason || (!live ? item.result : '');
  return `<div class="automation-card queue-row" role="listitem" data-q-id="${esc(item.id)}"${queued ? ' draggable="true"' : ''} tabindex="-1">
    <div class="queue-row-line1">
      <span class="memory-item-title queue-row-chat">${esc(item.chat)}</span>
      ${_statusChip(item)}
    </div>
    <div class="queue-row-meta">${meta.join(' · ')}</div>
    <div class="queue-row-message">${esc(item.message || '(files only)')}</div>
    ${note ? `<div class="queue-row-note">${esc(note)}</div>` : ''}
    ${_editing === item.id ? _editorHtml(item) : `<div class="queue-row-actions">${acts.join('')}</div>`}
  </div>`;
}

function _headHtml(st, items) {
  const running = items.find(i => i.status === 'running');
  let line;
  if (st.paused) line = `Paused${st.paused_reason ? `: ${esc(st.paused_reason)}` : ''}.`;
  else if (st.hold_until) line = `Starts at ${esc(st.hold_clock)} (${esc(relTime(st.hold_until))}).`;
  else if (running) line = `Running: ${esc(running.chat)}.`;
  else line = items.length ? 'Waiting for the next start condition.' : '';
  return `<div class="queue-head">
    <div class="queue-head-line" role="status">${line ? `${line} ` : ''}One queued chat runs at a time.</div>
    <div class="queue-head-controls">
      ${st.paused ? _btn('resume-queue', 'Resume queue', 'run') : _btn('pause-queue', 'Pause queue', 'pause')}
      <label class="queue-switch"><input type="checkbox" class="queue-hold-on"${st.hold_until ? ' checked' : ''}> Start queue at
        <input type="time" class="automation-form-input queue-hold-clock" value="${esc(st.hold_clock || '01:00')}" aria-label="Start queue at"></label>
      <label class="queue-switch">Digest
        <select class="memory-sort-select queue-digest-mode" aria-label="When the digest is sent">
          <option value=""${st.digest_clock ? '' : ' selected'}>when the queue is through</option>
          <option value="time"${st.digest_clock ? ' selected' : ''}>at a time</option>
        </select>
        <input type="time" class="automation-form-input queue-digest-clock" value="${esc(st.digest_clock || '07:00')}" aria-label="Digest time"${st.digest_clock ? '' : ' hidden'}></label>
    </div>
  </div>`;
}

function _digestHtml(d) {
  if (!d) return '';
  return `<div class="automations-group queue-digest">
    <div class="automations-group-head">Last digest <span class="automations-group-count">${esc(relTime(d.at))}</span></div>
    <div class="queue-digest-title">${esc(d.title)}</div>
    <ul class="queue-digest-lines">${(d.lines || []).map(l => `<li>${esc(l)}</li>`).join('')}</ul>
  </div>`;
}

function _render() {
  if (!_root) return;
  const pane = _root.querySelector('.automations-queue-pane');
  if (!pane) return;
  const scroll = pane.querySelector('.automations-scroll')?.scrollTop || 0;
  const items = _data.items || [];
  const recent = _data.recent || [];
  const queued = items.filter(i => i.status === 'queued');
  pane.innerHTML = `${_headHtml(_data.state || {}, items)}
    <div class="memory-list automations-scroll queue-list">
      ${items.length ? `<div class="automations-group" data-group="queue">
        <div class="automations-group-head" id="queue-live-head">Queued <span class="automations-group-count">${items.length}</span></div>
        <div class="automations-group-rows" role="list" aria-labelledby="queue-live-head">
          ${items.map(i => _rowHtml(i, queued.indexOf(i), queued.length, true)).join('')}
        </div></div>`
    : emptyHtml({ icon: 'automation', text: 'Nothing queued. In the composer, the clock button next to Send queues a message for later.' })}
      ${recent.length ? `<div class="automations-group" data-group="queue-recent">
        <div class="automations-group-head" id="queue-recent-head">Finished <span class="automations-group-count">${recent.length}</span></div>
        <div class="automations-group-rows" role="list" aria-labelledby="queue-recent-head">
          ${recent.map(i => _rowHtml(i, -1, 0, false)).join('')}
        </div></div>` : ''}
      ${_digestHtml(_data.state?.last_digest)}
    </div>`;
  const list = pane.querySelector('.automations-scroll');
  if (list) list.scrollTop = scroll;
  upgradeDateFields(pane);
  _bindRunWork(pane, [...items, ...recent]);
  if (_editing) {
    const row = pane.querySelector(`[data-q-id="${CSS.escape(_editing)}"]`);
    if (row) {
      row._readStart = wireStartFields(row, 'queue-edit');
      row.querySelector('.queue-edit-message')?.focus();
    }
  }
}

function _bindRunWork(pane, items) {
  const slot = _root?.querySelector('.queue-work-slot');
  if (!slot) return;
  pane.querySelectorAll('[data-q-act="run"]').forEach((btn) => {
    const id = btn.closest('[data-q-id]')?.dataset.qId;
    const item = items.find(i => i.id === id);
    if (item) bindWork(btn, { key: `queue_item:${id}`, sessionId: item.session_id || '', kind: 'queue_item', slot });
  });
}

async function _load() {
  try {
    _data = await _call('');
    _render();
  } catch (e) {
    const pane = _root?.querySelector('.automations-queue-pane');
    if (pane && !_data) pane.innerHTML = errorHtml({ text: friendlyError(e, 'The queue could not be loaded.') });
  }
  _schedule();
}

function _schedule() {
  clearTimeout(_timer);
  if (!_root || !document.body.contains(_root.querySelector('.automations-queue-pane'))) return;
  const busy = (_data?.items || []).some(i => i.status === 'running');
  _timer = setTimeout(() => { if (!_editing && !document.hidden) _load(); else _schedule(); }, busy ? 5000 : 15000);
}

async function _openChat(sid) {
  const m = await import('../chat/sessions.js');
  await m.selectSession(sid);
}

async function _move(id, delta) {
  const ids = (_data.items || []).filter(i => i.status === 'queued').map(i => i.id);
  const at = ids.indexOf(id);
  const to = at + delta;
  if (at < 0 || to < 0 || to >= ids.length) return;
  ids.splice(at, 1);
  ids.splice(to, 0, id);
  _data = await _call('/reorder', 'POST', { ids });
  _render();
  _root.querySelector(`[data-q-id="${CSS.escape(id)}"] [data-q-act="${delta < 0 ? 'up' : 'down'}"]`)?.focus();
}

async function _act(act, row) {
  const id = row?.dataset.qId;
  const item = [...(_data.items || []), ...(_data.recent || [])].find(i => i.id === id);
  switch (act) {
    case 'up': return _move(id, -1);
    case 'down': return _move(id, 1);
    case 'edit': _editing = id; return _render();
    case 'cancel-edit': _editing = null; return _render();
    case 'save': {
      const message = row.querySelector('.queue-edit-message')?.value || '';
      let start;
      try { start = row._readStart(); } catch (e) { return uiModule.showToast(e.message); }
      await _call(`/${encodeURIComponent(id)}`, 'PATCH', { message, ...start });
      _editing = null;
      return _load();
    }
    case 'run': {
      const out = await _call(`/${encodeURIComponent(id)}/run_now`, 'POST', {});
      uiModule.showToast(out.next ? 'It starts next, after the running one.' : 'Starting now.');
      return _load();
    }
    case 'remove': await _call(`/${encodeURIComponent(id)}`, 'DELETE'); return _load();
    case 'stop': await _call(`/${encodeURIComponent(id)}/stop`, 'POST', {}); return _load();
    case 'open': return item && _openChat(item.session_id);
    case 'pause-queue': await _call('/pause', 'POST', { paused: true }); return _load();
    case 'resume-queue': await _call('/pause', 'POST', { paused: false }); return _load();
    default: return undefined;
  }
}

function _wire(pane) {
  pane.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-q-act]');
    if (!btn || btn.disabled) return;
    btn.disabled = true;
    try { await _act(btn.dataset.qAct, btn.closest('[data-q-id]')); }
    catch (err) { uiModule.showToast(err.message || 'That did not work'); }
    finally { btn.disabled = false; }
  });
  pane.addEventListener('change', async (e) => {
    const t = e.target;
    try {
      if (t.matches('.queue-hold-on') || (t.matches('.queue-hold-clock') && pane.querySelector('.queue-hold-on')?.checked)) {
        const on = pane.querySelector('.queue-hold-on').checked;
        const clock = pane.querySelector('.queue-hold-clock').value;
        const st = await _call('/hold', 'POST', { clock: on ? clock : '', tz: _tz() });
        _data.state = st;
        _render();
      } else if (t.matches('.queue-digest-mode') || t.matches('.queue-digest-clock')) {
        const timed = pane.querySelector('.queue-digest-mode').value === 'time';
        const st = await _call('/digest', 'POST', { clock: timed ? pane.querySelector('.queue-digest-clock').value : '', tz: _tz() });
        _data.state = { ...st };
        _render();
      }
    } catch (err) { uiModule.showToast(err.message || 'That did not work'); }
  });
  pane.addEventListener('dragstart', (e) => {
    const row = e.target.closest?.('.queue-row[draggable="true"]');
    if (!row) return;
    _drag = row.dataset.qId;
    row.classList.add('is-dragging');
    try { e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', _drag); } catch (_) {}
  });
  pane.addEventListener('dragover', (e) => {
    if (!_drag) return;
    const row = e.target.closest?.('.queue-row[draggable="true"]');
    if (row) e.preventDefault();
  });
  pane.addEventListener('drop', async (e) => {
    const row = e.target.closest?.('.queue-row[draggable="true"]');
    if (!_drag || !row) return;
    e.preventDefault();
    const all = (_data.items || []).filter(i => i.status === 'queued').map(i => i.id);
    const target = row.dataset.qId;
    const after = all.indexOf(_drag) < all.indexOf(target);
    const ids = all.filter(i => i !== _drag);
    ids.splice(ids.indexOf(target) + (after ? 1 : 0), 0, _drag);
    _drag = null;
    try { _data = await _call('/reorder', 'POST', { ids }); _render(); } catch (err) { uiModule.showToast(err.message); }
  });
  pane.addEventListener('dragend', () => { _drag = null; pane.querySelectorAll('.is-dragging').forEach(r => r.classList.remove('is-dragging')); });
}

/** Fill the Automations body with the Queue tab. */
export function renderQueue(body) {
  if (!body) return;
  _root = body;
  _editing = null;
  body.innerHTML = `<div class="automations-pane"><div class="automations-scroll">
    <div class="admin-card automations-overnight-pane"></div>
    <div class="status-work-slot queue-work-slot" aria-live="polite"></div>
    <div class="admin-card automations-pane automations-queue-pane">${loadingHtml('Loading the queue…')}</div>
  </div></div>`;
  renderOvernight(body.querySelector('.automations-overnight-pane'));
  _wire(body.querySelector('.automations-queue-pane'));
  _data = null;
  _load();
}

export function stopQueue() {
  clearTimeout(_timer);
  stopOvernight();
  _root = null;
}

export default { renderQueue, stopQueue };
