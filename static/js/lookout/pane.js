/** Lookout pane, reviews whatever pane is in focus. Providers send ids/ranges only; server reads data itself
 * (src/lookout/pane.py). Action cards run only after Confirm. */

import { cowSvg } from '../ui/theme/branding.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { TOOL_WINDOW_LAUNCHERS } from '../ui/window/toolWindowButtons.js';
import { S as automationsState } from '../automations/state.js';
import { sendToChat } from './index.js';
import { cardShell, chatCard, esc as _esc, minimizeButton, openedSent, readsLine, sendToChatButton, sentLine,
  sentMini, linkParts, linkActions, revisedTag, withdrawnMini } from './cards.js';
import { settingsGearHtml } from '../settings/toolSettings.js';
import { closeButtonHtml } from '../ui/window/shell.js';
import { friendlyError, errorText, emptyHtml, errorHtml } from '../ui/widgets/panelStates.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { spinnerHtml } from '../chat/turnStatus.js';
import { allowed as privilegeAllowed } from '../ui/boot/privileges.js';
import { initQuality, loadQuality, qualityHtml, qualityClick } from './quality.js';
import { initIssues, issuesHtml, issuesClick } from './issues.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { subscribe as liveSubscribe, touches as liveTouches } from '../ui/live.js';
import Storage from '../ui/boot/storage.js';
import { clamp, clampLeft } from '../ui/widgets/placement.js';
import { lazyOpen } from '../ui/boot/lazyOpen.js';
import { registerOpener } from '../ui/window/registry.js';
import { bindWork } from '../ui/widgets/statusChip.js';

const API = '/api/lookout/pane';
const DOCK_KEY = 'lookoutPaneDocked';
const CHAT = { id: 'chat', label: 'Chat' };
const REVIEW = { id: 'lookout-review', label: 'System review' };
const REVIEW_POLL_MS = 30000;

let _el = null;
let _target = { ...CHAT };
let _busy = false;
let _askDraft = '';
let _menuOpen = false;
let _lastHtml = '';
let _menuEscUnreg = null;  // Picker escape layer
const _results = new Map();
const _confirming = new Set();
let _config = { pane_auto: [], area_by_pane: {}, labels: {} };
const _autoTried = new Set();
const _lastTried = new Set();
let _review = null;
let _reviewStarting = false;
let _reviewTimer = null;
let _reviewBefore = null;

initQuality({ render: () => _render(), post: (path, body) => _post(path, body), toast: (m, o) => window.uiModule?.showToast?.(m, { speaker: 'lookout', ...o }), esc: _esc });
initIssues({ render: () => _render(), reload: () => _loadReview(), post: (path, body) => _post(path, body),
  toast: (m, o) => window.uiModule?.showToast?.(m, { speaker: 'lookout', ...o }), esc: _esc,
  undoToast: (m, fn) => { try { window.uiModule?.undoToastFor?.(m, fn, { speaker: 'lookout' }); } catch (_) {} } });
function _sid() { return window.sessionModule?.getCurrentSessionId?.() || ''; }
function _incognito() { return !!document.getElementById('incognito-toggle')?.checked; }
function _docked() { return Storage.getBool(DOCK_KEY); }
function _setDocked(on) { Storage.setBool(DOCK_KEY, on); }
function _q(sel, root = document) { try { return root.querySelector(sel); } catch (_) { return null; } }
const _shown = (el) => isWindowShown(el);


function _dates(selector) {
  const cells = [...document.querySelectorAll(selector)].map(e => e.dataset.date).filter(Boolean).sort();
  return cells.length ? { start: cells[0], end: cells[cells.length - 1] } : {};
}

const PROVIDERS = {
  'calendar-modal': () => {
    const view = _q('#calendar-modal .cal-view-btn.active')?.dataset?.view || '';
    const range = _dates('#cal-body .cal-wk-col[data-date]').start ? _dates('#cal-body .cal-wk-col[data-date]')
      : _dates('#cal-body .cal-day[data-date]').start ? _dates('#cal-body .cal-day[data-date]')
        : _dates('#cal-body [data-date]');
    const list = _q('#calendar-modal')?.dataset?.listFilter || '';
    return list ? { view, ...range, list: list.slice(0, 120) } : { view, ...range };
  },
  'todos-modal': () => {
    const nav = _q('#todos-modal .todos-nav-item.active');
    const out = {};
    if (nav?.dataset?.smart) out.filter = nav.dataset.smart;
    else if (nav?.dataset?.list) out.list = (nav.querySelector('.todos-nav-label')?.textContent || nav.textContent || '').trim().slice(0, 120);
    const sel = _q('#todos-modal .todo-row.selected, #todos-modal .todo-note-card.selected');
    if (sel?.dataset?.id) out.task_id = sel.dataset.id;
    return out;
  },
  'email-lib-modal': () => {
    const c = (typeof window.__outisGetActiveEmailContext === 'function' && window.__outisGetActiveEmailContext()) || null;
    if (c) return { uid: c.uid, folder: c.folder, account: c.account };
    const card = _q('#email-lib-modal .doclib-card.email-card-expanded');
    return card?.dataset?.uid ? { uid: card.dataset.uid } : {};
  },
  'doclib-modal': () => {
    const tab = _q('#doclib-modal .lib-tab.active[data-doclib-tab]')?.dataset?.doclibTab || '';
    if (tab === 'wiki') {
      const ed = window.vaultEditor?.currentEditor?.();
      const lib = _q('#doclib-modal .lib-notebook');
      let path = (ed && ed.el && lib && lib.contains(ed.el)) ? ed.page?.path : '';
      if (!path) path = (_q('#doclib-modal .vault-ed-path')?.textContent || '').trim();
      return path ? { tab, path } : { tab };
    }
    const out = { tab };
    const doc = _q('#doclib-modal .doclib-card.doclib-card-expanded[data-doc-id]')?.dataset?.docId;
    if (doc) out.document_id = doc;
    const q = (_q('#doclib-search')?.value || '').trim();
    if (q) out.query = q.slice(0, 200);
    return out;
  },
  'doc-panel': () => {
    const id = window.documentModule?.getCurrentDocId?.();
    return id ? { document_id: String(id) } : {};
  },
  'automations-modal': () => {
    const tab = _q('#automations-modal .automations-tab.active')?.dataset?.tab || '';
    const out = tab ? { tab } : {};
    if (automationsState?.view === 'detail' && automationsState.detailId) out.automation_id = String(automationsState.detailId);
    return out;
  },
  'research-overlay': () => {
    const hub = [...document.querySelectorAll('#research-overlay [data-project-id]')].find(_shown);
    return hub?.dataset?.projectId ? { id: hub.dataset.projectId } : {};
  },
  'entities-modal': () => {
    const out = {};
    const sel = _q('#entities-items [data-id].selected');
    if (sel?.dataset?.id) out.id = sel.dataset.id;
    const q = (_q('#entities-search')?.value || '').trim();
    if (q) out.query = q.slice(0, 200);
    const view = _q('#entities-modal .todos-nav-item.active')?.dataset?.view || '';
    if (view && !['all', 'new', 'archived'].includes(view)) out.kind = view;
    return out;
  },
  'memory-modal': () => {
    const mode = _q('#memory-modal')?.dataset?.memoryMode || 'memory';
    if (mode === 'skills') {
      const out = { mode };
      const name = _q('#skills-detail:not([hidden]) .skill-detail-head')?.dataset?.skillName;
      if (name) out.name = name;
      const q = (_q('#skills-search')?.value || '').trim();
      if (q) out.query = q.slice(0, 200);
      return out;
    }
    const q = (_q('#memory-search')?.value || '').trim();
    return q ? { mode, query: q.slice(0, 200) } : { mode };
  },
  'project-panel': () => {
    const m = _q('#project-panel');
    const out = {};
    if (m?.dataset?.projectId) out.project_id = m.dataset.projectId;
    if (m?.dataset?.tab) out.tab = m.dataset.tab;
    return out;
  },
  'settings-modal': () => {
    const section = _q('#settings-modal [data-settings-tab].active')?.dataset?.settingsTab || '';
    return section ? { section } : {};
  },
  chat: () => (_sid() ? { session_id: _sid() } : {}),
};

function _provider(id) {
  if (PROVIDERS[id]) return PROVIDERS[id];
  if (String(id).startsWith('email-reader-')) return PROVIDERS['email-lib-modal'];
  return null;
}

export function paneContext(id) {
  const fn = _provider(id);
  if (!fn) return {};
  try {
    const out = fn() || {};
    return Object.fromEntries(Object.entries(out).filter(([, v]) => v != null && v !== ''
      && (typeof v === 'string' || typeof v === 'number')).map(([k, v]) => [k, String(v).slice(0, 300)]));
  } catch (_) { return {}; }
}


function _openPanes() {
  const out = [{ ...CHAT }];
  const seen = new Set(['chat']);
  const add = (id, label) => { if (!seen.has(id)) { seen.add(id); out.push({ id, label }); } };
  for (const w of TOOL_WINDOW_LAUNCHERS || []) {
    const el = document.getElementById(w.el);
    if (!_shown(el)) continue;
    if (w.mode && (el.dataset.memoryMode || 'memory') !== w.mode) continue;
    const id = w.chip || w.el;
    const pane = window.appFocus?.paneFor?.(el);
    if (pane?.id === 'calendar-modal') { add(pane.id, pane.label); continue; }
    add(id, pane?.id === id ? pane.label : (w.mode === 'skills' ? 'Skills' : (pane?.label || id)));
  }
  document.querySelectorAll('[id^="email-reader-"]').forEach(el => { if (_shown(el)) add(el.id, 'Email'); });
  const settings = document.getElementById('settings-modal');
  if (_shown(settings)) add('settings-modal', 'Settings');
  if (window.documentModule?.isPanelOpen?.()) add('doc-panel', 'Document');
  if (_target && !seen.has(_target.id)) out.push({ ..._target });
  if (!out.some(p => p.id === REVIEW.id)) out.push({ ...REVIEW });
  return out;
}


const ICON_DOCK = icon('panel-right', { size: 14 });
const ICON_FLOAT = icon('copy-pane', { size: 14 });

const KIND_LABEL = { tip: 'Tip', pointer: 'You can', action: 'Suggested action' };
function _kindLabel(kind) { return (_config.labels || {})[kind] || KIND_LABEL[kind] || kind; }

function _build() {
  if (_el) return _el;
  _el = document.createElement('div');
  _el.id = 'lookout-pane';
  _el.className = 'lookout-pane';
  _el.setAttribute('role', 'dialog');
  _el.setAttribute('aria-label', 'Lookout');
  _el.hidden = true;
  document.body.appendChild(_el);
  _el.addEventListener('click', _onClick);
  _el.addEventListener('submit', (e) => {
    if (!e.target.classList.contains('lookout-pane-ask')) return;
    e.preventDefault();
    const q = _el.querySelector('.lookout-pane-ask-input')?.value || '';
    if (_chatMode()) window.lookout.ask(q);
    else _look(q);
  });
  _el.addEventListener('input', (e) => {
    if (!e.target.classList.contains('lookout-pane-ask-input')) return;
    if (_chatMode()) window.lookout.setAskDraft(e.target.value);
    else _askDraft = e.target.value;
  });
  return _el;
}

// Open picker is a shared escape-stack layer.
function _syncMenuEscLayer() {
  const want = _menuOpen && _el && !_el.hidden;
  if (want && !_menuEscUnreg) {
    _menuEscUnreg = registerEscapeLayer(() => { _menuEscUnreg = null; _menuOpen = false; _render(); },
      () => _menuOpen && !!_el && !_el.hidden);
  } else if (!want && _menuEscUnreg) {
    _menuEscUnreg();
    _menuEscUnreg = null;
  }
}

function _chatMode() { return _target.id === 'chat' && !!window.lookout?.chatView; }

function _chatBlock() {
  const v = window.lookout.chatView();
  if (!v.sid || !v.enabled) return '';
  const running = v.running;
  let html = '<div class="lookout-chat-block"><div class="lookout-pane-run-row">'
    + '<span class="lookout-pane-hint">Suggestions for this chat</span>'
    + `<button type="button" class="lookout-run lookout-chat-mute">${v.muted ? 'Unmute' : 'Mute for this chat'}</button></div>`;
  if (v.view) html += `<div class="lookout-text lookout-pane-view lookout-chat-view">${_esc(v.view)}</div>`;
  if ((v.done || []).length) {
    html += '<div class="lookout-cards lookout-done-cards">' + v.done.map(d => cardShell({
      id: d.key, kind: 'done', label: d.kind === 'task' || d.kind === 'task_run' ? 'Created' : 'Saved', extraClass: 'lookout-sent',
      attrs: `data-done-kind="${_esc(d.kind)}"`,
      body: `<div class="lookout-meta lookout-pane-outcome">${_esc(d.text)}</div>`,
      actions: `<button type="button" class="lookout-accept lookout-done-open" data-chat="1" data-id="${_esc(d.key)}">Open</button>`
        + (d.noUndo ? '' : `<button type="button" class="lookout-run lookout-done-undo" data-chat="1" data-id="${_esc(d.key)}">Undo</button>`),
    })).join('') + '</div>';
  }
  if (v.muted) html += _empty('Muted for this chat: no automatic reviews.');
  if (running) html += _workingRow(v.running_label);
  const failed = !running && !!v.error;
  if (failed) {
    html += errorHtml({ className: 'lookout-chat-error',
      text: friendlyError(v.error, "Lookout's last review failed. Settings > Lookout > Lookout log has the reason.") });
  }
  if (v.askError) {
    html += errorHtml({ className: 'lookout-chat-error lookout-ask-error',
      text: `${errorText(v.askError.error, 'Lookout could not answer.')} You asked: ${v.askError.question}` });
  }
  if (!v.suggestions.length) {
    const quiet = v.outcome === 'nothing' ? 'Reviewed: nothing worth suggesting.'
      : v.outcome ? 'Nothing to suggest right now.' : 'Not reviewed yet. Review runs after your messages, or press Review.';
    if (!running && !v.muted && !failed) html += _empty(quiet);
  } else {
    html += '<div class="lookout-cards">' + v.suggestions.map(s => chatCard(s, v.labels)).join('') + '</div>';
  }
  return html + '</div>';
}

// Shared empty state, small form (escaped).
const _empty = (text) => emptyHtml({ text, compact: true, className: 'lookout-empty' });
const _workingRow = (label) => `<div class="lookout-working-row" role="status">${spinnerHtml()}`
  + `<span>${_esc(label || 'Looking over the chat')}</span></div>`;


function _reviewMode() { return _target.id === REVIEW.id; }

function _reviewBlock() {
  const r = _review;
  if (!r) return _empty('Loading the last review…');
  let html = '<div class="lookout-review-block">';
  const last = r.last;
  if (r.running) html += _empty('Reviewing: collecting, then the review lenses, model scorecard and ranking. This takes a few minutes.');
  if (last) {
    html += '<div class="lookout-pane-run-row lookout-review-last">'
      + `<span class="lookout-lead">Last review: ${_esc(last.date || '')}</span>`
      + (last.path ? '<button type="button" class="lookout-accept lookout-review-report">Open report</button>' : '')
      + '</div>';
    if (last.summary) html += `<div class="lookout-text lookout-pane-view">${_esc(last.summary)}</div>`;
    if ((last.top || []).length) {
      html += '<ol class="lookout-text lookout-review-top">' + last.top.map(t => `<li>${_esc(t)}</li>`).join('') + '</ol>';
    }
    const n = r.recommendations || {};
    html += `<div class="lookout-meta lookout-review-recs">Recommendations: ${Number(n.open) || 0} open, `
      + `${Number(n.done) || 0} done, ${Number(n.declined) || 0} declined, ${Number(n.cleared) || 0} cleared.</div>`;
  } else if (!r.running) {
    html += _empty(privilegeAllowed('can_manage_memory')
      ? 'No review yet. Review now runs one; the weekly one runs Mondays (Automations).'
      : 'No review yet. The weekly one runs Mondays (Automations).');
  }
  const cards = ((r.result && r.result.suggestions) || []).filter(s => s.status !== 'dismissed');
  if (cards.filter(s => s.status === 'new').length > 1) {
    html += '<div class="lookout-actions"><button type="button" class="lookout-dismiss lookout-review-dismiss-all">Dismiss all</button></div>';
  }
  if (cards.length) html += '<div class="lookout-cards">' + cards.map(_card).join('') + '</div>';
  html += issuesHtml(r);
  html += qualityHtml();
  return html + '</div>';
}

function _pollReview() {
  clearTimeout(_reviewTimer);
  _reviewTimer = null;
  if (!_review?.running || !_el || _el.hidden || !_reviewMode()) return;
  _reviewTimer = setTimeout(() => { _loadReview(); }, REVIEW_POLL_MS);
}

try {
  liveSubscribe('status', (ping) => {
    if (!_el || _el.hidden || !_reviewMode()) return;
    const what = ping.what || [];
    if (ping.resync || (liveTouches(ping, 'system') && (!what.length || what.includes('lookout_review')))) _loadReview();
  });
} catch (_) { /* no feed */ }

async function _loadReview() {
  try {
    const out = await apiJson('/api/lookout/review', { fallback: 'Lookout' });
    const was = !!_review?.running;
    if (out.running && !was) _reviewBefore = (_review ? _review.last?.id : out.last?.id) || null;
    _review = out;
    if (out.result && out.result.ok) _results.set(REVIEW.id, out.result);
    if (was && !out.running) {
      const fresh = out.last && out.last.id !== _reviewBefore;
      if (fresh && out.last.path) {
        const path = out.last.path;
        try {
          window.uiModule?.showToast?.('System review done', { speaker: 'lookout',
            duration: 8000, action: 'Open report', onAction: () => _openResult({ open: { kind: 'wiki', id: path } }),
            replay: { kind: 'open-page', args: { path } } });
        } catch (_) {}
      } else {
        window.uiModule?.showToast?.(fresh ? 'System review done'
          : 'The system review ended without a new report; Running > Activity shows why.', { speaker: 'lookout' });
      }
    }
  } catch (e) {
    if (!_review) _review = { running: false, last: null, recommendations: {}, result: null };
    console.warn('lookout review status', e);
  }
  _render();
  _pollReview();
}

async function _startReview() {
  if (_reviewStarting || _review?.running) return;
  _reviewStarting = true;
  _reviewBefore = _review?.last?.id || null;
  _render();
  try {
    await _post('/api/lookout/review/run', {});
    _review = { ...(_review || {}), running: true };
    window.uiModule?.showToast?.('System review started', { speaker: 'lookout' });
  } catch (e) {
    window.uiModule?.showToast?.(_failText(e, 'Lookout could not start the review.'), { speaker: 'lookout' });
  } finally {
    _reviewStarting = false;
  }
  _render();
  _pollReview();
}

const _workSlot = document.createElement('span');
_workSlot.className = 'lookout-pane-work';
const _workTarget = new EventTarget();
let _workUnbind = null;

function _reviewWork() {
  const sid = _chatMode() ? String(window.lookout.chatView().sid || '') : '';
  if (!sid && !_reviewMode()) return;
  try { _workUnbind?.(); } catch (_) { /* gone */ }
  _workUnbind = bindWork(_workTarget, sid
    ? { sessionId: sid, key: `lookout_review:${sid}`, slot: _workSlot }
    : { key: 'lookout_review:system', kind: 'lookout_review', slot: _workSlot });
  _workTarget.dispatchEvent(new Event('click'));
}

function _render() {
  _syncMenuEscLayer();
  if (!_el || _el.hidden) return;
  const docked = _docked();
  _el.classList.toggle('lookout-pane-docked', docked);
  const typing = document.activeElement?.classList?.contains('lookout-pane-ask-input');
  const res = _results.get(_target.id);
  let html = '<div class="lookout-pane-head">'
    + `<span class="lookout-pane-cow">${_paneCow()}</span><span class="lookout-title">Lookout</span>`
    + `<button type="button" class="lookout-focus-chip" aria-haspopup="listbox" aria-expanded="${_menuOpen}"`
    + ` title="Pick another open window">Looking at: <b>${_esc(_target.label)}</b></button>`
    + '<span class="lookout-pane-head-actions">'
    + settingsGearHtml('lookout', 'Lookout')
    + `<button type="button" class="lookout-pane-icon lookout-pane-dock" title="${docked ? 'Back to popup' : 'Open as window'}"`
    + ` aria-label="${docked ? 'Back to popup' : 'Open as window'}">${docked ? ICON_FLOAT : ICON_DOCK}</button>`
    + closeButtonHtml('', 'Close Lookout', 'lookout-pane-close')
    + '</span></div>';
  if (_menuOpen) {
    html += '<div class="lookout-focus-menu" role="listbox" aria-label="Open windows">' + _openPanes().map(p =>
      `<button type="button" role="option" class="lookout-focus-option${p.id === _target.id ? ' active' : ''}"`
      + ` aria-selected="${p.id === _target.id}" data-pane="${_esc(p.id)}" data-label="${_esc(p.label)}">${_esc(p.label)}</button>`).join('')
      + '</div>';
  }
  const chat = _chatMode();
  const off = _config.enabled === false;
  const noChat = chat && !window.lookout.chatView().sid;
  const dead = off || noChat;
  const sysReview = _reviewMode();
  const reviewing = chat ? !!window.lookout.chatView().running
    : (sysReview ? (_reviewStarting || !!_review?.running) : _busy);
  const runLabel = sysReview ? (reviewing ? 'Reviewing...' : 'Review now') : (reviewing ? 'Reviewing...' : 'Review');
  const hint = chat ? 'Opinion and suggestions for this chat.'
    : (sysReview ? 'How you use Outis since the last review: report in the wiki, cards here.'
      : 'Opinion, suggestions and what you can run here.');
  html += '<div class="lookout-pane-body">'
    // Review now needs can_manage_memory; hidden otherwise.
    + `<div class="lookout-pane-run-row"><button type="button" class="lookout-run lookout-pane-review"${reviewing || dead ? ' disabled' : ''}`
    + `${sysReview ? ' data-needs-privilege="can_manage_memory"' : ''}>`
    + `${runLabel}</button>`
    + `<span class="lookout-pane-hint">${hint}</span></div>`;
  if (off) {
    html += emptyHtml({ text: 'Lookout is off.', compact: true, className: 'lookout-empty lookout-off',
      action: { label: 'Turn on', className: 'lookout-turn-on' } });
  } else if (noChat) {
    html += _empty('Start a chat, or open a window, and Lookout looks at it.');
  }
  if (chat && !dead) html += _chatBlock();
  if (sysReview && !off) html += _reviewBlock();
  if (_busy && !chat && !sysReview && !off) html += _empty(`Looking at ${_target.label}…`);
  if (off || sysReview) { /* nothing more */ } else if (res && !chat) {
    if (res.question) html += `<div class="lookout-lead">You asked: ${_esc(res.question)}</div>`;
    if (res.ok === false) html += errorHtml({ className: 'lookout-pane-error', text: errorText(res.error, 'Lookout could not answer.') });
    if (res.view) {
      html += `<div class="lookout-text lookout-pane-view">${_esc(res.view)}</div>`;
      if (res.view_sent_to) html += sentLine(`Sent to ${res.view_sent_to}.`);
      else if (res.view_id) {
        html += '<div class="lookout-actions lookout-pane-view-actions">'
          + sendToChatButton(`data-view="${_esc(res.view_id)}"`) + '</div>';
      }
    }
    if (res.reads?.length) {
      html += '<div class="lookout-meta lookout-pane-reads">Read: ' + _esc(readsLine(res.reads)) + '</div>';
    }
    const cards = (res.suggestions || []).filter(s => s.status !== 'dismissed');
    if (cards.length) html += '<div class="lookout-cards">' + cards.map(_card).join('') + '</div>';
  } else if (!_busy && !chat) {
    html += _empty('Ask about this window, or Review for a view.');
  }
  const asking = (chat ? !!window.lookout.chatView().asking : _busy) || dead;
  const draft = chat ? window.lookout.askDraft() : _askDraft;
  html += '</div>';
  if (!sysReview) html += '<form class="lookout-ask lookout-pane-ask" autocomplete="off">'
    + `<input type="text" class="lookout-ask-input lookout-pane-ask-input" maxlength="1000" placeholder="Ask about ${_target.label === 'Chat' ? 'this chat' : _esc(_target.label)}…"`
    + ` aria-label="Ask the Lookout about this window" value="${_esc(draft)}"${asking ? ' disabled' : ''}>`
    + `<button type="submit" class="lookout-ask-btn"${asking ? ' disabled' : ''}>${asking && !dead ? 'Asking...' : 'Ask'}</button></form>`;
  if (html === _lastHtml && _el.firstElementChild) return;
  const focusKey = typing ? null : _focusKey(document.activeElement);
  const scroll = _el.querySelector('.lookout-pane-body')?.scrollTop || 0;
  _el.innerHTML = html;
  _lastHtml = html;
  _el.querySelector('.lookout-pane-run-row')?.appendChild(_workSlot);
  _linkify();
  const body = _el.querySelector('.lookout-pane-body');
  if (body && scroll) body.scrollTop = scroll;
  if (typing && !asking) {
    const input = _el.querySelector('.lookout-pane-ask-input');
    input?.focus();
    input?.setSelectionRange(input.value.length, input.value.length);
  } else if (focusKey) {
    const same = [..._el.querySelectorAll(FOCUSABLE)].filter(e => _focusSig(e) === focusKey.sig);
    const back = same[Math.min(focusKey.nth, same.length - 1)];
    if (back && !back.disabled) back.focus({ preventScroll: true });
  }
}

let _paneCowHtml = '';
function _paneCow() { return _paneCowHtml || (_paneCowHtml = cowSvg({ size: 22 })); }

const FOCUSABLE = 'button, input, select, textarea, a[href], [tabindex]';
function _focusSig(e) {
  return [e.tagName, e.className, ...Object.entries(e.dataset || {}).map(([k, v]) => `${k}=${v}`)].join('|');
}
function _focusKey(active) {
  if (!active || !_el.contains(active) || active === _el) return null;
  const sig = _focusSig(active);
  const nth = [..._el.querySelectorAll(FOCUSABLE)].filter(e => _focusSig(e) === sig).indexOf(active);
  return nth < 0 ? null : { sig, nth };
}

function _card(s) {
  const id = _esc(s.id);
  if (s.sent_to && !openedSent.has(s.id)) {
    return sentMini({ id: s.id, kind: s.kind, label: 'Sent to chat', text: `${_kindLabel(s.kind)} to ${s.sent_to}: ${s.text || ''}` });
  }
  if (s.status === 'withdrawn' && !openedSent.has(s.id)) return withdrawnMini(s);
  let body = `<div class="lookout-text">${_esc(s.text)}</div>`;
  let actions = '';
  if (s.kind === 'action') {
    const d = s.describe || {};
    const st = s.setting;
    if (s.status === 'done' || s.status === 'failed' || s.status === 'undone' || s.status === 'undoing') {
      const line = s.summary || s.result || '';
      const head = s.status === 'failed' ? 'Failed: ' : (s.status === 'undone' ? '' : 'Done: ');
      body += `<div class="lookout-meta lookout-pane-outcome">${_esc(head + line)}</div>`;
      actions = `<button type="button" class="lookout-dismiss" data-id="${id}"${s.status === 'undoing' ? ' disabled' : ''}>Dismiss</button>`;
      if (s.status === 'done' && s.can_undo) {
        actions = `<button type="button" class="lookout-run lookout-pane-undo" data-id="${id}">Undo</button>` + actions;
      } else if (s.status === 'undoing') {
        actions = '<button type="button" class="lookout-run" disabled>Undoing...</button>' + actions;
      }
      if (s.status === 'done' && _openHref(s.open)) {
        actions = `<button type="button" class="lookout-accept lookout-pane-open" data-id="${id}">Open</button>` + actions;
      }
      if (s.status === 'done' && s.openSettings) {
        actions = `<button type="button" class="lookout-accept lookout-pane-open-setting" data-id="${id}">Open in Settings</button>` + actions;
      }
    } else if (st && (_confirming.has(s.id) || s.status === 'running')) {
      body += '<div class="lookout-confirm lookout-setting-confirm" role="group" aria-label="Confirm setting change">'
        + `<div class="lookout-lead">Change setting: <b>${_esc(st.label)}</b></div>`
        + `<div class="lookout-setting-change" aria-label="from ${_esc(st.old_text)} to ${_esc(st.new_text)}">`
        + `<span class="lookout-setting-old">${_esc(st.old_text)}</span> <span aria-hidden="true">&rarr;</span>`
        + ` <span class="lookout-setting-new">${_esc(st.new_text)}</span></div>`
        + '<div class="lookout-meta">Settings shows the field now. Confirm applies it; Cancel leaves it as it is.</div>'
        + (s.untrusted ? '<div class="lookout-meta lookout-pane-warn">Based on outside content (mail, chats or web): check before you confirm.</div>' : '')
        + '</div>';
      actions = `<button type="button" class="lookout-accept lookout-pane-confirm" data-id="${id}"${s.status === 'running' ? ' disabled' : ''}>`
        + `${s.status === 'running' ? 'Applying...' : 'Confirm'}</button>`
        + `<button type="button" class="lookout-dismiss lookout-pane-cancel" data-id="${id}">Cancel</button>`;
    } else if (_confirming.has(s.id) || s.status === 'running') {
      body += '<div class="lookout-confirm" role="group" aria-label="Confirm action">'
        + `<div class="lookout-lead">Will run: ${_esc(d.title || s.action?.tool || '')}</div>`
        + (d.asked ? `<div class="lookout-text">${_esc(d.asked)}</div>` : '')
        + ((d.args || []).length ? '<div class="lookout-meta">' + d.args.map(([k, v]) => `${_esc(k)}: ${_esc(v)}`).join('<br>') + '</div>' : '')
        + (s.untrusted ? '<div class="lookout-meta lookout-pane-warn">Based on outside content (mail, chats or web): check before you confirm.</div>' : '')
        + '</div>';
      actions = `<button type="button" class="lookout-accept lookout-pane-confirm" data-id="${id}"${s.status === 'running' ? ' disabled' : ''}>`
        + `${s.status === 'running' ? 'Running...' : 'Confirm'}</button>`
        + `<button type="button" class="lookout-dismiss lookout-pane-cancel" data-id="${id}">Cancel</button>`;
    } else {
      actions = `<button type="button" class="lookout-accept lookout-pane-start" data-id="${id}">Run...</button>`
        + `<button type="button" class="lookout-dismiss" data-id="${id}">Dismiss</button>`;
    }
  } else {
    actions = `<button type="button" class="lookout-dismiss" data-id="${id}">Dismiss</button>`;
    if (s.open_settings) {
      actions = `<button type="button" class="lookout-accept lookout-pane-open-setting" data-id="${id}">Open in Settings</button>` + actions;
    }
    if (s.open_tidy?.path && window.vaultEditor?.tidyPage) {
      actions = `<button type="button" class="lookout-accept lookout-pane-tidy" data-id="${id}">Tidy around this page</button>` + actions;
    }
  }
  if (s.sent_to) { body += sentLine(`Sent to ${s.sent_to}.`); actions = minimizeButton(s.id) + actions; }
  else if (s.kind === 'action' && !['dismissed', 'running', 'undoing'].includes(s.status)) actions = sendToChatButton(`data-id="${id}"`) + actions;
  if (!s.sent_to || openedSent.has(s.id)) {
    const link = linkParts(s);
    body += link.body;
    actions = link.actions + actions;
  }
  return cardShell({ id: s.id, kind: s.kind, label: _kindLabel(s.kind), body, reason: s.reason || '', actions,
    extraClass: s.revision ? 'lookout-revised' : '', tag: revisedTag(s) });
}

function _findCard(id) {
  for (const res of _results.values()) {
    const s = (res.suggestions || []).find(x => x.id === id);
    if (s) return s;
  }
  return null;
}

function _post(path, body) {
  return apiJson(path.startsWith('/api/') ? path : API + path, { body: body || {}, fallback: 'Lookout' });
}

function _serverDetail(e) {
  const d = e?.data?.detail;
  return typeof d === 'string' ? d : '';
}

function _failText(e, fallback) {
  return _serverDetail(e) ? 'Lookout: ' + _serverDetail(e) : friendlyError(e, fallback);
}

async function _look(question, { auto = false } = {}) {
  const q = String(question || '').trim();
  if (_busy) return;
  const target = { ..._target };
  _busy = true;
  _render();
  try {
    const body = { pane: target, context: paneContext(target.id), session_id: _sid(), incognito: _incognito() };
    if (auto) body.auto = true;
    const out = q ? await _post('/ask', { ...body, question: q }) : await _post('/review', body);
    if (out.ok) {
      _results.set(target.id, out);
      if (out.labels) _config.labels = out.labels;
      if (q) _askDraft = '';
    } else if (!out.skipped) {
      _results.set(target.id, { ok: false, question: q, error: out.error || 'Lookout could not answer' });
      window.uiModule?.showToast?.(out.error || 'Lookout could not answer', { speaker: 'lookout' });
    }
  } catch (e) {
    _results.set(target.id, { ok: false, question: q, error: _failText(e, 'Lookout could not look.') });
    window.uiModule?.showToast?.(_failText(e, 'Lookout could not look.'), { speaker: 'lookout' });
  } finally {
    _busy = false;
  }
  _render();
}

async function _run(id) {
  const s = _findCard(id);
  if (!s || s.kind !== 'action' || s.status !== 'new' || !_confirming.has(id)) return;
  s.status = 'running';
  _render();
  try {
    const out = await _post(`/actions/${encodeURIComponent(id)}/run`, { confirm: true, session_id: _sid() });
    s.status = out.status || (out.ok ? 'done' : 'failed');
    s.result = out.result || '';
    s.openSettings = out.open_settings || null;
    s.summary = out.summary || '';
    s.open = out.open || null;
    s.can_undo = !!out.can_undo;
    if (s.openSettings && s.openSettings.auto) _openSetting(s.openSettings);
    if (s.setting) _settingApplied(s, out);
    if (out.ok && s.can_undo) {
      try { window.uiModule?.undoToastFor?.(s.summary || 'Done', () => _undo(id), { speaker: 'lookout' }); } catch (_) {}
    } else {
      window.uiModule?.showToast?.(out.ok ? (s.summary || 'Done') : 'Lookout: that did not work', { speaker: 'lookout' });
    }
  } catch (e) {
    s.status = 'failed';
    s.result = _serverDetail(e);
    window.uiModule?.showToast?.('Lookout: that did not work', { speaker: 'lookout' });
  }
  _confirming.delete(id);
  _render();
}

async function _undo(id) {
  const s = _findCard(id);
  if (!s || s.status !== 'done' || !s.can_undo) return;
  s.status = 'undoing';
  _render();
  try {
    const out = await _post(`/actions/${encodeURIComponent(id)}/undo`, { session_id: _sid() });
    if (out.ok) {
      Object.assign(s, { status: 'undone', summary: out.summary || 'Undone', can_undo: false, open: null });
      _settingsChanged(out.settings_changed);
      window.uiModule?.showToast?.('Undone', { speaker: 'lookout' });
    } else {
      s.status = 'done';
      window.uiModule?.showToast?.(out.error ? 'Lookout could not undo it: ' + out.error : 'Lookout could not undo it.', { speaker: 'lookout' });
    }
  } catch (e) {
    s.status = 'done';
    window.uiModule?.showToast?.(_failText(e, 'Lookout could not undo it.'), { speaker: 'lookout' });
  }
  _render();
}

const OPEN_HREF = {
  task: (id) => '#todo-' + encodeURIComponent(id),
  note: (id) => '#note-' + encodeURIComponent(id),
  memory: (id) => '#memory-' + encodeURIComponent(id),
  document: (id) => '#document-' + encodeURIComponent(id),
  entity: (id) => '#entity-' + encodeURIComponent(id),
  skill: (id) => '#skill-' + encodeURIComponent(id),
  email: (id) => '#email-' + encodeURIComponent(id),
  automation: (id) => '#automation-' + encodeURIComponent(id),
  wiki: (path, edit) => '#open=library&tab=wiki&page=' + encodeURIComponent(path) + (edit ? '&edit=1' : ''),
  research: () => '#research',
  chat: (id) => '#session-' + encodeURIComponent(id),
  setting: (key) => '#setting-' + encodeURIComponent(key),
  project: (id) => '#project-' + encodeURIComponent(id),
};

function _openHref(open, edit = false) {
  const make = open && open.id && OPEN_HREF[open.kind];
  return make ? make(String(open.id), edit) : '';
}

async function _openResult(s, { edit = false } = {}) {
  const href = _openHref(s?.open, edit);
  if (!href) return;
  try {
    if (s.open.kind === 'setting') { _openSetting({ keys: [String(s.open.id)], tab: s.open.tab || '' }); return; }
    if (s.open.kind === 'project') {
      const mod = await import('../projects/index.js');
      await mod.openProject(String(s.open.id));
      return;
    }
    if (s.open.kind === 'research') {
      const mod = await import('../research/panel.js?v=20261027b9');
      (mod.openProject || mod.default?.openProject)(String(s.open.id));
      return;
    }
    const a = document.createElement('a');
    a.href = href;
    a.hidden = true;
    document.body.appendChild(a);
    a.click();
    a.remove();
  } catch (_) { window.uiModule?.showToast?.('Could not open it', { speaker: 'lookout' }); }
}

async function _dismiss(id) {
  const s = _findCard(id);
  if (!s || s.status === 'running') return;
  try { await _post(`/actions/${encodeURIComponent(id)}/dismiss`); } catch (e) {
    window.uiModule?.showToast?.(_failText(e, 'Lookout could not dismiss it.'), { speaker: 'lookout' });
    return;
  }
  s.status = 'dismissed';
  _confirming.delete(id);
  _render();
  try {
    window.uiModule?.undoToastFor?.('Dismissed', () => _restore(id), { speaker: 'lookout' });
  } catch (_) {}
}

async function _dismissAllReview() {
  let out;
  try { out = await _post('/api/lookout/review/cards/dismiss-all'); } catch (e) {
    window.uiModule?.showToast?.(_failText(e, 'Lookout could not dismiss them.'), { speaker: 'lookout' });
    return;
  }
  const ids = out.dismissed || [];
  await _loadReview();
  if (!ids.length) return;
  window.dispatchEvent(new CustomEvent('outis:needs-you-refresh'));
  try {
    window.uiModule?.undoToastFor?.(`${ids.length} dismissed`, async () => {
      try { await _post('/api/lookout/review/cards/restore', { ids }); } catch (e) { window.uiModule?.showToast?.(_failText(e, 'Lookout could not undo.'), { speaker: 'lookout' }); }
      await _loadReview();
      window.dispatchEvent(new CustomEvent('outis:needs-you-refresh'));
    }, { speaker: 'lookout' });
  } catch (_) {}
}

async function _restore(id) {
  try {
    const out = await _post(`/actions/${encodeURIComponent(id)}/restore`);
    const s = _findCard(id);
    if (s && out.suggestion) Object.assign(s, out.suggestion);
  } catch (e) { window.uiModule?.showToast?.(_failText(e, 'Lookout could not undo.'), { speaker: 'lookout' }); }
  _render();
}

async function _loadLast(id) {
  try {
    const res = await fetch(API + '/last?pane=' + encodeURIComponent(id), { credentials: 'same-origin' });
    const out = res.ok ? await res.json() : {};
    if (out.ok && !_results.has(id)) _results.set(id, out);
  } catch (_) { /* nothing kept */ }
}

let _picking = false;

async function _sendPane(source) {
  _picking = true;
  let note = null;
  try { note = await sendToChat(source); } finally { _picking = false; }
  if (!note) return;
  const name = note.target?.name || 'a chat';
  if (source.kind === 'pane_view') {
    for (const res of _results.values()) if (res.view_id === source.id) res.view_sent_to = name;
  } else {
    const s = _findCard(source.id);
    if (s) s.sent_to = name;
  }
  _render();
}

function _areaOf(paneId) {
  const id = String(paneId || '');
  if (id.startsWith('email-reader-')) return 'email';
  const area = (_config.area_by_pane || {})[id] || 'other';
  const ctx = paneContext(id);
  if (area === 'library' && ctx.tab === 'wiki') return 'wiki';
  if (area === 'memory' && ctx.mode === 'skills') return 'skills';
  return area;
}

async function _loadConfig() {
  try {
    const res = await fetch(API + '/config', { credentials: 'same-origin' });
    if (res.ok) _config = { ..._config, ...(await res.json()) };
  } catch (_) { /* keep the last one */ }
}

async function reloadConfig() {
  await _loadConfig();
  _render();
  if (_config.enabled !== false) _autoLook();
}

async function _turnOn() {
  try {
    const { postSettings } = await import('../settings/api.js');
    await postSettings({ lookout_mode: 'on' }, { source: 'lookout-pane' });
  } catch (e) { window.uiModule?.showToast?.(friendlyError(e, 'Lookout could not be turned on.'), { speaker: 'lookout' }); return; }
  window.lookout?.refresh?.();
  await reloadConfig();
  window.uiModule?.showToast?.('Lookout is on', { speaker: 'lookout' });
}

async function _autoLook() {
  if (!_el || _el.hidden) return;
  if (_reviewMode()) { _loadReview(); loadQuality(); return; }
  if (_busy) return;
  const id = _target.id;
  if (_chatMode()) {
    const v = window.lookout.chatView();
    if ((_config.pane_auto || []).includes('chat') && !_autoTried.has(id) && !v.running
        && !v.view && !v.suggestions.length) {
      _autoTried.add(id);
      window.lookout.runNow({ quiet: true });
    }
    return;
  }
  if (!_results.has(id) && !_lastTried.has(id)) {
    _lastTried.add(id);
    await _loadLast(id);
    if (_results.has(id)) { _render(); return; }
    if (_target.id !== id || _busy) return;
  }
  if (_results.has(id) || _autoTried.has(id)) return;
  if (!(_config.pane_auto || []).includes(_areaOf(id))) return;
  _autoTried.add(id);
  _look('', { auto: true });
}

async function _showPendingSetting(s) {
  if (!s || !s.setting) return;
  try {
    const mod = await import('../settings/toolPages.js?v=20261027b9');
    await mod.openSetting({ keys: [s.setting.key], tab: s.setting.tab || '' });
    if (_confirming.has(s.id)) mod.markSettingPending([s.setting.key], true);
    _clearOfField();
  } catch (_) { window.uiModule?.showToast?.('Could not open Settings', { speaker: 'lookout' }); }
}

function _clearOfField() {
  const field = document.querySelector('.settings-field-pending');
  if (!field || !_el || _el.hidden) return;
  if (_docked() || window.innerWidth <= 768) {
    if (typeof field.scrollIntoView === 'function') field.scrollIntoView({ block: 'start' });
    return;
  }
  const a = field.getBoundingClientRect();
  const b = _el.getBoundingClientRect();
  if (!(a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom)) return;
  const gap = 8;
  let top = null;
  if (a.bottom + gap + b.height <= window.innerHeight) top = a.bottom + gap;
  else if (a.top - gap - b.height >= 0) top = a.top - gap - b.height;
  if (top === null) {
    if (typeof field.scrollIntoView === 'function') field.scrollIntoView({ block: 'start' });
    return;
  }
  _el.style.top = Math.round(top) + 'px';
  _el.style.bottom = 'auto';
}

async function _clearPendingSetting() {
  try { (await import('../settings/toolPages.js?v=20261027b9')).markSettingPending([], false); } catch (_) {}
  if (_el && !_el.hidden && _el.style.bottom === 'auto') _place();
}

async function _settingApplied(s, out) {
  await _clearPendingSetting();
  if (!out.ok) return;
  _settingsChanged(out.settings_changed || [s.setting.key]);
  try {
    const mod = await import('../settings/toolPages.js?v=20261027b9');
    await mod.openSetting({ keys: [s.setting.key], tab: s.setting.tab || '' });
  } catch (_) {}
}

function _settingsChanged(keys) {
  if (!Array.isArray(keys) || !keys.length) return;
  import('../settings/bus.js').then(m => m.emitSettingsChanged(keys, { source: 'lookout-pane' })).catch(() => {});
}

function _openSetting(target, source = null) {
  if (!target) return;
  import('../settings/toolPages.js?v=20261027b9')
    .then(mod => mod.openSetting({ keys: target.keys || [], tab: target.tab || '', source: source || _el }))
    .catch(() => window.uiModule?.showToast?.('Could not open Settings', { speaker: 'lookout' }));
}

let _wikiKeys = false;
function _linkify() {
  if (!_el || _el.innerHTML.indexOf('[[') === -1) return;
  import('../vault/wikiLinks.js').then((m) => {
    _el.querySelectorAll('.lookout-text, .lookout-reason').forEach(n => { m.linkify(n); });
    if (!_wikiKeys) {
      _wikiKeys = true;
      _el.addEventListener('keydown', (e) => {
        const wl = e.key === 'Enter' && e.target?.closest?.('.wikilink[data-path]');
        if (wl && _el.contains(wl)) { e.preventDefault(); m.openLink(wl); }
      });
    }
  }).catch(() => {});
}

function _cardOf(id) { return _findCard(id) || (window.lookout?.chatView?.().suggestions || []).find(x => x.id === id); }

async function _runLink(cardId, actionId) {
  const st = linkActions.get(actionId);
  if (!st || st.status !== 'confirm') return;
  st.status = 'running';
  _render();
  try {
    const out = await _post(`/actions/${encodeURIComponent(actionId)}/run`, { confirm: true, session_id: _sid() });
    linkActions.set(actionId, { status: out.ok ? 'done' : 'failed', summary: out.summary || out.result || '' });
    window.uiModule?.showToast?.(out.ok ? (out.summary || 'Done') : 'Lookout: that did not work', { speaker: 'lookout' });
  } catch (e) {
    linkActions.set(actionId, { status: 'failed', summary: _failText(e, 'that did not work') });
    window.uiModule?.showToast?.(_failText(e, 'Lookout: that did not work'), { speaker: 'lookout' });
  }
  _render();
}

function _linkClick(btn) {
  const id = btn.dataset.id;
  const aid = btn.dataset.action || '';
  if (btn.classList.contains('lookout-open-link')) { const c = _cardOf(id); if (c?.open) _openResult(c); return true; }
  if (btn.classList.contains('lookout-edit-link')) { const c = _cardOf(id); if (c?.open) _openResult(c, { edit: true }); return true; }
  if (btn.classList.contains('lookout-link-action')) { linkActions.set(aid, { status: 'confirm' }); _render(); return true; }
  if (btn.classList.contains('lookout-link-confirm')) { _runLink(id, aid); return true; }
  if (btn.classList.contains('lookout-link-cancel')) { linkActions.delete(aid); _render(); return true; }
  return false;
}

function _onClick(e) {
  const wl = e.target.closest?.('.wikilink[data-path]');
  if (wl && _el.contains(wl)) {
    e.preventDefault();
    lazyOpen(() => import('../vault/wikiLinks.js'), m => m.openLink(wl), 'the page');
    return;
  }
  const ql = e.target.closest?.('a.lookout-quality-link');
  if (ql && _el.contains(ql)) {
    e.preventDefault();
    const href = ql.getAttribute('href') || '';
    lazyOpen(() => import('../automations/index.js?v=20261027b9'), m => m.openNotificationLink(href), 'the link');
    return;
  }
  const btn = e.target.closest('button');
  if (btn && _el.contains(btn) && _linkClick(btn)) return;
  if (btn && _el.contains(btn) && qualityClick(btn)) return;
  if (btn && _el.contains(btn) && issuesClick(btn)) return;
  if (!btn || !_el.contains(btn)) return;
  const id = btn.dataset.id;
  if (btn.classList.contains('lookout-mini-open')) { openedSent.add(id); _render(); return; }
  if (btn.classList.contains('lookout-mini-close')) { openedSent.delete(id); _render(); return; }
  if (btn.classList.contains('lookout-skill-open')) {
    const name = btn.dataset.skill || '';
    if (name) {
      import('../skills/index.js?v=20261027b9')
        .then(mod => (mod.openSkill || mod.default?.openSkill)?.(name))
        .catch(() => window.uiModule?.showToast?.('Could not open the skill', { speaker: 'lookout' }));
    }
    return;
  }
  if (btn.dataset.chat && window.lookout) {
    if (btn.classList.contains('lookout-done-open')) window.lookout.openDone(id);
    else if (btn.classList.contains('lookout-done-undo')) window.lookout.undoDone(id);
    else if (btn.classList.contains('lookout-accept')) window.lookout.accept(id);
    else if (btn.classList.contains('lookout-dismiss')) window.lookout.dismiss(id);
    else if (btn.classList.contains('lookout-send-here')) window.lookout.sendHere(id);
    return;
  }
  if (btn.classList.contains('lookout-chat-mute')) { window.lookout?.toggleMute?.(); return; }
  if (btn.classList.contains('lookout-turn-on')) { _turnOn(); return; }
  if (btn.classList.contains('lookout-pane-close')) { close(); return; }
  if (btn.classList.contains('lookout-pane-dock')) { _setDocked(!_docked()); _place(); _render(); return; }
  if (btn.classList.contains('lookout-focus-chip')) { _menuOpen = !_menuOpen; _render(); return; }
  if (btn.classList.contains('lookout-focus-option')) {
    _target = { id: btn.dataset.pane, label: btn.dataset.label };
    _menuOpen = false;
    _render();
    _autoLook();
    return;
  }
  if (btn.classList.contains('lookout-pane-review')) {
    _reviewWork();
    if (_chatMode()) window.lookout.runNow();
    else if (_reviewMode()) _startReview();
    else _look('');
    return;
  }
  if (btn.classList.contains('lookout-review-dismiss-all')) { _dismissAllReview(); return; }
  if (btn.classList.contains('lookout-review-report')) {
    const path = _review?.last?.path;
    if (path) _openResult({ open: { kind: 'wiki', id: path } });
    return;
  }
  if (btn.classList.contains('lookout-send-chat')) {
    _sendPane(btn.dataset.view ? { kind: 'pane_view', id: btn.dataset.view } : { kind: 'pane', id });
    return;
  }
  if (btn.classList.contains('lookout-pane-start')) {
    _confirming.add(id);
    _render();
    _showPendingSetting(_findCard(id));
    return;
  }
  if (btn.classList.contains('lookout-pane-confirm')) { _run(id); return; }
  if (btn.classList.contains('lookout-pane-undo')) { _undo(id); return; }
  if (btn.classList.contains('lookout-pane-open')) { _openResult(_findCard(id)); return; }
  if (btn.classList.contains('lookout-pane-tidy')) { const p = _findCard(id)?.open_tidy?.path; if (p) window.vaultEditor?.tidyPage?.(p); return; }
  if (btn.classList.contains('lookout-pane-open-setting')) { const c = _findCard(id); _openSetting(c?.openSettings || c?.open_settings, btn); return; }
  if (btn.classList.contains('lookout-pane-cancel')) {
    _confirming.delete(id);
    if (_findCard(id)?.setting) _clearPendingSetting();
    _render();
    return;
  }
  if (btn.classList.contains('lookout-dismiss')) { _dismiss(id); }
}

function _syncDockReserve() {
  const on = !!_el && !_el.hidden && _docked() && window.innerWidth > 768;
  document.body.classList.toggle('lookout-docked', on);
}

let _lastAnchor = null;

const GUTTER_MIN = 320;
const GUTTER_PAD = 24;

let _slideTimer = 0;
/** Next move animates (gutter in / out only). */
function _slide() {
  if (_el.hidden) return;
  _el.classList.add('lookout-pane-slide');
  clearTimeout(_slideTimer);
  _slideTimer = setTimeout(() => _el?.classList.remove('lookout-pane-slide'), 320);
}

function _setGutter(on, side = '') {
  const was = _el.classList.contains('lookout-pane-gutter') ? (_el.dataset.gutter || '') : '';
  if (was !== (on ? side : '') && !on) _slide();
  _el.classList.toggle('lookout-pane-gutter', !!on);
  if (on) _el.dataset.gutter = side; else { delete _el.dataset.gutter; _el.style.width = ''; }
  if (was !== (on ? side : '')) window.dispatchEvent(new CustomEvent('outis:lookout-pane', { detail: { gutter: on ? side : '' } }));
}

function _placeInGutter() {
  const g = window.floatStack?.chatGutters?.();
  if (!g) return false;
  const fits = (side) => g[side].width >= GUTTER_MIN + 2 * GUTTER_PAD;
  const rail = document.getElementById('plan-rail');
  const planLeft = !!rail && rail.classList.contains('plan-rail-open') && rail.dataset.gutter === 'left';
  const planRight = !!rail && rail.classList.contains('plan-rail-open') && rail.dataset.gutter === 'right';
  const side = fits('right') && !planRight ? 'right' : (fits('left') && !planLeft ? 'left' : '');
  if (!side) return false;
  if ((_el.classList.contains('lookout-pane-gutter') ? _el.dataset.gutter : '') !== side) _slide();
  const w = Math.min(400, g[side].width - 2 * GUTTER_PAD);
  const x = side === 'right' ? Math.min(g.right.x1 - GUTTER_PAD - w, g.right.x0 + GUTTER_PAD)
    : Math.max(g.left.x0 + GUTTER_PAD, g.left.x1 - GUTTER_PAD - w);
  _el.style.left = Math.round(x) + 'px';
  _el.style.width = Math.round(w) + 'px';
  _el.style.top = '';
  _el.style.bottom = Math.round(window.innerHeight - g.bottom) + 'px';
  _el.style.maxHeight = Math.max(260, Math.round(g.bottom - g.top - 56)) + 'px';
  _setGutter(true, side);
  return true;
}


function _place(anchor) {
  if (!_el) return;
  if (anchor) _lastAnchor = anchor;
  _syncDockReserve();
  if (_docked() || window.innerWidth <= 768) {
    _el.style.left = ''; _el.style.top = ''; _el.style.bottom = ''; _el.style.maxHeight = '';
    _setGutter(false);
    window.floatStack?.update?.();
    return;
  }
  if (_placeInGutter()) { window.floatStack?.update?.(); return; }
  _setGutter(false);
  const a = (anchor && anchor.isConnected ? anchor : null) || (_lastAnchor && _lastAnchor.isConnected ? _lastAnchor : null)
    || document.getElementById(TOP_BTN);
  const r = a?.getBoundingClientRect?.();
  const w = Math.min(400, window.innerWidth - 32);
  const fromComposer = !!a?.closest?.('.chat-input-bar, #composer-overlay');
  let left = r && r.width ? r.right - w : 16;
  left = clampLeft(left, w, 16);
  _el.style.left = left + 'px';
  _el.style.top = '';
  _el.style.bottom = '';
  _el.style.maxHeight = '';
  if (a?.closest?.('#top-bar') && r && r.height) {
    const top = Math.round(r.bottom + 6);
    _el.style.top = top + 'px';
    _el.style.bottom = 'auto';
    _el.style.maxHeight = clamp(window.innerHeight - top - 16, 260, 640) + 'px';
    window.floatStack?.update?.();
    return;
  }
  const bar = document.querySelector('.chat-container .chat-input-bar');
  const br = _shown(bar) ? bar.getBoundingClientRect() : null;
  if (br && br.width && left < br.right && br.left < left + w) {
    const top = fromComposer && r && r.height ? Math.min(br.top, r.top) : br.top;
    const bottom = Math.round(window.innerHeight - top + 8);
    const room = top - 8 - 16;
    if (room >= 260) {
      _el.style.bottom = bottom + 'px';
      _el.style.maxHeight = Math.min(640, room) + 'px';
    }
  }
  window.floatStack?.update?.();
}

// Open floating pane = escape layer; Escape anywhere closes it while it is the top layer.
let _paneEscUnreg = null;
function _syncPaneEscLayer() {
  const want = !!_el && !_el.hidden && !_docked();
  if (want && !_paneEscUnreg) {
    _paneEscUnreg = registerEscapeLayer(() => { _paneEscUnreg = null; close(); }, () => !!_el && !_el.hidden && !_docked());
  } else if (!want && _paneEscUnreg) {
    _paneEscUnreg();
    _paneEscUnreg = null;
  }
}

let _pointerDown = false;
if (typeof document !== 'undefined') {
  document.addEventListener('pointerdown', () => { _pointerDown = true; }, true);
  document.addEventListener('pointerup', () => { _pointerDown = false; }, true);
  document.addEventListener('pointercancel', () => { _pointerDown = false; }, true);
}
function _autoHideSoon() {
  if (!_pointerDown) { _autoHide(); return; }
  document.addEventListener('pointerup', () => setTimeout(_autoHide, 0), { once: true, capture: true });
}
function _autoHide() {
  if (!_el || _el.hidden || _docked()) return;
  const waiting = (_results.get(_target?.id)?.suggestions || []).some(s => s.setting && _confirming.has(s.id));
  if (waiting || _picking) return;
  close();
}

const TOP_BTN = 'top-lookout';
function _launchers() { return [document.getElementById(TOP_BTN)].filter(Boolean); }

export function open(anchor) {
  _build();
  const cur = window.appFocus?.current?.();
  if (cur?.id) _target = cur;
  _el.hidden = false;
  _place(anchor);
  _syncPaneEscLayer();
  _launchers().forEach(b => { b.classList.add('tool-window-open'); b.setAttribute('aria-pressed', 'true'); });
  _render();
  _autoTried.clear();
  _lastTried.clear();
  _loadConfig().then(() => { _render(); _autoLook(); });
}

export function close() {
  if (!_el) return;
  const pending = [..._confirming].filter(id => _findCard(id)?.setting);
  if (pending.length) {
    pending.forEach(id => _confirming.delete(id));
    _clearPendingSetting();
  }
  _el.hidden = true;
  _menuOpen = false;
  _syncPaneEscLayer();
  if (_el.classList.contains('lookout-pane-gutter')) _setGutter(false);
  _syncDockReserve();
  window.floatStack?.update?.();
  _launchers().forEach(b => { b.classList.remove('tool-window-open'); b.setAttribute('aria-pressed', 'false'); });
}

export function toggle(anchor) { if (_el && !_el.hidden) close(); else open(anchor); }

export function isOpen() { return !!_el && !_el.hidden; }

/** Open pane on System review (notification, deep link). */
export function openReview(anchor) {
  open(anchor);
  if (_target.id !== REVIEW.id) { _target = { ...REVIEW }; _menuOpen = false; _render(); }
}

const REVIEW_HASH_RE = /^#open=lookout(?:&|$)/;
function _openFromHash() {
  const hash = window.location.hash || '';
  if (!REVIEW_HASH_RE.test(hash)) return false;
  const params = new URLSearchParams(hash.replace(/^#/, ''));
  try { history.replaceState(null, '', window.location.pathname + window.location.search); } catch (_) { /* keep hash */ }
  if (params.get('target') === REVIEW.id) openReview(); else open();
  return true;
}

/** Cow opens pane on the chat. */
export function openChat(anchor) {
  open(anchor);
  if (_target.id !== 'chat') { _target = { ...CHAT }; _menuOpen = false; _render(); }
}

function _start() {
  registerOpener('lookout', ({ toggle: t } = {}) => (t ? toggle() : open()));
  document.querySelectorAll('[data-lookout-cow]').forEach(el => {
    if (!el.firstChild) el.innerHTML = cowSvg({ size: Number(el.dataset.lookoutCow) || 14 });
  });
  _launchers().forEach(b => b.addEventListener('click', (e) => {
    e.stopPropagation();
    toggle(b);
  }));
  window.addEventListener('outis:pane-focus', (e) => {
    const d = e.detail || {};
    if (!d.id) return;
    const waiting = (_results.get(_target?.id)?.suggestions || []).some(s => s.setting && _confirming.has(s.id));
    if (waiting || _picking) return;
    // System review is no pane; self-opening windows don't move Lookout off it.
    if (_target.id === REVIEW.id && d.via !== 'interact') return;
    _target = { id: d.id, label: d.label || d.id };
    _menuOpen = false;
    _render();
    _autoLook();
    if (d.id !== 'chat') _autoHideSoon();
  });
  window.addEventListener('outis:tool-window-state', (e) => {
    if (e.detail?.state === 'open' && _target.id !== REVIEW.id) _autoHideSoon();
  });
  window.addEventListener('resize', () => { if (_el && !_el.hidden) _place(); });
  const replace = () => { if (_el && !_el.hidden && !_docked()) _place(); };
  window.addEventListener('outis:plan-rail-toggle', replace);
  window.addEventListener('outis:plan-gutter', replace);
  if (window.ResizeObserver) {
    const box = document.getElementById('chat-container');
    const bar = box?.querySelector(':scope > .chat-input-bar');
    let queued = false;
    const ro = new ResizeObserver(() => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => { queued = false; replace(); });
    });
    for (const el of [box, bar]) if (el) ro.observe(el);
  }
  window.addEventListener('hashchange', _openFromHash);
  _openFromHash();
}

const contextRegistry = {
  register(id, fn) { if (id && typeof fn === 'function') PROVIDERS[id] = fn; },
  context: paneContext,
};

if (typeof window !== 'undefined') {
  window.lookoutContext = contextRegistry;
  window.lookoutPane = { open, openChat, openReview, close, toggle, isOpen, refresh: () => _render(), reloadConfig,
    target: () => ({ ..._target }), context: paneContext, openResult: _openResult };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _start);
  else _start();
}

export default { open, openChat, openReview, close, toggle, isOpen, paneContext };
