import { orderActionMenuItems, actionMenuRank } from './actionMenuOrder.js';
import { registerEscapeLayer } from '../window/escMenuStack.js';
import { topPortalZ, Z_LAYERS } from '../window/toolWindowZOrder.js';
import { icon as svgIcon } from './icons.js';
import { esc as _esc } from './escape.js';
import { copyText } from './clipboard.js';
import { placeNear, clamp } from './placement.js';

const LONG_PRESS_MS = 500;
const LONG_PRESS_SLOP = 10;
const MENU_CLASS = 'app-context-menu';

const _registrations = [];
const _textExtras = [];
let _menu = null;
let _kbOpenedAt = 0;
let _touchOpenedAt = 0;

const ICONS = {
  cut: svgIcon('scissors', { size: 14 }),
  copy: svgIcon('copy', { size: 14 }),
  paste: svgIcon('clipboard', { size: 14 }),
  selectAll: svgIcon('square-dashed', { size: 14 }),
  chevron: svgIcon('chevron-right', { size: 12 }),
  back: svgIcon('chevron-left', { size: 14 }),
  check: svgIcon('check', { size: 14 }),
  cancel: svgIcon('x', { size: 14 }),
};


// ── Registration ────────────────────────────────────────────────

/**
 * Right-click menu for `target` (delegated selector, or one element).
 * opts: { order, longPress: false, skip: (el, ev) => bool, overText }.
 */
export function registerContextMenu(target, provider, opts = {}) {
  const reg = { target, provider, opts };
  _registrations.push(reg);
  return () => {
    const i = _registrations.indexOf(reg);
    if (i !== -1) _registrations.splice(i, 1);
  };
}

/** Extra text-menu items inside `selector`. */
export function registerTextMenuExtras(selector, provider) {
  const reg = { selector, provider };
  _textExtras.push(reg);
  return () => {
    const i = _textExtras.indexOf(reg);
    if (i !== -1) _textExtras.splice(i, 1);
  };
}

function _match(node, ev) {
  if (!(node instanceof Element)) node = node?.parentElement;
  if (!node) return null;
  let best = null;
  for (const reg of _registrations) {
    let el = null;
    if (typeof reg.target === 'string') el = node.closest(reg.target);
    else if (reg.target instanceof Element && reg.target.contains(node)) el = reg.target;
    if (!el || !el.isConnected) continue;
    try { if (reg.opts.skip && reg.opts.skip(el, ev)) continue; } catch { continue; }
    // Innermost wins.
    if (!best || best.el.contains(el)) best = { reg, el };
  }
  return best;
}

const _TEXT_INPUT_TYPES = new Set(['', 'text', 'search', 'email', 'url', 'tel', 'password', 'number']);

function _editableFor(node) {
  if (!(node instanceof Element)) node = node?.parentElement;
  if (!node) return null;
  const cm = node.closest('.cm-editor');
  if (cm) return cm.querySelector('.cm-content') || cm;
  const field = node.closest('input, textarea');
  if (field) {
    if (field.tagName === 'TEXTAREA') return field;
    return _TEXT_INPUT_TYPES.has((field.getAttribute('type') || '').toLowerCase()) ? field : null;
  }
  const ce = node.closest('[contenteditable]');
  if (ce && ce.isContentEditable) return ce;
  return null;
}

// ── Items helpers ───────────────────────────────────────────────

/** "..." dropdown as menu items clicking original nodes. */
export function itemsFromDropdown(dropdown) {
  if (!dropdown) return [];
  const items = [];
  for (const node of Array.from(dropdown.children)) {
    if (node.classList.contains('dropdown-cancel-mobile')) continue;
    if (!node.classList.contains('dropdown-item-compact')) {
      if (node.classList.contains('dropdown-divider') || !node.textContent.trim()) items.push({ separator: true });
      continue;
    }
    if (node.style.display === 'none' || node.hidden) continue;
    const labelEl = node.querySelector(':scope > span:not(.dropdown-icon):not(.dropdown-shortcut)');
    const sub = node._submenu || node.querySelector(':scope > .dropdown');
    const label = (labelEl ? labelEl.textContent : node.textContent).trim();
    if (!label) continue;
    const item = {
      label,
      icon: node.querySelector(':scope > .dropdown-icon')?.innerHTML || node.querySelector(':scope > svg')?.outerHTML || '',
      danger: node.classList.contains('dropdown-item-danger'),
      disabled: node.disabled || node.getAttribute('aria-disabled') === 'true',
      shortcut: node.querySelector(':scope > .dropdown-shortcut')?.textContent || '',
    };
    if (/^cancel$/i.test(label)) item.cancel = true;
    if (sub) item.submenu = () => itemsFromDropdown(sub);
    else item.action = () => node.click();
    items.push(item);
  }
  return items;
}

/** Inline row buttons (and labelled switches) as menu items. */
export function itemsFromButtons(root, selector = 'button, a.admin-btn-sm', { exclude = '' } = {}) {
  if (!root) return [];
  const items = [];
  const seen = new Set();
  for (const node of Array.from(root.querySelectorAll(selector))) {
    if (exclude && node.closest(exclude)) continue;
    if (node.hidden || node.closest('[hidden]') || node.offsetParent === null) {
      if (!(node.matches('input[type=checkbox]') && node.parentElement && node.parentElement.offsetParent !== null)) continue;
    }
    const isSwitch = node.matches('input[type=checkbox]');
    const text = isSwitch ? '' : (node.textContent || '').replace(/\s+/g, ' ').trim();
    let label = text || node.getAttribute('aria-label') || node.title || '';
    let closesOnly = false;
    if (/^cancel$/i.test(label)) {
      const named = (node.title || node.getAttribute('aria-label') || '').trim();
      if (node.classList.contains('lookout-pane-cancel')) label = 'Cancel change';
      else if (named && !/^cancel$/i.test(named)) label = named;
      else closesOnly = true;
    }
    if (!label || seen.has(label)) continue;
    seen.add(label);
    const danger = node.classList.contains('danger') || /^(delete|remove|revoke|forget)\b/i.test(label);
    const item = {
      label,
      icon: isSwitch ? '' : (node.querySelector('svg')?.outerHTML || ''),
      danger,
      disabled: !!node.disabled || node.getAttribute('aria-disabled') === 'true',
      action: () => node.click(),
    };
    if (isSwitch) item.checked = !!node.checked;
    if (closesOnly) item.cancel = true;
    items.push(item);
  }
  return items;
}

function _orderWithDivider(items) {
  const ordered = orderActionMenuItems(items.filter(i => !i.separator));
  const out = [];
  let added = false;
  ordered.forEach((item, index) => {
    if (!added && index > 0 && actionMenuRank(item) >= 700) {
      out.push({ separator: true });
      added = true;
    }
    out.push(item);
  });
  return out;
}

function _normalize(items) {
  const out = [];
  for (const item of items || []) {
    if (!item) continue;
    if (item.separator) {
      if (out.length && !out[out.length - 1].separator) out.push(item);
      continue;
    }
    if (item.cancel) continue;
    if (item.hidden) continue;
    out.push(item);
  }
  while (out.length && out[out.length - 1].separator) out.pop();
  return out;
}

// ── Menu rendering ──────────────────────────────────────────────

export function closeContextMenu() {
  if (_menu) _menu.close();
}

export function isContextMenuOpen() {
  return !!(_menu && _menu.el.isConnected);
}

/**
 * Show menu of `items` at (x, y). opts: { keyboard, returnFocus, order, noFocus, keepOnScroll, ignore }.
 * `ignore`: element whose pointerdown is not outside click.
 */
export function openContextMenu(items, opts = {}) {
  closeContextMenu();
  let list = opts.order ? _orderWithDivider(items) : items;
  list = _normalize(list);
  if (!list.length) return null;

  const el = document.createElement('div');
  el.className = MENU_CLASS;
  el.setAttribute('role', 'menu');
  el.tabIndex = -1;
  el.style.cssText = `position:fixed;display:block;left:0;top:-9999px;z-index:${Math.max(topPortalZ(), Z_LAYERS.DIALOG + 1)};`;
  const returnFocus = opts.returnFocus || (opts.keyboard ? document.activeElement : null);
  const returnKey = returnFocus && returnFocus.getAttribute
    ? ['data-id', 'data-session-id', 'data-uid', 'data-path', 'data-automation-id'].map(a => [a, returnFocus.getAttribute(a)]).find(([, v]) => v)
    : null;
  const state = { el, stack: [], x: opts.x || 0, y: opts.y || 0, keyboard: !!opts.keyboard, minTop: opts.minTop || 0 };

  let unregEsc = () => {};
  const onDown = (ev) => {
    if (el.contains(ev.target)) return;
    if (opts.ignore && opts.ignore.contains?.(ev.target)) return;
    state.close();
  };
  const onScroll = (ev) => { if (!opts.keepOnScroll && !el.contains(ev.target)) state.close(); };
  const onResize = () => state.close();
  state.close = () => {
    if (_menu !== state) return;
    _menu = null;
    _kbOpenedAt = 0;
    _touchOpenedAt = 0;
    unregEsc();
    document.removeEventListener('pointerdown', onDown, true);
    window.removeEventListener('scroll', onScroll, true);
    window.removeEventListener('resize', onResize);
    window.removeEventListener('blur', onResize);
    el.remove();
    let back = returnFocus;
    if (back && !back.isConnected && returnKey) {
      try { back = document.querySelector(`[${returnKey[0]}="${CSS.escape(returnKey[1])}"]`); } catch { back = null; }
    }
    if (back && back.isConnected && typeof back.focus === 'function') {
      try { back.focus({ preventScroll: true }); } catch {}
    }
  };
  el._dismiss = state.close;
  _menu = state;

  _render(state, list);
  document.body.appendChild(el);
  _place(state);
  unregEsc = registerEscapeLayer(state.close, () => _menu === state);
  setTimeout(() => {
    if (_menu !== state) return;
    document.addEventListener('pointerdown', onDown, true);
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('resize', onResize);
    window.addEventListener('blur', onResize);
  }, 0);

  el.addEventListener('keydown', (ev) => _onMenuKey(state, ev));
  el.addEventListener('contextmenu', (ev) => { if (!ev.shiftKey) ev.preventDefault(); });
  if (state.keyboard) _focusItem(state, 0);
  else if (!opts.noFocus) el.focus({ preventScroll: true });
  return el;
}

function _render(state, list, isSub = false) {
  const { el } = state;
  el.innerHTML = '';
  state.items = list;
  if (isSub) {
    const back = _row({ label: 'Back', icon: ICONS.back }, () => _back(state));
    back.classList.add('app-context-menu-back');
    el.appendChild(back);
    const div = document.createElement('div');
    div.className = 'dropdown-divider';
    div.setAttribute('role', 'separator');
    el.appendChild(div);
  }
  for (const item of list) {
    if (item.separator) {
      const div = document.createElement('div');
      div.className = 'dropdown-divider';
      div.setAttribute('role', 'separator');
      el.appendChild(div);
      continue;
    }
    if (item.hint) {
      const note = document.createElement('div');
      note.className = 'app-context-menu-hint';
      note.setAttribute('role', 'note');
      note.textContent = String(item.label || '');
      el.appendChild(note);
      continue;
    }
    el.appendChild(_row(item, () => _activate(state, item)));
  }
  const cancel = _row({ label: 'Cancel', icon: ICONS.cancel }, () => state.close());
  cancel.classList.add('dropdown-cancel-mobile');
  el.appendChild(cancel);
}

function _row(item, onClick) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.setAttribute('role', 'menuitem');
  btn.className = 'dropdown-item-compact' + (item.danger ? ' dropdown-item-danger' : '');
  if (item.disabled) { btn.disabled = true; btn.setAttribute('aria-disabled', 'true'); }
  if (item.checked) btn.setAttribute('aria-checked', 'true');
  const icon = item.checked ? ICONS.check : (item.icon || '');
  btn.innerHTML = `<span class="dropdown-icon">${icon}</span><span class="app-context-menu-label">${_esc(item.label)}</span>`
    + (item.shortcut ? `<span class="dropdown-shortcut">${_esc(item.shortcut)}</span>` : '')
    + (item.submenu ? `<span class="app-context-menu-sub">${ICONS.chevron}</span>` : '');
  if (item.submenu) btn.setAttribute('aria-haspopup', 'menu');
  if (item.title) btn.title = item.title;
  else if (String(item.label || '').length > 32) btn.title = String(item.label);
  btn.addEventListener('click', (ev) => { ev.stopPropagation(); ev.preventDefault(); if (!btn.disabled) onClick(); });
  return btn;
}

async function _activate(state, item) {
  if (item.disabled) return;
  if (item.submenu) {
    let sub = typeof item.submenu === 'function' ? item.submenu() : item.submenu;
    if (sub && typeof sub.then === 'function') sub = await sub;
    if (_menu !== state) return;
    sub = _normalize(sub);
    if (!sub.length) return;
    state.stack.push(state.items);
    _render(state, sub, true);
    _place(state);
    _focusItem(state, 1);
    return;
  }
  state.close();
  try {
    const r = item.action?.();
    if (r && typeof r.catch === 'function') r.catch(e => console.error('context menu action failed', e));
  } catch (e) { console.error('context menu action failed', e); }
}

function _back(state) {
  const prev = state.stack.pop();
  if (!prev) return;
  _render(state, prev, state.stack.length > 0);
  _place(state);
  _focusItem(state, 0);
}

function _place(state) {
  const { el } = state;
  const minTop = state.minTop || 0;
  el.style.maxHeight = '';
  el._placeCapped = false;
  el.style.overflowY = 'auto';
  placeNear({ x: state.x, y: state.y }, el, { ceiling: minTop || undefined, capHeight: 'viewport' });
}

function _buttons(state) {
  return Array.from(state.el.querySelectorAll(':scope > button.dropdown-item-compact'))
    .filter(b => !b.disabled && b.offsetParent !== null);
}

function _focusItem(state, index) {
  const btns = _buttons(state);
  if (!btns.length) return;
  btns[clamp(index, 0, btns.length - 1)].focus({ preventScroll: false });
}

function _onMenuKey(state, ev) {
  const btns = _buttons(state);
  const i = btns.indexOf(document.activeElement);
  const k = ev.key;
  if (k === 'ArrowDown' || k === 'ArrowUp') {
    ev.preventDefault();
    const n = btns.length;
    if (!n) return;
    const next = i === -1 ? (k === 'ArrowDown' ? 0 : n - 1) : (i + (k === 'ArrowDown' ? 1 : n - 1)) % n;
    btns[next].focus();
  } else if (k === 'Home' || k === 'End') {
    ev.preventDefault();
    btns[k === 'Home' ? 0 : btns.length - 1]?.focus();
  } else if (k === 'Enter' || k === ' ') {
    ev.preventDefault();
    if (i !== -1) btns[i].click();
  } else if (k === 'ArrowRight') {
    if (i !== -1 && btns[i].getAttribute('aria-haspopup') === 'menu') { ev.preventDefault(); btns[i].click(); }
  } else if (k === 'ArrowLeft') {
    if (state.stack.length) { ev.preventDefault(); _back(state); }
  } else if (k === 'Escape') {
    ev.preventDefault();
    ev.stopPropagation();
    if (state.stack.length) _back(state);
    else state.close();
  } else if (k === 'Tab') {
    ev.preventDefault();
    state.close();
  }
}

// ── Text menu ───────────────────────────────────────────────────

function _readonly(el) {
  if (el.matches?.('input, textarea')) return el.readOnly || el.disabled;
  return !el.isContentEditable;
}

const _SELECTABLE_INPUT_TYPES = new Set(['text', 'search', 'url', 'tel', 'password']);
function _supportsSelection(el) {
  if (el.matches?.('textarea')) return true;
  if (!el.matches?.('input')) return false;
  return _SELECTABLE_INPUT_TYPES.has(String(el.type || 'text').toLowerCase());
}

function _snapshot(el) {
  if (el.matches('input, textarea')) {
    if (!_supportsSelection(el)) return { field: true, start: null, end: null, text: '', noSelection: true };
    let start = null;
    let end = null;
    try { start = el.selectionStart; end = el.selectionEnd; } catch {}
    const text = start != null && end != null ? el.value.slice(start, end) : '';
    return { field: true, start, end, text };
  }
  const sel = window.getSelection();
  const range = sel && sel.rangeCount && el.contains(sel.anchorNode) ? sel.getRangeAt(0).cloneRange() : null;
  return { field: false, range, text: range ? range.toString() : '' };
}

function _restore(el, snap) {
  try { el.focus({ preventScroll: true }); } catch {}
  if (snap.field) {
    try { if (snap.start != null) el.setSelectionRange(snap.start, snap.end); } catch {}
  } else if (snap.range) {
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(snap.range);
  }
}

async function _writeClipboard(text) {
  try { return await copyText(text); } catch { return false; }
}

function _insertText(el, snap, text) {
  _restore(el, snap);
  let ok = false;
  try { ok = document.execCommand('insertText', false, text); } catch {}
  if (!ok && snap.field) {
    if (snap.noSelection) {
      try { el.value = text; } catch {}
    } else {
      const start = snap.start ?? el.value.length;
      const end = snap.end ?? start;
      try { el.setRangeText(text, start, end, 'end'); } catch { try { el.value = el.value + text; } catch {} }
    }
    el.dispatchEvent(new Event('input', { bubbles: true }));
  }
}

function _textItems(el) {
  const snap = _snapshot(el);
  const ro = _readonly(el);
  const hasSel = !!snap.text;
  const isPassword = el.matches?.('input[type=password]');
  const noSel = !!snap.noSelection;
  const items = [
    { label: 'Cut', icon: ICONS.cut, disabled: ro || !hasSel || isPassword || noSel, action: async () => {
      _restore(el, snap);
      await _writeClipboard(snap.text);
      _insertText(el, snap, '');
    } },
    { label: 'Copy', icon: ICONS.copy, disabled: !hasSel || isPassword || noSel, action: async () => {
      _restore(el, snap);
      await _writeClipboard(snap.text);
    } },
    { label: 'Paste', icon: ICONS.paste, disabled: ro, action: async () => {
      let text = null;
      try { text = await navigator.clipboard.readText(); } catch {}
      if (text == null) {
        _restore(el, snap);
        window.uiModule?.showToast?.('The browser blocked reading the clipboard. Press Ctrl+V to paste.');
        return;
      }
      _insertText(el, snap, text);
    } },
    { label: 'Select all', icon: ICONS.selectAll, action: () => {
      try { el.focus({ preventScroll: true }); } catch {}
      if (el.matches('input, textarea')) { try { el.select(); } catch {} }
      else {
        const range = document.createRange();
        range.selectNodeContents(el);
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(range);
        try { document.execCommand('selectAll'); } catch {}
      }
    } },
  ];
  const extras = [];
  for (const reg of _textExtras) {
    if (!el.closest(reg.selector)) continue;
    try {
      const more = reg.provider(el, { text: snap.text, readonly: ro });
      if (more && more.length) extras.push(...more);
    } catch (e) { console.error('text menu extras failed', e); }
  }
  if (extras.length) items.push({ separator: true }, ...extras);
  const textLike = el.isContentEditable || el.matches?.('textarea, input[type=text], input[type=search], input:not([type])');
  if (!ro && textLike && el.spellcheck) {
    items.push({ separator: true }, { hint: true, label: 'Spelling suggestions: Shift+right-click' });
  }
  return items;
}

// ── Openers ─────────────────────────────────────────────────────

async function _openFor(match, ev, pos, keyboard, fallback = null) {
  let items;
  try { items = match.reg.provider(match.el, ev); } catch (e) { console.error('context menu provider failed', e); return; }
  if (items && typeof items.then === 'function') {
    try { items = await items; } catch (e) { console.error('context menu provider failed', e); return; }
  }
  if ((!items || !items.length) && fallback) { openContextMenu(_textItems(fallback), { x: pos.x, y: pos.y, keyboard }); return; }
  if (!items || !items.length) return;
  openContextMenu(items, { x: pos.x, y: pos.y, keyboard, order: !!match.reg.opts.order });
}

function _anchorPos(el) {
  const r = el.getBoundingClientRect();
  return { x: Math.round(r.left + Math.min(24, r.width / 2)), y: Math.round(r.top + Math.min(r.height, 32)) };
}

function _caretPos(el) {
  const sel = window.getSelection();
  if (!el.matches('input, textarea') && sel && sel.rangeCount && el.contains(sel.anchorNode)) {
    const r = sel.getRangeAt(0).getBoundingClientRect();
    if (r.width || r.height) return { x: Math.round(r.left), y: Math.round(r.bottom + 4) };
  }
  return _anchorPos(el);
}

function _onContextMenu(ev) {
  if (ev.shiftKey) return;
  if (_menu && _menu.el.contains(ev.target)) { ev.preventDefault(); return; }
  if (_menu && (Date.now() - _kbOpenedAt < 800 || Date.now() - _touchOpenedAt < 800)) { ev.preventDefault(); return; }
  const match = _match(ev.target, ev);
  // overText wins over text menu.
  const textHost = _editableFor(ev.target);
  const editable = match?.reg.opts.overText ? null : textHost;
  if (editable) {
    ev.preventDefault();
    openContextMenu(_textItems(editable), { x: ev.clientX, y: ev.clientY });
    return;
  }
  if (!match) return;
  ev.preventDefault();
  _openFor(match, ev, { x: ev.clientX, y: ev.clientY }, false, match.reg.opts.overText ? textHost : null);
}

function _onKeyDown(ev) {
  const isMenuKey = ev.key === 'ContextMenu' || (ev.shiftKey && ev.key === 'F10');
  if (!isMenuKey || ev.ctrlKey || ev.altKey || ev.metaKey) return;
  if (_menu && _menu.el.contains(document.activeElement)) return;
  const active = document.activeElement;
  if (!active || active === document.body) return;
  const editable = _editableFor(active);
  if (editable) {
    ev.preventDefault();
    closeContextMenu();
    _kbOpenedAt = Date.now();
    openContextMenu(_textItems(editable), { ..._caretPos(editable), keyboard: true });
    return;
  }
  const match = _match(active, ev);
  if (!match) return;
  ev.preventDefault();
  closeContextMenu();
  _kbOpenedAt = Date.now();
  _openFor(match, ev, _anchorPos(active === match.el ? match.el : active), true);
}

let _press = null;
function _cancelPress() {
  if (_press) { clearTimeout(_press.timer); _press = null; }
}
function _onTouchStart(ev) {
  _cancelPress();
  if (ev.touches.length !== 1) return;
  const t = ev.touches[0];
  const target = ev.target;
  const match = _match(target, ev);
  if (_editableFor(target) && !match?.reg.opts.overText) return;
  if (target instanceof Element && target.closest('.item-drag-handle, .drag-handle')) return;
  if (document.body.classList.contains('rearrange-mode')) return;
  if (!match || match.reg.opts.longPress === false) return;
  _press = {
    x: t.clientX, y: t.clientY,
    timer: setTimeout(() => {
      const p = _press;
      _press = null;
      if (!p) return;
      closeContextMenu();
      _touchOpenedAt = Date.now();
      if (navigator.vibrate) { try { navigator.vibrate(30); } catch {} }
      _swallowNextClick();
      _openFor(match, ev, { x: p.x, y: p.y }, false);
    }, LONG_PRESS_MS),
  };
}
function _onTouchMove(ev) {
  if (!_press) return;
  const t = ev.touches[0];
  if (!t || Math.abs(t.clientX - _press.x) > LONG_PRESS_SLOP || Math.abs(t.clientY - _press.y) > LONG_PRESS_SLOP) _cancelPress();
}
function _swallowNextClick() {
  const until = Date.now() + 900;
  const swallow = (e) => {
    document.removeEventListener('click', swallow, true);
    if (Date.now() < until) { e.preventDefault(); e.stopPropagation(); }
  };
  document.addEventListener('click', swallow, true);
  setTimeout(() => document.removeEventListener('click', swallow, true), 1000);
}

if (typeof document !== 'undefined' && !window.__odyContextMenuInstalled) {
  window.__odyContextMenuInstalled = true;
  document.addEventListener('contextmenu', _onContextMenu);
  document.addEventListener('keydown', _onKeyDown);
  document.addEventListener('touchstart', _onTouchStart, { passive: true });
  document.addEventListener('touchmove', _onTouchMove, { passive: true });
  document.addEventListener('touchend', _cancelPress, { passive: true });
  document.addEventListener('touchcancel', _cancelPress, { passive: true });
}

const contextMenu = {
  register: registerContextMenu,
  registerTextExtras: registerTextMenuExtras,
  open: openContextMenu,
  close: closeContextMenu,
  isOpen: isContextMenuOpen,
  itemsFromDropdown,
  itemsFromButtons,
  selectors: () => _registrations.map(r => (typeof r.target === 'string' ? r.target : null)).filter(Boolean),
  icons: ICONS,
};
if (typeof window !== 'undefined') window.contextMenu = contextMenu;
export default contextMenu;
