import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { safeUrl, WEB } from '../ui/widgets/safeUrl.js';
import { apiJson } from '../ui/boot/http.js';
import { renderLoading, renderError, errorText } from '../ui/widgets/panelStates.js';
import { renderEmpty } from '../ui/widgets/libraryChrome.js';
import { openContextMenu } from '../ui/widgets/contextMenu.js';
import { relTime } from '../ui/widgets/relTime.js';
import { fmtDate, localDay } from '../ui/widgets/fmtTime.js';
import Storage from '../ui/boot/storage.js';
import { picHtml } from '../ui/widgets/picPreview.js';
import { mountSessionButton } from '../machines/ccButton.js';
import { ciChip, milestoneChip } from './forgeBits.js';
import { mountCardMachines } from '../machines/projectMachines.js';
import {
  SIZE_ORDER, SORTS, STATUSES, GROUPS, STATUS_WORDS, DEFAULT_PREFS, cleanPrefs, filterRows, sortRows, splitBoard, groupRows, optionsOf,
  LAYOUTS, SHADES, SHADE_WORDS, shadeOf, sparkSvg, statusOf, sectionsOf, sectionWord, tagsOf, pinned, placeOf, categoryOf, categoryLabel, activeFilters, initials,
} from './boardFilters.js';
import { loadCategories, categoryOptions } from './spot.js';
import { openListReview, reviewPicked } from './reviewStart.js';
import { glanceHtml, fillGlance, openPic } from './glance.js';
import { draftOf, saveDraft } from '../chat/drafts.js';

export { SIZE_ORDER, SORTS };
const API = '/api/projects';
const PREFS_KEY = 'outis-project-board-view';
const ITEM = '.project-card, .project-list-row, .project-tile';
const VIEWS_URL = '/api/prefs/project_board_views';
export const SIZE_WORDS = { S: 'Small: hours left', M: 'Medium: days left', L: 'Large: a week or more', XL: 'Extra large: many weeks' };
export const SIZE_SHORT = { S: 'hours', M: 'days', L: 'a week+', XL: 'weeks' };
const GOAL_WORDS = { needs_you: 'waiting for you' };
const FOLDS = { done: 'Done', archived: 'Archived' };

const B = { data: null, error: null, seq: 0, editing: null, refreshing: new Set(), host: null, ctx: null, views: null, qTimer: 0, filtersOpen: false,
  selecting: false, selected: new Set(), cats: null, expanded: new Set() };

const _i = (name, size = 12) => icon(name, { size });

export function boardPrefs() { return cleanPrefs(Storage.getJSON(PREFS_KEY, {}) || {}); }
function _savePrefs(patch) { Storage.setJSON(PREFS_KEY, { ...boardPrefs(), ...patch }); }


/** Machines named on any card, sorted. */
export function machinesOf(rows) { return optionsOf(rows).machines; }

/** Rows that pass the filters (status aside), pinned first, sorted. */
export function filterSort(rows, prefs) { const p = cleanPrefs(prefs); return sortRows(filterRows(rows, p), p.sort); }

/** {open, done, total, pct} of a card's tasks (linked + synced issues, counted once). */
export function workOf(r) {
  const open = r.board?.tasks?.open || 0;
  const done = r.board?.tasks?.done || 0;
  const total = open + done;
  return { open, done, total, pct: total ? Math.round((done / total) * 100) : 0 };
}

const _words = () => B.data?.board?.section_words || {};
const _meta = () => B.data?.board || {};


async function _load() {
  const seq = ++B.seq;
  try {
    const data = await apiJson(`${API}?status=all&board=1`, { fallback: "Couldn't load the board" });
    if (seq !== B.seq) return;
    B.data = { ...data, projects: data.projects.filter(p => !p.nav.topic && !p.one_off) };
    B.error = null;
    B.refreshing = new Set(data.board?.refreshing || []);
  } catch (e) {
    if (seq !== B.seq) return;
    B.error = e;
  }
}

async function _loadViews() {
  try {
    const r = await apiJson(VIEWS_URL);
    B.views = Array.isArray(r?.value) ? r.value : [];
  } catch (_) { B.views = B.views || []; }
}

/** Draw the board into `host` (the window's main column). `ctx`: {shown(), open(pid), newProject(), onRetry()};
 * `shown()` = the board is the window's view (the main column is shared with the project view). */
export async function renderBoard(host, ctx) {
  B.host = host; B.ctx = ctx;
  if (!B.data) renderLoading(host, 'Loading the board…');
  else _draw();
  await Promise.all([_load(), B.views ? null : _loadViews()]);
  if (B.host === host) _draw();
}

/** Live ping / outside change: reload and redraw when shown (an open card editor stays). */
export async function refreshBoard(pids = []) {
  if (!boardShown()) return;
  for (const pid of pids) B.refreshing.delete(pid);
  await _load();
  if (!B.editing) _draw();
}

export function boardShown() { return !!B.host?.isConnected && !!B.ctx?.shown(); }


function _chip(attrs, label, active, title = '') {
  return `<button type="button" class="memory-cat-chip project-board-chip${active ? ' active' : ''}" ${attrs}${title ? ` title="${esc(title)}"` : ''} aria-pressed="${active}">${label}</button>`;
}

function _select(key, label, opts, value, allLabel) {
  if (!opts.length && !value) return '';
  const all = allLabel == null ? '' : `<option value="">${esc(allLabel)}</option>`;
  const known = opts.some(([v]) => v === value);
  const extra = value && !known ? `<option value="${esc(value)}" selected>${esc(value)}</option>` : '';
  return `<label class="project-board-sel${value && allLabel != null ? ' is-set' : ''}"><span class="project-muted">${esc(label)}</span><select class="memory-sort-select" data-board-f="${key}" aria-label="${esc(label)}">${all}${opts.map(([v, l]) => `<option value="${esc(v)}"${v === value ? ' selected' : ''}>${esc(l)}</option>`).join('')}${extra}</select></label>`;
}

function _sameView(v, p) {
  const a = _prefsOf(v, p);
  return Object.keys(DEFAULT_PREFS).every(k => a[k] === p[k]);
}

/** Prefs a saved view sets; what it does not name stays as in `p`. */
function _prefsOf(v, p) {
  return cleanPrefs({ ...v.filters, group: v.group, sort: v.sort || p.sort, layout: v.layout || p.layout, detail: v.detail || p.detail, shade: p.shade, pictures: v.pictures });
}

const _cleared = ({ sort, group, layout, detail, shade, pictures }) => ({ ...DEFAULT_PREFS, sort, group, layout, detail, shade, pictures });

function _viewOf(p) { return (B.views || []).find(v => _sameView(v, p)) || null; }

function _toolbar(rows, prefs, staleDays) {
  if (!rows.length) {
    return `<div class="todos-toolbar project-head project-board-head"><h5 class="todos-view-title project-title">Board</h5>
      <button type="button" class="btn btn-primary btn-sm project-new-chat" data-board="new" title="New project">${_i('plus')}<span>New project</span></button></div>`;
  }
  const o = optionsOf(rows, _words());
  const words = _words();
  const sizes = Object.keys(SIZE_WORDS);
  const view = _viewOf(prefs);
  const nSet = activeFilters(prefs);
  const types = [...o.sections.map(s => [s, sectionWord(s, words)]), ['general', 'General (no sections)']];
  const n = B.selected.size;
  return `
    <div class="todos-toolbar project-head project-board-head">
      <label class="todos-search project-board-search${prefs.q ? ' has-q' : ''}">${_i('search', 12)}<input type="search" class="project-board-q" value="${esc(prefs.q)}" placeholder="Search names, summaries, tags" aria-label="Search projects" autocomplete="off"></label>
      <button type="button" class="memory-toolbar-btn project-board-filters-btn${nSet ? ' active' : ''}" data-board="filters" aria-expanded="${!!B.filtersOpen}" title="Filters, grouping and sort">${_i('sliders-horizontal')}<span>Filters${nSet ? ` (${nSet})` : ''}</span></button>
      <button type="button" class="memory-toolbar-btn project-board-views${view ? ' active' : ''}" data-board="views" aria-haspopup="menu" title="Saved views: filters, grouping, sort and layout under a name">${_i('layers')}<span>${view ? esc(view.name) : 'Views'}</span>${_i('chevron-down', 11)}</button>
      <span class="project-board-group" role="group" aria-label="Layout">${LAYOUTS.map(([k, label, ic]) => _chip(`data-board="set" data-k="layout" data-v="${k}"`, _i(ic, 13), prefs.layout === k, `${label} (layout)`)).join('')}</span>
      ${prefs.layout === 'cards' ? _chip(`data-board="set" data-k="detail" data-v="${prefs.detail === 'detailed' ? 'simple' : 'detailed'}"`, 'Detailed', prefs.detail === 'detailed', 'More on every card; which facts: Settings > Library & Wiki > Projects') : ''}
      ${prefs.layout === 'wall' ? _chip('data-board="pictures"', 'Pictures', prefs.pictures, 'Larger tiles with picture and name') : ''}
      <button type="button" class="memory-toolbar-btn project-board-select${B.selecting ? ' active' : ''}" data-board="select" aria-pressed="${B.selecting}" title="Pick cards to move them to a category or review them">${_i('square-check-big')}<span>Select</span></button>
      <button type="button" class="memory-toolbar-btn" data-board="review" title="Go through your projects one at a time: fix the card, answer a question or two, next">${_i('circle-check')}<span>Review…</span></button>
      <button type="button" class="memory-toolbar-btn" data-board="refresh-all" title="Ask the agent to rewrite cards that are missing or older than their project's last activity (yours are kept)">${_i('sparkles')}<span>Refresh summaries</span></button>
      <button type="button" class="btn btn-primary btn-sm project-new-chat" data-board="new" title="New project">${_i('plus')}<span>New project</span></button>
    </div>
    ${B.selecting ? `<div class="project-board-selbar" role="toolbar" aria-label="Selected cards">
      <span class="project-muted">${n ? `${n} selected` : 'Click cards to select them'}</span>
      <button type="button" class="memory-toolbar-btn" data-board="move-cat"${n ? '' : ' disabled'}>${_i('folder-input')}<span>Move to category…</span></button>
      <button type="button" class="memory-toolbar-btn" data-board="review-picked"${n ? '' : ' disabled'}>${_i('circle-check')}<span>Review picked</span></button>
      <button type="button" class="memory-toolbar-btn" data-board="select-done">${_i('x', 11)}<span>Done</span></button>
    </div>` : ''}
    <div class="project-board-filters${B.filtersOpen ? ' is-open' : ''}" role="toolbar" aria-label="Filter, group and sort">
      ${_select('status', 'Status', STATUSES, prefs.status, null)}
      ${_select('type', 'Type', types, prefs.type, 'Any')}
      ${_select('category', 'Category', o.categories.map(c => [c, _catLabel(c)]), prefs.category, 'Any')}
      ${_select('place', 'Place', o.places.map(c => [c, c]), prefs.place, 'Any')}
      ${_select('tag', 'Tag', o.tags.map(c => [c, c]), prefs.tag, 'Any')}
      ${o.machines.length ? `<span class="project-board-group" role="group" aria-label="Machine">${o.machines.map(m => _chip(`data-board="machine" data-v="${esc(m)}"`, `${_i('hard-drive', 11)}<span>${esc(m)}</span>`, prefs.machine === m, `Only projects on ${m}`)).join('')}</span>` : ''}
      <span class="project-board-group" role="group" aria-label="Size">${sizes.map(s => _chip(`data-board="size" data-v="${s}"`, s, prefs.size === s, SIZE_WORDS[s])).join('')}</span>
      ${_chip('data-board="stale"', `${_i('clock', 11)}<span>Stale</span>`, prefs.stale, `No progress for ${staleDays} days or more (no activity, where none was marked)`)}
      ${_chip('data-board="waiting"', `${_i('hourglass', 11)}<span>Waiting</span>`, prefs.waiting, 'Only projects that wait on someone or something')}
      ${nSet ? `<button type="button" class="memory-toolbar-btn project-board-clear" data-board="clear" title="Back to open projects, no filters">${_i('x', 11)}<span>Clear</span></button>` : ''}
      <span class="project-board-order">
        ${_select('group', 'Group', GROUPS, prefs.group, null)}
        <label class="project-board-sort"><span class="project-muted">Sort</span><select class="memory-sort-select" data-board="sort" aria-label="Sort cards">${SORTS.map(([k, label]) => `<option value="${k}"${prefs.sort === k ? ' selected' : ''}>${label}</option>`).join('')}</select></label>
      </span>
    </div>`;
}

/** Talk and progress in one line: the weekly bars, the last progress at their end. */
function _barsHtml(r, writable = false) {
  const last = r.last_activity ? `Last activity ${fmtDate(r.last_activity, { year: true })}.` : '';
  return `<span class="project-card-weeks">${sparkSvg(r.nav.activity, r.nav.progress, { last })}${progressHtml(r.progress, { stale: r.board?.stale, writable, name: r.name })}</span>`;
}

function _goalHtml(goal) {
  if (!goal) return '';
  const look = goal.look || '';
  const word = GOAL_WORDS[look] || look;
  const state = look === 'running' ? 'running' : look === 'paused' ? 'paused' : '';
  return `<span class="project-badge run-badge${look === 'needs_you' ? ' project-badge-warn' : ''}"${state ? ` data-state="${state}"` : ''} title="Goal of a chat in this project: ${esc(word)}">Goal ${esc(word)}</span>`;
}

export function whereHtml(r) {
  const where = r.code_summary?.where || [];
  if (!where.length) return '';
  return `<div class="project-card-where" aria-label="Where it lives">${where.map(w => {
    const cc = w.claude_code && w.tmux_session;
    return `<span class="project-badge project-card-place" data-machine="${esc(w.machine)}" data-path="${esc(w.path)}" title="${esc(`${w.machine} (${w.role}): ${w.path}`)}"><span>${esc(w.machine)}</span><span class="project-card-role">${esc(w.role)}</span>${cc ? `<span class="project-card-cc" data-machine="${esc(w.machine)}" data-session="${esc(w.tmux_session)}" data-loc="${esc(w.id)}" title="Claude Code"></span>` : ''}</span>`;
  }).join('')}</div>`;
}

function _metaHtml(r, prefs) {
  const words = _words();
  const bits = [];
  const st = statusOf(r);
  if (st === 'paused' || st === 'done') bits.push(`<span class="project-badge project-card-status" data-status="${st}">${st === 'paused' ? 'Paused' : 'Done'}</span>`);
  for (const s of sectionsOf(r)) bits.push(`<button type="button" class="project-badge project-card-type" data-board="pick" data-k="type" data-v="${esc(s)}" title="Only projects with ${esc(sectionWord(s, words))}">${esc(sectionWord(s, words))}</button>`);
  if (categoryOf(r) && prefs.group !== 'category') bits.push(`<button type="button" class="project-card-meta" data-board="pick" data-k="category" data-v="${esc(categoryOf(r))}" title="Only projects in ${esc(_catLabel(categoryOf(r)))}">${_i('folder', 11)}<span>${esc(_catLabel(categoryOf(r)))}</span></button>`);
  if (placeOf(r)) bits.push(`<button type="button" class="project-card-meta" data-board="pick" data-k="place" data-v="${esc(placeOf(r))}" title="Only projects at ${esc(placeOf(r))}">${_i('map-pin', 11)}<span>${esc(placeOf(r))}</span></button>`);
  for (const t of tagsOf(r)) bits.push(`<button type="button" class="project-card-tag" data-board="pick" data-k="tag" data-v="${esc(t)}" title="Only projects tagged ${esc(t)}">#${esc(t)}</button>`);
  return bits.length ? `<div class="project-card-meta-row">${bits.join('')}</div>` : '';
}

function _factsHtml(r) {
  if (!r.facts?.length) return '';
  return `<dl class="project-card-facts">${r.facts.map(f => {
    const text = `<span${f.warn ? ' class="is-warn"' : ''}>${esc(f.text)}</span>`;
    return `<dt>${esc(f.label)}</dt><dd title="${esc(f.text)}">${f.image ? picHtml({ url: f.image, width: f.width, height: f.height }, { max: PIC_FACT, cls: 'project-card-pic project-card-fact-pic' }) : ''}${f.url && safeUrl(f.url, WEB) ? `<a href="${esc(safeUrl(f.url, WEB))}" target="_blank" rel="noopener noreferrer">${text}</a>` : text}</dd>`;
  }).join('')}</dl>`;
}

export function linksHtml(r) {
  const links = r.nav?.links || [];
  if (!links.length) return '';
  const shown = links.slice(0, 4);
  const more = links.length - shown.length;
  const arrow = { out: 'arrow-right', in: 'arrow-left', both: 'arrow-left-right' };
  return `<div class="project-card-links" aria-label="Linked">${_i('link', 11)}${shown.map(l => `<button type="button" class="project-card-link" data-board="link" data-kind="${esc(l.kind)}" data-v="${esc(l.id)}" title="${esc(`${l.kind === 'project' ? 'Project' : 'Entity'}: ${l.name}${l.note ? ` (${l.note})` : ''}`)}">${l.kind === 'project' ? _i(arrow[l.dir] || 'link', 10) : _i('user-round', 10)}<span>${esc(l.name)}</span></button>`).join('')}${more > 0 ? `<span class="project-muted">+${more}</span>` : ''}</div>`;
}

function _cardHtml(r, staleDays, prefs) {
  const open = B.expanded.has(r.id);
  const full = prefs.detail === 'detailed' || open;
  const cs = r.code_summary || {};
  const s = cs.summary || {};
  const b = r.board || {};
  const work = workOf(r);
  const archived = r.status === 'archived';
  const busy = B.refreshing.has(r.id);
  const repo = cs.repo?.full_name ? cs.repo : null;
  const iss = b.issues;
  const pin = pinned(r);
  const left = work.total
    ? `<span>${work.open ? `${work.open} left` : 'All done'}</span><span class="project-muted">· ${work.done} of ${work.total} done</span>`
    : '<span class="project-muted">No tasks yet</span>';
  const issues = iss && iss.open != null ? `<span class="project-muted" title="Open issues on the forge (tasks in the synced list)">· ${iss.open} issue${iss.open === 1 ? '' : 's'}</span>` : '';
  const tldr = s.tldr
    ? `<p class="project-card-tldr${full ? ' is-full' : ''}"${s.by === 'user' ? ' data-by="user"' : ''}>${esc(s.tldr)}</p>`
    : `<p class="project-card-tldr project-muted">${busy ? 'The agent is writing a summary…' : 'No summary yet.'}</p>`;
  const next = b.next ? `<div class="project-card-next" title="${b.next.kind === 'step' ? "Current step of its plan" : 'Next open task'}">${_i(b.next.kind === 'step' ? 'list-checks' : 'circle-dot', 12)}<span>${esc(b.next.text)}</span></div>` : '';
  const sizeChip = s.size ? `<span class="project-badge project-card-size" title="${esc(s.size_reason ? `${SIZE_WORDS[s.size]}. ${s.size_reason}` : SIZE_WORDS[s.size])}">${esc(s.size)}</span>` : '';
  const editBtn = archived ? '' : `<button type="button" class="todo-icon-btn project-card-edit" data-board="edit" title="Edit the summary, picture, size, priority, target date and tags" aria-label="Edit the summary of ${esc(r.name)}">${_i('square-pen', 12)}</button>`;
  const pinBtn = `<button type="button" class="todo-icon-btn project-card-pin${pin ? ' is-on' : ''}" data-board="pin" aria-pressed="${pin}" title="${pin ? 'Unpin' : 'Pin to the top'}" aria-label="${pin ? 'Unpin' : 'Pin'} ${esc(r.name)}">${_i('pin', 12)}</button>`;
  const xpBtn = prefs.detail === 'detailed' ? '' : `<button type="button" class="todo-icon-btn project-card-expand" data-board="expand" aria-expanded="${open}" title="${open ? 'Show less' : 'Show more'}" aria-label="${open ? 'Less' : 'More'} about ${esc(r.name)}">${_i(open ? 'chevron-up' : 'chevron-down', 12)}</button>`;
  const sel = B.selecting && !archived;
  const picked = sel && B.selected.has(r.id);
  return `
    <article class="project-card${archived ? ' is-archived' : ''}${b.stale ? ' is-stale' : ''}${busy ? ' is-refreshing' : ''}${pin ? ' is-pinned' : ''}${picked ? ' is-selected' : ''}" data-id="${esc(r.id)}" data-pic-owner tabindex="0" aria-label="${esc(r.name)}"${sel ? ` aria-selected="${picked}"` : ''}>
      <header class="project-card-head">
        ${sel ? `<input type="checkbox" class="project-card-check" data-board="pick-card"${picked ? ' checked' : ''} aria-label="Select ${esc(r.name)}">` : ''}
        <h6 class="project-card-name">${esc(r.name)}</h6>
        ${priorityHtml(r)}${sizeChip}${sel ? '' : pinBtn + editBtn}${xpBtn}
      </header>
      ${_metaHtml(r, prefs)}
      ${B.editing === r.id ? _editHtml(r, { board: true }) : _aboutHtml(r, tldr)}
      <div class="project-card-work">
        ${work.total ? `<span class="plan-progress-bar project-card-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${work.pct}" aria-label="${work.done} of ${work.total} done"><span class="plan-progress-fill" style="width:${work.pct}%"></span></span>` : ''}
        <div class="project-card-count">${left}${issues}</div>
      </div>
      ${next}
      ${waitingHtml(r)}
      ${whereHtml(r)}
      ${full ? _factsHtml(r) + linksHtml(r) : ''}
      <footer class="project-card-foot">
        ${_barsHtml(r, !archived)}${targetHtml(r)}${_goalHtml(b.goal)}${(b.ci || b.milestone) && !full ? '<span class="project-card-forge-slot"></span>' : ''}
        ${repo && full ? `<a class="project-card-repo" href="${esc(repo.url || '#')}" target="_blank" rel="noopener noreferrer" title="Open ${esc(repo.full_name)} on the forge">${_i('git-branch', 11)}<span>${esc(repo.full_name)}</span></a>` : ''}
      </footer>
    </article>`;
}

function _editHtml(r, { board = false } = {}) {
  const s = r.code_summary?.summary || {};
  const opts = ['', ...Object.keys(SIZE_WORDS)].map(k => `<option value="${k}"${(s.size || '') === k ? ' selected' : ''}>${k ? `${k} · ${SIZE_SHORT[k]}` : 'No size'}</option>`).join('');
  const extra = board ? `
      <label class="project-field-label">Tags <span class="project-muted">(comma between)</span>
        <input class="styled-prompt-input project-textarea" data-f="tags" value="${esc(tagsOf(r).join(', '))}" maxlength="400"></label>
      <label class="project-field-label">Category <span class="project-muted">(its wiki folder moves)</span>
        <select class="memory-sort-select" data-f="category">${categoryOptions(B.cats, categoryOf(r))}</select></label>` : '';
  return `
    <div class="project-card-form" data-board-form="${esc(r.id)}">
      <textarea class="styled-prompt-input project-textarea" data-f="tldr" rows="3" maxlength="400" aria-label="Summary" placeholder="What it is and where it stands">${esc(s.tldr || '')}</textarea>
      <div class="project-repo-row">
        <select class="memory-sort-select" data-f="size" aria-label="Size">${opts}</select>
        <input class="styled-prompt-input project-textarea" data-f="reason" value="${esc(s.size_reason || '')}" maxlength="500" placeholder="Why this size" aria-label="Why this size">
      </div>
      <div class="project-repo-row project-card-marks">
        <select class="memory-sort-select" data-f="priority" aria-label="Priority">${Object.entries(PRIORITIES).map(([k, l]) => `<option value="${k}"${(r.priority || 'none') === k ? ' selected' : ''}>${l}</option>`).join('')}</select>
        <label class="project-field-label">Target <input type="date" class="styled-prompt-input" data-f="target" value="${esc(r.target || '')}"></label>
      </div>
      <label class="project-field-label">Waiting on <span class="project-muted">(empty = nothing)</span>
        <input class="styled-prompt-input project-textarea" data-f="waiting" value="${esc(r.waiting?.text || '')}" maxlength="500" placeholder="Who or what blocks it"></label>
      <div class="project-repo-row project-card-picfield">${_picFieldHtml(r.picture?.id || '')}</div>
      ${extra}
      <p class="project-muted project-card-form-note">Your summary stays until you clear it or ask the agent.</p>
      <div class="project-edit-error" hidden></div>
      <div class="project-card-form-btns">
        <button type="button" class="memory-toolbar-btn" data-board="ask" title="Ask the agent to rewrite this card now (replaces your text)">${_i('sparkles')}<span>Refresh summary</span></button>
        <span class="project-card-form-gap"></span>
        <button type="button" class="memory-toolbar-btn" data-board="cancel">Cancel</button>
        <button type="button" class="btn btn-primary btn-sm" data-board="save">Save</button>
      </div>
    </div>`;
}

const _groups = (rows, prefs) => groupRows(rows, prefs.group, { words: _words(), defaultCategory: _meta().default_category });
const _depth = (g) => (g.depth ? ` data-depth="${g.depth}" style="--depth:${g.depth}"` : '');

/** Rows under their group headings (List: heading rows of one table). */
function _groupsHtml(rows, staleDays, prefs) {
  if (!prefs.group) return _itemsHtml(rows, staleDays, prefs);
  if (prefs.layout === 'list') return _listHtml(_groups(rows, prefs));
  return _groups(rows, prefs).map(g => `<section class="project-board-section" aria-label="${esc(g.label)}"${_depth(g)}>
      <h6 class="project-board-section-head"><span>${esc(g.label)}</span><span class="project-muted">${g.total}</span></h6>
      ${g.rows.length ? _itemsHtml(g.rows, staleDays, prefs) : ''}</section>`).join('');
}

function _itemsHtml(rows, staleDays, prefs) {
  if (prefs.layout === 'list') return _listHtml([{ rows }]);
  if (prefs.layout === 'wall') return `<div class="project-wall${prefs.pictures ? ' has-pics' : ''}">${rows.map(r => _tileHtml(r, prefs)).join('')}</div>`;
  return `<div class="project-board-grid">${rows.map(r => _cardHtml(r, staleDays, prefs)).join('')}</div>`;
}

const _picked = (r) => (B.selecting && r.status !== 'archived' ? B.selected.has(r.id) : null);
const _nextText = (r) => (r.waiting && _open(r) ? `Waiting on ${r.waiting.text}` : r.board?.next?.text || '');
const _lastText = (r) => (r.progress ? relTime(r.progress.at, Date.now(), { maxDays: 365 }) : '');

const LIST_COLS = [['Project', 'name'], ['Status', ''], ['Last progress', 'progress'], ['What moved on', ''], ['Next step', ''], ['Left', 'remaining'], ['Size', 'size']];

function _listHtml(groups) {
  const { sort } = boardPrefs();
  const pics = groups.some(g => g.rows.some(r => r.picture));
  const head = LIST_COLS.map(([label, by]) => `<th scope="col"${by && by === sort ? ' aria-sort="other"' : ''}>${by ? `<button type="button" data-board="set" data-k="sort" data-v="${by}" title="Sort by ${esc(label.toLowerCase())}">${label}</button>` : label}</th>`).join('');
  return `<div class="project-list-wrap"><table class="project-list"><thead><tr>${head}</tr></thead>${groups.map(g => `<tbody>${g.label ? `<tr class="project-list-group"${_depth(g)}><th scope="rowgroup" colspan="${LIST_COLS.length}">${esc(g.label)} <span class="project-muted">${g.total}</span></th></tr>` : ''}${g.rows.map((r) => {
    const st = statusOf(r), sel = _picked(r), next = _nextText(r), size = r.code_summary?.summary?.size || '';
    const cells = [`<span class="project-list-name">${pics ? `<span class="project-list-pic">${pictureHtml(r, PIC_LIST)}</span>` : ''}<b>${esc(r.name)}</b></span>`, STATUS_WORDS[st], esc(_lastText(r)), esc(r.progress?.note || ''), esc(next), String(workOf(r).open || ''), esc(size)];
    const tips = [r.name, '', r.progress ? fmtDate(r.progress.at, { year: true }) : '', r.progress?.note, next, '', SIZE_WORDS[size]];
    return `<tr class="project-list-row${r.board?.stale ? ' is-stale' : ''}${sel ? ' is-selected' : ''}" data-id="${esc(r.id)}" data-pic-owner tabindex="0"${sel == null ? '' : ` aria-selected="${sel}"`}>${cells.map((c, i) => `<td${tips[i] ? ` title="${esc(tips[i])}"` : ''}>${c}</td>`).join('')}</tr>`;
  }).join('')}</tbody>`).join('')}</table></div>`;
}

function _tileHtml(r, prefs) {
  const sel = _picked(r), waits = r.waiting && _open(r), last = _lastText(r), next = _nextText(r);
  const tip = [r.name, last ? `Last progress ${last}${r.progress.note ? `: ${r.progress.note}` : ''}` : 'No progress marked yet', waits || !next ? next : `Next: ${next}`].filter(Boolean).join('\n');
  const pic = prefs.pictures && r.picture;
  const inner = prefs.pictures ? `<span class="project-tile-face${pic ? ' has-pic' : ''}"><span class="project-tile-letters">${esc(initials(r.name))}</span>${pic ? `<img class="project-tile-pic" src="${esc(pic.url)}" alt="" loading="lazy">` : ''}</span><span class="project-tile-name">${esc(r.name)}</span>` : esc(initials(r.name));
  return `<button type="button" class="project-tile${prefs.pictures ? ' is-large' : ''}${waits ? ' is-waiting' : ''}${sel ? ' is-selected' : ''}" data-id="${esc(r.id)}" data-shade="${shadeOf(r, prefs.shade)}"${pic ? ` data-pic-preview="${esc(pic.url)}"` : ''} title="${esc(tip)}" aria-label="${esc(tip)}"${sel == null ? '' : ` aria-pressed="${sel}"`}>${inner}</button>`;
}

function _legendHtml(prefs) {
  return `<div class="project-wall-legend">${_select('shade', 'Shade shows', SHADES, prefs.shade, null)}${SHADE_WORDS[prefs.shade].map((w, i) => `<span><i class="project-tile" data-shade="${i}"></i>${w}</span>`).reverse().join('')}<span><i class="project-tile is-waiting" data-shade="0"></i>waiting</span></div>`;
}

function _catLabel(c) { return categoryLabel(c) + (c && c === _meta().default_category ? ' (default)' : ''); }

function _foldHtml(key, rows, all, staleDays, prefs) {
  if (!all) return '';
  const open = prefs.q ? rows.length > 0 : Storage.get(`outis-project-board-${key}`) === '1';
  return `<details class="project-page-fold project-board-${key}" data-fold="${key}"${open ? ' open' : ''}>
    <summary class="project-page-fold-head"><span class="project-field-label">${FOLDS[key]}</span><span class="project-muted">${rows.length === all ? all : `${rows.length} of ${all}`}</span></summary>
    ${_itemsHtml(rows, staleDays, prefs)}</details>`;
}

function _draw() {
  const host = B.host;
  if (!host || !boardShown()) return;
  if (B.error && !B.data) {
    renderError(host, { text: "Couldn't load projects.", error: B.error, onRetry: () => B.ctx?.onRetry?.() });
    return;
  }
  const rows = B.data?.projects || [];
  const staleDays = B.data?.board?.stale_days || 21;
  const prefs = boardPrefs();
  const scroll = host.scrollTop;
  const focusId = document.activeElement?.closest?.(ITEM)?.dataset.id || '';
  const qFocus = document.activeElement?.classList?.contains('project-board-q') ? document.activeElement.selectionStart : null;
  const stale = B.error ? `<div class="project-board-error"></div>` : '';
  host.innerHTML = `${_toolbar(rows, prefs, staleDays)}${stale}<div class="project-board"></div>`;
  if (stale) renderError(host.querySelector('.project-board-error'), { text: "Couldn't reload the board; these cards may be out of date.", error: B.error, onRetry: () => refreshBoard() });
  _drawCards(rows, prefs, staleDays);
  _wire(host);
  host.scrollTop = scroll;
  if (qFocus != null) { const q = host.querySelector('.project-board-q'); q?.focus({ preventScroll: true }); q?.setSelectionRange(qFocus, qFocus); }
  else if (focusId) host.querySelector(`.project-board [data-id="${CSS.escape(focusId)}"]`)?.focus({ preventScroll: true });
  if (B.editing) host.querySelector('.project-card-form [data-f="tldr"]')?.focus({ preventScroll: true });
}

function _drawCards(rows, prefs, staleDays) {
  const board = B.host?.querySelector('.project-board');
  if (!board) return;
  if (!rows.length) {
    renderEmpty(board, { icon: 'documents', text: 'No projects yet. A project holds its page and log in the wiki, files, tasks and the chats that work on it.' });
    return;
  }
  const split = splitBoard(rows, prefs);
  const all = (k) => rows.filter(r => statusOf(r) === k).length;
  let html = prefs.layout === 'wall' ? _legendHtml(prefs) : '';
  html += split.main.length ? _groupsHtml(split.main, staleDays, prefs) : '<div class="project-board-nomatch"></div>';
  if (split.done) html += _foldHtml('done', split.done, all('done'), staleDays, prefs);
  if (split.archived) html += _foldHtml('archived', split.archived, all('archived'), staleDays, prefs);
  board.innerHTML = html;
  const none = board.querySelector('.project-board-nomatch');
  if (none) {
    const filtered = activeFilters(prefs) > 0;
    renderEmpty(none, { icon: 'search', text: filtered ? 'No projects match these filters.' : 'No open projects.', compact: true,
      action: filtered ? { label: 'Clear filters', onClick: () => { _savePrefs(_cleared(prefs)); _draw(); } } : null });
  }
  for (const d of board.querySelectorAll('details[data-fold]')) {
    d.addEventListener('toggle', () => { if (!boardPrefs().q) Storage.set(`outis-project-board-${d.dataset.fold}`, d.open ? '1' : '0'); });
  }
  _mountDots(board);
  _mountExtras(board);
}

function _mountExtras(board) {
  for (const card of board.querySelectorAll('.project-card')) {
    const r = _row(card.dataset.id);
    if (!r) continue;
    mountCardMachines(card);
    card.querySelector('.project-card-forge-slot')?.replaceWith(...[ciChip(r.board.ci), milestoneChip(r.board.milestone)].filter(Boolean));
  }
}

function _mountDots(host) {
  for (const el of host.querySelectorAll('.project-card-cc')) {
    const pid = el.closest('.project-card')?.dataset.id;
    mountSessionButton(el, { machine: el.dataset.machine, session: el.dataset.session, pid, locationId: el.dataset.loc });
  }
}

function _wire(host) {
  if (host._boardWired) return;
  host._boardWired = true;
  host.addEventListener('click', (e) => {
    if (!B.host || host !== B.host) return;
    const b = e.target.closest('[data-board]');
    if (b) { e.stopPropagation(); _act(b); return; }
    if (e.target.closest('a, button:not(.project-tile), select, input, textarea, label, .project-card-cc, .project-card-form')) return;
    const card = e.target.closest(ITEM);
    if (card && B.selecting) { if (!card.classList.contains('is-archived')) _toggleSel(card.dataset.id); return; }
    if (card) B.ctx?.open?.(card.dataset.id);
  });
  host.addEventListener('change', (e) => {
    const s = e.target.closest('select[data-board="sort"]');
    if (s) { _savePrefs({ sort: s.value }); _draw(); return; }
    const f = e.target.closest('select[data-board-f]');
    if (f) { _savePrefs({ [f.dataset.boardF]: f.value }); _draw(); }
  });
  host.addEventListener('input', (e) => {
    const q = e.target.closest('.project-board-q');
    if (!q) return;
    clearTimeout(B.qTimer);
    B.qTimer = setTimeout(() => {
      _savePrefs({ q: q.value.trim() });
      q.closest('.project-board-search')?.classList.toggle('has-q', !!q.value.trim());
      _drawCards(B.data?.projects || [], boardPrefs(), B.data?.board?.stale_days || 21);
    }, 120);
  });
  host.addEventListener('keydown', (e) => {
    if (e.target.matches?.('.project-board-q')) {
      if (e.key === 'Escape' && e.target.value) { e.preventDefault(); e.stopPropagation(); e.target.value = ''; _savePrefs({ q: '' }); _draw(); }
      else if (e.key === 'Enter') {
        const first = B.host?.querySelector('.project-board [data-id]');
        if (first) { e.preventDefault(); B.ctx?.open?.(first.dataset.id); }
      }
      return;
    }
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches?.(ITEM)) {
      e.preventDefault();
      if (B.selecting) { if (!e.target.classList.contains('is-archived')) _toggleSel(e.target.dataset.id); } else B.ctx?.open?.(e.target.dataset.id);
    }
    if (e.key === 'Escape' && B.editing && e.target.closest?.('.project-card-form')) { e.stopPropagation(); B.editing = null; _draw(); }
  });
}

function _say(text, kind = '') { try { uiModule.showToast(text, kind ? { kind } : undefined); } catch (_) { /* no toast host */ } }

function _row(pid) { return (B.data?.projects || []).find(r => r.id === pid) || null; }

async function _act(b) {
  const act = b.dataset.board;
  const prefs = boardPrefs();
  const pid = b.closest(ITEM)?.dataset.id || '';
  switch (act) {
    case 'machine': _savePrefs({ machine: prefs.machine === b.dataset.v ? '' : b.dataset.v }); _draw(); break;
    case 'size': _savePrefs({ size: prefs.size === b.dataset.v ? '' : b.dataset.v }); _draw(); break;
    case 'stale': case 'waiting': case 'pictures': _savePrefs({ [act]: !prefs[act] }); _draw(); break;
    case 'set': B.editing = null; _savePrefs({ [b.dataset.k]: b.dataset.v }); _draw(); break;
    case 'expand': if (!B.expanded.delete(pid)) B.expanded.add(pid); _draw(); break;
    case 'pick': _savePrefs({ [b.dataset.k]: prefs[b.dataset.k] === b.dataset.v ? '' : b.dataset.v }); _draw(); break;
    case 'clear': _savePrefs(_cleared(prefs)); _draw(); break;
    case 'views': _viewsMenu(b); break;
    case 'filters': B.filtersOpen = !B.filtersOpen; _draw(); break;
    case 'select': B.selecting = !B.selecting; B.selected.clear(); B.editing = null; _draw(); break;
    case 'select-done': B.selecting = false; B.selected.clear(); _draw(); break;
    case 'pick-card': _toggleSel(pid); break;
    case 'review': openListReview('projects'); break;
    case 'review-picked': if (await reviewPicked('projects', B.selected, b)) { B.selecting = false; B.selected.clear(); } break;
    case 'move-cat': await _moveSelected(b); break;
    case 'pin': await _pin(pid, b); break;
    case 'progress': if (await markProgress(pid, _row(pid)?.progress, _row(pid)?.name)) { await refreshBoard(); _draw(); } break;
    case 'picture': case 'picture-off': await _pickPicture(b, act === 'picture-off'); break;
    case 'link': _openLink(b.dataset.kind, b.dataset.v); break;
    case 'new': B.ctx?.newProject?.(); break;
    case 'edit': B.editing = B.editing === pid ? null : pid; if (B.editing) await _loadCats(); _draw(); break;
    case 'cancel': B.editing = null; _draw(); break;
    case 'save': await _save(pid, b); break;
    case 'ask': await _ask(pid, b); break;
    case 'refresh-all': await _ask('', b); break;
    default: break;
  }
}

function _openLink(kind, id) {
  if (kind === 'project') { B.ctx?.open?.(id); return; }
  import('../entities/chips.js').then(m => m.openEntity(id)).catch(() => {});
}

function _toggleSel(pid) {
  if (B.selected.has(pid)) B.selected.delete(pid); else B.selected.add(pid);
  _draw();
}

async function _loadCats() {
  try { B.cats = await loadCategories(); } catch (_) { B.cats = null; }
}

/** PATCH one project's category (its wiki folder moves). */
export function setCategory(pid, category) {
  return apiJson(`${API}/${encodeURIComponent(pid)}`, { method: 'PATCH', body: { category }, fallback: 'Not moved' });
}

async function _moveSelected(b) {
  const ids = [...B.selected];
  if (!ids.length) return;
  await _loadCats();
  const box = document.createElement('div');
  box.className = 'project-main-edit';
  box.innerHTML = `<p id="project-move-cat-msg">Move ${ids.length} project${ids.length === 1 ? '' : 's'} to a category. Each wiki folder moves with its page and Log; links follow.</p>
    <label class="project-field-label" for="project-move-cat">Category</label>
    <select id="project-move-cat" class="memory-sort-select">${categoryOptions(B.cats, B.cats?.default || '')}</select>`;
  const dlg = uiModule.styledDialog({ id: 'project-move-cat-dialog', title: 'Move to category', body: box, describedBy: 'project-move-cat-msg', closeButton: true,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Move', kind: 'primary', onClick: (d) => d.close(box.querySelector('#project-move-cat').value) }] });
  const want = await dlg.done;
  if (!want) return;
  b.disabled = true;
  const failed = [];
  for (const pid of ids) {
    if (categoryOf(_row(pid) || {}) === want) continue;
    try { await setCategory(pid, want); } catch (e) { failed.push(`${_row(pid)?.name || pid}: ${errorText(e, 'Not moved')}`); }
  }
  b.disabled = false;
  if (failed.length) _say(`Not moved: ${failed.join('; ')}`, 'error');
  else _say(`Moved ${ids.length} project${ids.length === 1 ? '' : 's'} to ${categoryLabel(want)}.`);
  B.selecting = false; B.selected.clear();
  await refreshBoard();
  B.ctx.onMoved();
}


export const PRIORITIES = { none: 'No priority', low: 'Low priority', medium: 'Medium priority', high: 'High priority' };
const _open = (r) => ['active', 'paused'].includes(statusOf(r));

const _picUrl = (id) => `/api/vault/gallery/image/${encodeURIComponent(id)}?thumb=1`;

const PIC_CARD = [120, 80], PIC_FACT = [48, 32], PIC_LIST = [36, 24];

export function pictureHtml(r, max = PIC_CARD) {
  return r.picture ? picHtml(r.picture, { max, cls: 'project-card-pic' }) : '';
}

function _aboutHtml(r, text) { return r.picture ? `<div class="project-card-about">${pictureHtml(r)}${text}</div>` : text; }

document.addEventListener('error', (e) => { const el = e.target;
  if (el?.classList?.contains('project-tile-pic')) { el.closest('.project-tile').removeAttribute('data-pic-preview'); el.parentElement.classList.remove('has-pic'); el.remove(); }
  if (el?.classList?.contains('project-card-pic')) (el.closest('.project-glance-pic') || el).remove();
}, true);

function _picFieldHtml(id) {
  return `<input type="hidden" data-f="picture" value="${esc(id)}">
    ${id ? `<img class="project-card-pic" src="${esc(_picUrl(id))}" alt="Card picture">` : ''}
    <button type="button" class="memory-toolbar-btn" data-board="picture">${_i('image')}<span>${id ? 'Change picture' : 'Add picture'}</span></button>
    ${id ? '<button type="button" class="memory-toolbar-btn" data-board="picture-off">Remove</button>' : ''}`;
}

/** The form's picture field: saved with the form. */
async function _pickPicture(b, off) {
  const field = b.closest('.project-card-picfield');
  if (!field) return;
  let id = '';
  if (!off) {
    const { pickGalleryImage } = await import('../vault/wikiGallery.js');
    id = (await pickGalleryImage({ choose: true, title: 'Card picture' }))?.id || '';
    if (!id) return;
  }
  field.innerHTML = _picFieldHtml(id);
  field.querySelector('[data-board="picture"]').focus();
}

export function priorityHtml(r) {
  if (!r.priority || r.priority === 'none') return '';
  return `<span class="project-badge project-card-size project-card-prio prio-${esc(r.priority)}" title="${esc(PRIORITIES[r.priority])}" aria-label="${esc(PRIORITIES[r.priority])}">${_i('flag', 11)}</span>`;
}

export function waitingHtml(r) {
  if (!r.waiting || !_open(r)) return '';
  const since = fmtDate(r.waiting.since, { year: true });
  return `<div class="project-card-next project-card-waiting" title="${esc(`Waiting since ${since}`)}">${_i('hourglass', 12)}<span>Waiting on ${esc(r.waiting.text)} <span class="project-muted">· ${esc(relTime(r.waiting.since, Date.now(), { maxDays: 365 }))}</span></span></div>`;
}

export function targetHtml(r) {
  if (!r.target || !_open(r)) return '';
  const late = r.target < localDay();
  return `<span class="project-badge project-card-target${late ? ' project-badge-warn' : ''}" title="${late ? 'Target date passed' : 'Target date'}">${esc(`Target ${fmtDate(r.target, { wall: true })}`)}</span>`;
}

/** PATCH the marks the editor form changed. */
async function _saveMarks(pid, r, form) {
  const v = (f) => form.querySelector(`[data-f="${f}"]`).value.trim();
  const body = {};
  if (v('priority') !== (r.priority || 'none')) body.priority = v('priority');
  if (v('target') !== (r.target || '')) body.target = v('target');
  if (v('waiting') !== (r.waiting?.text || '')) body.waiting = v('waiting') ? { text: v('waiting') } : null;
  if (v('picture') !== (r.picture?.id || '')) body.picture = v('picture');
  if (Object.keys(body).length) await apiJson(`${API}/${encodeURIComponent(pid)}`, { method: 'PATCH', body, fallback: 'Not saved' });
}

/** Last progress marked, as a button that marks it again ('' when read-only and none). */
export function progressHtml(p, { stale = false, writable = true, name = '', full = false, bare = false } = {}) {
  if (!p && !writable) return '';
  const when = p ? relTime(p.at, Date.now(), { maxDays: 365 }) : 'Mark progress';
  const tip = p ? `Last progress ${fmtDate(p.at, { year: true })}${p.note ? `: ${p.note}` : ''}` : 'No progress marked yet';
  const text = !p ? when : bare ? `${when}${p.note ? `: ${p.note}` : ''}` : full ? `Last progress ${when}${p.note ? `: ${p.note}` : ''}` : `Progress ${when}`;
  const cls = `project-card-when project-card-progress${stale && p ? ' is-stale' : ''}`;
  if (!writable) return `<span class="${cls}" title="${esc(tip)}">${_i('trending-up', 11)}<span>${esc(text)}</span></span>`;
  return `<button type="button" class="${cls}" data-board="progress" title="${esc(`${tip}. Click to mark progress`)}" aria-label="${esc(`${tip}. Mark progress${name ? ` on ${name}` : ''}`)}">${_i('trending-up', 11)}<span>${esc(text)}</span></button>`;
}

/** Dialog: what moved on + the day. True when saved. */
export async function markProgress(pid, now, name = '') {
  const today = localDay();
  const box = document.createElement('div');
  box.className = 'project-main-edit';
  box.innerHTML = `<p id="project-progress-msg">${now ? `Last: ${esc(fmtDate(now.at, { year: true }))}${now.note ? `, ${esc(now.note)}` : ''}${now.by === 'agent' ? ' (marked by the agent)' : ''}` : 'Mark when the project itself moved on. Talk and tidying tasks only count as activity.'}</p>
    <label class="project-field-label">What moved on <span class="project-muted">(optional)</span>
      <input class="styled-prompt-input" data-f="note" maxlength="500" placeholder="e.g. Frame welded"></label>
    <label class="project-field-label">Day
      <input type="date" class="styled-prompt-input" data-f="on" value="${today}" max="${today}"></label>
    <div class="project-edit-error" hidden></div>`;
  const save = async (d, progress) => {
    try {
      await apiJson(`${API}/${encodeURIComponent(pid)}`, { method: 'PATCH', body: { progress }, fallback: 'Not saved' });
      d.close(true);
    } catch (e) {
      const err = box.querySelector('.project-edit-error');
      err.hidden = false; err.textContent = errorText(e, 'Not saved');
    }
  };
  const mark = (d) => save(d, { note: box.querySelector('[data-f="note"]').value.trim(), on: box.querySelector('[data-f="on"]').value });
  const buttons = [{ label: 'Cancel', value: null }, { label: 'Mark progress', kind: 'primary', onClick: mark }];
  if (now) buttons.unshift({ label: 'Take the last one back', onClick: (d) => save(d, null) });
  const dlg = uiModule.styledDialog({ id: 'project-progress-dialog', title: name || 'Progress', body: box, describedBy: 'project-progress-msg',
    closeButton: true, focus: box.querySelector('[data-f="note"]'), buttons });
  return !!(await dlg.done);
}

async function _pin(pid, b) {
  const r = _row(pid);
  if (!r) return;
  b.disabled = true;
  try {
    const nav = await setNav(pid, { pinned: !pinned(r) });
    r.nav = { ...r.nav, ...nav, links: r.nav.links, activity: r.nav.activity };
    _draw();
  } catch (e) { _say(errorText(e, 'Not pinned'), 'error'); } finally { b.disabled = false; }
}

/** Tags / pin (NAV route). Returns {tags, pinned, pinned_at, links}. */
export function setNav(pid, body) {
  return apiJson(`${API}/${encodeURIComponent(pid)}/nav`, { method: 'PUT', body, fallback: 'Not saved' });
}

/** Comma-separated tag field -> list (an explicit field; the owner's own separators). */
export function tagsFromField(text) {
  return String(text || '').split(',').map(t => t.trim()).filter(Boolean);
}

async function _saveViews(views) {
  const r = await apiJson(VIEWS_URL, { method: 'PUT', body: { value: views }, fallback: 'View not saved' });
  B.views = Array.isArray(r?.value) ? r.value : views;
}

function _viewsMenu(anchor) {
  const prefs = boardPrefs();
  const cur = _viewOf(prefs);
  const items = (B.views || []).map(v => ({ label: v.name, checked: v === cur, action: () => {
    _savePrefs(_prefsOf(v, prefs)); _draw();
  } }));
  if (items.length) items.push({ separator: true });
  items.push({ label: 'Save these filters as a view…', icon: _i('plus', 12), action: async () => {
    const name = await uiModule.styledPrompt('Name this view (filters, grouping and sort).', { title: 'Save view', placeholder: 'e.g. House DIY in progress', maxLength: 60 });
    if (!name) return;
    const { sort, group, layout, detail, pictures, shade: _shade, ...filters } = prefs;
    const rest = (B.views || []).filter(v => v.name.toLowerCase() !== name.toLowerCase());
    try { await _saveViews([...rest, { name, filters, group, sort, layout, detail, pictures }]); _say(`View "${name}" saved.`); } catch (e) { _say(errorText(e, 'View not saved'), 'error'); }
    _draw();
  } });
  if (cur) items.push({ label: `Delete view "${cur.name}"`, icon: _i('trash-2', 12), danger: true, action: async () => {
    try { await _saveViews((B.views || []).filter(v => v !== cur)); _say(`View "${cur.name}" deleted.`); } catch (e) { _say(errorText(e, 'Not deleted'), 'error'); }
    _draw();
  } });
  const r = anchor.getBoundingClientRect();
  openContextMenu(items, { x: r.left, y: r.bottom + 4, returnFocus: anchor });
}

async function _save(pid, b) {
  const form = b.closest('.project-card-form');
  if (!form) return;
  const summary = {
    tldr: form.querySelector('[data-f="tldr"]').value.trim(),
    size: form.querySelector('[data-f="size"]').value,
    size_reason: form.querySelector('[data-f="reason"]').value.trim(),
  };
  const category = form.querySelector('[data-f="category"]').value;
  b.disabled = true;
  try {
    await saveSummary(pid, summary);
    await _saveMarks(pid, _row(pid) || {}, form);
    await setNav(pid, { tags: tagsFromField(form.querySelector('[data-f="tags"]').value) });
    if (category !== categoryOf(_row(pid) || {})) { await setCategory(pid, category); B.ctx.onMoved(); }
    B.editing = null;
    await refreshBoard();
    _draw();
  } catch (e) {
    const err = form.querySelector('.project-edit-error');
    if (err) { err.hidden = false; err.textContent = errorText(e, 'Not saved'); }
  } finally { b.disabled = false; }
}

/** Owner's TLDR / size (CORE's code PUT, summary key only). */
export function saveSummary(pid, summary) {
  return apiJson(`${API}/${encodeURIComponent(pid)}/code`, { method: 'PUT', body: { summary }, fallback: 'Not saved' });
}

/** Ask the agent: one card (`pid`, the owner's text replaced) or the stale ones. Returns the started ids. */
export async function askSummaries(pid = '') {
  const r = await apiJson(`${API}/summaries/refresh`, { method: 'POST', body: pid ? { pid } : {}, fallback: 'Not asked' });
  return r;
}

async function _ask(pid, b) {
  b.disabled = true;
  try {
    const r = await askSummaries(pid);
    const ids = r.started || [];
    if (!ids.length) _say(r.message || 'Every card is up to date.');
    else _say(pid ? 'Asked the agent to rewrite this card.' : `Asked the agent to rewrite ${ids.length} card${ids.length === 1 ? '' : 's'}.`);
    for (const id of ids) B.refreshing.add(id);
    if (pid) B.editing = null;
    _draw();
  } catch (e) {
    _say(errorText(e, 'Not asked'), 'error');
  } finally { b.disabled = false; }
}


/** What the drawn summary block depends on. */
export const summaryKey = (r, writable) => JSON.stringify([r.code_summary?.summary || {}, writable, r.progress, r.waiting, r.priority, r.target, r.picture, r.board_status]);

/** Last cell of the numbers: when it last moved on, and what; a press marks it again. */
function _sumProgress({ project: r, writable }) {
  const p = r.progress;
  if (!p && !writable) return '';
  const words = `<span class="project-glance-words"><b>${p ? esc(relTime(p.at, Date.now(), { maxDays: 365 })) : 'Mark progress'}</b><span class="project-muted">${p ? esc(p.note ? `Progress: ${p.note}` : 'Last progress') : 'None marked yet'}</span></span>`;
  const tip = esc(p ? `Last progress ${fmtDate(p.at, { year: true })}${p.note ? `: ${p.note}` : ''}` : 'No progress marked yet');
  return writable ? `<button type="button" class="project-glance-cell is-progress" data-board="progress" title="${tip}. Click to mark progress" aria-label="${tip}. Mark progress">${words}</button>`
    : `<div class="project-glance-cell is-progress" title="${tip}">${words}</div>`;
}

/** Live ping without a change of its own: tasks, bars and photos again. */
export function refreshGlance(slot) { if (slot._sumCtx && !slot._editing) fillGlance(slot, slot._sumCtx.project, _sumProgress(slot._sumCtx), { redraw: false, onData: slot._sumCtx.onData }); }

/** Overview top: picture, summary, numbers. `ctx`: {pid, project, writable, onChange(), onData() (numbers and photos
 * read)}; `form: true` = the edit form alone (Project settings). */
const _formKey = (pid) => `project:${pid}:card`;

/** The form's unsaved values survive Back and a reload, until Save or Cancel. */
function _keepForm(slot, pid) {
  const form = slot.querySelector('.project-card-form');
  const fields = [...form.querySelectorAll('[data-f]')].filter(f => 'value' in f);
  const was = fields.map(f => f.value);
  let kept = {};
  try { kept = JSON.parse(draftOf(_formKey(pid)) || '{}'); } catch (_) { /* no draft */ }
  for (const f of fields) if (typeof kept[f.dataset.f] === 'string') f.value = kept[f.dataset.f];
  const keep = () => {
    const now = Object.fromEntries(fields.map((f, i) => [f.dataset.f, f.value, was[i]]).filter(([, v, old]) => v !== old));
    saveDraft(_formKey(pid), Object.keys(now).length ? JSON.stringify(now) : '');
  };
  form.addEventListener('input', keep);
  form.addEventListener('change', keep);
}

export function renderSummaryBlock(slot, ctx) {
  if (!slot) return;
  const r = ctx.project;
  const s = r.code_summary?.summary || {};
  slot.dataset.key = summaryKey(r, ctx.writable);
  if (ctx.form) slot._editing = true;
  if (slot._editing) {
    slot.innerHTML = _editHtml(r);
    _keepForm(slot, ctx.pid);
  } else {
    const text = s.tldr ? `<p class="project-card-tldr is-full">${esc(s.tldr)}</p>`
      : `<p class="project-card-tldr project-muted">${B.refreshing.has(ctx.pid) ? 'The agent is writing a summary…' : 'No summary yet.'}</p>`;
    slot.innerHTML = glanceHtml(r, `<div class="project-summary-line">${text}</div>`);
    fillGlance(slot, r, _sumProgress(ctx), { onData: ctx.onData });
  }
  if (slot._sumWired) { slot._sumCtx = ctx; return; }
  slot._sumWired = true;
  slot._sumCtx = ctx;
  slot.addEventListener('click', async (e) => {
    const b = e.target.closest('[data-sum], [data-board]');
    if (!b) return;
    e.stopPropagation();
    const c = slot._sumCtx;
    const act = b.dataset.sum || b.dataset.board;
    if (act === 'pic') { openPic(c.project, b.dataset.img); return; }
    if (act === 'picture' || act === 'picture-off') { await _pickPicture(b, act === 'picture-off'); return; }
    if (act === 'progress') { if (await markProgress(c.pid, c.project.progress, c.project.name)) c.onChange?.(); return; }
    if (act === 'cancel') { saveDraft(_formKey(c.pid), ''); slot._editing = false; renderSummaryBlock(slot, c); return; }
    const form = slot.querySelector('.project-card-form');
    b.disabled = true;
    try {
      if (act === 'save' && form) {
        await saveSummary(c.pid, { tldr: form.querySelector('[data-f="tldr"]').value.trim(),
          size: form.querySelector('[data-f="size"]').value, size_reason: form.querySelector('[data-f="reason"]').value.trim() });
        await _saveMarks(c.pid, c.project, form);
        saveDraft(_formKey(c.pid), '');
      } else if (act === 'ask') {
        const r = await askSummaries(c.pid);
        for (const id of r.started || []) B.refreshing.add(id);
        _say('Asked the agent to rewrite the summary.');
      }
      if (act === 'save' && c.form) _say('Saved');
      slot._editing = false;
      c.onChange?.();
    } catch (err) {
      const box = form?.querySelector('.project-edit-error');
      if (box) { box.hidden = false; box.textContent = errorText(err, 'Not saved'); } else _say(errorText(err, 'Not asked'), 'error');
    } finally { b.disabled = false; }
  });
}

export default { renderSummaryBlock, renderBoard, refreshBoard, boardShown, saveSummary, askSummaries, setNav, markProgress, filterSort, machinesOf, workOf, boardPrefs };
