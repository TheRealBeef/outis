import { apiJson } from '../ui/boot/http.js';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { emptyHtml, errorHtml, loadingHtml, friendlyError } from '../ui/widgets/panelStates.js';
import { openContextMenu, registerContextMenu } from '../ui/widgets/contextMenu.js';
import uiModule, { styledDialog, styledPrompt } from '../ui/widgets/ui.js?v=20261027b9';
import { openWindow } from '../ui/window/registry.js';
import { debounce } from '../ui/widgets/timing.js';
import Storage from '../ui/boot/storage.js';
import { currentTheme, schemeOf } from '../ui/theme/mode.js';

const API = '/api/studio/library';
const KIND_ICON = {
  rig: 'bone', motion: 'activity', expression: 'smile', face: 'smile', look: 'palette', template: 'layout-template',
  card: 'layout-grid', effect: 'sparkles', storyboard: 'layout-template', video: 'clapperboard', sfx: 'music',
};
const VAULT_EDIT = new Set(['rig', 'motion', 'expression', 'face', 'card', 'effect']);
const NO_DUPLICATE = new Set(['sfx']);
const PREFS = 'studio-library-prefs';
const STYLES = [['rounded', 'Rounded'], ['simple', 'Simple'], ['professional', 'Professional']];
const REDUCED = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;

const S = {
  host: null, ctx: {}, data: null, trash: false, seq: 0, audio: null, unreg: null, seen: null,
  q: '', kind: '', folder: null, tag: '', collection: '', builtins: true, style: '', bones: false,
};

function _prefs() {
  const p = Storage.getJSON(PREFS, null) || {};
  S.kind = typeof p.kind === 'string' ? p.kind : '';
  S.builtins = p.builtins !== false;
  S.style = STYLES.some(([k]) => k === p.style) ? p.style : '';
  S.bones = p.bones === true;
}
function _savePrefs() { Storage.setJSON(PREFS, { kind: S.kind, builtins: S.builtins, style: S.style, bones: S.bones }); }

function _error(e, fallback) { uiModule.showError(friendlyError(e, fallback)); }

function _kindLabel(kind) {
  return (S.data?.kinds || []).find(k => k.kind === kind)?.label || kind;
}
function _kindOne(kind) { return _kindLabel(kind).replace(/s$/, ''); }

/** Mount (or refresh) the library in `host`. ctx: {openLook(name), openTemplate(name), openCreate(template, fields)}. */
export function mountAnimLibrary(host, ctx = {}) {
  S.ctx = ctx || {};
  if (S.host !== host || !host.querySelector('.studio-lib')) {
    _prefs();
    S.host = host;
    host.innerHTML = _shellHtml();
    _wire(host);
  }
  return reload();
}

function _shellHtml() {
  return `
    <div class="studio-lib" data-trash="0">
      <aside class="studio-lib-side" aria-label="Folders and collections">
        <div class="studio-lib-side-head"><span>Folders</span>
          <button type="button" class="studio-lib-icon-btn" data-act="new-folder" title="New folder" aria-label="New folder">${icon('folder-plus', { size: 13 })}</button></div>
        <div class="studio-lib-tree" data-role="folders"></div>
        <div class="studio-lib-side-head"><span>Collections</span>
          <button type="button" class="studio-lib-icon-btn" data-act="new-collection" title="New collection" aria-label="New collection">${icon('plus', { size: 13 })}</button></div>
        <div class="studio-lib-tree" data-role="collections"></div>
        <div class="studio-lib-side-head"><span>Tags</span></div>
        <div class="studio-lib-tags" data-role="tags"></div>
      </aside>
      <section class="studio-lib-main">
        <div class="gallery-toolbar studio-lib-toolbar">
          <div class="gallery-search-wrap">
            <input type="search" class="gallery-search" data-role="search" placeholder="Search rigs, motions, storyboards…" aria-label="Search the animation library" autocomplete="off" />
          </div>
          <select class="gallery-sort" data-role="kind" aria-label="Kind"></select>
          <select class="gallery-sort studio-lib-phone-only" data-role="place" aria-label="Folder or collection"></select>
          <select class="gallery-sort" data-role="style" aria-label="Art style" title="Library assets in one art style; motion clips and faces play in it">
            <option value="">All styles</option>${STYLES.map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select>
          <label class="studio-lib-check" title="Show the built-in rigs, motions and sounds"><input type="checkbox" data-role="builtins"> Built-in</label>
          <button type="button" class="gallery-select-btn gallery-toolbar-action" data-act="packs" title="Turn built-in packs or items on or off">${icon('box', { size: 12 })}<span>Packs</span></button>
          <button type="button" class="gallery-select-btn gallery-toolbar-action" data-act="bones" aria-pressed="false" title="Show rigs as their bones and joints">${icon('bone', { size: 12 })}<span>Bones</span></button>
          <button type="button" class="gallery-select-btn gallery-toolbar-action" data-act="trash" aria-pressed="false" title="Deleted items (restore)">${icon('trash-2', { size: 12 })}<span>Trash</span></button>
        </div>
        <div class="studio-lib-crumb" data-role="crumb" aria-live="polite"></div>
        <div class="studio-lib-grid" data-role="grid" role="list"></div>
      </section>
    </div>`;
}

function _wire(host) {
  const root = host.querySelector('.studio-lib');
  const search = root.querySelector('[data-role="search"]');
  search.addEventListener('input', debounce(() => { S.q = search.value.trim(); _paint(); }, 200));
  root.querySelector('[data-role="kind"]').addEventListener('change', (e) => { S.kind = e.target.value; _savePrefs(); reload(); });
  const bi = root.querySelector('[data-role="builtins"]');
  bi.checked = S.builtins;
  bi.addEventListener('change', () => { S.builtins = bi.checked; _savePrefs(); reload(); });
  root.querySelector('[data-role="place"]').addEventListener('change', (e) => _pickPlace(e.target.value));
  const style = root.querySelector('[data-role="style"]');
  style.value = S.style;
  style.addEventListener('change', () => { S.style = style.value; _savePrefs(); _paint(); });
  REDUCED?.addEventListener?.('change', () => _paint());
  // previews: a failed one shows the kind icon; a loaded one is marked (error / load do not bubble: capture)
  root.addEventListener('error', (e) => { if (e.target.matches?.('.studio-lib-thumb-img')) _previewFailed(e.target); }, true);
  const ready = (e) => { if (e.target.matches?.('.studio-lib-thumb-img')) e.target.classList.add('studio-lib-thumb-ready'); };
  root.addEventListener('load', ready, true);
  root.addEventListener('loadeddata', ready, true);
  root.addEventListener('click', (e) => {
    const act = e.target.closest('[data-act]');
    if (act && root.contains(act)) {
      e.stopPropagation();
      _act(act.dataset.act, act);
      return;
    }
    const place = e.target.closest('[data-place]');
    if (place) { _pickPlace(place.dataset.place); return; }
    const card = e.target.closest('.studio-lib-card');
    if (card && !e.target.closest('button')) _openItem(_row(card.dataset.ref));
  });
  root.addEventListener('keydown', (e) => {
    const card = e.target.closest?.('.studio-lib-card');
    if (card && (e.key === 'Enter' || e.key === ' ') && e.target === card) { e.preventDefault(); _openItem(_row(card.dataset.ref)); }
  });
  root.addEventListener('dragstart', (e) => {
    const card = e.target.closest('.studio-lib-card');
    if (!card) return;
    e.dataTransfer.setData('text/x-studio-ref', card.dataset.ref);
    e.dataTransfer.effectAllowed = 'move';
  });
  root.addEventListener('dragover', (e) => {
    const t = e.target.closest('[data-place]');
    if (!t || !e.dataTransfer.types.includes('text/x-studio-ref')) return;
    e.preventDefault();
    t.classList.add('studio-lib-drop');
  });
  root.addEventListener('dragleave', (e) => e.target.closest?.('[data-place]')?.classList.remove('studio-lib-drop'));
  root.addEventListener('drop', (e) => {
    const t = e.target.closest('[data-place]');
    const ref = e.dataTransfer.getData('text/x-studio-ref');
    if (!t || !ref) return;
    e.preventDefault();
    t.classList.remove('studio-lib-drop');
    const [how, val] = _splitPlace(t.dataset.place);
    if (how === 'folder' || how === 'top') _organise([ref], { folder: how === 'top' ? '' : val }, `Moved to ${val || 'the top level'}`);
    else if (how === 'collection') _organise([ref], { collection: val }, `Added to ${val}`);
  });
  S.unreg?.();
  S.unreg = registerContextMenu('.studio-lib-card', (card) => _menuItems(_row(card.dataset.ref)));
}

function _splitPlace(p) {
  const i = String(p || '').indexOf(':');
  return i < 0 ? [p, ''] : [p.slice(0, i), p.slice(i + 1)];
}

function _pickPlace(p) {
  const [how, val] = _splitPlace(p);
  S.folder = how === 'folder' ? val : how === 'top' ? '' : null;
  S.collection = how === 'collection' ? val : '';
  S.tag = how === 'tag' ? val : '';
  if (S.trash) { S.trash = false; reload(); return; }
  _paint();
}

export async function reload() {
  if (!S.host) return;
  const grid = S.host.querySelector('[data-role="grid"]');
  const seq = ++S.seq;
  if (grid && !S.data) grid.innerHTML = loadingHtml('Loading the library…');
  try {
    const out = S.trash
      ? { ...(S.data || {}), trashItems: (await apiJson(`${API}/trash`)).items || [] }
      : await apiJson(API, { query: { kind: S.kind, builtins: S.builtins ? 'true' : 'false' } });
    if (seq !== S.seq) return;
    S.data = S.trash ? { ...S.data, trashItems: out.trashItems } : out;
    _paint();
  } catch (e) {
    if (seq !== S.seq || !grid) return;
    grid.innerHTML = errorHtml({ text: friendlyError(e, 'The library could not be loaded.'), action: { label: 'Retry', onClick: reload } });
    grid.querySelector('.panel-error button')?.addEventListener('click', reload);
  }
}

function _row(ref) {
  return (S.data?.items || []).find(r => r.ref === ref) || (S.data?.trashItems || []).find(r => r.ref === ref) || null;
}

function _visible() {
  let rows = S.data?.items || [];
  if (S.folder !== null) rows = rows.filter(r => (S.folder ? r.folder === S.folder || r.folder.startsWith(S.folder + '/') : !r.folder));
  if (S.collection) rows = rows.filter(r => r.collections.some(c => c.toLowerCase() === S.collection.toLowerCase()));
  if (S.tag) rows = rows.filter(r => r.tags.some(t => t.toLowerCase() === S.tag.toLowerCase()));
  if (S.style) rows = rows.filter(r => !r.style || r.style === S.style);
  if (S.q) {
    const words = S.q.toLowerCase().split(/\s+/).filter(Boolean);
    rows = rows.filter(r => {
      const hay = [r.name, r.label, r.description, r.where, r.folder, ...r.tags, ...r.collections, _kindLabel(r.kind)].join(' ').toLowerCase();
      return words.every(w => hay.includes(w));
    });
  }
  return rows;
}

function _paint() {
  const root = S.host?.querySelector('.studio-lib');
  if (!root || !S.data) return;
  root.dataset.trash = S.trash ? '1' : '0';
  const bonesBtn = root.querySelector('[data-act="bones"]');
  bonesBtn.classList.toggle('active', S.bones);
  bonesBtn.setAttribute('aria-pressed', String(S.bones));
  const trashBtn = root.querySelector('[data-act="trash"]');
  trashBtn.classList.toggle('active', S.trash);
  trashBtn.setAttribute('aria-pressed', String(S.trash));
  const kindSel = root.querySelector('[data-role="kind"]');
  const counts = S.data.counts || {};
  kindSel.innerHTML = `<option value="">All kinds</option>` + (S.data.kinds || [])
    .map(k => `<option value="${esc(k.kind)}"${S.kind === k.kind ? ' selected' : ''}>${esc(k.label)}${S.kind ? '' : ` (${counts[k.kind] || 0})`}</option>`).join('');
  _paintSide(root);
  const grid = root.querySelector('[data-role="grid"]');
  const crumb = root.querySelector('[data-role="crumb"]');
  if (S.trash) {
    const rows = (S.data.trashItems || []).filter(r => !S.kind || r.kind === S.kind);
    crumb.textContent = `Trash: ${rows.length} item${rows.length === 1 ? '' : 's'}`;
    grid.innerHTML = rows.length ? rows.map(_trashCardHtml).join('')
      : emptyHtml({ icon: 'trash-2', text: 'Nothing of the animation library is in the Trash.', compact: true });
    return;
  }
  const rows = _visible();
  const where = S.folder === null ? (S.collection ? `Collection ${S.collection}` : S.tag ? `Tag ${S.tag}` : 'Everything')
    : S.folder ? `Folder ${S.folder}` : 'Not in a folder';
  crumb.textContent = `${where}: ${rows.length} item${rows.length === 1 ? '' : 's'}`;
  grid.innerHTML = rows.length ? rows.map(_cardHtml).join('')
    : emptyHtml({ icon: 'layers', compact: true,
      text: (S.data.items || []).length ? 'Nothing here matches.' : 'Nothing saved yet. Rigs, motions, looks and storyboards the agent or you save show up here.' });
  _watchPreviews(grid);
}


function _previewSrc(r) {
  if (!r.preview) return '';
  const q = new URLSearchParams({ theme: schemeOf(currentTheme()) });
  if (S.style) q.set('style', S.style);
  if (r.kind === 'rig' && S.bones) q.set('bones', '1');
  if (r.kind === 'motion') q.set('anim', REDUCED?.matches ? '0' : '1');
  return `${r.preview}&${q}`;
}

function _watchPreviews(grid) {
  S.seen?.disconnect();
  const load = (el) => {
    const src = el.dataset.src;
    if (!src) return;
    el.removeAttribute('data-src');
    el.src = src;
  };
  const els = grid.querySelectorAll('[data-src]');
  if (!('IntersectionObserver' in window)) { els.forEach(load); return; }
  S.seen = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (!e.isIntersecting) continue;
      S.seen.unobserve(e.target);
      load(e.target);
    }
  }, { root: null, rootMargin: '200px 0px' });
  els.forEach(el => S.seen.observe(el));
}

function _previewFailed(el) { el.remove(); }

function _paintSide(root) {
  const d = S.data;
  const cur = S.folder === null ? (S.collection ? `collection:${S.collection}` : S.tag ? `tag:${S.tag}` : 'all') : S.folder ? `folder:${S.folder}` : 'top';
  const btn = (place, label, ic, depth = 0) => `<button type="button" class="studio-lib-place${cur === place ? ' active' : ''}" data-place="${esc(place)}" style="--depth:${depth}" aria-pressed="${cur === place}">${icon(ic, { size: 13 })}<span>${esc(label)}</span></button>`;
  const folders = [btn('all', 'Everything', 'layers'), btn('top', 'Not in a folder', 'folder')]
    .concat((d.folders || []).map(f => btn(`folder:${f}`, f.split('/').pop(), 'folder', f.split('/').length - 1)));
  root.querySelector('[data-role="folders"]').innerHTML = folders.join('');
  root.querySelector('[data-role="collections"]').innerHTML = (d.collections || []).length
    ? d.collections.map(c => btn(`collection:${c}`, c, 'layers')).join('')
    : '<p class="studio-lib-hint">Group items for one film or project.</p>';
  root.querySelector('[data-role="tags"]').innerHTML = (d.tags || []).map(t =>
    `<button type="button" class="gallery-chip${S.tag === t ? ' active' : ''}" data-place="tag:${esc(t)}">${esc(t)}</button>`).join('')
    || '<p class="studio-lib-hint">No tags yet.</p>';
  const place = root.querySelector('[data-role="place"]');
  place.innerHTML = [['all', 'Everything'], ['top', 'Not in a folder'], ...(d.folders || []).map(f => [`folder:${f}`, `Folder: ${f}`]),
    ...(d.collections || []).map(c => [`collection:${c}`, `Collection: ${c}`]), ...(d.tags || []).map(t => [`tag:${t}`, `Tag: ${t}`])]
    .map(([v, l]) => `<option value="${esc(v)}"${v === cur ? ' selected' : ''}>${esc(l)}</option>`).join('');
}

function _thumbHtml(r) {
  const ic = `<span class="studio-lib-thumb-icon">${icon(KIND_ICON[r.kind] || 'layers', { size: 28 })}</span>`;
  const src = _previewSrc(r);
  if (src) {
    const wide = r.kind === 'sfx' ? ' studio-lib-thumb-wave' : '';
    return `${ic}<img class="studio-lib-thumb-img${wide}" alt="" decoding="async" data-src="${esc(src)}" data-preview="${esc(r.kind)}">`;
  }
  if (r.clip) return `${ic}<video class="studio-lib-thumb-img" muted playsinline preload="metadata" data-src="${esc(r.clip)}" aria-hidden="true"></video>`;
  return ic;
}

function _cardHtml(r) {
  const tags = r.tags.map(t => `<span class="studio-lib-tag">${esc(t)}</span>`).join('');
  const meta = [r.builtin ? 'Built-in' : '', r.where, r.folder ? r.folder : ''].filter(Boolean).join(' · ');
  const play = r.kind === 'sfx' ? `<button type="button" class="studio-lib-icon-btn studio-lib-play" data-act="play" title="Play" aria-label="Play ${esc(r.label)}">${icon('play', { size: 13 })}</button>` : '';
  return `<div class="studio-lib-card" role="listitem" tabindex="0" draggable="true" data-ref="${esc(r.ref)}" data-kind="${esc(r.kind)}" title="${esc(r.description || r.label)}">
    <div class="studio-lib-thumb">${_thumbHtml(r)}${play}</div>
    <div class="studio-lib-body">
      <div class="studio-lib-name">${esc(r.label)}</div>
      <div class="studio-lib-kind">${icon(KIND_ICON[r.kind] || 'layers', { size: 11 })}<span>${esc(_kindOne(r.kind))}</span></div>
      ${meta ? `<div class="studio-lib-meta">${esc(meta)}</div>` : ''}
      ${tags ? `<div class="studio-lib-tags-row">${tags}</div>` : ''}
    </div>
    <button type="button" class="studio-lib-icon-btn studio-lib-more" data-act="menu" title="Actions" aria-label="Actions for ${esc(r.label)}" aria-haspopup="menu">${icon('ellipsis', { size: 14 })}</button>
  </div>`;
}

function _trashCardHtml(r) {
  return `<div class="studio-lib-card studio-lib-card-deleted" role="listitem" data-ref="${esc(r.ref)}" data-kind="${esc(r.kind)}">
    <div class="studio-lib-thumb"><span class="studio-lib-thumb-icon">${icon(KIND_ICON[r.kind] || 'layers', { size: 28 })}</span></div>
    <div class="studio-lib-body">
      <div class="studio-lib-name">${esc(r.label)}</div>
      <div class="studio-lib-kind">${icon(KIND_ICON[r.kind] || 'layers', { size: 11 })}<span>${esc(_kindOne(r.kind))}</span></div>
      ${r.where ? `<div class="studio-lib-meta">${esc(r.where)}</div>` : ''}
    </div>
    <button type="button" class="gallery-select-btn studio-lib-restore" data-act="restore" title="Restore">${icon('undo-2', { size: 12 })}<span>Restore</span></button>
  </div>`;
}

// ── actions ─────────────────────────────────────────────────────

function _act(act, el) {
  const card = el.closest('.studio-lib-card');
  const r = card ? _row(card.dataset.ref) : null;
  if (act === 'trash') { S.trash = !S.trash; reload(); }
  else if (act === 'bones') { S.bones = !S.bones; _savePrefs(); _paint(); }
  else if (act === 'packs') import('./packManager.js').then(m => m.openPackManager({ onChanged: reload })).catch(e => _error(e, 'Could not open the packs.'));
  else if (act === 'new-folder') _newFolder();
  else if (act === 'new-collection') _newCollection();
  else if (act === 'menu' && r) {
    const box = el.getBoundingClientRect();
    openContextMenu(_menuItems(r), { x: box.left, y: box.bottom + 4, returnFocus: el });
  } else if (act === 'play' && r) _play(r, el);
  else if (act === 'restore' && r) _restore(r);
}

function _menuItems(r) {
  if (!r) return [];
  if (S.trash) return [{ label: 'Restore', icon: icon('undo-2', { size: 14 }), action: () => _restore(r) }];
  const items = [{ label: 'Details', icon: icon('info', { size: 14 }), action: () => _openItem(r) },
    { label: _openLabel(r), icon: icon('square-pen', { size: 14 }), action: () => _openDirect(r) }];
  if (r.kind === 'rig') items.push({ label: 'Still picture…', icon: icon('image', { size: 14 }), action: () => openRigStill(r) });
  if (!NO_DUPLICATE.has(r.kind)) items.push({ label: 'Duplicate', icon: icon('copy', { size: 14 }), action: () => _duplicate(r) });
  items.push({ separator: true });
  items.push({ label: 'Move to folder…', icon: icon('folder-input', { size: 14 }), action: () => _moveTo(r) });
  items.push({ label: 'Tags…', icon: icon('tag', { size: 14 }), action: () => _editTags(r) });
  items.push({ label: 'Add to collection…', icon: icon('layers', { size: 14 }), action: () => _collect(r) });
  if (r.collections.length) {
    items.push({ label: 'Remove from collection', icon: icon('x', { size: 14 }), submenu: r.collections.map(c => ({
      label: c, action: () => _organise([r.ref], { remove_collection: c }, `Removed from ${c}`) })) });
  }
  if (!r.builtin) {
    items.push({ separator: true });
    items.push({ label: 'Move to Trash', icon: icon('trash-2', { size: 14 }), danger: true, action: () => _delete(r) });
  }
  return items;
}

function _openLabel(r) {
  if (r.kind === 'storyboard') return 'Open in storyboard';
  if (r.kind === 'video') return 'Open in video timeline';
  if (r.kind === 'sfx') return 'Play';
  if (r.builtin) return 'View JSON';
  return 'Edit JSON';
}

async function _organise(refs, body, msg) {
  try {
    await apiJson(`${API}/organise`, { body: { refs, ...body }, fallback: 'Could not organise' });
    if (msg) uiModule.showToast(msg);
    await reload();
  } catch (e) { _error(e, 'Could not organise the item.'); }
}

async function _choose(title, options, { placeholder = 'New name', current = '' } = {}) {
  const list = document.createElement('datalist');
  list.id = 'studio-lib-choices';
  list.innerHTML = options.map(o => `<option value="${esc(o)}"></option>`).join('');
  document.body.appendChild(list);
  try {
    const p = styledPrompt('', { title, defaultValue: current, placeholder, confirmText: 'OK', maxLength: 130 });
    requestAnimationFrame(() => document.getElementById('styled-prompt-input')?.setAttribute('list', 'studio-lib-choices'));
    return await p;
  } finally { list.remove(); }
}

async function _moveTo(r) {
  const v = await _choose('Move to folder', S.data.folders || [], { placeholder: 'Folder (a/b); empty = top level', current: r.folder });
  if (v === null || v === undefined) return;
  _organise([r.ref], { folder: v }, v ? `Moved to ${v}` : 'Moved to the top level');
}

async function _editTags(r) {
  const v = await styledPrompt('Comma-separated tags.', { title: 'Tags', defaultValue: r.tags.join(', '), confirmText: 'Save', maxLength: 400 });
  if (v === null || v === undefined) return;
  _organise([r.ref], { tags: v.split(',').map(t => t.trim()).filter(Boolean) }, 'Tags saved');
}

async function _collect(r) {
  const v = await _choose('Add to collection', S.data.collections || [], { placeholder: 'Collection name' });
  if (!v) return;
  _organise([r.ref], { collection: v }, `Added to ${v}`);
}

async function _newFolder() {
  const v = await styledPrompt('', { title: 'New folder', placeholder: 'Folder (a/b for a sub folder)', confirmText: 'Create' });
  if (!v) return;
  try { await apiJson(`${API}/folders`, { body: { name: v } }); await reload(); } catch (e) { _error(e, 'Could not make the folder.'); }
}

async function _newCollection() {
  const v = await styledPrompt('', { title: 'New collection', placeholder: 'e.g. Fox short', confirmText: 'Create' });
  if (!v) return;
  try { await apiJson(`${API}/collections`, { body: { name: v } }); await reload(); } catch (e) { _error(e, 'Could not make the collection.'); }
}

async function _duplicate(r) {
  try {
    const out = await apiJson(`${API}/duplicate`, { body: { ref: r.ref }, fallback: 'Could not duplicate' });
    uiModule.showToast(`Duplicated as ${out.item?.label || 'a copy'}`);
    await reload();
  } catch (e) { _error(e, 'Could not duplicate the item.'); }
}

async function _delete(r) {
  try {
    const out = await apiJson(`${API}/delete`, { body: { ref: r.ref }, fallback: 'Could not move to Trash' });
    await reload();
    uiModule.undoToastFor?.(`${r.label} moved to Trash`, async () => {
      await apiJson(`${API}/restore`, { body: { ref: r.ref, token: out.token || '', page_id: out.page_id || '' } });
      await reload();
    });
  } catch (e) { _error(e, 'Could not move the item to the Trash.'); }
}

async function _restore(r) {
  try {
    await apiJson(`${API}/restore`, { body: { ref: r.ref, token: r.token || '', page_id: r.page_id || '' }, fallback: 'Could not restore' });
    uiModule.showToast(`${r.label} restored`);
    await reload();
  } catch (e) { _error(e, 'Could not restore the item.'); }
}

function _play(r, btn) {
  if (S.audio && !S.audio.paused && S.audioRef === r.ref) { S.audio.pause(); return; }
  S.audio?.pause();
  const a = new Audio(r.url);
  S.audio = a;
  S.audioRef = r.ref;
  btn.innerHTML = icon('pause', { size: 13 });
  const back = () => { btn.innerHTML = icon('play', { size: 13 }); };
  a.addEventListener('ended', back);
  a.addEventListener('pause', back);
  a.play().catch(() => { back(); uiModule.showToast('Could not play the sound'); });
}

function _openItem(r) {
  if (!r || S.trash) return;
  import('./itemOverview.js').then(m => m.openItemOverview(r.ref, {
    onChanged: reload, openLook: S.ctx.openLook, openTemplate: S.ctx.openTemplate, openCreate: S.ctx.openCreate,
    openStill: (row) => openRigStill(_row(row.ref) || row),
  })).catch(e => _error(e, 'Could not open the item.'));
}

function _openDirect(r) {
  if (!r || S.trash) return;
  if (r.kind === 'storyboard' || r.kind === 'video') {
    const sc = r.scope || {};
    const where = sc.kind === 'project' ? { project: sc.id } : { chat: sc.id };
    openWindow(r.kind, r.kind === 'storyboard' ? { ...where, board: r.name } : { ...where, video: r.name });
    return;
  }
  if (r.kind === 'sfx') { const b = S.host.querySelector(`.studio-lib-card[data-ref="${CSS.escape(r.ref)}"] [data-act="play"]`); if (b) _play(r, b); return; }
  if (r.kind === 'look' && !r.builtin && S.ctx.openLook) { S.ctx.openLook(r.name); return; }
  if (r.kind === 'template' && !r.builtin && S.ctx.openTemplate) { S.ctx.openTemplate(r.name); return; }
  _openJson(r);
}

async function _openJson(r) {
  let item;
  try { item = await apiJson(`${API}/item`, { query: { ref: r.ref } }); } catch (e) { _error(e, 'Could not open the item.'); return; }
  const area = document.createElement('textarea');
  area.className = 'studio-lib-json';
  area.spellcheck = false;
  area.value = JSON.stringify(item.data, null, 2);
  area.readOnly = !!item.builtin;
  area.setAttribute('aria-label', `${r.label} as JSON`);
  const note = document.createElement('p');
  note.className = 'memory-desc';
  note.textContent = item.builtin
    ? 'Built-in: read only. Duplicate it to make your own version.'
    : 'Saved in your wiki (every save is a version). The agent uses it by name.';
  const err = document.createElement('p');
  err.className = 'studio-lib-err';
  err.setAttribute('role', 'alert');
  const buttons = [{ label: 'Close', value: null }];
  if (item.builtin) buttons.push({ label: 'Duplicate', kind: 'primary', onClick: (d) => { d.close(); _duplicate(r); } });
  else if (VAULT_EDIT.has(r.kind) || r.kind === 'look' || r.kind === 'template') {
    buttons.push({ label: 'Save', kind: 'primary', onClick: async (d) => {
      let data;
      try { data = JSON.parse(area.value); } catch (e) { err.textContent = `Not valid JSON: ${e.message}`; return; }
      try {
        await apiJson(`${API}/item`, { body: { kind: r.kind, data, rename_from: data?.name && data.name !== r.name ? r.name : '' }, fallback: 'Could not save' });
        d.close();
        uiModule.showToast(`${data.name || r.label} saved`);
        reload();
      } catch (e) { err.textContent = friendlyError(e, 'Could not save.'); }
    } });
  }
  styledDialog({ title: `${_kindOne(r.kind)}: ${r.label}`, className: 'studio-lib-json-box', body: [note, area, err], buttons, closeButton: true });
}

// ── still picture of a posed rig ────────────────────────────────

/** Pose a rig (joint angles, facing) and save the still picture to the Gallery (recipe cutout, still: true). */
export async function openRigStill(r) {
  const rig = r.name;
  const pose = {};
  let facing = 'right';
  const preview = document.createElement('div');
  preview.className = 'studio-still-preview';
  preview.setAttribute('aria-live', 'polite');
  const controls = document.createElement('div');
  controls.className = 'studio-still-controls';
  const err = document.createElement('p');
  err.className = 'studio-lib-err';
  err.setAttribute('role', 'alert');
  let seq = 0;
  const draw = async () => {
    const my = ++seq;
    try {
      const out = await apiJson('/api/storyboard/rig-pose', { body: { rig, pose, facing } });
      if (my !== seq) return;
      preview.innerHTML = `<img alt="${esc(r.label)} posed" src="data:image/svg+xml;charset=utf-8,${encodeURIComponent(out.svg)}">`;
      if (!controls.childElementCount) _stillControls(controls, out.joints || [], pose, () => draw(), (f) => { facing = f; draw(); });
    } catch (e) { err.textContent = friendlyError(e, 'Could not draw the rig.'); }
  };
  const dlg = styledDialog({
    title: `Still picture: ${r.label}`, className: 'studio-still-box', closeButton: true,
    body: [preview, controls, err],
    buttons: [
      { label: 'Cancel', value: null },
      { label: 'Save to Gallery', kind: 'primary', onClick: async (d) => {
        const who = String(r.label || 'character').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '') || 'character';
        const fields = { still: true, characters: [{ id: who, rig, facing, at: 'centre' }],
          beats: [{ who, do: 'pose', length: 1, pose: { ...pose } }] };
        try {
          const out = await apiJson('/api/visuals', { body: { template: 'cutout', fields, format: 'png', name: `${r.label} still` }, fallback: 'Could not save' });
          d.close();
          uiModule.showToast('Still saved to the Gallery');
          if (out?.image_id || out?.id) S.ctx.onSaved?.(out.image_id || out.id);
        } catch (e) { err.textContent = friendlyError(e, 'Could not render the still.'); }
      } },
    ],
  });
  await draw();
  return dlg;
}

function _stillControls(box, joints, pose, redraw, setFacing) {
  const face = document.createElement('label');
  face.className = 'studio-still-row';
  face.innerHTML = '<span>Facing</span><select><option value="right">Right</option><option value="left">Left</option></select>';
  face.querySelector('select').addEventListener('change', (e) => setFacing(e.target.value));
  box.appendChild(face);
  const later = debounce(redraw, 120);
  for (const j of joints.slice(0, 24)) {
    const key = j.std || j.id;
    const row = document.createElement('label');
    row.className = 'studio-still-row';
    row.innerHTML = `<span>${esc(j.label || key)}</span><input type="range" min="-90" max="90" step="1" value="0" aria-label="${esc(j.label || key)} angle"><output>0°</output>`;
    const input = row.querySelector('input');
    const out = row.querySelector('output');
    input.addEventListener('input', () => {
      const v = Number(input.value);
      out.textContent = `${v}°`;
      if (v) pose[key] = v; else delete pose[key];
      later();
    });
    box.appendChild(row);
  }
}

export default { mountAnimLibrary, reload, openRigStill };
