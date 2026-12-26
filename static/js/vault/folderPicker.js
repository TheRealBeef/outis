import { styledDialog } from '../ui/widgets/ui.js?v=20261027b9';
import { errorHtml, friendlyError } from '../ui/widgets/panelStates.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { clamp } from '../ui/widgets/placement.js';

export const FOLDER_ICON = icon('folder', { size: 13 });
const ROOT_ICON = icon('house', { size: 13 });
const CHEVRON = icon('chevron-right', { size: 10 });
export const NEW_FOLDER_ICON = icon('folder-plus', { size: 13 });
export const ROOT_LABEL = 'Wiki root';

const _lc = (s) => String(s || '').toLowerCase();
const _top = (p) => String(p || '').split('/')[0];
export const parentOf = (p) => (String(p).includes('/') ? String(p).slice(0, String(p).lastIndexOf('/')) : '');
const _within = (p, base) => _lc(p) === _lc(base) || _lc(p).startsWith(_lc(base) + '/');

/**
 * Why `target` ('' = wiki root) can't take the move, or null.
 * ctx: {mode: 'page'|'folder', source (page or folder path), rules (tree folder_rules), folders (paths)}.
 * Returns {code: here|self|manual|internal|taken, text}.
 */
export function moveRefusal(target, { mode = 'page', source = '', rules = {}, folders = [] } = {}) {
  const t = String(target || '');
  const top = _lc(_top(t));
  const inList = (list) => (list || []).some(n => _lc(n) === top);
  const open = (rules.shipped_open || []).some(o => _within(t, o));
  if (mode === 'folder') {
    const name = String(source).split('/').pop();
    if (_within(t, source)) return { code: 'self', text: "A folder can't move into itself" };
    if (_lc(t) === _lc(parentOf(source))) return { code: 'here', text: 'Already in this folder' };
    if (t && inList(rules.shipped)) return { code: 'manual', text: 'The Manual is read-only; it stays where it ships' };
    if (t && inList(rules.internal)) return { code: 'internal', text: `${_top(t)}/ is an internal folder; the app keeps its contents` };
    const dest = _lc([t, name].filter(Boolean).join('/'));
    if (folders.some(f => _lc(f) === dest)) return { code: 'taken', text: `A folder ${name}/ is there already` };
    return null;
  }
  if (source && _lc(t) === _lc(parentOf(source))) return { code: 'here', text: 'Already in this folder' };
  if (!t || open) return null;
  if (inList(rules.shipped)) return { code: 'manual', text: 'The Manual is read-only; it stays where it ships' };
  if (inList(rules.no_pages || rules.internal)) return { code: 'internal', text: `${_top(t)}/ is an internal folder; the app files its pages` };
  return null;
}

/** Folder paths of a /api/vault/tree item list, parents filled in. */
export function treeFolders(items) {
  const out = new Set();
  for (const it of items || []) {
    if (it.type !== 'folder') continue;
    const parts = String(it.path).split('/');
    for (let i = 1; i <= parts.length; i++) out.add(parts.slice(0, i).join('/'));
  }
  return [...out].sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' }));
}

/**
 * Wiki folder picker. Resolves the chosen folder ('' = wiki root) or null on cancel.
 * opts: title, mode ('page'|'folder'), source, okText, hidden (top folders left out), noRoot (root refused),
 *       tree ({items, folder_rules}; fetched when absent), current (first highlighted; default the source's folder).
 */
export async function pickWikiFolder(opts = {}) {
  const { mode = 'page', source = '', okText = 'Move here' } = opts;
  const hidden = (opts.hidden || []).map(_lc);
  const title = opts.title || (mode === 'folder' ? `Move folder ${source.split('/').pop()}` : 'Move to folder');
  const current = opts.current ?? (source ? parentOf(source) : '');
  let rules = {};
  let folders = [];
  const expanded = new Set();
  let sel = current;
  let adding = null;
  let filter = '';

  const dlg = styledDialog({
    title, closeButton: true, portal: true, titleTag: 'strong', ariaLabel: title,
    className: 'wiki-folder-picker',
    classes: {
      overlay: 'wiki-dialog-overlay wiki-folder-pick-overlay', box: 'wiki-dialog', head: 'wiki-dialog-head',
      title: 'wiki-dialog-title', close: 'wiki-dialog-close doc-action-icon-btn',
      body: 'wiki-dialog-body', foot: 'wiki-dialog-foot',
    },
    onKey: (e) => {
      if (e.key === 'Escape' && adding !== null) { e.preventDefault(); adding = null; draw(); focusSel(); }
    },
  });
  dlg.body.innerHTML = `
    <input type="search" class="wiki-dialog-input wiki-folder-pick-filter" placeholder="Filter folders" aria-label="Filter folders" spellcheck="false" autocomplete="off">
    <ul class="vault-tree wiki-folder-pick-tree" role="tree" aria-label="Folders"></ul>`;
  dlg.foot.innerHTML = `
    <span class="wiki-dialog-hint wiki-folder-pick-hint" aria-live="polite"></span>
    <button type="button" class="confirm-btn confirm-btn-secondary wiki-folder-pick-new" title="New folder inside the highlighted one">${NEW_FOLDER_ICON}<span>New folder here</span></button>
    <button type="button" class="confirm-btn confirm-btn-primary wiki-folder-pick-ok">${_esc(okText)}</button>`;
  const input = dlg.body.querySelector('.wiki-folder-pick-filter');
  const list = dlg.body.querySelector('.wiki-folder-pick-tree');
  const hint = dlg.foot.querySelector('.wiki-folder-pick-hint');
  const okBtn = dlg.foot.querySelector('.wiki-folder-pick-ok');
  const newBtn = dlg.foot.querySelector('.wiki-folder-pick-new');

  const visibleFolders = () => folders.filter(f => !hidden.includes(_lc(_top(f))));
  const refusal = (t) => (opts.noRoot && !t ? { code: 'root', text: 'Pick a folder' }
    : moveRefusal(t, { mode, source, rules, folders }));
  // New folder here: under an allowed or current folder (not inside a refused one)
  const canAddUnder = (t) => { const r = refusal(t); return !r || r.code === 'here' || r.code === 'root'; };
  const kids = (all, dir) => all.filter(f => parentOf(f) === dir);

  const rowHtml = (f, depth, hasKids, isOpen) => {
    const r = refusal(f);
    const name = f ? f.split('/').pop() : ROOT_LABEL;
    const here = !!source && _lc(f) === _lc(current);
    return `<li class="vault-tree-row vault-tree-folder wiki-folder-pick-row${isOpen ? ' open' : ''}${f ? '' : ' wiki-folder-pick-root'}" role="treeitem" tabindex="-1"
      data-folder="${_esc(f)}" style="--depth:${depth}" aria-level="${depth + 1}" aria-selected="${_lc(f) === _lc(sel)}"
      ${hasKids ? `aria-expanded="${isOpen}"` : ''}${r ? ` aria-disabled="true" title="${_esc(r.text)}"` : ` title="${_esc(f || ROOT_LABEL)}"`}>
      <span class="vault-tree-chev">${hasKids ? CHEVRON : ''}</span>${f ? FOLDER_ICON : ROOT_ICON}<span class="vault-tree-name">${_esc(name)}</span>${here ? '<span class="vault-tree-type">current</span>' : ''}</li>`;
  };
  const addHtml = (depth) => `<li class="wiki-folder-pick-add" style="--depth:${depth}" role="none">
      ${FOLDER_ICON}<input type="text" class="wiki-dialog-input" maxlength="120" placeholder="New folder name, Enter to make it" aria-label="New folder name"></li>`;

  function draw() {
    const all = visibleFolders();
    const q = _lc(filter.trim());
    const shown = q ? new Set(all.filter(f => _lc(f).includes(q)).flatMap(f => {
      const parts = f.split('/');
      return parts.map((_, i) => parts.slice(0, i + 1).join('/'));
    })) : null;
    const rows = [];
    if (!q || _lc(ROOT_LABEL).includes(q)) rows.push(rowHtml('', 0, false, true));
    if (adding === '') rows.push(addHtml(1));
    const level = (dir, depth) => {
      for (const f of kids(all, dir)) {
        if (shown && !shown.has(f)) continue;
        const has = kids(all, f).some(k => !shown || shown.has(k)) || adding === f;
        const isOpen = !!shown || expanded.has(f) || adding === f;
        rows.push(rowHtml(f, depth, has, isOpen));
        if (adding === f) rows.push(addHtml(depth + 1));
        if (isOpen) level(f, depth + 1);
      }
    };
    level('', 1);
    list.innerHTML = rows.join('') || '<li class="lib-empty-row wiki-dialog-hint">No folders match.</li>';
    syncSel();
    const add = list.querySelector('.wiki-folder-pick-add input');
    if (add) requestAnimationFrame(() => add.focus());
  }
  const rowsNow = () => [...list.querySelectorAll('.wiki-folder-pick-row')];
  const rowOf = (f) => list.querySelector(`.wiki-folder-pick-row[data-folder="${CSS.escape(f)}"]`);
  function focusSel() { const row = rowOf(sel); if (row) { row.focus({ preventScroll: true }); row.scrollIntoView({ block: 'nearest' }); } }
  function syncSel() {
    list.querySelectorAll('.wiki-folder-pick-row').forEach(r => r.setAttribute('aria-selected', String(_lc(r.dataset.folder) === _lc(sel))));
    const r = refusal(sel);
    okBtn.disabled = !!r || !list.querySelector(`[data-folder="${CSS.escape(sel)}"]`);
    newBtn.disabled = !canAddUnder(sel) || adding !== null;
    hint.textContent = r ? r.text : `Into ${sel ? sel + '/' : 'the ' + ROOT_LABEL.toLowerCase()}`;
  }
  const select = (f, focus = true, redraw = false) => { sel = f; if (redraw) draw(); else syncSel(); if (focus) focusSel(); };
  const choose = (f) => { if (!refusal(f)) dlg.close(f); };
  const toggle = (f) => { if (expanded.has(f)) expanded.delete(f); else expanded.add(f); };

  list.addEventListener('click', (e) => {
    const row = e.target.closest('.wiki-folder-pick-row');
    if (!row) return;
    const f = row.dataset.folder;
    if (e.detail >= 2) { choose(f); return; }
    const kids = row.hasAttribute('aria-expanded') && !filter;
    if (kids && (_lc(f) === _lc(sel) || e.target.closest('.vault-tree-chev'))) toggle(f);
    else if (kids && !expanded.has(f)) expanded.add(f);
    select(f, true, kids);
  });
  list.addEventListener('keydown', async (e) => {
    const add = e.target.closest('.wiki-folder-pick-add input');
    if (add) {
      if (e.key === 'Enter') { e.preventDefault(); await create(add.value); }
      return;
    }
    const rows = rowsNow();
    const i = rows.findIndex(r => _lc(r.dataset.folder) === _lc(sel));
    const f = sel;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const n = rows[clamp(i + (e.key === 'ArrowDown' ? 1 : -1), 0, rows.length - 1)];
      if (n) select(n.dataset.folder);
    } else if (e.key === 'Home' || e.key === 'End') {
      e.preventDefault();
      const n = e.key === 'Home' ? rows[0] : rows[rows.length - 1];
      if (n) select(n.dataset.folder);
    } else if (e.key === 'ArrowRight') {
      e.preventDefault();
      const row = rows[i];
      if (row?.getAttribute('aria-expanded') === 'false') { expanded.add(f); select(f, true, true); } else if (rows[i + 1] && parentOf(rows[i + 1].dataset.folder) === f && f) select(rows[i + 1].dataset.folder);
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      if (expanded.has(f) && !filter) { expanded.delete(f); select(f, true, true); } else if (f) select(parentOf(f));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      choose(f);
    }
  });
  input.addEventListener('input', () => { filter = input.value; adding = null; draw(); });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      const rows = rowsNow();
      const first = rows.find(r => r.getAttribute('aria-disabled') !== 'true') || rows[0];
      if (first) select(first.dataset.folder);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const rows = rowsNow();
      if (!rowOf(sel)) { const first = rows.find(r => r.getAttribute('aria-disabled') !== 'true'); if (first) sel = first.dataset.folder; }
      choose(sel);
    }
  });
  okBtn.addEventListener('click', () => choose(sel));
  newBtn.addEventListener('click', () => {
    if (!canAddUnder(sel)) return;
    if (filter) { filter = ''; input.value = ''; }
    adding = sel;
    if (sel) expanded.add(sel);
    draw();
  });

  async function create(raw) {
    const name = String(raw || '').trim().replace(/^\/+|\/+$/g, '');
    if (!name) { adding = null; draw(); focusSel(); return; }
    const path = [adding, name].filter(Boolean).join('/');
    try {
      const out = await apiJson('/api/vault/folder', { method: 'POST', body: { path } });
      const made = out?.path || path;
      treeFolders([{ type: 'folder', path: made }]).forEach(f => { if (!folders.includes(f)) folders.push(f); });
      folders.sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' }));
      parentOf(made).split('/').reduce((acc, p) => { const x = [acc, p].filter(Boolean).join('/'); if (x) expanded.add(x); return x; }, '');
      adding = null;
      select(made, true, true);
      try { window.dispatchEvent(new CustomEvent('outis:wiki-folder-made', { detail: { path: made } })); } catch (_) { /* no listeners */ }
    } catch (err) {
      hint.textContent = friendlyError(err, "Couldn't make the folder.");
    }
  }

  list.innerHTML = '<li class="lib-empty-row wiki-dialog-hint">Loading folders…</li>';
  try {
    const tree = opts.tree || await apiJson('/api/vault/tree');
    rules = tree.folder_rules || {};
    folders = treeFolders(tree.items);
  } catch (err) {
    list.innerHTML = `<li class="lib-empty-row">${errorHtml({ text: friendlyError(err, "Couldn't load the folders."), compact: true })}</li>`;
    return dlg.done;
  }
  for (const p of [current, mode === 'folder' ? source : '']) {
    String(p || '').split('/').reduce((acc, x) => { const y = [acc, x].filter(Boolean).join('/'); if (y && _lc(y) !== _lc(p)) expanded.add(y); return y; }, '');
  }
  if (!folders.includes(sel)) sel = '';
  draw();
  requestAnimationFrame(() => { if (window.matchMedia?.('(pointer: coarse)').matches) focusSel(); else input.focus(); });
  return dlg.done;
}
