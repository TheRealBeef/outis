import { registerInboxChrome, actionsFold, inboxOpened, inboxClosed } from '../ui/widgets/toastCenter.js';
import { openWindow, windowByKey } from '../ui/window/registry.js';
import { isPhone } from '../ui/boot/viewport.js';
import { unreadCount, renderFeed } from './feed.js';

/** The Inbox window (messages/index.js) and its tabs. */
export const INBOX_KEY = 'messages';
export const INBOX_TABS = ['needs', 'messages', 'notes'];

/** Own toasts missed (toast bell setting on): a dot, never a number. */
export function missedActions() {
  try { return globalThis.toastCenter?.bellOn?.() ? (globalThis.toastCenter?.unseenCount?.() || 0) : 0; } catch (_) { return 0; }
}

/** Unread read-only notices (the Inbox dot). */
export function unseenNotifications() {
  try { return unreadCount(); } catch (_) { return 0; }
}

export function needsCount() {
  try { return globalThis.needsYou?.getState?.().total || 0; } catch (_) { return 0; }
}

/** Open the Inbox on `tab` (one of INBOX_TABS; none = where something waits). */
export function openInbox(tab) {
  openWindow(INBOX_KEY, tab ? { tab } : {});
}

/** A row opened something elsewhere: an Inbox that would cover it closes, one docked beside the chat stays. */
export function leaveInbox() {
  const win = document.getElementById(windowByKey(INBOX_KEY)?.el || '');
  if (isPhone() || !win?.matches('.modal-col-docked')) document.querySelector(windowByKey(INBOX_KEY)?.close || null)?.click();
}

let _host = null;

/** Notifications tab: feed + "Your recent actions" fold. Own toasts turn seen while it shows. */
export function mountNotes(host) {
  _host = host;
  try { inboxOpened(); } catch (_) {}
  renderNotes();
}

export function unmountNotes() {
  if (!_host) return;
  _host.textContent = '';
  _host = null;
  try { inboxClosed(); } catch (_) {}
}

export function renderNotes() {
  if (!_host) return;
  const scroll = _host.scrollTop;
  const wasOpen = _host.querySelector('.toast-bell-fold')?.open;
  const row = _host.contains(document.activeElement) ? document.activeElement.closest('.inbox-note')?.dataset.id : null;
  _host.textContent = '';
  const box = renderFeed(_host, { close: leaveInbox });
  const fold = actionsFold({ feedRows: box?.querySelectorAll?.('.inbox-note').length || 0, open: wasOpen });
  if (fold) _host.appendChild(fold);
  _host.scrollTop = scroll;
  if (row) _host.querySelector(`.inbox-note[data-id="${CSS.escape(row)}"] .needs-you-item`)?.focus({ preventScroll: true });
}

registerInboxChrome({
  open: () => openInbox('notes'),
  shown: () => !!_host,
  rerender: renderNotes,
});
