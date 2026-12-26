import { styledDialog, showToast } from '../ui/widgets/ui.js?v=20261027b9';
import { emptyHtml, errorHtml, friendlyError } from '../ui/widgets/panelStates.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

export const WIKI_IMAGE_ICON = icon('images', { size: 13 });
export const WIKI_PAGE_ICON = icon('file-text', { size: 14 });

function _ui() { return window.uiModule || {}; }
function _error(msg) { try { (_ui().showError || _ui().showToast)?.(msg); } catch (_) { /* no toast */ } }

/** Small modal {box, body, foot, close(result)}; `done` resolves result or null. */
export function wikiDialog({ title, className = '' }) {
  return styledDialog({
    title, className, closeButton: true, portal: true, titleTag: 'strong',
    classes: {
      overlay: 'wiki-dialog-overlay', box: 'wiki-dialog', head: 'wiki-dialog-head',
      title: 'wiki-dialog-title', close: 'wiki-dialog-close doc-action-icon-btn',
      body: 'wiki-dialog-body', foot: 'wiki-dialog-foot',
    },
  });
}

/** Pick wiki page. Resolves {path, title} or null. */
export function pickPage({ title = 'Insert into wiki page' } = {}) {
  const dlg = wikiDialog({ title, className: 'wiki-page-picker' });
  dlg.body.innerHTML = `
    <input type="search" class="wiki-dialog-input wiki-page-search" placeholder="Search pages" aria-label="Search pages" spellcheck="false">
    <ul class="wiki-page-list" role="listbox" aria-label="Pages"></ul>`;
  dlg.foot.innerHTML = '<span class="wiki-dialog-hint">A copy goes into the page\'s attachments folder, embedded at the end of the page.</span>';
  const input = dlg.body.querySelector('.wiki-page-search');
  const list = dlg.body.querySelector('.wiki-page-list');
  let seq = 0;
  const load = async () => {
    const mine = ++seq;
    let items = [];
    try {
      items = (await apiJson('/api/vault/search?' + new URLSearchParams({ q: input.value.trim(), limit: '40' }))).items || [];
    } catch (err) { if (mine === seq) list.innerHTML = `<li class="lib-empty-row">${errorHtml({ text: friendlyError(err, "Couldn't load the pages."), compact: true })}</li>`; return; }
    if (mine !== seq) return;
    list.innerHTML = items.length ? items.map(p => `
      <li><button type="button" class="wiki-page-item" role="option" data-path="${_esc(p.path)}" data-title="${_esc(p.title)}">
        ${WIKI_PAGE_ICON}<span class="wiki-page-item-title">${_esc(p.title)}</span>
        <span class="wiki-page-item-path">${_esc(p.path.includes('/') ? p.path.slice(0, p.path.lastIndexOf('/')) : '')}</span>
      </button></li>`).join('') : emptyHtml({ text: 'No pages match.', compact: true, li: true });
  };
  let t = null;
  input.addEventListener('input', () => { clearTimeout(t); t = setTimeout(load, 180); });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); list.querySelector('.wiki-page-item')?.click(); }
  });
  list.addEventListener('click', (e) => {
    const b = e.target.closest('.wiki-page-item');
    if (b) dlg.close({ path: b.dataset.path, title: b.dataset.title });
  });
  load();
  requestAnimationFrame(() => input.focus());
  return dlg.done;
}

/** Copy Gallery image into wiki (and `page`); `forPage` = the note it is for (copy in its attachments folder). */
export async function copyToWiki(imageId, page = null, forPage = null) {
  return apiJson('/api/vault/gallery/insert', { method: 'POST', body: { image_id: imageId, page, for_page: forPage || null } });
}

/** Insert into wiki page: pick, copy, embed. */
export async function insertIntoWiki(img, { onDone, onOpenPage } = {}) {
  const page = await pickPage();
  if (!page) return null;
  try {
    const out = await copyToWiki(img.id, page.path);
    img.vault_path = out.path;
    try {
      _ui().showToast?.(`Added to ${page.title}`, {
        action: 'Open page',
        onAction: () => { onOpenPage?.(); window.libraryModule?.openPage?.(page.path); },
        replay: { kind: 'open-page', args: { path: page.path } },
      });
    } catch (_) { showToast(`Added to ${page.title}`); }
    onDone?.(out);
    return out;
  } catch (err) {
    _error(err.message || 'Could not add the image to the page');
    return null;
  }
}

/** Detail view wiki section: location, using pages. */
export async function renderUsage(section, img, { onOpenPage } = {}) {
  if (!section) return;
  if (!img.vault_path) { section.hidden = true; return; }
  section.hidden = false;
  section.innerHTML = `<label>In the wiki</label><div class="gallery-wiki-path">${_esc(img.vault_path)}</div><div class="gallery-wiki-used"></div>`;
  const used = section.querySelector('.gallery-wiki-used');
  let pages = [];
  try { pages = (await apiJson('/api/vault/gallery/usage?' + new URLSearchParams({ image_id: img.id }))).pages || []; } catch (_) { pages = []; }
  if (!section.isConnected) return;
  used.innerHTML = pages.length
    ? `<span class="gallery-wiki-used-label">Used in</span>${pages.map(p => `<button type="button" class="gallery-ai-chip gallery-wiki-page" data-path="${_esc(p.path)}" title="${_esc(p.path)}">${_esc(p.title)}</button>`).join('')}`
    : '<span class="gallery-wiki-used-label">Not used on any page yet</span>';
  used.addEventListener('click', (e) => {
    const b = e.target.closest('.gallery-wiki-page');
    if (!b) return;
    onOpenPage?.();
    window.libraryModule?.openPage?.(b.dataset.path);
  });
}

/** Gallery picker. Insert (images, videos): resolves ![[...]] inner text or null; forPage = the note it goes in.
 *  `choose`: images only, nothing copied, resolves {id}; the foot uploads a new one. */
export async function pickGalleryImage({ forPage = '', choose = false, title = 'Insert image or video from the Gallery' } = {}) {
  const dlg = wikiDialog({ title, className: 'wiki-image-picker' });
  dlg.body.innerHTML = `
    <input type="search" class="wiki-dialog-input wiki-image-search" placeholder="Search the Gallery" aria-label="Search the Gallery" spellcheck="false">
    <div class="wiki-image-grid" role="listbox" aria-label="Gallery images and videos"></div>`;
  const input = dlg.body.querySelector('.wiki-image-search');
  const grid = dlg.body.querySelector('.wiki-image-grid');
  let seq = 0;
  const load = async () => {
    const mine = ++seq;
    const params = new URLSearchParams({ limit: '60', offset: '0', sort: 'recent' });
    if (input.value.trim()) params.set('search', input.value.trim());
    let items = [];
    try { items = (await apiJson('/api/gallery/library?' + params)).items || []; } catch (err) {
      if (mine === seq) grid.innerHTML = errorHtml({ text: friendlyError(err, "Couldn't load the images."), compact: true });
      return;
    }
    if (mine !== seq) return;
    const isVideo = (i) => /\.(mp4|webm|mov|m4v|mkv)$/i.test(i.filename || i.vault_path || '');
    if (choose) items = items.filter(i => !isVideo(i));
    grid.innerHTML = items.length ? items.map(i => `
      <button type="button" class="wiki-image-item" role="option" data-id="${_esc(i.id)}" title="${_esc(i.prompt || i.filename || '')}">
        ${isVideo(i)
          ? `<video src="${_esc(i.url)}" preload="metadata" muted playsinline aria-label="${_esc(i.prompt || i.filename || '')}"></video>
             <span class="gallery-card-play" aria-hidden="true">${icon('play-filled', { size: 14 })}</span>`
          : `<img src="${_esc(i.url)}" alt="${_esc(i.prompt || i.filename || '')}" loading="lazy">`}
      </button>`).join('') : emptyHtml({ text: 'No images or videos.', compact: true });
  };
  if (choose) {
    dlg.foot.innerHTML = `<label class="memory-toolbar-btn">${icon('upload', { size: 13 })}<span>Upload</span><input type="file" accept="image/*" hidden></label>`;
    dlg.foot.querySelector('input').addEventListener('change', async (e) => {
      const file = e.target.files?.[0];
      if (!file) return;
      const form = new FormData();
      form.append('file', file);
      try { dlg.close({ id: (await apiJson('/api/gallery/upload', { method: 'POST', form })).id }); }
      catch (err) { _error(friendlyError(err, "Couldn't upload the picture.")); e.target.value = ''; }
    });
  }
  let t = null;
  input.addEventListener('input', () => { clearTimeout(t); t = setTimeout(load, 200); });
  grid.addEventListener('click', async (e) => {
    const b = e.target.closest('.wiki-image-item');
    if (!b || b.disabled) return;
    if (choose) { dlg.close({ id: b.dataset.id }); return; }
    grid.querySelectorAll('.wiki-image-item').forEach(x => { x.disabled = true; });
    try {
      const out = await copyToWiki(b.dataset.id, null, forPage);
      dlg.close(out.embed);
    } catch (err) {
      _error(err.message || 'Could not insert the file');
      grid.querySelectorAll('.wiki-image-item').forEach(x => { x.disabled = false; });
    }
  });
  load();
  requestAnimationFrame(() => input.focus());
  return dlg.done;
}

const wikiGallery = { wikiDialog, pickPage, copyToWiki, insertIntoWiki, renderUsage, pickGalleryImage };
if (typeof window !== 'undefined') window.wikiGallery = wikiGallery;
export default wikiGallery;
