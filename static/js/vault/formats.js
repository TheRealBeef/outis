import { createListKit } from '../ui/widgets/listKit.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';
import { esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';
import { mdToHtml } from '../ui/widgets/markdown.js';
import { styledPrompt } from '../ui/widgets/ui.js?v=20261027b9';
import { sortPicker } from '../ui/widgets/sortPicker.js';
import { moveManyToTrash, restoreFromTrash } from '../data/trash.js';
import vaultEditor from './editor.js';

const ALL = 'all';
const MODE_TEXT = { extends: 'adds to it', replaces: 'replaces it' };

let _host = null;
let _kit = null;
let _projects = [];
let _want = null;

const _toast = text => window.uiModule?.showToast?.(text);
const _pathOf = f => f.generic || f.project;
const _project = () => (_kit && _kit.state.filter !== ALL ? _kit.state.filter : '');

/** Fresh list, and the open guide's text (closed when it is gone). */
async function _refresh() {
  if (!_kit) return;
  await _kit.reload({ keepScroll: true });
  const open = _kit.state.openId;
  if (!open) return;
  if (_kit.items().some(f => f.name === open)) _kit.refreshTab('guide'); else _kit.close();
}

function _md(text) {
  const box = el('div', 'md-content fmt-text');
  try { box.innerHTML = mdToHtml(String(text || '')); } catch (_) { box.textContent = String(text || ''); }
  return box;
}

/** Edit a guide page here; Back returns to the list. */
function _edit(path) {
  return vaultEditor.openVaultPage({ path }, { host: _host, backLabel: 'Back to the formats', edit: true, onClose: () => _refresh() });
}

async function _refine(path, from) {
  try {
    const { openPageReview } = await import('./pageReview.js');
    await openPageReview({ path, from });
  } catch (e) { _toast(errorText(e, 'Chat not opened')); }
}

async function _rename(f, to) {
  const name = String(to || '').trim();
  if (!name || name === f.name) return false;
  if (_kit.items().some(x => x.name !== f.name && x.name.toLowerCase() === name.toLowerCase())) {
    _toast(`There is already a format named ${name}`);
    return false;
  }
  try {
    const out = await apiJson('/api/vault/move', { method: 'POST', body: { path: _pathOf(f), title: name }, fallback: 'Not renamed' });
    const now = out.title || name;
    await _kit.reload({ keepScroll: true });
    await _kit.open(now, { step: false });
    window.uiModule?.undoToastFor?.(`Renamed to ${now}. Automations, skills and projects that use it still find it.`, async () => {
      await apiJson('/api/vault/undo', { method: 'POST', body: { job: out.job }, fallback: 'Undo failed' });
      await _kit?.reload({ keepScroll: true });
      await _kit?.open(f.name, { step: false });
    });
    return true;
  } catch (e) { _toast(errorText(e, 'Not renamed')); return false; }
}

async function _askRename(f) {
  const name = await styledPrompt('New name', { title: `Rename ${f.name}`, defaultValue: f.name, confirmText: 'Rename' });
  if (name) await _rename(f, name);
}

/** Guide pages to the Trash: {message, undo}, or false when none went. */
async function _trash(paths) {
  const pages = await Promise.all(paths.map(path => apiJson('/api/vault/page?' + new URLSearchParams({ path })).catch(() => null)));
  const { moved, failed } = await moveManyToTrash('pages', pages.filter(p => p?.id).map(p => p.id));
  if (failed.length) _toast(`Not moved: ${failed[0].error}`);
  if (!moved.length) return false;
  return {
    message: `Moved ${moved.length === 1 ? 'the format' : `${moved.length} formats`} to Trash`,
    undo: async () => { for (const id of moved) await restoreFromTrash('pages', id); },
  };
}

async function _trashOne(path) {
  const out = await _trash([path]);
  if (!out) return;
  await _refresh();
  window.uiModule?.undoToastFor?.(out.message, async () => { await out.undo(); await _refresh(); });
}

async function _new() {
  const name = await styledPrompt('A kind of document Outis writes for you (weekly report, supplier email, ...).',
    { title: 'New format', placeholder: 'Name', confirmText: 'Create' });
  if (!name || !name.trim()) return;
  try {
    const out = await apiJson('/api/vault/formats/new', { method: 'POST', body: { name: name.trim() }, fallback: 'Not created' });
    if (!out.created) _toast('That format exists');
    await _kit.reload();
    await _kit.open(out.path.split('/').pop().replace(/\.md$/i, ''));
  } catch (e) { _toast(errorText(e, 'Not created')); }
}

function _menu(f) {
  const path = _pathOf(f);
  return [
    { label: 'Edit', icon: icon('square-pen', { size: 13 }), action: () => _edit(path) },
    { label: 'Refine with Outis', icon: icon('message-square', { size: 13 }), action: () => _refine(path) },
    { label: 'Rename…', icon: icon('pencil', { size: 13 }), action: () => _askRename(f) },
    { label: 'Move to Trash', icon: icon('trash-2', { size: 13 }), danger: true, action: () => _trashOne(path) },
  ];
}

function _row(f) {
  const chips = [];
  if (f.stub) chips.push('<span class="oi-chip" title="Only a start so far: edit it or refine it with Outis">not written yet</span>');
  if (!f.generic) chips.push('<span class="oi-chip" title="Only this project has it">project only</span>');
  else if (f.project) chips.push(`<span class="oi-chip" title="${esc(f.project)}">project ${esc(MODE_TEXT[f.mode] || f.mode)}</span>`);
  if (f.summary) chips.push(`<span class="todo-meta-text">${esc(f.summary)}</span>`);
  return `<div class="todo-title">${esc(f.name)}</div>` + (chips.length ? `<div class="todo-meta">${chips.join('')}</div>` : '');
}

function _head(f) {
  const name = el('input', { class: 'todo-detail-title', 'aria-label': 'Format name', title: 'Click to rename' });
  name.value = f.name;
  name.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); name.blur(); } });
  name.addEventListener('change', async () => { if (!(await _rename(f, name.value))) name.value = f.name; });
  return el('div', 'entity-detail-head', name);
}

async function _makeVersion(f, project, mode) {
  try {
    await apiJson('/api/vault/formats/project-version', { method: 'POST', body: { name: f.name, project, mode }, fallback: 'Not created' });
    await _refresh();
  } catch (e) { _toast(errorText(e, 'Not created')); }
}

function _actions(path) {
  return el('div', 'rev-start fmt-actions', [
    btn('Edit', 'memory-toolbar-btn fmt-edit', () => _edit(path), { icon: 'square-pen' }),
    btn('Refine with Outis', 'memory-toolbar-btn fmt-refine', e => _refine(path, e.currentTarget),
      { icon: 'message-square', title: 'A chat about this guide: Outis asks for examples and proposes changes (page history keeps every version)' }),
    btn('Move to Trash', 'memory-toolbar-btn fmt-trash', () => _trashOne(path), { icon: 'trash-2' }),
  ]);
}

/** One project's version: folded; its text loads when opened. */
function _version(f, p, open) {
  const body = el('div', 'fmt-version-body');
  const d = el('details', 'fold fmt-version',
    el('summary', '', el('span', '', p.name), el('span', 'oi-chip', MODE_TEXT[p.mode] || p.mode)), body);
  d.addEventListener('toggle', async () => {
    if (!d.open || body.childNodes.length) return;
    body.append(_actions(p.path));
    try {
      const v = await apiJson('/api/vault/formats/view?' + new URLSearchParams({ name: f.name, project: p.id }));
      body.append(_md(v.project_text));
    } catch (e) { body.append(el('p', 'memory-desc', errorText(e, 'Not loaded'))); }
  });
  if (open) d.open = true;
  return d;
}

/** "Tailor it for" a project: pick one, then add to the guide or replace it there. */
function _tailor(f, versions) {
  const left = _projects.filter(p => !versions.some(v => v.id === p.id));
  if (!left.length) return null;
  const sel = el('select', { 'aria-label': 'Project' }, left.map(p => el('option', { value: p.id }, p.name || p.id)));
  if (left.some(p => p.id === _project())) sel.value = _project();
  const row = el('div', 'rev-start fmt-tailor', el('span', 'memory-desc', 'Tailor it for'), sel,
    btn('Add to it', 'memory-toolbar-btn fmt-extend', () => _makeVersion(f, sel.value, 'extends'), { title: "This guide plus the project's own additions" }),
    btn('Replace it', 'memory-toolbar-btn fmt-replace', () => _makeVersion(f, sel.value, 'replaces'), { title: "The project's own guide instead of this one; starts as a copy" }));
  sortPicker(sel, { icon: () => icon('briefcase', { size: 13 }), search: 'Find a project' });
  return row;
}

function _guide(host, f, v) {
  if (v.summary) host.appendChild(el('p', 'memory-desc', v.summary));
  if (v.used_for) host.appendChild(el('p', 'memory-desc', `Outis also uses it by itself for ${v.used_for}.`));
  if (v.generic) host.append(_actions(v.generic), _md(v.generic_text));
  const versions = v.projects || [];
  const tailor = v.generic ? _tailor(f, versions) : null;
  if (!versions.length && !tailor) return;
  const sec = el('section', 'rev-section fmt-projects', el('h3', 'rev-section-head', 'In projects'));
  if (!versions.length) sec.appendChild(el('p', 'memory-desc', 'Every project uses it as it is.'));
  const now = _project();
  for (const p of versions) sec.appendChild(_version(f, p, p.id === now || (!v.generic && versions.length === 1)));
  if (tailor) sec.appendChild(tailor);
  host.appendChild(sec);
}

function _chips() {
  return [{ key: ALL, label: 'All' }, ..._projects.map(p => ({ key: p.id, label: p.name || p.id, pick: true }))];
}

function _build(panel) {
  const host = el('div', 'lib-page-host');
  panel.replaceChildren(host);
  _host = host;
  _kit = createListKit(host, {
    key: 'formats',
    noun: ['format', 'formats'],
    title: 'Formats',
    icon: 'documents',
    layout: 'split',
    rows: 'list',
    id: f => f.name,
    load: async ({ filter }) => (await apiJson('/api/vault/formats?' + new URLSearchParams(filter && filter !== ALL ? { project: filter } : {}))).formats || [],
    search: { placeholder: 'Search formats', label: 'Search formats', text: f => `${f.name} ${f.summary}` },
    chips: _chips(),
    filter: ALL,
    pick: { label: 'Every project', title: "Show one project's own versions", icon: 'briefcase', search: 'Find a project' },
    actions: [{ key: 'new', label: 'New format', icon: 'plus', primary: true, title: 'A new writing guide', run: () => _new() }],
    select: { actions: [{ key: 'trash', label: 'Move to Trash', icon: 'trash-2', danger: true,
      run: ids => _trash(_kit.items().filter(f => ids.includes(f.name)).map(_pathOf)) }] },
    row: _row,
    menu: _menu,
    detail: {
      head: _head,
      defaultTab: 'guide',
      tabs: [{ key: 'guide', label: 'Guide', errorText: 'The format could not be loaded.',
        load: f => apiJson('/api/vault/formats/view?' + new URLSearchParams({ name: f.name, project: _project() })),
        render: _guide }],
    },
    empty: { text: 'No formats yet. A format is a writing guide for one kind of document: structure, tone, wording.',
      action: { label: 'New format', run: () => _new() } },
    errorText: 'Formats could not be loaded.',
    liveAreas: ['wiki'],
    classes: { root: 'fmt-kit' },
    listLabel: 'Formats',
  });
  _kit.slot.innerHTML = '<p class="memory-desc doclib-desc">Writing guides Outis reads before it writes that kind of document. '
    + 'Pick one in a chat with /attach, on an automation or a skill, or let Outis look it up.</p>';
}

/** Library > Formats shown. */
export async function mountFormats(panel) {
  if (!panel) return;
  const want = _want;
  _want = null;
  if (!_host?.isConnected) {
    try { _kit?.destroy(); } catch (_) { /* gone */ }
    _build(panel);
  } else if (!_host.classList.contains('vault-editing')) _refresh();
  const kit = _kit;
  kit.layoutBar();
  try { _projects = (await apiJson('/api/projects')).projects || []; } catch (_) { _projects = []; }
  if (kit !== _kit || !_host.isConnected) return;
  kit.setChips(_chips());
  if (!want) return;
  await unmountFormats();
  kit.setFilter(want.project || ALL);
  await kit.reload();
  if (want.name) await kit.open(want.name);
}

/** Tab left / Library closed: an open guide saves. */
export async function unmountFormats() {
  const cur = vaultEditor.currentEditor();
  if (cur?.el && _host?.contains(cur.el)) await cur.close({ quiet: true });
}

/** Next mount shows this guide and / or project. */
export function showFormat({ name = '', project = '' } = {}) { _want = { name, project }; }

export default { mountFormats, unmountFormats, showFormat };
