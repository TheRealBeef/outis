/** DOM builders shared by every panel: `el`, `btn`, `btnHtml`. Dependency-free except icons + escape. */

import { iconEl, icon } from './icons.js';
import { esc } from './escape.js';

function _apply(node, attrs) {
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === false || v == null) continue;
    if (k === 'class' || k === 'className') node.className = v;
    else if (k === 'html') node.innerHTML = v;
    else if (k === 'text') node.textContent = String(v);
    else if (k === 'style' && typeof v === 'object') Object.assign(node.style, v);
    else if (k === 'dataset' && typeof v === 'object') Object.assign(node.dataset, v);
    else if (k.startsWith('on') && typeof v === 'function') node.addEventListener(k.slice(2).toLowerCase(), v);
    else node.setAttribute(k, v === true ? '' : String(v));
  }
}

/**
 * `el('div', 'cls', 'text')`, `el('div', {class: 'x', 'data-a': 1, onClick}, child, 'text')`.
 * Second arg: class string or attrs object (`class`, `html`, `text`, `style`/`dataset` objects,
 * `onX` listeners; false/null skipped, true = empty attr). Children: nodes, strings (text), arrays.
 */
export function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  if (typeof attrs === 'string') { if (attrs) node.className = attrs; } else _apply(node, attrs);
  for (const child of children.flat(Infinity)) {
    if (child == null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

/**
 * `<button type="button">`: `btn('Save', 'my-cls', onClick, {title, icon, iconSize, attrs, disabled, span})`.
 * `icon` = icons.js name, placed before the label; `span` wraps the label in `<span>`.
 */
export function btn(label, cls = '', onClick = null, { title = '', icon: iconName = '', iconSize = 14, attrs = {}, disabled = false, span = false } = {}) {
  const b = el('button', { type: 'button', class: cls || null, title: title || null, 'aria-label': (!label && title) ? title : null, disabled, ...attrs });
  const ic = iconName ? iconEl(iconName, { size: iconSize }) : null;
  if (ic) b.append(ic);
  if (label != null && label !== '') b.append(span ? el('span', '', label) : document.createTextNode(String(label)));
  if (onClick) b.addEventListener('click', onClick);
  return b;
}

/**
 * HTML string for a shared `.btn` (02-components.css).
 * variant: '' | 'primary' | 'secondary' | 'danger' | 'ghost'; `sm`, `iconOnly` modifiers; `cls` extra classes;
 * `attrs` = pre-escaped attribute string (e.g. `data-act="x"`). Label is escaped.
 */
export function btnHtml(label, { variant = '', sm = false, iconOnly = false, icon: iconName = '', iconSize = 14, cls = '', title = '', attrs = '', disabled = false, type = 'button' } = {}) {
  const classes = ['btn'];
  if (variant) classes.push(`btn-${variant}`);
  if (sm) classes.push('btn-sm');
  if (iconOnly) classes.push('btn-icon');
  if (cls) classes.push(cls);
  const t = title ? ` title="${esc(title)}"${iconOnly ? ` aria-label="${esc(title)}"` : ''}` : '';
  const ic = iconName ? icon(iconName, { size: iconSize }) : '';
  return `<button type="${esc(type)}" class="${esc(classes.join(' '))}"${t}${attrs ? ' ' + attrs : ''}${disabled ? ' disabled' : ''}>${ic}${esc(label ?? '')}</button>`;
}
