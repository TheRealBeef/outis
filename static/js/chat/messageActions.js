import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from './sessions.js';
import turnStatus from './turnStatus.js';
import markdownModule from '../ui/widgets/markdown.js';
import spinnerModule from '../ui/widgets/spinner.js';
import { documentModule } from '../ui/boot/lazyModules.js';
import { branchFrom } from './branch.js';
import { loadPanel } from '../ui/window/panels.js?v=20261027b9';
import { CLOSE_ICON } from '../ui/widgets/closeIcon.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { apiJson, throwIfNotOk } from '../ui/boot/http.js';
import { chatState } from './chatState.js';
import { hasActiveStream } from './streamRegistry.js';
import { _showActionError } from './turn/support.js';

/** Regenerate: truncate to preceding user message, resubmit it. */
/** Edit user message: truncate before it, resubmit edited text. */
function _userMessageAttachments(userMsgElement) {
  const found = [];
  const add = (id, name, image) => {
    if (id && !found.some(a => a.id === id)) found.push({ id, name: name || '', image: !!image });
  };
  userMsgElement.querySelectorAll('[data-file-id]').forEach(el => {
    const image = el.classList.contains('attach-image-preview');
    const name = image
      ? (el.querySelector('.attach-image-name')?.textContent || el.querySelector('img')?.alt || '')
      : (el.dataset.name || el.querySelector('.attach-card-name')?.textContent || '');
    add(el.dataset.fileId, name, image);
  });
  if (!found.length) {
    userMsgElement.querySelectorAll('.attach-image-preview img, .attach-card img').forEach(img => {
      const m = (img.getAttribute('src') || '').match(/\/api\/upload\/([A-Za-z0-9_\-]+)/);
      if (m) add(m[1], img.alt || '', true);
    });
  }
  return found;
}

function _replyStillStreaming() {
  const sid = sessionModule && sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId();
  if (!sid || !hasActiveStream(sid)) return false;
  uiModule.showToast('Wait for the reply to finish, or stop it first.');
  return true;
}

/** Cut the saved chat before this user message. By id only: the page may hold just the newest messages. */
async function _truncateBefore(sessionId, userMsgElement, reason) {
  const id = userMsgElement.dataset.dbId;
  if (!id) throw new Error('This message is not saved yet. Reload the chat and try again.');
  await apiJson(`${chatState.API_BASE}/api/session/${sessionId}/truncate`, { body: { before_msg_id: id, reason }, fallback: 'Server error' });
}

/** Later turns would go: 'replace' | 'branch' | null (cancelled). */
async function _askReplaceLater(count, action) {
  if (!count) return 'replace';
  const ok = await uiModule.styledConfirm(
    `${action} replaces the ${count === 1 ? 'message' : `${count} messages`} below. Branch keeps ${count === 1 ? 'it' : 'them'} here and continues in a new chat.`,
    { title: action, confirmText: 'Replace', alternateText: 'Branch', danger: true });
  return ok === 'alternate' ? 'branch' : ok ? 'replace' : null;
}

/** New chat with everything before this user message; true when open. */
async function _branchBefore(allMsgs, userIndex) {
  return !!(userIndex > 0 ? await branchFrom(allMsgs[userIndex - 1]) : await branchFrom(null, { empty: true }));
}

/** Bubbles after `index`, without the continuation bubbles of the same answer. */
function _laterCount(allMsgs, index) {
  let i = index + 1;
  while (i < allMsgs.length && allMsgs[i].classList.contains('msg-continuation')) i++;
  return allMsgs.length - i;
}

export async function editUserMessage(userMsgElement) {
  if (_replyStillStreaming()) return;
  const box = document.getElementById('chat-history');
  const allMsgs = Array.from(box.querySelectorAll('.msg'));
  const msgIndex = allMsgs.indexOf(userMsgElement);
  if (msgIndex < 0) return;
  if (userMsgElement.querySelector('.edit-textarea')) return;

  const bodyEl = userMsgElement.querySelector('.body');
  let currentText = (userMsgElement.dataset.raw || (bodyEl ? bodyEl.textContent : '') || '').trim();
  currentText = currentText.replace(/\s*\[\d+ attachment\(s\)\]$/, '');
  let attachments = _userMessageAttachments(userMsgElement);
  const laterCount = allMsgs.length - msgIndex - 1;
  const prevMsg = msgIndex > 0 ? allMsgs[msgIndex - 1] : null;

  const editor = document.createElement('textarea');
  editor.className = 'edit-textarea';
  editor.value = currentText;
  editor.rows = Math.max(2, currentText.split('\n').length);

  const chips = document.createElement('div');
  chips.className = 'attach-strip edit-attach-strip';
  const renderChips = () => {
    chips.replaceChildren(...attachments.map(att => {
      const chip = document.createElement('div');
      chip.className = 'thumb';
      if (att.image) {
        chip.classList.add('thumb-image');
        const img = document.createElement('img');
        img.className = 'thumb-img';
        img.src = `/api/upload/${encodeURIComponent(att.id)}?thumb=1`;
        img.alt = att.name || 'image';
        chip.appendChild(img);
      } else {
        const span = document.createElement('span');
        span.textContent = att.name || 'attachment';
        chip.appendChild(span);
      }
      const x = document.createElement('button');
      x.type = 'button';
      x.innerHTML = CLOSE_ICON;
      x.setAttribute('aria-label', 'Remove attachment ' + (att.name || ''));
      x.addEventListener('click', (e) => {
        e.stopPropagation();
        attachments = attachments.filter(a => a !== att);
        renderChips();
      });
      chip.appendChild(x);
      return chip;
    }));
  };
  renderChips();

  let replaceNote = null;
  if (laterCount > 0) {
    replaceNote = document.createElement('div');
    replaceNote.className = 'edit-replace-note';
    const one = laterCount === 1;
    replaceNote.textContent = (one ? 'Send replaces the message below.' : `Send replaces the ${laterCount} messages below.`)
      + ' ' + (prevMsg ? 'Branch' : 'New chat') + (one ? ' keeps it' : ' keeps them') + ' and sends this in a new chat.';
  }

  const btnRow = document.createElement('div');
  btnRow.style.cssText = 'display:flex; gap:6px; margin-top:4px; flex-wrap:wrap;';

  const saveBtn = document.createElement('button');
  saveBtn.className = 'edit-save-btn';
  saveBtn.type = 'button';
  saveBtn.title = laterCount > 0 ? 'Send the edit and replace the later messages' : 'Send edited message';
  saveBtn.innerHTML = svgIcon('arrow-up', { size: 13 }) + '<span>Send</span>';
  let branchBtn = null;
  if (laterCount > 0) {
    branchBtn = document.createElement('button');
    branchBtn.className = 'edit-cancel-btn edit-branch-btn';
    branchBtn.type = 'button';
    branchBtn.title = 'Send the edit in a new chat; this chat keeps its later messages';
    branchBtn.innerHTML = svgIcon('git-branch', { size: 12 }) + '<span>' + (prevMsg ? 'Branch' : 'New chat') + '</span>';
  }
  const cancelBtn = document.createElement('button');
  cancelBtn.className = 'edit-cancel-btn';
  cancelBtn.type = 'button';
  cancelBtn.title = 'Cancel editing';
  cancelBtn.innerHTML = svgIcon('x', { size: 12 }) + '<span>Cancel</span>';
  btnRow.appendChild(saveBtn);
  if (branchBtn) btnRow.appendChild(branchBtn);
  btnRow.appendChild(cancelBtn);

  const originalHTML = bodyEl.innerHTML;
  bodyEl.innerHTML = '';
  bodyEl.appendChild(editor);
  if (attachments.length) bodyEl.appendChild(chips);
  if (replaceNote) bodyEl.appendChild(replaceNote);
  bodyEl.appendChild(btnRow);
  editor.focus();

  const restore = () => { bodyEl.innerHTML = originalHTML; };
  cancelBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    restore();
  });
  // Escape in the editor cancels
  editor.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || e.isComposing) return;
    e.preventDefault();
    e.stopPropagation();
    restore();
  });

  const submitEdit = (text) => {
    chatState._pendingRegenAttachments = attachments.map(a => a.id);
    chatState._pendingRegenAttachInfo = attachments.length
      ? attachments.map(a => ({ id: a.id, name: a.name, mime: a.image ? 'image/*' : '' }))
      : null;
    const messageInput = uiModule.el('message');
    messageInput.value = text;
    const submitBtn = document.querySelector('.send-btn');
    if (submitBtn) submitBtn.click();
  };
  const readEdit = () => {
    const text = editor.value.trim();
    return text || attachments.length ? text : null;
  };
  const setBusy = (busy) => {
    for (const b of [saveBtn, branchBtn, cancelBtn]) if (b) b.disabled = busy;
  };

  saveBtn.addEventListener('click', async (e) => {
    e.stopPropagation();
    const newText = readEdit();
    if (newText === null) return;
    if (_replyStillStreaming()) return;

    const sessionId = sessionModule.getCurrentSessionId();
    if (!sessionId) return;

    setBusy(true);
    try {
      await _truncateBefore(sessionId, userMsgElement, 'edit');

      let node = userMsgElement;
      while (node) {
        const prev = node;
        node = node.nextElementSibling;
        prev.remove();
      }
      submitEdit(newText);
    } catch (err) {
      console.error('Edit failed:', err);
      setBusy(false);
      if (uiModule) _showActionError(err, 'Edit failed. Nothing was replaced.');
    }
  });

  if (branchBtn) {
    branchBtn.addEventListener('click', async (e) => {
      e.stopPropagation();
      const newText = readEdit();
      if (newText === null) return;
      if (_replyStillStreaming()) return;
      setBusy(true);
      const out = prevMsg ? await branchFrom(prevMsg) : await branchFrom(null, { empty: true });
      if (!out) { setBusy(false); return; }
      submitEdit(newText);
    });
  }

  editor.addEventListener('keydown', (e) => {
    const isMobile = window.innerWidth <= 768

    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && !isMobile) {
      e.preventDefault();
      saveBtn.click();
    }
  });
}

/** Resend user message; replaces from that turn unless `{ append: true }`. */
export async function resendUserMessage(userMsgElement, opts = {}) {
  if (_replyStillStreaming()) return;
  const appendOnly = Boolean(opts && opts.append);
  const replaceFromHere = !appendOnly || Boolean(opts && opts.replaceFromHere);
  const box = document.getElementById('chat-history');
  const allMsgs = Array.from(box.querySelectorAll('.msg'));
  const msgIndex = allMsgs.indexOf(userMsgElement);
  if (msgIndex < 0) return;

  const bodyEl = userMsgElement.querySelector('.body');
  let text = (userMsgElement.dataset.raw || (bodyEl ? bodyEl.textContent : '') || '').trim();
  text = text.replace(/\s*\[\d+ attachment\(s\)\]$/, '');

  const _attachEls = userMsgElement.querySelectorAll('[data-file-id]');
  let _ids = Array.from(_attachEls).map(el => el.dataset.fileId).filter(Boolean);
  if (!_ids.length) {
    const _imgs = userMsgElement.querySelectorAll('.attach-image-preview img, .attach-card img');
    for (const _im of _imgs) {
      const _m = (_im.getAttribute('src') || '').match(/\/api\/upload\/([A-Za-z0-9_\-]+)/);
      if (_m && _m[1] && !_ids.includes(_m[1])) _ids.push(_m[1]);
    }
  }

  // Legacy bubbles may hold filename as content: don't resend it if file attached.
  if (text && _ids.length && /^[^\n\r]{1,200}\.(png|jpe?g|gif|webp|svg|bmp|heic|heif)$/i.test(text)) {
    text = '';
  }
  if (!text && !_ids.length) {
    if (uiModule?.showError) uiModule.showError('Nothing to resend — message has no text and no attachments yet (try again after the upload finishes).');
    return;
  }

  const sessionId = sessionModule.getCurrentSessionId();
  if (!sessionId) return;

  try {
    let how = 'append';
    if (replaceFromHere) {
      const answer = allMsgs[msgIndex + 1];
      const own = answer && !answer.classList.contains('msg-user') ? msgIndex + 1 : msgIndex;
      how = await _askReplaceLater(_laterCount(allMsgs, own), 'Resend');
      if (!how) return;
    }
    if (how === 'branch') {
      if (!await _branchBefore(allMsgs, msgIndex)) return;
    } else if (how === 'replace') {
      await _truncateBefore(sessionId, userMsgElement, 'resend');

      let node = userMsgElement;
      while (node) {
        const prev = node;
        node = node.nextElementSibling;
        prev.remove();
      }
    }
    chatState._pendingRegenAttachments = _ids;

    const messageInput = uiModule.el('message');
    messageInput.value = text;
    const submitBtn = document.querySelector('.send-btn');
    if (submitBtn) submitBtn.click();
  } catch (err) {
    console.error('Resend failed:', err);
    if (uiModule) _showActionError(err, 'Resend failed.');
  }
}

export async function regenerateFrom(aiMsgElement) {
  if (_replyStillStreaming()) return;
  const box = document.getElementById('chat-history');
  const allMsgs = Array.from(box.querySelectorAll('.msg'));
  const aiIndex = allMsgs.indexOf(aiMsgElement);
  if (aiIndex < 0) return;

  let userIndex = -1;
  let userText = '';
  let userMsgEl = null;
  for (let i = aiIndex - 1; i >= 0; i--) {
    if (allMsgs[i].classList.contains('msg-user')) {
      userIndex = i;
      userMsgEl = allMsgs[i];
      const bodyEl = userMsgEl.querySelector('.body');
      userText = (userMsgEl.dataset.raw || (bodyEl ? bodyEl.textContent : '') || '').trim();
      userText = userText.replace(/\s*\[\d+ attachment\(s\)\]$/, '');
      break;
    }
  }

  if (userIndex < 0) {
    if (uiModule) uiModule.showError('Could not find the user message to regenerate');
    return;
  }

  const _attachEls = userMsgEl ? userMsgEl.querySelectorAll('[data-file-id]') : [];
  let _regenIds = Array.from(_attachEls).map(el => el.dataset.fileId).filter(Boolean);
  if (!_regenIds.length && userMsgEl) {
    const _imgs = userMsgEl.querySelectorAll('.attach-image-preview img, .attach-card img');
    for (const _im of _imgs) {
      const _m = (_im.getAttribute('src') || '').match(/\/api\/upload\/([A-Za-z0-9_\-]+)/);
      if (_m && _m[1] && !_regenIds.includes(_m[1])) _regenIds.push(_m[1]);
    }
  }
  if (userText && _regenIds.length &&
      /^[^\n\r]{1,200}\.(png|jpe?g|gif|webp|svg|bmp|heic|heif)$/i.test(userText.trim())) {
    userText = '';
  }

  if (!userText && !_regenIds.length) {
    if (uiModule) uiModule.showError('Nothing to regenerate — the user message has no text and no attachments');
    return;
  }

  const sessionId = sessionModule.getCurrentSessionId();
  if (!sessionId) return;

  const oldRaw = aiMsgElement.dataset.raw || aiMsgElement.querySelector('.body')?.textContent || '';
  const oldHtml = aiMsgElement.querySelector('.body')?.innerHTML || '';
  let variants = [];
  try { variants = JSON.parse(aiMsgElement.dataset.variants || '[]'); } catch(_) {}
  if (variants.length === 0) {
    variants.push({ raw: oldRaw, html: oldHtml, label: 'original' });
  }

  try {
    const how = await _askReplaceLater(_laterCount(allMsgs, aiIndex), 'Regenerate');
    if (!how) return;
    if (how === 'branch') {
      if (!await _branchBefore(allMsgs, userIndex)) return;
    } else {
      await _truncateBefore(sessionId, userMsgEl, 'regenerate');

      let node = userMsgEl.nextElementSibling;
      while (node) {
        const prev = node;
        node = node.nextElementSibling;
        prev.remove();
      }

      _pendingVariants = variants;
      _pendingVariantLabel = 'regen';
      chatState._hideUserBubble = true;
    }
    chatState._pendingRegenAttachments = _regenIds;
    const messageInput = uiModule.el('message');
    messageInput.value = userText;
    const submitBtn = document.querySelector('.send-btn');
    if (submitBtn) submitBtn.click();

  } catch (err) {
    console.error('Regenerate failed:', err);
    if (uiModule) _showActionError(err, 'Regenerate failed.');
  }
}

let _pendingVariants = null;
let _pendingVariantLabel = null;

/** After streaming: attach variant nav if regen. */
export function _attachVariantNav(msgElement) {
  if (!_pendingVariants) return;
  const variants = _pendingVariants;
  _pendingVariants = null;

  const newRaw = msgElement.dataset.raw || msgElement.querySelector('.body')?.textContent || '';
  const newHtml = msgElement.querySelector('.body')?.innerHTML || '';
  const varLabel = _pendingVariantLabel || 'regen';
  _pendingVariantLabel = null;
  variants.push({ raw: newRaw, html: newHtml, label: varLabel });

  msgElement.dataset.variants = JSON.stringify(variants);
  msgElement.dataset.variantIndex = String(variants.length - 1);

  _renderVariantNav(msgElement, variants, variants.length - 1);

  const sid = sessionModule.getCurrentSessionId();
  if (sid) {
    fetch(`${chatState.API_BASE}/api/session/${sid}/update-last-meta`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ metadata: { variants: variants, variantIndex: variants.length - 1 } })
    }).catch(e => console.warn('update-last-meta (variants) failed:', e));
  }
}

const _VARIANT_ICONS = { regen: '\u21BB', shorter: '\u2702', simpler: '?', original: '\u25CB' };
function _variantTagText(label) {
  return _VARIANT_ICONS[label] || _VARIANT_ICONS['original'];
}

function _renderVariantNav(msgElement, variants, currentIdx) {
  const old = msgElement.querySelector('.variant-nav');
  if (old) old.remove();

  if (variants.length < 2) return;

  const nav = document.createElement('span');
  nav.className = 'variant-nav';
  nav.addEventListener('click', (e) => e.stopPropagation());

  const divider = document.createElement('span');
  divider.className = 'variant-divider';
  divider.textContent = '|';
  nav.appendChild(divider);

  const curVariant = variants[currentIdx];
  const tagLabel = document.createElement('span');
  tagLabel.className = 'variant-tag' + (curVariant?.label === 'shorter' ? ' variant-tag-scissors' : '');
  tagLabel.textContent = _variantTagText(curVariant?.label);
  nav.appendChild(tagLabel);

  const prevBtn = document.createElement('button');
  prevBtn.className = 'variant-btn';
  prevBtn.textContent = '<';
  prevBtn.disabled = currentIdx === 0;
  prevBtn.addEventListener('click', (e) => { e.stopPropagation(); _switchVariant(msgElement, variants, currentIdx - 1); });
  nav.appendChild(prevBtn);

  const numLeft = document.createElement('button');
  numLeft.className = 'variant-num';
  numLeft.textContent = String(currentIdx + 1);
  numLeft.disabled = currentIdx === 0;
  numLeft.addEventListener('click', (e) => { e.stopPropagation(); _switchVariant(msgElement, variants, currentIdx - 1); });
  nav.appendChild(numLeft);

  const slash = document.createElement('span');
  slash.className = 'variant-slash';
  slash.textContent = '/';
  nav.appendChild(slash);

  const numRight = document.createElement('button');
  numRight.className = 'variant-num';
  numRight.textContent = String(variants.length);
  numRight.disabled = currentIdx === variants.length - 1;
  numRight.addEventListener('click', (e) => { e.stopPropagation(); _switchVariant(msgElement, variants, currentIdx + 1); });
  nav.appendChild(numRight);

  const nextBtn = document.createElement('button');
  nextBtn.className = 'variant-btn';
  nextBtn.textContent = '>';
  nextBtn.disabled = currentIdx === variants.length - 1;
  nextBtn.addEventListener('click', (e) => { e.stopPropagation(); _switchVariant(msgElement, variants, currentIdx + 1); });
  nav.appendChild(nextBtn);

  const roleEl = msgElement.querySelector('.role');
  if (roleEl) {
    roleEl.appendChild(nav);
  } else {
    msgElement.appendChild(nav);
  }
}

function _switchVariant(msgElement, variants, newIdx) {
  if (newIdx < 0 || newIdx >= variants.length) return;
  const v = variants[newIdx];
  const body = msgElement.querySelector('.body');
  if (body) body.innerHTML = v.html;
  msgElement.dataset.raw = v.raw;
  msgElement.dataset.variantIndex = String(newIdx);
  if (window.hljs) {
    msgElement.querySelectorAll('pre code').forEach(block => window.hljs.highlightElement(block));
  }
  _renderVariantNav(msgElement, variants, newIdx);

  const sid = sessionModule.getCurrentSessionId();
  if (sid) {
    fetch(`${chatState.API_BASE}/api/session/${sid}/update-last-meta`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ metadata: { variantIndex: newIdx } })
    }).catch(e => console.warn('update-last-meta (variantIndex) failed:', e));
  }
}

function _isTurnUserBubble(el) {
  return !!el && el.classList.contains('msg-user')
    && !el.classList.contains('msg-user-steer') && !el.classList.contains('msg-user-queued');
}

/** Delete AI message and its preceding user message. */
export async function deleteMessage(msgElement) {
  const box = document.getElementById('chat-history');
  const allMsgs = Array.from(box.querySelectorAll('.msg'));
  const clickedIndex = allMsgs.indexOf(msgElement);
  if (clickedIndex < 0) return;

  const sessionId = sessionModule.getCurrentSessionId();

  const clickedIsUser = msgElement.classList.contains('msg-user');

  let userIndex = -1;
  let aiIndex = -1;
  if (clickedIsUser) {
    userIndex = clickedIndex;
    for (let i = clickedIndex + 1; i < allMsgs.length; i++) {
      if (allMsgs[i].classList.contains('msg-ai') && !allMsgs[i].classList.contains('msg-continuation')) {
        aiIndex = i;
        break;
      }
      if (_isTurnUserBubble(allMsgs[i])) break;
    }
  } else {
    let mainAiIndex = clickedIndex;
    if (allMsgs[mainAiIndex].classList.contains('msg-continuation')) {
      for (let i = mainAiIndex - 1; i >= 0; i--) {
        if (allMsgs[i].classList.contains('msg-ai') && !allMsgs[i].classList.contains('msg-continuation')) {
          mainAiIndex = i;
          break;
        }
      }
    }
    aiIndex = mainAiIndex;
    for (let i = aiIndex - 1; i >= 0; i--) {
      if (_isTurnUserBubble(allMsgs[i])) {
        userIndex = i;
        break;
      }
    }
  }

  if (uiModule && uiModule.styledConfirm) {
    const both = userIndex >= 0 && aiIndex >= 0;
    const ok = await uiModule.styledConfirm(
      both ? (clickedIsUser ? 'Delete this message and its reply?' : 'Delete this reply and the message it answers?')
        : 'Delete this message?',
      { title: both ? 'Delete messages' : 'Delete message', confirmText: 'Delete', cancelText: 'Cancel', danger: true });
    if (!ok) return;
  }

  const msgIds = [];
  const domToRemove = [];

  if (userIndex >= 0) {
    domToRemove.push(allMsgs[userIndex]);
    const uid = allMsgs[userIndex].dataset.dbId;
    if (uid) msgIds.push(uid);
  }

  if (aiIndex >= 0) {
    domToRemove.push(allMsgs[aiIndex]);
    const aid = allMsgs[aiIndex].dataset.dbId;
    if (aid) msgIds.push(aid);

    const aiEl = allMsgs[aiIndex];
    if (userIndex >= 0) {
      let between = allMsgs[userIndex].nextElementSibling;
      while (between && between !== aiEl) {
        domToRemove.push(between);
        between = between.nextElementSibling;
      }
    }
    let sibling = aiEl.nextElementSibling;
    while (sibling) {
      if (_isTurnUserBubble(sibling) ||
          (sibling.classList.contains('msg-ai') && !sibling.classList.contains('msg-continuation'))) {
        break;
      }
      domToRemove.push(sibling);
      sibling = sibling.nextElementSibling;
    }
  }

  if (!msgIds.length || !sessionId) {
    _removeTurnDom(sessionId, domToRemove);
    if (uiModule) uiModule.showToast('Message deleted');
    return;
  }

  try {
    const out = await apiJson(`${chatState.API_BASE}/api/session/${sessionId}/delete-messages`, { body: { msg_ids: msgIds }, fallback: 'Server error' });
    const undo = out.undo || null;
    _removeTurnDom(sessionId, domToRemove);
    window.dispatchEvent(new CustomEvent('outis:chat-history-changed', { detail: { sid: sessionId } }));
    if (uiModule) _deletedMessagesToast(sessionId, undo, domToRemove.filter(el => el.classList.contains('msg')).length);
  } catch (err) {
    console.error('Delete failed:', err);
    if (uiModule) _showActionError(err, 'Delete failed.');
  }
}

function _removeTurnDom(sessionId, els) {
  const msgs = document.querySelectorAll('#chat-history > .msg');
  const wasLast = msgs.length && els.includes(msgs[msgs.length - 1]);
  els.forEach(el => el.remove());
  if (wasLast) turnStatus.forget(sessionId || sessionModule.getCurrentSessionId());
}

function _deletedMessagesToast(sessionId, undo, count) {
  const text = count > 1 ? `${count} messages deleted` : 'Message deleted';
  if (!undo) { uiModule.showToast(text); return; }
  uiModule.undoToastFor(text, async () => {
      // Restore reloads chat; streaming reply would be cut.
      if (hasActiveStream(sessionId)) {
        uiModule.showToast('Wait for the reply to finish, or stop it first.');
        return;
      }
      try {
        await apiJson(`${chatState.API_BASE}/api/session/${encodeURIComponent(sessionId)}/restore-messages`, { body: { undo }, fallback: 'Server error' });
        uiModule.showToast('Restored');
        if (sessionModule.getCurrentSessionId() === sessionId) await sessionModule.selectSession(sessionId);
        window.dispatchEvent(new CustomEvent('outis:chat-history-changed', { detail: { sid: sessionId } }));
      } catch (err) {
        uiModule.showError('Could not restore: ' + (err.message || err));
      }
    });
}

/** Inline-edit AI message; saves to DB on confirm. */
export async function editAIMessage(msgElement) {
  const body = msgElement.querySelector('.body');
  if (!body) return;

  const isEditing = body.contentEditable === 'true' || body.contentEditable === 'plaintext-only';
  if (isEditing) return;

  const originalRaw = msgElement.dataset.raw || body.textContent || '';

  const textarea = document.createElement('textarea');
  textarea.className = 'msg-edit-textarea';
  textarea.value = originalRaw;
  textarea.style.width = '100%';
  textarea.style.minHeight = Math.max(100, body.offsetHeight) + 'px';
  body.style.display = 'none';
  body.parentNode.insertBefore(textarea, body.nextSibling);
  textarea.focus();

  const bar = document.createElement('div');
  bar.className = 'msg-edit-bar';
  const saveBtn = document.createElement('button');
  saveBtn.className = 'msg-edit-save';
  saveBtn.textContent = 'Save';
  const cancelBtn = document.createElement('button');
  cancelBtn.className = 'msg-edit-cancel';
  cancelBtn.textContent = 'Cancel';
  bar.appendChild(saveBtn);
  bar.appendChild(cancelBtn);
  textarea.parentNode.insertBefore(bar, textarea.nextSibling);

  function cleanup() {
    textarea.remove();
    bar.remove();
    body.style.display = '';
  }

  cancelBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    cleanup();
  });

  saveBtn.addEventListener('click', async (e) => {
    e.stopPropagation();
    const newContent = textarea.value;
    if (newContent === originalRaw) { cleanup(); return; }

    const msgId = msgElement.dataset.dbId;
    if (!msgId) { if (uiModule) uiModule.showError('Cannot edit: message ID not found'); cleanup(); return; }

    const sessionId = sessionModule.getCurrentSessionId();
    if (!sessionId) { cleanup(); return; }

    try {
      await apiJson(`${chatState.API_BASE}/api/session/${sessionId}/edit-message`, { body: { msg_id: msgId, content: newContent }, fallback: 'Server error' });

      body.innerHTML = markdownModule.processWithThinking(markdownModule.squashOutsideCode(newContent));
      msgElement.dataset.raw = newContent;

      if (!msgElement.querySelector('.edited-indicator')) {
        const indicator = document.createElement('div');
        indicator.className = 'edited-indicator';
        indicator.textContent = '[Message edited]';
        body.parentNode.insertBefore(indicator, body.nextSibling);
      }

      cleanup();
      if (uiModule) uiModule.showToast('Message edited');
    } catch (err) {
      console.error('Edit failed:', err);
      if (uiModule) _showActionError(err, 'Edit failed.');
    }
  });
}

/** Rewrite last AI response via /api/rewrite (no tools, no agent loop). */
export async function rewriteWith(aiMsgElement, instruction) {
  const sessionId = sessionModule.getCurrentSessionId();
  if (!sessionId) return;

  const oldRaw = aiMsgElement.dataset.raw || aiMsgElement.querySelector('.body')?.textContent || '';
  const oldHtml = aiMsgElement.querySelector('.body')?.innerHTML || '';

  if (!oldRaw.trim()) {
    if (uiModule) uiModule.showError('No text to rewrite');
    return;
  }

  let variants = [];
  try { variants = JSON.parse(aiMsgElement.dataset.variants || '[]'); } catch(_) {}
  if (variants.length === 0) {
    variants.push({ raw: oldRaw, html: oldHtml, label: 'original' });
  }

  let varLabel = 'rewrite';
  if (instruction.includes('shorter')) varLabel = 'shorter';
  else if (instruction.includes('simpler')) varLabel = 'simpler';

  const bodyEl = aiMsgElement.querySelector('.body');
  let _rwSpin = null;
  if (bodyEl) {
    bodyEl.innerHTML = '';
    _rwSpin = spinnerModule.createWhirlpool(18);
    _rwSpin.element.style.margin = '4px 0';
    bodyEl.appendChild(_rwSpin.element);
  }
  const _killRwSpin = () => { if (_rwSpin) { try { _rwSpin.destroy(); } catch (_) {} _rwSpin = null; } };

  try {
    const res = await fetch(`${chatState.API_BASE}/api/rewrite`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        session_id: sessionId,
        original_text: oldRaw,
        instruction: instruction,
      }),
    });

    await throwIfNotOk(res);

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let newText = '';

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';

      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        const payload = line.slice(6).trim();
        if (payload === '[DONE]') continue;
        try {
          const data = JSON.parse(payload);
          // Surface streamed `event: error` instead of hanging.
          if (data.error) {
            throw new Error(data.error || ('HTTP ' + (data.status || 500)));
          }
          if (data.thinking) continue;
          if (data.delta) {
            newText += data.delta;
            _killRwSpin();
            if (bodyEl) {
              bodyEl.innerHTML = markdownModule.processWithThinking(
                markdownModule.squashOutsideCode(newText)
              );
            }
          }
        } catch (e) {
          if (e instanceof Error && e.message) throw e;
        }
      }
    }

    const _stripThink = (t) => {
      t = markdownModule.maskCodeThinkTags(markdownModule.normalizeThinkingMarkup(t || ''));
      t = t.replace(/<(?:think(?:ing)?|thought)(?:\s+[^>]*)?>[\s\S]*?<\/(?:think(?:ing)?|thought)>/gi, '');
      if (/<\/(?:think(?:ing)?|thought)>/i.test(t)) t = t.replace(/^[\s\S]*?<\/(?:think(?:ing)?|thought)>/i, '');
      t = t.replace(/<\/?(?:think(?:ing)?|thought)(?:\s+[^>]*)?>/gi, '');
      return markdownModule.unmaskCodeThinkTags(t).trim();
    };
    newText = _stripThink(newText);

    if (!newText.trim()) {
      throw new Error('model returned no rewritten text');
    }

    if (newText) {
      aiMsgElement.dataset.raw = newText;
      if (bodyEl) {
        bodyEl.innerHTML = markdownModule.processWithThinking(
          markdownModule.squashOutsideCode(newText)
        );
      }

      variants.push({ raw: newText, html: bodyEl ? bodyEl.innerHTML : '', label: varLabel });
      aiMsgElement.dataset.variants = JSON.stringify(variants);
      aiMsgElement.dataset.variantIndex = String(variants.length - 1);

      try {
        await fetch(`${chatState.API_BASE}/api/session/${sessionId}/update-last-meta`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ metadata: { variants: variants, variantIndex: variants.length - 1 } }),
        });
      } catch (_) {}

      _renderVariantNav(aiMsgElement, variants, variants.length - 1);
    }

    if (uiModule) uiModule.scrollHistory();

  } catch (err) {
    console.error('Rewrite failed:', err);
    _killRwSpin();
    if (bodyEl) bodyEl.innerHTML = oldHtml;
    if (uiModule) uiModule.showError('Rewrite failed: ' + err.message);
  }
}

/** Continue AI response where it stopped. */
export async function continueFrom(aiMsgElement) {
  const sessionId = sessionModule.getCurrentSessionId();
  if (!sessionId) return;

  const messageInput = uiModule.el('message');
  if (messageInput) {
    messageInput.value = 'Continue from where you left off.';
    const submitBtn = document.querySelector('.send-btn');
    if (submitBtn) submitBtn.click();
  }
}

const _attachDocCache = new Map();
function _attachLang(name) {
  const m = (name || '').toLowerCase().match(/\.([a-z0-9]+)$/);
  const ext = m ? m[1] : '';
  const map = { md:'markdown', markdown:'markdown', js:'javascript', ts:'typescript',
    jsx:'javascript', tsx:'typescript', py:'python', rb:'ruby', go:'go', rs:'rust',
    java:'java', c:'c', cpp:'cpp', h:'c', hpp:'cpp', cs:'csharp', php:'php', html:'html',
    htm:'html', css:'css', scss:'scss', json:'json', yaml:'yaml', yml:'yaml', sh:'bash',
    bash:'bash', sql:'sql', csv:'csv', xml:'xml' };
  return map[ext] || '';
}
export async function openAttachment(att, isImage) {
  if (!att || !att.id) return;
  const id = att.id, name = att.name || '', mime = att.mime || '';
  const url = `${chatState.API_BASE}/api/upload/${id}`;

  if (isImage) {
    try {
      const gx = await loadPanel('editor');
      if (gx.openEditor) { gx.openEditor(url, id, null, name); return; }
    } catch (e) { console.warn('gallery open failed', e); }
    window.open(url, '_blank');
    return;
  }

  const isPdf = mime === 'application/pdf' || /\.pdf$/i.test(name);
  const TEXT_EXT = /\.(txt|md|markdown|js|ts|jsx|tsx|py|rb|go|rs|java|c|cpp|h|hpp|cs|php|html?|css|scss|sass|less|json|ya?ml|toml|ini|conf|env|sh|bash|sql|csv|tsv|xml|log|vue|svelte)$/i;
  const isTextDoc = TEXT_EXT.test(name) || /^text\//.test(mime);
  if (!isPdf && !isTextDoc) { window.open(url, '_blank'); return; }

  const cached = _attachDocCache.get(id);
  if (cached) {
    try {
      documentModule.openPanel && documentModule.openPanel();
      await documentModule.loadDocument(cached);
      return;
    } catch (_) { _attachDocCache.delete(id); }
  }

  let sid = '';
  try { sid = sessionModule.getCurrentSessionId() || ''; } catch (_) {}
  if (!sid) {
    try {
      const _fd = new FormData();
      _fd.append('name', name || 'Attachment');
      _fd.append('skip_validation', 'true');
      const d = await apiJson(`${chatState.API_BASE}/api/session`, { form: _fd });
      if (d && d.id) { sid = d.id; if (sessionModule.loadSessions) await sessionModule.loadSessions(); }
    } catch (_) {}
  }

  try {
    let doc;
    if (isPdf) {
      const blob = await (await fetch(url)).blob();
      const fd = new FormData();
      fd.append('file', blob, name || 'document.pdf');
      if (sid) fd.append('session_id', sid);
      doc = await apiJson(`${chatState.API_BASE}/api/documents/import-pdf`, { form: fd, fallback: 'PDF import failed' });
    } else {
      const text = await (await fetch(url)).text();
      doc = await apiJson(`${chatState.API_BASE}/api/document`, {
        // Attachment text is import; upload_id lets outside-source files import untrusted.
        body: { session_id: sid || null, title: name.replace(/\.[^.]+$/, '') || 'Document', content: text, language: _attachLang(name), imported: true, upload_id: id },
        fallback: 'Document not created',
      });
    }
    if (doc && doc.id) {
      _attachDocCache.set(id, doc.id);
      documentModule.openPanel && documentModule.openPanel();
      if (documentModule.injectFreshDoc) documentModule.injectFreshDoc(doc);
      else await documentModule.loadDocument(doc.id);
    }
  } catch (e) {
    console.error('open attachment as document failed', e);
    import('../ui/widgets/ui.js?v=20261027b9').then(m => m.showError && m.showError('Could not open attachment')).catch(() => {});
    window.open(url, '_blank');
  }
}
