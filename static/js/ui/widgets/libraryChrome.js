import { registerMenuDismiss } from '../window/escMenuStack.js';
import { topPortalZ } from '../window/toolWindowZOrder.js';
import { icon as drawIcon } from './icons.js';
import { esc as _esc } from './escape.js';
import { placeNear } from './placement.js';

const _svg = (name, size = 14) => drawIcon(name, { size });
let _moreSeq = 0;
const CHEV_DOWN = _svg('chevron-down', 12);
const CLOSE_X = _svg('x', 10);
export const MORE_ICON = _svg('ellipsis', 14);

/** Empty-state icons (tab icons, larger). */
export const EMPTY_ICONS = {
  chats: 'message-square',
  documents: 'file-text',
  wiki: 'book-open-text',
  graph: 'waypoints',
  archive: 'archive',
  trash: 'trash-2',
  search: 'search',
  error: 'circle-alert',
  offline: 'wifi-off',
  image: 'image',
  album: 'images',
  mail: 'mail',
  messages: 'message-square-text',
  calendar: 'calendar-days',
  tasks: 'square-check-big',
  people: 'users',
  automation: 'clock-repeat',
  memory: 'brain',
  notes: 'pencil-line',
  models: 'cpu',
  research: 'microscope',
  window: 'app-window',
};

// ── empty states ────────────────────────────────────────────────

/** Library tab empty state: {icon, text, action: {label, onClick}}. Returns .doclib-empty element. */
export function emptyState({ icon = 'documents', text = '', action = null, className = '', compact = false } = {}) {
  const el = document.createElement('div');
  el.className = `doclib-empty lib-empty ${compact ? 'lib-empty-compact ' : ''}${className}`.trim();
  const showIcon = icon !== null && !compact;
  el.innerHTML = (showIcon ? `<span class="lib-empty-icon">${_svg(EMPTY_ICONS[icon] || EMPTY_ICONS.documents, 28)}</span>` : '')
    + `<span class="lib-empty-text">${_esc(text)}</span>`;
  if (action && action.label) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'memory-toolbar-btn lib-empty-action';
    btn.textContent = action.label;
    btn.addEventListener('click', (e) => { e.preventDefault(); action.onClick?.(e); });
    el.appendChild(btn);
  }
  return el;
}

/** Replace `host` content with empty state. */
export function renderEmpty(host, opts) {
  if (!host) return null;
  const el = emptyState(opts);
  host.replaceChildren(el);
  return el;
}


/** Tablist semantics, keyboard, overflow for every window's `.lib-tabs > .lib-tab` strip. Returns {sync()}: call
 * after active tab changes. */
export const TAB_STRIP_CLASS = 'lib-tabs';
export const TAB_CLASS = 'lib-tab';
export function enhanceTabStrip(strip, { tabSelector = `.${TAB_CLASS}`, label = 'Sections' } = {}) {
  if (!strip || strip._libStrip) return strip?._libStrip;
  const tabs = () => [...strip.querySelectorAll(tabSelector)].filter(t => !t.classList.contains('tab-ovf-more'));
  strip.setAttribute('role', 'tablist');
  strip.setAttribute('aria-label', label);
  const wrap = document.createElement('div');
  wrap.className = 'lib-tabs-wrap';
  strip.parentNode.insertBefore(wrap, strip);
  wrap.appendChild(strip);
  const fit = fitTabRow(strip, { items: tabSelector, moreClass: TAB_CLASS, label: `More ${String(label).toLowerCase()}` });
  if (fit?.more) {
    fit.more.id = fit.more.id || `tab-ovf-more-${++_moreSeq}`;
    wrap.setAttribute('aria-owns', fit.more.id);
  }
  const edges = () => { fit?.layout(); };
  const sync = () => {
    const all = tabs();
    all.forEach((t) => {
      const on = t.classList.contains('active');
      const name = _itemLabel(t);
      if (name && (!t.title || t.dataset.tabAutoTitle === t.title)) { t.title = name; t.dataset.tabAutoTitle = name; }
      if (name && (!t.hasAttribute('aria-label') || t.dataset.tabAutoLabel === t.getAttribute('aria-label'))) {
        t.setAttribute('aria-label', name);
        t.dataset.tabAutoLabel = name;
      }
      t.setAttribute('role', 'tab');
      t.setAttribute('aria-selected', on ? 'true' : 'false');
      t.tabIndex = on ? 0 : -1;
      const panelId = t.getAttribute('aria-controls');
      if (panelId) document.getElementById(panelId)?.setAttribute('role', 'tabpanel');
    });
    edges();
  };
  strip.addEventListener('keydown', (e) => {
    const all = tabs().filter(t => !t.hidden);
    const i = all.indexOf(document.activeElement);
    if (i < 0) return;
    let j = null;
    if (e.key === 'ArrowRight') j = (i + 1) % all.length;
    else if (e.key === 'ArrowLeft') j = (i - 1 + all.length) % all.length;
    else if (e.key === 'Home') j = 0;
    else if (e.key === 'End') j = all.length - 1;
    if (j === null) return;
    e.preventDefault();
    all[j].click();
    fit?.layout();
    all[j].focus();
  });
  strip._libStrip = { sync, edges, wrap };
  sync();
  return strip._libStrip;
}


function _closeMenus() {
  document.querySelectorAll('body > .lib-ovf-menu').forEach(m => m._close?.());
}

function _itemLabel(btn) {
  let text = (btn.querySelector(`span:not(.dropdown-icon):not(${_COUNT_SEL.replace(/, /g, '):not(')})`)?.textContent || '').trim();
  if (!text) {
    const clone = btn.cloneNode(true);
    clone.querySelectorAll(`svg, ${_COUNT_SEL}`).forEach(n => n.remove());
    text = clone.textContent.replace(/\s+/g, ' ').trim();
  }
  return text || btn.getAttribute('aria-label') || btn.title || '';
}

const _COUNT_SEL = 'strong, .memory-count';
function _chipParts(src, removeSel) {
  const clone = src.cloneNode(true);
  clone.querySelectorAll(`[aria-hidden="true"], svg${removeSel ? `, ${removeSel}` : ''}`).forEach(n => n.remove());
  const countEl = clone.querySelector(_COUNT_SEL);
  const count = countEl ? countEl.textContent.trim() : '';
  countEl?.remove();
  let text = clone.textContent.replace(/\s+/g, ' ').trim();
  if (text.length <= 1 && src.title) text = `${text} ${src.title}`.trim();
  return { text: text || src.getAttribute('aria-label') || src.title || '', count };
}

/** Menus over this size get type-to-filter field. */
export const OVF_FILTER_MIN = 8;

function _pressedBy(more, e) {
  if (e && e.detail === 0) return 'keyboard';
  const t = (e && e.pointerType) || more._ovfPointer || '';
  return t === 'touch' || t === 'pen' ? 'touch' : 'mouse';
}
function _trackPointer(more) {
  more.addEventListener('pointerdown', (e) => { more._ovfPointer = e.pointerType || ''; });
}

function _openMenu(bar, more, via = 'keyboard') {
  _closeMenus();
  const fit = bar._tabFit || null;
  const hidden = fit ? fit.hidden() : [...bar.querySelectorAll(':scope > .lib-ovf-hidden')];
  if (!hidden.length) return;
  const menu = document.createElement('div');
  menu.className = 'lib-ovf-menu';
  menu.setAttribute('role', 'menu');
  if (fit?.label) menu.setAttribute('aria-label', fit.label);
  const chip = !!fit?.chips;
  for (const src of hidden) {
    const item = document.createElement('button');
    item.type = 'button';
    item.className = 'dropdown-item-compact lib-ovf-item';
    const checkable = src.hasAttribute('aria-pressed') || !!fit?.checkable;
    item.setAttribute('role', checkable ? 'menuitemcheckbox' : 'menuitem');
    if (checkable) item.setAttribute('aria-checked', fit?.checkable ? String(!!fit.isActive(src)) : src.getAttribute('aria-pressed'));
    item.classList.toggle('active', src.classList.contains('active') || (chip && !!fit.isActive(src)));
    item.disabled = !!src.disabled;
    item.dataset.for = src.dataset.libKey || '';
    if (chip) {
      const { text, count } = _chipParts(src, fit.removeSel);
      item.innerHTML = `<span class="lib-ovf-text">${_esc(text)}</span>${count ? `<span class="lib-ovf-count">${_esc(count)}</span>` : ''}`;
      item.dataset.filterText = text.toLowerCase();
    } else {
      const svg = src.querySelector('svg');
      item.innerHTML = `<span class="dropdown-icon">${svg ? svg.outerHTML : ''}</span><span>${_esc(_itemLabel(src))}</span>`;
      item.dataset.filterText = _itemLabel(src).toLowerCase();
    }
    if (src.title) item.title = src.title;
    if (fit && !checkable && fit.isActive(src)) item.setAttribute('aria-current', 'true');
    const after = () => {
      if (!fit) return;
      fit.layout(true);
      const target = src.isConnected ? src : fit.items().find(fit.isActive);
      const to = target && target.getClientRects().length ? target : more;
      try { to.focus({ preventScroll: true }); } catch (_) { /* gone */ }
    };
    item.addEventListener('click', (e) => {
      e.stopPropagation();
      close();
      src.click();
      after();
    });
    const rm = fit?.removeSel ? src.querySelector(fit.removeSel) : null;
    if (rm) {
      const row = document.createElement('div');
      row.className = 'lib-ovf-row';
      const x = document.createElement('button');
      x.type = 'button';
      x.className = 'lib-ovf-x';
      x.tabIndex = -1;
      const name = `${rm.getAttribute('aria-label') || rm.title || 'Remove'}: ${item.dataset.filterText}`;
      x.title = name;
      x.setAttribute('aria-label', name);
      x.innerHTML = CLOSE_X;
      const remove = (e) => { e.preventDefault(); e.stopPropagation(); close(); rm.click(); after(); };
      x.addEventListener('click', remove);
      item.addEventListener('keydown', (e) => { if (e.key === 'Delete' || e.key === 'Backspace') remove(e); });
      item.setAttribute('aria-keyshortcuts', 'Delete');
      row.append(item, x);
      row.dataset.filterText = item.dataset.filterText;
      menu.appendChild(row);
    } else {
      menu.appendChild(item);
    }
  }
  let filter = null;
  if (hidden.length > OVF_FILTER_MIN) {
    filter = document.createElement('input');
    filter.type = 'text';
    filter.className = 'memory-search-input lib-ovf-filter';
    filter.placeholder = 'Filter…';
    filter.setAttribute('aria-label', 'Filter the list');
    filter.autocomplete = 'off';
    menu.prepend(filter);
    filter.addEventListener('input', () => {
      const q = filter.value.trim().toLowerCase();
      [...menu.children].forEach(el => {
        if (el === filter) return;
        el.hidden = !!q && !(el.dataset.filterText || '').includes(q);
      });
    });
    filter.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' || e.key === 'Enter') {
        const first = _visibleItems()[0];
        if (!first) return;
        e.preventDefault();
        e.stopPropagation();
        if (e.key === 'Enter') first.click(); else first.focus();
      }
    });
  }
  document.body.appendChild(menu);
  menu.style.zIndex = String(topPortalZ() + 2);
  placeNear(more, menu, { align: 'end', capHeight: true });
  more.setAttribute('aria-expanded', 'true');
  let unreg = () => {};
  const onDoc = (e) => { if (!menu.contains(e.target) && e.target !== more && !more.contains(e.target)) close(); };
  const gone = () => !more.isConnected || !bar.isConnected || more.hidden
    || more.offsetParent === null || !more.getClientRects().length;
  let watchQueued = false;
  const watch = new MutationObserver(() => {
    if (watchQueued) return;
    watchQueued = true;
    requestAnimationFrame(() => { watchQueued = false; if (menu.isConnected && gone()) close(); });
  });
  watch.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['class', 'style', 'hidden'] });
  function close() {
    unreg(); unreg = () => {};
    watch.disconnect();
    document.removeEventListener('mousedown', onDoc, true);
    menu.remove();
    more.setAttribute('aria-expanded', 'false');
  }
  function _visibleItems() {
    return [...menu.querySelectorAll('.lib-ovf-item:not(:disabled)')].filter(el => el.getClientRects().length);
  }
  menu._close = close;
  menu._bar = bar;
  menu.addEventListener('keydown', (e) => {
    const items = _visibleItems();
    const i = items.indexOf(document.activeElement);
    if (e.key === 'ArrowDown') { e.preventDefault(); items[(i + 1) % items.length]?.focus(); }
    else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (filter && i <= 0) filter.focus();
      else items[(i - 1 + items.length) % items.length]?.focus();
    }
    else if (e.key === 'Home' && e.target !== filter) { e.preventDefault(); items[0]?.focus(); }
    else if (e.key === 'End' && e.target !== filter) { e.preventDefault(); items[items.length - 1]?.focus(); }
    else if (e.key === 'Tab') close();
    else if (filter && e.target !== filter && e.key.length === 1 && e.key !== ' ' && !e.ctrlKey && !e.metaKey && !e.altKey) {
      e.preventDefault();
      filter.focus();
      filter.value += e.key;
      filter.dispatchEvent(new Event('input'));
    }
  });
  document.addEventListener('mousedown', onDoc, true);
  unreg = registerMenuDismiss(() => { close(); more.focus(); });
  if (via === 'touch') {
    menu.tabIndex = -1;
    try { menu.focus({ preventScroll: true }); } catch (_) { /* gone */ }
  } else {
    (filter || menu.querySelector('.lib-ovf-item:not(:disabled)'))?.focus();
  }
}

/** Keep `bar` on one row; unfit buttons (from end, not [data-lib-keep]) and [data-lib-menu] ones go to "…" menu. Returns {layout()}. */
export function fitToolbar(bar, { label = 'More actions' } = {}) {
  if (!bar || bar._libFit) return bar?._libFit;
  bar.classList.add('lib-fit');
  const more = document.createElement('button');
  more.type = 'button';
  more.className = 'memory-toolbar-btn lib-ovf-btn';
  more.dataset.libKeep = '';
  more.title = label;
  more.setAttribute('aria-label', label);
  more.setAttribute('aria-haspopup', 'menu');
  more.setAttribute('aria-expanded', 'false');
  more.innerHTML = MORE_ICON;
  more.hidden = true;
  bar.appendChild(more);
  _trackPointer(more);
  more.addEventListener('click', (e) => {
    e.stopPropagation();
    if (more.getAttribute('aria-expanded') === 'true') _closeMenus();
    else _openMenu(bar, more, _pressedBy(more, e));
  });
  const candidates = () => [...bar.children].filter(el => el !== more && !el.hasAttribute('data-lib-keep')
    && el.tagName !== 'INPUT' && !el.hidden && !el.classList.contains('lib-ovf-gap'));
  let busy = false;
  const overflows = () => {
    const cs = getComputedStyle(bar);
    const r = bar.getBoundingClientRect();
    const right = r.right - (parseFloat(cs.paddingRight) || 0) + 1;
    const shown = [...bar.children].filter(el => el.offsetParent !== null);
    if (shown.some(el => el.getBoundingClientRect().right > right)) return true;
    if (cs.flexWrap === 'nowrap') return false;
    const inner = bar.clientWidth - (parseFloat(cs.paddingLeft) || 0) - (parseFloat(cs.paddingRight) || 0) - 1;
    const line = shown.map(el => el.getBoundingClientRect()).filter(b => b.width < inner);
    if (!line.length) return false;
    const top = Math.min(...line.map(b => b.top));
    return line.some(b => b.top >= top + b.height / 2);
  };
  const layout = () => {
    if (busy || !bar.isConnected) return;
    busy = true;
    const before = [...bar.querySelectorAll(':scope > .lib-ovf-hidden')];
    try {
      bar.querySelectorAll(':scope > .lib-ovf-hidden').forEach(el => el.classList.remove('lib-ovf-hidden'));
      more.hidden = true;
      const menuOnly = [...bar.querySelectorAll(':scope > [data-lib-menu]:not([hidden])')];
      menuOnly.forEach(el => el.classList.add('lib-ovf-hidden'));
      if (menuOnly.length) more.hidden = false;
      if (!bar.clientWidth || !overflows()) return;
      more.hidden = false;
      const list = candidates();
      for (let i = list.length - 1; i >= 0 && overflows(); i--) {
        list[i].classList.add('lib-ovf-hidden');
      }
    } finally {
      busy = false;
      const after = [...bar.querySelectorAll(':scope > .lib-ovf-hidden')];
      if (after.length !== before.length || after.some((el, i) => el !== before[i])) {
        document.querySelectorAll('body > .lib-ovf-menu').forEach(m => { if (m._bar === bar) m._close?.(); });
      }
    }
  };
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(() => layout()).observe(bar);
  bar._libFit = { layout, more };
  requestAnimationFrame(layout);
  return bar._libFit;
}

/** Tab / chip row overflow into "More" dropdown; active item stays. Options: items, moreClass, label,
 * isActive(el), chips, checkable, removeSel. Returns {layout(force), more, hidden(), items(), isActive}. */
export function fitTabRow(row, { items = null, moreClass = '', label = 'More', isActive = null,
  chips = false, checkable = false, removeSel = '' } = {}) {
  if (!row) return null;
  if (row._tabFit) return row._tabFit;
  const more = document.createElement('button');
  more.type = 'button';
  more.className = `${moreClass} tab-ovf-more`.trim();
  more.dataset.libKeep = '';
  more.title = label;
  more.setAttribute('aria-label', label);
  more.setAttribute('aria-haspopup', 'menu');
  more.setAttribute('aria-expanded', 'false');
  more.innerHTML = `<span class="tab-ovf-label">More</span>${CHEV_DOWN}`;
  more.hidden = true;
  _trackPointer(more);
  more.addEventListener('click', (e) => {
    e.stopPropagation();
    if (more.getAttribute('aria-expanded') === 'true') _closeMenus();
    else _openMenu(row, more, _pressedBy(more, e));
  });
  more.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown' && more.getAttribute('aria-expanded') !== 'true') {
      e.preventDefault();
      e.stopPropagation();
      _openMenu(row, more, 'keyboard');
    } else if (e.key === 'ArrowLeft') {
      const last = all().filter(el => shown(el) && !el.hidden && !el.disabled).pop();
      if (!last) return;
      e.preventDefault();
      e.stopPropagation();
      if (last.getAttribute('role') === 'tab' && !active(last)) last.click();
      try { last.focus({ preventScroll: true }); } catch (_) { /* gone */ }
    }
  });
  row.classList.add('tab-ovf');
  const active = isActive || (el => el.classList.contains('active') || el.getAttribute('aria-selected') === 'true'
    || el.getAttribute('aria-pressed') === 'true');
  const all = () => (items ? [...row.querySelectorAll(items)] : [...row.children])
    .filter(el => el !== more && !el.hasAttribute('data-lib-keep') && el.tagName !== 'INPUT');
  const hidden = () => all().filter(el => el.classList.contains('lib-ovf-hidden'));
  const shown = (el) => el.getClientRects().length > 0;
  const oneLine = () => {
    const cs = getComputedStyle(row);
    return (cs.display === 'flex' || cs.display === 'inline-flex') && cs.flexDirection.startsWith('row')
      && cs.flexWrap === 'nowrap';
  };
  const overflows = () => {
    const r = row.getBoundingClientRect();
    const right = r.right - (parseFloat(getComputedStyle(row).paddingRight) || 0) + 1;
    return [...all(), more].some(el => shown(el) && el.getBoundingClientRect().right > right);
  };
  let busy = false;
  let mo = null;
  let lastSig = null;
  const sig = () => `${row.clientWidth}|${row.scrollWidth}|${oneLine()}|`
    + all().map(el => `${active(el) ? '*' : ''}${el.hidden ? 'h' : ''}${el.classList.contains('lib-ovf-hidden') ? 'x' : ''}${el.textContent.length}`).join(',');
  let moreIn = false;
  const seps = () => [...row.querySelectorAll(':scope > .tab-ovf-sep')];
  const layout = (force = false) => {
    if (busy || !row.isConnected) return;
    if (force !== true && lastSig !== null && sig() === lastSig && (more.parentNode === row) === moreIn) return;
    busy = true;
    const before = hidden();
    try {
      more.remove();
      moreIn = false;
      row.querySelectorAll('.lib-ovf-hidden').forEach(el => el.classList.remove('lib-ovf-hidden'));
      more.hidden = true;
      more.classList.remove('active');
      row.classList.remove('tab-ovf-on');
      if (!row.clientWidth || !oneLine()) return;
      row.scrollLeft = 0;
      if (!overflows()) return;
      row.appendChild(more);
      moreIn = true;
      more.hidden = false;
      row.classList.add('tab-ovf-on');
      const list = all().filter(shown);
      for (let i = list.length - 1; i >= 0 && overflows(); i--) {
        if (!active(list[i])) list[i].classList.add('lib-ovf-hidden');
      }
      const first = list.find(active);
      for (let i = list.length - 1; i >= 0 && overflows(); i--) {
        if (list[i] !== first && active(list[i])) list[i].classList.add('lib-ovf-hidden');
      }
      const kids = [...row.children];
      seps().forEach((sep) => {
        const at = kids.indexOf(sep);
        const vis = el => el !== more && !el.classList.contains('tab-ovf-sep') && shown(el);
        if (!kids.slice(0, at).some(vis) || !kids.slice(at + 1).some(vis)) sep.classList.add('lib-ovf-hidden');
      });
      const picked = hidden().filter(active).length;
      more.classList.toggle('active', picked > 0);
      const n = hidden().length;
      more.setAttribute('aria-label', `${label}: ${n} more${picked ? `, ${picked} picked` : ''}`);
    } finally {
      busy = false;
      lastSig = row.isConnected ? sig() : null;
      const after = hidden();
      if (after.length !== before.length || after.some((el, i) => el !== before[i])) {
        document.querySelectorAll('body > .lib-ovf-menu').forEach(m => { if (m._bar === row) m._close?.(); });
      }
      mo?.takeRecords();
    }
  };
  let queued = false;
  const schedule = () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; layout(); });
  };
  if (typeof ResizeObserver !== 'undefined') new ResizeObserver(schedule).observe(row);
  if (typeof MutationObserver !== 'undefined') {
    mo = new MutationObserver(schedule);
    mo.observe(row, { childList: true, subtree: true, characterData: true, attributes: true,
      attributeFilter: ['class', 'hidden', 'aria-selected', 'aria-pressed', 'style'] });
  }
  row._tabFit = { layout, more, hidden, items: all, isActive: active, label, chips, checkable, removeSel };
  requestAnimationFrame(layout);
  return row._tabFit;
}

const libraryChrome = { enhanceTabStrip, fitToolbar, fitTabRow, emptyState, renderEmpty, EMPTY_ICONS, MORE_ICON };
export default libraryChrome;
