import {
  SETTINGS_GROUPS,
  getSettingsPanel,
  searchSettingsPanels,
} from './registry.js';
import { announceSettingsReset, confirmSettingsReset, fieldForSetting, openSetting } from './toolPages.js?v=20261027b9';
import { loadAllPages, loadFieldPages } from './lazy.js';
import { apiJson } from '../ui/boot/http.js';
import { clamp } from '../ui/widgets/placement.js';
import { VISUAL_LABELS } from './visualDefs.js';

const _boundModals = new WeakSet();

const FIELD_SELECTOR = 'label.settings-label, .settings-label, label.vis-row > .vis-label, h2';
const MAX_FIELD_RESULTS = 12;

function _fieldText(node) {
  let text = String(node.textContent || '');
  if (typeof node.querySelectorAll === 'function') {
    try {
      node.querySelectorAll('.vis-hint, .admin-switch, svg, button, select, input, .card-actions, [data-card-actions]').forEach(hint => {
        const hintText = String(hint.textContent || '');
        if (hintText) text = text.replace(hintText, '');
      });
    } catch (_) {}
  }
  return text.replace(/\s+/g, ' ').trim();
}

function _fieldForKey(panelId, key) {
  if (!key || typeof document === 'undefined') return null;
  const panel = document.querySelector(`[data-settings-panel="${CSS.escape(panelId)}"]`) || document;
  const camel = String(key).replace(/_([a-z0-9])/g, (_m, c) => c.toUpperCase());
  const candidates = [
    `#set-${CSS.escape(camel)}`,
    `#${CSS.escape(key)}`,
    `[name="${CSS.escape(key)}"]`,
    `[data-setting-key="${CSS.escape(key)}"]:not(.settings-search-result)`,
  ];
  for (const sel of candidates) {
    let el = null;
    try { el = panel.querySelector(sel); } catch (_) { el = null; }
    if (el) return el;
  }
  return null;
}

let _hostNames = null;
async function _loadHostNames() {
  if (_hostNames) return _hostNames;
  const names = {};
  try {
    for (const ep of (await apiJson('/api/model-endpoints')) || []) if (ep && ep.id) names[ep.id] = ep.name || ep.base_url || ep.id;
  } catch (_) {}
  _hostNames = names;
  setTimeout(() => { _hostNames = null; }, 30000);
  return names;
}

function _short(value) {
  if (value === '' || value == null) return 'not set';
  if (_hostNames && typeof value === 'string' && _hostNames[value]) value = _hostNames[value];
  const text = typeof value === 'object' ? JSON.stringify(value) : String(value);
  return text.length > 18 ? text.slice(0, 16) + '...' : text;
}

export function buildSettingsFieldIndex(modalEl) {
  const index = [];
  if (!modalEl || typeof modalEl.querySelectorAll !== 'function') return index;
  const statics = staticFieldEntries();
  let panels = [];
  try { panels = Array.from(modalEl.querySelectorAll('[data-settings-panel]')); } catch (_) { return index; }
  for (const panelEl of panels) {
    const panelId = panelEl.dataset && panelEl.dataset.settingsPanel;
    if (!panelId || typeof panelEl.querySelectorAll !== 'function') continue;
    let nodes = [];
    try { nodes = Array.from(panelEl.querySelectorAll(FIELD_SELECTOR)); } catch (_) { continue; }
    const seen = new Set();
    for (const node of nodes) {
      if (node.closest && node.closest('[data-setting-link-row]')) continue;
      const text = _fieldText(node);
      if (!text || text.length > 80 || seen.has(text.toLowerCase())) continue;
      seen.add(text.toLowerCase());
      index.push({ panelId, text, element: node });
    }
  }
  const have = new Set(index.map(e => e.text.toLowerCase()));
  for (const entry of statics) {
    if (!have.has(entry.text.toLowerCase())) index.push(entry);
  }
  // Page order, so results don't reorder as pages get drawn (static -> DOM entry).
  const order = new Map(panels.map((p, i) => [p.dataset && p.dataset.settingsPanel, i]));
  const rank = (e) => (order.has(e.panelId) ? order.get(e.panelId) : panels.length);
  return index.map((e, i) => [e, i]).sort((a, b) => (rank(a[0]) - rank(b[0])) || (a[1] - b[1])).map(([e]) => e);
}

function _inHiddenRow(element) {
  let node = element;
  while (node && node.nodeType === 1) {
    const data = node.dataset || {};
    if (data.settingsPanel) return false;
    if (node.hidden || _ownDisplayNone(node)) return true;
    node = node.parentElement;
  }
  return false;
}

function _ownDisplayNone(node) {
  if (node.style && node.style.display === 'none') return true;
  try {
    return typeof window !== 'undefined' && typeof window.getComputedStyle === 'function'
      && window.getComputedStyle(node).display === 'none';
  } catch (_) {
    return false;
  }
}

// Fields drawn only inside a role's Options drawer or a host's Server tab: never in the DOM index. Labels =
// settings.sections _LABELS (fixed text: results don't change once specs load).
const ROLE_DRAWER_FIELDS = {
  vision_max_image_side: 'Photo size sent to the model', vision_resize_retry: 'Shrink and retry too-large images', image_guard_enabled: 'Ask about images a model cannot see',
  vision_evidence_images: 'Images shown to the model per inspection',
  vision_evidence_frames: 'Video frames shown to the model per inspection', image_quality: 'Image quality',
  image_grounding_model: 'Find-objects model', image_mask_model: 'Mask model', ...VISUAL_LABELS,
  teacher_enabled: 'Ask the teacher automatically', teacher_tier2_enabled: 'Teacher second tier',
};
const MODELS_WINDOW = 'Models window';
const SERVER_TAB_LABELS = ['Context window (tokens)', 'Wait for room instead of dropping a cache', 'Cache memory for all chats',
  'Keep earlier thinking', 'Thinking on quick tool turns', 'Effort levels the server accepts',
  'No user message straight after a tool result'];

const MODEL_TAB_LABELS = [['Generation settings', 'model tab: temperature, top p, top k, min p, presence penalty, frequency penalty, repetition penalty, sampling'],
  ['Max output tokens', 'model tab: output cap, Auto 48k agent rounds, 16k, no cap, unlimited, max tokens'],
  ['Parallel slots', 'model tab: requests at once, overrides the host']];

const CUSTOM_PAGE_FIELDS = [
  { panelId: 'email', key: 'email_translate_language', text: 'Translate to (all accounts, admin)' },
  { panelId: 'email', key: 'email_calendar_changes', text: 'Event changes found in mail (all accounts, admin)' },
  { panelId: 'email', key: 'email_writing_style', text: 'Writing style' },
];

/** Static entries: {panelId, text, key?, open?, where?}; a key opens through openSetting (drawer revealed); where = result's
 * place label when it lives outside Settings (panelId then only gates admin rows). */
export function staticFieldEntries() {
  const out = Object.entries(ROLE_DRAWER_FIELDS).map(([key, text]) => ({ panelId: 'roles', key, text }));
  out.push(...CUSTOM_PAGE_FIELDS.map(entry => ({ ...entry })));
  for (const text of SERVER_TAB_LABELS) {
    out.push({ panelId: 'hosts', where: MODELS_WINDOW, text: `${text} (Server tab)`,
      open: () => import('../models/settings.js').then(m => m.openModelSettings({ server: true })) });
  }
  for (const [base, words] of MODEL_TAB_LABELS) {
    out.push({ panelId: 'hosts', where: MODELS_WINDOW, text: `${base} (${words})`, open: () => import('../models/settings.js').then(m => m.openModelTab()) });
  }
  return out;
}

export function searchSettingsFields(index, query, options = {}) {
  const terms = String(query || '').trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!terms.length) return [];
  const isAdmin = options.isAdmin === true;
  const out = [];
  for (const entry of index) {
    const panel = getSettingsPanel(entry.panelId);
    if (!panel || (panel.adminOnly && !isAdmin)) continue;
    const hay = entry.text.toLowerCase();
    if (!terms.every(term => hay.includes(term))) continue;
    if (entry.element && _inHiddenRow(entry.element)) continue;
    out.push(entry);
    if (out.length >= MAX_FIELD_RESULTS) break;
  }
  return out;
}

function _flash(element) {
  if (!element || !element.classList) return;
  try {
    document.dispatchEvent(new CustomEvent('outis:settings-reveal', { detail: { element } }));
  } catch (_) {}
  const target = element.closest && (element.closest('.settings-row, label.vis-row') || element);
  if (target && typeof target.scrollIntoView === 'function') {
    target.scrollIntoView({ block: 'center' });
  }
  if (target && target.classList) {
    target.classList.add('settings-field-flash');
    setTimeout(() => target.classList.remove('settings-field-flash'), 1600);
  }
}

function groupLabelFor(panel) {
  const group = SETTINGS_GROUPS.find(candidate => candidate.id === panel.group);
  return group?.label || '';
}

function clearResults(resultsEl) {
  if (!resultsEl) return;
  resultsEl.replaceChildren();
  resultsEl.classList.add('hidden');
}

function getResultButtons(resultsEl) {
  if (!resultsEl) return [];
  return Array.from(resultsEl.querySelectorAll('[data-settings-search-result]'));
}

function setActiveResult(resultsEl, index) {
  const buttons = getResultButtons(resultsEl);
  if (!buttons.length) return -1;

  let next = index;
  if (next < 0) next = buttons.length - 1;
  if (next >= buttons.length) next = 0;

  buttons.forEach((button, buttonIndex) => {
    const active = buttonIndex === next;
    button.classList.toggle('active', active);
    button.setAttribute('aria-selected', active ? 'true' : 'false');
  });

  if (typeof buttons[next].scrollIntoView === 'function') {
    buttons[next].scrollIntoView({ block: 'nearest' });
  }

  return next;
}

export function bindSettingsSearch(modalEl, options = {}) {
  if (!modalEl || _boundModals.has(modalEl)) return;

  const input = modalEl.querySelector('#settings-nav-search');
  const resultsEl = modalEl.querySelector('#settings-nav-search-results');

  if (!input || !resultsEl) return;
  _boundModals.add(modalEl);

  const isAdmin = typeof options.isAdmin === 'function'
    ? options.isAdmin
    : () => false;

  const openPanel = typeof options.openPanel === 'function'
    ? options.openPanel
    : () => {};

  let activeIndex = -1;

  let fieldIndex = null;

  // Popover under the search box, sized to its content: fixed, so the nav column can't clip it.
  function placeResults() {
    if (resultsEl.classList.contains('hidden') || typeof resultsEl.getBoundingClientRect !== 'function') return;
    try { _place(); } catch (_) { /* no layout (tests, detached) */ }
  }
  function _place() {
    const st = resultsEl.style;
    Object.assign(st, { position: 'fixed', left: '0px', top: '0px', right: 'auto', minWidth: '0', width: 'max-content' });
    const cb = resultsEl.getBoundingClientRect();
    const box = (input.closest('.settings-nav-search-row') || input).getBoundingClientRect();
    const vw = window.innerWidth || document.documentElement.clientWidth || 0;
    const vh = window.innerHeight || 0;
    const room = Math.max(160, vw - box.left - 12);
    const width = Math.min(room, clamp(cb.width, box.width, 440));
    const top = box.bottom + 4;
    st.width = `${Math.round(width)}px`;
    st.left = `${Math.round(box.left - cb.left)}px`;
    st.top = `${Math.round(top - cb.top)}px`;
    st.maxHeight = `${Math.round(clamp(vh - top - 12, 120, 420))}px`;
  }
  function showResults() {
    resultsEl.classList.remove('hidden');
    placeResults();
  }
  modalEl.addEventListener('scroll', (e) => { if (e.target !== resultsEl) placeResults(); }, true);
  window.addEventListener('resize', placeResults);

  function reset() {
    input.value = '';
    activeIndex = -1;
    clearResults(resultsEl);
    fieldIndex = null;
    const toggle = modalEl.querySelector('#settings-changed-toggle');
    if (toggle) toggle.setAttribute('aria-pressed', 'false');
  }

  function activateResult(button) {
    const panelId = button?.dataset?.settingsSearchResult;
    if (!panelId || !getSettingsPanel(panelId)) return;
    const target = button._settingsOpen;
    if (target && !button._settingsField) {
      reset();
      if (target.open) Promise.resolve(target.open()).catch(() => openPanel(panelId));
      else openSetting({ keys: [target.key], tab: panelId }).catch(() => openPanel(panelId));
      return;
    }

    const field = button._settingsField || _fieldForKey(panelId, button.dataset.settingKey)
      || (button.dataset.settingKey ? fieldForSetting(button.dataset.settingKey) : null) || null;
    openPanel(panelId);
    reset();
    if (field) setTimeout(() => _flash(field), 50);
    else if (button.dataset.settingKey) {
      const key = button.dataset.settingKey;
      Promise.resolve(loadAllPages()).then(() => {
        const late = _fieldForKey(panelId, key) || fieldForSetting(key);
        if (late) setTimeout(() => _flash(late), 50);
      });
    }
  }

  function render() {
    const query = input.value.trim();
    activeIndex = -1;
    resultsEl.replaceChildren();

    if (!query) {
      resultsEl.classList.add('hidden');
      return;
    }

    const pending = loadFieldPages();
    if (pending) pending.then(() => { fieldIndex = null; if (input.value.trim()) render(); });
    const matches = searchSettingsPanels(query, {
      isAdmin: isAdmin(),
    });
    if (!fieldIndex) fieldIndex = buildSettingsFieldIndex(modalEl);
    const fieldMatches = searchSettingsFields(fieldIndex, query, { isAdmin: isAdmin() });

    if (!matches.length && !fieldMatches.length) {
      const empty = document.createElement('div');
      empty.className = 'settings-search-empty';
      empty.textContent = 'No settings found';
      resultsEl.appendChild(empty);
      showResults();
      return;
    }

    for (const panel of matches) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'settings-search-result';
      button.setAttribute('data-settings-search-result', panel.id);
      button.setAttribute('role', 'option');
      button.setAttribute('aria-selected', 'false');

      const label = document.createElement('span');
      label.className = 'settings-search-result-label';
      label.textContent = panel.label;

      const group = document.createElement('span');
      group.className = 'settings-search-result-group';
      group.textContent = groupLabelFor(panel);

      button.append(label, group);
      button.addEventListener('click', () => activateResult(button));
      resultsEl.appendChild(button);
    }

    for (const entry of fieldMatches) {
      const panel = getSettingsPanel(entry.panelId);
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'settings-search-result';
      button.setAttribute('data-settings-search-result', entry.panelId);
      button.setAttribute('data-settings-search-field', '');
      button.setAttribute('role', 'option');
      button.setAttribute('aria-selected', 'false');
      const label = document.createElement('span');
      label.className = 'settings-search-result-label';
      label.textContent = entry.text;
      const group = document.createElement('span');
      group.className = 'settings-search-result-group';
      group.textContent = entry.where || (panel ? panel.label : '');
      button.append(label, group);
      button._settingsField = entry.element;
      if (entry.key || entry.open) button._settingsOpen = entry;
      button.addEventListener('click', () => activateResult(button));
      resultsEl.appendChild(button);
    }

    showResults();
  }

  const changedBtn = modalEl.querySelector('#settings-changed-toggle');
  changedBtn?.closest('.settings-nav-search-wrap')?.classList.add('has-changed-toggle');

  if (typeof MutationObserver === 'function') {
    let redraw = null;
    const observer = new MutationObserver(records => {
      const addsField = (node) => node.nodeType === 1
        && (node.matches(FIELD_SELECTOR) || !!node.querySelector(FIELD_SELECTOR));
      if (!records.some(r => !resultsEl.contains(r.target) && Array.from(r.addedNodes || []).some(addsField))) return;
      fieldIndex = null;
      if (redraw) return;
      redraw = setTimeout(() => {
        redraw = null;
        const showing = input.value.trim() && !resultsEl.classList.contains('hidden')
          && changedBtn?.getAttribute('aria-pressed') !== 'true';
        if (showing) render();
      }, 150);
    });
    observer.observe(modalEl, { childList: true, subtree: true });
  }

  // Latest render wins; toggled-off render draws nothing.
  let changedSeq = 0;
  async function renderChanged() {
    const seq = ++changedSeq;
    activeIndex = -1;
    resultsEl.replaceChildren();
    let data = null;
    try {
      [data] = await Promise.all([
        apiJson('/api/auth/settings/sections'),
        _loadHostNames(),
      ]);
    } catch (_) {}
    if (seq !== changedSeq) return false;
    if (changedBtn && changedBtn.getAttribute('aria-pressed') !== 'true') return false;
    resultsEl.replaceChildren();
    const sections = ((data && data.sections) || []).filter(sec => sec.changed > 0);
    if (!sections.length) {
      const empty = document.createElement('div');
      empty.className = 'settings-search-empty';
      empty.textContent = data ? 'Every setting is at its default' : 'Could not load settings';
      resultsEl.appendChild(empty);
    }
    for (const sec of sections) {
      const head = document.createElement('div');
      head.className = 'settings-search-section-head';
      head.setAttribute('data-changed-section', sec.id);
      const title = document.createElement('span');
      title.textContent = `${sec.label} (${sec.changed})`;
      head.appendChild(title);
      if (sec.keys.some(k => k.changed && k.resettable)) {
        const reset = document.createElement('button');
        reset.type = 'button';
        reset.className = 'admin-btn-sm';
        reset.textContent = 'Reset';
        reset.title = `Put the changed settings of "${sec.label}" back to their defaults`;
        reset.setAttribute('data-reset-section', sec.id);
        reset.addEventListener('click', async event => {
          event.stopPropagation();
          if (!(await confirmSettingsReset(sec))) return;
          reset.disabled = true;
          try {
            const result = await apiJson(`/api/auth/settings/sections/${encodeURIComponent(sec.id)}/reset`, { body: {} });
            announceSettingsReset(sec.id, result);
            if (!(await renderChanged())) return;
            const note = document.createElement('div');
            note.className = 'settings-search-empty';
            note.setAttribute('role', 'status');
            note.textContent = `${sec.label} reset to defaults.`;
            resultsEl.prepend(note);
          } catch (_) {
            reset.disabled = false;
            title.textContent = `${sec.label}: reset failed`;
          }
        });
        head.appendChild(reset);
      }
      resultsEl.appendChild(head);
      for (const row of sec.keys.filter(k => k.changed)) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'settings-search-result';
        button.setAttribute('data-settings-search-result', sec.tab);
        button.setAttribute('data-setting-key', row.key);
        button.setAttribute('role', 'option');
        button.setAttribute('aria-selected', 'false');
        const label = document.createElement('span');
        label.className = 'settings-search-result-label';
        label.textContent = row.label;
        const group = document.createElement('span');
        group.className = 'settings-search-result-group';
        group.textContent = `${_short(row.current)} \u2192 ${_short(row.default)}`;
        button.title = `${row.label}: ${_short(row.current)}, default ${_short(row.default)}`;
        button.append(label, group);
        button.addEventListener('click', () => activateResult(button));
        resultsEl.appendChild(button);
      }
    }
    showResults();
    return true;
  }

  if (changedBtn) {
    changedBtn.addEventListener('click', () => {
      const on = changedBtn.getAttribute('aria-pressed') !== 'true';
      changedBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
      if (on) { input.value = ''; renderChanged(); } else clearResults(resultsEl);
    });
  }

  input.addEventListener('input', () => {
    if (changedBtn) changedBtn.setAttribute('aria-pressed', 'false');
    render();
  });

  input.addEventListener('focus', () => {
    if (input.value.trim()) render();
  });

  input.addEventListener('keydown', event => {
    const buttons = getResultButtons(resultsEl);

    if (event.key === 'Escape') {
      if (!input.value && resultsEl.classList.contains('hidden')) return;
      event.preventDefault();
      event.stopPropagation();
      reset();
      return;
    }

    if (!buttons.length) return;

    if (event.key === 'ArrowDown') {
      event.preventDefault();
      activeIndex = setActiveResult(resultsEl, activeIndex + 1);
      return;
    }

    if (event.key === 'ArrowUp') {
      event.preventDefault();
      activeIndex = setActiveResult(resultsEl, activeIndex - 1);
      return;
    }

    if (event.key === 'Enter') {
      const target = buttons[activeIndex >= 0 ? activeIndex : 0];
      if (!target) return;
      event.preventDefault();
      activateResult(target);
    }
  });

  modalEl.addEventListener('mousedown', event => {
    if (event.target === input || resultsEl.contains(event.target)) return;
    if (changedBtn && changedBtn.contains(event.target)) return;
    if (changedBtn) changedBtn.setAttribute('aria-pressed', 'false');
    clearResults(resultsEl);
    activeIndex = -1;
  });

  return { reset, render };
}
