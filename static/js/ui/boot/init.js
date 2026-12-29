import Storage from './storage.js';
import { setPrivileges } from './privileges.js';

function markComposerUserEdited() {
  const msgInput = document.getElementById('message');
  if (!msgInput || msgInput.dataset.startupPreserveBound === '1') return;
  msgInput.dataset.startupPreserveBound = '1';
  msgInput.addEventListener('input', () => {
    window.__outisComposerUserEdited = !!msgInput.value;
    syncComposerModelPicker(msgInput);
  });
  syncComposerModelPicker(msgInput);
}

function syncComposerModelPicker(msgInput) {
  const wrap = document.getElementById('model-picker-wrap');
  if (!wrap || !msgInput) return;
  const lineHeight = parseFloat(getComputedStyle(msgInput).lineHeight) || 21;
  const typedEnough = msgInput.value.trim().length >= 64 || msgInput.scrollHeight > lineHeight * 2.2;
  wrap.classList.toggle('picker-auto-hidden', typedEnough);
}

function clearFreshComposerRestore() {
  const msgInput = document.getElementById('message');
  if (!msgInput || msgInput.dataset.drafts) return;  // chat/drafts.js fills it
  markComposerUserEdited();
  const hash = window.location.hash || '';
  const isEntityHash = /^#(?:document|note|image|email|event|automation|skill|research)-/.test(hash)
    || /^#open=(notes&note=|library(&|$)|lookout(&|$))/.test(hash);
  const hasSessionTarget = !!(hash && !isEntityHash);
  if (hasSessionTarget) return;
  if (window.__outisComposerUserEdited || document.activeElement === msgInput) return;
  if (msgInput.value) {
    msgInput.value = '';
    msgInput.dispatchEvent(new Event('input', { bubbles: true }));
  }
}

markComposerUserEdited();
clearFreshComposerRestore();
window.addEventListener('pageshow', clearFreshComposerRestore);
document.addEventListener('DOMContentLoaded', markComposerUserEdited, { once: true });

// SECURITY: wipe local / session storage when signed-in user differs from cached one.  window.__outisUserChecked
// gates prefsMirror until after wipe.
window.__outisUserChecked = (async () => {
  try {
    const res = await fetch('/api/auth/status', { credentials: 'same-origin' });
    if (!res.ok) return;
    const data = await res.json().catch(() => ({}));
    const liveUser = (data && data.username) || '';
    if (!liveUser) return;
    const KEY = 'outis-auth-user';
    const cachedUser = Storage.get(KEY);
    if (cachedUser && cachedUser !== liveUser) {
      const _keepKeys = new Set(['outis-last-user', KEY]);
      Storage.keys().filter(k => !_keepKeys.has(k)).forEach(k => Storage.remove(k));
      Storage.session.clear();
      clearFreshComposerRestore();
    }
    Storage.set(KEY, liveUser);
    try {
      const privs = (data && data.privileges) || {};
      const hideOn = (selector, allowed) => {
        if (allowed === undefined || allowed === true) return;
        document.querySelectorAll(selector).forEach(el => {
          el.style.display = 'none';
        });
      };
      hideOn('#overflow-doc-btn', privs.can_use_documents);
      import('../../agent/chatType.js').then(m => m.setResearchAllowed(privs.can_use_research)).catch(() => {});
      setPrivileges(privs);
      // No agent privilege = chat mode (server refuses agent turns).
      if (privs.can_use_agent === false) {
        try { window.__outisSetChatMode?.('chat'); } catch (_) {}
      }
    } catch (_) { /* DOM not ready or unexpected shape — UI gates are non-fatal */ }
  } catch (_) { /* anonymous / loopback mode — nothing to do */ }
})();

{
  const root = document.documentElement;
  const chatBar = document.querySelector('.chat-input-bar');
  const attachStrip = document.getElementById('attach-strip');
  const chatContainer = document.getElementById('chat-container');
  const _syncComposerClearance = () => {
    let top = window.innerHeight;
    for (const el of [attachStrip, chatBar]) {
      if (!el) continue;
      const rect = el.getBoundingClientRect();
      if (rect.height > 0) top = Math.min(top, rect.top);
    }
    const clearance = Math.max(12, Math.ceil(window.innerHeight - top + 8));
    root.style.setProperty('--composer-clearance', clearance + 'px');
  };
  requestAnimationFrame(_syncComposerClearance);
  if (typeof ResizeObserver !== 'undefined') {
    const ro = new ResizeObserver(_syncComposerClearance);
    if (chatBar) ro.observe(chatBar);
    if (attachStrip) ro.observe(attachStrip);
  }
  if (chatContainer && typeof MutationObserver !== 'undefined') {
    new MutationObserver(_syncComposerClearance).observe(chatContainer, {
      attributes: true,
      attributeFilter: ['class'],
    });
  }
  if (chatBar) chatBar.addEventListener('transitionend', _syncComposerClearance);
  window.addEventListener('resize', _syncComposerClearance);
}

/* ── Mobile viewport: chat visible over keyboard ── */
{
  if (window.visualViewport) {
    let _lastVVHeight = window.visualViewport.height;
    window.visualViewport.addEventListener('resize', function() {
      const vv = window.visualViewport;
      const keyboardOpened = vv.height < _lastVVHeight - 50;
      _lastVVHeight = vv.height;
      if (keyboardOpened) {
        var chatHistory = document.getElementById('chat-history');
        if (chatHistory) {
          requestAnimationFrame(function() {
            chatHistory.scrollTop = chatHistory.scrollHeight;
          });
        }
      }
    });
  }

}

(function () {
  let fired = false;
  function release() {
    if (fired) return;
    fired = true;
    requestAnimationFrame(() =>
      requestAnimationFrame(() => document.body.classList.add('welcome-ready'))
    );
  }
  try { if (document.fonts && document.fonts.ready) document.fonts.ready.then(release); } catch (_) {}
  if (document.readyState === 'complete') release();
  else window.addEventListener('load', release);
  setTimeout(release, 1200);
})();
