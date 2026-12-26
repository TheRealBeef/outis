import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { errorHtml, errorText, loadingHtml } from '../ui/widgets/panelStates.js';
import { fmtDate } from '../ui/widgets/fmtTime.js';
import { safeUrl, WEB } from '../ui/widgets/safeUrl.js';
import * as tasks from '../tasks/api.js';
import { SIZE_SHORT, PRIORITIES, saveSummary, markProgress, progressHtml, pictureHtml, whereHtml, linksHtml } from './board.js';
import { renderSpotBar } from './spot.js';
import { rowHtml, send } from './logBits.js';

const EVERY = { '': 'Usual rhythm', week: 'Every week', month: 'Every month', year: 'Every year', never: 'Never due' };
const _i = (name, size = 12) => icon(name, { size });
const _opts = (rows, now) => rows.map(([v, l]) => `<option value="${esc(v)}"${v === now ? ' selected' : ''}>${esc(l)}</option>`).join('');
const _path = (pid) => `/${encodeURIComponent(pid)}`;
let _kept = null;
let _said = '';

/** The project a review is at, as fields that save when changed (each with its Undo). The same project keeps its
 * element across redraws. ``open(pid)``, ``archive(project)``. */
export function mountReviewProject(slot, ctx) {
  const pid = slot.dataset.project;
  if (_kept?.pid === pid && _kept.el !== slot) slot.replaceWith(_kept.el);
  else if (_kept?.el !== slot) {
    _kept = { pid, el: slot, data: null, key: '' };
    slot.innerHTML = loadingHtml('Loading the project…');
    _wire(_kept);
  }
  _kept.ctx = ctx;
  _load(_kept);
}

async function _load(s, { force = false } = {}) {
  let data;
  try { data = await send('GET', `${_path(s.pid)}/card`); } catch (e) {
    if (!s.data) s.el.innerHTML = errorHtml({ text: errorText(e, "Couldn't load the project.") });
    return;
  }
  const key = JSON.stringify(data);
  if (s.key === key && !force) return;
  s.data = data;
  if (!force && s.el.contains(document.activeElement) && document.activeElement.matches('input, textarea, select')) return;
  s.key = key;
  _draw(s);
}

function _draw(s) {
  const { project: r, tasks: open, log, every } = s.data;
  const w = s.ctx.writable && r.status === 'active';
  const off = w ? '' : ' disabled';
  const sum = r.code_summary?.summary || {};
  const repo = r.code_summary?.repo;
  const seen = r.nav?.review || {};
  const more = (r.board?.tasks?.open || 0) - open.length;
  s.el.innerHTML = `<div class="rw-page-head"><span class="rw-title">${esc(r.name)}</span><span class="log-btns">
      <button type="button" class="project-strip-link" data-rp="open">${_i('external-link')}<span>Open project</span></button>
      ${w ? `<button type="button" class="project-strip-link" data-rp="archive">${_i('archive')}<span>Archive…</span></button>` : ''}</span></div>
    <p class="project-muted rw-item-where">${seen.on ? `Reviewed ${esc(fmtDate(seen.on, { year: true, wall: true }))}` : 'Never reviewed'}${r.status === 'archived' ? ' · archived, read-only' : ''}</p>
    <div class="project-card-about">${pictureHtml(r)}<textarea class="styled-prompt-input project-textarea" data-f="tldr" rows="3" maxlength="400" aria-label="Summary" placeholder="What it is and where it stands"${off}>${esc(sum.tldr || '')}</textarea></div>
    <div class="rw-spot"></div>
    <div class="project-repo-row project-card-marks">
      <label class="project-field-label">Priority <select class="memory-sort-select" data-f="priority"${off}>${_opts(Object.entries(PRIORITIES), r.priority || 'none')}</select></label>
      <label class="project-field-label">Size <select class="memory-sort-select" data-f="size"${off}>${_opts([['', 'No size'], ...Object.entries(SIZE_SHORT).map(([k, l]) => [k, `${k} · ${l}`])], sum.size || '')}</select></label>
      <label class="project-field-label">Target <input type="date" class="styled-prompt-input" data-f="target" value="${esc(r.target || '')}"${off}></label>
      <label class="project-field-label">Review <select class="memory-sort-select" data-f="every"${off}>${_opts(['', ...every].map(k => [k, EVERY[k]]), seen.every || '')}</select></label>
    </div>
    <label class="project-field-label">Waiting on
      <input class="styled-prompt-input project-textarea" data-f="waiting" value="${esc(r.waiting?.text || '')}" maxlength="500" placeholder="Who or what blocks it"${off}></label>
    <div class="project-summary-marks">${progressHtml(r.progress, { writable: w, full: true })}</div>
    <h6 class="rw-sub">Next steps</h6>
    <div role="list">${open.map(t => `<div class="todo-row" role="listitem" data-id="${esc(t.id)}">
      <button type="button" class="todo-check" role="checkbox" aria-checked="false" data-rp="done" aria-label="Complete ${esc(t.title)}"${off}></button>
      <button type="button" class="todo-row-main project-task-open" data-rp="task"><div class="todo-title">${esc(t.title)}</div>${t.due ? `<div class="todo-meta">${esc(fmtDate(t.due, { year: true, wall: true }))}</div>` : ''}</button></div>`).join('')}
      ${more > 0 ? `<p class="project-muted">${more} more in the project.</p>` : ''}</div>
    ${w ? `<div class="project-files-bar"><input class="styled-prompt-input project-log-input" data-new-task maxlength="300" placeholder="${open.length ? 'Another step' : 'What comes next?'}" aria-label="Add a next step">
      <button type="button" class="memory-toolbar-btn" data-rp="add">${_i('plus')}<span>Add</span></button></div>` : ''}
    ${log.length ? `<h6 class="rw-sub">Latest in the Log</h6>${log.map(e => rowHtml(e)).join('')}` : ''}
    ${repo?.full_name ? `<a class="project-card-repo" href="${esc(safeUrl(repo.url || '', WEB) || '#')}" target="_blank" rel="noopener noreferrer">${_i('git-branch', 11)}<span>${esc(repo.full_name)}</span></a>` : ''}
    ${whereHtml(r)}${linksHtml(r)}`;
  renderSpotBar(s.el.querySelector('.rw-spot'), { pid: s.pid, detail: r, writable: w, onChange: () => _load(s, { force: true }) });
}

/** One Undo toast at a time: a quick row of changes shows the latest; the earlier ones are in the toast history. */
function _undo(s, text, back) {
  if (_said) uiModule.hideToast(_said);
  _said = text;
  uiModule.undoToastFor(text, async () => {
    try { await back(); } catch (e) { uiModule.showError(`Not undone: ${errorText(e)}`); }
    _load(s, { force: true });
  });
}

const _patch = (s, body) => send('PATCH', _path(s.pid), body);

/** Field -> [what the toast says, save, put back]. */
function _change(s, f, v) {
  const r = s.data.project;
  const sum = r.code_summary?.summary || {};
  const wait = r.waiting;
  const patch = (word, key, old) => [word, () => _patch(s, { [key]: v }), () => _patch(s, { [key]: old })];
  const summary = (word) => [word, () => saveSummary(s.pid, { [f]: v }), () => send('PUT', `${_path(s.pid)}/card/summary`, { summary: sum })];
  return {
    tldr: () => summary('Summary'), size: () => summary('Size'),
    priority: () => patch('Priority', 'priority', r.priority || 'none'),
    target: () => patch('Target date', 'target', r.target || ''),
    every: () => patch('Review rhythm', 'review_every', r.nav?.review?.every || ''),
    waiting: () => ['Waiting on', () => _patch(s, { waiting: v ? { text: v } : null }),
      () => _patch(s, { waiting: wait ? { text: wait.text, since: wait.since } : null })],
  }[f]();
}

async function _save(s, el) {
  const [word, save, back] = _change(s, el.dataset.f, el.value.trim());
  const { name } = s.data.project;
  try { await save(); } catch (e) { uiModule.showError(`${word} not saved: ${errorText(e)}`); return; }
  _undo(s, `${word} saved: ${name}`, back);
  _load(s);
}

async function _addTask(s) {
  const input = s.el.querySelector('[data-new-task]');
  const title = input.value.trim();
  if (!title) return;
  input.disabled = true;
  try {
    const { id } = await tasks.createItem({ title, project: s.pid });
    await _load(s, { force: true });
    s.el.querySelector('[data-new-task]')?.focus({ preventScroll: true });
    if (id) _undo(s, `Added "${title}"`, () => tasks.deleteItem(id));
  } catch (e) { input.disabled = false; uiModule.showError(`Not added: ${errorText(e)}`); }
}

async function _act(s, b) {
  const act = b.dataset.rp || b.dataset.board;
  const id = b.closest('[data-id]')?.dataset.id;
  const p = s.data?.project;
  if (act === 'open') s.ctx.open(s.pid);
  else if (act === 'archive') await s.ctx.archive(p);
  else if (act === 'add') await _addTask(s);
  else if (act === 'task') window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: { id } }));
  else if (act === 'link') { if (b.dataset.kind === 'project') s.ctx.open(b.dataset.v); else (await import('../entities/chips.js')).openEntity(b.dataset.v); }
  else if (act === 'progress') { if (await markProgress(s.pid, p.progress, p.name)) _load(s, { force: true }); }
  else if (act === 'done') {
    const { title } = s.data.tasks.find(t => t.id === id);
    await tasks.completeItem(id);
    _undo(s, `Done: ${title}`, () => tasks.completeItem(id, false));
    _load(s, { force: true });
  }
}

function _wire(s) {
  s.el.addEventListener('change', (e) => { if (e.target.matches('[data-f]')) _save(s, e.target); });
  s.el.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.matches('[data-new-task]')) { e.preventDefault(); _addTask(s); } });
  s.el.addEventListener('click', (e) => {
    const b = e.target.closest('[data-rp], [data-board]');
    if (!b) return;
    e.stopPropagation();
    _act(s, b).catch((err) => uiModule.showError(errorText(err, 'That did not go through')));
  });
}
