import {
  DEFAULT_FORCES, FORCE_RANGES, clamp, createSimulation, fitTransform, labelAlpha, nodeRadius,
  normaliseForces, placeLabels, seedPositions, segDist2,
} from './graphPhysics.js';
import { groupIndex, matchQuery, parseQuery, withTagNodes } from './graphQuery.js';
import { icon } from './icons.js';
import { localDay } from './fmtTime.js';
import { esc as _esc } from './escape.js';
import { apiJson } from '../boot/http.js';
import Storage from '../boot/storage.js';

export { neighbourhood } from './graphPhysics.js';
export { localGraph } from './graphQuery.js';

const LAYOUT_PREFIX = 'outis-graph-layout:';
const PREFS_PREFIX = 'outis-graph-prefs:';
const LAYOUT_MAX = 6000;
const PALETTE = ['--hl-function', '--hl-string', '--hl-keyword', '--hl-builtin', '--green', '--accent-warm',
  '--color-accent', '--warn', '--hl-params'];
const MIN_SCALE = 0.04, MAX_SCALE = 6;
const AUTOFIT_MS = 1600;
export const VIEW_DEFAULTS = Object.freeze({ ...DEFAULT_FORCES, labels: 5, nodeSize: 1, linkWidth: 1, arrows: false,
  tagNodes: false, query: '', hidden: [], groups: [] });
const DEFAULT_PREFS = Object.freeze({ ...VIEW_DEFAULTS, panel: false, sections: ['display'] });
export const GROUP_COLORS = Object.freeze([
  ['--hl-function', 'Blue'], ['--hl-string', 'Yellow'], ['--hl-keyword', 'Purple'], ['--hl-builtin', 'Cyan'],
  ['--green', 'Green'], ['--accent-warm', 'Orange'], ['--red', 'Red'], ['--warn', 'Amber'], ['--color-accent', 'Sky'],
  ['--hl-params', 'Slate'],
]);
const GROUP_TOKENS = new Set(GROUP_COLORS.map(([t]) => t));
const VIEWS_PREF = 'graph_views';
const VIEWS_LOCAL = 'outis-graph-views';
const _lastView = new Map();

const _layouts = new Map();

const SVG = (name, size = 13, fill = false) => icon(name, { size, fill });
const ICON = {
  fit: SVG('scan'),
  layout: SVG('rotate-ccw'),
  tune: SVG('sliders-horizontal'),
  plus: SVG('plus'),
  minus: SVG('minus'),
  clock: SVG('clock'),
  play: SVG('play', 13, true),
  pause: SVG('pause', 13, true),
  up: SVG('chevron-up', 11),
  x: SVG('x', 11),
};

export function loadLayout(key) {
  if (!key) return new Map();
  if (_layouts.has(key)) return _layouts.get(key);
  const raw = Storage.getJSON(LAYOUT_PREFIX + key, null);
  const map = new Map(raw && typeof raw === 'object' ? Object.entries(raw) : []);
  _layouts.set(key, map);
  return map;
}

export function clearLayout(key) {
  _layouts.delete(key);
  Storage.remove(LAYOUT_PREFIX + key);
}

function _saveLayout(key, nodes) {
  if (!key) return;
  const map = loadLayout(key);
  for (const n of nodes) {
    if (!Number.isFinite(n.x)) continue;
    map.delete(n.id);
    map.set(n.id, n.pinned ? [Math.round(n.x), Math.round(n.y), 1] : [Math.round(n.x), Math.round(n.y)]);
  }
  while (map.size > LAYOUT_MAX) map.delete(map.keys().next().value);
  Storage.setJSON(LAYOUT_PREFIX + key, Object.fromEntries(map));
}

export function loadPrefs(key) {
  const raw = (key && Storage.getJSON(PREFS_PREFIX + key, null)) || {};
  return normalisePrefs(raw);
}

const _num = (v, lo, hi, fb) => (Number.isFinite(Number(v)) ? clamp(Number(v), lo, hi) : fb);

/** Prefs with every field in range; unknown group colours dropped. */
export function normalisePrefs(raw = {}) {
  const groups = (Array.isArray(raw.groups) ? raw.groups : [])
    .filter(g => g && typeof g.query === 'string' && GROUP_TOKENS.has(g.color))
    .map(g => ({ query: g.query.slice(0, 200), color: g.color })).slice(0, 24);
  return {
    ...DEFAULT_PREFS, ...raw, ...normaliseForces(raw),
    labels: _num(raw.labels, 1, 14, VIEW_DEFAULTS.labels),
    nodeSize: _num(raw.nodeSize, 0.4, 3, 1), linkWidth: _num(raw.linkWidth, 0.2, 4, 1),
    arrows: raw.arrows === true, tagNodes: raw.tagNodes === true,
    query: typeof raw.query === 'string' ? raw.query.slice(0, 300) : '',
    hidden: Array.isArray(raw.hidden) ? raw.hidden.filter(x => typeof x === 'string') : [],
    groups, sections: Array.isArray(raw.sections) ? raw.sections : DEFAULT_PREFS.sections,
  };
}

/** The saved-view part of prefs. */
export function viewOf(prefs) {
  const out = {};
  for (const k of Object.keys(VIEW_DEFAULTS)) out[k] = Array.isArray(prefs[k]) ? prefs[k].map(x => (typeof x === 'object' ? { ...x } : x)) : prefs[k];
  return out;
}

const LOCAL_KEY = 'outis-graph-local';
export function localLinks() {
  const raw = Storage.getJSON(LOCAL_KEY, null) || {};
  return { incoming: raw.incoming !== false, outgoing: raw.outgoing !== false, siblings: raw.siblings !== false };
}
export function setLocalLinks(patch) {
  const next = { ...localLinks(), ...patch };
  if (!next.incoming && !next.outgoing) next[patch.incoming === false ? 'outgoing' : 'incoming'] = true;
  Storage.setJSON(LOCAL_KEY, next);
  return next;
}

/** In / Out / Siblings chip buttons (data-gv-local). */
export function localLinksHtml(cls = 'doclib-chip lib-graph-chip') {
  const l = localLinks();
  const b = (k, label, title) => `<button type="button" class="${cls}${l[k] ? ' active' : ''}" data-gv-local="${k}" aria-pressed="${l[k] ? 'true' : 'false'}" title="${title}">${label}</button>`;
  return b('incoming', 'In', 'Links to this page') + b('outgoing', 'Out', 'Links from this page') + b('siblings', 'Between', 'Links between the pages around it');
}

let _views = null;
export async function loadViews(force = false) {
  if (_views && !force) return _views;
  try {
    _views = (await apiJson('/api/prefs/' + VIEWS_PREF)).value || {};
  } catch (_) { _views = Storage.getJSON(VIEWS_LOCAL, null) || {}; }
  return _views;
}
export async function saveViews(store) {
  _views = store;
  Storage.setJSON(VIEWS_LOCAL, store);
  await apiJson('/api/prefs/' + VIEWS_PREF, { method: 'PUT', body: { value: store }, fallback: 'Could not save the view' });
  return store;
}

function _colors(el) {
  const cs = getComputedStyle(el);
  const v = (name, fb) => (cs.getPropertyValue(name) || '').trim() || fb;
  return {
    fg: v('--fg', '#ccc'), bg: v('--bg', '#111'), red: v('--red', '#e06c75'), muted: v('--color-muted', '#888'),
    border: v('--border', '#444'), palette: PALETTE.map(t => v(t, '#888')),
    token: (name) => v(name, '#888'),
  };
}

const _reduced = () => !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
const _STYLES = { 0: { dash: [], alpha: 1, arrow: true }, 1: { dash: [4, 3], alpha: 1, arrow: true },
  2: { dash: [1, 3], alpha: 1, arrow: true }, 3: { dash: [9, 4], alpha: 1, arrow: false }, 4: { dash: [], alpha: 0.4, arrow: true } };

/**
 * Draw graph `data` ({nodes: [{id, title, degree}], edges: [{s, t}]}) into `host`.
 * opts: key (layout / prefs), focusId, selectedId, compact (no overlay), onOpen(node),
 *   groupOf(node) -> group id, groupLabel(id), groupColor(id) -> CSS token or null,
 *   edgeStyle(edge) -> 0 solid | 1 dashed | 2 dotted | 3 long dash, undirected | 4 solid, muted,
 *   edgeStyles [{id, dash, alpha, arrow}] (server spec, overrides the defaults below),
 *   edgeTip(edge, a, b) -> text | '',
 *   tip(node) -> {title, sub}, label(node), directed (arrows allowed), ariaLabel.
 */
export function createGraphView(host, data, opts = {}) {
  host.innerHTML = '';
  host.classList.add('graph-view');
  const styles = { ..._STYLES };
  for (const st of opts.edgeStyles || []) styles[st.id] = { dash: st.dash || [], alpha: st.alpha ?? 1, arrow: st.arrow !== false };
  const _dash = (style, scale) => ((styles[style] || styles[0]).dash || []).map(x => x / scale);
  const _arrow = (style) => (styles[style] || styles[0]).arrow !== false;
  const key = opts.key || '';
  const prefsKey = opts.prefsKey || key;
  const prefs = loadPrefs(prefsKey);
  const source = data;
  const hasTags = data.nodes.some(n => (n.tags || []).length);
  if (prefs.tagNodes && hasTags && opts.tagNodes !== false) data = withTagNodes(data);
  const canvas = document.createElement('canvas');
  canvas.className = 'vault-graph-canvas graph-view-canvas';
  canvas.setAttribute('role', 'img');
  canvas.tabIndex = 0;
  canvas.setAttribute('aria-label', opts.ariaLabel || `Link graph, ${data.nodes.length} nodes`);
  const tip = document.createElement('div');
  tip.className = 'vault-graph-tip graph-view-tip hidden';
  tip.setAttribute('role', 'status');
  host.append(canvas, tip);
  const ctx = canvas.getContext('2d');
  let colors = _colors(host);
  const reduced = _reduced();

  const index = new Map();
  const baseGroup = opts.groupOf || (() => '');
  // User groups first (ordered, first match wins), then the default folder / kind group.
  const userGroups = prefs.groups;
  const parsedGroups = userGroups.map(g => parseQuery(g.query));
  const groupOf = (n) => {
    if (n.kind === 'tag') return '~tag';
    const gi = groupIndex(userGroups, n, parsedGroups);
    return gi >= 0 ? '~g' + gi : String(baseGroup(n) ?? '');
  };
  const groupCounts = new Map();
  const nodes = data.nodes.map((n, i) => {
    index.set(n.id, i);
    const group = groupOf(n);
    groupCounts.set(group, (groupCounts.get(group) || 0) + 1);
    const r0 = nodeRadius(n.degree);
    const t = n.created ? Date.parse(n.created) : NaN;
    return { ...n, title: String(n.title ?? n.id), group, x: 0, y: 0, vx: 0, vy: 0, r0, r: r0 * prefs.nodeSize, hidden: false,
      time: Number.isFinite(t) ? t : -Infinity };
  });
  const N = nodes.length;
  const edges = [];
  for (const e of data.edges) {
    const a = index.get(e.s), b = index.get(e.t);
    if (a === undefined || b === undefined || a === b) continue;
    edges.push({ a, b, style: opts.edgeStyle ? (opts.edgeStyle(e) | 0) : 0, data: e });
  }
  const adj = Array.from({ length: N }, () => []);
  edges.forEach((e, k) => { adj[e.a].push(k); adj[e.b].push(k); });
  const rankBoost = new Float32Array(N);
  [...nodes.keys()].sort((x, y) => adj[x].length - adj[y].length).forEach((i, k) => {
    const p = N > 1 ? k / (N - 1) : 1;
    rankBoost[i] = adj[i].length ? 1 + 1.6 * p * p * p : 1;
  });
  const userKey = (g) => (g.startsWith('~g') ? Number(g.slice(2)) : -1);
  const topLabels = new Set([...nodes.keys()].sort((x, y) => adj[y].length - adj[x].length).slice(0, 5));
  const groups = [...groupCounts.entries()].sort((x, y) => {
    const ux = userKey(x[0]), uy = userKey(y[0]);
    if ((ux >= 0) !== (uy >= 0)) return ux >= 0 ? -1 : 1;
    if (ux >= 0) return ux - uy;
    return y[1] - x[1] || x[0].localeCompare(y[0]);
  }).map(([g]) => g);
  const groupColor = new Map();
  const used = new Set(userGroups.map(g => g.color));
  const free = PALETTE.filter(t => !used.has(t));
  let pi = 0;
  for (const g of groups) {
    const u = userKey(g);
    if (u >= 0) { groupColor.set(g, userGroups[u].color); continue; }
    if (g === '~tag') { groupColor.set(g, '--hl-comment'); continue; }
    const token = opts.groupColor ? opts.groupColor(g) : null;
    groupColor.set(g, token || (pi < free.length ? free[pi++] : '--color-muted'));
  }
  const groupName = (g) => {
    const u = userKey(g);
    if (u >= 0) return userGroups[u].query;
    if (g === '~tag') return 'Tags';
    return opts.groupLabel ? opts.groupLabel(g) : (g || 'Other');
  };
  const hiddenGroups = new Set(prefs.hidden.filter(g => groupCounts.has(g)));
  let queryTerms = parseQuery(prefs.query);
  let tlCut = Infinity;
  function applyHidden() {
    for (let i = 0; i < nodes.length; i++) {
      const n = nodes[i];
      const wasHidden = n.hidden;
      n.hidden = i !== focusIdx && (hiddenGroups.has(n.group) || n.time > tlCut
        || (queryTerms.length > 0 && n.kind !== 'tag' && !matchQuery(queryTerms, n)));
      if (wasHidden && !n.hidden && born) born[i] = reduced ? 1 : 0;
    }
  }

  const saved = loadLayout(key);
  const seededShare = seedPositions(nodes, edges, saved);
  const warm = seededShare >= 0.8;
  const sim = createSimulation(nodes, edges, { forces: prefs, alpha: warm ? 0.06 : 1, labelPad: opts.compact ? 4 : 8 });
  if (!warm) sim.settle(reduced ? 400 : (N > 1500 ? 40 : 90), reduced ? 900 : 120);
  else if (reduced) sim.settle(200, 300);

  const focusIdx = opts.focusId && index.has(opts.focusId) ? index.get(opts.focusId) : -1;
  if (focusIdx >= 0 && opts.pinFocus) { const f = nodes[focusIdx]; f.fx = f.x; f.fy = f.y; }
  let born = null;
  applyHidden();
  let selected = opts.selectedId && index.has(opts.selectedId) ? index.get(opts.selectedId) : -1;

  let width = 0, height = 0, dpr = 1;
  let scale = 1, tx = 0, ty = 0;
  let tween = null;
  let zoomGoal = null;
  let inertia = null;
  let autoFitUntil = warm ? 0 : performance.now() + AUTOFIT_MS;
  let interacted = false;
  let refit = false;
  let hover = -1, hoverEdge = -1;
  let matches = null;
  let raf = 0, lastT = 0;
  let destroyed = false;
  const dim = new Float32Array(N);
  const lab = new Float32Array(N);
  const grow = new Float32Array(N);
  const textW = new Float32Array(N);
  born = new Float32Array(N).fill(1);
  let labelFont = '';
  let lastSave = 0;

  const emphasis = () => {
    if (hover >= 0) {
      const s = new Set([hover]);
      for (const k of adj[hover]) { s.add(edges[k].a); s.add(edges[k].b); }
      return s;
    }
    if (hoverEdge >= 0) return new Set([edges[hoverEdge].a, edges[hoverEdge].b]);
    if (matches && matches.size) return matches;
    return null;
  };

  function resize() {
    const rect = host.getBoundingClientRect();
    const w = Math.max(120, rect.width), h = Math.max(120, rect.height);
    dpr = clamp(window.devicePixelRatio || 1, 1, 3);
    const first = !width;
    if (!first) { tx += (w - width) / 2; ty += (h - height) / 2; }
    width = w; height = h;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    sim.setAspect(w / h);
    canvas.style.width = w + 'px';
    canvas.style.height = h + 'px';
    if (first) {
      const last = (opts.glide || opts.glideOnce) && _lastView.get(key);
      if (last && !reduced) {
        scale = last.scale; tx = last.tx + (w - last.w) / 2; ty = last.ty + (h - last.h) / 2;
        setView(fitFor(visibleNodes()));
      } else setView(fitFor(visibleNodes()), false);
    } else if (!interacted) setView(fitFor(visibleNodes()), false);
    kick();
  }

  const visibleNodes = () => nodes.filter(n => !n.hidden);
  const fitFor = (list, pad = 28, maxS = opts.compact ? 2.6 : 1.5) => {
    const bottom = (legend && legend.offsetHeight ? legend.offsetHeight + 6 : 0) + (strip && !strip.hidden ? strip.offsetHeight + 6 : 0);
    const h = Math.max(80, height - bottom);
    const p = Math.min(pad, Math.min(width, height) / 8);
    const pts = list.map((n) => {
      const i = index.get(n.id);
      // Compact panes: labels slide inward instead (room would shrink a small graph to nothing).
      if (opts.compact || i === undefined || i === focusIdx || !topLabels.has(i)) return { x: n.x, y: n.y, r: n.r, lh: LABEL_PX + 5 };
      return { x: n.x, y: n.y, r: n.r, lw: Math.min(labelWidth(i) / 2 + 3, width * 0.2), lh: LABEL_PX + 5 };
    });
    if (focusIdx >= 0 && opts.pinFocus && pts.length) {
      const f = nodes[focusIdx];
      const mirror = pts.flatMap(n => [n, { x: 2 * f.x - n.x, y: 2 * f.y - n.y, r: n.r }]);
      return fitTransform(mirror, width, h, p, maxS, MIN_SCALE);
    }
    return fitTransform(pts, width, h, p, maxS, MIN_SCALE);
  };

  function setView(v, animate = true) {
    zoomGoal = null; inertia = null;
    if (!animate || reduced) { scale = v.scale; tx = v.tx; ty = v.ty; tween = null; kick(); return; }
    tween = { from: { scale, tx, ty }, to: v, t0: performance.now(), dur: 420 };
    kick();
  }

  function kick() { if (!raf && !destroyed) raf = requestAnimationFrame(frame); }

  function frame(t) {
    raf = 0;
    if (destroyed) return;
    frameNo++;
    const dt = Math.min(64, lastT ? t - lastT : 16);
    lastT = t;
    let busy = false;
    if (sim.active) {
      if (N <= 2500 || frameNo % 2 === 0 || drag) sim.tick();
      if (N < 600 && sim.alpha > 0.05) sim.tick();
      busy = true;
      if (!sim.active) {
        persist(true);
        if (refit || !interacted) { refit = false; setView(fitFor(visibleNodes())); }
      }
    }
    if (autoFitUntil && !interacted) {
      if (t < autoFitUntil) {
        const goal = fitFor(visibleNodes());
        const k = 1 - Math.exp(-dt / 140);
        scale += (goal.scale - scale) * k; tx += (goal.tx - tx) * k; ty += (goal.ty - ty) * k;
        busy = true;
      } else autoFitUntil = 0;
    }
    if (tween) {
      const p = clamp((t - tween.t0) / tween.dur, 0, 1);
      const e = 1 - Math.pow(1 - p, 3);
      const ls = Math.log(tween.from.scale) + (Math.log(tween.to.scale) - Math.log(tween.from.scale)) * e;
      const s = Math.exp(ls);
      const c0x = (width / 2 - tween.from.tx) / tween.from.scale, c0y = (height / 2 - tween.from.ty) / tween.from.scale;
      const c1x = (width / 2 - tween.to.tx) / tween.to.scale, c1y = (height / 2 - tween.to.ty) / tween.to.scale;
      const cx = c0x + (c1x - c0x) * e, cy = c0y + (c1y - c0y) * e;
      scale = s; tx = width / 2 - cx * s; ty = height / 2 - cy * s;
      if (p >= 1) tween = null; else busy = true;
    }
    if (zoomGoal) {
      const k = reduced ? 1 : 1 - Math.exp(-dt / 70);
      const s = Math.exp(Math.log(scale) + (Math.log(zoomGoal.s) - Math.log(scale)) * k);
      scale = Math.abs(s - zoomGoal.s) / zoomGoal.s < 0.002 ? zoomGoal.s : s;
      tx = zoomGoal.cx - zoomGoal.wx * scale; ty = zoomGoal.cy - zoomGoal.wy * scale;
      if (scale === zoomGoal.s) zoomGoal = null; else busy = true;
    }
    if (inertia) {
      tx += inertia.vx * dt; ty += inertia.vy * dt;
      const f = Math.exp(-dt / 260);
      inertia.vx *= f; inertia.vy *= f;
      if (Math.hypot(inertia.vx, inertia.vy) < 0.02) inertia = null; else busy = true;
    }
    if (easeState(dt)) busy = true;
    draw();
    if (busy || drag) kick();
  }

  function easeState(dt) {
    const emph = emphasis();
    const k = reduced ? 1 : 1 - Math.exp(-dt / 110);
    let moving = false;
    if (tl && tl.playing) { stepTimelapse(dt); moving = true; }
    for (let i = 0; i < N; i++) {
      if (born[i] < 1) { born[i] = Math.min(1, born[i] + dt / 380); moving = true; }
      const want = emph && !emph.has(i) ? 1 : 0;
      const d = want - dim[i];
      if (Math.abs(d) > 0.004) { dim[i] += d * k; moving = true; } else dim[i] = want;
      const g = (i === hover ? 1 : 0) - grow[i];
      if (Math.abs(g) > 0.004) { grow[i] += g * k; moving = true; } else grow[i] = i === hover ? 1 : 0;
    }
    return moving;
  }

  const BUCKETS = 6;
  function draw() {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const emph = emphasis();
    const pad = 40 / scale;
    const vx0 = -tx / scale - pad, vy0 = -ty / scale - pad;
    const vx1 = (width - tx) / scale + pad, vy1 = (height - ty) / scale + pad;
    const inView = (n) => n.x >= vx0 && n.x <= vx1 && n.y >= vy0 && n.y <= vy1;

    ctx.save();
    ctx.translate(tx, ty);
    ctx.scale(scale, scale);
    const baseW = clamp(0.9 * Math.sqrt(scale), 0.55, 1.6) * prefs.linkWidth / scale;
    const lists = new Map();
    const hot = [];
    for (let k = 0; k < edges.length; k++) {
      const e = edges[k];
      const a = nodes[e.a], b = nodes[e.b];
      if (a.hidden || b.hidden) continue;
      if ((a.x < vx0 && b.x < vx0) || (a.x > vx1 && b.x > vx1) || (a.y < vy0 && b.y < vy0) || (a.y > vy1 && b.y > vy1)) continue;
      if (k === hoverEdge || (hover >= 0 && (e.a === hover || e.b === hover))) { hot.push(e); continue; }
      const d = Math.max(dim[e.a], dim[e.b]);
      const bucket = Math.min(BUCKETS - 1, Math.round(d * (BUCKETS - 1)));
      const id = e.style * BUCKETS + bucket;
      let l = lists.get(id);
      if (!l) lists.set(id, l = []);
      l.push(e);
    }
    ctx.strokeStyle = colors.fg;
    ctx.lineWidth = baseW;
    const edgeAlpha = clamp(0.3 * Math.sqrt(220 / Math.max(220, edges.length)), 0.1, 0.3);
    for (const [id, list] of lists) {
      const style = Math.floor(id / BUCKETS), bucket = id % BUCKETS;
      ctx.globalAlpha = edgeAlpha * (1 - 0.85 * (bucket / (BUCKETS - 1))) * ((styles[style] || styles[0]).alpha ?? 1);
      ctx.setLineDash(_dash(style, scale));
      ctx.beginPath();
      for (const e of list) { const a = nodes[e.a], b = nodes[e.b]; ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); }
      ctx.stroke();
      if (prefs.arrows && opts.directed !== false && scale > 0.35 && _arrow(style)) drawArrows(list, 1);
    }
    if (hot.length) {
      ctx.strokeStyle = colors.red;
      ctx.lineWidth = baseW * 1.8;
      const lit = 1 - Math.min(...hot.map(e => Math.min(dim[e.a], dim[e.b])));
      ctx.globalAlpha = 0.85 * lit;
      for (const style of Object.keys(styles).map(Number)) {
        const list = hot.filter(e => e.style === style);
        if (!list.length) continue;
        ctx.setLineDash(_dash(style, scale));
        ctx.beginPath();
        for (const e of list) { const a = nodes[e.a], b = nodes[e.b]; ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); }
        ctx.stroke();
      }
      if (prefs.arrows && opts.directed !== false) { ctx.fillStyle = colors.red; drawArrows(hot.filter(e => _arrow(e.style)), 1.4, true); }
    }
    ctx.setLineDash([]);

    const minR = 2.2 / scale;
    const nodeLists = new Map();
    const order = [];
    for (let i = 0; i < N; i++) {
      const n = nodes[i];
      if (n.hidden || !inView(n)) continue;
      order.push(i);
      const special = i === hover || i === selected || i === focusIdx;
      const bucket = special ? 0 : Math.min(BUCKETS - 1, Math.round(dim[i] * (BUCKETS - 1)));
      const color = special ? '--red' : groupColor.get(n.group);
      const id = color + '|' + bucket;
      let l = nodeLists.get(id);
      if (!l) nodeLists.set(id, l = []);
      l.push(i);
    }
    for (const [id, list] of nodeLists) {
      const [token, bucket] = id.split('|');
      const unresolved = nodes[list[0]].kind === 'unresolved';
      ctx.fillStyle = token === '--red' ? colors.red : colors.token(token);
      ctx.globalAlpha = (1 - 0.82 * (Number(bucket) / (BUCKETS - 1))) * (unresolved ? 0.6 : 1);
      ctx.beginPath();
      for (const i of list) {
        const n = nodes[i];
        const pop = born[i] < 1 ? 1 - Math.pow(1 - born[i], 3) : 1;
        const r = Math.max(minR, n.r * (1 + 0.28 * grow[i])) * pop;
        ctx.moveTo(n.x + r, n.y);
        ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
      }
      ctx.fill();
    }
    ctx.globalAlpha = 1;
    for (const i of order) {
      const n = nodes[i];
      const ring = i === selected || i === focusIdx ? colors.red : n.pinned ? colors.fg : matches && matches.has(i) ? colors.red : null;
      if (!ring) continue;
      ctx.strokeStyle = ring;
      ctx.lineWidth = 1.6 / scale;
      ctx.globalAlpha = n.pinned && ring === colors.fg ? 0.7 : 1;
      ctx.beginPath();
      ctx.arc(n.x, n.y, n.r * (1 + 0.28 * grow[i]) + 3 / scale, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.restore();
    drawLabels(order, emph);
    ctx.globalAlpha = 1;
  }

  function drawArrows(list, size, filled = false) {
    if (!filled) { ctx.fillStyle = colors.fg; }
    ctx.beginPath();
    const s = (5 * size) / scale;
    for (const e of list) {
      const a = nodes[e.a], b = nodes[e.b];
      const dx = b.x - a.x, dy = b.y - a.y;
      const d = Math.hypot(dx, dy) || 1;
      const ux = dx / d, uy = dy / d;
      const px = b.x - ux * (b.r + 2 / scale), py = b.y - uy * (b.r + 2 / scale);
      ctx.moveTo(px, py);
      ctx.lineTo(px - ux * s - uy * s * 0.55, py - uy * s + ux * s * 0.55);
      ctx.lineTo(px - ux * s + uy * s * 0.55, py - uy * s - ux * s * 0.55);
      ctx.closePath();
    }
    ctx.fill();
  }

  function drawLabels(order, emph) {
    const fs = 11;
    const font = `${fs}px 'Fira Code', monospace`;
    if (font !== labelFont) { labelFont = font; textW.fill(0); }
    ctx.font = font;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    const small = N <= 24;
    const thr = prefs.labels;
    const boxes = [];
    const who = [];
    for (const i of order) {
      const n = nodes[i];
      const sr = n.r * scale;
      const special = i === hover || i === selected || i === focusIdx || (emph && emph.has(i));
      let want = special ? 1 : labelAlpha(sr * rankBoost[i], thr, small) * (1 - dim[i]);
      if (emph && !emph.has(i)) want *= 0.25;
      if (want < 0.02 && lab[i] < 0.02) { lab[i] = 0; continue; }
      const text = _label(n);
      if (!textW[i]) textW[i] = ctx.measureText(text).width;
      let sx = n.x * scale + tx, sy = n.y * scale + ty + sr * (1 + 0.28 * grow[i]) + 3;
      if (sx < -textW[i] || sx > width + textW[i] || sy > height || sy < -fs) continue;
      if (width > textW[i] + 8) sx = clamp(sx, textW[i] / 2 + 4, width - textW[i] / 2 - 4);
      const rr = sr * (1 + 0.28 * grow[i]);
      const above = n.y * scale + ty - rr - fs - 5;
      if (sy + fs > height - 3) sy = above;
      const nx = n.x * scale + tx, mid = n.y * scale + ty - fs / 2;
      const alts = [[nx + rr + 4 + textW[i] / 2, mid], [nx - rr - 4 - textW[i] / 2, mid]]
        .filter(([x]) => x - textW[i] / 2 >= 2 && x + textW[i] / 2 <= width - 2);
      boxes.push({ x: sx, y: sy, alt: sy === above || above < 0 ? null : above, alts, w: textW[i], h: fs + 1, force: special, prio: (special ? 1e6 : 0) + (i === hover ? 1e7 : 0) + n.r * 10 + want });
      who.push([i, want, sx, sy, text]);
    }
    const obstacles = [];
    for (const i of order) {
      const n = nodes[i];
      const r = Math.max(1.6, n.r * scale * (1 + 0.28 * grow[i])) + 1;
      const x = n.x * scale + tx, y = n.y * scale + ty;
      obstacles.push([x - r, y - r, x + r, y + r]);
    }
    if (!opts.compact) {
      const c = canvas.getBoundingClientRect();
      for (const el of host.querySelectorAll('.graph-view-ctl, .graph-view-legend > *, .graph-view-time:not([hidden]), .graph-view-panel:not([hidden])')) {
        const r = el.getBoundingClientRect();
        if (r.width) obstacles.push([r.left - c.left, r.top - c.top, r.right - c.left, r.bottom - c.top]);
      }
    }
    const keep = placeLabels(boxes, 2, 48, obstacles, 0);
    ctx.lineJoin = 'round';
    ctx.lineWidth = 3;
    ctx.strokeStyle = colors.bg;
    for (let k = 0; k < who.length; k++) {
      const [i, want0, , , text] = who[k];
      const sx = boxes[k].x, sy = boxes[k].y;
      const want = keep.has(k) ? want0 : 0;
      lab[i] = reduced ? want : lab[i] + (want - lab[i]) * 0.22;
      if (Math.abs(lab[i] - want) > 0.01) kick();
      if (lab[i] < 0.02) continue;
      ctx.globalAlpha = lab[i];
      ctx.strokeText(text, sx, sy);
      ctx.fillStyle = i === hover || i === selected ? colors.red : colors.fg;
      ctx.fillText(text, sx, sy);
    }
  }

  const LABEL_PX = 11;
  function labelWidth(i) {
    if (!textW[i]) {
      ctx.font = `${LABEL_PX}px 'Fira Code', monospace`;
      textW[i] = ctx.measureText(_label(nodes[i])).width;
    }
    return textW[i];
  }

  const _label = (n) => {
    const t = opts.label ? opts.label(n) : n.title;
    return t.length > 32 ? t.slice(0, 31) + '…' : t;
  };

  let gridAt = -1, grid = null, gridCell = 32;
  let frameNo = 0;
  function pick(cx, cy) {
    const wx = (cx - tx) / scale, wy = (cy - ty) / scale;
    if (gridAt !== frameNo || !grid) {
      grid = new Map();
      let maxR = 4;
      for (const n of nodes) if (n.r > maxR) maxR = n.r;
      gridCell = Math.max(24, maxR * 2.5);
      nodes.forEach((n, i) => {
        if (n.hidden) return;
        const k = Math.floor(n.x / gridCell) + ',' + Math.floor(n.y / gridCell);
        const c = grid.get(k);
        if (c) c.push(i); else grid.set(k, [i]);
      });
      gridAt = frameNo;
    }
    const slack = 6 / scale;
    const reach = Math.ceil(slack / gridCell) + 1;
    const gx = Math.floor(wx / gridCell), gy = Math.floor(wy / gridCell);
    let best = -1, bestD = Infinity;
    for (let ox = -reach; ox <= reach; ox++) for (let oy = -reach; oy <= reach; oy++) {
      const c = grid.get((gx + ox) + ',' + (gy + oy));
      if (!c) continue;
      for (const i of c) {
        const n = nodes[i];
        const d = (n.x - wx) ** 2 + (n.y - wy) ** 2;
        const hit = (Math.max(n.r, 1.6 / scale) + slack) ** 2;
        if (d <= hit && d < bestD) { best = i; bestD = d; }
      }
    }
    return best;
  }
  function pickEdge(cx, cy) {
    if (!opts.edgeTip) return -1;
    const wx = (cx - tx) / scale, wy = (cy - ty) / scale;
    const lim = (5 / scale) ** 2;
    let best = -1, bestD = lim;
    for (let k = 0; k < edges.length; k++) {
      const e = edges[k];
      const a = nodes[e.a], b = nodes[e.b];
      if (a.hidden || b.hidden) continue;
      const d = segDist2(wx, wy, a.x, a.y, b.x, b.y);
      if (d < bestD) { best = k; bestD = d; }
    }
    return best;
  }

  function showTip(html, cx, cy) {
    tip.innerHTML = html;
    tip.classList.remove('hidden');
    const w = tip.offsetWidth, h = tip.offsetHeight;
    let x = cx + 14, y = cy + 14;
    if (x + w > width - 4) x = Math.max(4, cx - w - 10);
    if (y + h > height - 4) y = Math.max(4, cy - h - 10);
    tip.style.left = x + 'px';
    tip.style.top = y + 'px';
  }
  function nodeTip(i) {
    const n = nodes[i];
    const t = opts.tip ? opts.tip(n) : { title: n.title, sub: n.path || '' };
    const links = adj[i].length;
    const sub = [t.sub, `${links} link${links === 1 ? '' : 's'}`].filter(Boolean).join(' · ');
    return `<span class="graph-view-tip-title">${_esc(t.title)}</span><span class="graph-view-tip-sub">${_esc(sub)}</span>`;
  }

  function setHover(i, edge, p) {
    if (i === hover && edge === hoverEdge) { if (p && (i >= 0 || edge >= 0)) positionTip(p); return; }
    hover = i; hoverEdge = edge;
    if (i >= 0) showTip(nodeTip(i), p.x, p.y);
    else if (edge >= 0) {
      const e = edges[edge];
      const text = opts.edgeTip(e.data, nodes[e.a], nodes[e.b]);
      if (text) showTip(`<span class="graph-view-tip-title">${_esc(text)}</span>`, p.x, p.y);
      else { hoverEdge = -1; tip.classList.add('hidden'); }
    } else tip.classList.add('hidden');
    canvas.style.cursor = i >= 0 ? 'pointer' : 'grab';
    kick();
  }
  function positionTip(p) {
    const w = tip.offsetWidth, h = tip.offsetHeight;
    let x = p.x + 14, y = p.y + 14;
    if (x + w > width - 4) x = Math.max(4, p.x - w - 10);
    if (y + h > height - 4) y = Math.max(4, p.y - h - 10);
    tip.style.left = x + 'px';
    tip.style.top = y + 'px';
  }

  const local = (e) => { const r = canvas.getBoundingClientRect(); return { x: e.clientX - r.left, y: e.clientY - r.top }; };
  const stopAuto = () => { interacted = true; autoFitUntil = 0; };
  function zoomAt(cx, cy, factor, smooth = true) {
    stopAuto();
    tween = null; inertia = null;
    const base = zoomGoal ? zoomGoal.s : scale;
    const s = clamp(base * factor, MIN_SCALE, MAX_SCALE);
    const wx = (cx - tx) / scale, wy = (cy - ty) / scale;
    if (!smooth || reduced) { scale = s; tx = cx - wx * s; ty = cy - wy * s; zoomGoal = null; kick(); return; }
    zoomGoal = { s, cx, cy, wx, wy };
    kick();
  }

  const pointers = new Map();
  let pinch = null;
  let drag = null;
  let clickTimer = 0;
  const moves = [];

  canvas.addEventListener('pointerdown', (e) => {
    if (e.button !== undefined && e.button > 0) return;
    canvas.setPointerCapture?.(e.pointerId);
    const p = local(e);
    pointers.set(e.pointerId, p);
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, s: scale, mx: (a.x + b.x) / 2, my: (a.y + b.y) / 2,
        wx: ((a.x + b.x) / 2 - tx) / scale, wy: ((a.y + b.y) / 2 - ty) / scale };
      if (drag && drag.node >= 0 && drag.moved) release(drag, false);
      drag = null;
      return;
    }
    stopAuto();
    tween = null; zoomGoal = null; inertia = null;
    const i = pick(p.x, p.y);
    drag = { node: i, start: p, moved: false, tx, ty, pointer: e.pointerType };
    moves.length = 0;
    moves.push([performance.now(), p.x, p.y]);
  });

  canvas.addEventListener('pointermove', (e) => {
    const p = local(e);
    if (pointers.has(e.pointerId)) pointers.set(e.pointerId, p);
    if (pinch && pointers.size >= 2) {
      const [a, b] = [...pointers.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y) || 1;
      const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
      scale = clamp(pinch.s * d / pinch.d, MIN_SCALE, MAX_SCALE);
      tx = mx - pinch.wx * scale; ty = my - pinch.wy * scale;
      kick();
      return;
    }
    if (!drag) {
      const i = pick(p.x, p.y);
      setHover(i, i >= 0 ? -1 : pickEdge(p.x, p.y), p);
      return;
    }
    if (!drag.moved && Math.hypot(p.x - drag.start.x, p.y - drag.start.y) > (drag.pointer === 'touch' ? 8 : 4)) {
      drag.moved = true;
      if (drag.node >= 0) {
        const n = nodes[drag.node];
        n.fx = n.x; n.fy = n.y;
        sim.target(0.12); sim.reheat(0.16);
        hover = drag.node; hoverEdge = -1;
        tip.classList.add('hidden');
      }
    }
    if (!drag.moved) return;
    if (drag.node >= 0) {
      const n = nodes[drag.node];
      n.fx = (p.x - tx) / scale; n.fy = (p.y - ty) / scale;
      n.x = n.fx; n.y = n.fy;
    } else {
      tx = drag.tx + (p.x - drag.start.x);
      ty = drag.ty + (p.y - drag.start.y);
      moves.push([performance.now(), p.x, p.y]);
      if (moves.length > 6) moves.shift();
      canvas.style.cursor = 'grabbing';
    }
    kick();
  });

  function release(d, pin) {
    const n = nodes[d.node];
    if (pin) { n.pinned = true; n.fx = n.x; n.fy = n.y; }
    else if (!n.pinned) { n.fx = null; n.fy = null; }
    else { n.fx = n.x; n.fy = n.y; }
    sim.target(0);
    persist(true);
  }

  const end = (e) => {
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = null;
    if (!drag) return;
    const d = drag;
    drag = null;
    canvas.style.cursor = hover >= 0 ? 'pointer' : 'grab';
    if (d.moved && d.node >= 0) { release(d, e.shiftKey || e.altKey); kick(); return; }
    if (d.moved && !reduced && e.type === 'pointerup' && moves.length >= 2) {
      const [t0, x0, y0] = moves[0];
      const [t1, x1, y1] = moves[moves.length - 1];
      const now = performance.now();
      if (now - t1 < 60 && t1 > t0) { inertia = { vx: (x1 - x0) / (t1 - t0), vy: (y1 - y0) / (t1 - t0) }; kick(); }
      return;
    }
    if (d.moved || e.type !== 'pointerup' || d.node < 0) return;
    const node = nodes[d.node];
    selected = d.node;
    kick();
    if (node.pinned) {
      clearTimeout(clickTimer);
      clickTimer = setTimeout(() => { clickTimer = 0; opts.onOpen?.(node); }, 260);
    } else opts.onOpen?.(node);
  };
  canvas.addEventListener('pointerup', end);
  canvas.addEventListener('pointercancel', end);
  canvas.addEventListener('pointerleave', () => { if (!drag) setHover(-1, -1, null); });
  canvas.addEventListener('dblclick', (e) => {
    const p = local(e);
    const i = pick(p.x, p.y);
    if (i < 0) { zoomAt(p.x, p.y, 2); return; }
    const n = nodes[i];
    if (!n.pinned) return;
    clearTimeout(clickTimer); clickTimer = 0;
    n.pinned = false; n.fx = null; n.fy = null;
    sim.reheat(0.12);
    persist(true);
    kick();
  });

  canvas.addEventListener('wheel', (e) => {
    e.preventDefault();
    const p = local(e);
    const mouseWheel = e.deltaMode === 1 || (e.deltaX === 0 && Math.abs(e.deltaY) >= 40 && Number.isInteger(e.deltaY));
    if (e.ctrlKey) { zoomAt(p.x, p.y, Math.exp(-e.deltaY * 0.012), false); return; }
    if (mouseWheel) { zoomAt(p.x, p.y, Math.exp(-(e.deltaMode === 1 ? e.deltaY * 33 : e.deltaY) * 0.0016)); return; }
    stopAuto();
    tween = null; zoomGoal = null; inertia = null;
    tx -= e.deltaX; ty -= e.deltaY;
    kick();
  }, { passive: false });

  canvas.addEventListener('keydown', (e) => {
    const step = 60;
    if (e.key === '+' || e.key === '=') zoomAt(width / 2, height / 2, 1.3);
    else if (e.key === '-' || e.key === '_') zoomAt(width / 2, height / 2, 1 / 1.3);
    else if (e.key === '0' || e.key === 'f') api.fit();
    else if (e.key === 'ArrowLeft') { tx += step; kick(); }
    else if (e.key === 'ArrowRight') { tx -= step; kick(); }
    else if (e.key === 'ArrowUp') { ty += step; kick(); }
    else if (e.key === 'ArrowDown') { ty -= step; kick(); }
    else return;
    e.preventDefault();
    stopAuto();
  });

  function persist(force = false) {
    const now = Date.now();
    if (!force && now - lastSave < 1500) return;
    lastSave = now;
    _saveLayout(key, nodes);
  }

  let legend = null, panel = null, strip = null;
  let tl = null;
  const savePrefs = () => { if (prefsKey) Storage.setJSON(PREFS_PREFIX + prefsKey, prefs); };
  if (!opts.compact) buildOverlay();

  const TL_MS = 12000;
  function timelapseTimes() {
    return nodes.map(n => n.time).filter(Number.isFinite).sort((a, b) => a - b);
  }
  function setTimelapse(t) {
    if (!tl) return;
    tl.t = clamp(t, 0, 1);
    const times = tl.times;
    tlCut = !times.length || tl.t >= 1 ? Infinity : times[Math.round(tl.t * (times.length - 1))];
    applyHidden();
    const range = strip?.querySelector('[data-gv-tl="range"]');
    if (range && document.activeElement !== range) range.value = String(Math.round(tl.t * 1000));
    const label = strip?.querySelector('.graph-view-time-at');
    if (label) {
      const shown = nodes.filter(n => !n.hidden).length;
      const at = Number.isFinite(tlCut) ? localDay(new Date(tlCut)) : 'now';
      label.textContent = `${at} · ${shown} shown`;
    }
    sim.reheat(0.05);
    kick();
  }
  function stepTimelapse(dt) {
    if (reduced) {
      tl.acc = (tl.acc || 0) + dt;
      if (tl.acc < 500) return;
      tl.acc = 0;
      setTimelapse(Math.round((tl.t + 0.1) * 10) / 10);
    } else setTimelapse(tl.t + (dt * tl.speed) / TL_MS);
    if (tl.t >= 1) { tl.playing = false; syncPlay(); }
  }
  function syncPlay() {
    const b = strip?.querySelector('[data-gv-tl="play"]');
    if (!b) return;
    b.innerHTML = tl && tl.playing ? ICON.pause : ICON.play;
    b.setAttribute('aria-label', tl && tl.playing ? 'Pause' : 'Play');
    b.title = tl && tl.playing ? 'Pause' : 'Play the graph growing in creation order';
  }
  function openTimelapse(on) {
    if (!strip) return;
    strip.hidden = !on;
    host.querySelector('[data-gv="time"]')?.classList.toggle('active', on);
    if (on) {
      tl = { t: 0, playing: false, speed: Number(strip.querySelector('[data-gv-tl="speed"]').value) || 1, times: timelapseTimes() };
      setTimelapse(0);
    } else {
      tl = null; tlCut = Infinity; applyHidden(); kick();
    }
    syncPlay();
  }

  function buildOverlay() {
    const bar = document.createElement('div');
    bar.className = 'graph-view-ctl';
    const hasTimes = nodes.some(n => Number.isFinite(n.time));
    bar.innerHTML = `
      <button type="button" class="memory-toolbar-btn graph-view-btn" data-gv="zoom-in" title="Zoom in (+)" aria-label="Zoom in">${ICON.plus}</button>
      <button type="button" class="memory-toolbar-btn graph-view-btn" data-gv="zoom-out" title="Zoom out (-)" aria-label="Zoom out">${ICON.minus}</button>
      <button type="button" class="memory-toolbar-btn graph-view-btn" data-gv="fit" title="Fit to view (0)" aria-label="Fit to view">${ICON.fit}</button>
      <button type="button" class="memory-toolbar-btn graph-view-btn" data-gv="relayout" title="Reset layout" aria-label="Reset layout">${ICON.layout}</button>
      ${hasTimes ? `<button type="button" class="memory-toolbar-btn graph-view-btn" data-gv="time" title="Timelapse" aria-label="Timelapse">${ICON.clock}</button>` : ''}
      <button type="button" class="memory-toolbar-btn graph-view-btn" data-gv="panel" title="Filters, groups, display, forces" aria-label="Graph settings" aria-expanded="false">${ICON.tune}</button>`;
    panel = document.createElement('div');
    panel.className = 'graph-view-panel';
    panel.hidden = !prefs.panel;
    const slider = (k, label, range) => {
      const [lo, hi, step] = range || FORCE_RANGES[k];
      return `<label class="graph-view-field"><span>${label}</span><input type="range" class="preset-range" data-gv-num="${k}" min="${lo}" max="${hi}" step="${step}" value="${prefs[k]}" aria-label="${label}"></label>`;
    };
    const sec = (id, title, body) => `<details class="graph-view-sec" data-gv-sec="${id}"${prefs.sections.includes(id) ? ' open' : ''}><summary>${title}</summary><div class="graph-view-sec-body">${body}</div></details>`;
    const colorOpts = (cur) => GROUP_COLORS.map(([t, name]) => `<option value="${t}"${t === cur ? ' selected' : ''}>${name}</option>`).join('');
    const groupRows = prefs.groups.map((g, i) => `<div class="graph-view-group" data-gv-gi="${i}">
        <span class="graph-view-swatch" style="background: var(${g.color})"></span>
        <input type="text" class="graph-view-group-q" data-gv-gq="${i}" value="${_esc(g.query)}" placeholder="path: tag: kind: or words" aria-label="Group ${i + 1} query">
        <select class="graph-view-group-c" data-gv-gc="${i}" aria-label="Group ${i + 1} colour">${colorOpts(g.color)}</select>
        <button type="button" class="memory-toolbar-btn graph-view-btn" data-gv-gup="${i}" title="Earlier (wins first)" aria-label="Move group up"${i ? '' : ' disabled'}>${ICON.up}</button>
        <button type="button" class="memory-toolbar-btn graph-view-btn" data-gv-gdel="${i}" title="Remove group" aria-label="Remove group">${ICON.x}</button>
      </div>`).join('');
    panel.innerHTML = `
      ${sec('filters', 'Filters', `
        <input type="search" class="graph-view-query" data-gv-query value="${_esc(prefs.query)}" placeholder="path:Projects tag:home -draft" aria-label="Filter nodes" autocomplete="off">
        <p class="graph-view-hint">Words match titles; <code>path:</code> <code>tag:</code> <code>kind:</code> fields; <code>-</code> excludes.</p>
        ${hasTags || prefs.tagNodes ? `<label class="graph-view-check"><input type="checkbox" data-gv-pref="tagNodes"${prefs.tagNodes ? ' checked' : ''}> Tags as nodes</label>` : ''}`)}
      ${sec('groups', 'Groups', `
        <div class="graph-view-groups">${groupRows || '<p class="graph-view-hint">Colours follow folders / kinds. Add a group to colour matching nodes; the first match wins.</p>'}</div>
        <button type="button" class="memory-toolbar-btn graph-view-add" data-gv="group-add">${ICON.plus}<span>Add group</span></button>`)}
      ${sec('display', 'Display', `
        ${slider('nodeSize', 'Node size', [0.4, 3, 0.1])}
        ${slider('linkWidth', 'Link thickness', [0.2, 4, 0.1])}
        ${slider('labels', 'Text fade', [1, 14, 0.5])}
        ${opts.directed === false ? '' : `<label class="graph-view-check"><input type="checkbox" data-gv-pref="arrows"${prefs.arrows ? ' checked' : ''}> Arrows</label>`}`)}
      ${sec('forces', 'Forces', `
        ${slider('link', 'Link distance')}
        ${slider('repel', 'Repel')}
        ${slider('center', 'Centre pull')}
        <p class="graph-view-hint">Drag a node to move it; Shift-drag pins it, double-click unpins.</p>`)}
      ${opts.viewsKey ? sec('views', 'Saved views', `
        <div class="graph-view-views"><select class="graph-view-view-pick" data-gv-view aria-label="Saved view"><option value="">Saved views…</option></select>
        <button type="button" class="memory-toolbar-btn" data-gv="view-load">Load</button>
        <button type="button" class="memory-toolbar-btn graph-view-btn" data-gv="view-del" title="Delete this view" aria-label="Delete view">${ICON.x}</button></div>
        <div class="graph-view-views"><input type="text" data-gv-view-name placeholder="Name this view" aria-label="View name" maxlength="60">
        <button type="button" class="memory-toolbar-btn" data-gv="view-save">Save</button></div>`) : ''}
      <button type="button" class="memory-toolbar-btn graph-view-restore" data-gv="restore">Restore defaults</button>`;
    bar.querySelector('[data-gv="panel"]').setAttribute('aria-expanded', prefs.panel ? 'true' : 'false');
    strip = document.createElement('div');
    strip.className = 'graph-view-time';
    strip.hidden = true;
    strip.innerHTML = `
      <button type="button" class="memory-toolbar-btn graph-view-btn" data-gv-tl="play" aria-label="Play">${ICON.play}</button>
      <input type="range" class="preset-range" data-gv-tl="range" min="0" max="1000" step="1" value="0" aria-label="Timelapse position">
      <select data-gv-tl="speed" aria-label="Speed"><option value="0.5">0.5x</option><option value="1" selected>1x</option><option value="2">2x</option><option value="4">4x</option></select>
      <span class="graph-view-time-at"></span>
      <button type="button" class="memory-toolbar-btn graph-view-btn" data-gv-tl="close" title="Close timelapse" aria-label="Close timelapse">${ICON.x}</button>`;
    host.append(bar, panel, strip);
    bar.addEventListener('click', (e) => {
      const b = e.target.closest('[data-gv]');
      if (!b) return;
      const act = b.dataset.gv;
      if (act === 'fit') api.fit();
      else if (act === 'zoom-in') zoomAt(width / 2, height / 2, 1.4);
      else if (act === 'zoom-out') zoomAt(width / 2, height / 2, 1 / 1.4);
      else if (act === 'relayout') api.resetLayout();
      else if (act === 'time') openTimelapse(strip.hidden);
      else if (act === 'panel') {
        panel.hidden = !panel.hidden;
        prefs.panel = !panel.hidden;
        b.setAttribute('aria-expanded', panel.hidden ? 'false' : 'true');
        b.classList.toggle('active', !panel.hidden);
        savePrefs();
        if (!panel.hidden && opts.viewsKey) fillViews();
      }
    });
    bar.querySelector('[data-gv="panel"]').classList.toggle('active', !!prefs.panel);
    if (prefs.panel && opts.viewsKey) fillViews();
    strip.addEventListener('click', (e) => {
      const b = e.target.closest('[data-gv-tl]');
      if (!b || !tl) return;
      if (b.dataset.gvTl === 'play') {
        if (!tl.playing && tl.t >= 1) setTimelapse(0);
        tl.playing = !tl.playing;
        syncPlay();
        kick();
      } else if (b.dataset.gvTl === 'close') openTimelapse(false);
    });
    strip.addEventListener('input', (e) => {
      if (!tl) return;
      const t = e.target;
      if (t.dataset.gvTl === 'range') { tl.playing = false; syncPlay(); setTimelapse(Number(t.value) / 1000); }
      else if (t.dataset.gvTl === 'speed') tl.speed = Number(t.value) || 1;
    });
    strip.addEventListener('change', (e) => { if (tl && e.target.dataset.gvTl === 'speed') tl.speed = Number(e.target.value) || 1; });
    let rebuildTimer = 0;
    const rebuildSoon = (ms = 450) => { clearTimeout(rebuildTimer); rebuildTimer = setTimeout(() => api.rebuild(), ms); };
    panel.addEventListener('toggle', (e) => {
      const d = e.target.closest?.('[data-gv-sec]');
      if (!d) return;
      const id = d.dataset.gvSec;
      prefs.sections = d.open ? [...new Set([...prefs.sections, id])] : prefs.sections.filter(x => x !== id);
      savePrefs();
      if (d.open && id === 'views') fillViews();
    }, true);
    panel.addEventListener('input', (e) => {
      const t = e.target;
      if (t.dataset.gvNum) {
        const k = t.dataset.gvNum;
        prefs[k] = Number(t.value);
        if (k in DEFAULT_FORCES) { sim.setForces({ [k]: prefs[k] }); sim.reheat(0.25); }
        if (k === 'nodeSize') { for (const n of nodes) n.r = n.r0 * prefs.nodeSize; sim.reheat(0.08); }
        savePrefs();
        kick();
      } else if (t.dataset.gvQuery !== undefined) {
        prefs.query = t.value;
        queryTerms = parseQuery(prefs.query);
        applyHidden();
        savePrefs();
        sim.reheat(0.08);
        refit = true;
        kick();
      } else if (t.dataset.gvGq !== undefined) {
        prefs.groups[Number(t.dataset.gvGq)].query = t.value;
        savePrefs();
        rebuildSoon();
      }
    });
    panel.addEventListener('change', (e) => {
      const t = e.target;
      if (t.dataset.gvPref) {
        prefs[t.dataset.gvPref] = !!t.checked;
        savePrefs();
        if (t.dataset.gvPref === 'tagNodes') api.rebuild(); else kick();
      } else if (t.dataset.gvGc !== undefined) {
        prefs.groups[Number(t.dataset.gvGc)].color = t.value;
        savePrefs();
        api.rebuild();
      }
    });
    panel.addEventListener('click', async (e) => {
      const b = e.target.closest('button');
      if (!b) return;
      if (b.dataset.gv === 'group-add') {
        const used = new Set(prefs.groups.map(g => g.color));
        const color = (GROUP_COLORS.find(([t]) => !used.has(t)) || GROUP_COLORS[0])[0];
        prefs.groups.push({ query: '', color });
        savePrefs();
        api.rebuild({ focus: '[data-gv-gq="' + (prefs.groups.length - 1) + '"]' });
      } else if (b.dataset.gvGdel !== undefined) {
        prefs.groups.splice(Number(b.dataset.gvGdel), 1);
        savePrefs();
        api.rebuild();
      } else if (b.dataset.gvGup !== undefined) {
        const i = Number(b.dataset.gvGup);
        [prefs.groups[i - 1], prefs.groups[i]] = [prefs.groups[i], prefs.groups[i - 1]];
        savePrefs();
        api.rebuild();
      } else if (b.dataset.gv === 'restore') {
        Object.assign(prefs, viewOf(VIEW_DEFAULTS), { groups: [], hidden: [] });
        savePrefs();
        api.rebuild();
      } else if (b.dataset.gv === 'view-save') {
        const input = panel.querySelector('[data-gv-view-name]');
        const name = input.value.trim();
        if (!name) { input.focus(); return; }
        try {
          const store = { ...(await loadViews()) };
          const list = (store[opts.viewsKey] || []).filter(v => v.name.toLowerCase() !== name.toLowerCase());
          list.push({ name, view: viewOf(prefs) });
          store[opts.viewsKey] = list;
          await saveViews(store);
          input.value = '';
          fillViews(name);
          window.uiModule?.showToast?.(`Saved view "${name}"`);
        } catch (err) { window.uiModule?.showToast?.(err.message); }
      } else if (b.dataset.gv === 'view-load') {
        const name = panel.querySelector('[data-gv-view]').value;
        const v = ((await loadViews())[opts.viewsKey] || []).find(x => x.name === name);
        if (!v) return;
        Object.assign(prefs, normalisePrefs({ ...prefs, ...v.view }));
        savePrefs();
        api.rebuild();
      } else if (b.dataset.gv === 'view-del') {
        const name = panel.querySelector('[data-gv-view]').value;
        if (!name) return;
        try {
          const store = { ...(await loadViews()) };
          store[opts.viewsKey] = (store[opts.viewsKey] || []).filter(v => v.name !== name);
          await saveViews(store);
          fillViews();
        } catch (err) { window.uiModule?.showToast?.(err.message); }
      }
    });
    if (groups.length > 1 || (groups.length === 1 && groups[0])) {
      legend = document.createElement('div');
      legend.className = 'graph-view-legend';
      legend.setAttribute('role', 'group');
      legend.setAttribute('aria-label', 'Groups');
      renderLegend();
      host.append(legend);
      legend.addEventListener('click', (e) => {
        const b = e.target.closest('[data-gv-group]');
        if (!b) return;
        api.toggleGroup(b.dataset.gvGroup);
      });
    }
  }

  async function fillViews(pick = '') {
    const sel = panel?.querySelector('[data-gv-view]');
    if (!sel) return;
    const list = ((await loadViews())[opts.viewsKey] || []);
    const cur = pick || sel.value;
    sel.innerHTML = `<option value="">Saved views…</option>` + list.map(v => `<option value="${_esc(v.name)}"${v.name === cur ? ' selected' : ''}>${_esc(v.name)}</option>`).join('');
  }

  function renderLegend() {
    if (!legend) return;
    legend.innerHTML = groups.map((g) => {
      const off = hiddenGroups.has(g);
      const label = groupName(g);
      return `<button type="button" class="doclib-chip graph-view-chip${off ? ' off' : ''}" data-gv-group="${_esc(g)}" aria-pressed="${off ? 'false' : 'true'}" title="${off ? 'Show' : 'Hide'} ${_esc(label)}">
        <span class="graph-view-swatch" style="background: var(${groupColor.get(g)})"></span><span class="graph-view-chip-label">${_esc(label)}</span><span class="graph-view-chip-n">${groupCounts.get(g)}</span></button>`;
    }).join('');
  }

  const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => resize()) : null;
  ro?.observe(host);
  const themeObs = new MutationObserver(() => { colors = _colors(host); kick(); });
  themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ['style', 'class', 'data-theme'] });
  if (document.body) themeObs.observe(document.body, { attributes: true, attributeFilter: ['class', 'data-theme'] });
  const onHide = () => persist(true);
  window.addEventListener('pagehide', onHide);

  resize();

  const api = {
    nodes, edges,
    get scale() { return scale; },
    /** Canvas position of node `id` (tests / a11y). */
    screenOf(id) { const i = index.get(id); if (i === undefined) return null; return { x: nodes[i].x * scale + tx, y: nodes[i].y * scale + ty }; },
    /** Canvas midpoint of edge k. */
    edgeScreen(k) { const e = edges[k]; if (!e) return null; const a = nodes[e.a], b = nodes[e.b]; return { x: ((a.x + b.x) / 2) * scale + tx, y: ((a.y + b.y) / 2) * scale + ty }; },
    get hovered() { return hover >= 0 ? nodes[hover].id : null; },
    /** Ids drawn lit (hover / search emphasis); null = none. */
    lit() { const s = emphasis(); return s ? [...s].map(i => nodes[i].id) : null; },
    get settled() { return !sim.active; },
    fit(animate = true) { stopAuto(); setView(fitFor(visibleNodes()), animate); },
    focusNode(id, minScale = 1.4) {
      const i = index.get(id);
      if (i === undefined) return;
      stopAuto();
      const s = Math.max(scale, minScale);
      setView({ scale: s, tx: width / 2 - nodes[i].x * s, ty: height / 2 - nodes[i].y * s });
    },
    select(id) { selected = id && index.has(id) ? index.get(id) : -1; kick(); },
    /** Highlight titles containing q and zoom to them; returns match count. */
    search(q) {
      const s = String(q || '').trim().toLowerCase();
      if (!s) { matches = null; kick(); return 0; }
      matches = new Set();
      nodes.forEach((n, i) => { if (!n.hidden && n.title.toLowerCase().includes(s)) matches.add(i); });
      if (matches.size) {
        stopAuto();
        setView(fitFor([...matches].map(i => nodes[i]), 60, 2));
      }
      kick();
      return matches.size;
    },
    toggleGroup(g) {
      if (hiddenGroups.has(g)) hiddenGroups.delete(g); else hiddenGroups.add(g);
      applyHidden();
      prefs.hidden = [...hiddenGroups];
      savePrefs();
      renderLegend();
      sim.reheat(0.08);
      refit = true;
      kick();
    },
    resetLayout() {
      clearLayout(key);
      nodes.forEach(n => { n.pinned = false; n.fx = null; n.fy = null; });
      seedPositions(nodes, edges, null);
      sim.reheat(1);
      sim.settle(N > 1500 ? 30 : 60, 80);
      interacted = false;
      autoFitUntil = performance.now() + AUTOFIT_MS;
      kick();
    },
    setForces(f) { Object.assign(prefs, normaliseForces({ ...prefs, ...f })); sim.setForces(prefs); sim.reheat(0.25); kick(); },
    get forces() { return sim.forces; },
    /** Redraw from the same data with the current prefs (groups, tag nodes, a loaded view). */
    rebuild(o = {}) {
      const panelScroll = panel ? panel.scrollTop : 0;
      api.destroy();
      const handle = opts._handle || api;
      createGraphView(host, source, { ...opts, glideOnce: true, _handle: handle });
      host._graph = handle;
      const p = host.querySelector('.graph-view-panel');
      if (p) p.scrollTop = panelScroll;
      if (o.focus) host.querySelector(o.focus)?.focus();
      return api;
    },
    get prefs() { return viewOf(prefs); },
    get focus() { return focusIdx >= 0 ? nodes[focusIdx].id : null; },
    /** Timelapse: open at position t (0..1); false closes. */
    timelapse(t) {
      if (t === false) { openTimelapse(false); return null; }
      if (!tl) openTimelapse(true);
      if (typeof t === 'number') setTimelapse(t);
      return tl ? { t: tl.t, shown: nodes.filter(n => !n.hidden).length, playing: tl.playing } : null;
    },
    destroy() {
      if (destroyed) return;
      destroyed = true;
      _lastView.set(key, { scale, tx, ty, w: width, h: height });
      persist(true);
      cancelAnimationFrame(raf); raf = 0;
      clearTimeout(clickTimer);
      ro?.disconnect();
      themeObs.disconnect();
      window.removeEventListener('pagehide', onHide);
      host.classList.remove('graph-view');
      host.innerHTML = '';
    },
  };
  if (opts._handle) { Object.defineProperties(opts._handle, Object.getOwnPropertyDescriptors(api)); return opts._handle; }
  return api;
}

export default { createGraphView, loadLayout, clearLayout, loadPrefs };
