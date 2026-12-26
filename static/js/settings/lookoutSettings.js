import { fmtTime, fmtDateTime } from '../ui/widgets/fmtTime.js';
import { friendlyError } from '../ui/widgets/panelStates.js';
import { onSettingsChanged } from './bus.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

const _q = (sel, root = document) => root.querySelector(sel);
let _modal = null;
let _meta = null;
let _wired = false;
let _loading = null;

function _msg(text, bad = false) {
  const el = _q('#set-lookout-msg', _modal);
  if (!el) return;
  el.textContent = text || '';
  el.style.color = bad ? 'var(--red)' : '';
  if (text && !bad) setTimeout(() => { if (el.textContent === text) el.textContent = ''; }, 2000);
}


const _WHEN = t => (t ? fmtDateTime(t * 1000) : '');

let _pendingUndo = '';
let _undoTimer = null;
function _showUndo(undo) {
  const btn = _q('#set-lookout-log-undo', _modal);
  if (!btn) return;
  clearTimeout(_undoTimer);
  const left = undo && undo.undo ? undo.until * 1000 - Date.now() : 0;
  _pendingUndo = left > 0 ? undo.undo : '';
  btn.hidden = !_pendingUndo;
  if (!_pendingUndo) return;
  btn.textContent = `Undo clear (${undo.cleared})`;
  btn.title = `Brings back the ${undo.cleared} cleared entries; possible until ${fmtTime(undo.until * 1000)}.`;
  _undoTimer = setTimeout(() => _showUndo(null), Math.min(left, 2 ** 31 - 1));
}

async function _renderLog() {
  const list = _q('#set-lookout-log-list', _modal);
  const tally = _q('#set-lookout-log-tally', _modal);
  const notes = _q('#set-lookout-log-notes', _modal);
  if (!list) return;
  let data;
  try { data = await apiJson('/api/lookout/log'); } catch (e) {
    list.textContent = 'Could not load the log.';
    return;
  }
  _showUndo(data.undo);
  const labels = Object.fromEntries(((_meta && _meta.kinds) || []).map(k => [k.id, k.label]));
  labels.answer = 'Answer';
  labels.view = 'View';
  const areas = Object.fromEntries(((_meta && _meta.pane_areas) || []).map(a => [a.id, a.label]));
  const kinds = Object.entries(data.tally || {});
  tally.innerHTML = kinds.length
    ? '<span class="lookout-set-th">Type</span><span class="lookout-set-th">Suggested</span>'
      + '<span class="lookout-set-th">Used</span><span class="lookout-set-th">Dismissed</span>'
      + kinds.map(([k, t]) => `<span data-tally-kind="${_esc(k)}">${_esc(labels[k] || k)}</span>`
        + `<span>${t.offered}</span><span>${t.used}</span><span>${t.dismissed}</span>`).join('')
    : '';
  notes.innerHTML = (data.notes || []).slice(0, 5).map(n => `<div class="lookout-set-log-note">${_esc(_WHEN(n.t))}: `
    + `${_esc(n.text || n.label)}</div>`).join('');
  const rows = data.rows || [];
  list.innerHTML = rows.length ? rows.map(r => {
    const done = (r.outcomes || []).map(o => o.label).join(', ') || 'No action yet';
    return `<div class="lookout-set-log-row" data-log-kind="${_esc(r.kind)}">`
      + `<div class="lookout-set-log-meta">${_esc(_WHEN(r.t))} · ${_esc(labels[r.kind] || r.kind)}`
      + ` · ${_esc(areas[r.where] || r.where)}</div>`
      + `<div>${_esc(r.text)}</div><div class="lookout-set-log-meta" data-log-outcome>${_esc(done)}</div></div>`;
  }).join('') : '<div class="admin-toggle-sub">Nothing logged yet.</div>';
}


const _PCT = v => (v == null ? '–' : `${Math.round(v * 100)}%`);

function _labels() {
  const labels = Object.fromEntries(((_meta && _meta.kinds) || []).map(k => [k.id, k.label]));
  const areas = Object.fromEntries(((_meta && _meta.pane_areas) || []).map(a => [a.id, a.label]));
  return { labels, areas };
}

async function _renderTrends() {
  const box = _q('#set-lookout-trends', _modal);
  if (!box) return;
  let data;
  try { data = await apiJson('/api/lookout/effects/trends'); } catch (_) {
    box.hidden = true;
    return;
  }
  const rows = (data.rows || []).filter(r => Object.keys(r.this || {}).length || r.weeks_before);
  box.hidden = !rows.length;
  if (!rows.length) { box.innerHTML = ''; return; }
  const { labels, areas } = _labels();
  const cell = (r, name) => {
    const was = r.before ? r.before[name] : null;
    return `<span data-trend-rate="${name}">${_PCT(r.rates[name])}`
      + (was != null ? ` <span class="lookout-set-was">(was ${_PCT(was)})</span>` : '') + '</span>';
  };
  box.innerHTML = '<span class="lookout-set-th">This week vs earlier weeks</span><span class="lookout-set-th">Reached agent</span>'
    + '<span class="lookout-set-th">Used</span><span class="lookout-set-th">Dismissed</span>'
    + '<span class="lookout-set-th" title="A tool call within 2 steps of the note">Acted on</span>'
    + '<span class="lookout-set-th" title="Model label after compaction">Followed</span>'
    + rows.map(r => `<span data-trend-kind="${_esc(r.kind)}">${_esc(labels[r.kind] || r.kind)} · ${_esc(areas[r.where] || r.where)}</span>`
      + `<span>${(r.this && r.this.delivered) || 0}</span>${cell(r, 'used')}${cell(r, 'dismissed')}`
      + `${cell(r, 'tool_soon')}${cell(r, 'followed')}`).join('');
}


let _exporting = false;
function _exportMsg(text, bad = false) {
  const el = _q('#set-lookout-export-msg', _modal);
  if (!el) return;
  el.textContent = text || '';
  el.style.color = bad ? 'var(--red)' : '';
}

const _STEP = { settling: 'Reading turns…', compacting: 'Compacting', writing: 'Writing the zip…' };

async function _export() {
  if (_exporting) return;
  _exporting = true;
  const btn = _q('#set-lookout-export', _modal);
  if (btn) btn.disabled = true;
  try {
    const days = Number(_q('#set-lookout-export-days', _modal)?.value || 30);
    let { job } = await apiJson('/api/lookout/effects/export', { method: 'POST', body: { days } });
    while (job.state === 'running') {
      _exportMsg(job.step === 'compacting' ? `${_STEP.compacting} ${job.done} of ${job.total}…` : (_STEP[job.step] || 'Working…'));
      await new Promise(r => setTimeout(r, 1500));
      ({ job } = await apiJson(`/api/lookout/effects/export/${encodeURIComponent(job.id)}`));
    }
    if (job.state !== 'done') throw new Error((job.errors || []).join('; ') || 'Export failed');
    const a = document.createElement('a');
    a.href = `/api/lookout/effects/export/${encodeURIComponent(job.id)}/download`;
    a.download = '';
    document.body.appendChild(a);
    a.click();
    a.remove();
    const note = (job.errors || []).length ? ` (${job.errors.join('; ')})` : '';
    _exportMsg(`Export ready${note}`, !!note);
  } catch (e) {
    _exportMsg(friendlyError(e, 'The export did not finish.'), true);
  } finally {
    _exporting = false;
    if (btn) btn.disabled = false;
  }
}


async function _load() {
  _meta = await apiJson('/api/lookout/settings/meta');
  const row = _q('#set-lookout-export-row', _modal);
  if (row) row.hidden = !window._isAdmin;
  await Promise.all([_renderLog(), _renderTrends()]);
}

function _wire() {
  if (_wired) return;
  _wired = true;
  _q('#set-lookout-log-refresh', _modal)?.addEventListener('click', () => { _renderLog(); _renderTrends(); });
  _q('#set-lookout-export', _modal)?.addEventListener('click', _export);
  _q('#set-lookout-log-clear', _modal)?.addEventListener('click', _clearLog);
  _q('#set-lookout-log-undo', _modal)?.addEventListener('click', () => _undoClear(_pendingUndo));
  document.addEventListener('outis:settings-reset', () => {
    if (_meta) refreshLookoutSettings();
  });
  onSettingsChanged(({ keys }) => {
    if (!_meta) return;
    if (keys.includes('*') || keys.includes('lookout_feedback')) refreshLookoutSettings();
  });
}

async function _clearLog() {
  const ask = 'Clear the Lookout log? What it said and what you did with it is forgotten (Undo brings it back).';
  const ok = await window.styledConfirm(ask, { title: 'Lookout log', confirmText: 'Clear', danger: true });
  if (!ok) return;
  let cleared = null;
  try { cleared = await apiJson('/api/lookout/log/clear', { method: 'POST', body: {} }); } catch (e) {
    _msg(friendlyError(e, 'The log was not cleared.'), true);
  }
  await _renderLog();
  if (!cleared || !cleared.undo) return;
  const ui = (await import('../ui/widgets/ui.js?v=20261027b9')).default;
  ui.undoToastFor('Lookout log cleared', () => _undoClear(cleared.undo));
}

async function _undoClear(token) {
  if (!token) return;
  try {
    await apiJson('/api/lookout/log/restore', { method: 'POST', body: { undo: token } });
    _msg('Log restored');
  } catch (e) {
    _msg(friendlyError(e, 'The log was not restored.'), true);
  }
  _renderLog();
}

/** Load or reload page. */
export function refreshLookoutSettings(modalEl) {
  _modal = modalEl || _modal || document.getElementById('settings-modal');
  if (!_modal) return Promise.resolve();
  _wire();
  if (!_loading) {
    _loading = _load().catch(e => _msg(friendlyError(e, 'Lookout settings could not be loaded.'), true))
      .finally(() => { _loading = null; });
  }
  return _loading;
}

export default { refreshLookoutSettings };
