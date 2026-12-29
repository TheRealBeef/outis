import { mdToHtml } from '../ui/widgets/markdown.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { markUnconfirmedHtml } from '../vault/unconfirmed.js';
import { esc as _escape } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

const STATUS_LABEL = { pending: 'to walk', checking: 'now', checked: 'checked', skipped: 'skipped', later: 'to come back to' };
const ALONE_LABEL = { pending: 'to go', checked: 'reviewed' };

const _ticks = new Map();
document.addEventListener('change', (e) => {
  const cb = e.target.closest?.('.rw-ripple-cb');
  const rid = cb?.closest('.rw-ripple')?.dataset.rid;
  if (!rid) return;
  if (!_ticks.has(rid)) _ticks.set(rid, new Map());
  _ticks.get(rid).set(cb.dataset.path, cb.checked);
});

function _ticked(rid, row) {
  const v = _ticks.get(rid)?.get(row.path);
  return v === undefined ? !!row.apply : v;
}

function _stem(path) { return String(path || '').replace(/^.*\//, '').replace(/\.md$/i, ''); }

const _label = (p) => p?.label || _stem(p?.path);
const PLURAL = { memory: 'memories', entity: 'entities' };
/** Singular noun of the walk ('page' for the wiki). */
export const nounOf = (w) => w?.noun || 'page';
/** Plural noun: pages, memories, entities, lines, skills, projects. */
export const pluralOf = (w) => PLURAL[nounOf(w)] || `${nounOf(w)}s`;
const _cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);

/** True when the run has a walk or ripple batch to show. */
export function hasWalk(run) {
  const w = run?.review_walk;
  return !!(w && ((w.pages || []).length || (w.ripples || []).length));
}

/** "Page 4 of 12 · 3 checked · 1 skipped · 8 to walk" (also the summary bar's walk line). */
export function progressText(w) {
  const c = w?.counts || {};
  const total = c.total || 0;
  const at = w?.current && !w.done ? (w.index ?? -1) + 1 : 0;
  const [seen, left] = w?.alone ? ['reviewed', 'to go'] : ['checked', 'to walk'];
  return [at ? `${_cap(nounOf(w))} ${at} of ${total}` : (w?.done ? `Through all ${total} ${pluralOf(w)}` : `${total} ${pluralOf(w)}`),
    `${c.checked || 0} ${seen}`, `${c.skipped || 0} skipped`, `${c.pending || 0} ${left}`, ...(c.later ? [`${c.later} to come back to`] : [])].join(' · ');
}

export function progressHtml(w, esc) {
  const c = w.counts || {};
  const total = c.total || 0;
  const done = (c.checked || 0) + (c.skipped || 0);
  const pct = total ? Math.round(100 * done / total) : 0;
  return `<div class="rw-progress"><span class="rev-bar" role="img" aria-label="${pct}% walked"><span class="rev-bar-fill" style="width:${pct}%"></span></span>`
    + `<span class="project-muted rw-progress-text">${esc(progressText(w))}</span></div>`;
}

/** Pages a finished walk left with an open question. */
const _left = (w) => (w?.done ? (w.pages || []).filter(p => p.status === 'later') : []);

function _leftHtml(w, run, esc) {
  const left = _left(w);
  if (!left.length || run.status !== 'active') return '';
  const n = left.reduce((sum, p) => sum + (p.open || 0), 0);
  return `<div class="rw-side"><h6 class="rw-sub">${n} question${n === 1 ? '' : 's'} left: ${left.map(p => esc(_label(p))).join(', ')}</h6>`
    + `<div id="review-page-questions" class="rw-questions" data-pid="${esc(run.project_id)}" data-page="" data-noun="${esc(nounOf(w))}"></div>`
    + `<div class="rw-buttons">${left.map(p => `<button type="button" class="memory-toolbar-btn" data-act="walk" data-go="skip" data-path="${esc(p.path)}" title="Unanswered; ${esc(_label(p))} stays not checked">Leave as it is${left.length > 1 ? `: ${esc(_label(p))}` : ''}</button>`).join('')}</div></div>`;
}

/** True while the user walks the pages (started, not done). */
export const walking = (run) => !!(run?.review_walk?.started && !run.review_walk.done);

function _buttonsHtml(w, run, esc = _escape) {
  const working = run.status === 'active' && run.phase === 'working';
  if (!w.started) {
    return working ? `<div class="rw-buttons"><button type="button" class="memory-toolbar-btn project-primary" data-act="walk" data-go="start">Start the walk</button></div>` : '';
  }
  const n = nounOf(w);
  if (w.done) return `<div class="rw-buttons"><span class="project-muted">${w.alone ? 'Done. Skipped ones stay not reviewed.' : `Every ${esc(n)} walked.`}</span><button type="button" class="memory-toolbar-btn" data-act="walk" data-go="back">Back</button></div>`;
  const alone = !!w.alone;
  const b = (go, label, title, primary = false) => `<button type="button" class="memory-toolbar-btn${primary ? ' project-primary' : ''}" data-act="walk" data-go="${go}" title="${title}">${label}</button>`;
  return `<div class="rw-buttons">`
    + b('back', 'Back', `The previous ${n}`)
    + b('skip', 'Skip', alone ? `Go on; this ${n} stays not reviewed` : `Leave this ${n} unchecked and go on`)
    + b('next', alone ? 'Looks right, next' : 'Next', alone ? `Reviewed today, go on` : `This ${n} is right: checked, go on`, true)
    + (alone ? '<button type="button" class="memory-toolbar-btn" data-act="walk-pause" title="Back to the board; Review… carries on here">Pause</button>' : '')
    + `</div>`;
}

function _pagesHtml(w, esc) {
  const pages = w.pages || [];
  if (!pages.length) return '';
  return `<details class="rw-pages"><summary class="project-muted">All ${pages.length} ${esc(pluralOf(w))}</summary><ul class="project-plain-list">`
    + pages.map(p => `<li><button type="button" class="project-strip-link" data-act="walk" data-go="goto" data-path="${esc(p.path)}" title="Go to this ${esc(nounOf(w))}">${esc(_label(p))}</button>`
      + ` <span class="rw-status" data-status="${esc(p.status)}">${esc((w.alone && ALONE_LABEL[p.status]) || STATUS_LABEL[p.status] || p.status)}</span>`
      + (p.open ? ` <span class="project-muted">${p.open} open</span>` : '') + `</li>`).join('')
    + `</ul></details>`;
}

function _diffHtml(before, after, esc) {
  return `<div class="rw-diff"><del>${esc(before)}</del><ins>${esc(after) || '<em>(removed)</em>'}</ins></div>`;
}

function _rippleHtml(r, esc) {
  const rows = (r.rows || []).map((row, i) => `<li class="rw-ripple-row">`
    + `<label class="rw-ripple-pick"><input type="checkbox" class="rw-ripple-cb" data-path="${esc(row.path)}"${_ticked(r.id, row) ? ' checked' : ''} aria-label="Apply to ${esc(_stem(row.path))}">`
    + `<button type="button" class="project-strip-link" data-act="open-note" data-path="${esc(row.path)}">${esc(_stem(row.path))}</button></label>`
    + `<span class="project-muted rw-ripple-why">${esc(row.apply ? 'Agent: fix here' : 'Agent: leave it, still true here')}${row.reason ? ` · ${esc(row.reason)}` : ''}</span>`
    + _diffHtml(row.before, row.after, esc) + `</li>`).join('');
  return `<div class="rw-ripple" data-rid="${esc(r.id)}"><h6 class="rw-sub">Same fix elsewhere?</h6>`
    + `<p class="rw-ripple-head"><del>${esc(r.from)}</del> → <ins>${esc(r.to)}</ins>${r.why ? ` <span class="project-muted">(${esc(r.why)})</span>` : ''}</p>`
    + `<p class="project-muted">The agent ticked the pages where the correction holds; untick any where the old statement is still true.</p>`
    + `<ul class="project-plain-list rw-ripple-rows">${rows}</ul><div class="rw-buttons">`
    + `<button type="button" class="memory-toolbar-btn project-primary" data-act="ripple-apply" data-rid="${esc(r.id)}">Apply ticked</button>`
    + `<button type="button" class="memory-toolbar-btn" data-act="ripple-dismiss" data-rid="${esc(r.id)}">Dismiss</button></div></div>`;
}

const _nounOfRun = (run) => run?.review_walk?.noun || ({ memories: 'memory', entities: 'entity', rules: 'line', skills: 'skill', projects: 'project' })[run?.review_slice?.list] || 'page';
const _intro = (w) => `Go through each ${nounOf(w)} with the agent: it asks what it inferred or doubts, you confirm, correct or add.`;

/** Pointer on Work to the Review tab ('' = not a review run at work). */
export function pointerHtml(run, esc, icon) {
  if (!run?.review_slice || run.status !== 'active' || run.phase !== 'working') return '';
  const w = run.review_walk || {};
  const line = w.started ? progressText(w) : _intro(w);
  return `<div class="rw-pointer"><span class="project-field-label">Walk through the ${esc(pluralOf(run.review_walk || { noun: _nounOfRun(run) }))}</span><span class="project-muted">${esc(line)}</span>`
    + `<button type="button" class="memory-toolbar-btn project-primary" data-act="review-tab">${icon('open', 11)}<span>Review tab</span></button></div>`;
}

/** The Review tab's walk ('' = nothing to show): progress, moves, the page beside its questions, all pages. */
export function walkHtml(run, esc) {
  if (!hasWalk(run)) {
    if (run?.review_slice && run.status === 'active' && run.phase === 'working') {
      return `<p class="project-muted">${esc(_intro({ noun: _nounOfRun(run) }))}</p>${_buttonsHtml({ started: false }, run)}`;
    }
    return run?.review_slice ? '<p class="project-muted">The walk starts after you press Start on the plan (under Work).</p>' : '';
  }
  const w = run.review_walk;
  const cur = w.current;
  const page = cur && !w.done ? (w.list === 'projects' && !cur.item?.gone ? `<div class="rw-page rw-item rw-project" data-item="1" data-project="${esc(cur.item?.id || '')}"></div>` : cur.item ? _itemHtml(cur, esc) :
    `<div class="rw-page" data-path="${esc(cur.path)}"><div class="rw-page-head"><span class="rw-title">${esc(_label(cur))}</span>`
      + `<button type="button" class="project-strip-link" data-act="open-note" data-path="${esc(cur.path)}" title="Open in the wiki">${esc(cur.path)}</button></div>`
      + `<div class="rw-page-body project-muted">Loading the ${esc(nounOf(w))}…</div></div>`)
    : '';
  const side = page ? `<div class="rw-side"><h6 class="rw-sub">Questions on this ${esc(nounOf(w))}</h6>`
    + `<div id="review-page-questions" class="rw-questions" data-pid="${esc(run.project_id)}" data-page="${esc(cur.path)}" data-noun="${esc(nounOf(w))}"></div></div>` : '';
  return progressHtml(w, esc) + _buttonsHtml(w, run, esc)
    + (page ? `<div class="rw-grid">${page}${side}</div>` : _leftHtml(w, run, esc))
    + _pagesHtml(w, esc);
}

/** A list item beside its questions: label, where it lives (its page opens in the wiki), its text. */
function _itemHtml(cur, esc) {
  const it = cur.item || {};
  const open = it.page ? `<button type="button" class="project-strip-link" data-act="open-note" data-path="${esc(it.page)}" title="Open its page in the wiki">${esc(it.page)}</button>` : '';
  const state = it.reviewed ? `reviewed ${esc(it.reviewed)}` : 'never reviewed';
  return `<div class="rw-page rw-item" data-path="${esc(cur.path)}" data-item="1"><div class="rw-page-head"><span class="rw-title">${esc(it.label || cur.label || cur.path)}</span>${open}</div>`
    + `<p class="project-muted rw-item-where">${esc(it.where || '')} · ${state}</p>`
    + `<div class="rw-page-body">${it.text ? _render(it.text) : '<p class="project-muted">(no text)</p>'}</div></div>`;
}

/** Ripple batches waiting for the user ('' = none). */
export function ripplesHtml(run, esc) {
  return (run?.review_walk?.ripples || []).map(r => _rippleHtml(r, esc)).join('');
}

function _noneText(w, noun) {
  if (!w?.alone) return `No open questions on this ${noun}: read it with the agent for anything missing, then Next.`;
  if (w.ahead?.state === 'preparing') return 'Looking for questions; no need to wait.';
  if (w.ahead?.state === 'off') return `No questions: ${w.ahead.why}`;
  return `No questions on this ${noun}.`;
}

let _slot = null;

/** Put the kept questions slot back after a redraw (same page) and fill it with that page's open cards. */
export async function fillQuestions(root, run) {
  const fresh = root?.querySelector('#review-page-questions');
  if (!fresh) return;
  const pid = fresh.dataset.pid, page = fresh.dataset.page;
  if (_slot && _slot.pid === pid && _slot.page === page && _slot.el !== fresh) fresh.replaceWith(_slot.el);
  else if (!_slot || _slot.el !== fresh) _slot = { pid, page, el: fresh };
  const el = _slot.el;
  document.dispatchEvent(new CustomEvent('outis:review-page-questions', { detail: { el, pid, page, run } }));
  try {
    const { mountQuestionCards, holdQuestions, fetchQuestions } = await import('../questions/card.js');
    if (holdQuestions(el)) return;
    const pages = page ? [page] : _left(run?.review_walk).map(p => p.path);
    const cards = (await fetchQuestions({ project_id: pid, status: 'open' }))
      .filter(c => (c.source === 'walk' ? (pages.includes(c.page) || (c.questions || []).some(q => pages.includes(q?.item)))
        : (c.questions || []).some(q => pages.includes(q?.about?.path))));
    if (!el.isConnected || holdQuestions(el)) return;
    mountQuestionCards(el, cards, { surface: 'review' });
    const none = el.querySelector(':scope > .rw-none');
    if (cards.length || !page) { none?.remove(); return; }
    const text = _noneText(run?.review_walk, el.dataset.noun || 'page');
    if (none) none.textContent = text;
    else el.insertAdjacentHTML('beforeend', `<p class="project-muted rw-none">${_escape(text)}</p>`);
  } catch (_) { /* the question system shows its own errors */ }
}

function _render(body) {
  const pills = [];
  const src = String(body || '').replace(/!?\[\[([^[\]\n]+?)\]\]/g, (_m, raw) => {
    pills.push(raw.split('|').pop().split('#')[0]);
    return `RWLINK${pills.length - 1}X`;
  });
  let html;
  try { html = mdToHtml(src); } catch (_) { html = _escape(src); }
  html = html.replace(/RWLINK(\d+)X/g, (_m, i) => {
    return `<span class="rw-link">${_escape(pills[Number(i)] || '')}</span>`;
  });
  return markUnconfirmedHtml(html);
}

/** Fill the current page's reading view (fetched; redrawn only when its text changed). */
export async function fillWalkPage(root) {
  const box = root?.querySelector('.rw-page');
  const out = box?.querySelector('.rw-page-body');
  if (!box || !out || box.dataset.item) return;
  const path = box.dataset.path;
  try {
    const page = await apiJson(`/api/vault/page?path=${encodeURIComponent(path)}`);
    if (!box.isConnected || box.dataset.path !== path) return;
    const body = String(page.body || '');
    if (out._body === body) return;
    out._body = body;
    out.classList.remove('project-muted');
    out.innerHTML = _render(body) || '<p class="project-muted">(empty page)</p>';
  } catch (e) {
    if (out.isConnected) out.textContent = errorText(e, 'The page could not be loaded.');
  }
}

/** Walk / ripple buttons. ``post(path, body)`` hits /api/projects/<pid>/review/...; returns the run view. */
export async function onWalkAct(act, btn, { root, post }) {
  const box = btn.closest('.run-walk, .run-ripples, .rw-ripple, .rw-buttons') || btn.parentElement;
  const held = [...(box?.querySelectorAll('[data-act^="walk"], [data-act^="ripple-"]') || [])].filter(b => !b.disabled);
  const label = btn.textContent;
  held.forEach((b) => { b.disabled = true; });
  btn.setAttribute('aria-busy', 'true');
  if (btn.matches('.memory-toolbar-btn')) btn.textContent = `${label.trim()}…`;
  try {
    return await _walkAct(act, btn, { root, post });
  } finally {
    held.forEach((b) => { if (b.isConnected) b.disabled = false; });
    btn.removeAttribute('aria-busy');
    if (btn.isConnected && btn.matches('.memory-toolbar-btn')) btn.textContent = label;
  }
}

async function _walkAct(act, btn, { root, post }) {
  if (act === 'walk') {
    const body = { go: btn.dataset.go, at: root?.querySelector('#review-page-questions')?.dataset.page || undefined };
    if (btn.dataset.path) body.path = btn.dataset.path;
    return post('/walk', body);
  }
  const rid = btn.dataset.rid;
  if (act === 'ripple-dismiss') return post(`/ripple/${encodeURIComponent(rid)}`, { dismiss: true });
  if (act === 'ripple-apply') {
    const box = root.querySelector(`.rw-ripple[data-rid="${CSS.escape(rid)}"]`);
    const paths = [...(box?.querySelectorAll('.rw-ripple-cb:checked') || [])].map(cb => cb.dataset.path);
    if (!paths.length) throw new Error('Tick at least one page, or Dismiss.');
    return post(`/ripple/${encodeURIComponent(rid)}`, { paths });
  }
  return null;
}
