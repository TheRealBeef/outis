import { esc } from './escape.js';

const EXTS = {
  image: ['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp', 'avif'],
  video: ['mp4', 'm4v', 'mov', 'webm', 'mkv'],
  audio: ['mp3', 'm4a', 'ogg', 'oga', 'opus', 'wav', 'flac'],
};
const REF = String.raw`(?:(?:sandbox:)?/workspace/|(?:gallery|wiki):)[^\n<>()]*(?:\([^\n<>()]*\)[^\n<>()]*)*`;
const ONE_RE = new RegExp(String.raw`!\[([^\]\n]*)\]\(\s*<?(${REF})>?\s*\)`, 'gi');
const ANY = String.raw`!\[[^\]\n]*\]\(\s*<?${REF}>?\s*\)`;
const RUN_RE = new RegExp(String.raw`${ANY}(?:[ \t]*\n?[ \t]*\n?[ \t]*${ANY})*`, 'gi');

/** 'image' | 'video' | 'audio' | '' of a reference (a gallery id has no name: picture). */
export function mediaKind(ref) {
  const r = String(ref || '').trim();
  if (/^gallery:/i.test(r)) return 'image';
  const ext = (r.match(/\.([a-z0-9]{2,5})$/i) || [])[1]?.toLowerCase();
  return Object.keys(EXTS).find(k => EXTS[k].includes(ext)) || '';
}

export function mediaUrl(ref) {
  const sid = window.sessionModule?.getCurrentSessionId?.() || '';
  return `/api/workspace/files/media?ref=${encodeURIComponent(String(ref || '').trim())}${sid ? `&session_id=${encodeURIComponent(sid)}` : ''}`;
}

function itemHtml({ ref, name, kind = mediaKind(ref) }) {
  const label = name || String(ref).split('/').pop();
  if (!kind) return `<span class="chat-media-file">${esc(label)}</span>`;
  const src = esc(mediaUrl(ref));
  const data = ` data-media-ref="${esc(ref)}" data-media-kind="${kind}" data-media-name="${esc(label)}"`;
  if (kind === 'audio') return `<span class="chat-media-audio"${data}><audio controls preload="metadata" src="${src}" aria-label="${esc(label)}"></audio></span>`;
  if (kind === 'video') return `<span class="chat-media-item"${data}><video controls playsinline preload="metadata" src="${src}" aria-label="${esc(label)}"></video></span>`;
  return `<button type="button" class="chat-media-item"${data} title="${esc(label)}" aria-label="Open ${esc(label)}"><img src="${src}" alt="${esc(label)}" loading="lazy" decoding="async"></button>`;
}

/** items [{ref, name}] -> one picture, or a strip with a count. */
export function mediaSetHtml(items) {
  if (!items.length) return '';
  const many = items.length > 1;
  const caption = !many && items[0].caption ? `<span class="chat-media-caption">${esc(items[0].caption)}</span>` : '';
  return `<span class="chat-media${many ? ' chat-media-many' : ''}"${many ? ` role="group" aria-label="${items.length} files"` : ''}>`
    + `<span class="chat-media-row">${items.map(itemHtml).join('')}</span>${caption}</span>`;
}

/** Replace media embeds in Markdown text; `keep(html)` returns the placeholder the renderer puts back last. */
export function replaceMediaEmbeds(text, keep) {
  if (!/!\[[^\]\n]*\]\(\s*<?(?:(?:sandbox:)?\/workspace\/|gallery:|wiki:)/i.test(text)) return text;
  return text.replace(RUN_RE, (run) => {
    const items = [...run.matchAll(ONE_RE)].map(m => ({ ref: m[2].trim(), name: m[1].trim(), caption: m[1].trim() }));
    return keep(mediaSetHtml(items));
  });
}

/** Files a tool returned (`ev.media`), for its card; '' when none can be shown. */
export function toolMediaHtml(ev) {
  const list = (Array.isArray(ev?.media) ? ev.media : []).filter(m => m && m.path && mediaKind(m.path));
  if (!list.length) return '';
  const word = list.every(m => m.kind === 'image') ? (list.length === 1 ? 'Image' : 'Images') : 'Media';
  return `<details class="agent-tool-output" open><summary>${word}${list.length > 1 ? ` (${list.length})` : ''}</summary>`
    + `${mediaSetHtml(list.map(m => ({ ref: m.path, name: m.name })))}</details>`;
}

/** {items, index} of the set a clicked picture belongs to: its tool card's files, else all shown in the message. */
export function mediaSetOf(hit) {
  const scope = hit.closest('.agent-tool-output') || hit.closest('.msg') || hit.closest('.chat-media');
  const card = scope.classList.contains('agent-tool-output');
  const all = [...scope.querySelectorAll('.chat-media-item[data-media-ref]')].filter(n => card || !n.closest('.agent-tool-output'));
  return { index: all.indexOf(hit), items: all.map(n => ({ url: mediaUrl(n.dataset.mediaRef), name: n.dataset.mediaName,
    origin: 'chat', mime: n.dataset.mediaKind === 'video' ? 'video/mp4' : '' })) };
}

if (typeof document !== 'undefined') {
  document.addEventListener('error', (e) => {
    const n = e.target;
    const box = n instanceof Element && n.matches?.('img, video, audio') ? n.closest('[data-media-ref]') : null;
    if (!box || box.classList.contains('chat-media-gone')) return;
    if (n.tagName === 'IMG' && /^gallery:/i.test(box.dataset.mediaRef) && box.dataset.mediaKind === 'image') {
      box.outerHTML = itemHtml({ ref: box.dataset.mediaRef, name: box.dataset.mediaName, kind: 'video' });
      return;
    }
    box.classList.add('chat-media-gone');
    box.closest('.chat-media')?.querySelector('.chat-media-caption')?.remove();
    box.removeAttribute('data-media-ref');
    if (box.tagName === 'BUTTON') box.disabled = true;
    box.textContent = `${box.dataset.mediaName || 'File'}: not available`;
  }, true);
}
