import * as api from './api.js';
import { esc, icon, PRIORITIES } from './util.js';
import { bindMenuDismiss, dismissOrRemove } from '../ui/window/escMenuStack.js';
import { placeNear } from '../ui/widgets/placement.js';
import { portalZ } from '../entities/chips.js';
import { dateField } from '../ui/widgets/dateField.js';

const VERB = {
  complete: 'Completed', wont_do: "Marked Won't do:", trash: 'Moved to the Trash:', list: 'Moved', priority: 'Set the priority of',
  tag: 'Tagged', due: 'Rescheduled', duplicate: 'Duplicated',
};

function _menu(anchor, options, onPick, label) {
  document.querySelectorAll('.todo-menu').forEach(m => dismissOrRemove(m));
  const menu = document.createElement('div');
  menu.className = 'todo-menu';
  menu.setAttribute('role', 'menu');
  menu.setAttribute('aria-label', label);
  menu.innerHTML = options.map(([v, l]) => `<button type="button" role="menuitem" data-v="${esc(v)}">${esc(l)}</button>`).join('')
    || '<div class="todos-nav-empty">Nothing to pick</div>';
  menu.style.zIndex = String(portalZ());
  document.body.appendChild(menu);
  placeNear(anchor.getBoundingClientRect(), menu, { capHeight: 'viewport' });
  bindMenuDismiss(menu, () => menu.remove(), (e) => !menu.contains(e.target) && e.target !== anchor);
  menu.querySelector('[data-v]')?.focus?.();
  menu.addEventListener('click', (e) => {
    const b = e.target.closest('[data-v]');
    if (!b) return;
    dismissOrRemove(menu);
    onPick(b.dataset.v);
  });
}

/**
 * Selection for one Tasks window.
 *   bar        host element of the action bar
 *   order()    ids in their shown order (Shift-click ranges)
 *   lists()    task lists for "Move to list"
 *   tags()     known tag names for "Tag"
 *   changed()  reload after a change or its Undo
 *   ui         uiModule (prompt, toasts)
 *   error(e)   show a failure
 *   render()   redraw rows (selection boxes)
 */
export function createSelection(h) {
  const ids = new Set();
  let anchor = null;
  let mode = false;
  const sel = {
    get active() { return mode || ids.size > 0; },
    get mode() { return mode; },
    has: (id) => ids.has(id),
    ids: () => [...ids],
    setMode(on) { mode = !!on; if (!mode) { ids.clear(); anchor = null; } sel.sync(); },
    clear() { ids.clear(); anchor = null; mode = false; sel.sync(); },
    /** Clear without redrawing rows (the caller is drawing them). */
    reset() { ids.clear(); anchor = null; mode = false; renderBar(); },
    toggle(id) { if (ids.has(id)) ids.delete(id); else ids.add(id); anchor = id; sel.sync(); },
    range(id) {
      const order = h.order();
      const a = order.indexOf(anchor ?? id), b = order.indexOf(id);
      if (a < 0 || b < 0) { sel.toggle(id); return; }
      order.slice(Math.min(a, b), Math.max(a, b) + 1).forEach(x => ids.add(x));
      sel.sync();
    },
    keep(shown) { [...ids].forEach(x => { if (!shown.includes(x)) ids.delete(x); }); },
    sync() { h.render(); renderBar(); },
  };

  const run = async (op, value) => {
    const chosen = [...ids];
    if (!chosen.length) return;
    let out;
    try { out = await api.batch(chosen, op, value); } catch (e) { h.error(e); return; }
    sel.clear();
    h.changed();
    const n = out?.changed || 0;
    const msg = `${VERB[op]} ${n} task${n === 1 ? '' : 's'}`;
    if (!out?.run_id) { h.ui.showToast(n ? msg : 'Nothing changed'); return; }
    h.ui.undoToastFor(msg, async () => {
      try { await api.undoBatch(out.run_id); h.ui.showToast('Put back'); } catch (e) { h.error(e); }
      h.changed();
    });
  };

  const renderBar = () => {
    const bar = h.bar();
    if (!bar) return;
    bar.hidden = !sel.active;
    if (!sel.active) { bar.innerHTML = ''; return; }
    const n = ids.size;
    const off = n ? '' : ' disabled';
    bar.innerHTML = `<span class="todos-select-count" aria-live="polite">${n ? `${n} selected` : 'Select tasks'}</span>
      <button type="button" title="Complete" aria-label="Complete" class="memory-toolbar-btn" data-sel="complete"${off}>${icon('check', 12)}<span>Complete</span></button>
      <button type="button" title="Won't do" aria-label="Won't do" class="memory-toolbar-btn" data-sel="wont_do"${off}>${icon('wontDo', 12)}<span>Won't do</span></button>
      <button type="button" title="Move to list" aria-label="Move to list" class="memory-toolbar-btn" data-sel="list"${off} aria-haspopup="menu">${icon('list', 12)}<span>Move to list</span></button>
      <button type="button" title="Priority" aria-label="Priority" class="memory-toolbar-btn" data-sel="priority"${off} aria-haspopup="menu">${icon('flag', 12)}<span>Priority</span></button>
      <button type="button" title="Add tag" aria-label="Add tag" class="memory-toolbar-btn" data-sel="tag"${off} aria-haspopup="menu">${icon('tag', 12)}<span>Add tag</span></button>
      <label class="memory-toolbar-btn todos-select-due">${icon('week', 12)}<span>Due</span><input type="date" data-sel="due" aria-label="Set the due date"${off}></label>
      <button type="button" title="Duplicate" aria-label="Duplicate" class="memory-toolbar-btn" data-sel="duplicate"${off}>${icon('copy', 12)}<span>Duplicate</span></button>
      <button type="button" title="Trash" aria-label="Trash" class="memory-toolbar-btn danger" data-sel="trash"${off}>${icon('trash', 12)}<span>Trash</span></button>
      <button type="button" class="todo-icon-btn" data-sel="done" title="Stop selecting" aria-label="Stop selecting">${icon('x', 12)}</button>`;
    const due = bar.querySelector('[data-sel="due"]');
    if (due) dateField(due);
  };

  const wireBar = (bar) => {
    bar.addEventListener('click', async (e) => {
      const btn = e.target.closest('button[data-sel]');
      if (!btn || btn.disabled) return;
      const op = btn.dataset.sel;
      if (op === 'done') { sel.clear(); return; }
      if (op === 'list') {
        _menu(btn, h.lists().filter(l => !l.closed && l.kind !== 'note').map(l => [l.id, l.name]), (v) => run('list', v), 'Move to list');
      } else if (op === 'priority') {
        _menu(btn, PRIORITIES, (v) => run('priority', v), 'Priority');
      } else if (op === 'tag') {
        const known = h.tags().map(t => [t, `#${t}`]);
        _menu(btn, [...known, ['__new', 'New tag…']], async (v) => {
          let tag = v;
          if (v === '__new') tag = String(await h.ui.styledPrompt('Tag name:', { title: 'Add tag', confirmText: 'Add', placeholder: 'e.g. errands' }) || '').trim().replace(/^#/, '');
          if (tag) run('tag', tag);
        }, 'Add tag');
      } else {
        run(op);
      }
    });
    bar.addEventListener('change', (e) => {
      const input = e.target.closest('input[data-sel="due"]');
      if (input?.value) run('due', input.value);
    });
  };

  sel.wire = wireBar;
  return sel;
}
