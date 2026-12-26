import { IS_MAC, isAltGrEvent } from './platform.js';
import { apiJson } from './http.js';
import { errorText } from '../widgets/panelStates.js';
import { elementWindows, shortcutWindows, openShortcutDefaults, openWindow } from '../window/registry.js';
import { fmtTime } from '../widgets/fmtTime.js';

const _defaultKeybinds = {
  search: 'ctrl+k', quick_add: 'ctrl+alt+a',
  switch_chat: 'ctrl+e',
  switch_project: 'ctrl+alt+p',
  new_session: 'ctrl+alt+n',
  fav_session: 'ctrl+alt+f', delete_session: 'ctrl+alt+d',
  cancel: 'escape', tts: 'alt+shift+t',
  incognito: 'ctrl+alt+i', settings: 'ctrl+,', focus_input: 'ctrl+/',
  ...openShortcutDefaults(),
  toggle_fullscreen: 'ctrl+alt+enter',
};
export { _defaultKeybinds as DEFAULT_KEYBINDS };
export const KEYBINDS_PREF_URL = '/api/prefs/keybinds';

/** Saved map over defaults; '' = unbound. */
export function mergeKeybinds(saved) {
  return { ..._defaultKeybinds, ...(saved && typeof saved === 'object' ? saved : {}) };
}

/** Load this user's map, apply it, return it (throws on failure). */
export async function loadKeybinds() {
  const saved = (await apiJson(KEYBINDS_PREF_URL)).value;
  window._outisKeybinds = mergeKeybinds(saved);
  return window._outisKeybinds;
}

/** Action's combo: saved binding, else default. */
export function getKeybind(action) {
  const kb = (typeof window !== 'undefined' && window._outisKeybinds) || _defaultKeybinds;
  if (typeof kb[action] === 'string') return kb[action];
  return _defaultKeybinds[action];
}

export function _matchesCombo(e, combo, isMac = IS_MAC) {
  if (typeof combo !== 'string' || !combo) return false;
  // Drop AltGr so non-US typing can't fire Ctrl+Alt shortcuts.
  if (isAltGrEvent(e, isMac)) return false;
  const parts = combo.split('+');
  const needCtrl = parts.includes('ctrl');
  const needAlt = parts.includes('alt');
  const needShift = parts.includes('shift');
  const key = parts.filter(p => p !== 'ctrl' && p !== 'alt' && p !== 'shift')[0] || '';
  if (needCtrl !== (e.ctrlKey || e.metaKey)) return false;
  if (needAlt !== e.altKey) return false;
  if (needShift !== e.shiftKey) return false;
  return e.key.toLowerCase() === key;
}

/**
 * Init keyboard shortcuts.
 * @param {Object} modules - References to app modules and helpers
 * @param {Function} modules.el - Element lookup helper (uiModule.el)
 * @param {Object} modules.Storage - Storage module
 * @param {Object} modules.sessionModule
 * @param {Object} modules.uiModule
 * @param {Object} modules.chatModule
 * @param {Object} modules.adminModule
 * @param {Object} modules.settingsModule
 * @param {Object} modules.searchChatModule
 * @param {Function} modules._deactivateIncognito
 * @param {string} modules.API_BASE
 */
export function initKeyboardShortcuts(modules) {
  const {
    el, Storage, sessionModule, uiModule, chatModule,
    adminModule, settingsModule, searchChatModule,
    _deactivateIncognito, API_BASE
  } = modules;

  window._outisKeybinds = { ..._defaultKeybinds };

  loadKeybinds().catch(() => {});

  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    if (document.querySelector('.small-dialog-overlay')) return;
    const cancels = document.querySelectorAll('[id$="-bulk-cancel"]');
    for (const btn of cancels) {
      const visible = (() => {
        if (btn.disabled || btn.closest('.hidden,[hidden]')) return false;
        const box = btn.closest('.memory-bulk-bar') || btn;
        const cs = getComputedStyle(box);
        if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0') return false;
        return box.offsetWidth > 0 || box.offsetHeight > 0 || box.getClientRects().length > 0;
      })();
      if (visible) {
        e.preventDefault();
        e.stopPropagation();
        e.stopImmediatePropagation();
        btn.click();
        return;
      }
    }
  }, true);

  const _WINDOW_TRIGGERS = { 'settings-modal': 'settings' };
  for (const w of elementWindows()) if (!(w.el in _WINDOW_TRIGGERS)) _WINDOW_TRIGGERS[w.el] = w.key;
  let _lastWindow = 'settings-modal';

  const _windowVisible = (id) => {
    const m = document.getElementById(id);
    if (!m || m.classList.contains('hidden')) return false;
    const cs = getComputedStyle(m);
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0') return false;
    return m.offsetWidth > 0 || m.offsetHeight > 0 || m.getClientRects().length > 0;
  };

  const _toggleActiveWindow = () => {
    let openId = null;
    for (const id in _WINDOW_TRIGGERS) {
      if (_windowVisible(id)) { openId = id; break; }
    }
    if (openId) {
      _lastWindow = openId;
      const m = document.getElementById(openId);
      const closeBtn = m && m.querySelector('.close-btn, .modal-close, [data-close]');
      if (closeBtn) closeBtn.click();
      else if (openId === 'settings-modal' && settingsModule) settingsModule.close();
      else openWindow(_WINDOW_TRIGGERS[openId], { toggle: true });
    } else if (_lastWindow === 'settings-modal') {
      if (settingsModule) settingsModule.open();
    } else {
      if (!openWindow(_WINDOW_TRIGGERS[_lastWindow]) && settingsModule) settingsModule.open();
    }
  };

  document.addEventListener('keydown', (e) => {
    const kb = window._outisKeybinds;

    if (_matchesCombo(e, kb.search)) {
      e.preventDefault();
      if (searchChatModule) {
        searchChatModule.isOpen() ? searchChatModule.closeSearch() : searchChatModule.openSearch();
      }
      return;
    }
    if (_matchesCombo(e, kb.switch_chat) && window.chatSwitcher && !e.defaultPrevented) {  // Chat switcher; a pane's own Ctrl+E wins
      e.preventDefault();
      window.chatSwitcher.toggleSwitcher();
      return;
    }
    if (_matchesCombo(e, kb.switch_project) && window.chatSwitcher?.openProjectSwitcher && !e.defaultPrevented) {
      e.preventDefault();
      window.chatSwitcher.openProjectSwitcher();
      return;
    }
    if (_matchesCombo(e, kb.quick_add)) {
      e.preventDefault();
      if (searchChatModule?.openQuickAdd) searchChatModule.openQuickAdd();
      return;
    }
    if (_matchesCombo(e, kb.tts)) {
      e.preventDefault();
      var mgr = window.aiTTSManager;
      if (!mgr || !mgr.available) return;
      if (mgr.isPlaying || mgr._processing) { mgr.stop(); return; }
      var allAI = document.querySelectorAll('#chat-history .msg-ai');
      for (var i = allAI.length - 1; i >= 0; i--) {
        var ttsBtn = allAI[i].querySelector('.ai-tts-button');
        if (ttsBtn) { ttsBtn.click(); return; }
      }
      return;
    }
    if (_matchesCombo(e, kb.fav_session)) {
      e.preventDefault();
      const sid = sessionModule && sessionModule.getCurrentSessionId();
      if (!sid) return;
      const s = sessionModule.getSessions().find(x => x.id === sid);
      if (!s) return;
      const newVal = !s.is_important;
      const fd = new FormData();
      fd.append('important', newVal);
      apiJson(`${API_BASE}/api/session/${sid}/important`, { form: fd }).then(() => {
        s.is_important = newVal;
        sessionModule.renderSessionList();
        uiModule.showToast(newVal ? 'Chat favourited' : 'Chat unfavourited');
      }).catch((err) => uiModule.showError(`Could not change the favourite. ${errorText(err, '')}`.trim()));
      return;
    }
    if (_matchesCombo(e, kb.delete_session)) {
      e.preventDefault();
      if (sessionModule && sessionModule.deleteCurrentSessionFromTopMenu) sessionModule.deleteCurrentSessionFromTopMenu();
      return;
    }
    if (_matchesCombo(e, kb.new_session)) {
      e.preventDefault();
      _deactivateIncognito();
      const sid = sessionModule && sessionModule.getCurrentSessionId();
      const sessions = sessionModule ? sessionModule.getSessions() : [];
      const cur = sessions.find(s => s.id === sid);
      const name = fmtTime(new Date(), { seconds: true });
      const fd = new FormData();
      fd.append('name', name);
      fd.append('endpoint_url', cur ? cur.endpoint_url || '' : '');
      fd.append('model', cur ? cur.model || '' : '');
      if (cur && cur.endpoint_id) fd.append('endpoint_id', cur.endpoint_id);
      fd.append('skip_validation', 'true');
      fetch(`${API_BASE}/api/session`, { method: 'POST', body: fd, credentials: 'same-origin' })
        .then(r => r.ok ? r.json() : null)
        .then(async data => {
          if (data) {
            await sessionModule.loadSessions();
            await sessionModule.selectSession(data.id);
          }
        });
      return;
    }
    const tgt = e.target;
    const inOtherField = tgt && tgt.id !== 'message'
      && (tgt.tagName === 'INPUT' || tgt.tagName === 'TEXTAREA' || tgt.isContentEditable);
    if (_matchesCombo(e, kb.cancel) && !e.defaultPrevented && !inOtherField && chatModule
        && (chatModule.isStreaming?.() || chatModule.isSending?.())) {
      chatModule.abortCurrentRequest(true);
    }
    if (_matchesCombo(e, kb.incognito)) {
      e.preventDefault();
      const btn = el('incognito-btn');
      if (btn) btn.click();
      return;
    }
    if (_matchesCombo(e, kb.settings)) {
      e.preventDefault();
      _toggleActiveWindow();
      return;
    }
    // open_<key> shortcuts; empty combos never match.
    for (const w of shortcutWindows()) {
      if (_matchesCombo(e, kb[`open_${w.key}`])) {
        e.preventDefault();
        openWindow(w.key, { toggle: true });
        return;
      }
    }
    if (_matchesCombo(e, kb.focus_input)) {
      e.preventDefault();
      try { window.odyDockAreas?.revealChat?.(); } catch (_) {}
      const inp = el('message');
      if (inp) inp.focus();
      return;
    }
  });
}
