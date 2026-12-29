// Project page, Overview: Needs you, next steps, what runs, newest Log entries, and a card per section with content.
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { mdToHtml } from '../ui/widgets/markdown.js';
import { wikiLinksToLabels } from '../ui/widgets/wikiLinkText.js';
import { errorHtml } from '../ui/widgets/panelStates.js';
import { localDay } from '../ui/widgets/fmtTime.js';
import * as tasksApi from '../tasks/api.js';
import { dueChip, addDays } from '../tasks/util.js';
import { openEntity } from '../entities/chips.js';
import { moreBtn, entryMenu, day, mark, lookWord } from './logBits.js';
import { mountNeedsRows, drawNeedsRows, needsCount, needsHeld } from './needsRows.js';
import { photosOf, openPic, openAlbum } from './glance.js';
import { loadSections, hasData, money, secDay, entLink } from './sections.js';
import { loadCode } from './code.js';
import { renderPullProposals } from './spot.js';
import { hasRun } from './reviewStart.js';
import { loadPage, pageOf, box, put, linkBtn, toolBtn, barHtml, helperWords, stateWords, pauseChat, stopChat, continueChat, continueHelper, openHelper, fail } from './pageData.js';

const O = { host: null, ctx: null, sections: null, code: null, links: null, error: null, pulls: 0 };
const _url = (tail) => `/api/projects/${encodeURIComponent(O.ctx.pid)}${tail}`;
const $ = (s) => O.host?.querySelector(s);
export const overviewShown = () => !!O.host?.isConnected && !!$('.project-overview');

/** `ctx`: {pid, detail(), writable, openChat(sid), openTab(tab), openSection(key), openProject(pid), startGoal(goal),
 * drawSummary(slot), drawGoal(slot), hasWork(), gotPage(data), changed(), logCtx}. */
export function mountOverview(host, ctx) {
  Object.assign(O, { host, error: null, pulls: 0 }, O.ctx?.pid === ctx.pid ? {} : { sections: null, code: null, links: null });
  O.ctx = ctx;
  const cards = (keys) => keys.map(k => `<div data-card="${k}"></div>`).join('');
  host.innerHTML = `<div class="project-overview">
    <div class="project-summary-slot"></div>
    <section class="project-box project-needs" aria-label="Needs you" hidden><div class="project-box-head"><h6>Needs you</h6><span class="project-box-sub"></span></div>
      <div class="project-needs-list"></div><div class="project-needs-waiting"></div><div class="project-pulls-slot"></div></section>
    <div class="project-cols">
      <div class="project-col">${cards(['next', 'running', 'latest'])}</div>
      <div class="project-col"><div class="project-goal-slot"></div>${cards(['photos', 'build', 'people', 'place', 'media', 'code', 'add'])}</div>
    </div></div>`;
  mountNeedsRows($('.project-needs-list'), { ...ctx, changed: _needsChanged });
  ctx.drawSummary($('.project-summary-slot'));
  ctx.drawGoal($('.project-goal-slot'));
  const root = $('.project-overview');
  root.addEventListener('click', _onClick);
  root.addEventListener('submit', _onSubmit);
  root.addEventListener('change', _onTick);
  _draw();
  refreshOverview();
}

/** Everything again; each card is redrawn only when it changed. */
export async function refreshOverview() {
  if (!overviewShown()) return;
  const { pid } = O.ctx;
  const got = (fn) => (d) => { if (overviewShown() && O.ctx.pid === pid && d) { fn(d); _draw(); } };
  _pulls();
  await Promise.all([
    loadPage(pid).then(got((d) => { O.error = null; O.ctx.gotPage(d); }), got((e) => { O.error = e; })),
    loadSections(pid).then(got((d) => { O.sections = d; }), () => { /* its cards stay away */ }),
    apiJson(_url('/links')).then(got((d) => { O.links = d.links || []; }), () => { /* as before */ }),
    O.ctx.detail().sections.includes('code') ? loadCode(pid).then(got((d) => { O.code = d; }), () => { /* as before */ }) : null,
  ]);
}

const _put = (key, html) => put($(`[data-card="${key}"]`), html);

/** The numbers and photos at the top were read. */
export function drawPhotos() { if (overviewShown()) { _put('photos', _photosHtml()); _put('add', _addHtml()); } }

function _draw() {
  const d = pageOf(O.ctx.pid);
  if (d) {
    _needs(d);
    _put('next', _nextHtml(d));
    _put('running', _runningHtml(d));
    _put('latest', _latestHtml(d));
  } else {
    _put('next', box('next', 'Next steps', { body: O.error ? errorHtml({ text: "Couldn't load the project's work.", error: O.error, action: { label: 'Retry', data: { go: 'retry' } } }) : '<p class="project-muted">Loading…</p>' }));
  }
  _put('photos', _photosHtml());
  _put('people', _peopleHtml());
  if (O.sections) {
    _put('build', _buildHtml());
    _put('place', _placeHtml());
    _put('media', _mediaHtml());
    _put('add', _addHtml());
  }
  _put('code', _codeHtml());
}

// ── Needs you ─────────────────────────────────────────────────

async function _pulls() {
  const slot = $('.project-pulls-slot');
  await renderPullProposals(slot, { pid: O.ctx.pid, writable: O.ctx.writable, onChange: () => O.ctx.changed() });
  if (!slot.isConnected) return;
  O.pulls = slot.querySelectorAll('.project-pull').length;
  _needsHead();
}

function _needs(d) {
  drawNeedsRows(d);
  put($('.project-needs-waiting'), _waitingHtml());
  _needsHead();
}

function _waitingHtml() {
  const w = O.ctx.detail().waiting;
  if (!w || !O.ctx.writable) return '';
  const days = w.since ? Math.max(0, Math.round((Date.parse(localDay()) - Date.parse(String(w.since).slice(0, 10))) / 86400e3)) : null;
  const age = days == null ? '' : ` <span class="project-muted">${days ? `${days} day${days === 1 ? '' : 's'}` : 'since today'}</span>`;
  return `<div class="project-line"><div class="project-line-main"><b>Waiting for ${esc(w.text)}</b>${age}</div><span class="project-line-btns">${toolBtn('arrived', 'Arrived')}</span></div>`;
}

function _needsHead() {
  if (needsHeld()) return;
  const card = $('.project-needs');
  const d = pageOf(O.ctx.pid);
  const n = (d ? needsCount(d) : 0) + ($('.project-needs-waiting').firstChild ? 1 : 0) + O.pulls;
  card.hidden = !n;
  card.querySelector('.project-box-sub').textContent = n || '';
}

// ── left column ───────────────────────────────────────────────

const _quick = (kind, max, hint, label) => (O.ctx.writable ? `<form class="project-quick" data-add="${kind}" autocomplete="off"><input class="styled-prompt-input" maxlength="${max}" placeholder="${hint}" aria-label="${label}"></form>` : '');

function _nextHtml(d) {
  const today = localDay(), soon = addDays(today, 1);
  const w = O.ctx.writable;
  if (!w && !d.next.length) return '';
  const row = (t) => {
    const due = dueChip(t, today);
    const cls = due?.overdue ? ' is-late' : t.day && t.day <= soon ? ' is-soon' : '';
    return `<li class="project-line"><input type="checkbox" class="project-tick" data-id="${esc(t.id)}" aria-label="Done: ${esc(t.title)}"${w ? '' : ' disabled'}><button type="button" class="project-line-main project-line-open" data-go="task" data-id="${esc(t.id)}">${esc(t.title)}</button>${due ? `<span class="project-line-side${cls}">${esc(due.label)}</span>` : ''}</li>`;
  };
  return box('next', 'Next steps', { links: O.ctx.hasWork() ? linkBtn('work', d.counts.tasks > d.next.length ? `All ${d.counts.tasks} in Work` : 'All in Work') : '',
    body: `${d.next.length ? `<ul class="project-lines">${d.next.map(row).join('')}</ul>` : '<p class="project-muted">No open tasks.</p>'}${_quick('task', 300, 'Add a task…', 'Add a task')}` });
}

function _runningHtml(d) {
  if (!d.running.length) return '';
  const act = (r) => {
    if (!O.ctx.writable) return '';
    const sid = `data-sid="${esc(r.session_id)}"`;
    const stop = r.busy || r.helpers.some(h => h.status !== 'paused') ? linkBtn('stop', 'Stop', sid) : '';
    if (r.paused) return linkBtn('continue', 'Continue', sid) + stop;
    return (r.goal && r.state !== 'waiting' ? linkBtn('pause', 'Pause', sid) : '') + stop;
  };
  const one = d.running.length === 1;
  const helper = (h) => `<li class="project-line"><span class="project-worker-dot" data-state="${h.status === 'running' ? 'running' : 'queued'}" aria-hidden="true"></span><button type="button" class="project-line-main project-line-open" data-go="helper" data-id="${esc(h.id)}">${esc(h.label || h.name)}</button><span class="project-line-side">${esc(['helper', helperWords(h)].filter(Boolean).join(' · '))}</span></li>`;
  const row = (r) => {
    const words = stateWords(r);
    const state = words ? ` <span class="project-muted">· ${esc(words)}</span>` : '';
    return `<div class="project-run">
      <div class="project-run-head"><div class="project-line-main">${r.text ? `${esc(r.text)} <span class="project-muted">·</span> ` : ''}<button type="button" class="project-box-link" data-go="chat" data-sid="${esc(r.session_id)}">chat "${esc(r.chat)}"</button>${state}</div>${one ? '' : act(r)}</div>
      ${r.progress ? barHtml(r.progress.done / r.progress.total, `${r.progress.done} of ${r.progress.total} done`) : ''}
      ${r.helpers.length ? `<ul class="project-lines">${r.helpers.map(helper).join('')}</ul>` : ''}</div>`;
  };
  const held = d.running.every(r => r.paused), waits = d.running.every(r => r.paused || r.state === 'waiting');
  return box('running', held ? 'Paused' : waits ? 'Waiting for you' : 'Running now', { links: one ? act(d.running[0]) : '', body: d.running.map(row).join('') });
}

function _latestHtml(d) {
  const w = O.ctx.writable;
  if (!d.latest.length && !w) return '';
  const kind = (e) => (['progress', 'note'].includes(e.look) ? '' : `<span class="project-muted">${esc(lookWord(e))}:</span> `);
  const row = (e, n) => `<li class="project-line" title="${esc(lookWord(e))}">${mark(e.look)}<div class="project-line-main">${kind(e)}${esc(e.text)}</div><span class="project-line-side">${esc(day(e.day))}</span>${w ? moreBtn('entry', `data-go="entry" data-n="${n}"`, 'Fix, move or remove') : ''}</li>`;
  return box('latest', 'Latest', { links: linkBtn('timeline', 'Timeline'),
    body: `${d.latest.length ? `<ul class="project-lines">${d.latest.map(row).join('')}</ul>` : '<p class="project-muted">Nothing in the Log yet.</p>'}${_quick('log', 600, 'Add an entry (progress, decision, problem…)', 'Add a Log entry')}` });
}

// ── right column ──────────────────────────────────────────────

/** Goal card; its edit form is drawn by the page, which keeps drafts and conflicts. */
export function goalHtml(state, writable) {
  const text = String(state?.goals || '').trim();
  const run = hasRun(O?.ctx.detail()?.kind);
  const foot = !writable ? '' : run && text ? '' : text ? linkBtn('goal', 'Start a chat with this goal') : '<button type="button" class="memory-toolbar-btn" data-act="main-edit"><span>Write the goal</span></button>';
  return box('goal', 'Goal', { links: writable && text ? '<button type="button" class="project-box-link" data-act="main-edit">Edit</button>' : '',
    body: `${text ? `<div class="project-md project-goal-text">${mdToHtml(wikiLinksToLabels(text))}</div>` : '<p class="project-muted">No goal written yet.</p>'}${foot ? `<div>${foot}</div>` : ''}` });
}

function _photosHtml() {
  const p = photosOf(O.ctx.detail());
  if (!p?.html) return '';
  return box('photos', 'Photos', { links: `${O.ctx.writable ? linkBtn('section', 'Add', 'data-key="media"') : ''}${linkBtn('album', `All ${p.total}`)}`, body: `<div class="project-glance-photos">${p.html}</div>` });
}

const _facts = (rows) => `<dl class="project-facts">${rows.filter(([, html]) => html).map(([k, html]) => `<dt>${k}</dt><dd>${html}</dd>`).join('')}</dl>`;
const _names = (rows, max = 6) => esc(rows.slice(0, max).join(', ')) + (rows.length > max ? ` <span class="project-muted">+ ${rows.length - max}</span>` : '');
const _isOn = (key) => (O.sections?.on || []).includes(key);
const _open = (key) => linkBtn('section', 'Open', `data-key="${key}"`);

function _buildHtml() {
  if (!_isOn('build') || !hasData('build', O.sections)) return '';
  const { totals: t, build: b } = O.sections;
  const cur = b.currency || '';
  const cash = t.budget != null ? `${esc(money(t.spent || 0, ''))} of ${esc(money(t.budget, cur))}` : t.spent ? `${esc(money(t.spent, cur))} spent` : '';
  const need = (b.parts || []).filter(p => p.state === 'need').map(p => p.part);
  const due = (b.purchases || []).filter(p => !p.delivered && p.delivery);
  const way = [...(b.parts || []).filter(p => p.state === 'ordered' && !due.some(o => o.order === p.part)).map(p => p.part),
    ...due.map(p => `${p.order}, ${day(p.delivery)}`)];
  const have = t.parts?.have ? `${t.parts.have} part${t.parts.have === 1 ? '' : 's'}` : '';
  return box('build', 'Parts and money', { links: _open('build'),
    body: `${cash ? _facts([['Budget', cash]]) : ''}${t.budget ? barHtml((t.spent || 0) / t.budget, `${t.spent || 0} of ${t.budget} spent`) : ''}${_facts([['To order', _names(need)], ['On the way', _names(way)], ['Have', have]])}` });
}

function _peopleHtml() {
  const people = _isOn('place') ? O.sections.place?.people || [] : [];
  const links = O.links || [];
  const tags = O.ctx.detail().nav?.tags || [];
  if (!people.length && !links.length && !tags.length) return '';
  const who = people.map((p) => (p.entity ? `${entLink(p.entity)}${p.role ? ` <span class="project-muted">${esc(p.role)}</span>` : ''}` : esc(p.role || ''))).filter(Boolean).join(', ');
  const project = (l) => `<button type="button" class="project-link-btn" data-go="project" data-id="${esc(l.id)}">${esc(l.name)}</button>`;
  return box('people', 'People and links', { links: _open('place'), body: _facts([['People', who],
    ['Related', links.filter(l => l.kind === 'project').map(project).join(', ')],
    ['Entities', links.filter(l => l.kind !== 'project').map(l => (l.kind === 'entity' ? entLink(l) : esc(l.name))).join(', ')], ['Tags', esc(tags.map(t => `#${t}`).join(' '))]]) });
}

function _placeHtml() {
  const { place, dates = {} } = O.sections.place || {};
  if (!_isOn('place') || !(place || dates.start || dates.done)) return '';
  return box('place', 'Place and dates', { links: _open('place'),
    body: _facts([['Place', place ? (place.id ? entLink(place) : esc(place.name || place)) : ''], ['Start', esc(secDay(dates.start))], ['Target', esc(secDay(dates.target))], ['Done', esc(secDay(dates.done))]]) });
}

function _mediaHtml() {
  const m = O.sections.media || {};
  if (!_isOn('media') || !(m.specs || m.measurements?.length || m.datasheets?.length)) return '';
  const sizes = (m.measurements || []).slice(0, 5).map(r => [esc(r.name || ''), esc([r.value, r.unit].filter(Boolean).join(' '))]);
  const n = m.datasheets?.length;
  return box('media', 'Measurements and specs', { links: _open('media'),
    body: `${sizes.length ? _facts(sizes) : ''}${m.specs ? `<p class="project-repo-notes project-specs">${esc(m.specs)}</p>` : ''}${n ? `<p class="project-muted">${n} datasheet${n === 1 ? '' : 's'}</p>` : ''}` });
}

const _hasCode = () => { const c = O.code?.code; return !!(c && (c.repo || c.locations?.length || c.notes)); };
function _codeHtml() {
  if (!O.ctx.detail().sections.includes('code') || !_hasCode()) return '';
  const { code, summary } = O.code;
  const issues = summary?.issues;
  return box('code', 'Code', { links: _open('code'), body: _facts([['Repository', code.repo ? esc(code.repo.full_name) : ''],
    ['Lives on', _names([...new Set((code.locations || []).map(l => l.machine).filter(Boolean))])], ['Issues', issues?.enabled && issues.open != null ? `${esc(issues.open)} open` : '']]) });
}

/** What has no card yet; a press switches its section on and opens the editor. */
function _addHtml() {
  if (!O.ctx.writable || !O.sections) return '';
  const { place = {}, media = {} } = O.sections;
  const none = [
    ['Photos', 'media', !photosOf(O.ctx.detail())?.html],
    ['Parts and money', 'build', !_isOn('build') || !hasData('build', O.sections)],
    ['Code', 'code', !O.ctx.detail().sections.includes('code') || !_hasCode()],
    ['Measurements', 'media', !_isOn('media') || !media.measurements?.length],
    ['Specs', 'media', !_isOn('media') || !media.specs],
    ['Place', 'place', !_isOn('place') || !place.place],
    ['Dates', 'place', !_isOn('place') || !Object.values(place.dates || {}).some(Boolean)],
    ['People', 'place', !_isOn('place') || !place.people?.length],
    ['Links', 'place', !(O.links || []).length],
    ['Work', 'steps', !O.ctx.hasWork()],
  ].filter(([, , empty]) => empty);
  return none.length ? `<div class="project-add"><span>+ Add:</span>${none.map(([label, key]) => linkBtn('section', label, `data-key="${key}" data-part="${esc(label)}"`)).join('')}</div>` : '';
}

// ── actions ───────────────────────────────────────────────────

const _needsChanged = () => { window.dispatchEvent(new Event('outis:needs-you-refresh')); refreshOverview(); };

async function _setWaiting(waiting) {
  const c = O.ctx;
  await apiJson(_url(''), { method: 'PATCH', body: { waiting }, fallback: 'Not saved' });
  await c.changed();
}

async function _onClick(e) {
  const c = O.ctx;
  const ent = e.target.closest('.project-col [data-ent]');
  if (ent) { openEntity(ent.dataset.ent); return; }
  const photo = e.target.closest('.project-col [data-sum="pic"]');
  if (photo) { openPic(c.detail(), photo.dataset.img); return; }
  const b = e.target.closest('[data-go]');
  if (!b) return;
  const { go, sid, id, key } = b.dataset;
  if (go === 'work' || go === 'timeline') c.openTab(go);
  else if (go === 'chat') c.openChat(sid);
  else if (go === 'helper') openHelper(id);
  else if (go === 'task') window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: { id } }));
  else if (go === 'project') c.openProject(id);
  else if (go === 'section') c.openSection(key, b.dataset.part);
  else if (go === 'album') openAlbum(c.detail());
  else if (go === 'goal') c.startGoal(c.detail().state?.goals || '');
  else if (go === 'retry') refreshOverview();
  else if (go === 'entry') entryMenu(b, c.pid, pageOf(c.pid).latest[Number(b.dataset.n)], { ...c.logCtx, onDone: () => c.changed() });
  else if (go === 'pause' || go === 'stop' || go === 'continue') {
    b.disabled = true;
    await (go === 'pause' ? pauseChat(sid) : go === 'stop' ? stopChat(sid) : b.dataset.helper ? continueHelper(b.dataset.helper) : continueChat(sid));
    _needsChanged();
    b.disabled = false;
  } else if (go === 'arrived') {
    const was = c.detail().waiting;
    b.disabled = true;
    try {
      await _setWaiting(null);
      uiModule.undoToastFor('No longer waiting', () => _setWaiting({ text: was.text, since: was.since }).catch(err => fail(err, 'Not undone')));
    } catch (err) { b.disabled = false; fail(err, 'Not saved'); }
  }
}

async function _onTick(e) {
  const t = e.target.closest('.project-tick');
  if (!t) return;
  const c = O.ctx, { id } = t.dataset;
  t.disabled = true;
  try {
    await tasksApi.completeItem(id, true);
    uiModule.undoToastFor('Task done', async () => { try { await tasksApi.completeItem(id, false); } catch (err) { fail(err, 'Not undone'); } c.changed(); });
  } catch (err) { t.checked = false; t.disabled = false; fail(err, 'Not saved'); return; }
  c.changed();
}

async function _onSubmit(e) {
  const f = e.target.closest('.project-quick');
  if (!f) return;
  e.preventDefault();
  const input = f.querySelector('input');
  const text = input.value.trim();
  if (!text || input.readOnly) return;
  input.readOnly = true;
  const c = O.ctx, kind = f.dataset.add;
  try {
    if (kind === 'task') await tasksApi.createItem({ title: text, project: c.pid });
    else await apiJson(_url('/log'), { method: 'POST', body: { text } });
    input.value = '';
  } catch (err) { fail(err, 'Not added'); }
  input.readOnly = false;
  await c.changed();
  $(`[data-add="${kind}"] input`)?.focus({ preventScroll: true });
}
