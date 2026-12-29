import Storage from '../ui/boot/storage.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import workspaceModule from '../workspace/index.js';
import presetsModule from '../chat/presets.js?v=20261027b9';
import chatModule from '../chat/index.js?v=20261027b9';
import { documentModule } from '../ui/boot/lazyModules.js';
import sessionModule from '../chat/sessions.js';
import * as researchPanelModule from '../research/panel.js?v=20261027b9';
import { getTools } from '../ui/boot/appConfig.js';
import { icon } from '../ui/widgets/icons.js';
import chatType from '../agent/chatType.js';
import { el } from './env.js';


function _startFreshChat() {
  try {
    const prevId = sessionModule && sessionModule.getCurrentSessionId ? sessionModule.getCurrentSessionId() : null;
    if (chatModule && chatModule.detachCurrentStream) chatModule.detachCurrentStream(prevId);
    else if (chatModule && chatModule.abortCurrentRequest) chatModule.abortCurrentRequest();
  } catch (e) {
    console.warn('fresh chat stream detach failed:', e);
  }
  if (sessionModule) sessionModule.setCurrentSessionId(null);
  const box = el('chat-history');
  if (box) box.innerHTML = '';
  if (chatModule && chatModule.showWelcomeScreen) {
    chatModule.showWelcomeScreen();
  }
  if (documentModule && documentModule.closePanel) documentModule.closePanel();
  if (researchPanelModule && researchPanelModule.isOpen()) researchPanelModule.closePanel();
  if (typeof updatePlusDot === 'function') updatePlusDot();
  if (presetsModule && presetsModule.deactivateOverrides) presetsModule.deactivateOverrides({ save: true });
}

/** Sync Group Chat indicator button + overflow. */
function _syncGroupIndicator(active) {
  const btn = el('group-toggle-btn');
  const overflow = el('overflow-group-btn');
  const chk = el('group-toggle');
  if (btn) {
    btn.style.display = active ? '' : 'none';
    btn.classList.toggle('active', active);
  }
  if (overflow) {
    overflow.classList.toggle('active', active);
    overflow.style.display = active ? 'none' : '';
  }
  if (chk) chk.checked = active;
  const _mpw = el('model-picker-wrap');
  if (_mpw) _mpw.style.display = active ? 'none' : '';
  if (active) {
    const _webChk = el('web-toggle');
    if (_webChk && _webChk.checked) {
      _webChk.checked = false;
      saveToolPref('web', (loadToggleState().mode || 'chat'), false);
    }
  }
  const s = loadToggleState(); s.group = active; saveToggleState(s);
  updatePlusDot();
  document.dispatchEvent(new CustomEvent('overflow-state-change'));

  const ws = el('welcome-screen');
  const welcomeName = document.querySelector('.welcome-name');
  const welcomeSub = el('welcome-sub');
  const tipEl = el('welcome-tip');
  const _resIco = icon('microscope', { size: null, cls: 'welcome-boat', attrs: 'style="position:relative;top:0.5px;"' });
  if (active) {
    if (welcomeName) {
      if (!welcomeName.dataset.researchOrigHtml) welcomeName.dataset.researchOrigHtml = welcomeName.innerHTML;
      welcomeName.innerHTML = _resIco + 'Research';
    }
    if (welcomeSub) {
      if (!welcomeSub.dataset.researchOrigText) welcomeSub.dataset.researchOrigText = welcomeSub.textContent;
      welcomeSub.textContent = 'A report with sources, from the web and your files.';
    }
    if (tipEl) {
      if (!tipEl.dataset.researchOrigTip) tipEl.dataset.researchOrigTip = tipEl.textContent;
      tipEl.textContent = '';
      tipEl.style.display = 'none';
    }
    const _incBtn = el('incognito-btn');
    if (_incBtn) { _incBtn.dataset.researchOrigDisplay = _incBtn.style.display; _incBtn.style.display = 'none'; }
    if (window.documentModule && window.documentModule.isPanelOpen()) {
      window.documentModule.closePanel();
    }
  } else {
    if (welcomeName && welcomeName.dataset.researchOrigHtml) {
      welcomeName.innerHTML = welcomeName.dataset.researchOrigHtml;
      delete welcomeName.dataset.researchOrigHtml;
    }
    if (welcomeSub && welcomeSub.dataset.researchOrigText) {
      welcomeSub.textContent = welcomeSub.dataset.researchOrigText;
      delete welcomeSub.dataset.researchOrigText;
    }
    if (tipEl && tipEl.dataset.researchOrigTip) {
      tipEl.textContent = tipEl.dataset.researchOrigTip;
      tipEl.style.opacity = '';
      tipEl.style.display = '';
      delete tipEl.dataset.researchOrigTip;
    }
    const _incBtn2 = el('incognito-btn');
    if (_incBtn2 && _incBtn2.dataset.researchOrigDisplay !== undefined) {
      _incBtn2.style.display = _incBtn2.dataset.researchOrigDisplay;
      delete _incBtn2.dataset.researchOrigDisplay;
    }
  }
  if (ws) { ws.style.animation = 'none'; ws.offsetHeight; ws.style.animation = 'welcome-enter 0.3s ease-out both'; }
}


function loadToggleState() {
  return Storage.loadToggleState();
}
function saveToggleState(state) {
  Storage.saveToggleState(state);
}

const MODE_TOOLS = [
  { btnId: 'web-toggle-btn',  checkboxId: 'web-toggle',  stateKey: 'web' },
  { btnId: 'bash-toggle-btn', checkboxId: 'bash-toggle', stateKey: 'bash' },
];

function _modeKey(stateKey, mode) { return `${stateKey}_${mode}`; }

function loadToolPref(stateKey, mode) {
  const state = loadToggleState();
  const key = _modeKey(stateKey, mode);
  if (Object.prototype.hasOwnProperty.call(state, key)) return !!state[key];
  return mode === 'agent';
}

function saveToolPref(stateKey, mode, value) {
  const state = loadToggleState();
  state[_modeKey(stateKey, mode)] = value;
  saveToggleState(state);
  if (stateKey === 'web') _pushWebTogglePref(state);
}

function _webTogglePref(state) {
  return {
    agent: Object.prototype.hasOwnProperty.call(state, 'web_agent') ? !!state.web_agent : true,
    chat: Object.prototype.hasOwnProperty.call(state, 'web_chat') ? !!state.web_chat : false,
  };
}
function _pushWebTogglePref(state) {
  // The server pref owns the toggle, so a lost write is said
  const _lost = () => uiModule?.showToast?.('Web toggle not saved; other devices keep the old setting', 2500);
  try {
    fetch('/api/prefs/web_toggle', {
      method: 'PUT', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ value: _webTogglePref(state) }),
    }).then(r => { if (!r.ok) _lost(); }, _lost);
  } catch (_) { _lost(); }
}
async function _pullWebTogglePref() {
  try {
    const res = await fetch('/api/prefs/web_toggle', { credentials: 'same-origin' });
    if (!res.ok) return;
    const value = (await res.json())?.value;
    const state = loadToggleState();
    if (!value || typeof value !== 'object') {
      _pushWebTogglePref(state);
      return;
    }
    if (typeof value.agent === 'boolean') state.web_agent = value.agent;
    if (typeof value.chat === 'boolean') state.web_chat = value.chat;
    saveToggleState(state);
    const on = loadToolPref('web', state.mode || 'chat');
    const chk = el('web-toggle');
    const btn = el('web-toggle-btn');
    if (chk) chk.checked = on;
    if (btn) { btn.classList.toggle('active', on); btn.setAttribute('aria-pressed', String(on)); }
    window.personaChooser?.syncChip?.();
  } catch (_) { /* keep the local state */ }
}
let _webPrefWired = false;
function _wireWebPrefRefresh() {
  if (_webPrefWired) return;
  _webPrefWired = true;
  window.addEventListener('focus', () => { _pullWebTogglePref(); });
  window.addEventListener('outis:chat-switched', () => { _pullWebTogglePref(); });
}

const TOOL_TOGGLE_TOAST_LABELS = {
  web: 'Web search',
  bash: 'Shell',
};

function showToolToggleToast(stateKey, active) {
  const label = TOOL_TOGGLE_TOAST_LABELS[stateKey];
  if (!label || !uiModule?.showToast) return;
  uiModule.showToast(`${label} ${active ? 'on' : 'off'}`, 1800);
}

function applyModeToToggles(mode) {
  MODE_TOOLS.forEach(({ btnId, checkboxId, stateKey }) => {
    const btn = el(btnId);
    if (!btn) return;
    if (mode === 'chat' && stateKey === 'bash') {
      btn.style.display = 'none';
      return;
    }
    btn.style.display = '';
    const on = loadToolPref(stateKey, mode);
    btn.classList.toggle('active', on);
    if (checkboxId) { const chk = el(checkboxId); if (chk) chk.checked = on; }
  });
  window.personaChooser?.syncChip?.();
}

const SPLASH_COUNT_KEY = 'outis-tool-splash-counts';
const SPLASH_MAX = 2;
const _toolSplashes = {
  web: { role: 'Web Search', text: 'Searches the web for relevant information to include in the response. Results are fetched and summarized before the AI answers.' },
  bash: { role: 'Shell access', text: 'Gives the AI access to a sandboxed shell for running commands, installing packages, and executing scripts. Use with caution.' },
  builder: { role: 'Tool Builder', text: 'Create custom mini-apps and tools the AI can use. Describe what you need and the AI will build a tool you can reuse across conversations.' },
};
function _showToolSplash(key) {
  const splash = _toolSplashes[key];
  if (!splash) return;
  const counts = Storage.getJSON(SPLASH_COUNT_KEY, {});
  const seen = counts[key] || 0;
  if (seen >= SPLASH_MAX) return;
  counts[key] = seen + 1;
  Storage.setJSON(SPLASH_COUNT_KEY, counts);
  if (chatModule && chatModule.hideWelcomeScreen) {
    chatModule.hideWelcomeScreen();
  }
  const chatBox = document.getElementById('chat-history');
  if (!chatBox) return;
  const div = document.createElement('div');
  div.className = 'msg msg-ai tool-splash';
  div.innerHTML = '<div class="role">' + splash.role + '</div><div class="body" style="opacity:max(0.7, var(--dim-min));font-size:0.92em">' + splash.text + '</div>';
  chatBox.appendChild(div);
  if (uiModule) uiModule.scrollHistory();
}

function updatePlusDot() {
  const plusBtn = el('overflow-plus-btn');
  if (!plusBtn) return;
  const menu = el('overflow-menu');
  const anyActive = menu ? Array.from(menu.querySelectorAll('.overflow-menu-item.active')).some(item => item.style.display !== 'none') : false;
  plusBtn.classList.toggle('has-active', anyActive);
  const label = anyActive ? 'More tools (some are on)' : 'More tools';
  plusBtn.title = label;
  plusBtn.setAttribute('aria-label', label);
}

export {
  _startFreshChat, _syncGroupIndicator, loadToggleState, saveToggleState,
  loadToolPref, saveToolPref, applyModeToToggles, _showToolSplash, updatePlusDot,
};

export function wireModeToggles() {
  (function initChatMode() {
    const currentMode = loadToggleState().mode === 'agent' ? 'agent' : 'chat';
    if (currentMode === 'chat') {
      const bashBtn = el('bash-toggle-btn');
      if (bashBtn) bashBtn.style.display = 'none';
    }
    function setMode(mode) {
      mode = mode === 'agent' ? 'agent' : 'chat';
      const st = loadToggleState();
      st.mode = mode;
      saveToggleState(st);
      try { workspaceModule.applyMode(mode); } catch (_) {}
      applyModeToToggles(mode);
    }
    window.__outisSetChatMode = setMode;
    window.__outisGetChatMode = () => (loadToggleState().mode === 'agent' ? 'agent' : 'chat');
    setMode(currentMode);
  })();

  (function initChatTypeKeys() {
    const msgInput = el('message');
    if (msgInput && !msgInput._outisTypeKeys) {
      msgInput._outisTypeKeys = true;
      msgInput.addEventListener('keydown', (e) => {
        if (e.key !== 'Tab' || e.altKey || e.ctrlKey || e.metaKey || e.isComposing) return;
        if (e.shiftKey) {
          e.preventDefault();
          e.stopPropagation();
          chatType.step();
          return;
        }
        const pane = window.appFocus?.current?.();
        if (pane && pane.id !== 'chat') {
          const win = document.getElementById(pane.id);
          if (!win) return;
          e.preventDefault();
          import('../ui/window/shell.js').then(m => m.focusIntoWindow(win, { always: true })).catch(() => {});
        }
      });
    }
    const chatBar = document.querySelector('.chat-input-bar');
    if (chatBar && !chatBar._outisTypeSwipe) {
      chatBar._outisTypeSwipe = true;
      let touchStartX = 0;
      let touchStartY = 0;
      let touchStartAt = 0;
      chatBar.addEventListener('touchstart', (e) => {
        if (!e.touches || e.touches.length !== 1) return;
        const t = e.touches[0];
        touchStartX = t.clientX;
        touchStartY = t.clientY;
        touchStartAt = Date.now();
      }, { passive: true });
      chatBar.addEventListener('touchend', (e) => {
        if (!touchStartAt || !e.changedTouches || e.changedTouches.length !== 1) return;
        if (!window.matchMedia || !window.matchMedia('(max-width: 768px)').matches) return;
        const t = e.changedTouches[0];
        const dx = t.clientX - touchStartX;
        const dy = t.clientY - touchStartY;
        const dt = Date.now() - touchStartAt;
        touchStartAt = 0;
        if (dt > 700 || Math.abs(dx) < 56 || Math.abs(dy) > 28 || Math.abs(dx) < Math.abs(dy) * 2) return;
        chatType.step(dx > 0);
      }, { passive: true });
    }
  })();
  function setupToggle(btnId, checkboxId, stateKey) {
    const btn = el(btnId);
    if (!btn) return;
    const mode = (loadToggleState().mode) || 'chat';
    const saved = loadToolPref(stateKey, mode);
    const chk = el(checkboxId);
    if (chk) chk.checked = saved;
    btn.classList.toggle('active', saved);
    btn.setAttribute('aria-pressed', String(saved));
    btn.addEventListener('click', () => {
      if (btn.classList.contains('tool-off')) {
        uiModule?.showToast?.(btn.title, 2500);
        return;
      }
      const curMode = (loadToggleState().mode) || 'chat';
      const chk = el(checkboxId);
      chk.checked = !chk.checked;
      btn.classList.toggle('active', chk.checked);
      btn.setAttribute('aria-pressed', String(chk.checked));
      saveToolPref(stateKey, curMode, chk.checked);
      window.personaChooser?.syncChip?.();
      showToolToggleToast(stateKey, chk.checked);
      if (chk.checked) _showToolSplash(stateKey);
    });
  }
  setupToggle('web-toggle-btn', 'web-toggle', 'web');
  _pullWebTogglePref();
  _wireWebPrefRefresh();
  let _webToolSyncSeq = 0;  // a slower, older /api/tools read never wins
  async function _syncWebToolAvailability() {
    const btn = el('web-toggle-btn');
    if (!btn) return;
    const seq = ++_webToolSyncSeq;
    let off = false;
    try {
      const rows = (await getTools())?.tools || [];
      off = rows.some(r => r && r.id === 'web_search' && r.enabled === false);
    } catch (_) { return; }
    if (seq !== _webToolSyncSeq) return;
    btn.classList.toggle('tool-off', off);
    if (off) btn.setAttribute('aria-disabled', 'true');
    else btn.removeAttribute('aria-disabled');
    btn.title = off ? 'Web search: turned off in Settings > Agent Tools' : 'Web search';
  }
  _syncWebToolAvailability();
  window.addEventListener('outis:tools-changed', _syncWebToolAvailability);
  setupToggle('bash-toggle-btn', 'bash-toggle', 'bash');
  try { workspaceModule.initWorkspace(); } catch (_) {}
}
