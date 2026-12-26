import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { openDialog } from '../research/projectForm.js?v=20261027b9';
import { esc } from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { BACKSTOP_MS } from '../ui/widgets/statusChip.js';
import { subscribe as liveSubscribe, touches as liveTouches } from '../ui/live.js';

const FOLLOW_MAX_MS = 15 * 60 * 1000;
let _options = null;

/** {kinds, card_folder, folder, max_bytes}; cached. */
export async function referenceOptions() {
  if (_options) return _options;
  try { _options = await apiJson('/api/documents/reference/options'); }
  catch (_) { _options = { kinds: ['datasheet', 'manual', 'standard', 'paper', 'other'], card_folder: 'Inbox', folder: 'Reference' }; }
  return _options;
}

const _stem = (name) => String(name || '').replace(/^.*[\\/]/, '').replace(/\.pdf$/i, '');

/** Ask kind / card folder / title; resolves {kind, folder, title, card} or null. */
export async function askReference({ title = '', heading = 'Keep as reference' } = {}) {
  const opts = await referenceOptions();
  return openDialog({
    title: heading, okText: 'Keep',
    build: (body) => {
      body.innerHTML = `
        <p class="memory-desc">The PDF stays as it is in Library &gt; Documents &gt; ${esc(opts.folder || 'Reference')}, with its text kept per page. A wiki card says what it is and maps its sections and figures to pages.</p>
        <label class="rp-field rp-field-wide"><span class="research-setting-label">Title</span><input type="text" class="rp-input" data-ref="title" maxlength="200" value="${esc(_stem(title))}"></label>
        <label class="rp-field"><span class="research-setting-label">Kind</span><select class="memory-sort-select rp-select" data-ref="kind"><option value="">Model decides</option>${(opts.kinds || []).map(k => `<option value="${esc(k)}">${esc(k)}</option>`).join('')}</select></label>
        <label class="rp-field"><span class="research-setting-label">Card folder</span><input type="text" class="rp-input" data-ref="folder" value="${esc(opts.card_folder || 'Inbox')}" title="Wiki folder for the card, e.g. Home/Heating"></label>
        <label class="rp-check"><input type="checkbox" data-ref="card" checked> Write a wiki card with a page map</label>`;
      const card = body.querySelector('[data-ref="card"]');
      const folder = body.querySelector('[data-ref="folder"]');
      card.addEventListener('change', () => { folder.disabled = !card.checked; });
    },
    onOk: (body) => {
      const v = (k) => body.querySelector(`[data-ref="${k}"]`);
      const folder = v('folder').value.trim();
      const card = v('card').checked;
      if (card && /(^|\/)\.\.?(\/|$)/.test(folder)) throw new Error('Pick a wiki folder, e.g. Knowledge or Home/Heating.');
      return { title: v('title').value.trim(), kind: v('kind').value, folder, card };
    },
  });
}

function _undo(job, card) {
  return async () => {
    try {
      const u = await apiJson('/api/vault/undo', { method: 'POST', body: { job } });
      uiModule.showToast(u.conflicts ? 'Changed since; left as it is' : (card ? 'Reference removed' : 'Page map put back'));
      document.dispatchEvent(new CustomEvent('reference:changed', { detail: { job, undone: true } }));
    } catch (e) {
      uiModule.showError(`Could not undo: ${e.message || e}`);
    }
  };
}

function _openCard(card) {
  if (card?.path) window.libraryModule?.openPage?.(card.path, card.id);
}

/** Follow job (its reference_shelf record pings `status`; slow backstop) until done / failed; progress in a toast.
 *  Resolves the job's result or null. */
export function followJob(job, { what = 'Reference', rebuild = false } = {}) {
  return new Promise((resolve) => {
    let last = '';
    let over = false;
    let busy = false;
    let again = false;
    const finish = (out) => {
      if (over) return;
      over = true;
      clearInterval(backstop); clearTimeout(cap);
      try { unsub?.(); } catch (_) { /* gone */ }
      resolve(out);
    };
    const read = async () => {
      if (over) return;
      if (busy) { again = true; return; }
      busy = true;
      let st;
      try { st = await apiJson(`/api/documents/reference/jobs/${encodeURIComponent(job)}`); }
      catch (e) { busy = false; uiModule.showError(`${what}: ${e.message || e}`); finish(null); return; }
      busy = false;
      if (over) return;
      if (st.state === 'done') {
        const out = st.result || {};
        const card = out.card || null;
        const msg = rebuild ? `Page map rebuilt: ${card?.path || ''}`
          : (card ? `Kept as reference; card ${card.path}` : `Kept as reference: ${out.document?.title || ''}`);
        uiModule.undoToastFor(msg, _undo(job, !rebuild), {
          replay: { kind: 'vault-undo', args: { job } },
          extraActions: card ? [{ label: 'Open card', onAction: () => _openCard(card),
            replay: { kind: 'open-page', args: { path: card.path, id: card.id } } }] : [],
        });
        document.dispatchEvent(new CustomEvent('reference:changed', { detail: { job, result: out } }));
        finish(out);
        return;
      }
      if (st.state === 'failed') {
        uiModule.showError(`${what} failed: ${st.error || 'unknown error'}`);
        document.dispatchEvent(new CustomEvent('reference:changed', { detail: { job, failed: true } }));
        finish(null);
        return;
      }
      if (st.step && st.step !== last) {
        last = st.step;
        uiModule.showToast(`${what}: ${st.step}…`, { duration: 60000, history: false });
      }
      if (again) { again = false; read(); }
    };
    const unsub = liveSubscribe('status', (ping) => { if (ping.resync || liveTouches(ping, job)) read(); });
    const backstop = setInterval(read, BACKSTOP_MS);
    const cap = setTimeout(() => {
      uiModule.showToast(`${what} still running; its card shows up in the wiki when done.`);
      finish(null);
    }, FOLLOW_MAX_MS);
    read();
  });
}

async function _start(url, init, opts) {
  let out;
  try { out = await apiJson(url, init); }
  catch (e) { uiModule.showError(`Could not keep as reference: ${e.message || e}`); return null; }
  uiModule.showToast('Keeping as reference…', { duration: 60000, history: false });
  return followJob(out.job, opts);
}

function _form(fields) {
  const fd = new FormData();
  fd.append('title', fields.title || '');
  fd.append('kind', fields.kind || '');
  fd.append('folder', fields.folder || '');
  fd.append('card', fields.card ? 'true' : 'false');
  return fd;
}

/** Workspace file `path` (PDF) -> reference; root / session_id as the Workspace window uses them. */
export async function keepWorkspaceFile(path, { root = null, sessionId = null, name = '' } = {}) {
  const fields = await askReference({ title: name || path });
  if (!fields) return null;
  return _start('/api/workspace/files/to-reference', {
    body: { path, root, session_id: sessionId, ...fields },
  });
}

/** Chat attachment (owned upload id) -> reference. */
export async function keepUpload(uploadId, { name = '' } = {}) {
  const fields = await askReference({ title: name });
  if (!fields) return null;
  const fd = _form(fields);
  fd.append('upload_id', uploadId);
  return _start('/api/documents/reference', { form: fd });
}

/** Pick a PDF from the device -> reference (Library > Documents "Add reference"). */
export function addReferenceFile() {
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = 'application/pdf,.pdf';
  return new Promise((resolve) => {
    input.addEventListener('change', async () => {
      const file = input.files && input.files[0];
      if (!file) { resolve(null); return; }
      const fields = await askReference({ title: file.name, heading: 'Add reference' });
      if (!fields) { resolve(null); return; }
      const fd = _form(fields);
      fd.append('file', file, file.name);
      resolve(await _start('/api/documents/reference', { form: fd }));
    }, { once: true });
    input.click();
  });
}

/** Card's page map redone by the model (rest of the card kept). */
export async function rebuildPageMap(path) {
  let out;
  try {
    out = await apiJson('/api/documents/reference/rebuild', {
      method: 'POST', body: { path },
    });
  } catch (e) { uiModule.showError(`Could not rebuild the page map: ${e.message || e}`); return null; }
  uiModule.showToast('Rebuilding the page map…', { duration: 60000, history: false });
  return followJob(out.job, { what: 'Page map', rebuild: true });
}

/** Wiki pages linking document `id`: {items, card, pages}. */
export async function wikiLinksOf(id) {
  try { return await apiJson(`/api/document/${encodeURIComponent(id)}/wiki-links`); }
  catch (_) { return { items: [], card: null, pages: 0 }; }
}

/** Before deleting document `id`: confirm when wiki pages link it. Resolves true to go ahead. */
export async function confirmDocDelete(id) {
  const got = await wikiLinksOf(id);
  const items = got.items || [];
  if (!items.length) return true;
  const names = items.slice(0, 8).map(p => p.path).join(', ') + (items.length > 8 ? ` +${items.length - 8} more` : '');
  return uiModule.styledConfirm(`${items.length} wiki page${items.length === 1 ? ' links' : 's link'} this document: ${names}. Their links will open nothing.`,
    { title: 'Move to Trash?', confirmText: 'Move to Trash', danger: true });
}

/** Delete forever note for document `id`: ' Linked from N wiki pages: ...; their links will open nothing.' ('' = none). */
export async function linkedFromNote(id, max = 8) {
  const items = (await wikiLinksOf(id)).items || [];
  if (!items.length) return '';
  const names = items.slice(0, max).map(p => p.path).join(', ') + (items.length > max ? ` and ${items.length - max} more` : '');
  return ` Linked from ${items.length} wiki page${items.length === 1 ? '' : 's'}: ${names}; their links will open nothing.`;
}

/** Wiki pages linking any of `ids`, as one sentence ('' = none). First 10 paths, then "and N more". */
export async function linkingPagesNote(ids, max = 10) {
  const all = await Promise.all([...ids].map(id => wikiLinksOf(id)));
  const paths = [...new Set(all.flatMap(g => (g.items || []).map(p => p.path)))];
  if (!paths.length) return '';
  const names = paths.slice(0, max).join(', ') + (paths.length > max ? ` and ${paths.length - max} more` : '');
  return `${paths.length} wiki page${paths.length === 1 ? ' links' : 's link'} these documents: ${names}. Their links will open nothing.`;
}

export default { askReference, followJob, keepWorkspaceFile, keepUpload, addReferenceFile, rebuildPageMap, wikiLinksOf, confirmDocDelete, linkedFromNote, linkingPagesNote, referenceOptions };
