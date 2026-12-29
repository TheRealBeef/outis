import { registerStripChips, renderStrip } from './contextRefs.js';
import { researchCardState } from './backgroundToolJobs.js';
import chatRenderer from './renderer.js?v=20261027b9';
import markdownModule from '../ui/widgets/markdown.js';
import { icon as drawIcon, CONCEPT } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';
import Storage from '../ui/boot/storage.js';
import { toggledEscapeLayer } from '../ui/window/escMenuStack.js';
import { subscribe as liveSubscribe, touches as liveTouches, connected as liveConnected, debounce as liveDebounce } from '../ui/live.js';
import { chipHtml, mount as mountChips, BACKSTOP_MS } from '../ui/widgets/statusChip.js';
import ticker from '../ui/widgets/ticker.js';
import { actionFacts, callBody } from '../ui/widgets/callBody.js';
import { keepField, helperKey } from './drafts.js';

const API = '/api/autonomy';
const POLL_MS = 3000;
const SUBCHAT_POLL_MS = 1500;
const IDLE_POLL_MS = 15000;
const PING_MS = 250;
const LIVE = new Set(['queued', 'running', 'waiting', 'paused']);
const RETRYABLE = new Set(['failed', 'interrupted', 'stopped']);

let _sid = '';
let _snap = null;
let _snapTypeAt = 0;
let _timer = null;
let _inflight = false;
let _again = false;
let _openHelper = '';
let _inflightSid = '';
let _inflightAt = 0;
const REFRESH_JOIN_MS = 250;
let _resuming = '';
let _resumeTimer = 0;
const RESUME_GRACE_MS = 2000;

const _i = (name, size = 14) => drawIcon(name, { size });
const ICONS = {
  running: _i(CONCEPT.running),
  queued: _i(CONCEPT.queued),
  waiting: _i(CONCEPT.approval),
  paused: _i(CONCEPT.paused),
  play: _i('play', 13),
  done: _i(CONCEPT.done),
  stopped: _i(CONCEPT.stopped),
  failed: _i(CONCEPT.failed),
  interrupted: _i(CONCEPT.interrupted),
  x: _i(CONCEPT.close, 12),
  loop: _i('repeat'),
  back: _i('chevron-left'),
  chevron: _i('chevron-down', 12),
  open: _i(CONCEPT.external, 13),
  retry: _i(CONCEPT.retry, 13),
  goal: _i(CONCEPT.goal, 13),
  helper: _i(CONCEPT.helper, 13),
};

function _currentSid() { return window.sessionModule?.getCurrentSessionId?.() || ''; }
export function formatAge(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} m ${String(s % 60).padStart(2, '0')} s`;
  return `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, '0')} m`;
}

/** Helper card status line (pure; tests). Inherited mode named ("Plan", "Ask"). */
export function helperLine(h) {
  const line = _statusLine(h);
  return h?.mode_label ? [line, h.mode_label].filter(Boolean).join(' · ') : line;
}

const _stepText = (h) => `step ${h.rounds || 0}${h.max_rounds ? `/${h.max_rounds}` : ''}`;
const _steps = (h) => `${h.rounds || 0} step${h.rounds === 1 ? '' : 's'}`;

/** Why a helper is paused and who it waits for (pure; tests). */
function pauseLine(h) {
  const p = h?.pause || {};
  const why = String(p.reason || '').trim();
  switch (p.kind) {
    case 'ask': return `asks the main agent${why ? `: ${why}` : ''}`;
    case 'host': return 'paused · waits for the model host, goes on by itself';
    case 'review_wait': return 'waits for the progress review';
    case 'goal': return 'paused with the goal';
    default: return `paused · ${p.ask_user ? 'waiting for you' : 'the main agent decides'}${why ? `: ${why}` : ''}`;
  }
}

function _statusLine(h) {
  const steps = _stepText(h);
  switch (h.status) {
    case 'running':
      if (h.sync) return `${steps} · ${formatAge(h.elapsed_s)} · main agent waits for its result`;
      return [steps, h.current || '', formatAge(h.elapsed_s), h.model_choice === 'fast' ? 'fast model' : '',
        h.flag ? `${h.flag} (it got a note; Lookout looks)` : '']
        .filter(Boolean).join(' · ');
    case 'queued':
      return h.no_room ? "queued · waiting for room in the model's memory"
        : h.queue_ahead ? `queued · ${h.queue_ahead} ahead · starts when a model slot is free`
        : 'queued · starts when a model slot is free';
    case 'waiting': return 'waiting for your approval (below)';
    case 'paused': return `${pauseLine(h)} · ${_steps(h)}`;
    case 'done': return `done · ${_steps(h)} · ${formatAge(h.elapsed_s)}`;
    case 'stopped': return `stopped${h.stopped ? ` (${h.stopped})` : ''} after ${_steps(h)} · partial result kept`;
    case 'failed': return `failed: ${h.error || 'no result'}`;
    case 'interrupted': return `${_cutOff(h)} · ${_steps(h)}`;
    default: return h.status || '';
  }
}

/** A restart cut it off: it goes on with the chat, or its report is what it had. */
const _cutOff = (h) => (_onHold(h) ? 'paused after a restart' : 'cut off by a restart');
const _onHold = (h) => h.status === 'interrupted' && h.resumable && !h.delivered;
const _needsYou = (h) => h.status === 'waiting' || (h.status === 'paused' && !!h.pause?.ask_user);

/** Wakeup chip / row label (pure; tests). Loops show continuations left. */
export function wakeupLabel(w) {
  if (w?.origin === 'verify') return 'Plan check next';
  const lead = w?.status === 'paused' ? 'Paused: continues' : 'Continues';
  return w?.loop_n ? `${lead} · ${w.loop_text || `${w.loop_left || 0} of ${w.loop_n} left`}` : `${lead} ${w?.when_text || ''}`.trim();
}

// ── server calls ────────────────────────────────────────────────

export async function refresh(sid = _currentSid()) {
  if (sid !== _sid) {
    _sid = sid; _snap = null;
    if (_openHelper) closeTranscript();
    for (const n of _cards.values()) n.remove();
    _cards.clear();
    _render();
  }
  // Call during a fetch runs again after it (else chat switch / tool event lost until next poll).
  if (!sid) return _snap;
  if (_inflight) { if (!(sid === _inflightSid && Date.now() - _inflightAt < REFRESH_JOIN_MS)) _again = true; return _snap; }
  _inflight = true;
  _inflightSid = sid;
  _inflightAt = Date.now();
  const typeAt = window.chatType?.version?.() || 0;
  try {
    const res = await fetch(`${API}/chat/${encodeURIComponent(sid)}`, { credentials: 'same-origin' });
    if (!res.ok || sid !== _sid) return _snap;
    const next = await res.json();
    if (sid !== _sid) return _snap;  // switched while the body was read: the last chat's state never lands here
    _snap = next;
    _snapTypeAt = typeAt;
  } catch (_) {
    return _snap;
  } finally {
    _inflight = false;
    if (_again) { _again = false; setTimeout(() => { refresh(); }, 0); }
  }
  if (sid === _sid) _render();
  _schedule();
  return _snap;
}

function _schedule() {
  clearTimeout(_timer);
  const busy = !!(_snap && ((_snap.wakeups || []).length
    || (_snap.helpers || []).some(h => LIVE.has(h.status)) || _openHelper
    || _snap.run_active || _snap.plan_status === 'verifying' || _snap.goal
    || (_snap.bg_jobs || []).some(j => j.status === 'running')));
  const openLive = !!_openHelper && (_snap?.helpers || []).some(h => h.id === _openHelper && LIVE.has(h.status));
  const wait = openLive ? SUBCHAT_POLL_MS : liveConnected() ? BACKSTOP_MS : busy ? POLL_MS : IDLE_POLL_MS;
  _timer = setTimeout(async () => {
    if (!document.hidden) await refresh();
    _schedule();
  }, wait);
}

/** Status record of one row out of the snapshot (`statuses`); null if none. */
export function recordFor(snap, kind, id) {
  const list = snap && Array.isArray(snap.statuses) ? snap.statuses : [];
  return list.find(r => r && r.kind === kind && String(r.id) === String(id)) || null;
}

/** Row meta: the record's chip when there is one, else `text`. Row icon hides behind the chip's own dot. */
function _setMeta(row, rec, text, { detail = false } = {}) {
  const meta = row.querySelector('.autonomy-row-meta');
  if (!meta) return;
  const sig = rec ? JSON.stringify(rec) : `t:${text}`;
  if (meta._sig === sig) return;
  meta._sig = sig;
  meta.querySelectorAll('.status-elapsed').forEach(x => ticker.remove(x));
  if (rec) {
    meta.innerHTML = chipHtml(rec, { action: false, progress: true, detail });
    meta.classList.add('autonomy-row-status');
    mountChips(meta);
  } else {
    meta.classList.remove('autonomy-row-status');
    meta.textContent = text;
  }
  const icon = row.querySelector('.autonomy-row-icon');
  if (icon) icon.hidden = !!rec;
}

const _pinged = liveDebounce(() => { if (_sid) refresh(); }, PING_MS);
try {
  liveSubscribe('status', (ping) => { if (_sid && (ping.resync || liveTouches(ping, _sid))) _pinged(); });
} catch (_) { /* no feed */ }

async function stopHelper(id) {
  try { await apiJson(`${API}/helpers/${encodeURIComponent(id)}/stop`, { body: {} }); }
  catch (e) { window.uiModule?.showToast?.(`Could not stop the helper: ${e.message}`); return; }
  window.uiModule?.showToast?.('Stopping the helper; it keeps what it did');
  refresh();
}

async function stopJob(sid, id) {
  if (!sid || !id) return false;
  let out;
  try { out = await apiJson(`${API}/chat/${encodeURIComponent(sid)}/jobs/${encodeURIComponent(id)}/stop`, { body: {} }); }
  catch (e) { window.uiModule?.showToast?.(`Could not stop the job: ${e.message}`); return false; }
  window.uiModule?.showToast?.(out?.stopped ? 'Shell job stopped' : 'The job had already ended');
  refresh();
  return true;
}

async function answerHelper(id, decision) {
  try { await apiJson(`${API}/helpers/${encodeURIComponent(id)}/approval`, { body: { decision } }); }
  catch (e) { window.uiModule?.showToast?.(`Not answered: ${e.message}`); return; }
  refresh();
}

async function cancelWakeup(sid, id) {
  try { await apiJson(`${API}/chat/${encodeURIComponent(sid)}/wakeups/${encodeURIComponent(id)}/cancel`, { body: {} }); }
  catch (e) { window.uiModule?.showToast?.(`Could not cancel: ${e.message}`); return; }
  window.uiModule?.undoToastFor?.('Wakeup cancelled', async () => {
      try { await apiJson(`${API}/chat/${encodeURIComponent(sid)}/wakeups/${encodeURIComponent(id)}/restore`, { body: {} }); }
      catch (e) { window.uiModule?.showToast?.(`Not restored: ${e.message}`); return; }
      refresh();
    });
  refresh();
}

/** Go on where it was; `text` = a message it reads first. */
async function continueHelper(id, text = '') {
  try { await apiJson(`${API}/helpers/${encodeURIComponent(id)}/continue`, { body: { text } }); }
  catch (e) { window.uiModule?.showToast?.(`Not continued: ${e.message}`); refresh(); return false; }
  window.uiModule?.showToast?.('The helper goes on where it was');
  refresh();
  return true;
}

async function pauseGoal(sid) {
  if (!sid) return;
  try { await apiJson(`${API}/chat/${encodeURIComponent(sid)}/goal/pause`, { body: {} }); }
  catch (e) { window.uiModule?.showToast?.(`Not paused: ${e.message}`); return; }
  window.uiModule?.showToast?.('Goal paused: the answer being written still ends, its helpers hold');
  refresh();
}

async function retryHelper(id) {
  try { await apiJson(`${API}/helpers/${encodeURIComponent(id)}/retry`, { body: {} }); }
  catch (e) { window.uiModule?.showToast?.(`Not retried: ${e.message}`); return; }
  window.uiModule?.showToast?.('Retrying: the agent starts the helper again with the same task');
  refresh();
}

export async function resumeChat(sid = _sid) {
  if (!sid) return;
  try { await apiJson(`${API}/chat/${encodeURIComponent(sid)}/resume`, { body: {} }); }
  catch (e) { window.uiModule?.showToast?.(`Not continued: ${e.message}`); return; }
  window.uiModule?.showToast?.('The chat goes on with its work');
  refresh();
}

export async function continuePlan(sid = _sid) {
  if (!sid) return;
  try { await apiJson(`${API}/chat/${encodeURIComponent(sid)}/plan_continue`, { body: {} }); }
  catch (e) { window.uiModule?.showToast?.(`Not continued: ${e.message}`); return; }
  refresh();
}

export async function stopChat(sid = _sid) {
  if (!sid) return;
  let out;
  try { out = await apiJson(`${API}/chat/${encodeURIComponent(sid)}/stop`, { body: {} }); }
  catch (e) { window.uiModule?.showToast?.(`Could not stop: ${e.message}`); return; }
  if (out?.turn_only) {
    window.uiModule?.showToast?.(RUN_TURN_ONLY);
    refresh();
    return;
  }
  const bits = [];
  if (out?.run) bits.push('the running turn');
  if (out?.helpers) bits.push(`${out.helpers} helper${out.helpers === 1 ? '' : 's'}`);
  if (out?.wakeups) bits.push(`${out.wakeups} wakeup${out.wakeups === 1 ? '' : 's'}`);
  window.uiModule?.showToast?.(bits.length ? `Stopped: ${bits.join(', ')}. Write to continue.` : 'Nothing was running.');
  refresh();
}

async function stopAll() {
  let out;
  try { out = await apiJson(API + '/stop_all', { body: {} }); }
  catch (e) { window.uiModule?.showToast?.(`Could not stop: ${e.message}`); return; }
  window.uiModule?.showToast?.(`Stopped background work in ${out?.chats || 0} chat${out?.chats === 1 ? '' : 's'}.`);
  refresh();
}

export async function stopGoal(sid = _sid) {
  if (!sid) return;
  let out;
  try { out = await apiJson(`${API}/chat/${encodeURIComponent(sid)}/goal/stop`, { body: {} }); }
  catch (e) { window.uiModule?.showToast?.(`Could not stop the goal: ${e.message}`); return; }
  window.uiModule?.showToast?.(out?.goal?.turn_only ? RUN_TURN_ONLY : 'Goal stopped');
  refresh();
}

const RUN_TURN_ONLY = 'Stopped this turn: the project run goes on (Stop run on its Overview ends the run)';

export async function setPlanAuto(on, sid = _sid) {
  if (!sid) return;
  try { await apiJson(`${API}/chat/${encodeURIComponent(sid)}/plan_auto`, { body: { on: !!on } }); }
  catch (e) { window.uiModule?.showToast?.(`Not changed: ${e.message}`); return; }
  refresh();
}

// ── helper cards ────────────────────────────────────────────────

const _cards = new Map();
const _expanded = new Set();

/** Helper display name (pure; tests): goal name, else "Helper #n". */
export function helperLabel(h) {
  const name = String(h?.label || h?.name || '').trim();
  if (name && !/^helper\s*#?\s*\d+$/i.test(name)) return name;
  return `Helper #${h?.number ?? '?'}`;
}

/** Card progress text (pure; tests). Inherited mode named ("Plan", "Ask"). */
export function cardProgress(h) {
  const line = _cardProgress(h);
  return h?.mode_label ? [line, h.mode_label].filter(Boolean).join(' · ') : line;
}

function _cardProgress(h) {
  const steps = h.max_rounds ? `${h.rounds || 0}/${h.max_rounds} steps` : _steps(h);
  switch (h.status) {
    case 'running': return [h.writing ? 'writing' : 'working', steps, formatAge(h.elapsed_s)].join(' · ');
    case 'queued': return h.no_room ? 'queued · waiting for room' : h.queue_ahead ? `queued · ${h.queue_ahead} ahead` : 'queued';
    case 'waiting': return 'waiting for your approval';
    case 'paused': return pauseLine(h);
    case 'done': return `done · ${_steps(h)} · ${formatAge(h.elapsed_s)}`;
    case 'stopped': return `stopped · ${_steps(h)} · partial result`;
    case 'failed': return `failed${h.error ? `: ${h.error}` : ''}`;
    case 'interrupted': return `${_cutOff(h)} · ${_steps(h)}`;
    default: return h.status || '';
  }
}

function _approvalBox(h) {
  const a = h.approval || {};
  const who = helperLabel(h);
  const box = el('div', 'helper-approval');
  box.dataset.approvalId = String(a.approval_id || '');
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', `Approval for ${who}`);
  box.appendChild(el('div', 'helper-approval-label', `${who} asks to do this`));
  if (a.summary) box.appendChild(el('div', 'helper-approval-summary', a.summary));
  if (a.run_scope_words) box.appendChild(el('div', 'helper-approval-scope', `Runs ${a.run_scope_words}`));
  if (Array.isArray(a.effect_words) && a.effect_words.length) {
    box.appendChild(el('div', 'helper-approval-effects', `This can ${a.effect_words.join(', ')}.`));
  }
  if (a.action) box.appendChild(callBody(a.action, { more: actionFacts(a.action, a.description) }));
  const row = el('div', 'helper-approval-actions');
  const opts = (Array.isArray(a.options) && a.options.length ? a.options
    : [{ label: 'Allow this time', value: 'approve_task' }, { label: 'Deny', value: 'deny' }]);
  for (const o of opts) {
    const b = el('button', `helper-approval-btn${o.value === 'deny' ? ' deny' : ' allow'}`, o.label);
    b.type = 'button';
    b.dataset.decision = o.value;
    if (o.description) b.title = o.description;
    b.addEventListener('click', () => { row.querySelectorAll('button').forEach(x => { x.disabled = true; }); answerHelper(h.id, o.value); });
    row.appendChild(b);
  }
  box.appendChild(row);
  return box;
}

function _toolIcon(tool) {
  try { return chatRenderer.renderToolIcon?.(tool, '') || ''; } catch (_) { return ''; }
}

function _md(text) {
  try { return markdownModule.processWithThinking(markdownModule.squashOutsideCode(String(text || ''))); }
  catch (_) { return ''; }
}

function _tailLines(h) {
  const box = document.createDocumentFragment();
  if (LIVE.has(h.status)) {
    const items = (h.tail || []).slice(-3);
    if (!items.length) box.appendChild(el('div', 'helper-tail-line muted', h.status === 'queued' ? 'Waits for a model slot.' : 'Starting…'));
    for (const t of items) {
      const line = el('div', `helper-tail-line ${t.kind || ''} ${String(t.state || '').replace(/\s+/g, '-')}`);
      if (t.kind === 'tool') {
        const icon = el('span', 'helper-tail-icon');
        icon.innerHTML = _toolIcon(t.tool);
        line.appendChild(icon);
      }
      line.appendChild(el('span', 'helper-tail-text', t.kind === 'text' ? `“${t.text}”` : t.text));
      if (t.kind === 'tool' && t.state) line.appendChild(el('span', 'helper-tail-state', t.state));
      box.appendChild(line);
    }
  } else {
    const full = el('div', 'helper-card-report');
    full.innerHTML = _md(h.summary || h.error || 'No result.');
    box.appendChild(full);
    if (String(h.summary || '').length >= 600) box.appendChild(el('div', 'helper-tail-line muted', 'Open for the whole report.'));
  }
  return box;
}

function _buildCard(h) {
  const card = el('article', 'helper-card');
  card.dataset.helperId = h.id;
  const head = el('div', 'helper-card-head');
  const icon = el('span', 'helper-card-icon');
  icon.setAttribute('aria-hidden', 'true');
  const title = el('button', 'helper-card-title');
  title.type = 'button';
  title.setAttribute('aria-expanded', 'false');
  const chev = el('span', 'helper-card-chevron');
  chev.innerHTML = ICONS.chevron;
  chev.setAttribute('aria-hidden', 'true');
  title.append(el('span', 'helper-card-name'), el('span', 'helper-card-progress'), chev);
  title.addEventListener('click', () => {
    if (_expanded.has(h.id)) _expanded.delete(h.id); else _expanded.add(h.id);
    _patchCard(card, card._helper, true);
  });
  const actions = el('span', 'helper-card-actions');
  head.append(icon, title, actions);
  card.appendChild(head);
  const preview = el('div', 'helper-card-preview');
  preview.hidden = true;
  card.appendChild(preview);
  const tail = el('div', 'helper-card-tail');
  tail.setAttribute('role', 'status');
  tail.hidden = true;
  card.appendChild(tail);
  _patchCard(card, h, true);
  return card;
}

function _canContinue(h) {
  // one held with the goal goes on with it
  return !!h.resumable && (h.status === 'paused' ? h.pause?.kind !== 'goal' : RETRYABLE.has(h.status));
}

const _planSteps = (h) => {
  const s = h.plan_steps?.length ? h.plan_steps : h.plan_step ? [h.plan_step] : [];
  return s.length ? `plan step${s.length === 1 ? '' : 's'} ${s.join(', ')}` : '';
};

function _patchCard(card, h, force = false) {
  const prev = card._helper || {};
  card._helper = h;
  const who = helperLabel(h);
  if (force || prev.status !== h.status || prev.resumable !== h.resumable) {
    card.className = `helper-card ${h.status}`;
    card.dataset.status = h.status;
    const icon = card.querySelector('.helper-card-icon');
    icon.className = `helper-card-icon ${h.status}`;
    icon.innerHTML = ICONS[h.status] || ICONS.queued;
    const actions = card.querySelector('.helper-card-actions');
    actions.replaceChildren();
    if (_canContinue(h)) {
      const go = btn('', 'helper-card-continue helper-icon-btn', async () => { go.disabled = true; if (!await continueHelper(h.id)) go.disabled = false; }, { title: 'Continue: it goes on where it was. Open it to add a message' });
      go.innerHTML = ICONS.play;
      go.setAttribute('aria-label', `Continue ${who}`);
      actions.appendChild(go);
    }
    if (RETRYABLE.has(h.status)) {
      const retry = btn('', 'helper-card-retry helper-icon-btn', () => { retry.disabled = true; retryHelper(h.id); }, { title: 'Start again: a new helper with the same task' });
      retry.innerHTML = ICONS.retry;
      retry.setAttribute('aria-label', `Start ${who} again`);
      actions.appendChild(retry);
    }
    const open = btn('', 'helper-card-open helper-icon-btn', () => openTranscript(h.id), { title: 'Open its sub-chat: what it does, its full result; message it while it works' });
    open.innerHTML = ICONS.open;
    open.setAttribute('aria-label', `Open ${who}`);
    actions.appendChild(open);
    if (LIVE.has(h.status)) {
      const x = btn('', 'helper-card-stop helper-icon-btn', () => { x.disabled = true; stopHelper(h.id); }, { title: 'Stop this helper (it keeps what it did)' });
      x.innerHTML = ICONS.x;
      x.setAttribute('aria-label', `Stop ${who}`);
      actions.appendChild(x);
    }
  }
  const name = card.querySelector('.helper-card-name');
  if (name.textContent !== who) name.textContent = who;
  const title = card.querySelector('.helper-card-title');
  title.title = `${who} (helper #${h.number}${_planSteps(h) ? `, ${_planSteps(h)}` : ''}${h.persona ? `, as ${h.persona}` : ''}): ${h.status === 'running' && h.current ? `now ${h.current}` : helperLine(h)}`;
  const prog = card.querySelector('.helper-card-progress');
  const progText = [cardProgress(h), _planSteps(h), h.persona].filter(Boolean).join(' · ');
  if (prog.textContent !== progText) prog.textContent = progText;
  const open = _expanded.has(h.id);
  title.setAttribute('aria-expanded', String(open));
  card.classList.toggle('expanded', open);
  const preview = card.querySelector('.helper-card-preview');
  const inBlock = !!card.dataset.inBlock;
  const previewText = (inBlock ? open : !open) && !LIVE.has(h.status) ? String(h.summary || h.error || '').trim() : '';
  if (preview.dataset.text !== previewText) {
    preview.dataset.text = previewText;
    preview.hidden = !previewText;
    preview.innerHTML = previewText ? _md(previewText.split('\n').filter(l => l.trim()).slice(0, 4).join('\n')) : '';
  }
  const tail = card.querySelector('.helper-card-tail');
  const tailOpen = open && !(inBlock && !LIVE.has(h.status));
  const tailSig = tailOpen ? JSON.stringify([h.status, h.tail, h.summary, h.error]) : '';
  if (force || tail.dataset.sig !== tailSig) {
    tail.dataset.sig = tailSig;
    tail.hidden = !tailOpen;
    tail.replaceChildren(...(tailOpen ? [_tailLines(h)] : []));
  }
  const want = h.status === 'waiting' && h.approval ? String(h.approval.approval_id || '') : null;
  const box = card.querySelector(':scope > .helper-approval');
  if (want === null) box?.remove();
  else if (!box || box.dataset.approvalId !== want) {
    const fresh = _approvalBox(h);
    if (box) box.replaceWith(fresh); else card.appendChild(fresh);
  }
}

/** delegate_task row that started helper #n (live or saved). */
function _spawnRow(box, h) {
  const re = new RegExp(`\\bhelper #${Number(h.number)}\\b`, 'i');
  const nodes = box.querySelectorAll('.agent-thread-node');
  for (let i = nodes.length - 1; i >= 0; i--) {
    const n = nodes[i];
    const ev = n._toolEvent;
    if (ev && ev.tool && ev.tool !== 'delegate_task') continue;
    const text = ev ? String(ev.output || '') : n.textContent || '';
    if (/Started helper #|already works on this|waits for the user's approval|Sub-agent summary/i.test(text) && re.test(text)) return n;
  }
  return null;
}

function _anchorFor(box, h) {
  const row = _spawnRow(box, h);
  const thread = row?.closest('.agent-thread');
  if (thread && thread.parentElement === box) return thread;
  const at = Date.parse(h.created_at || '') || 0;
  const msgs = [...box.querySelectorAll(':scope > .msg-ai')];
  for (const m of msgs) {
    const t = Date.parse(m.dataset.at || m.querySelector('[data-at]')?.dataset.at || '') || 0;
    if (t && t >= at) return m;
  }
  return null;
}

function _place(box, card, h) {
  const anchor = _anchorFor(box, h);
  if (anchor) {
    let after = anchor;
    while (after.nextElementSibling && (after.nextElementSibling.classList.contains('helper-card')
      || after.nextElementSibling.classList.contains('helper-block'))
      && after.nextElementSibling !== card) after = after.nextElementSibling;
    if (after.nextElementSibling !== card) after.insertAdjacentElement('afterend', card);
    return;
  }
  if (card.parentElement === box) return;
  const tail = box.querySelector(':scope > .chat-tail');
  if (tail) box.insertBefore(card, tail); else box.appendChild(card);
}

const BLOCK_MIN = 3;
const HELPER_GROUP_GAP_MS = 60000;
const _blocks = new Map();
const _blockOpen = new Map();
const URGENCY = ['waiting', 'paused', 'failed', 'running', 'queued', 'interrupted', 'stopped', 'done'];

function _rankOf(h) {
  const i = URGENCY.indexOf(h.status);
  return i < 0 ? URGENCY.length : i;
}

/** Helper block header (pure; tests). */
export function blockSummary(hs) {
  const n = (st) => hs.filter(h => h.status === st).length;
  const parts = [`${hs.length} helpers`];
  const needs = hs.filter(_needsYou).length;
  if (needs) parts.push(`${needs} waiting for you`);
  if (n('failed')) parts.push(`${n('failed')} failed`);
  if (n('running')) parts.push(`${n('running')} running`);
  if (n('queued')) parts.push(`${n('queued')} queued`);
  const cut = hs.filter(_onHold).length;
  const held = n('paused') + n('waiting') - needs + cut;
  if (held) parts.push(`${held} paused`);
  const stopped = n('stopped') + n('interrupted') - cut;
  if (stopped) parts.push(`${stopped} stopped`);
  if (n('done')) parts.push(`${n('done')} done`);
  const top = [...hs].sort((a, b) => _rankOf(a) - _rankOf(b))[0]?.status || 'done';
  return { text: parts.join(' · '), status: top };
}

function _buildBlock(key) {
  const block = el('section', 'helper-block');
  block.dataset.block = key;
  const head = el('button', 'helper-block-head');
  head.type = 'button';
  head.innerHTML = '<span class="helper-card-icon" aria-hidden="true"></span><span class="helper-block-text"></span>'
    + `<span class="helper-card-chevron" aria-hidden="true">${ICONS.chevron}</span>`;
  head.addEventListener('click', () => {
    _blockOpen.set(key, block.classList.contains('folded'));
    _renderCards();
  });
  const list = el('div', 'helper-block-list');
  block.append(head, list);
  return block;
}

function _patchBlock(block, key, hs) {
  const sum = blockSummary(hs);
  const icon = block.querySelector('.helper-block-head > .helper-card-icon');
  if (icon.dataset.status !== sum.status) {
    icon.dataset.status = sum.status;
    icon.className = `helper-card-icon ${sum.status}`;
    icon.innerHTML = ICONS[sum.status] || ICONS.queued;
  }
  block.dataset.status = sum.status;
  const text = block.querySelector('.helper-block-text');
  if (text.textContent !== sum.text) text.textContent = sum.text;
  const settled = hs.every(h => !LIVE.has(h.status) && h.delivered);
  const open = _blockOpen.has(key) ? _blockOpen.get(key) : !settled;
  const folded = !open && !hs.some(_needsYou);  // what needs you is never hidden
  block.classList.toggle('folded', folded);
  const head = block.querySelector('.helper-block-head');
  head.setAttribute('aria-expanded', String(!folded));
  head.title = folded ? 'Show the helpers' : 'Fold the helpers';
  const list = block.querySelector('.helper-block-list');
  list.hidden = folded;
  const sorted = hs.map((h, i) => [h, i]).sort((a, b) => _rankOf(a[0]) - _rankOf(b[0]) || a[1] - b[1]).map(x => x[0]);
  sorted.forEach((h, i) => {
    const card = _cards.get(h.id);
    if (list.children[i] !== card) list.insertBefore(card, list.children[i] || null);
  });
}

function _renderCards() {
  const box = document.getElementById('chat-history');
  if (!box) return;
  const helpers = (_snap && _snap.session_id === _sid ? _snap.helpers : []) || [];
  const keep = new Set(helpers.map(h => h.id));
  for (const [id, node] of _cards) {
    if (!keep.has(id)) { node.remove(); _cards.delete(id); }
  }
  for (const n of [...box.querySelectorAll('.helper-card[data-helper-id]')]) {
    if (_cards.get(n.dataset.helperId) !== n) n.remove();
  }
  const groups = new Map();
  const loose = [];
  for (const h of helpers) {
    let node = _cards.get(h.id);
    if (!node) { node = _buildCard(h); _cards.set(h.id, node); }
    const anchor = _anchorFor(box, h);
    if (!anchor) { loose.push(h); continue; }
    const g = groups.get(anchor) || [];
    g.push(h);
    groups.set(anchor, g);
  }
  const at = h => Date.parse(h.created_at || '') || 0;
  let run = null;
  let last = 0;
  for (const h of [...loose].sort((a, b) => at(a) - at(b))) {
    if (!run || !at(h) || !last || at(h) - last > HELPER_GROUP_GAP_MS) {
      run = [];
      groups.set(`loose:${h.id}`, run);
    }
    run.push(h);
    last = at(h);
  }
  for (const g of groups.values()) g.sort((a, b) => helpers.indexOf(a) - helpers.indexOf(b));
  const usedBlocks = new Set();
  for (const hs of groups.values()) {
    if (hs.length >= BLOCK_MIN) {
      const key = hs[0].id;
      usedBlocks.add(key);
      let block = _blocks.get(key);
      if (!block) { block = _buildBlock(key); _blocks.set(key, block); }
      for (const h of hs) {
        const card = _cards.get(h.id);
        card.dataset.inBlock = '1';
        _patchCard(card, h);
      }
      _patchBlock(block, key, hs);
      _place(box, block, hs[0]);
    } else {
      for (const h of hs) {
        const card = _cards.get(h.id);
        if (card.dataset.inBlock) { delete card.dataset.inBlock; card.remove(); }
        _patchCard(card, h);
        _place(box, card, h);
      }
    }
  }
  for (const [key, block] of _blocks) {
    if (!usedBlocks.has(key)) { block.remove(); _blocks.delete(key); }
  }
  for (const n of [...box.querySelectorAll('.helper-block[data-block]')]) {
    if (_blocks.get(n.dataset.block) !== n) n.remove();
  }
}

// ── sub-chat view ───────────────────────────────────────────────

let _sub = null;

Storage.remove('outis-helper-subchat-variant');
let _scrim = null;

function _insetTop() {
  const hist = document.getElementById('chat-history');
  const box = document.getElementById('chat-container');
  if (!hist || !box) return 56;
  return Math.max(8, Math.round(hist.getBoundingClientRect().top - box.getBoundingClientRect().top) + 8);
}
let _subInflight = false;

function _chatTitle() {
  const t = (document.getElementById('current-meta')?.textContent || '').trim();
  return t && t !== 'Outis Chat' ? t : 'Chat';
}

/** A helper of any chat: its chat opens, then its sub-chat. */
export async function openHelper(sid, id) {
  if (sid && sid !== _currentSid()) await window.sessionModule?.selectSession?.(sid);
  await refresh();
  await openTranscript(id);
}

export async function openTranscript(id) {
  if (_sub && _sub.id !== id) closeTranscript();
  _openHelper = id;
  _armTranscriptEsc();
  await _renderTranscript(true);
  _schedule();
}

function closeTranscript() {
  const was = _openHelper;
  _openHelper = '';
  _sub?.el?.remove();
  _sub = null;
  _scrim?.remove();
  const card = was ? _cards.get(was) : null;
  if (card && document.body.contains(card)) {
    try { card.scrollIntoView({ block: 'nearest' }); } catch (_) {}
    card.querySelector('.helper-card-open')?.focus({ preventScroll: true });
  }
}

function _uniqueThinkingIds(root, prefix) {
  root.querySelectorAll('.thinking-header[data-thinking-id]').forEach((hdr, i) => {
    const old = hdr.dataset.thinkingId;
    const id = `${prefix}-${i}`;
    const content = root.querySelector(`[id="${CSS.escape(old)}"]`);
    const toggle = root.querySelector(`[id="${CSS.escape(old)}-toggle"]`);
    hdr.dataset.thinkingId = id;
    if (content) content.id = id;
    if (toggle) toggle.id = `${id}-toggle`;
  });
}

function _roleEl(text, h, at) {
  const role = el('div', 'role helper-subchat-speaker');
  const badge = el('span', 'helper-subchat-avatar');
  badge.innerHTML = ICONS.helper;
  badge.setAttribute('aria-hidden', 'true');
  role.append(badge, el('span', 'helper-subchat-speaker-name', text));
  if (at) { try { role.appendChild(chatRenderer.roleTimestamp(at)); } catch (_) {} }
  return role;
}

function _strip(text) {
  let out = String(text || '');
  try { out = chatRenderer.stripToolBlocks(out); } catch (_) { /* keep it */ }
  return out.replace(/```[\s\S]*$/, '').trim();
}

function _textNode(h, st) {
  const wrap = el('div', 'msg msg-ai helper-subchat-msg');
  if (st.report) wrap.classList.add('helper-subchat-report');
  const label = st.report === 'wrapup' ? `${helperLabel(h)} · report (asked for after it ended without one)`
    : st.report === 'steps' ? 'Outis · its steps (no report from the helper)' : helperLabel(h);
  wrap.appendChild(_roleEl(label, h, st.at));
  const body = el('div', 'body');
  body.append(el('div', 'helper-subchat-think'), el('div', 'helper-subchat-text'));
  wrap.appendChild(body);
  return wrap;
}

function _patchText(entry, h, st) {
  const el = entry.el;
  const think = String(st.thinking || '').trim();
  const text = _strip(st.text);
  el.hidden = !think && !text;
  const thinkBox = el.querySelector('.helper-subchat-think');
  if (entry.think !== think) {
    entry.think = think;
    const wasOpen = !!thinkBox.querySelector('.thinking-content.expanded');
    thinkBox.innerHTML = think ? markdownModule.processWithThinking(markdownModule.wrapReasoning(think)) : '';
    _uniqueThinkingIds(thinkBox, `helper-think-${h.id}-${st.n}`);
    if (wasOpen) {
      thinkBox.querySelectorAll('.thinking-content, .thinking-toggle').forEach(n => n.classList.add('expanded'));
    }
  }
  if (entry.text !== text) {
    entry.text = text;
    const box = el.querySelector('.helper-subchat-text');
    box.innerHTML = text ? markdownModule.processWithThinking(markdownModule.squashOutsideCode(text)) : '';
    _uniqueThinkingIds(box, `helper-text-${h.id}-${st.n}`);
  }
}

function _toolEvent(st) {
  const failed = st.state === 'failed';
  return {
    tool: st.tool || '', command: st.command || '', output: st.output || st.error || '',
    exit_code: st.state === 'running' ? null : (st.exit_code ?? (failed ? 1 : 0)),
    held: st.state === 'needs approval',
    describe: st.describe && typeof st.describe === 'object' ? st.describe : undefined,
  };
}

function _patchTool(entry, st) {
  const ev = _toolEvent(st);
  try { chatRenderer.historyToolNode(ev, entry.el); } catch (_) { entry.el.textContent = st.text || st.tool || ''; }
  entry.el.classList.toggle('running', st.state === 'running');
}

function _steerNode(st) {
  const text = String(st.text || '').replace(/^(You|Lookout|Main agent|Outis):\s*/, '');
  let node;
  try { node = chatRenderer.buildSteerBubble({ text }); } catch (_) { node = el('div', 'msg msg-user', text); }
  node.classList.add('helper-subchat-steer');
  const who = { lookout: 'Lookout', agent: 'Main agent', server: 'Outis' }[st.by];
  if (who) {
    const role = node.querySelector('.role');
    if (role && role.firstChild) role.firstChild.textContent = `${who} `;
  }
  return node;
}

function _patchSteer(entry, st) {
  const pill = entry.el.querySelector('.queued-pill');
  if (!pill) return;
  pill.textContent = st.state === 'delivered' ? 'Read at its next step' : 'Waits for its next step';
  pill.title = 'Messages reach the helper between its steps';
}

function _noteNode() { return el('div', 'helper-transcript-meta'); }

function _stepKey(st, i) { return st.n != null ? `n${st.n}` : `i${i}`; }

function _appendStepNode(sub, st, node) {
  if (st.kind === 'tool') {
    let thread = sub.flow.lastElementChild;
    if (!thread || !thread.classList.contains('agent-thread')) {
      thread = el('div', 'agent-thread');
      if (sub.flow.lastElementChild) thread.classList.add('has-top');
      sub.flow.appendChild(thread);
    }
    thread.appendChild(node);
  } else {
    const prev = sub.flow.lastElementChild;
    if (prev && prev.classList.contains('agent-thread')) prev.classList.add('has-bottom');
    sub.flow.appendChild(node);
  }
}

const NOTE_STEPS = new Set(['compacted', 'review', 'ask']);

async function _loadOlder(sub) {
  const before = sub.first;
  if (!(before > 1)) return;
  sub.more.disabled = true;
  try {
    const res = await fetch(`${API}/helpers/${encodeURIComponent(sub.id)}/steps?before=${before}`, { credentials: 'same-origin' });
    if (!res.ok) throw new Error(res.statusText);
    const got = (await res.json()).steps || [];
    sub.older = [...got, ...sub.older];
    sub.noMore = !got.length;
    const bottom = sub.log.scrollHeight - sub.log.scrollTop;
    sub.nodes.clear();
    sub.flow.replaceChildren();
    if (sub.last) _patchSteps(sub, sub.last);
    sub.log.scrollTop = sub.log.scrollHeight - bottom;
  } catch (e) { window.uiModule?.showToast?.(`Earlier steps not loaded: ${e.message}`); }
  sub.more.disabled = false;
}

function _patchSteps(sub, h) {
  const newest = h.steps || [];
  // steps that left the newest page stay shown once earlier ones were opened
  if (sub.older.length && sub.last) {
    const have = new Set(sub.older.map(s => s.n));
    const from = newest[0]?.n ?? 0;
    for (const s of sub.last.steps || []) if (s.n < from && !have.has(s.n)) sub.older.push(s);
  }
  sub.last = h;
  const inPage = new Set(newest.map(s => s.n));
  const steps = [...sub.older.filter(s => !inPage.has(s.n)), ...newest];
  sub.first = steps[0]?.n ?? 1;
  sub.more.hidden = !(sub.first > 1) || sub.noMore;
  const seen = new Set();
  steps.forEach((st, i) => {
    const key = _stepKey(st, i);
    seen.add(key);
    let entry = sub.nodes.get(key);
    const sig = JSON.stringify([st.state, st.output, st.text, st.thinking, st.report]);
    if (!entry) {
      let node;
      if (st.kind === 'tool') node = el('div', 'agent-thread-node');
      else if (st.kind === 'steer') node = _steerNode(st);
      else if (NOTE_STEPS.has(st.kind)) node = _noteNode();
      else node = _textNode(h, st);
      entry = { el: node, sig: '', kind: st.kind };
      sub.nodes.set(key, entry);
      _appendStepNode(sub, st, node);
    }
    if (entry.sig === sig) return;
    entry.sig = sig;
    if (st.kind === 'tool') _patchTool(entry, st);
    else if (st.kind === 'steer') _patchSteer(entry, st);
    else if (NOTE_STEPS.has(st.kind)) entry.el.textContent = st.text || '';
    else _patchText(entry, h, st);
  });
  for (const [key, entry] of sub.nodes) {
    if (seen.has(key)) continue;
    const thread = entry.el.parentElement;
    entry.el.remove();
    if (thread && thread.classList.contains('agent-thread') && !thread.children.length) thread.remove();
    sub.nodes.delete(key);
  }
  // One speaker line per message run (tool rows don't break it).
  let prevMsg = null;
  for (const n of sub.flow.children) {
    if (n.classList.contains('agent-thread')) continue;
    const mine = n.classList.contains('helper-subchat-msg') && !n.hidden;
    if (n.classList.contains('helper-subchat-msg')) {
      n.classList.toggle('helper-subchat-cont', mine && !!prevMsg && !n.classList.contains('helper-subchat-report'));
    }
    if (mine) prevMsg = n;
    else if (!n.hidden) prevMsg = null;
  }
  let empty = sub.flow.querySelector(':scope > .helper-subchat-empty');
  if (!steps.length) {
    if (!empty) { empty = el('div', 'helper-subchat-empty'); sub.flow.appendChild(empty); }
    empty.textContent = h.status === 'queued' ? 'Waits for a model slot; it starts by itself.'
      : LIVE.has(h.status) ? 'Starting…' : 'No steps.';
  } else empty?.remove();
}

function _patchEnd(sub, h) {
  const sig = JSON.stringify([h.status, h.approval?.approval_id || '', (h.result || '').length, h.error]);
  if (sub.endSig === sig) return;
  sub.endSig = sig;
  sub.end.replaceChildren();
  if (h.status === 'waiting' && h.approval) sub.end.appendChild(_approvalBox(h));
  if (!LIVE.has(h.status) && (h.result || h.error)) {
    const res = el('details', 'helper-transcript-result');
    res.appendChild(el('summary', '', h.status === 'done' ? 'What the main agent got' : `What the main agent got (${h.status})`));
    res.appendChild(el('pre', 'helper-transcript-result-text', h.result || h.error));
    sub.end.appendChild(res);
  }
}

function _patchHead(sub, h) {
  const el = sub.el;
  const who = helperLabel(h);
  el.className = `helper-subchat ${h.status}`;
  el.dataset.status = h.status;
  el.setAttribute('aria-label', `Helper: ${who}`);
  const name = el.querySelector('.helper-subchat-name');
  if (name.textContent !== who) name.textContent = who;
  name.title = `${who} · helper #${h.number}`;
  const crumb = el.querySelector('.helper-transcript-back .helper-subchat-chat');
  const chat = _chatTitle();
  if (crumb.textContent !== chat) crumb.textContent = chat;
  const icon = el.querySelector('.helper-subchat-icon');
  if (icon.dataset.status !== h.status) {
    icon.dataset.status = h.status;
    icon.className = `helper-subchat-icon helper-card-icon ${h.status}`;
    icon.innerHTML = ICONS[h.status] || ICONS.queued;
  }
  const state = el.querySelector('.helper-transcript-status');
  const line = helperLine(h);
  if (state.textContent !== line) state.textContent = line;
  const stop = el.querySelector('.helper-transcript-stop');
  stop.hidden = !LIVE.has(h.status);
  const again = el.querySelector('.helper-subchat-again');
  again.hidden = !RETRYABLE.has(h.status);
  if (again.hidden) again.disabled = false;
  const goes = _canContinue(h);
  el.querySelector('.helper-subchat-continue').hidden = !goes;
  sub.form.hidden = !LIVE.has(h.status) && !goes;
  sub.form.dataset.continues = goes ? '1' : '';
  const input = sub.form.querySelector('textarea');
  const hint = goes ? `Message ${who}; it then goes on` : `Message ${who}`;
  if (input.placeholder !== hint) input.placeholder = hint;
}

function _buildSub(h) {
  const root = el('section', 'helper-subchat');
  root.id = 'helper-transcript';
  const head = el('header', 'helper-subchat-head');
  const crumb = el('nav', 'helper-subchat-crumb');
  crumb.setAttribute('aria-label', 'Breadcrumb');
  const back = el('button', 'helper-transcript-back');
  back.type = 'button';
  back.title = 'Back to the chat (Esc)';
  back.innerHTML = ICONS.back;
  back.appendChild(el('span', 'helper-subchat-chat', _chatTitle()));
  back.addEventListener('click', closeTranscript);
  const sep = el('span', 'helper-subchat-sep', '›');
  sep.setAttribute('aria-hidden', 'true');
  const glyph = el('span', 'helper-subchat-glyph');
  glyph.innerHTML = ICONS.helper;
  glyph.setAttribute('aria-hidden', 'true');
  crumb.append(back, sep, glyph, el('span', 'helper-subchat-name'));
  const state = el('div', 'helper-subchat-state');
  const icon = el('span', 'helper-subchat-icon');
  icon.setAttribute('aria-hidden', 'true');
  const status = el('span', 'helper-transcript-status');
  status.setAttribute('role', 'status');
  state.append(icon, status);
  const go = btn('Continue', 'helper-subchat-retry helper-subchat-continue', async () => { go.disabled = true; await continueHelper(h.id); go.disabled = false; _renderTranscript(); }, { title: 'It goes on where it was' });
  const retry = btn('Start again', 'helper-card-retry helper-subchat-retry helper-subchat-again', () => { retry.disabled = true; retryHelper(h.id); }, { title: 'A new helper with the same task' });
  const stop = btn('Stop', 'helper-transcript-stop', () => { stop.disabled = true; stopHelper(h.id); }, { title: 'Stop this helper (it keeps what it did)' });
  head.append(crumb, state, go, retry, stop);
  root.appendChild(head);

  // no-animate: patched steps never re-fade
  const log = el('div', 'chat-history helper-subchat-log no-animate');
  log.setAttribute('role', 'log');
  const brief = el('div', 'msg msg-user helper-subchat-brief');
  brief.appendChild(el('div', 'role', 'From the main agent'));
  const body = el('div', 'body');
  body.innerHTML = markdownModule.processWithThinking(markdownModule.squashOutsideCode(String(h.task || '')));
  brief.appendChild(body);
  const meta = [`${h.model || 'the chat’s model'}${h.model_choice === 'fast' ? ' (fast)' : ''}`,
    `tools: ${(h.tool_titles || h.tools || []).join(', ') || 'none'}`];
  if (h.max_rounds) meta.push(`up to ${h.max_rounds} steps`);
  if (_planSteps(h)) meta.unshift(_planSteps(h));
  if (h.persona) meta.unshift(`persona: ${h.persona}`);
  if (h.check) meta.unshift(`done when: ${h.check}`);
  brief.appendChild(el('div', 'helper-transcript-meta', meta.join(' · ')));
  log.appendChild(brief);
  const flow = el('div', 'helper-subchat-flow');
  const end = el('div', 'helper-subchat-end');
  const more = btn('Show earlier steps', 'helper-subchat-retry', () => _loadOlder(sub), { title: 'Load the steps before these' });
  more.hidden = true;
  log.append(more, flow, end);
  root.appendChild(log);

  const form = el('form', 'helper-steer');
  const input = el('textarea', 'helper-steer-input');
  input.rows = 1;
  input.placeholder = `Message ${helperLabel(h)}`;
  input.title = 'It reads your message at its next step';
  input.setAttribute('aria-label', `Message ${helperLabel(h)}`);
  const send = el('button', 'helper-steer-send', 'Send');
  send.type = 'submit';
  form.append(input, send);
  const sid = _sid;
  const forget = keepField(input, () => (window.sessionModule?.isPrivateSession?.(sid) ? '' : helperKey(sid, h.id)));
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    send.disabled = true;
    if (form.dataset.continues) {
      if (await continueHelper(h.id, text)) { input.value = ''; input.style.height = ''; forget(); }
      send.disabled = false;
      _renderTranscript();
      return;
    }
    try {
      await apiJson(`${API}/helpers/${encodeURIComponent(h.id)}/steer`, { body: { text } });
      input.value = '';
      input.style.height = '';
      forget();
    } catch (err) { window.uiModule?.showToast?.(`Not sent: ${err.message}`); }
    send.disabled = false;
    _renderTranscript();
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); }
  });
  input.addEventListener('input', () => {
    input.style.height = 'auto';
    input.style.height = `${Math.min(input.scrollHeight, 160)}px`;
  });
  root.appendChild(form);
  const sub = { id: h.id, el: root, log, flow, end, form, more, nodes: new Map(), endSig: '',
    older: [], first: 1, last: null, noMore: false };
  return sub;
}

async function _renderTranscript(first = false) {
  if (!_openHelper || _subInflight) return;
  const id = _openHelper;
  _subInflight = true;
  let h;
  try {
    const res = await fetch(`${API}/helpers/${encodeURIComponent(id)}`, { credentials: 'same-origin' });
    if (!res.ok) { if (_openHelper === id) closeTranscript(); return; }
    h = await res.json();
  } catch (_) { return; } finally { _subInflight = false; }
  if (_openHelper !== id) return;
  const hist = document.getElementById('chat-history');
  if (!hist) return;
  if (!_sub || _sub.id !== h.id || !document.body.contains(_sub.el)) {
    _sub?.el?.remove();
    _sub = _buildSub(h);
    if (!_scrim) {
      _scrim = el('div', 'helper-subchat-scrim');
      _scrim.setAttribute('aria-hidden', 'true');
      _scrim.addEventListener('click', closeTranscript);
    }
    hist.insertAdjacentElement('afterend', _scrim);
    _scrim.insertAdjacentElement('afterend', _sub.el);
    first = true;
  }
  _sub.el.style.setProperty('--subchat-top', `${_insetTop()}px`);
  const log = _sub.log;
  const follow = first || (log.scrollHeight - log.scrollTop - log.clientHeight < 48);
  _patchHead(_sub, h);
  _patchSteps(_sub, h);
  _patchEnd(_sub, h);
  if (follow) log.scrollTop = log.scrollHeight;
  if (first) {
    const input = _sub.form.hidden ? null : _sub.form.querySelector('textarea');
    (input || _sub.el.querySelector('.helper-transcript-back'))?.focus({ preventScroll: true });
  }
}

// Escape closes transcript only with focus in it, on body, or in the empty composer under the scrim.
const _armTranscriptEsc = toggledEscapeLayer(() => closeTranscript(), () => !!_openHelper, () => {
  const view = document.getElementById('helper-transcript');
  const a = document.activeElement;
  const idleComposer = a?.id === 'message' && !a.value;
  return !!view && (view.contains(a) || a === document.body || idleComposer);
});

// ── composer dock: Background and Continues tabs ────────────────

let _tab = null;
let _wake = null;
let _goalTab = null;
let _research = [];

/** Shell / research job is still running (pure). */
function _jobLive(j) { return j.kind === 'research' ? researchCardState(j).tone === 'running' : j.status === 'running'; }

const QUEUE_KIND = { new: 'New chat', followup: 'Follow-up' };

/** Queue row meta (pure; tests): kind · running / queued · start / paused. */
export function queueLine(item, q = {}) {
  const kind = QUEUE_KIND[item?.kind] || item?.kind || '';
  let state;
  if (item?.status === 'running') state = 'running';
  else if (q.paused) state = 'paused';
  else if (q.hold_clock) state = `queued · queue starts at ${q.hold_clock}`;
  else state = `queued · ${item?.start_text || 'when free'}`;
  return [kind, state].filter(Boolean).join(' · ');
}

/** Background tab content (pure; tests): null = no tab. `research` = research chat jobs. `queue` = owner's
 * running + waiting queued chats (snapshot `queue`). */
const _waits = (s) => [...(s?.wakeups || []), ...(s?.paused_wakeups || [])].filter(w => w.origin !== 'goal');

export function tabState(s, research = []) {
  const helpers = (s?.helpers || []).filter(h => LIVE.has(h.status) || !h.delivered)
    .map((h, i) => [_rankOf(h), i, h]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(x => x[2]);
  const jobs = [
    ...(s?.bg_jobs || []).map(j => ({ ...j, kind: 'shell' })),
    ...(research || []).filter(j => j && j.tool === 'research' && !['discarded', 'delivered'].includes(j.status))
      .map(j => ({ ...j, kind: 'research' })),
  ];
  const queue = (s?.queue?.items || []).filter(i => i && (i.status === 'running' || i.status === 'queued'));
  const qRun = queue.filter(i => i.status === 'running').length;
  const qWait = queue.length - qRun;
  // the user's own pause shows on the Goal tab
  const pause = s?.pause && s.pause.kind !== 'goal' ? s.pause : null;
  const paused = !!pause;
  if (!helpers.length && !jobs.length && !queue.length && !paused) return null;
  const live = helpers.filter(h => LIVE.has(h.status));
  const liveJobs = jobs.filter(_jobLive);
  const needs = live.some(_needsYou);
  const held = live.filter(h => h.status === 'paused').length;
  const waiting = live.filter(h => h.status === 'queued').length;
  const running = live.filter(h => h.status === 'running').length + liveJobs.length + qRun;
  const results = helpers.length + jobs.length;
  let label;
  if (paused) label = 'Paused';
  else if (needs) label = 'Waiting for you';
  else if (running === 1) label = liveJobs.length ? '1 job' : qRun ? '1 running' : '1 helper';
  else if (running) label = `${running} running`;
  else if (waiting) label = `${waiting} queued`;
  else if (held) label = `${held} paused`;
  else if (results) label = results === 1 ? '1 result' : `${results} results`;
  else label = `${qWait} queued`;
  let head = 'Background';
  let detail;
  if (paused) {
    head = pause.head;
    const w = _waits(s).length;
    detail = [pause.count ? `${pause.count} runs without you` : '', pause.detail, w ? `${w} continuation${w === 1 ? '' : 's'} on hold` : ''].filter(Boolean).join(' · ');
  } else {
    const parts = [];
    if (live.length) parts.push(`${live.length} helper${live.length === 1 ? '' : 's'}`);
    if (needs) parts.push('one waits for you');
    else if (held) parts.push(`${held} paused`);
    if (liveJobs.length) parts.push(`${liveJobs.length} job${liveJobs.length === 1 ? '' : 's'} running`);
    if (qRun) parts.push('a queued chat running');
    if (qWait) parts.push(`${qWait} queued`);
    detail = parts.join(' · ');
  }
  return {
    label, count: paused || (held && !running && !needs) ? label : results + queue.length,
    busy: live.some(h => h.status === 'running' || h.status === 'queued') || liveJobs.length > 0 || qRun > 0 || !!s?.run_active,
    needs, warning: s?.warning || '', paused, asksYou: !!pause?.ask_user || pause?.kind === 'review', head, detail, helpers, jobs,
    queue, queuePaused: !!s?.queue?.paused, queueHold: s?.queue?.hold_clock || '',
  };
}

/** Continues tab content (pure; tests): null = no tab. */
export function wakeState(s) {
  const waits = _waits(s);
  if (!waits.length || (s?.pause && s.pause.kind !== 'goal')) return null;  // a paused chat's tab counts them
  const first = waits.find(w => w.loop_n) || waits[0];
  const short = first.origin === 'verify' ? 'plan check'
    : (first.loop_n ? (first.loop_text || `${first.loop_left || 0} of ${first.loop_n} left`) : (first.when_text || 'later'));
  const more = waits.length > 1 ? ` +${waits.length - 1}` : '';
  const paused = !!s?.paused || waits.some(w => w.status === 'paused');
  return {
    label: paused ? `${waits.length} on hold` : `${short}${more}`, count: waits.length, paused, waits,
    title: waits.map(w => `${wakeupLabel(w)}: “${w.note}”`).join('\n'),
  };
}

/** Goal tab content (pure; tests): null = no active goal. */
export function goalState(s) {
  const g = s?.goal;
  if (!g || g.status !== 'active') return null;
  const p = g.progress || {};
  const wait = g.wait && !s.run_active ? g.wait : null;
  const rec = recordFor(s, 'goal', g.id);
  const asks = !!wait || (!s.paused && rec?.reason === 'you');
  const paused = !!s.paused || !!wait;
  const lines = [];
  if (g.progress_text) lines.push(`Progress ${g.progress_text}`);
  lines.push([g.turns ? `${g.turns} turn${g.turns === 1 ? '' : 's'}` : '', g.elapsed].filter(Boolean).join(' · '));
  return {
    label: asks ? 'Goal · waiting for you' : s.paused ? 'Goal · paused' : g.label || 'Goal', text: g.shown || g.text || '', paused, waiting: !!wait, checking: !!g.checking,
    detail: wait ? `Waiting for you: ${wait.note || 'your message'}` : paused ? [s.pause?.head || 'Paused', s.pause?.detail].filter(Boolean).join(' · ') : g.checking ? 'Checking the claim' : (s.run_active ? 'Working' : 'Continues by itself'),
    lines, remaining: p.remaining || '', next: p.next || '',
    checker: g.checked && g.checked.verdict === 'not_met' && !g.checking ? g.checked.reason || '' : '',
    title: `Goal: ${g.shown || g.text || ''}`, review: s.last_review || null,
  };
}

/** Left dock row on the composer top edge (shared with plans/rail.js). */
function _dockSlot() {
  const overlay = document.getElementById('composer-overlay');
  if (!overlay) return null;
  let slot = overlay.querySelector(':scope > .composer-slot-left');
  if (!slot) {
    slot = el('div', 'composer-slot composer-slot-left');
    overlay.appendChild(slot);
  }
  return slot;
}

function _dockItem(cls, id, icon, label) {
  const slot = _dockSlot();
  if (!slot) return null;
  const item = el('div', `composer-dock-item ${cls}-dock`);
  const btn = el('button', `plan-tab ${cls}-tab`);
  btn.id = `${id}-tab`;
  btn.type = 'button';
  btn.hidden = true;
  btn.setAttribute('aria-haspopup', 'true');
  btn.setAttribute('aria-expanded', 'false');
  btn.setAttribute('aria-controls', `${id}-panel`);
  btn.innerHTML = `<span class="${cls}-tab-icon" aria-hidden="true">${icon}</span>`
    + `<span class="${cls}-tab-spin" aria-hidden="true"></span><span class="${cls}-tab-label"></span>`
    + `<span class="${cls}-tab-count" aria-hidden="true"></span>`;
  const panel = el('div', 'autonomy-panel');
  panel.id = `${id}-panel`;
  panel.setAttribute('role', 'region');
  panel.setAttribute('aria-label', label);
  panel.hidden = true;
  item.append(panel, btn);
  slot.appendChild(item);
  _watchDock(slot);
  return { item, btn, panel, nodes: new Map() };
}

function _ensureTab() {
  if (_tab && document.body.contains(_tab.item)) return _tab;
  _tab = _dockItem('autonomy', 'autonomy', ICONS.helper, 'Background work of this chat');
  if (_tab) _tab.btn.addEventListener('click', () => _setOpen(_tab, _tab.panel.hidden));
  return _tab;
}

function _ensureGoal() {
  if (_goalTab && document.body.contains(_goalTab.item)) return _goalTab;
  _goalTab = _dockItem('goal', 'goal', ICONS.goal, 'Goal of this chat');
  if (_goalTab) _goalTab.btn.addEventListener('click', () => _setOpen(_goalTab, _goalTab.panel.hidden));
  return _goalTab;
}

function _ensureWake() {
  if (_wake && document.body.contains(_wake.item)) return _wake;
  _wake = _dockItem('wakeup', 'wakeup', ICONS.queued, 'Continuations of this chat');
  if (_wake) _wake.btn.addEventListener('click', () => _setOpen(_wake, _wake.panel.hidden));
  return _wake;
}

let _dockQueued = false;
function _measureDock() {
  _dockQueued = false;
  const slot = document.querySelector('#composer-overlay > .composer-slot-left');
  let right = 0;
  if (slot) {
    const left = slot.getBoundingClientRect().left;
    for (const c of slot.children) {
      if (!c.getClientRects().length) continue;
      const r = c.getBoundingClientRect();
      if (r.width) right = Math.max(right, Math.ceil(r.right - left));
      if (c.classList.contains('composer-dock-item')) c.style.setProperty('--dock-x', `${c.offsetLeft}px`);
    }
  }
  const bar = document.querySelector('.chat-input-bar');
  const cow = document.querySelector('#lookout-host:not([hidden]) .lookout-avatar');
  const rw = cow && bar && cow.getClientRects().length
    ? Math.max(0, Math.ceil(bar.getBoundingClientRect().right - cow.getBoundingClientRect().left)) : 0;
  const st = document.body.style;
  if (st.getPropertyValue('--dock-left-w') !== `${right}px`) st.setProperty('--dock-left-w', `${right}px`);
  if (st.getPropertyValue('--dock-right-w') !== `${rw}px`) st.setProperty('--dock-right-w', `${rw}px`);
  document.body.classList.toggle('composer-dock-on', right > 0);
}
export function measureDock() {
  if (_dockQueued) return;
  _dockQueued = true;
  requestAnimationFrame(_measureDock);
}

let _dockWatched = null;
function _watchDock(slot) {
  if (_dockWatched === slot || typeof MutationObserver === 'undefined') return;
  _dockWatched = slot;
  const ro = window.ResizeObserver ? new ResizeObserver(measureDock) : null;
  const observeKids = () => { if (ro) for (const c of slot.children) ro.observe(c); };
  new MutationObserver(() => { observeKids(); measureDock(); })
    .observe(slot, { childList: true, subtree: true, attributes: true, attributeFilter: ['hidden', 'class'] });
  const right = document.getElementById('composer-slot-right');
  if (right) new MutationObserver(measureDock).observe(right, { childList: true, subtree: true, attributes: true, attributeFilter: ['hidden', 'class'] });
  observeKids();
  window.addEventListener('resize', measureDock);
  measureDock();
}

function _setOpen(tab, open) {
  if (!tab) return;
  tab.panel.hidden = !open;
  tab.btn.setAttribute('aria-expanded', String(open));
  tab.item.classList.toggle('autonomy-tab-open', open);
  if (!open) return;
  if (!tab.armEsc) tab.armEsc = toggledEscapeLayer(() => { _setOpen(tab, false); tab.btn.focus(); }, () => !tab.panel.hidden);
  tab.armEsc();
  for (const other of [_tab, _wake, _goalTab]) if (other && other !== tab) _setOpen(other, false);
  try { if (window.planRail?.isOpen?.()) window.planRail.close(); } catch (_) { /* no plan */ }
  measureDock();
  if (tab === _tab) _renderTabPanel(); else if (tab === _goalTab) _renderGoalPanel(); else _renderWakePanel();
}
function _setTabOpen(open) { _setOpen(_tab, open); }
window.addEventListener('outis:plan-rail-toggle', (e) => { if (e?.detail?.open) { _setOpen(_tab, false); _setOpen(_wake, false); _setOpen(_goalTab, false); } });

document.addEventListener('click', (e) => {
  for (const t of [_tab, _wake, _goalTab]) if (t && !t.panel.hidden && !t.item.contains(e.target)) _setOpen(t, false);
});

window.addEventListener('outis:bg-tool-jobs', (e) => {
  const d = e?.detail || {};
  if (d.sid !== _sid) return;
  const next = Array.isArray(d.jobs) ? d.jobs : [];
  const sig = (js) => JSON.stringify(js.map(j => [j.id, j.status, j.outcome, j.progress?.phase, j.progress?.round]));
  if (sig(next) === sig(_research)) return;
  _research = next;
  _renderBanner();
});

function _row(cls, parts, buttons) {
  const row = el('div', `autonomy-row ${cls}`);
  const main = el('div', 'autonomy-row-main');
  for (const [c, t] of parts) if (t) main.appendChild(el('span', c, t));
  row.appendChild(main);
  const acts = el('div', 'autonomy-row-actions');
  for (const b of buttons) acts.appendChild(b);
  row.appendChild(acts);
  return row;
}

function _tabNode(tab, key, build) {
  let node = tab.nodes.get(key);
  if (!node) { node = build(); node.dataset.key = key; tab.nodes.set(key, node); }
  return node;
}

function _setText(node, text) { if (node.textContent !== text) node.textContent = text; }

function _helperRow(h) {
  const row = _tabNode(_tab, `helper:${h.id}`, () => {
    const open = btn('', 'autonomy-panel-icon helper-icon-btn helper-row-open', () => { _setTabOpen(false); openTranscript(h.id); });
    open.innerHTML = ICONS.open;
    const x = btn('', 'autonomy-panel-icon helper-icon-btn helper-row-stop', () => { x.disabled = true; stopHelper(h.id); });
    x.innerHTML = ICONS.x;
    const r = _row('helper', [['autonomy-row-name', ' '], ['autonomy-row-meta', ' ']], [open, x]);
    r.dataset.helperId = h.id;
    r.firstChild.prepend(el('span', 'autonomy-row-icon helper-card-icon'));
    return r;
  });
  const label = helperLabel(h);
  const cls = `autonomy-row helper ${h.status}`;
  if (row.className !== cls) row.className = cls;
  _setIcon(row, h.status);
  _setText(row.querySelector('.autonomy-row-name'), label);
  _setMeta(row, recordFor(_snap, 'helper', h.id),
    h.status === 'running' ? _stepText(h) : cardProgress(h));
  const open = row.querySelector('.helper-row-open');
  if (open.title !== `Open ${label}`) { open.title = `Open ${label}`; open.setAttribute('aria-label', `Open ${label}`); }
  const x = row.querySelector('.helper-row-stop');
  x.hidden = !LIVE.has(h.status);
  if (x.dataset.label !== label) {
    x.dataset.label = label;
    x.title = `Stop ${label} (it keeps what it did)`;
    x.setAttribute('aria-label', `Stop ${label}`);
  }
  return row;
}

function _setIcon(row, status) {
  const icon = row.querySelector('.autonomy-row-icon');
  if (icon.dataset.status === status) return;
  icon.dataset.status = status;
  icon.className = `autonomy-row-icon helper-card-icon ${status}`;
  icon.innerHTML = ICONS[status] || ICONS.queued;
}

const JOB_STATUS = { running: 'running', done: 'done', failed: 'failed' };

/** Shell / research job row . */
function _jobRow(j) {
  const row = _tabNode(_tab, `job:${j.kind}:${j.id}`, () => {
    const buttons = [];
    if (j.kind === 'research') {
      const open = btn('', 'autonomy-panel-icon helper-icon-btn job-row-open', () => {
        _setTabOpen(false);
        location.hash = `#research-${j.id}`;
      }, { title: 'Open the research' });
      open.innerHTML = ICONS.open;
      open.setAttribute('aria-label', 'Open the research');
      buttons.push(open);
    } else {
      const x = btn('', 'autonomy-panel-icon helper-icon-btn job-row-stop', () => {
        x.disabled = true;
        stopJob(_sid, j.id).then(ok => { if (!ok) x.disabled = false; });
      });
      x.innerHTML = ICONS.x;
      buttons.push(x);
    }
    const r = _row(`job ${j.kind}`, [['autonomy-row-name', ' '], ['autonomy-row-meta', ' ']], buttons);
    r.firstChild.prepend(el('span', 'autonomy-row-icon helper-card-icon'));
    return r;
  });
  let status, name, meta;
  if (j.kind === 'research') {
    const st = researchCardState(j);
    status = st.tone === 'running' ? 'running' : (st.tone === 'error' ? 'failed' : 'done');
    name = `Research: ${j.query || 'research'}`;
    meta = st.label;
  } else {
    status = JOB_STATUS[j.status] || 'running';
    name = j.command || 'shell job';
    meta = status === 'running' ? `shell job · ${formatAge(j.elapsed_s)}`
      : `shell job ${status === 'done' ? 'done' : `failed (exit ${j.exit_code ?? '?'})`} · ${formatAge(j.elapsed_s)}`;
  }
  const cls = `autonomy-row job ${j.kind} ${status}`;
  if (row.className !== cls) row.className = cls;
  _setIcon(row, status);
  _setText(row.querySelector('.autonomy-row-name'), name);
  row.querySelector('.autonomy-row-name').title = name;
  _setMeta(row, j.kind === 'shell' ? recordFor(_snap, 'bg_job', j.id) : null, meta, { detail: true });
  const x = row.querySelector('.job-row-stop');
  if (x) {
    x.hidden = status !== 'running';
    if (x.hidden) x.disabled = false;
    if (x.dataset.label !== name) {
      x.dataset.label = name;
      x.title = `Stop ${name}`;
      x.setAttribute('aria-label', `Stop shell job ${name}`);
    }
  }
  return row;
}

/** Waiting: remove; running: stop (queue routes). */
async function cancelQueued(item) {
  const id = encodeURIComponent(item.id);
  try {
    if (item.status === 'running') await apiJson(`/api/queue/${id}/stop`, { body: {} });
    else await apiJson(`/api/queue/${id}`, { method: 'DELETE' });
    window.uiModule?.showToast?.(item.status === 'running' ? 'Queued run stopped' : 'Removed from the queue');
  } catch (e) { window.uiModule?.showToast?.(`Not cancelled: ${e.message}`); }
  refresh();
}

async function _openQueue() {
  try {
    const m = await import('../automations/index.js?v=20261027b9');
    await m.openAutomations(null, { tab: 'queue' });
  } catch (_) { location.hash = '#open=automations&tab=queue'; }
}

/** Queued chat row . */
function _queueRow(item, st) {
  const row = _tabNode(_tab, `queue:${item.id}`, () => {
    const open = btn('', 'autonomy-panel-icon helper-icon-btn queue-row-open', () => {
      _setTabOpen(false);
      window.sessionModule?.selectSession?.(row.dataset.sid);
    });
    open.innerHTML = ICONS.open;
    const x = btn('', 'autonomy-panel-icon helper-icon-btn queue-row-cancel', () => {
      x.disabled = true;
      cancelQueued(row._item).finally(() => { x.disabled = false; });
    });
    x.innerHTML = ICONS.x;
    const r = _row('queue', [['autonomy-row-name', ' '], ['autonomy-row-meta', ' ']], [open, x]);
    r.firstChild.prepend(el('span', 'autonomy-row-icon helper-card-icon'));
    return r;
  });
  row._item = item;
  row.dataset.sid = item.session_id;
  const status = item.status === 'running' ? 'running' : (st.queuePaused ? 'stopped' : 'queued');
  const cls = `autonomy-row queue ${status}`;
  if (row.className !== cls) row.className = cls;
  _setIcon(row, status);
  const name = item.chat || 'a chat';
  _setText(row.querySelector('.autonomy-row-name'), name);
  row.querySelector('.autonomy-row-name').title = name;
  const rec = recordFor(_snap, 'queue_item', item.id) || recordFor({ statuses: _snap?.queue?.records }, 'queue_item', item.id);
  _setMeta(row, rec, queueLine(item, { paused: st.queuePaused, hold_clock: st.queueHold }), { detail: true });
  const open = row.querySelector('.queue-row-open');
  if (open.dataset.label !== name) {
    open.dataset.label = name;
    open.title = `Open chat ${name}`;
    open.setAttribute('aria-label', `Open chat ${name}`);
  }
  const x = row.querySelector('.queue-row-cancel');
  const xTitle = item.status === 'running' ? `Cancel: stop the queued run in ${name}` : `Cancel: remove from the queue (${name})`;
  if (x.title !== xTitle) { x.title = xTitle; x.setAttribute('aria-label', `Cancel queued ${name}`); }
  return row;
}

function _placeRows(tab, want) {
  const keep = new Set(want);
  for (const [key, node] of tab.nodes) {
    if (!keep.has(node)) { node.remove(); tab.nodes.delete(key); }
  }
  const p = tab.panel;
  for (const n of [...p.children]) if (!keep.has(n)) n.remove();
  want.forEach((node, i) => { if (p.children[i] !== node) p.insertBefore(node, p.children[i] || null); });
}

function _renderTabPanel() {
  if (!_tab || _tab.panel.hidden) return;
  const st = _snap && _snap.session_id === _sid ? tabState(_snap, _research) : null;
  if (!st) { _setTabOpen(false); return; }
  const want = [];
  const head = _tabNode(_tab, 'head', () => {
    const n = el('div', 'autonomy-panel-head');
    n.append(el('span', 'autonomy-panel-title'), el('span', 'autonomy-panel-detail'));
    return n;
  });
  _setText(head.firstChild, st.head);
  _setText(head.lastChild, st.detail);
  head.lastChild.hidden = !st.detail;
  want.push(head);
  if (st.warning) {
    const warn = _tabNode(_tab, 'warning', () => {
      const n = el('div', 'autonomy-panel-warning');
      n.title = 'A guess by the server: the agent got this note; Lookout looks too. Nothing was stopped.';
      return n;
    });
    _setText(warn, st.warning);
    want.push(warn);
  }
  if (st.paused) {
    want.push(_tabNode(_tab, 'paused', () => {
      const resume = btn('Continue', 'autonomy-panel-btn autonomy-panel-resume', () => { resume.disabled = true; resumeChat(_sid); });
      return _row('paused', [['autonomy-row-name', ' ']], [resume]);
    }));
    const row = want[want.length - 1];
    _setText(row.querySelector('.autonomy-row-name'), st.asksYou ? 'Waiting for you' : 'Paused');
    row.querySelector('.autonomy-panel-resume').title = 'Go on where it was; or write what to do instead';
  }
  for (const h of st.helpers) want.push(_helperRow(h));
  for (const j of st.jobs) want.push(_jobRow(j));
  if (st.queue.length) {
    const qh = _tabNode(_tab, 'queue-head', () => {
      const n = el('div', 'autonomy-panel-head autonomy-queue-head');
      const link = el('a', 'autonomy-queue-link', 'Queue');
      link.href = '#open=automations&tab=queue';
      link.title = 'Open Automations > Queue';
      link.addEventListener('click', (e) => { e.preventDefault(); _setTabOpen(false); _openQueue(); });
      n.append(el('span', 'autonomy-panel-title', 'Queued chats'), el('span', 'autonomy-panel-detail'), link);
      return n;
    });
    const qd = st.queuePaused ? 'queue paused' : st.queueHold ? `starts at ${st.queueHold}` : 'one runs at a time';
    _setText(qh.children[1], qd);
    want.push(qh);
    for (const item of st.queue) want.push(_queueRow(item, st));
  }
  want.push(_tabNode(_tab, 'foot', () => {
    const foot = el('div', 'autonomy-panel-foot');
    const stop = btn('Stop this chat', 'autonomy-panel-btn autonomy-panel-stop', () => { _setTabOpen(false); stopChat(_sid); }, { title: 'Stop everything this chat runs in the background (helpers, wakeups and loops, the running turn)' });
    const all = btn('Stop all chats', 'autonomy-panel-btn autonomy-panel-all', () => { _setTabOpen(false); stopAll(); }, { title: 'Stop background work in every chat' });
    foot.append(stop, all);
    return foot;
  }));
  _placeRows(_tab, want);
}

/** What the chat-type box shows of the running goal. */
function goalBox() {
  const st = _snap && _snap.session_id === _sid ? goalState(_snap) : null;
  return st && { text: st.text, paused: st.paused, turn: _snap.goal.turns || 0,
    helpers: (_snap.helpers || []).filter(h => LIVE.has(h.status)).length };
}

/** The last progress review that let the chat go on. */
function _reviewNode(tab, review) {
  const n = _tabNode(tab, 'review', () => el('div', 'autonomy-row-meta goal-panel-line'));
  _setText(n, `Last progress review: ${review.text}`);
  return n;
}

function _renderWakePanel() {
  if (!_wake || _wake.panel.hidden) return;
  const st = _snap && _snap.session_id === _sid ? wakeState(_snap) : null;
  if (!st) { _setOpen(_wake, false); return; }
  const want = [];
  const head = _tabNode(_wake, 'head', () => {
    const n = el('div', 'autonomy-panel-head');
    n.append(el('span', 'autonomy-panel-title', 'Continues by itself'),
      el('span', 'autonomy-panel-detail', 'Each continued turn shows in the chat as “Continued…”.'));
    return n;
  });
  want.push(head);
  for (const w of st.waits) {
    const wid = w.id;
    const row = _tabNode(_wake, `wakeup:${wid}`, () => {
      const cancel = btn('Cancel', 'autonomy-panel-btn wakeup-row-cancel', () => cancelWakeup(_sid, wid), { title: 'Cancel this continuation (a loop: all that is left of it)' });
      const r = _row('wakeup', [['autonomy-row-name', ' '], ['autonomy-row-meta', ' ']], [cancel]);
      r.firstChild.prepend(el('span', 'autonomy-row-icon helper-card-icon'));
      return r;
    });
    _setIcon(row, w.status === 'paused' ? 'stopped' : 'queued');
    const by = w.origin === 'agent' ? 'the agent' : w.origin === 'plan' ? 'the approved plan' : w.origin === 'verify' ? 'the plan check' : 'the server';
    const wrec = recordFor(_snap, 'wakeup', wid);
    _setText(row.querySelector('.autonomy-row-name'), wrec ? `“${w.note}” · asked by ${by}` : wakeupLabel(w));
    _setMeta(row, wrec, `“${w.note}” · asked by ${by}`);
    want.push(row);
  }
  if (_snap.last_review && !_snap.goal) want.push(_reviewNode(_wake, _snap.last_review));
  _placeRows(_wake, want);
}

function _renderGoalPanel() {
  if (!_goalTab || _goalTab.panel.hidden) return;
  const st = _snap && _snap.session_id === _sid ? goalState(_snap) : null;
  if (!st) { _setOpen(_goalTab, false); return; }
  const want = [];
  const head = _tabNode(_goalTab, 'head', () => {
    const n = el('div', 'autonomy-panel-head');
    n.append(el('span', 'autonomy-panel-title', 'Goal'), el('span', 'autonomy-panel-detail'));
    return n;
  });
  const grec = _snap?.goal ? recordFor(_snap, 'goal', _snap.goal.id) : null;
  _setText(head.lastChild, grec && !st.waiting && !st.paused ? '' : st.detail);
  want.push(head);
  const text = _tabNode(_goalTab, 'text', () => el('div', 'goal-panel-text'));
  _setText(text, st.text);
  want.push(text);
  if (grec) {
    const n = _tabNode(_goalTab, 'record', () => el('div', 'goal-panel-line goal-panel-status'));
    const sig = JSON.stringify(grec);
    if (n._sig !== sig) {
      n._sig = sig;
      n.querySelectorAll('.status-elapsed').forEach(x => ticker.remove(x));
      n.innerHTML = chipHtml(grec, { action: false, progress: true });
      mountChips(n);
    }
    want.push(n);
  }
  const rows = [['lines', grec ? '' : st.lines.join(' · ')], ['remaining', st.remaining && `Remaining: ${st.remaining}`],
    ['next', st.next && `Next: ${st.next}`]];
  for (const [key, val] of rows) {
    if (!val) continue;
    const n = _tabNode(_goalTab, key, () => el('div', 'autonomy-row-meta goal-panel-line'));
    _setText(n, val);
    want.push(n);
  }
  if (st.checker) {
    const warn = _tabNode(_goalTab, 'checker', () => {
      const n = el('div', 'autonomy-panel-warning');
      n.title = 'The checker read the agent\u2019s claim and found this missing; the goal continues.';
      return n;
    });
    _setText(warn, `Not met yet: ${st.checker}`);
    want.push(warn);
  }
  if (st.review) want.push(_reviewNode(_goalTab, st.review));
  const foot = _tabNode(_goalTab, 'foot', () => {
    const n = el('div', 'autonomy-panel-foot');
    const resume = btn('Continue', 'autonomy-panel-btn autonomy-panel-resume goal-panel-resume', () => { resume.disabled = true; resumeChat(_sid); }, { title: 'The goal and its helpers go on' });
    const stop = btn('Stop', 'autonomy-panel-btn goal-panel-stop', () => { _setOpen(_goalTab, false); stopGoal(_sid); }, { title: 'End the goal (the running turn stops too)' });
    const hold = btn('Pause', 'autonomy-panel-btn goal-panel-pause', () => { hold.disabled = true; pauseGoal(_sid); }, { title: 'The running turn ends, then nothing goes on until Continue; its helpers hold at their next step' });
    n.append(resume, hold, stop);
    return n;
  });
  const holdBtn = foot.querySelector('.goal-panel-pause');
  holdBtn.hidden = st.paused;
  if (st.paused) holdBtn.disabled = false;
  const resumeBtn = foot.querySelector('.goal-panel-resume');
  resumeBtn.hidden = !st.paused;
  if (!st.paused) resumeBtn.disabled = false;
  want.push(foot);
  _placeRows(_goalTab, want);
}

function _paintTab(tab, st, cls) {
  const lbl = tab.btn.querySelector(`.${cls}-tab-label`);
  if (lbl.textContent !== st.label) lbl.textContent = st.label;
  const cnt = tab.btn.querySelector(`.${cls}-tab-count`);
  const cntText = String(st.count || '');
  if (cnt.textContent !== cntText) cnt.textContent = cntText;
}

function _renderBanner() {
  document.getElementById('autonomy-banner')?.remove();
  const own = _snap && _snap.session_id === _sid && _sid;
  const st = own ? tabState(_snap, _research) : null;
  const tab = _ensureTab();
  if (tab) {
    tab.btn.hidden = !st;
    document.body.classList.toggle('autonomy-tab-on', !!st);
    if (!st) _setOpen(tab, false);
    else {
      _paintTab(tab, st, 'autonomy');
      tab.btn.setAttribute('aria-label', `Background: ${st.label}`);
      tab.btn.classList.toggle('busy', st.busy);
      tab.btn.classList.toggle('needs', st.needs || st.paused);
      tab.btn.classList.toggle('flagged', !!st.warning);
      tab.btn.title = `${st.head}${st.detail ? ` · ${st.detail}` : ''}${st.warning ? ` · ${st.warning}` : ''}`;
      _renderTabPanel();
    }
  }
  const gs = own ? goalState(_snap) : null;
  const goal = _ensureGoal();
  if (goal) {
    goal.btn.hidden = !gs;
    if (!gs) _setOpen(goal, false);
    else {
      _paintTab(goal, { label: gs.label, count: '' }, 'goal');
      goal.btn.setAttribute('aria-label', `${gs.label}. Show the goal`);
      goal.btn.classList.toggle('paused', gs.paused);
      goal.btn.classList.toggle('busy', !!_snap.run_active || gs.checking);
      goal.btn.title = gs.title;
      _renderGoalPanel();
    }
  }
  if (own && _snap?.chat_type) window.chatType?.fromSnapshot?.(_sid, _snap.chat_type, _snapTypeAt);
  const ws = own ? wakeState(_snap) : null;
  const wake = _ensureWake();
  if (wake) {
    wake.btn.hidden = !ws;
    if (!ws) _setOpen(wake, false);
    else {
      _paintTab(wake, ws, 'wakeup');
      wake.btn.setAttribute('aria-label', `Continues by itself: ${ws.label}. Show the continuations`);
      wake.btn.classList.toggle('paused', ws.paused);
      wake.btn.title = ws.title;
      _renderWakePanel();
    }
  }
  measureDock();
}

/** What still goes on under an ended turn. */
function _bgWords(live) {
  if (_snap?.pause) return _snap.pause.head;
  const held = live.filter(h => h.status === 'paused').length;
  const some = (n, word) => (n ? `${n} helper${n === 1 ? '' : 's'} ${word}` : '');
  const goal = _snap?.goal?.status === 'active' && !live.length ? recordFor(_snap, 'goal', _snap.goal.id)?.label || 'Continues by itself' : '';
  const asks = live.filter(h => h.status === 'waiting').length;
  const queued = live.filter(h => h.status === 'queued').length;
  return [some(live.length - held - asks - queued, 'running'), some(queued, 'queued'), some(asks, 'waiting for you'), some(held, 'paused'), goal ? `Goal: ${goal.charAt(0).toLowerCase()}${goal.slice(1)}` : ''].filter(Boolean).join(' · ');
}

function _render() {
  _watchHistory();
  _renderBanner();
  _renderCards();
  renderStrip();
  const live = _snap && _snap.session_id === _sid ? (_snap.helpers || []).filter(h => LIVE.has(h.status)) : [];
  try {
    window.turnStatus?.setBackground?.(_sid, _bgWords(live));
  } catch (_) { /* no status line */ }
  try { window.dispatchEvent(new CustomEvent('outis:autonomy', { detail: _snap })); } catch (_) {}
  if (_openHelper) _renderTranscript();
  // Wakeup turn started while open: stream it in. chat still loading: its own render attaches (an earlier reader's
  // nodes would be wiped) Snapshots follow `status` pings now, as fast as the chat mirror's reload of the same run
  // start (chat/mirror.js), which attaches itself: attach here only if nothing did after a grace (a reload would
  // wipe an earlier reader).
  if (_snap && _snap.run_active && _sid && _resuming !== _sid) {
    const sid = _sid;
    clearTimeout(_resumeTimer);
    _resumeTimer = setTimeout(() => {
      const cm = window.chatModule;
      if (sid !== _sid || !_snap?.run_active || _resuming === sid || window.__outisSessionRenderPendingId === sid) return;
      if (!cm || cm.hasActiveStream?.(sid)) return;
      _resuming = sid;
      Promise.resolve(cm.resumeStream?.(sid)).catch(() => {}).finally(() => { _resuming = ''; });
    }, RESUME_GRACE_MS);
  }
}

registerStripChips(null, (sid) => { refresh(sid); });

let _placing = false;
function _watchHistory() {
  const box = document.getElementById('chat-history');
  if (!box || box._autonomyObserved || typeof MutationObserver === 'undefined') return;
  box._autonomyObserved = true;
  new MutationObserver(() => {
    if (_placing) return;
    const helpers = (_snap && _snap.session_id === _sid ? _snap.helpers || [] : []);
    const missing = helpers.some(h => !_cards.get(h.id) || !box.contains(_cards.get(h.id)));
    if (missing && helpers.length) {
      _placing = true;
      try { _renderCards(); } finally { _placing = false; }
    }
  }).observe(box, { childList: true });
}
setInterval(_watchHistory, 2000);

window.addEventListener('outis:chat-switched', (e) => {
  const d = e?.detail || {};
  if (d.from !== d.to) closeTranscript();
  refresh(d.to || _currentSid());
});
window.addEventListener('outis:chat-busy-change', () => { refresh(); });
window.addEventListener('outis:agent-tool-output', (e) => {
  const d = e?.detail || {};
  if (['delegate_task', 'schedule_wakeup', 'update_steps', 'report_plan_check', 'manage_bg_jobs'].includes(d.tool)) refresh();
});
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
setTimeout(() => { refresh(); _schedule(); }, 500);

const chatAutonomy = { refresh, recordFor, stopChat, stopGoal, pauseGoal, goalBox, goalState, setPlanAuto, openTranscript, helperLine, formatAge, wakeupLabel,
  resumeChat, continuePlan, helperLabel, cardProgress, tabState, queueLine, wakeState, blockSummary, measureDock };
try { window.chatAutonomy = chatAutonomy; } catch (_) {}
export default chatAutonomy;
