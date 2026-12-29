// Image card (src/models/image_guard.py): the chat's model cannot see images. Switch this chat to an image-capable
// model / apply a vision server preset, use it always, or go on without the images. Attachments case: the paused
// message is sent again.
import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import { chatState } from '../chat/chatState.js';
import { sendKeepingDraft } from '../chat/turn/support.js';
import { giveBackPaused } from '../chat/turn/unsent.js';

const CARD_CLASS = 'image-guard-card';


function _resend(data, { skip = false, model = '' } = {}) {
  if (data.where === 'attachments') {
    chatState._hideUserBubble = true;
    chatState._pendingRegenAttachments = Array.isArray(data.attachments) ? data.attachments.slice() : [];
    if (skip) chatState._imageGuardChoice = 'skip';
    return sendKeepingDraft(String(data.message || ''));
  }
  const text = skip ? 'Continue without the images.'
    : `Continue: this chat now uses ${model || 'a model that can see images'}; look at the images again.`;
  return sendKeepingDraft(text);
}

function _pickModel(choice) {
  window.__outisLastPickedRoute = {
    model: choice.model, endpoint_id: choice.endpoint_id, endpoint_url: '',
    session_id: sessionModule.getCurrentSessionId?.() || null, picked_at: Date.now(),
  };
}

function _busy(card, on) {
  card.querySelectorAll('button').forEach(b => { b.disabled = !!on; });
}

async function _choose(card, data, choice, { always = false } = {}) {
  _busy(card, true);
  try {
    if (always) {
      await apiJson('/api/auth/settings', { body: { image_model_fallback: choice.value }, fallback: 'Could not save the image fallback' });
      uiModule.showToast?.(`Messages with images now use ${choice.label} when this chat's model cannot see them`);
    } else if (choice.kind === 'preset') {
      uiModule.showToast?.(`Applying ${choice.label}; the model host restarts`);
      await apiJson(`/api/model-hosts/${encodeURIComponent(choice.host_id)}/presets/${encodeURIComponent(choice.preset_id)}/apply`,
        { method: 'POST', fallback: 'Could not apply the preset' });
    } else {
      _pickModel(choice);
    }
    card.remove();
    await _resend(data, { model: choice.kind === 'model' ? choice.model : '' });
  } catch (err) {
    _busy(card, false);
    uiModule.showError?.(err?.message || 'Could not switch the model');
  }
}

async function _dismiss(card, data) {
  card.remove();
  if (data.where === 'attachments') giveBackPaused(data.session_id);
  try {
    await apiJson(`/api/image-guard/${encodeURIComponent(data.session_id)}/dismiss`, { method: 'POST' });
  } catch (_) { /* record ends with the next send */ }
}

export function renderImageGuardCard(data, root = null) {
  const box = root || document.getElementById('chat-history');
  if (!box || !data || !data.id) return null;
  box.querySelectorAll(`.${CARD_CLASS}`).forEach(n => n.remove());
  const card = el('div', { class: `ask-user-card ${CARD_CLASS}`, role: 'group', 'data-card-id': data.id });
  card.append(el('div', 'ask-user-question', data.title || 'This needs a model that can see images'));
  if (data.detail) card.append(el('div', 'ask-user-option-desc', data.detail));
  const list = el('div', 'ask-user-options');
  for (const choice of Array.isArray(data.choices) ? data.choices : []) {
    const label = choice.kind === 'preset' ? `Apply ${choice.label}` : `Switch this chat to ${choice.label}`;
    const row = btn('', 'ask-user-option', () => _choose(card, data, choice));
    row.append(el('span', 'ask-user-option-label', label));
    const desc = choice.kind === 'preset'
      ? (choice.detail ? `${choice.detail}. Restarts the model host for everyone.` : 'Restarts the model host for everyone.')
      : (choice.fallback ? 'Your image fallback' : '');
    if (desc) row.append(el('span', 'ask-user-option-desc', desc));
    list.append(row);
    if (data.can_always && !choice.fallback) {
      list.append(btn(`Always use ${choice.label} for images`, 'ask-user-option', () => _choose(card, data, choice, { always: true }),
        { title: 'This turn and later ones run there; the chat keeps its own model' }));
    }
  }
  if (!list.children.length) {
    list.append(el('div', 'ask-user-option-desc', 'No image-capable model is set up. Add one in the Models window, or go on without the images.'));
  }
  const skip = btn('', 'ask-user-option', async () => {
    _busy(card, true);
    card.remove();
    await _resend(data, { skip: true });
  });
  skip.append(el('span', 'ask-user-option-label', data.skip_label || 'Continue without the images'));
  list.append(skip);
  list.append(btn('Not now', 'ask-user-option', () => _dismiss(card, data)));
  card.append(list);
  box.append(card);
  try { card.scrollIntoView({ block: 'nearest' }); } catch (_) {}
  return card;
}

/**
 * A mid-turn card stored on its tool event, drawn again after a reload while the chat still waits on it
 * (no later message; not closed). `after`: the history node the card follows.
 */
export async function restoreImageGuardCard(data, box, after = null) {
  if (!data?.session_id || !box) return null;
  let state = null;
  try { state = await apiJson(`/api/image-guard/${encodeURIComponent(data.session_id)}`); } catch (_) { return null; }
  if (!state?.waiting || !box.isConnected) return null;
  const later = after && [...box.querySelectorAll('.msg-user')]
    .some(n => after.compareDocumentPosition(n) & Node.DOCUMENT_POSITION_FOLLOWING);
  if (later) return null;
  const card = renderImageGuardCard(data, box);
  if (card && after && after.isConnected && after.parentNode === box) after.after(card);
  return card;
}
