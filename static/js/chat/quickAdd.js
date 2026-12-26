/** Single quick-capture path (chips, /note /todo /memory). A note = a page in the wiki Inbox. Title = first line
 * (80 chars); body = rest, or whole text if cut. Memory keeps whole text. */

import * as todosApi from '../tasks/api.js';
import { apiJson } from '../ui/boot/http.js';

export const QUICK_WIKI_FOLDER = 'Inbox';
export const QUICK_KINDS = ['note', 'task', 'memory'];
const TITLE_MAX = 80;

/** Title and body of quick-add line. */
export function quickShape(text) {
  const full = String(text ?? '').trim();
  const nl = full.indexOf('\n');
  const first = (nl < 0 ? full : full.slice(0, nl)).trim();
  if (first.length > TITLE_MAX) {
    return { title: first.slice(0, TITLE_MAX - 3).trimEnd() + '…', body: full };
  }
  return { title: first, body: nl < 0 ? '' : full.slice(nl + 1).trim() };
}

/**
 * Save `text` as `kind` ('note' | 'task' | 'memory').
 * Resolves to { kind, title, label, id?, path?, open?, duplicate? }; throws on a failed save. `label` fits "Added <label>: ...".
 */
export async function quickAdd(kind, text, extra = {}) {
  const full = String(text ?? '').trim();
  if (!full) throw new Error('Nothing to add.');
  if (!QUICK_KINDS.includes(kind)) throw new Error(`Unknown quick-add kind: ${kind}`);
  const { title, body } = quickShape(full);
  if (kind === 'task') {
    const out = await todosApi.createItem({ title, ...(body ? { content: body } : {}), ...extra });
    try { window.dispatchEvent(new CustomEvent('outis:todos-changed')); } catch (_) {}
    return { kind, title, label: 'task', id: out && out.id };
  }
  if (kind === 'memory') {
    const out = await apiJson('/api/memory/add', { body: { text: full, kind: 'fact', source: 'user' } });
    try { window.dispatchEvent(new Event('memory-refresh')); } catch (_) {}
    return { kind, title: full, label: 'memory', duplicate: !!(out && out.action === 'duplicate') };
  }
  return saveNote(title, body);
}

/** New page in the wiki Inbox (filed into its area at night). */
export async function saveNote(title, body = '', { set } = {}) {
  const page = await apiJson('/api/vault/page', { body: { folder: QUICK_WIKI_FOLDER, title, body, ...(set ? { set } : {}) }, fallback: 'The note was not saved' });
  return { kind: 'note', title, label: 'note to the wiki Inbox', id: page.id, path: page.path,
    open: () => window.libraryModule?.openPage?.(page.path, page.id) };
}
