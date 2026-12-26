// Space view of the file browser (files.js): what takes space under the folder shown, as a sunburst and a list.

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { renderLoading, renderError, renderEmpty } from '../ui/widgets/panelStates.js';
import { openContextMenu } from '../ui/widgets/contextMenu.js';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { fmtBytes } from '../ui/widgets/fmtBytes.js';
import { fmtDate, fmtTime } from '../ui/widgets/fmtTime.js';
import { clamp } from '../ui/widgets/placement.js';

const TABS = [['tree', 'By folder'], ['files', 'Biggest files'], ['old', 'Old and big']];
const MONTHS_MAX = 120;
const RINGS = 4;
const MIN_SHARE = 0.004;
const C = 200;         // chart centre
const R0 = 60;         // hole
const RW = 34;         // ring width
const LABEL_PX = 8;    // rough width of a label character

const _n = (v) => Number(v || 0).toLocaleString();
const _files = (v) => `${_n(v)} file${v === 1 ? '' : 's'}`;
const _items = (v) => `${_n(v)} item${v === 1 ? '' : 's'}`;
const _size = (v) => fmtBytes(v) || '0 B';
const _up = (rel) => rel.slice(0, Math.max(0, rel.lastIndexOf('/')));

function _share(size, total) {
  const p = total > 0 ? (size / total) * 100 : 0;
  if (!p) return '0%';
  return p < 0.1 ? '<0.1%' : p < 10 ? `${p.toFixed(1)}%` : `${Math.round(p)}%`;
}

/** Segments of a size tree: [{node, depth, a0, a1, top}], radians clockwise from 12 o'clock. `top` = its list row. */
export function segments(tree) {
  const out = [];
  const total = tree?.size || 0;
  if (!total) return out;
  const walk = (node, depth, start, top) => {
    let a = start;
    let rest = node.smaller?.size || 0;
    let restCount = node.smaller?.count || 0;
    const put = (child) => {
      const a1 = a + (child.size / total) * Math.PI * 2;
      const row = top ?? (child.path || child.kind);
      out.push({ node: child, depth, a0: a, a1, top: row });
      if (child.children && depth < RINGS) walk(child, depth + 1, a, row);
      a = a1;
    };
    for (const c of node.children || []) {
      if (c.size / total >= MIN_SHARE) put(c);
      else { rest += c.size; restCount += 1; }
    }
    if (node.unlisted && node.unlisted.size / total >= MIN_SHARE) put({ kind: 'unlisted', size: node.unlisted.size, files: node.unlisted.files, parent: node.path });
    if (rest / total >= MIN_SHARE) put({ kind: 'smaller', size: rest, count: restCount, parent: node.path });
  };
  walk(tree, 1, 0, null);
  return out;
}

const _pt = (r, a) => `${(C + r * Math.sin(a)).toFixed(2)} ${(C - r * Math.cos(a)).toFixed(2)}`;

function _arc(depth, a0, a1) {
  const r0 = R0 + (depth - 1) * RW;
  const r1 = r0 + RW;
  const end = Math.min(a1, a0 + Math.PI * 2 - 0.0005);
  const big = end - a0 > Math.PI ? 1 : 0;
  return `M${_pt(r1, a0)}A${r1} ${r1} 0 ${big} 1 ${_pt(r1, end)}L${_pt(r0, end)}A${r0} ${r0} 0 ${big} 0 ${_pt(r0, a0)}Z`;
}

/** Name along the middle of a segment, when at least a few letters fit. */
function _label(seg, i, uid, text) {
  const r = R0 + (seg.depth - 0.5) * RW;
  const span = Math.min(seg.a1 - seg.a0, Math.PI * 2 - 0.01);
  const fit = Math.floor((r * span - 14) / LABEL_PX);
  if (fit < 5 || !text) return '';
  const mid = (seg.a0 + seg.a1) / 2;
  const flip = mid > Math.PI / 2 && mid < Math.PI * 1.5;
  const rr = r + (flip ? 5 : -5);
  const big = span > Math.PI ? 1 : 0;
  const [from, to] = flip ? [seg.a0 + span, seg.a0] : [seg.a0, seg.a0 + span];
  const short = text.length > fit ? `${text.slice(0, fit - 1)}…` : text;
  return `<path id="${uid}-${i}" d="M${_pt(rr, from)}A${rr} ${rr} 0 ${big} ${flip ? 0 : 1} ${_pt(rr, to)}" fill="none"/>`
    + `<text class="ws-sp-label"><textPath href="#${uid}-${i}" startOffset="50%" text-anchor="middle">${esc(short)}</textPath></text>`;
}

let _uid = 0;

/**
 * Space view in a file browser. host: {
 *   S, box(), api(path, opts), rootParams(), rootKey(), display(rel), label(rel), readOnly(), icoOf(entry),
 *   goTo(rel), reveal(entry), remove(paths, {size, after}), download(entries), copyPath(paths), showHidden(),
 *   onCount(text) }
 */
export function createSpace(host) {
  const { S } = host;
  const uid = `ws-sp-${++_uid}`;
  let tab = 'tree';
  let months = 12;
  let data = null;   // the answer shown
  let dataKey = '';
  let error = '';
  let seq = 0;
  let loading = '';  // key being read
  let segs = [];
  let ticked = new Set();
  let moving = false;

  const hiddenOn = () => S.showHidden && S.hiddenOk;
  const keyNow = () => JSON.stringify([host.rootKey(), S.path, hiddenOn(), tab, tab === 'old' ? months : 0]);
  const $ = (sel) => host.box()?.querySelector(sel);
  const rows = () => (tab === 'tree' ? data?.tree?.children : data?.entries) || [];
  const rowOf = (path) => rows().find(r => r.path === path) || null;
  const rowEls = () => [...(host.box()?.querySelectorAll('.ws-sp-row[data-path]') || [])];
  const rowEl = (path) => $(`.ws-sp-row[data-path="${CSS.escape(path)}"]`);
  const canTick = (r) => (!r.hidden || !!r.removable) && !host.readOnly();
  const tickedRows = () => rows().filter(r => ticked.has(r.path));
  const hiddenToast = () => uiModule.showToast('Hidden files are listed only; use the agent\'s shell for them');

  async function load({ fresh = false } = {}) {
    const key = keyNow();
    if (loading === key && !fresh) return;
    const box = host.box();
    if (!box) return;
    loading = key;
    const mine = ++seq;
    error = '';
    // the last picture stays while the next is measured; another tab's rows would not fit it
    if (data && box.querySelector('.ws-space')) box.setAttribute('aria-busy', 'true');
    else renderLoading(box, 'Measuring this folder…');
    let next = null;
    let failed = '';
    try {
      next = await host.api('/space', { query: {
        ...host.rootParams(), path: S.path, hidden: hiddenOn() ? 'true' : '', fresh: fresh ? 'true' : '',
        view: tab === 'tree' ? 'tree' : 'files', months: tab === 'old' ? months : 0,
      } });
    } catch (e) { failed = e.message || 'The folder could not be measured.'; }
    if (mine !== seq) return;
    loading = '';
    host.box()?.removeAttribute('aria-busy');
    error = failed; data = next; dataKey = key;
    const have = new Set(rows().map(r => r.path));
    ticked = new Set([...ticked].filter(p => have.has(p)));
    if (S.view === 'space') draw();
  }

  /** Draw what is known; read again when the folder or a choice changed. */
  function render() {
    const box = host.box();
    if (!box) return;
    box.classList.remove('ws-grid');
    box.setAttribute('role', 'group'); box.removeAttribute('aria-multiselectable');
    box.setAttribute('aria-label', 'Space used');
    if (dataKey === keyNow() && (data || error)) draw(); else load();
  }

  function topHtml() {
    return `<div class="ws-sp-top">
      <div class="lib-tabs ws-sp-tabs" role="tablist" aria-label="Space">${TABS.map(([k, l]) =>
    `<button type="button" class="lib-tab${k === tab ? ' active' : ''}" role="tab" aria-selected="${k === tab}" tabindex="${k === tab ? 0 : -1}" data-act="sp-tab" data-tab="${k}">${l}</button>`).join('')}</div>
      ${tab === 'old' ? `<label class="ws-clean-days"><span>Not changed for</span><input type="number" class="todo-input ws-sp-months" min="1" max="${MONTHS_MAX}" value="${months}" aria-label="Months"><span>months</span></label>` : ''}
      <button type="button" class="memory-toolbar-btn ws-sp-refresh" data-act="sp-refresh" title="Measure this folder again">${icon('refresh-cw', { size: 11 })}<span>Refresh</span></button>
    </div>`;
  }

  function trashText(t) {
    const kept = t.keep_days > 0 ? `, or ${t.keep_days} day${t.keep_days === 1 ? '' : 's'} after deletion` : '';
    const chats = t.chats_size ? `, and ${_size(t.chats_size)} from deleted chats` : '';
    return `Trash holds ${t.partial ? 'at least ' : ''}${_size(t.size)} in ${_items(t.items)}${chats}. `
      + (t.same_disk ? `The space is freed when the Trash is emptied${kept}.` : `It sits on the app's own disk until the Trash is emptied${kept}.`);
  }

  function sumHtml() {
    const d = data.disk;
    const t = data.trash || {};
    const used = d?.total ? clamp(((d.total - d.free) / d.total) * 100, 0, 100) : 0;
    return `<div class="ws-sp-sum">
      <span title="Measured at ${esc(fmtTime(data.measured_at))}"><strong>${data.partial ? 'At least ' : ''}${esc(_size(data.size))}</strong> in ${_files(data.files)}</span>
      ${d ? `<span class="ws-sp-disk"><span class="ws-sp-bar" aria-hidden="true"><span style="width:${used.toFixed(1)}%"></span></span><span>${esc(_size(d.free))} free of ${esc(_size(d.total))} on this disk</span></span>` : ''}
      ${t.items || t.chats_size ? `<span class="ws-sp-trash">${icon('trash-2', { size: 12 })}<span>${esc(trashText(t))}</span>
        <button type="button" class="memory-toolbar-btn" data-act="sp-trash">Open Trash</button></span>` : ''}
    </div>`;
  }

  function notesHtml() {
    const lines = [];
    if (data.partial) lines.push('Too much to measure in one go, so sizes are incomplete. Open a folder to measure only that one.');
    const lo = data.left_out || {};
    const left = [
      lo.unreadable ? `${_n(lo.unreadable)} folder${lo.unreadable === 1 ? '' : 's'} that could not be read` : '',
      lo.denied ? `${_n(lo.denied)} private folder${lo.denied === 1 ? '' : 's'}` : '',
      lo.links ? `${_n(lo.links)} link${lo.links === 1 ? '' : 's'}` : '',
    ].filter(Boolean);
    if (left.length) lines.push(`Not counted${data.measured !== data.path ? ` in ${host.display(data.measured)}` : ''}: ${left.join(', ')}.`);
    if (tab !== 'tree') lines.push('The 100 biggest at most, from every folder below this one. Hidden and linked files are not listed.');
    return lines.map(l => `<p class="todo-hint ws-sp-note">${esc(l)}</p>`).join('');
  }

  function nameOf(n) {
    if (n.kind === 'smaller') return `${_items(n.count)}, each small`;
    if (n.kind === 'unlisted') return hiddenOn() ? 'Linked or private files' : 'Hidden, linked or private files';
    return n.kind === 'folder' ? host.label(n.path) : n.name;
  }

  const barHtml = (size) => `<span class="ws-sp-bar" aria-hidden="true"><span style="width:${(data.size ? (size / data.size) * 100 : 0).toFixed(2)}%"></span></span>`;

  function rowHtml(r) {
    const on = ticked.has(r.path);
    const folder = _up(r.path).slice(S.path ? S.path.length + 1 : 0);
    const where = tab === 'tree' ? '' : `${tab === 'old' ? `${fmtDate(r.modified, { year: true })} · ` : ''}${folder || 'in this folder'}`;
    const tags = [
      r.rebuild ? `<span class="todo-tag" title="${esc(r.rebuild.unsure ? 'Looks like build output; check before you delete it' : `A tool can make this again (${r.rebuild.why})`)}">${r.rebuild.unsure ? 'build output?' : 'can be rebuilt'}</span>` : '',
      r.unreadable ? '<span class="todo-tag ws-danger" title="Outis may not read this folder, so its size is not known">not readable</span>' : '',
      r.partial ? '<span class="todo-tag" title="Not fully measured">incomplete</span>' : '',
      r.hidden ? `<span class="todo-tag" title="${r.removable ? 'Not opened here, but it can go to the Trash' : 'Listed only, not opened or deleted here'}">hidden</span>` : '',
    ].filter(Boolean).join('· ');
    return `<div class="ws-sp-row${on ? ' selected' : ''}" role="option" data-path="${esc(r.path)}" tabindex="-1" aria-selected="${on}" title="${esc(host.display(r.path))}">
      <span class="ws-sp-tick"><input type="checkbox" tabindex="-1" aria-hidden="true"${on ? ' checked' : ''}${canTick(r) ? '' : ' disabled'}></span>
      <span class="ws-sp-name"><span class="ws-ico" aria-hidden="true">${icon(host.icoOf(r), { size: 15 })}</span><span class="ws-sp-text"><span class="ws-name">${esc(nameOf(r))}</span>${where || tags ? `<span class="ws-sp-where">${esc(where)}${tags}</span>` : ''}</span></span>
      ${barHtml(r.size)}
      <span class="ws-sp-num">${r.unreadable ? '?' : esc(_size(r.size))}</span>
      <span class="ws-sp-num ws-sp-share">${r.unreadable ? '' : esc(_share(r.size, data.size))}</span>
      <span class="ws-sp-num ws-sp-count">${r.kind === 'folder' && !r.unreadable ? _files(r.files) : ''}</span>
      <button type="button" class="todo-icon-btn ws-sp-more" data-act="sp-menu" tabindex="-1" aria-label="Actions for ${esc(r.name)}">${icon('ellipsis', { size: 14 })}</button>
    </div>`;
  }

  /** What is summed, not listed: `smaller` | `unlisted`. */
  function restHtml(kind, part) {
    if (!part) return '';
    const show = kind === 'unlisted' && S.hiddenOk && !S.showHidden;
    return `<div class="ws-sp-row ws-sp-rest" data-rest="${kind}"><span></span>
      <span class="ws-sp-name"><span class="ws-name">${esc(nameOf({ kind, ...part }))}</span>${show ? '<button type="button" class="memory-toolbar-btn" data-act="sp-hidden">Show hidden</button>' : ''}</span>
      ${barHtml(part.size)}<span class="ws-sp-num">${esc(_size(part.size))}</span>
      <span class="ws-sp-num ws-sp-share">${esc(_share(part.size, data.size))}</span>
      <span class="ws-sp-num ws-sp-count">${_files(part.files)}</span><span></span></div>`;
  }

  const inkOf = (n) => (n.kind === 'folder' ? 'folder' : n.path ? 'file' : 'rest');

  function chartHtml() {
    segs = segments(data.tree);
    if (!segs.length) return '';
    const paths = segs.map((s, i) => `<path class="ws-sp-seg ws-sp-d${s.depth} ws-sp-k-${inkOf(s.node)}${s.a1 - s.a0 < 0.06 ? ' ws-sp-thin' : ''}" data-seg="${i}" d="${_arc(s.depth, s.a0, s.a1)}"/>`).join('');
    const labels = segs.map((s, i) => (s.depth <= 2 && s.node.path ? _label(s, i, uid, nameOf(s.node)) : '')).join('');
    const R = R0 + Math.max(2, ...segs.map(s => s.depth)) * RW + 2;
    return `<div class="ws-sp-chart">
      <svg viewBox="${C - R} ${C - R} ${2 * R} ${2 * R}" role="img" aria-label="Size chart of ${esc(host.display(S.path))}. The list has the same figures.">
        ${paths}<g aria-hidden="true">${labels}</g>
        <circle class="ws-sp-hub${S.path ? ' ws-sp-up' : ''}" cx="${C}" cy="${C}" r="${R0 - 3}" data-hub="1"></circle>
        <g class="ws-sp-mid" aria-hidden="true"><text class="ws-sp-mid-size" x="${C}" y="${C + 1}"></text><text class="ws-sp-mid-sub" x="${C}" y="${C + 19}"></text></g>
      </svg>
      <p class="ws-sp-readout" aria-hidden="true"></p>
      <p class="ws-sp-legend"><span><i class="ws-sp-k-folder"></i>Folders</span><span><i class="ws-sp-k-file"></i>Files</span><span><i class="ws-sp-k-rest"></i>Not shown one by one</span></p>
    </div>`;
  }

  function draw() {
    const box = host.box();
    if (!box) return;
    if (error) { renderError(box, { text: error, onRetry: () => load({ fresh: true }) }); host.onCount(''); return; }
    const focused = box.contains(document.activeElement) ? document.activeElement : null;
    const focusPath = focused?.closest('.ws-sp-row[data-path]')?.dataset.path;
    const focusSel = focused?.matches('.ws-sp-months') ? '.ws-sp-months'
      : focused?.dataset.tab ? '.lib-tab.active' : focused?.dataset.act ? `[data-act="${CSS.escape(focused.dataset.act)}"]` : '';
    const sameFolder = box.dataset.spacePath === S.path;
    const scroll = sameFolder ? box.scrollTop : 0;
    box.dataset.spacePath = S.path;
    const list = rows();
    const t = tab === 'tree' ? data.tree : {};
    const chart = tab === 'tree' ? chartHtml() : '';
    if (!chart) segs = [];
    const act = (name, ico, label, cls = '') => `<button type="button" class="memory-toolbar-btn${cls}" data-act="${name}">${icon(ico, { size: 11 })}<span>${label}</span></button>`;
    box.innerHTML = `<div class="ws-space">${topHtml()}${sumHtml()}${notesHtml()}
      <div class="ws-sp-body${chart ? '' : ' ws-sp-nochart'}">${chart}
        <div class="ws-sp-side"><div class="ws-sp-list" role="listbox" aria-multiselectable="true" aria-label="${tab === 'tree' ? 'Biggest first' : TABS.find(x => x[0] === tab)[1]}">${list.map(rowHtml).join('')}</div>
        ${restHtml('smaller', t.smaller)}${restHtml('unlisted', t.unlisted)}</div></div>
      <div class="ws-sp-acts" role="group" aria-label="Ticked items" hidden><span class="ws-sp-acts-text" role="status"></span>
        ${act('sp-delete', 'trash-2', 'Move to Trash', ' ws-danger')}${act('sp-download', 'download', 'Download')}${act('sp-reveal', 'folder', 'Open in Files')}
        <button type="button" class="memory-toolbar-btn" data-act="sp-clear">Clear</button></div></div>`;
    if (!list.length && !t.smaller && !t.unlisted) {
      const empty = document.createElement('div');
      $('.ws-sp-list').replaceWith(empty);
      renderEmpty(empty, { icon: 'folder', className: 'todos-empty', text: tab === 'old' ? 'No file here is that old.' : 'No files here.' });
    }
    box.scrollTop = scroll;
    hover(null);
    syncTicks();
    const first = (focusPath && rowEl(focusPath)) || rowEls()[0];
    if (first) first.tabIndex = 0;
    if (focusSel) $(focusSel)?.focus({ preventScroll: true });
    else if (focused || document.activeElement === document.body) first?.focus({ preventScroll: true });
    host.onCount(`${list.length} item${list.length === 1 ? '' : 's'}${t.smaller ? ` and ${_n(t.smaller.count)} smaller` : ''}`);
  }

  function syncTicks() {
    for (const el of rowEls()) {
      const on = ticked.has(el.dataset.path);
      el.classList.toggle('selected', on);
      el.setAttribute('aria-selected', String(on));
      el.querySelector('input').checked = on;
    }
    const bar = $('.ws-sp-acts');
    if (!bar || moving) return;
    const list = tickedRows();
    bar.hidden = !list.length;
    bar.querySelector('.ws-sp-acts-text').textContent = `${list.length} ticked, ${_size(list.reduce((s, r) => s + r.size, 0))}`;
    const dot = list.some(r => r.hidden);
    bar.querySelector('[data-act="sp-download"]').hidden = dot;
    bar.querySelector('[data-act="sp-reveal"]').hidden = dot || list.length !== 1;
  }

  function tick(path) {
    const r = rowOf(path);
    if (!r) return;
    if (!canTick(r)) { if (r.hidden) hiddenToast(); else uiModule.showToast('These files are read-only'); syncTicks(); return; }
    if (ticked.has(path)) ticked.delete(path); else ticked.add(path);
    syncTicks();
  }

  function goIn(r) {
    if (r.hidden) { hiddenToast(); return; }
    if (r.unreadable) { uiModule.showToast('Outis may not read this folder'); return; }
    host.goTo(r.path);
  }
  function goUp() { if (S.path) host.goTo(_up(S.path)); }

  /** Light one item in list and chart, its figures in the middle; null = the whole folder. `seg` = only that segment. */
  function hover(n, { top = '', seg = -1 } = {}) {
    const box = host.box();
    box?.querySelectorAll('.ws-sp-hot').forEach(el => el.classList.remove('ws-sp-hot'));
    $('.ws-sp-chart')?.classList.toggle('ws-sp-dim', !!n && segs.some(s => s.top === top));
    if (n) {
      (rowEl(top) || $(`.ws-sp-rest[data-rest="${CSS.escape(top)}"]`))?.classList.add('ws-sp-hot');
      box?.querySelectorAll('[data-seg]').forEach((el) => {
        const i = Number(el.dataset.seg);
        if (seg < 0 ? segs[i].top === top : i === seg) el.classList.add('ws-sp-hot');
      });
    }
    const size = $('.ws-sp-mid-size');
    if (!size) return;
    size.textContent = _size((n || data.tree).size);
    $('.ws-sp-mid-sub').textContent = n ? _share(n.size, data.size) : (S.path ? 'Go up' : 'in all');
    const what = !n ? host.display(S.path) : n.path ? host.display(n.path) : `${nameOf(n)}, in ${host.display(n.parent ?? S.path)}`;
    $('.ws-sp-readout').textContent = n ? `${what} · ${_size(n.size)}${n.kind === 'folder' ? ` · ${_files(n.files)}` : ''}` : what;
  }

  function hoverFrom(target) {
    const seg = target.closest?.('[data-seg]');
    if (seg) { const i = Number(seg.dataset.seg); hover(segs[i].node, { top: segs[i].top, seg: i }); return; }
    const row = target.closest?.('.ws-sp-row');
    const path = row?.dataset.path;
    const rest = row?.dataset.rest;
    if (path) hover(rowOf(path), { top: path });
    else if (rest) hover({ kind: rest, ...data.tree[rest] }, { top: rest });
    else hover(null);
  }

  function menu(path) {
    const r = rowOf(path);
    if (!r) return [];
    const ic = (n) => icon(n, { size: 14 });
    const list = ticked.has(path) && ticked.size > 1 ? tickedRows() : [r];
    const dot = list.some(x => x.hidden);
    const one = list.length === 1;
    return [
      one && !dot && r.kind === 'folder' ? { label: 'Go in', icon: ic('chart-pie'), shortcut: 'Enter', action: () => goIn(r) } : null,
      one && !dot ? { label: 'Open in Files', icon: ic('folder'), action: () => host.reveal(r) } : null,
      { label: one ? 'Copy path' : `Copy ${list.length} paths`, icon: ic('link'), action: () => host.copyPath(list.map(x => x.path)) },
      dot ? null : { label: one ? 'Download' : `Download ${list.length}`, icon: ic('download'), action: () => host.download(list) },
      list.every(canTick) ? { separator: true } : null,
      list.every(canTick) ? { label: one ? 'Move to Trash' : `Move ${list.length} to Trash`, icon: ic('trash-2'), danger: true, shortcut: 'Del', action: () => remove(list) } : null,
    ].filter(Boolean);
  }

  async function remove(list) {
    if (!list.length || host.readOnly()) return;
    if (moving) { uiModule.showToast('Still moving the last items to the Trash'); return; }
    const total = _size(list.reduce((s, r) => s + r.size, 0));
    const bar = $('.ws-sp-acts');
    bar.hidden = false;
    bar.querySelectorAll('button').forEach((b) => { b.hidden = true; });
    bar.querySelector('.ws-sp-acts-text').textContent = `Moving ${total} to the Trash…${data.trash?.copies ? ' The files are copied there first, so a big folder can take minutes.' : ''}`;
    moving = true;
    const atLeast = list.some(r => r.partial || r.unreadable) ? 'at least ' : '';
    host.box()?.setAttribute('aria-busy', 'true');
    await host.remove(list.map(r => r.path), {
      size: atLeast + total,
      after: data.trash?.same_disk === false ? 'It is on the app\'s own disk until the Trash is emptied.' : 'The space is freed when the Trash is emptied.',
    });
    moving = false;
  }

  function setTab(next) {
    if (next === tab) return;
    tab = next;
    ticked.clear();
    host.box()?.querySelectorAll('[data-tab]').forEach((b) => {
      const on = b.dataset.tab === tab;
      b.classList.toggle('active', on); b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1;
    });
    host.box()?.querySelectorAll('.ws-sp-body, .ws-sp-acts').forEach((el) => { el.inert = true; });
    render();
  }

  function setMonths(v) {
    const next = clamp(Math.round(Number(v)) || 1, 1, MONTHS_MAX);
    const el = $('.ws-sp-months');
    if (el) el.value = String(next);
    if (next === months) return;
    months = next;
    ticked.clear();
    render();
  }

  function focusRow(el) {
    if (!el) return;
    for (const r of rowEls()) r.tabIndex = -1;
    el.tabIndex = 0;
    el.focus({ preventScroll: true });
    el.scrollIntoView({ block: 'nearest' });
  }

  function clickSeg(s) {
    const n = s.node;
    if (n.removable && s.depth === 1) focusRow(rowEl(n.path));
    else if (n.hidden) hiddenToast();
    else if (n.kind === 'folder') goIn(n);
    else if (s.depth === 1) { if (n.path) focusRow(rowEl(n.path)); } else host.goTo(n.path ? _up(n.path) : n.parent);
  }

  /** A click inside the view; true = handled. */
  function click(e) {
    const t = e.target;
    if (!data || !$('.ws-space')?.contains(t)) return false;
    const btn = t.closest('[data-act]');
    const row = t.closest('.ws-sp-row[data-path]');
    const seg = t.closest('[data-seg]');
    const acts = {
      'sp-tab': () => setTab(btn.dataset.tab),
      'sp-refresh': () => load({ fresh: true }),
      'sp-trash': () => import('../data/trash.js').then(m => m.openTrash(data.trash.source)),
      'sp-hidden': () => host.showHidden(),
      'sp-delete': () => remove(tickedRows()),
      'sp-download': () => host.download(tickedRows()),
      'sp-reveal': () => { const r = tickedRows()[0]; if (r) host.reveal(r); },
      'sp-clear': () => clear(),
      'sp-menu': () => {
        const r = btn.getBoundingClientRect();
        e.stopPropagation();
        openContextMenu(menu(row.dataset.path), { x: r.left, y: r.bottom, keyboard: true, returnFocus: btn });
      },
    };
    if (btn) acts[btn.dataset.act]?.();
    else if (t.closest('[data-hub]')) goUp();
    else if (seg) clickSeg(segs[Number(seg.dataset.seg)]);
    else if (row) {
      const r = rowOf(row.dataset.path);
      focusRow(row);
      if (t.closest('.ws-sp-tick') || e.ctrlKey || e.metaKey || r.kind !== 'folder' || r.removable) tick(r.path); else goIn(r);
    }
    return true;
  }

  /** A key inside the view; true = handled. */
  function key(e) {
    const t = e.target;
    const k = e.key;
    if (t.matches('.ws-sp-months')) {
      if (k === 'Enter') setMonths(t.value);
      return k === 'Enter';
    }
    if (e.altKey || !data) return false;
    if (t.dataset.tab && (k === 'ArrowLeft' || k === 'ArrowRight')) {
      const i = TABS.findIndex(x => x[0] === tab);
      setTab(TABS[(i + (k === 'ArrowRight' ? 1 : TABS.length - 1)) % TABS.length][0]);
      $(`[data-tab="${tab}"]`)?.focus();
      return true;
    }
    if (k === 'Backspace') { goUp(); return true; }
    const r = t.matches('.ws-sp-row[data-path]') ? rowOf(t.dataset.path) : null;
    if (!r) return false;
    const all = rowEls();
    const step = { ArrowDown: 1, ArrowUp: -1, PageDown: 10, PageUp: -10, Home: -all.length, End: all.length }[k];
    if (step) focusRow(all[clamp(all.indexOf(t) + step, 0, all.length - 1)]);
    else if (k === ' ') tick(r.path);
    else if (k === 'Enter') { if (r.kind === 'folder' && !r.removable) goIn(r); else tick(r.path); }
    else if (k === 'Delete' && canTick(r)) remove(ticked.has(r.path) ? tickedRows() : [r]);
    else return false;
    return true;
  }

  function change(e) {
    if (!e.target.matches('.ws-sp-months')) return false;
    setMonths(e.target.value);
    return true;
  }

  function clear() { ticked.clear(); syncTicks(); }

  function wire(el) {
    const track = (e) => { if (S.view === 'space' && data && !loading && $('.ws-space')?.contains(e.target)) hoverFrom(e.target); };
    el.addEventListener('pointerover', (e) => { if (e.pointerType !== 'touch') track(e); });
    el.addEventListener('focusin', track);
  }

  return {
    render, click, key, change, menu, wire, clear,
    stale: () => { dataKey = ''; },
    ticked: () => ticked.size,
  };
}
