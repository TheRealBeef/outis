import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { esc } from '../ui/widgets/escape.js';
import { startReview, REVIEW_ICON } from '../vault/review.js';
import { pluralOf } from './reviewWalk.js';

/** Project kinds with the Review tab (src/constants.py REVIEW_PROJECT_KINDS). */
export const REVIEW_KINDS = new Set(['wiki_review', 'memory_review', 'entity_review', 'rules_review', 'skill_review', 'projects_review']);
/** Kinds whose project keeps a run: the reviews and Restructure. */
export const hasRun = (kind) => REVIEW_KINDS.has(kind) || kind === 'wiki_structure';

const FILTER_LABEL = {
  due: 'Due for review', all: 'All', unreviewed: 'Never reviewed', stale: 'Not reviewed in', kind: 'Of kind', type: 'Of type',
  category: 'In category', scope: 'In', waiting: 'Not in the wiki yet', no_facts: 'With no facts',
  status: 'With status', no_progress: 'No progress in', missing: 'Missing',
  folder: 'In folder', tag: 'With tag', query: 'Pages a search finds',
};
const KIND_WORD = { fact: 'facts', rule: 'rules', pref: 'preferences', target: 'targets' };
const _valueKinds = new Set(['kind', 'type', 'category', 'scope', 'folder', 'tag', 'status', 'missing']);
const _monthKinds = new Set(['stale', 'no_progress']);
const ALONE = 'One at a time: change its card right there, answer a question or two if there are any, then go on to the next. Nothing to wait for; stop any time and carry on later.';
/** How to review: mode -> [label, help, Start button]. */
export const MODES = {
  walk: ['Walk through', 'The agent walks the items with you: its questions beside each (quick ones several at a time, up to 10 on one card), you confirm, correct or add. Nothing changes before you press Start on its plan.', 'Start review'],
  restructure: ['Restructure', 'The agent reads the whole wiki and plans a new layout (moves, merges, new folders). Nothing moves before you press Start on it.', 'Start restructure'],
  updates: ['Check for updates', 'Proposes updated versions of your skills for new features. Nothing changes until you save one.', 'Check for updates'],
};

function _scopeLabel(v, labels = {}) { return v === 'global' ? 'the Rules page' : (labels[v] || String(v).replace(/^project:/, 'project ')); }
function _valueLabel(f, v, labels = {}) {
  if (f === 'scope') return _scopeLabel(v, labels);
  if (f === 'folder') return labels[v] || `${v}/`;
  if (f === 'tag') return `#${v}`;
  if (f === 'status' || f === 'missing') return labels[v] || v;
  return KIND_WORD[v] || v;
}

function _summaryHtml(info) {
  const s = info.summary;
  if (!s) return '';
  const parts = [`${s.unreviewed} not reviewed`, `${s.due} due`, `${s.changed} changed since review`];
  if (s.unconfirmed) parts.push(`${s.unconfirmed} with unconfirmed claims`);
  if (s.todo || s.needs_more) parts.push(`${(s.todo || 0) + (s.needs_more || 0)} with review to-dos`);
  const work = (info.projects || []).map(p => `<a class="review-start-at-work" href="#open=projects&id=${encodeURIComponent(p.id)}&tab=overview">${esc(p.name)}</a>`).join(', ');
  return `<p class="project-muted review-start-summary">${esc(`${s.total} pages: ${parts.join(', ')}.`)}</p>`
    + (work ? `<p class="project-muted review-start-work">Reviews at work: ${work}</p>` : '');
}

/** How rows (only with 2+ modes). */
export function modesHtml(info, preset = {}) {
  const modes = (info.modes || ['walk']).filter(m => MODES[m]);
  if (modes.length < 2) return '';
  const want = modes.includes(preset.mode) ? preset.mode : modes[0];
  return `<fieldset class="review-start-modes"><legend class="project-muted">How</legend>`
    + modes.map(m => `<label class="review-start-row review-start-mode"><input type="radio" name="review-start-mode" value="${m}"${m === want ? ' checked' : ''}>`
      + `<span>${esc(MODES[m][0])}</span> <span class="project-muted">${esc(MODES[m][1])}</span></label>`).join('')
    + `</fieldset>`;
}

/** Dialog body for one list (exported for tests). */
export function filtersHtml(info, preset = {}) {
  const counts = info.counts || {};
  const choices = info.choices || {};
  const rows = (info.filters || []).filter(f => f !== 'picked').map((f) => {
    const opts = choices[f] || [];
    if (_valueKinds.has(f) && !opts.length) return '';
    const checked = (preset.kind || info.default || 'all') === f ? ' checked' : '';
    let extra = '';
    if (_monthKinds.has(f)) {
      extra = ` <input type="number" class="styled-prompt-input review-start-months" min="1" max="120" value="${esc(String(preset.kind === f && preset.value ? preset.value : info.stale_months || 6))}" aria-label="Months"> months`;
    } else if (_valueKinds.has(f)) {
      extra = ` <select class="memory-sort-select review-start-value" data-for="${f}" aria-label="${esc(FILTER_LABEL[f])}">`
        + opts.map(v => `<option value="${esc(v)}"${preset.value === v ? ' selected' : ''}>${esc(_valueLabel(f, v, info.labels || {}))}</option>`).join('')
        + `</select>`;
    } else if (f === 'query') {
      extra = ` <input type="search" class="styled-prompt-input review-start-text" value="${esc(preset.kind === 'query' ? String(preset.value || '') : '')}" placeholder="Words in the pages" aria-label="Search">`;
    }
    const n = counts[f];
    return `<label class="review-start-row"><input type="radio" name="review-start-kind" value="${f}"${checked}>`
      + `<span>${esc(FILTER_LABEL[f] || f)}</span>${extra}`
      + (n !== undefined ? ` <span class="project-muted">(${n})</span>` : '') + `</label>`;
  }).join('');
  const modes = modesHtml(info, preset);
  const intro = modes ? '' : `<p class="project-muted">${esc(info.alone ? ALONE : MODES.walk[1])}</p>`;
  return _summaryHtml(info) + modes + intro
    + `<fieldset class="review-start-which"><legend class="project-muted">Which ${esc(pluralOf(info))}</legend>`
    + `<div class="review-start-rows" role="radiogroup" aria-label="Which ${esc(pluralOf(info))}">${rows}</div></fieldset>`;
}

/** The chosen mode (walk when the dialog has no How rows). */
export function modeFrom(form) {
  return form.querySelector('input[name="review-start-mode"]:checked')?.value || 'walk';
}

/** The chosen slice {list, kind, value} from the dialog form. */
export function sliceFrom(form, list) {
  const kind = form.querySelector('input[name="review-start-kind"]:checked')?.value || 'all';
  const row = form.querySelector(`input[name="review-start-kind"][value="${kind}"]`)?.closest('.review-start-row');
  let value = '';
  if (_monthKinds.has(kind)) value = Number(row?.querySelector('.review-start-months')?.value || 6);
  else if (_valueKinds.has(kind)) value = row?.querySelector('.review-start-value')?.value || '';
  else if (kind === 'query') value = (row?.querySelector('.review-start-text')?.value || '').trim();
  if (list === 'wiki') return kind === 'picked' ? { kind: 'paths', value } : { kind, value: kind === 'due' ? '' : value };
  return { list, kind, value };
}

/** Restructure: the Wiki structure project's run (made, reopened or continued); opens it on Work. */
export async function startRestructure(btn = null) {
  if (btn) btn.disabled = true;
  try {
    const data = await apiJson('/api/projects/restructure', { method: 'POST', body: {}, fallback: 'Restructure failed' });
    uiModule.showToast({ started: 'Restructure started: the agent reads the wiki, then proposes a structure.',
      resumed: 'Restructure resumed.', opened: 'Restructure is at work.' }[data.action] || 'Restructure');
    const m = await import('./index.js');
    await m.openProject(data.project_id, 'work');
    return data;
  } catch (e) {
    uiModule.showToast('Restructure: ' + (e.message || e));
    return null;
  } finally {
    if (btn && btn.isConnected) btn.disabled = false;
  }
}

async function _startMode(mode, form, list, btn) {
  if (mode === 'restructure') return startRestructure(btn);
  if (mode === 'updates') return { mode };  // opened once this dialog has closed (its Escape layer gone)
  const sl = sliceFrom(form, list);
  if (sl.kind === 'query' && !sl.value) { uiModule.showToast('Type what the pages should contain.'); return null; }
  return startReview(sl, btn);
}

function _syncMode(form, dlg) {
  const mode = modeFrom(form);
  const which = form.querySelector('.review-start-which');
  if (which) which.disabled = mode !== 'walk';
  if (which) which.hidden = mode !== 'walk';
  const b = dlg?.foot?.querySelector('.confirm-btn-primary');
  if (b && MODES[mode]) b.textContent = MODES[mode][2];
}

/** Review… for ``list`` (wiki | memories | entities | rules | skills | projects); ``preset`` {kind, value, mode} pre-picks. */
export async function openListReview(list, preset = {}) {
  const form = document.createElement('form');
  form.className = 'project-main-edit review-start-form';
  form.innerHTML = '<p class="project-muted">Loading…</p>';
  let info = null;
  const start = async (dlg) => {
    if (!info) return;
    const btn = dlg.foot.querySelector('.confirm-btn-primary');
    const data = await _startMode(modeFrom(form), form, list, btn);
    if (!data) return;
    dlg.close(data);
    if (data.mode === 'updates') {
      const m = await import('../agent/reviewUpdates.js?v=20261027b9');
      await m.openReviewUpdates('skills');
    }
  };
  form.addEventListener('submit', (e) => e.preventDefault());
  const dlg = uiModule.styledDialog({
    id: 'review-start-dialog', title: 'Review…', body: form, closeButton: true, className: 'review-start-box',
    buttons: [{ label: 'Cancel', value: null }, { label: 'Start review', kind: 'primary', onClick: start }],
  });
  try {
    const data = await apiJson(`/api/projects/review/lists?list=${encodeURIComponent(list)}`);
    info = (data.lists || [])[0];
    if (!info) throw new Error('Nothing to review here.');
    const title = dlg.titleEl;
    if (title) title.innerHTML = `${REVIEW_ICON} Review ${esc(info.label.toLowerCase())}…`;
    form.innerHTML = filtersHtml(info, preset);
    const pick = (e) => {
      const radio = e.target.closest('.review-start-row')?.querySelector('input[type="radio"]');
      if (radio && e.target !== radio) radio.checked = true;
    };
    form.addEventListener('focusin', pick);
    form.addEventListener('change', pick);
    form.addEventListener('change', () => _syncMode(form, dlg));
    form.addEventListener('click', (e) => { if (e.target.closest('.review-start-at-work')) dlg.close(null); });
    _syncMode(form, dlg);
  } catch (e) {
    form.innerHTML = `<p class="project-edit-error" role="alert">${esc(errorText(e, 'The lists could not be loaded.'))}</p>`;
  }
  return dlg.done;
}

/** "Review picked" of a Select bar: the picked items' review (``refs``: item refs, or entity ids). */
export function reviewPicked(list, refs, btn = null) {
  const value = [...refs].filter(Boolean);
  if (!value.length) return null;
  return startReview(list === 'wiki' ? { kind: 'paths', value } : { list, kind: 'picked', value }, btn);
}

/** "Review picked" button for a Select bar (disabled with nothing picked, like the bar's other actions). */
export function reviewPickedButton(id, onClick) {
  const b = document.createElement('button');
  b.type = 'button';
  b.id = id;
  b.className = 'memory-toolbar-btn review-start-btn';
  b.title = 'Walk through the picked ones with the agent';
  b.innerHTML = `${REVIEW_ICON}<span>Review picked</span>`;
  b.disabled = true;
  b.addEventListener('click', (e) => { e.preventDefault(); onClick(b); });
  return b;
}

/** "Review…" toolbar button for a list window. */
export function reviewButton(list, { cls = 'memory-toolbar-btn', preset = null, title = '' } = {}) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = `${cls} review-start-btn`;
  b.dataset.reviewList = list;
  b.title = title || 'Walk through these with the agent, one by one (it asks, you confirm, correct or add)';
  b.innerHTML = `${REVIEW_ICON}<span>Review…</span>`;
  b.addEventListener('click', (e) => { e.preventDefault(); openListReview(list, typeof preset === 'function' ? preset() : (preset || {})); });
  return b;
}

/** New project dialog: "Or review a list" row. ``close()`` shuts the New project dialog first. */
export function reviewListsHtml() {
  const lists = [['wiki', 'Wiki pages'], ['memories', 'Memories'], ['entities', 'Entities'], ['rules', 'Rules & preferences'], ['skills', 'Skills'], ['projects', 'Projects']];
  return `<div class="project-new-review"><span class="project-muted">Or review a list:</span>`
    + lists.map(([k, l]) => `<button type="button" class="project-strip-link" data-review-list="${k}">${esc(l)}</button>`).join('')
    + `</div>`;
}

/** Wire the row's buttons (``close``: closes the host dialog). */
export function wireReviewLists(root, close) {
  root.querySelectorAll('[data-review-list]').forEach((b) => b.addEventListener('click', (e) => {
    e.preventDefault();
    const list = b.dataset.reviewList;
    close?.();
    openListReview(list);
  }));
}

export default { openListReview, reviewButton, reviewPicked, reviewPickedButton, reviewListsHtml, wireReviewLists, filtersHtml, sliceFrom, modeFrom, modesHtml, startRestructure, MODES };
