import { esc, icon, localDay } from './util.js';
import { DUE_LANES, dueBucket } from './board.js';
import Storage from '../ui/boot/storage.js';
import { bindMenuDismiss, dismissOrRemove } from '../ui/window/escMenuStack.js';
import { placeNear } from '../ui/widgets/placement.js';
import { portalZ } from '../entities/chips.js';

const KEY = 'todos-list-views';
export const SORTS = [['due', 'Date'], ['manual', 'Manual order'], ['priority', 'Priority'], ['title', 'Title'], ['created', 'Newest first']];
export const GROUPINGS = [['auto', 'Default'], ['none', 'None'], ['list', 'List'], ['priority', 'Priority'], ['date', 'Date']];
const PRIO = { high: 0, medium: 1, low: 2, none: 3 };

function _all() { return Storage.getJSON(KEY, {}) || {}; }

/** {sort, group} for a view key (defaults: server date order, the view's own grouping). */
export function viewOptions(key) {
  const v = _all()[key] || {};
  return { sort: SORTS.some(([k]) => k === v.sort) ? v.sort : 'due', group: GROUPINGS.some(([k]) => k === v.group) ? v.group : 'auto' };
}

export function setViewOptions(key, patch) {
  const all = _all();
  all[key] = { ...viewOptions(key), ...patch };
  Storage.setJSON(KEY, all);
  return all[key];
}

/** Items sorted; pinned first. 'due' keeps the server order (dated first, then priority). */
export function sortItems(items, sort) {
  const indexed = items.map((it, i) => [it, i]);
  const cmp = {
    manual: (a, b) => (a.sort_order || 0) - (b.sort_order || 0),
    priority: (a, b) => (PRIO[a.priority || 'none'] - PRIO[b.priority || 'none']),
    title: (a, b) => String(a.title || '').localeCompare(String(b.title || ''), undefined, { sensitivity: 'base' }),
    created: (a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')),
  }[sort];
  indexed.sort(([a, ai], [b, bi]) => ((b.pinned ? 1 : 0) - (a.pinned ? 1 : 0)) || (cmp ? cmp(a, b) : 0) || ai - bi);
  return indexed.map(([it]) => it);
}

/** Groups [{key, name, items}] for a grouping; null = no grouping (flat list). */
export function groupItems(items, group, { lists = [] } = {}) {
  if (group === 'none' || group === 'auto') return null;
  const today = localDay();
  let defs, keyOf;
  if (group === 'list') {
    const known = lists.filter(l => items.some(i => i.list_id === l.id));
    defs = known.map(l => [l.id, l.name]);
    items.forEach(i => { if (!defs.some(([k]) => k === i.list_id)) defs.push([i.list_id, i.list || 'List']); });
    keyOf = (i) => i.list_id;
  } else if (group === 'priority') {
    defs = [['high', 'High'], ['medium', 'Medium'], ['low', 'Low'], ['none', 'No priority']];
    keyOf = (i) => i.priority || 'none';
  } else {
    defs = DUE_LANES;
    keyOf = (i) => dueBucket(i, today);
  }
  return defs.map(([key, name]) => ({ key, name, items: items.filter(i => keyOf(i) === key) })).filter(g => g.items.length);
}

/** "sorted by priority, grouped by list" (toolbar button title). */
export function viewOptionsText(v) {
  const sort = SORTS.find(([k]) => k === v.sort)?.[1] || 'Date';
  const group = GROUPINGS.find(([k]) => k === v.group)?.[1] || 'Default';
  return `sorted by ${sort.toLowerCase()}, grouped by ${group === 'Default' ? 'default' : group.toLowerCase()}`;
}

/** Sort / group menu under `anchor`; onChange({sort?, group?}). */
export function viewOptionsMenu(anchor, current, onChange) {
  document.querySelectorAll('.todo-menu').forEach(m => dismissOrRemove(m));
  const menu = document.createElement('div');
  menu.className = 'todo-menu todo-view-menu';
  menu.setAttribute('role', 'menu');
  menu.setAttribute('aria-label', 'Sort and group');
  const radio = (kind, [k, label]) => `<button type="button" role="menuitemradio" aria-checked="${current[kind] === k}" data-kind="${kind}" data-value="${esc(k)}"><span>${esc(label)}</span>${current[kind] === k ? icon('check', 12) : ''}</button>`;
  menu.innerHTML = `<div class="todo-menu-sep">Sort</div>${SORTS.map(s => radio('sort', s)).join('')}
    <div class="todo-menu-sep">Group</div>${GROUPINGS.map(g => radio('group', g)).join('')}`;
  menu.style.zIndex = String(portalZ());
  document.body.appendChild(menu);
  placeNear(anchor.getBoundingClientRect(), menu, { capHeight: 'viewport' });
  bindMenuDismiss(menu, () => menu.remove(), (e) => !menu.contains(e.target) && e.target !== anchor);
  menu.querySelector('[aria-checked="true"]')?.focus?.();
  menu.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-kind]');
    if (!btn) return;
    dismissOrRemove(menu);
    onChange({ [btn.dataset.kind]: btn.dataset.value });
  });
  return menu;
}
