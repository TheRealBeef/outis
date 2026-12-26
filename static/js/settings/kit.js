import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { onSettingsChanged } from './bus.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import Storage from '../ui/boot/storage.js';
import { el } from '../ui/widgets/dom.js';
import { apiJson } from '../ui/boot/http.js';

export const ICONS = Object.freeze({
  info: svgIcon('info', { size: 12 }),
  reset: svgIcon('rotate-ccw', { size: 11 }),
  chevron: svgIcon('chevron-right', { size: 12 }),
  close: svgIcon('x', { size: 14 }),
});

export { el };


/**
 * Setting row built in JS.
 * @param {object} o
 * @param {string} o.label          label column text
 * @param {Node}   o.control        input / select / switch
 * @param {string} [o.hint]         one line under control
 * @param {string} [o.info]         longer help, info button
 * @param {string} [o.key]          setting key (changed dot + reset)
 */
export function settingRow({ label, control, hint = '', info = '', key = '', spec = null, field = {} } = {}) {
  let built = null;
  if (!control && spec) {
    built = fieldFromSpec(spec, field);
    control = built.node;
    if (!label) label = specLabel(spec.label, field.strip);
    if (!key) key = spec.key;
  }
  const id = control && (control.id || (control.querySelector && control.querySelector('[id]')?.id));
  const row = el('div', { class: 'settings-row set-row', 'data-setting-row': key || null });
  row.append(el('label', { class: 'settings-label', for: id || null }, label || ''));
  const box = el('div', { class: 'set-row-control' });
  if (control) box.append(control);
  row.append(box);
  const wrap = el('div', { class: 'set-row-wrap' }, row);
  if (hint || info) wrap.append(_hintNode(hint || info, info && hint ? info : ''));
  if (built) wrap.field = built;
  return wrap;
}

function _hintNode(text, more) {
  const hint = el('div', { class: 'admin-toggle-sub set-hint' }, text);
  if (more) _addInfo(hint, more);
  return hint;
}

function _addInfo(hint, more) {
  const btn = el('button', {
    type: 'button', class: 'set-info', 'aria-expanded': 'false', title: 'More about this setting',
    'aria-label': 'More about this setting', html: ICONS.info,
  });
  const body = el('div', { class: 'admin-toggle-sub set-info-body', hidden: true }, more);
  btn.addEventListener('click', () => {
    const open = btn.getAttribute('aria-expanded') !== 'true';
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    body.hidden = !open;
  });
  hint.append(btn);
  hint.after(body);
}

const HINT_MAX = 110;

function _firstSentence(text) {
  const m = String(text).match(/^(.{20,}?[.!?])(\s|$)/);
  return m ? m[1] : '';
}

/** Long helper lines become first sentence + info button. Idempotent. */
export function compactHints(root, { max = HINT_MAX } = {}) {
  if (!root) return;
  root.querySelectorAll('.admin-toggle-sub:not(.set-hint):not(.set-info-body)').forEach(sub => {
    if (sub.children.length || sub.closest('.set-drawer-head, .set-table')) return;
    const text = sub.textContent.trim().replace(/\s+/g, ' ');
    if (text.length <= max) return;
    const first = _firstSentence(text);
    if (!first || first.length >= text.length - 8) return;
    sub.classList.add('set-hint');
    sub.textContent = first;
    _addInfo(sub, text.slice(first.length).trim());
  });
}

/** Opt card into row grammar (`.set-grammar`), compact hints. */
export function applyRowGrammar(root, opts = {}) {
  if (!root) return;
  root.classList.add('set-grammar');
  compactHints(root, opts);
}

function _same(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}


/** Spec label without card prefix ("Lookout chat review" -> "Chat review"). */
export function specLabel(label, prefixes) {
  let text = String(label || '');
  for (const p of prefixes || []) {
    if (text.startsWith(p)) { text = text.slice(p.length); break; }
  }
  return text ? text[0].toUpperCase() + text.slice(1) : text;
}

function _numText(n) {
  return Number.isFinite(n) ? String(Math.round(n * 1e6) / 1e6) : '';
}

/**
 * Field for one spec: { node, input, get(), set(value) }.
 * get() returns value to save or throws Error with reason (nothing sent).
 * opts: id, scale, blank, placeholder, rows, label, readonly.
 */
export function fieldFromSpec(spec, opts = {}) {
  const kind = spec.kind;
  const id = opts.id || null;
  const aria = opts.label || spec.label || spec.key;
  if (kind === 'bool' || spec.switch) {
    const input = el('input', { type: 'checkbox', id, 'aria-label': aria });
    const node = el('label', { class: 'admin-switch' }, input, el('span', { class: 'admin-slider' }));
    const [off, on] = spec.switch || [false, true];
    if (opts.readonly) input.disabled = true;
    return {
      node, input,
      get: () => (input.checked ? on : off),
      set: (v) => { input.checked = _same(v, on); },
    };
  }
  if (kind === 'choice') {
    const input = el('select', { class: 'settings-select', id, 'aria-label': aria });
    const choices = spec.choices || [];
    choices.forEach(c => input.append(el('option', { value: String(c.value) }, c.label)));
    let unknown;
    if (opts.readonly) input.disabled = true;
    return {
      node: input, input,
      get: () => {
        const picked = input.selectedOptions && input.selectedOptions[0];
        if (picked && picked.dataset.saved !== undefined) return unknown;
        const c = choices.find(x => String(x.value) === input.value);
        if (!c) throw new Error('Pick one of the options.');
        return c.value;
      },
      set: (v) => {
        input.querySelectorAll('option[data-saved]').forEach(o => o.remove());
        const c = choices.find(x => _same(x.value, v));
        if (c) { input.value = String(c.value); unknown = undefined; return; }
        unknown = v;
        const opt = el('option', { value: `\u0000saved`, 'data-saved': '' }, `Saved: ${v === '' || v == null ? '(empty)' : String(v)}`);
        input.append(opt);
        input.value = opt.value;
      },
    };
  }
  if (kind === 'int' || kind === 'float') {
    const scale = Number(opts.scale) || 1;
    const input = el('input', {
      type: 'number', class: 'settings-select settings-num', id, 'aria-label': aria,
      min: spec.min != null ? _numText(spec.min / scale) : null,
      max: spec.max != null ? _numText(spec.max / scale) : null,
      step: spec.step != null ? (scale === 1 ? String(spec.step) : 'any') : null,
      placeholder: opts.placeholder != null ? opts.placeholder : (spec.default != null ? _numText(spec.default / scale) : null),
      inputmode: kind === 'int' && scale === 1 ? 'numeric' : 'decimal',
    });
    if (opts.readonly) input.disabled = true;
    const whole = kind === 'int';
    const range = () => {
      const lo = spec.min != null ? _numText(spec.min / scale) : '';
      const hi = spec.max != null ? _numText(spec.max / scale) : '';
      return lo !== '' && hi !== '' ? ` from ${lo} to ${hi}` : '';
    };
    return {
      node: input, input,
      get: () => {
        const typed = input.value.trim();
        if (typed === '') {
          if (opts.blank !== undefined) return opts.blank;
          throw new Error(`${specLabel(spec.label, opts.strip)}: enter ${whole && scale === 1 ? 'a whole number' : 'a number'}${range()}.`);
        }
        const shown = Number(typed);
        let value = shown * scale;
        if (whole) value = Math.round(value);
        const bad = !Number.isFinite(shown) || (whole && scale === 1 && !Number.isInteger(shown))
          || (spec.min != null && value < spec.min) || (spec.max != null && value > spec.max);
        if (bad) throw new Error(`${specLabel(spec.label, opts.strip)} must be ${whole && scale === 1 ? 'a whole number' : 'a number'}${range()}. Not saved.`);
        return value;
      },
      set: (v) => {
        if (opts.blank !== undefined && _same(v, opts.blank) && opts.showBlank !== false) { input.value = ''; return; }
        input.value = typeof v === 'number' ? _numText(v / scale) : '';
      },
    };
  }
  if (kind === 'lines' || kind === 'textarea') {
    const input = el('textarea', {
      class: 'settings-select set-card-text', id, 'aria-label': aria, rows: String(opts.rows || (kind === 'lines' ? 4 : 3)),
      spellcheck: kind === 'lines' ? 'false' : null, maxlength: spec.max_length || null,
      placeholder: opts.placeholder || null,
    });
    if (opts.readonly) input.disabled = true;
    return {
      node: input, input,
      get: () => (kind === 'lines'
        ? input.value.split('\n').map(s => s.trim()).filter(Boolean)
        : input.value),
      set: (v) => { input.value = kind === 'lines' ? (Array.isArray(v) ? v.join('\n') : '') : (v == null ? '' : String(v)); },
    };
  }
  const input = el('input', {
    type: kind === 'secret' ? 'password' : 'text', class: 'settings-select', id, 'aria-label': aria,
    maxlength: spec.max_length || null, placeholder: opts.placeholder || null, autocomplete: 'off',
  });
  if (opts.readonly || kind === 'role') input.disabled = true;
  return {
    node: input, input,
    get: () => input.value.trim(),
    set: (v) => { input.value = v == null ? '' : String(v); },
  };
}


let _sectionsP = null;
const SECTIONS_SHARE_MS = 1000;
let _sectionsSeq = -1;
let _sectionsChange = 0;
onSettingsChanged(() => { _sectionsChange += 1; });

export function sharedSections() { return _sections(); }

function _sections() {
  if (_sectionsP && _sectionsSeq === _sectionsChange) return _sectionsP;
  _sectionsSeq = _sectionsChange;
  const p = (async () => {
    try {
      return await apiJson('/api/auth/settings/sections');
    } catch (_) {
      return null;
    }
  })();
  _sectionsP = p;
  p.finally(() => setTimeout(() => { if (_sectionsP === p) _sectionsP = null; }, SECTIONS_SHARE_MS));
  return p;
}

function _rowOf(field) {
  return field && field.closest ? (field.closest('.settings-row, label.vis-row') || null) : null;
}

let _labelSeq = 0;
function _nameFromLabelColumn(row, field) {
  if (!row.matches('label.vis-row') || !field || !row.contains(field)) return;
  if (field.hasAttribute('aria-label') || field.hasAttribute('aria-labelledby')) return;
  const label = row.querySelector('.vis-label');
  if (!label) return;
  if (!label.id) label.id = `set-vis-label-${++_labelSeq}`;
  field.setAttribute('aria-labelledby', label.id);
}

function _setFieldValue(field, value) {
  if (!field) return;
  if (field.closest && field.closest('[data-card-mounted]')) return;
  if (field.type === 'checkbox') field.checked = !!value;
  else if ('value' in field && typeof value !== 'object') field.value = value == null ? '' : String(value);
}

async function _resetKeys(sectionId, keys) {
  return apiJson(`/api/auth/settings/sections/${encodeURIComponent(sectionId)}/reset`, { body: { keys } });
}

/** Mark rows of ``panel`` differing from default: dot + reset (admin only). Idempotent. */
export async function markChangedRows(panel, { isAdmin = () => !!window._isAdmin } = {}) {
  if (!panel) return;
  const data = await _sections();
  if (!data) return;
  const { fieldForSetting } = await import('./toolPages.js?v=20261027b9');
  const tab = panel.dataset.settingsPanel || '';
  panel.querySelectorAll('[data-changed-key]').forEach(r => {
    r.classList.remove('set-changed');
    r.removeAttribute('data-changed-key');
  });
  panel.querySelectorAll('.set-row-reset').forEach(b => b.remove());
  for (const section of data.sections || []) {
    if (tab && section.tab !== tab) continue;
    for (const k of section.keys || []) {
      if (!k.changed) continue;
      const field = fieldForSetting(k.key);
      const row = _rowOf(field);
      if (!row || !panel.contains(row) || row.classList.contains('set-changed')) continue;
      row.classList.add('set-changed');
      row.dataset.changedKey = k.key;
      const label = row.querySelector('.settings-label, .vis-label');
      if (label) label.title = `Changed from the default (${_short(k.default)})`;
      if (!k.resettable || !isAdmin()) continue;
      const btn = el('button', {
        type: 'button', class: 'set-row-reset', 'data-reset-key': k.key,
        title: `Back to the default (${_short(k.default)})`, 'aria-label': `Reset ${k.label || k.key} to its default`,
        html: ICONS.reset,
      });
      btn.addEventListener('click', () => _resetRow(panel, section, k, field, row, btn));
      _nameFromLabelColumn(row, field);
      row.append(btn);
    }
  }
}

function _short(value) {
  if (value === '' || value == null) return 'empty';
  const text = typeof value === 'object' ? JSON.stringify(value) : String(value);
  return text.length > 40 ? text.slice(0, 37) + '...' : text;
}

async function _resetRow(panel, section, k, field, row, btn) {
  btn.disabled = true;
  const before = k.current;
  try {
    await _resetKeys(section.id, [k.key]);
    _setFieldValue(field, k.default);
    row.classList.remove('set-changed');
    row.removeAttribute('data-changed-key');
    btn.remove();
    try {
      document.dispatchEvent(new CustomEvent('outis:settings-reset', { detail: { section: section.id, keys: [k.key] } }));
    } catch (_) {}
    try { (await import('./bus.js')).emitSettingsChanged([k.key], { source: 'reset' }); } catch (_) {}
    const ui = (await import('../ui/widgets/ui.js?v=20261027b9')).default;
    ui.undoToastFor(`${k.label || k.key} reset`, async () => {
        const { postSettings } = await import('./api.js');
        try {
          await postSettings({ [k.key]: before });
          _setFieldValue(field, before);
          try {
            document.dispatchEvent(new CustomEvent('outis:settings-reset', { detail: { section: section.id, keys: [k.key] } }));
          } catch (_) {}
          markChangedRows(panel);
        } catch (e) {
          ui.showError(e.message || 'Not restored');
        }
      });
  } catch (e) {
    btn.disabled = false;
    const { friendlyError } = await import('../ui/widgets/panelStates.js');
    btn.title = friendlyError(e, 'Not reset.');
  }
}


if (typeof document !== 'undefined') {
  document.addEventListener('outis:settings-reveal', (event) => {
    for (let node = event.detail && event.detail.element; node; node = node.parentElement) {
      if (node.tagName === 'DETAILS' && !node.open) node.open = true;
    }
  });
}

const MORE_KEY = 'outis-settings-more-open';

function _openSet() {
  try { return new Set(Storage.getJSON(MORE_KEY, [])); } catch (_) { return new Set(); }
}

function _remember(id, open) {
  if (!id) return;
  const set = _openSet();
  if (open) set.add(id); else set.delete(id);
  Storage.setJSON(MORE_KEY, [...set]);
}

/**
 * Collapsible advanced group `<details class="set-more">`; open state remembered per ``id``.
 * @returns {{el: HTMLDetailsElement, body: HTMLElement}}
 */
export function moreGroup({ id = '', title = 'More', summary = '', icon = '', open = false } = {}) {
  const details = el('details', { class: 'set-more', 'data-set-more': id || null });
  const sum = el('summary', { class: 'set-more-summary' });
  sum.append(el('span', { class: 'set-more-chevron', html: ICONS.chevron }));
  if (icon) sum.append(el('span', { class: 'set-more-icon', html: icon }));
  sum.append(el('span', { class: 'set-more-title' }, title));
  if (summary) sum.append(el('span', { class: 'set-more-sub' }, summary));
  const body = el('div', { class: 'set-more-body' });
  details.append(sum, body);
  details.open = open || (id && _openSet().has(id));
  details.addEventListener('toggle', () => _remember(id, details.open));
  return { el: details, body };
}

/**
 * A card's one closed "Advanced" group (fold widget); search reveal opens it.
 * @returns {{el: HTMLDetailsElement, body: HTMLElement}}
 */
export function advancedGroup({ id = '' } = {}) {
  const details = el('details', { class: 'fold settings-advanced', 'data-set-advanced': id || null });
  const body = el('div', { class: 'settings-col settings-advanced-body' });
  details.append(el('summary', { class: 'settings-advanced-summary' }, 'Advanced'), body);
  return { el: details, body };
}

/** Sub-heading inside an Advanced group. */
export function advancedHeading(text) {
  return el('div', { class: 'settings-advanced-heading' }, text);
}


/**
 * Compact table, one row per item; stacks on phones (data-label).
 * @param {{columns: Array<{key:string,label:string,class?:string}>,
 *          rows: Array<{attrs?:object, cells:object}>, label?: string}} o
 */
export function compactTable({ columns = [], rows = [], label = '' } = {}) {
  const table = el('table', { class: 'set-table', 'aria-label': label || null });
  const head = el('tr');
  for (const c of columns) head.append(el('th', { scope: 'col', class: c.class || null }, c.label));
  table.append(el('thead', {}, head));
  const body = el('tbody');
  for (const r of rows) {
    const tr = el('tr', r.attrs || {});
    for (const c of columns) {
      const v = r.cells ? r.cells[c.key] : '';
      tr.append(el('td', { 'data-label': c.label, class: c.class || null }, v == null ? '' : v));
    }
    body.append(tr);
  }
  table.append(body);
  return table;
}


let _drawer = null;

function _host() {
  return document.querySelector('#settings-modal .settings-modal-content');
}

/** Open drawer's `close`, or null. */
export function openDrawerClose() { return _drawer ? _drawer.close : null; }

/**
 * Open Settings side drawer. ``onClose`` runs first; focus returns to ``opener``.
 * @returns {{el: HTMLElement, body: HTMLElement, foot: HTMLElement, close: Function}}
 */
export function openDrawer({ title = '', subtitle = '', id = '', opener = null, onClose = null } = {}) {
  closeDrawer();
  const host = _host();
  if (!host) return null;
  const scrim = el('div', { class: 'set-drawer-scrim' });
  const panel = el('aside', {
    class: 'set-drawer', role: 'dialog', 'aria-modal': 'false', 'aria-label': title || 'Details',
    'data-popover-open': '1', 'data-set-drawer': id || null,
  });
  const closeBtn = el('button', { type: 'button', class: 'set-drawer-close', 'aria-label': 'Close', title: 'Close', html: ICONS.close });
  const head = el('div', { class: 'set-drawer-head' },
    el('div', { class: 'set-drawer-titles' },
      el('div', { class: 'set-drawer-title' }, title),
      subtitle ? el('div', { class: 'admin-toggle-sub set-drawer-sub' }, subtitle) : null),
    closeBtn);
  const body = el('div', { class: 'set-drawer-body' });
  const foot = el('div', { class: 'set-drawer-foot' });
  panel.append(head, body, foot);
  host.append(scrim, panel);

  let closed = false;
  // Escape via app arbiter (ui.js): inner menu, drawer, then Settings.
  let unregister = () => {};
  const onPage = () => close();
  const modal = host.closest('#settings-modal');
  const watch = modal && typeof MutationObserver === 'function'
    ? new MutationObserver(() => { if (modal.classList.contains('hidden')) close(); }) : null;
  if (watch) watch.observe(modal, { attributes: true, attributeFilter: ['class'] });
  function close() {
    if (closed) return;
    closed = true;
    if (watch) watch.disconnect();
    try { if (typeof onClose === 'function') onClose(); } catch (e) { console.warn('drawer onClose', e); }
    unregister();
    document.removeEventListener('outis:settings-panel-activated', onPage);
    scrim.remove();
    panel.remove();
    if (_drawer && _drawer.el === panel) _drawer = null;
    if (opener && opener.isConnected && typeof opener.focus === 'function') opener.focus();
  }
  closeBtn.addEventListener('click', close);
  scrim.addEventListener('click', close);
  unregister = registerEscapeLayer(close, () => !closed && !(modal && modal.classList.contains('hidden')));
  document.addEventListener('outis:settings-panel-activated', onPage);
  _drawer = { el: panel, body, foot, close };
  requestAnimationFrame(() => { try { closeBtn.focus({ preventScroll: true }); } catch (_) {} });
  return _drawer;
}

export function closeDrawer() {
  if (_drawer) _drawer.close();
}

/** Move ``nodes`` into ``target``; returns restore function. Listeners and ids kept. */
export function borrowNodes(nodes, target) {
  const back = [];
  for (const node of nodes) {
    if (!node || !node.parentNode) continue;
    const mark = document.createComment('set-borrowed');
    node.parentNode.insertBefore(mark, node);
    back.push([node, mark]);
    target.append(node);
  }
  return () => {
    for (const [node, mark] of back) {
      if (mark.parentNode) { mark.parentNode.insertBefore(node, mark); mark.remove(); }
    }
  };
}


/** "Saving… / Saved / error" line; ``target`` is or gets a `[role=status]`. */
export function saveStatus(target) {
  let node = target;
  if (node && node.getAttribute && node.getAttribute('role') !== 'status') {
    let found = node.querySelector(':scope > .set-status');
    if (!found) {
      found = el('span', { class: 'set-status', role: 'status', 'aria-live': 'polite' });
      node.append(found);
    }
    node = found;
  }
  let timer = null;
  const set = (text, state) => {
    if (!node) return;
    clearTimeout(timer);
    node.textContent = text;
    node.dataset.state = state;
  };
  return {
    el: node,
    saving() { set('Saving…', 'saving'); },
    saved(text = 'Saved') {
      set(text, 'saved');
      timer = setTimeout(() => { if (node && node.dataset.state === 'saved') set('', ''); }, 2000);
    },
    failed(text = 'Not saved') { set(text, 'error'); },
    clear() { set('', ''); },
  };
}

export default {
  el, settingRow, fieldFromSpec, specLabel, compactHints, applyRowGrammar, markChangedRows, moreGroup, advancedGroup,
  compactTable, openDrawer, closeDrawer, borrowNodes, saveStatus, ICONS,
};
