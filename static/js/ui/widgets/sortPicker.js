import { bindMenuDismiss } from '../window/escMenuStack.js';
import { icon as svgIcon } from './icons.js';
import { esc as _esc } from './escape.js';

const SORT_ICON = svgIcon('arrow-down-wide-narrow', { size: 13 });
const CARET = svgIcon('chevron-down', { size: 10, cls: 'memory-sort-caret' });

const SEARCH_FROM = 10;

/** Wrap `select` in the sort picker. icon(value) -> svg string ('' = none); `search` = placeholder of a filter box
 *  (long lists); `foot(value)` -> [{label, icon, run}] below the options. An option's data-count shows at its end.
 *  Returns { refresh, close, rebuild } (rebuild after the options change). */
export function sortPicker(select, { icon = null, search = '', foot = null } = {}) {
  if (!select) return null;
  if (select._sortPicker) return select._sortPicker;
  let picker = select.closest('.memory-sort-picker');
  if (!picker) {
    picker = document.createElement('div');
    picker.className = 'memory-sort-picker';
    select.parentNode.insertBefore(picker, select);
    picker.appendChild(select);
  }
  picker.style.position = 'relative';
  select.style.display = 'none';
  let btn = picker.querySelector('.memory-sort-btn');
  if (!btn) {
    btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'memory-sort-btn';
    if (select.id) btn.id = `${select.id}-btn`;
    btn.innerHTML = `<span class="memory-sort-current"><span class="memory-sort-icon-cur"></span><span class="memory-sort-label"></span></span>${CARET}`;
    picker.appendChild(btn);
  }
  btn.setAttribute('aria-haspopup', 'listbox');
  btn.setAttribute('aria-expanded', 'false');
  const name = select.getAttribute('aria-label') || select.title || '';
  if (name) btn.title = name;
  let menu = picker.querySelector('.memory-sort-menu');
  if (!menu) {
    menu = document.createElement('div');
    menu.className = 'memory-sort-menu';
    if (select.id) menu.id = `${select.id}-menu`;
    menu.hidden = true;
    picker.appendChild(menu);
  }
  const iconFor = (v) => (typeof icon === 'function' ? icon(v) : '') || '';

  const item = (o) => {
    const ic = iconFor(o.value);
    return `<button type="button" role="option" class="memory-sort-item" data-value="${_esc(o.value)}" aria-selected="false">`
      + (ic ? `<span class="memory-sort-item-icon">${ic}</span>` : '')
      + `<span class="memory-sort-item-label">${_esc(o.textContent)}</span>`
      + `${o.dataset.count ? `<span class="memory-count">${_esc(o.dataset.count)}</span>` : ''}</button>`;
  };
  const optionsHtml = () => [...select.children].map((c) => (c.tagName === 'OPTGROUP'
    ? `<div class="memory-sort-group" role="presentation">${_esc(c.label)}</div>${[...c.children].map(item).join('')}`
    : c.tagName === 'OPTION' ? item(c) : '')).join('');
  let list = menu;
  let find = null;
  let footEl = null;
  if (search || foot) {
    menu.replaceChildren();
    if (search) {
      find = document.createElement('input');
      find.type = 'search';
      find.className = 'memory-sort-find';
      find.placeholder = search;
      find.setAttribute('aria-label', search);
      find.autocomplete = 'off';
      menu.appendChild(find);
      find.addEventListener('input', () => {
        const q = find.value.trim().toLowerCase();
        list.querySelectorAll('.memory-sort-item').forEach((b) => { b.hidden = !!q && !b.textContent.toLowerCase().includes(q); });
      });
    }
    list = document.createElement('div');
    list.className = 'memory-sort-list';
    footEl = document.createElement('div');
    footEl.className = 'memory-sort-foot';
    footEl.hidden = true;
    menu.append(list, footEl);
  }
  list.setAttribute('role', 'listbox');
  if (name) list.setAttribute('aria-label', name);
  const drawFoot = () => {
    if (!footEl) return;
    const acts = foot?.(select.value) || [];
    footEl.hidden = !acts.length;
    footEl.replaceChildren(...acts.map((a) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'memory-sort-item';
      b.innerHTML = `${a.icon ? `<span class="memory-sort-item-icon">${svgIcon(a.icon, { size: 13 })}</span>` : ''}<span class="memory-sort-item-label">${_esc(a.label)}</span>`;
      b.addEventListener('click', (e) => { e.stopPropagation(); close(); a.run(); });
      return b;
    }));
  };
  let shownHtml = null;
  const rebuild = () => {
    const html = optionsHtml();
    if (html !== shownHtml) { list.innerHTML = html; shownHtml = html; }
    if (find) find.hidden = select.options.length < SEARCH_FROM;
    refresh();
  };

  const refresh = () => {
    const opt = select.selectedOptions?.[0] || select.querySelector('option');
    const v = opt ? opt.value : '';
    const iconWrap = btn.querySelector('.memory-sort-icon-cur');
    const labelEl = btn.querySelector('.memory-sort-label');
    if (iconWrap) iconWrap.innerHTML = iconFor(v) || SORT_ICON;
    if (labelEl) labelEl.textContent = opt ? opt.textContent : '';
    list.querySelectorAll('.memory-sort-item').forEach((b) => b.setAttribute('aria-selected', b.dataset.value === v ? 'true' : 'false'));
  };

  let unbind = () => {};
  const close = () => {
    if (menu.hidden) return;
    menu.hidden = true;
    btn.setAttribute('aria-expanded', 'false');
    const u = unbind; unbind = () => {}; u();
  };
  const open = () => {
    if (find) { find.value = ''; find.dispatchEvent(new Event('input')); }
    drawFoot();
    menu.hidden = false;
    btn.setAttribute('aria-expanded', 'true');
    unbind = bindMenuDismiss(menu, close, (e) => !picker.contains(e.target));
    const cur = list.querySelector('[aria-selected="true"]') || list.querySelector('.memory-sort-item');
    if (find && !find.hidden) { cur?.scrollIntoView({ block: 'nearest' }); find.focus({ preventScroll: true }); } else cur?.focus({ preventScroll: true });
  };
  btn.addEventListener('click', (e) => { e.stopPropagation(); if (menu.hidden) open(); else close(); });
  list.addEventListener('click', (e) => {
    const it = e.target.closest('.memory-sort-item');
    if (!it) return;
    e.stopPropagation();
    select.value = it.dataset.value;
    select.dispatchEvent(new Event('change', { bubbles: true }));
    refresh();
    close();
    btn.focus({ preventScroll: true });
  });
  menu.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    e.preventDefault();
    const items = [...menu.querySelectorAll('.memory-sort-item')].filter(b => !b.hidden);
    if (!items.length) return;
    const i = items.indexOf(document.activeElement);
    items[i < 0 ? (e.key === 'ArrowDown' ? 0 : items.length - 1) : (i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus();
  });
  select.addEventListener('change', refresh);
  const desc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value');
  if (desc?.set) {
    Object.defineProperty(select, 'value', {
      configurable: true,
      get() { return desc.get.call(this); },
      set(v) { desc.set.call(this, v); refresh(); },
    });
  }
  rebuild();
  select._sortPicker = { refresh, close, rebuild };
  return select._sortPicker;
}
