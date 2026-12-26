import { esc } from '../ui/widgets/escape.js';

const RENDERER = '../chat/renderer.js?v=20261027b9';

function _clean(items) {
  return (Array.isArray(items) ? items : []).filter(p => p && typeof p.url === 'string' && p.url && !p.missing);
}

/** Placeholder for a message's pictures ('' when none). */
export function picturesHtml(items) {
  const list = _clean(items);
  if (!list.length) return '';
  return `<div class="msg-pictures" data-pictures="${esc(JSON.stringify(list))}" aria-label="${list.length === 1 ? 'Picture' : 'Pictures'}"></div>`;
}

/** One card per picture into ``box``. */
export async function appendPictures(box, items) {
  const list = _clean(items);
  if (!box || !list.length) return 0;
  const mod = await import(RENDERER);
  const build = mod.buildImageBubble || mod.default?.buildImageBubble;
  if (!build) return 0;
  for (const p of list) {
    const card = build(p.url, p.alt || '', p.model || '', p.size || '', '', p.kind === 'gallery' ? p.id : '', false,
      { record: true });
    card.classList.add('msg-picture');
    box.appendChild(card);
  }
  return list.length;
}

/** Fill every not yet drawn placeholder under ``root``. */
export function hydratePictures(root = document) {
  const boxes = Array.from(root.querySelectorAll?.('.msg-pictures:not([data-drawn])') || []);
  for (const box of boxes) {
    box.dataset.drawn = '1';
    let items = [];
    try { items = JSON.parse(box.dataset.pictures || '[]'); } catch { items = []; }
    appendPictures(box, items).catch(() => { box.textContent = 'Pictures not available.'; });
  }
  return boxes.length;
}

export default { picturesHtml, appendPictures, hydratePictures };
