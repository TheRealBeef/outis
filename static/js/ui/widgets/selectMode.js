/**
 * Select mode + bulk bar shared by list windows.
 *
 * One toggle button (reads "Cancel" while on: the one exit), a bulk bar with an
 * "All" checkbox, a count and action buttons; a hidden `*-bulk-cancel` x stays
 * for the Escape arbiter (ui.js calls `bar._selectMode.exit()`).
 * Elements may be nodes, ids or getters (windows rebuild their DOM).
 */
import { applySelectAll, allVisibleSelected, wireBarToggle } from './selectAll.js';
import { isPhone } from '../boot/viewport.js';

const _registry = [];

function _el(ref) {
  if (!ref) return null;
  if (typeof ref === 'function') return ref() || null;
  if (typeof ref === 'string') return typeof document === 'undefined' ? null : document.getElementById(ref);
  return ref;
}

/**
 * opts:
 *  bar, button, selectAll, count, cancel  element | id | () => element
 *  actions        buttons disabled while nothing is picked (or while `busy()`)
 *  visibleIds     () => iterable of ids shown now ("All" picks these)
 *  rerender       () => void, repaints rows after enter / exit / All / enterWith
 *  countText      n => string (default "N selected")
 *  buttonHtml     { on, off } innerHTML of the toggle (default text Cancel / Select)
 *  indeterminate  "All" shows a dash when some visible rows are picked
 *  selected       external Set to hold the picks
 *  busy           () => bool, keeps actions disabled
 *  onSync(inst)   extra chrome after every change
 *  onExit         after leaving select mode
 *  cards          { selector, id: card => id }: phone long-press on these cards enters with that id
 */
export function createSelectMode(opts = {}) {
  const selected = opts.selected || new Set();
  const countText = opts.countText || (n => `${n} selected`);
  const btnHtml = opts.buttonHtml || null;
  let active = false;

  const visible = () => {
    try { return [...(opts.visibleIds?.() || [])]; } catch { return []; }
  };
  const rerender = () => { try { opts.rerender?.(); } catch (e) { console.error(e); } };

  function sync() {
    const n = selected.size;
    const bar = _el(opts.bar);
    if (bar) {
      bar.classList.toggle('hidden', !active);
      bar._selectMode = inst;
    }
    const btn = _el(opts.button);
    if (btn) {
      btn.classList.toggle('active', active);
      const want = btnHtml ? (active ? btnHtml.on : btnHtml.off) : (active ? 'Cancel' : 'Select');
      if (btnHtml) { if (btn.innerHTML !== want) btn.innerHTML = want; }
      else if (btn.textContent !== want) btn.textContent = want;
    }
    const countEl = _el(opts.count);
    if (countEl) countEl.textContent = countText(n);
    const none = n === 0 || !!opts.busy?.();
    for (const ref of opts.actions || []) {
      const b = _el(ref);
      if (b) b.disabled = none;
    }
    const all = _el(opts.selectAll);
    if (all) {
      const ids = visible();
      all.checked = active && allVisibleSelected(selected, ids);
      if (opts.indeterminate) {
        const picked = ids.filter(id => selected.has(id)).length;
        all.indeterminate = active && picked > 0 && picked < ids.length;
      }
    }
    try { opts.onSync?.(inst); } catch (e) { console.error(e); }
  }

  function enter({ render = true } = {}) {
    active = true;
    selected.clear();
    sync();
    if (render) rerender();
  }

  function exit({ render = true } = {}) {
    const was = active;
    active = false;
    selected.clear();
    sync();
    if (was) opts.onExit?.(inst);
    if (render) rerender();
  }

  const inst = {
    selected,
    isActive: () => active,
    get size() { return selected.size; },
    has: id => selected.has(id),
    ids: () => [...selected],
    enter,
    exit,
    toggle() { if (active) exit(); else enter(); },
    /** Enter (keeping nothing else) with `id` picked; already on: add it. */
    enterWith(id) {
      if (!active) enter({ render: false });
      if (id != null) selected.add(id);
      sync();
      rerender();
    },
    /** Pick / unpick one row (flip when `on` is omitted); caller repaints the row. */
    toggleId(id, on) {
      const want = on === undefined ? !selected.has(id) : !!on;
      if (want) selected.add(id); else selected.delete(id);
      sync();
      return want;
    },
    /** "All": checked picks every visible row; unchecked clears hidden picks too. */
    setAll(checked) {
      applySelectAll(selected, visible(), !!checked);
      sync();
      rerender();
    },
    prune(presentIds) {
      const keep = new Set(presentIds);
      for (const id of [...selected]) if (!keep.has(id)) selected.delete(id);
      sync();
    },
    sync,
    /** Attach listeners to the current elements (idempotent per element). */
    wire() {
      const btn = _el(opts.button);
      if (btn && !btn._selectModeWired) {
        btn._selectModeWired = true;
        btn.addEventListener('click', () => inst.toggle());
      }
      const cancel = _el(opts.cancel);
      if (cancel && !cancel._selectModeWired) {
        cancel._selectModeWired = true;
        cancel.addEventListener('click', () => exit());
      }
      const all = _el(opts.selectAll);
      if (all && !all._selectModeWired) {
        all._selectModeWired = true;
        all.addEventListener('change', () => inst.setAll(all.checked));
      }
      const bar = _el(opts.bar);
      if (bar) bar._selectMode = inst;
      wireBarToggle(bar, all);
      sync();
      return inst;
    },
  };

  if (opts.cards?.selector) {
    _registry.push({ selector: opts.cards.selector, id: opts.cards.id, inst });
  }
  return inst;
}

/** Select mode registered for `card` (by card selector), with the card's id. */
export function selectModeForCard(card) {
  if (!card?.matches) return null;
  for (const entry of _registry) {
    let hit = false;
    try { hit = card.matches(entry.selector); } catch { hit = false; }
    if (!hit) continue;
    const id = entry.id ? entry.id(card) : null;
    if (id == null || id === '') continue;
    return { inst: entry.inst, id };
  }
  return null;
}

/** Card selectors that phone long-press binds (mobileBulkSelect.js). */
export function longPressSelectors() {
  return _registry.map(e => e.selector);
}

/** Phone width with touch: where a long-press enters select mode. */
export function isPhoneTouch() {
  try { return isPhone() && ('ontouchstart' in window || navigator.maxTouchPoints > 0); } catch { return false; }
}
