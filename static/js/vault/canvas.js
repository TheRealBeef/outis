import { wikiDialog } from './wikiGallery.js';
import { loadingHtml, errorHtml, emptyHtml } from '../ui/widgets/panelStates.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { mdToHtml } from '../ui/widgets/markdown.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { clamp } from '../ui/widgets/placement.js';

export const AUTOSAVE_MS = 800;
export const ZOOM_MIN = 0.1;
export const ZOOM_MAX = 4;
export const DEFAULT_SIZE = { text: [260, 140], file: [400, 300], link: [400, 260], group: [600, 400] };
export const SIDES = ['top', 'right', 'bottom', 'left'];
export const COLOUR_VARS = { 1: 'var(--red)', 2: 'var(--hl-number)', 3: 'var(--hl-string)',
  4: 'var(--green)', 5: 'var(--hl-builtin)', 6: 'var(--hl-keyword)' };
const COLOUR_NAMES = { 1: 'Red', 2: 'Orange', 3: 'Yellow', 4: 'Green', 5: 'Cyan', 6: 'Purple' };
const UNDO_MAX = 100;

const _i = (name) => icon(name, { size: 14 });

/** CSS colour of a canvas colour value ('' when none). */
export function colourCss(c) {
  if (!c) return '';
  if (COLOUR_VARS[c]) return COLOUR_VARS[c];
  return /^#[0-9a-f]{6}$/i.test(c) ? c : '';
}

export function newId() {
  const a = new Uint8Array(8);
  crypto.getRandomValues(a);
  return [...a].map(b => b.toString(16).padStart(2, '0')).join('');
}

/** Point on side ``side`` of node ``n``. */
export function anchor(n, side) {
  switch (side) {
    case 'top': return [n.x + n.width / 2, n.y];
    case 'bottom': return [n.x + n.width / 2, n.y + n.height];
    case 'left': return [n.x, n.y + n.height / 2];
    default: return [n.x + n.width, n.y + n.height / 2];
  }
}

/** Sides facing each other for two nodes (used when an edge names none). */
export function facingSides(a, b) {
  const ax = a.x + a.width / 2, ay = a.y + a.height / 2, bx = b.x + b.width / 2, by = b.y + b.height / 2;
  const dx = bx - ax, dy = by - ay;
  if (Math.abs(dx) >= Math.abs(dy)) return dx >= 0 ? ['right', 'left'] : ['left', 'right'];
  return dy >= 0 ? ['bottom', 'top'] : ['top', 'bottom'];
}

const _NORMAL = { top: [0, -1], bottom: [0, 1], left: [-1, 0], right: [1, 0] };

/** SVG path ``d`` of an edge between two nodes (cubic, leaving each side straight out). */
export function edgePath(from, to, fromSide, toSide) {
  const [fs, ts] = (!fromSide || !toSide) ? facingSides(from, to) : [fromSide, toSide];
  const [x1, y1] = anchor(from, fromSide || fs);
  const [x2, y2] = anchor(to, toSide || ts);
  const d = Math.max(40, Math.hypot(x2 - x1, y2 - y1) / 3);
  const [n1x, n1y] = _NORMAL[fromSide || fs];
  const [n2x, n2y] = _NORMAL[toSide || ts];
  return `M ${x1} ${y1} C ${x1 + n1x * d} ${y1 + n1y * d}, ${x2 + n2x * d} ${y2 + n2y * d}, ${x2} ${y2}`;
}

/** Nodes fully inside group ``g`` (they move with it). */
export function insideGroup(nodes, g) {
  return nodes.filter(n => n !== g && n.x >= g.x && n.y >= g.y
    && n.x + n.width <= g.x + g.width && n.y + n.height <= g.y + g.height);
}

/** Bounding box of nodes, or null. */
export function bounds(nodes) {
  if (!nodes.length) return null;
  const x0 = Math.min(...nodes.map(n => n.x)), y0 = Math.min(...nodes.map(n => n.y));
  const x1 = Math.max(...nodes.map(n => n.x + n.width)), y1 = Math.max(...nodes.map(n => n.y + n.height));
  return { x: x0, y: y0, width: x1 - x0, height: y1 - y0 };
}

/** Pan / zoom that shows ``box`` in a ``w`` x ``h`` viewport with a margin. */
export function fitView(box, w, h, margin = 40) {
  if (!box) return { x: w / 2, y: h / 2, z: 1 };
  const z = clamp(Math.min((w - 2 * margin) / Math.max(1, box.width), (h - 2 * margin) / Math.max(1, box.height)), ZOOM_MIN, 1);
  return { x: (w - box.width * z) / 2 - box.x * z, y: (h - box.height * z) / 2 - box.y * z, z };
}

/** Pan after zooming to ``z2`` around viewport point (px, py). */
export function zoomAt(view, z2, px, py) {
  const z = clamp(z2, ZOOM_MIN, ZOOM_MAX);
  const wx = (px - view.x) / view.z, wy = (py - view.y) / view.z;
  return { x: px - wx * z, y: py - wy * z, z };
}

/** Nearest side of ``n`` to world point (x, y). */
export function nearestSide(n, x, y) {
  let best = 'right', dist = Infinity;
  for (const s of SIDES) {
    const [ax, ay] = anchor(n, s);
    const d = Math.hypot(ax - x, ay - y);
    if (d < dist) { dist = d; best = s; }
  }
  return best;
}

function _fileKind(path) {
  const p = String(path || '').toLowerCase();
  if (p.endsWith('.md')) return 'page';
  if (/\.(png|jpe?g|gif|webp|svg|bmp|avif)$/.test(p)) return 'image';
  return 'file';
}

function _host(url) {
  try { return new URL(url).host; } catch (_) { return url; }
}

class CanvasEditor {
  constructor(root, path, opts = {}) {
    this.root = root;
    this.path = path;
    this.opts = opts;
    this.doc = { nodes: [], edges: [] };
    this.hash = '';
    this.view = { x: 0, y: 0, z: 1 };
    this.sel = new Set();
    this.selEdge = null;
    this.undo = [];
    this.redo = [];
    this.saveTimer = null;
    this.saving = null;
    this.dirty = false;
    this.pageCache = new Map();
  }

  async load() {
    this.root.innerHTML = loadingHtml('Loading canvas…');
    let data;
    try {
      data = await apiJson('/api/vault/canvas?' + new URLSearchParams({ path: this.path }));
    } catch (err) {
      this.root.innerHTML = errorHtml({ text: err.message || "Couldn't open the canvas." });
      return false;
    }
    this._take(data);
    this._build();
    this.fit();
    return true;
  }

  _take(data) {
    this.path = data.path || this.path;
    this.doc = data.canvas || { nodes: [], edges: [] };
    this.hash = data.hash || '';
    this.untrusted = data.trusted === false;
  }

  _build() {
    const btn = (act, label, ic, title) => `<button type="button" class="memory-toolbar-btn wiki-canvas-btn" data-act="${act}" title="${_esc(title)}" aria-label="${_esc(title)}">${_i(ic)}<span>${_esc(label)}</span></button>`;
    this.root.innerHTML = `
      <div class="wiki-canvas-bar" role="toolbar" aria-label="Canvas tools">
        ${btn('add-text', 'Text', 'type', 'Add a text card (or double-click the background)')}
        ${btn('add-page', 'Page', 'file-text', 'Add a card showing a wiki page')}
        ${btn('add-link', 'Link', 'link', 'Add a card for a web address')}
        ${btn('add-group', 'Group', 'square-dashed', 'Add a group; cards inside it move with it')}
        <span class="wiki-canvas-sep"></span>
        ${btn('colour', 'Colour', 'palette', 'Colour of the selected cards or connection')}
        ${btn('delete', 'Delete', 'trash-2', 'Delete the selection (Delete key)')}
        <span class="wiki-canvas-sep"></span>
        ${btn('zoom-out', '', 'zoom-out', 'Zoom out')}
        <span class="wiki-canvas-zoom" aria-live="polite">100%</span>
        ${btn('zoom-in', '', 'zoom-in', 'Zoom in')}
        ${btn('fit', 'Fit', 'maximize', 'Show every card')}
        ${btn('history', 'History', 'history', 'Earlier versions of this canvas')}
        <span class="wiki-canvas-status" aria-live="polite"></span>
      </div>
      <div class="wiki-canvas-conflict" hidden></div>
      <div class="wiki-canvas-view" tabindex="0" aria-label="Canvas">
        <div class="wiki-canvas-world">
          <svg class="wiki-canvas-edges" aria-hidden="true"><defs>
            <marker id="wiki-canvas-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="context-stroke"/></marker>
          </defs><g class="wiki-canvas-edge-layer"></g></svg>
          <div class="wiki-canvas-nodes"></div>
        </div>
        <div class="wiki-canvas-empty" hidden>${emptyHtml({ text: 'Empty canvas: add a card from the bar above, or double-click here.' })}</div>
      </div>`;
    this.bar = this.root.querySelector('.wiki-canvas-bar');
    this.viewEl = this.root.querySelector('.wiki-canvas-view');
    this.world = this.root.querySelector('.wiki-canvas-world');
    this.nodesEl = this.root.querySelector('.wiki-canvas-nodes');
    this.edgeLayer = this.root.querySelector('.wiki-canvas-edge-layer');
    this.statusEl = this.root.querySelector('.wiki-canvas-status');
    this.conflictEl = this.root.querySelector('.wiki-canvas-conflict');
    this.bar.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-act]');
      if (b) this._act(b.dataset.act, b);
    });
    this._wireView();
    this.render();
    if (this.untrusted) this._status('From outside: check before relying on it');
  }

  // ── view ────────────────────────────────────────────────────────

  _applyView() {
    this.world.style.transform = `translate(${this.view.x}px, ${this.view.y}px) scale(${this.view.z})`;
    const z = this.root.querySelector('.wiki-canvas-zoom');
    if (z) z.textContent = `${Math.round(this.view.z * 100)}%`;
  }

  fit() {
    const r = this.viewEl.getBoundingClientRect();
    this.view = fitView(bounds(this.doc.nodes), r.width || 800, r.height || 500);
    this._applyView();
  }

  zoomBy(f, px, py) {
    const r = this.viewEl.getBoundingClientRect();
    this.view = zoomAt(this.view, this.view.z * f, px ?? r.width / 2, py ?? r.height / 2);
    this._applyView();
  }

  _toWorld(ev) {
    const r = this.viewEl.getBoundingClientRect();
    return [(ev.clientX - r.left - this.view.x) / this.view.z, (ev.clientY - r.top - this.view.y) / this.view.z];
  }

  _centre() {
    const r = this.viewEl.getBoundingClientRect();
    return [(r.width / 2 - this.view.x) / this.view.z, (r.height / 2 - this.view.y) / this.view.z];
  }

  // ── rendering ───────────────────────────────────────────────────

  render() {
    const nodes = this.doc.nodes;
    this.root.querySelector('.wiki-canvas-empty').hidden = nodes.length > 0;
    const order = [...nodes.filter(n => n.type === 'group'), ...nodes.filter(n => n.type !== 'group')];
    this.nodesEl.innerHTML = order.map(n => this._nodeHtml(n)).join('');
    for (const el of this.nodesEl.querySelectorAll('.wiki-canvas-node')) this._place(el, this._node(el.dataset.id));
    this._fillPages();
    this.renderEdges();
    this._applyView();
  }

  _node(id) { return this.doc.nodes.find(n => n.id === id); }

  _place(el, n) {
    if (!el || !n) return;
    el.style.left = `${n.x}px`;
    el.style.top = `${n.y}px`;
    el.style.width = `${n.width}px`;
    el.style.height = `${n.height}px`;
  }

  _nodeHtml(n) {
    const c = colourCss(n.color);
    const sel = this.sel.has(n.id) ? ' is-selected' : '';
    const style = c ? ` style="--canvas-colour:${c}"` : '';
    const dots = SIDES.map(s => `<span class="wiki-canvas-dot" data-side="${s}" title="Drag to connect"></span>`).join('');
    let inner = '';
    if (n.type === 'text') {
      inner = `<div class="wiki-canvas-text md-content">${mdToHtml(n.text || '')}</div>`;
    } else if (n.type === 'file') {
      const kind = _fileKind(n.file);
      const name = String(n.file).split('/').pop();
      if (kind === 'image') {
        inner = `<img class="wiki-canvas-img" alt="${_esc(name)}" src="/api/vault/file?${new URLSearchParams({ path: n.file, thumb: '1' })}">`;
      } else {
        inner = `<div class="wiki-canvas-file-head">${_i(kind === 'page' ? 'file-text' : 'file')}<span>${_esc(name.replace(/\.md$/i, ''))}${n.subpath ? _esc(n.subpath) : ''}</span></div>`
          + (kind === 'page' ? `<div class="wiki-canvas-page md-content" data-page="${_esc(n.file)}">${loadingHtml('')}</div>` : '');
      }
    } else if (n.type === 'link') {
      inner = `<div class="wiki-canvas-file-head">${_i('link')}<span>${_esc(_host(n.url))}</span></div><div class="wiki-canvas-url">${_esc(n.url)}</div>`;
    } else {
      inner = `<div class="wiki-canvas-group-label">${_esc(n.label || '')}</div>`;
    }
    return `<div class="wiki-canvas-node wiki-canvas-${n.type}${sel}${c ? ' has-colour' : ''}" data-id="${_esc(n.id)}" tabindex="-1"${style}>${inner}${dots}<span class="wiki-canvas-resize" title="Drag to resize"></span></div>`;
  }

  async _fillPages() {
    for (const el of this.nodesEl.querySelectorAll('.wiki-canvas-page[data-page]')) {
      const path = el.dataset.page;
      let html = this.pageCache.get(path);
      if (html === undefined) {
        try {
          const page = await apiJson('/api/vault/page?' + new URLSearchParams({ path }));
          html = mdToHtml(String(page.body || '').slice(0, 4000));
        } catch (_) {
          html = errorHtml({ text: 'Page not found', compact: true });
        }
        this.pageCache.set(path, html);
      }
      if (el.isConnected) el.innerHTML = html;
    }
  }

  renderEdges() {
    const byId = new Map(this.doc.nodes.map(n => [n.id, n]));
    this.edgeLayer.innerHTML = this.doc.edges.map(e => {
      const a = byId.get(e.fromNode), b = byId.get(e.toNode);
      if (!a || !b) return '';
      const d = edgePath(a, b, e.fromSide, e.toSide);
      const c = colourCss(e.color) || 'var(--fg)';
      const sel = this.selEdge === e.id ? ' is-selected' : '';
      const start = e.fromEnd === 'arrow' ? ' marker-start="url(#wiki-canvas-arrow)"' : '';
      const end = (e.toEnd || 'arrow') === 'arrow' ? ' marker-end="url(#wiki-canvas-arrow)"' : '';
      let label = '';
      if (e.label) {
        const [fs, ts] = (!e.fromSide || !e.toSide) ? facingSides(a, b) : [e.fromSide, e.toSide];
        const [x1, y1] = anchor(a, e.fromSide || fs), [x2, y2] = anchor(b, e.toSide || ts);
        label = `<text class="wiki-canvas-edge-label" x="${(x1 + x2) / 2}" y="${(y1 + y2) / 2 - 6}" text-anchor="middle">${_esc(e.label)}</text>`;
      }
      return `<g class="wiki-canvas-edge${sel}" data-edge="${_esc(e.id)}" style="color:${c}"><path class="wiki-canvas-edge-hit" d="${d}"/><path class="wiki-canvas-edge-line" d="${d}" stroke="currentColor"${start}${end}/>${label}</g>`;
    }).join('');
  }

  _select(ids, edge = null) {
    this.sel = new Set(ids);
    this.selEdge = edge;
    for (const el of this.nodesEl.querySelectorAll('.wiki-canvas-node')) el.classList.toggle('is-selected', this.sel.has(el.dataset.id));
    for (const el of this.edgeLayer.querySelectorAll('.wiki-canvas-edge')) el.classList.toggle('is-selected', el.dataset.edge === edge);
  }

  // ── changes, undo, autosave ─────────────────────────────────────

  _snapshot() {
    this.undo.push(JSON.stringify(this.doc));
    if (this.undo.length > UNDO_MAX) this.undo.shift();
    this.redo = [];
  }

  changed() {
    this.dirty = true;
    this._status('Unsaved');
    clearTimeout(this.saveTimer);
    this.saveTimer = setTimeout(() => this.save(), AUTOSAVE_MS);
  }

  undoStep(back = true) {
    const from = back ? this.undo : this.redo;
    const to = back ? this.redo : this.undo;
    if (!from.length) return;
    to.push(JSON.stringify(this.doc));
    this.doc = JSON.parse(from.pop());
    this.sel.clear();
    this.selEdge = null;
    this.render();
    this.changed();
  }

  _status(text) { if (this.statusEl) this.statusEl.textContent = text; }

  async save({ force = false } = {}) {
    clearTimeout(this.saveTimer);
    if (!this.dirty && !force) return true;
    if (this.saving) { await this.saving; if (!this.dirty) return true; }
    this.dirty = false;
    this._status('Saving…');
    const body = { path: this.path, hash: this.hash, canvas: this.doc };
    this.saving = (async () => {
      const res = await fetch('/api/vault/canvas', { method: 'PUT', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      if (res.status === 409) {
        const data = await res.json().catch(() => ({}));
        this._conflict(data.disk || {});
        return false;
      }
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        this.dirty = true;
        this._status('Not saved: ' + (data.detail || res.statusText));
        return false;
      }
      const data = await res.json();
      this.hash = data.hash || this.hash;
      this._status(this.dirty ? 'Unsaved' : 'Saved');
      return true;
    })().catch((err) => { this.dirty = true; this._status('Not saved: ' + (err.message || 'network error')); return false; })
      .finally(() => { this.saving = null; });
    return this.saving;
  }

  _conflict(disk) {
    this.dirty = true;
    this._status('Not saved');
    const el = this.conflictEl;
    el.hidden = false;
    el.innerHTML = `<span>This canvas changed somewhere else since you opened it.</span>
      <button type="button" class="confirm-btn confirm-btn-secondary" data-c="reload">Load theirs</button>
      <button type="button" class="confirm-btn confirm-btn-primary" data-c="mine">Keep mine</button>`;
    el.onclick = async (e) => {
      const b = e.target.closest('button[data-c]');
      if (!b) return;
      el.hidden = true;
      if (b.dataset.c === 'reload') {
        this.dirty = false;
        if (disk.canvas) { this.doc = disk.canvas; this.hash = disk.hash; this.render(); this._status('Loaded the newer copy'); } else await this.load();
      } else {
        this.hash = disk.hash || this.hash;
        this.dirty = true;
        await this.save();
      }
    };
  }

  // ── adding ──────────────────────────────────────────────────────

  addNode(type, fields = {}, at = null) {
    const [w, h] = DEFAULT_SIZE[type];
    const [cx, cy] = at || this._centre();
    const n = { id: newId(), type, x: Math.round(cx - w / 2), y: Math.round(cy - h / 2), width: w, height: h, ...fields };
    this._snapshot();
    if (type === 'group') this.doc.nodes.unshift(n); else this.doc.nodes.push(n);
    this.sel = new Set([n.id]);
    this.selEdge = null;
    this.render();
    this.changed();
    return n;
  }

  addEdge(from, fromSide, to, toSide) {
    if (from === to) return null;
    const e = { id: newId(), fromNode: from, fromSide, toNode: to, toSide, toEnd: 'arrow' };
    this._snapshot();
    this.doc.edges.push(e);
    this.renderEdges();
    this.changed();
    return e;
  }

  removeSelected() {
    if (!this.sel.size && !this.selEdge) return;
    this._snapshot();
    if (this.selEdge) this.doc.edges = this.doc.edges.filter(e => e.id !== this.selEdge);
    if (this.sel.size) {
      this.doc.nodes = this.doc.nodes.filter(n => !this.sel.has(n.id));
      this.doc.edges = this.doc.edges.filter(e => !this.sel.has(e.fromNode) && !this.sel.has(e.toNode));
    }
    this.sel.clear();
    this.selEdge = null;
    this.render();
    this.changed();
  }

  setColour(c) {
    if (!this.sel.size && !this.selEdge) return;
    this._snapshot();
    for (const n of this.doc.nodes) if (this.sel.has(n.id)) { if (c) n.color = c; else delete n.color; }
    for (const e of this.doc.edges) if (e.id === this.selEdge) { if (c) e.color = c; else delete e.color; }
    this.render();
    this.changed();
  }

  async _act(act, btn) {
    if (act === 'add-text') {
      const n = this.addNode('text', { text: '' });
      this.editText(n.id);
    } else if (act === 'add-page') {
      const page = await pickWikiPage();
      if (page) this.addNode('file', { file: page });
    } else if (act === 'add-link') {
      const url = await window.uiModule?.styledPrompt?.('Web address (https://…)', { title: 'Link card', placeholder: 'https://', maxLength: 2000, confirmText: 'Add' });
      if (url == null) return;
      if (!/^https?:\/\/\S+$/i.test(url.trim())) { window.uiModule?.showToast?.('A link card needs an http:// or https:// address'); return; }
      this.addNode('link', { url: url.trim() });
    } else if (act === 'add-group') {
      this.addNode('group', { label: 'Group' });
    } else if (act === 'delete') {
      this.removeSelected();
    } else if (act === 'colour') {
      const { openContextMenu } = await import('../ui/widgets/contextMenu.js');
      const r = btn.getBoundingClientRect();
      openContextMenu([{ label: 'No colour', action: () => this.setColour('') },
        ...Object.entries(COLOUR_NAMES).map(([k, label]) => ({ label, action: () => this.setColour(k) }))],
      { x: r.left, y: r.bottom + 4 });
    } else if (act === 'zoom-in') this.zoomBy(1.25);
    else if (act === 'zoom-out') this.zoomBy(0.8);
    else if (act === 'fit') this.fit();
    else if (act === 'history') this.showHistory();
  }

  // ── editing in place ────────────────────────────────────────────

  editText(id) {
    const n = this._node(id);
    const el = this.nodesEl.querySelector(`.wiki-canvas-node[data-id="${CSS.escape(id)}"]`);
    if (!n || !el) return;
    if (n.type === 'group') {
      window.uiModule?.styledPrompt?.('Group name', { title: 'Group', defaultValue: n.label || '', maxLength: 200 }).then((v) => {
        if (v == null) return;
        this._snapshot();
        n.label = v.trim();
        this.render();
        this.changed();
      });
      return;
    }
    if (n.type === 'link') { window.open(n.url, '_blank', 'noopener'); return; }
    if (n.type === 'file') {
      if (_fileKind(n.file) === 'page' && this.opts.onOpenPage) this.opts.onOpenPage(n.file, n.subpath || '');
      return;
    }
    const ta = document.createElement('textarea');
    ta.className = 'wiki-canvas-editing';
    ta.value = n.text || '';
    ta.setAttribute('aria-label', 'Card text (Markdown)');
    el.querySelector('.wiki-canvas-text')?.replaceWith(ta);
    el.classList.add('is-editing');
    ta.focus();
    const done = () => {
      if (!ta.isConnected) return;
      if (ta.value !== (n.text || '')) { this._snapshot(); n.text = ta.value; this.changed(); }
      this.render();
    };
    ta.addEventListener('blur', done);
    ta.addEventListener('keydown', (e) => {
      e.stopPropagation();
      if (e.key === 'Escape') { e.preventDefault(); ta.blur(); }
    });
  }

  editEdgeLabel(id) {
    const e = this.doc.edges.find(x => x.id === id);
    if (!e) return;
    window.uiModule?.styledPrompt?.('Connection label', { title: 'Label', defaultValue: e.label || '', maxLength: 200 }).then((v) => {
      if (v == null) return;
      this._snapshot();
      if (v.trim()) e.label = v.trim(); else delete e.label;
      this.renderEdges();
      this.changed();
    });
  }

  // ── pointer work ────────────────────────────────────────────────

  _wireView() {
    const v = this.viewEl;
    v.addEventListener('wheel', (e) => {
      e.preventDefault();
      const r = v.getBoundingClientRect();
      if (e.ctrlKey || e.metaKey || !e.shiftKey) this.zoomBy(e.deltaY < 0 ? 1.1 : 1 / 1.1, e.clientX - r.left, e.clientY - r.top);
      else { this.view.x -= e.deltaX || e.deltaY; this._applyView(); }
    }, { passive: false });
    v.addEventListener('dblclick', (e) => {
      const nodeEl = e.target.closest('.wiki-canvas-node');
      const edgeEl = e.target.closest('.wiki-canvas-edge');
      if (nodeEl) { this.editText(nodeEl.dataset.id); return; }
      if (edgeEl) { this.editEdgeLabel(edgeEl.dataset.edge); return; }
      const n = this.addNode('text', { text: '' }, this._toWorld(e));
      this.editText(n.id);
    });
    v.addEventListener('keydown', (e) => {
      if (e.target.closest('textarea, input')) return;
      if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); this.removeSelected(); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); this.undoStep(!e.shiftKey); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') { e.preventDefault(); this.undoStep(false); }
      else if (e.key === 'Escape' && (this.sel.size || this.selEdge)) { e.preventDefault(); e.stopPropagation(); this._select([]); }
    });
    v.addEventListener('pointerdown', (e) => this._down(e));
  }

  _down(e) {
    if (e.button !== 0 || e.target.closest('textarea, input, a')) return;
    const v = this.viewEl;
    v.focus({ preventScroll: true });
    const nodeEl = e.target.closest('.wiki-canvas-node');
    const edgeEl = e.target.closest('.wiki-canvas-edge');
    const start = [e.clientX, e.clientY];
    let move = null, up = null;
    if (edgeEl && !nodeEl) {
      this._select([], edgeEl.dataset.edge);
      return;
    }
    if (!nodeEl) {
      this._select([]);
      const v0 = { ...this.view };
      v.classList.add('is-panning');
      move = (ev) => { this.view.x = v0.x + ev.clientX - start[0]; this.view.y = v0.y + ev.clientY - start[1]; this._applyView(); };
      up = () => v.classList.remove('is-panning');
    } else {
      const id = nodeEl.dataset.id;
      const n = this._node(id);
      if (!n) return;
      const dot = e.target.closest('.wiki-canvas-dot');
      const resize = e.target.closest('.wiki-canvas-resize');
      if (dot) {
        const side = dot.dataset.side;
        const temp = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        temp.setAttribute('class', 'wiki-canvas-edge-line wiki-canvas-edge-temp');
        temp.setAttribute('stroke', 'currentColor');
        this.edgeLayer.appendChild(temp);
        const [ax, ay] = anchor(n, side);
        move = (ev) => { const [wx, wy] = this._toWorld(ev); temp.setAttribute('d', `M ${ax} ${ay} L ${wx} ${wy}`); };
        up = (ev) => {
          temp.remove();
          const target = document.elementFromPoint(ev.clientX, ev.clientY)?.closest?.('.wiki-canvas-node');
          const t = target && this._node(target.dataset.id);
          if (t && t.id !== n.id) {
            const [wx, wy] = this._toWorld(ev);
            const toSide = target.contains(document.elementFromPoint(ev.clientX, ev.clientY)?.closest?.('.wiki-canvas-dot'))
              ? document.elementFromPoint(ev.clientX, ev.clientY).closest('.wiki-canvas-dot').dataset.side : nearestSide(t, wx, wy);
            this.addEdge(n.id, side, t.id, toSide);
          }
        };
      } else {
        if (e.shiftKey) { const s = new Set(this.sel); s.has(id) ? s.delete(id) : s.add(id); this._select([...s]); }
        else if (!this.sel.has(id)) this._select([id]);
        const moving = resize ? [n] : this.doc.nodes.filter(x => this.sel.has(x.id));
        for (const g of [...moving]) if (g.type === 'group' && !resize) for (const c of insideGroup(this.doc.nodes, g)) if (!moving.includes(c)) moving.push(c);
        const orig = moving.map(x => ({ x: x.x, y: x.y, w: x.width, h: x.height }));
        let snapped = false;
        move = (ev) => {
          const dx = (ev.clientX - start[0]) / this.view.z, dy = (ev.clientY - start[1]) / this.view.z;
          if (!snapped && Math.hypot(dx, dy) < 2) return;
          if (!snapped) { this._snapshot(); snapped = true; }
          moving.forEach((x, i) => {
            if (resize) { x.width = Math.max(60, Math.round(orig[i].w + dx)); x.height = Math.max(40, Math.round(orig[i].h + dy)); }
            else { x.x = Math.round(orig[i].x + dx); x.y = Math.round(orig[i].y + dy); }
            this._place(this.nodesEl.querySelector(`.wiki-canvas-node[data-id="${CSS.escape(x.id)}"]`), x);
          });
          this.renderEdges();
        };
        up = () => { if (snapped) this.changed(); };
      }
    }
    v.setPointerCapture?.(e.pointerId);
    const onMove = (ev) => move && move(ev);
    const onUp = (ev) => {
      v.removeEventListener('pointermove', onMove);
      v.removeEventListener('pointerup', onUp);
      v.removeEventListener('pointercancel', onUp);
      try { v.releasePointerCapture?.(e.pointerId); } catch (_) { /* released */ }
      up && up(ev);
    };
    v.addEventListener('pointermove', onMove);
    v.addEventListener('pointerup', onUp);
    v.addEventListener('pointercancel', onUp);
  }

  // ── history ─────────────────────────────────────────────────────

  async showHistory() {
    await this.save();
    const dlg = wikiDialog({ title: 'Canvas history', className: 'wiki-canvas-history' });
    dlg.body.innerHTML = loadingHtml('Loading versions…');
    let data;
    try {
      const info = await apiJson('/api/vault/canvas?' + new URLSearchParams({ path: this.path }));
      data = await apiJson('/api/vault/history?' + new URLSearchParams({ id: info.id }));
    } catch (err) {
      dlg.body.innerHTML = errorHtml({ text: err.message || "Couldn't load the history." });
      return;
    }
    const rows = (data.versions || []).filter(v => v.op !== 'delete');
    dlg.body.innerHTML = rows.length ? `<ul class="wiki-page-list">${rows.map(v => `
      <li><button type="button" class="wiki-page-item" data-v="${v.v}" ${v.current ? 'disabled' : ''}>
        ${_i('history')}<span class="wiki-page-item-title">${_esc(fmtDateTime(v.ts))} · ${_esc(v.author)}${v.reason ? ' · ' + _esc(v.reason) : ''}</span>
        <span class="wiki-dialog-hint">${v.current ? 'current' : 'Restore'}</span></button></li>`).join('')}</ul>`
      : emptyHtml({ text: 'No earlier versions yet.' });
    dlg.body.addEventListener('click', async (e) => {
      const b = e.target.closest('button[data-v]');
      if (!b || b.disabled) return;
      try {
        await apiJson('/api/vault/restore', { body: { id: data.id, v: Number(b.dataset.v), hash: data.hash } });
        dlg.close(null);
        await this.load();
        window.uiModule?.showToast?.('Canvas restored (its History has the version before)');
      } catch (err) { window.uiModule?.showToast?.(err.message || 'Restore failed'); }
    });
  }
}

/** Search-and-pick a wiki page; resolves its path or null. */
export function pickWikiPage({ title = 'Add a page card' } = {}) {
  const dlg = wikiDialog({ title, className: 'wiki-page-picker' });
  dlg.body.innerHTML = `
    <input type="search" class="wiki-dialog-input wiki-page-search" placeholder="Search pages" aria-label="Search pages" spellcheck="false">
    <ul class="wiki-page-list" role="listbox" aria-label="Pages"></ul>`;
  const input = dlg.body.querySelector('input');
  const list = dlg.body.querySelector('ul');
  let seq = 0;
  const load = async () => {
    const mine = ++seq;
    let items = [];
    try {
      items = (await apiJson('/api/vault/search?' + new URLSearchParams({ q: input.value.trim(), limit: '40' }))).items || [];
    } catch (err) { list.innerHTML = `<li>${errorHtml({ text: err.message || "Couldn't load the pages.", compact: true })}</li>`; return; }
    if (mine !== seq) return;
    items = items.filter(p => p.kind !== 'canvas');
    list.innerHTML = items.length ? items.map(p => `<li><button type="button" class="wiki-page-item" role="option" data-path="${_esc(p.path)}">${_i('file-text')}<span class="wiki-page-item-title">${_esc(p.title)}</span><span class="wiki-dialog-hint">${_esc(p.path)}</span></button></li>`).join('')
      : `<li>${emptyHtml({ text: 'No pages match', compact: true })}</li>`;
  };
  let t = null;
  input.addEventListener('input', () => { clearTimeout(t); t = setTimeout(load, 150); });
  list.addEventListener('click', (e) => { const b = e.target.closest('button[data-path]'); if (b) dlg.close(b.dataset.path); });
  load();
  setTimeout(() => input.focus(), 0);
  return dlg.done;
}

/** Open canvas ``path`` in an editor dialog. ``opts.onOpenPage(path, heading)`` opens page cards. */
export async function openCanvas(path, opts = {}) {
  let editor = null;
  const dlg = wikiDialog({ title: String(path || '').split('/').pop().replace(/\.canvas$/i, ''), className: 'wiki-canvas-dialog' });
  dlg.box.dataset.canvasPath = path;
  editor = new CanvasEditor(dlg.body, path, {
    ...opts,
    onOpenPage: opts.onOpenPage ? (p, h) => { editor.save().finally(() => { dlg.close(null); opts.onOpenPage(p, h); }); } : null,
  });
  dlg.box._canvasEditor = editor;
  const close = dlg.close;
  dlg.close = (v) => { if (editor.dirty) editor.save(); close(v); };
  await editor.load();
  return editor;
}

/** New canvas in ``folder`` (asks the name), then opens it. */
export async function newCanvas(folder = '', opts = {}) {
  const name = await window.uiModule?.styledPrompt?.('Name of the new canvas', { title: 'New canvas', defaultValue: 'Untitled canvas', maxLength: 120, confirmText: 'Create' });
  if (name == null || !name.trim()) return null;
  const made = await apiJson('/api/vault/canvas', { body: { folder, title: name.trim() } });
  return openCanvas(made.path, opts);
}

const canvasModule = { openCanvas, newCanvas, pickWikiPage };
export default canvasModule;
