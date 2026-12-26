import { subscribe, debounce, typingIn } from '../live.js';
import { stateOf } from './toolWindowButtons.js';

/**
 * liveWindow(key, areas, run, {root, filter, dirty, ms, isOpen}) -> {sync, stop}.
 * run({ids}): ids pinged since last run, null = maybe anything.
 * key: registry key (stateOf); isOpen overrides the open check (call sync() on open / close then).
 */
export function liveWindow(key, areas, run, { root = null, filter = null, dirty = null, ms = 300, isOpen = null } = {}) {
  const list = Array.isArray(areas) ? areas : [areas];
  const state = () => (isOpen ? (isOpen() ? 'open' : 'closed') : stateOf(key));
  let offs = null;
  let pending = false;
  let ids = new Set();

  const go = debounce(() => {
    if (state() !== 'open') { pending = offs != null; return; }
    const el = typeof root === 'function' ? root() : (typeof root === 'string' ? document.getElementById(root) : root);
    if ((el && typingIn(el)) || (dirty && dirty())) { pending = true; return; }
    pending = false;
    const changed = ids ? [...ids] : null;
    ids = new Set();
    try { const r = run({ ids: changed }); if (r && r.catch) r.catch(() => {}); } catch (err) { console.warn('[live]', key, err); }
  }, ms);

  const onPing = (ping) => {
    if (filter && !ping.resync && !filter(ping)) return;
    if (!Array.isArray(ping.ids)) ids = null;
    else if (ids) ping.ids.forEach(i => ids.add(String(i)));
    go();
  };
  const on = () => { if (!offs) offs = list.map(a => subscribe(a, onPing)); };
  const off = () => { if (offs) { offs.forEach(f => f()); offs = null; } pending = false; ids = new Set(); };

  const sync = () => {
    const st = state();
    if (st === 'closed') { off(); return; }
    on();
    if (st === 'open' && pending) go();
  };
  const onState = (e) => { if (!isOpen && e?.detail?.id === key) sync(); };
  const onBlur = () => { if (pending && offs) setTimeout(() => { if (pending) go(); }, 0); };

  window.addEventListener('outis:tool-window-state', onState);
  document.addEventListener('focusout', onBlur);
  sync();
  return {
    sync,
    stop() { off(); window.removeEventListener('outis:tool-window-state', onState); document.removeEventListener('focusout', onBlur); },
  };
}
