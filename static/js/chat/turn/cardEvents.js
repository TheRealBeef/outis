import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import chatRenderer from '../renderer.js?v=20261027b9';
import { updateDraftCard } from '../../agent/draftCard.js?v=20261027b9';
import { updatePlanCard } from '../../plans/card.js';
import { _renderSteerTaken } from '../queue.js';

export function onSteerTaken(ctx, json, _isBg) {
  if (_isBg) return;
  const _steerAnchor = ctx.roundHolder && ctx.roundHolder.isConnected && !String(ctx._roundFullText() || '').trim()
    ? ctx.roundHolder : null;
  _renderSteerTaken(json, _steerAnchor);
}

export function onLookoutReview(ctx, json, _isBg) {
  if (!_isBg) window.lookout?.followTurn?.();
}

export function onLookoutNote(ctx, json, _isBg) {
  if (_isBg) return;
  const _items = (Array.isArray(json.data) ? json.data : []).map(n => ({ ...n, live: true }));
  const _node = chatRenderer.buildInjectedContextNode(_items);
  const _bubble = ctx.holder && ctx.holder.closest ? ctx.holder.closest('.msg') : null;
  if (_node) {
    _node.classList.add('injected-context-live');
    if (_bubble && _bubble.parentNode) _bubble.before(_node);
    else document.getElementById('chat-history')?.appendChild(_node);
  }
  if (_items.length) {
    window.lookout?.nudge?.();
    window.lookout?.refresh?.();
    const _words = String(_items[0].text || '').split(/\s+/).slice(0, 8).join(' ');
    uiModule.showToast(`Lookout told the agent: ${_words}${_words.length < String(_items[0].text || '').trim().length ? '...' : ''}`);
  }
}

export function onDraftCard(ctx, json, _isBg) {
  if (_isBg) return;
  if (json.data && typeof json.data === 'object') ctx._streamDraftCards.push(json.data);
}

export function onPersonaEvent(ctx, json, _isBg) {
  if (_isBg) return;
  try { window.personaChooser?.onPersonaEvent?.(json.data || {}); } catch (_) {}
}

export function onChatType(ctx, json, _isBg) {
  if (!_isBg) window.chatType?.onEvent?.(json.data || {});
}

export function onPlanCard(ctx, json, _isBg) {
  if (_isBg) return;
  if (json.data && typeof json.data === 'object') { ctx._streamPlanCards.push(json.data); }
}

export function onPlanChange(ctx, json, _isBg) {
  if (_isBg) return;
  if (json.data && typeof json.data === 'object') ctx._streamPlanChanges.push(json.data);
}

export function onDraftResolved(ctx, json, _isBg) {
  if (_isBg) return;
  updateDraftCard(json.data || {});
}

export function onAskUser(ctx, json, _isBg) {
  if (_isBg) return;
  ctx._cancelThinkingTimer();
  ctx._removeThinkingSpinner();
  if (json.data && json.data.kind === 'tool_approval') {
    const _draft = ctx.roundHolder || ctx.holder;
    if (_draft) _draft.dataset.approvalDraft = '1';
    if (_draft && ctx._savedAssistantMessageId) _draft.dataset.dbId = ctx._savedAssistantMessageId;
  }
  chatRenderer.renderAskUserCard(json.data || {});
}

export function onPlanUpdate(ctx, json, _isBg) {
  if (json.data && json.data.plan_card) updatePlanCard(json.data.plan_card);
}

export function onImageModelNeeded(ctx, json, _isBg) {
  // The chat's model cannot see images: card below the reply (src/models/image_guard.py).
  if (_isBg) return;
  const data = json.data && typeof json.data === 'object' ? json.data : null;
  if (data) import('../../models/imageGuard.js').then((m) => { m.renderImageGuardCard(data); uiModule.scrollHistory?.(); })
    .catch(e => console.warn('[image guard] card', e));
}

export function onImageModelSwitch(ctx, json, _isBg) {
  if (_isBg) return;
  const text = String((json.data && json.data.text) || '').trim();
  if (!text) return;
  const note = document.createElement('div');
  note.className = 'stopped-indicator image-guard-switch';
  note.textContent = text;
  const bubble = ctx.holder && ctx.holder.closest ? ctx.holder.closest('.msg') : null;
  if (bubble && bubble.parentNode) bubble.before(note);
  else document.getElementById('chat-history')?.appendChild(note);
}
