import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';

export const LAYER_NAMES = ['background', 'midground', 'foreground', 'top'];
export const LAYER_DEFAULT = 'midground';
const _svg = (name, size = 12) => icon(name, { size });

export const layerOf = (b) => b?.layer || LAYER_DEFAULT;
/** Mirrors src/gallery/visuals/scene.py BLENDS (label, CSS mix-blend-mode for the canvas). */
export const LAYER_BLENDS = [['normal', 'Normal', 'normal'], ['add', 'Add', 'plus-lighter'], ['screen', 'Screen', 'screen'], ['multiply', 'Multiply', 'multiply'], ['soft_light', 'Soft light', 'soft-light']];

/** {layer: {opacity?, blend?}} for layers with a look. */
export function layerLooks(doc) {
  const out = new Map();
  for (const L of doc?.layers || []) if (L.opacity != null || L.blend) out.set(L.name, { opacity: L.opacity, blend: L.blend });
  return out;
}

/** Every layer name back to front (mirrors layering.order): the declared list; undeclared background at the
 *  back, any other undeclared built-in just under the next built-in present, else on top. */
export function layerOrder(doc) {
  const out = (doc?.layers || []).map(L => L.name);
  for (const n of LAYER_NAMES.slice(1).reverse()) {
    if (out.includes(n)) continue;
    const nxt = LAYER_NAMES.slice(LAYER_NAMES.indexOf(n) + 1).filter(b => out.includes(b)).map(b => out.indexOf(b));
    out.splice(nxt.length ? nxt[0] : out.length, 0, n);
  }
  if (!out.includes(LAYER_NAMES[0])) out.unshift(LAYER_NAMES[0]);
  return out;
}

export function layerRow(doc, name) { return (doc?.layers || []).find(L => L.name === name) || { name }; }

export function hiddenSet(doc) { return new Set((doc?.layers || []).filter(L => L.hidden).map(L => L.name)); }
export function lockedSet(doc) { return new Set((doc?.layers || []).filter(L => L.locked).map(L => L.name)); }

/** Blocks sorted by layer (stable; list order inside a layer). A block's own `z` is its depth, never renumbered. */
export function sortByLayer(blocks, doc) {
  const rank = new Map(layerOrder(doc).map((n, i) => [n, i]));
  return blocks.map((b, i) => [b, i]).sort((a, c) => ((rank.get(layerOf(a[0])) ?? 0) - (rank.get(layerOf(c[0])) ?? 0)) || (a[1] - c[1])).map(x => x[0]);
}

/** Blocks back to front as drawn, as src/storyboard/doc.py stack(): by layer (list already sorted), then `z`
 * inside the layer (none = 0, higher in front; "ground" = the bottom edge in px, lower on screen in front, as
 * the renderer sorts it), ties in list order. */
export function stackOrder(blocks) {
  const zk = b => (b.z === 'ground' ? (Number(b.y) || 0) + (Number(b.h) || 0)
    : (b.z === undefined || b.z === null || b.z === '') ? 0 : Number(b.z) || 0);
  const out = [];
  let run = [];
  let cur;
  const flush = () => { out.push(...run.slice().sort((a, c) => (zk(a[1]) - zk(c[1])) || (a[0] - c[0])).map(x => x[1])); };
  (blocks || []).forEach((b, i) => {
    if (layerOf(b) !== cur) { flush(); cur = layerOf(b); run = []; }
    run.push([i, b]);
  });
  flush();
  return out;
}

/** The anchor words' box fractions (src/gallery/visuals/units.py; baseline = bottom). */
export const ANCHOR_FRACS = { top_left: [0, 0], top: [0.5, 0], top_right: [1, 0], left: [0, 0.5], centre: [0.5, 0.5],
  right: [1, 0.5], bottom_left: [0, 1], bottom: [0.5, 1], bottom_right: [1, 1], baseline_left: [0, 1],
  baseline: [0.5, 1], baseline_right: [1, 1] };

/** The point a block turns about in board px, as src/storyboard/render.py pivot(): its box centre or `origin`
 *  (an anchor word, [x, y] board px or {anchor, dx, dy}). */
export function pivotOf(b) {
  const o = b.origin;
  if (Array.isArray(o) && o.length === 2) return [Number(o[0]), Number(o[1])];
  let fx = 0.5, fy = 0.5, dx = 0, dy = 0;
  if (typeof o === 'string' && ANCHOR_FRACS[o]) [fx, fy] = ANCHOR_FRACS[o];
  else if (o && typeof o === 'object' && ANCHOR_FRACS[o.anchor]) { [fx, fy] = ANCHOR_FRACS[o.anchor]; dx = Number(o.dx) || 0; dy = Number(o.dy) || 0; }
  return [b.x + fx * b.w + dx, b.y + fy * b.h + dy];
}

/** CSS transform-origin of a block's `origin` (box centre when unset). */
export function originCss(b) {
  const o = b.origin;
  if (o === undefined || o === null || o === '') return '';
  const [px, py] = pivotOf(b);
  const w = Math.max(1, Number(b.w) || 1), h = Math.max(1, Number(b.h) || 1);
  const r1 = n => Math.round(Number(n) * 10) / 10;
  return `;transform-origin:${r1((px - b.x) / w * 100)}% ${r1((py - b.y) / h * 100)}%`;
}

/** Put block `b` into layer `name` at that layer's front. */
export function moveToLayer(panel, b, name, doc) {
  if (name === LAYER_DEFAULT || !name) delete b.layer; else b.layer = name;
  panel.blocks = sortByLayer(panel.blocks.filter(x => x !== b).concat([b]), doc);
}

function _declareAll(doc) {
  doc.layers = layerOrder(doc).map(n => ({ ...layerRow(doc, n) }));
  return doc.layers;
}

/** Clean layer name (mirrors layering.clean_name): lower case, runs of other characters as _. */
export function cleanLayerName(raw) {
  return String(raw || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 40);
}

/** One change to the board's layers: {act: up|down|hide|lock|add|remove|opacity|blend, name, value}. Returns false
 *  when nothing changed. opacity 0-1 (1 drops it), blend a LAYER_BLENDS key (normal drops it). */
export function layerChange(doc, act, name, value) {
  if (act === 'add') {
    const n = cleanLayerName(name);
    if (!n || layerOrder(doc).includes(n)) return false;
    const rows = _declareAll(doc);
    rows.splice(rows.findIndex(L => L.name === LAYER_DEFAULT) + 1, 0, { name: n });
    return true;
  }
  const rows = _declareAll(doc);
  const i = rows.findIndex(L => L.name === name);
  if (i < 0) return false;
  if (act === 'up' || act === 'down') {
    const j = act === 'up' ? i + 1 : i - 1;
    if (j < 0 || j >= rows.length) return false;
    [rows[i], rows[j]] = [rows[j], rows[i]];
  } else if (act === 'hide' || act === 'lock') {
    const k = act === 'hide' ? 'hidden' : 'locked';
    if (rows[i][k]) delete rows[i][k]; else rows[i][k] = true;
  } else if (act === 'opacity') {
    const v = Number(value);
    if (value === '' || value == null || !Number.isFinite(v)) return false;
    const o = Math.round(Math.min(Math.max(v, 0), 1) * 1000) / 1000;
    if (o >= 1) delete rows[i].opacity; else rows[i].opacity = o;
  } else if (act === 'blend') {
    if (!LAYER_BLENDS.some(([k]) => k === value)) return false;
    if (value === 'normal') delete rows[i].blend; else rows[i].blend = value;
  } else if (act === 'remove') {
    if (LAYER_NAMES.includes(name)) return false;
    rows.splice(i, 1);
    for (const p of doc.panels || []) for (const b of p.blocks || []) if (b.layer === name) delete b.layer;
  } else return false;
  for (const p of doc.panels || []) p.blocks = sortByLayer(p.blocks || [], doc);
  return true;
}

/** The Layers list (front on top) for the side panel. */
export function layersHtml(doc, panel, { active = LAYER_DEFAULT, selLayer = '' } = {}) {
  const names = layerOrder(doc);
  const count = new Map();
  for (const b of panel?.blocks || []) count.set(layerOf(b), (count.get(layerOf(b)) || 0) + 1);
  const rows = names.slice().reverse().map((n) => {
    const L = layerRow(doc, n);
    const i = names.indexOf(n);
    const label = n.replace(/_/g, ' ');
    const look = [L.opacity != null ? `${Math.round(L.opacity * 100)}%` : '', L.blend ? (LAYER_BLENDS.find(x => x[0] === L.blend)?.[1] || L.blend) : ''].filter(Boolean).join(' ');
    return `<li class="sb-layer${n === active ? ' is-active' : ''}${L.hidden ? ' is-hidden' : ''}${n === selLayer ? ' has-sel' : ''}" data-layer="${esc(n)}">
      <button type="button" class="sb-layer-name" data-sb-act="layer-pick" data-layer="${esc(n)}" aria-pressed="${n === active}" title="New blocks go here">${esc(label)}${look ? `<span class="sb-layer-look" title="Opacity / blend">${esc(look)}</span>` : ''}<span class="sb-layer-n">${count.get(n) || ''}</span></button>
      <button type="button" class="todo-icon-btn" data-sb-act="layer-hide" data-layer="${esc(n)}" aria-pressed="${!!L.hidden}" title="${L.hidden ? 'Show' : 'Hide'} (hidden layers are not drawn)" aria-label="${L.hidden ? 'Show' : 'Hide'} ${esc(label)}">${_svg(L.hidden ? 'eye-off' : 'eye')}</button>
      <button type="button" class="todo-icon-btn" data-sb-act="layer-lock" data-layer="${esc(n)}" aria-pressed="${!!L.locked}" title="${L.locked ? 'Unlock' : 'Lock'} (locked blocks cannot be picked on the canvas)" aria-label="${L.locked ? 'Unlock' : 'Lock'} ${esc(label)}">${_svg(L.locked ? 'lock' : 'lock-open')}</button>
      <button type="button" class="todo-icon-btn" data-sb-act="layer-up" data-layer="${esc(n)}" title="Move towards the front" aria-label="Move ${esc(label)} towards the front"${i >= names.length - 1 ? ' disabled' : ''}>${_svg('chevron-up')}</button>
      <button type="button" class="todo-icon-btn" data-sb-act="layer-down" data-layer="${esc(n)}" title="Move towards the back" aria-label="Move ${esc(label)} towards the back"${i === 0 ? ' disabled' : ''}>${_svg('chevron-down')}</button>
      ${LAYER_NAMES.includes(n) ? '' : `<button type="button" class="todo-icon-btn danger" data-sb-act="layer-remove" data-layer="${esc(n)}" title="Remove the layer (its blocks go to ${LAYER_DEFAULT})" aria-label="Remove ${esc(label)}">${_svg('x')}</button>`}
    </li>`;
  }).join('');
  const A = layerRow(doc, active);
  const aLabel = active.replace(/_/g, ' ');
  const blendOpts = LAYER_BLENDS.map(([k, l]) => `<option value="${k}"${(A.blend || 'normal') === k ? ' selected' : ''}>${l}</option>`).join('');
  return `<div class="vt-head">${_svg('layers')}<span>Layers</span></div>
    <ul class="sb-layers-list" aria-label="Layers, front first">${rows}</ul>
    <div class="vt-fields sb-layer-looks" data-layer="${esc(active)}">
      <label class="vt-field"><span>Opacity</span><input type="number" step="0.05" min="0" max="1" value="${A.opacity ?? 1}" data-sb-layer-look="opacity" data-fk="ll:opacity" data-layer="${esc(active)}" aria-label="${esc(`Opacity of ${aLabel}`)}"></label>
      <label class="vt-field"><span>Blend</span><select data-sb-layer-look="blend" data-fk="ll:blend" data-layer="${esc(active)}" aria-label="${esc(`Blend of ${aLabel}`)}">${blendOpts}</select></label>
    </div>
    <form class="sb-layer-add" data-sb-form="layer-add"><input type="text" maxlength="40" placeholder="New layer" aria-label="New layer name" data-sb-layer-new><button type="submit" class="todo-icon-btn" title="Add a layer over ${LAYER_DEFAULT}" aria-label="Add a layer">${_svg('plus')}</button></form>`;
}
