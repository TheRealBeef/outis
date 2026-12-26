import { moveRefusal, ROOT_LABEL } from './folderPicker.js';
import { Z_LAYERS } from '../ui/window/toolWindowZOrder.js';
import { icon } from '../ui/widgets/icons.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';

const THRESHOLD = 5;
const EXPAND_MS = 600;
const EDGE = 28;
const STEP = 12;

function _scroller(el) {
  for (let n = el; n && n !== document.body; n = n.parentElement) {
    const s = getComputedStyle(n);
    if (/(auto|scroll)/.test(s.overflowY) && n.scrollHeight > n.clientHeight) return n;
  }
  return document.scrollingElement || document.documentElement;
}

/**
 * Wire drag-to-move on tree `list`.
 * opts.source(row) -> {kind: 'page'|'folder', path, label} | null (not draggable)
 * opts.context() -> {rules, folders}; opts.isOpen(f); opts.expand(f) (redraws)
 * opts.drop(source, target) -> moves (target '' = wiki root); opts.rootHost: element(s) the root zone covers, first shown one
 */
const _wired = new Set();

export function attachTreeDrag(list, opts) {
  if (!list || list._treeDragOff) return;
  for (const old of [..._wired]) if (!old.isConnected) old._treeDragOff?.();
  let press = null;
  let drag = null;  // {source, ghost, target, refusal, hoverAt, hoverFor, raf, lastY, root}

  const clearMarks = () => {
    list.querySelectorAll('.vault-drop-ok, .vault-drop-no').forEach(r => r.classList.remove('vault-drop-ok', 'vault-drop-no'));
    zone()?.classList.remove('vault-drop-ok', 'vault-drop-no');
  };
  // root zone lies over opts.rootHost (the tree's button row): rows don't shift
  let rootHost = null;
  const zone = () => (rootHost || list).querySelector('.vault-tree-rootdrop');
  const ensureRoot = () => {
    let root = zone();
    if (!root) {
      rootHost = [].concat(opts.rootHost || []).find(el => el?.isConnected && el.offsetParent !== null) || null;
      root = document.createElement(rootHost ? 'div' : 'li');
      root.className = 'vault-tree-row vault-tree-rootdrop';
      root.setAttribute('role', 'none');
      root.innerHTML = `<span class="vault-tree-chev"></span>${icon('house', { size: 13 })}<span class="vault-tree-name">Drop here: ${ROOT_LABEL.toLowerCase()}</span>`;
      if (rootHost) { rootHost.classList.add('vault-tree-rootdrop-host'); rootHost.appendChild(root); } else list.prepend(root);
    }
    return root;
  };

  const targetAt = (x, y) => {
    const el = document.elementFromPoint(x, y);
    const row = el?.closest?.('.vault-tree-folder, .vault-tree-rootdrop');
    if (!row || !(list.contains(row) || row === zone())) return null;
    return { row, folder: row.classList.contains('vault-tree-rootdrop') ? '' : row.dataset.folder };
  };

  const mark = (x, y, opened = null) => {
    ensureRoot();
    const row = opened && list.querySelector(`.vault-tree-folder[data-folder="${CSS.escape(opened)}"]`);
    const hit = row ? { row, folder: opened } : targetAt(x, y);
    clearMarks();
    const attr = drag.source.kind === 'folder' ? 'data-folder' : 'data-path';
    list.querySelector(`[${attr}="${CSS.escape(drag.source.path)}"]`)?.classList.add('vault-tree-dragging-row');
    drag.marked = null;
    drag.target = null;
    drag.refusal = null;
    if (!hit) { document.body.classList.remove('vault-tree-drag-no'); drag.hoverFor = null; return; }
    const ctx = opts.context();
    const r = moveRefusal(hit.folder, { mode: drag.source.kind, source: drag.source.path, rules: ctx.rules, folders: ctx.folders });
    hit.row.classList.add(r ? 'vault-drop-no' : 'vault-drop-ok');
    drag.marked = hit.row;
    document.body.classList.toggle('vault-tree-drag-no', !!r);
    drag.ghost.querySelector('.vault-tree-drag-why').textContent = r ? r.text : `Move into ${hit.folder ? hit.folder + '/' : ROOT_LABEL.toLowerCase()}`;
    drag.target = hit.folder;
    drag.refusal = r;
    if (hit.folder && hit.folder !== drag.hoverFor && !opened) { drag.hoverFor = hit.folder; drag.hoverAt = performance.now(); }
    else if (!hit.folder) drag.hoverFor = null;
  };

  const tick = () => {
    if (!drag) return;
    if (drag.marked && !drag.marked.isConnected) mark(drag.lastX, drag.lastY, drag.target || null);
    const sc = _scroller(list);
    const box = sc === document.scrollingElement || sc === document.documentElement
      ? { top: 0, bottom: window.innerHeight } : sc.getBoundingClientRect();
    if (drag.lastY < box.top + EDGE) sc.scrollTop -= STEP;
    else if (drag.lastY > box.bottom - EDGE) sc.scrollTop += STEP;
    if (drag.hoverFor && performance.now() - drag.hoverAt > EXPAND_MS && !opts.isOpen(drag.hoverFor)) {
      const f = drag.hoverFor;
      drag.hoverFor = null;
      opts.expand(f);
      mark(drag.lastX, drag.lastY, f);
    }
    drag.raf = requestAnimationFrame(tick);
  };

  const start = (e) => {
    const ghost = document.createElement('div');
    ghost.className = 'vault-tree-drag-ghost';
    ghost.setAttribute('aria-hidden', 'true');
    ghost.style.zIndex = String(Z_LAYERS.FLOAT_STACK);
    ghost.innerHTML = '<span class="vault-tree-drag-name"></span><span class="vault-tree-drag-why"></span>';
    ghost.querySelector('.vault-tree-drag-name').textContent = press.source.label;
    document.body.appendChild(ghost);
    drag = { source: press.source, ghost, target: null, refusal: null, hoverFor: null, hoverAt: 0, lastX: e.clientX, lastY: e.clientY };
    press.row.classList.add('vault-tree-dragging-row');
    document.body.classList.add('vault-tree-dragging');
    try { window.getSelection()?.removeAllRanges(); } catch (_) { /* no selection */ }
    drag.raf = requestAnimationFrame(tick);
    drag.unregEsc = registerEscapeLayer(() => end(true), () => !!drag);
  };

  const end = (cancel) => {
    if (drag) {
      cancelAnimationFrame(drag.raf);
      drag.unregEsc?.();
      drag.ghost.remove();
      const { source, target, refusal } = drag;
      drag = null;
      clearMarks();
      zone()?.remove();
      rootHost?.classList.remove('vault-tree-rootdrop-host');
      rootHost = null;
      list.querySelectorAll('.vault-tree-dragging-row').forEach(r => r.classList.remove('vault-tree-dragging-row'));
      document.body.classList.remove('vault-tree-dragging', 'vault-tree-drag-no');
      const eat = (ev) => { ev.stopPropagation(); ev.preventDefault(); };
      list.addEventListener('click', eat, { capture: true, once: true });
      setTimeout(() => list.removeEventListener('click', eat, { capture: true }), 0);
      if (!cancel && target !== null && !refusal) opts.drop(source, target);
    }
    press = null;
  };

  const onDown = (e) => {
    if (e.button !== 0 || e.pointerType === 'touch' || e.ctrlKey || e.metaKey || e.shiftKey) return;
    if (e.target.closest('button, input, select, a')) return;
    const row = e.target.closest('.vault-tree-row');
    if (!row || !list.contains(row)) return;
    const source = opts.source(row);
    if (!source) return;
    press = { x: e.clientX, y: e.clientY, row, source };
  };
  const onMove = (e) => {
    if (!list.isConnected) { list._treeDragOff?.(); return; }
    if (!press) return;
    if (!drag) {
      if (Math.hypot(e.clientX - press.x, e.clientY - press.y) < THRESHOLD) return;
      start(e);
    }
    e.preventDefault();
    drag.lastX = e.clientX;
    drag.lastY = e.clientY;
    drag.ghost.style.transform = `translate(${e.clientX + 14}px, ${e.clientY + 10}px)`;
    mark(e.clientX, e.clientY);
  };
  const onUp = () => { if (press) end(false); };
  const onCancel = () => end(true);
  list.addEventListener('pointerdown', onDown);
  window.addEventListener('pointermove', onMove);
  window.addEventListener('pointerup', onUp);
  window.addEventListener('pointercancel', onCancel);
  list._treeDragOff = () => {
    end(true);
    list.removeEventListener('pointerdown', onDown);
    window.removeEventListener('pointermove', onMove);
    window.removeEventListener('pointerup', onUp);
    window.removeEventListener('pointercancel', onCancel);
    list._treeDragOff = null;
    _wired.delete(list);
  };
  _wired.add(list);
}
