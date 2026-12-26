import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';
import { errorText, loadingHtml, errorHtml } from '../ui/widgets/panelStates.js';
import { fmtBytes } from '../ui/widgets/fmtBytes.js';
import { categoryLabel } from './boardFilters.js';
import { holdRemoteImages } from '../workspace/files.js';
import { pickWikiFolder } from '../vault/folderPicker.js';

const API = '/api/projects';
const STATUS_WORDS = { active: 'Active', paused: 'Paused', done: 'Done' };
const WIKI_CHOICES = [
  ['keep', 'Keep its wiki folder', 'The project page, Log and notes stay where they are (a new project can take the folder over later).'],
  ['archive', 'Move the folder to the archive', 'The folder moves under the archive folder; links follow.'],
  ['delete', 'Delete the folder too', 'The folder goes to the wiki Trash; restoring the project (Undo, or the Trash) brings it back. Files sorted for the wiki are zipped instead.'],
];

const _i = (name, size = 12) => icon(name, { size });
const _p = (pid) => `${API}/${encodeURIComponent(pid)}`;
function _err(e, prefix) { try { uiModule.showError(`${prefix}: ${errorText(e)}`); } catch (_) { /* no toast host */ } }

/** Undo a vault job (category move, pull, archive move). */
export async function undoVaultJob(job) {
  if (!job) return;
  await apiJson('/api/vault/undo', { method: 'POST', body: { job } });
}

function _undoToast(text, job, after) {
  if (!job) { uiModule.showToast(text); return; }
  uiModule.undoToastFor(text, async () => {
    try { await undoVaultJob(job); uiModule.showToast('Undone'); await after?.(); } catch (e) { _err(e, 'Not undone'); }
  });
}

export function openWikiPath(path) {
  if (!path) return;
  try { window.libraryModule?.openPage?.(path); } catch (_) { /* Library not ready */ }
}

let _cats = null;
export async function loadCategories(force = false) {
  if (_cats && !force) return _cats;
  _cats = await apiJson(`${API}/categories`);
  return _cats;
}

/** <option>s of the categories (nested ones indented under their parent), ``current`` selected. */
export function categoryOptions(cats, current, { addNew = false } = {}) {
  const list = [...(cats?.categories || [])];
  if (current && !list.some(c => c.name === current)) list.unshift({ name: current, depth: current.split('/').length - 1 });
  return list.map((c) => {
    const depth = c.depth ?? (c.name.split('/').length - 1);
    return `<option value="${esc(c.name)}"${c.name === current ? ' selected' : ''}>${'\u00a0\u00a0'.repeat(depth)}${esc(categoryLabel(c.name))}</option>`;
  }).join('') + (addNew ? '<option value="__new">New category…</option><option value="__folder">Use an existing wiki folder…</option>' : '');
}

async function _newCategory() {
  const name = await uiModule.styledPrompt('A wiki area folder; a path nests it (Electronics, Games/Skyrim…):', {
    title: 'New category', confirmText: 'Add', maxLength: 120 });
  if (!name) return '';
  const out = await apiJson(`${API}/categories`, { method: 'POST', body: { name } });
  _cats = null;
  return out.name || name;
}

/** Category / status / wiki folder bar of the Overview. ``onChange(row)`` after a PATCH. */
/** What the bar shows: same key = nothing to redraw. */
export function spotKey(detail, writable) {
  const st = detail?.state || {};
  return JSON.stringify([st.spot || detail?.spot || '', st.category ?? detail?.category ?? '', detail?.stage || 'active', st.path || '', !!writable]);
}

export async function renderSpotBar(host, { pid, detail, writable, onChange } = {}) {
  if (!host || !detail) return;
  const st = detail.state || {};
  const spot = st.spot || detail.spot || '';
  const category = st.category ?? detail.category ?? '';
  const stage = detail.stage || 'active';
  host.dataset.key = spotKey(detail, writable);
  host.innerHTML = `
    <div class="project-repo-row project-spot-bar">
      <label class="project-field-label">Category
        <select class="memory-sort-select" data-spot="category"${writable ? '' : ' disabled'}><option value="${esc(category)}">${esc(categoryLabel(category) || '…')}</option></select></label>
      <label class="project-field-label">Status
        <select class="memory-sort-select" data-spot="stage"${writable ? '' : ' disabled'}>${Object.entries(STATUS_WORDS)
          .map(([k, w]) => `<option value="${k}"${k === stage ? ' selected' : ''}>${w}</option>`).join('')}</select></label>
      ${spot ? `<button type="button" class="project-strip-link" data-spot="open" title="Open the project's wiki folder (its page)">${_i('folder')}<span>${esc(spot)}/</span></button>
      <button type="button" class="project-strip-link" data-spot="formats" title="Writing guides (Log, reports…) and this project's own versions">${_i('file-pen')}<span>Formats</span></button>` : ''}
    </div>`;
  const catSel = host.querySelector('[data-spot="category"]');
  if (writable) {
    loadCategories().then((cats) => { if (catSel.isConnected) catSel.innerHTML = categoryOptions(cats, category, { addNew: true }); })
      .catch(() => { /* the current one stays */ });
  }
  host.querySelector('[data-spot="open"]')?.addEventListener('click', () => openWikiPath(st.path || (spot ? `${spot}/${spot.split('/').pop()}.md` : '')));
  host.querySelector('[data-spot="formats"]')?.addEventListener('click', () => openProjectFormats(pid));
  catSel.addEventListener('change', async () => {
    let want = catSel.value;
    if (want === '__new') {
      try { want = await _newCategory(); } catch (e) { _err(e, 'Not added'); want = ''; }
      if (!want) { catSel.value = category; return; }
    }
    let body = { category: want };
    if (want === '__folder') {
      catSel.value = category;
      const folder = await pickWikiFolder({ title: 'Wiki folder for this project', okText: 'Use this folder', noRoot: true, current: category });
      if (!folder || folder === spot) return;
      body = { folder };
    }
    if (want === category) return;
    catSel.disabled = true;
    try {
      const row = await apiJson(_p(pid), { method: 'PATCH', body });
      _cats = null;
      _undoToast(row.moved?.joined ? `Joined ${row.spot}/ with the pages already there` : `Moved to ${row.spot || want}/`, row.moved?.job, () => onChange?.());
      await onChange?.(row);
    } catch (e) { _err(e, 'Not moved'); catSel.value = category; }
    catSel.disabled = false;
  });
  host.querySelector('[data-spot="stage"]').addEventListener('change', async (e) => {
    try {
      const row = await apiJson(_p(pid), { method: 'PATCH', body: { stage: e.target.value } });
      uiModule.undoToastFor(`${STATUS_WORDS[row.stage]}: ${row.name}`, async () => {
        try { await onChange?.(await apiJson(_p(pid), { method: 'PATCH', body: { stage } })); } catch (err) { _err(err, 'Not undone'); }
      });
      await onChange?.(row);
    } catch (err) { _err(err, 'Not changed'); e.target.value = stage; }
  });
}

/** Library > Formats with this project picked. */
export function openProjectFormats(pid) {
  try { window.libraryModule?.openFromHash?.(`#open=library&formats=1&project=${encodeURIComponent(pid)}`); } catch (_) { /* Library not ready */ }
}

/** Log section HTML (newest entries, Open Log, add entry). Remote images wait for "Load images": CI, email,
 * outside agents and the API write lines here, and loading tells their server the Log was opened. */
export function logSectionHtml(state, { writable, md, showImages = false }) {
  const log = String(state?.log || '').trim();
  let html = log ? md(log) : '';
  let held = 0;
  if (html && !showImages) ({ html, held } = holdRemoteImages(html));
  return `<section class="project-doc-section project-log-section"><h6>Log</h6>
    ${held ? `<div class="todo-field-row trust-actions"><span class="todo-hint">Remote images held back: Log lines can come from outside sources, and loading them tells their server you opened it.</span>
      <button type="button" class="memory-toolbar-btn" data-act="log-load-images">Load images</button></div>` : ''}
    ${log ? `<div class="project-md">${html}</div>` : '<p class="project-muted">No entries yet. Recaps, plan steps, outside agents and you add dated lines.</p>'}
    <div class="project-files-bar">
      ${writable ? `<input class="styled-prompt-input project-log-input" maxlength="600" placeholder="Add an entry (decision, problem, measurement…)" aria-label="Add a Log entry">
      <button type="button" class="memory-toolbar-btn" data-act="log-add">${_i('plus')}<span>Add</span></button>` : ''}
      ${state?.log_path ? `<button type="button" class="memory-toolbar-btn" data-act="log-open" title="The whole Log in the wiki">${_i('book-open-text')}<span>Open Log</span></button>` : ''}
    </div></section>`;
}

/** Wire the Log section inside ``host``; ``onAdded`` after an entry is saved; ``onLoadImages`` redraws it with
 * remote images shown. */
export function wireLog(host, { pid, state, onAdded, onLoadImages } = {}) {
  const input = host.querySelector('.project-log-input');
  const add = async () => {
    const text = (input?.value || '').trim();
    if (!text) return;
    input.disabled = true;
    try {
      await apiJson(`${_p(pid)}/log`, { method: 'POST', body: { text } });
      input.value = '';
      uiModule.showToast('Added to the Log');
      await onAdded?.();
    } catch (e) { _err(e, 'Not added'); }
    input.disabled = false;
  };
  host.querySelector('[data-act="log-add"]')?.addEventListener('click', add);
  input?.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); add(); } });
  host.querySelector('[data-act="log-open"]')?.addEventListener('click', () => openWikiPath(state?.log_path));
  host.querySelector('[data-act="log-load-images"]')?.addEventListener('click', () => onLoadImages());
}

/** Pull proposals of the agent: review list (approve the ticked pages / dismiss). */
export async function renderPullProposals(host, { pid, writable, onChange } = {}) {
  if (!host) return;
  let items = [];
  try { items = (await apiJson(`${_p(pid)}/pull-proposals`)).proposals || []; } catch (_) { items = []; }
  if (!host.isConnected) return;
  const key = JSON.stringify([items, !!writable]);
  if (host.dataset.key === key) return;
  host.dataset.key = key;
  if (!items.length) { host.innerHTML = ''; return; }
  host.innerHTML = `<section class="project-doc-section project-pulls" aria-label="Pages proposed for this project"><h6>Pages proposed for this project</h6>
    ${items.map(p => `<div class="project-main-edit project-pull" data-prid="${esc(p.id)}">
      <p class="project-muted">${esc(p.why || 'The agent thinks these pages belong here.')} · ${p.how === 'link' ? 'link under Related' : 'move into the folder'}</p>
      ${(p.paths || []).map(path => `<label class="project-new-switch"><input type="checkbox" data-path="${esc(path)}" checked${writable ? '' : ' disabled'}><span>${esc(path)}</span></label>`).join('')}
      ${writable ? `<div class="project-actions">
        <button type="button" class="memory-toolbar-btn" data-pull="dismiss">Dismiss</button>
        <button type="button" class="memory-toolbar-btn project-primary" data-pull="approve">${p.how === 'link' ? 'Link ticked' : 'Move ticked in'}</button></div>` : ''}
    </div>`).join('')}</section>`;
  host.querySelectorAll('.project-pull').forEach((box) => {
    const prid = box.dataset.prid;
    const prop = items.find(x => x.id === prid) || {};
    box.querySelectorAll('[data-pull]').forEach(btn => btn.addEventListener('click', async () => {
      const approve = btn.dataset.pull === 'approve'
        ? [...box.querySelectorAll('input[data-path]:checked')].map(i => i.dataset.path) : [];
      btn.disabled = true;
      try {
        const out = await apiJson(`${_p(pid)}/pull-proposals/${encodeURIComponent(prid)}`, { method: 'POST', body: { approve, how: prop.how || 'move' } });
        if (out.dismissed) uiModule.showToast('Proposal dismissed');
        else _undoToast(_pullLine(out), out.job, () => onChange?.());
        await onChange?.();
        renderPullProposals(host, { pid, writable, onChange });
      } catch (e) { btn.disabled = false; _err(e, 'Not done'); }
    }));
  });
}

function _pullLine(out) {
  const bits = [];
  if (out.moved?.length) bits.push(`${out.moved.length} moved in`);
  if (out.linked?.length) bits.push(`${out.linked.length} linked`);
  if (out.skipped?.length) bits.push(`${out.skipped.length} skipped (${out.skipped[0].why || ''})`);
  return bits.length ? `Pulled into the project: ${bits.join(', ')}` : 'Nothing pulled in';
}

function _sortRow(it, groups) {
  const opts = groups.filter(g => g.key !== 'code' || it.repo)
    .map(g => `<option value="${esc(g.key)}"${g.key === it.group ? ' selected' : ''}>${esc(g.label)}</option>`).join('');
  const note = it.suggested ? ' · suggested by the agent' : (it.unclear && !it.chosen ? ' · type not known' : '');
  return `<div class="project-row" data-path="${esc(it.path)}">
    <div class="project-row-main"><span class="memory-item-title">${esc(it.path || 'The whole folder')}${it.dir ? '/' : ''}</span>
      <span class="project-muted">${esc(it.why)}${note} · ${esc(fmtBytes(it.size || 0))}</span></div>
    <select class="memory-sort-select" aria-label="${esc(it.path || 'The whole folder')}: what happens">${opts}</select></div>`;
}

function _sortWhere(v, when) {
  const wiki = v.wiki ? `wiki: ${esc(v.wiki)}/` : 'no wiki folder, so those files are zipped too';
  const code = v.forge ? 'code is pushed to the forge' : 'no forge set, so repositories become git bundles in the archive';
  if (when === 'archive') {
    return `<p class="project-muted">Archiving keeps copies now: ${wiki}; archive: ${esc(v.archive)}/; ${code}. Its folder keeps its files except those set to Remove (rebuild them after a Restore); uncommitted edits stay there, not pushed. If a step fails it stays active and shows in Needs you.</p>`;
  }
  const kept = v.kept ? ' Kept when it was archived: only what changed since is kept again.' : '';
  return `<p class="project-muted">When it is deleted for good (Delete forever, Empty Trash or the automatic clean-up): ${wiki}; archive: ${esc(v.archive)}/; ${code}.${kept} Nothing is removed until every push, copy and zip has worked; if one fails the project stays in the Trash and shows in Needs you.</p>`;
}

function purgeSortSection(pid, when = 'delete') {
  const host = document.createElement('div');
  host.className = 'project-delete-sort';
  host.innerHTML = `<p class="project-field-label">Its files</p>${loadingHtml('Sorting its files…')}`;
  const touched = new Set();
  let view = null;
  const draw = () => {
    host.innerHTML = `<p class="project-field-label">Its files</p>${_sortWhere(view, when)}${view.items.length
      ? view.items.map(it => _sortRow(it, view.groups)).join('') : '<p class="project-muted">Its folder is empty.</p>'}`;
    host.querySelectorAll('select[aria-label]').forEach((sel) => {
      sel.addEventListener('change', () => touched.add(sel.closest('[data-path]').dataset.path));
    });
  };
  const url = (suggest) => `${_p(pid)}/purge-sort${suggest ? '?suggest=1' : ''}`;
  apiJson(url(false)).then((v) => {
    view = v;
    draw();
    if (!v.items.some(i => i.unclear && !i.chosen)) return;
    apiJson(url(true)).then((hinted) => {
      if (!host.isConnected) return;
      const now = plan();
      const by = new Map(hinted.items.map(i => [i.path, i]));
      view.items = view.items.map(i => (touched.has(i.path) ? { ...i, group: now[i.path] } : (by.get(i.path) || i)));
      draw();
    }).catch(() => { /* no suggestion: unclear items stay in the zip */ });
  }).catch((e) => { host.innerHTML = errorHtml({ text: `Its files could not be listed: ${errorText(e)}`, compact: true }); });
  const plan = () => Object.fromEntries([...host.querySelectorAll('[data-path] select')]
    .map(sel => [sel.closest('[data-path]').dataset.path, sel.value]));
  return { el: host, plan: () => (view ? plan() : null) };
}

async function _savePlan(pid, plan) {
  if (!plan) return true;
  try { await apiJson(`${_p(pid)}/purge-plan`, { method: 'PUT', body: { plan } }); return true; } catch (e) { _err(e, 'Not saved'); return false; }
}

/** Delete dialog: what happens to the wiki folder now and to the files at delete for good. Resolves 'keep' |
 * 'archive' | 'delete' | null (cancel); the file groups are saved on the project first. */
export async function askDeleteProject(p) {
  const n = (p.chat_ids || []).length;
  const body = document.createElement('div');
  body.innerHTML = `<p id="project-delete-msg">Move "${esc(p.name)}" to the Trash? Its files${n ? ` and ${n} chat${n === 1 ? '' : 's'}` : ''} go with it; Undo or the Trash brings it back (archived).</p>
    <p class="project-field-label">Its wiki folder${p.spot ? ` (${esc(p.spot)}/)` : ''}</p>
    <div class="project-delete-wiki" role="radiogroup" aria-label="Its wiki folder">${WIKI_CHOICES.map(([k, label, hint], i) => `
      <label class="project-new-switch" title="${esc(hint)}"><input type="radio" name="project-delete-wiki" value="${k}"${i ? '' : ' checked'}><span>${label}<br><span class="project-muted">${esc(hint)}</span></span></label>`).join('')}</div>`;
  const sort = purgeSortSection(p.id);
  body.appendChild(sort.el);
  const dlg = uiModule.styledDialog({
    id: 'project-delete-dialog', title: 'Move project to Trash', body, describedBy: 'project-delete-msg',
    focus: '#project-delete-cancel', dismissValue: null,
    buttons: [{ id: 'project-delete-cancel', label: 'Cancel', value: null },
      { id: 'project-delete-ok', label: 'Move to Trash', kind: 'danger',
        onClick: (d) => d.close({ wiki: body.querySelector('input[name="project-delete-wiki"]:checked')?.value || 'keep', plan: sort.plan() }) }],
  });
  const got = await dlg.done;
  if (!got) return null;
  return (await _savePlan(p.id, got.plan)) ? got.wiki : null;
}

/** Archive dialog: the files' sorted list (kept before it is archived). Resolves true when confirmed (groups
 * saved). `lead`: its lead run is going (it pauses; Continue after Restore). */
export async function askArchiveProject(p) {
  const body = document.createElement('div');
  const lead = p.lead?.status === 'active' ? ' Its project lead and workers stop; after Restore, Continue picks the run up.' : '';
  body.innerHTML = `<p id="project-archive-msg">Archive "${esc(p.name)}"? Its files are kept first (sorted as below); then it becomes read-only and leaves the chat list, its chats archived with it.${lead} Restore brings it back.</p>`;
  const sort = purgeSortSection(p.id, 'archive');
  body.appendChild(sort.el);
  const dlg = uiModule.styledDialog({
    id: 'project-archive-dialog', title: 'Archive project', body, describedBy: 'project-archive-msg',
    focus: '#project-archive-cancel', dismissValue: null,
    buttons: [{ id: 'project-archive-cancel', label: 'Cancel', value: null },
      { id: 'project-archive-ok', label: 'Archive', kind: 'primary', onClick: (d) => d.close({ plan: sort.plan() }) }],
  });
  const got = await dlg.done;
  return !!got && _savePlan(p.id, got.plan);
}

/** Trash: Delete forever of a project, with its files' sorted list. Resolves true when confirmed (groups saved). */
export async function askPurgeProject(pid, title) {
  const body = document.createElement('div');
  body.innerHTML = `<p id="project-purge-msg">Delete "${esc(title)}" forever? Its chats and record go; its files are sorted as below. This can't be undone.</p>`;
  const sort = purgeSortSection(pid);
  body.appendChild(sort.el);
  const dlg = uiModule.styledDialog({
    id: 'project-purge-dialog', title: 'Delete project forever', body, describedBy: 'project-purge-msg',
    focus: '#project-purge-cancel', dismissValue: null,
    buttons: [{ id: 'project-purge-cancel', label: 'Cancel', value: null },
      { id: 'project-purge-ok', label: 'Delete forever', kind: 'danger', onClick: (d) => d.close({ plan: sort.plan() }) }],
  });
  const got = await dlg.done;
  return !!got && _savePlan(pid, got.plan);
}

/** Wiki: "Pull into project" picker for ``paths`` (pages, files or folders). */
export async function pullIntoProject(paths, { onDone } = {}) {
  const list = (paths || []).filter(Boolean);
  if (!list.length) return null;
  let rows = [];
  try { rows = (await apiJson(API)).projects || []; } catch (e) { _err(e, "Couldn't load projects"); return null; }
  rows = rows.filter(p => !p.kind);
  if (!rows.length) { uiModule.showToast('No active projects to pull into'); return null; }
  const body = document.createElement('div');
  body.className = 'project-main-edit project-pull-picker';
  body.innerHTML = `<p id="project-pull-msg">${list.length === 1 ? esc(list[0]) : `${list.length} items`}</p>
    <label class="project-field-label" for="project-pull-project">Project</label>
    <select id="project-pull-project" class="memory-sort-select">${rows.map(p => `<option value="${esc(p.id)}">${esc(p.name)}${p.spot ? ` (${esc(p.spot)}/)` : ''}</option>`).join('')}</select>
    <div role="radiogroup" aria-label="How">
      <label class="project-new-switch"><input type="radio" name="project-pull-how" value="move" checked><span>Move into its folder <span class="project-muted">(links follow)</span></span></label>
      <label class="project-new-switch"><input type="radio" name="project-pull-how" value="link"><span>Link under Related <span class="project-muted">(the page stays where it is)</span></span></label>
    </div>`;
  const dlg = uiModule.styledDialog({
    id: 'project-pull-dialog', title: 'Pull into project', body, describedBy: 'project-pull-msg', closeButton: true,
    buttons: [{ label: 'Cancel', value: null }, { id: 'project-pull-ok', label: 'Pull in', kind: 'primary',
      onClick: (d) => d.close({ pid: body.querySelector('#project-pull-project').value,
        how: body.querySelector('input[name="project-pull-how"]:checked')?.value || 'move' }) }],
  });
  const pick = await dlg.done;
  if (!pick) return null;
  try {
    const out = await apiJson(`${_p(pick.pid)}/pull`, { method: 'POST', body: { paths: list, how: pick.how } });
    _undoToast(_pullLine(out), out.job, () => onDone?.(null));
    await onDone?.(out);
    return out;
  } catch (e) { _err(e, 'Not pulled in'); return null; }
}

if (typeof window !== 'undefined') window.projectSpot = { pullIntoProject };
