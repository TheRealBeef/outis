import { esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';
import { fitOf, posed } from './rigPose.js';
import { pivotOf } from './layers.js';

const FOLLOWS = [['position', 'Position only'], ['position_rotation', 'Position and turn'], ['position_rotation_scale', 'Position, turn and size']];
const POINTS = { top: 'Top (stands on it)', centre: 'Centre', bottom: 'Bottom (hangs under it)', joint: 'Joint (where it bends)' };
const NOT_DRAWN = new Set(['note', 'group']);

const _name = (b) => b ? (b.label || (b.kind === 'character' ? (b.rig || 'Character') : b.kind)) : '';

/** Panel index range [i0, i1] of a block's attach (from: its panel by default; until: the board's end). */
export function attachRange(doc, pi, a) {
  const ids = doc.panels.map(p => p.id);
  const i0 = a.from && ids.includes(a.from) ? ids.indexOf(a.from) : pi;
  const i1 = a.until && ids.includes(a.until) ? ids.indexOf(a.until) : ids.length - 1;
  return [i0, i1];
}

/** The attach a block has in panel pi, when it is active there. */
export function activeAttach(doc, pi, b) {
  const a = b?.attach;
  if (!a?.to) return null;
  const [i0, i1] = attachRange(doc, pi, a);
  return pi >= i0 && pi <= i1 ? a : null;
}

/** Blocks of panel pi riding (directly or down a chain) on any of ``ids`` and not in ``ids`` themselves. */
export function riders(doc, pi, ids) {
  const blocks = doc.panels[pi]?.blocks || [];
  const out = [];
  const on = new Set(ids);
  let grew = true;
  while (grew) {
    grew = false;
    for (const b of blocks) {
      if (on.has(b.id)) continue;
      const a = activeAttach(doc, pi, b);
      if (a && on.has(a.to)) { on.add(b.id); out.push(b); grew = true; }
    }
  }
  return out;
}

/** Canvas marker + accessible words for an attached block. */
export function attachMarker(board, b) {
  const a = activeAttach(board.doc, board.pi, b);
  if (!a) return { html: '', words: '' };
  const t = board._block(a.to);
  const words = `attached to ${_name(t) || a.to}${a.part ? ` (${a.part.replace(/_/g, ' ')})` : ''}`;
  return { html: `<span class="sb-b-att" title="${esc(words[0].toUpperCase() + words.slice(1))}">${icon('paperclip', { size: 10 })}</span>`, words };
}

/** The target's top / centre / bottom middle, turned with it about its pivot (as attach.target_point). */
function _point(b, point) {
  const cx = b.x + b.w / 2;
  const cy = b.y + b.h / 2 + (point === 'top' ? -b.h / 2 : point === 'bottom' ? b.h / 2 : 0);
  const [px, py] = pivotOf(b);
  const r = (Number(b.rotate) || 0) * Math.PI / 180;
  const dx = cx - px, dy = cy - py;
  return [px + dx * Math.cos(r) - dy * Math.sin(r), py + dx * Math.sin(r) + dy * Math.cos(r)];
}

function _anchor(b, point) {
  const cx = b.x + b.w / 2;
  if (b.kind === 'character' || point === 'top') return [cx, b.y + b.h];
  if (point === 'bottom') return [cx, b.y];
  return [cx, b.y + b.h / 2];
}

/** Where on the target the attach point is in board px (a character part: from its posed drawing), or null. */
async function _targetPoint(t, a) {
  if (t.kind !== 'character' || !a.part) return _point(t, a.point || 'top');
  let info;
  try { info = await posed(t); } catch (_) { return null; }
  const j = info?.joints?.find(x => x.id === a.part);
  if (!j) return null;
  const fit = fitOf(info, t);
  const [jx, jy] = fit.at(j.x, j.y);
  const [hx, hy] = fit.at(j.hx ?? j.x, j.hy ?? j.y);
  const pt = a.point || 'centre';
  const [x, y] = pt === 'joint' ? [jx, jy] : pt === 'top' ? (jy <= hy ? [jx, jy] : [hx, hy])
    : pt === 'bottom' ? (jy >= hy ? [jx, jy] : [hx, hy]) : [(jx + hx) / 2, (jy + hy) / 2];
  return [t.x + x, t.y + y];
}

function _draft(board, b) {
  const a = b.attach || {};
  const d = board._attachDraft;
  if (d && d.for === b.id) return d;
  const p = board.panel;
  const targets = p.blocks.filter(x => x.id !== b.id && !NOT_DRAWN.has(x.kind));
  return { for: b.id, to: a.to || targets[0]?.id || '', part: a.part || '', point: a.point || '', follow: a.follow || 'position_rotation',
    from: a.from || p.id, until: a.until || '' };
}

function _opts(list, cur) {
  return list.map(([v, l]) => `<option value="${esc(v)}"${String(v) === String(cur) ? ' selected' : ''}>${esc(l)}</option>`).join('');
}

/** Inspector section: Attach to… (form when open), or the current attach with Edit / Detach. */
export function attachHtml(board, b) {
  const doc = board.doc;
  const open = board._attachDraft?.for === b.id;
  const a = b.attach;
  const head = `<div class="vt-head">${icon('paperclip', { size: 12 })}<span>Attach</span></div>`;
  if (!open) {
    if (a?.to) {
      const t = doc.panels.flatMap(p => p.blocks).find(x => x.id === a.to);
      const [i0, i1] = attachRange(doc, board.pi, a);
      const span = i0 === i1 ? `panel ${i0 + 1}` : `panels ${i0 + 1} to ${i1 + 1}`;
      const fol = (FOLLOWS.find(([k]) => k === (a.follow || 'position_rotation')) || FOLLOWS[1])[1].toLowerCase();
      const words = `Attached to ${_name(t) || a.to}${a.part ? `, ${a.part.replace(/_/g, ' ')}` : ''}${a.point ? `, ${a.point}` : ''}; ${fol}; ${span}`;
      return `<div class="sb-attach" role="group" aria-label="Attach">${head}
        <div class="sb-link">${icon('paperclip', { size: 12 })}<span class="sb-attach-what" title="${esc(words)}">${esc(words)}</span></div>
        <div class="sb-tools"><button type="button" class="memory-toolbar-btn" data-sb-act="attach-open">Change…</button>
        <button type="button" class="memory-toolbar-btn" data-sb-act="attach-detach" aria-label="Detach from ${esc(_name(t) || a.to)}">Detach</button></div></div>`;
    }
    const can = board.panel.blocks.some(x => x.id !== b.id && !NOT_DRAWN.has(x.kind));
    return `<div class="sb-attach" role="group" aria-label="Attach">${head}
      <div class="sb-tools"><button type="button" class="memory-toolbar-btn" data-sb-act="attach-open"${can ? '' : ' disabled'} title="${can ? 'Ride on another block or a character’s part' : 'Add another block to this panel first'}">${icon('paperclip', { size: 12 })}<span>Attach to…</span></button></div></div>`;
  }
  const d = _draft(board, b);
  const p = board.panel;
  const targets = p.blocks.filter(x => x.id !== b.id && !NOT_DRAWN.has(x.kind));
  const t = targets.find(x => x.id === d.to);
  const isChar = t?.kind === 'character';
  const parts = isChar ? (board._attachParts?.[t.rig] || []) : [];
  const partOpts = isChar ? [['', 'Whole character (its body)'], ...parts.map(j => [j.id, j.label])] : [['', 'The block itself']];
  const pts = Object.entries(POINTS).filter(([k]) => k !== 'joint' || (isChar && d.part));
  const ptDefault = isChar && d.part ? 'centre' : 'top';
  const pidx = doc.panels.findIndex(x => x.id === d.from);
  const panels = doc.panels.map((x, i) => [x.id, `Panel ${i + 1}${x.title ? `: ${x.title}` : ''}${i === board.pi ? ' (this one)' : ''}`]);
  const untils = [['', 'The end of the board'], ...panels.filter((_x, i) => i >= Math.max(0, pidx))];
  const uid = board._uid;
  return `<div class="sb-attach is-open" role="group" aria-labelledby="${uid}-att-h">
    <div class="vt-head" id="${uid}-att-h">${icon('paperclip', { size: 12 })}<span>Attach ${esc(_name(b))} to…</span></div>
    <div class="vt-fields">
      <label class="vt-field vt-wide"><span>Ride on</span><select data-sb-attach="to">${_opts(targets.map(x => [x.id, `${_name(x)} (${x.kind === 'character' ? 'character' : x.kind})`]), d.to)}</select></label>
      <label class="vt-field vt-wide"><span>${isChar ? 'Part' : 'Where'}</span><select data-sb-attach="part"${isChar ? '' : ' disabled'}>${_opts(partOpts, d.part)}</select></label>
      <label class="vt-field"><span>Point</span><select data-sb-attach="point">${_opts(pts, d.point || ptDefault)}</select></label>
      <label class="vt-field vt-wide"><span>Follow</span><select data-sb-attach="follow">${_opts(FOLLOWS, d.follow)}</select></label>
      <label class="vt-field vt-wide"><span>From</span><select data-sb-attach="from">${_opts(panels, d.from)}</select></label>
      <label class="vt-field vt-wide"><span>Until</span><select data-sb-attach="until">${_opts(untils, d.until)}</select></label>
    </div>
    <p class="sb-hint">${isChar ? 'Its place on the part is set when the board is rendered: it moves and turns with that part.' : 'It keeps where you put it on the block and moves with it.'} Until panel = to the end of that panel.</p>
    <div class="sb-tools"><button type="button" class="memory-toolbar-btn active" data-sb-act="attach-apply">Attach</button>
      <button type="button" class="memory-toolbar-btn" data-sb-act="attach-cancel">Cancel</button></div>
  </div>`;
}

/** Load a character target's part list (once per rig), then redraw the form. */
function _loadParts(board, t) {
  if (!t || t.kind !== 'character' || !t.rig) return;
  board._attachParts = board._attachParts || {};
  if (board._attachParts[t.rig]) return;
  posed({ ...t, pose: {} }).then((info) => {
    board._attachParts[t.rig] = (info?.joints || []).map(j => ({ id: j.id, label: j.label }));
    if (board._attachDraft) _redraw(board, null);
  }).catch(() => { board._attachParts[t.rig] = []; });
}

function _redraw(board, focusKey) {
  const active = focusKey || document.activeElement?.dataset?.sbAttach;
  board._renderInspector();
  const host = board.embed?.inspector || board.host.querySelector('.sb-inspector');
  if (active) host?.querySelector(`[data-sb-attach="${active}"], [data-sb-act="${active}"]`)?.focus({ preventScroll: true });
}

/** A change of one of the form's selects. Returns true when it was one. */
export function attachField(board, el) {
  const k = el.dataset?.sbAttach;
  const d = board._attachDraft;
  if (!k || !d) return false;
  d[k] = el.value;
  if (k === 'to') {
    d.part = ''; d.point = '';
    _loadParts(board, board._block(d.to));
  }
  if (k === 'part') d.point = '';
  if (k === 'from') {
    const ids = board.doc.panels.map(p => p.id);
    if (d.until && ids.indexOf(d.until) < ids.indexOf(d.from)) d.until = '';
  }
  _redraw(board, k);
  return true;
}

/** Buttons: attach-open / -cancel / -apply / -detach. Returns true when it handled ``act``. */
export function attachAct(board, act) {
  const b = board._selected()[0];
  if (!b || !act.startsWith('attach-')) return false;
  if (act === 'attach-open') {
    board._attachDraft = null;
    board._attachDraft = _draft(board, b);
    _loadParts(board, board._block(board._attachDraft.to));
    _redraw(board, 'to');
    board._say?.(`Attach ${_name(b)}: pick what it rides on`);
  } else if (act === 'attach-cancel') {
    board._attachDraft = null;
    _redraw(board, 'attach-open');
  } else if (act === 'attach-apply') apply(board, b);
  else if (act === 'attach-detach') detach(board, b);
  return true;
}

/** Store the draft on every copy of the block in its panel range and put the block on the point (this panel). */
export async function apply(board, b) {
  const d = board._attachDraft;
  if (!d || !d.to) return;
  const t = board._block(d.to);
  const isChar = t?.kind === 'character';
  const a = { to: d.to };
  if (isChar && d.part) a.part = d.part;
  const point = d.point || (isChar && d.part ? 'centre' : 'top');
  a.point = point;
  if (d.follow && d.follow !== 'position_rotation') a.follow = d.follow;
  a.from = d.from || board.panel.id;
  if (d.until) a.until = d.until;
  board._snapshot();
  const [i0, i1] = attachRange(board.doc, board.pi, a);
  for (let i = i0; i <= i1; i++) {
    const copy = board.doc.panels[i].blocks.find(x => x.id === b.id);
    if (copy) copy.attach = { ...a };
  }
  b.attach = { ...a };
  const r1 = (n) => Math.round(n * 10) / 10;
  const at = t ? await _targetPoint(t, a) : null;
  if (at) {
    if (isChar || !_inside(b, t)) {
      const [ax, ay] = _anchor(b, point);
      b.x = r1(b.x + at[0] - ax); b.y = r1(b.y + at[1] - ay);
    }
    const [ax, ay] = _anchor(b, point);
    for (let i = i0; i <= i1; i++) {
      if (i === board.pi) continue;
      const p = board.doc.panels[i];
      const copy = p.blocks.find(x => x.id === b.id);
      const tc = p.blocks.find(x => x.id === a.to);
      const there = copy && tc ? await _targetPoint(tc, a) : null;
      if (!there) continue;
      const [cx, cy] = _anchor(copy, point);
      copy.x = r1(copy.x + there[0] + (ax - at[0]) - cx); copy.y = r1(copy.y + there[1] + (ay - at[1]) - cy);
    }
  }
  board._attachDraft = null;
  board._touch();
  _redraw(board, 'attach-detach');
  board._say?.(`${_name(b)} attached to ${_name(t) || a.to}`);
}

function _inside(b, t) {
  return b.x < t.x + t.w && b.x + b.w > t.x && b.y < t.y + t.h && b.y + b.h > t.y;
}

/** Remove the attach from every copy of the block that has the same one. */
export function detach(board, b) {
  const a = b.attach;
  if (!a) return;
  board._snapshot();
  for (const p of board.doc.panels) {
    for (const x of p.blocks) if (x.id === b.id && x.attach?.to === a.to) delete x.attach;
  }
  delete b.attach;
  board._attachDraft = null;
  board._touch();
  _redraw(board, 'attach-open');
  board._say?.(`${_name(b)} detached`);
}
