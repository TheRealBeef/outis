import { notesBlock, planNotesBlock, notesByStep, noteIcon, NOTE_LABEL, changeChip, turnTitle, verifyBlock } from './notes.js';
import { workerWord } from '../projects/words.js';
import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';
import { iconEl, CONCEPT } from '../ui/widgets/icons.js';
import { bindWork } from '../ui/widgets/statusChip.js';
import { planTextEditor } from './editor.js';

const API = '/api/plans/';
const STATUS_LABEL = { proposed: 'Proposed', approved: 'Approved', verifying: 'Checking', done: 'Done', dropped: 'Dropped' };
const ID_RE = /^[0-9a-fA-F-]{8,64}$/;
export const PLAN_EVENT = 'outis:plan';

/** Plan list icon (card head, rail phone chip). */
export function planIcon() { return iconEl(CONCEPT.plan, { size: 13 }); }

function _iconBtn(label, name, onClick) {
  return btn('', 'memory-toolbar-btn plan-edit-icon', onClick, { title: label, icon: name, iconSize: 13 });
}

function _call(path, body, method) {
  return apiJson(API + path, { method, body });
}

export const plansApi = {
  get: (id) => _call(encodeURIComponent(id)),
  forChat: (sid) => fetch('/api/plans?session_id=' + encodeURIComponent(sid), { credentials: 'same-origin' })
    .then(r => (r.ok ? r.json() : { plans: [], current: null })),
  edit: (id, body) => _call(encodeURIComponent(id), body, 'PUT'),
  approve: (id, sid) => _call(encodeURIComponent(id) + '/approve', { session_id: sid }),
  drop: (id) => _call(encodeURIComponent(id) + '/drop', {}),
  persona: (id, persona) => _call(encodeURIComponent(id) + '/persona', { persona }),
};

/** Notify cards and rail that `plan` changed. */
export function announcePlan(plan) {
  if (plan && typeof plan.id === 'string') window.dispatchEvent(new CustomEvent(PLAN_EVENT, { detail: plan }));
}

function _sid() {
  try { return window.sessionModule?.getCurrentSessionId?.() || ''; } catch (_) { return ''; }
}

function _showError(card, msg) {
  const box = card.querySelector(':scope > .draft-card-error');
  if (box) box.textContent = msg || '';
}

/** Steps; `changes` (rail only) marks steps changed since last look. */
export function stepList(p, { changes = null } = {}) {
  const list = el('ol', 'plan-card-steps');
  const byStep = notesByStep(p);
  const ops = (changes && changes.steps) || {};
  (p.steps || []).forEach((s, i) => {
    const li = el('li', 'plan-card-step' + (s.done ? ' plan-card-step-done' : '')
      + (i === p.current && p.status === 'approved' ? ' plan-card-step-current' : '')
      + (ops[String(i)] ? ' plan-step-changed' : ''));
    const when = turnTitle(s);
    if (when) li.title = when;
    const check = el('span', 'plan-card-check');
    check.setAttribute('role', 'img');
    check.setAttribute('aria-label', s.done ? 'Done' : 'Not done');
    if (s.done) {
      check.appendChild(iconEl('check', { size: 9, stroke: 3 }));
    }
    const row = li.appendChild(el('div', 'plan-step-row'));
    row.appendChild(check);
    const body = row.appendChild(el('div', 'plan-step-body'));
    const textEl = body.appendChild(el('span', 'plan-card-text', s.text));
    if (s.outside) {
      const o = el('span', 'plan-note-meta plan-note-outside', 'after outside content');
      o.title = 'Added in a turn that had read outside content (web pages, mail, files). Later turns keep the outside-content checks until you remove this step.';
      textEl.append(' · ', o);
    }
    (s.tools || []).forEach(t => body.appendChild(el('span', 'plan-card-tool', t)));
    if (s.delegate) {
      const state = s.helper?.state || '';
      const h = el('span', 'plan-card-tool plan-step-helper' + (state ? ' plan-step-helper-' + state : ''),
        state ? `helper · ${state}` : 'helper');
      h.title = state ? `Run by a helper (${state})` : 'Runs as a helper (a background sub-agent)';
      body.appendChild(h);
    }
    [...new Set(byStep[i + 1] || [])].forEach((k) => {
      const mark = el('span', 'plan-step-note plan-note-' + k);
      mark.setAttribute('role', 'img');
      mark.setAttribute('aria-label', `${NOTE_LABEL[k] || k} added for this step`);
      mark.title = `${NOTE_LABEL[k] || k} added for this step`;
      mark.appendChild(noteIcon(k, 10));
      body.appendChild(mark);
    });
    if (ops[String(i)]) body.appendChild(changeChip(ops[String(i)]));
    (s.workers || []).forEach((w) => {
      const btn = el('button', 'plan-card-tool plan-step-helper plan-step-worker' + (w.status ? ' plan-step-helper-' + w.status : ''),
        `${w.slot ? w.slot + ' ' : ''}${w.label} ${w.name || ''}`.trim() + `${w.status ? ' · ' + workerWord(w.status) : ''}${w.covers ? ' · covers ' + w.covers : ''}`);
      btn.type = 'button';
      btn.title = 'Open the worker chat';
      btn.addEventListener('click', () => { try { window.sessionModule?.selectSession?.(w.session_id); } catch (_) {} });
      body.appendChild(btn);
      if (w.subplan) body.appendChild(subPlanEl(w.subplan, { expanded: true, prefix: w.slot || String(i + 1) }));
    });
    (s.pointers || []).forEach((p) => body.appendChild(el('span', 'plan-note-meta plan-step-pointer', `↳ ${p.label}, shown under ${p.under}`)));
    list.appendChild(li);
  });
  if ((p.other || []).length) {
    const li = list.appendChild(el('li', 'plan-card-step plan-other-work'));
    const body = li.appendChild(el('div', 'plan-step-body'));
    body.appendChild(el('span', 'plan-card-text', 'Other work'));
    p.other.forEach((w) => {
      const why = w.removed ? 'step removed' : (w.reason || '');
      const btn = body.appendChild(el('button', 'plan-card-tool plan-step-helper plan-step-worker' + (w.status ? ' plan-step-helper-' + w.status : ''),
        `${w.label} ${w.name || ''}`.trim() + `${w.status ? ' · ' + workerWord(w.status) : ''}${why ? ' · ' + why : ''}`));
      btn.type = 'button';
      btn.title = 'Open the worker chat';
      btn.addEventListener('click', () => { try { window.sessionModule?.selectSession?.(w.session_id); } catch (_) {} });
      if (w.subplan) body.appendChild(subPlanEl(w.subplan, { expanded: true, prefix: w.label }));
    });
  }
  return list;
}

const _subOpen = new Set();
const _subShut = new Set();

/** A chat's own plan, read-only ticks. Under a lead step: `expanded` (numbered `prefix`.1, .2 …, no fold); else a
 * fold ("Checklist · 2/3 done"), `open` unfolds it until folded by hand. */
export function subPlanEl(sub, { expanded = false, prefix = '', open = false } = {}) {
  const box = el(expanded ? 'div' : 'details', 'plan-subplan' + (expanded ? ' plan-subplan-open' : ''));
  box.dataset.planId = sub.id || '';
  if (!expanded) {
    if (_subOpen.has(sub.id) || (open && !_subShut.has(sub.id))) box.open = true;
    box.addEventListener('toggle', () => {
      if (box.open) { _subOpen.add(sub.id); _subShut.delete(sub.id); } else { _subOpen.delete(sub.id); _subShut.add(sub.id); }
    });
    const kind = sub.kind === 'checklist' ? 'Checklist' : 'Plan';
    box.appendChild(el('summary', 'plan-subplan-head',
      `${kind}${sub.title && sub.title !== kind ? ': ' + sub.title : ''} · ${sub.done || 0}/${sub.total || 0} done`));
  }
  const ol = box.appendChild(el('ol', 'plan-card-steps plan-subplan-steps'));
  (sub.steps || []).forEach((x, j) => {
    const li = ol.appendChild(el('li', 'plan-card-step' + (x.done ? ' plan-card-step-done' : '')
      + (x.state === 'current' ? ' plan-card-step-current' : '')));
    li.dataset.state = x.state || '';
    const row = li.appendChild(el('div', 'plan-step-row'));
    row.dataset.no = prefix ? `${prefix}.${j + 1}` : `${j + 1}.`;
    const check = row.appendChild(el('span', 'plan-card-check'));
    check.setAttribute('role', 'img');
    check.setAttribute('aria-label', x.done ? 'Done' : 'Not done');
    if (x.done) {
      check.appendChild(iconEl('check', { size: 9, stroke: 3 }));
    }
    const body = row.appendChild(el('div', 'plan-step-body'));
    body.appendChild(el('span', 'plan-card-text', x.text));
    if (x.result) body.appendChild(el('div', 'plan-subplan-result', x.result));
  });
  return box;
}

function _bullets(title, items) {
  const wrap = el('div', 'plan-card-section');
  wrap.appendChild(el('div', 'draft-card-label', title));
  const ul = el('ul', 'plan-card-bullets');
  items.forEach(t => ul.appendChild(el('li', '', t)));
  wrap.appendChild(ul);
  return wrap;
}

const UP = 'chevron-up';
const DOWN = 'chevron-down';
const REMOVE = 'x';

/** Inline plan editor (card and rail). `onDone(plan)` gets saved plan, null on Cancel.
 *  Concurrent change (409, `form.planChanged`) keeps form and offers Reload. */
export function planEditor(p, onDone) {
  const form = el('div', 'plan-edit draft-card-form');
  const title = el('input', 'draft-card-input plan-edit-title');
  title.type = 'text';
  title.value = p.title || '';
  title.maxLength = 100;
  title.setAttribute('aria-label', 'Plan title');
  form.appendChild(title);
  let goal = null;
  if (p.kind !== 'checklist') {
    goal = el('input', 'draft-card-input plan-edit-goal');
    goal.type = 'text';
    goal.value = p.goal || '';
    goal.placeholder = 'Goal';
    goal.setAttribute('aria-label', 'Plan goal');
    form.appendChild(goal);
  }
  const list = el('ol', 'plan-edit-steps');
  form.appendChild(list);
  const steps = (p.steps || []).map(s => ({ ...s }));

  function draw(focusIndex = -1) {
    list.replaceChildren();
    steps.forEach((s, i) => {
      const li = el('li', 'plan-edit-step');
      const chk = el('input', 'plan-edit-check');
      chk.type = 'checkbox';
      chk.checked = !!s.done;
      chk.setAttribute('aria-label', `Step ${i + 1} done`);
      chk.addEventListener('change', () => { s.done = chk.checked; });
      const text = el('input', 'draft-card-input plan-edit-text');
      text.type = 'text';
      text.value = s.text || '';
      text.setAttribute('aria-label', `Step ${i + 1}`);
      text.addEventListener('input', () => { s.text = text.value; });
      text.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); steps.splice(i + 1, 0, { text: '', done: false, tools: [] }); draw(i + 1); }
      });
      li.append(chk, text);
      if (p.kind !== 'checklist') {
        const lab = el('label', 'plan-edit-delegate');
        const del = el('input', 'plan-edit-delegate-check');
        del.type = 'checkbox';
        del.checked = !!s.delegate;
        del.setAttribute('aria-label', `Step ${i + 1}: run as a helper`);
        del.addEventListener('change', () => { s.delegate = del.checked; });
        lab.title = 'Run this step as a helper: a background sub-agent for many reads, searches or long tool chains';
        lab.append(del, el('span', '', 'Helper'));
        li.appendChild(lab);
      }
      li.appendChild(_iconBtn('Move up', UP, () => { if (i > 0) { [steps[i - 1], steps[i]] = [steps[i], steps[i - 1]]; draw(i - 1); } }));
      li.appendChild(_iconBtn('Move down', DOWN, () => { if (i < steps.length - 1) { [steps[i + 1], steps[i]] = [steps[i], steps[i + 1]]; draw(i + 1); } }));
      li.appendChild(_iconBtn('Remove step', REMOVE, () => { steps.splice(i, 1); draw(Math.min(i, steps.length - 1)); }));
      list.appendChild(li);
      if (i === focusIndex) setTimeout(() => text.focus(), 0);
    });
  }
  draw();
  const err = el('div', 'draft-card-error');
  const stale = el('div', 'draft-card-note plan-edit-stale');
  stale.hidden = true;
  let latest = null;
  function showStale(plan, msg) {
    if (plan && typeof plan.id === 'string') latest = plan;
    stale.replaceChildren(el('span', '', (msg || 'Plan changed by the agent.') + ' '),
      btn('Reload', 'memory-toolbar-btn draft-card-btn', () => { announcePlan(latest || p); onDone(latest || p); }, { span: true }));
    stale.hidden = false;
  }
  form.planChanged = (plan) => {
    if (plan && plan.id === p.id && plan.version !== p.version) showStale(plan);
  };
  const actions = el('div', 'draft-card-actions');
  actions.appendChild(btn('Add step', 'memory-toolbar-btn draft-card-btn', () => { steps.push({ text: '', done: false, tools: [] }); draw(steps.length - 1); }, { span: true }));
  const save = btn('Save', 'memory-toolbar-btn draft-card-btn draft-card-save', async () => {
    const clean = steps.map(s => ({ ...s, text: String(s.text || '').trim() })).filter(s => s.text);
    if (!clean.length) { err.textContent = 'A plan needs at least one step.'; return; }
    save.disabled = true;
    try {
      const body = { title: title.value, steps: clean };
      if (goal) body.goal = goal.value;
      if (p.version != null) body.version = p.version;
      const saved = await plansApi.edit(p.id, body);
      announcePlan(saved);
      onDone(saved);
    } catch (e) {
      save.disabled = false;
      if (e.status === 409 && e.data && e.data.plan) { err.textContent = ''; showStale(e.data.plan, e.message); }
      else err.textContent = e.message;
    }
  }, { span: true });
  actions.appendChild(save);
  actions.appendChild(btn('Cancel', 'memory-toolbar-btn draft-card-btn', () => onDone(null), { span: true }));
  form.appendChild(actions);
  form.appendChild(stale);
  form.appendChild(err);
  form.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); onDone(null); }
  });
  setTimeout(() => title.focus(), 0);
  return form;
}

function _personaRow(card, p, editable) {
  const chooser = window.personaChooser;
  if (!chooser?.planPersonas || chooser.autoSwitch() === 'off') return null;
  const chosen = p.persona ? (chooser.find(p.persona.id) || { name: p.persona.name, icon: 'user' }) : null;
  const choices = chooser.planPersonas();
  if (!chosen && !(editable && choices.length)) return null;
  const row = el('div', 'plan-card-persona');
  row.appendChild(el('span', 'draft-card-label', 'Carried out by'));
  const mark = row.appendChild(el('span', 'plan-card-persona-icon'));
  mark.innerHTML = chooser.iconSvg((chosen || chooser.current()).icon, 13);
  if (!editable) {
    row.appendChild(el('span', 'plan-card-persona-name', chosen.name));
    return row;
  }
  const sel = el('select', 'draft-card-input plan-card-persona-select');
  sel.setAttribute('aria-label', 'Persona that carries out the plan');
  const keep = sel.appendChild(el('option', '', `Keep ${chooser.current().name}`));
  keep.value = '';
  choices.forEach((x) => { const o = sel.appendChild(el('option', '', x.name)); o.value = 'persona:' + x.id; });
  if (p.persona && ![...sel.options].some(o => o.value === p.persona.id)) {
    const o = sel.appendChild(el('option', '', chosen.name));
    o.value = p.persona.id;
  }
  sel.value = p.persona ? p.persona.id : '';
  sel.addEventListener('change', async () => {
    sel.disabled = true;
    try {
      announcePlan((await plansApi.persona(p.id, sel.value)).plan);
    } catch (e) {
      sel.disabled = false;
      sel.value = p.persona ? p.persona.id : '';
      _showError(card, e.message);
    }
  });
  row.appendChild(sel);
  return row;
}

async function _approve(card, p) {
  const sid = _sid();
  if (!sid) { _showError(card, 'Open the chat this plan belongs to first.'); return; }
  card.querySelectorAll('button').forEach(b => { b.disabled = true; });
  try {
    const res = await plansApi.approve(p.id, sid);
    announcePlan(res.plan);
    if (res.persona_event) window.personaChooser?.onPersonaEvent?.(res.persona_event);
  } catch (e) {
    _fill(card, p, true);
    _showError(card, e.message);
    return;
  }
  try { if (window.__outisGetPlanState?.() === 'plan') window.__outisSetPlanState?.('auto'); } catch (_) { /* toggle not loaded */ }
  try { window.__outisSetChatMode?.('agent'); } catch (_) { /* toggle not loaded */ }
  window.chatModule?.sendKeepingDraft?.(`Carry out the approved plan "${p.title}".`);
}

export async function dropPlan(p, card) {
  try {
    const res = await plansApi.drop(p.id);
    announcePlan(res.plan);
  } catch (e) {
    if (card) _showError(card, e.message);
    else window.uiModule?.showToast?.(e.message);
  }
}

function _chatBusy() {
  return document.getElementById('chat-history')?.getAttribute('aria-busy') === 'true';
}

function _runNoteText(p) {
  const steps = p.steps || [];
  const done = steps.filter(s => s.done).length;
  const tally = `${done} of ${steps.length} steps done.`;
  if (_chatBusy()) return `Running: ${tally}`;
  return done ? `Paused after step ${done}: ${tally}` : `Not started: ${tally}`;
}

function _refreshRunNotes() {
  document.querySelectorAll('.plan-card[data-status="approved"] .plan-card-run-text').forEach((el) => {
    const card = el.closest('.plan-card');
    if (card && card._plan) el.textContent = _runNoteText(card._plan);
  });
}

let _busyWatched = false;
function _watchBusy() {
  const history = document.getElementById('chat-history');
  if (_busyWatched || !history) return;
  _busyWatched = true;
  new MutationObserver(_refreshRunNotes).observe(history, { attributes: true, attributeFilter: ['aria-busy'] });
}

/** Fill `card` for plan `p`; buttons only once server `confirmed`. */
function _fill(card, p, confirmed = false) {
  _watchBusy();
  const work = card.querySelector('.status-work');
  work?.remove();
  card.innerHTML = '';
  card._plan = p;
  const status = STATUS_LABEL[p.status] ? p.status : 'proposed';
  card.dataset.status = status;
  const head = el('div', 'draft-card-head');
  head.appendChild(planIcon());
  head.appendChild(el('span', 'draft-card-title', (p.kind === 'checklist' ? 'Checklist: ' : 'Plan: ') + (p.title || 'Plan')));
  head.appendChild(el('span', 'draft-card-chip plan-card-chip-' + status, STATUS_LABEL[status]));
  card.appendChild(head);
  if (p.goal) card.appendChild(el('div', 'draft-card-summary', p.goal));
  card.appendChild(stepList(p));
  if ((p.risks || []).length) card.appendChild(_bullets('Risks', p.risks));
  if ((p.acceptance || []).length) card.appendChild(_bullets('Acceptance', p.acceptance.map(i =>
    i.text + (i.origin === 'proposed' && i.by !== 'user' ? ' (proposed by the agent)' : ''))));
  const persona = _personaRow(card, p, confirmed && status === 'proposed');
  if (persona) card.appendChild(persona);
  const planNotes = planNotesBlock(p);
  if (planNotes) card.appendChild(planNotes);
  const added = notesBlock(p, { editable: confirmed && status !== 'dropped' });
  if (added) card.appendChild(added);
  const review = p.review || null;
  if (review && review.action === 'approved' && (status === 'approved' || status === 'done')) {
    card.appendChild(el('div', 'draft-card-note plan-card-review',
      'Approved by auto-review' + (review.reason && review.reason !== 'ok' ? ': ' + review.reason : '.')));
  } else if (review && review.action === 'held' && status === 'proposed') {
    card.appendChild(el('div', 'draft-card-note plan-card-review plan-card-review-held',
      'Auto-review held this plan for you: ' + (review.reason || 'it needs your OK.')));
  }
  if (status === 'verifying') card.appendChild(el('div', 'draft-card-note plan-card-verify', 'All steps ticked; checking that the goal was met.'));
  const verify = verifyBlock(p);
  if (verify) card.appendChild(verify);
  if (status === 'approved') {
    const note = el('div', 'draft-card-note plan-card-run-note', '');
    note.appendChild(el('span', 'plan-card-run-text', _runNoteText(p)));
    note.appendChild(document.createTextNode(' '));
    const link = el('a', 'plan-card-rail-link', 'Open in the plan rail');
    link.href = '#';
    link.addEventListener('click', (e) => { e.preventDefault(); window.planRail?.open?.(); });
    note.appendChild(link);
    card.appendChild(note);
  }
  const actions = el('div', 'draft-card-actions');
  if (confirmed) {
    const edit = () => {
      const form = planEditor(p, (saved) => _fill(card, saved || p, true));
      card.replaceChildren(head, form);
    };
    if (status === 'proposed') {
      const approve = btn('Approve and run', 'memory-toolbar-btn draft-card-btn draft-card-save', () => _approve(card, p), { span: true, attrs: { 'data-plan-action': 'approve' } });
      actions.appendChild(approve);
      if (_sid()) bindWork(approve, { sessionId: _sid() });
      actions.appendChild(btn('Edit', 'memory-toolbar-btn draft-card-btn', edit, { span: true }));
      actions.appendChild(btn('Drop', 'memory-toolbar-btn draft-card-btn', () => dropPlan(p, card), { span: true, attrs: { 'data-plan-action': 'drop' } }));
    } else if (status === 'approved') {
      actions.appendChild(btn('Edit', 'memory-toolbar-btn draft-card-btn', edit, { span: true }));
      actions.appendChild(btn('Drop', 'memory-toolbar-btn draft-card-btn', () => dropPlan(p, card), { span: true }));
    }
    else if (status !== 'dropped') actions.appendChild(btn('Edit', 'memory-toolbar-btn draft-card-btn', () => {
      card.replaceChildren(head, planTextEditor({ plan: p, onClose: (saved) => { _fill(card, p, true); if (saved) setTimeout(() => refreshPlanCard(card), 400); } }));
    }, { span: true }));
  }
  if (work) (card.querySelector('.plan-card-run-note') || actions).appendChild(work);
  card.appendChild(actions);
  card.appendChild(el('div', 'draft-card-error'));
}

/** Re-read plan live status and edited steps. */
export async function refreshPlanCard(card) {
  const id = card?.dataset?.planId;
  if (!id) return;
  try {
    _fill(card, await plansApi.get(id), true);
  } catch (e) {
    if (e.status === 404) {
      card.dataset.status = 'gone';
      card.querySelector('.draft-card-actions')?.replaceChildren();
      _showError(card, 'This plan no longer exists.');
    }
  }
}

function _existing(root, id) {
  return Array.from(root.querySelectorAll('.plan-card')).find(c => c.dataset.planId === id) || null;
}

/** Detached plan card element. */
export function planCardElement(plan, { refresh = true } = {}) {
  const p = plan || {};
  if (typeof p.id !== 'string' || !ID_RE.test(p.id)) return null;
  const card = el('div', 'ask-user-card draft-card plan-card');
  card.setAttribute('role', 'group');
  card.setAttribute('aria-label', 'Proposed plan');
  card.dataset.planId = p.id;
  _fill(card, p, false);
  if (refresh) refreshPlanCard(card);
  return card;
}

/** Show or update card for plan payload {id, title, steps, ...}. */
export function renderPlanCard(plan, opts = {}) {
  const p = plan || {};
  const root = opts.root || document.getElementById('chat-history');
  if (!root || typeof p.id !== 'string' || !ID_RE.test(p.id)) return null;
  let card = _existing(root, p.id);
  if (!card) {
    card = planCardElement(p, { refresh: false });
    root.appendChild(card);
  } else {
    _fill(card, p, false);
  }
  if (opts.refresh !== false) refreshPlanCard(card);
  return card;
}

/** Plan changed: update cards (editing one keeps form) and rail. */
export function updatePlanCard(plan) {
  if (!plan || typeof plan.id !== 'string') return;
  document.querySelectorAll('.plan-card').forEach((card) => {
    if (card.dataset.planId !== plan.id) return;
    const form = card.querySelector('.plan-edit');
    if (form) form.planChanged?.(plan);
    else _fill(card, plan, true);
  });
  window.planRail?.update?.(plan);
}

window.addEventListener(PLAN_EVENT, (e) => updatePlanCard(e.detail));

export default { renderPlanCard, updatePlanCard, refreshPlanCard, planCardElement, planEditor, announcePlan };
