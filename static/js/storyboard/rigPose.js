import { apiJson } from '../ui/boot/http.js';
import { esc } from '../ui/widgets/escape.js';
import { clamp } from '../ui/widgets/placement.js';

const API = '/api/storyboard';
const _cache = new Map();
let _catalogue = null;
const JOINT_GAP = 14;

export async function rigCatalogue() {
  if (_catalogue) return _catalogue;
  try { _catalogue = await apiJson(`${API}/rigs`); } catch (_) { _catalogue = { rigs: [], motions: [], speeds: [] }; }
  return _catalogue;
}

function _key(b) {
  return `${b.rig || ''}|${b.facing || 'right'}|${JSON.stringify(b.pose || {})}`;
}

export async function posed(b) {
  const k = _key(b);
  if (_cache.has(k)) return _cache.get(k);
  const theme = document.documentElement.dataset.theme === 'light' ? 'light' : 'dark';
  const out = await apiJson(`${API}/rig-pose`, { method: 'POST', body: { rig: b.rig, pose: b.pose || {}, facing: b.facing || 'right', theme } });
  if (_cache.size > 200) _cache.clear();
  _cache.set(k, out);
  return out;
}

/** The posed drawing when already fetched, else null (and fetch it; ``then`` runs once it arrives): panel-strip
 * thumbnails draw characters instead of boxes. */
export function posedCached(b, then) {
  const hit = _cache.get(_key(b));
  if (hit) return hit;
  posed(b).then(() => then?.()).catch(() => {});
  return null;
}

/** Rig px -> block px: meet-fit, centred across, standing on the block's bottom edge. */
export function fitOf(info, b) {
  const [vx, vy, vw, vh] = info.view;
  const s = Math.min(b.w / vw, b.h / vh);
  const ox = (b.w - vw * s) / 2 - vx * s;
  const oy = b.h - (vy + vh) * s;
  return { s, ox, oy, at: (x, y) => [ox + x * s, oy + y * s] };
}

export function characterInner(b) {
  return `<span class="sb-char" data-sb-char="${esc(b.id)}" aria-hidden="true"></span><span class="sb-b-cap sb-char-cap">${esc(b.label || b.rig || 'Character')}${b.act?.do ? ` · ${esc(b.act.do.replace(/_/g, ' '))}` : ''}</span>`;
}

/** Fill every character block's drawing; joint handles on the selected one. */
export async function paintCharacters(board) {
  const world = board.host.querySelector('.sb-world');
  if (!world || !board.panel) return;
  const chars = board.panel.blocks.filter(b => b.kind === 'character' && b.rig);
  await Promise.all(chars.map(async (b) => {
    let info;
    try { info = await posed(b); } catch (_) { return; }
    const host = world.querySelector(`[data-sb-char="${CSS.escape(b.id)}"]`);
    if (!host) return;
    host.innerHTML = info.svg;
    const blockEl = host.closest('.sb-b');
    // The handles sit in a layer over the block (sliders inside a role=button block would be hidden from screen
    // readers); a focused handle keeps its focus across the repaint
    const old = world.querySelector(`.sb-jl[data-for="${CSS.escape(b.id)}"]`);
    const had = old?.querySelector('.sb-joint:focus')?.dataset.joint;
    old?.remove();
    if (blockEl) blockEl.removeAttribute('title');
    if (!board.sel.has(b.id) || board.sel.size !== 1 || !blockEl) return;
    const layer = document.createElement('div');
    layer.className = 'sb-jl';
    layer.dataset.for = b.id;
    layer.style.cssText = `left:${b.x}px;top:${b.y}px;width:${b.w}px;height:${b.h}px;transform:rotate(${Number(b.rotate) || 0}deg)`;
    world.appendChild(layer);
    const fit = fitOf(info, b);
    const k = board._k || 1;
    const lever = (j) => Math.hypot((j.hx ?? j.x) - j.x, (j.hy ?? j.y) - j.y);
    const placed = [];
    const order = [...info.joints].sort((p, q) => (q.id === board._joint) - (p.id === board._joint) || lever(q) - lever(p));
    let hidden = 0;
    for (const j of order) {
      const [x, y] = fit.at(j.hx ?? j.x, j.hy ?? j.y);
      if (j.id !== board._joint && placed.some(([px, py]) => Math.hypot(px - x, py - y) * k < JOINT_GAP)) { hidden += 1; continue; }
      placed.push([x, y]);
      const dot = document.createElement('span');
      dot.className = `sb-joint${board._joint === j.id ? ' is-active' : ''}`;
      dot.dataset.joint = j.id;
      dot.title = `${j.label}: drag to turn about its joint (${j.rotate}°)`;
      dot.style.cssText = `left:${x}px;top:${y}px;--sb-jk:${1 / k}`;
      const v = Number(b.pose?.[j.id] || 0);
      Object.entries({ role: 'slider', 'aria-label': `${j.label} angle`, 'aria-valuemin': '-180', 'aria-valuemax': '180',
        'aria-valuenow': String(v), 'aria-valuetext': `${v}°`, 'data-fk': `j:${j.id}` }).forEach(([a, val]) => dot.setAttribute(a, val));
      dot.setAttribute('tabindex', '-1');  // reached by Tab from its block (the canvas's own Tab order), never a stray stop
      layer.appendChild(dot);
      if (j.id === had || board._pendingFk === `j:${j.id}`) { board._pendingFk = null; dot.focus({ preventScroll: true }); }
    }
    if (hidden) blockEl.title = `${hidden} joint handle(s) hidden at this zoom: zoom in, or use Joint angles`;
  }));
  const one = board.sel.size === 1 ? board._selected()[0] : null;
  if (one?.kind === 'character' && !board.host.querySelector('[data-sb-joint]') && !board.embed?.inspector?.querySelector('[data-sb-joint]')) board._renderInspector();
}

/** Drag a joint handle: the joint turns by the pointer's angle change around it. */
export function dragJoint(board, e, jointId) {
  const b = board._selected()[0];
  if (!b) return;
  const info = _cache.get(_key(b));
  const j = info?.joints?.find(x => x.id === jointId);
  if (!info || !j) return;
  const fit = fitOf(info, b);
  const [jx, jy] = fit.at(j.x, j.y);
  const pivot = () => {
    const el = board.host.querySelector(`[data-block="${CSS.escape(b.id)}"]`);
    const r = el.getBoundingClientRect();
    const k = board._k || 1;
    return { x: r.left + jx * k, y: r.top + jy * k };
  };
  const p0 = pivot();
  const a0 = Math.atan2(e.clientY - p0.y, e.clientX - p0.x);
  const start = Number(b.pose?.[jointId] || 0);
  const flip = b.facing === 'left' ? -1 : 1;
  board._snapshot();
  board._joint = jointId;
  let raf = 0;
  const move = (ev) => {
    let d = (Math.atan2(ev.clientY - p0.y, ev.clientX - p0.x) - a0) * 180 / Math.PI * flip;
    let v = start + d;
    if (ev.shiftKey) v = Math.round(v / 15) * 15;
    v = Math.round((((v + 180) % 360) + 360) % 360 - 180);
    b.pose = { ...(b.pose || {}), [jointId]: v };
    if (!v) delete b.pose[jointId];
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(() => paintCharacters(board));
  };
  const up = () => {
    document.removeEventListener('pointermove', move);
    document.removeEventListener('pointerup', up);
    board._touch({ stage: true, strip: true, inspector: true });
  };
  document.addEventListener('pointermove', move);
  document.addEventListener('pointerup', up);
}

/** A key on a focused joint handle. Returns true when it used the key. */
export function jointKey(board, e, el) {
  const id = el.dataset.joint;
  const b = board._selected()[0];
  if (!b || !id) return false;
  const step = e.shiftKey ? 15 : 5;
  const d = { ArrowRight: step, ArrowUp: step, ArrowLeft: -step, ArrowDown: -step, PageUp: 15, PageDown: -15 }[e.key];
  if (d == null && e.key !== 'Home') return false;
  e.preventDefault();
  e.stopPropagation();
  const cur = Number(b.pose?.[id] || 0);
  const v = e.key === 'Home' ? 0 : clamp(cur + d, -180, 180);
  if (v === cur) return true;
  board._snapshot();
  board._joint = id;
  b.pose = { ...(b.pose || {}), [id]: v };
  if (!v) delete b.pose[id];
  el.setAttribute('aria-valuenow', String(v));
  el.setAttribute('aria-valuetext', `${v}°`);
  board._touch({ stage: false, strip: true, inspector: true });
  paintCharacters(board);
  return true;
}

/** Inspector section: rig, facing, act (+ speed), joint angles. */
export function characterHtml(b, cat, { openJoints = false } = {}) {
  const rigs = (cat?.rigs || []).map(r => `<option value="${esc(r.name)}"${r.name === b.rig ? ' selected' : ''}>${esc(r.label)}${r.saved ? ' (saved)' : ''}</option>`).join('');
  const acts = [`<option value=""${b.act?.do ? '' : ' selected'}>Hold the pose</option>`].concat((cat?.motions || []).filter(m => !m.additive)
    .map(m => `<option value="${esc(m.name)}"${m.name === b.act?.do ? ' selected' : ''}>${esc(m.label)}${m.saved ? ' (saved)' : ''}</option>`)).join('');
  const speeds = (cat?.speeds || ['slow', 'normal', 'fast']).map(s => `<option value="${esc(s)}"${String(b.act?.speed || 'normal') === s ? ' selected' : ''}>${esc(s.replace(/_/g, ' '))}</option>`).join('');
  const info = _cache.get(_key(b));
  const joints = (info?.joints || []).map(j => `<label class="vt-field" title="${esc(j.id)}"><span>${esc(j.label)}</span><input type="number" step="5" min="-180" max="180" data-sb-joint="${esc(j.id)}" value="${esc(b.pose?.[j.id] ?? 0)}"></label>`).join('');
  return `<details class="sb-motion sb-character" open><summary class="vt-head"><span>Character</span></summary>
    <div class="vt-fields">
      <label class="vt-field vt-wide"><span>Rig</span><select data-sb-char-field="rig">${rigs}</select></label>
      <label class="vt-field"><span>Facing</span><select data-sb-char-field="facing"><option value="right"${b.facing !== 'left' ? ' selected' : ''}>Right</option><option value="left"${b.facing === 'left' ? ' selected' : ''}>Left</option></select></label>
      <label class="vt-field"><span>Until the next panel</span><select data-sb-char-field="act">${acts}</select></label>
      ${b.act?.do ? `<label class="vt-field"><span>Speed</span><select data-sb-char-field="speed">${speeds}</select></label>` : ''}
    </div>
    <p class="sb-hint">Drag the dots on the character to pose it (keys: Tab to a dot, arrows turn it). Keep the same character in the next panel and move or pose it there: the agent animates between the two.</p>
    ${joints ? `<details class="sb-joints"${openJoints ? ' open' : ''}><summary class="vt-head">Joint angles</summary><div class="vt-fields">${joints}</div>
      <button type="button" class="memory-toolbar-btn" data-sb-act="pose-reset">Reset pose</button></details>` : ''}
  </details>`;
}

/** A change in the character section. Returns true when it was one. */
export function characterField(board, el) {
  const b = board._selected()[0];
  if (!b || b.kind !== 'character') return false;
  if (el.dataset.sbJoint) {
    const v = clamp(Math.round(Number(el.value) || 0), -180, 180);
    board._snapshot();
    b.pose = { ...(b.pose || {}), [el.dataset.sbJoint]: v };
    if (!v) delete b.pose[el.dataset.sbJoint];
    board._touch({ stage: true, strip: false, inspector: false });
    return true;
  }
  const f = el.dataset.sbCharField;
  if (!f) return false;
  board._snapshot();
  if (f === 'rig') { b.rig = el.value; b.pose = {}; }
  else if (f === 'facing') b.facing = el.value;
  else if (f === 'act') { if (el.value) b.act = { ...(b.act || {}), do: el.value }; else delete b.act; }
  else if (f === 'speed') b.act = { ...(b.act || {}), speed: el.value };
  board._touch({ stage: true, strip: true, inspector: true });
  return true;
}
