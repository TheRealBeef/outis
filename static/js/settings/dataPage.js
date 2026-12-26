import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { registerContextMenu, itemsFromButtons } from '../ui/widgets/contextMenu.js';
import { renderError } from '../ui/widgets/panelStates.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { fmtBytes as _size } from '../ui/widgets/fmtBytes.js';
import { subscribe as liveSubscribe, connected as liveConnected } from '../ui/live.js';
import { BACKSTOP_MS } from '../ui/widgets/statusChip.js';

registerContextMenu('#data-backups .data-backup-row', el => itemsFromButtons(el, '.data-backup-actions > *'), { order: true });

const JOB_FIRST_READ_MS = 1000;
const JOB_FEED_DOWN_MS = 3000;
const JOB_PING_WHAT = ['data_export', 'data_import', 'data_reset'];

let _modal = null;
let _bound = false;
let _overview = null;
let _pollTimer = null;
let _jobUnsub = null;
let _jobWaiters = [];
let _importSource = null;
let _importPreview = null;

const _q = (sel) => (_modal ? _modal.querySelector(sel) : null);

function _msg(id, text, isError = false) {
  const box = _q(`#${id}`);
  if (!box) return;
  box.textContent = text || '';
  box.className = text ? (isError ? 'admin-error' : 'admin-success') : '';
}

function _when(iso) {
  if (!iso) return '';
  return fmtDateTime(iso) || iso;
}

function _label(id) {
  return (_overview?.areas || []).find(a => a.id === id)?.label || id;
}

function _downloadUrl(id) {
  return `/api/data/backups/${encodeURIComponent(id)}`;
}

function _download(id) {
  const a = document.createElement('a');
  a.href = _downloadUrl(id);
  a.download = `${id}.zip`;
  document.body.appendChild(a);
  a.click();
  a.remove();
}


const _KIND_LABEL = { export: 'Export', backup: 'Backup', import: 'Import', reset: 'Reset' };

function _showJob(job) {
  const card = _q('#data-job-card');
  if (!card) return;
  if (!job || job.state !== 'running') { card.hidden = true; card.innerHTML = ''; return; }
  card.hidden = false;
  card.innerHTML = `<div class="reindex-card-head"><span>${_esc(_KIND_LABEL[job.kind] || job.kind)} running…</span></div>`
    + `<ul class="reindex-steps"><li class="reindex-step" data-step-state="running"><span>${_esc(job.step || 'Working')}</span><span class="reindex-step-state">working…</span></li></ul>`;
}

/** Follow the running job: its status pings, plus a slow backstop (feed down: a short one). */
function _follow() {
  const first = !_jobUnsub;
  if (first) {
    _jobUnsub = liveSubscribe('status', (ping) => {
      if (ping.resync || (ping.what || []).some(w => JOB_PING_WHAT.includes(w))) _poll();
    });
  }
  clearTimeout(_pollTimer);
  // first read soon: a ping sent before the feed opened is lost
  _pollTimer = setTimeout(_poll, first ? JOB_FIRST_READ_MS : liveConnected() ? BACKSTOP_MS : JOB_FEED_DOWN_MS);
}

function _unfollow() {
  clearTimeout(_pollTimer);
  _pollTimer = null;
  if (_jobUnsub) { _jobUnsub(); _jobUnsub = null; }
}

async function _poll() {
  let st;
  try { st = await apiJson('/api/data/job'); } catch (_) { _follow(); return; }
  _showJob(st.job);
  if (st.running) { _follow(); return; }
  _unfollow();
  const waiters = _jobWaiters;
  _jobWaiters = [];
  waiters.forEach(fn => fn(st.job));
}

/** Start job; resolve once not running. */
async function _runJob(method, url, body) {
  const st = await apiJson(url, { method, body });
  _showJob(st.job);
  if (!st.running) return st.job;
  return new Promise((resolve) => {
    _jobWaiters.push(resolve);
    _follow();
  });
}

function _jobResult(job) {
  if (!job) throw new Error('The job did not report back');
  if (job.state === 'error') throw new Error(job.error || 'Failed');
  return job.result || {};
}


async function _load() {
  try {
    _overview = await apiJson('/api/data');
  } catch (err) {
    renderError(_q('#data-backups'), { text: 'The data overview could not be loaded.', error: err, onRetry: _load });
    return;
  }
  _renderAreas();
  _renderBackups();
  _renderStorage();
  _renderMigration();
  _renderSchedule();
  _renderResetPlan();
  _showJob(_overview.job);
  if (_overview.running) _follow();
}

const MIGRATION_BACKUP_NOTE = 'Its backup is for going back to the previous app version (restore it there); restored here, the migration runs again on the next start.';

const MIGRATION_UNDO_NOTE = 'Its changes are in Running > Activity; moved memories and skills undo one by one.';

// Items the run could not move: left as they were, never a reason to run again.
function _skippedNote(skipped) {
  const list = Array.isArray(skipped) ? skipped : [];
  if (!list.length) return '';
  const shown = list.slice(0, 5).map(_esc).join(', ');
  return ` Not moved (left as they were): ${list.length} item${list.length === 1 ? '' : 's'}: ${shown}${list.length > 5 ? ', …' : ''}.`;
}

function _renderMigration() {
  const box = _q('#data-migration');
  const card = _q('#data-migration-card');
  const m = _overview?.knowledge_migration;
  if (!box) return;
  const clean = m && m.status === 'done' && !m.pending && !(Array.isArray(m.skipped) && m.skipped.length);
  if (!m || (!m.status && !m.pending) || clean) { box.innerHTML = ''; if (card) card.hidden = true; return; }
  if (card) card.hidden = false;
  const when = m.finished ? _when(new Date(m.finished * 1000).toISOString()) : '';
  const backup = m.backup ? ` · backup ${_esc(m.backup)}` : '';
  let line = '';
  let btn = '';
  if (m.status === 'running') {
    line = 'Running…';
  } else if (m.status === 'failed') {
    line = `Paused: ${_esc(m.error || 'error')}. It tries again every 30 minutes.`;
    btn = '<button type="button" class="admin-btn-sm" id="data-migration-run">Run now</button>';
  } else if (m.pending) {
    line = 'Old knowledge layout found (an update or a restored backup). The migration runs by itself on the next start.';
    btn = '<button type="button" class="admin-btn-sm" id="data-migration-run">Run now</button>';
  } else {
    line = `Done ${_esc(when)}${backup}. ${MIGRATION_UNDO_NOTE}${_skippedNote(m.skipped)}${m.backup ? ' ' + MIGRATION_BACKUP_NOTE : ''}`;
  }
  box.innerHTML = `<div class="data-row"><span class="admin-toggle-sub">${line}</span>${btn}</div><div id="data-migration-msg"></div>`;
}

async function _runMigration(btn) {
  if (btn) btn.disabled = true;
  _msg('data-migration-msg', 'Running…');
  try {
    await apiJson('/api/data/knowledge-migration/apply', { body: {} });
    _msg('data-migration-msg', 'Done.');
    await _load();
  } catch (err) {
    _msg('data-migration-msg', err.message, true);
    if (btn) btn.disabled = false;
  }
}

function _renderAreas() {
  const box = _q('#data-export-areas');
  if (!box || !_overview) return;
  box.innerHTML = _overview.areas.map(a => `<label class="data-area" title="${_esc(a.hint)}">`
    + `<input type="checkbox" data-export-area="${_esc(a.id)}"${a.default_export ? ' checked' : ''}>`
    + `<span>${_esc(a.label)}</span></label>`).join('');
}

function _renderBackups() {
  const box = _q('#data-backups');
  if (!box || !_overview) return;
  const rows = _overview.backups || [];
  const cut = _overview.interrupted?.message ? `<div class="admin-error">${_esc(_overview.interrupted.message)}</div>` : '';
  if (!rows.length) { box.innerHTML = cut + '<div class="admin-toggle-sub">No backups yet.</div>'; return; }
  box.innerHTML = cut + rows.map(b => `<div class="data-backup-row" data-backup="${_esc(b.id)}">`
    + `<div class="data-backup-info"><div class="admin-toggle-label">${_esc(_when(b.created_at) || b.id)}</div>`
    + `<div class="admin-toggle-sub">${_esc(b.kind === 'backup' ? 'Full backup' : 'Export')} · ${_esc(_size(b.size))} · `
    + `${_esc((b.areas || []).length)} parts${b.secrets === 'encrypted' ? ' · keys encrypted' : ''}</div></div>`
    + `<div class="data-backup-actions"><a class="admin-btn-sm" href="${_esc(_downloadUrl(b.id))}" download>Download</a>`
    + `<button type="button" class="admin-btn-sm" data-backup-restore>Restore…</button>`
    + `<button type="button" class="admin-btn-delete" data-backup-delete>Delete forever</button></div></div>`).join('');
}

function _renderStorage() {
  const st = _overview?.storage;
  const line = _q('#data-storage');
  if (line) {
    line.textContent = !st ? '' : `${st.count} backup${st.count === 1 ? ' uses' : 's use'} ${_size(st.used)}`
      + (st.free != null ? ` · ${_size(st.free)} free on that disk` : '');
  }
  const box = _q('#data-purge-copies');
  if (!box) return;
  const copies = st?.purge_copies || [];
  box.innerHTML = !copies.length ? '' : '<div class="admin-toggle-label">Copies from data upgrades</div>'
    + '<div class="admin-toggle-sub">The database and settings as they were before an old format was dropped; removed by themselves after 30 days.</div>'
    + copies.map(c => `<div class="data-backup-row" data-purge-copy="${_esc(c.id)}"><div class="data-backup-info">`
      + `<div class="admin-toggle-label">${_esc(_when(new Date(c.mtime * 1000).toISOString()) || c.id)}</div>`
      + `<div class="admin-toggle-sub">${_esc(_size(c.size))} · ${c.files} file${c.files === 1 ? '' : 's'}</div></div>`
      + `<div class="data-backup-actions"><button type="button" class="admin-btn-delete" data-purge-delete>Delete forever</button></div></div>`).join('');
}

async function _prune(btn) {
  const sc = _overview?.schedule || {};
  const cap = Number(sc.max_gb) ? `, and the oldest beyond ${sc.max_gb} GB in total` : '';
  if (!await uiModule.styledConfirm(`Delete backups beyond the newest ${sc.keep} of each kind${cap}? Downloaded copies are not touched.`,
    { confirmText: 'Clean up', danger: true })) return;
  btn.disabled = true;
  try {
    const out = await apiJson('/api/data/backups/prune', { body: {} });
    uiModule.showToast(out.removed.length ? `${out.removed.length} backup${out.removed.length === 1 ? '' : 's'} deleted` : 'Nothing to delete', { source: 'Data' });
    await _load();
  } catch (err) {
    uiModule.showError(`Not cleaned up: ${err.message}`);
  } finally {
    btn.disabled = false;
  }
}

async function _deletePurgeCopy(id) {
  if (!await uiModule.styledConfirm('Delete this copy from before the data upgrade?', { confirmText: 'Delete', danger: true })) return;
  try {
    await apiJson(`/api/data/purge-copies/${encodeURIComponent(id)}`, { method: 'DELETE' });
    await _load();
  } catch (err) {
    uiModule.showError(`Not deleted: ${err.message}`);
  }
}

function _renderSchedule() {
  const sc = _overview?.schedule;
  if (!sc) return;
  const folder = _q('#data-schedule-folder');
  if (folder) {
    folder.placeholder = `Empty = ${sc.default_folder}`;
    folder.value = sc.folder || '';
  }
  const keep = _q('#data-schedule-keep');
  if (keep) { keep.max = String(sc.keep_max || 100); keep.value = String(sc.keep); }
  const keepHint = _q('#data-schedule-keep-hint');
  if (keepHint) keepHint.textContent = `Newest ${sc.keep} full backups and ${sc.keep} exports are kept; older ones go after the next backup or export, or Clean up now (the size cap may remove more).`;
  const fold = _q('[data-set-advanced="data.backups"]');
  if (fold && sc.folder_error) fold.open = true;
  const cap = _q('#data-schedule-maxgb');
  if (cap) cap.value = String(sc.max_gb ?? 0);
  const vec = _q('#data-schedule-vectors');
  if (vec) vec.checked = !!sc.include_vectors;
  const pass = _q('#data-schedule-pass');
  if (pass) pass.placeholder = sc.passphrase_set ? 'Passphrase stored (type to change)' : 'Optional, stored';
  const forget = _q('#data-schedule-forget');
  if (forget) forget.hidden = !sc.passphrase_set;
  const st = _q('#data-schedule-status');
  if (!st) return;
  const t = sc.automation;
  let text = '';
  if (!t) text = 'The Data Backup automation is not set up for this account.';
  else {
    const when = t.status === 'active' && t.next_run ? `next ${_when(t.next_run)}` : (t.status === 'active' ? 'no schedule' : 'paused');
    text = `${t.name}: ${when}`;
    if (t.last_run) text += ` · last run ${_when(t.last_run.at)}: ${t.last_run.status}`;
  }
  st.innerHTML = _esc(text) + (sc.folder_error ? `<div class="admin-error">${_esc(sc.folder_error)}</div>` : '')
    + (t?.last_run?.status === 'error' && t.last_run.error ? `<div class="admin-error">${_esc(t.last_run.error)}</div>` : '')
    + (!t && sc.can_set_up ? '<div class="data-row"><button type="button" class="admin-btn-add" id="data-schedule-setup">Turn on daily backups</button></div>' : '');
}

async function _setUpSchedule(btn) {
  if (btn) btn.disabled = true;
  _msg('data-schedule-msg', '');
  try {
    const sc = await apiJson('/api/data/schedule/set-up', { body: {} });
    if (_overview) _overview.schedule = sc;
    _renderSchedule();
    _msg('data-schedule-msg', 'Daily backups are on. Change the time in Automations.');
  } catch (err) {
    _msg('data-schedule-msg', `Not turned on: ${err.message}`, true);
    if (btn) btn.disabled = false;
  }
}

async function _saveSchedule(body, { btnId = 'data-schedule-save', msgId = 'data-schedule-msg' } = {}) {
  const btn = _q(`#${btnId}`);
  if (btn) btn.disabled = true;
  _msg(msgId, '');
  try {
    const sc = await apiJson('/api/data/schedule', { body });
    if (_overview) _overview.schedule = sc;
    if (_q('#data-schedule-pass')) _q('#data-schedule-pass').value = '';
    _renderSchedule();
    _msg(msgId, 'Saved.');
    await _load();
  } catch (err) {
    _msg(msgId, `Not saved: ${err.message}`, true);
  } finally {
    if (btn) btn.disabled = false;
  }
}

/** Backups card: where and how many. */
function _backupsForm() {
  return {
    folder: _q('#data-schedule-folder')?.value.trim() || '',
    keep: parseInt(_q('#data-schedule-keep')?.value || '', 10),
    max_gb: Number(_q('#data-schedule-maxgb')?.value || 0),
  };
}

/** Scheduled backups card: what goes in every full backup. */
function _scheduleForm() {
  const body = { include_vectors: !!_q('#data-schedule-vectors')?.checked };
  const pass = _q('#data-schedule-pass')?.value || '';
  if (pass) body.passphrase = pass;
  return body;
}

function _renderResetPlan() {
  // Card shows only why reset can't run.
  const box = _q('#data-reset-plan');
  if (!box || !_overview) return;
  const r = _overview.reset || {};
  box.innerHTML = (r.blocked || []).map(t => `<div class="admin-error">${_esc(t)}</div>`).join('');
  const btn = _q('#data-reset-btn');
  if (btn) btn.disabled = !!(r.blocked || []).length;
}


async function _export() {
  const ids = [..._modal.querySelectorAll('[data-export-area]:checked')].map(i => i.dataset.exportArea);
  if (!ids.length) { _msg('data-export-msg', 'Tick at least one part.', true); return; }
  const pass = _q('#data-export-pass')?.value || '';
  const btn = _q('#data-export-btn');
  btn.disabled = true;
  _msg('data-export-msg', '');
  try {
    const job = await _runJob('POST', '/api/data/export', { areas: ids, passphrase: pass || undefined });
    const res = _jobResult(job);
    _download(res.id);
    const left = (_overview?.areas || []).filter(a => !ids.includes(a.id)).map(a => a.label);
    _msg('data-export-msg', `Export ready (${_size(res.size)}); the download started.`
      + (left.length ? ` Left out: ${left.join(', ')}.` : ''));
    if (_q('#data-export-pass')) _q('#data-export-pass').value = '';
    await _load();
  } catch (err) {
    _msg('data-export-msg', `Export failed: ${err.message}`, true);
  } finally {
    btn.disabled = false;
  }
}


const TABLE_NOUNS = {
  sessions: ['chat', 'chats'], chat_messages: ['message', 'messages'], chat_plans: ['plan', 'plans'],
  memories: ['memory', 'memories'], entity_index: ['entity', 'entities'],
  research_projects: ['research question', 'research questions'], research_sources: ['source', 'sources'],
  projects: ['project', 'projects'], documents: ['document', 'documents'],
  gallery_albums: ['album', 'albums'], gallery_images: ['image', 'images'],
  automations: ['automation', 'automations'], automation_runs: ['run', 'runs'],
  user_tools: ['tool', 'tools'], task_items: ['task', 'tasks'], task_lists: ['list', 'lists'],
  calendars: ['calendar', 'calendars'], calendar_events: ['event', 'events'],
  model_endpoints: ['host', 'hosts'], email_accounts: ['email account', 'email accounts'],
  mcp_servers: ['MCP server', 'MCP servers'], webhooks: ['webhook', 'webhooks'],
};

function _countText(c) {
  if (!c) return '';
  const n = (count, [one, many]) => `${count} ${count === 1 ? one : many}`;
  const parts = [];
  let other = 0;
  for (const [table, value] of Object.entries(c.tables || {})) {
    const count = Number(value) || 0;
    if (!count) continue;
    if (TABLE_NOUNS[table]) parts.push(n(count, TABLE_NOUNS[table]));
    else other += count;
  }
  if (c.pages) parts.push(n(c.pages, ['page', 'pages']));
  if (c.files) parts.push(n(c.files, ['file', 'files']));
  if (!parts.length && other) parts.push(n(other, ['record', 'records']));
  return parts.join(', ') || 'nothing';
}

function _countTitle(c) {
  const rows = Object.entries((c && c.tables) || {}).filter(([, v]) => Number(v)).map(([t, v]) => `${t}: ${v}`);
  return rows.join('\n');
}

function _countTotal(c) {
  if (!c) return 0;
  return Object.values(c.tables || {}).reduce((n, v) => n + (Number(v) || 0), 0)
    + (Number(c.files) || 0) + (Number(c.pages) || 0);
}

/** Ticked unless file has nothing for part or merge adds nothing. */
function _defaultTicked(a) {
  const incoming = _countTotal(a.incoming);
  if (!incoming) return false;
  const pages = Number(a.incoming?.pages) || 0;
  return !(a.merge_conflicts && !pages && a.merge_conflicts >= incoming);
}

function _renderPreview() {
  const box = _q('#data-import-preview');
  if (!box) return;
  const p = _importPreview;
  if (!p) { box.innerHTML = ''; return; }
  if (!p.trusted) {
    box.innerHTML = `<div class="admin-toggle-sub">${_esc(p.note || 'Not a zip from this Outis.')}</div>`
      + `<div class="admin-toggle-sub">${_esc(p.inbox_pages || 0)} markdown page(s) found.</div>`
      + `<div class="data-row"><button class="admin-btn-add" id="data-import-run"${p.inbox_pages ? '' : ' disabled'}>Import into Inbox/</button></div>`;
    return;
  }
  const rows = (p.areas || []).map(a => `<div class="data-preview-row" data-import-area="${_esc(a.id)}">`
    + `<label class="data-area"><input type="checkbox" data-import-check${_defaultTicked(a) ? ' checked' : ''}><span>${_esc(a.label)}</span></label>`
    + `<span class="admin-toggle-sub" title="${_esc(_countTitle(a.incoming))}">in file: ${_esc(_countText(a.incoming))} · here now: ${_esc(_countText(a.current))}</span>`
    + `<select class="settings-select data-mode" data-import-mode aria-label="How to import ${_esc(a.label)}">`
    + `<option value="merge">Merge (keep what is here${a.merge_conflicts ? `, ${_esc(a.merge_conflicts)} already here` : ''})</option><option value="replace">Replace</option></select>`
    + `</div>`).join('');
  const replaceAll = '<div class="settings-row data-replace-all"><label class="settings-label" for="data-import-replace-all">Replace instead of merge</label>'
    + '<label class="admin-switch"><input type="checkbox" id="data-import-replace-all"><span class="admin-slider"></span></label></div>'
    + '<div class="admin-toggle-sub">Every ticked part: what is here is deleted first, then the file\'s copy goes in.</div>';
  const secrets = p.secrets === 'encrypted'
    ? `<div class="data-row"><input type="password" class="data-input" id="data-import-pass" placeholder="Passphrase for the keys in this file (optional)" autocomplete="off"></div>`
    : '';
  box.innerHTML = `<div class="admin-toggle-sub">${_esc(p.kind === 'backup' ? 'Full backup' : 'Export')} from ${_esc(_when(p.created_at))}`
    + `${p.created_by ? ` by ${_esc(p.created_by)}` : ''}. Merge adds what is missing and keeps what is here; Replace deletes what is here in that part first.`
    + ` Without the passphrase, keys and passwords this Outis already has stay.</div>`
    + `${replaceAll}<div class="data-preview">${rows}</div>${secrets}`
    + `<div class="data-row"><button class="admin-btn-add" id="data-import-run">Import</button></div>`;
}

async function _upload(file) {
  _msg('data-import-msg', '');
  _importSource = null;
  _importPreview = null;
  _renderPreview();
  const name = _q('#data-import-name');
  if (name) name.textContent = `${file.name} (${_size(file.size)}) uploading…`;
  try {
    const out = await apiJson('/api/data/import/upload', {
      form: file, headers: { 'Content-Type': 'application/zip', 'X-File-Name': file.name.slice(0, 200) },
    });
    _importSource = { upload: out.upload };
    _importPreview = out.preview;
    if (name) name.textContent = `${file.name} (${_size(file.size)})`;
    _renderPreview();
  } catch (err) {
    if (name) name.textContent = file.name;
    _msg('data-import-msg', `Not imported: ${err.message}`, true);
  }
}

async function _previewBackup(id) {
  _msg('data-import-msg', '');
  try {
    _importPreview = await apiJson('/api/data/import/preview', { body: { source: { backup: id } } });
    _importSource = { backup: id };
    const name = _q('#data-import-name');
    if (name) name.textContent = `Backup ${id}`;
    _renderPreview();
    _q('#data-import-preview')?.scrollIntoView({ block: 'nearest' });
  } catch (err) {
    _msg('data-import-msg', `Not readable: ${err.message}`, true);
  }
}

async function _import() {
  if (!_importSource || !_importPreview) return;
  const btn = _q('#data-import-run');
  const body = { source: _importSource, name: (_q('#data-import-name')?.textContent || '').replace(/\s*\(.*$/, '') };
  if (_importPreview.trusted) {
    const rows = [..._modal.querySelectorAll('[data-import-area]')];
    const picked = rows.filter(r => r.querySelector('[data-import-check]')?.checked);
    if (!picked.length) { _msg('data-import-msg', 'Tick at least one part.', true); return; }
    body.areas = picked.map(r => r.dataset.importArea);
    body.modes = Object.fromEntries(picked.map(r => [r.dataset.importArea, r.querySelector('[data-import-mode]').value]));
    const pass = _q('#data-import-pass')?.value || '';
    if (pass) body.passphrase = pass;
    const replaced = picked.filter(r => r.querySelector('[data-import-mode]').value === 'replace')
      .map(r => _label(r.dataset.importArea));
    if (replaced.length && !await uiModule.styledConfirm(
      `Replace ${replaced.join(', ')} with the file's copy? What is there now in those parts is deleted first.`,
      { confirmText: 'Replace', danger: true })) return;
  }
  if (btn) btn.disabled = true;
  try {
    const res = _jobResult(await _runJob('POST', '/api/data/import', body));
    if (res.trusted === false) {
      const n = (res.inbox?.pages || []).length;
      _msg('data-import-msg', `${n} page(s) added to ${res.inbox?.folder || 'Inbox/'} as untrusted pages.`);
    } else {
      _msg('data-import-msg', 'Imported. Search indexes are being rebuilt; reload Outis to see everything.');
    }
    _importSource = null;
    _importPreview = null;
    _renderPreview();
    await _load();
  } catch (err) {
    _msg('data-import-msg', `Import failed: ${err.message}`, true);
    if (btn) btn.disabled = false;
  }
}


async function _backupNow() {
  const job = await _runJob('POST', '/api/data/backups', {});
  const res = _jobResult(job);
  _download(res.id);
  await _load();
  return res;
}

async function _deleteBackup(id) {
  if (!await uiModule.styledConfirm(`Delete backup ${id} from the server? Downloaded copies are not touched.`,
    { confirmText: 'Delete', danger: true })) return;
  try {
    await apiJson(`/api/data/backups/${encodeURIComponent(id)}`, { method: 'DELETE' });
    await _load();
  } catch (err) {
    uiModule.showError(`Not deleted: ${err.message}`);
  }
}


function _resetMessage() {
  const r = _overview?.reset || {};
  const purge = (r.purge || []).map(a => a.label).join(', ');
  const keep = (r.keep || []).map(a => a.label).join(', ');
  const stops = (r.will_stop || []).length ? [`Right now: ${r.will_stop.join(' ')} Reset stops running work itself first.`] : [];
  return [
    ...stops,
    `Deleted for good: ${purge}, the TickTick tasks cache (fetched again afterwards) and caches.`,
    'The whole wiki goes too, with its history and bin. Copies of the wiki that Syncthing or Obsidian keep in sync are deleted with it.',
    `Kept: ${keep}, your login and the backups.`,
    'First a full backup of every part is made and downloaded; a copy stays on the server. If the backup fails, nothing is deleted. To undo the reset, import that backup.',
  ].join('\n\n');
}

async function _resetRun() {
  const blocked = _overview?.reset?.blocked || [];
  if (blocked.length) { _msg('data-reset-msg', blocked.join(' '), true); return; }
  const ok = await uiModule.styledConfirm(_resetMessage(), { title: 'Reset data?', confirmText: 'Back up and reset', danger: true });
  if (ok !== true) return;
  const btn = _q('#data-reset-btn');
  if (btn) btn.disabled = true;
  _msg('data-reset-msg', '');
  let backup;
  try {
    backup = await _backupNow();
  } catch (err) {
    _msg('data-reset-msg', `Backup failed, nothing was deleted: ${err.message}`, true);
    if (btn) btn.disabled = false;
    return;
  }
  try {
    const res = _jobResult(await _runJob('POST', '/api/data/reset', { confirm: true, backup: backup.id }));
    const used = res.backup?.id || backup.id;
    if (used !== backup.id) _download(used);
    const box = _q('#data-reset-msg');
    if (box) {
      box.className = '';
      const stopped = (res.stopped || []).length ? ` Stopped first: ${res.stopped.join(', ')}.` : '';
      box.innerHTML = `<div class="admin-success">Your data was reset.${_esc(stopped)} Backup: <a href="${_esc(_downloadUrl(used))}" download>${_esc(used)}</a>.</div>`
        + `<div class="data-row"><button class="admin-btn-add" id="data-reset-reload">Reload Outis</button></div>`;
    }
    _clearImport();
    _refreshAppLists();
    await _load();
    box?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  } catch (err) {
    _msg('data-reset-msg', `Reset failed: ${err.message}`, true);
    if (btn) btn.disabled = false;
  }
}

function _clearImport() {
  _importSource = null;
  _importPreview = null;
  _renderPreview();
  const name = _q('#data-import-name');
  if (name) name.textContent = '';
  _msg('data-import-msg', '');
}

function _refreshAppLists() {
  import('../chat/sessions.js').then(m => m.loadSessions && m.loadSessions()).catch(() => {});
  try { window.dispatchEvent(new CustomEvent('outis:projects-changed')); } catch (_) {}
}


function _bind() {
  if (_bound || !_modal) return;
  const panel = _modal.querySelector('[data-settings-panel="data"]');
  if (!panel) return;
  _bound = true;
  const file = panel.querySelector('#data-import-file');
  file?.addEventListener('change', () => { if (file.files?.[0]) _upload(file.files[0]); file.value = ''; });
  panel.addEventListener('change', (e) => {
    if (e.target.matches('[data-import-mode]')) {
      const all = panel.querySelector('#data-import-replace-all');
      const modes = [...panel.querySelectorAll('[data-import-mode]')];
      if (all) all.checked = modes.length > 0 && modes.every(sel => sel.value === 'replace');
      return;
    }
    if (e.target.id !== 'data-import-replace-all') return;
    const mode = e.target.checked ? 'replace' : 'merge';
    panel.querySelectorAll('[data-import-mode]').forEach(sel => { sel.value = mode; });
  });
  panel.addEventListener('click', (e) => {
    const t = e.target.closest('button, a');
    if (!t) return;
    if (t.id === 'data-export-btn') { _export(); return; }
    if (t.id === 'data-import-pick') { file?.click(); return; }
    if (t.id === 'data-import-run') { _import(); return; }
    if (t.id === 'data-schedule-save') { _saveSchedule(_scheduleForm()); return; }
    if (t.id === 'data-backups-save') { _saveSchedule(_backupsForm(), { btnId: 'data-backups-save', msgId: 'data-backups-msg' }); return; }
    if (t.id === 'data-schedule-forget') { _saveSchedule({ clear_passphrase: true }); return; }
    if (t.id === 'data-schedule-setup') { _setUpSchedule(t); return; }
    if (t.id === 'data-migration-run') { _runMigration(t); return; }
    if (t.id === 'data-backup-btn') {
      t.disabled = true;
      _backupNow().catch(err => uiModule.showError(`Backup failed: ${err.message}`)).finally(() => { t.disabled = false; });
      return;
    }
    if (t.matches('[data-backup-restore]')) { _previewBackup(t.closest('[data-backup]').dataset.backup); return; }
    if (t.matches('[data-backup-delete]')) { _deleteBackup(t.closest('[data-backup]').dataset.backup); return; }
    if (t.id === 'data-prune-btn') { _prune(t); return; }
    if (t.matches('[data-purge-delete]')) { _deletePurgeCopy(t.closest('[data-purge-copy]').dataset.purgeCopy); return; }
    if (t.id === 'data-reset-btn') { _resetRun(); return; }
    if (t.id === 'data-reset-reload') { location.reload(); }
  });
}

/** Settings > Data opened. */
export function openDataPanel(modalEl) {
  _modal = modalEl || document.getElementById('settings-modal');
  _bind();
  _load();
}

export default { openDataPanel };
