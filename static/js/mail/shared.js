import { localIsoWithOffset } from '../ui/widgets/fmtTime.js';
import { apiJson } from '../ui/boot/http.js';
import { lazyOpen } from '../ui/boot/lazyOpen.js';
const API_BASE = window.location.origin;

/** Unread poll gate: visible tabs poll; while hidden only the leader tab (keeps prewarm going). */
export function unreadPollDue({ hidden, leader }) {
  return !hidden || !!leader;
}

export function emailAccountQuery(prefix = '&') {
  const accountId = window.__outisActiveEmailAccount || '';
  if (!accountId) return '';
  const lead = prefix === '?' ? '?' : '&';
  return `${lead}account_id=${encodeURIComponent(accountId)}`;
}

export const EMAIL_REMOVED_EVENT = 'outis:email-removed';
export function emitEmailRemoved(accountId, folder, uids, { restored = false } = {}) {
  try {
    window.dispatchEvent(new CustomEvent(EMAIL_REMOVED_EVENT, { detail: {
      accountId: accountId ? String(accountId) : '', folder: String(folder || ''),
      uids: (uids || []).map(String), restored: !!restored,
    } }));
  } catch (_) { /* no window */ }
}

export function emailApiUrl(path, params = {}) {
  const url = new URL(`${API_BASE}${path}`);
  const accountId = window.__outisActiveEmailAccount || '';
  if (accountId) url.searchParams.set('account_id', accountId);
  Object.entries(params || {}).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') return;
    url.searchParams.set(key, String(value));
  });
  return url.toString();
}

const _SHARED_GET_MAX_AGE_MS = 2000;
const _sharedGets = new Map();
export function sharedGetJson(url, maxAgeMs = _SHARED_GET_MAX_AGE_MS) {
  const u = new URL(url, API_BASE);
  u.searchParams.sort();
  const key = u.toString();
  const hit = _sharedGets.get(key);
  if (hit && (hit.pending || Date.now() - hit.at < maxAgeMs)) return hit.promise;
  const entry = { pending: true, at: 0 };
  entry.promise = apiJson(key)
    .finally(() => { entry.pending = false; entry.at = Date.now(); });
  entry.promise.catch(() => { if (_sharedGets.get(key) === entry) _sharedGets.delete(key); });
  _sharedGets.set(key, entry);
  if (_sharedGets.size > 64) _sharedGets.delete(_sharedGets.keys().next().value);
  return entry.promise;
}

export function forgetSharedGets(path) {
  for (const key of [..._sharedGets.keys()]) {
    if (new URL(key).pathname === path) _sharedGets.delete(key);
  }
}

export async function searchPeople(q = '') {
  const url = new URL(`${API_BASE}/api/entities`);
  url.searchParams.set('kind', 'person');
  if (q) url.searchParams.set('q', q);
  const d = await apiJson(url.toString(), { fallback: 'people search failed' });
  return Array.isArray(d.entities) ? d.entities : [];
}

export async function savePersonEmail(name, email) {
  const addr = String(email || '').trim();
  if (!addr) throw new Error('no address');
  const key = addr.toLowerCase();
  const people = await searchPeople(addr);
  if (people.some(p => (p.emails || []).some(e => String(e).toLowerCase() === key))) return 'exists';
  await apiJson(`${API_BASE}/api/entities`, { body: { kind: 'person', name: String(name || '').trim() || addr.split('@')[0], emails: [addr] }, fallback: 'save failed' });
  return 'saved';
}

export async function createReplyReminder(em, dueDate, { folder = '' } = {}) {
  const due = localIsoWithOffset(dueDate);
  const from = em.from || em.sender || 'someone';
  const lines = [`From: ${from}`, '', 'Remember to reply to this email.'];
  if (folder && em.uid != null) lines.push('', `Open email: ${API_BASE}/#email=${encodeURIComponent(folder)}:${em.uid}`);
  return apiJson(`${API_BASE}/api/todos/items`, {
    fallback: 'reminder failed',
    body: {
      title: `Reply: ${em.subject || '(no subject)'}`,
      content: lines.join('\n'),
      due,
      reminders: ['at time'],
      tags: ['email'],
    },
  });
}

export async function emailAiReady() {
  let sessionId = '';
  let model = '';
  try {
    const sessions = (await import('../chat/sessions.js')).default;
    sessionId = sessions?.getCurrentSessionId?.() || '';
    model = sessions?.getCurrentModel?.() || '';
  } catch (_) {}
  const url = new URL(`${API_BASE}/api/email/ai-ready`);
  if (sessionId) url.searchParams.set('session_id', sessionId);
  if (model) url.searchParams.set('model', model);
  try {
    return await apiJson(url.toString());
  } catch (_) {
    return { ready: true };
  }
}

export function openEmailAiRoles() {
  lazyOpen(() => import('../settings/index.js?v=20261027b9'), m => (m.open || m.default?.open)?.('roles'), 'Settings');
}

export function noEmailModelToastOpts() {
  return { duration: 9000, action: 'Open Roles', onAction: openEmailAiRoles,
    replay: { kind: 'open-settings', args: { tab: 'roles' } } };
}
