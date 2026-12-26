import Storage from '../../ui/boot/storage.js';
import { BRAND_NAME } from '../../ui/theme/branding.js';
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import markdownModule from '../../ui/widgets/markdown.js';
import sessionModule from '../sessions.js';
import chatRenderer from '../renderer.js?v=20261027b9';
import { CLOSE_ICON } from '../../ui/widgets/closeIcon.js';
import { icon } from '../../ui/widgets/icons.js';
import { apiJson } from '../../ui/boot/http.js';
import { slashState } from './state.js';

// ── Module state ────────────────────────────────────────────────


export let _addMessage = chatRenderer.addMessage;
export let _hideWelcomeScreen = chatRenderer.hideWelcomeScreen;


/** Persist message to session, fire-and-forget. */
export async function _persistMsg(role, content, metadata) {
  let sid = sessionModule.getCurrentSessionId();
  if (!sid && sessionModule.hasPendingChat?.()) {
    try {
      await sessionModule.materializePendingSession?.();
      sid = sessionModule.getCurrentSessionId();
    } catch (_) {}
  }
  if (!sid || !content) return;
  const payload = { role, content };
  if (metadata) payload.metadata = metadata;
  apiJson(`${slashState.API_BASE}/api/session/${encodeURIComponent(sid)}/message`, { body: payload, fallback: 'Not saved' }).catch((err) => {
    console.warn('[slash] message not saved', err);
    window.uiModule?.showError?.("Couldn't save this to the chat; it won't be there after a reload.");
  });
}

export function slashReply(text) {
  _hideWelcomeScreen();
  const chatBox = document.getElementById('chat-history');
  const div = document.createElement('div');
  div.className = 'msg msg-ai';
  div.dataset.source = 'slash';
  const role = document.createElement('div');
  role.className = 'role';
  role.textContent = BRAND_NAME;
  div.appendChild(role);
  const body = document.createElement('div');
  body.className = 'body';
  body.innerHTML = text;
  body.querySelectorAll('pre').forEach(pre => {
    if (!pre.querySelector('.copy-code')) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'copy-code';
      btn.title = 'Copy code';
      btn.setAttribute('data-code', pre.textContent);
      btn.innerHTML = icon('copy', { size: 14 });
      pre.appendChild(btn);
    }
  });
  div.appendChild(body);
  div.dataset.raw = body.textContent;
  div.appendChild(_slashFooter(div));
  chatBox.appendChild(div);
  uiModule.scrollHistory();
  _persistMsg('assistant', body.textContent, { source: 'slash' });
  return { el: div, body };
}

let _skillCatalogCache = { at: 0, items: [] };

export async function _loadSkillSlashCatalog(force = false) {
  const now = Date.now();
  if (!force && (now - _skillCatalogCache.at) < 15000) return _skillCatalogCache.items;
  try {
    const data = await apiJson(`${slashState.API_BASE}/api/skills/slash-catalog`, { fallback: 'catalog unavailable' });
    const items = Array.isArray(data.skills) ? data.skills : [];
    _skillCatalogCache = { at: now, items };
    return items;
  } catch {
    return _skillCatalogCache.items || [];
  }
}

function _submitComposedMessage(text) {
  const msgInput = document.getElementById('message');
  const form = document.getElementById('chat-form');
  if (!msgInput || !form) return false;
  setTimeout(() => {
    msgInput.value = text;
    msgInput.dispatchEvent(new Event('input', { bubbles: true }));
    form.dispatchEvent(new Event('submit', { cancelable: true, bubbles: true }));
  }, 350);
  return true;
}

export async function _invokeSkillByName(name, requestText, ctx) {
  const res = await fetch(`${slashState.API_BASE}/api/skills/${encodeURIComponent(name)}/invoke`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ request: requestText || '' })
  });
  if (!res.ok) {
    const err = await res.json().catch(() => null);
    slashReply(ctx?.esc ? ctx.esc(err?.detail || 'Skill is not available') : 'Skill is not available');
    return true;
  }
  const data = await res.json();
  if (!data.message || !_submitComposedMessage(data.message)) {
    slashReply('Could not start skill invocation.');
  }
  return true;
}

/** Slash reply footer: copy + dismiss. */
function _slashFooter(msgEl) {
  const footer = document.createElement('div');
  footer.className = 'msg-footer';
  const actions = document.createElement('span');
  actions.className = 'msg-actions';
  const copyBtn = document.createElement('button');
  copyBtn.className = 'footer-copy-btn';
  copyBtn.type = 'button';
  copyBtn.title = 'Copy message';
  const _copySvg = icon('copy', { size: 12 });
  const _checkSvg = icon('check', { size: 12 });
  copyBtn.innerHTML = _copySvg;
  copyBtn.onclick = (e) => {
    e.stopPropagation();
    uiModule.copyToClipboard(chatRenderer.copyMessageText(msgEl));
    copyBtn.innerHTML = _checkSvg;
    setTimeout(() => { copyBtn.innerHTML = _copySvg; }, 1500);
  };
  const delBtn = document.createElement('button');
  delBtn.className = 'msg-action-btn msg-delete-btn';
  delBtn.type = 'button';
  delBtn.title = 'Dismiss';
  delBtn.innerHTML = CLOSE_ICON;
  delBtn.onclick = (e) => { e.stopPropagation(); msgEl.remove(); };
  actions.appendChild(copyBtn);
  actions.appendChild(delBtn);
  footer.appendChild(actions);
  return footer;
}

/** Fake-streamed typewriter reply. Resolves when done. */
export function typewriterReply(text, options = {}) {
  return new Promise(resolve => {
    const chatBox = document.getElementById('chat-history');
    const div = document.createElement('div');
    div.className = 'msg msg-ai';
    div.dataset.source = 'slash';
    const role = document.createElement('div');
    role.className = 'role';
    role.textContent = BRAND_NAME;
    div.appendChild(role);
    const body = document.createElement('div');
    body.className = 'body';
    body.style.whiteSpace = 'pre-wrap';
    div.appendChild(body);
    chatBox.appendChild(div);
    uiModule.scrollHistory();
    let i = 0;
    const interval = Number.isFinite(options.interval) ? Math.max(1, options.interval) : 10;
    const iv = setInterval(() => {
      body.textContent = text.slice(0, ++i);
      uiModule.scrollHistory();
      if (i >= text.length) {
        clearInterval(iv);
        if (options.renderMarkdown) {
          requestAnimationFrame(() => {
            body.style.whiteSpace = '';
            body.innerHTML = markdownModule.processWithThinking(markdownModule.squashOutsideCode(text));
            if (markdownModule.renderMermaid) markdownModule.renderMermaid(body);
            uiModule.scrollHistory();
          });
        }
        div.dataset.raw = text;
        div.appendChild(_slashFooter(div));
        _persistMsg('assistant', text, { source: 'slash' });
        resolve(body);
      }
    }, interval);
  });
}

function _syncToggleUI(name, state) {
  const btnMap = { web: 'web-toggle-btn', bash: 'bash-toggle-btn', incognito: 'incognito-btn' };
  if (name === 'research' && window._syncResearchIndicator) {
    window._syncResearchIndicator(state);
  } else {
    const btn = document.getElementById(btnMap[name]);
    if (btn) btn.classList.toggle('active', state);
  }
}

export async function _quickToggle(name) {
  const toggleMap = { web: 'web-toggle', bash: 'bash-toggle', research: 'research-toggle' };
  const chk = document.getElementById(toggleMap[name]);
  if (!chk) return false;
  chk.checked = !chk.checked;
  _syncToggleUI(name, chk.checked);
  Storage.setToggle(name, chk.checked);
  await typewriterReply(`${name}: ${chk.checked ? 'on' : 'off'}`);
  return true;
}

export async function _applyToggle(name, val) {
  const toggleMap = { web: 'web-toggle', bash: 'bash-toggle', research: 'research-toggle' };
  const chk = document.getElementById(toggleMap[name]);
  if (!chk) return;
  const newState = val === 'on' ? true : val === 'off' ? false : !chk.checked;
  chk.checked = newState;
  _syncToggleUI(name, newState);
  Storage.setToggle(name, newState);
  await typewriterReply(`${name}: ${newState ? 'on' : 'off'}`);
}


/** Short ID or name -> full session UUID. */
export function _resolveSession(idOrName) {
  if (!idOrName || idOrName.length === 36) return idOrName;
  const sessions = sessionModule.getSessions();
  const q = idOrName.toLowerCase();
  const match = sessions.find(s => s.id.startsWith(q) || (s.name || '').toLowerCase() === q);
  return match ? match.id : idOrName;
}

export function _isCmd(str) { return str.startsWith('/') || str.startsWith('!'); }
