/** "What should this chat do?": the chat's type (Auto, Ask, Plan, Goal, Research), its button and its box.
 * The server keeps it per chat; a new chat's choice waits here until the chat exists. */
import { apiJson } from '../ui/boot/http.js';
import { esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';
import { clampLeft, PLACE_MARGIN, clamp } from '../ui/widgets/placement.js';

const API = '/api/plans/state';
export const TYPES = [
  { key: 'auto', name: 'Auto', icon: 'sparkles', text: 'The agent picks what fits' },
  { key: 'ask', name: 'Ask', icon: 'message-square', text: 'Only looks and answers; changes nothing' },
  { key: 'plan', name: 'Plan', icon: 'list-checks', text: 'Makes a plan before it changes anything' },
  { key: 'goal', name: 'Goal', icon: 'target', text: 'Keeps working until it is done and checked' },
  { key: 'research', name: 'Research', icon: 'search', text: 'Reads many sources and writes a report' },
];
const APPROVALS = [['ask', 'Ask me first'], ['auto', 'Auto-review']];
const BOX_WIDTH = 330;
const blank = () => ({ state: 'auto', approval: '', approval_set: false, by: '', running: false });
const byKey = (key) => TYPES.find(t => t.key === key) || TYPES[0];
let _said = '';
const toast = (text) => { if (_said) window.uiModule?.hideToast?.(_said); _said = text; window.uiModule?.showToast?.(text, 2500); };

let _sid = '';
let _now = blank();
let _edits = 0;          // a snapshot read before the last change never lands
let _saving = null;
let _unsaved = false;    // the server refused or missed the last change: the next send carries it
let _box = null;
let _researchAllowed = true;
let _lines = {};         // marker id -> what became of the agent's switch ('' = Undo still works)
const LIVE_WHAT = ['chat_type', 'chat_plans', 'chat_goals', 'research_projects'];

const _locked = () => !!window.personaChooser?.current?.()?.plan_locked;
const _nobody = () => !!document.getElementById('incognito-toggle')?.checked;
const _private = () => _nobody() || !!window.sessionModule?.isPrivateSession?.(_sid);
const NO_TOOLS = 'Not in a Nobody chat: only Web works there';
/** What a Nobody chat has: the web tools with the Web button on, else none. */
export const nobodyTools = () => (document.getElementById('web-toggle')?.checked
  && !document.getElementById('web-toggle-btn')?.classList.contains('tool-off') ? 'web only' : 'no tools');
const NOT_PRIVATE = {
  goal: "Not in a Nobody chat: nothing of it is saved, so it can't keep working by itself",
  research: 'Not in a Nobody chat: nothing of it is saved, a report would be',
};
/** Why this chat can't have the type ('' = it can). */
export function blocked(key) {
  if (!_private()) return '';
  return NOT_PRIVATE[key] || (_nobody() && key !== 'auto' ? NO_TOOLS : '');
}
const _shown = () => (blocked(_now.state) ? 'auto' : _now.state);
const _types = () => TYPES.filter(t => t.key !== 'research' || _researchAllowed);

export const get = () => _now.state;
export const running = () => !!_now.running;
export const version = () => _edits;
export const typeName = (key) => byKey(key).name;

function _adoptView(v) {
  if (!v || !v.state) return;
  _now = { state: byKey(v.state).key, approval: v.approval || '', approval_set: !!v.approval_set, by: v.by || '', running: !!v.running };
  sync();
  if (_box) _fillBox();
  if (v.lines) {
    _lines = v.lines;
    document.querySelectorAll('#chat-history .chat-type-line').forEach((l) => { if (_lines[l.dataset.markerId]) l._paint?.(_lines[l.dataset.markerId]); });
  }
}

/** The type, its line or its plan changed, here or on another device. */
function _onLive(ping) {
  if (!_sid || (ping.ids && !ping.ids.includes(_sid))) return;
  if (!ping.resync && ping.what?.length && !ping.what.some(w => LIVE_WHAT.includes(w))) return;
  if (!_saving && !_unsaved) open(_sid);
  _plansChanged();
}

function _plansChanged() {
  if (document.querySelector('#chat-history .plan-card')) import('../plans/card.js').then(m => m.refreshShown()).catch(() => {});
}

function _save(body) {
  const sid = _sid;
  const at = ++_edits;
  const job = apiJson(API, { method: 'PUT', body: { session_id: sid, ...body } }).then((v) => {
    if (sid !== _sid || at !== _edits) return;
    _unsaved = false;
    _adoptView(v);
  }).catch(() => { if (sid === _sid && at === _edits) _unsaved = true; });
  _saving = job;
  job.finally(() => { if (_saving === job) _saving = null; });
  return job;
}

/** Pick a type (`approval`: who approves a plan here). A running goal stays: only Stop ends it. */
export function set(state, { approval, agentMode = true } = {}) {
  if (running()) { toast('A goal is running here; Stop ends it'); return false; }
  const next = byKey(state).key;
  if (blocked(next)) { toast(blocked(next)); return false; }
  const pickApproval = approval !== undefined && approval !== null;
  if (next === _now.state && !pickApproval && _now.by !== 'agent') return true;
  _now = { ..._now, state: next, by: '', ...(pickApproval ? { approval, approval_set: true } : {}) };
  if (agentMode && ['plan', 'goal'].includes(next)) { try { window.__outisSetChatMode?.('agent'); } catch (_) { /* not loaded */ } }
  sync();
  if (_sid) _save({ state: next, ...(pickApproval ? { approval } : {}) });
  else _edits += 1;
  return true;
}

export function step(back = false) {
  if (running()) { toast('A goal is running here; Stop ends it'); return; }
  if (_locked()) return;
  const list = _types().filter(t => !blocked(t.key));
  if (list.length < 2) { toast(NO_TOOLS); return; }
  const next = list[(list.findIndex(t => t.key === _shown()) + (back ? list.length - 1 : 1)) % list.length];
  set(next.key);
  toast(`${next.name}: ${next.text}`);
}

/** Another chat ('' = a new one). */
export async function open(sid = '') {
  const key = String(sid || '');
  if (key !== _sid || !key) {
    if (key !== _sid) { closeBox(); _now = blank(); _unsaved = false; _edits += 1; }
    _sid = key;
    sync();
  }
  const at = _edits;
  try {
    const v = await apiJson(`${API}?session_id=${encodeURIComponent(key)}`);
    if (key !== _sid) return;
    if (!key) { if (!_now.approval) _now.approval = v.approval || ''; }  // who approves by the setting
    else if (at === _edits) _adoptView(v);
  } catch (_) { /* the snapshot brings it */ }
}

/** The new chat exists now: it takes the type picked for it. */
export async function adopt(sid) {
  if (_sid || !sid) return;
  _sid = String(sid);
  if (_now.state !== 'auto' || _now.approval_set) {
    await _save({ state: _now.state, ...(_now.approval_set ? { approval: _now.approval } : {}) });
  }
}

/** A chat queued from this composer takes its choice. */
export async function copyTo(sid) {
  if (running() || (_now.state === 'auto' && !_now.approval_set)) return;
  try {
    await apiJson(API, { method: 'PUT', body: { session_id: sid, state: _now.state, ...(_now.approval_set ? { approval: _now.approval } : {}) } });
  } catch (_) { /* its queued request names the type */ }
}

/** Out of the chat's live snapshot; `at` = version() when it was asked for. */
export function fromSnapshot(sid, view, at) {
  if (String(sid || '') !== _sid || at !== _edits || _saving || _unsaved) return;
  _adoptView(view);
}

/** What a send needs: the type, and the form value when the server does not know it. */
export async function forSend(sid) {
  if (_nobody()) return { state: 'auto', send: 'auto' };
  if (_saving) await _saving;
  if (String(sid || '') !== _sid) return { state: 'auto', send: '' };
  if (blocked(_now.state)) return { state: 'auto', send: 'auto' };
  return { state: _now.state, send: _unsaved && !running() ? _now.state : '' };
}

export function setResearchAllowed(ok) { _researchAllowed = ok !== false; }

// ── button ──────────────────────────────────────────────────────

export function mountButton(wrap) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.id = 'chat-type-btn';
  btn.className = 'persona-chip chat-type-btn';
  btn.setAttribute('aria-haspopup', 'dialog');
  btn.setAttribute('aria-expanded', 'false');
  btn.addEventListener('click', () => { if (_box) closeBox(); else openBox(); });
  wrap.appendChild(btn);
  sync();
  import('../ui/live.js').then(m => m.subscribe('status', _onLive)).catch(() => {});
}

export function sync() {
  const btn = document.getElementById('chat-type-btn');
  if (!btn) return;
  const t = byKey(_shown());
  btn.dataset.chatType = t.key;
  const html = icon(t.icon, { size: 14 }) + `<span>${esc(t.name)}</span>`;
  if (btn._html !== html) { btn._html = html; btn.innerHTML = html; }
  const text = running() ? 'Working on a goal' : `${t.name}: ${t.text}`;
  btn.title = `${text}. Click to change${running() ? '' : ' (Shift+Tab: next)'}.`;
  btn.setAttribute('aria-label', `What this chat does: ${text}`);
}

// ── box ─────────────────────────────────────────────────────────

function _row(t, { active = false, extra = '', disabled = false, why = '' } = {}) {
  return `<div class="chat-type-row${active ? ' active' : ''}"><button type="button" class="persona-option" data-type="${t.key}"`
    + ` aria-pressed="${active}"${disabled || why ? ' disabled' : ''}><span class="persona-option-icon">${icon(t.icon, { size: 16 })}</span>`
    + `<span class="persona-option-text"><span class="persona-option-name">${esc(t.name)}</span>`
    + `<span class="persona-option-desc">${esc(why || t.text)}</span></span></button>${extra}</div>`;
}

const _small = (attrs, label, on) => `<button type="button" class="chat-type-small${on ? ' active' : ''}" ${attrs}>${label}</button>`;

function _typesHtml() {
  const locked = _locked();
  const approvals = `<div class="chat-type-small-row">${APPROVALS.map(([key, label]) =>
    _small(`data-approval="${key}" aria-pressed="${_now.approval === key}"`, label, _now.approval === key)).join('')}</div>`;
  return '<div class="chat-type-head" id="chat-type-head">What should this chat do?</div>'
    + _types().map(t => _row(t, { active: t.key === _shown(), why: blocked(t.key), disabled: locked && !_nobody() && t.key !== 'plan',
      extra: t.key === 'plan' && _shown() === 'plan' ? approvals : '' })).join('')
    + (locked && !_nobody() ? `<div class="chat-type-note">${esc(window.personaChooser.current().name)} always plans first</div>` : '');
}

function _goalHtml() {
  const g = window.chatAutonomy?.goalBox?.() || {};
  const meta = [g.turn ? `Turn ${g.turn}` : '', g.helpers ? `${g.helpers} helper${g.helpers === 1 ? '' : 's'} at work` : '',
    g.paused ? 'Paused' : ''].filter(Boolean).join(' · ');
  return '<div class="chat-type-head" id="chat-type-head">Working on a goal</div>'
    + `<div class="chat-type-goal"><span class="persona-option-icon">${icon('target', { size: 16 })}</span><div class="persona-option-text">`
    + `<span class="persona-option-name chat-type-goal-text">${esc(g.text || 'Goal')}</span>`
    + (meta ? `<span class="persona-option-desc">${esc(meta)}</span>` : '')
    + `<div class="chat-type-small-row">${g.paused ? _small('data-goal="resume"', 'Continue') : _small('data-goal="pause"', 'Pause')}`
    + `${_small('data-goal="stop"', 'Stop', true)}</div></div></div>`
    + '<div class="chat-type-head chat-type-next">Next message</div>'
    + _row({ key: 'steer', name: 'Steer the goal', icon: 'message-square', text: 'The agent reads it and goes on' }, { active: true });
}

function _fillBox() {
  const html = running() ? _goalHtml() : _typesHtml();
  if (_box._html === html) return;
  const held = _box.contains(document.activeElement) ? _items().indexOf(document.activeElement) : -1;
  _box._html = html;
  _box.innerHTML = html;
  if (held >= 0) _items()[Math.min(held, _items().length - 1)]?.focus();
}

const _items = () => [..._box.querySelectorAll('button:not(:disabled)')];

function _outside(e) {
  if (_box && !_box.contains(e.target) && !e.target.closest('#chat-type-btn')) closeBox();
}

export function closeBox({ focus = false } = {}) {
  if (!_box) return;
  _box.remove();
  _box = null;
  document.removeEventListener('mousedown', _outside, true);
  const btn = document.getElementById('chat-type-btn');
  btn?.setAttribute('aria-expanded', 'false');
  if (focus) btn?.focus();
}

function _pick(e) {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.dataset.goal) {
    const a = window.chatAutonomy;
    ({ pause: a?.pauseGoal, resume: a?.resumeChat, stop: a?.stopGoal })[b.dataset.goal]?.(_sid);
    closeBox({ focus: true });
  } else if (b.dataset.approval) {
    set('plan', { approval: b.dataset.approval });
    _fillBox();
  } else if (b.dataset.type === 'steer') {
    closeBox();
    document.getElementById('message')?.focus();
  } else if (b.dataset.type) {
    const opened = b.dataset.type === 'plan' && get() !== 'plan';
    set(b.dataset.type);
    if (opened) { _fillBox(); (_box.querySelector('.chat-type-small.active') || _box.querySelector('[data-type="plan"]'))?.focus(); }
    else { closeBox(); document.getElementById('message')?.focus(); }
  }
}

function _keys(e) {
  if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeBox({ focus: true }); return; }
  const move = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
  if (!move && e.key !== 'Home' && e.key !== 'End') return;
  e.preventDefault();
  const all = _items();
  const at = all.indexOf(document.activeElement);
  const next = e.key === 'Home' ? 0 : e.key === 'End' ? all.length - 1 : (at + move + all.length) % all.length;
  all[next]?.focus();
}

export function openBox() {
  const btn = document.getElementById('chat-type-btn');
  if (!btn || btn.hidden) return;
  closeBox();
  if (_said) window.uiModule?.hideToast?.(_said);
  const box = document.createElement('div');
  box.id = 'chat-type-box';
  box.className = 'persona-picker chat-type-box';
  box.setAttribute('role', 'dialog');
  box.setAttribute('aria-labelledby', 'chat-type-head');
  _box = box;
  _fillBox();
  document.body.appendChild(box);
  const r = btn.getBoundingClientRect();
  const w = Math.min(BOX_WIDTH, window.innerWidth - 2 * PLACE_MARGIN);
  box.style.width = `${w}px`;
  box.style.left = `${clampLeft(r.right - w, w)}px`;
  const bar = btn.closest('.chat-input-bar');
  const top = r.top;
  box.style.bottom = `${window.innerHeight - top + 6}px`;
  box.style.maxHeight = `${clamp(top - 14, 160, 460)}px`;
  if (bar && window.innerWidth <= 768) box.style.bottom = `${window.innerHeight - bar.getBoundingClientRect().top + 6}px`;
  box.addEventListener('click', _pick);
  box.addEventListener('keydown', _keys);
  btn.setAttribute('aria-expanded', 'true');
  setTimeout(() => document.addEventListener('mousedown', _outside, true), 0);
  (box.querySelector('.chat-type-row.active .persona-option') || _items()[0])?.focus();
}

// ── the agent's line in the chat ────────────────────────────────

const DONE_WORDS = { undone: 'undone', accepted: 'accepted', approved: 'approved', dropped: 'dropped', ended: 'ended' };

/** `{kind: switched | suggested, to, line, marker_id, done}` -> one line with Undo / Switch. */
export function buildLine(data) {
  const sid = _sid || window.sessionModule?.getCurrentSessionId?.() || '';
  const mid = data.marker_id || data._db_id || '';
  const suggested = data.kind === 'suggested';
  const card = document.createElement('div');
  card.className = 'persona-handoff chat-type-line';
  card.dataset.markerId = mid;
  let shown = null;
  const paint = (done) => {
    if (shown === done) return;
    shown = done;
    card.innerHTML = `<div class="persona-handoff-head">${icon(byKey(data.to).icon, { size: 14 })}`
      + `<span class="chat-type-line-text">${esc(data.line || '')}${done ? ` · ${DONE_WORDS[done] || done}` : ''}</span>`
      + (done || !mid ? '' : `<button type="button" class="persona-handoff-undo">${suggested ? `Switch to ${esc(byKey(data.to).name)}` : 'Undo'}</button>`)
      + '</div>';
    card.querySelector('button')?.addEventListener('click', act);
  };
  const act = async (e) => {
    const b = e.currentTarget;
    b.disabled = true;
    try {
      const out = await apiJson(`${API}/${encodeURIComponent(sid)}/lines/${encodeURIComponent(mid)}/${suggested ? 'accept' : 'undo'}`, { method: 'POST' });
      if (sid === _sid) { _edits += 1; _adoptView(out); }
      paint(out.line?.done || (suggested ? 'accepted' : 'undone'));
      window.chatAutonomy?.refresh?.();
      _plansChanged();
      if (suggested && out.send) _start(sid, out.send);
    } catch (err) {
      if (err.data?.line?.done) paint(err.data.line.done);
      else b.disabled = false;
      toast(err.message);
    }
  };
  card._paint = paint;
  paint(data.done || _lines[mid] || '');
  return card;
}

function _start(sid, text) {
  if (sid !== _sid) return;
  const busy = !!window.chatModule?.getIsStreaming?.();
  if (!busy) { window.chatModule?.sendKeepingDraft?.(text); return; }
  const input = document.getElementById('message');
  if (input && !input.value.trim()) {
    input.value = text;
    input.dispatchEvent(new Event('input', { bubbles: true }));
  }
  toast(`${byKey(_now.state).name} starts with your next message`);
}

export function onEvent(data) {
  const box = document.getElementById('chat-history');
  if (!box || !data?.line) return;
  if (data.marker_id && box.querySelector(`.chat-type-line[data-marker-id="${CSS.escape(data.marker_id)}"]`)) return;
  const line = buildLine(data);
  box.appendChild(line);
  line.scrollIntoView({ block: 'nearest' });
  if (data.kind === 'switched') open(_sid);
}

const chatType = { TYPES, get, set, step, blocked, open, adopt, copyTo, forSend, fromSnapshot, version, running, typeName, sync, mountButton,
  buildLine, onEvent, setResearchAllowed, openBox, closeBox };
if (typeof window !== 'undefined') window.chatType = chatType;
export default chatType;
