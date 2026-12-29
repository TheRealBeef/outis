import Storage from '../ui/boot/storage.js';
import presetsModule from '../chat/presets.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import groupModule from '../chat/group.js';
import { icon } from '../ui/widgets/icons.js';
import { _syncGroupIndicator, applyModeToToggles } from './composerModes.js';
import { el } from './env.js';

export function wireIncognito() {

  const groupToggleBtn = el('group-toggle-btn');
  if (groupToggleBtn) {
    groupToggleBtn.addEventListener('click', (e) => {
      if (e.target.closest('.tool-indicator-x')) {
        _syncGroupIndicator(false);
        groupModule.stopGroup();
        return;
      }
      if (presetsModule && presetsModule.openCustomPresetModal) {
        presetsModule.openCustomPresetModal('group');
      }
    });
  }

  const incognitoBtn = el('incognito-btn');
  const INCOGNITO_EYE_OPEN = icon('eye', { size: 18 });
  const INCOGNITO_EYE_CLOSED = icon('incognito', { size: 18 });
  const SESSION_ICON_CHAT = icon('message-square', { size: 12 });
  const SESSION_ICON_INCOGNITO = icon('eye-off', { size: 12 });

  function _syncSessionIncognitoIcon(active) {
    const activeSession = document.querySelector('.list-item.active-session .session-icon');
    if (activeSession) {
      activeSession.innerHTML = active ? SESSION_ICON_INCOGNITO : SESSION_ICON_CHAT;
      activeSession.style.color = active ? 'var(--accent)' : '';
    }
  }

  if (incognitoBtn) {
    incognitoBtn.addEventListener('mousedown', (e) => e.preventDefault());
    incognitoBtn.addEventListener('click', () => {
      const chk = el('incognito-toggle');
      const ws = el('welcome-screen');
      if (ws && ws.classList.contains('hidden') && !chk.checked) return;
      // A private chat stays one: leaving is a new chat.
      const open = sessionModule?.getCurrentSessionId?.();
      if (chk.checked && open && sessionModule.isPrivateSession(open)) { window.newChat?.({ carryDocument: false }); return; }
      _set(!chk.checked);
    });
  }

  /** `opened`: a private chat was opened, its messages stay. */
  function _set(on, { opened = false } = {}) {
      const ws = el('welcome-screen');
      const chk = el('incognito-toggle');
      if (!incognitoBtn || !chk || chk.checked === on) return;
      chk.checked = on;
      incognitoBtn.classList.toggle('active', chk.checked);
      const tipEl = el('welcome-tip');
      incognitoBtn.title = chk.checked ? 'Leave Nobody mode (private chat)' : 'Nobody mode: a private chat with no memory or skills, and nothing saved';
      const welcomeName = document.querySelector('.welcome-name');
      if (chk.checked) {
        if (!opened) try {
          if (sessionModule && sessionModule.setCurrentSessionId) sessionModule.setCurrentSessionId(null);
          const box = el('chat-history');
          if (box) box.innerHTML = '';
        } catch (_) {}
        incognitoBtn.innerHTML = INCOGNITO_EYE_CLOSED + '<span class="incognito-label">Nobody</span>';
        if (welcomeName) {
          welcomeName.dataset.originalHtml = welcomeName.innerHTML;
          welcomeName.innerHTML = icon('incognito', { size: null, cls: 'welcome-boat' }) + 'Nobody';
          welcomeName.style.animation = 'none';
          welcomeName.offsetHeight;
          welcomeName.style.animation = '';
        }
        if (ws) { ws.style.animation = 'none'; ws.offsetHeight; ws.style.animation = 'welcome-enter 0.3s ease-out both'; }
        const welcomeSub = el('welcome-sub');
        if (welcomeSub) {
          if (!welcomeSub.dataset.originalText) welcomeSub.dataset.originalText = welcomeSub.textContent;
          welcomeSub.textContent = "Who am I? I'm nobody.";
          welcomeSub.style.display = '';
        }
        if (tipEl) {
          tipEl.dataset.originalTip = tipEl.textContent;
          tipEl.classList.add('nobody-session-note');
          tipEl.innerHTML = '<span>No memory or skill activation.</span><span>Temporary chat \u2014 won\u2019t be saved.</span>';
          tipEl.style.opacity = 'max(0.5, var(--dim-min-toned))';
          tipEl.style.marginTop = '16px';
        }
        const beforeNobody = Storage.getJSON(Storage.KEYS.TOGGLES, {}) || {};
        if (!beforeNobody.nobody_prev_mode) beforeNobody.nobody_prev_mode = beforeNobody.mode || 'agent';
        Storage.setJSON(Storage.KEYS.TOGGLES, beforeNobody);
        const _offIds = ['web-toggle', 'bash-toggle'];
        _offIds.forEach(id => { const c = el(id); if (c) c.checked = false; });
        ['web-toggle-btn', 'bash-toggle-btn'].forEach(id => { const b = el(id); if (b) b.classList.remove('active'); });
        window.__outisSetChatMode('chat');
      } else {
        incognitoBtn.innerHTML = INCOGNITO_EYE_OPEN + '<span class="incognito-label">Nobody</span>';
        if (welcomeName && welcomeName.dataset.originalHtml) {
          welcomeName.innerHTML = welcomeName.dataset.originalHtml;
          welcomeName.style.animation = 'none';
          welcomeName.offsetHeight;
          welcomeName.style.animation = '';
        }
        if (ws) { ws.style.animation = 'none'; ws.offsetHeight; ws.style.animation = 'welcome-enter 0.3s ease-out both'; }
        const welcomeSub2 = el('welcome-sub');
        if (welcomeSub2) {
          if (welcomeSub2.dataset.originalText) {
            welcomeSub2.textContent = welcomeSub2.dataset.originalText;
            delete welcomeSub2.dataset.originalText;
          }
          welcomeSub2.style.display = '';
        }
        if (tipEl && Object.prototype.hasOwnProperty.call(tipEl.dataset, 'originalTip')) {
          tipEl.textContent = tipEl.dataset.originalTip;
          delete tipEl.dataset.originalTip;
          tipEl.classList.remove('nobody-session-note');
          tipEl.style.opacity = '';
          tipEl.style.marginTop = '';
        }
        const _ts = Storage.getJSON(Storage.KEYS.TOGGLES, {});
        const _restoreMode = _ts.nobody_prev_mode || 'agent';
        delete _ts.nobody_prev_mode;
        ['web_agent', 'bash_agent', 'web_chat', 'bash_chat'].forEach(k => {
          if (_ts[k] === false) delete _ts[k];
        });
        Storage.setJSON(Storage.KEYS.TOGGLES, _ts);
        window.__outisSetChatMode(_restoreMode === 'chat' ? 'chat' : 'agent');
        const _curMode = (Storage.getJSON(Storage.KEYS.TOGGLES, {}) || {}).mode || 'chat';
        try { applyModeToToggles(_curMode); } catch (_) {}
      }
      if (!chk.checked && ws && ws.classList.contains('hidden')) {
        incognitoBtn.style.display = 'none';
      }
      const _incInd = el('incognito-indicator');
      if (_incInd) _incInd.style.display = chk.checked ? '' : 'none';
      if (opened) incognitoBtn.style.display = '';
      _syncSessionIncognitoIcon(chk.checked);
      window.personaChooser?.syncChip?.();
  }
  window.__outisShowNobody = () => _set(true, { opened: true });

  const incognitoIndicator = el('incognito-indicator');
  if (incognitoIndicator) {
    incognitoIndicator.addEventListener('click', () => {
      if (incognitoBtn) incognitoBtn.click();
      else {
        const chk = el('incognito-toggle');
        if (chk) { chk.checked = false; }
        incognitoIndicator.style.display = 'none';
      }
    });
  }

  function _deactivateIncognito() {
    _set(false);
  }
  return _deactivateIncognito;
}
