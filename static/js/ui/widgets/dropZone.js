/** File drop targets: enter/leave depth (no flicker over children), Files-only, folder walk. */

/** True when the drag carries OS files (internal drags such as dragSort carry none). */
export function hasFiles(dt) {
  return !!dt && Array.from(dt.types || []).includes('Files');
}

/** FileSystem entries of a drop; read them during the drop event (items die after it). */
export function entriesOf(dt) {
  return Array.from(dt?.items || [])
    .map(it => (it.kind === 'file' && typeof it.webkitGetAsEntry === 'function' ? it.webkitGetAsEntry() : null))
    .filter(Boolean);
}

/** Files of dropped entries, walked into folders: [{file, path}]. */
export async function filesFromEntries(entries) {
  const out = [];
  async function walk(entry, prefix) {
    if (!entry) return;
    if (entry.isFile) {
      const file = await new Promise((res, rej) => entry.file(res, rej)).catch(() => null);
      if (file) out.push({ file, path: prefix + file.name });
    } else if (entry.isDirectory) {
      const reader = entry.createReader();
      for (;;) {
        const batch = await new Promise((res) => reader.readEntries(res, () => res([])));
        if (!batch.length) break;
        for (const child of batch) await walk(child, `${prefix}${entry.name}/`);
      }
    }
  }
  for (const e of entries || []) await walk(e, '');
  return out;
}

/** `accept` as input-style string ('image/*,.pdf') or predicate -> file predicate. */
function _acceptFn(accept) {
  if (!accept) return null;
  if (typeof accept === 'function') return accept;
  const parts = String(accept).split(',').map(s => s.trim().toLowerCase()).filter(Boolean);
  return (f) => {
    const type = String(f?.type || '').toLowerCase();
    const name = String(f?.name || '').toLowerCase();
    return parts.some(p => (p.startsWith('.') ? name.endsWith(p)
      : p.endsWith('/*') ? type.startsWith(p.slice(0, -1)) : type === p));
  };
}

// One capture-phase document drop / dragend pair for every zone; zones whose element left the DOM drop out on the
// next sweep, so re-rendered panes that never dispose do not pile up listeners.
const _zones = new Set();
let _docWired = false;
function _sweep(clearLive) {
  for (const z of _zones) {
    if (z.el.isConnected) { z.seen = true; if (clearLive) z.clear(); }
    else if (z.seen) _zones.delete(z);
  }
}
function _track(zone) {
  _sweep(false);
  _zones.add(zone);
  if (_docWired) return;
  _docWired = true;
  const end = () => _sweep(true);
  document.addEventListener('drop', end, true);
  document.addEventListener('dragend', end, true);
}

/** Live zones (tests). */
export function zoneCount() { _sweep(false); return _zones.size; }

/**
 * Make `el` a file drop target; returns a disposer.
 * onFiles(files, {event, entries}) runs inside the drop event (entries/items still readable).
 * folders: walk dropped folders; onFiles then gets [{file, path}].
 * accept: input-style string or predicate; a drop with no accepted file is left to the browser.
 * enabled(event): false = zone ignores the drag. filesOnly (default true): ignore non-file drags.
 * overClass / overEl: class toggled while a drag is over; onOver(bool) for other feedback.
 * stop: stopPropagation on handled events. dropEffect: shown cursor (default 'copy').
 */
export function dropZone(el, opts = {}) {
  if (!el) return () => {};
  const {
    onFiles, folders = false, accept = null, enabled = null, filesOnly = true,
    overClass = '', overEl = el, onOver = null, stop = false, dropEffect = 'copy',
  } = opts;
  const acceptFn = _acceptFn(accept);
  let depth = 0;
  let over = false;

  const ok = (e) => (!filesOnly || hasFiles(e.dataTransfer)) && (!enabled || enabled(e) !== false);
  const setOver = (on) => {
    if (on === over) return;
    over = on;
    if (overClass) overEl?.classList.toggle(overClass, on);
    onOver?.(on);
  };
  const clear = () => { depth = 0; setOver(false); };

  const onEnter = (e) => {
    if (!ok(e)) return;
    e.preventDefault();
    if (stop) e.stopPropagation();
    depth++;
    setOver(true);
  };
  const onOverEv = (e) => {
    if (!ok(e)) return;
    e.preventDefault();
    if (stop) e.stopPropagation();
    if (e.dataTransfer && dropEffect) {
      try { e.dataTransfer.dropEffect = dropEffect; } catch (_) { /* read-only in some engines */ }
    }
    if (!depth) depth = 1;
    setOver(true);
  };
  const onLeave = (e) => {
    if (!over) return;
    const to = e.relatedTarget;
    if (to && to !== el && el.contains(to)) { depth = Math.max(1, depth - 1); return; }
    depth = Math.max(0, depth - 1);
    if (!depth || (to && !el.contains(to))) clear();
  };
  const onDrop = (e) => {
    const handled = ok(e);
    clear();
    if (!handled) return;
    const dt = e.dataTransfer;
    const all = Array.from(dt?.files || []);
    const files = acceptFn ? all.filter(acceptFn) : all;
    const entries = entriesOf(dt);
    if (acceptFn && !files.length) return;
    e.preventDefault();
    if (stop) e.stopPropagation();
    if (filesOnly && !files.length && !entries.length) return;
    const ctx = { event: e, entries };
    if (!folders) { onFiles?.(files, ctx); return; }
    const walked = entries.length ? filesFromEntries(entries) : Promise.resolve(files.map(f => ({ file: f, path: f.name })));
    return walked.then(items => {
      const kept = acceptFn ? items.filter(it => acceptFn(it.file)) : items;
      if (kept.length) return onFiles?.(kept, ctx);
    });
  };
  const zone = { el, clear, seen: el.isConnected };

  el.addEventListener('dragenter', onEnter);
  el.addEventListener('dragover', onOverEv);
  el.addEventListener('dragleave', onLeave);
  el.addEventListener('drop', onDrop);
  _track(zone);
  return () => {
    el.removeEventListener('dragenter', onEnter);
    el.removeEventListener('dragover', onOverEv);
    el.removeEventListener('dragleave', onLeave);
    el.removeEventListener('drop', onDrop);
    _zones.delete(zone);
    clear();
  };
}

export default { dropZone, hasFiles, entriesOf, filesFromEntries, zoneCount };
