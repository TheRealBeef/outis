import Storage from '../ui/boot/storage.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import chatModule from '../chat/index.js?v=20261027b9';
import { adminModule } from '../ui/boot/lazyModules.js';
import searchChatModule from '../search/palette.js';
import sessionModule from '../chat/sessions.js';
import settingsModule from '../settings/index.js?v=20261027b9';
import { initKeyboardShortcuts } from '../ui/boot/keyboardShortcuts.js?v=20261027b9';
import { _countLineBreaks, _isForegroundChatBusy, _isLineBreakInputEvent, _isMobileChatInput, _shouldQueueFromMobileEnter, _shouldQueueFromMobileLineBreak, _submitChatFormDirect, _submitMobileQueuedInput, _syncMobileEnterKeyHint } from './composerQueue.js';
import { chatState } from '../chat/chatState.js';
import { API_BASE, el } from './env.js';

export function wireComposerInput({ _deactivateIncognito }) {
  const textarea = el('message');
  if (textarea) {
    _syncMobileEnterKeyHint(textarea);
    window.addEventListener('outis:chat-busy-change', () => _syncMobileEnterKeyHint(textarea));
    uiModule.autoResize(textarea);
    let previousTextareaValue = textarea.value || '';
    textarea.addEventListener('beforeinput', (e) => {
      if (_isLineBreakInputEvent(e) && _shouldQueueFromMobileLineBreak(textarea)) {
        e.preventDefault();
        e.stopPropagation();
        _submitMobileQueuedInput(textarea);
      }
    });
    textarea.addEventListener('input', (e) => {
      const currentValue = textarea.value || '';
      // text put in the box by the app is no Enter
      const insertedLineBreak = e.isTrusted && (_isLineBreakInputEvent(e)
        || _countLineBreaks(currentValue) > _countLineBreaks(previousTextareaValue));
      if (insertedLineBreak && _shouldQueueFromMobileLineBreak(textarea)) {
        textarea.value = currentValue.replace(/\n+$/g, '');
        previousTextareaValue = textarea.value || '';
        _submitMobileQueuedInput(textarea);
        return;
      }
      previousTextareaValue = currentValue;
      uiModule.autoResize(textarea);
      _syncMobileEnterKeyHint(textarea);
    });
    textarea.addEventListener('paste', () => {
      setTimeout(() => uiModule.autoResize(textarea), 1);
    });
    textarea.addEventListener('keydown', (e) => {
      const isMobile = _isMobileChatInput();

      if (_shouldQueueFromMobileEnter(e, textarea) || (e.key === 'Enter' && !e.shiftKey && !e.isComposing && !isMobile)) {
        if (window._ghostAutocomplete && window._ghostAutocomplete.isActive()) {
          e.preventDefault();
          e.stopPropagation();
          window._ghostAutocomplete.accept();
          return;
        }
        e.preventDefault();
        e.stopPropagation();
        // a second quick Enter neither sends again nor stops the answer
        if (chatState._boxTaken || (!textarea.value.trim() && (e.repeat || performance.now() - chatState._sentAt < 1000))) return;
        const form = el('chat-form');
        if (form) {
          if (_isForegroundChatBusy() && textarea.value && textarea.value.trim()) {
            if (chatModule && chatModule.queueStreamingComposerRequest && chatModule.queueStreamingComposerRequest()) {
              return;
            }
            window.__outisQueueStreamingSubmit = Date.now();
          }
          _submitChatFormDirect(form);
        }
      }
    });
  }

  (function initGhostAutocomplete() {
    const textarea = el('message');
    const ghost = document.getElementById('message-ghost');
    if (!textarea || !ghost) return;

    let modelCache = null;
    let filtered = [];
    let cycleIdx = 0;
    let active = false;
    const CACHE_TTL = 60000;
    const CMD_RE = /^\/(new|create)\s/i;

    async function fetchModels() {
      if (modelCache && Date.now() - modelCache.ts < CACHE_TTL) return modelCache.models;
      try {
        const res = await fetch(`${API_BASE}/api/models`, { credentials: 'same-origin' });
        const data = await res.json();
        const models = [];
        (data.items || []).forEach(ep => {
          const displayNames = ep.models_display || ep.models || [];
          (ep.models || []).forEach((mid, i) => {
            models.push({
              mid,
              url: ep.url,
              endpointId: ep.endpoint_id || null,
              displayName: displayNames[i] || mid,
            });
          });
        });
        modelCache = { models, ts: Date.now() };
        return models;
      } catch (e) {
        console.warn('Ghost autocomplete: failed to fetch models', e);
        return modelCache ? modelCache.models : [];
      }
    }

    function hide() {
      active = false;
      filtered = [];
      cycleIdx = 0;
      ghost.textContent = '';
      ghost.style.display = 'none';
    }

    function show(typed, suggestion) {
      active = true;
      ghost.innerHTML = '';
      const span1 = document.createElement('span');
      span1.style.visibility = 'hidden';
      span1.textContent = typed;
      const span2 = document.createElement('span');
      span2.className = 'ghost-suggestion';
      span2.textContent = suggestion;
      ghost.appendChild(span1);
      ghost.appendChild(span2);
      ghost.style.display = 'block';
    }

    function syncSize() {
      const cs = getComputedStyle(textarea);
      ghost.style.width = cs.width;
      ghost.style.height = cs.height;
    }

    async function update() {
      const val = textarea.value;
      const match = val.match(CMD_RE);
      if (!match) { hide(); return; }

      const prefix = val.slice(match[0].length);
      const models = await fetchModels();
      if (!models.length) { hide(); return; }

      const lp = prefix.toLowerCase();
      filtered = models.filter(m =>
        m.mid.toLowerCase().startsWith(lp) || m.displayName.toLowerCase().startsWith(lp)
      );

      if (!filtered.length) { hide(); return; }

      cycleIdx = cycleIdx % filtered.length;
      const chosen = filtered[cycleIdx];
      const name = chosen.mid.toLowerCase().startsWith(lp) ? chosen.mid : chosen.displayName;
      const remainder = name.slice(prefix.length);
      if (!remainder && filtered.length <= 1) { hide(); return; }

      syncSize();
      show(val, remainder);
    }

    // ── Event listeners ─────────────────────────────────────────────

    textarea.addEventListener('input', () => {
      cycleIdx = 0;
      update();
    });

    textarea.addEventListener('keydown', (e) => {
      if (!active) return;

      if (e.key === 'Tab') {
        e.preventDefault();
        e.stopPropagation();
        const val = textarea.value;
        const match = val.match(CMD_RE);
        if (match && filtered.length) {
          const prefix = val.slice(match[0].length);
          const chosen = filtered[cycleIdx % filtered.length];
          const lp = prefix.toLowerCase();
          const name = chosen.mid.toLowerCase().startsWith(lp) ? chosen.mid : chosen.displayName;
          textarea.value = match[0] + name;
          textarea.dispatchEvent(new Event('input', { bubbles: true }));
        }
        return;
      }

      if (e.key === 'ArrowDown') {
        e.preventDefault();
        e.stopPropagation();
        cycleIdx = (cycleIdx + 1) % filtered.length;
        update();
        return;
      }

      if (e.key === 'ArrowUp') {
        e.preventDefault();
        e.stopPropagation();
        cycleIdx = (cycleIdx - 1 + filtered.length) % filtered.length;
        update();
        return;
      }

      if (e.key === 'Escape') {
        e.preventDefault();
        hide();
        return;
      }
    });

    textarea.addEventListener('blur', hide);

    const ro = new ResizeObserver(() => { if (active) syncSize(); });
    ro.observe(textarea);

    window._ghostAutocomplete = {
      isActive() { return active && filtered.length > 0; },
      accept() {
        if (!active || !filtered.length) return;
        const val = textarea.value;
        const match = val.match(CMD_RE);
        if (!match) { hide(); return; }
        const prefix = val.slice(match[0].length);
        const chosen = filtered[cycleIdx % filtered.length];
        const lp = prefix.toLowerCase();
        const name = chosen.mid.toLowerCase().startsWith(lp) ? chosen.mid : chosen.displayName;
        textarea.value = match[0] + name;
        hide();
        textarea.dispatchEvent(new Event('input', { bubbles: true }));
        setTimeout(() => {
          const form = el('chat-form');
          _submitChatFormDirect(form);
        }, 0);
      }
    };
  })();

  initKeyboardShortcuts({
    el, Storage, sessionModule, uiModule, chatModule,
    adminModule, settingsModule, searchChatModule,
    _deactivateIncognito, API_BASE
  });
}
