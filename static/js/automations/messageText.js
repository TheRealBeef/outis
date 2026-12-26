// Automation messages (send_user) and their replies as HTML. Escapes everything (no HTML from the message), small
// markdown subset, links shown as their real address: [text](url) -> "text (url)" with only the URL clickable,
// bare URLs clickable, http / https only.

import { safeUrl, WEB } from '../ui/widgets/safeUrl.js';

const _ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => _ESC[c]);

/** Absolute http(s) URL as written, else null. */
function webUrl(raw) {
  const u = String(raw || '').trim();
  if (!/^https?:\/\/[^\s<>"']+$/i.test(u)) return null;
  return safeUrl(u, { allow: WEB }) || null;
}

function _anchor(url) {
  return `<a class="automsg-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(url)}</a>`;
}

function _emphasis(escaped) {
  return escaped
    .replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
    .replace(/__([^_\n]+)__/g, '<strong>$1</strong>')
    .replace(/(^|[^\w*])\*([^*\s][^*\n]*?)\*(?!\w)/g, '$1<em>$2</em>')
    .replace(/(^|[^\w])_([^_\s][^_\n]*?)_(?!\w)/g, '$1<em>$2</em>');
}

const _LINK = /(!?)\[([^\]\n]*)\]\(\s*<?([^\s()<>]*(?:\([^\s()<>]*\)[^\s()<>]*)*)>?(?:\s+"[^"\n]*")?\s*\)/y;
const _AUTO = /<(https?:\/\/[^\s<>]+)>/y;
const _BARE = /https?:\/\/[^\s<>"'`]+/y;
const _CODE = /`([^`\n]+)`/y;

/** Trailing punctuation and an unmatched ")" are not part of a bare URL. */
function _trimBare(u) {
  let url = u;
  for (;;) {
    const last = url.slice(-1);
    if (/[.,;:!?'"*_]/.test(last)) { url = url.slice(0, -1); continue; }
    if (last === ')' && (url.match(/\(/g) || []).length < (url.match(/\)/g) || []).length) { url = url.slice(0, -1); continue; }
    return url;
  }
}

/** One line of inline markdown -> HTML. */
export function inlineHtml(line) {
  const s = String(line || '');
  let out = '';
  let text = '';
  const flush = () => { out += _emphasis(esc(text)); text = ''; };
  let i = 0;
  while (i < s.length) {
    const ch = s[i];
    let m;
    if (ch === '`') {
      _CODE.lastIndex = i;
      if ((m = _CODE.exec(s))) { flush(); out += `<code>${esc(m[1])}</code>`; i = _CODE.lastIndex; continue; }
    }
    if (ch === '[' || (ch === '!' && s[i + 1] === '[')) {
      _LINK.lastIndex = i;
      if ((m = _LINK.exec(s))) {
        flush();
        const label = m[2].trim();
        const url = webUrl(m[3]);
        const shown = m[1] ? (label ? `Image: ${label}` : 'Image') : label;
        if (url) out += (shown && shown !== url ? `${_emphasis(esc(shown))} (${_anchor(url)})` : _anchor(url));
        else out += _emphasis(esc(shown ? `${shown} (${m[3]})` : m[3]));
        i = _LINK.lastIndex;
        continue;
      }
    }
    if (ch === '<') {
      _AUTO.lastIndex = i;
      if ((m = _AUTO.exec(s)) && webUrl(m[1])) { flush(); out += _anchor(m[1]); i = _AUTO.lastIndex; continue; }
    }
    if ((ch === 'h' || ch === 'H') && !/[\w/]/.test(s[i - 1] || '')) {
      _BARE.lastIndex = i;
      if ((m = _BARE.exec(s))) {
        const url = _trimBare(m[0]);
        if (webUrl(url)) { flush(); out += _anchor(url); i += url.length; continue; }
      }
    }
    text += ch;
    i += 1;
  }
  flush();
  return out;
}

/** Message markdown -> HTML (headings, lists, quotes, code blocks, paragraphs). */
export function messageHtml(text) {
  const lines = String(text || '').replace(/\r\n?/g, '\n').split('\n');
  const out = [];
  let para = [];
  let list = null;
  const endPara = () => { if (para.length) { out.push(`<p>${para.map(inlineHtml).join('<br>')}</p>`); para = []; } };
  const endList = () => { if (list) { out.push(`<${list.tag}>${list.items.map(t => `<li>${inlineHtml(t)}</li>`).join('')}</${list.tag}>`); list = null; } };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const fence = line.match(/^\s*(```|~~~)/);
    if (fence) {
      endPara(); endList();
      const body = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith(fence[1])) { body.push(lines[i]); i += 1; }
      out.push(`<pre><code>${esc(body.join('\n'))}</code></pre>`);
      continue;
    }
    if (!line.trim()) { endPara(); endList(); continue; }
    let m = line.match(/^\s{0,3}(#{1,6})\s+(.*)$/);
    if (m) { endPara(); endList(); out.push(`<h${Math.min(6, m[1].length + 2)}>${inlineHtml(m[2])}</h${Math.min(6, m[1].length + 2)}>`); continue; }
    m = line.match(/^\s*([-*+]|\d+[.)])\s+(.*)$/);
    if (m) {
      endPara();
      const tag = /\d/.test(m[1]) ? 'ol' : 'ul';
      if (list && list.tag !== tag) endList();
      if (!list) list = { tag, items: [] };
      list.items.push(m[2]);
      continue;
    }
    m = line.match(/^\s*>\s?(.*)$/);
    if (m) { endPara(); endList(); out.push(`<blockquote>${inlineHtml(m[1])}</blockquote>`); continue; }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { endPara(); endList(); out.push('<hr>'); continue; }
    if (list && /^\s{2,}\S/.test(line)) { list.items[list.items.length - 1] += ` ${line.trim()}`; continue; }
    endList();
    para.push(line);
  }
  endPara(); endList();
  return out.join('');
}

export default { messageHtml, inlineHtml };
