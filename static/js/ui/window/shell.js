// Escape via global arbiter (ui.js); no per-window keydown listener.

import { makeWindowDraggable } from './drag.js';
import { registerEscapeLayer } from './escMenuStack.js';
import { settingsGearHtml } from '../../settings/toolSettings.js';
import { isEscapeTarget, isFrontWindow, frameFor } from './toolWindowZOrder.js';
import { styledDialog } from '../widgets/ui.js?v=20261027b9';
import { CLOSE_ICON } from '../widgets/closeIcon.js';
import { esc as _attr } from '../widgets/escape.js';
import { isPhone } from '../boot/viewport.js';

export { CLOSE_ICON };

/** The one close button. `extraClass` hook. */
export function closeButtonHtml(id = '', label = 'Close', extraClass = '') {
  const cls = extraClass ? `close-btn ${_attr(extraClass)}` : 'close-btn';
  return `<button type="button" class="${cls}"${id ? ` id="${_attr(id)}"` : ''} title="Close" aria-label="${_attr(label)}"></button>`;
}

export { isEscapeTarget };

/** Focus into just-opened window (active tab, else dialog; phone: container). Marked `data-open-focus` (no ring).
 * `{ always: true }` also moves from launcher. */
export function focusIntoWindow(modal, { always = false } = {}) {
  if (!modal || typeof document === 'undefined') return false;
  const active = document.activeElement;
  if (active && modal.contains(active)) return false;
  if (active?.closest?.('#search-overlay:not(.hidden)')) return false;
  const inField = !!(active && (active.tagName === 'INPUT' || active.tagName === 'TEXTAREA'
    || active.tagName === 'SELECT' || active.isContentEditable));
  if (!always && active && active !== document.body && !inField) return false;
  const container = modal.querySelector('.modal-content[role="dialog"], [role="dialog"]')
    || (modal.matches('[role="dialog"]') ? modal : modal.querySelector('.modal-content'));
  const phone = isPhone();
  const tab = [...modal.querySelectorAll('.lib-tab.active, [role="tab"][aria-selected="true"]')].find(t => t.getClientRects().length);
  const target = phone ? container : (tab || container);
  if (!target || !target.getClientRects().length) return false;
  if (!target.matches('button, a[href], [tabindex]')) target.setAttribute('tabindex', '-1');
  target.setAttribute('data-open-focus', '');
  const unmark = () => {
    target.removeAttribute('data-open-focus');
    target.removeEventListener('blur', unmark);
    target.removeEventListener('keydown', onKey);
  };
  const onKey = (e) => { if (e.key !== 'Escape') unmark(); };
  target.addEventListener('blur', unmark);
  target.addEventListener('keydown', onKey);
  try { target.focus({ preventScroll: true }); } catch (_) { unmark(); return false; }
  if (document.activeElement !== target) { unmark(); return false; }
  return true;
}

/** Empty own field marked `data-esc-closes`; first Escape closes window. */
export function markEscCloses(input) {
  if (!input || typeof input.setAttribute !== 'function') return;
  input.setAttribute('data-esc-closes', '');
  const drop = () => { input.removeAttribute('data-esc-closes'); input.removeEventListener('blur', drop); };
  input.addEventListener('blur', drop);
}

const _handles = new WeakMap();
const _closing = new WeakMap();
const CLOSE_MS = 250;

function _modalOf(target) {
  if (!target) return null;
  return typeof target === 'string' ? document.getElementById(target) : target;
}

/** Handle of built window, or null. */
export function toolWindowFor(target) {
  const m = _modalOf(target);
  return (m && _handles.get(m)) || null;
}

/** True during close animation. */
export function isClosingWindow(target) {
  const m = _modalOf(target);
  return !!(m && _closing.has(m));
}

/** Finish running close now; false when none. */
export function settleClosingWindow(target) {
  const m = _modalOf(target);
  const finish = m && _closing.get(m);
  if (!finish) return false;
  finish();
  return true;
}

/** Close built window (animated). True if closing; false for other elements. */
export function closeToolWindow(target) {
  const h = toolWindowFor(target);
  if (!h) return isClosingWindow(target);
  h.close();
  return true;
}

function _focusable(el) {
  return !!(el && el.isConnected && typeof el.focus === 'function' && el.getClientRects().length);
}

/** Focus return for non-built window: call on open, returned fn(frame) on close. */
export function focusReturner(returnFocus = (typeof document !== 'undefined' ? document.activeElement : null)) {
  const stripeKey = returnFocus?.matches?.('.dock-stripe-btn') ? returnFocus.dataset.key : '';
  const stripeArea = stripeKey ? returnFocus.closest('.dock-stripe')?.id : '';
  return (frame) => {
    if (stripeKey && !returnFocus.isConnected) {
      const sel = `.dock-stripe-btn[data-key="${CSS.escape(stripeKey)}"]`;
      returnFocus = (stripeArea && document.querySelector(`#${CSS.escape(stripeArea)} > ${sel}`)) || document.querySelector(sel) || returnFocus;
    }
    const active = document.activeElement;
    const focusInside = !active || active === document.body || !!frame?.contains(active);
    // Never into window behind front one.
    const rfFrame = frameFor(returnFocus);
    const rfFront = !rfFrame || isFrontWindow(rfFrame, { exclude: frame });
    if (focusInside && rfFront && _focusable(returnFocus) && !frame?.contains(returnFocus)) {
      try { returnFocus.focus({ preventScroll: true }); } catch (_) { /* gone */ }
    } else if (!rfFront && frame?.contains(active)) {
      try { active.blur(); } catch (_) { /* gone */ }
    }
  };
}

/**
 * Build tool window, append to <body>.
 * Options: id (required), title, icon, headerExtras, gear, gearLabel,
 *  contentClass, body, modal, chrome ('dialog'), drag, dragOptions,
 *  onClose(), onClosed(), returnFocus.
 * Returns { modal, content, header, close(), isOpen(), escapeLayer(when, dismiss) }.
 */
export function buildToolWindow(opts = {}) {
  const {
    id, title = '', icon = '', headerExtras = '', gear = '', gearLabel = '',
    contentClass = '', body = '', modal: isModal = false, chrome = '',
    drag = true, dragOptions = {}, onClose = null, onClosed = null,
  } = opts;
  if (!id) throw new Error('buildToolWindow: id is required');
  const titleId = opts.titleId || `${id}-title`;
  const closeId = opts.closeId || `${id}-close`;
  const restoreFocus = focusReturner(opts.returnFocus || (typeof document !== 'undefined' ? document.activeElement : null));
  for (let i = 0; i < 4 && settleClosingWindow(id); i++) { /* next one */ }

  const modal = document.createElement('div');
  modal.className = 'modal';
  modal.id = id;
  modal.dataset.toolWindow = 'shell';
  if (chrome) modal.dataset.windowChrome = chrome;
  modal.innerHTML = `
    <div class="modal-content${contentClass ? ` ${contentClass}` : ''}" role="dialog" aria-modal="${isModal ? 'true' : 'false'}" aria-labelledby="${_attr(titleId)}">
      <div class="modal-header">
        <h4 id="${_attr(titleId)}">${icon}<span></span></h4>
        ${headerExtras}
        ${gear ? settingsGearHtml(gear, gearLabel || title) : ''}
        ${closeButtonHtml(closeId, `Close ${title}`.trim())}
      </div>
      ${body}
    </div>`;
  modal.querySelector(`#${CSS.escape(titleId)} > span`).textContent = title;
  const content = modal.querySelector('.modal-content');
  const header = modal.querySelector('.modal-header');

  let open = true;
  const layers = new Set();
  const handle = {
    modal, content, header,
    isOpen: () => open && modal.isConnected,
    close() {
      if (!open) return;
      open = false;
      layers.forEach(l => l.drop());
      layers.clear();
      _handles.delete(modal);
      restoreFocus(modal);
      const done = () => {
        if (modal.parentElement) modal.remove();
        try { onClosed?.(); } catch (e) { console.error('onClosed:', e); }
      };
      let finished = false;
      const finish = () => { if (finished) return; finished = true; _closing.delete(modal); done(); };
      if (content && modal.isConnected) {
        _closing.set(modal, finish);
        content.classList.add('modal-closing');
        content.addEventListener('animationend', finish, { once: true });
        setTimeout(finish, CLOSE_MS);
      } else {
        finish();
      }
    },
    /** Inner Escape layer; call returned sync() when `when()` may change. */
    escapeLayer(when, dismiss) {
      let unreg = null;
      const active = () => { try { return !!when() && handle.isOpen(); } catch (_) { return false; } };
      const sync = () => {
        const on = active();
        if (on && !unreg) {
          unreg = registerEscapeLayer(() => { unreg = null; dismiss(); }, () => {
            const ok = active() && isEscapeTarget(modal);
            if (!ok) { unreg = null; setTimeout(sync, 0); }
            return ok;
          });
        } else if (!on && unreg) {
          unreg();
          unreg = null;
        }
      };
      const layer = { drop() { if (unreg) { unreg(); unreg = null; } } };
      layers.add(layer);
      sync.drop = layer.drop;
      return sync;
    },
  };
  _handles.set(modal, handle);
  modal.querySelector(`#${CSS.escape(closeId)}`).addEventListener('click', () => {
    if (onClose) onClose(handle); else handle.close();
  });
  document.body.appendChild(modal);
  if (drag && content && header) makeWindowDraggable(modal, { content, header, ...dragOptions });
  return handle;
}

/** Small dialog: styledDialog + header X, optional `icon`. */
export function smallDialog(opts = {}) {
  const { icon = '', className = '', ...rest } = opts;
  const dlg = styledDialog({
    closeButton: true,
    ...rest,
    className: ['small-dialog', className].filter(Boolean).join(' '),
  });
  if (icon) dlg.titleEl.insertAdjacentHTML('afterbegin', icon);
  return dlg;
}

export default {
  buildToolWindow, closeToolWindow, toolWindowFor, isClosingWindow, settleClosingWindow,
  closeButtonHtml, smallDialog, focusReturner, focusIntoWindow, markEscCloses, CLOSE_ICON,
};
