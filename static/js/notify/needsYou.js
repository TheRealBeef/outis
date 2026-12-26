import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { errorState, emptyState } from '../ui/widgets/panelStates.js';
import { createLoadingRow } from '../ui/widgets/spinner.js';
import { renderNotes, inboxShown, unseenNotifications, missedActions, placeInbox, inboxScroll } from './inboxTabs.js';
import { keepFocus } from '../ui/widgets/toastCenter.js';
import { FEED_EVENT } from './feed.js';
import { laterButton, dismissButton, applyButton, wake as wakeDecision, backLabel } from './decisionRow.js';
import { seenApi, newSinceBar, seenMarkHtml, diffBlock } from '../ui/widgets/newSince.js';
import { questionCard, questionGroup } from '../entities/questions.js';
import { answeredView, answeredRow } from './answered.js';
import { holdRedraw } from '../projects/questions.js';
import { renderQuestionCard, updateQuestionCard, openAbout } from '../questions/card.js';
import { watch as liveWatch } from '../ui/live.js';
import { connected as liveConnected, covers as liveCovers } from '../ui/live.js';
import tabs from '../ui/boot/tabs.js';
import { icon } from '../ui/widgets/icons.js';
import { el } from '../ui/widgets/dom.js';
import { safeUrl, WEB } from '../ui/widgets/safeUrl.js';
import { setWindowBadge } from '../ui/window/windowBadges.js';
import * as RC from '../projects/runControl.js';
import { heldCallFields } from '../ui/widgets/callFields.js';

const API = '/api/needs-you';
const POLL_MS = 60000;
const DEBOUNCE_MS = 800;
const HELD_ARGS_LINE_CHARS = 160;

const TARGET_KEY = {
  entities: 'entities', automations: 'automations', chats: 'chats', memory: 'memory', projects: 'projects',
  research: 'research', tasks: 'tasks', email: 'email', lookout: 'lookout',
  library: 'library', vault: 'vault', trust: 'trust', skills: 'skills',
};
const SEEN_LIST = 'needs_you';
const BADGE_SOURCE = 'needs-you';

const INBOX_BTN = 'top-inbox';

let _data = { total: 0, sources: [], later: [], seen: null };
let _view = 'now';
let _answeredEl = null;
let _debounce = null;
let _inflight = null;
let _pop = null;
let _popUnreg = null;
let _winLive = null;
let _started = false;
let _loaded = false;
let _failed = false;

function _fmt(n) { return n > 99 ? '99+' : String(n); }


export async function refresh() {
  if (_inflight) return _inflight;
  _inflight = (async () => {
    try {
      const res = await fetch(API, { credentials: 'same-origin' });
      if (!res.ok) { _failed = true; if (_pop) _renderPopover(); _announce(); return _data; }
      const data = await res.json();
      if (data && Array.isArray(data.sources)) {
        const same = _loaded && !_failed && JSON.stringify(data) === JSON.stringify(_data);
        _data = data;
        _loaded = true;
        _failed = false;
        if (!same) _render();
      }
    } catch (_) {
      _failed = true;
      if (_pop) _renderPopover();
      _announce();
    }
    return _data;
  })();
  try { return await _inflight; } finally { _inflight = null; }
}

function _refreshSoon() {
  clearTimeout(_debounce);
  _debounce = setTimeout(refresh, DEBOUNCE_MS);
}

export function getState() { return _data; }
export function loadStatus() { return { loaded: _loaded, failed: _failed }; }
function _announce() {
  try { window.dispatchEvent(new CustomEvent('outis:needs-you-state', { detail: { loaded: _loaded, failed: _failed } })); } catch (_) {}
}


const _badged = new Set();

function _renderBadges() {
  const per = {};
  for (const s of _data.sources) {
    const key = TARGET_KEY[s.target];
    if (!s.count || !key) continue;
    const t = per[key] || (per[key] = { count: 0, parts: [] });
    t.count += s.count;
    t.parts.push(`${s.label}: ${s.count}`);
  }
  for (const key of new Set([..._badged, ...Object.keys(per)])) {
    const t = per[key];
    setWindowBadge(key, t ? { count: t.count, title: t.parts.join(', ') } : null, BADGE_SOURCE);
    if (t) _badged.add(key); else _badged.delete(key);
  }
}

function _render() {
  _renderBadges();
  _renderInbox();
  if (_pop) _renderPopover();
  _announce();
}

function _setBadge(host, kind, count, label) {
  let badge = host.querySelector(':scope > .needs-you-badge:not(.window-badge)');
  if (!count) { badge?.remove(); return; }
  if (!badge) {
    badge = el('span', `needs-you-badge needs-you-badge-${kind}`);
    badge.setAttribute('aria-hidden', 'true');
    host.appendChild(badge);
  }
  badge.textContent = _fmt(count);
  badge.title = label;
}

/** One inbox button: the number counts decisions; unread notifications (or a missed toast of your own) add a dot. */
function _renderInbox() {
  const total = _data.total || 0;
  const unread = unseenNotifications();
  const missed = missedActions();
  const parts = [];
  if (total) parts.push(`${total} waiting on you`);
  if (unread) parts.push(`${unread} unread notification${unread === 1 ? '' : 's'}`);
  if (missed) parts.push(`${missed} missed message${missed === 1 ? '' : 's'}`);
  const label = parts.length ? `Inbox: ${parts.join(', ')}` : 'Inbox';
  const btn = document.getElementById(INBOX_BTN);
  if (btn) {
    btn.title = label;
    btn.setAttribute('aria-label', label);
    btn.classList.toggle('needs-you-has', !!total);
    _setBadge(btn, 'rail', total, label);
    if (unread || missed) btn.dataset.railDot = 'new'; else delete btn.dataset.railDot;
  }
}


export function closePopover() {
  if (!_pop) return;
  _pop.remove();
  _pop = null;
  inboxShown(false);
  if (_popUnreg) { _popUnreg(); _popUnreg = null; }
  document.removeEventListener('mousedown', _outside, true);
  document.removeEventListener('touchstart', _outside, true);
  document.getElementById(INBOX_BTN)?.setAttribute('aria-expanded', 'false');
}
let _anchor = null;

function _outside(e) {
  if (!_pop || _pop.contains(e.target)) return;
  if (e.target.closest && e.target.closest(`#${INBOX_BTN}, #toast`)) return;
  closePopover();
}

/** Needs you open on Answered (answer_intake records, the Answered notice). */
export function openAnswered() {
  _view = 'answered';
  if (_pop) { _renderPopover(); return; }
  openPopover(document.getElementById(INBOX_BTN));
}

export function togglePopover(anchor) {
  if (_pop) { closePopover(); return; }
  openPopover(anchor);
}

/** Open the inbox; `section: 'notes'` starts at Notifications. */
export function openPopover(anchor, { section } = {}) {
  closePopover();
  _anchor = anchor;
  _pop = el('div', 'needs-you-pop');
  _pop.id = 'needs-you-pop';
  _pop.setAttribute('role', 'dialog');
  _pop.setAttribute('aria-label', 'Inbox');
  document.body.appendChild(_pop);
  inboxShown(true);
  _renderPopover();
  _place(anchor);
  if (section === 'notes') {
    const body = _pop.querySelector('.needs-you-pop-body');
    const notes = body?.querySelector('[data-section="notes"]');
    if (body && notes) body.scrollTop = notes.offsetTop - body.offsetTop;
  }
  anchor?.setAttribute('aria-expanded', 'true');
  _popUnreg = registerEscapeLayer(() => { _popUnreg = null; closePopover(); }, () => !!_pop);
  document.addEventListener('mousedown', _outside, true);
  document.addEventListener('touchstart', _outside, true);
  refresh();
  _pop.tabIndex = -1;
  _pop.focus({ preventScroll: true });
}

function _place(anchor) {
  placeInbox(_pop, anchor);
}

function _typedAnswers(root) {
  const out = {};
  root?.querySelectorAll('.entity-q').forEach(c => { const v = c.querySelector('.entity-q-input')?.value; if (v) out[c.dataset.questionId] = v; });
  if (root?.contains(document.activeElement)) out[''] = document.activeElement.closest('.entity-q')?.dataset.questionId || '';
  return out;
}
function _restoreAnswers(root, typed) {
  root?.querySelectorAll('.entity-q').forEach(c => {
    const f = c.querySelector('.entity-q-input');
    if (f && typed[c.dataset.questionId]) f.value = typed[c.dataset.questionId];
    if (f && typed[''] && typed[''] === c.dataset.questionId) f.focus({ preventScroll: true });
  });
}
/** Question cards (src/questions/), the same element as in the asking chat, kept per surface (`cache`) across
 * redraws so what is typed stays. Each under its where-line (project or chat). In the inbox (`needs`) the box is
 * a decision row: New / Changed mark and Decide later. */
const _qCaches = new Map();
export function questionEls(items, cache = 'needs') {
  if (!_qCaches.has(cache)) _qCaches.set(cache, new Map());
  const kept = _qCaches.get(cache);
  const seen = new Set();
  const out = [];
  for (const it of items || []) {
    const c = it.question;
    if (!c?.id) continue;
    seen.add(c.id);
    let box = kept.get(c.id);
    if (box) updateQuestionCard(box.querySelector('.qcard'), c);
    else {
      box = el('div', 'needs-you-q');
      box.appendChild(el('div', 'needs-you-item-detail needs-you-q-where', it.detail || ''));
      box.appendChild(renderQuestionCard(c, {
        surface: 'needs',
        onSettled: () => refresh(),
        toast: (t) => { try { window.uiModule?.showToast?.(t); } catch (_) {} },
        onOpen: (path, kind) => { closePopover(); openAbout(path, kind); },
      }));
      kept.set(c.id, box);
    }
    box.querySelector('.needs-you-q-where').textContent = it.detail || '';
    if (cache === 'needs') _decisionBox(box, it, 'questions');
    out.push(box);
  }
  for (const id of [...kept.keys()]) if (!seen.has(id)) kept.delete(id);
  return out;
}

export function entityQuestionCard(q, source, opts = {}) {
  return questionCard(q, { ...opts, onOpen: (link) => { closePopover(); openItem(link, source); }, onDone: () => _refreshSoon() });
}


const _openDiffs = new Set();

function _markOpened(it) {
  if (it?.seen_state && it.key) seenApi.mark(SEEN_LIST, it.key).catch(() => {});
}

/** New dot / "Changed" + folded "What changed" line for an item; null when neither. */
function _seenLine(it) {
  if (!it?.seen_state) return null;
  const line = el('div', 'needs-you-seen');
  line.innerHTML = seenMarkHtml(it.seen_state);
  const diff = it.seen_state === 'changed'
    ? diffBlock(it.seen_diff, { labels: { title: 'Title', detail: 'Detail' }, open: _openDiffs.has(it.key) }) : null;
  if (diff) {
    diff.addEventListener('toggle', () => { if (diff.open) _openDiffs.add(it.key); else _openDiffs.delete(it.key); });
    line.appendChild(diff);
  }
  return line;
}

/** Card box as a decision row: data attributes, seen line on top, Decide later + Dismiss (sources with one)
 * at the foot. Every inline card goes through here, so no Needs-you card is left without a way off the list. */
function _decisionBox(box, it, source) {
  box.dataset.decisionRow = '';
  box.dataset.key = it.key || `${source}:${it.id}`;
  box.querySelector(':scope > .needs-you-seen')?.remove();
  const line = _seenLine(it);
  if (line) box.prepend(line);
  let foot = box.querySelector(':scope > .needs-you-card-foot');
  if (it.snooze === false && !it.dismissable) { foot?.remove(); return box; }
  if (!foot) {
    foot = el('div', 'needs-you-card-foot');
    if (it.snooze !== false) foot.appendChild(laterButton({ source, id: it.id, title: it.title || '' }));
    if (it.dismissable) foot.appendChild(dismissButton({ source, id: it.id, title: it.title || '', restorable: !!it.restorable }));
    box.appendChild(foot);
  }
  return box;
}

/** Link row: open, New dot, Decide later (icon), Dismiss where the source has one; `lines` and an Apply below it. */
function _linkRow(s, it) {
  const entry = el('div', 'needs-you-entry');
  entry.dataset.decisionRow = '';
  entry.dataset.key = it.key || `${s.key}:${it.id}`;
  const row = el('div', 'needs-you-item-row');
  const btn = el('button', 'needs-you-item');
  btn.type = 'button';
  btn.dataset.source = s.key;
  const title = el('span', 'needs-you-item-title');
  if (it.seen_state === 'new') title.insertAdjacentHTML('afterbegin', seenMarkHtml('new'));
  title.appendChild(document.createTextNode(it.title || 'Item'));
  btn.appendChild(title);
  if (it.detail) btn.appendChild(el('span', 'needs-you-item-detail', it.detail));
  btn.addEventListener('click', () => {
    _markOpened(it);
    closePopover(); openItem(it.link, s.key);
  });
  row.appendChild(btn);
  if (it.snooze !== false && it.id != null) row.appendChild(laterButton({ source: s.key, id: it.id, title: it.title, compact: true, rowSel: '.needs-you-entry' }));
  if (it.dismissable && !it.appliable) {
    row.appendChild(dismissButton({ source: s.key, id: it.id, title: it.title, restorable: !!it.restorable,
      compact: true, rowSel: '.needs-you-entry' }));
  }
  entry.appendChild(row);
  if (it.lines?.length) {
    const box = el('div', 'needs-you-lines');
    for (const line of it.lines) box.appendChild(el('span', 'needs-you-item-detail', line));
    entry.appendChild(box);
  }
  if (it.appliable) {
    const box = el('div', 'needs-you-run-control');
    box.appendChild(applyButton({ source: s.key, id: it.id, title: it.title, restorable: !!it.restorable, rowSel: '.needs-you-entry' }));
    if (it.dismissable) {
      box.appendChild(dismissButton({ source: s.key, id: it.id, title: it.title, restorable: !!it.restorable, rowSel: '.needs-you-entry' }));
    }
    entry.appendChild(box);
  }
  if (it.seen_state === 'changed') {
    const line = _seenLine(it);
    if (line) entry.appendChild(line);
  }
  return entry;
}

/** Later row: title opens it; "Back <time>"; Bring back. */
function _laterRow(l) {
  const entry = el('div', 'needs-you-entry needs-you-later');
  entry.dataset.decisionRow = '';
  entry.dataset.key = l.key || `${l.source}:${l.id}`;
  const row = el('div', 'needs-you-item-row');
  const btn = el('button', 'needs-you-item');
  btn.type = 'button';
  btn.dataset.source = l.source;
  btn.appendChild(el('span', 'needs-you-item-title', l.title || 'Item'));
  btn.appendChild(el('span', 'needs-you-item-detail decision-later-line',
    [l.label, l.until ? `Back ${backLabel(l.until)}` : ''].filter(Boolean).join(' · ')));
  btn.addEventListener('click', () => { closePopover(); openItem(l.link, l.source); });
  const back = el('button', 'memory-toolbar-btn decision-wake', 'Bring back');
  back.type = 'button';
  back.setAttribute('aria-label', `Bring back ${l.title || 'item'}`);
  back.addEventListener('click', async (e) => {
    e.stopPropagation();
    back.disabled = true;
    try {
      await wakeDecision(l.source, l.id);
      entry.remove();
      refresh();
    } catch (err) {
      back.disabled = false;
      try { window.uiModule?.showError?.(err?.message || 'Could not bring it back'); } catch (_) {}
    }
  });
  row.append(btn, back);
  entry.appendChild(row);
  return entry;
}

function _chips() {
  const later = (_data.later || []).length;
  const needAnswers = (_data.sources || []).find(s => s.key === 'knowledge_answers')?.count || 0;
  const bar = el('div', 'automations-chips needs-you-chips');
  bar.setAttribute('role', 'group');
  bar.setAttribute('aria-label', 'Show');
  const chips = [['now', 'Now', _data.total || 0]];
  if (later || _view === 'later') chips.push(['later', 'Later', later]);
  chips.push(['answered', 'Answered', needAnswers]);
  for (const [key, label, n] of chips) {
    const b = el('button', `memory-cat-chip${_view === key ? ' active' : ''}`, label);
    if (!(key === 'answered' && !n)) b.append(' ', el('span', 'memory-count', String(n)));
    b.type = 'button';
    b.dataset.view = key;
    b.setAttribute('aria-pressed', String(_view === key));
    b.addEventListener('click', (e) => {
      e.stopPropagation();
      if (_view === key) return;
      _view = key;
      _renderPopover();
      _pop?.querySelector(`.needs-you-chips [data-view="${key}"]`)?.focus({ preventScroll: true });
    });
    bar.appendChild(b);
  }
  return bar;
}

function _renderPopover() {
  if (!_pop) return;
  if (holdRedraw(_pop.querySelector('.needs-you-pop-body'), { only: true })) return;
  const typed = _typedAnswers(_pop);
  const refocus = keepFocus(_pop);
  const scroll = inboxScroll(_pop);
  const foldOpen = _pop.querySelector('.toast-bell-fold')?.open;
  _pop.textContent = '';
  const head = el('div', 'needs-you-pop-head');
  head.appendChild(el('span', 'needs-you-pop-title', 'Inbox'));
  const close = el('button', 'needs-you-pop-close');
  close.type = 'button';
  close.setAttribute('aria-label', 'Close');
  close.innerHTML = icon('x', { size: 12 });
  close.addEventListener('click', closePopover);
  head.appendChild(close);
  _pop.appendChild(head);
  const body = el('div', 'needs-you-pop-body');
  body.appendChild(_needsSection());
  renderNotes(body, { close: closePopover, wasOpen: foldOpen });
  _pop.appendChild(body);
  body.scrollTop = scroll;
  refocus();
  _restoreAnswers(_pop, typed);
}

/** Redraw the open inbox (feed / own toasts changed). */
export function rerender() { if (_pop) _renderPopover(); }

function _needsSection() {
  const box = el('section', 'inbox-section inbox-needs');
  box.dataset.section = 'needs';
  box.setAttribute('aria-label', 'Needs you');
  const head = el('div', 'needs-you-group-head inbox-section-head');
  head.appendChild(el('span', null, 'Needs you'));
  if (_data.total) head.appendChild(el('span', 'needs-you-group-count', _fmt(_data.total)));
  box.appendChild(head);
  if (_view === 'later' && !(_data.later || []).length) _view = 'now';
  if (_loaded) {
    const sub = el('div', 'needs-you-sub');
    const seen = _data.seen || {};
    if (_view === 'now') {
      sub.appendChild(newSinceBar(SEEN_LIST, { count: seen.count || 0, since: seen.since ?? null,
        onMarkAll: () => refresh(), onUndone: () => refresh() }));
    }
    sub.appendChild(_chips());
    box.appendChild(sub);
  }
  if (_view === 'answered') {
    if (!_answeredEl?.isConnected) _answeredEl = answeredView();
    box.appendChild(_answeredEl);
    return box;
  }
  if (_view === 'later') {
    for (const l of _data.later || []) box.appendChild(_laterRow(l));
    return box;
  }
  const live = _data.sources.filter(s => s.count);
  if (!live.length && !_loaded && _failed) {
    box.appendChild(errorState({ text: "Couldn't check what is waiting on you.", onRetry: () => { _failed = false; _renderPopover(); refresh(); } }));
  } else if (!live.length && !_loaded) {
    box.appendChild(createLoadingRow('Checking…'));
  } else if (!live.length) box.appendChild(emptyState({ text: 'Nothing is waiting on you.', compact: true, className: 'needs-you-empty' }));
  for (const s of live) {
    const group = el('div', 'needs-you-group');
    group.dataset.source = s.key;
    const gh = el('div', 'needs-you-group-head');
    gh.appendChild(el('span', null, s.label));
    gh.appendChild(el('span', 'needs-you-group-count', s.count));
    group.appendChild(gh);
    if (s.key === 'questions') group.append(...questionEls(s.items, 'needs'));
    for (const it of (s.key === 'questions' ? [] : s.items || [])) {
      if (s.key === 'knowledge_answers' && it.answer) {
        group.appendChild(_decisionBox(answeredRow(it.answer, { onChange: () => _refreshSoon(), dismiss: false }), it, s.key));
        continue;
      }
      if ((s.key === 'entity_questions' || s.key === 'item_questions') && Array.isArray(it.questions)) {
        group.appendChild(questionGroup(it, { onOpen: (link) => { closePopover(); openItem(link, s.key); }, onDone: () => _refreshSoon() }));
        continue;
      }
      if ((s.key === 'entity_questions' || s.key === 'item_questions') && it.question) {
        const card = entityQuestionCard(it.question, s.key);
        const line = _seenLine(it);
        if (line) card.prepend(line);
        group.appendChild(card);
        continue;
      }
      if (s.key === 'lead_questions' && it.control) { group.appendChild(_runRow(it)); continue; }
      if (s.key === 'mcp_held' && it.mcp_held?.where === 'outis') { group.appendChild(_mcpHeldRow(s, it)); continue; }
      group.appendChild(_linkRow(s, it));
    }
    const more = s.count - (s.items || []).reduce((n, i) => n + (Number(i.weight) || 1), 0);
    if (more > 0) group.appendChild(el('div', 'needs-you-more', `and ${more} more`));
    box.appendChild(group);
  }
  return box;
}

function _runRow(it) {
  const row = el('div', 'needs-you-item-row needs-you-run');
  row.dataset.decisionRow = '';
  row.dataset.key = it.key || `lead_questions:${it.id}`;
  const open = el('button', 'needs-you-item');
  open.type = 'button';
  open.appendChild(el('span', 'needs-you-item-title', it.detail || 'Project lead'));
  open.addEventListener('click', () => { _markOpened(it); closePopover(); openItem(it.link, 'lead_questions'); });
  const box = el('div', 'needs-you-run-control');
  box.innerHTML = RC.controlHtml(it.control, { stop: false, detail: true, run: it.run_id || it.link?.run_id || '' });
  box.addEventListener('click', (e) => RC.onClick(e, box, { pid: it.project_id || it.link?.project_id, rid: it.run_id || it.link?.run_id,
    onView: () => _refreshSoon(),
    openOverview: (tab) => { closePopover(); openItem({ ...it.link, tab: tab === 'review' ? 'review' : 'lead' }, 'lead_questions'); } }));
  row.append(open, box);
  if (it.snooze !== false && it.id != null) row.appendChild(laterButton({ source: 'lead_questions', id: it.id, title: it.title || it.detail, compact: true }));
  return row;
}

function _mcpHeldRow(s, it) {
  const entry = _linkRow(s, it);
  entry.appendChild(_heldArgs(it.mcp_held?.args));
  const box = el('div', 'needs-you-run-control');
  const answer = async (verb, btn) => {
    box.querySelectorAll('button').forEach(b => { b.disabled = true; });
    try {
      const r = await fetch(`/api/mcp/held/${encodeURIComponent(it.id)}/${verb}`, { method: 'POST', credentials: 'same-origin' });
      const data = await r.json().catch(() => ({}));
      if (!r.ok || data.ok === false) throw new Error(data.error || data.detail || `HTTP ${r.status}`);
      btn.textContent = verb === 'approve' ? 'Ran' : 'Dropped';
    } catch (err) {
      box.querySelectorAll('button').forEach(b => { b.disabled = false; });
      box.appendChild(el('span', 'needs-you-item-detail', `Not done: ${err.message || err}`));
      return;
    }
    _refreshSoon();
  };
  for (const [verb, label] of [['approve', 'Yes, run it'], ['deny', 'No']]) {
    const b = el('button', 'btn btn-sm', label);
    b.type = 'button';
    b.addEventListener('click', () => answer(verb, b));
    box.appendChild(b);
  }
  entry.appendChild(box);
  return entry;
}

// What Yes would send: one clipped line + every argument (textContent only).
function _heldArgs(args) {
  const obj = args && typeof args === 'object' && !Array.isArray(args) ? args : {};
  const fields = heldCallFields(JSON.stringify(obj)) || [];
  const wrap = el('div', 'needs-you-held-args');
  if (!fields.length) {
    wrap.appendChild(el('span', 'needs-you-item-detail', 'No arguments'));
    return wrap;
  }
  const line = fields.map(f => `${f.label}: ${String(f.value).replace(/\s+/g, ' ')}`).join(' · ');
  wrap.appendChild(el('span', 'needs-you-item-detail', line.length > HELD_ARGS_LINE_CHARS
    ? `${line.slice(0, HELD_ARGS_LINE_CHARS - 1).trimEnd()}…` : line));
  const all = el('details', 'helper-approval-details');
  all.appendChild(el('summary', '', 'All arguments'));
  all.appendChild(el('pre', 'helper-approval-code', JSON.stringify(obj, null, 2)));
  wrap.appendChild(all);
  return wrap;
}


export async function openItem(link, source) {
  if (!link) return;
  if (link.kind === 'knowledge_answers') { openAnswered(); return; }
  if (link.kind === 'url') {
    const href = safeUrl(link.url, { allow: WEB });
    if (href) window.open(href, '_blank', 'noopener,noreferrer');
    return;
  }
  if (link.kind === 'notification') {
    const feed = await import('./feed.js');
    if (link.id != null) feed.markRead([Number(link.id)]).catch(() => {});
    await feed.openEntry({ url: link.url || '', automation_id: link.automation_id || '' }).catch((e) => console.warn('needs-you: could not open', e));
    _refreshSoon();
    return;
  }
  try {
    if (link.kind === 'chat' && link.session_id) {
      const m = await import('../chat/sessions.js');
      await m.selectSession(link.session_id);
    } else if (link.kind === 'automation') {
      const m = await import('../automations/index.js?v=20261027b9');
      await m.openAutomations(link.automation_id || undefined);
    } else if (link.kind === 'automation_run' && link.automation_id) {
      const m = await import('../automations/index.js?v=20261027b9');
      await m.openAutomations(link.automation_id, { runId: link.run_id });
    } else if (link.kind === 'memory' && link.id) {
      const m = await import('../memory/index.js');
      await m.openMemory(link.id);
    } else if (link.kind === 'memory_conflicts') {
      const m = await import('../memory/index.js');
      await m.openMemoryConflicts();
    } else if (link.kind === 'review') {
      const m = await import('../agent/reviewUpdates.js?v=20261027b9');
      await m.openReviewUpdates(link.object_type || 'automations');
    } else if (link.kind === 'entities_new' || link.kind === 'entity_questions') {
      const m = await import('../entities/index.js?v=20261027b9');
      await m.openEntities(link.kind === 'entity_questions'
        ? { view: 'questions', ...(link.entity_id ? { entity: link.entity_id } : {}) } : { view: 'new' });
    } else if (link.kind === 'research' && link.project_id) {
      const m = await import('../research/panel.js?v=20261027b9');
      m.openProject(link.project_id);
    } else if (link.kind === 'todo' && link.id) {
      const m = await import('../tasks/index.js?v=20261027b9');
      await m.openTodo(link.id);
    } else if (link.kind === 'email_message' && link.uid) {
      const m = await import('../ui/boot/lazyModules.js').then(L => L.loaded('email'));
      m.openEmailLibrary({ folder: link.folder || 'INBOX', uid: String(link.uid), ...(link.account_id ? { account_id: link.account_id } : {}) });
    } else if (link.kind === 'email_pending') {
      const m = await import('../ui/boot/lazyModules.js').then(L => L.loaded('email'));
      m.openEmailLibrary({ folder: '__scheduled__' });
    } else if (link.kind === 'lookout_review') {
      if (window.lookoutPane?.openReview) window.lookoutPane.openReview();
      else (await import('../lookout/pane.js')).openReview();
    } else if (link.kind === 'trust_new' || link.kind === 'trust') {
      const m = await import('../trust/review.js');
      await m.openTrust({ view: link.view || (link.kind === 'trust' ? 'all' : 'new') });
    } else if (link.kind === 'trust_item' && link.store && link.id) {
      const m = await import('../trust/review.js');
      await m.openTrust({ focus: { store: link.store, id: link.id } });
    } else if (link.kind === 'vault_proposal') {
      const m = await import('../trust/keyVault.js');
      await m.openVault(link.id ? { proposal: link.id } : { view: 'proposals' });
    } else if (link.kind === 'vault_page' && link.path) {
      window.libraryModule?.openPage?.(link.path);
    } else if (link.kind === 'skill' && link.name) {
      const m = await import('../skills/index.js?v=20261027b9');
      await m.openSkill(link.name);
    } else if (link.kind === 'trash') {
      const m = await import('../data/trash.js');
      m.openTrash(link.source || '');
    } else if (link.kind === 'project') {
      const m = await import('../projects/index.js');
      await (link.project_id ? m.openProject(link.project_id, link.tab || undefined, { run: link.run_id || '' })
        : m.openProjects({ view: 'archived' }));
    }
  } catch (e) {
    console.warn('needs-you: could not open', source, e);
  }
  _refreshSoon();
}


export function start() {
  if (_started) return;
  _started = true;
  refresh();
  setInterval(() => { if (!document.hidden && (!liveConnected() || tabs.isLeader())) refresh(); }, POLL_MS);
  const covered = () => !!_winLive && liveCovers();
  window.addEventListener('focus', () => { if (!liveConnected() && !covered()) _refreshSoon(); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden && !covered()) _refreshSoon(); });
  let _vw = window.innerWidth, _vh = window.innerHeight;
  window.addEventListener('resize', () => {
    const moved = window.innerWidth !== _vw || window.innerHeight !== _vh;
    _vw = window.innerWidth; _vh = window.innerHeight;
    if (_pop && moved) closePopover();
  });
  window.addEventListener('outis:toast-unseen', _renderInbox);
  window.addEventListener(FEED_EVENT, () => { _renderInbox(); if (_pop) _renderPopover(); });
  for (const ev of ['outis:entities-changed', 'outis:draft-resolved', 'outis:needs-you-refresh']) {
    window.addEventListener(ev, _refreshSoon);
  }
  document.addEventListener('outis:tool-approval', _refreshSoon);
  window.addEventListener('outis:chat-busy-change', (e) => { if (!e.detail?.active) _refreshSoon(); });
  _winLive = liveWatch('needs_you', refresh, { root: () => _pop });
}

window.needsYou = { refresh, getState, openPopover, closePopover, openAnswered, rerender };

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
else start();

export default { refresh, getState, start, openPopover, closePopover, openItem, entityQuestionCard, questionEls, openAnswered, rerender };
