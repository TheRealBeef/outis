/** One Markdown block: its kind, the text around it, drawing it. */

import { mdToHtml, renderMermaid, renderMath } from './markdown.js';
import { esc as _esc } from './escape.js';

const CONTEXT_CHARS = 3000;

/** Kind of a fenced block from its language. */
export function fenceKind(lang) {
  const l = String(lang || '').toLowerCase();
  return l === 'mermaid' ? 'mermaid' : l === 'svg' ? 'svg' : l === 'query' ? 'query' : 'code';
}

/** Text window around [from, to) for agent. */
export function contextAround(md, from, to, chars = CONTEXT_CHARS) {
  const text = String(md ?? '');
  const half = Math.floor(chars / 2);
  const a = Math.max(0, from - half);
  const b = Math.min(text.length, to + half);
  return (a > 0 ? '…' : '') + text.slice(a, from) + '[THE BLOCK]' + text.slice(to, b) + (b < text.length ? '…' : '');
}

/** Draw block Markdown into `el` (Mermaid / math async); opts.links(html) may rewrite HTML. */
export function renderBlock(el, src, opts = {}) {
  let html = '';
  try { html = mdToHtml(String(src ?? ''), { shortcodes: false }); } catch (_) { html = `<pre>${_esc(src)}</pre>`; }
  if (typeof opts.links === 'function') html = opts.links(html);
  el.innerHTML = html;
  el.querySelectorAll('.run-code, .edit-code').forEach(b => b.remove());
  if (window.hljs) el.querySelectorAll('pre code').forEach((b) => { try { window.hljs.highlightElement(b); } catch (_) { /* plain */ } });
  renderMermaid(el);
  renderMath(el);
  return el;
}
