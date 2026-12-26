import { clamp } from './placement.js';

export const DEFAULT_FORCES = Object.freeze({ link: 40, repel: 260, center: 0.04 });
export const FORCE_RANGES = Object.freeze({
  link: [10, 200, 2], repel: [10, 800, 10], center: [0, 0.3, 0.01],
});
const ALPHA_MIN = 0.002;
const ALPHA_DECAY = 1 - Math.pow(ALPHA_MIN, 1 / 300);
const VELOCITY_DECAY = 0.42;
const THETA2 = 0.81;
const THETA2_BIG = 1.69;
const BIG_GRAPH = 1500;
let _theta2 = THETA2;
let _distMax2 = 900 * 900;

export { clamp };

export function smoothstep(lo, hi, x) {
  if (hi <= lo) return x >= hi ? 1 : 0;
  const t = clamp((x - lo) / (hi - lo), 0, 1);
  return t * t * (3 - 2 * t);
}

/** Sunflower seed position i (even spread, no overlap). */
export function phyllotaxis(i, spacing = 12) {
  const r = spacing * Math.sqrt(0.5 + i);
  const a = i * Math.PI * (3 - Math.sqrt(5));
  return { x: r * Math.cos(a), y: r * Math.sin(a) };
}

/**
 * Size scaling: bigger graphs spread wider so 200-300 pages don't collapse into a ball.
 * Returns {repel, link} multipliers for `n` visible nodes and `edges` links.
 */
export function sizeScale(n, edges = 0) {
  const s = Math.sqrt(Math.max(1, n) / 60);
  const density = edges / Math.max(1, n);
  return {
    repel: clamp(s, 1, 3.2) * clamp(1 + (density - 1.5) * 0.18, 1, 1.8),
    link: clamp(1 + Math.log2(Math.max(1, n) / 60) * 0.18, 1, 1.6),
  };
}

/** World radius from degree: sqrt growth, capped. */
export function nodeRadius(degree) {
  return Math.min(18, 4 + Math.sqrt(Math.max(0, degree || 0)) * 2);
}

export function normaliseForces(f = {}) {
  const out = {};
  for (const k of Object.keys(DEFAULT_FORCES)) {
    const v = Number(f[k]);
    const [lo, hi] = FORCE_RANGES[k];
    out[k] = Number.isFinite(v) ? clamp(v, lo, hi) : DEFAULT_FORCES[k];
  }
  return out;
}

/** Adjacency lists for `n` nodes from [{a, b}] index pairs. */
export function adjacency(n, links) {
  const adj = Array.from({ length: n }, () => []);
  for (const l of links) { adj[l.a].push(l.b); adj[l.b].push(l.a); }
  return adj;
}

/**
 * Warm start: saved {id: [x, y, pinned]} where known; else near placed
 * neighbours, else sunflower around the placed centroid. Returns placed share.
 */
export function seedPositions(nodes, links, saved) {
  const adj = adjacency(nodes.length, links);
  let placed = 0, cx = 0, cy = 0;
  for (const n of nodes) {
    const p = saved && saved.get ? saved.get(n.id) : null;
    n.vx = 0; n.vy = 0;
    if (p && Number.isFinite(p[0]) && Number.isFinite(p[1])) {
      n.x = p[0]; n.y = p[1]; n._seeded = true; placed++;
      cx += n.x; cy += n.y;
      if (p[2]) { n.pinned = true; n.fx = n.x; n.fy = n.y; }
    } else n._seeded = false;
  }
  if (placed) { cx /= placed; cy /= placed; }
  let k = 0;
  for (let i = 0; i < nodes.length; i++) {
    const n = nodes[i];
    if (n._seeded) continue;
    let sx = 0, sy = 0, c = 0;
    for (const j of adj[i]) if (nodes[j]._seeded) { sx += nodes[j].x; sy += nodes[j].y; c++; }
    if (c) {
      const a = ((i * 2654435761) % 6283) / 1000;
      n.x = sx / c + Math.cos(a) * 18; n.y = sy / c + Math.sin(a) * 18;
    } else {
      const p = phyllotaxis(k++, placed ? 16 : 12);
      n.x = cx + p.x; n.y = cy + p.y;
    }
  }
  for (const n of nodes) delete n._seeded;
  return nodes.length ? placed / nodes.length : 0;
}


function _quad(x0, y0, size) { return { x0, y0, size, m: 0, cx: 0, cy: 0, body: -1, more: null, kids: null }; }

function _insert(q, nodes, i, depth) {
  const n = nodes[i];
  if (!q.kids && q.body < 0 && !q.more) { q.body = i; return; }
  if (!q.kids) {
    if (depth > 24) { (q.more || (q.more = [])).push(i); return; }
    const h = q.size / 2;
    q.kids = [_quad(q.x0, q.y0, h), _quad(q.x0 + h, q.y0, h), _quad(q.x0, q.y0 + h, h), _quad(q.x0 + h, q.y0 + h, h)];
    const old = q.body;
    q.body = -1;
    if (old >= 0) _insert(_child(q, nodes[old]), nodes, old, depth + 1);
  }
  _insert(_child(q, n), nodes, i, depth + 1);
}

function _child(q, n) {
  const h = q.size / 2;
  return q.kids[(n.x >= q.x0 + h ? 1 : 0) + (n.y >= q.y0 + h ? 2 : 0)];
}

function _mass(q, nodes) {
  let m = 0, x = 0, y = 0;
  if (q.kids) {
    for (const k of q.kids) { _mass(k, nodes); if (k.m) { m += k.m; x += k.cx * k.m; y += k.cy * k.m; } }
  }
  if (q.body >= 0) { const n = nodes[q.body]; m += n.w; x += n.x * n.w; y += n.y * n.w; }
  if (q.more) for (const i of q.more) { const n = nodes[i]; m += n.w; x += n.x * n.w; y += n.y * n.w; }
  q.m = m;
  if (m) { q.cx = x / m; q.cy = y / m; }
}

/** Quadtree over `idx` (indices into nodes; node.w = charge weight). */
export function buildQuadtree(nodes, idx) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const i of idx) { const n = nodes[i]; if (n.x < x0) x0 = n.x; if (n.y < y0) y0 = n.y; if (n.x > x1) x1 = n.x; if (n.y > y1) y1 = n.y; }
  if (!idx.length) return null;
  const size = Math.max(x1 - x0, y1 - y0, 1) * 1.0001 + 1;
  const root = _quad(x0, y0, size);
  for (const i of idx) _insert(root, nodes, i, 0);
  _mass(root, nodes);
  return root;
}

function _repel(q, nodes, i, k) {
  const n = nodes[i];
  if (!q || !q.m) return;
  const dx = q.cx - n.x, dy = q.cy - n.y;
  let l2 = dx * dx + dy * dy;
  if (q.kids && (q.size * q.size) / _theta2 < l2) {
    if (l2 < _distMax2) {
      if (l2 < 1) l2 = Math.sqrt(l2) || 1;
      const f = (k * q.m) / l2;
      n.vx -= dx * f; n.vy -= dy * f;
    }
    return;
  }
  if (q.kids) { const c = q.kids; _repel(c[0], nodes, i, k); _repel(c[1], nodes, i, k); _repel(c[2], nodes, i, k); _repel(c[3], nodes, i, k); return; }
  if (q.body >= 0 && q.body !== i) _pair(nodes, i, q.body, k);
  if (q.more) for (const j of q.more) if (j !== i) _pair(nodes, i, j, k);
}

function _pair(nodes, i, j, k) {
  const n = nodes[i], m = nodes[j];
  let ex = m.x - n.x, ey = m.y - n.y;
  let d2 = ex * ex + ey * ey;
  if (d2 >= _distMax2) return;
  if (d2 < 1e-6) { ex = ((i * 31 + j) % 7 - 3) * 0.01 || 0.01; ey = ((j * 17 + i) % 5 - 2) * 0.01 || 0.01; d2 = ex * ex + ey * ey; }
  if (d2 < 1) d2 = Math.sqrt(d2);
  const f = (k * m.w) / d2;
  n.vx -= ex * f; n.vy -= ey * f;
}


/**
 * nodes: {x, y, vx, vy, r, fx?, fy?, hidden?, degree?}; links: {a, b} indices.
 * tick() advances one step; alpha cools to rest; reheat(a) / target(a) for drags.
 */
export function createSimulation(nodes, links, opts = {}) {
  let forces = normaliseForces(opts.forces);
  let alpha = opts.alpha ?? 1;
  let aspect = 1;
  const labelPad = opts.labelPad ?? 6;
  let alphaTarget = 0;
  const count = new Float64Array(nodes.length);
  for (const l of links) { count[l.a]++; count[l.b]++; }
  for (let i = 0; i < nodes.length; i++) nodes[i].w = 1 + Math.sqrt(count[i]) * 0.35;

  function linkForce() {
    const dist = forces.link * scaleNow.link;
    for (const l of links) {
      const s = nodes[l.a], t = nodes[l.b];
      if (s.hidden || t.hidden) continue;
      let x = t.x + t.vx - s.x - s.vx, y = t.y + t.vy - s.y - s.vy;
      let d = Math.sqrt(x * x + y * y) || 1e-3;
      const want = dist + (s.r || 0) + (t.r || 0);
      const strength = 1 / Math.max(1, Math.min(count[l.a], count[l.b]));
      d = ((d - want) / d) * alpha * strength;
      x *= d; y *= d;
      const bias = count[l.a] / ((count[l.a] + count[l.b]) || 1);
      t.vx -= x * bias; t.vy -= y * bias;
      s.vx += x * (1 - bias); s.vy += y * (1 - bias);
    }
  }

  function chargeForce(idx) {
    const tree = buildQuadtree(nodes, idx);
    const k = forces.repel * scaleNow.repel * alpha;
    _theta2 = idx.length > BIG_GRAPH ? THETA2_BIG : THETA2;
    for (const i of idx) _repel(tree, nodes, i, k);
  }

  function collide(idx) {
    let maxR = 1;
    for (const i of idx) if (nodes[i].r > maxR) maxR = nodes[i].r;
    const cell = maxR * 2 + 4;
    const grid = new Map();
    for (const i of idx) {
      const n = nodes[i];
      const key = Math.floor(n.x / cell) * 73856093 ^ Math.floor(n.y / cell) * 19349663;
      let c = grid.get(key);
      if (!c) grid.set(key, c = []);
      c.push(i);
    }
    for (const i of idx) {
      const n = nodes[i];
      const gx = Math.floor(n.x / cell), gy = Math.floor(n.y / cell);
      for (let ox = -1; ox <= 1; ox++) for (let oy = -1; oy <= 1; oy++) {
        const c = grid.get((gx + ox) * 73856093 ^ (gy + oy) * 19349663);
        if (!c) continue;
        for (const j of c) {
          if (j <= i) continue;
          const m = nodes[j];
          const rr = (n.r || 0) + (m.r || 0) + labelPad;
          let dx = n.x + n.vx - m.x - m.vx, dy = n.y + n.vy - m.y - m.vy;
          const d2 = dx * dx + dy * dy;
          if (d2 >= rr * rr) continue;
          const d = Math.sqrt(d2) || 1e-3;
          const f = ((rr - d) / d) * 0.5;
          dx *= f; dy *= f;
          n.vx += dx; n.vy += dy; m.vx -= dx; m.vy -= dy;
        }
      }
    }
  }

  let scaleNow = { repel: 1, link: 1 };
  let scaledFor = -1;
  function tick() {
    alpha += (alphaTarget - alpha) * ALPHA_DECAY;
    const idx = [];
    for (let i = 0; i < nodes.length; i++) if (!nodes[i].hidden) idx.push(i);
    if (opts.scaleBySize !== false && idx.length !== scaledFor) {
      scaledFor = idx.length;
      scaleNow = sizeScale(idx.length, links.length * idx.length / Math.max(1, nodes.length));
      _distMax2 = Math.pow(900 * scaleNow.repel, 2);
    } else if (opts.scaleBySize === false) scaleNow = { repel: 1, link: 1 };
    linkForce();
    chargeForce(idx);
    const c = forces.center * alpha;
    const ar = Math.pow(aspect, 0.75);
    const cx = c / ar, cy = c * ar;
    for (const i of idx) { const n = nodes[i]; n.vx -= n.x * cx; n.vy -= n.y * cy; }
    collide(idx);
    for (const i of idx) {
      const n = nodes[i];
      if (n.fx != null) { n.x = n.fx; n.y = n.fy; n.vx = 0; n.vy = 0; continue; }
      n.vx *= 1 - VELOCITY_DECAY; n.vy *= 1 - VELOCITY_DECAY;
      if (n.vx > 80) n.vx = 80; else if (n.vx < -80) n.vx = -80;
      if (n.vy > 80) n.vy = 80; else if (n.vy < -80) n.vy = -80;
      n.x += n.vx; n.y += n.vy;
    }
    return alpha;
  }

  return {
    tick,
    get alpha() { return alpha; },
    get active() { return alpha > ALPHA_MIN || alphaTarget > 0; },
    reheat(a = 0.3) { alpha = Math.max(alpha, a); },
    target(a = 0) { alphaTarget = a; },
    get forces() { return { ...forces }; },
    setForces(f) { forces = normaliseForces({ ...forces, ...f }); },
    setAspect(a) { aspect = clamp(Number(a) || 1, 0.25, 4); },
    settle(maxTicks = 300, budgetMs = Infinity) {
      const t0 = Date.now();
      let k = 0;
      while (alpha > ALPHA_MIN && k < maxTicks && Date.now() - t0 < budgetMs) { tick(); k++; }
      return k;
    },
  };
}


/**
 * {scale, tx, ty} fitting points ({x, y, r, lw?, lh?}) into w x h with padding.
 * `lw` = half label width, `lh` = label height below the node, both screen px (labels don't scale).
 */
export function fitTransform(points, w, h, pad = 40, maxScale = 2.2, minScale = 0.05) {
  if (!points.length) return { scale: 1, tx: w / 2, ty: h / 2 };
  const pw = Math.max(20, w - pad * 2), ph = Math.max(20, h - pad * 2);
  const boxAt = (scale) => {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const p of points) {
      const r = (p.r || 0) * scale, half = Math.max(r, p.lw || 0);
      const sx = p.x * scale, sy = p.y * scale;
      if (sx - half < x0) x0 = sx - half;
      if (sx + half > x1) x1 = sx + half;
      if (sy - r < y0) y0 = sy - r;
      if (sy + r + (p.lh || 0) > y1) y1 = sy + r + (p.lh || 0);
    }
    return [x0, y0, x1, y1];
  };
  const fits = (b) => b[2] - b[0] <= pw && b[3] - b[1] <= ph;
  let lo = minScale, hi = maxScale;
  if (fits(boxAt(hi))) lo = hi;
  else for (let k = 0; k < 24; k++) { const mid = (lo + hi) / 2; if (fits(boxAt(mid))) lo = mid; else hi = mid; }
  const box = boxAt(lo);
  return { scale: lo, tx: w / 2 - (box[0] + box[2]) / 2, ty: h / 2 - (box[1] + box[3]) / 2 };
}

function _gridAdd(grid, rect, cell) {
  const cx0 = Math.floor(rect[0] / cell), cx1 = Math.floor(rect[2] / cell), cy0 = Math.floor(rect[1] / cell), cy1 = Math.floor(rect[3] / cell);
  for (let cx = cx0; cx <= cx1; cx++) for (let cy = cy0; cy <= cy1; cy++) {
    const key = cx + ',' + cy;
    const list = grid.get(key);
    if (list) list.push(rect); else grid.set(key, [rect]);
  }
}

function _gridHits(grid, r, cell, allow = 0) {
  const cx0 = Math.floor(r[0] / cell), cx1 = Math.floor(r[2] / cell), cy0 = Math.floor(r[1] / cell), cy1 = Math.floor(r[3] / cell);
  const seen = allow ? new Set() : null;
  for (let cx = cx0; cx <= cx1; cx++) for (let cy = cy0; cy <= cy1; cy++) {
    const list = grid.get(cx + ',' + cy);
    if (list) for (const o of list) {
      if (!(r[0] < o[2] && r[2] > o[0] && r[1] < o[3] && r[3] > o[1])) continue;
      if (!allow) return true;
      seen.add(o);
      if (seen.size > allow) return true;
    }
  }
  return false;
}

/** Non-overlapping labels: boxes [{x, y, w, h, prio, force?, alt?, alts?}] (screen px, x = centre). Greedy by
 * prio; `allow` obstacles may sit under one label (a lone dot, never a cluster). Returns Set of accepted
 * indices. */
export function placeLabels(boxes, gap = 2, cell = 48, obstacles = [], allow = 0) {
  const order = boxes.map((_, i) => i).sort((a, b) => boxes[b].prio - boxes[a].prio);
  const labels = new Map();
  const blocks = new Map();
  for (const o of obstacles) _gridAdd(blocks, o, cell);
  const keep = new Set();
  for (const i of order) {
    const b = boxes[i];
    const spots = [[b.x, b.y]];
    if (b.alt != null) spots.push([b.x, b.alt]);
    if (b.alts) spots.push(...b.alts);
    for (const [x, y] of spots) {
      const rect = [x - b.w / 2 - gap, y - gap, x + b.w / 2 + gap, y + b.h + gap];
      if (_gridHits(labels, rect, cell) || (!b.force && obstacles.length && _gridHits(blocks, rect, cell, allow))) continue;
      b.x = x;
      b.y = y;
      keep.add(i);
      _gridAdd(labels, rect, cell);
      break;
    }
  }
  return keep;
}

/** Label opacity from screen radius (zoom x size) and the user's fade threshold. */
export function labelAlpha(screenR, threshold = 6, small = false) {
  if (small) return 1;
  return smoothstep(threshold * 0.55, threshold, screenR);
}

/** Squared distance point to segment. */
export function segDist2(px, py, ax, ay, bx, by) {
  const dx = bx - ax, dy = by - ay;
  const l2 = dx * dx + dy * dy;
  let t = l2 ? ((px - ax) * dx + (py - ay) * dy) / l2 : 0;
  t = clamp(t, 0, 1);
  const x = ax + t * dx - px, y = ay + t * dy - py;
  return x * x + y * y;
}

/** Nodes within `depth` links of `focusId` ({nodes, edges} with s / t ids). */
export function neighbourhood(data, focusId, depth = 1) {
  const adj = new Map();
  for (const e of data.edges) {
    if (!adj.has(e.s)) adj.set(e.s, new Set());
    if (!adj.has(e.t)) adj.set(e.t, new Set());
    adj.get(e.s).add(e.t);
    adj.get(e.t).add(e.s);
  }
  const keep = new Set([focusId]);
  let frontier = [focusId];
  for (let d = 0; d < depth; d++) {
    const next = [];
    for (const id of frontier) for (const n of adj.get(id) || []) if (!keep.has(n)) { keep.add(n); next.push(n); }
    frontier = next;
  }
  return {
    nodes: data.nodes.filter(n => keep.has(n.id)),
    edges: data.edges.filter(e => keep.has(e.s) && keep.has(e.t)),
  };
}
