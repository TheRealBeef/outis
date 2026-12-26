import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';

const _pages = new Map();

/** Wiki page from `docId` (null: none). Cached; `fresh` refetches. */
export async function wikiPageFor(docId, { fresh = false } = {}) {
  if (!docId || String(docId).startsWith('streaming')) return null;
  if (!fresh && _pages.has(docId)) return _pages.get(docId);
  try {
    const page = (await apiJson(`/api/document/${encodeURIComponent(docId)}/wiki-page`)).page || null;
    _pages.set(docId, page);
    return page;
  } catch (_) {
    return null;
  }
}

function _changed(docId, page) {
  _pages.set(docId, page);
  try { document.dispatchEvent(new CustomEvent('doc-wiki:changed', { detail: { docId, page } })); } catch (_) { /* no DOM */ }
}

/** Open wiki page in Library with History panel. */
export function openWikiPage(page, { history = false } = {}) {
  if (!page) return;
  window.libraryModule?.openPage?.(page.path, page.id, { history });
}

export async function sendDocumentToWiki(docId, { mode = 'update' } = {}) {
  if (!docId || String(docId).startsWith('streaming')) return null;
  let out;
  try {
    out = await apiJson(`/api/document/${encodeURIComponent(docId)}/to-wiki?mode=${encodeURIComponent(mode)}`, { method: 'POST' });
  } catch (e) {
    uiModule.showError(`Could not send to the wiki: ${e.message || e}`);
    return null;
  }
  const page = out.page || null;
  const path = page?.path || '';
  const notes = (out.notes || []).length ? ` (${out.notes.join(' ')})` : '';
  _changed(docId, page);
  uiModule.undoToastFor(`${out.updated ? 'Wiki page updated' : 'Sent to wiki'}: ${path}${notes}`, async () => {
      try {
        const u = await apiJson('/api/vault/undo', { body: { job: out.job } });
        if (!out.updated && !u.conflicts) _changed(docId, null);
        uiModule.showToast(u.conflicts ? 'The page was changed since; left as it is'
          : (out.updated ? 'Wiki page put back as it was' : 'Wiki page removed'));
      } catch (e) {
        uiModule.showError(`Could not undo: ${e.message || e}`);
      }
    }, {
    replay: out.job ? { kind: 'vault-undo', args: { job: out.job } } : undefined,
    extraActions: page ? [{ label: 'Open', onAction: () => openWikiPage(page, { history: !!out.updated }),
      replay: { kind: 'open-page', args: { path: page.path, id: page.id } } }] : [],
  });
  return out;
}
