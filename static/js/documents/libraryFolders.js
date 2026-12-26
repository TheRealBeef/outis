import * as api from '../research/projectApi.js?v=20261027b9';
import { openDialog, promptText } from '../research/projectForm.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';
import { lazyOpen } from '../ui/boot/lazyOpen.js';

const esc = api.escapeHtml;
const FOLDER_ICON = icon('folder', { size: 12 });
const PLUS_ICON = icon('plus', { size: 11 });
const SEP = icon('chevron-right', { size: 9 });
const MAX_DEPTH = 8;
const NAME_MAX = 120;

let _folders = [];
let _available = null;
let _current = null;
let _root = null;
let _onChange = null;

export function currentFolderId() { return _available ? _current : null; }
export function isAvailable() { return !!_available; }

const REFERENCE_FOLDER = 'Reference';
function _isReferenceFolder(id) {
  const f = _byId(id);
  return !!f && !f.parent_id && String(f.name || '').toLowerCase() === REFERENCE_FOLDER.toLowerCase();
}
if (typeof document !== 'undefined') document.addEventListener('reference:changed', () => { refresh().then(() => _onChange?.()); });

function _byId(id) { return _folders.find(f => f.id === id) || null; }
function _children(parentId) {
  return _folders.filter(f => (f.parent_id || null) === (parentId || null) && !f.archived)
    .sort((a, b) => (b.pinned - a.pinned) || (a.sort_order - b.sort_order) || a.name.localeCompare(b.name));
}
function _path(id) {
  const out = [];
  let f = _byId(id);
  let guard = 0;
  while (f && guard++ < MAX_DEPTH + 2) { out.unshift(f); f = _byId(f.parent_id); }
  return out;
}

export async function refresh() {
  try {
    const data = await api.listFolders('library');
    _folders = (data.folders || []).filter(f => (f.area || 'library') === 'library');
    _available = true;
  } catch (e) {
    _folders = [];
    _available = api.isMissingRoute(e) ? false : _available;
  }
  if (_current && !_byId(_current)) _current = null;
  _render();
  return _available;
}

/** Mount the strip into `container`; `onChange()` reloads the document grid. */
export function mount(container, { onChange } = {}) {
  _root = container;
  _onChange = onChange || null;
  if (_root) _root.hidden = true;
  return refresh();
}

/** Back / Forward to a folder (libraryView.js); false = already there or gone. */
export function goFolder(id) {
  const next = id && _byId(id) ? id : null;
  if (next === _current || (id && !next)) return false;
  _go(next);
  return true;
}

function _go(id) {
  _current = id || null;
  _render();
  _onChange?.();
}

function _render() {
  if (!_root) return;
  if (!_available) { _root.hidden = true; _root.replaceChildren(); return; }
  _root.hidden = false;
  const path = _path(_current);
  const kids = _children(_current);
  _root.innerHTML = `
    <nav class="libfolders-crumbs" aria-label="Folder path">
      <button type="button" class="libfolders-crumb${_current ? '' : ' current'}" data-folder="">${FOLDER_ICON}<span>All documents</span></button>
      ${path.map((f, i) => `${SEP}<button type="button" class="libfolders-crumb${i === path.length - 1 ? ' current' : ''}" data-folder="${esc(f.id)}" ${i === path.length - 1 ? 'aria-current="true"' : ''} title="${esc(f.name)}"><span class="libfolders-name">${esc(f.name)}</span></button>`).join('')}
      <span class="libfolders-actions">
        ${_current ? `<button type="button" class="memory-toolbar-btn" data-lf="rename" title="Rename this folder">Rename</button>
        <button type="button" class="memory-toolbar-btn danger" data-lf="delete" title="Remove this folder; its documents move to Trash">Remove folder</button>` : ''}
        ${!_current || _isReferenceFolder(_current) ? `<button type="button" class="memory-toolbar-btn" data-lf="reference" title="Add a PDF to keep as reference: kept unchanged in the ${esc(REFERENCE_FOLDER)} folder, with a wiki card mapping its pages">${PLUS_ICON}<span>Add reference</span></button>` : ''}
        ${path.length < MAX_DEPTH ? `<button type="button" class="memory-toolbar-btn" data-lf="new" title="New folder here">${PLUS_ICON}<span>Folder</span></button>` : ''}
      </span>
    </nav>
    ${kids.length ? `<div class="libfolders-kids" role="list">${kids.map(f => `
      <button type="button" class="skills-summary-chip libfolders-chip" role="listitem" data-folder="${esc(f.id)}" title="Open ${esc(f.name)}">${FOLDER_ICON}<span class="libfolders-name">${esc(f.name)}</span>${f.doc_count ? ` <span class="memory-count">${f.doc_count}</span>` : ''}</button>`).join('')}</div>` : ''}`;
  _root.querySelectorAll('[data-folder]').forEach(b => b.addEventListener('click', () => _go(b.dataset.folder)));
  _root.querySelector('[data-lf="new"]')?.addEventListener('click', _newFolder);
  _root.querySelector('[data-lf="reference"]')?.addEventListener('click', () => {
    lazyOpen(() => import('./referenceDialog.js'), m => m.addReferenceFile(), 'the reference picker');
  });
  _root.querySelector('[data-lf="rename"]')?.addEventListener('click', _renameFolder);
  _root.querySelector('[data-lf="delete"]')?.addEventListener('click', _deleteFolder);
}


async function _newFolder() {
  const name = await promptText('New folder', 'Folder name', '', { maxLength: NAME_MAX, confirmText: 'Create' });
  if (!name) return;
  try {
    const f = await api.createFolder({ name, parent_id: _current, area: 'library' });
    await refresh();
    if (f?.id) _go(f.id);
  } catch (e) { window.uiModule?.showToast?.(`Folder not created: ${e.message}`); }
}

async function _renameFolder() {
  const f = _byId(_current);
  if (!f) return;
  const name = await promptText('Rename folder', 'Folder name', f.name, { maxLength: NAME_MAX, confirmText: 'Rename' });
  if (!name || name === f.name) return;
  try {
    await api.patchFolder(f.id, { name });
    await refresh();
  } catch (e) { window.uiModule?.showToast?.(`Not renamed: ${e.message}`); }
}

async function _deleteFolder() {
  const f = _byId(_current);
  if (!f) return;
  const msg = `Remove the folder "${f.name}" and its subfolders? Documents in it move to Trash.`;
  const ok = await window.styledConfirm(msg, { confirmText: 'Remove folder', danger: true });
  if (!ok) return;
  try {
    const r = await api.deleteFolder(f.id);
    _current = f.parent_id || null;
    await refresh();
    _onChange?.();
    if (r?.trashed_docs) window.uiModule?.showToast?.(`${r.trashed_docs} document${r.trashed_docs === 1 ? '' : 's'} moved to the Trash.`);
  } catch (e) { window.uiModule?.showToast?.(`Not deleted: ${e.message}`); }
}

/** Folder-tree picker. Resolves to a folder id, '' for "no folder", or null (cancel). */
export async function pickFolder({ title = 'Move to folder', exclude = null } = {}) {
  if (_available === null) await refresh();
  if (!_available) { window.uiModule?.showToast?.('Folders are not available on this server yet.'); return null; }
  let chosen = _current || '';
  return openDialog({
    title, okText: 'Move here',
    build: (body) => {
      const branch = (parentId, depth) => _children(parentId).filter(f => f.id !== exclude).map(f => `
        <li role="treeitem" aria-expanded="true">
          <label class="libfolders-node" style="--depth:${depth}"><input type="radio" name="lf-pick" value="${esc(f.id)}"${chosen === f.id ? ' checked' : ''}>${FOLDER_ICON}<span>${esc(f.name)}</span></label>
          ${_children(f.id).length ? `<ul role="group">${branch(f.id, depth + 1)}</ul>` : ''}
        </li>`).join('');
      const wrap = document.createElement('div');
      const draw = () => {
        wrap.innerHTML = `
          <ul class="libfolders-tree" role="tree" aria-label="Folders">
            <li role="treeitem"><label class="libfolders-node" style="--depth:0"><input type="radio" name="lf-pick" value=""${chosen ? '' : ' checked'}>${FOLDER_ICON}<span>No folder (Library root)</span></label></li>
            ${branch(null, 1)}
          </ul>`;
      };
      draw();
      const add = document.createElement('button');
      add.type = 'button';
      add.className = 'memory-toolbar-btn';
      add.innerHTML = `${PLUS_ICON}<span>New folder</span>`;
      add.addEventListener('click', async () => {
        const parent = wrap.querySelector('input[name="lf-pick"]:checked')?.value || null;
        const name = await promptText('New folder', 'Folder name', '', { maxLength: NAME_MAX, confirmText: 'Create' });
        if (!name) return;
        try {
          const f = await api.createFolder({ name, parent_id: parent, area: 'library' });
          await refresh();
          chosen = f?.id || chosen;
          draw();
        } catch (e) { window.uiModule?.showToast?.(`Folder not created: ${e.message}`); }
      });
      body.append(wrap, add);
    },
    onOk: (body) => {
      const v = body.querySelector('input[name="lf-pick"]:checked');
      return v ? v.value : '';
    },
  });
}

/** Move `docIds` into a folder chosen in the picker. Resolves true when moved. */
export async function moveDocsFlow(docIds) {
  if (!docIds || !docIds.length) return false;
  const target = await pickFolder();
  if (target === null) return false;
  try {
    await api.moveDocs(docIds, target || null);
    await refresh();
    window.uiModule?.showToast?.(`Moved ${docIds.length} document${docIds.length === 1 ? '' : 's'}.`);
    return true;
  } catch (e) {
    window.uiModule?.showToast?.(`Not moved: ${e.message}`);
    return false;
  }
}
