import { styledDialog, showToast } from '../ui/widgets/ui.js?v=20261027b9';
import { attachTriggerPopup } from './triggerPopup.js';
import Storage from '../ui/boot/storage.js';
import { chipKind, chipSummary, kindHead, kindLabel } from './chipKinds.js';
import { CLOSE_ICON } from '../ui/widgets/closeIcon.js';
import { icon as drawIcon, CONCEPT } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

export const KINDS = [
  { kind: 'note', label: 'Wiki' },
  { kind: 'todo', label: 'Tasks' },
  { kind: 'doc', label: 'Documents' },
  { kind: 'chat', label: 'Chats' },
  { kind: 'memory', label: 'Memories' },
  { kind: 'file', label: 'Files' },
  { kind: 'url', label: 'Web page' },
  { kind: 'format', label: 'Formats' },
];
const KIND_NAME = new Proxy({}, { get: (_t, kind) => kindLabel(kind) });
const KIND_ALIAS = { wiki: 'note', notes: 'note', todos: 'todo', task: 'todo', tasks: 'todo', document: 'doc', docs: 'doc',
  documents: 'doc', chats: 'chat', session: 'chat', files: 'file', page: 'url', web: 'url', link: 'url',
  memories: 'memory', mem: 'memory', formats: 'format', guide: 'format' };
const MAX_REFS = 8;

let _refs = [];
let _pins = [];
let _pinSid = null;
let _field = null;
let _mentions = null;

export function kindOf(word) {
  const w = String(word || '').toLowerCase();
  if (KINDS.some(k => k.kind === w)) return w;
  return KIND_ALIAS[w] || '';
}

export function getRefs() { return _refs.map(r => ({ ...r })); }

/** Refs for this send; clears strip. */
export function takeRefs() {
  const out = getRefs();
  _refs = [];
  renderStrip();
  return out;
}

/** Restore refs (draft kept across send). */
export function restoreRefs(refs) {
  for (const r of refs || []) addRef(r, { quiet: true });
  renderStrip();
}

export function addRef(ref, { quiet = false } = {}) {
  if (!ref || !ref.kind || !ref.id) return false;
  if (_refs.some(r => r.kind === ref.kind && r.id === ref.id) || _isPinned(ref)) return false;
  if (_refs.length + _pins.length >= MAX_REFS) {
    if (!quiet) window.uiModule?.showToast?.(`At most ${MAX_REFS} attached items`);
    return false;
  }
  _refs.push({ kind: ref.kind, id: String(ref.id), label: String(ref.label || ref.id).slice(0, 200) });
  if (!quiet) renderStrip();
  return true;
}

function _strip() {
  let strip = document.getElementById('context-ref-strip');
  if (strip) return strip;
  const files = document.getElementById('attach-strip');
  if (!files) return null;
  strip = document.createElement('div');
  strip.id = 'context-ref-strip';
  strip.className = 'attach-strip context-ref-strip';
  strip.setAttribute('aria-label', 'Matched items');
  files.parentNode.insertBefore(strip, files.nextSibling);
  return strip;
}

const PIN_SVG = drawIcon(CONCEPT.pinned, { size: 12 });

function _chip(kind, label, title, onRemove, { pinned = false, onPin = null, muted = false, onOpen = null } = {}) {
  const scope = pinned ? 'chat' : chipKind(kind).scope;
  const chip = document.createElement(onOpen ? 'button' : 'div');
  chip.className = 'thumb context-ref-chip' + (pinned ? ' context-ref-pinned' : '') + (muted ? ' muted' : '');
  chip.dataset.kind = kind;
  chip.dataset.scope = scope;
  const summary = chipSummary(kind, label, { pinned }) + (muted ? ' (switched off)' : '');
  chip.setAttribute('aria-label', summary);
  chip.title = title && title !== label ? `${summary}\n\n${title}` : summary;
  if (onOpen) {
    chip.type = 'button';
    chip.setAttribute('aria-haspopup', 'menu');
    chip.addEventListener('click', (e) => { e.stopPropagation(); onOpen(e); });
  } else {
    chip.setAttribute('role', 'group');
  }
  const name = document.createElement('span');
  name.className = 'context-ref-name';
  name.textContent = label;
  chip.append(kindHead(kind), name);
  if (onPin) {
    const pin = document.createElement('button');
    pin.type = 'button';
    pin.className = 'context-ref-pin';
    pin.innerHTML = PIN_SVG;
    pin.setAttribute('aria-pressed', String(pinned));
    pin.setAttribute('aria-label', pinned ? `Keep ${label} for the next message only` : `Pin ${label} to this chat`);
    pin.title = pinned ? 'Pinned to this chat (click: next message only)' : 'Pin to this chat';
    pin.addEventListener('click', (e) => { e.stopPropagation(); onPin(); _field?.focus(); });
    chip.appendChild(pin);
  }
  if (typeof onRemove !== 'function') return chip;
  const x = document.createElement('button');
  x.type = 'button';
  x.className = 'context-ref-x';
  x.innerHTML = CLOSE_ICON;
  x.setAttribute('aria-label', pinned ? `Unpin and remove ${label}` : `Remove ${KIND_NAME[kind]} ${label}`);
  x.title = pinned ? 'Unpin and remove' : 'Remove';
  x.addEventListener('click', (e) => { e.stopPropagation(); onRemove(); _field?.focus(); });
  chip.appendChild(x);
  return chip;
}

const _chipProviders = [];
const _chatListeners = [];
export function registerStripChips(provider, onChatChange) {
  if (typeof provider === 'function') _chipProviders.push(provider);
  if (typeof onChatChange === 'function') {
    _chatListeners.push(onChatChange);
    if (_pinSid !== null) onChatChange(_pinSid);
  }
  renderStrip();
}

export function renderStrip() {
  const strip = _strip();
  if (!strip) return;
  const items = [];
  const put = (group, el, key = '') => { if (key) el.dataset.refKey = key; items.push({ group, el, at: items.length }); };
  for (const provider of _chipProviders) {
    let chips = [];
    try { chips = provider() || []; } catch (_) { chips = []; }
    for (const c of chips) {
      put(chipKind(c.kind).group, _chip(c.kind, c.label, c.title, c.onRemove, { muted: !!c.muted, onOpen: c.onOpen || null }));
    }
  }
  const picked = _field && _mentions?.pickedMentions ? _mentions.pickedMentions(_field) : [];
  for (const m of picked) {
    put(chipKind('entity').group, _chip('entity', '@' + m.name, `${m.name} (entity, picked with @)`,
      () => _mentions.unmatchMention(_field, m)), `entity:${m.id ?? m.name}`);
  }
  _pins.forEach((r) => {
    put(chipKind('tool').group, _chip(r.kind, r.label, '',
      () => unpinRef(r), { pinned: true, onPin: () => unpinRef(r, { keep: true }) }), `${r.kind}:${r.id}`);
  });
  _refs.forEach((r) => {
    put(chipKind(r.kind).group, _chip(r.kind, r.label, '', () => {
      _refs = _refs.filter(x => !(x.kind === r.kind && x.id === r.id));
      renderStrip();
    }, { onPin: () => pinRef(r) }), `${r.kind}:${r.id}`);
  });
  items.sort((a, b) => (a.group - b.group) || (a.at - b.at));
  const out = [];
  let prev = null;
  for (const { el } of items) {
    if (el.dataset.scope === 'chat' && prev?.dataset.scope !== 'chat') {
      const tag = document.createElement('span');
      tag.className = 'context-ref-scope';
      tag.setAttribute('aria-hidden', 'true');
      tag.title = 'Kept for this chat: offered with every message';
      tag.innerHTML = PIN_SVG + '<span class="context-ref-scope-text">For this chat</span>';
      out.push(tag);
    }
    if (prev && prev.dataset.kind === el.dataset.kind) el.classList.add('context-ref-repeat');
    out.push(el);
    prev = el;
  }
  const sig = out.map(el => el.outerHTML).join('');
  if (strip._chipSig === sig && strip.childElementCount === out.length) return;
  strip._chipSig = sig;
  strip.replaceChildren(...out);
}


const _same = (a, b) => a.kind === b.kind && a.id === b.id;
function _isPinned(ref) { return _pins.some(p => _same(p, ref)); }
function _sid() { return window.sessionModule?.getCurrentSessionId?.() || ''; }

export function getPins() { return _pins.map(r => ({ ...r })); }

/** Load open chat's pins (no-op if unchanged). */
export async function loadPins({ force = false } = {}) {
  const sid = _sid();
  if (!force && sid === _pinSid) return;
  _pinSid = sid;
  _pins = [];
  for (const fn of _chatListeners) { try { fn(sid); } catch (_) { /* listener error */ } }
  renderStrip();
  if (!sid) return;
  try {
    const res = await fetch('/api/refs/pins?session_id=' + encodeURIComponent(sid), { credentials: 'same-origin' });
    if (res.ok && _pinSid === sid) {
      _pins = (await res.json()).pins || [];
      _refs = _refs.filter(r => !_isPinned(r));
      renderStrip();
    }
  } catch (_) { /* offline: no pins shown */ }
}

async function _savePins(next) {
  const sid = _sid();
  if (!sid) { showToast('Pins belong to a chat: send a message first.'); return false; }
  const before = _pins;
  _pinSid = sid;
  _pins = next;
  renderStrip();
  try {
    const out = await apiJson('/api/refs/pins', { method: 'PUT', body: { session_id: sid, pins: next } });
    if (_pinSid === sid) _pins = out.pins || [];
  } catch (_) {
    if (_pinSid === sid) _pins = before;
    showToast('Could not save the pin.');
    renderStrip();
    return false;
  }
  renderStrip();
  return true;
}

/** Pin ref to open chat; leaves next-message list. */
export async function pinRef(ref) {
  if (!ref || _isPinned(ref)) return false;
  const ok = await _savePins([..._pins, { kind: ref.kind, id: ref.id, label: ref.label }]);
  if (ok) { _refs = _refs.filter(r => !_same(r, ref)); renderStrip(); }
  return ok;
}

/** Unpin ref; `keep` keeps it on next message. */
export async function unpinRef(ref, { keep = false } = {}) {
  if (!ref || !_isPinned(ref)) return false;
  const ok = await _savePins(_pins.filter(p => !_same(p, ref)));
  if (ok && keep) addRef(ref);
  return ok;
}

export function initContextRefs(field, mentionsModule) {
  if (!field || field._contextRefsWired) return;
  field._contextRefsWired = true;
  _field = field;
  _mentions = mentionsModule || null;
  field.addEventListener('input', () => renderStrip());
  _initSymbols(field);
  const history = document.getElementById('chat-history');
  if (history && typeof MutationObserver === 'function') {
    new MutationObserver(() => { loadPins(); }).observe(history, { childList: true });
  }
  field.addEventListener('focus', () => { loadPins(); });
  renderStrip();
  loadPins();
}

// ── typed symbols: "#" wiki pages/tasks/docs, "+" files, "~" chats ───

const SYMBOLS = { '#': ['note', 'todo', 'doc'], '+': ['file'], '~': ['chat'] };
const SYMBOL_POPUP_ID = 'context-ref-symbol-autocomplete';
const SYMBOL_TRIGGER = /(^|\s)([#+~])([^\s#+~]{1,40})$/;
const SYMBOL_MAX = 12;

async function _symbolSearch(symbol, q) {
  const lists = await Promise.all(SYMBOLS[symbol].map(kind => _search(kind, q)));
  const out = [];
  for (let i = 0; out.length < SYMBOL_MAX && lists.some(l => i < (l.items || []).length); i++) {
    for (const l of lists) {
      const it = (l.items || [])[i];
      if (it && out.length < SYMBOL_MAX) out.push(it);
    }
  }
  return out;
}

function _initSymbols(field) {
  let armed = null;

  field.addEventListener('input', (e) => {
    // Only typed symbol arms; never paste/drop/recall.
    if (e.inputType === 'insertText' && e.data?.length === 1 && Object.hasOwn(SYMBOLS, e.data)
        && field.selectionStart != null) {
      armed = { pos: field.selectionStart - 1, symbol: e.data };
    } else if (e.inputType && e.inputType !== 'insertText' && !e.inputType.startsWith('delete')) {
      armed = null;
    }
    if (!field.value) armed = null;
  });

  attachTriggerPopup(field, {
    id: SYMBOL_POPUP_ID,
    label: 'Attach',
    debounce: 120,
    match: (f) => {
      const pos = f.selectionStart;
      if (!armed || pos == null || pos !== f.selectionEnd) return null;
      const m = f.value.slice(0, pos).match(SYMBOL_TRIGGER);
      if (!m) return null;
      const start = pos - m[3].length - 1;
      if (start !== armed.pos || m[2] !== armed.symbol) return null;
      return { start, end: pos, symbol: m[2], query: m[3] };
    },
    search: (m) => _symbolSearch(m.symbol, m.query),
    row: (it) => ({ token: it.label, help: [KIND_NAME[it.kind] || it.kind, it.detail || ''].filter(Boolean).join(' · ') }),
    empty: (m) => `Nothing found for ${m.symbol}${m.query}`,
    onDismiss: () => { armed = null; },
    pick: (it, m) => {
      const value = field.value;
      let start = m.start;
      let end = m.end;
      if (value[end] === ' ' && (start === 0 || value[start - 1] === ' ')) end += 1;
      else if (start > 0 && value[start - 1] === ' ' && end === value.length) start -= 1;
      armed = null;
      field.value = value.slice(0, start) + value.slice(end);
      field.dispatchEvent(new Event('input', { bubbles: true }));
      field.focus();
      field.setSelectionRange(start, start);
      addRef(it);
    },
  });
}


async function _search(kind, q) {
  const params = new URLSearchParams({ kind, q });
  if (kind === 'file') {
    try {
      const ws = (Storage.KEYS && Storage.get(Storage.KEYS.WORKSPACE, '')) || '';
      if (ws) params.set('workspace', ws);
    } catch (_) { /* no stored workspace */ }
    const sid = window.sessionModule?.getCurrentSessionId?.() || '';
    if (sid) params.set('session_id', sid);
  } else if (kind === 'format') {
    const sid = window.sessionModule?.getCurrentSessionId?.() || '';
    if (sid) params.set('session_id', sid);
  }
  try {
    const res = await fetch('/api/refs/search?' + params, { credentials: 'same-origin' });
    if (!res.ok) return { items: [], error: res.status === 403 ? 'Files need an admin account.' : 'Search failed.' };
    return await res.json();
  } catch (_) {
    return { items: [], error: 'Search failed.' };
  }
}

/** Open /attach dialog on `kind` (default wiki pages) with `query`. */
export function openPicker(kind = 'note', query = '') {
  const dlg = styledDialog({
    id: 'context-ref-picker', title: 'Attach to message', titleId: 'context-ref-title', className: 'context-ref-box',
    body: '<div class="context-ref-tabs" role="tablist"></div>'
      + '<input type="text" class="styled-prompt-input context-ref-query" autocomplete="off" />'
      + '<div class="context-ref-note"></div>'
      + '<div class="context-ref-results" role="listbox"></div>',
    buttons: [{ label: 'Done', value: null, className: 'context-ref-done' }],
    focus: '.context-ref-query',
    onClose: () => { clearTimeout(timer); _field?.focus(); },
  });
  const { overlay } = dlg;
  const tabs = overlay.querySelector('.context-ref-tabs');
  const input = overlay.querySelector('.context-ref-query');
  const note = overlay.querySelector('.context-ref-note');
  const list = overlay.querySelector('.context-ref-results');
  let current = kindOf(kind) || 'note';
  let items = [];
  let sel = 0;
  let seq = 0;
  let timer = null;

  const isPicked = (it) => _refs.some(r => r.kind === it.kind && r.id === it.id) || _isPinned(it);
  const drawTabs = () => {
    tabs.innerHTML = KINDS.map(k => `<button type="button" role="tab" data-kind="${k.kind}" aria-selected="${k.kind === current}"`
      + ` class="confirm-btn ${k.kind === current ? 'confirm-btn-primary' : 'confirm-btn-secondary'}">${_esc(k.label)}</button>`).join('');
  };
  const drawList = () => {
    if (current === 'url') {
      list.innerHTML = '';
      return;
    }
    if (!items.length) {
      list.innerHTML = '<div class="slash-ac-empty">Nothing found</div>';
      return;
    }
    list.innerHTML = items.map((it, i) => `<div class="slash-ac-row${i === sel ? ' slash-ac-row-sel' : ''}" role="option"`
      + ` aria-selected="${isPicked(it)}" data-idx="${i}"><span class="slash-ac-token">${isPicked(it) ? '&#10003; ' : ''}${_esc(it.label)}</span>`
      + `<span class="slash-ac-help">${_esc(it.detail || '')}</span></div>`).join('');
    list.querySelector('.slash-ac-row-sel')?.scrollIntoView({ block: 'nearest' });
  };
  const refresh = () => {
    clearTimeout(timer);
    note.textContent = '';
    if (current === 'url') {
      input.placeholder = 'https://… then Enter';
      items = [];
      drawList();
      return;
    }
    input.placeholder = 'Search…';
    const mine = ++seq;
    timer = setTimeout(async () => {
      const data = await _search(current, input.value.trim());
      if (mine !== seq) return;
      items = data.items || [];
      sel = 0;
      if (data.error) note.textContent = data.error;
      else if (current === 'file') note.textContent = data.workspace ? `In ${data.workspace}` : 'No workspace set for this chat (/workspace).';
      drawList();
    }, 150);
  };
  const toggle = (it) => {
    if (!it) return;
    if (_isPinned(it)) { unpinRef(it).then(() => drawList()); return; }
    if (isPicked(it)) _refs = _refs.filter(r => !(r.kind === it.kind && r.id === it.id));
    else addRef(it, { quiet: true });
    renderStrip();
    drawList();
  };
  const addUrl = () => {
    const url = input.value.trim();
    if (!/^https?:\/\/\S+$/i.test(url)) { note.textContent = 'Enter a full http(s) address.'; return; }
    addRef({ kind: 'url', id: url, label: url.replace(/^https?:\/\//i, '').slice(0, 80) });
    input.value = '';
    note.textContent = 'Added.';
  };

  const onClick = (e) => {
    const tab = e.target.closest('.context-ref-tabs button');
    if (tab) { current = tab.dataset.kind; input.value = ''; drawTabs(); refresh(); input.focus(); return; }
    const row = e.target.closest('.slash-ac-row');
    if (row) { sel = Number(row.dataset.idx); toggle(items[sel]); }
  };
  const onKey = (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      if (current === 'url') addUrl();
      else toggle(items[sel]);
      return;
    }
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && items.length) {
      e.preventDefault();
      sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
      drawList();
    }
  };

  input.value = query || '';
  drawTabs();
  overlay.addEventListener('click', onClick);
  input.addEventListener('input', refresh);
  input.addEventListener('keydown', onKey);
  refresh();
}

/** Read-only ref cards for sent message. */
export function buildRefCards(refs) {
  const wrap = document.createElement('div');
  wrap.className = 'attach-cards context-ref-cards';
  for (const r of refs || []) {
    const card = document.createElement('div');
    card.className = 'attach-card context-ref-card';
    card.dataset.kind = r.kind;
    const summary = `${KIND_NAME[r.kind]}: ${r.label || r.id}`;
    card.title = summary;
    card.setAttribute('role', 'group');
    card.setAttribute('aria-label', summary);
    const name = document.createElement('span');
    name.className = 'context-ref-name';
    name.textContent = r.label || r.id;
    card.append(kindHead(r.kind), name);
    wrap.appendChild(card);
  }
  return wrap;
}

export default {
  KINDS, kindOf, getRefs, takeRefs, restoreRefs, addRef, renderStrip, initContextRefs, openPicker, buildRefCards,
  getPins, loadPins, pinRef, unpinRef, registerStripChips,
};
