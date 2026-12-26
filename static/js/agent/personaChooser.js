import { registerContextMenu } from '../ui/widgets/contextMenu.js';
import { CLOSE_ICON } from '../ui/widgets/closeIcon.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { clampLeft, PLACE_MARGIN, clamp } from '../ui/widgets/placement.js';
import { apiJson } from '../ui/boot/http.js';

const API = '';
const NEEDS_TOOLS = '[[needs-tools]]';
const DEFAULT_ID = 'persona:generalist';

const ICONS = {
  compass: 'compass',
  search: 'search',
  terminal: 'terminal',
  book: 'book-open',
  mail: 'mail',
  list: 'list',
  eye: 'eye',
  pen: 'pencil-line',
  brush: 'brush',
  user: 'user',
};

let _personas = [];
let _current = DEFAULT_ID;
let _autoSwitch = 'off';
let _canEdit = false;
let _loadedFor = null;
let _picker = null;
let _observer = null;

export function iconSvg(name, size = 14) {
  return icon(ICONS[name] || ICONS.user, { size });
}

function _sid() {
  try { return window.sessionModule?.getCurrentSessionId?.() || ''; } catch (_) { return ''; }
}

function _key(p) { return 'persona:' + p.id; }

export function find(pid) {
  const id = String(pid || '').replace(/^persona:/, '');
  return _personas.find(p => p.id === id) || null;
}

export function current() { return find(_current) || find(DEFAULT_ID) || { id: 'generalist', name: 'Generalist', mode: 'agent', icon: 'compass' }; }

/** preset_id sent with chat request. */
export function presetIdForSend() { return _current || DEFAULT_ID; }

let _switching = Promise.resolve();
export function switchSettled() { return _switching; }

async function _load(sessionId) {
  try {
    const q = sessionId ? ('?session_id=' + encodeURIComponent(sessionId)) : '';
    const data = await apiJson(API + '/api/personas' + q);
    _personas = Array.isArray(data.personas) ? data.personas : [];
    _autoSwitch = data.auto_switch || 'off';
    _canEdit = !!data.can_edit;
    return data;
  } catch (_) { return null; }
}

function _planState() {
  try { return window.__outisGetPlanState?.() || 'auto'; } catch (_) { return 'auto'; }
}

function _setPlanState(state) {
  try { window.__outisSetPlanState?.(state); } catch (_) {}
}

function _applyMode(p, { applyPlan = false } = {}) {
  try { window.__outisSetChatMode?.(p.mode === 'chat' ? 'chat' : 'agent'); } catch (_) {}
  if (p.plan_locked) {
    _setPlanState('plan');
  } else if (applyPlan) {
    if (p.plan_default) _setPlanState('plan');
    else if (_planState() === 'plan') _setPlanState('auto');
  }
  _syncPlanBtn();
}

const PLAN_NEXT_WORDS = { auto: 'plan first', plan: 'automatic planning', autoplan: 'goal', goal: 'agent decides' };

function _syncPlanBtn() {
  const btn = document.getElementById('persona-plan-btn');
  if (!btn) return;
  const state = _planState();
  const locked = !!current().plan_locked;
  btn.dataset.planState = state;
  btn.classList.toggle('active', state === 'plan');
  const label = (window.__outisPlanStateLabel || {})[state] || 'Plan';
  if (btn.textContent !== label) btn.textContent = label;
  btn.disabled = locked;
  const text = (window.__outisPlanStateText || {})[state] || 'Plan';
  btn.title = locked ? 'The Planner always plans first'
    : `${text}. Click or Shift+Tab: ${PLAN_NEXT_WORDS[state] || 'plan first'}.`;
  btn.setAttribute('aria-label', locked ? 'Plan first (locked by the persona)' : `${text}. Activate for ${PLAN_NEXT_WORDS[state] || 'plan first'}.`);
}

let _planHintTimer = null;
function _planHint(p) {
  const btn = document.getElementById('persona-plan-btn');
  const wrap = btn && btn.parentElement;
  if (!wrap) return;
  wrap.querySelector('.persona-plan-hint')?.remove();
  const hint = document.createElement('span');
  hint.className = 'draft-card-chip persona-plan-hint';
  hint.setAttribute('role', 'status');
  hint.textContent = `${p.name} plans first`;
  wrap.appendChild(hint);
  clearTimeout(_planHintTimer);
  _planHintTimer = setTimeout(() => hint.remove(), 5000);
}

function _renderChip() {
  const chip = document.getElementById('persona-chip');
  if (!chip) return;
  const p = current();
  chip.innerHTML = iconSvg(p.icon) + `<span class="persona-chip-name">${_esc(p.name)}</span>`
    + icon('chevron-down', { size: 10, cls: 'persona-chip-caret' });
  chip.dataset.persona = _key(p);
  chip.dataset.mode = p.mode;
  chip.title = `${p.name}: ${p.description || ''} (${_modeWords(p)}). Click to change persona.`;
  _syncPlanBtn();
}

function _modeWords(p) {
  const base = p.mode === 'chat' ? 'talk only' : 'uses tools';
  return base + (p.plan_locked ? ' · always plans first' : (p.plan_default ? ' · plans first' : ''));
}

function _closePicker() {
  if (_picker) { _picker.remove(); _picker = null; }
  document.removeEventListener('mousedown', _outside, true);
}

function _outside(e) {
  if (_picker && !_picker.contains(e.target) && !e.target.closest('#persona-chip')) _closePicker();
}

function _openPicker() {
  if (_picker) { _closePicker(); return; }
  const chip = document.getElementById('persona-chip');
  const box = document.createElement('div');
  box.id = 'persona-picker';
  box.className = 'persona-picker';
  box.setAttribute('role', 'listbox');
  const pencil = icon('square-pen', { size: 13 });
  box.innerHTML = '<div class="persona-picker-list">' + _personas.filter(p => !p.hidden || _key(p) === _current).map(p => {
    const sel = _key(p) === _current;
    return `<div class="persona-row"><button type="button" class="persona-option${sel ? ' active' : ''}" role="option" aria-selected="${sel}" data-persona="${_esc(_key(p))}">`
      + `<span class="persona-option-icon">${iconSvg(p.icon, 16)}</span>`
      + `<span class="persona-option-text"><span class="persona-option-name">${_esc(p.name)}`
      + `<span class="persona-option-mode">${_modeWords(p)}</span></span>`
      + `<span class="persona-option-desc">${_esc(p.description || '')}</span></span></button>`
      + (_canEdit ? `<button type="button" class="persona-edit-btn" data-edit="${_esc(p.id)}" aria-label="Edit ${_esc(p.name)}" title="Edit ${_esc(p.name)}">${pencil}</button>` : '')
      + '</div>';
  }).join('') + '</div><button type="button" class="persona-picker-edit" data-edit="">Edit personas…</button>';
  document.body.appendChild(box);
  const r = chip.getBoundingClientRect();
  const w = Math.min(320, window.innerWidth - 2 * PLACE_MARGIN);
  box.style.width = w + 'px';
  box.style.left = clampLeft(r.right - w, w) + 'px';
  const bar = chip.closest('.chat-input-bar');
  const top = bar ? Math.min(r.top, bar.getBoundingClientRect().top) : r.top;
  box.style.bottom = (window.innerHeight - top + 6) + 'px';
  box.style.maxHeight = clamp(top - 14, 160, 460) + 'px';
  box.addEventListener('click', (e) => {
    const edit = e.target.closest('[data-edit]');
    if (edit) {
      _closePicker();
      openEditor(edit.dataset.edit || current().id);
      return;
    }
    const opt = e.target.closest('.persona-option');
    if (!opt) return;
    _closePicker();
    select(opt.dataset.persona);
  });
  box.addEventListener('keydown', (e) => { if (e.key === 'Escape') { _closePicker(); chip.focus(); } });
  _picker = box;
  setTimeout(() => document.addEventListener('mousedown', _outside, true), 0);
  (box.querySelector('.persona-option.active') || box.querySelector('.persona-option'))?.focus();
}

function _personaRowItems(row) {
  const opt = row.querySelector('.persona-option');
  if (!opt) return [];
  const key = opt.dataset.persona;
  const editId = row.querySelector('.persona-edit-btn')?.dataset.edit;
  return [
    { label: 'Use', checked: key === _current, action: () => { _closePicker(); select(key); } },
    editId ? { label: 'Edit', icon: icon(CONCEPT.edit, { size: 14 }),
      action: () => { _closePicker(); openEditor(editId); } } : null,
  ].filter(Boolean);
}
registerContextMenu('#persona-picker .persona-row', _personaRowItems);

function _chatHasMessages() {
  return !!document.querySelector('#chat-history .msg-user, #chat-history .msg-ai');
}

/** Pick persona for this chat (user or auto switch). */
export async function select(pid, { fromServer = null } = {}) {
  const p = find(pid);
  if (!p) return;
  const prev = _current;
  const planWasOn = _planState() === 'plan';
  _current = _key(p);
  _applyMode(p, { applyPlan: true });
  _renderChip();
  if (!planWasOn && prev !== _current && _planState() === 'plan') _planHint(p);
  const sid = _sid();
  if (!sid || prev === _current) return;
  let res = fromServer;
  if (!res) {
    const pending = apiJson(API + '/api/personas/switch', { body: { session_id: sid, persona: _current } })
      .catch(() => null);
    _switching = pending;
    res = await pending;
  }
  if (res && res.marker_id && _chatHasMessages()) {
    const box = document.getElementById('chat-history');
    const card = buildHandoffCard({
      from: res.from, to: res.persona, status: res.recap_pending ? 'pending' : 'none', recap: '',
      marker_id: res.marker_id,
    });
    box?.appendChild(card);
    card.scrollIntoView({ block: 'nearest' });
    if (res.recap_pending) _pollHandoff(sid, res.marker_id, card);
  }
}

async function _pollHandoff(sid, markerId, card, tries = 0) {
  if (tries > 40 || !card.isConnected) return;
  try {
    const r = await fetch(`${API}/api/personas/handoff/${encodeURIComponent(sid)}/${encodeURIComponent(markerId)}`,
      { credentials: 'same-origin' });
    if (r.ok) {
      const data = await r.json();
      if (data.status && data.status !== 'pending') { _fillHandoff(card, data); return; }
    } else if (r.status === 404) { return; }
  } catch (_) {}
  setTimeout(() => _pollHandoff(sid, markerId, card, tries + 1), 1500);
}

function _fillHandoff(card, h) {
  const body = card.querySelector('.persona-handoff-body');
  if (!body) return;
  card.dataset.status = h.status || 'none';
  if (h.recap) {
    body.innerHTML = (window.markdownModule?.renderMarkdown ? window.markdownModule.renderMarkdown(h.recap) : _esc(h.recap).replace(/\n/g, '<br>'));
  } else if (h.status === 'pending') {
    body.textContent = 'Writing handoff notes…';
  } else if (h.status === 'failed') {
    body.textContent = 'No handoff notes (the summary model did not answer); the new persona reads the earlier messages.';
  } else {
    body.textContent = 'Short chat: the new persona reads the earlier messages directly.';
  }
}

/** Collapsed handoff card (history and live switch). */
export function buildHandoffCard(h) {
  const card = document.createElement('div');
  card.className = 'persona-handoff';
  card.dataset.markerId = h.marker_id || h._db_id || '';
  const from = (h.from && h.from.name) || 'previous persona';
  const to = (h.to && h.to.name) || 'new persona';
  const why = h.source === 'auto' ? ' (suggested by the assistant)' : (h.source === 'plan' ? ' (to carry out the plan)' : '');
  card.innerHTML = '<div class="persona-handoff-head">'
    + `<button type="button" class="persona-handoff-toggle" aria-expanded="false">${iconSvg('compass', 13)}`
    + `<span>Switched from <strong>${_esc(from)}</strong> to <strong>${_esc(to)}</strong>${why}</span></button>`
    + '<button type="button" class="persona-handoff-undo">Undo</button></div>'
    + '<div class="persona-handoff-body" hidden></div>';
  _fillHandoff(card, h);
  card.querySelector('.persona-handoff-toggle').addEventListener('click', (e) => {
    const body = card.querySelector('.persona-handoff-body');
    body.hidden = !body.hidden;
    e.currentTarget.setAttribute('aria-expanded', String(!body.hidden));
  });
  card.querySelector('.persona-handoff-undo').addEventListener('click', async () => {
    const sid = _sid();
    const mid = card.dataset.markerId;
    if (!sid || !mid) return;
    try {
      const data = await apiJson(`${API}/api/personas/handoff/${encodeURIComponent(sid)}/${encodeURIComponent(mid)}/undo`, { method: 'POST' });
      card.remove();
      const back = find(data.persona && data.persona.id);
      if (back) { _current = _key(back); _applyMode(back, { applyPlan: true }); _renderChip(); }
    } catch (_) {}
  });
  return card;
}

/** Chip from suggest_persona or after auto switch. */
export function onPersonaEvent(ev) {
  if (!ev || !ev.persona) return;
  const box = document.getElementById('chat-history');
  if (!box) return;
  const p = find(ev.persona.id);
  if (!p) return;
  if (ev.type === 'persona_suggestion') {
    _appendSwitchChip(`Switch to ${p.name}?`, _key(p), ev.reason || '');
  } else if (ev.type === 'persona_switch') {
    _current = _key(p);
    _applyMode(p, { applyPlan: true });
    _renderChip();
    const card = buildHandoffCard({ from: ev.from, to: ev.persona, status: ev.marker_id ? 'pending' : 'none',
      marker_id: ev.marker_id, source: ev.source || 'auto' });
    box.appendChild(card);
    if (ev.marker_id) _pollHandoff(_sid(), ev.marker_id, card);
  }
}

/** turn_mode names the persona the server ran; a stale tab's chip follows. */
export function onTurnPersona(persona) {
  const p = find(persona && persona.id);
  if (!p || _key(p) === _current) return;
  _current = _key(p);
  _applyMode(p);
  _renderChip();
}

function _appendSwitchChip(text, pid, reason) {
  const box = document.getElementById('chat-history');
  if (!box) return;
  box.querySelectorAll('.persona-switch-chip-row').forEach(n => n.remove());
  const row = document.createElement('div');
  row.className = 'persona-switch-chip-row';
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'persona-switch-chip';
  const p = find(pid);
  btn.innerHTML = iconSvg(p ? p.icon : 'compass', 13) + `<span>${_esc(text)}</span>`;
  if (reason) btn.title = reason;
  btn.addEventListener('click', () => { row.remove(); select(pid); });
  const x = document.createElement('button');
  x.type = 'button';
  x.className = 'persona-switch-chip-x';
  x.setAttribute('aria-label', 'Dismiss');
  x.innerHTML = CLOSE_ICON;
  x.addEventListener('click', () => row.remove());
  row.append(btn, x);
  box.appendChild(row);
}

function _decorate() {
  const box = document.getElementById('chat-history');
  if (!box) return;
  let prev = null;
  const answers = box.querySelectorAll('.msg.msg-ai');
  answers.forEach((m, i) => {
    if (!m.dataset.personaId && i === answers.length - 1 && !m.dataset.dbId) {
      const p = current();
      m.dataset.personaId = _key(p);
      m.dataset.personaName = p.name;
    }
    const pid = m.dataset.personaId || '';
    const role = m.querySelector(':scope > .role');
    let tag = role ? role.querySelector('.persona-tag') : null;
    const show = pid && prev !== null && pid !== prev;
    if (show && role && !tag) {
      tag = document.createElement('span');
      tag.className = 'persona-tag';
      tag.textContent = m.dataset.personaName || pid.replace(/^persona:/, '');
      role.insertBefore(tag, role.firstChild ? role.firstChild.nextSibling : null);
    } else if (!show && tag) {
      tag.remove();
    }
    if (pid) prev = pid;
  });
  const streaming = !!document.querySelector('.msg-ai.streaming, .streaming-msg');
  answers.forEach((m, i) => {
    if (m.dataset.needsToolsDone || streaming) return;
    const body = m.querySelector('.body');
    if (!body || !body.textContent.includes(NEEDS_TOOLS)) return;
    m.dataset.needsToolsDone = '1';
    const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = walker.nextNode())) {
      if (n.nodeValue.includes(NEEDS_TOOLS)) n.nodeValue = n.nodeValue.split(NEEDS_TOOLS).join('');
    }
    if (i === answers.length - 1 && current().mode === 'chat') {
      _appendSwitchChip('Switch to Generalist (can use tools)', DEFAULT_ID, '');
    }
  });
}

function _observe() {
  const box = document.getElementById('chat-history');
  if (!box || _observer) return;
  let pending = false;
  _observer = new MutationObserver(() => {
    if (pending) return;
    pending = true;
    requestAnimationFrame(() => { pending = false; _decorate(); });
  });
  _observer.observe(box, { childList: true, subtree: true, characterData: true });
}

/** Personas able to carry a plan out (tools on, not plan-locked, not hidden). */
export function planPersonas() {
  return _personas.filter(p => p.mode !== 'chat' && !p.plan_locked && !p.hidden);
}

/** Persona switching setting: off | suggest | auto. */
export function autoSwitch() { return _autoSwitch; }

/** Reload list after edit; deleted persona falls back to Generalist. */
export async function refresh() {
  const data = await _load(_sid());
  if (!data) return;
  const p = find((data.current) || _current) || find(DEFAULT_ID);
  if (p) { _current = _key(p); _applyMode(p); _renderChip(); }
}

/** Open persona editor on ``id`` ('' = current). */
export async function openEditor(id = '') {
  const mod = await import('./personaEditor.js');
  await mod.open(id || current().id, { onChange: refresh, iconSvg });
}

/** Chat changed: load its persona (Generalist if none). */
export async function onSessionSwitch(sessionId) {
  _loadedFor = sessionId || '';
  try { window.__outisPlanStateForChat?.(sessionId || '', { fetch: true }); } catch (_) {}
  _syncPlanBtn();
  const data = await _load(sessionId);
  if (_loadedFor !== (sessionId || '')) return;
  const p = find((data && data.current) || DEFAULT_ID) || find(DEFAULT_ID);
  if (p) { _current = _key(p); _applyMode(p); _renderChip(); }
}

export async function init() {
  const right = document.querySelector('.chat-input-right');
  if (!right || document.getElementById('persona-chip')) return;
  document.body.classList.add('persona-chooser-on');
  const wrap = document.createElement('div');
  wrap.className = 'persona-controls';
  wrap.innerHTML = '<button type="button" id="persona-chip" class="persona-chip" aria-haspopup="listbox"></button>'
    + '<button type="button" id="persona-plan-btn" class="persona-plan-btn" data-plan-state="auto">Plan</button>';
  right.insertBefore(wrap, right.firstChild);
  wrap.querySelector('#persona-chip').addEventListener('click', _openPicker);
  wrap.querySelector('#persona-plan-btn').addEventListener('click', () => {
    if (current().plan_locked) return;
    const was = _planState();
    try { window.__outisCyclePlanState?.(); } catch (_) {}
    if (was !== 'auto' && _planState() === 'auto') _applyMode(current());
    _syncPlanBtn();
  });
  document.addEventListener('click', (e) => {
    const link = e.target?.closest?.('[data-open-persona-editor]');
    if (!link) return;
    e.preventDefault();
    document.getElementById('custom-preset-modal')?.classList.add('hidden');
    openEditor(link.dataset.openPersonaEditor || '');
  });
  new MutationObserver(_syncPlanBtn).observe(document.body, { attributes: true, attributeFilter: ['class', 'data-plan-state'] });
  await onSessionSwitch(_sid());
  _observe();
}

const personaChooser = { init, select, current, find, presetIdForSend, switchSettled, onSessionSwitch,
  onPersonaEvent, onTurnPersona, buildHandoffCard, iconSvg, refresh, openEditor, planPersonas, autoSwitch };
if (typeof window !== 'undefined') window.personaChooser = personaChooser;
export default personaChooser;
