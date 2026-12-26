import { wikiDialog } from './wikiGallery.js';
import { emptyHtml } from '../ui/widgets/panelStates.js';
import { esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';

const MAX_NODES = 400;
const LABEL_CHARS = 48;
const ROW_H = 30;
const COL_GAP = 46;
const CHAR_W = 7.2;
const PAD_X = 10;
const NODE_H = 22;
const TOGGLE_R = 7;
const ZOOM_MIN = 0.3;
const ZOOM_MAX = 3;
const ZOOM_STEP = 1.2;

const LIST_RE = /^(\s*)(?:[-*+]|\d{1,9}[.)])\s+(?:\[[^\]]\]\s+)?(.*)$/;
const HEAD_RE = /^(#{1,6})\s+(.+?)\s*#*\s*$/;

/** Plain label: links as their shown text, emphasis marks, block ids and trailing tags dropped. */
export function nodeLabel(text) {
  return String(text || '')
    .replace(/!?\[\[([^\]|]*\|)?([^\]]*)\]\]/g, '$2')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/(\*\*|__|==|~~|`)/g, '')
    .replace(/\s\^[A-Za-z0-9-]+\s*$/, '')
    .trim();
}

/** Page body -> {text, pos, children} tree under `title`; at most MAX_NODES nodes. */
export function outlineTree(body, title = '') {
  const root = { text: title || 'Page', pos: 0, level: 0, children: [] };
  const heads = [root];
  let lists = [];
  let fence = null;
  let pos = 0;
  let count = 0;
  for (const line of String(body || '').split('\n')) {
    const at = pos;
    pos += line.length + 1;
    const f = /^\s*(`{3,}|~{3,})/.exec(line);
    if (f) { if (!fence) fence = f[1][0]; else if (f[1][0] === fence) fence = null; continue; }
    if (fence || count >= MAX_NODES) continue;
    const h = HEAD_RE.exec(line);
    if (h) {
      const level = h[1].length;
      while (heads.length > 1 && heads[heads.length - 1].level >= level) heads.pop();
      const node = { text: nodeLabel(h[2]), pos: at, level, children: [] };
      heads[heads.length - 1].children.push(node);
      heads.push(node);
      lists = [];
      count += 1;
      continue;
    }
    const m = LIST_RE.exec(line);
    if (!m || !nodeLabel(m[2])) {
      if (line.trim() && !/^\s/.test(line)) lists = [];
      continue;
    }
    const indent = m[1].replace(/\t/g, '    ').length;
    while (lists.length && lists[lists.length - 1].indent >= indent) lists.pop();
    const parent = lists.length ? lists[lists.length - 1].node : heads[heads.length - 1];
    const node = { text: nodeLabel(m[2]), pos: at, level: 7, children: [] };
    parent.children.push(node);
    lists.push({ indent, node });
    count += 1;
  }
  const keyed = (n, key) => { n.key = key; n.children.forEach((c, i) => keyed(c, `${key}.${i}`)); };
  keyed(root, '0');
  return root;
}

/** Tree -> positioned nodes [{x, y, w, text, full, pos, depth, parent, key, kids, folded, hidden}] and size;
 * `folded` = node keys whose branches are hidden. */
export function layoutTree(root, folded = new Set()) {
  const nodes = [];
  const colW = [];
  const walk = (n, depth) => {
    const full = n.text;
    const text = full.length > LABEL_CHARS ? full.slice(0, LABEL_CHARS - 1) + '…' : full;
    const w = Math.round(text.length * CHAR_W + PAD_X * 2);
    colW[depth] = Math.max(colW[depth] || 0, w);
    const me = { text, full, pos: n.pos, depth, w, key: n.key, kids: [], hidden: 0, folded: false };
    if (n.children.length && folded.has(n.key)) {
      me.folded = true;
      const count = (x) => x.children.reduce((k, c) => k + 1 + count(c), 0);
      me.hidden = count(n);
    } else me.kids = n.children.map(c => walk(c, depth + 1));
    return me;
  };
  const tree = walk(root, 0);
  const colX = [];
  colW.forEach((w, i) => { colX[i] = i ? colX[i - 1] + colW[i - 1] + COL_GAP : 0; });
  let row = 0;
  const place = (n, parent) => {
    n.x = colX[n.depth];
    n.parent = parent;
    if (!n.kids.length) { n.y = row * ROW_H; row += 1; } else {
      n.kids.forEach(k => place(k, n));
      n.y = (n.kids[0].y + n.kids[n.kids.length - 1].y) / 2;
    }
    nodes.push(n);
  };
  place(tree, null);
  const width = (colX[colX.length - 1] || 0) + (colW[colW.length - 1] || 0);
  return { nodes, width, height: Math.max(1, row) * ROW_H };
}

/** SVG markup for a layout (theme colours via CSS classes). */
export function mindMapSvg(lay) {
  const M = 12;
  const W = lay.width + M * 2;
  const H = lay.height + M * 2;
  const cy = n => n.y + M + ROW_H / 2;
  const edges = lay.nodes.filter(n => n.parent).map((n) => {
    const p = n.parent;
    const x1 = p.x + p.w + M;
    const y1 = cy(p);
    const x2 = n.x + M;
    const y2 = cy(n);
    const mx = (x1 + x2) / 2;
    return `<path class="vault-mm-edge" d="M${x1} ${y1} C${mx} ${y1} ${mx} ${y2} ${x2} ${y2}"/>`;
  }).join('');
  const toggle = (n, i) => {
    if (!n.kids.length && !n.folded) return '';
    const x = n.x + M + n.w + TOGGLE_R + 2;
    const y = cy(n);
    const label = n.folded ? `Unfold ${n.full} (${n.hidden} hidden)` : `Fold ${n.full}`;
    return `<g class="vault-mm-toggle" data-i="${i}" tabindex="0" role="button" aria-label="${esc(label)}" aria-expanded="${n.folded ? 'false' : 'true'}">`
      + `<title>${esc(label)}</title><circle cx="${x}" cy="${y}" r="${TOGGLE_R}"/>`
      + `<path d="M${x - 3.5} ${y} H${x + 3.5}${n.folded ? ` M${x} ${y - 3.5} V${y + 3.5}` : ''}"/></g>`;
  };
  const boxes = lay.nodes.map((n, i) => `<g class="vault-mm-node${n.depth === 0 ? ' vault-mm-root' : ''}${n.folded ? ' vault-mm-folded' : ''}" data-i="${i}" tabindex="0" role="button" aria-label="${esc(n.full)}">`
    + `<title>${esc(n.full)}</title><rect x="${n.x + M}" y="${cy(n) - NODE_H / 2}" width="${n.w}" height="${NODE_H}" rx="6"/>`
    + `<text x="${n.x + M + PAD_X}" y="${cy(n) + 4}">${esc(n.text)}</text></g>${toggle(n, i)}`).join('');
  const Wt = W + TOGGLE_R * 2 + 4;
  return `<svg class="vault-mm-svg" xmlns="http://www.w3.org/2000/svg" width="${Wt}" height="${H}" viewBox="0 0 ${Wt} ${H}" data-w="${Wt}" data-h="${H}">${edges}${boxes}</svg>`;
}

/** Dialog with the mind map of `body`; a node click calls onJump(pos) after closing. */
export function openMindMap({ title = '', body = '', onJump = null } = {}) {
  const tree = outlineTree(body, title);
  const dlg = wikiDialog({ title: `Mind map: ${title || 'page'}`, className: 'wiki-mindmap-dialog' });
  if (!tree.children.length) {
    dlg.body.innerHTML = emptyHtml({ text: 'No headings or lists on this page to draw.', compact: true });
    return dlg;
  }
  const folded = new Set();
  let zoom = 1;
  let lay = null;
  dlg.body.innerHTML = `<div class="vault-mm-zoom" role="group" aria-label="Zoom">
      <button type="button" class="doc-action-icon-btn" data-zoom="out" title="Zoom out" aria-label="Zoom out">${icon('minus', { size: 14 })}</button>
      <button type="button" class="doc-action-icon-btn vault-mm-zoom-level" data-zoom="reset" title="Actual size" aria-label="Actual size">100%</button>
      <button type="button" class="doc-action-icon-btn" data-zoom="in" title="Zoom in" aria-label="Zoom in">${icon('plus', { size: 14 })}</button>
      <button type="button" class="doc-action-icon-btn" data-zoom="fold" title="Fold all branches" aria-label="Fold all branches">${icon('minimize-2', { size: 14 })}</button>
      <button type="button" class="doc-action-icon-btn" data-zoom="unfold" title="Unfold all branches" aria-label="Unfold all branches">${icon('maximize-2', { size: 14 })}</button>
    </div><div class="vault-mm"></div>`;
  dlg.foot.innerHTML = '<span class="wiki-dialog-hint">Click a node to go there; + / - folds its branch. Ctrl+wheel or pinch zooms.</span>';
  const host = dlg.body.querySelector('.vault-mm');
  const level = dlg.body.querySelector('.vault-mm-zoom-level');
  const applyZoom = () => {
    const svg = host.querySelector('svg');
    if (!svg) return;
    svg.setAttribute('width', String(Math.round(Number(svg.dataset.w) * zoom)));
    svg.setAttribute('height', String(Math.round(Number(svg.dataset.h) * zoom)));
    level.textContent = `${Math.round(zoom * 100)}%`;
  };
  const setZoom = (z, at = null) => {
    const old = zoom;
    zoom = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, z));
    const r = host.getBoundingClientRect();
    const px = at ? at.x - r.left : r.width / 2;
    const py = at ? at.y - r.top : r.height / 2;
    const cx = (host.scrollLeft + px) / old;
    const cy = (host.scrollTop + py) / old;
    applyZoom();
    host.scrollLeft = cx * zoom - px;
    host.scrollTop = cy * zoom - py;
  };
  const draw = () => {
    lay = layoutTree(tree, folded);
    host.innerHTML = mindMapSvg(lay);
    applyZoom();
  };
  draw();
  const keyOf = (g) => lay.nodes[Number(g.dataset.i)]?.key;
  const flip = (g) => {
    const k = keyOf(g);
    if (!k) return;
    if (folded.has(k)) folded.delete(k); else folded.add(k);
    draw();
    host.querySelector(`.vault-mm-toggle[data-i="${lay.nodes.findIndex(n => n.key === k)}"]`)?.focus();
  };
  const go = (g) => {
    const n = lay.nodes[Number(g.dataset.i)];
    if (!n) return;
    dlg.close(null);
    if (n.depth > 0) onJump?.(n.pos);
  };
  const all = (n, out = []) => { if (n.children.length) { out.push(n.key); n.children.forEach(c => all(c, out)); } return out; };
  dlg.body.addEventListener('click', (e) => {
    const z = e.target.closest('[data-zoom]');
    if (z) {
      const act = z.dataset.zoom;
      if (act === 'in') setZoom(zoom * ZOOM_STEP);
      else if (act === 'out') setZoom(zoom / ZOOM_STEP);
      else if (act === 'reset') setZoom(1);
      else if (act === 'fold') { tree.children.forEach(c => { if (c.children.length) folded.add(c.key); }); draw(); }
      else if (act === 'unfold') { folded.clear(); draw(); }
      return;
    }
    const t = e.target.closest('.vault-mm-toggle');
    if (t) { flip(t); return; }
    const g = e.target.closest('.vault-mm-node');
    if (g) go(g);
  });
  dlg.body.addEventListener('keydown', (e) => {
    const t = e.target.closest?.('.vault-mm-toggle');
    const g = e.target.closest?.('.vault-mm-node');
    if ((t || g) && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); if (t) flip(t); else go(g); }
    else if (e.key === '+' || e.key === '=') { e.preventDefault(); setZoom(zoom * ZOOM_STEP); }
    else if (e.key === '-') { e.preventDefault(); setZoom(zoom / ZOOM_STEP); }
  });
  host.addEventListener('wheel', (e) => {
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    setZoom(zoom * Math.exp(-e.deltaY * 0.0025), { x: e.clientX, y: e.clientY });
  }, { passive: false });
  const pts = new Map();
  let pinch = null;
  host.addEventListener('pointerdown', (e) => {
    if (e.pointerType !== 'touch') return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pts.size === 2) {
      const [a, b] = [...pts.values()];
      pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, z: zoom };
    }
  });
  host.addEventListener('pointermove', (e) => {
    if (!pts.has(e.pointerId)) return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pinch && pts.size === 2) {
      const [a, b] = [...pts.values()];
      setZoom(pinch.z * (Math.hypot(a.x - b.x, a.y - b.y) / pinch.d), { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
    }
  });
  const lift = (e) => { pts.delete(e.pointerId); if (pts.size < 2) pinch = null; };
  host.addEventListener('pointerup', lift);
  host.addEventListener('pointercancel', lift);
  dlg.mindMap = { setZoom, zoom: () => zoom, folded, all: () => all(tree) };
  return dlg;
}
