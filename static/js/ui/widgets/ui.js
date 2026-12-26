/** UI utilities: toasts, dialogs, scrolling. */

import '../theme/index.js?v=20261027b9';
import * as Modals from '../window/modalManager.js';
import spinnerModule from './spinner.js';
import { registerMenuDismiss, registerEscapeLayer, dismissTopEscapeLayer, dismissOrRemove } from '../window/escMenuStack.js';
import { raise as raiseWindow, topPortalZ, isWindowShown, isEscapeTarget, frameFor, lastRaised } from '../window/toolWindowZOrder.js';
import toastCenter, { UNDO_TOAST_MS } from './toastCenter.js';
import { CLOSE_ICON } from './closeIcon.js';
import { icon as svgIcon } from './icons.js';
import { esc } from './escape.js';
import { copyText } from './clipboard.js';
import { debounce } from './timing.js';
import { clamp } from './placement.js';

let toastEl = null;
let autoScrollEnabled = true;
let hoveredToggleCard = null;
let hoveredToggleWindow = null;
let hoveredDockChip = null;
let _lastPointerClientX = null;
let _lastPointerClientY = null;
let _lastPointerMoveAt = 0;

let _scrollRafId = null;
let _scrollBox = null;

function _isTextEditingTarget(target) {
  const el = target && target.nodeType === 1 ? target : target?.parentElement;
  return !!(el && el.closest('input, textarea, select, [contenteditable="true"], [contenteditable=""]'));
}

function _targetEl(target) {
  return target && target.nodeType === 1 ? target : target?.parentElement || null;
}


/** Hide toast; `reason` goes to history. */
function _takeDownToast(reason) {
  if (!toastEl) return;
  toastEl.classList.add('exiting');
  toastEl.classList.remove('show');
  // Reset pointer-events: hidden toast never eats clicks.
  toastEl.style.pointerEvents = '';
  toastCenter.finish(reason);
  _toastDone();
}

// ── Toast queue: a new toast never replaces the visible one; it waits until that one times out or is dismissed;
// with others waiting it gets at most TOAST_QUEUED_MS (toastCenter.js). Exceptions: progress toasts (spinner) give
// way at once, and the same text again refreshes in place. Identical queued toasts collapse; the queue is capped
// (overflow goes to toast history unshown).
export const TOAST_QUEUE_MAX = 5;
const TOAST_GAP_MS = 220;
let _toastNow = null;
let _toastNextTimer = null;
const _toastQueue = [];

function _toastKey(msg, kind) { return `${kind}\u0000${String(msg ?? '')}`; }

function _toastItem(msg, opts, render, kind) {
  const o = (opts && typeof opts === 'object') ? opts : {};
  const actions = [];
  if (o.action && typeof o.onAction === 'function') actions.push({ label: o.action, fn: o.onAction, replay: o.replay });
  for (const a of (Array.isArray(o.extraActions) ? o.extraActions : [])) {
    if (a && a.label && typeof a.onAction === 'function') actions.push({ label: a.label, fn: a.onAction, replay: a.replay });
  }
  return {
    key: _toastKey(msg, kind), render, actions,
    progress: o.leadingIcon === 'spinner' || !!o.aiReplyProgress || o.toastClass === 'toast-sending' || !!o.yields,
    info: { msg: String(msg ?? ''), kind, duration: o.duration, source: o.source || '', actionTtl: o.actionTtl,
      history: o.history !== false, actions },
  };
}

let _toastPresent = null;

function _toastShow(item) {
  let actionTtl = item.info.actionTtl;
  if (item.queuedAt && Number.isFinite(actionTtl) && actionTtl > 0 && item.actions.length) {
    actionTtl -= Date.now() - item.queuedAt;
    if (actionTtl <= 0) { toastCenter.dropped?.(item.entryId); _toastNext(); return; }
  }
  _toastNow = { key: item.key, progress: item.progress };
  _toastPresent = item.queuedAt ? { entryId: item.entryId, actionTtl, queued: _toastQueue.length > 0 } : null;
  try { item.render(); } finally { _toastPresent = null; }
}

function _presentInfo(info) {
  if (!_toastPresent) return info;
  const out = { ...info, entryId: _toastPresent.entryId, queued: _toastPresent.queued };
  if (Number.isFinite(_toastPresent.actionTtl)) out.actionTtl = _toastPresent.actionTtl;
  return out;
}

function _toastEnqueue(item) {
  if (!toastEl) toastEl = document.getElementById('toast');
  if (!toastEl) return;
  const idle = !_toastNow && !_toastNextTimer && !_toastQueue.length;
  if (idle || (_toastNow && (_toastNow.progress || _toastNow.key === item.key))) {
    _toastShow(item);
    if (_toastQueue.length) toastCenter.hurry?.();
    return;
  }
  item.queuedAt = Date.now();
  item.entryId = toastCenter.record?.(item.info) || null;
  const same = _toastQueue.findIndex(q => q.key === item.key);
  if (same >= 0) { _toastQueue[same] = item; return; }
  _toastQueue.push(item);
  while (_toastQueue.length > TOAST_QUEUE_MAX) {
    const passive = _toastQueue.findIndex(q => !q.actions.length);
    const [gone] = _toastQueue.splice(passive >= 0 ? passive : 0, 1);
    toastCenter.dropped?.(gone.entryId);
  }
  if (!_toastNow && !_toastNextTimer) _toastNext();
  else if (_toastNow) toastCenter.hurry?.();
}

function _toastNext() {
  clearTimeout(_toastNextTimer);
  _toastNextTimer = null;
  if (!_toastQueue.length) return;
  _toastNextTimer = setTimeout(() => {
    _toastNextTimer = null;
    if (!_toastNow && _toastQueue.length) _toastShow(_toastQueue.shift());
  }, TOAST_GAP_MS);
}

function _toastDone() {
  _toastNow = null;
  _toastNext();
}

/** Toasts waiting behind the visible one (tests). */
export function toastQueueSize() { return _toastQueue.length; }

const SPACE_CARD_SELECTOR = [
  '#email-lib-modal .doclib-card',
  '#doclib-modal .doclib-card',
  '#doclib-modal .doclib-chat-row',
  '#memory-modal .doclib-card',
  '#automations-modal .automation-card',
  '#automations-modal .automation-log-row',
  '#research-overlay [data-job-id]',
  '.email-reader-tab-modal .doclib-card',
].join(', ');

const SPACE_BLOCKED_SELECTOR = [
  'button',
  'a',
  'input',
  'textarea',
  'select',
  '[contenteditable="true"]',
  '[contenteditable=""]',
  '.recipient-chip',
  '.doclib-card-dropdown',
  '.email-card-dropdown',
  '.automation-log-row-actions',
  '.modal-header',
].join(', ');

function _visibleModalForSpace(win) {
  const modal = win?.closest?.('.modal[id]');
  return isWindowShown(modal) ? modal : null;
}

function _isSpaceVisible(el) {
  if (!el || !document.contains(el)) return false;
  if (el.closest?.('.modal.hidden, .modal.modal-minimized, [hidden]')) return false;
  return true;
}

function _spaceWindowId(win) {
  if (!win || !document.contains(win)) return null;
  const modal = _visibleModalForSpace(win);
  if (modal && Modals.isRegistered(modal.id)) return modal.id;
  return null;
}

function _windowAtPointer() {
  if (_lastPointerClientX == null || _lastPointerClientY == null) return null;
  const x = _lastPointerClientX;
  const y = _lastPointerClientY;
  const candidates = [
    ...document.querySelectorAll('.modal:not(.hidden):not(.modal-minimized) .modal-content'),
    ...document.querySelectorAll('.doc-editor-pane'),
  ].filter(el => {
    if (!document.contains(el)) return false;
    const r = el.getBoundingClientRect();
    return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
  });
  if (!candidates.length) return null;
  return candidates.reduce((top, el) => {
    const mz = parseInt(getComputedStyle(el.closest('.modal') || el).zIndex, 10) || 0;
    const tz = parseInt(getComputedStyle(top.closest('.modal') || top).zIndex, 10) || 0;
    return mz >= tz ? el : top;
  });
}

function _containsPointer(el) {
  if (!el || _lastPointerClientX == null || _lastPointerClientY == null) return false;
  const r = el.getBoundingClientRect();
  return _lastPointerClientX >= r.left && _lastPointerClientX <= r.right
    && _lastPointerClientY >= r.top && _lastPointerClientY <= r.bottom;
}

function _closeHoveredWindow() {
  let win = _windowAtPointer();
  if (!win) {
    try {
      const underPointer = document.elementFromPoint(_lastPointerClientX, _lastPointerClientY);
      win = underPointer?.closest?.('.modal:not(.hidden):not(.modal-minimized) .modal-content, .doc-editor-pane') || null;
    } catch {}
  }
  if (!win) win = hoveredToggleWindow;
  if (!win || !document.contains(win)) return false;
  const raised = lastRaised();
  if (raised && raised.at > _lastPointerMoveAt && raised.el !== win && !raised.el.contains?.(win)
      && raised.el.matches?.('.modal') && isWindowShown(raised.el)) return false;
  const modalForWin = win.closest?.('.modal[id]');
  if (modalForWin?.id === 'email-lib-modal') {
    const closeBtn = document.getElementById('email-lib-close') || modalForWin.querySelector('.close-btn');
    if (closeBtn) {
      try { closeBtn.click(); return true; } catch {}
    }
    try { modalForWin.remove(); return true; } catch {}
  }
  const id = _spaceWindowId(win);
  if (id && Modals.isRegistered(id)) {
    Modals.close(id);
    return true;
  }
  const modal = _visibleModalForSpace(win);
  if (!modal) return false;
  const closeBtn = modal.querySelector('.close-btn, .modal-close, .modal-close-btn, [data-action="close"]');
  if (closeBtn) {
    try { closeBtn.click(); return true; } catch {}
  }
  try { modal.classList.add('hidden'); return true; } catch {}
  return false;
}

function _spaceIsBlocked(e, surface) {
  const target = _targetEl(e.target);
  if (!target) return false;
  if (_isTextEditingTarget(target)) return !surface || surface.contains(target);
  const blocked = target.closest?.(SPACE_BLOCKED_SELECTOR);
  return !!(blocked && (!surface || surface.contains(blocked)));
}

function _activateSpaceCard(card) {
  if (!card || !document.contains(card)) return false;
  if (card.matches('#automations-modal .automation-card')) {
    const titleRow = card.querySelector('.memory-item-title')?.closest('div');
    if (titleRow) {
      titleRow.click();
      return true;
    }
  }
  card.dataset.spaceToggle = '1';
  card.click();
  setTimeout(() => {
    try { delete card.dataset.spaceToggle; } catch {}
  }, 0);
  return true;
}

function _initHoverCardSpaceToggle() {
  if (document._outisHoverCardSpaceToggle) return;
  document._outisHoverCardSpaceToggle = true;
  document.addEventListener('pointerover', (e) => {
    _lastPointerClientX = e.clientX;
    _lastPointerClientY = e.clientY;
    const chip = e.target?.closest?.('.minimized-dock-chip[data-modal-id]');
    if (chip) hoveredDockChip = chip;
    const card = e.target?.closest?.(SPACE_CARD_SELECTOR);
    if (card) hoveredToggleCard = card;
    const win = e.target?.closest?.('.modal:not(.hidden):not(.modal-minimized) .modal-content, .doc-editor-pane');
    if (win) hoveredToggleWindow = win;
  }, true);
  document.addEventListener('pointermove', (e) => {
    if (e.clientX !== _lastPointerClientX || e.clientY !== _lastPointerClientY) _lastPointerMoveAt = performance.now();
    _lastPointerClientX = e.clientX;
    _lastPointerClientY = e.clientY;
  }, true);
  document.addEventListener('pointerout', (e) => {
    const next = e.relatedTarget;
    if (hoveredDockChip && (!next || !hoveredDockChip.contains(next))) hoveredDockChip = null;
    if (hoveredToggleCard && (!next || !hoveredToggleCard.contains(next))) hoveredToggleCard = null;
    if (hoveredToggleWindow && (!next || !hoveredToggleWindow.contains(next))) hoveredToggleWindow = null;
  }, true);
  document.addEventListener('keydown', (e) => {
    if (e.code !== 'Space' || e.repeat) return;
    if (hoveredToggleCard && _isSpaceVisible(hoveredToggleCard)) {
      if (_spaceIsBlocked(e, hoveredToggleCard)) return;
      e.preventDefault();
      _activateSpaceCard(hoveredToggleCard);
      return;
    }
    if (hoveredDockChip && document.contains(hoveredDockChip)) {
      if (_spaceIsBlocked(e, hoveredDockChip)) return;
      const id = hoveredDockChip.dataset.modalId;
      if (id && Modals.isRegistered(id)) {
        e.preventDefault();
        Modals.restore(id);
      }
      return;
    }
  }, true);
}

_initHoverCardSpaceToggle();

export async function copyToClipboard(text) {
  try {
    await copyText(text);
    showToast('Copied');
    return true;
  } catch (_) {
    showToast('Copy failed');
    return false;
  }
}

function _wireToastSwipe(el) {
  if (!el || el._swipeWired) return;
  el._swipeWired = true;
  const DISMISS_PX = 70;
  let startX = 0, currentX = 0, swiping = false;
  el.addEventListener('touchstart', (e) => {
    if (!el.classList.contains('show')) return;
    const t = e.touches[0];
    if (!t) return;
    startX = t.clientX;
    currentX = t.clientX;
    swiping = true;
    el.style.transition = 'none';
  }, { passive: true });
  el.addEventListener('touchmove', (e) => {
    if (!swiping) return;
    const t = e.touches[0];
    if (!t) return;
    currentX = t.clientX;
    const dx = currentX - startX;
    el.style.transform = `translateX(${dx}px)`;
    el.style.opacity = String(Math.max(0.2, 1 - Math.abs(dx) / 200));
  }, { passive: true });
  const endSwipe = () => {
    if (!swiping) return;
    swiping = false;
    const dx = currentX - startX;
    el.style.transition = '';
    if (Math.abs(dx) > DISMISS_PX) {
      el.style.transform = `translateX(${dx > 0 ? '120%' : '-120%'})`;
      el.style.opacity = '0';
      toastCenter.finish('swipe');
      _toastDone();
      setTimeout(() => {
        el.classList.remove('show');
        el.classList.add('exiting');
        el.style.pointerEvents = '';
        el.style.transform = '';
        el.style.opacity = '';
      }, 180);
    } else {
      el.style.transform = '';
      el.style.opacity = '';
    }
  };
  el.addEventListener('touchend', endSwipe);
  el.addEventListener('touchcancel', endSwipe);
}

const TOAST_UNDO_ICON = svgIcon('undo-2', { size: 12, attrs: 'style="vertical-align:middle;"' });
export function showToast(msg, durationOrOpts) {
  const o = (typeof durationOrOpts === 'object' && durationOrOpts) ? durationOrOpts : null;
  const kind = o && (['warning', 'error'].includes(o.kind) ? o.kind : (o.toastClass === 'error' ? 'error' : 'info')) || 'info';
  _toastEnqueue(_toastItem(msg, o, () => _renderToast(msg, durationOrOpts), kind));
}

function _renderToast(msg, durationOrOpts) {
  if (!toastEl) {
    toastEl = document.getElementById('toast');
  }
  if (!toastEl) return;
  _wireToastSwipe(toastEl);
  toastEl.textContent = '';
  toastEl.classList.remove('error', 'warning');
  toastEl.classList.remove('toast-ai-reply-progress', 'toast-ai-reply-result', 'toast-sending', 'toast-message-sent', 'toast-lookout');

  let duration = 1200, actionLabel = null, onAction = null, actionHint = null, actionIcon = null, leadingIcon = null, toastClass = null, aiReplyProgress = false, aiReplyResult = false;
  let kind = 'info', source = '', actionTtl, history = true;
  if (typeof durationOrOpts === 'object' && durationOrOpts) {
    kind = ['warning', 'error'].includes(durationOrOpts.kind) ? durationOrOpts.kind
      : (durationOrOpts.toastClass === 'error' ? 'error' : 'info');
    source = durationOrOpts.source || '';
    actionTtl = durationOrOpts.actionTtl;
    history = durationOrOpts.history !== false;
    duration = durationOrOpts.duration || 5000;
    actionLabel = durationOrOpts.action;
    onAction = durationOrOpts.onAction;
    actionHint = durationOrOpts.actionHint || null;
    actionIcon = durationOrOpts.actionIcon || (actionLabel === 'Undo' ? TOAST_UNDO_ICON : null);
    leadingIcon = durationOrOpts.leadingIcon || null;
    toastClass = durationOrOpts.toastClass || null;
    aiReplyProgress = !!durationOrOpts.aiReplyProgress;
    aiReplyResult = !!durationOrOpts.aiReplyResult;
  } else if (typeof durationOrOpts === 'number') {
    duration = durationOrOpts;
  }
  if (aiReplyProgress) toastEl.classList.add('toast-ai-reply-progress');
  if (aiReplyResult) toastEl.classList.add('toast-ai-reply-result');
  if (toastClass) toastEl.classList.add(toastClass);
  if (kind === 'warning' || kind === 'error') toastEl.classList.add(kind);

  if (typeof durationOrOpts === 'object' && durationOrOpts?.speaker === 'lookout') {
    toastEl.classList.add('toast-lookout');
    const who = document.createElement('span');
    who.className = 'toast-speaker lookout-title';
    who.textContent = 'Lookout';
    toastEl.appendChild(who);
  }
  const textSpan = document.createElement('span');
  textSpan.className = 'toast-message';
  if (leadingIcon === 'check') {
    const icon = document.createElement('span');
    icon.className = 'toast-checkmark';
    icon.innerHTML = svgIcon('check', { size: 13 });
    toastEl.appendChild(icon);
  } else if (leadingIcon === 'spinner') {
    const wp = spinnerModule.createWhirlpool(14);
    const icon = wp.element;
    icon.classList.add('toast-whirlpool');
    icon.style.cssText = 'width:14px;height:14px;margin:0 8px 0 0;display:inline-flex;align-items:center;justify-content:center;flex:0 0 auto;';
    toastEl.appendChild(icon);
  }
  textSpan.textContent = msg;
  toastEl.appendChild(textSpan);

  const actionGroup = document.createElement('span');
  actionGroup.className = 'toast-actions';
  const spent = !!(_toastPresent?.entryId && toastCenter.spent?.(_toastPresent.entryId));
  const markSpent = (btn) => { if (spent) { btn.disabled = true; btn.title = 'Already done'; } };

  if (actionLabel && onAction) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'toast-action-btn';
    if (actionIcon) {
      const icon = document.createElement('span');
      icon.className = 'toast-action-icon';
      icon.innerHTML = actionIcon;
      btn.appendChild(icon);
      const label = document.createElement('span');
      label.textContent = actionLabel;
      btn.appendChild(label);
    } else {
      const label = document.createElement('span');
      label.textContent = actionLabel;
      btn.appendChild(label);
    }
    if (actionHint && window.innerWidth > 768) {
      const hint = document.createElement('kbd');
      hint.className = 'toast-action-hint';
      hint.textContent = actionHint;
      btn.appendChild(hint);
    }
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      e.preventDefault();
      toastCenter.interacted();
      _takeDownToast('action');
      onAction();
    });
    markSpent(btn);
    actionGroup.appendChild(btn);
    toastEl.style.pointerEvents = 'auto';
  } else {
    toastEl.style.pointerEvents = '';
  }
  const historyActions = (actionLabel && onAction) ? [{ label: actionLabel, fn: onAction, replay: durationOrOpts.replay }] : [];
  const extraActions = (typeof durationOrOpts === 'object' && durationOrOpts && Array.isArray(durationOrOpts.extraActions))
    ? durationOrOpts.extraActions.filter(a => a && a.label && typeof a.onAction === 'function') : [];
  for (const extra of extraActions) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'toast-action-btn';
    const label = document.createElement('span');
    label.textContent = extra.label;
    btn.appendChild(label);
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      e.preventDefault();
      toastCenter.interacted();
      _takeDownToast('action');
      extra.onAction();
    });
    markSpent(btn);
    actionGroup.appendChild(btn);
    toastEl.style.pointerEvents = 'auto';
    historyActions.push({ label: extra.label, fn: extra.onAction, replay: extra.replay });
  }

  actionGroup.appendChild(_toastCloseBtn());
  toastEl.appendChild(actionGroup);

  toastEl.style.transform = '';
  toastEl.classList.remove('exiting');
  toastEl.classList.add('show');
  toastCenter.present(toastEl, _presentInfo({ msg, kind, duration, source, actionTtl, history, actions: historyActions }),
    () => _takeDownToast('timeout'));
}

/** Undo toast: shared dwell (UNDO_TOAST_MS), Undo kept in toast history.
 *  opts: showToast opts; `replay` ({ kind, args }) lets history run Undo after reload. */
export function undoToastFor(msg, onUndo, opts = {}) {
  if (typeof onUndo !== 'function') { showToast(msg, Object.keys(opts).length ? opts : undefined); return; }
  showToast(msg, { ...opts, duration: opts.duration || UNDO_TOAST_MS, action: 'Undo', onAction: onUndo });
}

function _toastCloseBtn() {
  const closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'toast-close-btn';
  closeBtn.setAttribute('aria-label', 'Dismiss');
  closeBtn.title = 'Dismiss';
  closeBtn.innerHTML = CLOSE_ICON;
  closeBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    e.preventDefault();
    _takeDownToast('close');
  });
  return closeBtn;
}

/** Hide toast now if it still shows ``msg`` (any when empty). */
export function hideToast(msg = '') {
  if (!toastEl) toastEl = document.getElementById('toast');
  if (msg) {
    for (let i = _toastQueue.length - 1; i >= 0; i--) {
      if (_toastQueue[i].info.msg === msg) toastCenter.dropped?.(_toastQueue.splice(i, 1)[0].entryId);
    }
  }
  if (!toastEl || !toastEl.classList.contains('show')) return false;
  const shown = toastEl.querySelector('.toast-message')?.textContent || '';
  if (msg && shown !== msg) return false;
  _takeDownToast('hidden');
  return true;
}

/** Error toast. `opts.source` labels history entry. */
export function showError(msg, opts = {}) {
  _toastEnqueue(_toastItem(msg, { source: opts?.source || '', duration: 6000 }, () => _renderError(msg, opts), 'error'));
}

function _renderError(msg, opts = {}) {
  if (!toastEl) {
    toastEl = document.getElementById('toast');
  }
  if (!toastEl) return;
  _wireToastSwipe(toastEl);
  toastEl.textContent = '';
  toastEl.classList.remove('warning', 'toast-lookout');
  toastEl.classList.add('error');
  toastEl.style.pointerEvents = '';
  toastEl.style.transform = '';
  toastEl.classList.remove('exiting');
  toastEl.classList.add('show');

  const icon = document.createElement('span');
  icon.className = 'toast-error-icon';
  icon.setAttribute('aria-hidden', 'true');
  icon.textContent = '!';
  toastEl.appendChild(icon);
  const textSpan = document.createElement('span');
  textSpan.className = 'toast-message';
  textSpan.textContent = msg;
  toastEl.appendChild(textSpan);

  const actionGroup = document.createElement('span');
  actionGroup.className = 'toast-actions';
  actionGroup.appendChild(_toastCloseBtn());
  toastEl.appendChild(actionGroup);

  toastCenter.present(toastEl, _presentInfo({ msg, kind: 'error', duration: 6000, source: opts?.source || '' }),
    () => _takeDownToast('timeout'));
}

/** Smooth-scroll chat to bottom (rAF lerp, throttled). */
let _scrollThrottleTimer = null;
export function scrollHistory() {
  if (!autoScrollEnabled) return;
  if (!_scrollBox || !_scrollBox.isConnected) {
    _scrollBox = document.getElementById('chat-history');
  }
  if (_scrollThrottleTimer) return;
  _scrollThrottleTimer = setTimeout(() => { _scrollThrottleTimer = null; }, 500);
  if (!_scrollRafId) {
    _scrollRafId = requestAnimationFrame(_smoothScrollStep);
  }
}

/** Capture chat scroll around terminal render: no jump on DOM swap. */
export function captureHistoryScroll() {
  const box = document.getElementById('chat-history');
  if (!box) return null;
  const maxScrollTop = Math.max(0, box.scrollHeight - box.clientHeight);
  return {
    box,
    scrollTop: box.scrollTop,
    stickToBottom: autoScrollEnabled || maxScrollTop - box.scrollTop <= 120,
  };
}

export function restoreHistoryScroll(snapshot) {
  const box = snapshot?.box;
  if (!box || !box.isConnected) return;
  if (_scrollRafId) {
    cancelAnimationFrame(_scrollRafId);
    _scrollRafId = null;
  }
  if (_scrollThrottleTimer) {
    clearTimeout(_scrollThrottleTimer);
    _scrollThrottleTimer = null;
  }
  _scrollBox = box;
  const apply = () => {
    if (!box.isConnected) return;
    box.scrollTop = snapshot.stickToBottom
      ? Math.max(0, box.scrollHeight - box.clientHeight)
      : snapshot.scrollTop;
  };
  apply();
  requestAnimationFrame(() => {
    apply();
    requestAnimationFrame(apply);
  });
}

function _smoothScrollStep() {
  const box = _scrollBox;
  if (!box || !autoScrollEnabled) {
    _scrollRafId = null;
    return;
  }
  const target = box.scrollHeight - box.clientHeight;
  const current = box.scrollTop;
  const diff = target - current;

  if (diff <= 1) {
    box.scrollTop = target;
    _scrollRafId = null;
    return;
  }

  const factor = window.innerWidth <= 768 ? 0.4 : 0.2;
  box.scrollTop = current + diff * factor;
  _scrollRafId = requestAnimationFrame(_smoothScrollStep);
}

/** Instant scroll to bottom (history load, session switch). */
export function scrollHistoryInstant() {
  if (!_scrollBox) {
    _scrollBox = document.getElementById('chat-history');
  }
  if (_scrollBox) {
    _scrollBox.scrollTop = _scrollBox.scrollHeight;
  }
}

export function setAutoScroll(enabled) {
  autoScrollEnabled = enabled;
}

export function getAutoScroll() {
  return autoScrollEnabled;
}

/** True while scrollHistory() animates. */
export function isAutoScrolling() {
  return !!_scrollRafId;
}

export function autoResize(textarea) {
  const lineHeight = parseInt(getComputedStyle(textarea).lineHeight);
  const isMobile = window.innerWidth <= 768;
  const maxHeight = isMobile ? 150 : lineHeight * 8;

  let clone = textarea._resizeClone;
  if (!clone) {
    clone = textarea.cloneNode(false);
    clone.removeAttribute('id');
    clone.removeAttribute('name');
    clone.setAttribute('aria-hidden', 'true');
    clone.tabIndex = -1;
    clone.style.cssText = getComputedStyle(textarea).cssText;
    clone.style.position = 'absolute';
    clone.style.visibility = 'hidden';
    clone.style.height = '0';
    clone.style.transition = 'none';
    clone.style.overflow = 'hidden';
    clone.style.pointerEvents = 'none';
    clone.style.zIndex = '-1';
    textarea.parentNode.appendChild(clone);
    textarea._resizeClone = clone;
  }
  clone.style.width = textarea.offsetWidth + 'px';
  clone.value = textarea.value;
  clone.style.height = '0';
  const newHeight = Math.min(Math.max(clone.scrollHeight, lineHeight), maxHeight);
  textarea.style.height = newHeight + 'px';
  textarea.style.overflow = newHeight >= maxHeight ? 'auto' : 'hidden';
}

export { debounce };

export function el(id) {
  return document.getElementById(id);
}


const _DIALOG_FOCUSABLE = 'a[href], button, input, textarea, select, summary, [contenteditable="true"], [tabindex]:not([tabindex="-1"])';
const _openDialogs = [];

function _dialogFocusable(box) {
  return [...box.querySelectorAll(_DIALOG_FOCUSABLE)]
    .filter(n => !n.disabled && n.type !== 'hidden' && n.offsetParent !== null);
}

function _setContent(node, content) {
  if (content == null) return;
  if (typeof content === 'string') node.innerHTML = content;
  else if (Array.isArray(content)) content.forEach(c => c && node.appendChild(c));
  else node.appendChild(content);
}

/** True while any styledDialog open. */
export function isStyledDialogOpen() {
  return _openDialogs.some(d => d.isOpen());
}

/**
 * Open modal dialog. Options: id, title, titleId, className, describedBy,
 *  body / foot (HTML string, caller escapes; Node or Node list),
 *  buttons [{ label, value, kind, id, className, attrs, disabled, onClick(dlg) }], closeButton,
 *  dismiss, dismissValue, portal, onClose(result), focus, onKey(e, dlg), classes, titleTag, ariaLabel.
 * Returns {overlay, box, head, titleEl, body, foot, close(result), done, isOpen}.
 */
export function styledDialog(opts = {}) {
  const {
    id = '', title = '', titleId = '', className = '', describedBy = '',
    body = null, foot = null, buttons = [], closeButton = false,
    dismiss = true, dismissValue = null, portal = false, focus = null,
    onKey = null, onClose = null, titleTag = 'h4', ariaLabel = '',
  } = opts;
  const cls = {
    overlay: 'modal', box: 'modal-content styled-confirm-box', head: 'modal-header',
    title: '', close: 'close-btn', body: 'modal-body', foot: 'modal-footer',
    ...(opts.classes || {}),
  };
  const mk = (tag, c) => { const n = document.createElement(tag); if (c) n.className = c; return n; };
  if (id) _openDialogs.filter(d => d.overlay.id === id).forEach(d => d.close(d.dismissValue));

  const overlay = mk('div', /(^|\s)modal(\s|$)/.test(cls.overlay) && !/\bsmall-dialog-overlay\b/.test(cls.overlay)
    ? `${cls.overlay} small-dialog-overlay` : cls.overlay);
  if (id) overlay.id = id;
  const box = mk('div', [cls.box, className].filter(Boolean).join(' '));
  box.setAttribute('role', 'dialog');
  box.setAttribute('aria-modal', 'true');
  const head = mk('div', cls.head);
  const titleEl = mk(titleTag, cls.title);
  const tid = titleId || (id ? `${id}-title` : '');
  if (tid) titleEl.id = tid;
  titleEl.textContent = title;
  head.appendChild(titleEl);
  if (tid && title) box.setAttribute('aria-labelledby', tid);
  else if (ariaLabel || title) box.setAttribute('aria-label', ariaLabel || title);
  if (describedBy) box.setAttribute('aria-describedby', describedBy);
  const bodyEl = mk('div', cls.body);
  const footEl = mk('div', cls.foot);
  box.append(head, bodyEl, footEl);
  overlay.appendChild(box);

  let resolveDone;
  const done = new Promise(r => { resolveDone = r; });
  let open = true;
  const prevFocus = document.activeElement;
  let unregEsc = null;
  let downOnBackdrop = false;
  const dlg = { overlay, box, head, titleEl, body: bodyEl, foot: footEl, done, dismissValue, isOpen: () => open };

  const onDocKey = (e) => {
    if (!open || _openDialogs[_openDialogs.length - 1] !== dlg) return;
    if (onKey) { onKey(e, dlg); if (e.defaultPrevented || !open) return; }
    if (e.key === 'Escape' && dismiss) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      dlg.close(dismissValue);
    } else if (e.key === 'Tab') {
      const items = _dialogFocusable(box);
      e.preventDefault();
      if (!items.length) return;
      const i = items.indexOf(document.activeElement);
      const n = e.shiftKey ? (i <= 0 ? items.length - 1 : i - 1) : (i < 0 || i >= items.length - 1 ? 0 : i + 1);
      items[n].focus();
    }
  };
  const onDown = (e) => { downOnBackdrop = e.target === overlay; };
  const onClick = (e) => {
    if (e.target === overlay && downOnBackdrop && dismiss) dlg.close(dismissValue);
    downOnBackdrop = false;
  };

  dlg.close = (result = null) => {
    if (!open) return;
    open = false;
    if (unregEsc) { const u = unregEsc; unregEsc = null; u(); }
    const i = _openDialogs.indexOf(dlg);
    if (i !== -1) _openDialogs.splice(i, 1);
    document.removeEventListener('keydown', onDocKey, true);
    overlay.remove();
    if (prevFocus?.isConnected && !document.activeElement?.closest?.('[aria-modal="true"]')) {
      try { prevFocus.focus({ preventScroll: true }); } catch (_) { /* gone */ }
    }
    try { onClose?.(result); } catch (_) { /* caller's cleanup */ }
    resolveDone(result);
  };

  if (closeButton) {
    const x = mk('button', cls.close);
    x.type = 'button';
    x.title = 'Close';
    x.setAttribute('aria-label', 'Close');
    x.innerHTML = svgIcon('x', { size: 12 });
    x.addEventListener('click', () => dlg.close(dismissValue));
    head.appendChild(x);
    dlg.closeBtn = x;
  }
  _setContent(bodyEl, body);
  _setContent(footEl, foot);
  for (const b of buttons) {
    const btn = mk('button', ['confirm-btn',
      b.kind === 'danger' ? 'confirm-btn-danger' : b.kind === 'primary' ? 'confirm-btn-primary' : 'confirm-btn-secondary',
      b.className].filter(Boolean).join(' '));
    btn.type = 'button';
    if (b.id) btn.id = b.id;
    for (const [k, v] of Object.entries(b.attrs || {})) btn.setAttribute(k, v);
    if (b.disabled) btn.disabled = true;
    if (b.html != null) btn.innerHTML = b.html; else btn.textContent = b.label || '';
    btn.addEventListener('click', () => { if (b.onClick) b.onClick(dlg); else dlg.close(b.value); });
    footEl.appendChild(btn);
  }

  overlay.addEventListener('mousedown', onDown);
  overlay.addEventListener('click', onClick);
  document.addEventListener('keydown', onDocKey, true);
  document.body.appendChild(overlay);
  if (portal) overlay.style.setProperty('z-index', String(topPortalZ({ exclude: overlay })), 'important');
  _openDialogs.push(dlg);
  unregEsc = registerEscapeLayer(() => { unregEsc = null; if (dismiss) dlg.close(dismissValue); }, () => open);
  const focusFirst = () => {
    if (!open || box.contains(document.activeElement)) return;
    const target = typeof focus === 'function' ? focus(dlg) : typeof focus === 'string' ? box.querySelector(focus) : focus;
    const el = target || _dialogFocusable(bodyEl)[0] || _dialogFocusable(box)[0];
    try { el?.focus?.({ preventScroll: true }); } catch (_) { /* detached */ }
  };
  if (focus && typeof focus !== 'function') focusFirst();
  requestAnimationFrame(focusFirst);
  return dlg;
}

/** Styled confirm. Resolves boolean, or 'alternate' when alternateText given. */
export function styledConfirm(message, { confirmText = 'Confirm', cancelText = 'Cancel', alternateText = '', title = 'Confirm', danger = false, focus = '' } = {}) {
  const msg = document.createElement('p');
  msg.id = 'styled-confirm-msg';
  msg.textContent = message;
  const buttons = [{ id: 'styled-confirm-cancel', value: false, label: cancelText }];
  if (alternateText) buttons.push({ id: 'styled-confirm-alt', label: alternateText, value: 'alternate' });
  buttons.push({ id: 'styled-confirm-ok', label: confirmText === 'OK' ? 'Yes' : confirmText, value: true, kind: danger ? 'danger' : 'primary' });
  const dlg = styledDialog({
    id: 'styled-confirm-overlay', title: title || 'Confirm', titleId: 'styled-confirm-title',
    describedBy: 'styled-confirm-msg', body: msg, buttons, dismissValue: false,
    // Danger: Cancel has focus, so Enter never destroys by accident
    focus: (focus || (danger ? 'cancel' : 'confirm')) === 'cancel' ? '#styled-confirm-cancel' : '#styled-confirm-ok',
    onKey: (e) => {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      e.preventDefault();
      const f = [...dlg.foot.querySelectorAll('button')];
      const i = f.indexOf(document.activeElement);
      f[(i + (e.key === 'ArrowRight' ? 1 : -1) + f.length) % f.length].focus();
    },
  });
  return dlg.done;
}

/** Styled prompt. Resolves trimmed string, or null on cancel. `multiline`: textarea, Ctrl+Enter saves. */
export function styledPrompt(message, {
  title = 'Name',
  defaultValue = '',
  placeholder = '',
  confirmText = 'Save',
  cancelText = 'Cancel',
  maxLength = 80,
  inputType = 'text',
  multiline = false,
} = {}) {
  const msg = document.createElement('p');
  msg.id = 'styled-prompt-msg';
  msg.textContent = message || '';
  msg.style.display = message ? '' : 'none';
  const input = document.createElement(multiline ? 'textarea' : 'input');
  input.id = 'styled-prompt-input';
  input.className = 'styled-prompt-input';
  if (!multiline) {
    input.type = inputType === 'password' ? 'password' : 'text';
    input.autocomplete = inputType === 'password' ? 'new-password' : 'off';
  } else {
    input.rows = 6;
  }
  input.placeholder = placeholder || '';
  input.maxLength = maxLength;
  input.value = defaultValue || '';
  const value = () => (inputType === 'password' ? input.value : (input.value || '').trim());
  const dlg = styledDialog({
    id: 'styled-prompt-overlay', title, titleId: 'styled-prompt-title', className: 'styled-prompt-box',
    describedBy: 'styled-prompt-msg', body: [msg, input], focus: input,
    buttons: [
      { id: 'styled-prompt-cancel', label: cancelText, value: null },
      { id: 'styled-prompt-ok', label: confirmText, kind: 'primary', onClick: (d) => d.close(value()) },
    ],
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && (!multiline || e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      dlg.close(value());
    }
  });
  requestAnimationFrame(() => { try { input.select(); } catch (_) { /* detached */ } });
  return dlg.done;
}

/** HTML-escape (XSS); canonical copy in ./escape.js. */
export { esc };

let _touchInsideModal = false;
if ('ontouchstart' in window) {
  document.addEventListener('touchstart', (e) => {
    if (e.target.closest('.modal-content')) {
      _touchInsideModal = true;
    }
  }, { passive: true });
  document.addEventListener('touchend', () => {
    setTimeout(() => { _touchInsideModal = false; }, 400);
  }, { passive: true });
}

/** Mobile: should backdrop dismiss be suppressed? */
export function isTouchInsideModal() {
  return _touchInsideModal;
}

function _initScrollDismiss() {
  const chatHistory = document.getElementById('chat-history');
  if (chatHistory) {
    chatHistory.addEventListener('scroll', () => {
      chatHistory.querySelectorAll('.dropdown.show').forEach(d => d.classList.remove('show'));
      document.querySelectorAll('.ctx-popup').forEach(dismissOrRemove);
    }, { passive: true });
  } else {
    setTimeout(_initScrollDismiss, 500);
  }
}
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', _initScrollDismiss);
} else {
  _initScrollDismiss();
}

const uiModule = {
  copyToClipboard,
  showToast,
  undoToastFor,
  hideToast,
  showError,
  styledDialog,
  isStyledDialogOpen,
  styledConfirm,
  styledPrompt,
  scrollHistory,
  scrollHistoryInstant,
  captureHistoryScroll,
  restoreHistoryScroll,
  setAutoScroll,
  getAutoScroll,
  isAutoScrolling,
  autoResize,
  debounce,
  el,
  esc,
  isTouchInsideModal,
  registerMenuDismiss
};

export { CLOSE_ICON };
export default uiModule;

// Global styledConfirm / styledPrompt / styledDialog.
if (typeof window !== 'undefined') {
  window.styledConfirm = styledConfirm;
  window.styledPrompt = styledPrompt;
  window.styledDialog = styledDialog;
}

if ('ontouchstart' in window || window.innerWidth <= 768) {
  document.addEventListener('animationend', (e) => {
    if (e.animationName === 'sheet-enter' &&
        (e.target.classList.contains('modal-content') || e.target.id === 'theme-popup')) {
      e.target.classList.add('sheet-ready');
    }
  });
  new MutationObserver((mutations) => {
    for (const m of mutations) {
      if (m.type === 'attributes' && m.attributeName === 'class') {
        const modal = m.target;
        if (modal.classList.contains('modal') && !modal.classList.contains('hidden')) {
          const content = modal.querySelector('.modal-content') || modal.querySelector('#theme-popup');
          if (content) {
            content.classList.remove('sheet-ready', 'modal-closing');
          }
        }
      }
    }
  }).observe(document.body, { subtree: true, attributes: true, attributeFilter: ['class'] });
}

if ('ontouchstart' in window) {
  const DISMISS_THRESHOLD = 50;
  const VELOCITY_THRESHOLD = 0.3;
  const RUBBER_RESISTANCE = 0.35;

  let _swipeTarget = null;
  let _startY = 0, _startX = 0;
  let _lastY = 0, _lastT = 0;
  let _velocity = 0;
  let _dragging = false;
  let _cancelled = false;

  function _closeFloatingDropdownsForSwipe() {
    document.querySelectorAll(
      '.email-card-dropdown'
    ).forEach(d => {
      if (d._anchor) d._anchor.classList.remove('reader-more-active');
      dismissOrRemove(d);
    });
  }

  document.addEventListener('touchstart', (e) => {
    const content = e.target.closest('.modal-content') || e.target.closest('#theme-popup');
    if (!content) return;

    if (e.target.closest('.gallery-editor, .gallery-editor-container')) return;
    if (e.target.closest('.cal-splitter, [data-no-swipe-dismiss]')) return;

    const isHeader = !!e.target.closest('.modal-header');
    const isButton = !!e.target.closest('button, input, select, label');
    if (isHeader && isButton) return;
    const touch = e.touches[0];
    const contentRect = content.getBoundingClientRect();
    const isGrabZone = (touch.clientY - contentRect.top) < 48;
    const isAtScrollTop = content.scrollTop <= 0;

    if (!isHeader && !isGrabZone && !isAtScrollTop) return;

    _swipeTarget = content;
    content.classList.add('sheet-ready');
    content.style.animation = 'none';
    _startY = touch.clientY;
    _startX = touch.clientX;
    _lastY = _startY;
    _lastT = e.timeStamp;
    _velocity = 0;
    _dragging = false;
    _cancelled = false;
  }, { passive: true });

  document.addEventListener('touchmove', (e) => {
    if (!_swipeTarget || _cancelled) return;
    const touch = e.touches[0];
    const dx = Math.abs(touch.clientX - _startX);
    const dy = touch.clientY - _startY;

    if (!_dragging) {
      if (dx > 40 && dx > Math.abs(dy) * 2) {
        _swipeTarget.style.transform = '';
        _swipeTarget = null;
        _cancelled = true;
        return;
      }
      if (Math.abs(dy) > 8) {
        let scrollEl = e.target;
        while (scrollEl && scrollEl !== _swipeTarget) {
          if (scrollEl.scrollHeight > scrollEl.clientHeight + 1) {
            const ov = getComputedStyle(scrollEl).overflowY;
            if (ov === 'auto' || ov === 'scroll') break;
          }
          scrollEl = scrollEl.parentElement;
        }
        const hasScroller = scrollEl && scrollEl !== _swipeTarget;
        if (hasScroller) {
          _swipeTarget.style.transform = '';
          _swipeTarget = null;
          _cancelled = true;
          return;
        }
        if (dy < 0 && _swipeTarget.scrollHeight > _swipeTarget.clientHeight + 1) {
          _swipeTarget.style.transform = '';
          _swipeTarget = null;
          _cancelled = true;
          return;
        }
        if (dy > 0 && _swipeTarget.scrollTop > 0) {
          _swipeTarget.style.transform = '';
          _swipeTarget = null;
          _cancelled = true;
          return;
        }
        _dragging = true;
        _swipeTarget.style.transition = 'none';
        _swipeTarget.style.willChange = 'transform';
        _closeFloatingDropdownsForSwipe();
      } else {
        return;
      }
    }

    const dt = e.timeStamp - _lastT;
    if (dt > 0) {
      const instantV = (touch.clientY - _lastY) / dt;
      _velocity = _velocity * 0.6 + instantV * 0.4;
    }
    _lastY = touch.clientY;
    _lastT = e.timeStamp;

    e.preventDefault();
    if (dy > 0) {
      _swipeTarget.style.transform = `translateY(${dy}px)`;
    } else {
      const rubberDy = dy * RUBBER_RESISTANCE;
      _swipeTarget.style.transform = `translateY(${rubberDy}px)`;
    }
  }, { passive: false });

  document.addEventListener('touchend', (e) => {
    if (!_swipeTarget || !_dragging) {
      _swipeTarget = null;
      return;
    }
    const el = _swipeTarget;
    _swipeTarget = null;

    const dy = _lastY - _startY;
    const shouldDismiss = dy > DISMISS_THRESHOLD || (dy > 20 && _velocity > VELOCITY_THRESHOLD);

    el.style.willChange = '';

    if (shouldDismiss) {
      const remaining = el.offsetHeight - dy;
      const speed = Math.max(Math.abs(_velocity), 0.8);
      const duration = clamp(remaining / speed, 120, 300);
      el.style.transition = `transform ${duration}ms cubic-bezier(0.2, 0, 0.4, 1)`;
      el.style.transform = 'translateY(100%)';
      setTimeout(() => {
        const modal = el.closest('.modal');
        if (modal) {
          modal.classList.add('hidden');
          modal.style.display = '';
          document.querySelectorAll('#settings-menu-list .list-item.active').forEach(i => i.classList.remove('active'));
          window.dispatchEvent(new CustomEvent('modal-dismissed', { detail: { id: modal.id } }));
          const ws = document.getElementById('welcome-screen');
          if (ws && !ws.classList.contains('hidden')) {
            window.chatModule?.showWelcomeScreen?.();
          }
        }
        el.classList.remove('sheet-ready');
        el.style.transform = '';
        el.style.transition = '';
        el.style.animation = '';
      }, duration + 10);
    } else {
      el.style.transition = 'transform 0.25s cubic-bezier(0.2, 0.9, 0.3, 1.05)';
      el.style.transform = '';
      setTimeout(() => { el.style.transition = ''; el.style.animation = ''; }, 260);
    }
  }, { passive: true });
}

// ── Backdrop close ──────────────────────────────────────────────
{
  document.addEventListener('mousedown', (e) => {
    if (_touchInsideModal) return;
    if (!e.target.classList.contains('modal')) return;
    const modal = e.target;
    if (modal.classList.contains('hidden')) return;
    const content = modal.querySelector('.modal-content');
    if (content) {
      content.classList.add('modal-closing');
      // Only while this close runs: a reopen's own animationend must not hide it.
      const onEnd = () => {
        if (!content.classList.contains('modal-closing')) return;
        modal.classList.add('hidden');
        content.classList.remove('modal-closing');
      };
      content.addEventListener('animationend', onEnd, { once: true });
      setTimeout(() => {
        content.removeEventListener('animationend', onEnd);
        if (!modal.classList.contains('hidden') && content.classList.contains('modal-closing')) {
          modal.classList.add('hidden');
          content.classList.remove('modal-closing');
        }
      }, 300);
    } else {
      modal.classList.add('hidden');
    }
  });
}

if ('ontouchstart' in window || window.innerWidth <= 768) {
  let _kbScrollTimer = null;
  document.addEventListener('focusin', (e) => {
    const el = e.target;
    if (!el || el.nodeType !== 1) return;
    const tag = el.tagName;
    const isText = tag === 'INPUT' || tag === 'TEXTAREA' ||
                   (tag === 'DIV' && el.isContentEditable);
    if (!isText) return;
    if (tag === 'INPUT') {
      const t = (el.type || 'text').toLowerCase();
      if (['button','submit','reset','checkbox','radio','range','color','file','image'].includes(t)) return;
    }
    if (_kbScrollTimer) clearTimeout(_kbScrollTimer);
    _kbScrollTimer = setTimeout(() => {
      _kbScrollTimer = null;
      try {
        const r = el.getBoundingClientRect();
        const vh = (window.visualViewport?.height) || window.innerHeight;
        const margin = 24;
        const fullyVisible = r.top >= margin && r.bottom <= vh - margin;
        if (fullyVisible) return;
        if (r.height > vh - 2 * margin) {
          if (tag === 'TEXTAREA' || tag === 'INPUT') return;
          const sel = window.getSelection?.();
          const rng = sel && sel.rangeCount && el.contains(sel.anchorNode) ? sel.getRangeAt(0) : null;
          const cr = rng ? (rng.getClientRects()[0] || rng.getBoundingClientRect()) : null;
          if (!cr || (!cr.top && !cr.bottom)) return;
          if (cr.top >= margin && cr.bottom <= vh - margin) return;
          let sc = el.parentElement;
          while (sc && !(sc.scrollHeight > sc.clientHeight && /(auto|scroll)/.test(getComputedStyle(sc).overflowY))) sc = sc.parentElement;
          if (sc) sc.scrollBy({ top: cr.top - vh / 2, behavior: 'smooth' });
          return;
        }
        el.scrollIntoView({ block: 'center', behavior: 'smooth' });
      } catch {
        try { el.scrollIntoView(); } catch {}
      }
    }, 300);
  });
}

// ── Global Escape arbiter: close one thing per press ──
// Capture + stopImmediatePropagation: per-modal ESC listeners never also fire.
if (!window._odyEscExpandGuard) {
  window._odyEscExpandGuard = true;

  // Modal turning visible raises; background style writes do not.
  const _isVisible = (m) => !m.classList.contains('hidden') && getComputedStyle(m).display !== 'none';
  const _seen = new WeakMap();
  const _promote = (m) => {
    if (!m?.classList?.contains('modal')) return;
    const vis = _isVisible(m);
    const was = _seen.get(m);
    _seen.set(m, vis);
    if (vis && was !== true) raiseWindow(m);
  };
  new MutationObserver((muts) => {
    for (const m of muts) {
      if (m.type === 'childList') m.addedNodes.forEach(n => n.nodeType === 1 && _promote(n));
      else if (m.type === 'attributes' && m.target?.classList?.contains('modal')) _promote(m.target);
    }
  }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['class', 'style'] });
  document.querySelectorAll('.modal').forEach(_promote);

  const pickTopModal = () => {
    const modals = [...document.querySelectorAll('.modal')].filter(_isVisible);
    if (!modals.length) return null;
    return modals.reduce((top, m) =>
      (parseInt(getComputedStyle(m).zIndex, 10) || 0) >= (parseInt(getComputedStyle(top).zIndex, 10) || 0)
        ? m : top
    );
  };

  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || e.defaultPrevented) return;
    // Styled confirm / prompt owns its Escape.
    if (isStyledDialogOpen()) return;

    // Escape layers (menus) first, before text-input guard.
    if (dismissTopEscapeLayer()) {
      e.stopImmediatePropagation(); e.preventDefault();
      return;
    }
    const calendarModal = document.getElementById('calendar-modal');
    const calendarEventForm = calendarModal?.querySelector('.cal-form');
    if (calendarEventForm && calendarModal.getClientRects().length) {
      e.stopImmediatePropagation(); e.preventDefault();
      try {
        (calendarEventForm.querySelector('[data-cal-cancel]'))?.click();
      } catch {}
      return;
    }
    // Bulk-select bars: Escape cancels selection.
    const selectionBars = [...document.querySelectorAll(
      '.memory-bulk-bar:not(.hidden), .session-bulk-bar:not(.hidden)',
    )]
      .filter(bar => _isVisible(bar))
      .filter(bar => { const f = frameFor(bar); return !f || isEscapeTarget(f); });
    const selectionBar = selectionBars[selectionBars.length - 1];
    if (selectionBar?._selectMode?.isActive()) {
      e.stopImmediatePropagation(); e.preventDefault();
      selectionBar._selectMode.exit();
      return;
    }
    const selectionCancel = selectionBar?.querySelector(
      'button[id*="cancel"], button[title*="Cancel"], .memory-bulk-cancel',
    );
    if (selectionCancel) {
      e.stopImmediatePropagation(); e.preventDefault();
      try { selectionCancel.click(); } catch {}
      return;
    }
    const t = e.target;
    // Untouched data-esc-closes field lets Escape close window.
    const escCloses = !!(t && t.hasAttribute?.('data-esc-closes') && !t.value);
    if (t && !escCloses && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return;
    const expanded = [...document.querySelectorAll(
      '.doclib-card-expanded, .automation-card.expanded, .automation-log-row.expanded',
    )].find(n => { const f = frameFor(n); return !f || isEscapeTarget(f); });
    const think = document.querySelector('.thinking-content.expanded');
    if (expanded) {
      e.stopImmediatePropagation(); e.preventDefault();
      try { expanded.click(); } catch {}
      return;
    }
    if (think) {
      e.stopImmediatePropagation(); e.preventDefault();
      const thinkHeader = think.closest('.thinking-section')?.querySelector('.thinking-header[data-thinking-id]');
      if (thinkHeader) { try { thinkHeader.click(); } catch {} }
      else {
        try { think.classList.remove('expanded'); } catch {}
      }
      return;
    }
    if (_closeHoveredWindow()) {
      e.stopImmediatePropagation(); e.preventDefault();
      return;
    }
    // Gallery Edit guards its own Escape.
    const settingsModal = document.getElementById('settings-modal');
    if (settingsModal && _isVisible(settingsModal)) {
      const innerForm = settingsModal.querySelector('#unified-intg-form, #set-email-accounts-form');
      if (innerForm && innerForm.style.display !== 'none' && innerForm.children.length > 0) {
        e.preventDefault();
        e.stopImmediatePropagation();
        innerForm.style.display = 'none';
        innerForm.innerHTML = '';
        return;
      }
    }
    const topModal = pickTopModal();
    if (!topModal) return;
    const closeBtn = topModal.querySelector('.close-btn, .modal-close-btn, [data-action="close"]');
    e.stopImmediatePropagation();
    e.preventDefault();
    if (closeBtn) { try { closeBtn.click(); } catch {} }
    else { try { topModal.classList.add('hidden'); } catch {} }
  }, true);
}
