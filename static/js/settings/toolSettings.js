import { postSettings } from './api.js';
import { renderError } from '../ui/widgets/panelStates.js';
import { raise as raiseWindow, TOOL_WINDOW_SELECTOR } from '../ui/window/toolWindowZOrder.js';
import { registerContextMenu, itemsFromButtons } from '../ui/widgets/contextMenu.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';

registerContextMenu('#set-wizards-list .set-wizard-row',
  el => ['.set-wizard-start', '.set-wizard-defaults-btn', '.set-wizard-show input'].flatMap(sel => itemsFromButtons(el, sel)));

export const GEAR_SVG = drawIcon('settings', { size: 13 });

/** HTML for a tool window's header gear that opens Settings > `page` (`page#cardId` scrolls to that card). */
export function settingsGearHtml(page, label) {
  const name = esc(label || 'Tool');
  const [tab, card] = String(page || '').split('#');
  const scroll = card ? ` data-scroll-to="${esc(card)}"` : '';
  return `<button type="button" class="tool-settings-gear" data-open-settings-page="${esc(tab)}"${scroll} `
    + `title="${name} settings" aria-label="${name} settings">${GEAR_SVG}</button>`;
}

function _raiseAbove(source) {
  const modal = document.getElementById('settings-modal');
  if (!modal) return;
  raiseWindow(modal);
  if (!source || !source.closest) return;
  const host = source.closest('.modal, .lookout-pane, [role="dialog"]');
  let z = 0;
  for (let node = host; node && node !== document.body; node = node.parentElement) {
    const value = parseInt(getComputedStyle(node).zIndex, 10);
    if (Number.isFinite(value)) z = Math.max(z, value);
  }
  const own = parseInt(getComputedStyle(modal).zIndex, 10) || 0;
  if (z >= own) {
    modal.style.setProperty('z-index', String(z + 1), 'important');
    _settleOnNextWindow(modal, host);
  }
}

let _settleListener = null;
function _settleOnNextWindow(modal, host) {
  if (_settleListener) document.removeEventListener('pointerdown', _settleListener, true);
  _settleListener = (event) => {
    const visible = modal.isConnected && getComputedStyle(modal).display !== 'none' && !modal.hidden;
    const target = event.target;
    const frame = target && target.closest ? target.closest(TOOL_WINDOW_SELECTOR) : null;
    if (visible && (!frame || frame === modal || modal.contains(target) || (host && host.contains(target)))) return;
    document.removeEventListener('pointerdown', _settleListener, true);
    _settleListener = null;
    if (visible) raiseWindow(modal);
  };
  document.addEventListener('pointerdown', _settleListener, true);
}

/** Keep Settings above the window ``source`` sits in. */
export function raiseSettingsAbove(source) { _raiseAbove(source); }

let _open = null;
let _bound = false;

/** Open Settings on `page`; stays above `source`'s window. */
export function openSettingsPage(page, source = null) {
  if (typeof _open !== 'function') return false;
  _open(page);
  _raiseAbove(source);
  try {
    document.dispatchEvent(new CustomEvent('outis:settings-page-opened', { detail: { page } }));
  } catch (_) {}
  return true;
}

function _bindGearLinks() {
  if (_bound || typeof document === 'undefined') return;
  _bound = true;
  document.addEventListener('click', event => {
    const link = event.target && event.target.closest && event.target.closest('[data-open-settings-page]');
    if (!link) return;
    event.preventDefault();
    event.stopPropagation();
    openSettingsPage(link.getAttribute('data-open-settings-page'), link);
    const target = link.getAttribute('data-scroll-to');
    if (target) setTimeout(() => document.getElementById(target)?.scrollIntoView({ block: 'start' }), 250);
  });
}

function _flashMsg(el, text, isError = false) {
  if (!el) return;
  el.textContent = text;
  el.style.color = isError ? 'var(--red)' : '';
  if (!isError) setTimeout(() => { if (el.textContent === text) el.textContent = ''; }, 2000);
}

// ── Settings > Set up > Wizards ─────────────────────────────────

let _wizardsLoading = null;
const _WIZ_SETTING_TABS = {
  research_default_format: 'search', research_default_style: 'search',
  research_default_length: 'search', research_default_depth: 'search',
};

function _wizEl(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = String(text);
  return n;
}

function _isMulti(q) { return q.kind === 'multi' || (q.kind === 'cards' && q.multi); }

/** A field for one question's default; returns {node, read()}. */
function _wizDefaultField(q) {
  const id = `set-wiz-${q._wizard}-${q.id}`;
  const current = q.default;
  if (_isMulti(q)) {
    const box = _wizEl('div', 'set-wizard-multi');
    box.id = id;
    const picked = new Set(Array.isArray(current) ? current : String(current || '').split('|').map(x => x.trim()));
    (q.options || []).forEach(o => {
      const lab = _wizEl('label', 'set-wizard-check');
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.value = o.label;
      cb.checked = picked.has(o.label);
      lab.append(cb, document.createTextNode(' ' + o.label));
      box.appendChild(lab);
    });
    return { node: box, read: () => [...box.querySelectorAll('input:checked')].map(c => c.value) };
  }
  if (q.options || q.kind === 'yes_no') {
    const sel = document.createElement('select');
    sel.className = 'settings-select';
    sel.id = id;
    const opts = q.kind === 'yes_no' ? [{ label: 'Yes' }, { label: 'No' }] : q.options;
    if (current == null || current === '') sel.appendChild(new Option('(none)', ''));
    opts.forEach(o => sel.appendChild(new Option(o.label, o.label)));
    sel.value = current == null ? '' : String(current);
    return { node: sel, read: () => sel.value };
  }
  const inp = document.createElement('input');
  inp.className = 'settings-select';
  inp.id = id;
  inp.type = q.kind === 'number' ? 'number' : 'text';
  if (q.kind === 'number') {
    if (q.min != null) inp.min = q.min;
    if (q.max != null) inp.max = q.max;
  }
  inp.value = current == null ? '' : String(current);
  if (q.placeholder) inp.placeholder = q.placeholder;
  return { node: inp, read: () => (q.kind === 'number' && inp.value !== '' ? Number(inp.value) : inp.value) };
}

async function _saveWizardOverrides(list, msg) {
  const out = {};
  list.forEach(w => {
    const entry = {};
    if (w._hidden) entry.hidden = true;
    const defaults = {};
    (w._fields || []).forEach(f => {
      const v = f.read();
      const shipped = f.q.shipped_default !== undefined ? f.q.shipped_default : f.q.default_original;
      if (JSON.stringify(v) !== JSON.stringify(shipped)) defaults[f.q.id] = v;
    });
    if (Object.keys(defaults).length) entry.defaults = defaults;
    if (Object.keys(entry).length) out[w.id] = entry;
  });
  try {
    await postSettings({ wizard_overrides: out });
    _flashMsg(msg, 'Saved');
    try { window.dispatchEvent(new CustomEvent('outis:wizards-changed')); } catch (_) {}
    return true;
  } catch (e) {
    _flashMsg(msg, e.message || 'Failed to save', true);
    return false;
  }
}

function _wizardRow(w, runner, list, msg) {
  const row = _wizEl('div', 'set-wizard-item');
  row.dataset.wizardId = w.id;
  const head = _wizEl('div', 'settings-row set-wizard-row');
  const text = _wizEl('div', 'set-wizard-text');
  const title = _wizEl('div', 'settings-label', w.title || w.id);
  text.append(title, _wizEl('div', 'admin-toggle-sub', w.description || ''));
  head.appendChild(text);

  const defaultsBtn = _wizEl('button', 'admin-btn-sm set-wizard-defaults-btn', 'Defaults');
  defaultsBtn.type = 'button';
  defaultsBtn.setAttribute('aria-expanded', 'false');
  const start = _wizEl('button', 'admin-btn-sm set-wizard-start', 'Start');
  start.type = 'button';
  start.addEventListener('click', () => { runner.openWizard(w.id, { allowHidden: true }).catch(() => {}); });

  const sw = _wizEl('label', 'admin-switch set-wizard-show');
  sw.title = w.hideable === false ? 'Always shown'
    : 'Show this wizard in pickers, /wizard and its page buttons';
  const cb = document.createElement('input');
  cb.type = 'checkbox';
  cb.checked = !w.hidden;
  cb.disabled = w.hideable === false;
  cb.setAttribute('aria-label', `Show ${w.title}`);
  sw.append(cb, _wizEl('span', 'admin-slider'));
  cb.addEventListener('change', async () => {
    w._hidden = !cb.checked;
    row.classList.toggle('is-hidden', w._hidden);
    if (!(await _saveWizardOverrides(list, msg))) {
      cb.checked = !cb.checked;
      w._hidden = !cb.checked;
      row.classList.toggle('is-hidden', w._hidden);
    }
  });
  head.append(defaultsBtn, start, sw);
  row.appendChild(head);
  row.classList.toggle('is-hidden', !!w.hidden);

  const panel = _wizEl('div', 'set-wizard-defaults');
  panel.hidden = true;
  w._fields = [];
  const questions = (w.steps || []).filter(st => st.mode === 'static').flatMap(st => st.questions || []);
  questions.forEach(q0 => {
    if (q0.secret) return;
    const q = { ...q0, _wizard: w.id, default_original: q0.default };
    const line = _wizEl('div', 'settings-row set-wizard-default');
    const lab = _wizEl('label', 'settings-label', q.unit ? `${q.question} (${q.unit})` : q.question);
    lab.htmlFor = `set-wiz-${w.id}-${q.id}`;
    line.appendChild(lab);
    if (q.default_setting) {
      const link = _wizEl('a', 'set-wizard-from-setting', `${q.default ?? ''} (from the ${q.default_setting.replace(/_/g, ' ')} setting)`);
      link.href = '#';
      link.dataset.goSettingsTab = _WIZ_SETTING_TABS[q.default_setting] || 'tools';
      link.dataset.goSetting = q.default_setting;
      line.appendChild(link);
    } else {
      const f = _wizDefaultField(q);
      f.q = q;
      w._fields.push(f);
      line.appendChild(f.node);
    }
    panel.appendChild(line);
  });
  if (!panel.children.length) defaultsBtn.hidden = true;
  else {
    const actions = _wizEl('div', 'settings-row set-wizard-default-actions');
    const save = _wizEl('button', 'admin-btn-add set-wizard-save', 'Save defaults');
    save.type = 'button';
    save.addEventListener('click', () => _saveWizardOverrides(list, msg));
    const reset = _wizEl('button', 'admin-btn-sm set-wizard-reset', 'Reset to shipped');
    reset.type = 'button';
    reset.addEventListener('click', async () => {
      w._fields = [];
      if (await _saveWizardOverrides(list, msg)) {
        (await import('./kit.js')).closeDrawer();
        _loadWizards(document.getElementById('settings-modal') || document, true);
      }
    });
    actions.append(save, reset);
    panel.appendChild(actions);
  }
  defaultsBtn.setAttribute('aria-haspopup', 'dialog');
  defaultsBtn.removeAttribute('aria-expanded');
  defaultsBtn.addEventListener('click', async () => {
    const { openDrawer, borrowNodes } = await import('./kit.js');
    let giveBack = () => {};
    const drawer = openDrawer({
      id: `wizard-${w.id}`,
      title: `${w.title || w.id}: defaults`,
      subtitle: 'The answers this wizard starts with.',
      opener: defaultsBtn,
      onClose: () => { giveBack(); panel.hidden = true; },
    });
    if (!drawer) return;
    panel.hidden = false;
    giveBack = borrowNodes([panel], drawer.body);
  });
  row.appendChild(panel);
  return row;
}

async function _loadWizards(modalEl, force = false) {
  const host = modalEl.querySelector('#set-wizards-list');
  if (!host) return;
  if (_wizardsLoading && !force) return _wizardsLoading;
  _wizardsLoading = (async () => {
    let runner;
    let list = [];
    try {
      runner = await import('./wizards/wizardRunner.js');
      list = (await runner.listWizards()).filter(w => w.available !== false);
    } catch (e) {
      renderError(host, { text: 'The wizards could not be loaded.', error: e, onRetry: () => _loadWizards(modalEl, true) });
      return;
    }
    const msg = modalEl.querySelector('#set-wizards-msg');
    list.forEach(w => { w._hidden = !!w.hidden; });
    host.replaceChildren();
    const group = _wizEl('div', 'set-wizard-group');
    group.dataset.kind = 'create';
    list.filter(w => (w.kind || 'create') === 'create').forEach(w => group.appendChild(_wizardRow(w, runner, list, msg)));
    if (group.children.length) host.appendChild(group);
    if (!host.children.length) host.textContent = 'No wizards available.';
  })().finally(() => { _wizardsLoading = null; });
  return _wizardsLoading;
}

async function _refreshMemoryPage() {
  try {
    const mod = await import('../memory/injection.js');
    mod.initMemoryInjectionTools();
  } catch (_) {}
  try {
    const mem = await import('../memory/index.js');
    await mem.syncSettingsToggles();
  } catch (_) {}
}

/** Called once from settings.js initAll(). */
export function initToolSettings(modalEl) {
  if (!modalEl) return;
  document.addEventListener('outis:settings-panel-activated', event => {
    const tab = event && event.detail && event.detail.tab;
    if (tab === 'setup') _loadWizards(modalEl);
    if (tab === 'memory') _refreshMemoryPage();
    if (tab === 'lookout') import('./lookoutSettings.js').then(m => m.refreshLookoutSettings(modalEl)).catch(() => {});
    if (tab === 'lookout') import('./tidyPage.js').then(m => m.refreshTidyPage(modalEl)).catch(() => {});
    if (tab === 'library') import('./tidyPage.js').then(m => m.refreshTidyPage(modalEl)).catch(() => {});
  });
}

/** settings.js open(tab), so gear links work before first open. */
export function setSettingsOpener(fn) {
  _open = fn;
  _bindGearLinks();
}
