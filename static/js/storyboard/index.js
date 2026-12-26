import { buildToolWindow, toolWindowFor } from '../ui/window/shell.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { esc } from '../ui/widgets/escape.js';
import { emptyHtml, errorHtml, loadingHtml, errorText } from '../ui/widgets/panelStates.js';
import { subscribe, touches } from '../ui/live.js';
import { debounce } from '../ui/widgets/timing.js';
import { toggledEscapeLayer } from '../ui/window/escMenuStack.js';
import { blockColour } from './colours.js';
import { clamp } from '../ui/widgets/placement.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { characterField, characterHtml, characterInner, dragJoint, jointKey, paintCharacters, posedCached, rigCatalogue } from './rigPose.js';
import { attachAct, attachField, attachHtml, attachMarker, riders } from './attach.js';
import { LAYER_BLENDS, LAYER_DEFAULT, cleanLayerName, hiddenSet, layerChange, layerLooks, layerOf, layerOrder, layersHtml, lockedSet, moveToLayer, sortByLayer, stackOrder, ANCHOR_FRACS, originCss, pivotOf } from './layers.js';

const MODAL_ID = 'storyboard-window';
const API = '/api/storyboard';
const SAVE_MS = 700;
const UNDO_MAX = 100;
const GRID = 8;
const SNAP_PX = 6;
const NUDGE = 1;
const ZOOMS = [0.25, 0.33, 0.5, 0.67, 0.75, 1, 1.25, 1.5, 2];

export const KINDS = [
  ['text', 'Text', 'type'], ['image', 'Picture', 'image'], ['logo', 'Logo', 'star'], ['shape', 'Shape', 'square'],
  ['ellipse', 'Ellipse', 'circle'], ['arrow', 'Arrow', 'arrow-right'], ['line', 'Line', 'minus'],
  ['note', 'Note', 'message-square-text'], ['group', 'Group', 'group'], ['character', 'Character', 'paw-print'],
];
const KIND_ICON = { text: 'type', image: 'image', logo: 'star', shape: 'square', arrow: 'arrow-right', line: 'minus',
  note: 'message-square-text', group: 'group', element: 'sparkles', character: 'paw-print' };
const KIND_LABEL = { text: 'Text', image: 'Picture', logo: 'Logo', shape: 'Shape', arrow: 'Arrow', line: 'Line',
  note: 'Note', group: 'Group', element: 'Agent element', character: 'Character' };
const COLOURS = [['', 'Default'], ['accent', 'Accent'], ['text', 'Text'], ['muted', 'Muted'], ['surface', 'Surface'],
  ['bg', 'Background'], ['good', 'Green'], ['bad', 'Red'], ['warn', 'Amber'], ['s2', 'Gold'], ['s5', 'Cyan'], ['s6', 'Purple']];

const _svg = (name, size = 13) => icon(name, { size });
const _clone = (o) => JSON.parse(JSON.stringify(o));
const _r1 = (n) => Math.round(Number(n) * 10) / 10;
/** Pivot choices: box centre (blank), the anchor words; any other stored form stays as "custom". */
function pivotOpts(b) {
  const o = b.origin;
  const word = typeof o === 'string' ? o : '';
  const custom = o !== undefined && o !== null && o !== '' && typeof o !== 'string';
  return [`<option value=""${!word && !custom ? ' selected' : ''}>Box centre</option>`]
    .concat(custom ? [`<option value="" selected disabled>Custom point</option>`] : [])
    .concat(Object.keys(ANCHOR_FRACS).filter(k => !k.startsWith('baseline') && k !== 'centre')
      .map(k => `<option value="${k}"${word === k ? ' selected' : ''}>${k.replace(/_/g, ' ')}</option>`)).join('');
}
const KEYS_HELP = 'Keys: Tab moves between blocks, Enter or Space selects (Shift adds), arrows nudge (Shift: 10), Ctrl+D duplicates, Delete removes, Ctrl+[ and ] change the order, Escape clears the selection, F6 moves between canvas, inspector, Add and panels.';
const SAY_MOVE_MS = 600;
const T_STEP = 0.1;
let _uidSeq = 0;

/** Blocks (bottom to top) after moving those in `ids` to the front / back / one step (z renumbered). */
export function zMove(blocks, ids, how) {
  const pick = new Set(ids);
  let out = blocks.slice();
  if (how === 'front') out = out.filter(b => !pick.has(b.id)).concat(out.filter(b => pick.has(b.id)));
  else if (how === 'back') out = out.filter(b => pick.has(b.id)).concat(out.filter(b => !pick.has(b.id)));
  else if (how === 'forward') {
    for (let i = out.length - 2; i >= 0; i--) {
      if (pick.has(out[i].id) && !pick.has(out[i + 1].id)) [out[i], out[i + 1]] = [out[i + 1], out[i]];
    }
  } else if (how === 'backward') {
    for (let i = 1; i < out.length; i++) {
      if (pick.has(out[i].id) && !pick.has(out[i - 1].id)) [out[i], out[i - 1]] = [out[i - 1], out[i]];
    }
  }
  return out;
}

/** Bounds {x, y, w, h} of blocks (unrotated boxes). */
export function boundsOf(blocks) {
  if (!blocks.length) return { x: 0, y: 0, w: 0, h: 0 };
  const x0 = Math.min(...blocks.map(b => b.x)); const y0 = Math.min(...blocks.map(b => b.y));
  const x1 = Math.max(...blocks.map(b => b.x + b.w)); const y1 = Math.max(...blocks.map(b => b.y + b.h));
  return { x: x0, y: y0, w: x1 - x0, h: y1 - y0 };
}

/** Align blocks to each other (2+) or to the frame (1): left | centre | right | top | middle | bottom. */
export function alignBlocks(blocks, how, frame) {
  const box = blocks.length > 1 ? boundsOf(blocks) : { x: 0, y: 0, w: frame.w, h: frame.h };
  for (const b of blocks) {
    if (how === 'left') b.x = box.x;
    else if (how === 'centre') b.x = _r1(box.x + (box.w - b.w) / 2);
    else if (how === 'right') b.x = _r1(box.x + box.w - b.w);
    else if (how === 'top') b.y = box.y;
    else if (how === 'middle') b.y = _r1(box.y + (box.h - b.h) / 2);
    else if (how === 'bottom') b.y = _r1(box.y + box.h - b.h);
  }
}

/** Snap a moving box: its edges / centre to the frame's and other blocks' edges / centres within `tol`, else to
 *  the grid. Returns {dx, dy} to add. */
export function snapDelta(box, others, frame, tol, grid = GRID) {
  const xs = [0, frame.w / 2, frame.w]; const ys = [0, frame.h / 2, frame.h];
  for (const o of others) { xs.push(o.x, o.x + o.w / 2, o.x + o.w); ys.push(o.y, o.y + o.h / 2, o.y + o.h); }
  const best = (vals, targets) => {
    let d = null;
    for (const v of vals) for (const t of targets) { const dd = t - v; if (Math.abs(dd) <= tol && (d === null || Math.abs(dd) < Math.abs(d))) d = dd; }
    return d;
  };
  let dx = best([box.x, box.x + box.w / 2, box.x + box.w], xs);
  let dy = best([box.y, box.y + box.h / 2, box.y + box.h], ys);
  if (dx === null) dx = grid ? Math.round(box.x / grid) * grid - box.x : 0;
  if (dy === null) dy = grid ? Math.round(box.y / grid) * grid - box.y : 0;
  return { dx, dy };
}

/** Ramer-Douglas-Peucker thinning (mirrors src/storyboard/doc.py thin). */
export function thinPath(points, tol = 2) {
  if (points.length < 3) return points.map(p => [p[0], p[1]]);
  const rdp = (pts) => {
    const [x0, y0] = pts[0]; const [x1, y1] = pts[pts.length - 1];
    const dx = x1 - x0; const dy = y1 - y0; const norm = Math.hypot(dx, dy) || 1e-9;
    let best = -1; let at = 0;
    for (let i = 1; i < pts.length - 1; i++) {
      const [px, py] = pts[i];
      const d = (dx || dy) ? Math.abs(dy * px - dx * py + x1 * y0 - y1 * x0) / norm : Math.hypot(px - x0, py - y0);
      if (d > best) { best = d; at = i; }
    }
    if (best <= tol) return [pts[0], pts[pts.length - 1]];
    return rdp(pts.slice(0, at + 1)).slice(0, -1).concat(rdp(pts.slice(at)));
  };
  return rdp(points).map(p => [_r1(p[0]), _r1(p[1])]);
}

/** Timing strip bar {start, enter, hold, exit} of a block (mirrors doc.py timing). */
export function timingOf(b, panelSeconds, dflt = 0.8) {
  const mo = b.motion || {};
  const en = mo.enter || null; const ex = mo.exit || null;
  const start = Number(en?.delay || 0);
  const enter = en ? Number(en.duration || dflt) : 0;
  const exit = ex ? Number(ex.duration || dflt) : 0;
  const hold = mo.hold != null ? Number(mo.hold) : Math.max(0, panelSeconds - start - enter - exit);
  return { start, enter, hold, exit };
}

/** A timing strip edit back into the motion picks (mirrors doc.py set_timing). */
export function setTiming(b, { start, enter, hold, exit }) {
  const mo = { ...(b.motion || {}) };
  const r3 = (n) => Math.round(n * 1000) / 1000;
  if (enter > 0 || start > 0) mo.enter = { ...(mo.enter || { effect: 'fade' }), delay: r3(Math.max(0, start)), duration: r3(Math.max(enter, 0.1)) };
  mo.hold = r3(Math.max(hold, 0));
  if (exit > 0) mo.exit = { ...(mo.exit || { effect: 'fade' }), duration: r3(Math.max(exit, 0.1)) }; else delete mo.exit;
  b.motion = mo;
  return b;
}

function _newId(blocks, prefix = 'b') {
  const used = new Set(blocks.map(b => b.id));
  let n = 1;
  while (used.has(`${prefix}${n}`)) n++;
  return `${prefix}${n}`;
}

class Board {
  constructor(host, { chat = '', project = '', board = '', panel, embed = null, onSaved = null, focusOnLoad = false } = {}) {
    this.host = host;
    this.onSaved = onSaved;
    this.embed = embed;
    this.chat = chat;
    this.project = project;
    this.board = board;
    this.data = null;
    this.doc = null;
    this.version = null;
    this.pi = Number.isInteger(panel) && panel >= 0 ? panel : 0;
    this.sel = new Set();
    this.dirty = false;
    this.saving = false;
    this.conflict = null;
    this.zoom = 0;
    this.snap = true;
    this.ghosts = true;
    this.mode = '';
    this.undo = [];
    this.redo = [];
    this.palette = null;
    this.activeLayer = LAYER_DEFAULT;
    this._uid = `sb${++_uidSeq}`;
    this._focusOnLoad = !!focusOnLoad;
    // Escape on the canvas / timing with a selection clears it (an Escape layer: the global Escape handler runs in
    // the capture phase, before the board's keydown); with nothing selected Escape reaches the window
    this._escArm = toggledEscapeLayer(() => {
      this._escOn = false;
      this.sel = new Set(); this._renderStage(); this._renderInspector(); this._saySelection();
    }, () => { const on = this.sel.size > 0 && this.host.isConnected; if (!on) this._escOn = false; return on; },
    () => !!document.activeElement?.closest?.('.sb-stage, .sb-timing') && this.host.contains(document.activeElement));
    this._saveSoon = debounce(() => this.save(), SAVE_MS);
    this._reloadSoon = debounce(() => this.load({ quiet: true }), 400);
    this._off = subscribe('storyboard', (ping) => {
      if (!this.host.isConnected) { this.destroy(); return; }
      const key = this.data?.scope ? `${this.data.scope.kind}:${this.data.scope.id}` : '';
      if (key && !touches(ping, key, this.data.scope.id)) return;
      if (this.saving || this.dirty) return;
      this._reloadSoon();
    });
    host.classList.add('sb-host');
    host.addEventListener('click', (e) => this._onClick(e));
    host.addEventListener('change', (e) => this._onChange(e));
    host.addEventListener('input', (e) => this._onInput(e));
    host.addEventListener('submit', (e) => this._onSubmit(e));
    host.addEventListener('keydown', (e) => this._onKey(e));
    host.addEventListener('pointerdown', (e) => this._onPointerDown(e));
    host.addEventListener('focusin', (e) => this._onFocusIn(e));
    for (const el of [embed?.inspector, embed?.palette].filter(Boolean)) {
      el.addEventListener('click', (e) => this._onClick(e));
      el.addEventListener('change', (e) => this._onChange(e));
      el.addEventListener('input', (e) => this._onInput(e));
      el.addEventListener('pointerdown', (e) => this._onPointerDown(e));
      el.addEventListener('keydown', (e) => { if (e.key === 'F6') this._cycleRegion(e); });
    }
    this._ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => { if (!this.zoom) this._renderStage(); }) : null;
  }

  destroy() {
    try { this._off?.(); } catch (_) { /* gone */ }
    this._off = null;
    this._ro?.disconnect();
  }

  get query() { return { chat: this.project ? '' : this.chat, project: this.project, board: this.board }; }
  get panel() { return this.doc?.panels?.[this.pi] || null; }
  get frame() { return { w: this.doc?.width || 1920, h: this.doc?.height || 1080 }; }

  async load({ quiet = false } = {}) {
    if (quiet && this._busy) { this._missed = true; return; }  // mid-drag: a reload would drop the drag
    if (!quiet) this.host.innerHTML = loadingHtml('Loading the storyboard…');
    let fresh;
    try {
      fresh = await apiJson(`${API}/state`, { query: this.query });
    } catch (error) {
      if (!quiet) this.host.innerHTML = errorHtml({ text: `Couldn't load the storyboard: ${errorText(error)}`, action: { label: 'Retry', data: { sbAct: 'retry' } } });
      return;
    }
    const same = quiet && this.data && !this.dirty && JSON.stringify(fresh) === JSON.stringify(this.data);
    this.data = fresh;
    if (same) { this._afterLoad(); return; }
    const b = this.data.board || {};
    this.board = b.id || this.board;
    if (!this.dirty) {
      const pid = this.panel?.id;
      this.doc = b.doc ? _clone(b.doc) : null;
      this.version = b.hash || null;
      this.conflict = null;
      const keep = (this.doc?.panels || []).findIndex(p => p.id === pid);
      this.pi = keep >= 0 ? keep : Math.min(this.pi, Math.max(0, (this.doc?.panels?.length || 1) - 1));
      const ids = new Set((this.panel?.blocks || []).map(x => x.id));
      this.sel = new Set([...this.sel].filter(id => ids.has(id)));
    }
    if (!this.rigs) { rigCatalogue().then((c) => { this.rigs = c; if (this.sel.size) this._renderInspector(); }); }
    this.render();
    this.loadPalette();
    this._afterLoad();
  }

  _afterLoad() {
    clearTimeout(this._poll);
    if (this._refreshing() && this.host.isConnected) this._poll = setTimeout(() => { if (!this.dirty) this.load({ quiet: true }); }, 3000);
  }

  async loadPalette() {
    if (!this.doc) return;
    try {
      const out = await apiJson(`${API}/palette`, { query: { ...this.query, panel: this.panel?.id || '' } });
      this.palette = out.items || [];
    } catch (_) { this.palette = []; }
    this._renderPalette();
  }


  render() {
    const d = this.data;
    if (!d) return;
    if (!this.doc) {
      const text = `${d.scope?.kind === 'project' ? 'This project' : 'This chat'} has no storyboard yet. Ask the agent for one (it lays out what it made), or start one now.`;
      this.host.innerHTML = emptyHtml({ icon: 'documents', text, action: { label: 'New storyboard', data: { sbAct: 'new' } } });
      return;
    }
    const fmt = (iso) => fmtDateTime(iso) || iso || '';
    const opts = (d.boards || []).map(b => `<option value="${esc(b.id)}"${b.id === this.board ? ' selected' : ''} title="${esc(`${b.based_on?.board ? `based on ${b.based_on.title || b.based_on.board}, ` : ''}edited ${fmt(b.updated_at)}`)}">${esc(b.title || b.id)}${b.based_on?.board ? esc(` (from ${b.based_on.title || b.based_on.board})`) : ''}</option>`).join('');
    const cur = (d.boards || []).find(b => b.id === this.board);
    const embed = !!this.embed;
    const fk = this._focusKey(this.host);
    const SCROLLERS = ['.sb-side', '.sb-strip', '.sb-thumbs', '.sb-centre', '.sb-stage'];
    const scrolled = SCROLLERS.map(sel => { const n = this.host.querySelector(sel); return n ? [n.scrollTop, n.scrollLeft] : null; });
    this.host.innerHTML = `
      <div class="sb${embed ? ' is-embed' : ''}${(this.doc.panels.length > 1 || !embed) ? '' : ' is-single'}">
        <div class="sb-bar">
          <select class="sb-pick" aria-label="Storyboard">${opts}</select>
          <button type="button" class="todo-icon-btn" data-sb-act="board-menu" title="Save as, rename, duplicate, delete" aria-label="Storyboard actions" aria-haspopup="menu">${_svg('ellipsis')}</button>
          <button type="button" class="todo-icon-btn" data-sb-act="new" title="Start another storyboard here" aria-label="New storyboard">${_svg('plus')}</button>
          ${cur ? `<span class="sb-meta">${esc(`${cur.based_on?.board ? `based on ${cur.based_on.title || cur.based_on.board} · ` : ''}edited ${fmt(cur.updated_at)}`)}</span>` : ''}
          <span class="sb-save" role="status" aria-live="polite"></span>
          <span class="sb-spacer"></span>
          <button type="button" class="todo-icon-btn" data-sb-act="undo" title="Undo (Ctrl+Z)" aria-label="Undo">${_svg('undo-2')}</button>
          <button type="button" class="todo-icon-btn" data-sb-act="redo" title="Redo (Ctrl+Shift+Z)" aria-label="Redo">${_svg('redo-2')}</button>
          <span class="sb-zoom" role="group" aria-label="Zoom">
            <button type="button" class="todo-icon-btn" data-sb-act="zoom-out" title="Zoom out" aria-label="Zoom out">${_svg('zoom-out')}</button>
            <button type="button" class="sb-zoom-val" data-sb-act="zoom-fit" title="Fit the panel">Fit</button>
            <button type="button" class="todo-icon-btn" data-sb-act="zoom-in" title="Zoom in" aria-label="Zoom in">${_svg('zoom-in')}</button>
          </span>
          <label class="sb-check" title="Snap to the grid, the frame and other blocks"><input type="checkbox" data-sb-field="snap"${this.snap ? ' checked' : ''}><span>Snap</span></label>
          <label class="sb-check" title="Show where blocks were in the panel before (moves between panels)"><input type="checkbox" data-sb-field="ghosts"${this.ghosts ? ' checked' : ''}><span>Ghosts</span></label>
          <button type="button" class="memory-toolbar-btn" data-sb-act="send" title="Post what changed since the agent last read the board into the chat">${_svg('send', 12)}<span>Send to agent</span></button>
        </div>
        <div class="sb-notices"></div>
        <div class="sb-main">
          <div class="sb-strip"></div>
          <div class="sb-centre">
            <div class="sb-stage" tabindex="0" role="group" aria-label="Panel canvas" aria-describedby="${this._uid}-keys"></div>
            <div class="sb-timing" role="region" aria-label="Timing" tabindex="-1"></div>
          </div>
          ${embed ? '' : `<div class="sb-side">
            <div class="sb-palette" role="region" aria-label="Add blocks"></div>
            <div class="sb-layers" role="region" aria-label="Layers"></div>
            <div class="sb-inspector" role="region" aria-label="Inspector"></div>
          </div>`}
        </div>
        <p id="${this._uid}-keys" class="a11y-visually-hidden">${esc(KEYS_HELP)}</p>
        <div class="a11y-visually-hidden sb-live" role="status" aria-live="polite" aria-atomic="true"></div>
      </div>`;
    this._ro?.disconnect();
    this._ro?.observe(this.host.querySelector('.sb-stage'));
    this._renderNotices();
    this._renderStrip();
    this._renderStage();
    this._renderPalette();
    this._renderLayers();
    this._renderInspector();
    this._renderSave();
    SCROLLERS.forEach((sel, i) => { const n = this.host.querySelector(sel); if (n && scrolled[i]) [n.scrollTop, n.scrollLeft] = scrolled[i]; });
    if (this._focusOnLoad) { this._focusOnLoad = false; this.focusCanvas(); } else if (fk) this._refocus(this.host, fk);
  }


  /** Focus the canvas: the block that holds its tab stop (the selection, else the first), else the stage. */
  focusCanvas() {
    const stage = this.host.querySelector('.sb-stage');
    const el = stage?.querySelector('.sb-b[tabindex="0"]') || stage;
    try { el?.focus({ preventScroll: true }); } catch (_) { /* gone */ }
  }

  /** One polite announcement (the board's live region). */
  _say(text) {
    const el = this.host.querySelector('.sb-live');
    if (!el) return;
    el.textContent = '';
    clearTimeout(this._sayT);
    this._sayT = setTimeout(() => { el.textContent = text; }, 30);
  }

  _blockWords(b) {
    return `${b.label || KIND_LABEL[b.kind] || b.kind}, ${(KIND_LABEL[b.kind] || b.kind).toLowerCase()}, x ${Math.round(b.x)}, y ${Math.round(b.y)}`;
  }

  _saySelection() {
    const sel = this._selected();
    if (!sel.length) this._say('Selection cleared');
    else if (sel.length === 1) this._say(`${sel[0].label || KIND_LABEL[sel[0].kind] || sel[0].kind} selected, ${this._blockWords(sel[0]).split(', ').slice(1).join(', ')}`);
    else this._say(`${sel.length} blocks selected`);
  }

  /** The focused element's key (data-fk) inside ``root`` before a repaint, so the same control gets focus back. */
  _focusKey(root) {
    const a = document.activeElement;
    return root && a && root.contains(a) ? (a.dataset?.fk || a.closest?.('[data-fk]')?.dataset.fk || '') : null;
  }

  _refocus(root, fk) {
    if (fk == null) return;
    const el = fk ? root.querySelector(`[data-fk="${CSS.escape(fk)}"]`) : null;
    if (el) { try { el.focus({ preventScroll: true }); } catch (_) { /* gone */ } return; }
    if (fk.startsWith('j:')) this._pendingFk = fk;
    if (root.classList.contains('sb-stage')) this.focusCanvas();
  }

  _onFocusIn(e) {
    const blk = e.target.closest?.('.sb-b');
    if (!blk || e.target !== blk) return;
    this._focusId = blk.dataset.block;
    this.host.querySelectorAll('.sb-stage .sb-b:not(.is-locked)').forEach(n => n.setAttribute('tabindex', n === blk ? '0' : '-1'));
  }

  /** F6 / Shift+F6: canvas -> inspector -> Add -> panels (and round). */
  _cycleRegion(e) {
    const ins = this.embed?.inspector || this.host.querySelector('.sb-inspector');
    const pal = this.embed?.palette || this.host.querySelector('.sb-palette');
    const strip = this.host.querySelector('.sb-strip');
    const sel = 'button:not([disabled]), input, select, textarea, [tabindex="0"]';
    const regions = [
      [this.host.querySelector('.sb-stage'), () => this.focusCanvas()],
      [ins, () => ins?.querySelector(sel)?.focus()],
      [pal, () => pal?.querySelector(sel)?.focus()],
      [strip, () => (strip?.querySelector('.sb-thumb[tabindex="0"]') || strip?.querySelector(sel))?.focus()],
    ].filter(([el]) => el && el.getClientRects().length);
    if (!regions.length) return;
    e.preventDefault();
    e.stopPropagation();
    const at = regions.findIndex(([el]) => el.contains(document.activeElement));
    const n = regions.length;
    regions[at < 0 ? (e.shiftKey ? n - 1 : 0) : (at + (e.shiftKey ? n - 1 : 1)) % n][1]();
  }

  _renderSave() {
    const el = this.host.querySelector('.sb-save');
    if (el) el.textContent = this.conflict ? 'Not saved' : this.saving ? 'Saving…' : this.dirty ? 'Unsaved' : 'Saved';
    const u = this.host.querySelector('[data-sb-act="undo"]');
    const r = this.host.querySelector('[data-sb-act="redo"]');
    if (u) u.disabled = !this.undo.length;
    if (r) r.disabled = !this.redo.length;
  }

  _renderNotices() {
    const host = this.host.querySelector('.sb-notices');
    if (!host) return;
    const out = [];
    if (this.conflict) {
      out.push(`<div class="vt-notice vt-notice-warn" role="alert">${_svg('triangle-alert')}<span>This storyboard changed elsewhere (the agent, another chat or window) since you opened it.</span>
        <button type="button" class="memory-toolbar-btn" data-sb-act="theirs">Load theirs</button>
        <button type="button" class="memory-toolbar-btn" data-sb-act="mine">Keep mine</button></div>`);
    }
    const code = this.data?.code || {};
    if (code.state === 'pending' || code.state === 'stale') {
      out.push(`<div class="vt-notice sb-code-note" role="status">${_svg('loader-circle')}<span>${code.state === 'pending' ? 'Refreshing from code: the agent runs the draft preview, positions update when it lands.' : 'The script changed since the last preview: refreshing from code.'}</span>
        <button type="button" class="memory-toolbar-btn" data-sb-act="refresh-preview">Refresh preview</button></div>`);
    }
    if (this.data?.board?.error) {
      out.push(`<div class="vt-notice vt-notice-warn">${_svg('triangle-alert')}<span>${esc(String(this.data.board.error).slice(0, 300))}</span></div>`);
    }
    host.innerHTML = out.join('');
  }

  _miniHtml(p) {
    const { w, h } = this.frame;
    const blocks = stackOrder(p.blocks || []).filter(b => b.kind !== 'group').map(b => {
      const box = `left:${(b.x / w) * 100}%;top:${(b.y / h) * 100}%;width:${(b.w / w) * 100}%;height:${(b.h / h) * 100}%;transform:rotate(${Number(b.rotate) || 0}deg)${originCss(b)}`;
      const drawn = b.kind === 'character' && b.rig ? posedCached(b, () => this._miniSoon()) : null;
      if (drawn) return `<span class="sb-mini-b sb-mini-char" style="${box}">${drawn.svg}</span>`;
      return `<span class="sb-mini-b" style="${box};background:${blockColour(b)}"></span>`;
    }).join('');
    return `<span class="sb-mini" style="aspect-ratio:${w} / ${h}">${blocks}</span>`;
  }

  _miniSoon() {
    clearTimeout(this._miniT);
    this._miniT = setTimeout(() => this._renderStrip(), 60);
  }

  _renderStrip() {
    const host = this.host.querySelector('.sb-strip');
    if (!host) return;
    // Pointer held: repaint on release (a field's change on blur replaced the thumb under the press, the click was
    // lost)
    if (this._busy) { this._stripMissed = true; return; }
    const n = this.doc.panels.length;
    const fk = this._focusKey(host);
    host.innerHTML = `<div class="sb-thumbs" role="listbox" aria-label="Panels">${this.doc.panels.map((p, i) => `
      <div class="sb-thumb${i === this.pi ? ' is-active' : ''}${this._refreshing() ? ' is-refreshing' : ''}" role="option" aria-selected="${i === this.pi}" data-panel="${i}" data-fk="p:${i}" tabindex="${i === this.pi ? 0 : -1}" aria-label="${esc(`Panel ${i + 1} of ${n}${p.title ? `, ${p.title}` : ''}`)}" draggable="true" title="${esc(p.title || `Panel ${i + 1}`)}">
        <span class="sb-thumb-n" aria-hidden="true">${i + 1}</span>${this._miniHtml(p)}
        <span class="sb-thumb-t" aria-hidden="true">${esc(p.title || `Panel ${i + 1}`)}</span>
      </div>`).join('')}</div>
      <div class="sb-strip-actions">
        <button type="button" class="todo-icon-btn" data-sb-act="panel-add" title="Add a panel" aria-label="Add a panel">${_svg('plus', 12)}</button>
        <button type="button" class="todo-icon-btn" data-sb-act="panel-dup" title="Duplicate this panel" aria-label="Duplicate this panel">${_svg('copy', 12)}</button>
        <button type="button" class="todo-icon-btn" data-sb-act="panel-up" title="Move this panel earlier" aria-label="Move this panel earlier"${this.pi === 0 ? ' disabled' : ''}>${_svg('chevron-up', 12)}</button>
        <button type="button" class="todo-icon-btn" data-sb-act="panel-down" title="Move this panel later" aria-label="Move this panel later"${this.pi >= n - 1 ? ' disabled' : ''}>${_svg('chevron-down', 12)}</button>
        <button type="button" class="todo-icon-btn danger" data-sb-act="panel-del" title="Delete this panel" aria-label="Delete this panel"${n <= 1 ? ' disabled' : ''}>${_svg('trash-2', 12)}</button>
      </div>`;
    this._refocus(host, fk && fk.startsWith('p:') ? `p:${this.pi}` : fk);
    if (!host._wired) {
      host._wired = true;
      host.addEventListener('keydown', (e) => this._onStripKey(e));
      host.addEventListener('dragstart', (e) => { const t = e.target.closest?.('.sb-thumb'); if (!t) return; e.dataTransfer.setData('application/x-outis-sb-panel', t.dataset.panel); e.dataTransfer.effectAllowed = 'move'; });
      host.addEventListener('dragover', (e) => { if ([...(e.dataTransfer?.types || [])].includes('application/x-outis-sb-panel')) e.preventDefault(); });
      host.addEventListener('drop', (e) => {
        const raw = e.dataTransfer?.getData('application/x-outis-sb-panel');
        const t = e.target.closest?.('.sb-thumb');
        if (raw == null || raw === '' || !t) return;
        e.preventDefault();
        this.movePanel(Number(raw), Number(t.dataset.panel));
      });
    }
  }

  /** Panel strip keys: Enter / Space select, arrows / Home / End move (the selection follows). */
  _onStripKey(e) {
    const t = e.target.closest?.('.sb-thumb');
    if (!t || e.ctrlKey || e.metaKey || e.altKey) return;
    const i = Number(t.dataset.panel);
    const n = this.doc.panels.length;
    const to = { ArrowUp: i - 1, ArrowLeft: i - 1, ArrowDown: i + 1, ArrowRight: i + 1, Home: 0, End: n - 1, Enter: i, ' ': i }[e.key];
    if (to == null) return;
    e.preventDefault();
    e.stopPropagation();
    const j = clamp(to, 0, n - 1);
    if (j !== this.pi) this.selectPanel(j); else this._sayPanel();
    this.host.querySelector(`.sb-thumb[data-panel="${j}"]`)?.focus();
  }

  _sayPanel() {
    const p = this.panel;
    if (p) this._say(`Panel ${this.pi + 1} of ${this.doc.panels.length}${p.title ? `, ${p.title}` : ''}`);
  }

  _scale() {
    const stage = this.host.querySelector('.sb-stage');
    const { w, h } = this.frame;
    if (this.zoom) return this.zoom;
    const sw = Math.max(120, (stage?.clientWidth || 640) - 24);
    const sh = Math.max(120, (stage?.clientHeight || 360) - 24);
    return clamp(Math.min(sw / w, sh / h), 0.05, 2);
  }

  _renderStage() {
    const stage = this.host.querySelector('.sb-stage');
    const p = this.panel;
    if (!stage || !p) return;
    const { w, h } = this.frame;
    const k = this._scale();
    this._k = k;
    const zv = this.host.querySelector('.sb-zoom-val');
    if (zv) zv.textContent = this.zoom ? `${Math.round(k * 100)}%` : 'Fit';
    const fk = this._focusKey(stage);
    const hid = hiddenSet(this.doc);
    this._locked = lockedSet(this.doc);
    // One tab stop among the blocks (the focused one, else the selection, else the first); blocks on hidden /
    // locked layers are no stops (as the pointer cannot pick them)
    const pickable = p.blocks.filter(b => !hid.has(layerOf(b)) && !this._locked.has(layerOf(b)));
    const ids = new Set(pickable.map(b => b.id));
    if (!ids.has(this._focusId)) this._focusId = [...this.sel].find(id => ids.has(id)) || pickable[0]?.id || '';
    stage.setAttribute('tabindex', pickable.length ? '-1' : '0');
    if (this.sel.size && !this._escOn) { this._escOn = true; this._escArm(); }
    this._looks = layerLooks(this.doc);
    this._rank = new Map(stackOrder(p.blocks).map((b, i) => [b.id, i]));
    const blocks = p.blocks.filter(b => !hid.has(layerOf(b))).map(b => this._blockHtml(b)).join('');
    stage.innerHTML = `<div class="sb-frame${this.mode ? ` is-${this.mode}` : ''}" style="width:${w * k}px;height:${h * k}px">
        <div class="sb-world" style="width:${w}px;height:${h}px;transform:scale(${k});--sb-k:${k}">${this._ghostHtml()}${blocks}${this._pathsSvg()}</div>
        ${this._refreshing() ? `<div class="sb-refreshing" role="status">${loadingHtml('Refreshing from code…')}</div>` : ''}
        ${p.blocks.length ? '' : `<div class="sb-frame-empty">${esc('Empty panel: add blocks from Add, or ask the agent to seed it from what it made.')}</div>`}
      </div>`;
    this._refocus(stage, fk);
    this._renderHandles();
    this._renderTiming();
    if (p.blocks.some(b => b.kind === 'character')) paintCharacters(this);
  }

  _refreshing() { const st = this.data?.code?.state; return st === 'pending' || st === 'stale'; }

  /** Previous panel's boxes of blocks kept in this one (dashed) + an arrow to where they are now. */
  _ghostHtml() {
    if (!this.ghosts || this.pi === 0) return '';
    const prev = new Map((this.doc.panels[this.pi - 1]?.blocks || []).map(b => [b.id, b]));
    const out = [];
    for (const b of this.panel.blocks) {
      const o = prev.get(b.id);
      if (!o || (Math.abs(o.x - b.x) <= 2 && Math.abs(o.y - b.y) <= 2 && Math.abs(o.w - b.w) <= 2 && Math.abs(o.h - b.h) <= 2)) continue;
      out.push(`<div class="sb-ghost" data-ghost="${esc(b.id)}" aria-hidden="true" style="left:${o.x}px;top:${o.y}px;width:${o.w}px;height:${o.h}px;transform:rotate(${Number(o.rotate) || 0}deg)${originCss(o)}"></div>`);
    }
    return out.join('');
  }

  /** Motion paths and move arrows as one SVG over the world. */
  _pathsSvg() {
    const { w, h } = this.frame;
    const lines = [];
    const prev = this.ghosts && this.pi > 0 ? new Map((this.doc.panels[this.pi - 1]?.blocks || []).map(b => [b.id, b])) : new Map();
    for (const b of this.panel.blocks) {
      const o = prev.get(b.id);
      if (o && (Math.abs(o.x - b.x) > 2 || Math.abs(o.y - b.y) > 2)) {
        lines.push(`<line class="sb-move" x1="${o.x + o.w / 2}" y1="${o.y + o.h / 2}" x2="${b.x + b.w / 2}" y2="${b.y + b.h / 2}" marker-end="url(#sb-head)"/>`);
      }
      const pts = b.path?.points || [];
      if (pts.length >= 2) lines.push(`<polyline class="sb-path${this.sel.has(b.id) ? ' is-selected' : ''}" points="${pts.map(q => q.join(',')).join(' ')}" marker-end="url(#sb-head)"/>`);
    }
    if (this._live?.length >= 2) lines.push(`<polyline class="sb-path is-live" points="${this._live.map(q => q.join(',')).join(' ')}"/>`);
    if (!lines.length) return '';
    return `<svg class="sb-paths" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true"><defs><marker id="sb-head" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 Z" fill="context-stroke"/></marker></defs>${lines.join('')}</svg>`;
  }

  _renderTiming() {
    const host = this.host.querySelector('.sb-timing');
    const p = this.panel;
    if (!host || !p) return;
    const dflt = Number(this.data?.motion?.params?.duration?.default) || 0.8;
    const rows = p.blocks.filter(b => b.kind !== 'group');
    if (!rows.length) { host.innerHTML = ''; return; }
    const fk = this._focusKey(host);
    const total = Math.max(Number(p.duration) || 3, ...rows.map(b => { const t = timingOf(b, p.duration, dflt); return t.start + t.enter + t.hold + t.exit; }));
    this._tTotal = total;
    const pct = (s) => `${(s / total) * 100}%`;
    host.innerHTML = `<div class="sb-t-head"><span>Timing</span><span class="sb-t-len">${esc(`${Number(p.duration).toFixed(1)} s panel`)}</span></div>` + rows.map(b => {
      const t = timingOf(b, p.duration, dflt);
      const has = !!(b.motion || b.path || b.act);
      let x = t.start;
      const seg = (part, cls) => { const s = `<span class="sb-t-seg ${cls}" data-t-part="${part}" style="left:${pct(x)};width:${pct(t[part])}" title="${esc(`${part} ${t[part].toFixed(2)} s`)}"></span>`; x += t[part]; return t[part] > 0 ? s : ''; };
      const bars = seg('enter', 'is-enter') + seg('hold', 'is-hold') + seg('exit', 'is-exit');
      const name = b.label || b.id;
      const tab = this.sel.has(b.id) ? 0 : -1;
      const slider = (key, v, label) => `role="slider" data-t-key="${key}" data-fk="t:${esc(b.id)}:${key}" tabindex="${tab}" aria-label="${esc(`${name} ${label}`)}" aria-valuemin="0" aria-valuemax="${Math.ceil(Math.max(total, v))}" aria-valuenow="${_r1(v)}" aria-valuetext="${esc(`${v.toFixed(1)} s`)}"`;
      return `<div class="sb-t-row${this.sel.has(b.id) ? ' is-selected' : ''}${has ? '' : ' is-plain'}" data-t-block="${esc(b.id)}">
        <span class="sb-t-name" title="${esc(name)}">${esc(name)}${b.act?.do ? `<span class="sb-t-act">${esc(b.act.do.replace(/_/g, ' '))}</span>` : ''}</span>
        <span class="sb-t-lane"><span class="sb-t-bars" ${slider('start', t.start, 'start')}>${bars}</span><span class="sb-t-grip" data-t-part="end" style="left:${pct(x)}" title="Drag to change the length" ${slider('hold', t.hold, 'hold')}></span></span></div>`;
    }).join('');
    this._refocus(host, fk);
  }

  /** A timing slider key: start / hold by 0.1 s (Shift or Page keys: 1 s), Home = 0. */
  _timingKey(e, el) {
    const b = this._block(el.closest('.sb-t-row')?.dataset.tBlock);
    if (!b) return false;
    const big = e.shiftKey ? 1 : T_STEP;
    const d = { ArrowRight: big, ArrowUp: big, ArrowLeft: -big, ArrowDown: -big, PageUp: 1, PageDown: -1 }[e.key];
    if (d == null && e.key !== 'Home') return false;
    e.preventDefault();
    e.stopPropagation();
    const key = el.dataset.tKey;
    const dflt = Number(this.data?.motion?.params?.duration?.default) || 0.8;
    const t = timingOf(b, this.panel.duration, dflt);
    const v = e.key === 'Home' ? 0 : Math.max(0, Math.round((t[key] + d) * 10) / 10);
    if (v === t[key]) return true;
    this._snapshot();
    t[key] = v;
    setTiming(b, t);
    this._touch({ strip: false });
    return true;
  }

  _blockHtml(b) {
    const sel = this.sel.has(b.id);
    const col = blockColour(b);
    const em = b.style?.emphasis || 'normal';
    const shape = b.style?.shape === 'ellipse' || b.kind === 'logo' ? ' is-ellipse' : '';
    const [afx, afy] = ANCHOR_FRACS[b.anchor] || ANCHOR_FRACS.top_left;
    const align = b.kind !== 'text' ? 'centre'
      : `${afx === 0 ? 'left' : afx === 1 ? 'right' : 'centre'} sb-av-${afy === 0 ? 'top' : afy === 1 ? 'bottom' : 'middle'}`;
    const label = b.label || (b.kind === 'text' ? 'Text' : KIND_LABEL[b.kind] || b.kind);
    const link = b.link ? `<span class="sb-b-link" title="${esc(b.link)}">${_svg('link', 10)}</span>` : '';
    const picks = ['enter', 'emphasis', 'exit'].map(ph => b.motion?.[ph]?.effect).filter(x => x && x !== 'none');
    const badge = (picks.length || b.path || b.ref || b.guessed) ? `<span class="sb-b-badge" title="${esc([picks.length ? `Motion: ${picks.join(', ')}` : '', b.path ? 'Has a motion path' : '', b.ref ? `Moves like ${b.ref}` : '', b.guessed ? 'Guessed from code' : ''].filter(Boolean).join('; '))}">${_svg(b.guessed ? 'circle-help' : 'sparkles', 10)}${picks.length ? `<span>${esc(picks.join(' · '))}</span>` : ''}</span>` : '';
    let inner;
    if (b.kind === 'character') inner = characterInner(b);
    else if (b.kind === 'arrow' || b.kind === 'line') {
      inner = `<svg class="sb-b-line" viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true"><line x1="0" y1="5" x2="${b.kind === 'arrow' ? 94 : 100}" y2="5" stroke="${col}" stroke-width="${em === 'high' ? 3 : em === 'low' ? 1 : 2}" vector-effect="non-scaling-stroke"/>${b.kind === 'arrow' ? `<path d="M90 0 L100 5 L90 10 Z" fill="${col}"/>` : ''}</svg><span class="sb-b-cap">${esc(label)}</span>`;
    } else {
      inner = `<span class="sb-b-label">${esc(label)}</span>${b.description ? `<span class="sb-b-desc" id="${this._uid}-d-${esc(b.id)}">${esc(b.description)}</span>` : ''}`;
    }
    const desc = b.description && b.kind !== 'character' && b.kind !== 'arrow' && b.kind !== 'line' ? ` aria-describedby="${this._uid}-d-${esc(b.id)}"` : '';
    const att = attachMarker(this, b);
    const locked = this._locked?.has(layerOf(b)) ? ' is-locked' : '';
    const look = this._looks?.get(layerOf(b)) || {};
    const alpha = (b.opacity ?? 1) * (look.opacity ?? 1);
    const mix = look.blend ? LAYER_BLENDS.find(x => x[0] === look.blend)?.[2] : '';
    return `<div class="sb-b sb-k-${esc(b.kind)} sb-em-${esc(em)} sb-al-${align}${shape}${sel ? ' is-selected' : ''}${locked}" data-block="${esc(b.id)}" data-fk="b:${esc(b.id)}"${locked ? ' aria-disabled="true"' : ` tabindex="${b.id === this._focusId ? 0 : -1}"`} role="button" aria-pressed="${sel}"${desc}
      aria-label="${esc(`${KIND_LABEL[b.kind] || b.kind}: ${label}${att.words ? `, ${att.words}` : ''}`)}" style="left:${b.x}px;top:${b.y}px;width:${b.w}px;height:${b.h}px;z-index:${(this._rank?.get(b.id) ?? 0) + 1};--sb-c:${col};transform:rotate(${Number(b.rotate) || 0}deg)${originCss(b)}${alpha < 1 ? `;opacity:${Math.max(0.15, Number(alpha))}` : ''}${mix ? `;mix-blend-mode:${mix}` : ''}">${inner}${link}${att.html}${badge}</div>`;
  }

  _renderHandles() {
    const world = this.host.querySelector('.sb-world');
    if (!world) return;
    world.querySelectorAll('.sb-handles').forEach(n => n.remove());
    if (this.sel.size !== 1) return;
    const b = this._block([...this.sel][0]);
    if (!b) return;
    const k = this._k || 1;
    const hs = 10 / k;
    const el = document.createElement('div');
    el.className = 'sb-handles';
    el.style.cssText = `left:${b.x}px;top:${b.y}px;width:${b.w}px;height:${b.h}px;transform:rotate(${Number(b.rotate) || 0}deg)${originCss(b)};--sb-h:${hs}px`;
    el.innerHTML = ['nw', 'ne', 'sw', 'se'].map(c => `<span class="sb-h sb-h-${c}" data-handle="${c}" aria-hidden="true"></span>`).join('')
      + `<span class="sb-h sb-h-rot" data-handle="rot" title="Turn (Shift: 15° steps)" aria-hidden="true" style="top:${-28 / k}px"></span>`;
    world.appendChild(el);
  }

  _renderPalette() {
    const host = this.embed?.palette || this.host.querySelector('.sb-palette');
    if (!host) return;
    const kinds = KINDS.map(([k, l, ic]) => `<button type="button" class="sb-pal-btn" data-sb-act="add" data-kind="${k}" title="Add ${esc(l.toLowerCase())}">${_svg(ic, 13)}<span>${esc(l)}</span></button>`).join('');
    let agent;
    if (this.palette === null) agent = loadingHtml('Loading…');
    else if (!this.palette.length) agent = emptyHtml({ text: "Nothing from the agent here yet: what it seeds or makes in this chat shows up here.", compact: true });
    else {
      agent = `<ul class="sb-pal-list">${this.palette.map((m, i) => `<li><button type="button" class="sb-pal-item" data-sb-act="add-pal" data-pal="${i}" title="${esc(m.from === 'element' ? 'Put this element of the agent’s render back on the panel' : 'Add as a picture block linked to it')}">
        ${_svg(m.from === 'element' ? (KIND_ICON[m.kind] || 'sparkles') : (m.media === 'video' ? 'video' : 'image'), 12)}<span>${esc(m.label || m.link)}</span></button></li>`).join('')}</ul>`;
    }
    host.innerHTML = `<div class="vt-head">Add</div><div class="sb-pal-kinds">${kinds}</div>
      <details class="sb-pal-agent" open><summary class="vt-head">From the agent</summary>${agent}</details>`;
  }

  /** The Layers list (front first). */
  _renderLayers() {
    const host = this.host.querySelector('.sb-layers');
    if (!host || !this.doc) return;
    if (!layerOrder(this.doc).includes(this.activeLayer)) this.activeLayer = LAYER_DEFAULT;
    const fk = this._focusKey(host);
    host.innerHTML = layersHtml(this.doc, this.panel, { active: this.activeLayer });
    if (fk) this._refocus(host, fk);
  }

  _layerAct(act, name, value) {
    if (act === 'pick') { this.activeLayer = name; this._renderLayers(); this._say(`New blocks go into ${name.replace(/_/g, ' ')}`); return; }
    const before = JSON.stringify(this.doc);
    this._snapshot();
    if (!layerChange(this.doc, act, name, value)) { this.undo.pop(); return; }
    if (JSON.stringify(this.doc) === before) { this.undo.pop(); return; }
    if (act === 'opacity' || act === 'blend') {
      this._touch({ strip: false });
      setTimeout(() => { this._renderStrip(); this._renderLayers(); }, 0);
      return;
    }
    if (act === 'hide' || act === 'lock') {
      const out = new Set([...hiddenSet(this.doc), ...lockedSet(this.doc)]);
      this.sel = new Set(this._selected().filter(b => !out.has(layerOf(b))).map(b => b.id));
    }
    this._touch();
    this._renderLayers();
    this.host.querySelector(`.sb-layers [data-sb-act="layer-${act}"][data-layer="${CSS.escape(name)}"]`)?.focus();
  }

  _onSubmit(e) {
    const form = e.target.closest?.('[data-sb-form="layer-add"]');
    if (!form) return;
    e.preventDefault();
    const input = form.querySelector('[data-sb-layer-new]');
    const name = input?.value || '';
    this._snapshot();
    if (!layerChange(this.doc, 'add', name)) { this.undo.pop(); window.uiModule?.showError?.('Give the layer a new name (letters, digits).'); return; }
    this.activeLayer = cleanLayerName(name);
    this._touch();
    this._renderLayers();
    this.host.querySelector('.sb-layers [data-sb-layer-new]')?.focus();
  }

  _renderInspector() {
    const host = this.embed?.inspector || this.host.querySelector('.sb-inspector');
    if (!host) return;
    const p = this.panel;
    if (!p) { host.innerHTML = ''; return; }
    const num = (key, label, val, step = 1, extra = '') => `<label class="vt-field"><span>${label}</span><input type="number" step="${step}" data-sb-field="${key}" value="${val ?? ''}" ${extra}></label>`;
    if (!this.sel.size) {
      this._attachDraft = null;
      host.innerHTML = `<div class="vt-head">${_svg('layout-template', 12)}<span>Panel ${this.pi + 1}</span></div>
        <div class="vt-fields">
          <label class="vt-field vt-wide"><span>Title</span><input type="text" data-sb-field="p-title" maxlength="${this.data?.limits?.label || 120}" value="${esc(p.title || '')}"></label>
          ${num('p-duration', 'Length (s)', p.duration, 0.5, 'min="0.1"')}
          <label class="vt-field vt-wide"><span>Notes for the agent</span><textarea rows="3" data-sb-field="p-notes" maxlength="2000">${esc(p.notes || '')}</textarea></label>
        </div>
        <p class="sb-hint">Select a block to change it. Shift or Ctrl adds to the selection; drag on the empty panel to select several.</p>
        <p class="sb-hint">${esc(KEYS_HELP)}</p>`;
      return;
    }
    const sel = this._selected();
    const zBtns = `<div class="sb-tools" role="group" aria-label="Arrange">
        <button type="button" class="todo-icon-btn" data-sb-act="front" title="Bring to front (Ctrl+Shift+])" aria-label="Bring to front">${_svg('layers', 13)}</button>
        <button type="button" class="todo-icon-btn" data-sb-act="forward" title="Bring forward (Ctrl+])" aria-label="Bring forward">${_svg('arrow-up', 13)}</button>
        <button type="button" class="todo-icon-btn" data-sb-act="backward" title="Send backward (Ctrl+[)" aria-label="Send backward">${_svg('arrow-down', 13)}</button>
        <button type="button" class="todo-icon-btn" data-sb-act="back" title="Send to back (Ctrl+Shift+[)" aria-label="Send to back">${_svg('arrow-down-wide-narrow', 13)}</button>
        <span class="sb-tool-sep"></span>
        <button type="button" class="todo-icon-btn" data-sb-act="duplicate" title="Duplicate (Ctrl+D)" aria-label="Duplicate">${_svg('copy', 13)}</button>
        <button type="button" class="todo-icon-btn danger" data-sb-act="delete" title="Delete (Del)" aria-label="Delete">${_svg('trash-2', 13)}</button>
      </div>
      <div class="sb-tools" role="group" aria-label="Align${sel.length > 1 ? ' to each other' : ' to the panel'}">
        ${[['left', 'align-left', 'Align left'], ['centre', 'ge-align', 'Centre across'], ['right', 'align-right', 'Align right'], ['top', 'chevron-up', 'Align top'], ['middle', 'equal', 'Centre down'], ['bottom', 'chevron-down', 'Align bottom']]
    .map(([a, ic, t]) => `<button type="button" class="todo-icon-btn" data-sb-act="align" data-align="${a}" title="${t}${sel.length > 1 ? '' : ' (to the panel)'}" aria-label="${t}">${_svg(ic, 13)}</button>`).join('')}
      </div>`;
    if (sel.length > 1) {
      host.innerHTML = `<div class="vt-head">${_svg('lasso', 12)}<span>${sel.length} blocks</span></div>${zBtns}`;
      return;
    }
    const b = sel[0];
    if (this._attachDraft && this._attachDraft.for !== b.id) this._attachDraft = null;
    const kindOpts = Object.entries(KIND_LABEL).map(([k, l]) => `<option value="${k}"${b.kind === k ? ' selected' : ''}>${l}</option>`).join('');
    const col = b.style?.colour || '';
    const colOpts = COLOURS.map(([v, l]) => `<option value="${v}"${col === v ? ' selected' : ''}>${l}</option>`).join('')
      + (col && !COLOURS.some(([v]) => v === col) ? `<option value="${esc(col)}" selected>${esc(col)}</option>` : '');
    const em = b.style?.emphasis || 'normal';
    const emOpts = [['low', 'Low'], ['normal', 'Normal'], ['high', 'High']].map(([v, l]) => `<option value="${v}"${em === v ? ' selected' : ''}>${l}</option>`).join('');
    const anc = b.anchor || 'top_left';
    const ancOpts = Object.keys(ANCHOR_FRACS).map(v => `<option value="${v}"${anc === v ? ' selected' : ''}>${v.replace(/_/g, ' ')}</option>`).join('');
    host.innerHTML = `<div class="vt-head">${_svg(KIND_ICON[b.kind] || 'square', 12)}<span>${esc(b.label || KIND_LABEL[b.kind] || b.kind)}</span><span class="sb-id">${esc(b.id)}</span></div>
      ${zBtns}
      <div class="vt-fields">
        <label class="vt-field vt-wide"><span>${b.kind === 'text' ? 'Words' : 'Label'}</span><input type="text" data-sb-field="label" maxlength="${this.data?.limits?.label || 120}" value="${esc(b.label || '')}"></label>
        <label class="vt-field vt-wide"><span>What it conveys</span><textarea rows="3" data-sb-field="description" maxlength="${this.data?.limits?.text || 600}" placeholder="e.g. big price, the first thing people see">${esc(b.description || '')}</textarea></label>
        <label class="vt-field"><span>Kind</span><select data-sb-field="kind">${kindOpts}</select></label>
        <label class="vt-field"><span>Layer</span><select data-sb-field="layer">${layerOrder(this.doc).slice().reverse().map(n => `<option value="${esc(n)}"${layerOf(b) === n ? ' selected' : ''}>${esc(n.replace(/_/g, ' '))}</option>`).join('')}</select></label>
        <label class="vt-field"><span>Colour</span><select data-sb-field="colour">${colOpts}</select></label>
        <label class="vt-field"><span>Emphasis</span><select data-sb-field="emphasis">${emOpts}</select></label>
        ${b.kind === 'text' ? `<label class="vt-field"><span>Words at</span><select data-sb-field="anchor" title="Which point of the box the words sit on; lines line up on that side">${ancOpts}</select></label>` : ''}
        ${b.kind === 'shape' ? `<label class="vt-field"><span>Shape</span><select data-sb-field="shape"><option value="rect"${b.style?.shape !== 'ellipse' ? ' selected' : ''}>Rectangle</option><option value="ellipse"${b.style?.shape === 'ellipse' ? ' selected' : ''}>Ellipse</option></select></label>` : ''}
        ${num('x', 'Left', _r1(b.x))}${num('y', 'Top', _r1(b.y))}${num('w', 'Width', _r1(b.w), 1, 'min="1"')}${num('h', 'Height', _r1(b.h), 1, 'min="1"')}
        ${b.kind === 'character' ? '' : `${num('rotate', 'Turn (° clockwise)', _r1(b.rotate || 0), 1)}
        <label class="vt-field"><span>Pivot</span><select data-sb-field="origin" title="The point the block turns about">${pivotOpts(b)}</select></label>`}
        <label class="vt-field"><span>Depth (z)</span><input type="text" data-sb-field="z" list="sb-z-words" inputmode="decimal" placeholder="none" title="Depth in the layer: a number (higher = in front, whatever the list order) or ground (lower on screen = in front)" value="${esc(b.z === undefined || b.z === null ? '' : String(b.z))}"><datalist id="sb-z-words"><option value="ground"></option></datalist></label>
        ${num('opacity', 'Opacity', b.opacity ?? 1, 0.05, 'min="0" max="1"')}
      </div>
      ${b.link ? `<div class="sb-link">${_svg('link', 12)}<span title="${esc(b.link)}">${esc(b.link.startsWith('el:') ? 'An element of the agent’s render' : b.link)}</span><button type="button" class="memory-toolbar-btn" data-sb-act="unlink">Unlink</button></div>` : ''}
      ${b.guessed ? `<div class="sb-link">${_svg('circle-help', 12)}<span>Guessed from code: check its place.</span></div>` : ''}
      ${attachHtml(this, b)}
      ${b.kind === 'character' ? characterHtml(b, this.rigs, { openJoints: this._openJointsFor === b.id }) : this._motionHtml(b)}`;
  }

  /** Motion picks (forms from the look motion catalogue), path tools, "move like this", notes. */
  _motionHtml(b) {
    const cat = this.data?.motion || { effects: {}, params: {} };
    const effects = Object.entries(cat.effects || {});
    const params = cat.params || {};
    const phases = [['enter', 'Enter'], ['emphasis', 'Emphasis'], ['exit', 'Exit']];
    const rows = phases.map(([ph, label]) => {
      const pick = b.motion?.[ph] || null;
      const opts = `<option value="">None</option>` + effects.map(([k, v]) => `<option value="${esc(k)}"${pick?.effect === k ? ' selected' : ''} title="${esc(v.help || '')}">${esc(v.label || k)}</option>`).join('');
      let more = '';
      if (pick) {
        more = ['duration', 'delay', 'ease', 'distance'].filter(k => params[k]).map(k => {
          const sp = params[k];
          const val = pick[k] ?? sp.default ?? '';
          if (sp.type === 'choice') {
            const labels = sp.choice_labels || {};
            return `<label class="vt-field"><span>${esc(sp.label || k)}</span><select data-sb-motion="${ph}.${k}">${(sp.choices || []).map(c => `<option value="${esc(c)}"${String(val) === String(c) ? ' selected' : ''}>${esc(labels[c] || c)}</option>`).join('')}</select></label>`;
          }
          return `<label class="vt-field" title="${esc(sp.hint || '')}"><span>${esc(sp.label || k)}</span><input type="number" data-sb-motion="${ph}.${k}" step="${sp.step ?? 0.05}" min="${sp.min ?? 0}" max="${sp.max ?? 10}" value="${esc(val)}"></label>`;
        }).join('');
      }
      return `<label class="vt-field vt-wide"><span>${label}</span><select data-sb-motion="${ph}.effect">${opts}</select></label>${more}`;
    }).join('');
    const pts = b.path?.points?.length || 0;
    return `<details class="sb-motion" open><summary class="vt-head">${_svg('sparkles', 12)}<span>Motion</span></summary>
      <div class="vt-fields">${rows}
        ${b.motion ? `<label class="vt-field"><span>Hold (s)</span><input type="number" step="0.1" min="0" data-sb-motion="hold" value="${esc(b.motion.hold ?? '')}"></label>` : ''}
      </div>
      <div class="sb-tools" role="group" aria-label="Motion path">
        <button type="button" class="memory-toolbar-btn${this.mode === 'draw' ? ' active' : ''}" data-sb-act="mode-draw" aria-pressed="${this.mode === 'draw'}" title="Draw the route on the panel">${_svg('spline', 12)}<span>Draw path</span></button>
        <button type="button" class="memory-toolbar-btn${this.mode === 'record' ? ' active' : ''}" data-sb-act="mode-record" aria-pressed="${this.mode === 'record'}" title="Drag the block the way it should move; the route and pace are kept">${_svg('circle-dot', 12)}<span>Record</span></button>
        ${pts ? `<button type="button" class="todo-icon-btn" data-sb-act="path-clear" title="Remove the path" aria-label="Remove the path">${_svg('x', 12)}</button><span class="sb-hint">${pts} points${b.path.duration ? `, ${b.path.duration} s` : ''}</span>` : ''}
      </div>
      <div class="vt-fields">
        <label class="vt-field vt-wide"><span>Move like this (Gallery id or file)</span><input type="text" data-sb-field="ref" value="${esc(b.ref || '')}" placeholder="gallery:… or clip.gif" list="sb-ref-list"></label>
        <datalist id="sb-ref-list">${(this.palette || []).filter(m => m.from === 'media').map(m => `<option value="${esc(m.link)}">${esc(m.label || '')}</option>`).join('')}</datalist>
        <label class="vt-field vt-wide"><span>Notes for the agent</span><textarea rows="2" data-sb-field="notes" maxlength="${this.data?.limits?.text || 600}">${esc(b.notes || '')}</textarea></label>
      </div></details>`;
  }

  _motionField(key, raw) {
    const b = this._selected()[0];
    if (!b) return;
    this._snapshot();
    const mo = { ...(b.motion || {}) };
    if (key === 'hold') {
      if (raw === '') delete mo.hold; else mo.hold = Math.max(0, Number(raw) || 0);
    } else {
      const [ph, k] = key.split('.');
      if (k === 'effect') {
        if (!raw) delete mo[ph]; else mo[ph] = { ...(mo[ph] || {}), effect: raw };
      } else if (mo[ph]) {
        const sp = this.data?.motion?.params?.[k] || {};
        mo[ph] = { ...mo[ph], [k]: sp.type === 'choice' ? raw : Number(raw) };
      }
    }
    if (Object.keys(mo).length) b.motion = mo; else delete b.motion;
    this._touch({ strip: false });
  }


  _block(id) { return this.panel?.blocks.find(b => b.id === id) || null; }
  _selected() { return (this.panel?.blocks || []).filter(b => this.sel.has(b.id)); }

  _snapshot() {
    this.undo.push(JSON.stringify(this.doc));
    if (this.undo.length > UNDO_MAX) this.undo.shift();
    this.redo = [];
  }

  _touch({ stage = true, strip = true, inspector = true } = {}) {
    this.dirty = true;
    if (this._inChange && (stage || strip)) {
      this._deferStage = this._deferStage || stage; this._deferStrip = this._deferStrip || strip;
      clearTimeout(this._deferT);
      this._deferT = setTimeout(() => {
        const [st, sp] = [this._deferStage, this._deferStrip];
        this._deferStage = this._deferStrip = false;
        if (st) this._renderStage();
        if (sp) this._renderStrip();
      }, 0);
    } else {
      if (stage) this._renderStage();
      if (strip) this._renderStrip();
    }
    if (inspector) this._renderInspector();
    if (strip) this._renderLayers();
    this._renderSave();
    this._saveSoon();
  }

  undoStep(back = true) {
    const from = back ? this.undo : this.redo;
    const to = back ? this.redo : this.undo;
    if (!from.length) return;
    to.push(JSON.stringify(this.doc));
    this.doc = JSON.parse(from.pop());
    this.pi = Math.min(this.pi, this.doc.panels.length - 1);
    const ids = new Set(this.panel.blocks.map(b => b.id));
    this.sel = new Set([...this.sel].filter(id => ids.has(id)));
    this._touch();
  }

  addBlock(kind, extra = {}) {
    const p = this.panel;
    if (!p) return null;
    if (p.blocks.length >= (this.data?.limits?.blocks || 200)) { window.uiModule?.showError?.('This panel is full.'); return null; }
    this._snapshot();
    const { w, h } = this.frame;
    const real = kind === 'ellipse' ? 'shape' : kind;
    const size = { text: [w * 0.5, h * 0.14], arrow: [w * 0.25, h * 0.06], line: [w * 0.25, h * 0.04], note: [w * 0.22, h * 0.2],
      logo: [h * 0.18, h * 0.18], group: [w * 0.45, h * 0.45], character: [w * 0.28, h * 0.3] }[real] || [w * 0.3, h * 0.3];
    const n = p.blocks.length % 8;
    const b = { id: _newId(p.blocks), kind: real, label: extra.label ?? (real === 'text' ? 'Text' : ''), description: extra.description || '',
      x: _r1(extra.x ?? (w - size[0]) / 2 + n * 12), y: _r1(extra.y ?? (h - size[1]) / 2 + n * 12), w: _r1(extra.w ?? size[0]), h: _r1(extra.h ?? size[1]),
      rotate: extra.rotate || 0, style: { ...(extra.style || {}) } };
    if (kind === 'ellipse') b.style.shape = 'ellipse';
    if (real === 'character') { b.rig = extra.rig || this.rigs?.rigs?.[0]?.name || 'fox'; b.label = extra.label ?? ''; }
    if (extra.link) b.link = extra.link;
    if (this.activeLayer && this.activeLayer !== LAYER_DEFAULT && !hiddenSet(this.doc).has(this.activeLayer)) b.layer = this.activeLayer;
    if (real === 'group') p.blocks.unshift(b); else p.blocks.push(b);
    p.blocks = sortByLayer(p.blocks, this.doc);
    this.sel = new Set([b.id]);
    this._touch();
    this.host.querySelector('[data-sb-field="label"]')?.focus();
    return b;
  }

  addFromPalette(i) {
    const m = this.palette?.[i];
    if (!m) return;
    if (m.from === 'element') {
      const [x, y, w, h] = m.box;
      const style = {};
      if (m.shape === 'ellipse') style.shape = 'ellipse';
      if (m.colour) style.colour = m.colour;
      this.addBlock(m.kind, { label: m.label, x, y, w, h, rotate: m.rotate, link: m.link, style });
      this.palette = this.palette.filter((_x, j) => j !== i);
      this._renderPalette();
    } else {
      this.addBlock('image', { label: m.label, link: m.link, description: m.description || '' });
    }
  }

  arrange(how) {
    const p = this.panel;
    if (!p || !this.sel.size) return;
    this._snapshot();
    p.blocks = sortByLayer(zMove(p.blocks, [...this.sel], how), this.doc);
    this._touch();
  }

  align(how) {
    const sel = this._selected();
    if (!sel.length) return;
    this._snapshot();
    alignBlocks(sel, how, this.frame);
    this._touch();
  }

  duplicate() {
    const p = this.panel;
    const sel = this._selected();
    if (!p || !sel.length) return;
    this._snapshot();
    const fresh = [];
    for (const b of sel) {
      const d = _clone(b);
      d.id = _newId(p.blocks.concat(fresh));
      d.x = _r1(d.x + 16); d.y = _r1(d.y + 16);
      if (String(d.link || '').startsWith('el:')) delete d.link;
      fresh.push(d);
    }
    p.blocks.push(...fresh);
    p.blocks = sortByLayer(p.blocks, this.doc);
    this.sel = new Set(fresh.map(b => b.id));
    this._touch();
  }

  remove() {
    const p = this.panel;
    if (!p || !this.sel.size) return;
    this._snapshot();
    const gone = this.sel;
    p.blocks = p.blocks.filter(b => !gone.has(b.id));
    p.blocks.forEach(b => { if (b.group && gone.has(b.group)) delete b.group; });
    this.sel = new Set();
    this._touch();
    this.loadPalette();
  }

  selectPanel(i) {
    if (i === this.pi || i < 0 || i >= this.doc.panels.length) return;
    this.pi = i;
    this.sel = new Set();
    this._renderStrip();
    this._renderStage();
    this._renderLayers();
    this._renderInspector();
    this.loadPalette();
    this._sayPanel();
  }

  addPanel(dup = false) {
    if (this.doc.panels.length >= (this.data?.limits?.panels || 60)) { window.uiModule?.showError?.('A storyboard holds at most 60 panels.'); return; }
    this._snapshot();
    const used = new Set(this.doc.panels.map(p => p.id));
    let n = 1;
    while (used.has(`p${n}`)) n++;
    const p = dup ? _clone(this.panel) : { title: '', duration: 3, notes: '', blocks: [] };
    p.id = `p${n}`;
    if (dup && p.title) p.title = `${p.title} (copy)`;
    this.doc.panels.splice(this.pi + 1, 0, p);
    this.pi += 1;
    this.sel = new Set();
    this._touch();
  }

  deletePanel() {
    if (this.doc.panels.length <= 1) return;
    this._snapshot();
    this.doc.panels.splice(this.pi, 1);
    this.pi = Math.min(this.pi, this.doc.panels.length - 1);
    this.sel = new Set();
    this._touch();
  }

  movePanel(from, to) {
    const ps = this.doc.panels;
    if (from === to || from < 0 || to < 0 || from >= ps.length || to >= ps.length) return;
    this._snapshot();
    const [p] = ps.splice(from, 1);
    ps.splice(to, 0, p);
    this.pi = to;
    this._touch();
  }


  _onClick(e) {
    const t = e.target.closest?.('[data-sb-act]');
    const thumb = e.target.closest?.('.sb-thumb');
    if (!t && thumb) { this.selectPanel(Number(thumb.dataset.panel)); return; }
    if (!t) return;
    const act = t.dataset.sbAct;
    if (act.startsWith('attach-') && attachAct(this, act)) return;
    if (act.startsWith('layer-')) { this._layerAct(act.slice(6), t.dataset.layer); return; }
    if (act === 'retry') this.load();
    else if (act === 'new') this.newBoard();
    else if (act === 'board-menu') this.boardMenu(t);
    else if (act === 'refresh-preview') this.refreshPreview();
    else if (act === 'undo') this.undoStep(true);
    else if (act === 'redo') this.undoStep(false);
    else if (act === 'zoom-in' || act === 'zoom-out') {
      const k = this._scale();
      const next = act === 'zoom-in' ? ZOOMS.find(z => z > k + 0.01) : [...ZOOMS].reverse().find(z => z < k - 0.01);
      this.zoom = next || k;
      this._renderStage();
    } else if (act === 'zoom-fit') { this.zoom = 0; this._renderStage(); }
    else if (act === 'send') this.sendToAgent();
    else if (act === 'theirs') { this.dirty = false; this.conflict = null; this.load(); }
    else if (act === 'mine') { this.version = this.conflict?.current || this.version; this.conflict = null; this._renderNotices(); this.dirty = true; this.save(); }
    else if (act === 'panel-add') this.addPanel(false);
    else if (act === 'panel-dup') this.addPanel(true);
    else if (act === 'panel-del') this.deletePanel();
    else if (act === 'panel-up') this.movePanel(this.pi, this.pi - 1);
    else if (act === 'panel-down') this.movePanel(this.pi, this.pi + 1);
    else if (act === 'add') this.addBlock(t.dataset.kind);
    else if (act === 'pose-reset') { const b = this._selected()[0]; if (b?.pose) { this._snapshot(); delete b.pose; this._touch(); } }
    else if (act === 'add-pal') this.addFromPalette(Number(t.dataset.pal));
    else if (['front', 'back', 'forward', 'backward'].includes(act)) this.arrange(act);
    else if (act === 'align') this.align(t.dataset.align);
    else if (act === 'duplicate') this.duplicate();
    else if (act === 'delete') this.remove();
    else if (act === 'mode-draw' || act === 'mode-record') {
      const m = act.slice(5);
      this.mode = this.mode === m ? '' : m;
      this._renderStage(); this._renderInspector();
    } else if (act === 'path-clear') {
      const b = this._selected()[0];
      if (b?.path) { this._snapshot(); delete b.path; this._touch(); }
    } else if (act === 'unlink') {
      const b = this._selected()[0];
      if (b) { this._snapshot(); delete b.link; this._touch(); this.loadPalette(); }
    }
  }

  _onChange(e) {
    this._inChange = true;
    try { this._onChangeNow(e); } finally { this._inChange = false; }
  }

  _onChangeNow(e) {
    if ((e.target.dataset?.sbCharField || e.target.dataset?.sbJoint) && characterField(this, e.target)) return;
    if (e.target.dataset?.sbAttach && attachField(this, e.target)) return;
    if (e.target.dataset?.sbLayerLook) { this._layerAct(e.target.dataset.sbLayerLook, e.target.dataset.layer, e.target.value); return; }
    if (e.target.dataset?.sbMotion) { this._motionField(e.target.dataset.sbMotion, e.target.value); this._renderInspector(); return; }
    const f = e.target.dataset?.sbField;
    if (!f) {
      if (e.target.classList?.contains('sb-pick')) { this.board = e.target.value; this.dirty = false; this.sel = new Set(); this.pi = 0; this.undo = []; this.redo = []; this.load(); }
      return;
    }
    if (f === 'snap') { this.snap = !!e.target.checked; return; }
    if (f === 'ghosts') { this.ghosts = !!e.target.checked; this._renderStage(); return; }
    this._field(f, e.target.value, true);
  }

  _onInput(e) {
    const f = e.target.dataset?.sbField;
    if (!f || e.target.tagName === 'SELECT' || e.target.type === 'checkbox') return;
    this._field(f, e.target.value, false);
  }

  _field(f, raw, done) {
    const p = this.panel;
    if (!p) return;
    if (!this._typing) { this._snapshot(); this._typing = true; }
    if (done) this._typing = false;
    if (f.startsWith('p-')) {
      const k = f.slice(2);
      p[k] = k === 'duration' ? Math.max(0.1, Number(raw) || 3) : raw;
      this._touch({ stage: false, strip: k === 'title', inspector: false });
      return;
    }
    const b = this._selected()[0];
    if (!b) return;
    if (f === 'opacity') {
      const v = Number(raw);
      if (raw === '' || !Number.isFinite(v)) return;
      if (v >= 1) delete b.opacity; else b.opacity = Math.max(0, v);
    } else if (['ref', 'notes'].includes(f)) {
      if (raw) b[f] = raw; else delete b[f];
    } else if (['x', 'y', 'w', 'h', 'rotate'].includes(f)) {
      const v = Number(raw);
      if (raw === '' || !Number.isFinite(v)) return;
      b[f] = f === 'w' || f === 'h' ? Math.max(1, v) : v;
    } else if (f === 'z') {
      const t = String(raw).trim().toLowerCase();
      if (t === '') delete b.z;
      else if (t === 'ground') b.z = 'ground';
      else if (Number.isFinite(Number(t))) b.z = Number(t);
      else return;
      this._touch({ stage: true, strip: done, inspector: false });
      return;
    } else if (f === 'origin') {
      if (raw) b.origin = raw; else delete b.origin;
      this._touch({ stage: true, strip: done, inspector: false });
      return;
    } else if (f === 'anchor') {
      if (raw && raw !== 'top_left') b.anchor = raw; else delete b.anchor;
      this._touch({ stage: true, strip: done, inspector: false });
      return;
    } else if (['colour', 'emphasis', 'shape'].includes(f)) {
      b.style = { ...(b.style || {}) };
      if (raw) b.style[f] = raw; else delete b.style[f];
    } else if (f === 'kind') b.kind = raw;
    else if (f === 'layer') {
      moveToLayer(p, b, raw, this.doc);
      this._touch();
      this._renderLayers();
      return;
    } else b[f] = raw;
    const redraw = done || ['label', 'description', 'opacity'].includes(f);
    this._touch({ stage: redraw, strip: done, inspector: done && ['kind'].includes(f) });
  }

  _onKey(e) {
    if (e.key === 'F6') { this._cycleRegion(e); return; }
    const tag = e.target.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    if (!this.panel || e.target.closest?.('.sb-strip')) return;
    const tKey = e.target.closest?.('[data-t-key]');
    if (tKey && this._timingKey(e, tKey)) return;
    const joint = e.target.closest?.('.sb-joint');
    if (joint && jointKey(this, e, joint)) return;
    const blk = e.target.closest?.('.sb-stage .sb-b');
    const mod = e.ctrlKey || e.metaKey;
    if (e.key === 'Tab' && !mod && !e.altKey && e.target.closest?.('.sb-stage')) {
      const stage = this.host.querySelector('.sb-stage');
      const seq = [];
      for (const n of stage.querySelectorAll('.sb-b:not(.is-locked)')) {
        seq.push(n);
        seq.push(...stage.querySelectorAll(`.sb-jl[data-for="${CSS.escape(n.dataset.block)}"] .sb-joint`));
      }
      const at = seq.indexOf(e.target);
      const next = at < 0 ? null : seq[at + (e.shiftKey ? -1 : 1)];
      if (next) { e.preventDefault(); next.focus(); }
      return;
    }
    if (blk && e.target === blk && !mod && (e.key === 'Enter' || e.key === ' ')) {
      e.preventDefault();
      if (blk.classList.contains('is-locked')) return;
      const id = blk.dataset.block;
      if (e.shiftKey) { if (this.sel.has(id)) this.sel.delete(id); else this.sel.add(id); } else this.sel = new Set([id]);
      this._openJointsFor = this.sel.size === 1 ? id : '';
      this._renderStage(); this._renderInspector();
      this._saySelection();
      return;
    }
    if (mod && (e.key === 'z' || e.key === 'Z')) { e.preventDefault(); this.undoStep(!e.shiftKey); return; }
    if (mod && (e.key === 'y' || e.key === 'Y')) { e.preventDefault(); this.undoStep(false); return; }
    if (mod && (e.key === 'a' || e.key === 'A')) { e.preventDefault(); const off = new Set([...hiddenSet(this.doc), ...lockedSet(this.doc)]); this.sel = new Set(this.panel.blocks.filter(b => !off.has(layerOf(b))).map(b => b.id)); this._renderStage(); this._renderInspector(); this._saySelection(); return; }
    if (!this.sel.size) return;
    if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); const n = this.sel.size; this.remove(); this._say(`${n === 1 ? 'Block' : `${n} blocks`} deleted`); return; }
    // Escape: the Escape layer armed in _renderStage (clears the selection; a second Escape reaches the window)
    if (mod && (e.key === 'd' || e.key === 'D')) { e.preventDefault(); this.duplicate(); return; }
    if (mod && (e.key === ']' || e.key === '}')) { e.preventDefault(); this.arrange(e.shiftKey ? 'front' : 'forward'); return; }
    if (mod && (e.key === '[' || e.key === '{')) { e.preventDefault(); this.arrange(e.shiftKey ? 'back' : 'backward'); return; }
    const arrows = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    if (arrows[e.key]) {
      e.preventDefault();
      const step = e.shiftKey ? 10 * NUDGE : NUDGE;
      this._snapshot();
      for (const b of [...this._selected(), ...riders(this.doc, this.pi, [...this.sel])]) { b.x = _r1(b.x + arrows[e.key][0] * step); b.y = _r1(b.y + arrows[e.key][1] * step); }
      this._touch({ strip: false });
      clearTimeout(this._moveT);
      this._moveT = setTimeout(() => {
        const sel = this._selected();
        if (sel.length === 1) this._say(`moved to x ${Math.round(sel[0].x)}, y ${Math.round(sel[0].y)}`);
        else if (sel.length) this._say(`${sel.length} blocks moved`);
      }, SAY_MOVE_MS);
    }
  }

  _world(e) {
    const world = this.host.querySelector('.sb-world');
    const r = world.getBoundingClientRect();
    const k = this._k || 1;
    return { x: (e.clientX - r.left) / k, y: (e.clientY - r.top) / k };
  }

  _onPointerDown(e) {
    if (e.button !== 0) return;
    this._busy = true;
    const done = () => {
      document.removeEventListener('pointerup', done, true);
      document.removeEventListener('pointercancel', done, true);
      setTimeout(() => {
        this._busy = false;
        if (this._stripMissed) { this._stripMissed = false; this._renderStrip(); }
        if (this._missed) { this._missed = false; this._reloadSoon(); }
      }, 0);
    };
    document.addEventListener('pointerup', done, true);
    document.addEventListener('pointercancel', done, true);
    const tRow = e.target.closest?.('.sb-t-row');
    if (tRow) { e.preventDefault(); this._dragTiming(e, tRow); return; }
    if (this.mode && e.target.closest?.('.sb-frame') && this.sel.size === 1) {
      const onBlock = e.target.closest?.('.sb-b');
      if (this.mode === 'draw' || (this.mode === 'record' && onBlock && this.sel.has(onBlock.dataset.block))) {
        e.preventDefault();
        this._recordPath(e, this.mode === 'record');
        return;
      }
    }
    const joint = e.target.closest?.('.sb-joint');
    if (joint) { e.preventDefault(); dragJoint(this, e, joint.dataset.joint); return; }
    const handle = e.target.closest?.('.sb-h');
    const blockEl = e.target.closest?.('.sb-b');
    const frame = e.target.closest?.('.sb-frame');
    if (!frame) return;
    (blockEl || this.host.querySelector('.sb-stage'))?.focus({ preventScroll: true });
    if (handle) { e.preventDefault(); this._dragHandle(e, handle.dataset.handle); return; }
    if (blockEl) {
      e.preventDefault();
      const id = blockEl.dataset.block;
      if (e.shiftKey || e.ctrlKey || e.metaKey) {
        if (this.sel.has(id)) this.sel.delete(id); else this.sel.add(id);
        this._renderStage(); this._renderInspector(); this._saySelection();
        return;
      }
      if (!this.sel.has(id)) { this.sel = new Set([id]); this._renderStage(); this._renderInspector(); this._saySelection(); }
      this._dragMove(e);
      return;
    }
    e.preventDefault();
    this._marquee(e);
  }

  /** Draw (from the pointer) or record (drag the block: route + pace) a motion path for the selected block. */
  _recordPath(e, record) {
    const b = this._selected()[0];
    if (!b) return;
    const t0 = performance.now();
    const start = this._world(e);
    const off = record ? { x: start.x - (b.x + b.w / 2), y: start.y - (b.y + b.h / 2) } : { x: 0, y: 0 };
    const pts = [[_r1(start.x - off.x), _r1(start.y - off.y)]];
    this._live = pts;
    const el = this.host.querySelector(`.sb-b[data-block="${CSS.escape(b.id)}"]`);
    const move = (ev) => {
      const p = this._world(ev);
      pts.push([_r1(p.x - off.x), _r1(p.y - off.y)]);
      if (record && el) { el.style.left = `${p.x - off.x - b.w / 2}px`; el.style.top = `${p.y - off.y - b.h / 2}px`; }
      const world = this.host.querySelector('.sb-world');
      world?.querySelector('.sb-paths')?.remove();
      world?.insertAdjacentHTML('beforeend', this._pathsSvg());
    };
    const up = () => {
      document.removeEventListener('pointermove', move);
      document.removeEventListener('pointerup', up);
      document.removeEventListener('pointercancel', up);
      this._live = null;
      const thin = thinPath(pts, 3);
      if (thin.length >= 2 && Math.hypot(thin[thin.length - 1][0] - thin[0][0], thin[thin.length - 1][1] - thin[0][1]) > 4) {
        this._snapshot();
        b.path = { ...(b.path || {}), points: thin.slice(0, 64) };
        if (record) b.path.duration = Math.round(Math.max(0.2, (performance.now() - t0) / 1000) * 100) / 100;
      }
      this.mode = '';
      this._touch();
    };
    document.addEventListener('pointermove', move);
    document.addEventListener('pointerup', up);
    document.addEventListener('pointercancel', up);
  }

  /** Timing strip: drag a bar to move its start, its end grip to stretch the hold (snaps to 0.1 s). */
  _dragTiming(e, row) {
    const b = this._block(row.dataset.tBlock);
    const lane = row.querySelector('.sb-t-lane');
    if (!b || !lane) return;
    if (!this.sel.has(b.id)) { this.sel = new Set([b.id]); this._renderStage(); this._renderInspector(); }
    const part = e.target.closest?.('[data-t-part]')?.dataset.tPart || '';
    const dflt = Number(this.data?.motion?.params?.duration?.default) || 0.8;
    const t0 = timingOf(b, this.panel.duration, dflt);
    const pxPerS = lane.getBoundingClientRect().width / (this._tTotal || this.panel.duration || 3);
    const x0 = e.clientX;
    let moved = false;
    const snap = (s) => Math.round(s * 10) / 10;
    const move = (ev) => {
      const dt = (ev.clientX - x0) / pxPerS;
      if (!moved && Math.abs(ev.clientX - x0) < 3) return;
      if (!moved) { this._snapshot(); moved = true; }
      const t = { ...t0 };
      if (part === 'end') t.hold = Math.max(0, snap(t0.hold + dt));
      else if (part === 'enter' && ev.shiftKey) t.enter = Math.max(0.1, snap(t0.enter + dt));
      else t.start = Math.max(0, snap(t0.start + dt));
      if (part === 'end' && !b.motion?.enter && t.enter === 0) t.enter = 0;
      setTiming(b, t);
      this._renderTiming();
    };
    const up = () => {
      document.removeEventListener('pointermove', move);
      document.removeEventListener('pointerup', up);
      document.removeEventListener('pointercancel', up);
      if (moved) this._touch({ strip: false });
    };
    document.addEventListener('pointermove', move);
    document.addEventListener('pointerup', up);
    document.addEventListener('pointercancel', up);
  }

  _dragMove(e) {
    const start = this._world(e);
    const sel = this._selected();
    const ride = riders(this.doc, this.pi, [...this.sel]);
    const orig = sel.map(b => ({ b, x: b.x, y: b.y }));
    const rideOrig = ride.map(b => ({ b, x: b.x, y: b.y }));
    const rideIds = new Set(ride.map(b => b.id));
    const others = this.panel.blocks.filter(b => !this.sel.has(b.id) && !rideIds.has(b.id) && b.kind !== 'group');
    let moved = false;
    const move = (ev) => {
      const p = this._world(ev);
      let dx = p.x - start.x; let dy = p.y - start.y;
      if (!moved && Math.hypot(dx, dy) * (this._k || 1) < 3) return;
      if (!moved) { this._snapshot(); moved = true; }
      if (this.snap && !ev.altKey) {
        const box = boundsOf(orig.map(o => ({ x: o.x + dx, y: o.y + dy, w: o.b.w, h: o.b.h })));
        const s = snapDelta(box, others, this.frame, SNAP_PX / (this._k || 1));
        dx += s.dx; dy += s.dy;
      }
      for (const o of orig.concat(rideOrig)) {
        o.b.x = _r1(o.x + dx); o.b.y = _r1(o.y + dy);
        const el = this.host.querySelector(`.sb-b[data-block="${CSS.escape(o.b.id)}"]`);
        if (el) { el.style.left = `${o.b.x}px`; el.style.top = `${o.b.y}px`; }
        const jl = this.host.querySelector(`.sb-jl[data-for="${CSS.escape(o.b.id)}"]`);
        if (jl) { jl.style.left = `${o.b.x}px`; jl.style.top = `${o.b.y}px`; }
      }
      this._renderHandles();
    };
    const up = () => {
      document.removeEventListener('pointermove', move);
      document.removeEventListener('pointerup', up);
      document.removeEventListener('pointercancel', up);
      if (moved) this._touch();
    };
    document.addEventListener('pointermove', move);
    document.addEventListener('pointerup', up);
    document.addEventListener('pointercancel', up);
  }

  _dragHandle(e, which) {
    const b = this._selected()[0];
    if (!b) return;
    this._snapshot();
    const o = { x: b.x, y: b.y, w: b.w, h: b.h, r: Number(b.rotate) || 0 };
    const [cx, cy] = pivotOf(b);
    const p0 = this._world(e);
    const a0 = Math.atan2(p0.y - cy, p0.x - cx) * 180 / Math.PI;
    const turnAt = (x, y, px, py, deg) => {
      const r = deg * Math.PI / 180;
      return [px + (x - px) * Math.cos(r) - (y - py) * Math.sin(r), py + (x - px) * Math.sin(r) + (y - py) * Math.cos(r)];
    };
    const move = (ev) => {
      const p = this._world(ev);
      if (which === 'rot') {
        let d = Math.atan2(p.y - cy, p.x - cx) * 180 / Math.PI - a0;
        d = ((d + 180) % 360 + 360) % 360 - 180;
        let a = o.r + d;
        if (ev.shiftKey) a = Math.round(a / 15) * 15;
        b.rotate = _r1(a);
      } else {
        const rad = -o.r * Math.PI / 180;
        const lx = cx + (p.x - cx) * Math.cos(rad) - (p.y - cy) * Math.sin(rad);
        const ly = cy + (p.x - cx) * Math.sin(rad) + (p.y - cy) * Math.cos(rad);
        let x0 = o.x; let y0 = o.y; let x1 = o.x + o.w; let y1 = o.y + o.h;
        if (which.includes('w')) x0 = Math.min(lx, x1 - 4); else x1 = Math.max(lx, x0 + 4);
        if (which.includes('n')) y0 = Math.min(ly, y1 - 4); else y1 = Math.max(ly, y0 + 4);
        if (ev.shiftKey && o.w && o.h) {
          const ratio = o.w / o.h;
          const w = x1 - x0; const h = y1 - y0;
          if (w / h > ratio) { const nw = h * ratio; if (which.includes('w')) x0 = x1 - nw; else x1 = x0 + nw; } else { const nh = w / ratio; if (which.includes('n')) y0 = y1 - nh; else y1 = y0 + nh; }
        }
        if (this.snap && !ev.altKey && !o.r) {
          const g = GRID;
          if (which.includes('w')) x0 = Math.round(x0 / g) * g; else x1 = Math.round(x1 / g) * g;
          if (which.includes('n')) y0 = Math.round(y0 / g) * g; else y1 = Math.round(y1 / g) * g;
        }
        if (o.r) {
          const fx = which.includes('w') ? x1 : x0; const fy = which.includes('n') ? y1 : y0;
          const [n1x, n1y] = pivotOf({ ...b, x: x0, y: y0, w: Math.max(1, x1 - x0), h: Math.max(1, y1 - y0) });
          const [bx, by] = turnAt(fx, fy, cx, cy, o.r);
          const [ax, ay] = turnAt(fx, fy, n1x, n1y, o.r);
          x0 += bx - ax; x1 += bx - ax; y0 += by - ay; y1 += by - ay;
        }
        b.x = _r1(x0); b.y = _r1(y0); b.w = _r1(Math.max(1, x1 - x0)); b.h = _r1(Math.max(1, y1 - y0));
      }
      const el = this.host.querySelector(`.sb-b[data-block="${CSS.escape(b.id)}"]`);
      if (el) { el.style.left = `${b.x}px`; el.style.top = `${b.y}px`; el.style.width = `${b.w}px`; el.style.height = `${b.h}px`; el.style.transform = `rotate(${b.rotate || 0}deg)`; el.style.transformOrigin = originCss(b).replace(';transform-origin:', ''); }
      this._renderHandles();
    };
    const up = () => {
      document.removeEventListener('pointermove', move);
      document.removeEventListener('pointerup', up);
      document.removeEventListener('pointercancel', up);
      this._touch();
    };
    document.addEventListener('pointermove', move);
    document.addEventListener('pointerup', up);
    document.addEventListener('pointercancel', up);
  }

  _marquee(e) {
    const world = this.host.querySelector('.sb-world');
    const start = this._world(e);
    const box = document.createElement('div');
    box.className = 'sb-marquee';
    world.appendChild(box);
    const add = e.shiftKey || e.ctrlKey || e.metaKey;
    const before = new Set(add ? this.sel : []);
    let r = null;
    const move = (ev) => {
      const p = this._world(ev);
      r = { x: Math.min(p.x, start.x), y: Math.min(p.y, start.y), w: Math.abs(p.x - start.x), h: Math.abs(p.y - start.y) };
      box.style.cssText = `left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px`;
    };
    const up = () => {
      document.removeEventListener('pointermove', move);
      document.removeEventListener('pointerup', up);
      document.removeEventListener('pointercancel', up);
      box.remove();
      const off = new Set([...hiddenSet(this.doc), ...lockedSet(this.doc)]);
      const hit = r && r.w * (this._k || 1) > 3 ? this.panel.blocks.filter(b => !off.has(layerOf(b)) && b.x < r.x + r.w && b.x + b.w > r.x && b.y < r.y + r.h && b.y + b.h > r.y
        && !(b.x <= r.x && b.y <= r.y && b.x + b.w >= r.x + r.w && b.y + b.h >= r.y + r.h)).map(b => b.id) : [];
      this.sel = new Set([...before, ...hit]);
      this._renderStage();
      this._renderInspector();
    };
    document.addEventListener('pointermove', move);
    document.addEventListener('pointerup', up);
    document.addEventListener('pointercancel', up);
  }


  async save() {
    if (!this.dirty || this.saving || this.conflict || !this.doc) return;
    this.saving = true;
    this._renderSave();
    const sent = JSON.stringify(this.doc);
    try {
      const out = await apiJson(`${API}/doc`, { method: 'PUT', query: this.query, body: { doc: this.doc, version: this.version } });
      this.version = out.board.hash;
      if (JSON.stringify(this.doc) === sent) {
        const pid = this.panel?.id;
        this.doc = out.board.doc;
        const keep = this.doc.panels.findIndex(p => p.id === pid);
        if (keep >= 0) this.pi = keep;
        this.dirty = false;
      }
      if (this.data?.board) { this.data.board.hash = this.version; this.data.board.error = null; }
      try { this.onSaved?.(this.version); } catch (_) { /* the editor's preview is extra */ }
    } catch (e) {
      if (e?.status === 409) this.conflict = { current: e.data?.detail?.current || null };
      else { window.uiModule?.showError?.(`Not saved: ${errorText(e)}`); this.dirty = true; }
    } finally {
      this.saving = false;
      this._renderNotices();
      this._renderSave();
      if (this.dirty && !this.conflict) this._saveSoon();
    }
  }

  boardMenu(anchor) {
    const r = anchor.getBoundingClientRect();
    const gone = this.data?.deleted || [];
    const items = [
      { label: 'Save as…', icon: _svg('copy', 13), action: () => this.saveAs() },
      ...(this.chat ? [{ label: this.data?.scope?.kind === 'project' ? 'Save as… into this chat' : 'Save as… into the project', icon: _svg('folder-input', 13),
        action: () => this.saveAs(this.data?.scope?.kind === 'project' ? 'chat' : 'project') }] : []),
      { label: 'Duplicate', icon: _svg('copy', 13), action: () => this.saveAs('', true) },
      { label: 'Rename…', icon: _svg('pencil', 13), action: () => this.renameBoard() },
      { separator: true },
      ...gone.slice(0, 8).map(g => ({ label: `Restore "${g.title}"`, icon: _svg('archive-restore', 13), action: () => this.undelete(g.token) })),
      { label: 'Move to Trash', icon: _svg('trash-2', 13), danger: true, action: () => this.deleteBoard() },
    ];
    import('../ui/widgets/contextMenu.js').then(m => m.openContextMenu(items, { x: r.left, y: r.bottom + 4, returnFocus: anchor }));
  }

  async _boardCall(path, body, msg) {
    await this.flush();
    try {
      return await apiJson(`${API}/${path}`, { method: 'POST', query: this.query, body: body || {} });
    } catch (e) { window.uiModule?.showError?.(`${msg}: ${errorText(e)}`); return null; }
  }

  async saveAs(to = '', dup = false) {
    const title = this.doc?.title || this.board;
    const name = dup ? `${title} copy` : await window.uiModule?.styledPrompt?.('Name of the copy:', {
      title: 'Save storyboard as', defaultValue: `${title} 2`, confirmText: 'Save', maxLength: 120 });
    if (!name || !String(name).trim()) return;
    const out = await this._boardCall('save-as', { name: String(name).trim(), to }, 'Not saved');
    if (!out) return;
    if (to) { window.uiModule?.showToast?.(`Saved into the ${to === 'chat' ? 'chat' : 'project'} as "${out.board.doc.title}"`); return; }
    this.board = out.board.id; this.undo = []; this.redo = []; this.sel = new Set();
    window.uiModule?.showToast?.(`Saved as "${out.board.doc.title}"`);
    await this.load({ quiet: true });
  }

  async renameBoard() {
    const name = await window.uiModule?.styledPrompt?.('New name:', { title: 'Rename storyboard', defaultValue: this.doc?.title || '', confirmText: 'Rename', maxLength: 120 });
    if (!name || !String(name).trim()) return;
    const out = await this._boardCall('rename', { name: String(name).trim(), version: this.version }, 'Not renamed');
    if (!out) return;
    this.board = out.board.id;
    await this.load({ quiet: true });
  }

  async deleteBoard() {
    const ok = await (window.uiModule?.styledConfirm?.(`Move "${this.doc?.title || this.board}" to the Trash? You can restore it from the Trash or this menu.`, { title: 'Move to Trash', confirmText: 'Move to Trash', danger: true }) ?? Promise.resolve(true));
    if (!ok) return;
    const out = await this._boardCall('delete', {}, 'Not deleted');
    if (!out) return;
    this.board = ''; this.dirty = false; this.undo = []; this.redo = []; this.sel = new Set(); this.pi = 0;
    window.uiModule?.showToast?.('Storyboard moved to the Trash: restore it there or from the More menu next to its name');
    await this.load();
  }

  async undelete(token) {
    const out = await apiJson(`${API}/undelete`, { method: 'POST', query: { chat: this.query.chat, project: this.project }, body: { token } }).catch(e => { window.uiModule?.showError?.(errorText(e)); return null; });
    if (!out) return;
    this.board = out.board.id;
    await this.load();
  }

  /** "Refresh preview": the draft-preview script is (re)written and the agent asked to run it with its python
   *  tool, so the run passes the chat's gate like any python call. */
  async refreshPreview() {
    const out = await this._boardCall('refresh-preview', {}, 'No refresh');
    if (!out) return;
    if (this.data) this.data.code = { ...(this.data.code || {}), state: 'pending' };
    this._renderNotices(); this._renderStage(); this._renderStrip();
    const target = this.chat || window.sessionModule?.getCurrentSessionId?.() || '';
    try { if (target && window.sessionModule?.getCurrentSessionId?.() !== target) await window.sessionModule?.selectSession?.(target); } catch (_) { /* stays */ }
    window.chatModule?.sendKeepingDraft?.(out.text);
    clearTimeout(this._poll);
    this._poll = setTimeout(() => this.load({ quiet: true }), 3000);
  }

  /** Wait until every edit is stored (a save in flight included); the editor's Apply / Send / Done need the
   *  board as the user left it on the server. */
  async flush() {
    for (let i = 0; i < 100 && (this.saving || this.dirty) && !this.conflict; i++) {
      if (this.saving) await new Promise(r => setTimeout(r, 50));
      else await this.save();
    }
  }

  /** Put the board back to ``version`` (the editor's Cancel); the current one goes into history. */
  async restoreTo(version) {
    if (!version || version === this.version) return;
    this.dirty = false;
    try {
      await apiJson(`${API}/restore`, { method: 'POST', query: this.query, body: { to: version, version: this.version } });
    } catch (e) { window.uiModule?.showError?.(`Not restored: ${errorText(e)}`); }
  }

  async newBoard() {
    try {
      const out = await apiJson(`${API}/new`, { method: 'POST', query: { chat: this.query.chat, project: this.project }, body: {} });
      this.board = out.board.id;
      this.dirty = false; this.sel = new Set(); this.pi = 0; this.undo = []; this.redo = [];
      await this.load();
    } catch (e) { window.uiModule?.showError?.(`No new storyboard: ${errorText(e)}`); }
  }

  async sendToAgent() {
    await this.flush();
    if (this.conflict) { window.uiModule?.showError?.('Settle the conflict first (Load theirs or Keep mine).'); return; }
    const target = this.chat || window.sessionModule?.getCurrentSessionId?.() || '';
    if (!target) { window.uiModule?.showError?.('Open a chat to send the storyboard to.'); return; }
    let out;
    try {
      out = await apiJson(`${API}/send`, { method: 'POST', query: this.query, body: {} });
    } catch (e) { window.uiModule?.showError?.(`Not sent: ${errorText(e)}`); return; }
    try {
      if (window.sessionModule?.getCurrentSessionId?.() !== target) await window.sessionModule?.selectSession?.(target);
    } catch (_) { /* stays on the open chat */ }
    if (typeof window.chatModule?.sendKeepingDraft === 'function') {
      window.chatModule.sendKeepingDraft(out.text);
      window.uiModule?.showToast?.(out.changes ? `Sent ${out.changes} change(s) to the agent` : 'Sent to the agent');
    } else {
      window.uiModule?.showError?.('The chat is not ready to send.');
    }
  }
}

/** Mount a storyboard editor into `host` (project Storyboard tab). Returns the Board. */
export function mountBoard(host, opts = {}) {
  host._sb?.destroy?.();
  const b = new Board(host, opts);
  host._sb = b;
  b.load();
  return b;
}

let _win = null;

export function isStoryboardWindowOpen() { return isWindowShown(document.getElementById(MODAL_ID)); }

/** The storyboard window for a chat (its project's boards when it has one) or a project. */
export function openStoryboardWindow({ chat = '', project = '', board = '', panel } = {}) {
  const sid = chat || (!project ? (window.sessionModule?.getCurrentSessionId?.() || '') : '');
  const opener = document.activeElement;
  const typing = !!opener && (['INPUT', 'TEXTAREA', 'SELECT'].includes(opener.tagName) || opener.isContentEditable);
  const focusOnLoad = !typing && (!opener || opener === document.body || !!opener.matches?.(':focus-visible'));
  const existing = document.getElementById(MODAL_ID);
  if (_win && _win.isOpen() && existing) {
    existing.classList.remove('hidden');
    const body = existing.querySelector('.sb-window-body');
    if (body && (body._sb?.chat !== sid || body._sb?.project !== project || (board && body._sb?.board !== board))) {
      mountBoard(body, { chat: sid, project, board, panel, focusOnLoad });
    } else {
      body?._sb?.load({ quiet: true });
      if (panel != null && body?._sb?.doc) body._sb.selectPanel(panel);
      if (focusOnLoad && !existing.contains(opener)) body?._sb?.focusCanvas();
    }
    return;
  }
  existing?.remove();
  const win = buildToolWindow({
    id: MODAL_ID, title: 'Storyboard', icon: _svg('layout-template', 14), closeId: 'storyboard-window-close',
    contentClass: 'storyboard-window-content',
    body: '<div class="sb-window-body"></div>',
    onClose: () => closeStoryboardWindow(),
    onClosed: () => { if (_win === win) _win = null; },
  });
  _win = win;
  mountBoard(win.modal.querySelector('.sb-window-body'), { chat: sid, project, board, panel, focusOnLoad });
}

export function closeStoryboardWindow() {
  const body = document.querySelector(`#${MODAL_ID} .sb-window-body`);
  body?._sb?.save?.();
  body?._sb?.destroy?.();
  const h = toolWindowFor(MODAL_ID);
  if (h) h.close(); else document.getElementById(MODAL_ID)?.remove();
}

export { blockColour };
export default { openStoryboardWindow, closeStoryboardWindow, isStoryboardWindowOpen, mountBoard, zMove, alignBlocks, snapDelta, boundsOf, thinPath, timingOf, setTiming };
