// Shared empty / loading / error panel states. Raw error text goes to console, never the pane.

import { emptyState, renderEmpty, EMPTY_ICONS } from './libraryChrome.js';
import { createLoadingRow } from './spinner.js';

export { emptyState, renderEmpty, EMPTY_ICONS };

/** True when the browser reports no network. */
export function isOffline() {
  try { return typeof navigator !== 'undefined' && navigator.onLine === false; } catch (_) { return false; }
}

/** one-sentence inline error; `error` logged, never shown. */
export function friendlyError(error, fallback = 'Something went wrong.') {
  if (error) { try { console.warn('[panel]', fallback, error); } catch (_) { /* ignore */ } }
  const msg = String(error?.message || error || '');
  if (isOffline() || (error?.name === 'TypeError' && /fetch|network|load failed/i.test(msg))) {
    return `${fallback} You are offline or Outis is not reachable.`.trim();
  }
  const status = Number(error?.status) || Number((msg.match(/\bHTTP (\d{3})\b/) || [])[1]) || 0;
  if (status === 401) return `${fallback} Your session ended; sign in again.`.trim();
  if (status === 403) return `${fallback} Your account does not have access.`.trim();
  if (status === 507) return `${fallback} The server's disk is full; free space and try again.`.trim();
  if (status >= 500) return `${fallback} The server had a problem; try again in a moment.`.trim();
  return fallback;
}

const _RAW_ERROR = /\bHTTP \d{3}\b|Failed to fetch|NetworkError|Load failed|Unexpected token|JSON|\[object Object\]|Internal Server Error|Traceback/;

/** error's own message if human-readable, else friendlyError. */
const _RAW_ERROR_NAMES = new Set(['TypeError', 'SyntaxError', 'AbortError', 'TimeoutError',
  'RangeError', 'ReferenceError', 'NotAllowedError', 'NetworkError', 'InvalidStateError']);

export function errorText(error, fallback = 'That did not go through.') {
  const msg = String(error?.message || (typeof error === 'string' ? error : '') || '');
  const rawName = _RAW_ERROR_NAMES.has(error?.name)
    || (typeof DOMException !== 'undefined' && error instanceof DOMException);
  if (msg && (error?.userFacing || !rawName) && !_RAW_ERROR.test(msg)) return msg;
  return friendlyError(error, fallback);
}

/** Empty state as markup for HTML-string panes. `action`: {label, data, className} or list; pane wires it after
 * insert. `role` sets ARIA role; `li: true` wraps in <li class="lib-empty-row">. */
export function emptyHtml({ li = false, role = '', action = null, ...opts } = {}) {
  const el = emptyState({ ...opts, action: null });
  if (role) el.setAttribute('role', role);
  const actions = (Array.isArray(action) ? action : [action]).filter(a => a && a.label);
  for (const a of actions) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `memory-toolbar-btn lib-empty-action ${a.className || ''}`.trim();
    btn.textContent = a.label;
    for (const [k, v] of Object.entries(a.data || {})) btn.dataset[k] = v;
    el.appendChild(btn);
  }
  return li ? `<li class="lib-empty-row">${el.outerHTML}</li>` : el.outerHTML;
}

/** Error state as markup; `text` must be human sentence. */
export function errorHtml({ text = 'Something went wrong.', action = null, className = '', compact = false } = {}) {
  const offline = isOffline();
  return emptyHtml({ icon: offline ? 'offline' : 'error', text: offline ? 'You are offline. Reconnect and try again.' : text,
    action, compact, role: 'alert', className: `panel-error ${className}`.trim() });
}

/** Loading row as markup; CSS-only spinner (survives serialising). */
export function loadingHtml(text = 'Loading…') {
  const row = document.createElement('div');
  row.className = 'lib-loading-row';
  row.setAttribute('role', 'status');
  row.setAttribute('aria-live', 'polite');
  const label = document.createElement('span');
  label.textContent = text;
  const spin = document.createElement('span');
  spin.className = 'lib-loading-spin';
  spin.setAttribute('aria-hidden', 'true');
  row.append(label, spin);
  return row.outerHTML;
}

/** Replace `host` content with loading row. Returns row. */
export function renderLoading(host, text = 'Loading…') {
  if (!host) return null;
  const row = createLoadingRow(text);
  row.setAttribute('role', 'status');
  row.setAttribute('aria-live', 'polite');
  host.replaceChildren(row);
  return row;
}

/** Error state; `error` logged, never shown. `onRetry` adds Retry. Returns detached element. */
export function errorState({ text = 'Something went wrong.', error = null, onRetry = null, className = '' } = {}) {
  if (error) { try { console.warn('[panel]', text, error); } catch (_) { /* ignore */ } }
  const offline = isOffline();
  const el = emptyState({
    icon: offline ? 'offline' : 'error',
    text: offline ? 'You are offline. Reconnect and try again.' : text,
    action: onRetry ? { label: 'Retry', onClick: onRetry } : null,
    className: `panel-error ${className}`.trim(),
  });
  el.setAttribute('role', 'alert');
  return el;
}

export function renderError(host, opts) {
  if (!host) return null;
  const el = errorState(opts);
  host.replaceChildren(el);
  return el;
}

/** keyboard-activatable clickable tile via a11y.js. Idempotent. */
const _NESTED_INTERACTIVE = 'a[href],button,input,select,textarea,[contenteditable="true"],[tabindex]:not([tabindex="-1"])';
export function makeActivatable(el, { label = '' } = {}) {
  if (!el || el.hasAttribute('data-a11y-activatable')) return el;
  el.setAttribute('data-a11y-activatable', '1');
  if (!el.hasAttribute('tabindex')) el.tabIndex = 0;
  if (!el.hasAttribute('role')) el.setAttribute('role', el.querySelector(_NESTED_INTERACTIVE) ? 'group' : 'button');
  if (label && !el.getAttribute('aria-label')) el.setAttribute('aria-label', label);
  return el;
}

/** image-worker failure (422 + `X-Image-Failed: 1`); resolves true for Retry. */
export function isImageFailure(res) {
  try { return res?.headers?.get?.('X-Image-Failed') === '1'; } catch (_) { return false; }
}

/** Error for such response: `imageFailed` set, server sentence as message. */
export async function imageFailureError(res) {
  let text = '';
  try { text = (await res.json()).detail || ''; } catch (_) { /* ignore */ }
  const err = new Error(typeof text === 'string' && text ? text : 'The image could not be opened.');
  err.imageFailed = true;
  err.userFacing = true;
  return err;
}

export async function askImageRetry(text) {
  const { styledConfirm } = await import('./ui.js?v=20261027b9');
  const choice = await styledConfirm(text || 'The image could not be opened.',
    { title: 'Image could not be opened', confirmText: 'Retry', cancelText: 'Cancel' });
  return choice === true;
}

const panelStates = { emptyHtml, errorHtml, loadingHtml, isOffline, friendlyError, errorText, renderLoading, errorState, renderError, emptyState, renderEmpty, EMPTY_ICONS, makeActivatable, isImageFailure, imageFailureError, askImageRetry };
export default panelStates;
