// Project page, Timeline tab: the whole Log with its editing, then goals, deadlines and events.
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { mdToHtml } from '../ui/widgets/markdown.js';
import { wikiLinksToLabels } from '../ui/widgets/wikiLinkText.js';
import { errorHtml } from '../ui/widgets/panelStates.js';
import { mountTimeline } from '../ui/widgets/timeline.js';
import { holdRemoteImages } from '../workspace/files.js';
import { mark, lookWord, day, moreBtn, entryMenu, legendHtml } from './logBits.js';
import { openWikiPath } from './spot.js';
import { box, linkBtn, toolBtn, put, fail } from './pageData.js';

const PAGE = 60;
const T = { host: null, ctx: null, data: null, error: null, images: false, max: PAGE };
const $ = (s) => T.host?.querySelector(s);
const _url = (tail) => `/api/projects/${encodeURIComponent(T.ctx.pid)}${tail}`;
export const logShown = () => !!T.host?.isConnected && !!$('.project-timeline-tab');

/** `ctx`: {pid, writable, paged (it has wiki pages for goals and events), changed(), logCtx}. */
export function mountLogTab(host, ctx) {
  Object.assign(T, { host, error: null, max: PAGE }, T.ctx?.pid === ctx.pid ? {} : { data: null, images: false });
  T.ctx = ctx;
  host.innerHTML = `<div class="project-timeline-tab"><div class="project-log-slot"></div>
    ${ctx.paged ? box('events', 'Goals, deadlines and events', { body: '<div class="project-events-host"></div>' }) : ''}</div>`;
  $('.project-timeline-tab').addEventListener('click', _onClick);
  $('.project-timeline-tab').addEventListener('submit', _onSubmit);
  _draw();
  refreshLog();
  if (ctx.paged) mountTimeline($('.project-events-host'), { type: 'project', id: ctx.pid }, { without: 'log' });
}

export async function refreshLog() {
  if (!logShown()) return;
  const { pid } = T.ctx;
  let data = null, error = null;
  try { data = await apiJson(_url('/entries')); } catch (e) { error = e; }
  if (!logShown() || T.ctx.pid !== pid) return;
  if (data) T.data = data;
  T.error = error;
  _draw();
}

function _body() {
  if (!T.data) return T.error ? errorHtml({ text: "Couldn't load the Log.", error: T.error, action: { label: 'Retry', data: { go: 'retry' } } }) : '<p class="project-muted">Loading…</p>';
  const { entries } = T.data;
  const w = T.ctx.writable;
  let held = 0, year = '';
  const row = (e, n) => {
    let html = mdToHtml(wikiLinksToLabels(e.raw || e.text));
    if (!T.images) { const safe = holdRemoteImages(html); held += safe.held; html = safe.html; }
    const y = (e.day || '').slice(0, 4);
    const head = y !== year ? `<li class="project-log-year">${esc(y || 'No date')}</li>` : '';
    year = y;
    return `${head}<li class="project-line">${mark(e.look)}<div class="project-line-main"><div class="project-md">${html}</div><span class="project-muted">${[esc(lookWord(e)), e.by ? esc(e.by) : ''].filter(Boolean).join(' · ')}</span></div><span class="project-line-side">${esc(day(e.day))}</span>${w || e.chat ? moreBtn('entry', `data-go="entry" data-n="${n}"`, 'Actions') : ''}</li>`;
  };
  const rows = entries.slice(0, T.max).map(row).join('');
  const left = entries.length - T.max;
  return `${w ? '<form class="project-quick" autocomplete="off"><input class="styled-prompt-input" maxlength="600" placeholder="Add an entry (progress, decision, problem…)" aria-label="Add a Log entry"></form>' : ''}
    ${held ? `<div class="todo-field-row trust-actions"><span class="todo-hint">Remote images held back: Log lines can come from outside sources, and loading them tells their server you opened it.</span>${toolBtn('images', 'Load images')}</div>` : ''}
    ${rows ? `${legendHtml()}<ul class="project-lines">${rows}</ul>` : '<p class="project-muted">No entries yet. Recaps, plan steps, outside agents and you add dated lines.</p>'}
    ${left > 0 ? `<div>${toolBtn('more', `Show ${Math.min(left, PAGE)} more of ${left}`)}</div>` : ''}`;
}

function _draw() {
  const links = `${T.ctx.writable ? '<button type="button" class="project-box-link" data-act="recap" title="Add what the project\'s latest chat did"><span>Update now</span></button>' : ''}${T.data?.path ? linkBtn('page', 'Open Log') : ''}`;
  put($('.project-log-slot'), box('log', 'Log', { sub: T.data?.entries.length || '', links, body: _body() }));
}

function _onClick(e) {
  const b = e.target.closest('[data-go]');
  if (!b) return;
  const c = T.ctx, { go } = b.dataset;
  if (go === 'entry') {
    const entry = T.data.entries[Number(b.dataset.n)];
    entryMenu(b, c.pid, c.writable ? entry : { ...entry, line: '' }, { ...c.logCtx, onDone: () => { refreshLog(); c.changed(); } });
  } else if (go === 'page') openWikiPath(T.data.path);
  else if (go === 'images') { T.images = true; _draw(); }
  else if (go === 'more') { T.max += PAGE; _draw(); }
  else if (go === 'retry') refreshLog();
}

async function _onSubmit(e) {
  const f = e.target.closest('.project-quick');
  if (!f) return;
  e.preventDefault();
  const input = f.querySelector('input');
  const text = input.value.trim();
  if (!text || input.readOnly) return;
  input.readOnly = true;
  try {
    await apiJson(_url('/log'), { method: 'POST', body: { text } });
    input.value = '';
    uiModule.showToast('Added to the Log');
  } catch (err) { fail(err, 'Not added'); }
  input.readOnly = false;
  await refreshLog();
  $('.project-quick input')?.focus({ preventScroll: true });
}
