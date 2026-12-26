import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { esc } from '../ui/widgets/escape.js';

export const WIKI_ALBUM_ID = 'builtin:wiki';

const _enc = encodeURIComponent;

function _pagesHtml(pages) {
  if (!pages?.length) return '';
  return `<span class="gallery-copies-pages"> used on ${pages.map(p => `<a href="#" data-page="${esc(p.path)}">${esc(p.title)}</a>`).join(', ')}</span>`;
}

function _row(cp, note) {
  return `<li class="gallery-copies-row" data-path="${esc(cp.path || '')}"><code>${esc(cp.path || '')}</code>${cp.this ? ' <span class="gallery-copies-tag">this one</span>' : ''}${_pagesHtml(cp.pages)}${note ? ` <span class="gallery-copies-tag">${esc(note)}</span>` : ''}</li>`;
}

/** Ask how to delete ``img``. Resolves {copies: 'all'|'this'} or null (cancelled / refused). No dialog when the
 *  image has no copies and no page uses it (Trash + Undo is enough). */
export async function askDelete(img, { wiki = false } = {}) {
  let info;
  try {
    info = await apiJson(`${window.location.origin}/api/gallery/${_enc(img.id)}/copies`, { fallback: 'Could not check the copies' });
  } catch (e) {
    uiModule.showError(e.message || 'Could not check the copies');
    return null;
  }
  const copies = info.copies || [];
  const me = copies[0] || { pages: [] };
  if (me.linked && !wiki) {
    const names = me.pages.map(p => p.title).join(', ');
    uiModule.showError(`Used on wiki page${me.pages.length > 1 ? 's' : ''} ${names}: a wiki entry. Delete it from the Wiki album.`);
    return null;
  }
  const others = copies.slice(1);
  const gone = others.filter(c => wiki || !c.linked);
  const kept = others.filter(c => !wiki && c.linked);
  if (!others.length && !me.linked) return { copies: 'all' };
  const body = document.createElement('div');
  body.className = 'gallery-copies';
  let html = '';
  if (me.linked) html += `<p>Wiki pages use this image; they will show a missing image.</p>`;
  if (others.length) html += `<p>${others.length + 1} identical copies of this file are in the wiki.</p>`;
  html += `<ul class="gallery-copies-list">${[me, ...gone].map(c => _row(c, '')).join('')}</ul>`;
  if (kept.length) {
    html += `<p>Kept: wiki pages use ${kept.length > 1 ? 'these copies' : 'this copy'}. Delete ${kept.length > 1 ? 'them' : 'it'} from the Wiki album.</p>`;
    html += `<ul class="gallery-copies-list gallery-copies-kept">${kept.map(c => _row(c, 'kept')).join('')}</ul>`;
  }
  body.innerHTML = html;
  body.addEventListener('click', (e) => {
    const a = e.target.closest('a[data-page]');
    if (!a) return;
    e.preventDefault();
    window.libraryModule?.openPage?.(a.dataset.page);
  });
  const n = gone.length + 1;
  const buttons = [{ label: 'Cancel', value: null, id: 'gallery-copies-cancel' }];
  if (gone.length) buttons.push({ label: 'Only this one', value: 'this', id: 'gallery-copies-this' });
  buttons.push({ label: n > 1 ? `Move all ${n} copies to Trash` : 'Move to Trash', value: 'all', kind: 'danger', id: 'gallery-copies-all' });
  const dlg = uiModule.styledDialog({
    id: 'gallery-copies-dialog', title: 'Move to Trash', className: 'gallery-copies-box', body, buttons, dismissValue: null,
    focus: '#gallery-copies-cancel',
  });
  const mode = await dlg.done;
  return mode ? { copies: mode } : null;
}

/** Bulk delete in the Wiki album: name the pages that use the images first. Resolves true to go on. */
export async function askBulkWiki(ids) {
  const pages = new Map();
  for (const id of ids) {
    try {
      const info = await apiJson(`${window.location.origin}/api/gallery/${_enc(id)}/copies`, { fallback: 'Could not check the copies' });
      for (const c of info.copies || []) for (const p of c.pages || []) pages.set(p.path, p.title);
    } catch (_) { /* the delete reports it */ }
  }
  if (!pages.size) return true;
  const names = [...pages.values()];
  const shown = names.slice(0, 8).join(', ') + (names.length > 8 ? ` and ${names.length - 8} more` : '');
  return uiModule.styledConfirm(`Wiki pages use these images: ${shown}. They will show a missing image.`,
    { title: 'Move to Trash', confirmText: 'Move to Trash', danger: true });
}

/** DELETE with the chosen mode; resolves the server reply or false. */
export async function deleteImage(id, { copies = 'all', wiki = false } = {}) {
  try {
    return await apiJson(`${window.location.origin}/api/gallery/${_enc(id)}`, {
      method: 'DELETE', query: { copies, wiki: wiki ? 'true' : '' }, fallback: 'Could not move the photo to Trash',
    });
  } catch (e) {
    if (e?.status === 409) uiModule.showError(e.message);
    else console.error('Gallery delete error:', e);
    return false;
  }
}

/** Every Trash token in a delete reply (one per file moved). */
export function tokensOf(reply) {
  if (!reply) return [];
  return reply.trash_tokens?.length ? reply.trash_tokens : (reply.trash_token ? [reply.trash_token] : []);
}
