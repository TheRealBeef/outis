import { walking, progressText, pluralOf } from './reviewWalk.js';
import { ABOUT_ICON } from './questions.js';
import { icon } from '../ui/widgets/icons.js';

const START_KINDS = new Set(['wiki_structure', 'wiki_review', 'memory_review', 'entity_review', 'rules_review', 'skill_review']);
const SVG = (name, size = 13) => icon(name, { size });
const ICON = {
  ...ABOUT_ICON,
  chevron: SVG('chevron-right', 10),
  check: SVG('check', 11),
  warn: SVG('triangle-alert'),
};
const STATUS_WORD = { new: 'new', renamed: 'renamed', moved: 'moved', merged: 'merged', emptied: 'emptied',
  trimmed: 'trimmed', moved_in: 'moved in', moved_out: 'moved out', unchanged: 'unchanged' };
const LEAVES = { merge: 'consolidated', compact: 'compacted', remove: 'removed' };
const SEARCH_MAX = 60;

let _esc = (s) => String(s ?? '');
let _pid = '';
let _rs = null;

export function setup({ esc, pid }) {
  _esc = esc;
  if (pid !== _pid) { _pid = pid; _rs = null; }
}

export const isStartKind = (run) => START_KINDS.has(run?.project_kind);
const _review = (run) => /_review$/.test(run?.project_kind || '');

// ── step indicator ──────────────────────────────────────────────

/** 1 Questions, 2 Proposal, 3 Start, 4 Restructuring, 5 Done (lead.py phases + the round). */
export function stepOf(run) {
  if (run.status === 'done') return 6;
  if (run.phase === 'working') return 4;
  if (run.phase === 'awaiting_start') {
    const block = run.start?.block;
    return block === 'questions' ? 1 : (block === 'revising' ? 2 : 3);
  }
  const open = (run.waiting || []).some(q => q.status === 'open' && q.scoping);
  return open || !run.questions_answered ? 1 : 2;
}

export function stepperHtml(run) {
  const review = _review(run);
  const labels = ['Questions', review ? 'Brief' : 'Proposal', 'Start', review ? 'Reviewing' : 'Restructuring', 'Done'];
  const hints = ['The lead asks what it can’t place', `The lead writes the ${review ? 'brief' : 'proposal'}`,
    `Your turn: check the ${review ? 'brief' : 'proposal'}, then Start`, 'Workers carry it out', 'Finished'];
  const cur = stepOf(run);
  if (run.phase === 'awaiting_start' && run.start?.block === 'questions') hints[0] = `Follow-up questions · round ${run.round || 2}`;
  if (run.phase === 'awaiting_start' && run.start?.block === 'revising') hints[1] = `The lead revises the ${review ? 'brief' : 'proposal'} after what you sent`;
  if (review && walking(run)) hints[3] = `Walking the ${pluralOf(run.review_walk)} with you: ${progressText(run.review_walk)}`;
  const ended = run.status !== 'active' && run.status !== 'done';
  const items = labels.map((label, i) => {
    const n = i + 1;
    const state = n < cur ? 'done' : (n === cur ? (ended ? 'stopped' : 'current') : 'todo');
    return `<li class="rs-step" data-state="${state}"${n === cur ? ' aria-current="step"' : ''}>
      <span class="rs-step-no">${state === 'done' ? ICON.check : n}</span><span class="rs-step-label">${label}</span></li>`;
  }).join('');
  const now = Math.min(cur, 5);
  return `<div class="rs-stepper" role="group" aria-label="Progress">
    <ol class="rs-steps">${items}</ol>
    <span class="project-muted rs-step-hint">Step ${now} of 5 · ${cur > 5 ? hints[4] : (ended ? `${labels[now - 1]}, stopped` : hints[now - 1])}</span></div>`;
}

// ── proposal panel ──────────────────────────────────────────────

const _key = (run) => `${run.id}:${run.brief?.revision || 0}:${run.brief?.at || ''}`;
export const hasProposal = (run) => !!(run?.brief?.proposal || run?.brief?.slice?.moves?.length || run?.brief?.slice?.merges?.length);
export const hasExclusions = () => !!(_rs && _rs.excl.size);
export const exclusionList = () => (_rs ? [..._rs.excl.values()] : []);
export function clearExclusions() { _rs?.excl.clear(); }

/** Placeholder the panel draws into (`mountPanel` after the HTML is in the page). */
export function panelHtml() { return '<div class="rs-panel" data-rs-panel></div>'; }

export async function mountPanel(root, run, api) {
  const el = root?.querySelector('[data-rs-panel]');
  if (!el) return;
  const key = _key(run);
  if (!_rs || _rs.key !== key) {
    _rs = { key, tree: null, error: '', loading: true, open: new Set(), excl: new Map(), q: '', side: 'proposed', unchanged: false };
  }
  _draw(el, run);
  if (_rs.tree || !_rs.loading || _rs.fetching) return;
  _rs.fetching = true;
  const mine = _rs;
  try { mine.tree = await api('GET', '/tree'); } catch (e) { mine.error = e?.message || 'Could not load the tree.'; }
  mine.loading = false; mine.fetching = false;
  if (_rs === mine) document.querySelectorAll('[data-rs-panel]').forEach(x => _draw(x, run));
}

function _countLine(t) {
  const c = t.counts || {};
  const bits = [`${c.moving || 0} page${c.moving === 1 ? '' : 's'} move`];
  if (c.merged) bits.push(`${c.merged} consolidated`);
  if (c.compacted) bits.push(`${c.compacted} compacted`);
  if (c.removed) bits.push(`${c.removed} removed`);
  if (c.rewritten) bits.push(`${c.rewritten} rewritten`);
  if (c.split) bits.push(`${c.split} split`);
  const fresh = (t.proposed || []).filter(r => r.status === 'new').length;
  if (fresh) bits.push(`${fresh} new folder${fresh === 1 ? '' : 's'}`);
  bits.push(`${c.folders_before || 0} → ${c.folders_after || 0} folders`);
  return bits.join(' · ');
}

function _draw(el, run) {
  const s = _rs;
  if (s.loading && !s.tree) { el.innerHTML = '<p class="project-muted">Working out the resulting tree…</p>'; return; }
  if (s.error) { el.innerHTML = `<p class="project-muted">${_esc(s.error)} <button type="button" class="project-strip-link" data-act="lead-rs-retry">Retry</button></p>`; return; }
  const t = s.tree || {};
  if (!t.pages) { el.innerHTML = ''; return; }
  const wait = run.status === 'active' && run.needs_start;
  el.innerHTML = `
    <div class="rs-summary"><span>${_esc(_countLine(t))}</span>${t.clipped_pages ? `<span class="project-muted"> · first ${t.pages.length} pages shown</span>` : ''}</div>
    ${_issuesHtml(t)}
    ${_instructionsHtml(t)}
    <div class="rs-bar">
      <input type="search" class="memory-search-input rs-search" placeholder="Where does a page go?" aria-label="Where does a page go?" value="${_esc(s.q)}" autocomplete="off">
      <div class="rs-side-switch" role="group" aria-label="Tree shown">
        <button type="button" class="memory-toolbar-btn${s.side === 'now' ? ' active' : ''}" data-act="lead-rs-side" data-side="now" aria-pressed="${s.side === 'now'}">Now</button>
        <button type="button" class="memory-toolbar-btn${s.side === 'proposed' ? ' active' : ''}" data-act="lead-rs-side" data-side="proposed" aria-pressed="${s.side === 'proposed'}">Proposed</button>
      </div>
    </div>
    <div class="rs-results"${s.q ? '' : ' hidden'}>${s.q ? _resultsHtml(t, s.q, wait) : ''}</div>
    <div class="rs-trees" data-side="${s.side}">
      <section class="rs-side rs-side-now"><h6 class="rs-side-head">Now</h6>${_treeHtml(t, 'now', wait)}</section>
      <section class="rs-side rs-side-proposed"><h6 class="rs-side-head">Proposed</h6>${_treeHtml(t, 'proposed', wait)}</section>
    </div>
    <div class="rs-folds">${_movesHtml(t, wait)}</div>
    ${wait ? `<div class="rs-send"><span class="project-muted rs-excl-count">${_exclText()}</span>
      <button type="button" class="memory-toolbar-btn project-primary" data-act="lead-rs-send" ${s.excl.size ? '' : 'disabled'}>Send changes</button></div>` : ''}`;
  s.folds = s.folds || new Set();
  el.querySelectorAll('details > summary').forEach(x => { if (s.folds.has(x.textContent.trim())) x.parentElement.open = true; });
  if (!el._foldWatch) {
    el._foldWatch = true;
    el.addEventListener('toggle', (e) => {
      const key = e.target.querySelector?.(':scope > summary')?.textContent.trim();
      if (key) { if (e.target.open) s.folds.add(key); else s.folds.delete(key); }
    }, true);
  }
  el.querySelector('.rs-search')?.addEventListener('input', (e) => {
    s.q = e.target.value;
    const box = el.querySelector('.rs-results');
    box.hidden = !s.q.trim();
    box.innerHTML = s.q.trim() ? _resultsHtml(t, s.q, wait) : '';
  });
}

function _exclText() {
  const n = _rs?.excl.size || 0;
  return n ? `${n} left out: send them so the lead revises the proposal (Start waits until then)` : 'Tick Exclude on a move, folder or page to leave it out.';
}

function _issuesHtml(t) {
  const list = t.issues || [];
  if (!list.length) return '';
  const row = (i) => {
    const paths = (i.paths || []).map(p => `<li><button type="button" class="project-strip-link" data-act="lead-q-open" data-path="${_esc(p)}" data-kind="page">${_esc(p)}</button></li>`).join('');
    const more = i.count > (i.paths || []).length ? `<li class="project-muted">and ${i.count - i.paths.length} more</li>` : '';
    return `<details class="rs-issue${i.blocking ? ' rs-issue-block' : ''}"${i.blocking ? ' open' : ''}><summary>${ICON.warn}<span>${_esc(i.text)}</span></summary>${paths ? `<ul class="lead-list rs-issue-paths">${paths}${more}</ul>` : ''}</details>`;
  };
  return `<div class="rs-issues" role="note">${list.map(row).join('')}</div>`;
}

function _instructionsHtml(t) {
  const list = t.instructions || [];
  if (!list.length) return '';
  return `<details class="rs-issue rs-instructions"><summary>${ICON.check}<span>Done when running: ${list.length} step${list.length === 1 ? '' : 's'} the workers carry out as written</span></summary><ul class="lead-list rs-issue-paths">${list.map(i => `<li>${_esc(i.text)}</li>`).join('')}</ul></details>`;
}

const _folderOf = (p) => (p.includes('/') ? p.slice(0, p.lastIndexOf('/')) : '');
const _title = (p) => p.split('/').pop().replace(/\.md$/i, '');
const _ex = (kind, item) => {
  const id = `${kind}:${item.from || item.path || item.into || ''}`;
  return { id, item: { kind, ...item } };
};

function _checkbox(kind, item, wait, label) {
  if (!wait) return '';
  const { id } = _ex(kind, item);
  const on = _rs.excl.has(id);
  return `<label class="rs-exclude" title="${_esc(label)}"><input type="checkbox" data-act="lead-rs-exclude" data-kind="${kind}" data-item="${_esc(JSON.stringify(item))}"${on ? ' checked' : ''}><span>Exclude</span></label>`;
}

const _changed = (p) => p.to !== p.from || p.how === 'remove' || p.rewrite != null || !!p.split?.length;
const _splitWord = (p) => `split: part to ${p.split.map(_title).join(', ')}`;

function _pageBox(p, wait) {
  if (p.how === 'remove') return _checkbox('remove', { path: p.from }, wait, 'Keep this page');
  if (p.to === p.from && p.rewrite != null) return _checkbox('rewrite', { path: p.from }, wait, 'Leave its text as it is');
  return p.to !== p.from ? _checkbox('page', { path: p.from }, wait, 'Leave this page where it is') : '';
}

function _pageRows(t, folder, side, wait, depth) {
  const here = (t.pages || []).filter(p => _folderOf(side === 'now' ? p.from : p.to) === folder
    && !(side === 'proposed' && p.how === 'remove'));
  if (!here.length) return `<li class="vault-tree-row rs-page-row project-muted" style="--depth:${depth}"><span class="vault-tree-chev"></span><span class="vault-tree-name">No pages here</span></li>`;
  return here.map(p => {
    const moved = _changed(p);
    const rw = p.rewrite != null ? ' · rewritten' : '';
    const where = !moved ? (p.unplaced ? 'no destination' : 'stays')
      : (p.to === p.from && p.split?.length ? _splitWord(p)
      : p.to === p.from && p.how !== 'remove' ? 'rewritten'
        : (side === 'now' ? `→ ${_dest(p)}${rw}`
          : `← ${_folderOf(p.from) || 'top level'}/${LEAVES[p.how] ? ` (${LEAVES[p.how]})` : ''}${rw}`));
    const flag = p.unplaced ? ' rs-unplaced' : (p.collision ? ' rs-collision' : (p.how === 'remove' ? ' rs-removed' : ''));
    return `<li class="vault-tree-row vault-tree-page rs-page-row${flag}" style="--depth:${depth}" data-path="${_esc(p.from)}">
      <span class="vault-tree-chev"></span>${ICON.page}<button type="button" class="vault-tree-name rs-page-open" data-act="lead-q-open" data-kind="page" data-path="${_esc(p.from)}" title="${_esc(p.from)}">${_esc(_title(side === 'now' ? p.from : p.to))}</button>
      <span class="vault-tree-sub rs-where${moved ? ' rs-where-moved' : ''}">${_esc(where)}</span>${_pageBox(p, wait)}</li>`;
  }).join('');
}

function _treeHtml(t, side, wait) {
  const rows = t[side] || [];
  const changed = new Set();
  for (const r of rows) {
    if (r.status === 'unchanged') continue;
    let f = r.path;
    changed.add(f);
    while (f.includes('/')) { f = f.slice(0, f.lastIndexOf('/')); changed.add(f); }
  }
  const hidden = rows.filter(r => !changed.has(r.path) && r.path);
  const out = [];
  for (const r of rows) {
    if (!_rs.unchanged && !changed.has(r.path) && r.path) continue;
    const depth = r.path ? r.path.split('/').length - 1 : 0;
    const key = `${side}:${r.path}`;
    const open = _rs.open.has(key);
    const name = r.path ? r.path.split('/').pop() : 'Top level';
    const arrow = side === 'now' && r.to ? ` → ${r.to}/` : (side === 'proposed' && r.source ? ` ← ${r.source}/` : '');
    const delta = (r.moved_in ? ` +${r.moved_in}` : '') + (r.moved_out ? ` −${r.moved_out}` : '');
    const chip = r.status !== 'unchanged' ? `<span class="project-badge rs-chip" data-status="${_esc(r.status)}">${STATUS_WORD[r.status] || _esc(r.status)}</span>` : '';
    const ex = side === 'now' && r.path && r.status !== 'unchanged' ? _checkbox('folder', { path: r.path }, wait, 'Leave this folder as it is') : '';
    out.push(`<li class="vault-tree-row vault-tree-folder rs-folder${open ? ' open' : ''}" style="--depth:${depth}" data-status="${_esc(r.status)}">
      <button type="button" class="rs-folder-btn" data-act="lead-rs-folder" data-key="${_esc(key)}" aria-expanded="${open}" title="${_esc(`${r.pages} page(s) here, ${r.total} with subfolders`)}">
        <span class="vault-tree-chev">${ICON.chevron}</span>${ICON.folder}<span class="vault-tree-name">${_esc(name)}</span>
        <span class="vault-tree-sub rs-arrow">${_esc(arrow)}</span><span class="rs-count">${r.path ? r.total : r.pages}${_esc(delta)}</span></button>${chip}${ex}</li>`);
    if (open) out.push(_pageRows(t, r.path, side, wait, depth + 1));
  }
  if (hidden.length) {
    out.push(`<li class="rs-unchanged-row"><button type="button" class="project-strip-link" data-act="lead-rs-unchanged">${_rs.unchanged ? 'Hide' : 'Show'} ${hidden.length} unchanged folder${hidden.length === 1 ? '' : 's'}</button></li>`);
  }
  return `<ul class="vault-tree rs-tree" role="tree">${out.join('') || '<li class="project-muted">No folders</li>'}</ul>`;
}

/** "Home/" (same name), "Home/New name" (renamed), "consolidated into Kitchen basics", "Trash". */
function _dest(p) {
  if (p.how === 'remove') return 'Trash';
  if (LEAVES[p.how]) return `${LEAVES[p.how]} into ${p.to.replace(/\.md$/i, '')}`;
  const f = _folderOf(p.to);
  return _title(p.to) === _title(p.from) ? `${f || 'top level'}/` : p.to.replace(/\.md$/i, '');
}

function _resultsHtml(t, q, wait) {
  const n = q.trim().toLowerCase();
  const hits = (t.pages || []).filter(p => p.from.toLowerCase().includes(n) || p.to.toLowerCase().includes(n));
  if (!hits.length) return '<p class="project-muted">No page matches.</p>';
  const rows = hits.slice(0, SEARCH_MAX).map(p => {
    const moved = _changed(p);
    return `<li class="vault-tree-row vault-tree-page rs-page-row${p.unplaced ? ' rs-unplaced' : ''}">${ICON.page}
      <button type="button" class="vault-tree-name rs-page-open" data-act="lead-q-open" data-kind="page" data-path="${_esc(p.from)}" title="${_esc(p.from)}">${_esc(_title(p.from))}</button>
      <span class="vault-tree-sub rs-where${moved ? ' rs-where-moved' : ''}">${_esc(_folderOf(p.from) || 'top level')}/ ${moved ? (p.to === p.from && p.split?.length ? `· ${_esc(_splitWord(p))}` : p.to === p.from && p.how !== 'remove' ? '· rewritten' : `→ ${_esc(_dest(p))}${p.rewrite != null ? ' · rewritten' : ''}`) : (p.unplaced ? '· no destination' : '· stays')}</span>
      ${_pageBox(p, wait)}</li>`;
  }).join('');
  return `<ul class="vault-tree rs-tree">${rows}</ul>${hits.length > SEARCH_MAX ? `<p class="project-muted">${hits.length - SEARCH_MAX} more: narrow the search.</p>` : ''}`;
}

function _movesHtml(t, wait) {
  const moves = (t.moves || []).map(m => `<li class="rs-move" data-status="${_esc(m.status)}"><span class="rs-move-text">${_esc(m.from)} → ${_esc(m.to)}</span>
    <span class="project-muted">${m.kind === 'folder' ? 'folder' : (m.kind === 'page' ? 'page' : '')}${m.pages > 1 ? ` · ${m.pages} pages` : ''}${m.status !== 'ok' ? ` · ${_esc(m.status)}` : ''}</span>${_checkbox('move', { from: m.from, to: m.to }, wait, 'Drop this move')}</li>`).join('');
  const why = (m) => (m.why ? `<span class="project-muted">${_esc(m.why)}</span>` : '');
  const group = (m, kind, label) => {
    const from = [...(m.pages || []), ...(m.split ? [m.into] : [])];
    const to = [m.into, ...(m.also || [])];
    return `<li class="rs-move" data-status="${_esc(m.status || 'ok')}"><span class="rs-move-text">${from.map(_esc).join(' + ')} → ${to.map(_esc).join(' + ')}</span>${why(m)}${_checkbox(kind, { into: m.into }, wait, label)}</li>`;
  };
  const merges = (t.merges || []).map(m => group(m, 'merge', 'Keep these pages separate')).join('');
  const compacts = (t.compacts || []).map(m => group(m, 'compact', 'Keep these pages as they are')).join('');
  const removes = (t.removes || []).flatMap(m => (m.pages || []).map(pg => `<li class="rs-move"><span class="rs-move-text">${_esc(pg)}</span>${why(m)}${_checkbox('remove', { path: pg }, wait, 'Keep this page')}</li>`)).join('');
  const rewrites = (t.rewrites || []).filter(m => m.status === 'ok').map(m => `<li class="rs-move"><span class="rs-move-text">${_esc(m.page)}</span>${why(m)}${_checkbox('rewrite', { path: m.page }, wait, 'Leave its text as it is')}</li>`).join('');
  const fold = (label, n, body, hint = '') => (n ? `<details class="rs-fold"><summary><span class="project-field-label">${label} (${n})</span>${hint ? ` <span class="project-muted">${hint}</span>` : ''}</summary><ul class="lead-list rs-moves">${body}</ul></details>` : '');
  const nRemoved = (t.removes || []).reduce((n, m) => n + (m.pages || []).length, 0);
  return fold('Moves', (t.moves || []).length, moves)
    + fold('Consolidations', (t.merges || []).length, merges, 'rewritten by subject into the page(s) named; every fact kept, or the write is refused')
    + fold('Compactions', (t.compacts || []).length, compacts, 'key points kept on the page named; the full page goes to Trash')
    + fold('Removals', nRemoved, removes, 'to Trash (restorable)')
    + fold('Rewrites', (t.rewrites || []).filter(m => m.status === 'ok').length, rewrites, 'same facts, clearer page');
}

/** Sync the Start buttons with unsent exclusions (Start waits until they are sent). */
export function syncStart(root) {
  const block = hasExclusions();
  root?.querySelectorAll('[data-act="lead-start"]').forEach(b => {
    b.disabled = block;
    b.title = block ? 'Send your changes first: the lead revises the proposal' : 'The lead plans the work section by section and runs it in worker chats; each change is undoable in Activity';
  });
}

/** `lead-rs-*` / `lead-q-open` acts; true when handled. ``post(body)`` sends a Change. */
export async function onAct(act, btn, { root, run, api, openPath, post }) {
  if (act === 'lead-q-open') { openPath(btn.dataset.path, btn.dataset.kind); return true; }
  if (!_rs) return act.startsWith('lead-rs-');
  const redraw = () => root.querySelectorAll('[data-rs-panel]').forEach(x => _draw(x, run));
  if (act === 'lead-rs-folder') {
    const k = btn.dataset.key;
    if (_rs.open.has(k)) _rs.open.delete(k); else _rs.open.add(k);
    redraw();
  } else if (act === 'lead-rs-side') { _rs.side = btn.dataset.side; redraw(); }
  else if (act === 'lead-rs-unchanged') { _rs.unchanged = !_rs.unchanged; redraw(); }
  else if (act === 'lead-rs-retry') { _rs.error = ''; _rs.loading = true; _rs.tree = null; await mountPanel(root, run, api); }
  else if (act === 'lead-rs-exclude') {
    let item = {};
    try { item = JSON.parse(btn.dataset.item || '{}'); } catch (_) { /* bad data */ }
    const { id, item: full } = _ex(btn.dataset.kind, item);
    if (btn.checked) _rs.excl.set(id, full); else _rs.excl.delete(id);
    root.querySelectorAll(`[data-act="lead-rs-exclude"][data-kind="${CSS.escape(btn.dataset.kind)}"]`).forEach(b => {
      if (b !== btn && b.dataset.item === btn.dataset.item) b.checked = btn.checked;
    });
    root.querySelectorAll('.rs-excl-count').forEach(x => { x.textContent = _exclText(); });
    root.querySelectorAll('[data-act="lead-rs-send"]').forEach(b => { b.disabled = !_rs.excl.size; });
    syncStart(root);
  } else if (act === 'lead-rs-send') {
    if (!_rs.excl.size) return true;
    await post({ message: '', exclude: [..._rs.excl.values()] });
    _rs.excl.clear();
    redraw();
    syncStart(root);
  } else return false;
  return true;
}

export default { setup, isStartKind, stepperHtml, panelHtml, mountPanel, onAct, syncStart, hasProposal, hasExclusions };
