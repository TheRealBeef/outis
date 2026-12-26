import { bodyExcerpt, buildPropertyCard } from './propertyCard.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { placeNear, PLACE_MARGIN } from '../ui/widgets/placement.js';
import { wikiLabel } from '../ui/widgets/wikiLinkText.js';

const WIKI_RE = /\[\[([^\[\]\n]{1,200})\]\]/g;
const SKIP_SELECTOR = 'pre, code, a, textarea, input, .wikilink, [contenteditable="true"]';
const CACHE_MS = 30000;

const _cache = new Map();
const _plain = new WeakSet();
let _observer = null;
let _started = false;
let _timer = null;

const _label = wikiLabel;

function _textNodes(root) {
  const out = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      if (_plain.has(node) || !node.nodeValue || node.nodeValue.indexOf('[[') === -1) return NodeFilter.FILTER_REJECT;
      const parent = node.parentElement;
      if (!parent || parent.closest(SKIP_SELECTOR)) return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    },
  });
  let n;
  while ((n = walker.nextNode())) out.push(n);
  return out;
}

async function _resolve(targets) {
  const now = Date.now();
  const missing = targets.filter(t => !(_cache.has(t) && now - _cache.get(t).at < CACHE_MS));
  if (missing.length) {
    const params = new URLSearchParams();
    missing.slice(0, 100).forEach(t => params.append('targets', t));
    try {
      const res = await fetch('/api/vault/resolve?' + params, { credentials: 'same-origin' });
      const data = res.ok ? await res.json() : { items: {} };
      for (const t of missing) _cache.set(t, { at: now, value: (data.items || {})[t] || null });
    } catch (_) {
      for (const t of missing) _cache.set(t, { at: now, value: null });
    }
  }
  const out = {};
  for (const t of targets) out[t] = _cache.get(t)?.value || null;
  return out;
}

const _matches = new WeakMap();

function _link(raw, page) {
  const el = document.createElement('span');
  el.className = 'wikilink';
  el.setAttribute('role', 'link');
  el.tabIndex = 0;
  el.dataset.path = page.path;
  if (page.id) el.dataset.id = page.id;
  el.dataset.target = raw;
  el.title = page.path;
  el.textContent = _label(raw);
  const matches = Array.isArray(page.matches) ? page.matches : [];
  if (matches.length > 1) {
    _matches.set(el, matches);
    el.classList.add('wikilink-ambiguous');
    el.setAttribute('aria-haspopup', 'menu');
    el.setAttribute('aria-label', `${_label(raw)}: ${matches.length} pages have this name, choose one`);
    el.title = matches.map(m => `${m.path} (${m.kind})`).join('\n');
    el.appendChild(countMarker(matches.length));
  }
  return el;
}

/** Ambiguous link count marker. Digit drawn by CSS (`data-count`), out of textContent. */
export function countMarker(n) {
  const count = document.createElement('span');
  count.className = 'wikilink-count';
  count.setAttribute('aria-hidden', 'true');
  count.dataset.count = String(n);
  return count;
}

/** Candidates of link element ([] if single). */
export function linkMatches(el) { return _matches.get(el) || []; }

/** Turn [[links]] in `root` naming vault pages into links. */
export async function linkify(root) {
  if (!root) return;
  const nodes = _textNodes(root);
  if (!nodes.length) return;
  const targets = new Set();
  for (const node of nodes) {
    for (const m of node.nodeValue.matchAll(WIKI_RE)) targets.add(m[1].trim());
  }
  if (!targets.size) {
    nodes.forEach(n => _plain.add(n));
    return;
  }
  const pages = await _resolve([...targets]);
  for (const node of nodes) {
    if (!node.isConnected) continue;
    const text = node.nodeValue;
    const frag = document.createDocumentFragment();
    let last = 0;
    let changed = false;
    for (const m of text.matchAll(WIKI_RE)) {
      const page = pages[m[1].trim()];
      if (!page) continue;
      if (m.index > last) frag.appendChild(document.createTextNode(text.slice(last, m.index)));
      frag.appendChild(_link(m[1].trim(), page));
      last = m.index + m[0].length;
      changed = true;
    }
    if (!changed) { _plain.add(node); continue; }
    if (last < text.length) {
      const rest = document.createTextNode(text.slice(last));
      _plain.add(rest);
      frag.appendChild(rest);
    }
    node.parentNode.replaceChild(frag, node);
  }
}

function _scan() {
  const box = document.getElementById('chat-history');
  if (!box) return;
  box.querySelectorAll('.msg-ai:not(.streaming)').forEach(msg => { linkify(msg); });
}

function _open(el) { _openPath(el.dataset.path, el.dataset.id); }

/** Open a linkified element from any pane (picker when ambiguous). */
export function openLink(el) {
  if (!el?.dataset?.path) return;
  if (linkMatches(el).length > 1) { _pick(el, true); return; }
  _hidePreview();
  _open(el);
}

function _openPath(path, id) {
  if (!path) return;
  import('../ui/boot/lazyModules.js').then(L => L.lazyOpen(() => L.loaded('library'), mod => mod.openPage(path, id), 'the page'));
}

const PREVIEW_DELAY_MS = 350;
const _cards = new Map();
let _pop = null;
let _showTimer = null;
let _hideTimer = null;
let _popFor = null;

function _fetchPage(path) {
  if (!_cards.has(path)) {
    _cards.set(path, fetch('/api/vault/page?' + new URLSearchParams({ path }), { credentials: 'same-origin' })
      .then(r => (r.ok ? r.json() : null))
      .catch(() => null));
    setTimeout(() => _cards.delete(path), CACHE_MS);
  }
  return _cards.get(path);
}

function _hidePreview() {
  clearTimeout(_showTimer);
  _hidePreviewDom();
  _popFor = null;
}

function _placePreview(pop, el, keepSide = false) {
  placeNear(el, pop, { gap: 6, keepSide, slide: false });
}

async function _showPreview(el) {
  const path = el.dataset.path;
  if (!path) return;
  if (linkMatches(el).length > 1) {
    if (_popFor === el && el.isConnected) _pick(el, false, false);
    return;
  }
  const page = await _fetchPage(path);
  if (!page || _popFor !== el || !el.isConnected) return;
  _hidePreviewDom();
  const pop = document.createElement('div');
  pop.className = 'wikilink-preview';
  pop.setAttribute('role', 'tooltip');
  pop.appendChild(buildPropertyCard(page.frontmatter || {}, { title: page.title || el.textContent, compact: true,
    excerpt: bodyExcerpt(page.body) }));
  pop.addEventListener('mouseenter', () => clearTimeout(_hideTimer));
  pop.addEventListener('mouseleave', () => _scheduleHide());
  document.body.appendChild(pop);
  _pop = pop;
  _unregisterEsc = registerEscapeLayer(() => _hidePreview(), () => _pop === pop);
  _placePreview(pop, el);
}

// Remove popup; picker also anchor, listener, Escape layer.
function _hidePreviewDom() {
  if (_pop) { _pop.remove(); _pop = null; }
  _pickerAnchor = null;
  _pickerSticky = false;
  document.removeEventListener('pointerdown', _outsideDown, true);
  if (_unregisterEsc) { const off = _unregisterEsc; _unregisterEsc = null; off(); }
}

function _scheduleShow(el) {
  clearTimeout(_hideTimer);
  if (_popFor === el && _pop) return;
  clearTimeout(_showTimer);
  _hidePreviewDom();
  _popFor = el;
  _showTimer = setTimeout(() => _showPreview(el), PREVIEW_DELAY_MS);
}

function _scheduleHide() {
  if (_pickerSticky && _pop) return;
  clearTimeout(_hideTimer);
  _hideTimer = setTimeout(_hidePreview, 200);
}


let _pickerAnchor = null;
let _pickerSticky = false;
let _unregisterEsc = null;

function _outsideDown(e) {
  if (!_pop || _pop.contains(e.target) || _pickerAnchor?.contains(e.target)) return;
  closeLinkPicker();
}

/** Close open picker (`refocus` returns focus). */
export function closeLinkPicker({ refocus = false } = {}) {
  const anchor = _pickerAnchor;
  _pickerAnchor = null;
  document.removeEventListener('pointerdown', _outsideDown, true);
  _hidePreview();
  if (refocus && anchor?.isConnected) anchor.focus?.();
}

/**
 * Menu of pages an ambiguous link can mean; `onPick(match)` opens one.
 * `sticky` (default): leaving link keeps it open.
 */
export function openLinkPicker(anchor, matches, onPick, { focus = false, sticky = true } = {}) {
  clearTimeout(_showTimer);
  clearTimeout(_hideTimer);
  _hidePreviewDom();
  _popFor = anchor;
  _pickerAnchor = anchor;
  _pickerSticky = !!sticky;
  const pop = document.createElement('div');
  pop.className = 'wikilink-preview wikilink-picker';
  const menu = document.createElement('div');
  menu.className = 'wikilink-pick-list';
  menu.setAttribute('role', 'menu');
  menu.setAttribute('aria-label', `${matches.length} pages have this name`);
  const head = document.createElement('div');
  head.className = 'wikilink-pick-head';
  head.textContent = `${matches.length} pages have this name`;
  const card = document.createElement('div');
  card.className = 'wikilink-pick-card';
  let cardFor = '';
  const showCard = async (m) => {
    cardFor = m.path;
    const page = await _fetchPage(m.path);
    if (cardFor !== m.path || !pop.isConnected) return;
    card.style.maxHeight = '';
    card.replaceChildren(page ? buildPropertyCard(page.frontmatter || {}, { title: page.title || m.title, compact: true,
      excerpt: bodyExcerpt(page.body) }) : '');
    _placePreview(pop, anchor, true);
    const over = pop.getBoundingClientRect().bottom - (window.innerHeight - PLACE_MARGIN);
    if (over > 0) card.style.maxHeight = `${Math.max(0, card.offsetHeight - over)}px`;
  };
  matches.forEach((m) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'wikilink-pick';
    b.setAttribute('role', 'menuitem');
    b.dataset.path = m.path;
    const t = document.createElement('span');
    t.className = 'wikilink-pick-title';
    t.textContent = m.title || m.path.split('/').pop().replace(/\.md$/i, '');
    const meta = document.createElement('span');
    meta.className = 'wikilink-pick-meta';
    meta.textContent = `${m.kind} · ${m.path}`;
    b.append(t, meta);
    b.addEventListener('mouseenter', () => showCard(m));
    b.addEventListener('focus', () => showCard(m));
    b.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      closeLinkPicker();
      onPick(m);
    });
    menu.appendChild(b);
  });
  menu.addEventListener('keydown', (e) => {
    const items = [...menu.querySelectorAll('.wikilink-pick')];
    const i = items.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      closeLinkPicker({ refocus: true });
    } else if (e.key === 'Tab') {
      closeLinkPicker();
    }
  });
  pop.append(head, menu, card);
  pop.addEventListener('mouseenter', () => clearTimeout(_hideTimer));
  pop.addEventListener('mouseleave', () => { if (!pop.contains(document.activeElement)) _scheduleHide(); });
  pop.addEventListener('focusin', () => clearTimeout(_hideTimer));
  document.body.appendChild(pop);
  _pop = pop;
  _placePreview(pop, anchor);
  document.addEventListener('pointerdown', _outsideDown, true);
  _unregisterEsc = registerEscapeLayer(() => closeLinkPicker({ refocus: true }), () => !!_pop && _pop === pop);
  if (focus) menu.querySelector('.wikilink-pick')?.focus();
  return pop;
}

function _pick(el, focus, sticky = true) {
  openLinkPicker(el, linkMatches(el), (m) => _openPath(m.path, m.id), { focus, sticky });
}

export function initWikiLinks() {
  if (_started) return;
  _started = true;
  document.addEventListener('click', (e) => {
    const el = e.target?.closest?.('#chat-history .wikilink[data-path]');
    if (!el) return;
    e.preventDefault();
    e.stopPropagation();
    if (linkMatches(el).length > 1) {
      if (_pickerAnchor === el && _pop) { clearTimeout(_hideTimer); _pickerSticky = true; }
      else _pick(el, false);
      return;
    }
    _hidePreview();
    _open(el);
  });
  const _hoverTarget = (e) => e.target?.closest?.('#chat-history .wikilink[data-path]');
  document.addEventListener('mouseover', (e) => { const el = _hoverTarget(e); if (el) _scheduleShow(el); });
  document.addEventListener('mouseout', (e) => {
    const el = _hoverTarget(e);
    if (el && !el.contains(e.relatedTarget)) _scheduleHide();
  });
  document.addEventListener('focusin', (e) => { const el = _hoverTarget(e); if (el) _scheduleShow(el); });
  document.addEventListener('focusout', (e) => {
    if (_hoverTarget(e) && !(_pop && _pop.contains(e.relatedTarget))) _scheduleHide();
  });
  document.addEventListener('keydown', (e) => {
    const el = e.target?.closest?.('#chat-history .wikilink[data-path]');
    if (!el) return;
    if (linkMatches(el).length > 1 && (e.key === 'Enter' || e.key === ' ' || e.key === 'ArrowDown')) {
      e.preventDefault();
      _pick(el, true);
      return;
    }
    if (e.key === 'Enter') { e.preventDefault(); _open(el); }
  });
  const start = () => {
    const box = document.getElementById('chat-history');
    if (!box) { setTimeout(start, 500); return; }
    _observer = new MutationObserver(() => {
      clearTimeout(_timer);
      _timer = setTimeout(_scan, 300);
    });
    _observer.observe(box, { childList: true, subtree: true, characterData: true });
    _scan();
  };
  start();
}

export default { initWikiLinks, linkify, openLinkPicker, closeLinkPicker, linkMatches, openLink };
