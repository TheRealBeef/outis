// agent-appended plan items (issue / workaround / todo / note). Shared by plan card, rail panel and markers. Agent
// can't reword or remove; user can remove.
import { fmtDateTime, fmtWhen } from '../ui/widgets/fmtTime.js';
import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';
import { iconEl, CONCEPT } from '../ui/widgets/icons.js';
import Storage from '../ui/boot/storage.js';

const API = '/api/plans/';
Storage.remove('outis-plan-show-added');
export const NOTE_KINDS = ['issue', 'workaround', 'todo', 'note'];
export const NOTE_LABEL = { issue: 'Issue', workaround: 'Workaround', todo: 'To do', note: 'Note' };
const NOTE_ICON = { issue: CONCEPT.warning, workaround: 'shuffle', todo: 'circle-plus', note: 'file-text' };
const HISTORY_LABEL = {
  append: 'added', result: 'recorded a step result', note_edit: 'corrected a note', result_edit: 'corrected a step result', resolve: 'resolved', reopen: 'reopened', remove: 'removed', restore: 'restored',
  tick: 'ticked steps', add: 'added steps', change: 'changed steps', edit: 'edited',
  propose: 'proposed a step change', change_approved: 'change approved', change_rejected: 'change rejected',
  change_stale: 'change out of date', change_undone: 'change undone',
  approved: 'approved', done: 'done', goal_met: 'done: the goal is met', dropped: 'dropped', proposed: 'proposed',
  verifying: 'started the check', verify_passed: 'check passed', verify_failed: 'check failed, steps reopened',
  verify_stopped: 'check stopped', verify_unchecked: 'check ended without a verdict',
  accept_add: 'added acceptance points', accept_met: 'marked a point met', accept_failed: 'marked a point not met',
  accept_reopen: 'reopened a point', accept_edit: 'edited a point', accept_remove: 'removed a point',
  accept_retract: 'reopened a point (evidence changed)', accept_told: 'told the agent about a reopened point',
  accept_keep: 'kept a proposed point',
  accept_ticks: 'recorded several points', accept_shape: 'review flagged a point',
};

/** Kind's inline icon (monochrome, currentColor). */
export function noteIcon(kind, size = 11) {
  return iconEl(NOTE_ICON[kind] || NOTE_ICON.note, { size, cls: 'plan-note-icon' });
}

/** Icon + label badge of one kind (optional count). */
export function noteBadge(kind, count = null) {
  const b = el('span', 'plan-note-badge plan-note-' + kind);
  b.appendChild(noteIcon(kind));
  b.appendChild(el('span', 'plan-note-kind', NOTE_LABEL[kind] || kind));
  if (count != null) b.appendChild(el('span', 'plan-note-count', String(count)));
  return b;
}

async function _noteCall(planId, noteId, action) {
  const data = await apiJson(API + encodeURIComponent(planId) + '/notes/' + encodeURIComponent(noteId), {
    method: 'POST', body: { action },
  });
  return data.plan;
}

function _announce(plan) {
  if (plan && typeof plan.id === 'string') window.dispatchEvent(new CustomEvent('outis:plan', { detail: plan }));
}

async function _act(p, n, action) {
  try {
    _announce(await _noteCall(p.id, n.id, action));
    if (action === 'remove') {
      window.uiModule?.undoToastFor?.(`${NOTE_LABEL[n.kind] || 'Item'} removed from the plan`, async () => {
          try { _announce(await _noteCall(p.id, n.id, 'restore')); } catch (e) { window.uiModule?.showError?.(e.message); }
        });
    }
  } catch (e) {
    window.uiModule?.showToast?.(e.message);
  }
}

const TICK = 'check';
const REOPEN = 'rotate-ccw';
const REMOVE = 'x';

function _iconBtn(label, name, onClick) {
  return btn('', 'memory-toolbar-btn plan-edit-icon plan-note-btn', onClick, { title: label, icon: name, iconSize: 12 });
}

const CHANGE_LABEL = { new: 'new', changed: 'changed', moved: 'moved', done: 'done', reopened: 'reopened',
  resolved: 'resolved' };

export function changeChip(op) {
  const chip = el('span', 'draft-card-chip plan-change-chip', CHANGE_LABEL[op] || String(op));
  chip.title = 'Changed since you last looked at the plan';
  return chip;
}

/** "Added at turn 3, done at turn 5" ('' when unknown). */
export function turnTitle(s) {
  const bits = [];
  if (s.turn != null) bits.push(`${s.turn_op === 'changed' ? 'Changed' : 'Added'} at turn ${s.turn}`);
  if (s.done && s.done_turn != null) bits.push(`${bits.length ? 'done' : 'Done'} at turn ${s.done_turn}`);
  return bits.join(', ');
}

/** Steps (1-based) with open appended item: {step: [kinds]}. */
export function notesByStep(p) {
  const out = {};
  (p.notes || []).forEach((n) => {
    if (n.step && !n.done && n.kind !== 'note') (out[n.step] = out[n.step] || []).push(n.kind);
  });
  return out;
}

/** Plan-wide note item (`note` with no step). */
export function isPlanNote(n) { return !!n && n.kind === 'note' && !n.step; }

const URL_RE = /\bhttps?:\/\/[^\s<>"'`]+[^\s<>"'`.,;:!?)\]]/g;
const _expanded = new Set();

/** Text with line breaks, http(s) URLs as links; [[wiki]] linkified after. */
function _richText(cls, text) {
  const box = el('div', cls);
  String(text || '').split('\n').forEach((line, i) => {
    if (i) box.appendChild(document.createElement('br'));
    let at = 0;
    for (const m of line.matchAll(URL_RE)) {
      if (m.index > at) box.appendChild(document.createTextNode(line.slice(at, m.index)));
      const a = el('a', 'plan-record-link', m[0]);
      a.href = m[0];
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      box.appendChild(a);
      at = m.index + m[0].length;
    }
    if (at < line.length) box.appendChild(document.createTextNode(line.slice(at)));
  });
  if (String(text).includes('[[')) {
    import('../vault/wikiLinks.js').then(m => m.linkify?.(box)).catch(() => {});
  }
  return box;
}

function _outsideTag() {
  const o = el('span', 'plan-note-meta plan-note-outside', 'after outside content');
  o.title = 'Written in a turn that had read outside content (web pages, mail, files). Later turns keep the outside-content checks until you remove it.';
  return o;
}

/** Record text (folded past 3 lines) + foot. */
function _record(cls, text, { outside = false, key = '' } = {}) {
  const wrap = el('div', cls);
  const body = _richText('plan-record-text', text);
  wrap.appendChild(body);
  const long = String(text).split('\n').length > 3 || String(text).length > 240;
  const foot = el('div', 'plan-note-foot plan-record-foot');
  if (outside) foot.appendChild(_outsideTag());
  if (long) {
    const open = _expanded.has(key);
    body.classList.toggle('plan-record-folded', !open);
    const more = el('button', 'draft-card-label plan-record-more', open ? 'less' : 'more');
    more.type = 'button';
    more.setAttribute('aria-expanded', String(open));
    more.addEventListener('click', () => {
      const now = body.classList.toggle('plan-record-folded');
      more.textContent = now ? 'more' : 'less';
      more.setAttribute('aria-expanded', String(!now));
      if (now) _expanded.delete(key); else _expanded.add(key);
    });
    foot.appendChild(more);
  }
  if (foot.childNodes.length) wrap.appendChild(foot);
  return wrap;
}

/** "14:05" today, else "24 Oct, 14:05" ('' when unknown). */
export function whenText(iso, now = new Date()) {
  return fmtWhen(iso, { now });
}

function _whenTag(item) {
  const when = whenText(item.at);
  if (!when) return null;
  const tag = el('span', 'plan-note-meta plan-record-when', item.edited_at ? `${when}, edited` : when);
  const full = (v) => fmtDateTime(v, { year: true }) || String(v);
  tag.title = item.edited_at ? `Written ${full(item.at)}, corrected ${full(item.edited_at)}` : `Written ${full(item.at)}`;
  return tag;
}

/** Step `s` result (0-based i) or null.  multi-part results listed in order, timed. */
export function stepResultBlock(p, s, i) {
  if (!s || !s.result) return null;
  const parts = Array.isArray(s.results) ? s.results : [];
  if (parts.length > 1 || (parts.length === 1 && parts[0].at)) {
    const box = el('div', 'plan-step-result plan-step-results');
    parts.forEach((e, k) => {
      const part = _record('plan-step-result-part', e.text, { outside: !!e.outside, key: `${p.id}|step${i}|${e.id}` });
      part.dataset.resultId = e.id;
      const when = _whenTag(e);
      if (when) part.insertBefore(when, part.firstChild);
      if (k) part.classList.add('plan-step-result-more');
      box.appendChild(part);
    });
    box.setAttribute('aria-label', `Step ${i + 1} results`);
    return box;
  }
  const box = _record('plan-step-result', s.result, { outside: !!s.result_outside, key: `${p.id}|step${i}` });
  box.setAttribute('aria-label', `Step ${i + 1} result`);
  return box;
}

/** Plan-wide "Notes" block, or null. */
export function planNotesBlock(p, { changes = null } = {}) {
  const notes = (p.notes || []).filter(isPlanNote);
  if (!notes.length) return null;
  const ops = (changes && changes.notes) || {};
  const box = el('div', 'plan-plan-notes plan-card-section');
  const head = el('div', 'plan-notes-head');
  head.appendChild(el('span', 'draft-card-label', 'Notes'));
  box.appendChild(head);
  const list = el('ul', 'plan-notes-list');
  notes.forEach((n) => {
    const li = el('li', 'plan-note plan-plan-note' + (ops[n.id] ? ' plan-step-changed' : ''));
    li.dataset.noteId = n.id;
    li.dataset.kind = 'note';
    const when = turnTitle(n);
    if (when) li.title = when;
    if (ops[n.id]) li.appendChild(changeChip(ops[n.id]));
    const whenTag = _whenTag(n);
    if (whenTag) li.appendChild(whenTag);
    li.appendChild(_record('plan-plan-note-body', n.text, { outside: !!n.outside, key: `${p.id}|${n.id}` }));
    list.appendChild(li);
  });
  box.appendChild(list);
  return box;
}

/** Proposal / problem items of plan `p` (not notes), or null. `editable`: Resolve / Reopen / Remove. */
export function notesBlock(p, { editable = false, changes = null } = {}) {
  const notes = (p.notes || []).filter(n => n.kind !== 'note');
  if (!notes.length) return null;
  const ops = (changes && changes.notes) || {};
  const box = el('div', 'plan-notes plan-card-section');
  const head = el('div', 'plan-notes-head');
  head.appendChild(el('span', 'draft-card-label', 'Added along the way'));
  const counts = el('span', 'plan-notes-counts');
  const tally = p.note_counts || {};
  NOTE_KINDS.filter(k => k !== 'note').forEach((k) => {
    const c = tally[k] != null ? tally[k] : notes.filter(n => n.kind === k).length;
    if (c) counts.appendChild(noteBadge(k, c));
  });
  head.appendChild(counts);
  box.appendChild(head);
  const list = el('ul', 'plan-notes-list');
  notes.forEach((n) => {
    const li = el('li', 'plan-note' + (n.done ? ' plan-note-done' : '') + (ops[n.id] ? ' plan-step-changed' : ''));
    li.dataset.noteId = n.id;
    li.dataset.kind = n.kind;
    const when = turnTitle(n);
    if (when) li.title = when;
    const top = el('div', 'plan-note-head');
    top.appendChild(noteBadge(n.kind));
    if (ops[n.id]) top.appendChild(changeChip(ops[n.id]));
    if (n.step) top.appendChild(el('span', 'plan-note-meta plan-note-step', `step ${n.step}`));
    if (n.done) top.appendChild(el('span', 'plan-note-meta plan-note-resolved', 'resolved'));
    if (editable) {
      const acts = el('span', 'plan-note-actions');
      acts.appendChild(_iconBtn(n.done ? 'Reopen' : 'Resolve', n.done ? REOPEN : TICK,
        () => _act(p, n, n.done ? 'reopen' : 'resolve')));
      acts.appendChild(_iconBtn('Remove', REMOVE, () => _act(p, n, 'remove')));
      top.appendChild(acts);
    }
    li.appendChild(top);
    li.appendChild(_richText('plan-note-text', n.text));
    if (n.outside) {
      const line = el('div', 'plan-note-foot');
      line.appendChild(_outsideTag());
      li.appendChild(line);
    }
    list.appendChild(li);
  });
  box.appendChild(list);
  return box;
}

/** Plan History (newest first) or null; folded unless `open`; `onToggle(open)` on toggle. */
export function historyBlock(p, { open = false, onToggle = null } = {}) {
  const rows = (p.history || []).slice().reverse();
  if (!rows.length) return null;
  const det = el('div', 'plan-history plan-card-section');
  const toggle = el('button', 'plan-history-toggle draft-card-label', `History (${rows.length})`);
  toggle.type = 'button';
  toggle.setAttribute('aria-expanded', String(!!open));
  det.appendChild(toggle);
  const list = el('ol', 'plan-history-list');
  list.hidden = !open;
  toggle.addEventListener('click', () => {
    list.hidden = !list.hidden;
    toggle.setAttribute('aria-expanded', String(!list.hidden));
    onToggle?.(!list.hidden);
  });
  rows.forEach((r) => {
    const note = !!(r.kind && NOTE_LABEL[r.kind]);
    const li = el('li', 'plan-history-row' + (note ? ' plan-history-note' : ''));
    if (note) li.appendChild(noteBadge(r.kind));
    const who = r.by === 'user' ? 'You' : (r.by === 'agent' ? 'Agent' : String(r.by || ''));
    let text = `${who} ${HISTORY_LABEL[r.op] || r.op}`;
    if (r.text) text += `: ${r.text}`;
    li.appendChild(el('span', 'plan-history-text', text));
    const when = r.at ? new Date(r.at) : null;
    if (when && !isNaN(when)) li.appendChild(el('span', 'plan-note-meta', `v${r.v ?? ''} · ${fmtDateTime(when)}`));
    list.appendChild(li);
  });
  det.appendChild(list);
  return det;
}

const VERIFY_HEAD = { passed: 'Check passed', failed: 'Check failed', stopped: 'Check stopped', unchecked: 'Not checked' };

/** Check outcome line(s) for p.verify; null while running / none. */
export function verifyBlock(p) {
  const v = p && p.verify;
  if (!v || !VERIFY_HEAD[v.state]) return null;
  const box = el('div', 'plan-card-section plan-verify plan-verify-' + v.state);
  box.setAttribute('role', 'note');
  const head = el('div', 'plan-verify-head', VERIFY_HEAD[v.state]);
  if (v.state !== 'passed' && (v.steps || []).length) {
    head.appendChild(el('span', 'plan-note-meta', ` · step${v.steps.length === 1 ? '' : 's'} ${v.steps.join(', ')} reopened`));
  }
  box.appendChild(head);
  if (v.note) box.appendChild(el('div', 'plan-verify-note', v.note));
  return box;
}

export default { notesBlock, planNotesBlock, stepResultBlock, isPlanNote, historyBlock, noteIcon, noteBadge, notesByStep,
  NOTE_KINDS, NOTE_LABEL };
