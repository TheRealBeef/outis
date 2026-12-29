// Project page, Work: own tasks, the plans of every chat of the project, open items from its wiki pages.
import { esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';
import { errorHtml } from '../ui/widgets/panelStates.js';
import { fmtDate } from '../ui/widgets/fmtTime.js';
import { mountProjectTasks } from '../tasks/projectTasks.js';
import { stepDiff } from '../plans/change.js';
import { holdRedraw } from './questions.js';
import { mountRun, refreshRun } from './run.js';
import { loadPage, pageOf, box, linkBtn, toolBtn, helperWords, pauseChat, continueChat, answerPlanChange, openHelper, fail } from './pageData.js';

const W = { host: null, ctx: null, shown: new Set(), error: null };
const $ = (s) => W.host?.querySelector(s);
export const workShown = () => !!W.host?.isConnected && !!$('.project-work');

/** `ctx`: {pid, detail(), writable, openChat(sid), startGoal(), editPlan(path), gotPage(data), changed(),
 * run: the run card's ctx or null}; `toRun`: start at the run card. */
export function mountWork(host, ctx, { toRun = false } = {}) {
  if (W.ctx?.pid !== ctx.pid) W.shown = new Set();
  Object.assign(W, { host, ctx, error: null });
  host.innerHTML = `<div class="project-work"><div class="project-plan-edit"></div>
    ${box('tasks', 'My tasks', { body: '<div class="project-tasks-host"></div>' })}
    <div class="project-plans-slot"></div><div class="project-run-slot"></div>
    ${box('items', 'Open items from the wiki', { body: '<div class="project-open-items-host"></div>' })}</div>`;
  mountProjectTasks($('.project-tasks-host'), { id: ctx.pid, name: ctx.detail().name });
  import('../vault/openItems.js').then((m) => { if (host.isConnected) m.renderOpenItems($('.project-open-items-host'), { project: ctx.pid, compact: true }); })
    .catch(() => { /* card stays empty */ });
  $('.project-work').addEventListener('click', _onClick);
  $('.project-work').addEventListener('toggle', (e) => {
    const id = e.target.dataset?.plan;
    if (id) { if (e.target.open) W.shown.add(id); else W.shown.delete(id); }
  }, true);
  _draw();
  if (ctx.run) {
    const slot = $('.project-run-slot');
    mountRun(slot, ctx.run, 'work');
    if (toRun) _holdView(slot);
  }
  refreshWork();
}

/** Keep `el` in view while the cards above it load, until the user moves. */
function _holdView(el) {
  const go = () => { if (!el.hidden) el.scrollIntoView({ block: 'start' }); };
  const watch = new ResizeObserver(go);
  watch.observe(el.parentElement);
  const stop = () => watch.disconnect();
  setTimeout(stop, 3000);
  for (const type of ['wheel', 'pointerdown', 'keydown']) window.addEventListener(type, stop, { once: true, capture: true });
}

export async function refreshWork() {
  if (!workShown()) return;
  const { pid } = W.ctx;
  try {
    const d = await loadPage(pid);
    if (!d || !workShown() || W.ctx.pid !== pid) return;
    W.error = null;
    W.ctx.gotPage(d);
  } catch (e) { W.error = e; }
  if (!workShown() || W.ctx.pid !== pid) return;
  _draw();
  if (W.ctx.run) refreshRun();
}

const STATUS = { proposed: 'waiting for your Start', verifying: 'being checked' };

function _planHtml(p) {
  const chat = `chat "${esc(p.chat)}"`;
  const done = p.status === 'done';
  const words = [chat, STATUS[p.status] || (p.state === 'waiting' ? 'waiting for you' : p.state), p.helpers ? `${p.helpers} helper${p.helpers === 1 ? '' : 's'}` : ''].filter(Boolean).join(' · ');
  const step = (s) => {
    const live = !!s.helper && ['queued', 'running', 'waiting', 'paused'].includes(s.helper.status);
    const now = !s.done && (live || (s.current && p.state === 'running'));
    const look = s.done ? `<span class="project-step-mark is-done" role="img" aria-label="Done">${icon('check', { size: 10 })}</span>`
      : now ? '<span class="project-step-mark is-now" role="img" aria-label="Under way"></span>' : '<span class="project-step-mark" role="img" aria-label="To do"></span>';
    const side = s.helper && !s.done ? `<button type="button" class="project-box-link project-line-side" data-go="helper" data-id="${esc(s.helper.id)}">${esc([s.helper.label || s.helper.name, helperWords(s.helper)].filter(Boolean).join(' · '))}</button>` : '';
    return `<li class="project-line">${look}<div class="project-line-main">${esc(s.text)}${s.done && s.result ? `<div class="project-muted">${esc(s.result)}</div>` : ''}</div>${side}</li>`;
  };
  const steps = `<ul class="project-lines project-steps">${p.steps.map(step).join('')}</ul>`;
  const open = `data-sid="${esc(p.session_id)}"`;
  if (done) {
    const when = p.updated_at ? `finished ${fmtDate(p.updated_at)}` : 'finished';
    return `<details class="project-plan-done" data-plan="${esc(p.id)}"${W.shown.has(p.id) ? ' open' : ''}><summary class="project-line"><span class="project-line-main"><b>${esc(p.title)}</b> <span class="project-muted">${[chat, esc(when), `${p.total} step${p.total === 1 ? '' : 's'}`].join(' · ')}</span></span><span class="project-line-side project-plan-show">Show</span></summary>
      ${steps}<div class="project-line-btns">${toolBtn('chat', 'Open chat', open)}</div></details>`;
  }
  const w = W.ctx.writable;
  const hold = !w ? '' : ['paused', 'pausing'].includes(p.state) ? toolBtn('continue', 'Continue', open, true) : p.goal && p.state ? toolBtn('pause', 'Pause', open) : '';
  const change = p.change && w ? `<div class="project-change" data-change="${esc(p.id)}"><div class="project-change-head">A plan change waits for you</div><div class="project-change-diff"></div>
      <div class="project-actions">${toolBtn('change', 'Reject', `data-id="${esc(p.id)}" data-how="reject"`)}${toolBtn('change', 'Approve', `data-id="${esc(p.id)}" data-how="approve"`, true)}</div></div>` : '';
  return `<div class="project-plan"><div class="project-line project-plan-head"><div class="project-line-main"><b>${esc(p.title)}</b> <span class="project-muted">${words}</span></div>
      <span class="project-line-btns">${hold}${p.note && w ? toolBtn('edit', 'Edit text', `data-path="${esc(p.note)}"`) : ''}${toolBtn('chat', 'Open chat', open)}</span></div>${steps}${change}</div>`;
}

function _draw() {
  const slot = $('.project-plans-slot');
  const d = pageOf(W.ctx.pid);
  const w = W.ctx.writable;
  const tasks = $('[data-box="tasks"] .project-box-sub'), items = $('[data-box="items"] .project-box-sub');
  if (d) {
    tasks.textContent = d.counts.tasks ? `${d.counts.tasks} left` : '';
    items.textContent = d.counts.items || '';
    // a one-off project has no wiki pages of its own
    $('[data-box="items"]').hidden = !!W.ctx.detail().one_off && !d.counts.items;
  }
  if (holdRedraw(slot)) return;
  const none = 'No plans yet. A chat with a goal makes one and works through it; so does any chat with Plan on.';
  if (d && !d.plans.length && W.ctx.run) { slot._html = ''; slot.innerHTML = ''; return; }
  const body = d ? d.plans.map(_planHtml).join('') || `<p class="project-muted">${w ? none : 'No plans.'}</p>`
    : W.error ? errorHtml({ text: "Couldn't load the plans.", error: W.error, action: { label: 'Retry', data: { go: 'retry' } } }) : '<p class="project-muted">Loading…</p>';
  const html = box('plans', 'Agent plans', { links: w ? linkBtn('goal', 'Start a chat with a goal') : '', body });
  if (slot._html === html) return;
  const at = slot.contains(document.activeElement) ? document.activeElement : null;
  const key = at?.dataset.go ? `[data-go="${at.dataset.go}"]${at.dataset.sid ? `[data-sid="${CSS.escape(at.dataset.sid)}"]` : ''}${at.dataset.id ? `[data-id="${CSS.escape(at.dataset.id)}"]` : ''}` : '';
  slot._html = html;
  slot.innerHTML = html;
  for (const el of slot.querySelectorAll('[data-change]')) {
    const p = d.plans.find(x => x.id === el.dataset.change);
    el.querySelector('.project-change-diff').appendChild(stepDiff(p.change.diff));
  }
  if (key) slot.querySelector(key)?.focus({ preventScroll: true });
}

async function _onClick(e) {
  const b = e.target.closest('[data-go]');
  if (!b) return;
  const c = W.ctx, { go, sid, id } = b.dataset;
  if (go === 'goal') c.startGoal('');
  else if (go === 'chat') c.openChat(sid);
  else if (go === 'helper') openHelper(id);
  else if (go === 'edit') c.editPlan(b.dataset.path);
  else if (go === 'retry') refreshWork();
  else if (go === 'pause' || go === 'continue') {
    b.disabled = true;
    await (go === 'pause' ? pauseChat(sid) : continueChat(sid));
    b.disabled = false;
    window.dispatchEvent(new Event('outis:needs-you-refresh'));
    refreshWork();
  } else if (go === 'change') {
    const p = pageOf(c.pid).plans.find(x => x.id === id);
    b.closest('.project-actions').querySelectorAll('button').forEach(x => { x.disabled = true; });
    try { await answerPlanChange(p, b.dataset.how); } catch (err) { fail(err, 'Not answered'); }
    $('.project-plans-slot')._html = '';
    window.dispatchEvent(new Event('outis:needs-you-refresh'));
    refreshWork();
  }
}
