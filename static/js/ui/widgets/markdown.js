import uiModule from './ui.js?v=20261027b9';
import { splitTableRow } from './markdown/tableRow.js';

export const MD_TABLE_ROWS_SHOWN = 200;
const MD_TABLE_ROWS_SLACK = 50;
if (typeof document !== 'undefined') {
  document.addEventListener('click', (e) => {
    const btn = e.target instanceof Element ? e.target.closest('.md-table-more-btn') : null;
    if (!btn) return;
    const table = btn.previousElementSibling;
    if (table && table.tagName === 'TABLE') table.querySelectorAll('tbody.md-table-rest').forEach((b) => { b.hidden = false; });
    btn.remove();
  });
}
import { replaceEmojiShortcodes, hasEmojiShortcode } from './emojiShortcodes.js';
import { icon } from './icons.js';
import { safeUrl, WEB_RESOLVED, compactUrl, isDangerousUrl, isDangerousSrcset } from './safeUrl.js';
import { apiJson } from '../boot/http.js';
import Storage from '../boot/storage.js';
import { clamp } from './placement.js';
import { replaceMediaEmbeds } from './mediaRefs.js';
import { linkHost, installLinkReveal } from './linkReveal.js';

var escapeHtml = uiModule.esc;

const MERMAID_SRC = '/static/lib/mermaid.min.js';
const KATEX_SRC = '/static/lib/katex/katex.min.js';
const KATEX_CSS = '/static/lib/katex/katex.min.css';
const MATH_PENDING_CLASS = 'ody-math-pending';

// Unescape entities for KaTeX in one alternation, longest first. Chained .replace() would double-unescape.
const MATH_SOURCE_ENTITY_RE = /&amp;(?:lt|gt|amp|quot|#39);|&lt;|&gt;|&amp;/g;
const MATH_SOURCE_ENTITIES = {
  '&amp;lt;': '<',
  '&amp;gt;': '>',
  '&amp;amp;': '&',
  '&amp;quot;': '"',
  '&amp;#39;': "'",
  '&lt;': '<',
  '&gt;': '>',
  '&amp;': '&',
};

function decodeMathSource(text) {
  return String(text).replace(MATH_SOURCE_ENTITY_RE, (entity) => MATH_SOURCE_ENTITIES[entity]);
}

export const FENCE_SOURCE = '```[ \\t]*(\\w+)?[^\\n`]*\\n([\\s\\S]*?)```'
  + '|(?<=^|\\n)[ \\t]*~~~[ \\t]*(\\w+)?[^\\n]*\\n([\\s\\S]*?)\\n[ \\t]*~~~(?=[ \\t]*(?:\\r?\\n|$))';

let _mermaidPromise = null;
let _katexPromise = null;
let _mathFlushScheduled = false;

function _loadScript(src) {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = src;
    script.addEventListener('load', () => resolve(), { once: true });
    script.addEventListener('error', () => reject(new Error('Failed to load ' + src)), { once: true });
    document.head.appendChild(script);
  });
}

function _loadStylesheet(href) {
  return new Promise((resolve) => {
    const link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = href;
    link.addEventListener('load', () => resolve(), { once: true });
    link.addEventListener('error', () => resolve(), { once: true });
    document.head.appendChild(link);
  });
}

function _rgb(value, fallback) {
  try {
    const probe = document.createElement('span');
    probe.style.color = fallback;
    probe.style.color = value;
    probe.style.display = 'none';
    document.body.appendChild(probe);
    const out = getComputedStyle(probe).color;
    probe.remove();
    const m = /rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)/.exec(out || '');
    if (m) return [Number(m[1]), Number(m[2]), Number(m[3])];
  } catch (_) { /* no DOM */ }
  return null;
}

function _css([r, g, b]) { return `rgb(${Math.round(r)}, ${Math.round(g)}, ${Math.round(b)})`; }
function _mix(a, b, t) { return a.map((x, i) => x + (b[i] - x) * t); }

export function mermaidConfig() {
  const cfg = { startOnLoad: false, securityLevel: 'strict', theme: 'dark',  // Untrusted output, no callbacks / HTML labels
    htmlLabels: false, flowchart: { htmlLabels: false } };
  if (typeof document === 'undefined' || !document.body || typeof getComputedStyle !== 'function') return cfg;
  const css = getComputedStyle(document.documentElement);
  const tok = (name) => (css.getPropertyValue(name) || '').trim();
  const bg = _rgb(tok('--bg'), '#1e1e1e');
  const fg = _rgb(tok('--fg'), '#dddddd');
  if (!bg || !fg) return cfg;
  const border = _rgb(tok('--border'), '#555555') || _mix(bg, fg, 0.3);
  const accent = _rgb(tok('--red'), '#e06c75') || fg;
  return { ...cfg, theme: 'base', themeVariables: _mermaidThemeVariables(bg, fg, border, accent, "'Fira Code', monospace") };
}

function _mermaidThemeVariables(bg, fg, border, accent, fontFamily) {
  const dark = (0.2126 * bg[0] + 0.7152 * bg[1] + 0.0722 * bg[2]) < 128;
  const node = _mix(bg, fg, 0.08);
  return {
    darkMode: dark,
    fontFamily,
    background: _css(bg),
    primaryColor: _css(node),
    primaryTextColor: _css(fg),
    primaryBorderColor: _css(border),
    secondaryColor: _css(_mix(bg, accent, 0.16)),
    secondaryTextColor: _css(fg),
    secondaryBorderColor: _css(accent),
    tertiaryColor: _css(_mix(bg, fg, 0.04)),
    tertiaryTextColor: _css(fg),
    tertiaryBorderColor: _css(border),
    lineColor: _css(_mix(bg, fg, 0.6)),
    textColor: _css(fg),
    titleColor: _css(fg),
    edgeLabelBackground: _css(bg),
    clusterBkg: _css(_mix(bg, fg, 0.04)),
    clusterBorder: _css(border),
    noteBkgColor: _css(_mix(bg, accent, 0.12)),
    noteTextColor: _css(fg),
    noteBorderColor: _css(accent),
    actorBkg: _css(node),
    actorBorder: _css(border),
    actorTextColor: _css(fg),
    signalColor: _css(fg),
    signalTextColor: _css(fg),
    labelBoxBkgColor: _css(node),
    labelTextColor: _css(fg),
  };
}

/** Load and init Mermaid once. */
export function ensureMermaid() {
  return (_mermaidPromise ??= _loadScript(MERMAID_SRC)
    .then(() => {
      if (!window.mermaid) throw new Error('mermaid global missing after load');
      window.mermaid.initialize(mermaidConfig());
      return window.mermaid;
    })
    .catch((err) => {
      _mermaidPromise = null;
      throw err;
    }));
}

/** Load KaTeX script + stylesheet once. */
export function ensureKatex() {
  return (_katexPromise ??= Promise.all([_loadScript(KATEX_SRC), _loadStylesheet(KATEX_CSS)])
    .then(() => {
      if (!window.katex) throw new Error('katex global missing after load');
      return window.katex;
    })
    .catch((err) => {
      _katexPromise = null;
      throw err;
    }));
}

function _scheduleMathFlush() {
  if (_mathFlushScheduled) return;
  _mathFlushScheduled = true;
  setTimeout(() => {
    _mathFlushScheduled = false;
    ensureKatex()
      .then(() => renderMath(document))
      .catch((e) => console.warn('KaTeX load error:', e));
  }, 0);
}

const DOC_HREF_RE = /^<?doc:([A-Za-z0-9][A-Za-z0-9-]{3,63})(?:#page=(\d{1,5}))?>?$/;

/** {id, page} of a `doc:` link target, else null. */
export function parseDocHref(rawUrl) {
  const m = DOC_HREF_RE.exec(String(rawUrl || '').trim());
  return m ? { id: m[1], page: m[2] ? Number(m[2]) : 0 } : null;
}

function safeLinkUrl(rawUrl) {
  const url = String(rawUrl || '').trim();
  const doc = parseDocHref(url);
  if (doc) return '#document-' + doc.id;
  if (url.startsWith('#')) {
    if (/^#open=(?:library|notes|projects)&[A-Za-z0-9_.:@%=&+~-]+$/.test(url)) return url;
    if (/^#open=chat:[A-Za-z0-9_.:-]{1,200}$/.test(url)) return url;
    if (/^#open=[a-z_]{1,40}(?::[A-Za-z0-9_.:@%-]{1,200})?$/.test(url)) return url;
    return /^#[A-Za-z0-9_.~%:@-]*$/.test(url) ? url : '';
  }
  return safeUrl(url, { allow: WEB_RESOLVED, resolve: true });
}

function linkHtml(text, url) {
  const safeUrl = safeLinkUrl(url);
  const safeText = escapeHtml(text);
  if (!safeUrl) return safeText;
  const doc = parseDocHref(url);
  if (doc) {
    const where = doc.page ? ` at page ${doc.page}` : '';
    return `<a href="${escapeHtml(safeUrl)}" class="chat-link doc-ref-link"${doc.page ? ` data-page="${doc.page}"` : ''} title="Open the document${where}">${safeText}</a>`;
  }
  if (safeUrl.startsWith('#')) {
    const title = safeUrl.startsWith('#entity-') ? ` title="${safeText}"` : '';
    return `<a href="${escapeHtml(safeUrl)}" class="chat-link"${title}>${safeText}</a>`;
  }
  const host = linkHost(safeUrl);
  const reveal = host ? ` title="${escapeHtml(safeUrl)}"` : '';
  return `<a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer"${reveal}>${safeText}</a>`;
}

export { linkHost };
installLinkReveal();

function linkifyPlainEmailUidLines(src) {
  return String(src || '').split('\n').map((line) => {
    if (!/\bUID:?\s*\d+\b/i.test(line)) return line;
    if (line.includes('#email-') || /\]\s*\(/.test(line) || line.includes('|')) return line;
    const match = line.match(/^(\s*(?:[-*]\s+|\d+[.)]\s+)?)(.{3,220}?)(\s+(?:--|—|-)\s+(?=(?:[Ff]rom\b|[A-Z][a-z]{2}\s+\d|20\d{2}|\b[Uu][Ii][Dd]\b|[A-Z][A-Za-z]+ [A-Z][A-Za-z]+[, ])).{0,320}?\b[Uu][Ii][Dd]:?\s*(\d+)\b.*)$/);
    if (!match) return line;
    const [, prefix, rawLabel, rest, uid] = match;
    const label = rawLabel.trim().replace(/^\*\*([\s\S]+)\*\*$/, '$1');
    if (!label || /\bUID:?\s*\d+\b/i.test(label)) return line;
    return `${prefix}[${label}](#email-${uid})${rest}`;
  }).join('\n');
}

function linkifyRawEmailToolBlocks(src) {
  const lines = String(src || '').split('\n');
  for (let i = 0; i < lines.length; i += 1) {
    const match = lines[i].match(/^(\s*\d+\.\s+)\*\*([^\n*]+?)\*\*\s*$/);
    if (!match || lines[i].includes('#email-') || /\]\s*\(/.test(lines[i])) continue;
    let uid = '';
    for (let j = i + 1; j < Math.min(lines.length, i + 10); j += 1) {
      if (/^\s*\d+\.\s+\*\*/.test(lines[j])) break;
      const uidMatch = lines[j].match(/^\s*UID:\s*(\d+)\b/i);
      if (uidMatch) {
        uid = uidMatch[1];
        break;
      }
    }
    if (!uid) continue;
    const label = match[2].trim();
    if (!label) continue;
    lines[i] = `${match[1]}[${label}](#email-${uid})`;
  }
  return lines.join('\n');
}

function linkifyRawEmailReadBlocks(src) {
  const lines = String(src || '').split('\n');
  for (let i = 0; i < lines.length; i += 1) {
    const match = lines[i].match(/^(\s*Email:\s+)(?!\[)([^\n]+?)\s*$/i);
    if (!match) continue;
    let uid = '';
    for (let j = i + 1; j < Math.min(lines.length, i + 14); j += 1) {
      const uidMatch = lines[j].match(/^\s*(?:\*\*)?UID:?(?:\*\*)?\s*(\d+)\b/i);
      if (uidMatch) {
        uid = uidMatch[1];
        break;
      }
    }
    if (uid) lines[i] = `${match[1]}[${match[2]}](#email-${uid})`;
  }
  return lines.join('\n');
}

function linkifyPlainSkillLists(src) {
  let inSkills = false;
  return String(src || '').split('\n').map(line => {
    if (/^Skills \(\d+\):\s*$|^Skill matches \(\d+\):\s*$/.test(line)) {
      inSkills = true;
      return line;
    }
    if (!inSkills) return line;
    if (/^\*\*(?:Published|Drafts)\*\*\s*$/.test(line) || !line.trim()) return line;
    if (/^#{1,6}\s|^[A-Za-z][^\n]*:\s*$/.test(line)) {
      inSkills = false;
      return line;
    }
    if (/\]\(#skill-/.test(line)) return line;
    const row = line.match(/^(\s*-\s+)(?:\*\*)?([A-Za-z0-9][A-Za-z0-9._-]*)(?:\*\*)?(?=\s|$)(.*)$/);
    if (!row || row[2] === '...and') return line;
    return `${row[1]}[${row[2]}](#skill-${encodeURIComponent(row[2])})${row[3]}`;
  }).join('\n');
}

function flattenLegacyNoteMoreDetails(src) {
  return String(src || '').replace(
    /<details>\s*<summary>\s*(\.\.\.and\s+\d+\s+more\s+notes?)\s*<\/summary>[\s\S]*?<\/details>/gi,
    (_match, label) => String(label || '').trim(),
  );
}

const _moreListPayloads = new Map();

function extractMoreListPayloads(src) {
  let lastByKind = {};
  return String(src || '').replace(
    /<!--\s*ody-more-(notes|skills|memories|events|sessions):([A-Za-z0-9_-]{6,40})\s*\n([\s\S]*?)\n\s*-->/g,
    (_match, kind, id, payload) => {
      _moreListPayloads.set(`${kind}:${id}`, String(payload || '').trim());
      lastByKind[kind] = id;
      return '';
    },
  ).replace(
    /(^|\n)(\.\.\.and\s+\d+\s+more\s+notes?)\b/g,
    (match, prefix, label) => lastByKind.notes ? `${prefix}[${label}](#notes-more-${lastByKind.notes})` : match,
  ).replace(
    /(^|\n)(\.\.\.and\s+\d+\s+more\s+skills?)\b/g,
    (match, prefix, label) => lastByKind.skills ? `${prefix}[${label}](#skills-more-${lastByKind.skills})` : match,
  ).replace(
    /(^|\n)(\.\.\.and\s+\d+\s+more\s+saved\s+memories?)\.?\b/g,
    (match, prefix, label) => lastByKind.memories ? `${prefix}[${label}](#memories-more-${lastByKind.memories})` : match,
  ).replace(
    /(^|\n)(\.\.\.and\s+\d+\s+more\s+events?)\b/g,
    (match, prefix, label) => lastByKind.events ? `${prefix}[${label}](#events-more-${lastByKind.events})` : match,
  ).replace(
    /(^|\n)(\.\.\.and\s+\d+\s+more\s+(?:chats?|sessions?))\b/g,
    (match, prefix, label) => lastByKind.sessions ? `${prefix}[${label}](#sessions-more-${lastByKind.sessions})` : match,
  );
}

function moreListPayloadFromHref(href) {
  const match = String(href || '').match(/^#(notes|skills|memories|events|sessions)-more-([A-Za-z0-9_-]{6,40})$/);
  if (!match) return '';
  return _moreListPayloads.get(`${match[1]}:${match[2]}`) || '';
}

function imageHtml(alt, url, title) {
  const safeUrl = safeLinkUrl(url);
  if (!safeUrl || safeUrl.startsWith('#')) return escapeHtml(alt || '');
  const safeAlt = escapeHtml(alt || '');
  const safeTitle = title ? ` title="${escapeHtml(title)}"` : '';
  return `<img src="${escapeHtml(safeUrl)}" alt="${safeAlt}"${safeTitle} loading="lazy" decoding="async">`;
}

function _isModelEndpointUrl(rawUrl) {
  try {
    const parsed = new URL(String(rawUrl || ''), window.location.origin);
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return false;
    const path = parsed.pathname.replace(/\/+$/, '');
    return path === '/v1';
  } catch (_) {
    return false;
  }
}

/**
 * Sanitize preserved <details> / <a> fragments before innerHTML restore (DOM XSS).
 * Inert <template> parse; drops script-capable elements, handlers, dangerous URLs.
 */
const _ALLOWED_HTML_BAD_TAGS = new Set([
  'SCRIPT', 'IFRAME', 'OBJECT', 'EMBED', 'LINK', 'META',
  'STYLE', 'BASE', 'FORM', 'NOSCRIPT', 'TEMPLATE',
  'SVG', 'MATH',
]);
const _ALLOWED_HTML_URL_ATTRS = new Set([
  'href', 'src', 'srcset', 'xlink:href', 'action', 'formaction', 'background', 'poster',
]);

function _cleanAllowedHtmlOnce(htmlString) {
  const tpl = document.createElement('template');
  tpl.innerHTML = htmlString;
  for (const el of Array.from(tpl.content.querySelectorAll('*'))) {
    if (_ALLOWED_HTML_BAD_TAGS.has(el.tagName.toUpperCase())) {
      el.remove();
      continue;
    }
    for (const attr of Array.from(el.attributes)) {
      const name = attr.name.toLowerCase();
      if (name.startsWith('on') || name === 'srcdoc') {
        el.removeAttribute(attr.name);
        continue;
      }
      if (name === 'style') {
        const value = compactUrl(attr.value);
        if (/javascript:|vbscript:|data:|expression\(/.test(value)) {
          el.removeAttribute(attr.name);
        }
        continue;
      }
      if (_ALLOWED_HTML_URL_ATTRS.has(name)) {
        if (name === 'srcset' ? isDangerousSrcset(attr.value) : isDangerousUrl(attr.value)) {
          el.removeAttribute(attr.name);
        }
      }
    }
  }
  return tpl.innerHTML;
}

export function sanitizeAllowedHtml(html) {
  const raw = String(html == null ? '' : html);
  // No DOM: fail closed by escaping.
  if (typeof document === 'undefined') return escapeHtml(raw);

  let out = raw;
  for (let i = 0; i < 4; i++) {
    const next = _cleanAllowedHtmlOnce(out);
    if (next === out) break;
    out = next;
  }
  return out;
}

const _CODE_MARK = '\uE000\uE001';
const _CODE_TOKEN_RE = /\n|`+|~+|<\/?(?:(?:mm:)?think(?:ing)?|thought)(?:\s[^<>]*)?>|<\|channel>(?:thought)?|<channel\|>/gi;

export function maskCodeThinkTags(text) {
  const source = String(text || '');
  if (!source.includes('<') || !(source.includes('`') || source.includes('~~~'))) return source;
  let out = '';
  let done = 0;
  let lineStart = 0;
  let lead = true;
  let fence = '';
  let fenceLine = false;
  let span = 0;
  let closer = '';
  const blank = at => lead && /^[ \t>]*$/.test(source.slice(lineStart, at));
  _CODE_TOKEN_RE.lastIndex = 0;
  for (let match; (match = _CODE_TOKEN_RE.exec(source)) !== null;) {
    const token = match[0];
    const low = token.toLowerCase();
    const end = match.index + token.length;
    if (closer) {
      if (closer === 'channel' ? low === '<channel|>' : low.startsWith('</')) {
        closer = '';
        lineStart = end;
        if (!fence && !span) lead = true;
      }
    } else if (token === '\n') {
      lineStart = end;
      lead = true;
      fenceLine = false;
      span = 0;
    } else if (token[0] === '`' || token[0] === '~') {
      const atLead = blank(match.index);
      lead = false;
      if (fence) {
        if (token[0] === fence[0]
            && (fenceLine ? token === fence && token[0] === '`' : atLead && token.length >= fence.length)) fence = '';
      } else if (span) {
        if (token[0] === '`' && token.length === span) span = 0;
      } else if (atLead && token.length >= 3) {
        fence = token;
        fenceLine = true;
      } else if (token[0] === '`') {
        span = token.length;
      }
    } else if ((fence || span) && !/\sown>$/.test(low)) {
      out += source.slice(done, match.index) + _CODE_MARK;
      done = match.index + 1;
      lead = false;
    } else if (low === '<|channel>thought') {
      closer = 'channel';
    } else if (!'/|c'.includes(low[1])) {
      closer = 'think';
    }
  }
  return out + source.slice(done);
}

export function unmaskCodeThinkTags(text) {
  return text ? String(text).split(_CODE_MARK).join('<') : text;
}

/** Opener for reasoning the server sent apart: counts anywhere, also between two parts of a code block. */
export const OWN_THINK_OPEN = '<think own>';

/** Its text: a closer quoted by the model must not end the block. */
export function ownReasoning(text) {
  return String(text || '').replace(/<(?=$|\/(?:$|t$|th|mm|m$))/gi, '<\u200b');
}

export function wrapReasoning(text, time = null) {
  return `<think${time ? ` time="${time}"` : ''} own>${ownReasoning(text)}</think>`;
}

/** The first block's time, once it is known. */
export function stampThinkingTime(text, seconds) {
  return unmaskCodeThinkTags(maskCodeThinkTags(text).replace(/<think( own)?>/i, (_m, own = '') => `<think time="${seconds}"${own}>`));
}

/** Where the first unquoted opener at or after `from` starts, else -1. */
export function thinkOpenerIndex(text, from = 0) {
  const masked = maskCodeThinkTags(text);
  for (const match of masked.matchAll(/<(?:(?:mm:)?think(?:ing)?|thought)(?:\s+[^>]*)?>|<\|channel>thought/gi)) {
    const at = unmaskCodeThinkTags(masked.slice(0, match.index)).length;
    if (at >= from) return at;
  }
  return -1;
}

/** Unclosed think tag? */
export function hasUnclosedThinkTag(text) {
  return _hasUnclosedThinkTag(_normalizeThinkingMarkup(maskCodeThinkTags(text)));
}

function _hasUnclosedThinkTag(text) {
  const openCount =
    (text.match(/<(?:think(?:ing)?|thought)(?:\s+[^>]*)?>/gi) || []).length
    + (text.match(/<\|channel>thought/gi) || []).length;
  const closeCount =
    (text.match(/<\/(?:think(?:ing)?|thought)>/gi) || []).length
    + (text.match(/<channel\|>/gi) || []).length;
  return openCount > closeCount;
}

/** Every dialect -> <think>; tags quoted in code stay. */
export function normalizeThinkingMarkup(text) {
  return text ? unmaskCodeThinkTags(_normalizeThinkingMarkup(maskCodeThinkTags(text))) : text;
}

function _normalizeThinkingMarkup(text) {
  if (!text) return text;
  let normalized = text;
  normalized = normalized.replace(/<mm:think(\s+[^>]*)?>/gi, (_m, attrs = '') => `<think${attrs || ''}>`);
  normalized = normalized.replace(/<\/mm:think>/gi, '</think>');
  normalized = normalized.replace(/<thought(\s+[^>]*)?>/gi, (_m, attrs = '') => `<think${attrs || ''}>`);
  normalized = normalized.replace(/<\/thought>/gi, '</think>');
  normalized = normalized.replace(/<\|channel>thought\s*\n?([\s\S]*?)<channel\|>\s*/gi, (_m, content = '') => {
    const thought = String(content || '').trim();
    return thought ? `<think>${thought}</think>\n` : '';
  });
  normalized = normalized.replace(/<\|channel>response\s*\n?([\s\S]*?)<channel\|>/gi, (_m, content = '') => content || '');
  normalized = normalized.replace(/<\|channel>response\s*\n?/gi, '');
  normalized = normalized.replace(/<channel\|>/gi, '');
  return normalized;
}

/** Extract complete thinking blocks and remaining content. */
export function extractThinkingBlocks(text) {
  // Empty <think></think> then text closed by orphan </think>.  tags mark reasoning, never the wording (server
  // mirror: src/models/thinking_normalize.py).
  let normalized = _normalizeThinkingMarkup(maskCodeThinkTags(text)) || '';
  // Capture holds no other tag, so a later block never pulls answer text in.
  normalized = normalized.replace(/<think(?:ing)?(?:\s+[^>]*)?>\s*<\/think(?:ing)?>\s*((?:(?!<\/?think)[\s\S])*?)<\/think(?:ing)?>/gi, (m, content) => {
    return '<think>' + content.trim() + '</think>';
  });

  normalized = normalized.replace(/<\/think(?:ing)?>\s*<think(?:ing)?(?:\s+[^>]*)?>/gi, '\n\n');

  const timeMatch = normalized.match(/<think(?:ing)?\s+time="([\d.]+)"/i);
  const thinkingTime = timeMatch ? timeMatch[1] : null;
  normalized = normalized.replace(/<think(?:ing)?\s+time="[\d.]+"/gi, '<think');

  const thinkRegex = /<think(?:ing)?(?:\s+[^>]*)?>([\s\S]*?)<\/think(?:ing)?>/gi;
  const thinkingBlocks = [];
  let match;

  while ((match = thinkRegex.exec(normalized)) !== null) {
    const content = match[1].trim();
    if (content) thinkingBlocks.push(content);
  }

  let cleanContent = normalized.replace(thinkRegex, '');

  if (_hasUnclosedThinkTag(normalized)) {
    const gemmaThoughtStart = cleanContent.search(/<\|channel>thought/i);
    if (gemmaThoughtStart >= 0) {
      const leakedThought = cleanContent
        .slice(gemmaThoughtStart)
        .replace(/^<\|channel>thought\s*\n?/i, '')
        .trim();
      if (gemmaThoughtStart === 0 && leakedThought) thinkingBlocks.push(leakedThought);
      cleanContent = cleanContent.slice(0, gemmaThoughtStart);
    } else {
      const strayOpener = cleanContent.match(/^\s*<think(?:ing)?(?:\s+[^>]*)?>([\s\S]*)$/i);
      if (strayOpener) {
        cleanContent = strayOpener[1];
      } else {
        cleanContent = cleanContent.replace(/<think(?:ing)?(?:\s+[^>]*)?>[\s\S]*$/gi, '');
      }
    }
  }

  // Orphan </think>: text before it is leaked thinking; with reasoning tagged already the closer is noise.
  const orphanMatch = thinkingBlocks.length ? null : cleanContent.match(/^([\s\S]+?)<\/think(?:ing)?>/i);
  if (orphanMatch && orphanMatch[1].trim()) {
    thinkingBlocks.push(orphanMatch[1].trim());
    cleanContent = cleanContent.slice(orphanMatch[0].length);
  }

  cleanContent = cleanContent.replace(/<\/think(?:ing)?>/gi, '');

  const mergedBlocks = thinkingBlocks.length > 1
    ? [thinkingBlocks.join('\n\n')]
    : thinkingBlocks;

  return {
    thinkingBlocks: mergedBlocks.map(unmaskCodeThinkTags),
    content: unmaskCodeThinkTags(cleanContent).trim(),
    thinkingTime,
  };
}

let _thinkingSeq = 0;
function createThinkingSection(thinkingContent, index = 0, thinkingTime = null) {
  const id = `thinking-${Date.now()}-${++_thinkingSeq}-${index}`;
  const timeHtml = thinkingTime ? `<span style="font-size:var(--text-xs);color:var(--color-muted);font-variant-numeric:tabular-nums;">${thinkingTime}s</span>` : '';
  return `
    <div class="thinking-section">
      <div class="thinking-header" data-thinking-id="${id}">
        <div class="thinking-header-left">
          <span>View thinking process</span>
        </div>
        <div style="display:flex;align-items:center;gap:6px;">
          ${timeHtml}
          <span class="thinking-toggle" id="${id}-toggle"></span>
        </div>
      </div>
      <div class="thinking-content" id="${id}">
        <div class="thinking-content-inner">
          ${mdToHtml(thinkingContent)}
        </div>
      </div>
    </div>
  `;
}

function createTaskCompletedMarker() {
  return `
    <div class="task-completed-marker" role="status" aria-label="Task completed">
      <span class="task-completed-icon" aria-hidden="true">
        ${icon('check', { size: 14 })}
      </span>
      <span>Task completed</span>
    </div>
  `;
}

const _EMOJI_RE = /\p{Extended_Pictographic}/u;
const _emojiSeg = (typeof Intl !== 'undefined' && Intl.Segmenter)
  ? new Intl.Segmenter(undefined, { granularity: 'grapheme' }) : null;

function _emojiCodepoints(emoji) {
  const s = emoji.indexOf('‍') >= 0 ? emoji : emoji.replace(/️/g, '');
  const cps = [];
  for (const ch of s) { const c = ch.codePointAt(0); if (c) cps.push(c.toString(16)); }
  return cps.join('-');
}
function _emojiImg(emoji) {
  const code = _emojiCodepoints(emoji);
  if (!code) return emoji;
  return `<span class="emoji" role="img" aria-label="${emoji}" style="--em:url('/api/emoji/${code}.svg')"></span>`;
}
function _svgifyText(text) {
  if (!_emojiSeg) return text;
  let out = '';
  for (const { segment } of _emojiSeg.segment(text)) {
    out += _EMOJI_RE.test(segment) ? _emojiImg(segment) : segment;
  }
  return out;
}
/** "Text-only Emojis" on: keep Unicode for deEmojify(). */
function _useSvgEmoji() {
  return typeof document === 'undefined' || !document.body?.classList.contains('text-emojis');
}

export function svgifyEmoji(html, opts) {
  if (!_useSvgEmoji() || !html) return html;
  const allowShortcodes = !opts || opts.shortcodes !== false;
  const hasUnicode = _EMOJI_RE.test(html);
  const hasShortcode = allowShortcodes && hasEmojiShortcode(html);
  if (!hasUnicode && !hasShortcode) return html;
  const parts = html.split(/(<[^>]*>)/);
  let codeDepth = 0;
  for (let i = 0; i < parts.length; i++) {
    if (i % 2 === 1) {
      const t = parts[i].toLowerCase();
      if (/^<(pre|code)[\s>]/.test(t)) codeDepth++;
      else if (/^<\/(pre|code)\s*>/.test(t)) codeDepth = Math.max(0, codeDepth - 1);
      continue;
    }
    if (codeDepth !== 0) continue;
    let seg = parts[i];
    if (hasShortcode) seg = replaceEmojiShortcodes(seg);
    if (_EMOJI_RE.test(seg)) seg = _svgifyText(seg);
    parts[i] = seg;
  }
  return parts.join('');
}
/** Collapsible section reusing thinking-dropdown toggle; label drives View / Hide text. */
export function createCollapsible(contentMarkdown, label = 'details', expanded = false) {
  const id = `collapse-${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
  const safeLabel = escapeHtml(label);
  const stateClass = expanded ? ' expanded' : '';
  const stateLabel = expanded ? `Hide ${safeLabel}` : `View ${safeLabel}`;
  return `
    <div class="thinking-section">
      <div class="thinking-header" data-thinking-id="${id}">
        <div class="thinking-header-left"><span data-label="${safeLabel}">${stateLabel}</span></div>
        <div style="display:flex;align-items:center;gap:6px;"><span class="thinking-toggle${stateClass}" id="${id}-toggle"></span></div>
      </div>
      <div class="thinking-content${stateClass}" id="${id}"><div class="thinking-content-inner">${mdToHtml(contentMarkdown)}</div></div>
    </div>`;
}

// A closed think block after answer text starts a new segment, rendered in place (live bubble does the same), so
// reasoning after an answer never swallows it.
const _SEGMENT_THINK_RE = /<think(?:ing)?(?:\s+[^>]*)?>[\s\S]*?<\/think(?:ing)?>/gi;
export function splitThinkingSegments(text) {
  const source = _normalizeThinkingMarkup(maskCodeThinkTags(text));
  if (!source || !/<think/i.test(source)) return [unmaskCodeThinkTags(source)];
  const segments = [];
  let segStart = 0;
  let lastEnd = 0;
  let hasProse = false;
  _SEGMENT_THINK_RE.lastIndex = 0;
  let match;
  while ((match = _SEGMENT_THINK_RE.exec(source)) !== null) {
    const before = source.slice(lastEnd, match.index);
    if (before.trim()) hasProse = true;
    const inCode = /\sown>/i.test(match[0]) && ((source.slice(segStart, match.index).match(/^[ \t>]*(?:```|~~~)/gm) || []).length % 2 === 1);
    if (hasProse && !inCode) {
      segments.push(source.slice(segStart, match.index));
      segStart = match.index;
      hasProse = false;
    }
    lastEnd = match.index + match[0].length;
  }
  segments.push(source.slice(segStart));
  return segments.map(unmaskCodeThinkTags);
}

export function processWithThinking(text) {
  const segments = splitThinkingSegments(text);
  if (segments.length > 1) return segments.map(segment => _processThinkingSegment(segment)).join('');
  return _processThinkingSegment(text);
}

function _processThinkingSegment(text) {
  const { thinkingBlocks, content, thinkingTime } = extractThinkingBlocks(text);

  let html = '';
  let visibleContent = content || '';
  const doneOnly = /^\s*\[DONE\]\s*$/i.test(visibleContent);
  const hadTrailingDone = !doneOnly && /(?:^|\n)\s*\[DONE\]\s*$/i.test(visibleContent);

  thinkingBlocks.forEach((block, index) => {
    html += createThinkingSection(block, index, thinkingTime);
  });

  if (doneOnly) {
    html += createTaskCompletedMarker();
  } else {
    if (hadTrailingDone) visibleContent = visibleContent.replace(/\n?\s*\[DONE\]\s*$/i, '').trimEnd();
    if (visibleContent) html += mdToHtml(visibleContent);
    if (hadTrailingDone) html += createTaskCompletedMarker();
  }

  return _useSvgEmoji() ? svgifyEmoji(html) : html;
}

/** Markdown to HTML. */
function svgThemeCss() {
  const defaults = {
    '--bg': '#282c34',
    '--panel': '#111111',
    '--fg': '#9cdef2',
    '--border': '#355a66',
    '--accent': '#e06c75',
    '--muted': '#888888',
    '--success': '#4caf50',
    '--warning': '#f0ad4e',
  };
  const sources = {
    '--bg': ['--bg'],
    '--panel': ['--panel'],
    '--fg': ['--fg'],
    '--border': ['--border'],
    '--accent': ['--accent', '--red'],
    '--muted': ['--color-muted', '--color-muted-alt'],
    '--success': ['--color-success', '--green'],
    '--warning': ['--color-warning', '--warn'],
  };
  let computed = null;
  if (typeof document !== 'undefined' && document.documentElement && typeof getComputedStyle === 'function') {
    computed = getComputedStyle(document.documentElement);
  }
  const safeColor = (value, fallback) => {
    const candidate = String(value || '').trim();
    if (!candidate || candidate.length > 120 || /[<>{};"']/.test(candidate)) return fallback;
    if (typeof CSS !== 'undefined' && CSS.supports && !CSS.supports('color', candidate)) return fallback;
    return candidate;
  };
  return Object.entries(sources).map(([target, names]) => {
    const resolved = computed
      ? names.map(name => computed.getPropertyValue(name)).find(value => String(value || '').trim())
      : '';
    return `${target}:${safeColor(resolved, defaults[target])}`;
  }).join(';');
}

function renderSvgSandbox(source) {
  const cleaned = String(source || '').trim();
  const viewBox = cleaned.match(/\bviewBox\s*=\s*["']\s*[-+\d.]+\s+[-+\d.]+\s+([-+\d.]+)\s+([-+\d.]+)\s*["']/i);
  const width = viewBox ? Number(viewBox[1]) : 16;
  const height = viewBox ? Number(viewBox[2]) : 9;
  const ratio = Number.isFinite(width / height) && width > 0 && height > 0
    ? clamp(width / height, 0.5, 3) : (16 / 9);
  const decodeSvgTitleEntities = value => String(value || '').replace(
    /&(?:#([0-9]+)|#x([0-9a-f]+)|(amp|lt|gt|quot|apos));/gi,
    (entity, decimal, hex, named) => {
      if (named) {
        return { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" }[named.toLowerCase()];
      }
      const codePoint = Number.parseInt(decimal || hex, decimal ? 10 : 16);
      if (
        !Number.isInteger(codePoint)
        || codePoint < 0
        || codePoint > 0x10ffff
        || (codePoint >= 0xd800 && codePoint <= 0xdfff)
      ) {
        return '\uFFFD';
      }
      return String.fromCodePoint(codePoint);
    },
  );

  const titleMatch = /<title(?:\s[^<>]*)?>([^<>]*)<\/title\s*>/i.exec(cleaned);
  const extractedTitle = titleMatch
    ? decodeSvgTitleEntities(titleMatch[1]).trim()
    : '';
  const title = extractedTitle || 'Visual explanation';
  const csp = "default-src 'none'; img-src 'none'; media-src 'none'; font-src 'none'; style-src 'unsafe-inline'";
  const srcdoc = `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="${csp}"><style>:root{${svgThemeCss()}}html,body{margin:0;min-height:100%;background:var(--bg);color:var(--fg);overflow:hidden}body{display:grid;place-items:center}svg{display:block;width:100%;height:100%;max-width:100%;background:var(--bg);color:var(--fg)}</style></head><body>${cleaned}</body></html>`;
  return `<figure class="chat-svg-visual"><iframe class="chat-svg-preview" sandbox="" referrerpolicy="no-referrer" loading="lazy" title="${escapeHtml(title)}" style="aspect-ratio:${ratio}" srcdoc="${escapeHtml(srcdoc)}"></iframe></figure>`;
}

function replaceRawSvgBlocks(source, makePlaceholder) {
  const input = String(source || '');
  const lower = input.toLowerCase();
  let cursor = 0;
  let output = '';

  const isTagBoundary = index => index >= lower.length || /[\s/>]/.test(lower[index]);
  while (cursor < input.length) {
    let start = lower.indexOf('<svg', cursor);
    while (start !== -1 && !isTagBoundary(start + 4)) {
      start = lower.indexOf('<svg', start + 4);
    }
    if (start === -1) {
      output += input.slice(cursor);
      break;
    }

    let depth = 1;
    let scan = start + 4;
    let end = -1;
    while (depth > 0) {
      let nextOpen = lower.indexOf('<svg', scan);
      while (nextOpen !== -1 && !isTagBoundary(nextOpen + 4)) {
        nextOpen = lower.indexOf('<svg', nextOpen + 4);
      }
      const nextClose = lower.indexOf('</svg', scan);
      if (nextClose === -1) break;
      if (nextOpen !== -1 && nextOpen < nextClose) {
        depth += 1;
        scan = nextOpen + 4;
        continue;
      }
      const closeBoundary = nextClose + 5;
      if (!isTagBoundary(closeBoundary)) {
        scan = closeBoundary;
        continue;
      }
      const closeEnd = lower.indexOf('>', closeBoundary);
      if (closeEnd === -1) break;
      depth -= 1;
      scan = closeEnd + 1;
      if (depth === 0) end = scan;
    }

    if (end === -1) {
      output += input.slice(cursor, start + 4);
      cursor = start + 4;
      continue;
    }
    output += input.slice(cursor, start);
    output += makePlaceholder(input.slice(start, end));
    cursor = end;
  }
  return output;
}

const LIST_LINE_RE = /^([ \t]*)(\d+\.|[-*]) (.*)$/;
const TASK_ITEM_RE = /^\[([ xX])\] (.*)$/;
// lines that start their own block (already converted, or still to come) never join an item
const LIST_BREAK_RE = /^\s*(?:<(?:h[1-6]|table|hr|pre|blockquote|div|ul|ol|p|details|figure)\b|___(?:CODE_BLOCK|ALLOWED_HTML|MATH_BLOCK|MERMAID_BLOCK|SVG_BLOCK)_|&gt;(?:\s|$))/;

function _indentWidth(ws) { return ws.replace(/\t/g, '    ').length; }

function _listItemHtml(text, ordered) {
  const task = !ordered && text.match(TASK_ITEM_RE);
  if (!task) return `<li>${text}`;
  const done = task[1].toLowerCase() === 'x';
  return `<li class="task-item${done ? ' task-done' : ''}"><span class="task-check" aria-hidden="true"></span><span class="task-text">${task[2]}</span>`;
}

function _listHtml(tokens) {
  let html = '';
  const open = [];
  const close = () => { html += `</li></${open.pop().tag}>`; };
  for (const t of tokens) {
    if (t.cont) {
      if (t.para) while (open.length > 1 && t.indent < open[open.length - 1].content) close();
      html += t.para ? `<p>${t.text}</p>` : `<br>${t.text}`;
      continue;
    }
    const tag = t.ordered ? 'ol' : 'ul';
    while (open.length > 1 && t.indent < open[open.length - 1].indent) close();
    const top = open[open.length - 1];
    if (top && t.indent <= top.indent && top.tag === tag) html += '</li>';
    else {
      if (top && t.indent <= top.indent) close();
      const n = t.ordered ? parseInt(t.mark, 10) : 1;
      html += `<${tag}${n === 1 ? '' : ` start="${n}"`}>`;
      open.push({ indent: t.indent, tag, content: 0 });
    }
    open[open.length - 1].content = t.indent + t.mark.length + 1;
    html += `${html.endsWith('>') && !/<[uo]l[^>]*>$/.test(html) ? '\n' : ''}${_listItemHtml(t.text, t.ordered)}`;
  }
  while (open.length) close();
  return html;
}

function _listToken(line) {
  const [, ws, mark, text] = line.match(LIST_LINE_RE);
  return { indent: _indentWidth(ws), mark, text, ordered: /\d/.test(mark) };
}

function _listBlocks(s) {
  const lines = s.split('\n');
  const out = [];
  for (let i = 0; i < lines.length;) {
    if (!LIST_LINE_RE.test(lines[i])) { out.push(lines[i++]); continue; }
    const root = _listToken(lines[i]).indent;
    const tokens = [];
    let para = false;
    while (i < lines.length) {
      const line = lines[i];
      if (LIST_LINE_RE.test(line)) { tokens.push(_listToken(line)); para = false; i++; continue; }
      const indent = _indentWidth(line.match(/^[ \t]*/)[0]);
      if (!line.trim()) {
        let j = i;
        while (j < lines.length && !lines[j].trim()) j++;
        const next = lines[j];
        const nextIndent = next === undefined ? 0 : _indentWidth(next.match(/^[ \t]*/)[0]);
        const goesOn = next !== undefined && (LIST_LINE_RE.test(next)
          || (nextIndent >= 2 && nextIndent > root && !LIST_BREAK_RE.test(next)));
        if (!goesOn) break;
        para = !LIST_LINE_RE.test(next);
        i = j;
        continue;
      }
      if (LIST_BREAK_RE.test(line)) break;
      tokens.push({ cont: true, text: line.trim(), indent, para });
      para = false;
      i++;
    }
    out.push(_listHtml(tokens));
  }
  return out.join('\n');
}

function _cellAlign(cell) {
  const c = String(cell).trim();
  const left = c.startsWith(':'), right = c.endsWith(':');
  return left && right ? 'center' : right ? 'right' : left ? 'left' : '';
}

export function mdToHtml(src, opts) {
  const allowedHtmlBlocks = [];
  const codeBlocks = [];
  const inlineCodeBlocks = [];
  const mermaidBlocks = [];
  const svgBlocks = [];
  let s = extractMoreListPayloads(flattenLegacyNoteMoreDetails(src ?? ''));

  // Fenced code first, so sanitizer placeholders can't leak into code. One fence pattern (FENCE_SOURCE).
  s = s.replace(new RegExp(FENCE_SOURCE, 'g'), (_, tickLang, tickCode, tildeLang, tildeCode) => {
    const lang = tickCode !== undefined ? tickLang : tildeLang;
    const code = tickCode !== undefined ? tickCode : tildeCode;
    const cleaned = code
      .replace(/\r\n/g, '\n')
      .replace(/[ \t]+$/gm, '')
      .replace(/^\s*\n+/, '')
      .replace(/\n+\s*$/g, '');

    if (lang && lang.toLowerCase() === 'svg') {
      const placeholder = `___SVG_BLOCK_${svgBlocks.length}___`;
      svgBlocks.push(renderSvgSandbox(cleaned).replace(/^\s*<([a-z]+)/i, '<$1 data-md-fence=""'));
      return placeholder;
    }

    if (lang && lang.toLowerCase() === 'mermaid') {
      const mermaidId = 'mermaid-' + Date.now() + '-' + mermaidBlocks.length;
      const raw = cleaned.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
      const placeholder = `___MERMAID_BLOCK_${mermaidBlocks.length}___`;
      mermaidBlocks.push(`<div class="mermaid-container" data-md-fence=""><pre class="mermaid" id="${mermaidId}">${escapeHtml(raw)}</pre></div>`);
      return placeholder;
    }

    const escaped = cleaned.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
    const placeholder = `___CODE_BLOCK_${codeBlocks.length}___`;

    const langClass = lang ? ` class="language-${lang}"` : '';
    const runnableLangs = ['python','py','javascript','js','html','bash','sh','shell','zsh'];
    const runBtn = (lang && runnableLangs.includes(lang.toLowerCase()))
      ? `<button type="button" class="run-code" data-code="${escapeHtml(escaped)}" data-lang="${lang}" title="Run code">${icon('play', { size: 14 })}</button>`
      : '';
    const editBtn = `<button type="button" class="edit-code" title="Edit">${icon('square-pen', { size: 14 })}</button>`;
    codeBlocks.push(`<pre data-md-fence=""><code${langClass} data-lang="${lang || ''}">${escapeHtml(escaped)}</code>${runBtn}${editBtn}<button type="button" class="copy-code" data-code="${escapeHtml(escaped)}" title="Copy code" aria-label="Copy code">${icon('copy', { size: 14 })}</button></pre>`);

    return placeholder;
  });

  s = s.replace(/`([^`]+?)`/g, (match, code, offset, whole) => {
    if (code.startsWith('___CODE_BLOCK_') || code.startsWith('___MERMAID_BLOCK_') || code.startsWith('___SVG_BLOCK_')) return match;
    const placeholder = `___INLINE_CODE_${inlineCodeBlocks.length}___`;
    const lineStart = whole.lastIndexOf('\n', offset - 1) + 1;
    if (/^\s*\|/.test(whole.slice(lineStart, offset + 1))) code = code.replace(/\\\|/g, '|');
    inlineCodeBlocks.push(`<code>${escapeHtml(code)}</code>`);
    return placeholder;
  });

  s = replaceRawSvgBlocks(s, rawSvg => {
    const placeholder = `___SVG_BLOCK_${svgBlocks.length}___`;
    svgBlocks.push(renderSvgSandbox(rawSvg));
    return placeholder;
  });

  const ANCHOR_KIND = '(?:session|document|note|image|email|event|automation|todo|entity|skill|research)';
  s = s.replace(/@\[([^\]\n]{1,200})\]\(entity:([A-Za-z0-9_.:%-]{1,240})\)/g, '[@$1](#entity-$2)');
  s = s.replace(
    new RegExp(`\\[([^\\]\\n]+?)\\]\\s*\\[#(${ANCHOR_KIND}-[A-Za-z0-9_-]+)\\]`, 'g'),
    '[$1](#$2)',
  );
  s = s.replace(
    new RegExp(`\\[#(${ANCHOR_KIND}-[A-Za-z0-9_-]+)\\]`, 'g'),
    '[→ open](#$1)',
  );
  s = s.replace(
    new RegExp(`(^|[^\\[(])#(${ANCHOR_KIND}-[A-Za-z0-9_-]+)\\b`, 'g'),
    '$1[#$2](#$2)',
  );
  s = s.replace(
    /(^|[^\[(])#([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b/gi,
    '$1[#session-$2](#session-$2)',
  );
  s = linkifyRawEmailToolBlocks(s);
  s = linkifyRawEmailReadBlocks(s);
  s = linkifyPlainEmailUidLines(s);
  s = linkifyPlainSkillLists(s);
  s = s.replace(
    /(^|\n)(\.\.\.and \d+ more saved memories\. )Open Memory to browse all\./g,
    '$1$2[Open Memory to browse all](#memory).',
  );

  s = replaceMediaEmbeds(s, (html) => {
    allowedHtmlBlocks.push(html);
    return `___ALLOWED_HTML_${allowedHtmlBlocks.length - 1}___`;
  });

  s = s.replace(/!\[([^\]\n]*)\]\(([^)\s]+)(?:\s+"([^"]*)")?\)/g, (match, alt, url, title) => {
    return imageHtml(alt, url, title);
  });

  s = s.replace(/\[((?:\\.|[^\]\\\n])+)\]\(([^)]+)\)/g, (match, text, url) => {
    const label = text.replace(/\\([\[\]])/g, '$1');
    return linkHtml(label, url);
  });

  s = s.replace(
    /(^|[\s(<])(https?:\/\/[^\s<>"'`\]]+[^\s<>"'`\].,;:!?])/g,
    (match, prefix, url) => `${prefix}${linkHtml(url, url)}`
  );

  s = s.replace(
    /(^|[\s(<])((?:www\.)?[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9-]+)*\.(?:com|org|net|io|ai|co|dev|app|gov|edu|news|info|tech|xyz|me)(?=$|[\/\s<>"'`\]).,;:!?])(?:\/[^\s<>"'`\])]*)?)/gi,
    (match, prefix, domain) => {
      const trail = (domain.match(/[.,;:!?)]+$/) || [''])[0];
      const core = trail ? domain.slice(0, -trail.length) : domain;
      return `${prefix}${linkHtml(core, 'https://' + core)}${trail}`;
    }
  );

  // ── `opts.html === false`: no raw HTML at all (stored text shown as text), so no allowed blocks ───
  const keepHtml = !opts || opts.html !== false;
  if (keepHtml) s = s.replace(/<details>([\s\S]*?)<\/details>/gi, (match) => {
    const placeholder = `___ALLOWED_HTML_${allowedHtmlBlocks.length}___`;
    allowedHtmlBlocks.push(sanitizeAllowedHtml(match));
    return placeholder;
  });

  if (keepHtml) s = s.replace(/<(?:a\s+[^>]*>.*?<\/a|img\s+[^>]*?)>/gi, (match) => {
    const placeholder = `___ALLOWED_HTML_${allowedHtmlBlocks.length}___`;
    allowedHtmlBlocks.push(sanitizeAllowedHtml(match));
    return placeholder;
  });

  // Escape the rest
  s = s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

  s = s.replace(/\n{3,}/g, '\n\n');

  const mathBlocks = [];
  let sawPendingMath = false;

  const pushMath = (math, displayMode) => {
    const raw = decodeMathSource(math).trim();
    const placeholder = `___MATH_BLOCK_${mathBlocks.length}___`;
    if (window.katex) {
      mathBlocks.push(katex.renderToString(raw, { displayMode, throwOnError: false }));
    } else {
      sawPendingMath = true;
      mathBlocks.push(`<span class="${MATH_PENDING_CLASS}" data-display="${displayMode}">${escapeHtml(raw)}</span>`);
    }
    return placeholder;
  };

  s = s.replace(/\\\[([\s\S]*?)\\\]/g, (match, math) => {
    try { return pushMath(math, true); } catch (e) { return match; }
  });
  s = s.replace(/\\\(([^\n]*?)\\\)/g, (match, math) => {
    try { return pushMath(math, false); } catch (e) { return match; }
  });
  s = s.replace(/\$\$([\s\S]*?)\$\$/g, (match, math) => {
    try { return pushMath(math, true); } catch (e) { return match; }
  });
  s = s.replace(/(?<![\$\d])\$(?!\$)(?=\S)([^\$\n]+?)(?<=\S)\$(?!\$|\d)/g, (match, math) => {
    try { return pushMath(math, false); } catch (e) { return match; }
  });

  if (sawPendingMath) _scheduleMathFlush();

  s = s.replace(/(?:^|\n)([^\n]*\|[^\n]*\|[^\n]*)(?:\n([^\n]*\|[^\n]*\|[^\n]*))*/g, (table) => {
    if (table.includes('___CODE_BLOCK_') || table.includes('___ALLOWED_HTML_')) return table;

    const rows = table.trim().split('\n');
    if (rows.length < 2) return table;

    let html = '<table style="border-collapse: collapse; width: 100%; margin: 10px 0;">';
    const aligns = /^[\s|:\-]+$/.test(rows[1]) ? splitTableRow(rows[1]).map(_cellAlign) : [];
    const bodyRows = rows.length - 2;
    const capped = bodyRows > MD_TABLE_ROWS_SHOWN + MD_TABLE_ROWS_SLACK;

    rows.forEach((row, idx) => {
      if (idx === 1 && /^[\s|:\-]+$/.test(row)) {
        html += '<tbody>';
        return;
      }
      if (capped && idx === MD_TABLE_ROWS_SHOWN + 2) html += '</tbody><tbody class="md-table-rest" hidden>';
      const cells = splitTableRow(row);
      if (cells.length === 0) return;

      html += '<tr>';

      cells.forEach((cell, col) => {
        const tag = idx === 0 ? 'th' : 'td';
        html += `<${tag} style="padding: 8px; text-align: ${aligns[col] || 'left'}; border-bottom: 1px solid var(--border);">${cell.trim()}</${tag}>`;
      });

      html += '</tr>';
    });

    html += '</tbody></table>';
    if (capped) html += `<button type="button" class="md-table-more-btn">Show all ${bodyRows} rows</button>`;
    return (table.startsWith('\n') ? '\n' : '') + html;
  });

  s = s.replace(/^(?:---|\*\*\*|___)\s*$/gm, '<hr>');

  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>').replace(/\*([^*]+)\*/g, '<em>$1</em>');
  s = s.replace(/~~([^~]+)~~/g, '<del>$1</del>');

  s = s.replace(/^###### (.*)$/gm, '<h6>$1</h6>')
       .replace(/^##### (.*)$/gm, '<h5>$1</h5>')
       .replace(/^#### (.*)$/gm, '<h4>$1</h4>')
       .replace(/^### (.*)$/gm, '<h3>$1</h3>')
       .replace(/^## (.*)$/gm, '<h2>$1</h2>')
       .replace(/^# (.*)$/gm, '<h1>$1</h1>');

  s = _listBlocks(s);

  s = s.replace(/^&gt; (.*)$/gm, '<bq>$1</bq>');
  s = s.replace(/(?:^|\n)(<bq>[\s\S]*?)(?=\n(?!<bq>)|$)/g, m =>
    `<blockquote>${m.trim().replace(/<\/?bq>/g, (t) => t === '<bq>' ? '<p>' : '</p>')}</blockquote>`);

  s = s.replace(/^(?!<h\d|<table\b|<ul>|<ol\b|<li|<oli\b|<\/li>|<pre>|<blockquote>|<bq>|<hr>|___CODE_BLOCK_|___ALLOWED_HTML_|___MATH_BLOCK_|___MERMAID_BLOCK_|___SVG_BLOCK_)([^\n]+)$/gm, '<p>$1</p>');

  // Line breaks
  s = s.replace(/<p>([\s\S]*?)<\/p>/g, (match, content) => {
    if (content.includes('___CODE_BLOCK_') || content.includes('___ALLOWED_HTML_') || content.includes('___MATH_BLOCK_') || content.includes('___MERMAID_BLOCK_') || content.includes('___SVG_BLOCK_')) return match;
    const withLineBreaks = content.replace(/\n{2,}/g, '</p><p>').replace(/\n/g, '<br>');
    return `<p>${withLineBreaks}</p>`;
  });

  s = s.replace(/<p><\/p>/g, '');

  // Function replacers: a string replacement would expand `$&`, `$$` etc. in content.

  allowedHtmlBlocks.forEach((block, index) => {
    s = s.replace(`___ALLOWED_HTML_${index}___`, () => block);
  });

  mathBlocks.forEach((block, index) => {
    s = s.replace(`___MATH_BLOCK_${index}___`, () => block);
  });

  mermaidBlocks.forEach((block, index) => {
    s = s.replace(`___MERMAID_BLOCK_${index}___`, () => block);
  });

  svgBlocks.forEach((block, index) => {
    s = s.replace(`___SVG_BLOCK_${index}___`, () => block);
  });

  codeBlocks.forEach((block, index) => {
    s = s.replace(`___CODE_BLOCK_${index}___`, () => block);
  });

  inlineCodeBlocks.forEach((block, index) => {
    s = s.replace(`___INLINE_CODE_${index}___`, () => block);
  });

  return _useSvgEmoji() ? svgifyEmoji(s, opts) : s;
}

/** Collapse excess whitespace outside code blocks. */
export function squashOutsideCode(s) {
  if (!s) return "";
  const parts = String(s).split(/```/);
  for (let i = 0; i < parts.length; i += 2) {
    parts[i] = parts[i]
      .replace(/\r\n/g, '\n')
      .replace(/[ \t]+\n/g, '\n')
      .replace(/\n{3,}/g, '\n\n');
  }
  return parts.join('```');
}

/** Render text or content-block array. */
export function renderContent(content) {
  if (Array.isArray(content)) {
    const texts = [];
    for (const blk of content) {
      if (blk.type === 'text') texts.push(blk.text);
      else if (blk.type === 'image_url') texts.push('[image]');
    }
    return texts.join('\n');
  }
  return content;
}

/** Draw unprocessed Mermaid diagrams in container. Returns promise. */
let _shownObserver = null;
const _waitingForBox = new Set();

function _hasBox(node) {
  try { return node.getClientRects().length > 0; } catch (_) { return true; }
}

function _forgetGone() {
  for (const node of _waitingForBox) {
    if (!node.isConnected || node.hasAttribute('data-processed')) {
      _waitingForBox.delete(node);
      _shownObserver?.unobserve(node);
    }
  }
}

function _drawWhenShown(nodes) {
  if (typeof ResizeObserver !== 'function') return false;
  _shownObserver ??= new ResizeObserver((entries) => {
    const ready = [];
    for (const { target } of entries) {
      if (!target.isConnected || target.hasAttribute('data-processed')) {
        _waitingForBox.delete(target);
        _shownObserver.unobserve(target);
      } else if (_hasBox(target)) {
        _waitingForBox.delete(target);
        _shownObserver.unobserve(target);
        ready.push(target);
      }
    }
    if (ready.length) {
      ensureMermaid().then((mermaid) => {
        const nodes = ready.filter((node) => node.isConnected && !node.hasAttribute('data-processed'));
        return nodes.length ? mermaid.run({ nodes }) : undefined;
      }).catch((e) => { console.warn('Mermaid render error:', e); });
    }
  });
  for (const node of nodes) {
    if (_waitingForBox.has(node)) continue;
    _waitingForBox.add(node);
    _shownObserver.observe(node);
  }
  return true;
}

export function renderMermaid(container) {
  const target = container || document;
  if (!target || typeof target.querySelectorAll !== 'function') return Promise.resolve();
  // No fence: Mermaid never fetched.
  if (target.querySelectorAll('pre.mermaid:not([data-processed])').length === 0) return Promise.resolve();
  _forgetGone();
  return ensureMermaid()
    .then((mermaid) => {
      let nodes = [...target.querySelectorAll('pre.mermaid:not([data-processed])')]
        .filter((node) => node.isConnected);
      if (nodes.length === 0) return;
      nodes.forEach((node) => { if (node.dataset && !node.dataset.mermaidSrc) node.dataset.mermaidSrc = node.textContent || ''; });
      const hidden = nodes.filter((node) => !_hasBox(node));
      if (hidden.length && _drawWhenShown(hidden)) nodes = nodes.filter((node) => !hidden.includes(node));
      if (nodes.length === 0) return;
      return mermaid.run({ nodes });
    })
    .catch((e) => { console.warn('Mermaid render error:', e); });
}

const _PAPER = { bg: [255, 255, 255], fg: [0, 0, 0], border: [201, 206, 214], accent: [37, 99, 235] };
let _exportSeq = 0;

async function _svgToPng(svgText, scale = 2) {
  const doc = new DOMParser().parseFromString(svgText, 'image/svg+xml');
  const el = doc.documentElement;
  const vb = (el.getAttribute('viewBox') || '').split(/[\s,]+/).map(Number);
  const w = Math.ceil(vb.length === 4 && vb[2] > 0 ? vb[2] : parseFloat(el.getAttribute('width')) || 600);
  const h = Math.ceil(vb.length === 4 && vb[3] > 0 ? vb[3] : parseFloat(el.getAttribute('height')) || 400);
  el.setAttribute('width', String(w));
  el.setAttribute('height', String(h));
  el.style.maxWidth = 'none';
  const url = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(el)], { type: 'image/svg+xml' }));
  try {
    const img = new Image();
    await new Promise((resolve, reject) => { img.onload = resolve; img.onerror = () => reject(new Error('diagram image did not load')); img.src = url; });
    const canvas = document.createElement('canvas');
    canvas.width = w * scale;
    canvas.height = h * scale;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    return { src: canvas.toDataURL('image/png'), width: w };
  } finally {
    URL.revokeObjectURL(url);
  }
}

/** `raster: true`: PNG <img> instead of SVG (server PDF). */
export async function renderDiagramsForExport(container, { raster = false } = {}) {
  if (!container || typeof container.querySelectorAll !== 'function') return 0;
  const nodes = [...container.querySelectorAll('pre.mermaid:not([data-processed])')];
  if (!nodes.length) return 0;
  let mermaid;
  try { mermaid = await ensureMermaid(); } catch (e) { console.warn('Mermaid not loaded for export:', e); return 0; }
  const init = '%%{init: ' + JSON.stringify({
    theme: 'base',
    themeVariables: _mermaidThemeVariables(_PAPER.bg, _PAPER.fg, _PAPER.border, _PAPER.accent, 'sans-serif'),
  }) + '}%%\n';
  let drawn = 0;
  for (const node of nodes) {
    try {
      const { svg } = await mermaid.render(`mermaid-export-${Date.now()}-${_exportSeq++}`, init + (node.textContent || ''));
      const box = node.ownerDocument.createElement('div');
      box.className = 'mermaid-export';
      if (raster) {
        const png = await _svgToPng(svg);
        const img = node.ownerDocument.createElement('img');
        img.src = png.src;
        img.alt = 'Diagram';
        img.setAttribute('width', String(png.width));
        box.appendChild(img);
      } else {
        box.innerHTML = svg;
      }
      node.replaceWith(box);
      drawn += 1;
    } catch (e) {
      console.warn('Mermaid export render error:', e);
    }
  }
  return drawn;
}

export const EXPORT_RENDER_CSS = '.katex-html{display:none}.katex-display{display:block;margin:1em 0;text-align:center}'
  + '.mermaid-export{margin:1em 0;text-align:center}.mermaid-export svg{max-width:100%;height:auto}';

let _rethemeTimer = 0;
export function rethemeMermaid() {
  if (!_mermaidPromise || typeof document === 'undefined') return Promise.resolve();
  return _mermaidPromise.then((mermaid) => {
    mermaid.initialize(mermaidConfig());
    let nodes = [...document.querySelectorAll('pre.mermaid[data-processed][data-mermaid-src]')];
    if (!nodes.length) return;
    nodes.forEach((node) => {
      node.removeAttribute('data-processed');
      node.textContent = node.dataset.mermaidSrc;
    });
    const hidden = nodes.filter((node) => !_hasBox(node));
    if (hidden.length && _drawWhenShown(hidden)) nodes = nodes.filter((node) => !hidden.includes(node));
    return nodes.length ? mermaid.run({ nodes }) : undefined;
  }).catch((e) => { console.warn('Mermaid re-theme error:', e); });
}
if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
  window.addEventListener('outis:theme-colors', () => {
    clearTimeout(_rethemeTimer);
    _rethemeTimer = setTimeout(rethemeMermaid, 150);
  });
}

/** Typeset math deferred before KaTeX loaded. */
export function renderMath(container) {
  const target = container || document;
  if (!target || typeof target.querySelectorAll !== 'function') return Promise.resolve();
  if (target.querySelectorAll('.' + MATH_PENDING_CLASS).length === 0) return Promise.resolve();
  return ensureKatex()
    .then((katex) => {
      target.querySelectorAll('.' + MATH_PENDING_CLASS).forEach((el) => {
        const displayMode = el.getAttribute('data-display') === 'true';
        try {
          el.outerHTML = katex.renderToString(el.textContent || '', { displayMode, throwOnError: false });
        } catch (e) {
          el.classList.remove(MATH_PENDING_CLASS);
        }
      });
    })
    .catch((e) => { console.warn('KaTeX render error:', e); });
}

const markdownModule = {
  escapeHtml,
  mdToHtml,
  sanitizeAllowedHtml,
  squashOutsideCode,
  renderContent,
  processWithThinking,
  splitThinkingSegments,
  createCollapsible,
  hasUnclosedThinkTag,
  extractThinkingBlocks,
  normalizeThinkingMarkup,
  maskCodeThinkTags,
  unmaskCodeThinkTags,
  wrapReasoning,
  ownReasoning,
  OWN_THINK_OPEN,
  stampThinkingTime,
  thinkOpenerIndex,
  renderMermaid,
  renderMath,
  renderDiagramsForExport,
  EXPORT_RENDER_CSS,
  ensureMermaid,
  ensureKatex
};

export default markdownModule;

const THINK_EXPANDED_KEY = 'outis-thinking-expanded';
function _loadExpandedSet() {
  try { return new Set(Storage.getJSON(THINK_EXPANDED_KEY, [])); }
  catch { return new Set(); }
}
function _saveExpandedSet(set) {
  const arr = [...set];
  if (arr.length > 200) arr.splice(0, arr.length - 200);
  Storage.setJSON(THINK_EXPANDED_KEY, arr);
}
function _hashThinkingContent(el) {
  if (!el) return '';
  const text = (el.textContent || '').trim();
  if (!text) return '';
  let h = 0;
  for (let i = 0; i < text.length; i++) {
    h = (h * 31 + text.charCodeAt(i)) | 0;
  }
  return String(h);
}
function _setThinkingExpanded(content, toggle, header, expanded) {
  if (!content || !toggle) return;
  content.classList.toggle('expanded', expanded);
  toggle.classList.toggle('expanded', expanded);
  const label_el = header?.querySelector('.thinking-header-left span');
  if (label_el) {
    const label = label_el.dataset.label || 'thinking process';
    label_el.textContent = expanded ? `Hide ${label}` : `View ${label}`;
  }
}

function _thinkingParts(header) {
  const section = header.closest('.thinking-section');
  const id = header.dataset.thinkingId;
  const content = (section && [...section.children].find(el => el.classList.contains('thinking-content')))
    || document.getElementById(id);
  const toggle = header.querySelector('.thinking-toggle') || document.getElementById(id + '-toggle');
  return { content, toggle };
}

document.addEventListener('click', function(e) {
  const listMore = e.target.closest?.('a.chat-link[href^="#notes-more-"], a.chat-link[href^="#skills-more-"], a.chat-link[href^="#memories-more-"], a.chat-link[href^="#events-more-"], a.chat-link[href^="#sessions-more-"]');
  if (listMore) {
    e.preventDefault();
    e.stopImmediatePropagation();
    const payload = moreListPayloadFromHref(listMore.getAttribute('href') || '');
    if (!payload.trim()) return;
    const paragraph = listMore.closest('p');
    const insertionPoint = paragraph || listMore;
    if (!insertionPoint.parentElement) return;

    let expanded = insertionPoint.previousElementSibling;
    const isOpen = expanded?.classList.contains('more-list-expanded');
    if (expanded?.classList.contains('more-list-expanded')) {
      if (isOpen) {
        expanded.style.maxHeight = `${expanded.scrollHeight}px`;
        requestAnimationFrame(() => {
          expanded.classList.remove('is-open');
          expanded.style.maxHeight = '0px';
        });
        listMore.setAttribute('aria-expanded', 'false');
        listMore.textContent = listMore.dataset.expandLabel || listMore.textContent;
      } else {
        const content = expanded.querySelector('.more-list-expanded-content');
        listMore.textContent = 'Show less';
        listMore.setAttribute('aria-expanded', 'true');
        expanded.classList.add('is-open');
        expanded.style.maxHeight = `${content?.scrollHeight || expanded.scrollHeight}px`;
      }
      return;
    }

    expanded = document.createElement('div');
    expanded.className = 'more-list-expanded';
    const content = document.createElement('div');
    content.className = 'more-list-expanded-content';
    content.innerHTML = mdToHtml(payload);
    expanded.appendChild(content);
    insertionPoint.insertAdjacentElement('beforebegin', expanded);

    listMore.dataset.expandLabel = listMore.textContent;
    listMore.textContent = 'Show less';
    listMore.setAttribute('aria-expanded', 'true');
    requestAnimationFrame(() => {
      expanded.classList.add('is-open');
      expanded.style.maxHeight = `${content.scrollHeight}px`;
    });
    return;
  }

  const header = e.target.closest('.thinking-header[data-thinking-id]');
  if (!header) return;
  const { content, toggle } = _thinkingParts(header);
  if (!content || !toggle) return;

  const willExpand = !content.classList.contains('expanded');
  _setThinkingExpanded(content, toggle, header, willExpand);

  const hash = _hashThinkingContent(content);
  if (!hash) return;
  const set = _loadExpandedSet();
  if (willExpand) set.add(hash);
  else set.delete(hash);
  _saveExpandedSet(set);
});

(function _watchThinking() {
  if (window._thinkingWatcherWired) return;
  window._thinkingWatcherWired = true;
  const _apply = (root) => {
    if (!root || !root.querySelectorAll) return;
    const sections = root.matches?.('.thinking-section')
      ? [root]
      : [...root.querySelectorAll('.thinking-section')];
    if (!sections.length) return;
    const set = _loadExpandedSet();
    if (!set.size) return;
    for (const sec of sections) {
      const content = sec.querySelector('.thinking-content');
      if (!content) continue;
      if (content.classList.contains('expanded')) continue;
      const hash = _hashThinkingContent(content);
      if (!hash || !set.has(hash)) continue;
      const header = sec.querySelector('.thinking-header[data-thinking-id]');
      const toggle = header ? _thinkingParts(header).toggle : null;
      _setThinkingExpanded(content, toggle, header, true);
    }
  };
  const start = () => {
    const root = document.body;
    if (!root) return;
    _apply(root);
    new MutationObserver((mutations) => {
      for (const m of mutations) {
        for (const node of m.addedNodes) {
          if (node.nodeType === 1) _apply(node);
        }
      }
    }).observe(root, { childList: true, subtree: true });
  };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start, { once: true });
  } else {
    start();
  }
})();

function _endpointNameFromUrl(url) {
  try {
    const parsed = new URL(url, window.location.origin);
    return parsed.host || parsed.hostname || 'Model endpoint';
  } catch (_) {
    return 'Model endpoint';
  }
}

function _appendEndpointAddButtons(root) {
  if (!root || !root.querySelectorAll) return;
  const anchors = root.matches?.('a[href]')
    ? [root]
    : [...root.querySelectorAll('a[href]')];
  for (const anchor of anchors) {
    if (anchor.dataset.endpointAddChecked === '1') continue;
    anchor.dataset.endpointAddChecked = '1';
    const href = anchor.getAttribute('href') || '';
    if (!_isModelEndpointUrl(href)) continue;
    if (anchor.nextElementSibling?.classList?.contains('model-endpoint-add-btn')) continue;

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'model-endpoint-add-btn';
    btn.dataset.endpointUrl = new URL(href, window.location.origin).href.replace(/\/+$/, '');
    btn.title = 'Add this OpenAI-compatible endpoint to the model picker';
    btn.innerHTML = '<span aria-hidden="true">+</span><span>Add to model picker</span>';
    anchor.insertAdjacentElement('afterend', btn);
  }
}

async function _registerEndpointFromButton(btn) {
  const baseUrl = String(btn?.dataset?.endpointUrl || '').trim();
  if (!baseUrl || !_isModelEndpointUrl(baseUrl)) return;
  const original = btn.innerHTML;
  btn.disabled = true;
  btn.innerHTML = '<span aria-hidden="true">...</span><span>Adding</span>';
  try {
    const existingRes = await fetch('/api/model-endpoints', { credentials: 'same-origin' });
    if (existingRes.ok) {
      const endpoints = await existingRes.json();
      const existing = Array.isArray(endpoints)
        ? endpoints.find((ep) => String(ep.base_url || '').replace(/\/+$/, '') === baseUrl)
        : null;
      if (existing) {
        btn.classList.add('added');
        btn.innerHTML = icon('check', { size: 12 }) + '<span>Already added</span>';
        window.dispatchEvent(new CustomEvent('ge:model-endpoints-updated', { detail: { baseUrl } }));
        if (window.modelsModule?.refreshModels) window.modelsModule.refreshModels(true);
        if (window.sessionModule?.updateModelPicker) window.sessionModule.updateModelPicker();
        uiModule.showToast?.(`Already in model picker: ${existing.name || _endpointNameFromUrl(baseUrl)}`);
        return;
      }
    }

    const parsed = new URL(baseUrl, window.location.origin);
    const fd = new FormData();
    fd.append('base_url', baseUrl);
    fd.append('name', _endpointNameFromUrl(baseUrl));
    fd.append('model_type', 'llm');
    fd.append('endpoint_kind', 'auto');
    fd.append('skip_probe', 'true');
    if (/^(localhost|127\.0\.0\.1|0\.0\.0\.0)$/i.test(parsed.hostname)) {
      fd.append('container_local', 'true');
    }
    await apiJson('/api/model-endpoints', { form: fd, fallback: 'Server error' });
    btn.classList.add('added');
    btn.innerHTML = icon('check', { size: 12 }) + '<span>Added</span>';
    window.dispatchEvent(new CustomEvent('ge:model-endpoints-updated', { detail: { baseUrl } }));
    if (window.modelsModule?.refreshModels) await window.modelsModule.refreshModels(true);
    if (window.sessionModule?.updateModelPicker) window.sessionModule.updateModelPicker();
    uiModule.showToast?.(`Model endpoint added: ${_endpointNameFromUrl(baseUrl)}`);
  } catch (err) {
    btn.disabled = false;
    btn.innerHTML = original;
    uiModule.showError?.(`Add endpoint failed: ${err.message || err}`);
  }
}

(function _watchModelEndpointLinks() {
  if (window._modelEndpointLinkWatcherWired) return;
  window._modelEndpointLinkWatcherWired = true;

  document.addEventListener('click', (e) => {
    const btn = e.target.closest?.('.model-endpoint-add-btn');
    if (!btn) return;
    e.preventDefault();
    e.stopPropagation();
    _registerEndpointFromButton(btn);
  });

  const start = () => {
    const root = document.body;
    if (!root) return;
    _appendEndpointAddButtons(root);
    new MutationObserver((mutations) => {
      for (const m of mutations) {
        for (const node of m.addedNodes) {
          if (node.nodeType === 1) _appendEndpointAddButtons(node);
        }
      }
    }).observe(root, { childList: true, subtree: true });
  };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start, { once: true });
  } else {
    start();
  }
})();
