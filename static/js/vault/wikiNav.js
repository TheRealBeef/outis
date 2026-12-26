import { apiJson } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';

const RECENT_KEY = 'outis-vault-recent';
const RECENT_MAX = 12;
const STAR_PREF = 'wiki_starred';
const STAR_LOCAL = 'outis-wiki-starred';


const _hist = new WeakMap();

function _of(host) {
  let h = _hist.get(host);
  if (!h) { h = { stack: [], at: -1 }; _hist.set(host, h); }
  return h;
}

/** Page `path` opened in `host` by a normal open (not Back / Forward): forward history dropped. */
export function navPush(host, path) {
  if (!host || !path) return;
  const h = _of(host);
  if (h.stack[h.at] === path) return;
  h.stack = h.stack.slice(0, h.at + 1);
  h.stack.push(path);
  if (h.stack.length > 100) h.stack.shift();
  h.at = h.stack.length - 1;
}

/** Path one step back (-1) or forward (+1), moving the cursor; null at the end. */
export function navStep(host, dir) {
  const h = host && _hist.get(host);
  if (!h) return null;
  const i = h.at + dir;
  if (i < 0 || i >= h.stack.length) return null;
  h.at = i;
  return h.stack[i];
}

/** {back, forward}: steps available. */
export function navState(host) {
  const h = host && _hist.get(host);
  return { back: !!h && h.at > 0, forward: !!h && h.at < h.stack.length - 1 };
}

/** A renamed / moved page keeps its place in the history. */
export function navRename(host, from, to) {
  const h = host && _hist.get(host);
  if (h && from && to) h.stack = h.stack.map(p => (p === from ? to : p));
}


export function recentPages() {
  const list = Storage.getJSON(RECENT_KEY, []);
  return Array.isArray(list) ? list.filter(r => r && r.path) : [];
}

export function noteRecent(page) {
  if (!page?.path || page.draft) return;
  const title = page.title || String(page.path).split('/').pop().replace(/\.md$/i, '');
  const list = recentPages().filter(r => r.path !== page.path && (!page.id || r.id !== page.id));
  list.unshift({ path: page.path, id: page.id || '', title });
  Storage.setJSON(RECENT_KEY, list.slice(0, RECENT_MAX));
}


let _stars = null;
let _starsLoading = null;
const _starWatchers = new Set();

export async function starredIds(force = false) {
  if (_stars && !force) return _stars;
  _starsLoading ??= apiJson('/api/prefs/' + STAR_PREF)
    .then(r => (Array.isArray(r?.value) ? r.value : []))
    .catch(() => Storage.getJSON(STAR_LOCAL, []) || [])
    .then((ids) => { _stars = ids; return ids; })
    .finally(() => { _starsLoading = null; });
  return _starsLoading;
}

export function isStarred(id) { return !!id && !!_stars?.includes(id); }

/** Star / unstar page `id`; returns the new state. */
export async function setStarred(id, on) {
  if (!id) return false;
  const ids = (await starredIds()).filter(x => x !== id);
  if (on) ids.unshift(id);
  _stars = ids;
  Storage.setJSON(STAR_LOCAL, ids);
  _starWatchers.forEach((fn) => { try { fn(ids); } catch (_) { /* watcher gone */ } });
  await apiJson('/api/prefs/' + STAR_PREF, { method: 'PUT', body: { value: ids }, fallback: 'Could not save the star' });
  return on;
}

export function onStarsChanged(fn) { _starWatchers.add(fn); return () => _starWatchers.delete(fn); }


const SORT_PREF = 'wiki_tree_sort';
const SORT_LOCAL = 'outis-wiki-tree-sort';
export const TREE_SORTS = [['name', 'Name'], ['modified', 'Modified (newest first)'], ['created', 'Created (newest first)']];
const _SORT_KEYS = new Set(TREE_SORTS.map(s => s[0]));
let _sort = Storage.get(SORT_LOCAL) || 'name';

/** Current tree sort (local copy at once; the server pref read once in the background). */
export function treeSort() { return _SORT_KEYS.has(_sort) ? _sort : 'name'; }

let _sortRead = null;
export function loadTreeSort() {
  _sortRead ??= apiJson('/api/prefs/' + SORT_PREF).then((r) => {
    if (_SORT_KEYS.has(r?.value)) { _sort = r.value; Storage.set(SORT_LOCAL, _sort); }
    return treeSort();
  }).catch(() => treeSort());
  return _sortRead;
}

export async function setTreeSort(key) {
  if (!_SORT_KEYS.has(key)) return;
  _sort = key;
  Storage.set(SORT_LOCAL, key);
  await apiJson('/api/prefs/' + SORT_PREF, { method: 'PUT', body: { value: key }, fallback: 'Could not save the sort' });
}

/** Pages in tree order for `key` (maps of contents stay first; `name` keeps the server's name order). Pure: tests. */
export function sortTreePages(pages, key = 'name') {
  const name = p => String(p.path).split('/').pop().toLowerCase();
  const byName = (a, b) => (name(a) < name(b) ? -1 : name(a) > name(b) ? 1 : 0);
  const created = p => String(p.created || '');
  const cmp = key === 'modified' ? (a, b) => (b.mtime || 0) - (a.mtime || 0) || byName(a, b)
    : key === 'created' ? (a, b) => (created(a) && !created(b) ? -1 : !created(a) && created(b) ? 1
      : created(b).localeCompare(created(a))) || byName(a, b)
    : () => 0;
  return [...pages].sort((a, b) => (b.moc ? 1 : 0) - (a.moc ? 1 : 0) || cmp(a, b));
}


let _cmds = null;

/** The open page's command list `fn() -> [{id, title, detail, run}]` while `alive()`; null clears. */
export function setPageCommands(fn, alive = () => true) { _cmds = fn ? { fn, alive } : null; }

/** Commands of the open page matching `query` (words, any order); [] with no page open. */
export function pageCommands(query = '') {
  if (!_cmds || !_cmds.alive()) return [];
  let list = [];
  try { list = _cmds.fn() || []; } catch (_) { return []; }
  const words = String(query || '').toLowerCase().split(/\s+/).filter(Boolean);
  return list.filter(c => words.every(w => c.title.toLowerCase().includes(w)));
}
