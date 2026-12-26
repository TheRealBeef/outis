// Entity chips + search picker. Text via esc(); menu is body-level .todo-menu on Escape stack.

import * as api from './api.js';
import { bindMenuDismiss, dismissOrRemove } from '../ui/window/escMenuStack.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { placeNear } from '../ui/widgets/placement.js';

const PICKER_LIMIT = 8;
const SEARCH_DELAY_MS = 150;

/** Menu z above every open tool window. */
export function portalZ() {
  try { return String(Math.max(10050, topPortalZ())); } catch (_) { return '10050'; }
}

export { esc };

const _X = icon('x', { size: 10 });


/** Search picker on input. `onPick(entity)` gets existing or created; `exclude()` returns ids. */
export function attachEntityPicker(input, { onPick, exclude = () => new Set(), allowCreate = true, placeholderKind = 'person' } = {}) {
  api.loadKinds().catch(() => {});
  let menu = null;
  let timer = null;
  let seq = 0;
  let results = [];
  let active = 0;

  const close = () => { if (menu) { dismissOrRemove(menu); menu = null; } };

  const place = () => {
    if (!menu) return;
    menu.style.minWidth = `${Math.max(180, input.getBoundingClientRect().width)}px`;
    placeNear(input, menu, { flip: false, capHeight: true });
  };

  const render = (q) => {
    if (!menu) {
      menu = document.createElement('div');
      menu.className = 'todo-menu entity-picker-menu';
      menu.setAttribute('role', 'listbox');
      menu.style.zIndex = portalZ();
      document.body.appendChild(menu);
      bindMenuDismiss(menu, () => { menu && menu.remove(); menu = null; }, (e) => menu && !menu.contains(e.target) && e.target !== input);
      menu.addEventListener('mousedown', (e) => e.preventDefault());
      menu.addEventListener('click', (e) => {
        const btn = e.target.closest('[data-pick], [data-create]');
        if (!btn) return;
        if (btn.dataset.create !== undefined) _create(q);
        else _pick(results[Number(btn.dataset.pick)]);
      });
    }
    const exact = results.some(r => r.name.toLowerCase() === q.toLowerCase());
    const rows = results.map((r, i) => `<button type="button" role="option" data-pick="${i}" class="${i === active ? 'active' : ''}" aria-selected="${i === active}">
        <span class="entity-picker-name">${esc(r.name)}</span><span class="entity-picker-kind">${esc(api.kindLabel(r.kind))}</span></button>`).join('');
    const create = allowCreate && q && !exact
      ? `<div class="entity-picker-create-row"><button type="button" data-create class="${results.length ? '' : 'active'}">Create <b>${esc(q)}</b></button>
           <select class="entity-picker-new-kind" aria-label="Kind of the new entity">${api.KINDS.map(k =>
             `<option value="${k.id}"${k.id === placeholderKind ? ' selected' : ''}>${esc(k.one)}</option>`).join('')}</select></div>`
      : '';
    menu.innerHTML = rows + create || '<div class="entity-picker-empty">No matches</div>';
    const sel = menu.querySelector('.entity-picker-new-kind');
    if (sel) {
      sel.addEventListener('click', (e) => e.stopPropagation());
      sel.addEventListener('mousedown', (e) => e.stopPropagation());
    }
    place();
  };

  const search = async () => {
    const q = input.value.trim();
    const mine = ++seq;
    if (!q) { close(); return; }
    let found = [];
    try { found = await api.list({ q }); } catch (e) { window.uiModule?.showToast?.(e.message, 3000); }
    if (mine !== seq) return;
    const skip = exclude();
    results = found.filter(r => !skip.has(r.id)).slice(0, PICKER_LIMIT);
    active = 0;
    render(q);
  };

  async function _pick(entity) {
    if (!entity) return;
    close();
    input.value = '';
    try { await onPick(entity); } catch (e) { window.uiModule?.showToast?.(e.message, 3000); }
  }

  async function _create(q) {
    const kind = menu?.querySelector('.entity-picker-new-kind')?.value || placeholderKind;
    let created;
    try { created = await api.create({ name: q, kind }); } catch (e) { window.uiModule?.showToast?.(e.message, 3000); return; }
    window.dispatchEvent(new CustomEvent('outis:entities-changed'));
    _pick(created);
  }

  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(search, SEARCH_DELAY_MS); });
  input.addEventListener('keydown', (e) => {
    const total = results.length + (menu && menu.querySelector('[data-create]') ? 1 : 0);
    if (e.key === 'ArrowDown' && menu) { e.preventDefault(); active = Math.min(active + 1, total - 1); render(input.value.trim()); }
    else if (e.key === 'ArrowUp' && menu) { e.preventDefault(); active = Math.max(active - 1, 0); render(input.value.trim()); }
    else if (e.key === 'Enter') {
      e.preventDefault();
      if (!menu) return;
      if (active < results.length) _pick(results[active]);
      else if (allowCreate) _create(input.value.trim());
    }
  });
  input.addEventListener('blur', () => setTimeout(() => { if (document.activeElement !== input) close(); }, 150));
  return { close };
}

/** Open entity in Entities panel (lazy import). */
/** Re-add a removed link from its DELETE undo payload ({entity_id, target_type, target_id, note}). */
export function relink(u) {
  return api.request(`/${encodeURIComponent(u.entity_id)}/links`, { method: 'POST',
    body: { target_type: u.target_type, target_id: u.target_id, note: u.note || '' }, fallback: 'Could not link' });
}

export function openEntity(id) {
  window.dispatchEvent(new CustomEvent('outis:open-entity', { detail: { id } }));
}

/** Render "Entities" row into `host`, kept in sync. Returns refresh fn. */
export function mountEntityChips(host, { targetType, targetId, label = 'Entities', onChange } = {}) {
  if (!host || !targetId) return () => {};
  host.classList.add('entity-chips-field');
  host.innerHTML = `<span class="todo-label">${esc(label)}</span>
    <div class="todo-chips entity-chips" aria-live="polite"></div>`;
  const box = host.querySelector('.entity-chips');
  // Chips redraw; input made once so typing never races redraw.
  const chipList = document.createElement('span');
  chipList.className = 'entity-chip-list';
  const input = document.createElement('input');
  input.className = 'todo-input todo-chip-add entity-chip-add';
  input.placeholder = 'Add entity';
  input.setAttribute('aria-label', 'Link an entity');
  box.append(chipList, input);
  let linked = [];
  let seq = 0;

  const draw = () => {
    chipList.innerHTML = linked.map(e => `<span class="todo-chip entity-chip" data-kind="${esc(e.kind)}">
        <button type="button" class="entity-chip-name" data-open="${esc(e.id)}" title="${esc(api.kindLabel(e.kind))}: open">${esc(e.name)}</button>
        <button type="button" data-unlink="${esc(e.link_id)}" aria-label="Remove ${esc(e.name)}" title="Remove">${_X}</button>
      </span>`).join('');
  };

  attachEntityPicker(input, {
    exclude: () => new Set(linked.map(e => e.id)),
    onPick: async (entity) => {
      await api.link(entity.id, targetType, targetId);
      await refresh();
      input.focus();
      onChange && onChange();
    },
  });

  async function refresh() {
    const mine = ++seq;
    let rows = [];
    try { rows = await api.forTarget(targetType, targetId); } catch (_) { rows = []; }
    if (mine !== seq || !host.isConnected) return;
    linked = rows;
    draw();
  }

  box.addEventListener('click', async (e) => {
    const open = e.target.closest('[data-open]');
    if (open) { openEntity(open.dataset.open); return; }
    const un = e.target.closest('[data-unlink]');
    if (un) {
      let out = null;
      try { out = await api.unlink(un.dataset.unlink); } catch (err) { window.uiModule?.showToast?.(err.message, 3000); }
      await refresh();
      onChange && onChange();
      if (out?.undo) {
        window.uiModule?.undoToastFor?.('Link removed', async () => {
          try { await relink(out.undo); } catch (err) { window.uiModule?.showToast?.(err.message, 3000); return; }
          await refresh();
          onChange && onChange();
        });
      }
    }
  });
  refresh();
  return refresh;
}
