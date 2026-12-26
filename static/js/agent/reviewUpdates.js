import { renderDraftCard } from './draftCard.js?v=20261027b9';
import { buildToolWindow } from '../ui/window/shell.js';
import { raise as raiseWindow } from '../ui/window/toolWindowZOrder.js';
import { emptyState } from '../ui/widgets/panelStates.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { el } from '../ui/widgets/dom.js';
import { subscribe as liveSubscribe, touches as liveTouches, debounce as liveDebounce } from '../ui/live.js';
import { BACKSTOP_MS } from '../ui/widgets/statusChip.js';

const API = '/api/review-updates';
const LABELS = { automations: 'Automations', skills: 'Skills' };
const ITEM_LABELS = {
  queued: 'Waiting', reviewing: 'Reviewing…', proposed: 'Proposed below', unchanged: 'No change needed',
  rejected: 'Not proposed', failed: 'Failed',
};

let _state = null;  // {type, modal, win, follow}

const REVIEW_ICON = drawIcon('refresh-cw', { size: 14 });

function _q(sel) { return _state && _state.modal ? _state.modal.querySelector(sel) : null; }

function _setStatus(text) {
  const box = _q('.review-updates-status');
  if (box) box.textContent = text || '';
}

function _renderEstimate(est) {
  const box = _q('.review-updates-estimate');
  if (!box) return;
  const c = est.counts || {};
  const noun = _state.type === 'skills' ? 'skills of yours' : 'automations';
  const parts = [`${c.total || 0} ${noun}, ${c.flagged || 0} use outdated tools or miss newer guidance`];
  if (c.to_check) parts.push(`${c.to_check} agent-made to check again`);
  if (c.skipped) parts.push(`${c.skipped} skipped earlier`);
  if (c.pending) parts.push(`${c.pending} with a proposal waiting`);
  if (c.too_long) parts.push(`${c.too_long} too long to review`);
  let text = parts.join(', ') + '.';
  if (est.to_review) {
    text += ` Review ${est.to_review} now (~${Number(est.estimated_tokens || 0).toLocaleString()} tokens, a model call or two each)`;
    if (est.capped) text += `; ${est.capped} more next time`;
    text += '.';
  } else if ((c.waiting || 0) > (c.pending || 0)) {
    text += ` Nothing new to scan; ${c.waiting} proposal${c.waiting === 1 ? '' : 's'} waiting below.`;
  } else {
    text += ' Nothing new to review.';
  }
  box.textContent = text;
  const start = _q('[data-act="start"]');
  if (start) start.disabled = !est.to_review;
}

function _renderJob(job) {
  const list = _q('.review-updates-items');
  if (!list) return;
  list.innerHTML = '';
  if (!job) return;
  (job.items || []).forEach(item => {
    const row = el('li', 'draft-card-note');
    row.textContent = `${item.name}: ${ITEM_LABELS[item.status] || item.status}` + (item.error ? ` (${item.error})` : '');
    list.appendChild(row);
  });
  const running = job.status === 'running';
  _setStatus(running ? `Reviewing ${job.done}/${job.total}…`
    : job.status === 'done' ? `Review finished: ${job.done}/${job.total} checked.`
      : job.status === 'cancelled' ? 'Review cancelled.' : (job.error ? `Review failed (${job.error}).` : ''));
  const cancel = _q('[data-act="cancel"]');
  if (cancel) cancel.hidden = !running;
  const start = _q('[data-act="start"]');
  if (start && running) start.disabled = true;
}

async function _loadProposals() {
  const root = _q('.review-updates-cards');
  if (!root) return;
  let data;
  try {
    data = await apiJson(`${API}/proposals?object_type=${encodeURIComponent(_state.type)}`);
  } catch (e) {
    root.textContent = e.message;
    return;
  }
  const list = data.proposals || [];
  const empty = _q('.review-updates-empty');
  if (empty) empty.hidden = list.length > 0;
  const seen = new Set();
  list.forEach(d => {
    seen.add(d.draft_id);
    renderDraftCard(d, { root });
  });
  root.querySelectorAll('.draft-card').forEach(card => {
    if (!seen.has(card.dataset.draftId)) card.remove();
  });
}

async function _refresh() {
  if (!_state) return;
  try {
    const est = await apiJson(`${API}/estimate?object_type=${encodeURIComponent(_state.type)}`);
    _renderEstimate(est);
  } catch (e) {
    _setStatus(e.message);
  }
  try {
    const { job } = await apiJson(`${API}/jobs/latest?object_type=${encodeURIComponent(_state.type)}`);
    _renderJob(job);
    if (job && job.status === 'running') _follow(job.job_id);
  } catch (_) {}
  await _loadProposals();
}

/** Follow a running job on its review_updates status pings (slow backstop). */
function _follow(jobId) {
  if (!_state) return;
  _state.follow?.();
  let stopped = false;
  const tick = async () => {
    if (stopped || !_state) return;
    try {
      const job = await apiJson(`${API}/jobs/${encodeURIComponent(jobId)}`);
      if (stopped || !_state) return;
      _renderJob(job);
      await _loadProposals();
      if (job.status !== 'running') { stop(); _refresh(); }
    } catch (e) {
      _setStatus(e.message);
    }
  };
  const go = liveDebounce(tick, 250);
  const off = liveSubscribe('status', (p) => {
    if (p.resync || (Array.isArray(p.what) && p.what.includes('review_updates') && liveTouches(p, jobId))) go();
  });
  const backstop = setInterval(tick, BACKSTOP_MS);
  const stop = () => {
    if (stopped) return;
    stopped = true;
    off();
    clearInterval(backstop);
    if (_state && _state.follow === stop) _state.follow = null;
  };
  _state.follow = stop;
}

async function _start() {
  const start = _q('[data-act="start"]');
  if (start) start.disabled = true;
  _setStatus('Starting…');
  try {
    const job = await apiJson(API + '/start', {
      method: 'POST',
      body: { object_type: _state.type },
    });
    _renderJob(job);
    _follow(job.job_id);
  } catch (e) {
    _setStatus(e.message);
    if (start) start.disabled = false;
  }
}

async function _cancel() {
  const { job } = await apiJson(`${API}/jobs/latest?object_type=${encodeURIComponent(_state.type)}`).catch(() => ({}));
  if (!job) return;
  try {
    _renderJob(await apiJson(`${API}/jobs/${encodeURIComponent(job.job_id)}/cancel`, { method: 'POST' }));
  } catch (e) {
    _setStatus(e.message);
  }
}

export function closeReviewUpdates() {
  if (!_state) return;
  _state.follow?.();
  if (_state.win) _state.win.close();
  else if (_state.modal) _state.modal.remove();
  _state = null;
}

/** Open review window for `objectType` ("automations" | "skills"). */
export async function openReviewUpdates(objectType = 'automations') {
  const type = LABELS[objectType] ? objectType : 'automations';
  closeReviewUpdates();
  document.querySelectorAll('#review-updates-modal').forEach(m => m.remove());
  const win = buildToolWindow({
    id: 'review-updates-modal', titleId: 'review-updates-title', closeId: 'review-updates-close',
    title: `Review for updates · ${LABELS[type]}`, chrome: 'dialog',
    icon: REVIEW_ICON, contentClass: 'review-updates-content',
    onClose: () => closeReviewUpdates(),
  });
  const { modal, content } = win;
  content.querySelector('#review-updates-close')?.setAttribute('aria-label', 'Close review');

  const body = el('div', 'modal-body');
  body.appendChild(el('div', 'draft-card-note',
    'Proposes updated versions that use the current tools (Tasks instead of the TickTick MCP, web_search / '
    + 'web_fetch instead of raw websift, set_delivery quiet when there is '
    + 'nothing to report instead of the old [[quiet]] / [[push]] markers, output-only guidance).'
    + (type === 'skills' ? ' Agent-made skills are checked again: one that is really a preference, wiki knowledge, a '
      + 'duplicate or a one-off gets a card to turn it into a rule, file it as a wiki page or bin it.' : '')
    + ' Nothing changes until you Save (or Apply) a card; Skip hides it until the '
    + (type === 'skills' ? 'skill' : 'automation') + ' changes.'));
  body.appendChild(el('div', 'review-updates-estimate', 'Checking…'));
  const bar = el('div', 'draft-card-actions');
  const start = el('button', 'memory-toolbar-btn active', 'Start review');
  start.type = 'button';
  start.dataset.act = 'start';
  start.disabled = true;
  start.addEventListener('click', _start);
  const cancel = el('button', 'memory-toolbar-btn', 'Cancel');
  cancel.type = 'button';
  cancel.dataset.act = 'cancel';
  cancel.hidden = true;
  cancel.addEventListener('click', _cancel);
  bar.append(start, cancel);
  body.appendChild(bar);
  const status = el('div', 'review-updates-status draft-card-note');
  status.setAttribute('role', 'status');
  body.appendChild(status);
  body.appendChild(el('ul', 'review-updates-items'));
  const empty = emptyState({ text: 'No proposals waiting.', compact: true, className: 'review-updates-empty' });
  body.appendChild(empty);
  body.appendChild(el('div', 'review-updates-cards'));

  content.append(body);
  modal.addEventListener('click', (e) => { if (e.target === modal) closeReviewUpdates(); });
  raiseWindow(modal);
  // Inner layer: Escape closes dialog before windows under it.
  win.escapeLayer(() => true, closeReviewUpdates)();
  _state = { type, modal, win, follow: null };
  await _refresh();
}

export default { openReviewUpdates, closeReviewUpdates };
