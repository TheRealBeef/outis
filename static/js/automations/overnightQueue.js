import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { emptyHtml, errorHtml, loadingHtml, friendlyError } from '../ui/widgets/panelStates.js';
import { esc, icon, relTime } from './util.js';
import { apiJson } from '../ui/boot/http.js';

const API = '/api/overnight';
const STATE_TEXT = { queued: 'Queued', running: 'Running', paused: 'Paused', done: 'Done', failed: 'Failed', cancelled: 'Cancelled' };
const BY_TEXT = { user: 'you', automation: 'an automation', agent: 'the agent', system: 'Outis' };
const ITEM_TEXT = { new: 'Waiting', ready: 'Episode ready', failed: 'Failed' };

let _pane = null;
let _data = null;
let _podcast = null;
let _timer = null;

function _call(path, method = 'GET', body = undefined) {
  return apiJson(`${API}${path}`, { method, body, fallback: 'Overnight queue request failed' });
}

function _actHtml(act, label, iconName, extra = '') {
  return `<button type="button" class="memory-toolbar-btn" data-o-act="${act}" ${extra}>${iconName ? icon(iconName, 10) : ''}<span>${esc(label)}</span></button>`;
}

function _chip(state) {
  const bad = state === 'failed';
  return `<span class="automation-chip automation-state-chip${bad ? ' is-bad' : ''}" data-state="${esc(state)}">${esc(STATE_TEXT[state] || state)}</span>`;
}

function _kindLabel(kind) {
  const k = (_data?.kinds || []).find(x => x.kind === kind);
  return k ? k.label : (kind === 'automation_run' ? 'Automation' : kind);
}

export function jobMeta(job) {
  const kind = _kindLabel(job.kind);
  const meta = kind && kind !== job.title ? [esc(kind)] : [];
  const p = job.progress || {};
  if (p.total) meta.push(`${p.done || 0} of ${p.total}`);
  if (job.priority && job.priority !== 5) meta.push(`priority ${job.priority}`);
  meta.push(`added by ${esc(BY_TEXT[job.created_by] || job.created_by)}`);
  if (job.finished_at) meta.push(esc(relTime(job.finished_at)));
  else if (job.created_at) meta.push(`added ${esc(relTime(job.created_at))}`);
  return meta.join(' · ');
}

function _jobHtml(job, index, total, open) {
  const acts = [];
  if (open) {
    acts.push(_actHtml('up', 'Up', '', `aria-label="Move up"${index <= 0 ? ' disabled' : ''}`));
    acts.push(_actHtml('down', 'Down', '', `aria-label="Move down"${index >= total - 1 ? ' disabled' : ''}`));
    acts.push(job.state === 'paused' ? _actHtml('resume', 'Resume', 'run') : _actHtml('pause', 'Pause', 'pause'));
    acts.push(_actHtml('cancel', 'Cancel', 'x'));
  }
  const p = job.progress || {};
  const note = job.state === 'failed' ? job.error : (job.note || (job.state === 'done' ? p.note : '') || (job.state === 'running' ? p.note : ''));
  return `<div class="automation-card queue-row" role="listitem" data-o-id="${esc(job.id)}" tabindex="-1">
    <div class="queue-row-line1"><span class="memory-item-title">${esc(job.title)}</span>${_chip(job.state)}</div>
    <div class="queue-row-meta">${jobMeta(job)}</div>
    ${note ? `<div class="queue-row-note">${esc(note)}</div>` : ''}
    ${acts.length ? `<div class="queue-row-actions">${acts.join('')}</div>` : ''}
  </div>`;
}

function _plannedHtml(p) {
  return `<div class="automation-card queue-row" role="listitem">
    <div class="queue-row-line1"><span class="memory-item-title">${esc(p.title)}</span>
      <span class="automation-chip automation-state-chip" data-state="planned">Planned</span></div>
    <div class="queue-row-meta">Automation · joins ${esc(relTime(p.joins_at))}</div>
  </div>`;
}

export function headLine(data) {
  const st = data.status || {};
  const running = (data.jobs || []).find(j => j.state === 'running');
  const win = st.window ? `Window ${st.window.from} to ${st.window.to}` : 'No window: any idle time';
  let line;
  if (!st.enabled) line = 'The overnight queue is off (Settings > Automations).';
  else if (data.paused) line = 'Paused.';
  else if (running) line = `Running: ${running.title}.`;
  else line = st.waiting || ((data.jobs || []).length ? 'Starts the next job now.' : '');
  return `${line ? `${line} ` : ''}${win}; starts after ${st.idle_minutes ?? 15} idle min, stops when you come back.`;
}

function _group(id, title, rows) {
  if (!rows.length) return '';
  return `<div class="automations-group" data-group="${id}">
    <div class="automations-group-head" id="${id}-head">${esc(title)} <span class="automations-group-count">${rows.length}</span></div>
    <div class="automations-group-rows" role="list" aria-labelledby="${id}-head">${rows.join('')}</div></div>`;
}

function _podcastHtml() {
  const p = _podcast || { items: [], feed_url: '' };
  const rows = (p.items || []).slice(0, 30).map(it => `<div class="automation-card queue-row" role="listitem" data-o-item="${esc(it.id)}">
    <div class="queue-row-line1"><span class="memory-item-title">${esc(it.title || it.url)}</span>
      <span class="automation-chip automation-state-chip${it.state === 'failed' ? ' is-bad' : ''}">${esc(ITEM_TEXT[it.state] || it.state)}</span></div>
    <div class="queue-row-meta">${esc(it.url)}</div>
    ${it.error ? `<div class="queue-row-note">${esc(it.error)}</div>` : ''}
    <div class="queue-row-actions">${_actHtml('remove-item', 'Remove', 'trash')}</div></div>`);
  return `<div class="automations-group" data-group="overnight-podcast">
    <div class="automations-group-head" id="overnight-podcast-head">Reading list <span class="automations-group-count">${(p.items || []).length}</span></div>
    <div class="queue-head-controls">
      <input type="url" class="automation-form-input overnight-url" placeholder="https://… an article to listen to" aria-label="Link to add">
      ${_actHtml('add-link', 'Add', 'plus')}
    </div>
    <div class="queue-row-meta">Read aloud overnight into your private podcast. Subscribe in your podcast app:</div>
    <div class="queue-head-controls">
      <input type="text" class="automation-form-input overnight-feed" readonly value="${esc(p.feed_url || '')}" aria-label="Podcast feed address">
      ${_actHtml('copy-feed', 'Copy', 'copy')}${_actHtml('rotate-feed', 'New address', 'refresh')}
    </div>
    <div class="automations-group-rows" role="list" aria-labelledby="overnight-podcast-head">${rows.join('')}</div></div>`;
}

function _addHtml() {
  return `<div class="automations-group" data-group="overnight-add">
    <div class="automations-group-head">Add a job</div>
    <div class="queue-head-controls">
      <input type="text" class="automation-form-input overnight-folder" placeholder="Workspace folder, e.g. Shared/voice memos" aria-label="Folder of audio files">
      ${_actHtml('add-transcribe', 'Transcribe folder', 'mic')}
      ${_actHtml('add-reembed', 'Re-embed everything', 'refresh')}
    </div></div>`;
}

function _render() {
  if (!_pane || !_data) return;
  const open = _data.jobs || [];
  const tonight = [...open.map((j, i) => _jobHtml(j, i, open.length, true)), ...(_data.planned || []).map(_plannedHtml)];
  const finished = (_data.finished || []).slice(0, 15).map(j => _jobHtml(j, -1, 0, false));
  _pane.innerHTML = `<div class="queue-head">
      <div class="queue-head-line" role="status">${esc(headLine(_data))}</div>
      <div class="queue-head-controls">${_data.paused ? _actHtml('resume-all', 'Resume overnight queue', 'run') : _actHtml('pause-all', 'Pause overnight queue', 'pause')}</div>
    </div>
    <div class="memory-list">
      ${tonight.length ? _group('overnight-tonight', 'Tonight', tonight)
    : emptyHtml({ icon: 'automation', text: 'Nothing planned tonight. Heavy automations (Organise, photo reading) join here on their day; set any automation to run in the overnight window in its editor.' })}
      ${_group('overnight-finished', 'Finished', finished)}
      ${_podcastHtml()}
      ${_addHtml()}
    </div>`;
}

async function _load() {
  try {
    [_data, _podcast] = await Promise.all([_call(''), _call('/podcast')]);
    _render();
  } catch (e) {
    if (_pane && !_data) _pane.innerHTML = errorHtml({ text: friendlyError(e, 'The overnight queue could not be loaded.') });
  }
  _schedule();
}

function _schedule() {
  clearTimeout(_timer);
  if (!_pane || !document.body.contains(_pane)) return;
  const busy = (_data?.jobs || []).some(j => j.state === 'running');
  _timer = setTimeout(() => {
    if (document.hidden || _pane?.contains(document.activeElement) && document.activeElement.matches('input')) _schedule();
    else _load();
  }, busy ? 5000 : 20000);
}

async function _move(id, delta) {
  await _call(`/jobs/${encodeURIComponent(id)}/move`, 'POST', { delta });
  await _load();
  _pane?.querySelector(`[data-o-id="${CSS.escape(id)}"] [data-o-act="${delta < 0 ? 'up' : 'down'}"]`)?.focus();
}

async function _act(act, btn) {
  const id = btn.closest('[data-o-id]')?.dataset.oId;
  const item = btn.closest('[data-o-item]')?.dataset.oItem;
  const job = (path) => _call(`/jobs/${encodeURIComponent(id)}/${path}`, 'POST', {});
  switch (act) {
    case 'up': return _move(id, -1);
    case 'down': return _move(id, 1);
    case 'pause': await job('pause'); return _load();
    case 'resume': await job('resume'); return _load();
    case 'cancel': await job('cancel'); return _load();
    case 'pause-all': await _call('/pause', 'POST', { paused: true }); return _load();
    case 'resume-all': await _call('/pause', 'POST', { paused: false }); return _load();
    case 'add-link': {
      const input = _pane.querySelector('.overnight-url');
      const url = (input?.value || '').trim();
      if (!url) return input?.focus();
      await _call('/podcast', 'POST', { url });
      uiModule.showToast('Added: it becomes an episode overnight.');
      return _load();
    }
    case 'remove-item': await _call(`/podcast/${encodeURIComponent(item)}`, 'DELETE'); return _load();
    case 'copy-feed': {
      const url = _pane.querySelector('.overnight-feed')?.value || '';
      try { await navigator.clipboard.writeText(url); uiModule.showToast('Feed address copied.'); }
      catch (_) { _pane.querySelector('.overnight-feed')?.select(); }
      return undefined;
    }
    case 'rotate-feed': {
      if (!window.confirm('Make a new feed address? The old one stops working; re-subscribe in your podcast app.')) return undefined;
      await _call('/podcast/rotate', 'POST', {});
      return _load();
    }
    case 'add-transcribe': {
      const input = _pane.querySelector('.overnight-folder');
      const folder = (input?.value || '').trim();
      if (!folder) return input?.focus();
      await _call('/jobs', 'POST', { kind: 'transcribe', payload: { folder } });
      return _load();
    }
    case 'add-reembed': await _call('/jobs', 'POST', { kind: 'reembed', payload: {} }); return _load();
    default: return undefined;
  }
}

/** Fill ``pane`` with the overnight queue section. */
export function renderOvernight(pane) {
  if (!pane) return;
  _pane = pane;
  _data = null;
  pane.innerHTML = loadingHtml('Loading the overnight queue…');
  pane.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-o-act]');
    if (!btn || btn.disabled) return;
    btn.disabled = true;
    try { await _act(btn.dataset.oAct, btn); }
    catch (err) { uiModule.showToast(err.message || 'That did not work'); }
    finally { btn.disabled = false; }
  });
  _load();
}

export function stopOvernight() {
  clearTimeout(_timer);
  _pane = null;
}

export default { renderOvernight, stopOvernight, headLine, jobMeta };
