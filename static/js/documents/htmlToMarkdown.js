import { safeUrl, LINK_OR_PATH, IMAGE_OR_PATH } from '../ui/widgets/safeUrl.js';

const BLOCK = new Set(['p', 'div', 'section', 'article', 'header', 'footer', 'figure', 'figcaption',
  'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'blockquote', 'pre', 'table', 'hr']);

// Text never becomes live HTML / Markdown: entities, escaped punctuation, line-leading markers escaped in
// escapeLeads().
function escapeText(text) {
  return text
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/([\\`*_[\]|~])/g, '\\$1');
}

// Line-start markers that would become heading / quote / list / setext.
function escapeLeads(text) {
  return text.split('\n').map(line => line
    .replace(/^(\s*)([#>+=-])/, '$1\\$2')
    .replace(/^(\s*\d+)([.)])(\s|$)/, '$1\\$2$3')).join('\n');
}


function mdUrl(url) {
  const v = url.replace(/</g, '%3C').replace(/>/g, '%3E');
  return /[\s()]/.test(v) ? `<${v}>` : v;
}

function longestRun(text, ch) {
  let best = 0;
  for (const m of text.matchAll(new RegExp(`\\${ch}+`, 'g'))) best = Math.max(best, m[0].length);
  return best;
}

function inline(node) {
  let out = '';
  for (const child of node.childNodes) out += inlineNode(child);
  return out;
}

function wrap(mark, inner) {
  const trimmed = inner.trim();
  if (!trimmed) return inner;
  const lead = inner.match(/^\s*/)[0];
  const tail = inner.match(/\s*$/)[0];
  return `${lead}${mark}${trimmed}${mark}${tail}`;
}

function inlineNode(node) {
  if (node.nodeType === 3) return escapeText(node.textContent.replace(/\s+/g, ' '));
  if (node.nodeType !== 1) return '';
  const tag = node.tagName.toLowerCase();
  switch (tag) {
    case 'br': return '  \n';
    case 'strong': case 'b': return wrap('**', inline(node));
    case 'em': case 'i': return wrap('*', inline(node));
    case 's': case 'del': case 'strike': return wrap('~~', inline(node));
    case 'code': {
      const text = node.textContent;
      const fence = '`'.repeat(longestRun(text, '`') + 1);
      const pad = (text.startsWith('`') || text.endsWith('`')) ? ' ' : '';
      return `${fence}${pad}${text}${pad}${fence}`;
    }
    case 'a': {
      const href = safeUrl(node.getAttribute('href'), { allow: LINK_OR_PATH });
      const label = inline(node).trim() || escapeText(href);
      return href ? `[${label}](${mdUrl(href)})` : label;
    }
    case 'img': {
      const src = safeUrl(node.getAttribute('src'), { allow: IMAGE_OR_PATH });
      const alt = escapeText((node.getAttribute('alt') || '').replace(/[[\]]/g, ''));
      return src ? `![${alt}](${mdUrl(src)})` : '';
    }
    default:
      if (BLOCK.has(tag)) return '\n' + block(node).trim() + '\n';
      return inline(node);
  }
}

function listBlock(node, depth) {
  const ordered = node.tagName.toLowerCase() === 'ol';
  const checklist = node.classList && node.classList.contains('rich-checklist');
  let n = Number(node.getAttribute('start') || 1);
  const lines = [];
  for (const li of node.children) {
    if (li.tagName.toLowerCase() !== 'li') continue;
    let marker = ordered ? `${n++}.` : '-';
    if (checklist) marker = `- [${li.getAttribute('data-checked') === 'true' ? 'x' : ' '}]`;
    const indent = '  '.repeat(depth);
    let text = '';
    const nested = [];
    for (const child of li.childNodes) {
      const tag = child.nodeType === 1 ? child.tagName.toLowerCase() : '';
      if (tag === 'ul' || tag === 'ol') nested.push(listBlock(child, depth + 1));
      else if (tag === 'p') text += inline(child) + ' ';
      else text += inlineNode(child);
    }
    lines.push(`${indent}${marker} ${text.trim()}`);
    nested.forEach(sub => lines.push(sub));
  }
  return lines.join('\n');
}

function tableBlock(node) {
  const rows = [...node.querySelectorAll('tr')].map(tr =>
    [...tr.children].map(cell => inline(cell).trim().replace(/\n+/g, ' ')));  // `|` already escaped
  if (!rows.length) return '';
  const width = Math.max(...rows.map(r => r.length));
  const pad = r => r.concat(Array(width - r.length).fill(''));
  const head = pad(rows[0]);
  const out = [`| ${head.join(' | ')} |`, `| ${head.map(() => '---').join(' | ')} |`];
  rows.slice(1).forEach(r => out.push(`| ${pad(r).join(' | ')} |`));
  return out.join('\n');
}

function blockNode(node) {
  if (node.nodeType === 3) {
    const text = node.textContent.replace(/\s+/g, ' ');
    return text.trim() ? escapeLeads(escapeText(text).trim()) : '';
  }
  if (node.nodeType !== 1) return '';
  const tag = node.tagName.toLowerCase();
  if (/^h[1-6]$/.test(tag)) return `${'#'.repeat(Number(tag[1]))} ${inline(node).trim()}`;
  if (tag === 'p') return escapeLeads(inline(node).trim());
  if (tag === 'ul' || tag === 'ol') return listBlock(node, 0);
  if (tag === 'blockquote') return block(node).trim().split('\n').map(l => `> ${l}`.trimEnd()).join('\n');
  if (tag === 'pre') {
    const text = node.textContent.replace(/\n$/, '');
    const fence = '`'.repeat(Math.max(3, longestRun(text, '`') + 1));
    return `${fence}\n${text}\n${fence}`;
  }
  if (tag === 'table') return tableBlock(node);
  if (tag === 'hr') return '---';
  if (tag === 'br') return '';
  if (tag === 'style' || tag === 'script') return '';
  if (BLOCK.has(tag) || tag === 'body') return block(node).trim();
  return inlineNode(node).trim();
}

function block(node) {
  const parts = [];
  let run = '';
  const flush = () => { if (run.trim()) parts.push(escapeLeads(run.trim())); run = ''; };
  for (const child of node.childNodes) {
    const tag = child.nodeType === 1 ? child.tagName.toLowerCase() : '';
    if (child.nodeType === 1 && (BLOCK.has(tag) || tag === 'style' || tag === 'script')) {
      flush();
      const md = blockNode(child);
      if (md) parts.push(md);
    } else {
      run += inlineNode(child);
    }
  }
  flush();
  return parts.join('\n\n');
}

/** Convert rich-text HTML to Markdown. */
export function htmlToMarkdown(html) {
  const doc = new DOMParser().parseFromString(String(html || ''), 'text/html');
  return block(doc.body).replace(/\n{3,}/g, '\n\n').trim() + '\n';
}

export default { htmlToMarkdown };
