import { esc } from '../ui/widgets/escape.js';

const DOC_LINK_RE = /(?<!!)\[\[doc:([^[\]\n]{1,300}?)\]\]/gi;
const SKIP_SELECTOR = 'pre, code, a, textarea, input, .cm-vpill, [contenteditable="true"], .mermaid, .katex';
const CACHE_MS = 15000;
const _cache = new Map();

/** {title, heading, label} of one `[[doc:...]]` body. */
export function parseDocLink(inner) {
  const [left, alias] = String(inner || '').split('|');
  const hash = left.indexOf('#');
  const title = (hash >= 0 ? left.slice(0, hash) : left).trim();
  const heading = hash >= 0 ? left.slice(hash + 1).trim() : '';
  const label = (alias || '').trim() || (title + (heading ? ' › ' + heading : ''));
  return { title, heading, label };
}

/** True for the inside of a `[[doc:...]]` link. */
export const isDocLink = raw => /^doc:/i.test(raw) && !!parseDocLink(raw.slice(4)).title;

/** Pill markup for the inside of a link; opening it resolves the title. */
export function docLinkHtml(raw) {
  const { title, heading, label } = parseDocLink(raw.slice(4));
  return `<span class="cm-vpill cm-vpill-doc" data-target="${esc(title)}" data-heading="${esc(heading)}" title="${esc(`Open document "${title}"${heading ? ' at ' + heading : ''}`)}">${esc(label)}</span>`;
}

/** Pill element; marked when no document has the title. */
export function docLinkPill(raw) {
  const box = document.createElement('span');
  box.innerHTML = docLinkHtml(raw);
  const el = box.firstChild;
  const { title } = parseDocLink(raw.slice(4));
  resolveDocTitles([title]).then((found) => {
    if (found[title.toLowerCase()]) return;
    el.classList.replace('cm-vpill-doc', 'cm-vpill-unresolved');
    el.title = `No document named "${title}"`;
  });
  return el;
}

/** All `[[doc:...]]` links in `text`, with offsets. */
export function findDocLinks(text) {
  const out = [];
  for (const m of String(text || '').matchAll(DOC_LINK_RE)) {
    const link = parseDocLink(m[1]);
    if (link.title) out.push({ ...link, start: m.index, end: m.index + m[0].length });
  }
  return out;
}

/** Link containing offset `index`, or null. */
export function docLinkAt(text, index) {
  return findDocLinks(text).find(l => index >= l.start && index <= l.end) || null;
}

/** {lower title: {id, title} | null}; hits cached briefly, misses not. */
export async function resolveDocTitles(titles) {
  const now = Date.now();
  const lows = [...new Set((titles || []).map(t => String(t || '').trim()).filter(Boolean))];
  const missing = lows.filter(t => {
    const hit = _cache.get(t.toLowerCase());
    return !(hit && now - hit.at < CACHE_MS);
  });
  if (missing.length) {
    const params = new URLSearchParams();
    missing.slice(0, 100).forEach(t => params.append('titles', t));
    try {
      const res = await fetch('/api/documents/resolve?' + params, { credentials: 'same-origin' });
      const items = res.ok ? ((await res.json()).items || {}) : {};
      for (const t of missing) {
        if (items[t]) _cache.set(t.toLowerCase(), { at: now, value: items[t] });
        else _cache.delete(t.toLowerCase());
      }
    } catch (_) {
      for (const t of missing) _cache.delete(t.toLowerCase());
    }
  }
  const out = {};
  for (const t of lows) {
    const hit = _cache.get(t.toLowerCase());
    out[t.toLowerCase()] = hit && now - hit.at < CACHE_MS ? hit.value : null;
  }
  return out;
}

/** Forget cached titles (after rename/delete). */
export function clearDocLinkCache() { _cache.clear(); }

function _textNodes(root) {
  const out = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      if (!node.nodeValue || node.nodeValue.toLowerCase().indexOf('[[doc:') === -1) return NodeFilter.FILTER_REJECT;
      const parent = node.parentElement;
      if (!parent || parent.closest(SKIP_SELECTOR)) return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    },
  });
  let n;
  while ((n = walker.nextNode())) out.push(n);
  return out;
}

function _pill(link, doc) {
  const el = document.createElement('span');
  el.className = 'cm-vpill doc-link-pill ' + (doc ? 'cm-vpill-doc' : 'cm-vpill-unresolved');
  el.setAttribute('role', 'link');
  el.tabIndex = 0;
  el.dataset.docTitle = link.title;
  if (link.heading) el.dataset.heading = link.heading;
  if (doc) el.dataset.docId = doc.id;
  el.title = doc ? `Open document "${doc.title}"${link.heading ? ' at ' + link.heading : ''}` : `No document named "${link.title}"`;
  el.textContent = link.label;
  return el;
}

/**
 * Render `[[doc:...]]` in `root` as pills; onOpen({id, title, heading}) / onMissing(title).
 * Returns number of links drawn.
 */
export async function linkifyDocLinks(root, { onOpen, onMissing } = {}) {
  if (!root) return 0;
  root.classList.add('doc-link-host');
  if (!root._docLinkWired) {
    root._docLinkWired = true;
    const act = (el) => {
      if (el.dataset.docId) root._docLinkOpen?.({ id: el.dataset.docId, title: el.dataset.docTitle, heading: el.dataset.heading || '' });
      else root._docLinkMissing?.(el.dataset.docTitle || '');
    };
    root.addEventListener('click', (e) => {
      const el = e.target?.closest?.('.doc-link-pill');
      if (!el || !root.contains(el)) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      act(el);
    });
    root.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      const el = e.target?.closest?.('.doc-link-pill');
      if (!el || !root.contains(el)) return;
      e.preventDefault();
      act(el);
    });
  }
  root._docLinkOpen = onOpen;
  root._docLinkMissing = onMissing;
  const nodes = _textNodes(root);
  if (!nodes.length) return 0;
  const titles = [];
  for (const node of nodes) for (const l of findDocLinks(node.nodeValue)) titles.push(l.title);
  if (!titles.length) return 0;
  const docs = await resolveDocTitles(titles);
  let drawn = 0;
  for (const node of nodes) {
    if (!node.isConnected) continue;
    const text = node.nodeValue;
    const links = findDocLinks(text);
    if (!links.length) continue;
    const frag = document.createDocumentFragment();
    let last = 0;
    for (const l of links) {
      if (l.start > last) frag.appendChild(document.createTextNode(text.slice(last, l.start)));
      frag.appendChild(_pill(l, docs[l.title.toLowerCase()]));
      last = l.end;
      drawn += 1;
    }
    if (last < text.length) frag.appendChild(document.createTextNode(text.slice(last)));
    node.parentNode.replaceChild(frag, node);
  }
  return drawn;
}

/** Swap `[[doc:...]]` for slot tokens before Markdown; then fillDocLinkSlots. */
export function prepareDocLinks(md) {
  const raws = [];
  const text = String(md || '').replace(DOC_LINK_RE, (m) => { raws.push(m); return `DOCLINKSLOT${raws.length - 1}X`; });
  return { text, raws };
}

const SLOT_RE = /DOCLINKSLOT(\d+)X/g;

/** Restore prepareDocLinks slots as pills (raw text in code). */
export async function fillDocLinkSlots(root, raws, handlers = {}) {
  if (!root || !raws?.length) return 0;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: (node) => (node.nodeValue && node.nodeValue.indexOf('DOCLINKSLOT') !== -1 ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT),
  });
  const nodes = [];
  let n;
  while ((n = walker.nextNode())) nodes.push(n);
  for (const node of nodes) {
    node.nodeValue = node.nodeValue.replace(SLOT_RE, (m, i) => raws[Number(i)] ?? m);
  }
  for (const el of root.querySelectorAll('[alt*="DOCLINKSLOT"], [title*="DOCLINKSLOT"]')) {
    for (const a of ['alt', 'title']) {
      const v = el.getAttribute(a);
      if (v && v.includes('DOCLINKSLOT')) el.setAttribute(a, v.replace(SLOT_RE, (m, i) => raws[Number(i)] ?? m));
    }
  }
  return linkifyDocLinks(root, handlers);
}

export default { prepareDocLinks, fillDocLinkSlots, parseDocLink, findDocLinks, docLinkAt, resolveDocTitles, clearDocLinkCache, linkifyDocLinks };
