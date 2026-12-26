/** "Move to album" picker shared by the Gallery (tile menu, bulk Actions, detail) and the chat image menu. User
 * albums only (built-in albums follow the files). An image sits in one user album at a time: moving it to
 * another takes it out of the old one. */

import { styledDialog } from '../ui/widgets/ui.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

const NEW_ICON = icon('folder-plus', { size: 14 });
const ALBUM_ICON = icon('layout-grid', { size: 14 });

async function _userAlbums() {
  const data = await apiJson('/api/gallery/albums', { fallback: 'Could not load the albums' });
  return (data.albums || []).filter(a => !a.builtin);
}

/** Album id picked (a new one made on the spot), or null. opts: title, current (album id to mark). */
export async function pickAlbum({ title = 'Move to album', current = null } = {}) {
  let albums = [];
  try { albums = await _userAlbums(); } catch (e) { window.uiModule?.showError?.(e.message || 'Could not load the albums'); return null; }
  const dlg = styledDialog({ id: 'gallery-album-picker', title, closeButton: true, portal: true, className: 'gallery-album-picker' });
  const rows = albums.map(a => `<div class="dropdown-item-compact gallery-album-pick-row" role="button" tabindex="0" data-album="${_esc(a.id)}"${a.id === current ? ' aria-current="true"' : ''}>
      <span class="dropdown-icon">${ALBUM_ICON}</span><span>${_esc(a.name)}</span><span class="gallery-album-count">${a.count}${a.id === current ? ' · here now' : ''}</span></div>`).join('');
  dlg.body.innerHTML = `${rows || '<p class="memory-desc">No albums yet. Name a new one.</p>'}
    <div class="gallery-album-pick-new">
      <input type="text" class="styled-prompt-input" maxlength="120" placeholder="New album name" aria-label="New album name">
      <button type="button" class="confirm-btn confirm-btn-secondary">${NEW_ICON}<span>New album</span></button>
    </div>`;
  const input = dlg.body.querySelector('.gallery-album-pick-new input');
  const make = async () => {
    const name = (input.value || '').trim();
    if (!name) { input.focus(); return; }
    try {
      const out = await apiJson('/api/gallery/albums', { body: { name }, fallback: 'Could not make the album' });
      dlg.close(out.id || null);
    } catch (e) { window.uiModule?.showError?.(e.message || 'Could not make the album'); }
  };
  dlg.body.querySelector('.gallery-album-pick-new button').addEventListener('click', make);
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); make(); } });
  dlg.body.querySelectorAll('.gallery-album-pick-row').forEach(row => {
    const pick = () => dlg.close(row.dataset.album);
    row.addEventListener('click', pick);
    row.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(); } });
  });
  if (!albums.length) requestAnimationFrame(() => input.focus());
  return dlg.done;
}

/** Pick an album and move `ids` into it (out of any other); toast. Resolves {albumId, count} or null. */
export async function addToAlbum(ids, { current = null } = {}) {
  const list = [...new Set((ids || []).filter(Boolean).map(String))];
  if (!list.length) return null;
  const albumId = await pickAlbum({ title: list.length > 1 ? `Move ${list.length} images to album` : 'Move to album', current });
  if (!albumId) return null;
  try {
    const out = await apiJson(`/api/gallery/albums/${encodeURIComponent(albumId)}/add`, { body: { image_ids: list }, fallback: 'Could not move to the album' });
    const n = out.count ?? 0;
    window.uiModule?.showToast?.(n ? `Moved ${n} image${n === 1 ? '' : 's'} to the album` : 'Already in that album');
    window.dispatchEvent(new CustomEvent('gallery-albums-changed'));
    return { albumId, count: n };
  } catch (e) {
    window.uiModule?.showError?.(e.message || 'Could not move to the album');
    return null;
  }
}

export default { pickAlbum, addToAlbum };
