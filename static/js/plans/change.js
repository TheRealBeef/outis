// Plan step changes after outside content need user OK. Diff with Approve / Reject or Undo, in chat card and plan
// rail. Step text is untrusted: plain text only.

import { plansApi, announcePlan, PLAN_EVENT } from './card.js';
import { renderDiffRows } from '../ui/widgets/lineDiff.js';
import { apiJson } from '../ui/boot/http.js';
import { isStale, closeStale } from '../notify/decisionRow.js';
import { el, btn } from '../ui/widgets/dom.js';

const API = '/api/plans/';
const ID_RE = /^[0-9a-fA-F-]{8,64}$/;
const CHANGE_RE = /^[0-9a-f]{8,32}$/;
const STATUS_TEXT = {
  approved: 'Plan change approved.',
  applied: 'Step change applied; Undo puts the earlier steps back.',
  rejected: 'Plan change rejected; the plan is unchanged.',
  stale: 'Not applied: the plan changed before you answered.',
  undone: 'Plan change undone.',
};
const OP = { same: 'eq', added: 'add', removed: 'del', moved: 'add' };

function _post(path, body) {
  return apiJson(API + path, { method: 'POST', body: body || {} });
}

/** Step diff via shared lineDiff.js view. */
export function stepDiff(diff) {
  const rows = [];
  for (const row of diff || []) {
    const text = String(row.text || '');
    if (row.op === 'reworded') {
      rows.push({ op: 'del', text: String(row.old || '') }, { op: 'add', text: text + (row.moved ? '  (moved)' : '') });
    } else {
      rows.push({ op: OP[row.op] || 'eq', text: text + (row.op === 'moved' ? '  (moved)' : '') });
    }
  }
  return renderDiffRows(rows, { header: false, context: Infinity, className: 'plan-change-diff', label: 'Plan step changes' });
}

/** Change block for plan payload `plan` (null if no change). */
export function planChangeBlock(plan, { compact = false } = {}) {
  const p = plan || {};
  const change = p.pending_change;
  if (!change || !CHANGE_RE.test(String(change.id || ''))) return null;
  const box = el('div', 'draft-card plan-change');
  box.dataset.changeId = change.id;
  box.dataset.status = change.status;
  const pending = change.status === 'pending' && p.status !== 'dropped';
  const undoable = (change.status === 'approved' || change.status === 'applied') && p.change_undo;
  if (compact && !pending && !undoable) return null;
  if (!compact || pending) {
    box.appendChild(el('div', 'draft-card-label', pending
      ? `The agent wants to change the plan steps${change.outside ? ' (after reading outside content)' : ''}:`
      : (change.status === 'applied' ? `Step change${change.outside ? ' (after reading outside content)' : ''}:` : 'Proposed step change:')));
    box.appendChild(stepDiff(change.diff));
  }
  if (!pending && STATUS_TEXT[change.status]) box.appendChild(el('div', 'draft-card-summary', STATUS_TEXT[change.status]));
  const actions = el('div', 'draft-card-actions');
  const error = el('div', 'draft-card-error');
  const reason = pending ? el('input', 'draft-card-input draft-card-reason') : null;
  if (reason) {
    reason.type = 'text';
    reason.placeholder = 'Reason, sent with Reject (optional)';
    reason.setAttribute('aria-label', reason.placeholder);
    reason.maxLength = 500;
  }
  const answer = async (decision) => {
    actions.querySelectorAll('button').forEach(b => { b.disabled = true; });
    error.textContent = '';
    try {
      const why = decision === 'reject' && reason ? reason.value.trim() : '';
      const res = await _post(encodeURIComponent(p.id) + '/change',
        Object.assign({ change_id: change.id, decision, resume: 'client' }, why ? { reason: why } : {}));
      announcePlan(res.plan);
      window.dispatchEvent(new Event('outis:needs-you-refresh'));
      document.dispatchEvent(new CustomEvent('outis:card-resume',
        { detail: { kind: 'plan_change', id: change.id, session_id: p.session_id || '' } }));
    } catch (e) {
      if (isStale(e)) {
        window.dispatchEvent(new Event('outis:needs-you-refresh'));
        if (e.data && e.data.plan) { announcePlan(e.data.plan); return; }
        closeStale(box.closest('.plan-change-card') || box, e.message);
        return;
      }
      actions.querySelectorAll('button').forEach(b => { b.disabled = false; });
      error.textContent = e.message;
      if (e.data && e.data.plan) announcePlan(e.data.plan);
    }
  };
  if (pending) {
    actions.appendChild(btn('Approve', 'memory-toolbar-btn draft-card-btn draft-card-save', () => answer('approve'), { span: true }));
    actions.appendChild(btn('Reject', 'memory-toolbar-btn draft-card-btn draft-card-discard', () => answer('reject'), { span: true }));
    actions.appendChild(reason);
  } else if (undoable) {
    actions.appendChild(btn('Undo', 'memory-toolbar-btn draft-card-btn', async () => {
      actions.querySelectorAll('button').forEach(b => { b.disabled = true; });
      try {
        const res = await _post(encodeURIComponent(p.id) + '/change/undo', {});
        announcePlan(res.plan);
      } catch (e) {
        actions.querySelectorAll('button').forEach(b => { b.disabled = false; });
        error.textContent = e.message;
        if (e.data && e.data.plan) announcePlan(e.data.plan);
      }
    }, { span: true }));
  }
  if (actions.childNodes.length) box.appendChild(actions);
  box.appendChild(error);
  return box;
}

function _fill(card, plan, changeId) {
  card.replaceChildren();
  const head = el('div', 'draft-card-head');
  head.appendChild(el('span', 'draft-card-title', 'Plan change: ' + ((plan && plan.title) || 'Plan')));
  card.appendChild(head);
  const change = plan && plan.pending_change;
  if (!change || change.id !== changeId) {
    card.dataset.status = 'gone';
    card.appendChild(el('div', 'draft-card-summary', 'A newer plan change replaced this one.'));
    return;
  }
  card.dataset.status = change.status;
  const block = planChangeBlock(plan);
  if (block) card.appendChild(block);
}

/** Show `plan_change` card {plan_id, change_id} at end of `opts.root`. */
export function renderPlanChangeCard(payload, opts = {}) {
  const d = payload || {};
  const root = opts.root || document.getElementById('chat-history');
  if (!root || !ID_RE.test(String(d.plan_id || '')) || !CHANGE_RE.test(String(d.change_id || ''))) return null;
  let card = [...root.querySelectorAll('.plan-change-card')].find(c => c.dataset.changeId === d.change_id);
  if (!card) {
    card = el('div', 'ask-user-card draft-card plan-change-card');
    card.setAttribute('role', 'group');
    card.setAttribute('aria-label', 'Plan change');
    card.dataset.planId = d.plan_id;
    card.dataset.changeId = d.change_id;
    card.appendChild(el('div', 'draft-card-summary', 'Loading the plan change...'));
    root.appendChild(card);
  }
  plansApi.get(d.plan_id).then(plan => _fill(card, plan, d.change_id)).catch((e) => {
    card.replaceChildren(el('div', 'draft-card-summary', e.status === 404 ? 'This plan no longer exists.' : e.message));
  });
  return card;
}

window.addEventListener(PLAN_EVENT, (e) => {
  const plan = e.detail;
  if (!plan || typeof plan.id !== 'string') return;
  document.querySelectorAll('.plan-change-card').forEach((card) => {
    if (card.dataset.planId === plan.id) _fill(card, plan, card.dataset.changeId);
  });
});

export default { renderPlanChangeCard, planChangeBlock, stepDiff };
