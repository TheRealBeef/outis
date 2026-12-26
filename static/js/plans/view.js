import { stepList, dropPlan } from './card.js';
import { planChangeBlock, stepDiff } from './change.js';
import { notesBlock, planNotesBlock, stepResultBlock, historyBlock, NOTE_LABEL, verifyBlock } from './notes.js';
import { stepResultsBlock } from './results.js';
import { acceptanceBlock } from './acceptance.js';
import { el, btn } from '../ui/widgets/dom.js';
import { bindWork } from '../ui/widgets/statusChip.js';

const STATUS_LABEL = { proposed: 'Proposed', approved: 'Approved', verifying: 'Checking', done: 'Done', dropped: 'Dropped' };
async function _stopVerify(p, ctx) {
  const sid = ctx.sid || p.session_id || '';
  if (ctx.busy) { window.chatAutonomy?.stopChat?.(sid); return; }
  try {
    const res = await fetch(`/api/plans/${encodeURIComponent(p.id)}/verify/stop`, { method: 'POST', credentials: 'same-origin' });
    const out = res.ok ? await res.json() : null;
    if (out && out.plan) window.planRail?.update?.(out.plan);
  } catch (_) { window.uiModule?.showToast?.('Could not stop the check'); }
}

export function hasChanges(c) {
  return !!(c && (Object.keys(c.steps || {}).length || (c.removed || []).length || Object.keys(c.notes || {}).length));
}

export function pendingChange(p) { return !!(p && p.status !== 'dropped' && p.pending_change?.status === 'pending'); }

function _ms(iso) {
  const t = iso ? Date.parse(iso) : NaN;
  return Number.isFinite(t) ? t : null;
}

/** "45 s", "4 min", "1 h 12 min" for a span in ms ('' when unknown). */
export function spanText(ms) {
  if (!Number.isFinite(ms) || ms < 0) return '';
  const s = Math.round(ms / 1000);
  if (s < 60) return `${s} s`;
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  return m % 60 ? `${h} h ${m % 60} min` : `${h} h`;
}

/** Current step start: last tick before it, else plan start; null if none. */
export function stepStart(p) {
  const steps = p.steps || [];
  if (p.status !== 'approved' || p.current == null) return null;
  let at = _ms(p.started_at);
  for (const s of steps.slice(0, p.current)) {
    const t = _ms(s.done_at);
    if (t != null && (at == null || t > at)) at = t;
  }
  return at;
}

/** The plan's status record (src/app/status.py `plan_record`) out of a chat snapshot's `statuses`; null if none. */
export function planRecord(p, snap) {
  if (!p || !snap || !Array.isArray(snap.statuses)) return null;
  return snap.statuses.find(r => r && r.kind === 'plan' && r.id === p.id) || null;
}

/** Clock end of an approved plan: the record's `ended_at` (nothing runs: frozen), else null (live). */
export function frozenAt(p, rec) {
  if (!p || p.status !== 'approved' || !rec) return null;
  return _ms(rec.ended_at);
}

/** Progress line text, e.g. "Step 3 of 5 · this step 45 s · 4 min". `endedAt` (ms): clock frozen there. */
export function progressText(p, now = Date.now(), endedAt = null) {
  const steps = p.steps || [];
  const n = steps.length;
  const done = steps.filter(s => s.done).length;
  const start = _ms(p.started_at);
  const stop = p.status === 'approved' && endedAt != null ? endedAt : now;
  const end = p.status === 'done' ? _ms(p.updated_at) : (p.status === 'approved' ? stop : null);
  // no real run time (never ran, or frozen before it began): no clock rather than "0 s"
  const took = start != null && end != null && end - start >= 1000 ? spanText(end - start) : '';
  const nSteps = `${n} step${n === 1 ? '' : 's'}`;
  let text;
  if (p.status === 'done') text = `Done · ${nSteps}`;
  else if (p.status === 'verifying') text = `Checking the result · ${nSteps}`;
  else if (p.status === 'proposed') text = `Proposed · ${nSteps}`;
  else if (p.status === 'dropped') text = `Dropped · ${done} of ${nSteps} done`;
  else text = p.current != null ? `Step ${p.current + 1} of ${n}` : `${done} of ${nSteps} done`;
  const at = stepStart(p);
  const stepTook = at != null && done && stop - at >= 1000 ? spanText(stop - at) : '';
  if (stepTook && stepTook !== took) text += ` · this step ${stepTook}`;
  return took ? `${text} · ${took}` : text;
}

/** Ms until progress time needs redraw; 0 = static (not approved, or frozen at `endedAt`). */
export function tickDelay(p, now = Date.now(), endedAt = null) {
  if (!p || p.status !== 'approved' || endedAt != null) return 0;
  const spans = [_ms(p.started_at), stepStart(p)].filter(t => t != null).map(t => now - t);
  if (!spans.length) return 0;
  return spans.some(ms => ms < 60000) ? 1000 : 30000;
}

function _sid(p, ctx) { return ctx.sid || p.session_id || ''; }
function _record(p, ctx) {
  return planRecord(p, ctx.autonomy && ctx.autonomy.session_id === _sid(p, ctx) ? ctx.autonomy : null);
}
/** Plan record of an archived / trashed chat (server marks it paused, reason archived). */
function _parked(rec) { return !!(rec && rec.state === 'paused' && rec.reason === 'archived'); }

/** Progress + run controls. */
function _progress(p, ctx) {
  const box = el('div', 'plan-progress');
  const steps = p.steps || [];
  const done = steps.filter(s => s.done).length;
  const bar = el('div', 'plan-progress-bar');
  bar.setAttribute('role', 'progressbar');
  bar.setAttribute('aria-label', 'Steps done');
  bar.setAttribute('aria-valuemin', '0');
  bar.setAttribute('aria-valuemax', String(steps.length));
  bar.setAttribute('aria-valuenow', String(done));
  const fill = bar.appendChild(el('span', 'plan-progress-fill'));
  fill.style.width = `${steps.length ? Math.round((done / steps.length) * 100) : 0}%`;
  const line = el('div', 'plan-progress-line');
  const rec = _record(p, ctx);
  const ended = frozenAt(p, rec);
  line.appendChild(el('span', 'plan-progress-text', progressText(p, Date.now(), ended)));
  box.append(line, bar);
  if (_parked(rec)) {
    const run = el('div', 'plan-auto-line');
    run.dataset.planAuto = 'parked';
    run.appendChild(el('span', 'plan-auto-text', rec.label || 'Parked'));
    box.appendChild(run);
    return box;
  }
  if (p.status === 'verifying') {
    const run = el('div', 'plan-auto-line');
    run.dataset.planAuto = 'running';
    run.appendChild(el('span', 'plan-auto-text', 'Checking that the goal was met (read-only)'));
    run.appendChild(btn('Stop', 'memory-toolbar-btn draft-card-btn plan-verify-stop', () => _stopVerify(p, ctx), { span: true }));
    box.appendChild(run);
    return box;
  }
  if (p.status !== 'approved' || p.kind === 'checklist' || !steps.some(s => !s.done)) {
    if (p.status === 'approved' && ctx.busy) line.appendChild(btn('Stop', 'memory-toolbar-btn draft-card-btn plan-run-stop', () => window.chatAutonomy?.stopChat?.(_sid(p, ctx)), { span: true }));
    return box;
  }
  const sid = _sid(p, ctx);
  const run = el('div', 'plan-auto-line');
  const a = ctx.autonomy && ctx.autonomy.session_id === sid ? ctx.autonomy : null;
  if (ctx.busy) {
    run.dataset.planAuto = 'running';
    run.appendChild(el('span', 'plan-auto-text', a?.plan_auto ? 'Running · continues automatically' : 'Running'));
    run.appendChild(btn('Stop', 'memory-toolbar-btn draft-card-btn plan-run-stop', () => window.chatAutonomy?.stopChat?.(sid), { span: true }));
  } else if (a && a.plan_auto && a.plan_waiting) {
    run.dataset.planAuto = 'paused';
    run.appendChild(el('span', 'plan-auto-text', 'Paused'));
    const cont = btn('Continue', 'memory-toolbar-btn draft-card-btn plan-auto-continue', () => window.chatAutonomy?.continuePlan?.(sid), { span: true });
    run.appendChild(cont);
    bindWork(cont, { sessionId: sid });
  } else if (a && a.plan_auto) {
    run.dataset.planAuto = 'on';
    run.appendChild(el('span', 'plan-auto-text', 'Continues automatically, one step per turn'));
    run.appendChild(btn('Stop', 'memory-toolbar-btn draft-card-btn plan-auto-stop', () => window.chatAutonomy?.setPlanAuto?.(false, sid), { span: true }));
  } else if (a) {
    run.dataset.planAuto = 'off';
    run.appendChild(el('span', 'plan-auto-text', 'Stopped · continues when you write'));
    run.appendChild(btn('Continue automatically', 'memory-toolbar-btn draft-card-btn plan-auto-start', () => window.chatAutonomy?.setPlanAuto?.(true, sid), { span: true }));
  } else {
    return box;
  }
  box.appendChild(run);
  return box;
}

function _changedBlock(p, c, ctx) {
  const box = el('div', 'plan-card-section plan-changed');
  const head = el('div', 'plan-notes-head');
  head.appendChild(el('span', 'draft-card-label', 'Changed since you last looked'));
  const n = Object.keys(c.steps || {}).length;
  const r = (c.removed || []).length;
  const k = Object.keys(c.notes || {}).length;
  const bits = [];
  if (n) bits.push(`${n} step${n === 1 ? '' : 's'}`);
  if (r) bits.push(`${r} removed`);
  if (k) bits.push(`${k} added item${k === 1 ? '' : 's'}`);
  head.appendChild(el('span', 'plan-note-meta', bits.join(' · ')));
  const toggle = el('button', 'draft-card-label plan-changed-toggle', 'What changed');
  toggle.type = 'button';
  toggle.setAttribute('aria-expanded', String(!!ctx.diffOpen));
  head.appendChild(toggle);
  box.appendChild(head);
  const detail = el('div', 'plan-changed-detail');
  detail.hidden = !ctx.diffOpen;
  const steps = p.steps || [];
  if ((c.diff || []).length) detail.appendChild(stepDiff(c.diff));
  const lines = [];
  Object.entries(c.steps || {}).forEach(([i, op]) => {
    if ((op === 'done' || op === 'reopened') && steps[Number(i)]) lines.push(`${op === 'done' ? 'Done' : 'Open again'}: ${steps[Number(i)].text}`);
  });
  const notes = Object.fromEntries((p.notes || []).map(x => [x.id, x]));
  Object.entries(c.notes || {}).forEach(([id, op]) => {
    const note = notes[id];
    if (note) lines.push(`${op === 'new' ? 'Added' : (op === 'resolved' ? 'Resolved' : 'Reopened')} ${(NOTE_LABEL[note.kind] || 'item').toLowerCase()}: ${note.text}`);
  });
  if (lines.length) {
    const ul = el('ul', 'plan-card-bullets plan-changed-lines');
    lines.forEach(t => ul.appendChild(el('li', '', t)));
    detail.appendChild(ul);
  }
  toggle.addEventListener('click', () => {
    detail.hidden = !detail.hidden;
    toggle.setAttribute('aria-expanded', String(!detail.hidden));
    ctx.onDiffToggle?.(!detail.hidden);
  });
  box.appendChild(detail);
  return box;
}

/**
 * Plan view for plan card payload `p`.
 * ctx: { host: 'rail' | 'window', sid, busy, autonomy, changes, diffOpen, onDiffToggle,
 *   historyOpen, onHistoryToggle, headExtras: [elements], results }.
 */
export function planView(p, ctx = {}) {
  const view = el('div', 'plan-view plan-view-' + (ctx.host || 'rail'));
  view.dataset.planId = p.id;
  view.dataset.status = p.status;
  const head = el('div', 'draft-card-head plan-view-head');
  const kind = p.kind === 'checklist' ? 'Checklist: ' : (ctx.host === 'window' ? '' : 'Plan: ');
  head.appendChild(el('span', 'draft-card-title plan-view-title', kind + (p.title || 'Plan')));
  head.appendChild(el('span', 'draft-card-chip plan-card-chip-' + p.status, STATUS_LABEL[p.status] || p.status));
  (ctx.headExtras || []).forEach(x => x && head.appendChild(x));
  view.appendChild(head);
  if (p.goal) view.appendChild(el('div', 'draft-card-summary plan-view-goal', p.goal));
  view.appendChild(_progress(p, ctx));
  const change = planChangeBlock(p, { compact: true });
  if (change && pendingChange(p)) view.appendChild(change);
  if (ctx.changes) view.appendChild(_changedBlock(p, ctx.changes, ctx));
  const steps = stepList(p, { changes: ctx.changes });
  steps.classList.add('plan-view-steps');
  const REDO_CHIP = { failed: 'check failed', stopped: 'check stopped', unchecked: 'not checked' };
  const redo = p.verify && REDO_CHIP[p.verify.state] ? (p.verify.steps || []) : [];
  steps.querySelectorAll(':scope > .plan-card-step').forEach((li, i) => {
    const host = li.querySelector('.plan-step-body') || li;
    if (redo.includes(i + 1) && !(p.steps || [])[i]?.done) {
      li.classList.add('plan-step-redo');
      (li.querySelector('.plan-card-text') || host).appendChild(el('span', 'draft-card-chip plan-change-chip plan-redo-chip', REDO_CHIP[p.verify.state]));
    }
    const result = stepResultBlock(p, (p.steps || [])[i], i);
    if (result) host.appendChild(result);
    const block = ctx.results ? stepResultsBlock(ctx.results[i]) : null;
    if (block) host.appendChild(block);
  });
  const verify = verifyBlock(p);
  if (verify) view.appendChild(verify);
  if ((p.steps || []).length) view.appendChild(steps);
  const accept = acceptanceBlock(p, { editable: p.status !== 'dropped' && !_parked(_record(p, ctx)) });
  if (accept) view.appendChild(accept);
  const planNotes = planNotesBlock(p, { changes: ctx.changes });
  if (planNotes) view.appendChild(planNotes);
  const added = notesBlock(p, { editable: p.status !== 'dropped', changes: ctx.changes });
  if (added) view.appendChild(added);
  if (change && !pendingChange(p)) view.appendChild(change);
  const actions = el('div', 'draft-card-actions plan-view-actions');
  // parked plan: restore the chat first (the server refuses its actions too)
  const live = !_parked(_record(p, ctx));
  if (live && p.status !== 'dropped' && ctx.onEdit) {
    actions.appendChild(btn('Edit', 'memory-toolbar-btn draft-card-btn plan-edit-text-btn', () => ctx.onEdit(p),
      { span: true, title: 'Edit the plan as text: tick, add, remove or reorder steps, notes and risks' }));
  }
  if (live && (p.status === 'proposed' || p.status === 'approved' || p.status === 'verifying')) actions.appendChild(btn('Drop', 'memory-toolbar-btn draft-card-btn', () => dropPlan(p), { span: true }));
  else if (live && p.status === 'done') actions.appendChild(btn('Hide', 'memory-toolbar-btn draft-card-btn', () => dropPlan(p), { span: true }));
  if (p.status === 'proposed') {
    actions.appendChild(btn('Show card', 'memory-toolbar-btn draft-card-btn', () => {
      const card = Array.from(document.querySelectorAll('.plan-card')).find(c => c.dataset.planId === p.id);
      card?.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }, { span: true }));
  }
  view.appendChild(actions);
  const history = historyBlock(p, { open: !!ctx.historyOpen, onToggle: ctx.onHistoryToggle });
  if (history) view.appendChild(history);
  return view;
}

export default { planView, progressText, spanText, stepStart, tickDelay, planRecord, frozenAt, hasChanges, pendingChange, verifyBlock };
