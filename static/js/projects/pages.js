import uiModule, { undoToastFor } from '../ui/widgets/ui.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { renderLoading, renderError, emptyHtml } from '../ui/widgets/panelStates.js';
import { fmtDate } from '../ui/widgets/fmtTime.js';
import Storage from '../ui/boot/storage.js';
import { picHtml } from '../ui/widgets/picPreview.js';
import { initials } from './boardFilters.js';
import { openListReview } from './reviewStart.js';
import { btn, day, entryMenu, fail, fixEntry, legendHtml, lookWord, mark, menuAt, moreBtn, moveEntry, pickOne, rowHtml, send, small } from './logBits.js';

const PREFS_KEY = 'outis-project-pages';
const WEEK = 7 * 86400000;
const FOLD_OVER = 15;
const G = { view: '', host: null, ctx: null, data: {}, seq: 0, prefs: { q: '', area: '', mode: 'rows', show: 'open', back: 0, folded: null }, opened: new Set() };
const _at = (d) => new Date(`${d}T12:00:00`);
const _count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const _area = (p) => p.category || (p.one_off ? 'One-off' : 'No area');
const _areas = (rows) => [...new Set(rows.map(_area))].sort((a, b) => a.localeCompare(b));
const _save = () => { const { mode, show, folded } = G.prefs; Storage.setJSON(PREFS_KEY, { mode, show, folded }); };
const _link = (pid, name) => `<button type="button" class="project-card-link" data-pg="open" data-pid="${esc(pid)}" title="${esc(name)}">${esc(name)}</button>`;


const _hit = (text) => String(text || '').toLowerCase().includes(G.prefs.q.trim().toLowerCase());

const _kind = (p) => (p.one_off ? 'one-off' : p.status);
const KIND_WORDS = { done: 'done', archived: 'archived', 'one-off': 'one-off' };

/** Projects of the page's filters; a search keeps only the entries it finds unless the name matches. */
function _all(d) {
  return d.projects.filter(p => !p.topic && (!G.prefs.area || _area(p) === G.prefs.area))
    .map(p => (_hit(p.name) ? p : { ...p, entries: p.entries.filter(e => _hit(e.text)), found: true }))
    .filter(p => p.entries.length || !p.found);
}
const _open = (p) => !KIND_WORDS[_kind(p)] || (_kind(p) === 'done' && p.entries.length > 0);
const _shown = (d) => (G.prefs.show === 'all' ? _all(d) : _all(d).filter(_open));

function _hiddenHtml(d) {
  if (G.prefs.show === 'all') return '';
  const out = _all(d).filter(p => !_open(p) && (G.prefs.mode === 'rows' || p.entries.length));
  if (!out.length) return '';
  const bits = Object.keys(KIND_WORDS).map(k => [k, out.filter(p => _kind(p) === k).length]).filter(([, n]) => n).map(([k, n]) => `${n} ${KIND_WORDS[k]}`);
  return `<button type="button" class="memory-toolbar-btn log-hidden" data-pg="show-all" title="Done projects with nothing logged in this time, archived and one-off projects. Click to show them">${small('eye')}<span>${out.length} hidden: ${bits.join(', ')}</span></button>`;
}

const _folded = (shown) => new Set(G.prefs.folded ?? (shown.length > FOLD_OVER ? _areas(shown) : []));

function _timelineHead(d) {
  const { mode, show, q, area, back } = G.prefs;
  const chip = (m, label, ic) => `<button type="button" class="memory-cat-chip project-board-chip${mode === m ? ' active' : ''}" data-pg="mode" data-v="${m}" aria-pressed="${mode === m}">${icon(ic, { size: 13 })}<span>${label}</span></button>`;
  return `<div class="todos-toolbar project-head project-board-head">
    <label class="todos-search project-board-search${q ? ' has-q' : ''}">${small('search')}<input type="search" data-pgf="q" value="${esc(q)}" placeholder="Search projects and entries" aria-label="Search projects and entries" autocomplete="off"></label>
    <label class="project-board-sel${area ? ' is-set' : ''}"><span class="project-muted">Area</span><select class="memory-sort-select" data-pgf="area" aria-label="Area"><option value="">Any</option>${_areas(d.projects.filter(p => !p.topic && (show === 'all' || _open(p) || _area(p) === area))).map(a => `<option${a === area ? ' selected' : ''}>${esc(a)}</option>`).join('')}</select></label>
    <label class="project-board-sel${show === 'all' ? ' is-set' : ''}"><span class="project-muted">Show</span><select class="memory-sort-select" data-pgf="show" aria-label="Show projects"><option value="open">Active and paused</option><option value="all"${show === 'all' ? ' selected' : ''}>All</option></select></label>
    <span class="project-board-group" role="group" aria-label="Show as">${chip('rows', 'Rows', 'list')}${chip('journal', 'Journal', 'file-text')}</span>
    <span class="log-range">${btn('earlier', 'Earlier', { ic: 'chevron-left', attrs: d.older ? '' : 'disabled ' })}<span class="project-muted">${esc(day(d.start, { year: true }))} to ${esc(day(d.end, { year: true }))}</span>${back ? btn('later', 'Later', { ic: 'chevron-right' }) : ''}</span>
  </div>`;
}

function _rowsHtml(d) {
  const shown = _shown(d);
  if (!shown.length) return emptyHtml({ icon: 'search', text: G.prefs.q || G.prefs.area ? 'Nothing matches.' : 'No projects yet.' });
  const start = _at(d.start), n = d.weeks;
  const week = (x) => Math.min(n - 1, Math.max(0, Math.floor((_at(x) - start) / WEEK + 0.01)));
  const weekDay = (w) => new Date(start.getTime() + w * WEEK);
  const months = Array.from({ length: n }, (_, w) => w).filter(w => weekDay(w).getDate() <= 7)
    .map(w => `<span style="grid-column:${w + 1} / span ${Math.min(4, n - w)}">${esc(fmtDate(weekDay(w), { day: false }))}</span>`).join('');
  const track = (cells, cls = '') => `<div class="log-track${cls}">${cells}</div>`;
  const areas = _areas(shown).map(a => {
    const rows = shown.filter(p => _area(p) === a);
    const counts = Array(n).fill(0), made = Array(n).fill(0);
    rows.forEach(p => p.entries.forEach(e => { const w = week(e.day); counts[w] += 1; if (e.look === 'progress') made[w] += 1; }));
    return { a, rows, counts, made };
  });
  const max = Math.max(1, ...areas.flatMap(x => x.counts));
  const folded = _folded(shown);
  const line = (p) => {
    const cells = {};
    p.entries.forEach(e => { (cells[week(e.day)] ||= []).push(e); });
    const since = p.waiting && (p.progress?.at || p.waiting.since).slice(0, 10);
    const wait = since && since <= d.end ? `<span class="log-wait" style="grid-column:${week(since) + 1} / -1" title="${esc(`Waiting on ${p.waiting.text}`)}"></span>` : '';
    const marks = Object.entries(cells).map(([w, es]) => `<span class="log-cell" style="grid-column:${Number(w) + 1}">${es.map(e => {
      const words = esc(`${lookWord(e)}: ${e.text} (${day(e.day)})`);
      return `<button type="button" class="log-hit" data-pg="entry" ${_entryAttrs(p, e)} title="${words}" aria-label="${words}">${mark(e.look)}</button>`;
    }).join('')}</span>`).join('');
    return `<button type="button" class="log-name" data-pg="open" data-pid="${esc(p.id)}" title="${esc(p.name)}"><span>${esc(p.name)}</span>${KIND_WORDS[p.status] && !p.one_off ? `<span class="project-muted">${KIND_WORDS[p.status]}</span>` : ''}</button>${track(wait + marks)}`;
  };
  const html = areas.map(({ a, rows, counts, made }) => {
    const shut = folded.has(a) && !G.prefs.q;
    const bars = counts.map((c, w) => (c ? `<span class="log-bar" style="grid-column:${w + 1};--h:${Math.max(0.15, c / max)};--p:${made[w] / c}" title="${esc(`${_count(c, 'entry', 'entries')}${made[w] ? `, ${made[w]} progress` : ''}, week of ${fmtDate(weekDay(w))}`)}"></span>` : '')).join('');
    return `<button type="button" class="log-name log-area" data-pg="fold" data-v="${esc(a)}" aria-expanded="${!shut}">${small(shut ? 'chevron-right' : 'chevron-down')}<span>${esc(a)}</span><span class="todos-nav-count">${rows.length}</span></button>${track(bars)}${shut ? '' : rows.map(line).join('')}`;
  }).join('');
  return `<div class="log-lines" style="--weeks:${n}"><span class="log-name log-corner"></span>${track(months, ' log-months')}${html}</div>
    <div class="log-foot">${legendHtml()}<span class="log-legend"><span><span class="log-wait log-wait-key"></span>Waiting on something</span></span></div>`;
}

const _entryAttrs = (p, e) => `data-pid="${esc(p.id)}" data-key="${esc(e.key)}" data-day="${esc(e.day)}"`;

function _journalHtml(d) {
  const all = _shown(d).flatMap(p => p.entries.map(e => ({ e, p }))).sort((a, b) => b.e.day.localeCompare(a.e.day));
  if (!all.length) return emptyHtml({ icon: 'search', text: G.prefs.q || G.prefs.area ? 'Nothing matches.' : 'Nothing is logged in this time. What happens on a project goes into its Log, by you or by Outis.' });
  const weeks = new Map();
  for (const x of all) {
    const at = _at(x.e.day);
    at.setDate(at.getDate() - ((at.getDay() + 6) % 7));
    const k = fmtDate(at, { year: true });
    weeks.set(k, [...(weeks.get(k) || []), x]);
  }
  return [...weeks].map(([k, xs]) => `<section class="log-week"><h6>Week of ${esc(k)}</h6>${xs.map(({ e, p }) => rowHtml(e, {
    where: _link(p.id, p.name) + (p.category ? ` · ${esc(p.category)}` : ''), tail: moreBtn('entry', _entryAttrs(p, e), 'Fix, move or open') })).join('')}</section>`).join('');
}

const timeline = {
  load: () => send('GET', `/timeline?one_off=true&back=${G.prefs.back}`),
  html: (d) => _timelineHead(d) + _hiddenHtml(d) + (G.prefs.mode === 'journal' ? _journalHtml(d) : _rowsHtml(d)),
  after: (el) => { const s = el.querySelector('.log-lines'); if (s) s.scrollLeft = s.scrollWidth; },
  act: {
    mode: (el) => { G.prefs.mode = el.dataset.v; _save(); _draw(); },
    fold: (el) => {
      const set = _folded(_shown(G.data.timeline));
      if (!set.delete(el.dataset.v)) set.add(el.dataset.v);
      G.prefs.folded = [...set]; _save(); _draw();
    },
    'show-all': () => { G.prefs.show = 'all'; _save(); _draw(); G.host.querySelector('[data-pgf="show"]')?.focus({ preventScroll: true }); },
    earlier: () => { G.prefs.back += G.data.timeline.weeks; _load(); },
    later: () => { G.prefs.back = Math.max(0, G.prefs.back - G.data.timeline.weeks); _load(); },
    entry: (el) => {
      const { pid, key } = el.dataset;
      const e = G.data.timeline.projects.find(p => p.id === pid)?.entries.find(x => x.key === key && x.day === el.dataset.day);
      if (e) entryMenu(el, pid, e, { projects: G.ctx.projects, onDone: _load, open: G.ctx.open, openChat: G.ctx.openChat });
    },
  },
};


const _ref = (i) => `data-from="${esc(i.from)}" data-key="${esc(i.key)}"`;

function _ideaHtml(i, topic) {
  const from = topic && i.from === topic.id ? 'written here' : i.from_name ? `from ${_link(i.from, i.from_name)}` : i.chat ? 'from a chat' : 'of no project';
  const hint = !topic && i.suggested;
  const act = topic ? moreBtn('idea-menu', `${_ref(i)} data-topic="${esc(topic.id)}"`, 'Move, fix or make a project')
    : `<span class="log-btns">${hint ? btn('idea-add', 'Add there', { ic: 'check', attrs: `${_ref(i)} data-to="${esc(hint.id || hint.name)}"` }) : ''}${btn('idea-topic', hint ? 'Other topic…' : 'Choose a topic…', { attrs: _ref(i) })}</span>`;
  return `<li class="log-idea"><span>${esc(i.text)}</span><span class="project-muted">${from}, ${esc(day(i.day))}</span>${hint ? `<span class="project-muted">Suggested topic: ${esc(hint.name)}</span>` : ''}${act}</li>`;
}

const ideas = {
  load: () => send('GET', '/ideas'),
  html: (d) => {
    const bare = d.unsorted.filter(i => !i.suggested).length;
    const card = (cls, head, body, foot = '') => `<article class="project-card log-topic${cls}"><header class="project-card-head"><h6 class="project-card-name">${head}</h6></header>${body}${foot}</article>`;
    return `<div class="todos-toolbar project-head project-board-head"><h5 class="todos-view-title project-title">Ideas</h5>
      ${bare || d.sorting ? btn('suggest', d.sorting ? 'Sorting…' : `Suggest topics (${bare})`, { ic: 'sparkles', attrs: d.sorting ? 'disabled ' : '', title: 'The agent suggests a topic for each unsorted idea; you add them' }) : ''}
      ${btn('idea-new', 'New idea', { ic: 'plus', primary: true })}</div>
      ${d.topics.length || d.unsorted.length ? '' : emptyHtml({ icon: 'lightbulb', text: 'No ideas yet. Ideas from your chats and project Logs are collected here and grouped into topics, across projects.' })}
      <div class="project-board-grid log-topics">
      ${d.unsorted.length ? card(' is-unsorted', `Not sorted yet (${d.unsorted.length})`, `<ul>${d.unsorted.map(i => _ideaHtml(i, null)).join('')}</ul>`) : ''}
      ${d.topics.map(t => card('', _link(t.id, t.name), `<span class="project-muted">${_count(t.ideas.length, 'idea')}, ${_count(t.projects.length, 'project')}</span>
        <ul>${t.ideas.map(i => _ideaHtml(i, t)).join('') || '<li class="project-muted">No ideas in it now.</li>'}</ul>`,
    `<footer class="log-btns">${btn('topic-project', 'Make a project', { ic: 'briefcase', attrs: `data-topic="${esc(t.id)}"` })}${btn('topic-story', 'Write it up', { ic: 'file-text', attrs: `data-topic="${esc(t.id)}"` })}</footer>`)).join('')}</div>`;
  },
  act: {
    suggest: async () => {
      G.data.ideas.sorting = true; _draw();
      try { await send('POST', '/ideas/suggest', {}); } catch (e) { fail(e); _load(); }
    },
    'idea-new': async () => {
      const text = await uiModule.styledPrompt('An idea of one project goes into that project\'s Log instead: open it, or tell Outis in a chat.', { title: 'New idea', maxLength: 600, multiline: true });
      if (text) await _go(() => send('POST', '/ideas', { text }), 'Idea added');
    },
    'idea-add': (el) => _place(el.dataset, el.dataset.to),
    'idea-topic': (el) => _chooseTopic(el.dataset),
    'idea-menu': (el) => {
      const ref = { from: el.dataset.from, key: el.dataset.key };
      const t = _topic(el.dataset.topic);
      const i = t.ideas.find(x => x.from === ref.from && x.key === ref.key);
      menuAt(el, [
        ...(i.from === t.id || !i.line ? [] : [{ label: 'Other topic…', icon: small('folder-input'), action: () => _chooseTopic(ref) }, { label: 'Out of this topic', icon: small('x'), action: () => _place(ref, '') }]),
        ...(i.line ? [{ label: 'Fix…', icon: small('square-pen'), action: () => fixEntry(i.from, i, _load) }] : []),
        { label: 'Make a project from it…', icon: small('briefcase'), action: () => _makeProject(t, [i.key]) },
      ]);
    },
    'topic-project': (el) => _makeProject(_topic(el.dataset.topic)),
    'topic-story': (el) => G.ctx.open(el.dataset.topic, 'story'),
  },
};

const _topic = (id) => G.data.ideas.topics.find(t => t.id === id);

async function _go(fn, said) {
  let out = null;
  try { out = await fn(); if (said) uiModule.showToast(said); } catch (e) { fail(e); }
  await _load();
  return out;
}

async function _place({ from, key }, topic) {
  const was = G.data.ideas.topics.find(t => t.ideas.some(i => i.from === from && i.key === key))?.id || '';
  const out = await _go(() => send('POST', '/ideas/place', { from, key, topic }));
  if (!out) return;
  G.ctx.changed();
  undoToastFor(out.topic ? `Added to ${out.topic.name}` : 'Taken out of its topic', () => _go(() => send('POST', '/ideas/place', { from, key, topic: was })));
}

async function _chooseTopic({ from, key }) {
  const hit = await pickOne('Which topic?', G.data.ideas.topics.map(t => ({ id: t.id, name: t.name, hint: _count(t.ideas.length, 'idea') })), { fresh: 'New topic', placeholder: 'Search, or name a new topic' });
  if (hit) _place({ from, key }, hit.id || hit.name);
}

async function _makeProject(t, keys = null) {
  const name = await uiModule.styledPrompt(keys ? 'The idea goes into its notes; the topic keeps it.' : `The ideas of ${t.name} go into its notes; the topic keeps them.`, { title: 'New project', placeholder: 'Name', confirmText: 'Make it' });
  const p = name && await _go(() => send('POST', `/ideas/${encodeURIComponent(t.id)}/project`, { name, keys }), `${name} made`);
  if (p) { await G.ctx.changed(); G.ctx.open(p.id); }
}


const _reviewPic = (p) => `<span class="log-review-pic">${p.picture ? picHtml(p.picture, { max: [64, 44], cls: 'project-card-pic' }) : `<span class="project-tile" aria-hidden="true">${esc(initials(p.name))}</span>`}</span>`;

/** One project of the review: `text` (HTML), its entries behind the count, `tail` (buttons). */
function _reviewRow(p, entries, text, tail = '') {
  const open = G.opened.has(p.id) && entries.length > 0;
  const pid = `data-pid="${esc(p.id)}"`;
  const toggle = entries.length ? `<button type="button" class="memory-toolbar-btn log-review-open" data-pg="entries" ${pid} aria-expanded="${open}" aria-label="${esc(`${_count(entries.length, 'entry', 'entries')} of ${p.name}`)}">${small(open ? 'chevron-down' : 'chevron-right')}<span>${_count(entries.length, 'entry', 'entries')}</span></button>` : '<span class="log-review-open"></span>';
  const rows = open ? `<div class="log-entries">${entries.map(e => rowHtml(e, { tail: `<span class="log-btns">${btn('fix', 'Fix', { attrs: `data-n="${e.n}"` })}${btn('wrong', 'Wrong project', { attrs: `data-n="${e.n}"` })}</span>` })).join('')}</div>` : '';
  return `<div class="log-review${entries.length ? '' : ' is-plain'}"${entries.length ? ` data-pg="entries" ${pid}` : ''}>${_reviewPic(p)}<span class="log-review-name">${_link(p.id, p.name)}</span><span class="log-review-text">${text}</span>${toggle}${tail}</div>${rows}`;
}

function _quietHtml(q, entries) {
  const pid = `data-pid="${esc(q.id)}"`;
  const when = esc(fmtDate(q.since, { year: true }));
  return _reviewRow(q, entries, `<span>${q.progress ? `Last progress ${when}${q.progress.note ? `: ${esc(q.progress.note)}` : ''}` : `No progress marked; last activity ${when}`}${q.waiting ? ` · waiting on ${esc(q.waiting.text)}` : ''}</span>
    ${q.last ? `<span class="project-muted">Last in the Log, ${esc(day(q.last.day))}: ${esc(q.last.text)}</span>` : ''}`,
  `<span class="log-btns">${btn('keep', 'Keep', { attrs: pid, title: 'Stays active; not asked again for a while' })}${btn('stage', 'Pause', { attrs: `${pid} data-v="paused"` })}${btn('stage', 'Done', { attrs: `${pid} data-v="done"` })}</span>`);
}

const _loggedHtml = (p, entries) => _reviewRow(p, entries, `<span>${mark(entries[0].look)} ${esc(entries[0].text)}</span><span class="project-muted">${esc(lookWord(entries[0]))}, ${esc(day(entries[0].day))}</span>`);

function _weeklyHtml(d) {
  const by = new Map();
  d.entries.forEach((e, n) => { const got = by.get(e.project.id) || { p: e.project, entries: [] }; got.entries.push({ ...e, n }); by.set(e.project.id, got); });
  const still = new Set(d.quiet.map(q => q.id));
  const rest = [...by.values()].filter(x => !still.has(x.p.id));
  const some = d.quiet_total > d.quiet.length ? `${d.quiet.length} of ${d.quiet_total}, quiet the longest` : _count(d.quiet_total, 'project');
  return `<div class="log-weekly">
    <section><h6>Quiet, decide on these</h6><p class="project-muted">${d.quiet.length ? `${some}. No progress for ${d.stale_days} days or more.` : `No active project has been without progress for ${d.stale_days} days.`}</p>
      ${d.quiet.map(q => _quietHtml(q, by.get(q.id)?.entries || [])).join('')}</section>
    <section><h6>Logged since ${esc(day(d.since))}</h6><p class="project-muted">${d.entries.length ? `${_count(d.entries.length, 'entry', 'entries')} in ${_count(by.size, 'project')}. Open a project to see them; correct only what is wrong.` : 'Nothing was logged.'}</p>
      ${rest.map(x => _loggedHtml(x.p, x.entries)).join('')}</section></div>`;
}

const weekly = {
  load: () => send('GET', '/weekly'),
  html: (d) => `<div class="todos-toolbar project-head project-board-head"><h5 class="todos-view-title project-title">Weekly review</h5>
      ${btn('review', 'Review projects one by one', { ic: 'circle-check', title: 'Go through the projects one at a time: fix the card, answer a question or two, next' })}<span class="project-muted">${d.done_at ? `Last done ${esc(fmtDate(d.done_at, { year: true }))}` : 'Not done yet'}</span>${btn('week-done', 'Review done', { ic: 'check', primary: !d.done_at || Date.now() - Date.parse(d.done_at) > 86400000 })}</div>
    ${_weeklyHtml(d)}`,
  act: {
    review: () => openListReview('projects'),
    entries: (el) => {
      const { pid } = el.dataset;
      if (!G.opened.delete(pid)) G.opened.add(pid);
      _draw();
      G.host.querySelector(`button[data-pg="entries"][data-pid="${CSS.escape(pid)}"]`)?.focus({ preventScroll: true });
    },
    fix: (el) => { const e = G.data.weekly.entries[el.dataset.n]; fixEntry(e.project.id, e, _load); },
    wrong: (el) => { const e = G.data.weekly.entries[el.dataset.n]; moveEntry(e.project.id, e, G.ctx.projects(), _load); },
    keep: (el) => _decide(el, 'stays active', (on) => send('POST', `/${el.dataset.pid}/keep`, { on })),
    stage: (el) => _decide(el, el.dataset.v === 'done' ? 'is done' : 'is paused', (on) => send('PATCH', `/${el.dataset.pid}`, { stage: on ? el.dataset.v : 'active' })),
    'week-done': async () => {
      const out = await _go(() => send('POST', '/weekly/done', {}));
      if (out) undoToastFor('Weekly review done', () => _go(() => send('POST', '/weekly/done', { at: out.before })));
    },
  },
};

async function _decide(el, words, set) {
  const { name } = G.data.weekly.quiet.find(x => x.id === el.dataset.pid);
  if (!await _go(() => set(true))) return;
  G.ctx.changed();
  undoToastFor(`${name} ${words}`, () => _go(() => set(false)).then(() => G.ctx.changed()));
}


const PAGES = { timeline, ideas, weekly };
export const PAGE_VIEWS = [['timeline', 'Timeline', 'calendar-range', 'What happened when, and where the gaps are'], ['ideas', 'Ideas', 'lightbulb', 'Which ideas belong together'],
  ['weekly', 'Weekly review', 'list-checks', 'What was logged, and what to do with quiet projects']];

/** `ctx`: {shown() -> view, open(pid, tab?), openChat(sid), projects() -> [{id, name, hint}], changed()}. */
export function renderPage(main, view, ctx) {
  G.ctx = ctx;
  if (G.view !== view || !G.host?.isConnected) {
    const { mode, show, folded } = Storage.getJSON(PREFS_KEY, {}) || {};
    Object.assign(G.prefs, { q: '', area: '', back: 0, mode: mode === 'journal' ? 'journal' : 'rows', show: show === 'all' ? 'all' : 'open', folded: Array.isArray(folded) ? folded : null });
  }
  G.view = view;
  main.innerHTML = '<div class="project-page"></div>';
  G.host = main.firstElementChild;
  G.host.addEventListener('click', _onClick);
  G.host.addEventListener('input', (e) => { const k = e.target.dataset?.pgf; if (k) { G.prefs[k] = e.target.value; if (k === 'show') _save(); _draw(); } });
  if (G.data[view]) _draw(); else renderLoading(G.host);
  return _load();
}

/** Live ping: the shown page again. */
export function refreshPage() { if (G.host?.isConnected && G.ctx.shown() === G.view) _load(); }

async function _load() {
  const seq = ++G.seq, { view, host } = G;
  try {
    const d = await PAGES[view].load();
    if (seq !== G.seq || !host.isConnected) return;
    G.data[view] = d;
    _draw();
  } catch (error) {
    if (seq === G.seq && host.isConnected) renderError(host, { text: "Couldn't load this page.", error, onRetry: _load });
  }
}

function _draw() {
  const { host, view } = G;
  const main = host.closest('.project-main');
  const top = main?.scrollTop || 0;
  const left = host.querySelector('.log-lines')?.scrollLeft;
  const f = document.activeElement?.closest?.('[data-pgf]');
  const field = f && host.contains(f) ? { key: f.dataset.pgf, at: f.selectionStart } : null;
  host.innerHTML = PAGES[view].html(G.data[view]);
  if (left == null) PAGES[view].after?.(host);
  else { const s = host.querySelector('.log-lines'); if (s) s.scrollLeft = left; }
  if (main) main.scrollTop = top;
  if (field) {
    const x = host.querySelector(`[data-pgf="${field.key}"]`);
    x?.focus({ preventScroll: true });
    if (field.at != null) x?.setSelectionRange?.(field.at, field.at);
  }
}

function _onClick(e) {
  const el = e.target.closest('[data-pg]');
  if (!el || el.disabled) return;
  if (el.dataset.pg === 'open') G.ctx.open(el.dataset.pid);
  else PAGES[G.view].act[el.dataset.pg]?.(el);
}
