import { el } from '../ui/widgets/dom.js';
import { placeNear } from '../ui/widgets/placement.js';
import { registerInboxChrome, actionsFold, inboxOpened, inboxClosed } from '../ui/widgets/toastCenter.js';
import { unreadCount, renderFeed } from './feed.js';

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

let _scroll = 0;

/** Body scroll to restore: the current list's on re-render, else the last kept. */
export function inboxScroll(pop) {
  const body = pop?.querySelector('.needs-you-pop-body');
  return body ? body.scrollTop : _scroll;
}

/** Anchor rule: side anchor right of it, top bar under it with right edges aligned; phones full width (CSS). */
export function placeInbox(pop, anchor) {
  if (!pop) return;
  const narrow = globalThis.innerWidth <= 600;
  pop.classList.toggle('needs-you-pop-narrow', narrow);
  if (narrow || !anchor || !anchor.getClientRects().length) return;
  placeNear(anchor, pop, { align: 'end', gap: 6, flip: false });
}

/** Open the inbox; `section` 'notes' scrolls to Notifications. */
export function openInbox(anchor, section) {
  _scroll = 0;
  globalThis.needsYou?.openPopover?.(anchor, section ? { section } : undefined);
}

export function isInboxOpen() {
  return !!document.getElementById('needs-you-pop');
}

export function closeInbox() {
  try { globalThis.needsYou?.closePopover?.(); } catch (_) {}
}

export function toggleInbox(anchor) {
  if (isInboxOpen()) { closeInbox(); return; }
  openInbox(anchor);
}

/** The inbox opened / closed: own toasts turn seen (their missed marks last while it is open). */
export function inboxShown(open) {
  try { if (open) inboxOpened(); else inboxClosed(); } catch (_) {}
}

/** Notifications section + "Your recent actions" fold into `body`; `wasOpen` keeps the fold's state. */
export function renderNotes(body, { close, wasOpen } = {}) {
  const box = renderFeed(body, { close });
  const fold = actionsFold({ feedRows: box?.querySelectorAll?.('.inbox-note').length || 0, open: wasOpen });
  if (fold) body.appendChild(fold);
  return box;
}

registerInboxChrome({
  open: (anchor) => openInbox(anchor, 'notes'),
  shown: isInboxOpen,
  rerender: () => globalThis.needsYou?.rerender?.(),
});
