import { fmtTime, fmtDate } from '../ui/widgets/fmtTime.js';
import { safeUrl } from '../ui/widgets/safeUrl.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import '../search/settings.js';
import { byId } from './dom.js';
import { postSettings as _postSettings } from './api.js';
import { mountCards, settingsSnapshot } from './cards.js';
import { initAgentSettings } from './agent.js';
import { initApprovalSettings } from './approvals.js';
import { initNotificationSettings } from './notificationsPage.js';
import { initTickTickSettings, ticktickSummary, disconnectTickTick } from './ticktick.js';
import { getSettingsRegistryIssues } from './registry.js';
import { bindSettingsSearch } from './search.js';
import { initToolSettings, setSettingsOpener, raiseSettingsAbove } from './toolSettings.js';
import { bindSettingsSidebar } from './sidebar.js';
import { bindSettingsNavigation } from './navigation.js';
import { applyNavGroups } from './navGroups.js';
import { initAccountPages } from './accountPages.js';
import { initDeviceSettings } from './devices.js';
import { initPageLayouts } from './pageLayouts.js';
import {
  bindSettingsDrag,
  bindSettingsClose,
} from './lifecycle.js';
import { bindSettingsPeekToggle } from './peek.js';
import { createSettingsShell } from './shell.js';
import { handleSettingsOauthReturn } from './oauthReturn.js';
import { handleSetupRedirect } from './setupChain.js';
import { isAltGrEvent, IS_MAC } from '../ui/boot/platform.js';
import { DEFAULT_KEYBINDS, KEYBINDS_PREF_URL, mergeKeybinds } from '../ui/boot/keyboardShortcuts.js?v=20261027b9';
import { shortcutWindows, windowIcon, openWindow } from '../ui/window/registry.js';
import { bindMenuDismiss } from '../ui/window/escMenuStack.js';
import { getEmailPresets } from '../ui/boot/appConfig.js';
import { registerContextMenu, itemsFromButtons } from '../ui/widgets/contextMenu.js';
import { errorText, emptyHtml, errorHtml } from '../ui/widgets/panelStates.js';
import { parseHeaderLines } from './headerLines.js';
import { whenPageShown } from './lazy.js';

function _succeeded(data) {
  if (data?.success === false) throw new ApiError(detailText(data, 'Request failed'), 200, data);
  return data;
}
const _failNote = (what, err) => { const why = errorText(err, ''); return why ? `${what} ${why}` : what; };
import { initConnectPages } from './connectPages.js';
import { icon as svgIcon, CONCEPT } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { ApiError, detailText, apiJson } from '../ui/boot/http.js';
import { copyText } from '../ui/widgets/clipboard.js';
import Storage from '../ui/boot/storage.js';

const MCP_USES = [['needed', 'When needed'], ['always', 'In every chat'], ['user', 'Only when I connect it']];
const MCP_USE_HINT = 'When needed: the agent sees one line about the server and connects it when a task needs it. In every chat: its tools are listed from the start. Only when I connect it: you connect it in the chat (Connections in the tools menu).';
const mcpUseOptions = (now = 'needed') => MCP_USES.map(([v, t]) => `<option value="${v}"${v === now ? ' selected' : ''}>${t}</option>`).join('');

registerContextMenu('#unified-integrations-list .intg-card',
  el => [{ label: 'Edit', action: () => el.click() }, ...itemsFromButtons(el)], { order: true });

let initialized = false;
let modalEl = null;
let _authPolicy = { password_min_length: 8 };

/**
 * POST settings patch, then drop appConfig.js snapshot (in `finally`: may have applied).
 * Reads here stay direct fetches: panel is the writer.
 */

const el = byId;
const safeRasterDataUrl = (raw) => safeUrl(raw, { allow: ['data:image'] });

const _shell = createSettingsShell({
  getModal: () => modalEl,
  ensureInitialized: () => { if (!initialized) initAll(); },
  syncAppearanceCheckboxes: () => syncAppearanceCheckboxes(),
  isAdmin: () => !!window._isAdmin,
  getAdminModule: () => window.adminModule,
});



async function _loadEnvSources() {
  try {
    return (await apiJson('/api/auth/settings/env-sources')) || {};
  } catch (e) { return {}; }
}

function _envPlaceholder(input, key, sources, fallback) {
  if (!input) return;
  var name = sources && sources[key];
  input.placeholder = name ? 'Set on the server' : fallback;
  input.title = name ? 'Empty here, so the ' + name + ' environment variable is used. A value saved here wins.' : '';
}


function initAppearance() {
  syncAppearanceCheckboxes();
  syncPrivacyCheckboxes();
  initSwitchBarSettings();
  initDockAreaSettings();

  modalEl.querySelectorAll('[data-ui-key]').forEach(function(chk) {
    chk.addEventListener('change', async function() {
      var key = chk.dataset.uiKey;

      if (window.UI_VIS_ADMIN_ONLY && window.UI_VIS_ADMIN_ONLY.has(key) && !chk.checked && !window._isAdmin) {
        chk.checked = true;
        if (uiModule && uiModule.showToast) {
          uiModule.showToast('Only admins can hide Settings.');
        }
        return;
      }

      var s = window.loadUIVis();
      s[key] = chk.checked;
      window.saveUIVis(s);
      window.applyUIVis(s);
    });
  });

  modalEl.querySelectorAll('[data-privacy-key]').forEach(function(chk) {
    chk.addEventListener('change', function() {
      if (chk.dataset.privacyKey !== 'sensitive-blur') return;
      Storage.set('outis-sensitive-blur', chk.checked ? 'on' : 'off');
      window.dispatchEvent(new CustomEvent('outis-sensitive-blur-change', {
        detail: { enabled: chk.checked }
      }));
    });
  });

  modalEl.querySelectorAll('[data-vis-reset]').forEach(function(btn) {
    btn.addEventListener('click', function() {
      var card = btn.closest('.admin-card');
      if (!card) return;
      var keys = Array.from(card.querySelectorAll('[data-ui-key]'))
        .map(function(c) { return c.dataset.uiKey; })
        .filter(Boolean);
      if (!keys.length) return;
      var extra = _resetCardExtras(card);
      keys = keys.concat(extra.visKeys);
      var s = window.loadUIVis ? window.loadUIVis() : {};
      var before = {};
      keys.forEach(function(k) { if (k in s) before[k] = s[k]; });
      keys.forEach(function(k) { delete s[k]; });
      if (window.saveUIVis) window.saveUIVis(s);
      var undoExtra = extra.reset();
      syncAppearanceCheckboxes();
      syncPrivacyCheckboxes();
      if (window.applyUIVis) window.applyUIVis(s);
      var title = (card.querySelector('h2') || {}).textContent || 'Section';
      if (uiModule && uiModule.showToast) uiModule.undoToastFor(title.trim() + ' reset to defaults', function() {
          var now = window.loadUIVis ? window.loadUIVis() : {};
          Object.assign(now, before);
          if (window.saveUIVis) window.saveUIVis(now);
          undoExtra();
          syncAppearanceCheckboxes();
          syncPrivacyCheckboxes();
          if (window.applyUIVis) window.applyUIVis(now);
        });
    });
  });
}

function _resetCardExtras(card) {
  var none = { visKeys: [], reset: function() { return function() {}; } };
  var look = window.odyLook;
  if (card.id === 'appearance-chat-card') {
    var fields = Array.from(card.querySelectorAll('[data-look^="layout."]'))
      .map(function(e) { return e.dataset.look.split('.')[1]; }).concat(['chatWidth']);
    return { visKeys: ['chat-fullwidth'], reset: function() {
      var layoutBefore = look ? look.layout() : null;
      var blurBefore = Storage.get('outis-sensitive-blur');
      if (look) {
        var defs = look.defaults(), next = look.layout();
        fields.forEach(function(k) { if (k in defs) next[k] = defs[k]; });
        look.setLayout(next);
      }
      Storage.remove('outis-sensitive-blur');
      _blurChanged(false);
      return function() {
        if (look && layoutBefore) look.setLayout(layoutBefore);
        if (blurBefore != null) { Storage.set('outis-sensitive-blur', blurBefore); _blurChanged(blurBefore === 'on'); }
      };
    } };
  }
  return none;
}

function _blurChanged(on) {
  window.dispatchEvent(new CustomEvent('outis-sensitive-blur-change', { detail: { enabled: on } }));
}

function _switchBarStore() { return window.odyWindowLayout || null; }

function syncSwitchBarFields() {
  var store = _switchBarStore();
  if (!store) return;
  var p = store.switchBar();
  var d = store.switchBarDefaults();
  var on = el('set-switchbar-on');
  var space = el('set-switchbar-space');
  var show = el('set-switchbar-show');
  if (on) {
    on.checked = !!p.on;
    var tile = on.closest('.vis-row');
    if (tile) tile.classList.toggle('set-changed', on.checked !== !!d.on);
  }
  if (space) { space.value = p.space; space.disabled = !p.on; }
  if (show) { show.value = p.show; show.disabled = !p.on; }
  if (store.chatPane) {
    var cp = store.chatPane();
    var cd = store.chatPaneDefaults();
    var pin = el('set-chatpane-on');
    var corner = el('set-chatpane-corner');
    if (pin) {
      pin.checked = !!cp.on;
      var ptile = pin.closest('.vis-row');
      if (ptile) ptile.classList.toggle('set-changed', pin.checked !== !!cd.on);
    }
    if (corner) { corner.value = cp.corner; corner.disabled = !cp.on; }
  }
}

function initSwitchBarSettings() {
  var store = _switchBarStore();
  if (!store) return;
  syncSwitchBarFields();
  var on = el('set-switchbar-on');
  var space = el('set-switchbar-space');
  var show = el('set-switchbar-show');
  if (on) on.addEventListener('change', function() { store.setSwitchBar({ on: on.checked }); });
  if (space) space.addEventListener('change', function() { store.setSwitchBar({ space: space.value }); });
  if (show) show.addEventListener('change', function() { store.setSwitchBar({ show: show.value }); });
  var pin = el('set-chatpane-on');
  var corner = el('set-chatpane-corner');
  if (pin && store.setChatPane) pin.addEventListener('change', function() { store.setChatPane({ on: pin.checked }); });
  if (corner && store.setChatPane) corner.addEventListener('change', function() { store.setChatPane({ corner: corner.value }); });
  window.addEventListener('outis:window-layout-prefs', syncSwitchBarFields);
  var reset = modalEl.querySelector('[data-switchbar-reset]');
  if (reset) reset.addEventListener('click', function() {
    var before = store.switchBar();
    var paneBefore = store.chatPane ? store.chatPane() : null;
    store.setSwitchBar(store.switchBarDefaults());
    if (paneBefore) store.setChatPane(store.chatPaneDefaults());
    if (uiModule && uiModule.showToast) uiModule.undoToastFor('Windows reset to defaults', function() { store.setSwitchBar(before); if (paneBefore) store.setChatPane(paneBefore); });
  });
}

function _dockStore() { return window.odyDockAreas || null; }

function syncDockAreaFields() {
  var store = _dockStore();
  if (!store) return;
  var st = store.layoutState();
  ['top', 'bottom'].forEach(function(a) {
    var chk = el('set-dock-' + a);
    if (!chk) return;
    chk.checked = !!st.areaOn[a];
    var tile = chk.closest('.vis-row');
    if (tile) tile.classList.toggle('set-changed', chk.checked);
  });
  var icons = el('set-dock-stripe-icons');
  if (icons && store.stripeIconSize) {
    icons.value = store.stripeIconSize();
    var iconRow = icons.closest('.settings-row');
    if (iconRow) iconRow.classList.toggle('set-changed', icons.value !== 'medium');
  }
}

function initDockAreaSettings() {
  var store = _dockStore();
  if (!store || !el('appearance-layout-dock')) return;
  syncDockAreaFields();
  ['top', 'bottom'].forEach(function(a) {
    var chk = el('set-dock-' + a);
    if (chk) chk.addEventListener('change', function() { store.setAreaOn(a, chk.checked); syncDockAreaFields(); });
  });
  var icons = el('set-dock-stripe-icons');
  if (icons && store.setStripeIconSize) icons.addEventListener('change', function() { store.setStripeIconSize(icons.value); syncDockAreaFields(); });
  window.addEventListener('outis:dock-layout', syncDockAreaFields);
  window.addEventListener('outis:window-layout-prefs', syncDockAreaFields);
  var reset = modalEl.querySelector('[data-dock-reset]');
  if (reset) reset.addEventListener('click', function() {
    var before = store.dockSnapshot();
    var beforeIcons = store.stripeIconSize ? store.stripeIconSize() : null;
    store.applyDockSnapshot(null);
    if (store.setStripeIconSize) store.setStripeIconSize(null);
    syncDockAreaFields();
    if (uiModule && uiModule.showToast) uiModule.undoToastFor('Dock areas reset to defaults', function() {
        store.applyDockSnapshot(before);
        if (beforeIcons && store.setStripeIconSize) store.setStripeIconSize(beforeIcons);
        syncDockAreaFields();
      });
  });
}

function syncAppearanceCheckboxes() {
  var s = window.loadUIVis ? window.loadUIVis() : {};
  var defaultOff = window.UI_VIS_DEFAULT_OFF || new Set();
  modalEl.querySelectorAll('[data-ui-key]').forEach(function(chk) {
    var key = chk.dataset.uiKey;
    chk.checked = key in s ? s[key] !== false : !defaultOff.has(key);
    var tile = chk.closest('.vis-row');
    if (tile) tile.classList.toggle('set-changed', chk.checked === defaultOff.has(key));
  });
}

function syncPrivacyCheckboxes() {
  modalEl.querySelectorAll('[data-privacy-key="sensitive-blur"]').forEach(function(chk) {
    chk.checked = Storage.get('outis-sensitive-blur') === 'on';
  });
}


const SHORTCUT_DEFAULTS = DEFAULT_KEYBINDS;

const SHORTCUT_ICONS = {
  quick_add:      svgIcon('circle-plus', { size: 14 }),
  search:         svgIcon('search', { size: 14 }),
  switch_chat:    svgIcon('message-square', { size: 14 }),
  switch_project: svgIcon('briefcase', { size: 14 }),
  new_session:    svgIcon('plus', { size: 14 }),
  fav_session:    svgIcon('star', { size: 14 }),
  delete_session: svgIcon('trash-2', { size: 14 }),
  cancel:         svgIcon('x', { size: 14 }),
  tts:            svgIcon('volume-1', { size: 14 }),
  incognito:      svgIcon('incognito', { size: 14 }),
  settings:       svgIcon('settings', { size: 14 }),
  focus_input:    svgIcon('message-square', { size: 14 }),
  toggle_fullscreen: svgIcon('maximize', { size: 14 }),
  ...Object.fromEntries(shortcutWindows().map(w => [`open_${w.key}`, windowIcon(w, { size: 14 })])),
};

const SHORTCUT_CONFIRM_SVG = svgIcon('check', { size: 13 });

const SHORTCUT_LABELS = {
  search:         'Search everything',
  switch_chat:    'Switch chat (Chats panel)',
  switch_project: 'Switch project (Projects panel)',
  quick_add:      'Quick add (note, task, page, memory)',
  new_session:    'New chat',
  fav_session:    'Favourite chat',
  delete_session: 'Move chat to Trash',
  cancel:         'Stop generating',
  tts:            'Play/stop TTS',
  incognito:      'Toggle Nobody mode',
  settings:       'Close / reopen last window',
  focus_input:    'Focus chat input',
  toggle_fullscreen: 'Fullscreen the front window',
  ...Object.fromEntries(shortcutWindows().map(w => [`open_${w.key}`, `Open ${w.label}`])),
};

const SHORTCUT_CATEGORIES = [
  { name: 'Navigation', keys: ['search', 'quick_add', 'focus_input', 'settings', 'switch_project'] },
  { name: 'Chats', keys: ['switch_chat', 'new_session', 'fav_session', 'delete_session'] },
  { name: 'Tools', keys: ['incognito', 'tts', 'cancel', 'toggle_fullscreen'] },
  { name: 'Open tools', keys: shortcutWindows().map(w => `open_${w.key}`) },
];

const WINDOW_SLOT_COMBOS = Array.from({ length: 9 }, (_, i) => `ctrl+alt+${i + 1}`);

function _formatKeyCaps(combo) {
  if (!combo) return '<span class="shortcut-unset">Set</span>';
  return combo.split('+').map(p => {
    let label;
    if (p === 'ctrl') label = IS_MAC ? 'Cmd' : 'Ctrl';
    else if (p === 'alt') label = IS_MAC ? 'Option' : 'Alt';
    else if (p === 'shift') label = 'Shift';
    else if (p === 'meta') label = 'Cmd';
    else if (p === 'escape') label = 'Esc';
    else if (p === ',') label = ',';
    else if (p === '/') label = '/';
    else if (p === 'space') label = 'Space';
    else label = p.charAt(0).toUpperCase() + p.slice(1);
    return `<kbd>${esc(label)}</kbd>`;
  }).join('');
}

function _comboFromEvent(e) {
  if (isAltGrEvent(e)) return '';
  const parts = [];
  if (e.ctrlKey || e.metaKey) parts.push('ctrl');
  if (e.altKey) parts.push('alt');
  if (e.shiftKey) parts.push('shift');
  const key = e.key.toLowerCase();
  if (!['control', 'alt', 'shift', 'meta'].includes(key)) {
    parts.push(key === ' ' ? 'space' : key);
  }
  return parts.join('+');
}

let activeRebindCleanup = null;
function _endRebind() {
  const fn = activeRebindCleanup;
  activeRebindCleanup = null;
  if (fn) fn();
}

/** Changed entries only; defaults stay implicit. */
function _keybindDiff(map) {
  return Object.fromEntries(Object.entries(map).filter(([a, c]) => c !== (SHORTCUT_DEFAULTS[a] ?? '')));
}

async function initShortcuts() {
  const listEl = el('shortcuts-list');
  const resetBtn = el('shortcuts-reset-btn');
  if (!listEl) return;

  let keybinds = { ...SHORTCUT_DEFAULTS };
  let saved = { ...keybinds };
  let loaded = false;
  async function loadKeybinds() {
    try {
      keybinds = mergeKeybinds((await apiJson(KEYBINDS_PREF_URL)).value);
      saved = { ...keybinds };
      loaded = true;
    } catch (e) {
      loaded = false;
    }
  }
  await loadKeybinds();

  document.addEventListener('outis:settings-panel-activated', (e) => {
    if (e?.detail?.tab !== 'shortcuts') _endRebind();
  });

  function _findConflicts() {
    const comboMap = {};
    for (const [action, combo] of Object.entries(keybinds)) {
      if (!combo) continue;
      if (!comboMap[combo]) comboMap[combo] = [];
      comboMap[combo].push(action);
    }
    const conflicts = new Map();
    for (const [combo, actions] of Object.entries(comboMap)) {
      if (actions.length > 1) actions.forEach(a => conflicts.set(a, 'Duplicate shortcut'));
      else if (WINDOW_SLOT_COMBOS.includes(combo)) conflicts.set(actions[0], 'Taken by a window slot (Ctrl+Alt+1..9)');
    }
    return conflicts;
  }

  function render() {
    _endRebind();
    listEl.innerHTML = '';
    const conflicts = _findConflicts();

    for (const cat of SHORTCUT_CATEGORIES) {
      const catHeader = document.createElement('div');
      catHeader.className = 'shortcut-category';
      catHeader.textContent = cat.name;
      listEl.appendChild(catHeader);

      for (const action of cat.keys) {
        if (!(action in keybinds)) continue;
        const combo = keybinds[action];
        const label = SHORTCUT_LABELS[action] || action;
        const icon = SHORTCUT_ICONS[action] || '';
        const isCustom = combo !== (SHORTCUT_DEFAULTS[action] || '');
        const hasConflict = combo && conflicts.has(action);
        const row = document.createElement('div');
        row.className = 'shortcut-row' + (hasConflict ? ' shortcut-conflict' : '') + (isCustom ? ' set-changed' : '');
        row.dataset.action = action;
        row.innerHTML = `
          <span class="shortcut-label"><span class="shortcut-icon">${icon}</span>${esc(label)}${hasConflict ? `<span class="shortcut-warn" title="${esc(conflicts.get(action))}">!</span>` : ''}</span>
          <div class="shortcut-controls">
            <span class="shortcut-hint" hidden></span>
            <button class="shortcut-key${combo ? '' : ' shortcut-key-unset'}" data-action="${action}" title="Click to rebind">${_formatKeyCaps(combo)}</button>
            <button class="shortcut-action-btn shortcut-clear-btn" data-action="${action}" title="Clear (no shortcut)" aria-label="Clear ${esc(label)}"${combo ? '' : ' style="visibility:hidden"'}>${svgIcon('x', { size: 13 })}</button>
            <button class="shortcut-action-btn ${isCustom ? 'is-reset' : ''}" data-action="${action}" title="${isCustom ? 'Reset to default' : 'Confirm'}" style="${isCustom ? '' : 'visibility:hidden'}">
              ${isCustom
                ? svgIcon('rotate-ccw', { size: 13 })
                : SHORTCUT_CONFIRM_SVG}
            </button>
          </div>
        `;
        listEl.appendChild(row);
      }
      if (cat.name === 'Open tools') {
        const slots = document.createElement('div');
        slots.className = 'shortcut-row shortcut-row-fixed';
        slots.dataset.action = 'window_slots';
        slots.innerHTML = `<span class="shortcut-label"><span class="shortcut-icon">${svgIcon('columns-3', { size: 14 })}</span>Window slots (stripe order)</span>
          <div class="shortcut-controls"><span class="shortcut-key" title="Fixed: the first nine windows in stripe order">${_formatKeyCaps('ctrl+alt')}<kbd>1..9</kbd></span><span class="shortcut-action-btn" aria-hidden="true" style="visibility:hidden"></span><span class="shortcut-action-btn" aria-hidden="true" style="visibility:hidden"></span></div>`;
        listEl.appendChild(slots);
      }
    }

    listEl.querySelectorAll('button.shortcut-key').forEach(btn => {
      btn.addEventListener('click', () => startRebind(btn));
    });

    listEl.querySelectorAll('.shortcut-clear-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        const action = btn.dataset.action;
        keybinds[action] = '';
        saveKeybinds();
        render();
      });
    });

    listEl.querySelectorAll('.shortcut-action-btn.is-reset').forEach(btn => {
      btn.addEventListener('click', () => {
        if (btn.closest('.shortcut-row')?.querySelector('.shortcut-key.listening')) return;
        const action = btn.dataset.action;
        const before = keybinds[action];
        keybinds[action] = SHORTCUT_DEFAULTS[action];
        saveKeybinds({ silent: true });
        render();
        if (uiModule && uiModule.showToast) uiModule.undoToastFor(`${SHORTCUT_LABELS[action] || action} reset`, () => { keybinds[action] = before; saveKeybinds({ silent: true }); render(); });
      });
    });
  }

  function startRebind(btn) {
    _endRebind();
    const action = btn.dataset.action;
    const row = btn.closest('.shortcut-row');
    const actionBtn = row.querySelector('.shortcut-action-btn:not(.shortcut-clear-btn)');
    const hintEl = row.querySelector('.shortcut-hint');

    btn.classList.add('listening');
    btn.textContent = 'Press keys...';
    actionBtn.innerHTML = SHORTCUT_CONFIRM_SVG;
    actionBtn.classList.remove('is-reset');
    actionBtn.style.visibility = 'visible';
    actionBtn.title = 'Confirm';
    if (hintEl) {
      hintEl.hidden = false;
      hintEl.textContent = '';
    }

    let pendingCombo = null;

    const confirmHandler = () => {
      if (pendingCombo) {
        keybinds[action] = pendingCombo;
        saveKeybinds();
      }
      render();
    };
    actionBtn.addEventListener('click', confirmHandler, { once: true });

    function restoreRow() {
      btn.innerHTML = _formatKeyCaps(keybinds[action]);
      const isCustom = keybinds[action] !== (SHORTCUT_DEFAULTS[action] || '');
      if (isCustom) {
        actionBtn.innerHTML = svgIcon('rotate-ccw', { size: 13 });
        actionBtn.classList.add('is-reset');
        actionBtn.title = 'Reset to default';
      } else {
        actionBtn.style.visibility = 'hidden';
      }
    }

    function onKey(e) {
      if (!btn.isConnected || !btn.getClientRects().length) { _endRebind(); return; }
      e.preventDefault();
      e.stopImmediatePropagation();

      if (e.key === 'Escape') {
        _endRebind();
        return;
      }

      if (e.key === 'Enter' && pendingCombo) {
        confirmHandler();
        return;
      }

      const combo = _comboFromEvent(e);
      if (!combo || combo === 'ctrl' || combo === 'alt' || combo === 'shift' || combo === 'ctrl+alt' || combo === 'ctrl+shift' || combo === 'alt+shift' || combo === 'ctrl+alt+shift') return;

      pendingCombo = combo;
      btn.innerHTML = _formatKeyCaps(combo);
      if (hintEl) hintEl.textContent = WINDOW_SLOT_COMBOS.includes(combo)
        ? 'Taken by a window slot' : '↵ Enter to save';
    }

    activeRebindCleanup = () => {
      btn.classList.remove('listening');
      if (hintEl) { hintEl.hidden = true; hintEl.textContent = ''; }
      window.removeEventListener('keydown', onKey, true);
      actionBtn.removeEventListener('click', confirmHandler);
      restoreRow();
    };

    // Window capture: runs before the Escape that closes Settings.
    window.addEventListener('keydown', onKey, true);
  }

  async function saveKeybinds({ silent = false } = {}) {
    if (!loaded) {
      await loadKeybinds();
      render();
      if (uiModule && uiModule.showError) {
        uiModule.showError(loaded ? 'Your saved shortcuts were not loaded before; they are shown now. Set this one again.'
          : 'Shortcuts could not be loaded, so nothing was saved. Reopen Settings and try again.');
      }
      return false;
    }
    const want = { ...keybinds };
    try {
      await apiJson(KEYBINDS_PREF_URL, { method: 'PUT', body: { value: _keybindDiff(want) }, fallback: 'Could not save the shortcut' });
      saved = want;
      window._outisKeybinds = { ...want };
      if (!silent && uiModule && uiModule.showToast) uiModule.showToast('Shortcut saved');
      return true;
    } catch (e) {
      keybinds = { ...saved };
      render();
      if (uiModule && uiModule.showError) uiModule.showError(errorText(e, 'Could not save the shortcut.'));
      return false;
    }
  }

  if (resetBtn) {
    resetBtn.addEventListener('click', async () => {
      const before = { ...keybinds };
      keybinds = { ...SHORTCUT_DEFAULTS };
      render();
      if (!(await saveKeybinds({ silent: true }))) return;
      if (uiModule && uiModule.showToast) uiModule.undoToastFor('Shortcuts reset to defaults', async () => { keybinds = before; render(); await saveKeybinds({ silent: true }); });
    });
  }

  render();
}

function initAccount() {
  whenPageShown(el('settings-account-username'), () => fetch('/api/auth/status', { credentials: 'same-origin' })
    .then(r => r.json())
    .then(d => {
      const nameEl = el('settings-account-username');
      const roleEl = el('settings-account-role');
      const avatarEl = el('settings-account-avatar');
      if (d.auth_disabled) {
        if (nameEl) nameEl.textContent = 'Sign-in is off';
        if (roleEl) roleEl.textContent = 'Anyone who can open this page has full access. Set AUTH_ENABLED=true to ask for a password.';
        if (avatarEl) avatarEl.hidden = true;
        return;
      }
      if (nameEl) nameEl.textContent = d.username || 'Unknown';
      if (roleEl) roleEl.textContent = d.is_admin ? 'Admin' : 'User';
      if (avatarEl) {
        const initial = (d.username || '?')[0].toUpperCase();
        avatarEl.textContent = initial;
      }
    }).catch(() => {}), 'account-status');

  whenPageShown(el('settings-pw-new'), () => apiJson('/api/auth/policy')
    .then(policy => {
      if (!policy) return;
      _authPolicy = policy;
      const pwNew = el('settings-pw-new');
      if (pwNew) pwNew.placeholder = `At least ${policy.password_min_length} characters`;
    }).catch(() => {}), 'account-policy');

  const saveBtn = el('settings-pw-save');
  const msgEl = el('settings-pw-msg');
  if (saveBtn) {
    saveBtn.addEventListener('click', async () => {
      const cur = el('settings-pw-current').value;
      const nw = el('settings-pw-new').value;
      const conf = el('settings-pw-confirm').value;
      msgEl.style.color = '';
      if (!cur || !nw) { msgEl.textContent = 'Fill in all fields'; msgEl.style.color = 'var(--red)'; return; }
      if (nw.length < _authPolicy.password_min_length) { msgEl.textContent = `Min ${_authPolicy.password_min_length} characters`; msgEl.style.color = 'var(--red)'; return; }
      if (nw !== conf) { msgEl.textContent = 'Passwords don\'t match'; msgEl.style.color = 'var(--red)'; return; }
      saveBtn.disabled = true;
      try {
        await apiJson('/api/auth/change-password', { body: { current_password: cur, new_password: nw }, fallback: 'Failed' });
        msgEl.style.color = 'var(--green)';
        msgEl.textContent = 'Password updated. Other browsers and devices were signed out.';
        el('settings-pw-current').value = '';
        el('settings-pw-new').value = '';
        el('settings-pw-confirm').value = '';
        document.dispatchEvent(new CustomEvent('outis:devices-changed'));
      } catch (e) {
        msgEl.style.color = 'var(--red)';
        msgEl.textContent = e.message;
      } finally {
        saveBtn.disabled = false;
      }
    });
  }

  const tfaContent = el('settings-2fa-content');
  if (tfaContent) {
    async function render2FA() {
      if (el('settings-2fa-card')?.hidden) return;
      try {
        const res = await fetch('/api/auth/2fa/status', { credentials: 'same-origin' });
        const data = await res.json();
        if (data.enabled) {
          tfaContent.innerHTML = `
            <div class="tfa-status">
              <span class="tfa-on">${svgIcon('check', { size: 14 })} Enabled</span>
              <span class="admin-toggle-sub">Authenticator app required on login</span>
            </div>
            <input id="tfa-disable-pw" class="data-input tfa-input" type="password" placeholder="Enter password to disable" autocomplete="current-password">
            <div class="settings-row set-row-actions">
              <span id="tfa-msg" class="tfa-msg" role="status" aria-live="polite"></span>
              <button class="admin-btn-sm" id="tfa-disable-btn">Disable 2FA</button>
            </div>`;
          el('tfa-disable-btn').addEventListener('click', async () => {
            const pw = el('tfa-disable-pw').value;
            const msg = el('tfa-msg');
            if (!pw) { msg.textContent = 'Enter your password'; msg.style.color = 'var(--red)'; return; }
            try {
              await apiJson('/api/auth/2fa/disable', { body: { password: pw }, fallback: 'Failed' });
              render2FA();
            } catch (e) { msg.textContent = e.message; msg.style.color = 'var(--red)'; }
          });
        } else {
          tfaContent.innerHTML = `
            <div class="admin-toggle-sub">Add an extra layer of security with an authenticator app (Aegis, Google Authenticator, etc.)</div>
            <div class="settings-row set-row-actions">
              <span id="tfa-msg" class="tfa-msg" role="status" aria-live="polite"></span>
              <button class="admin-btn-add" id="tfa-setup-btn">Set up 2FA</button>
            </div>`;
          el('tfa-setup-btn').addEventListener('click', async () => {
            const msg = el('tfa-msg');
            try {
              const setup = await apiJson('/api/auth/2fa/setup', { method: 'POST', fallback: 'Failed' });
              const qrCode = safeRasterDataUrl(setup.qr_code);
              tfaContent.innerHTML = `
                ${qrCode ? `<div class="tfa-qr"><img src="${esc(qrCode)}" alt="QR Code"></div>` : ''}
                <div class="admin-toggle-sub tfa-center">Scan with your authenticator app, or enter manually:</div>
                <div class="tfa-secret">${esc(setup.secret)}</div>
                <input id="tfa-verify-code" class="data-input tfa-input tfa-code" type="text" placeholder="Enter 6-digit code to verify" autocomplete="one-time-code" inputmode="numeric" maxlength="8">
                <div class="admin-toggle-sub">Nothing changes until you verify a code.</div>
                <div class="settings-row set-row-actions">
                  <span id="tfa-msg" class="tfa-msg" role="status" aria-live="polite"></span>
                  <button class="admin-btn-sm" id="tfa-cancel-btn">Cancel</button>
                  <button class="admin-btn-add" id="tfa-verify-btn">Verify and turn on</button>
                </div>`;
              el('tfa-verify-code').focus();
              el('tfa-cancel-btn').addEventListener('click', () => render2FA());
              el('tfa-verify-btn').addEventListener('click', async () => {
                const code = el('tfa-verify-code').value.trim();
                const vmsg = el('tfa-msg');
                if (!code) { vmsg.textContent = 'Enter the code'; vmsg.style.color = 'var(--red)'; return; }
                try {
                  const result = await apiJson('/api/auth/2fa/confirm', { body: { code }, fallback: 'Invalid code' });
                  const codes = result.backup_codes || [];
                  tfaContent.innerHTML = `
                    <div class="tfa-on">${svgIcon('check', { size: 14 })} 2FA is on.</div>
                    <div class="admin-toggle-sub">Save these backup codes somewhere safe. Each can be used once if you lose your authenticator:</div>
                    <div class="tfa-codes">${codes.map(c => `<div>${esc(c)}</div>`).join('')}</div>
                    <button class="admin-btn-add" id="tfa-done-btn">Done</button>`;
                  el('tfa-done-btn').addEventListener('click', () => render2FA());
                } catch (e) { vmsg.textContent = e.message; vmsg.style.color = 'var(--red)'; }
              });
            } catch (e) { msg.textContent = e.message; msg.style.color = 'var(--red)'; }
          });
        }
      } catch (_) {
        tfaContent.innerHTML = errorHtml({ text: 'The two-factor status could not be loaded.', compact: true });
      }
    }
    whenPageShown(tfaContent, render2FA, 'account-2fa');
  }

  const logoutBtn = el('settings-logout-btn');
  if (logoutBtn) {
    logoutBtn.addEventListener('mouseenter', () => { logoutBtn.style.opacity = '1'; logoutBtn.style.borderColor = 'var(--red)'; logoutBtn.style.color = 'var(--red)'; });
    logoutBtn.addEventListener('mouseleave', () => { logoutBtn.style.opacity = ''; logoutBtn.style.borderColor = ''; logoutBtn.style.color = ''; });
    logoutBtn.addEventListener('click', async () => {
      try { await fetch('/api/auth/logout', { method: 'POST' }); } catch (_) {}
      // SECURITY: wipe client state on logout so next user inherits nothing; keep "outis-last-user" for login
      // form.
      const _keepKeys = new Set(['outis-last-user']);
      Storage.keys().filter(k => !_keepKeys.has(k)).forEach(k => Storage.remove(k));
      Storage.session.clear();
      window.location.href = '/login';
    });
  }
}

function initAll() {
  modalEl = el('settings-modal');
  applyNavGroups(modalEl);

  bindSettingsNavigation(modalEl, {
    openAdminTab: _shell.openAdminTab,
    onPanelActivated: _shell.onPanelActivated,
  });

  bindSettingsSearch(modalEl, {
    isAdmin: () => !!window._isAdmin,
    openPanel(tab) {
      const button = modalEl.querySelector(`[data-settings-tab="${tab}"]`);
      if (button) button.click();
    },
  });

  bindSettingsSidebar(modalEl);

  const registryIssues = getSettingsRegistryIssues(modalEl);
  if (registryIssues.length) {
    console.warn('Settings registry/DOM mismatch:', registryIssues);
  }

  bindSettingsDrag(modalEl);

  bindSettingsClose(modalEl, {
    closeSettings: close,
    isTouchInsideModal: () => uiModule.isTouchInsideModal(),
  });


  bindSettingsPeekToggle(modalEl);
  initialized = true;
  mountCards(modalEl);
  initAgentSettings();
  initApprovalSettings();
  initAppearance();
  initShortcuts();
  initAccount();
  initEmailAccountsSettings();
  initReminderSettings();
  initNotificationSettings();
  initUnifiedIntegrations();
  initTickTickSettings();
  initConnectPages();
  initToolSettings(modalEl);
  initAccountPages(modalEl);
  initDeviceSettings(modalEl);
  initPageLayouts(modalEl);
}


function notifyIntegrationsChanged() {
  try {
    window.dispatchEvent(new CustomEvent('outis-integrations-changed'));
  } catch (_) {}
}

async function initReminderSettings() {
  const root = el('settings-modal');
  if (!root) return;

  const pubUrlIn = el('set-app-public-url');
  const pubUrlMsg = el('set-app-public-url-msg');
  if (pubUrlIn) await new Promise(resolve => whenPageShown(pubUrlIn, resolve, 'public-url'));
  if (pubUrlIn) {
    try {
      const s = await settingsSnapshot();
      pubUrlIn.value = s.app_public_url || '';
    } catch (_) {}
    _envPlaceholder(pubUrlIn, 'app_public_url', await _loadEnvSources(), pubUrlIn.placeholder);
    let pubDebounce;
    pubUrlIn.addEventListener('input', () => {
      clearTimeout(pubDebounce);
      pubDebounce = setTimeout(async () => {
        try {
          const val = pubUrlIn.value.trim().replace(/\/+$/, '');
          await _postSettings({ app_public_url: val });
          if (pubUrlMsg) {
            pubUrlMsg.textContent = val ? 'Saved' : 'Cleared (deep-links disabled)';
            pubUrlMsg.style.color = 'var(--green)';
            setTimeout(() => { pubUrlMsg.textContent = ''; }, 2000);
          }
        } catch (_) {
          if (pubUrlMsg) { pubUrlMsg.textContent = 'Save failed'; pubUrlMsg.style.color = 'var(--red)'; }
        }
      }, 600);
    });
  }
}

async function initEmailAccountsSettings() {
  const root = el('settings-modal');
  if (!root || !root.querySelector('[data-settings-panel="email"]')) return;

  const emailPreferences = el('settings-email-preferences');
  if (emailPreferences && emailPreferences.dataset.emailSettingsBound !== '1') {
    emailPreferences.dataset.emailSettingsBound = '1';
    whenPageShown(emailPreferences, async () => {
      try {
        const mod = await import('../ui/boot/lazyModules.js').then(L => L.loaded('email'));
        if (typeof mod.mountEmailSettings === 'function') {
          await mod.mountEmailSettings(emailPreferences);
        }
      } catch (e) {
        console.warn('Failed to mount Email settings', e);
      }
    }, 'email-settings');
  }
  const manageBtn = el('set-email-open-integrations');
  if (manageBtn && manageBtn.dataset.bound !== '1') {
    manageBtn.dataset.bound = '1';
    manageBtn.addEventListener('click', () => open('integrations'));
  }
  const automationsBtn = el('set-email-open-automations');
  if (automationsBtn && automationsBtn.dataset.bound !== '1') {
    automationsBtn.dataset.bound = '1';
    automationsBtn.addEventListener('click', async () => {
      try {
        const mod = await import('../automations/index.js?v=20261027b9');
        const openAutomations = mod.openAutomations || (mod.default && mod.default.openAutomations);
        if (typeof openAutomations === 'function') openAutomations(null, { filter: 'Email' });
        else openWindow('automations');
      } catch (_) {
        openWindow('automations');
      }
    });
  }
}


const INTG_ADD_ITEMS = [
  { id: 'email', label: 'Email account', hint: 'Guided: provider, password, connection test', wizard: 'email_account', icon: 'email' },
  { id: 'discord', label: 'Discord webhook', hint: 'Notifications in a Discord channel', type: 'api', preset: 'discord_webhook', icon: 'push' },
  { id: 'mcp', label: 'Tool server (MCP)', hint: 'Guided: command or address', wizard: 'mcp_server', icon: 'mcp' },
  { id: 'ticktick', label: 'TickTick', hint: 'Guided: sync your tasks both ways', wizard: 'ticktick', icon: 'tasks' },
  { id: 'caldav', label: 'CalDAV calendar', hint: 'A calendar server', type: 'caldav', icon: 'caldav' },
  { id: 'api', label: 'API service', hint: 'Home Assistant, Gitea, Miniflux… or your own', type: 'api', icon: 'api' },
];

const INTG_TYPES = {
  api:     { label: 'API',     icon: svgIcon('link', { size: 14 }) },
  caldav:  { label: 'CalDAV',  icon: svgIcon('calendar-days', { size: 14 }) },
  email:   { label: 'Email',   icon: svgIcon('mail', { size: 14 }) },
  mcp:     { label: 'MCP',     icon: svgIcon('layers', { size: 14 }) },
  push:    { label: 'Push',    icon: svgIcon('bell-dot', { size: 14 }) },
  tasks:   { label: 'Tasks',   icon: svgIcon('square-check-big', { size: 14 }) },
  ticktick: { label: 'TickTick', icon: svgIcon('square-check-big', { size: 14 }) },
};

let _unifiedInited = false;

async function initUnifiedIntegrations() {
  if (_unifiedInited) return;
  _unifiedInited = true;

  const listEl = el('unified-integrations-list');
  const formEl = el('unified-intg-form');
  const addBtn = el('unified-intg-add-btn');
  if (!listEl) return;
  let integrationNotice = '';

  if (formEl && addBtn && addBtn.parentElement && !formEl._addBtnObserved) {
    formEl._addBtnObserved = true;
    const addBtnWrap = addBtn.parentElement;
    const _syncAddBtnWrap = () => {
      const formOpen = formEl.style.display && formEl.style.display !== 'none';
      addBtnWrap.style.display = formOpen ? 'none' : '';
    };
    new MutationObserver(_syncAddBtnWrap).observe(formEl, { attributes: true, attributeFilter: ['style'] });
    _syncAddBtnWrap();
  }

  function _openEmailSettings() {
    open('email');
  }

  async function fetchAll() {
    const [apiRes, calRes, emailAccountsRes, mcpRes, calendarsRes, ticktickRes] = await Promise.all([
      apiJson('/api/auth/integrations').catch(() => ({ integrations: [] })),
      apiJson('/api/calendar/config/accounts').catch(() => ({ accounts: [] })),
      apiJson('/api/email/accounts').catch(() => ({ accounts: [] })),
      apiJson('/api/mcp/servers').catch(() => []),
      apiJson('/api/calendar/calendars').catch(() => ({ calendars: [] })),
      apiJson('/api/integrations/ticktick/status').catch(() => null),
    ]);
    const items = [];
    if (ticktickRes && (ticktickRes.configured || ticktickRes.disconnected_until)) {
      items.push({ type: 'ticktick', id: 'ticktick', name: 'TickTick', detail: ticktickSummary(ticktickRes),
        warn: ticktickRes.last_error ? `Last sync failed: ${ticktickRes.last_error}` : '',
        enabled: !!ticktickRes.configured, data: ticktickRes });
    }
    for (const intg of (apiRes.integrations || [])) {
      items.push({ type: 'api', id: intg.id, name: intg.name || 'Unnamed', detail: intg.base_url || '', enabled: intg.enabled !== false, data: intg });
    }
    for (const acc of (calRes.accounts || [])) {
      items.push({ type: 'caldav', id: acc.id, name: acc.label || 'Calendar (CalDAV)', detail: acc.url, enabled: true, data: acc });
    }
    for (const acc of (emailAccountsRes.accounts || [])) {
      const label = acc.name + (acc.is_default ? ' (default)' : '');
      const detail = [acc.from_address || acc.imap_user, acc.imap_host].filter(Boolean).join(' — ');
      const warn = (acc.enabled !== false && acc.last_check && !acc.last_check.ok) ? `Not connected: ${acc.last_check.error || 'connection failed'}` : '';
      items.push({ type: 'email', id: acc.id, name: label, detail, warn, enabled: acc.enabled !== false, data: acc });
    }
    const mcpList = Array.isArray(mcpRes) ? mcpRes : (mcpRes.servers || []);
    for (const srv of mcpList) {
      const statusText = srv.needs_oauth ? 'needs auth' : srv.status === 'connected' ? `${srv.enabled_tool_count}/${srv.tool_count} tools` : srv.status === 'error' ? 'error' : 'disconnected';
      items.push({ type: 'mcp', id: srv.id || srv.name, name: srv.name || 'MCP Server', detail: statusText, enabled: srv.is_enabled !== false, data: srv });
    }
    return items;
  }

  const _emailChecksStarted = new Set();
  function _emailCheckDot(check) {
    const base = 'width:8px;height:8px;border-radius:50%;flex-shrink:0;';
    if (!check) return `<span class="intg-email-check" style="${base}border:1.5px solid var(--fg);opacity:max(0.45, var(--dim-min));box-sizing:border-box;" title="Not checked yet"></span>`;
    const when = check.at ? fmtTime(check.at) : '';
    if (check.ok) return `<span class="intg-email-check" style="${base}background:var(--color-success);" title="${esc(`Connected (checked ${when})`)}"></span>`;
    return `<span class="intg-email-check" style="${base}background:var(--red);" title="${esc(`Not connected: ${check.error || 'connection failed'} (checked ${when})`)}"></span>`;
  }

  function renderCard(item) {
    const t = INTG_TYPES[item.type] || INTG_TYPES.api;
    const statusDot = item.type === 'email' && item.enabled
      ? _emailCheckDot(item.data?.last_check)
      : item.enabled
      ? '<span style="width:8px;height:8px;border-radius:50%;background:var(--color-success);flex-shrink:0;--notif-glow:var(--color-success);animation:notif-dot-pulse 2s ease-in-out infinite;" title="Active"></span>'
      : '<span style="width:8px;height:8px;border-radius:50%;background:var(--fg);opacity:max(0.3, var(--dim-min));flex-shrink:0" title="Disabled"></span>';
    return `<div class="intg-card" data-intg-id="${item.id}" data-intg-type="${item.type}" style="display:flex;align-items:center;gap:10px;padding:8px 10px;border:1px solid var(--border);border-radius:8px;background:color-mix(in srgb, var(--fg) 3%, transparent);margin-bottom:6px;cursor:pointer;transition:all 0.15s;" title="Click to edit">
      <span style="color:var(--accent);flex-shrink:0">${t.icon}</span>
      <div style="flex:1;min-width:0">
        <div style="font-size:var(--text-sm);font-weight:600;display:flex;align-items:center;gap:6px">${item.name} <span style="font-size:calc(9px * var(--font-scale));text-transform:uppercase;letter-spacing:0.5px;padding:1px 5px;border:1px solid color-mix(in srgb, var(--accent) 50%, transparent);border-radius:3px;color:var(--accent);background:color-mix(in srgb, var(--accent) 12%, transparent);">${t.label}</span></div>
        <div style="font-size:var(--text-xs);opacity:max(0.5, var(--dim-min));overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${item.detail || ''}</div>
        ${item.warn ? `<div class="intg-card-warn" style="font-size:var(--text-xs);color:var(--red);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(item.warn)}</div>` : ''}
      </div>
      ${statusDot}
      <button class="admin-btn-sm intg-del-btn" data-intg-id="${esc(item.id)}" data-intg-type="${esc(item.type)}" data-intg-name="${esc(item.name)}" title="Remove" style="background:none;border:none;padding:4px;cursor:pointer;color:var(--red);opacity:max(0.55, var(--dim-min));display:inline-flex;align-items:center;justify-content:center;">
        ${svgIcon('trash-2', { size: 13 })}
      </button>
    </div>`;
  }

  async function renderList() {
    const items = await fetchAll();
    const noticeHtml = integrationNotice ? `
      <div class="intg-followup-note" style="display:flex;align-items:center;gap:8px;padding:8px 10px;margin-bottom:8px;border:1px solid color-mix(in srgb, var(--accent) 35%, transparent);border-left:3px solid var(--accent);border-radius:5px;background:color-mix(in srgb, var(--accent) 8%, transparent);font-size:var(--text-xs);">
        <span style="flex:1;line-height:1.35">${integrationNotice}</span>
        <button type="button" class="admin-btn-sm intg-open-email-settings" style="white-space:nowrap;">Email settings</button>
      </div>` : '';
    if (items.length === 0) {
      listEl.innerHTML = noticeHtml + emptyHtml({ text: 'No integrations yet.', compact: true });
    } else {
      listEl.innerHTML = noticeHtml + items.map(renderCard).join('');
    }
    listEl.querySelector('.intg-open-email-settings')?.addEventListener('click', (e) => {
      e.stopPropagation();
      _openEmailSettings();
    });
    listEl.querySelectorAll('.intg-card').forEach(card => {
      card.addEventListener('click', (e) => {
        if (e.target.closest('.intg-del-btn')) return;
        const type = card.dataset.intgType;
        const id = card.dataset.intgId;
        listEl.querySelectorAll('.intg-card.intg-card-active').forEach(c => c.classList.remove('intg-card-active'));
        card.classList.add('intg-card-active');
        showForm(type, id);
      });
    });
    listEl.querySelectorAll('.intg-del-btn').forEach(btn => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const intgName = btn.dataset.intgName || 'this integration';
        const isTickTick = btn.dataset.intgType === 'ticktick';
        let question = `Remove "${intgName}"?`;
        if (btn.dataset.intgType === 'email') question = [question, await (await import('../mail/settingsPage.js')).accountRemovalNote(btn.dataset.intgId)].filter(Boolean).join(' ');
        if (!isTickTick && !await window.styledConfirm(question, { confirmText: 'Remove', danger: true })) return;
        const type = btn.dataset.intgType;
        const id = btn.dataset.intgId;
        if (type === 'ticktick') {
          try { await disconnectTickTick(); } catch (err) { uiModule.showError(_failNote('Could not disconnect TickTick.', err)); }
          await renderList();
          return;
        }
        const url = { api: `/api/auth/integrations/${id}`, caldav: `/api/calendar/config/accounts/${id}`,
          email: `/api/email/accounts/${id}`, mcp: `/api/mcp/servers/${id}` }[type];
        if (url) {
          try {
            _succeeded(await apiJson(url, { method: 'DELETE' }));
          } catch (err) {
            uiModule.showError(_failNote(`Could not remove "${intgName}".`, err));
          }
        }
        formEl.style.display = 'none';
        await renderList();
        notifyIntegrationsChanged();
      });
    });
    const unchecked = items.filter(it => it.type === 'email' && it.enabled && !it.data?.last_check && !_emailChecksStarted.has(it.id));
    if (unchecked.length) {
      unchecked.forEach(it => _emailChecksStarted.add(it.id));
      Promise.allSettled(unchecked.map(it => fetch('/api/email/accounts/test', {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ account_id: it.id }),
      }))).then(() => { if (listEl.isConnected) renderList(); });
    }
  }

  function showForm(type, editId, opts = {}) {
    if (type === 'ticktick') {
      formEl.style.display = 'none';
      const card = el('set-ticktick-card');
      card?.scrollIntoView({ block: 'start', behavior: 'smooth' });
      el('set-ticktick-token')?.focus({ preventScroll: true });
      return;
    }
    formEl.style.display = '';
    if (type === 'api') showApiForm(editId, opts);
    else if (type === 'caldav') showCalDavForm(editId);
    else if (type === 'email') showEmailForm(editId);
    else if (type === 'mcp') showMcpForm(editId);
  }

  async function showApiForm(editId, opts = {}) {
    let presets = {};
    try {
      presets = (await apiJson('/api/auth/integrations/presets')).presets || {};
    } catch (_) {}
    const presetEntries = Object.entries(presets);
    const _apiHint = (tip) =>
      `<span class="uf-hint" title="${esc(tip.replace(/<[^>]+>/g, ''))}" aria-label="${esc(tip.replace(/<[^>]+>/g, ''))}" tabindex="0" `
      + `style="display:inline-block;width:13px;height:13px;border-radius:50%;`
      + `border:1px solid currentColor;font-size:calc(9px * var(--font-scale));line-height:11px;text-align:center;`
      + `color:var(--color-muted);margin-left:5px;cursor:help;vertical-align:1px;font-weight:600;">?</span>`;
    // real <select>: datalist breaks in Firefox with autocomplete=off
    const sortedPresets = presetEntries.sort((a, b) => (a[1].name || a[0]).localeCompare(b[1].name || b[0]));
    const selectOpts = sortedPresets
      .map(([k, p]) => `<option value="${k}">${esc(p.name || k)}</option>`)
      .join('');
    const _apiLetter = (letter, bg) => `<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" style="flex-shrink:0"><circle cx="12" cy="12" r="11" fill="${bg}"/><text x="12" y="16.5" font-size="13" font-weight="700" text-anchor="middle" fill="#fff" font-family="system-ui,sans-serif">${letter}</text></svg>`;
    const _apiCustomIco = svgIcon('link', { attrs: 'style="flex-shrink:0;opacity:0.7"' });
    const API_PRESET_LOGO = {
      miniflux:        _apiLetter('M', '#214c87'),
      gitea:           _apiLetter('G', '#609926'),
      linkding:        _apiLetter('L', '#1f2937'),
      home_assistant:  _apiLetter('H', '#41bdf5'),
      freshrss:        _apiLetter('R', '#ef6c00'),
    };
    const _apiIconFor = (k) => {
      if (!k) return _apiCustomIco;
      if (API_PRESET_LOGO[k]) return API_PRESET_LOGO[k];
      const first = (presets[k]?.name || k).trim().charAt(0).toUpperCase() || '?';
      return _apiLetter(first, '#6b7280');
    };
    const _apiRows = [['', 'Custom (no preset)'], ...sortedPresets.map(([k, p]) => [k, p.name || k])]
      .map(([k, label]) => `<button type="button" class="ufapi-option" data-value="${esc(k)}" style="display:flex;align-items:center;gap:10px;width:100%;padding:8px 10px;background:transparent;border:0;color:var(--fg);font:inherit;cursor:pointer;text-align:left;">${_apiIconFor(k)}<span>${esc(label)}</span></button>`).join('');
    formEl.innerHTML = `
      <div class="admin-card" style="margin-top:8px">
        <h2 style="font-size:var(--text-md);display:flex;align-items:center;gap:6px;">${svgIcon('link', { size: 14, attrs: 'style="color:var(--accent);flex-shrink:0;"' })}API integration</h2>
        <div class="settings-col">
          <div class="settings-row"><label class="settings-label">Preset</label>
            <div style="position:relative;flex:1;min-width:0;">
              <select id="uf-api-preset" tabindex="-1" aria-hidden="true" style="position:absolute;width:1px;height:1px;opacity:0;pointer-events:none;"><option value="">Custom (no preset)</option>${selectOpts}</select>
              <button type="button" id="uf-api-preset-trigger" class="settings-select" style="display:flex;align-items:center;gap:10px;cursor:pointer;text-align:left;width:100%;padding-right:24px;position:relative;">
                <span class="ufapi-icon" style="display:inline-flex;align-items:center;">${_apiCustomIco}</span>
                <span class="ufapi-label" style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">Custom (no preset)</span>
                <span aria-hidden="true" style="position:absolute;right:8px;top:50%;transform:translateY(-50%);opacity:max(0.5, var(--dim-min));font-size:calc(10px * var(--font-scale));pointer-events:none;">▾</span>
              </button>
              <div id="uf-api-preset-menu" style="display:none;position:absolute;top:calc(100% + 2px);left:0;right:0;z-index:1000;background:var(--panel);border:1px solid var(--border);border-radius:6px;max-height:340px;overflow-y:auto;box-shadow:0 6px 18px rgba(0,0,0,0.25);">${_apiRows}</div>
            </div>
          </div>
          <div class="settings-row"><label class="settings-label">Name</label><input id="uf-api-name" class="settings-input" placeholder="My Service"></div>
          <div class="settings-row"><label class="settings-label">Base URL</label><input id="uf-api-url" class="settings-input" placeholder="http://localhost:8080"></div>
          <div class="settings-row"><label class="settings-label">Auth${_apiHint('How this service expects the credential to be sent. <b>Bearer</b> = sends "Authorization: Bearer YOUR_KEY" (most modern APIs, OpenAI-style). <b>Header</b> = sends YOUR_KEY verbatim under a header name you choose (Miniflux uses X-Auth-Token). <b>Basic</b> = HTTP basic auth (user:pass). <b>None</b> = the API is open / no auth.')}</label><select id="uf-api-auth" class="settings-input"><option value="bearer">Bearer (most common)</option><option value="header">Header</option><option value="basic">Basic</option><option value="none">None</option></select></div>
          <div class="settings-row" id="uf-api-header-row"><label class="settings-label">Header${_apiHint('The HTTP header name the key goes under (Miniflux: X-Auth-Token; most others: Authorization). Only used when Auth = Header.')}</label><input id="uf-api-header" class="settings-input" placeholder="X-Auth-Token"></div>
          <div class="settings-row"><label class="settings-label" for="uf-api-enabled">Enabled${_apiHint('Off: the agent and Notifications skip this integration; nothing is deleted.')}</label><label class="admin-switch" style="margin-left:auto;"><input type="checkbox" id="uf-api-enabled" checked><span class="admin-slider"></span></label></div>
          <div class="settings-row"><label class="settings-label">API Key${_apiHint('The secret token the service issued you (generated in its admin panel / settings). Used to prove your identity on each request. Required for any Auth mode except None.')}</label><input id="uf-api-key" class="settings-input" type="password" placeholder="Token/key"></div>
          <div class="settings-row" style="margin-top:10px;align-items:center;justify-content:flex-end;gap:6px;">
            <span id="uf-api-msg" style="font-size:var(--text-xs);flex:1;margin-right:8px"></span>
            <button class="admin-btn-add" id="uf-api-test" style="display:inline-flex;align-items:center;gap:5px;background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));">Test</button>
            <button class="admin-btn-add" id="uf-api-save" style="display:inline-flex;align-items:center;gap:5px;background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));font-weight:600;">Save</button>
            <button class="admin-btn-add" id="uf-api-cancel" style="display:inline-flex;align-items:center;gap:5px;background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));">Cancel</button>
          </div>
        </div>
      </div>`;
    const _paintPresetTrigger = (() => {
      const trig = el('uf-api-preset-trigger');
      const menu = el('uf-api-preset-menu');
      const sel = el('uf-api-preset');
      if (!trig || !menu || !sel) return () => {};
      const lbl = trig.querySelector('.ufapi-label');
      const ico = trig.querySelector('.ufapi-icon');
      const _setFromKey = (k) => {
        const row = menu.querySelector(`.ufapi-option[data-value="${k}"]`);
        const text = row?.querySelector('span')?.textContent || 'Custom (no preset)';
        if (lbl) lbl.textContent = text;
        if (ico) ico.innerHTML = _apiIconFor(k);
      };
      let _close = () => { menu.style.display = 'none'; };
      const _open = () => {
        menu.style.display = 'block';
        const tRect = trig.getBoundingClientRect();
        const mRect = menu.getBoundingClientRect();
        const below = window.innerHeight - tRect.bottom;
        const above = tRect.top;
        if (mRect.height > below && above > below) { menu.style.top = 'auto'; menu.style.bottom = 'calc(100% + 2px)'; }
        else { menu.style.top = 'calc(100% + 2px)'; menu.style.bottom = 'auto'; }
        _close = bindMenuDismiss(menu, () => { menu.style.display = 'none'; }, (ev) => !menu.contains(ev.target) && ev.target !== trig);
      };
      trig.addEventListener('click', (e) => { e.stopPropagation(); menu.style.display === 'block' ? _close() : _open(); });
      menu.querySelectorAll('.ufapi-option').forEach(btn => {
        btn.addEventListener('mouseenter', () => { btn.style.background = 'color-mix(in srgb, var(--fg) 8%, transparent)'; });
        btn.addEventListener('mouseleave', () => { btn.style.background = 'transparent'; });
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          const k = btn.dataset.value || '';
          sel.value = k;
          _setFromKey(k);
          _close();
          sel.dispatchEvent(new Event('change', { bubbles: true }));
        });
      });
      _setFromKey(sel.value || '');
      return _setFromKey;
    })();

    const preset = el('uf-api-preset'), name = el('uf-api-name'), url = el('uf-api-url'), auth = el('uf-api-auth'), header = el('uf-api-header'), key = el('uf-api-key');
    const enabled = el('uf-api-enabled');
    let _editId = editId && editId !== 'new' ? editId : null;
    if (_editId) {
      try {
        const r = await fetch('/api/auth/integrations', { credentials: 'same-origin' });
        const d = await r.json();
        const item = (d.integrations || []).find(i => i.id === _editId);
        if (item) {
          name.value = item.name || ''; url.value = item.base_url || ''; auth.value = item.auth_type || 'none'; header.value = item.auth_header || '';
          if (enabled) enabled.checked = item.enabled !== false;
          if (item.preset && presets[item.preset]) { preset.value = item.preset; _paintPresetTrigger(item.preset); }
        }
      } catch (_) {}
    }
    const _applyPreset = ({ fill = true } = {}) => {
      const p = presets[preset.value];
      const isUrlAuth = preset.value === 'discord_webhook';
      if (url) {
        url.placeholder = isUrlAuth ? 'https://discord.com/api/webhooks/...' : 'http://localhost:8080';
      }
      const keyRow = key?.closest('.settings-row');
      const authRow = auth?.closest('.settings-row');
      const headerRow = el('uf-api-header-row');
      if (keyRow) keyRow.style.display = isUrlAuth ? 'none' : '';
      if (authRow) authRow.style.display = isUrlAuth ? 'none' : '';
      if (headerRow) headerRow.style.display = isUrlAuth ? 'none' : '';
      if (!p || !fill) return;
      name.value = p.name || '';
      auth.value = p.auth_type || 'none';
      header.value = p.auth_header || '';
    };
    preset.addEventListener('change', () => _applyPreset());
    if (!_editId && opts.preset && presets[opts.preset]) {
      preset.value = opts.preset;
      preset.dispatchEvent(new Event('change', { bubbles: true }));
    }
    _applyPreset({ fill: false });
    el('uf-api-cancel').addEventListener('click', () => { formEl.style.display = 'none'; });
    el('uf-api-save').addEventListener('click', async () => {
      const presetKey = preset.value || undefined;
      const nameValue = name.value.trim();
      const urlValue = url.value.trim();
      if (!nameValue) { el('uf-api-msg').textContent = 'Name required'; el('uf-api-msg').style.color = 'var(--red)'; return; }
      if (!urlValue) { el('uf-api-msg').textContent = 'Base URL required'; el('uf-api-msg').style.color = 'var(--red)'; return; }
      const body = { name: nameValue, base_url: urlValue, auth_type: auth.value, auth_header: header.value, preset: presetKey,
        enabled: enabled ? enabled.checked : true };
      if (key.value) body.api_key = key.value;
      try {
        const u = _editId ? `/api/auth/integrations/${_editId}` : '/api/auth/integrations';
        const m = _editId ? 'PUT' : 'POST';
        const saved = await apiJson(u, { method: m, body });
        if (!_editId && saved) _editId = saved.integration?.id || saved.id;
        el('uf-api-msg').textContent = 'Saved'; el('uf-api-msg').style.color = 'var(--green)';
        await renderList();
        notifyIntegrationsChanged();
      } catch (_) { el('uf-api-msg').textContent = 'Failed'; el('uf-api-msg').style.color = 'var(--red)'; }
    });
    el('uf-api-test').addEventListener('click', async () => {
      const draft = { id: _editId || undefined, name: name.value.trim(), base_url: url.value.trim(),
        auth_type: auth.value, auth_header: header.value, preset: preset.value || '' };
      if (key.value) draft.api_key = key.value;
      el('uf-api-msg').textContent = 'Testing…'; el('uf-api-msg').style.color = 'var(--fg)';
      try {
        const r = await fetch('/api/auth/integrations/test', {
          method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(draft),
        });
        const d = await r.json();
        if (d.ok) {
          el('uf-api-msg').textContent = d.message || 'Connected';
          el('uf-api-msg').style.color = 'var(--green)';
        } else {
          el('uf-api-msg').textContent = (d.message || d.error || d.detail || `HTTP ${r.status}`).slice(0, 360);
          el('uf-api-msg').style.color = 'var(--red)';
        }
      } catch (e) { el('uf-api-msg').textContent = errorText(e); el('uf-api-msg').style.color = 'var(--red)'; }
    });
  }

  async function showCalDavForm(editId) {
    const isNew = !editId || editId === 'new';
    formEl.innerHTML = `
      <div class="admin-card" style="margin-top:8px">
        <h2 style="font-size:var(--text-md);display:flex;align-items:center;gap:6px;">${svgIcon('calendar-days', { size: 14, attrs: 'style="color:var(--accent);flex-shrink:0;"' })}${isNew ? 'Add CalDAV Calendar' : 'Edit CalDAV Calendar'}</h2>
        <div class="settings-col">
          <div class="settings-row"><label class="settings-label">Label</label><input id="uf-caldav-label" class="settings-input" placeholder="e.g. Work, Personal"></div>
          <div class="settings-row"><label class="settings-label">Server URL</label><input id="uf-caldav-url" class="settings-input" placeholder="https://www.google.com/calendar/dav/you@gmail.com/user/"></div>
          <div class="settings-row"><label class="settings-label">Username</label><input id="uf-caldav-user" class="settings-input" placeholder="you@example.com"></div>
          <div class="settings-row"><label class="settings-label">Password</label><input id="uf-caldav-pass" class="settings-input" type="password" placeholder="${isNew ? '' : 'Leave blank to keep existing'}"></div>
          <div class="settings-row" style="margin-top:10px;align-items:center;justify-content:flex-end;gap:6px;">
            <span id="uf-caldav-msg" style="font-size:var(--text-xs);flex:1;margin-right:8px"></span>
            <button class="admin-btn-add" id="uf-caldav-test" style="display:inline-flex;align-items:center;gap:5px;background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));">Test</button>
            <button class="admin-btn-add" id="uf-caldav-save" style="display:inline-flex;align-items:center;gap:5px;background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));font-weight:600;">Save</button>
            <button class="admin-btn-add" id="uf-caldav-cancel" style="display:inline-flex;align-items:center;gap:5px;background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));">Cancel</button>
          </div>
        </div>
      </div>`;

    if (!isNew) {
      try {
        const r = await fetch('/api/calendar/config/accounts', { credentials: 'same-origin' });
        const d = await r.json();
        const acc = (d.accounts || []).find(a => a.id === editId);
        if (acc) {
          el('uf-caldav-label').value = acc.label || '';
          el('uf-caldav-url').value = acc.url || '';
          el('uf-caldav-user').value = acc.username || '';
        }
      } catch (_) {}
    }

    el('uf-caldav-cancel').addEventListener('click', () => { formEl.style.display = 'none'; });

    const _runCalDavTest = async () => {
      const body = {
        url: el('uf-caldav-url').value.trim(),
        username: el('uf-caldav-user').value.trim(),
        password: el('uf-caldav-pass').value,
      };
      if (!isNew && !body.password) body.account_id = editId;
      try {
        const r = await fetch('/api/calendar/test', {
          method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        });
        return await r.json();
      } catch (e) {
        return { ok: false, error: errorText(e, 'Not reachable.') };
      }
    };

    const _setCalDavMsg = (text, ok) => {
      const msg = el('uf-caldav-msg');
      msg.textContent = text;
      msg.style.color = ok ? 'var(--green)' : 'var(--red)';
    };

    el('uf-caldav-save').addEventListener('click', async () => {
      _setCalDavMsg('Testing…', true);
      el('uf-caldav-msg').style.color = '';
      const d = await _runCalDavTest();
      if (!d.ok) {
        _setCalDavMsg(d.error || 'Connection failed — not saved', false);
        return;
      }
      try {
        const payload = {
          label: el('uf-caldav-label').value.trim(),
          url: el('uf-caldav-url').value.trim(),
          username: el('uf-caldav-user').value.trim(),
          password: el('uf-caldav-pass').value,
        };
        await apiJson(isNew ? '/api/calendar/config/accounts' : `/api/calendar/config/accounts/${editId}`, {
          method: isNew ? 'POST' : 'PUT', body: payload, fallback: 'Save failed',
        });
        _setCalDavMsg('Saved', true);
        formEl.style.display = 'none';
        await renderList();
        notifyIntegrationsChanged();
      } catch (e) {
        _setCalDavMsg(errorText(e, 'Save failed'), false);
      }
    });

    el('uf-caldav-test').addEventListener('click', async () => {
      _setCalDavMsg('Testing…', true);
      el('uf-caldav-msg').style.color = '';
      const d = await _runCalDavTest();
      _setCalDavMsg(d.ok ? 'Connected' : (d.error || 'Failed'), d.ok);
    });
  }

  async function showEmailForm(editId) {
    const isEdit = editId && editId !== 'new' && editId !== '__email__';
    let existing = null;
    if (isEdit) {
      try {
        const r = await fetch('/api/email/accounts', { credentials: 'same-origin' });
        const d = await r.json();
        existing = (d.accounts || []).find(a => a.id === editId) || null;
      } catch (_) {}
    }
    const placeholderPass = (isEdit && existing) ? '(leave blank to keep current)' : '';
    const _hint = (tip) =>
      `<span class="uf-hint" title="${esc(tip)}" aria-label="${esc(tip)}" tabindex="0" `
      + `style="display:inline-block;width:13px;height:13px;border-radius:50%;`
      + `border:1px solid currentColor;font-size:calc(9px * var(--font-scale));line-height:11px;text-align:center;`
      + `color:var(--color-muted);margin-left:5px;cursor:help;vertical-align:1px;font-weight:600;">?</span>`;
    const _presets = await getEmailPresets();
    const PROVIDERS = Object.fromEntries(_presets.map(p => [p.key, {
      label: p.label, emailEx: p.email_example || '', imap: p.imap, smtp: p.smtp, oauth: p.oauth || null }]));
    const _providerOptions = Object.entries(PROVIDERS)
      .map(([k, v]) => `<option value="${k}">${esc(v.label)}</option>`).join('');
    const _letterLogo = (letter, bg) => `<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" style="flex-shrink:0"><circle cx="12" cy="12" r="11" fill="${bg}"/><text x="12" y="16.5" font-size="13" font-weight="700" text-anchor="middle" fill="#fff" font-family="system-ui,sans-serif">${letter}</text></svg>`;
    const _customLogo = svgIcon('mail', { attrs: 'style="flex-shrink:0;opacity:0.7"' });
    const PROV_LOGO = {
      '':       _customLogo,
      gmail:    _letterLogo('G', '#ea4335'),
      google_workspace: _letterLogo('G', '#ea4335'),
      migadu:   _letterLogo('M', '#3aa39d'),
      icloud:   _letterLogo('i', '#3693f3'),
      outlook:  _letterLogo('O', '#0078d4'),
      fastmail: _letterLogo('F', '#4a5fbb'),
      yahoo:    _letterLogo('Y', '#6001d2'),
      dovecot:  _letterLogo('D', '#6b7280'),
    };
    const _provOptionRows = [['', 'Custom…'], ...Object.entries(PROVIDERS).map(([k, v]) => [k, v.label])]
      .map(([k, label]) => `<button type="button" class="ufp-option" data-value="${esc(k)}" style="display:flex;align-items:center;gap:8px;width:100%;padding:8px 10px;background:transparent;border:0;color:var(--fg);font:inherit;cursor:pointer;text-align:left;">${PROV_LOGO[k] || _customLogo}<span>${esc(label)}</span></button>`).join('');
    const _smtpSecurity = (acct) => acct?.smtp_security || ((parseInt(acct?.smtp_port || 465) === 587) ? 'starttls' : 'ssl');
    formEl.innerHTML = `
      <div class="admin-card" style="margin-top:8px">
        <h2 style="font-size:var(--text-md)">${isEdit ? 'Edit' : 'Add'} Email Account</h2>
        <div class="settings-col">
          <div class="settings-row"><label class="settings-label">Provider${_hint('Pick a known provider to auto-fill the IMAP and SMTP host/port. Choose Custom to type your own.')}</label>
            <div class="ufp-wrap" style="position:relative;flex:1;min-width:0;">
              <select id="uf-email-provider" tabindex="-1" aria-hidden="true" style="position:absolute;width:1px;height:1px;opacity:0;pointer-events:none;"><option value="">Custom…</option>${_providerOptions}</select>
              <button type="button" id="uf-email-provider-trigger" class="settings-select" style="display:flex;align-items:center;gap:8px;cursor:pointer;text-align:left;width:100%;padding-right:24px;position:relative;">
                <span class="ufp-icon" style="display:inline-flex;align-items:center;">${PROV_LOGO['']}</span>
                <span class="ufp-label" style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">Custom…</span>
                <span aria-hidden="true" style="position:absolute;right:8px;top:50%;transform:translateY(-50%);opacity:max(0.5, var(--dim-min));font-size:calc(10px * var(--font-scale));pointer-events:none;">▾</span>
              </button>
              <div id="uf-email-provider-menu" style="display:none;position:absolute;top:calc(100% + 2px);left:0;right:0;z-index:1000;background:var(--panel);border:1px solid var(--border);border-radius:6px;max-height:280px;overflow-y:auto;box-shadow:0 6px 18px rgba(0,0,0,0.25);">${_provOptionRows}</div>
            </div>
          </div>
          <div id="uf-email-provider-note" style="display:none;font-size:var(--text-xs);line-height:1.5;padding:8px 10px;margin:2px 0 4px;border:1px solid color-mix(in srgb, var(--fg) 15%, transparent);border-left:3px solid var(--accent);border-radius:4px;background:color-mix(in srgb, var(--fg) 4%, transparent);"></div>
          <div class="settings-row"><label class="settings-label">Name${_hint('Optional label for this account (e.g. “Work” or “Personal”). Leave blank to use the email address.')}</label><input id="uf-email-name" class="settings-input" placeholder="(optional — leave blank to use email)"></div>
          <div class="settings-row"><label class="settings-label">Email${_hint('Your email address. Used as the From: header on outgoing mail and as the display label when Name is blank.')}</label><input id="uf-email-from" class="settings-input" placeholder="you@example.com"></div>
          <div class="settings-row"><label class="settings-label">Display Name${_hint('Your name as it appears in the From: field of emails you send, e.g. Jane Smith. Auto-filled from Google during OAuth.')}</label><input id="uf-display-name" class="settings-input" placeholder="Your Name"></div>
          <div id="uf-oauth-section" style="display:none;margin:8px 0;padding:10px;border:1px solid var(--border);border-radius:6px;background:color-mix(in srgb,var(--accent) 6%,transparent)">
            <div style="font-size:var(--text-xs);font-weight:600;margin-bottom:6px">Google OAuth2 — required for Workspace / .edu accounts</div>
            <div id="uf-oauth-status" style="font-size:var(--text-xs);opacity:max(0.7, var(--dim-min));margin-bottom:6px">${existing && existing.oauth_provider === 'google' ? `${svgIcon(CONCEPT.done, { size: 11, attrs: 'style="vertical-align:-1px"' })} Connected via Google OAuth` : 'Not connected — click below to authorize'}</div>
            <button type="button" id="uf-oauth-btn" class="admin-btn-add" style="font-size:var(--text-xs)">${existing && existing.oauth_provider === 'google' ? 'Reconnect with Google' : 'Connect with Google'}</button>
          </div>
          <div style="font-size:var(--text-xs);font-weight:600;opacity:max(0.6, var(--dim-min));margin:4px 0 2px;display:flex;align-items:center;gap:5px;">${svgIcon('inbox', { size: 12, attrs: 'style="color:var(--accent);flex-shrink:0;"' })}IMAP (Receiving)</div>
          <div class="settings-row"><label class="settings-label">Host${_hint('Your IMAP server, e.g. imap.gmail.com, imap.migadu.com, a LAN host, or a Tailscale IP for Dovecot.')}</label><input id="uf-imap-host" class="settings-input" placeholder="imap.example.com"></div>
          <div class="settings-row"><label class="settings-label">Port${_hint('993 for IMAPS (most providers), 143 for plain or STARTTLS. Local servers often use a custom port like 31143.')}</label><input id="uf-imap-port" class="settings-input" type="number" placeholder="993" style="max-width:100px"></div>
          <div class="settings-row"><label class="settings-label">Username${_hint('Yes — your full email address goes here too (e.g. you@gmail.com). Same as the Email field above for almost every provider.')}</label><input id="uf-imap-user" class="settings-input" placeholder="you@example.com"></div>
          <div class="uf-password-section"><div class="settings-row"><label class="settings-label">Password${_hint('For Gmail, iCloud, and Yahoo: paste your App Password (NOT your normal account password). For Migadu and Fastmail, your mailbox password usually works. Outlook / Office 365 generally requires OAuth and will not work with this password form.')}</label><input id="uf-imap-pass" class="settings-input" type="password" placeholder="${placeholderPass}"></div></div>
          <div class="settings-row"><label class="settings-label">STARTTLS${_hint('Turn ON for port 143/587 to upgrade plain to TLS. Turn OFF for port 993 (IMAPS — already encrypted) or a local server with no TLS configured.')}</label><label class="admin-switch" style="margin-left:0"><input type="checkbox" id="uf-imap-starttls"><span class="admin-slider"></span></label></div>
          <div style="font-size:var(--text-xs);font-weight:600;opacity:max(0.6, var(--dim-min));margin:8px 0 2px;display:flex;align-items:center;gap:5px;">${svgIcon('send', { size: 12, attrs: 'style="color:var(--accent);flex-shrink:0;"' })}SMTP (Sending) <span style="font-weight:normal;opacity:max(0.7, var(--dim-min))">— optional, leave blank for read-only</span></div>
          <div class="settings-row"><label class="settings-label">Host${_hint('Your outgoing-mail server, e.g. smtp.gmail.com. Leave blank to make this account read-only.')}</label><input id="uf-smtp-host" class="settings-input" placeholder="smtp.example.com"></div>
          <div class="settings-row"><label class="settings-label">Port${_hint('465 for SSL/SMTPS, 587 for STARTTLS. 25 is usually blocked by ISPs.')}</label><input id="uf-smtp-port" class="settings-input" type="number" placeholder="465" style="max-width:100px"></div>
          <div class="settings-row"><label class="settings-label">Security${_hint('SSL for port 465, STARTTLS for port 587, or None for local SMTP bridges such as Proton Mail Bridge.')}</label><select id="uf-smtp-security" class="settings-select"><option value="ssl">SSL</option><option value="starttls">STARTTLS</option><option value="none">None</option></select></div>
          <div class="settings-row"><label class="settings-label">Same as IMAP${_hint('Use the IMAP username and password for SMTP too (right for almost every provider). Turn off to enter separate SMTP credentials.')}</label><label class="admin-switch" style="margin-left:0"><input type="checkbox" id="uf-smtp-same" checked><span class="admin-slider"></span></label></div>
          <div class="settings-row uf-smtp-creds"><label class="settings-label">Username${_hint('Usually the same as your IMAP username (your email address).')}</label><input id="uf-smtp-user" class="settings-input"></div>
          <div class="settings-row uf-smtp-creds"><label class="settings-label">Password${_hint('Your SMTP password — often the same as your IMAP password. Outlook / Office 365 generally requires OAuth and will not work with this password form.')}</label><input id="uf-smtp-pass" class="settings-input" type="password" placeholder="${placeholderPass}"></div>
          <div class="settings-row" style="margin-top:4px"><label class="settings-label">Default${_hint('Use this account whenever no specific account is chosen.')}</label><label class="admin-switch" style="margin-left:0"><input type="checkbox" id="uf-email-default"><span class="admin-slider"></span></label><span style="font-size:calc(10px * var(--font-scale));opacity:max(0.5, var(--dim-min));margin-left:6px">Used when nothing else is selected</span></div>
          <div class="settings-row" style="margin-top:10px;align-items:center;justify-content:flex-end;gap:6px;">
            <span id="uf-email-msg" style="font-size:var(--text-xs);flex:1;margin-right:8px"></span>
            <button class="admin-btn-add" id="uf-email-test" style="display:inline-flex;align-items:center;gap:5px;background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));">
              <span class="uf-email-test-ico" style="display:inline-flex;width:11px;height:11px;align-items:center;justify-content:center;">
                ${svgIcon('circle-check', { size: 11 })}
              </span>
              Test
            </button>
            <button class="admin-btn-add" id="uf-email-save" style="display:inline-flex;align-items:center;gap:5px;background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));font-weight:600;">
              <span class="uf-email-save-ico" style="display:inline-flex;width:11px;height:11px;align-items:center;justify-content:center;">
                ${svgIcon('check', { size: 11 })}
              </span>
              <span class="uf-email-save-label">${isEdit ? 'Save' : 'Create'}</span>
            </button>
            <button class="admin-btn-add" id="uf-email-cancel" style="display:inline-flex;align-items:center;gap:5px;background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));">
              ${svgIcon('x', { size: 11 })}
              Cancel
            </button>
          </div>
        </div>
      </div>`;

    const PROVIDER_NOTES = Object.fromEntries(_presets.filter(p => p.note).map(p => [p.key, {
      title: p.note.title, body: p.note.body, url: p.note.url, linkLabel: p.note.link_label }]));
    const noteEl = el('uf-email-provider-note');
    const _copyProviderUrl = async (text) => {
      const value = String(text || '');
      if (!value) return false;
      try { return await copyText(value); } catch (_) { return false; }
    };
    if (noteEl && !noteEl._ufProviderCopyWired) {
      noteEl._ufProviderCopyWired = true;
      noteEl.addEventListener('click', async (e) => {
        const copyBtn = e.target.closest?.('.uf-prov-copy');
        if (!copyBtn || !noteEl.contains(copyBtn)) return;
        e.preventDefault();
        e.stopPropagation();
        const url = copyBtn.dataset.url || '';
        const orig = copyBtn.innerHTML;
        const ok = await _copyProviderUrl(url);
        if (!ok) {
          uiModule.showError?.('Copy failed');
          return;
        }
        uiModule.showToast?.('Copied');
        copyBtn.innerHTML = svgIcon('check', { size: 10 }) + ' Copied';
        setTimeout(() => {
          if (copyBtn.isConnected) copyBtn.innerHTML = orig;
        }, 1500);
      });
    }
    const _renderProviderNote = (key) => {
      const n = PROVIDER_NOTES[key];
      if (!n) { noteEl.style.display = 'none'; noteEl.innerHTML = ''; return; }
      noteEl.style.display = '';
      noteEl.innerHTML = `
        <div style="font-weight:600;margin-bottom:3px;">${esc(n.title)}</div>
        <div style="opacity:0.8;margin-bottom:6px;">${esc(n.body)}</div>
        <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
          <a href="${esc(n.url)}" target="_blank" rel="noopener noreferrer" class="admin-btn-sm" style="background:var(--red);border-color:var(--red);color:#fff;text-decoration:none;display:inline-flex;align-items:center;gap:5px;font-weight:600;">
            ${svgIcon('external-link', { size: 10 })}
            ${esc(n.linkLabel || 'Generate App Password')}
          </a>
          <button type="button" class="admin-btn-sm uf-prov-copy" data-url="${esc(n.url)}" style="opacity:max(0.7, var(--dim-min));display:inline-flex;align-items:center;gap:5px;">
            ${svgIcon('copy', { size: 10 })}
            Copy link
          </button>
        </div>`;
    };

    function _syncOauthUI(providerKey) {
      const p = PROVIDERS[providerKey];
      const isOauth = !!(p && p.oauth);
      el('uf-oauth-section').style.display = isOauth ? '' : 'none';
      formEl.querySelectorAll('.uf-password-section').forEach(r => {
        r.style.display = isOauth ? 'none' : '';
      });
    }

    (() => {
      const trigger = el('uf-email-provider-trigger');
      const menu = el('uf-email-provider-menu');
      const sel = el('uf-email-provider');
      if (!trigger || !menu || !sel) return;
      const labelEl = trigger.querySelector('.ufp-label');
      const iconEl = trigger.querySelector('.ufp-icon');
      const _setFromKey = (k) => {
        const row = menu.querySelector(`.ufp-option[data-value="${k}"]`);
        const lbl = row?.querySelector('span')?.textContent || 'Custom…';
        if (labelEl) labelEl.textContent = lbl;
        if (iconEl) iconEl.innerHTML = PROV_LOGO[k] || _customLogo;
      };
      let _closeMenu = () => { menu.style.display = 'none'; };
      const _openMenu = () => {
        menu.style.display = 'block';
        const tRect = trigger.getBoundingClientRect();
        const mRect = menu.getBoundingClientRect();
        const below = window.innerHeight - tRect.bottom;
        const above = tRect.top;
        if (mRect.height > below && above > below) {
          menu.style.top = 'auto'; menu.style.bottom = 'calc(100% + 2px)';
        } else {
          menu.style.top = 'calc(100% + 2px)'; menu.style.bottom = 'auto';
        }
        _closeMenu = bindMenuDismiss(menu, () => { menu.style.display = 'none'; }, (ev) => !menu.contains(ev.target) && ev.target !== trigger);
      };
      trigger.addEventListener('click', (e) => { e.stopPropagation(); menu.style.display === 'block' ? _closeMenu() : _openMenu(); });
      menu.querySelectorAll('.ufp-option').forEach(btn => {
        btn.addEventListener('mouseenter', () => { btn.style.background = 'color-mix(in srgb, var(--fg) 8%, transparent)'; });
        btn.addEventListener('mouseleave', () => { btn.style.background = 'transparent'; });
        btn.addEventListener('click', (e) => {
          e.stopPropagation();
          const k = btn.dataset.value || '';
          sel.value = k;
          _setFromKey(k);
          _closeMenu();
          sel.dispatchEvent(new Event('change', { bubbles: true }));
        });
      });
      _setFromKey(sel.value || '');
    })();

    el('uf-email-provider').addEventListener('change', (e) => {
      const key = e.target.value;
      _renderProviderNote(key);
      _syncOauthUI(key);
      const p = PROVIDERS[key];
      if (!p) return;
      el('uf-imap-host').value = p.imap.host;
      el('uf-imap-port').value = p.imap.port;
      el('uf-imap-starttls').checked = !!p.imap.starttls;
      el('uf-smtp-host').value = p.smtp.host;
      el('uf-smtp-port').value = p.smtp.port;
      el('uf-smtp-security').value = p.smtp.security || ((parseInt(p.smtp.port || 465) === 587) ? 'starttls' : 'ssl');
      if (p.emailEx) {
        el('uf-email-from').placeholder = p.emailEx;
        el('uf-imap-user').placeholder = p.emailEx;
        el('uf-smtp-user').placeholder = p.emailEx;
      }
    });

    if (existing && existing.oauth_provider === 'google') _syncOauthUI('google_workspace');

    el('uf-oauth-btn').addEventListener('click', async () => {
      const body = _collectBody();
      if (!body.name) body.name = body.from_address;
      if (!body.name) { el('uf-email-msg').textContent = 'Enter a Name or Email first'; el('uf-email-msg').style.color = 'var(--red)'; return; }
      const url = isEdit ? `/api/email/accounts/${editId}` : '/api/email/accounts';
      const method = isEdit ? 'PUT' : 'POST';
      const r = await fetch(url, { method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const d = await r.json();
      if (!(d.ok || d.id)) { el('uf-email-msg').textContent = d.error || 'Save failed'; el('uf-email-msg').style.color = 'var(--red)'; return; }
      const accId = isEdit ? editId : d.id;
      window.location.href = `/api/email/oauth/google/authorize?account_id=${encodeURIComponent(accId)}`;
    });

    const _syncSmtpSame = () => {
      const same = el('uf-smtp-same').checked;
      formEl.querySelectorAll('.uf-smtp-creds').forEach(r => {
        r.style.display = same ? 'none' : '';
      });
    };
    el('uf-smtp-same').addEventListener('change', _syncSmtpSame);
    _syncSmtpSame();
    if (existing) {
      el('uf-email-name').value = existing.name || '';
      el('uf-email-from').value = existing.from_address || '';
      el('uf-display-name').value = existing.display_name || '';
      el('uf-imap-host').value = existing.imap_host || '';
      el('uf-imap-port').value = existing.imap_port || 993;
      el('uf-imap-user').value = existing.imap_user || '';
      el('uf-imap-starttls').checked = existing.imap_starttls !== false;
      el('uf-smtp-host').value = existing.smtp_host || '';
      el('uf-smtp-port').value = existing.smtp_port || 465;
      el('uf-smtp-security').value = _smtpSecurity(existing);
      el('uf-smtp-user').value = existing.smtp_user || '';
      el('uf-email-default').checked = !!existing.is_default;
      const sameCreds = !!(existing.imap_user && existing.smtp_user && existing.imap_user === existing.smtp_user);
      el('uf-smtp-same').checked = sameCreds || !existing.smtp_user;
      _syncSmtpSame();
    } else {
      el('uf-imap-port').value = 993;
      el('uf-smtp-port').value = 465;
      el('uf-smtp-security').value = 'ssl';
    }
    el('uf-email-cancel').addEventListener('click', () => { formEl.style.display = 'none'; });
    el('uf-imap-port').addEventListener('input', () => {
      const port = parseInt(el('uf-imap-port').value, 10);
      if (port === 993) el('uf-imap-starttls').checked = false;
      else if (port === 143) el('uf-imap-starttls').checked = true;
    });

    let _testedOk = false;
    const _resetTestBtn = () => {
      _testedOk = false;
      const btn = el('uf-email-test');
      if (!btn) return;
      btn.style.background = '';
      btn.style.borderColor = '';
      btn.style.color = '';
      btn.style.boxShadow = '';
      btn.style.animation = '';
      const ico = btn.querySelector('.uf-email-test-ico');
      if (ico && btn.dataset.origIco) ico.innerHTML = btn.dataset.origIco;
    };
    formEl.querySelectorAll('input, select').forEach(inp => {
      if (inp.id === 'uf-email-msg') return;
      inp.addEventListener('input', _resetTestBtn);
      inp.addEventListener('change', _resetTestBtn);
    });

    const _collectBody = () => {
      const body = {
        name: el('uf-email-name').value.trim(),
        from_address: el('uf-email-from').value.trim(),
        display_name: el('uf-display-name').value.trim(),
        imap_host: el('uf-imap-host').value.trim(),
        imap_port: parseInt(el('uf-imap-port').value) || 993,
        imap_user: el('uf-imap-user').value.trim(),
        imap_starttls: el('uf-imap-starttls').checked,
        smtp_host: el('uf-smtp-host').value.trim(),
        smtp_port: parseInt(el('uf-smtp-port').value) || 465,
        smtp_security: el('uf-smtp-security').value,
        smtp_user: el('uf-smtp-user').value.trim(),
        is_default: el('uf-email-default').checked,
      };
      if (el('uf-imap-pass').value) body.imap_password = el('uf-imap-pass').value;
      if (el('uf-smtp-pass').value) body.smtp_password = el('uf-smtp-pass').value;
      if (el('uf-smtp-same').checked) {
        body.smtp_user = body.imap_user;
        if (body.imap_password) body.smtp_password = body.imap_password;
      }
      return body;
    };

    const _spinner = '<span style="display:inline-block;width:11px;height:11px;border-radius:50%;border:1.5px solid currentColor;border-top-color:transparent;animation:whirlpool-spin 0.7s linear infinite"></span>';
    const _checkIcon = svgIcon('check', { size: 11 });

    const _runEmailTest = async () => {
      const body = _collectBody();
      if (isEdit && !body.imap_password) body.account_id = editId;
      const msg = el('uf-email-msg');
      const btn = el('uf-email-test');
      const ico = btn.querySelector('.uf-email-test-ico');
      btn.dataset.origIco = btn.dataset.origIco || ico.innerHTML;
      btn.disabled = true;
      btn.style.background = '';
      btn.style.borderColor = '';
      btn.style.color = '';
      btn.style.boxShadow = '';
      btn.style.animation = '';
      try {
        const sp = window.spinnerModule || (await import('../ui/widgets/spinner.js')).default;
        const wp = sp.createWhirlpool(11);
        wp.element.style.cssText = 'display:inline-flex;width:11px;height:11px;position:relative;top:-2px;';
        ico.innerHTML = '';
        ico.appendChild(wp.element);
      } catch (_) { ico.innerHTML = _spinner; }
      msg.textContent = '';
      msg.style.color = '';
      try {
        const r = await fetch('/api/email/accounts/test', {
          method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        });
        const d = await r.json();
        const sendOnly = !body.imap_host;
        if (d.ok || (sendOnly && d.smtp?.ok)) {
          btn.style.background = 'var(--green)';
          btn.style.borderColor = 'var(--green)';
          btn.style.color = '#0b0';
          btn.style.boxShadow =
            '0 0 0 2px color-mix(in srgb, var(--green) 25%, transparent),'
          + ' 0 0 10px 2px color-mix(in srgb, var(--green) 55%, transparent)';
          btn.style.animation = 'glow-ok-pulse 2.4s ease-in-out infinite';
          ico.innerHTML = _checkIcon;
          _testedOk = true;
          return { ok: true };
        } else {
          btn.style.background = 'var(--red)';
          btn.style.borderColor = 'var(--red)';
          btn.style.color = '#fff';
          btn.style.boxShadow =
            '0 0 0 2px color-mix(in srgb, var(--red) 25%, transparent),'
          + ' 0 0 10px 2px color-mix(in srgb, var(--red) 55%, transparent)';
          ico.innerHTML = btn.dataset.origIco;
          const imap = sendOnly ? (d.smtp ? '' : 'Need an IMAP or SMTP server') : (d.imap?.ok ? 'IMAP ok' : `IMAP: ${d.imap?.error || 'fail'}`);
          const smtp = d.smtp ? (d.smtp.ok ? ' · SMTP ok' : `${imap ? ' · ' : ''}SMTP: ${d.smtp.error || 'fail'}`) : '';
          msg.textContent = imap + smtp;
          msg.style.color = 'var(--red)';
          return { ok: false, error: msg.textContent };
        }
      } catch (e) {
        btn.style.background = 'var(--red)';
        btn.style.borderColor = 'var(--red)';
        btn.style.color = '#fff';
        ico.innerHTML = btn.dataset.origIco;
        msg.textContent = errorText(e, 'The test did not run.');
        msg.style.color = 'var(--red)';
        return { ok: false, error: msg.textContent };
      } finally {
        btn.disabled = false;
      }
    };
    el('uf-email-test').addEventListener('click', () => { _runEmailTest(); });

    el('uf-email-save').addEventListener('click', async () => {
      const body = _collectBody();
      if (!body.name) body.name = body.from_address;
      if (!body.name) { el('uf-email-msg').textContent = 'Need at least a Name or Email'; el('uf-email-msg').style.color = 'var(--red)'; return; }
      const saveBtn = el('uf-email-save');
      const oauthPending = !!PROVIDERS[el('uf-email-provider').value]?.oauth || existing?.oauth_provider === 'google';
      if (!_testedOk && !oauthPending) {
        saveBtn.disabled = true;
        const res = await _runEmailTest();
        saveBtn.disabled = false;
        if (!res.ok) {
          const go = await window.styledConfirm(
            `${String(res.error || 'The server could not be reached').replace(/\.\s*$/, '')}. Save this account anyway? It shows as not connected until a check passes.`,
            { title: 'Connection test failed', confirmText: 'Save anyway', cancelText: 'Keep editing' });
          if (!go) return;
        }
      }
      saveBtn.disabled = true;
      const saveIcoEl = saveBtn.querySelector('.uf-email-save-ico');
      const saveLblEl = saveBtn.querySelector('.uf-email-save-label');
      const prevIco = saveIcoEl.innerHTML;
      const prevLbl = saveLblEl.textContent;
      saveIcoEl.innerHTML = _spinner;
      saveLblEl.textContent = 'Saving…';
      try {
        const url = isEdit ? `/api/email/accounts/${editId}` : '/api/email/accounts';
        const method = isEdit ? 'PUT' : 'POST';
        const r = await fetch(url, {
          method, credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        });
        const d = await r.json();
        if (!(d.ok || d.id)) {
          el('uf-email-msg').textContent = d.error || 'Failed';
          el('uf-email-msg').style.color = 'var(--red)';
          return;
        }
        el('uf-email-msg').textContent = 'Saved';
        el('uf-email-msg').style.color = 'var(--green)';
        integrationNotice = 'Email account saved. For more settings, go to Settings > Email.';
        _emailChecksStarted.delete(isEdit ? editId : d.id);
        formEl.style.display = 'none';
        await renderList();
        notifyIntegrationsChanged();
      } catch (e) {
        el('uf-email-msg').textContent = errorText(e);
        el('uf-email-msg').style.color = 'var(--red)';
      } finally {
        saveBtn.disabled = false;
        saveIcoEl.innerHTML = prevIco;
        saveLblEl.textContent = prevLbl;
      }
    });
  }

  async function showMcpForm(editId) {
    function _setBtnLoading(btn, loading, label) {
      if (!btn) return;
      btn.disabled = loading;
      btn.style.opacity = loading ? '0.6' : '';
      btn.style.cursor = loading ? 'progress' : '';
      if (label != null) btn.textContent = label;
    }
    function _showMcpPasteback(id) {
      const msg = el('uf-mcp-msg'); if (!msg) return;
      if (el('uf-mcp-pasteback')) return;
      msg.innerHTML =
        'Authorize in the opened tab. If the redirect fails (remote access), paste the resulting URL here: ' +
        '<input id="uf-mcp-pasteback" class="settings-input" placeholder="http://localhost:7000/api/mcp/oauth/callback?code=..." style="margin-top:4px">' +
        '<button class="admin-btn-sm" id="uf-mcp-paste-go" style="margin-top:4px">Submit</button>';
      const pasteGo = el('uf-mcp-paste-go');
      if (pasteGo) pasteGo.addEventListener('click', async () => {
        const cb = el('uf-mcp-pasteback').value.trim();
        if (!cb) return;
        const pf = new FormData(); pf.append('callback_url', cb);
        _setBtnLoading(pasteGo, true, 'Submitting…');
        try {
          await fetch(`/api/mcp/oauth/exchange/${id}`, { method: 'POST', credentials: 'same-origin', body: pf });
        } finally {
          _setBtnLoading(pasteGo, false, 'Submit');
        }
      });
    }

    async function _handleMcpAuth(id, initialAuthUrl, tries = 90) {
      let opened = false;
      const openAuth = (u) => { if (!opened && u) { opened = true; window.open(u, '_blank', 'noopener'); _showMcpPasteback(id); } };
      openAuth(initialAuthUrl);
      const msg = el('uf-mcp-msg');
      let fails = 0;
      for (let i = 0; i < tries; i++) {
        await new Promise(res => setTimeout(res, 2000));
        try {
          const list = await apiJson('/api/mcp/servers');
          fails = 0;
          const s = Array.isArray(list) ? list.find(x => x.id === id) : null;
          if (!s) continue;
          if (s.auth_url) openAuth(s.auth_url);
          if (s.status === 'connected') {
            if (msg) msg.textContent = `Connected (${s.tool_count || 0} tools)`;
            await renderList(); return;
          }
          if (s.status === 'error') {
            if (msg) msg.textContent = `Failed: ${s.error || 'unknown'}`; return;
          }
        } catch (e) {
          if (++fails >= 5 && msg) msg.textContent = 'Status check failing — still retrying…';
        }
      }
      if (msg) msg.textContent = 'Authorization timed out. Reconnect from the server list to retry.';
    }
    if (editId && editId !== 'new') {
      formEl.innerHTML = '<div class="admin-card" style="margin-top:8px"><span style="opacity:max(0.5, var(--dim-min));font-size:var(--text-xs)">Loading...</span></div>';
      try {
        const res = await fetch('/api/mcp/servers', { credentials: 'same-origin' });
        const servers = await res.json();
        const srv = servers.find(s => (s.id || s.name) === editId);
        if (!srv) { formEl.innerHTML = '<div class="admin-card" style="margin-top:8px">Server not found</div>'; return; }
        const statusColor = srv.needs_oauth ? 'color-mix(in srgb, #000 var(--label-shade), #e5a33a)' : srv.status === 'connected' ? 'var(--green)' : srv.status === 'error' ? 'var(--red)' : 'var(--fg)';
        const toolInfo = srv.status === 'connected' ? `${srv.enabled_tool_count}/${srv.tool_count} tools` : '';
        const statusText = srv.needs_oauth ? 'Needs authorization' : srv.status === 'connected' ? `Connected (${toolInfo})` : srv.status === 'error' ? `Error: ${esc(srv.error || 'unknown')}` : 'Disconnected';
        const _isAuth = (n) => n.toLowerCase() === 'authorization';
        const _savedNames = srv.request_header_names || [];
        const _tokenSet = _savedNames.some(_isAuth), _otherNames = _savedNames.filter(n => !_isAuth(n));
        formEl.innerHTML = `
          <div class="admin-card" style="margin-top:8px">
            <h2 style="font-size:var(--text-md)">${esc(srv.name)}</h2>
            <div style="display:flex;align-items:center;gap:6px;margin-bottom:8px">
              <span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${statusColor}"></span>
              <span style="font-size:var(--text-xs);opacity:max(0.7, var(--dim-min))">${statusText}</span>
            </div>
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:8px;justify-content:flex-end;">
              <span id="uf-mcp-msg" style="font-size:var(--text-xs);flex:1;margin-right:8px"></span>
              ${srv.needs_oauth ? `<a href="/api/mcp/oauth/authorize/${srv.id}" target="_blank" class="admin-btn-add" style="background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));text-decoration:none;font-weight:600;">Authorize</a>` : ''}
              <button class="admin-btn-add" id="uf-mcp-reconnect" style="background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));">Reconnect</button>
              <button class="admin-btn-add" id="uf-mcp-toggle" style="background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));">${srv.is_enabled ? 'Disable' : 'Enable'}</button>
              <button class="admin-btn-add" id="uf-mcp-cancel" style="background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));">Close</button>
            </div>
            ${(srv.transport === 'sse' || srv.transport === 'http') ? `
            <div class="settings-row" style="margin-bottom:8px;align-items:center;gap:6px;">
              <label class="settings-label" for="uf-mcp-url-edit">URL</label>
              <input id="uf-mcp-url-edit" class="settings-input" value="${esc(srv.url || '')}" style="flex:1">
            </div>
            <div class="settings-row" style="margin-bottom:8px;align-items:center;gap:6px;">
              <label class="settings-label" for="uf-mcp-token-edit" title="Sent as Authorization: Bearer. Stored encrypted; never shown again.">Token</label>
              <input id="uf-mcp-token-edit" class="settings-input" type="password" autocomplete="off" placeholder="${_tokenSet ? 'Saved. Paste a new one to replace it' : 'Paste the token (if the server needs one)'}" style="flex:1">
              ${_tokenSet ? `<button class="admin-btn-add" id="uf-mcp-token-clear" style="background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));">Remove</button>` : ''}
            </div>
            <details style="margin-bottom:8px"${_otherNames.length ? ' open' : ''}><summary style="font-size:var(--text-xs);cursor:pointer">Other headers</summary><textarea id="uf-mcp-headers-edit" class="settings-input" rows="2" autocomplete="off" spellcheck="false" title="One Name: value per line. A name alone keeps its saved value; remove a line to drop it." placeholder="X-Header: value (one per line)" style="width:100%;margin-top:6px">${esc(_otherNames.join('\n'))}</textarea></details>
            <div class="settings-row" style="margin-bottom:8px;justify-content:flex-end;">
              <button class="admin-btn-add" id="uf-mcp-headers-save" style="background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));font-weight:600;">Save and connect</button>
            </div>` : ''}
            <div class="settings-row" style="margin-bottom:8px;align-items:center;gap:6px;">
              <label class="settings-label" for="uf-mcp-use">In chats</label>
              <select id="uf-mcp-use" class="settings-input" title="${esc(MCP_USE_HINT)}" style="flex:1">${mcpUseOptions(srv.chat_use)}</select>
            </div>
            <div id="uf-mcp-tools-panel"></div>
          </div>`;
        const _saveConnection = async (dropToken) => {
          const msg = el('uf-mcp-msg'); msg.textContent = 'Connecting…';
          const { headers, keep } = parseHeaderLines(el('uf-mcp-headers-edit').value);
          const token = dropToken ? '' : el('uf-mcp-token-edit').value.trim();
          if (_tokenSet && !dropToken && !token) keep.push(_savedNames.find(_isAuth));
          try {
            const out = await apiJson(`/api/mcp/servers/${srv.id}/headers`, { method: 'PUT', fallback: 'Failed',
              body: { headers, keep, token, url: el('uf-mcp-url-edit').value.trim() } });
            if (out.needs_auth) { _handleMcpAuth(srv.id, out.auth_url); return; }
            await renderList();
            showMcpForm(editId);
          } catch (e) { msg.textContent = errorText(e, 'Failed'); }
        };
        el('uf-mcp-headers-save')?.addEventListener('click', () => _saveConnection(false));
        el('uf-mcp-token-clear')?.addEventListener('click', () => _saveConnection(true));
        el('uf-mcp-reconnect').addEventListener('click', async () => {
          const msg = el('uf-mcp-msg'); msg.textContent = 'Reconnecting...';
          try {
            const r = await fetch(`/api/mcp/servers/${srv.id}/reconnect`, { method: 'POST', credentials: 'same-origin' });
            const d = await r.json();
            msg.textContent = d.connected ? `Connected (${d.tool_count} tools)` : `Failed: ${d.error || 'unknown'}`;
            await renderList();
            showMcpForm(editId);
          } catch (e) { msg.textContent = 'Failed'; }
        });
        el('uf-mcp-toggle').addEventListener('click', async () => {
          const fd = new FormData(); fd.append('is_enabled', String(!srv.is_enabled));
          try {
            _succeeded(await apiJson(`/api/mcp/servers/${srv.id}`, { method: 'PATCH', form: fd }));
          } catch (err) {
            uiModule.showError(_failNote(`Could not ${srv.is_enabled ? 'turn off' : 'turn on'} the server.`, err));
          }
          await renderList();
          showMcpForm(editId);
        });
        el('uf-mcp-use').addEventListener('change', async (e) => {
          const fd = new FormData(); fd.append('chat_use', e.target.value);
          try {
            _succeeded(await apiJson(`/api/mcp/servers/${srv.id}`, { method: 'PATCH', form: fd }));
            srv.chat_use = e.target.value;
            el('uf-mcp-msg').textContent = 'Saved';
          } catch (err) {
            e.target.value = srv.chat_use;
            uiModule.showError(_failNote('Could not save the choice.', err));
          }
        });
        el('uf-mcp-cancel').addEventListener('click', () => { formEl.style.display = 'none'; });
        if (srv.status === 'connected' && srv.tool_count > 0) {
          const panel = el('uf-mcp-tools-panel');
          try {
            const tr = await fetch(`/api/mcp/servers/${srv.id}/tools`, { credentials: 'same-origin' });
            const tools = await tr.json();
            if (tools.length) {
              const disabled = new Set(tools.filter(t => t.is_disabled).map(t => t.name));
              panel.innerHTML = `<div class="mcp-tools-header"><span>Tools</span><span style="display:flex;gap:8px;align-items:center"><span class="mcp-tools-count">${tools.length - disabled.size}/${tools.length} enabled</span><a href="#" id="uf-mcp-all">All</a> <a href="#" id="uf-mcp-none">None</a></span></div><div class="mcp-tools-list">${tools.map(t => `<label title="${esc(t.description)}"><input type="checkbox" data-mcp-tool-name="${esc(t.name)}" ${!t.is_disabled ? 'checked' : ''}><span><strong>${esc(t.name)}</strong> <span style="opacity:max(0.5, var(--dim-min))">— ${esc((t.description||'').slice(0,80))}</span></span>${_mcpPolicySelect(t)}</label>`).join('')}</div>`;
              const saveFn = async () => {
                const dis = [];
                panel.querySelectorAll('input[type=checkbox]').forEach(cb => { if (!cb.checked) dis.push(cb.dataset.mcpToolName); });
                try {
                  _succeeded(await apiJson(`/api/mcp/servers/${srv.id}/tools`, { method: 'PATCH', body: { disabled: dis } }));
                } catch (err) {
                  uiModule.showError(_failNote('Could not save the tool list.', err));
                  return;
                }
                const cnt = panel.querySelector('.mcp-tools-count');
                if (cnt) cnt.textContent = `${tools.length - dis.length}/${tools.length} enabled`;
              };
              panel.querySelectorAll('input[type=checkbox]').forEach(cb => cb.addEventListener('change', saveFn));
              panel.querySelectorAll('select[data-mcp-policy]').forEach(sel => sel.addEventListener('change', async () => {
                try {
                  _succeeded(await apiJson(`/api/mcp/servers/${srv.id}/tools/${encodeURIComponent(sel.dataset.mcpPolicy)}/policy`,
                    { method: 'PUT', body: { policy: sel.value } }));
                } catch (err) {
                  uiModule.showError(_failNote('Could not save the tool rule.', err));
                  return;
                }
                const cb = panel.querySelector(`input[data-mcp-tool-name="${CSS.escape(sel.dataset.mcpPolicy)}"]`);
                if (cb) cb.checked = sel.value !== 'off';
              }));
              el('uf-mcp-all')?.addEventListener('click', (e) => { e.preventDefault(); panel.querySelectorAll('input[type=checkbox]').forEach(cb => cb.checked = true); saveFn(); });
              el('uf-mcp-none')?.addEventListener('click', (e) => { e.preventDefault(); panel.querySelectorAll('input[type=checkbox]').forEach(cb => cb.checked = false); saveFn(); });
            }
          } catch (_) { panel.innerHTML = errorHtml({ text: 'The tools could not be loaded.', compact: true }); }
        }
      } catch (_) { formEl.innerHTML = errorHtml({ text: 'The server could not be loaded.', compact: true }); }
    } else {
      formEl.innerHTML = `
        <div class="admin-card" style="margin-top:8px">
          <h2 style="font-size:var(--text-md)">Add MCP server</h2>
          <div class="settings-col">
            <div class="settings-row"><label class="settings-label">Name</label><input id="uf-mcp-name" class="settings-input" placeholder="Server name"></div>
            <div class="settings-row"><label class="settings-label">Transport</label><select id="uf-mcp-transport" class="settings-input"><option value="http">Web address (Streamable HTTP)</option><option value="sse">Web address (SSE)</option><option value="stdio">Command (stdio)</option></select></div>
            <div id="uf-mcp-stdio-fields" style="display:none;flex-direction:column;gap:6px;">
              <div class="settings-row"><label class="settings-label">Command</label><input id="uf-mcp-cmd" class="settings-input" placeholder="npx"></div>
              <div class="settings-row"><label class="settings-label">Args</label><input id="uf-mcp-args" class="settings-input" placeholder='["-y", "@modelcontextprotocol/server-filesystem"]'></div>
              <div class="settings-row"><label class="settings-label">Env</label><input id="uf-mcp-env" class="settings-input" placeholder='{"KEY": "value"}'></div>
            </div>
            <div id="uf-mcp-sse-fields" style="display:flex;flex-direction:column;gap:6px;">
              <div class="settings-row"><label class="settings-label">URL</label><input id="uf-mcp-url" class="settings-input" placeholder="https://mcp.example.com/mcp"></div>
              <div class="settings-row"><label class="settings-label" for="uf-mcp-token" title="Sent as Authorization: Bearer. Stored encrypted; never shown again.">Token</label><input id="uf-mcp-token" class="settings-input" type="password" autocomplete="off" placeholder="Paste the token (if the server needs one)"></div>
              <details><summary style="font-size:var(--text-xs);cursor:pointer">Other headers</summary><textarea id="uf-mcp-headers" class="settings-input" rows="2" autocomplete="off" spellcheck="false" placeholder="X-Header: value (one per line)" style="width:100%;margin-top:6px"></textarea></details>
            </div>
            <div class="settings-row"><label class="settings-label" for="uf-mcp-use">In chats</label><select id="uf-mcp-use" class="settings-input" title="${esc(MCP_USE_HINT)}">${mcpUseOptions()}</select></div>
            <div class="settings-row" style="margin-top:10px;align-items:center;justify-content:flex-end;gap:6px;">
              <span id="uf-mcp-msg" style="font-size:var(--text-xs);flex:1;margin-right:8px"></span>
              <button class="admin-btn-add" id="uf-mcp-save" style="background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));font-weight:600;">Save</button>
              <button class="admin-btn-add" id="uf-mcp-cancel" style="background:transparent;color:var(--accent);border-color:color-mix(in srgb, var(--accent) 45%, var(--border));">Cancel</button>
            </div>
          </div>
        </div>`;
      el('uf-mcp-transport').addEventListener('change', () => {
        const v = el('uf-mcp-transport').value;
        const isUrl = (v === 'sse' || v === 'http');
        el('uf-mcp-stdio-fields').style.display = isUrl ? 'none' : 'flex';
        el('uf-mcp-sse-fields').style.display = isUrl ? 'flex' : 'none';
        const urlInput = el('uf-mcp-url');
        if (urlInput) urlInput.placeholder = (v === 'http') ? 'https://mcp.example.com/mcp' : 'http://localhost:3001/sse';
      });
      el('uf-mcp-cancel').addEventListener('click', () => { formEl.style.display = 'none'; });
      el('uf-mcp-save').addEventListener('click', async () => {
        const transport = el('uf-mcp-transport').value;
        const fd = new FormData();
        fd.append('name', el('uf-mcp-name').value);
        fd.append('transport', transport);
        if (transport === 'stdio') {
          fd.append('command', el('uf-mcp-cmd').value);
          // bad args rejected: would spawn empty argv
          let args;
          try { args = JSON.stringify(JSON.parse(el('uf-mcp-args').value || '[]')); }
          catch (_) { el('uf-mcp-msg').textContent = 'Args must be valid JSON, e.g. ["-y", "pkg"]'; return; }
          let env  = '{}'; try { env  = JSON.stringify(JSON.parse(el('uf-mcp-env').value  || '{}')); } catch (_) {}
          fd.append('args', args);
          fd.append('env', env);
        } else {
          fd.append('url', el('uf-mcp-url').value);
          const token = el('uf-mcp-token').value.trim();
          if (token) fd.append('token', token);
          const { headers } = parseHeaderLines(el('uf-mcp-headers').value);
          if (Object.keys(headers).length) fd.append('headers', JSON.stringify(headers));
        }
        fd.append('chat_use', el('uf-mcp-use').value);
        const saveBtn = el('uf-mcp-save'), cancelBtn = el('uf-mcp-cancel');
        const _origLabel = saveBtn.textContent;
        _setBtnLoading(saveBtn, true, 'Saving…'); if (cancelBtn) cancelBtn.disabled = true;
        try {
          const data = await apiJson('/api/mcp/servers', { form: fd, fallback: 'Failed' });
          if (data.needs_auth) {
            el('uf-mcp-msg').textContent = 'Preparing authorization…';
            _handleMcpAuth(data.id, data.auth_url);
          } else if (data.connected || data.status === 'connected') {
            el('uf-mcp-msg').textContent = `Connected (${data.tool_count || 0} tools)`;
            formEl.style.display = 'none'; await renderList();
          } else {
            await renderList(); showMcpForm(data.id);
          }
        } catch (e) { el('uf-mcp-msg').textContent = errorText(e, 'Failed'); }
        finally { _setBtnLoading(saveBtn, false, _origLabel); if (cancelBtn) cancelBtn.disabled = false; }
      });
    }
  }

  window.addEventListener('outis-integrations-changed', (e) => {
    if (e.detail && e.detail.wizard && listEl.isConnected) renderList();
  });
  window.addEventListener('outis:ticktick-changed', () => { if (listEl.isConnected) renderList(); });
  window.addEventListener('outis:intg-edit', (e) => {
    const { type, id } = e.detail || {};
    if (!type) return;
    formEl.style.display = '';
    showForm(type, id || 'new');
    requestAnimationFrame(() => { try { formEl.scrollIntoView({ block: 'start' }); } catch (_) {} });
  });

  if (addBtn) {
    const _iconFor = (k) => (INTG_TYPES[k]?.icon || '').replace(/width="14"/, 'width="16"').replace(/height="14"/, 'height="16"');
    const _rowsHtml = INTG_ADD_ITEMS.map((it) => {
      const attrs = it.wizard ? `data-wizard-open="${esc(it.wizard)}"` : `data-value="${esc(it.type)}"${it.preset ? ` data-preset="${esc(it.preset)}"` : ''}`;
      return `<button type="button" role="menuitem" class="uf-type-option" data-add-item="${esc(it.id)}" ${attrs} style="display:flex;align-items:center;gap:10px;width:100%;padding:8px 10px;background:transparent;border:0;color:var(--fg);font:inherit;cursor:pointer;text-align:left;"><span style="display:inline-flex;color:var(--accent);flex-shrink:0;">${_iconFor(it.icon)}</span><span style="display:flex;flex-direction:column;min-width:0;"><span>${esc(it.label)}</span><span class="admin-toggle-sub" style="margin:0;">${esc(it.hint)}</span></span></button>`;
    }).join('');

    if (!addBtn.parentElement.classList.contains('uf-add-anchor')) {
      addBtn.parentElement.style.position = 'relative';
      addBtn.parentElement.classList.add('uf-add-anchor');
    }
    let _menuEl = null;
    let _closeMenu = () => {};
    addBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      if (_menuEl) { _closeMenu(); return; }
      const menu = document.createElement('div');
      menu.className = 'uf-add-menu';
      menu.setAttribute('role', 'menu');
      menu.innerHTML = _rowsHtml;
      menu.style.cssText = 'position:absolute;right:0;z-index:1000;background:var(--panel);border:1px solid var(--border);border-radius:6px;max-height:340px;overflow-y:auto;box-shadow:0 6px 18px rgba(0,0,0,0.25);min-width:220px;';
      addBtn.parentElement.appendChild(menu);
      _menuEl = menu;
      const tRect = addBtn.getBoundingClientRect();
      const mRect = menu.getBoundingClientRect();
      const below = window.innerHeight - tRect.bottom;
      const above = tRect.top;
      if (mRect.height > below && above > below) {
        menu.style.top = 'auto'; menu.style.bottom = 'calc(100% + 2px)';
      } else {
        menu.style.top = 'calc(100% + 2px)'; menu.style.bottom = 'auto';
      }
      menu.querySelectorAll('.uf-type-option').forEach(btn => {
        btn.addEventListener('mouseenter', () => { btn.style.background = 'color-mix(in srgb, var(--fg) 8%, transparent)'; });
        btn.addEventListener('mouseleave', () => { btn.style.background = 'transparent'; });
        btn.addEventListener('click', (ev) => {
          if (btn.dataset.wizardOpen) { _closeMenu(); return; }
          ev.stopPropagation();
          const k = btn.dataset.value;
          _closeMenu();
          formEl.style.display = '';
          showForm(k, 'new', { preset: btn.dataset.preset || '' });
        });
      });
      _closeMenu = bindMenuDismiss(menu, () => { menu.remove(); _menuEl = null; }, (ev) => !menu.contains(ev.target) && ev.target !== addBtn);
    });
  }

  await new Promise(resolve => whenPageShown(listEl, () => renderList().then(resolve, resolve), 'integrations-list'));
}

export function open(tab) { _shell.open(tab); raiseSettingsAbove(null); }
setSettingsOpener(open);
export function close() { _shell.close(); }
function syncAdminVisibility() { _shell.syncAdminVisibility(); }

handleSettingsOauthReturn({ openSettings: open });
handleSetupRedirect({ openSettings: open });

const settingsModule = { open, close, initUnifiedIntegrations, syncAdminVisibility };


export default settingsModule;

const _MCP_RULE_WORDS = { read: 'runs (read-only)', write: 'runs unattended (write)', ask: 'asks you',
  server_held: 'runs; the server asks for approval', off: 'off' };
function _mcpPolicySelect(t) {
  const p = t.trust_policy;
  if (!p) return '';
  const cur = p.override || 'default';
  const opt = (v, label) => `<option value="${v}"${cur === v ? ' selected' : ''}>${label}</option>`;
  return ` <select class="settings-input mcp-tool-policy" data-mcp-policy="${esc(t.name)}" title="MCP trust rule for this tool" aria-label="Rule for ${esc(t.name)}">`
    + opt('default', `By annotations: ${_MCP_RULE_WORDS[p.default] || p.default}`) + opt('run', 'Run') + opt('ask', 'Ask') + opt('off', 'Off')
    + '</select>';
}
