import { plansApi, planIcon, updatePlanCard } from './card.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { noteIcon, NOTE_KINDS, NOTE_LABEL } from './notes.js';
import { planView, hasChanges, pendingChange, progressText, tickDelay, planRecord, frozenAt } from './view.js';
import { loadStepResults } from './results.js';
import { planTextEditor } from './editor.js';
import { want as liveWant, onPing, debounce as liveDebounce } from '../projects/live.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { isPhone } from '../ui/boot/viewport.js';
import { el } from '../ui/widgets/dom.js';
import { apiJson } from '../ui/boot/http.js';

const STATUS_LABEL = { proposed: 'Proposed', approved: 'Approved', done: 'Done' };
let _rail = null;
let _panel = null;
let _chip = null;
let _plan = null;
let _sid = '';
let _seq = 0;
let _unregEsc = null;
let _placeQueued = false;
let _historyOpen = false;
let _wait = null;
let _viewChanges = null;
let _diffOpen = false;
let _seenTimer = 0;
const WATCH_MS = 30000;
const CHECK = svgIcon('check', { size: 10 });

function _currentSid() {
  try { return window.sessionModule?.getCurrentSessionId?.() || ''; } catch (_) { return ''; }
}

function _ensure() {
  if (_rail && _rail.isConnected) return true;
  const history = document.getElementById('chat-history');
  if (!history) return false;
  _rail = el('div', 'plan-rail');
  _rail.id = 'plan-rail';
  _rail.hidden = true;
  const markers = el('button', 'plan-rail-markers plan-tab');
  markers.type = 'button';
  markers.setAttribute('aria-expanded', 'false');
  markers.setAttribute('aria-controls', 'plan-rail-panel');
  markers.addEventListener('click', () => (isOpen() ? close() : open()));
  _rail.appendChild(markers);
  _panel = el('div', 'plan-rail-panel');
  _panel.id = 'plan-rail-panel';
  _panel.setAttribute('role', 'region');
  _panel.setAttribute('aria-label', 'Plan');
  _rail.appendChild(_panel);
  history.insertAdjacentElement('afterend', _rail);
  const overlay = document.getElementById('composer-overlay');
  if (overlay) {
    let slot = overlay.querySelector(':scope > .composer-slot-left');
    if (!slot) { slot = el('div', 'composer-slot composer-slot-left'); overlay.appendChild(slot); }
    _chip = el('button', 'plan-rail-chip plan-tab');
    _chip.type = 'button';
    _chip.hidden = true;
    _chip.setAttribute('aria-controls', 'plan-rail-panel');
    _chip.addEventListener('click', () => (isOpen() ? close() : open()));
    slot.prepend(_chip);
    const center = overlay.querySelector('.composer-slot-center') || overlay;
    _wait = el('div', 'plan-change-waiting');
    _wait.hidden = true;
    _wait.setAttribute('role', 'status');
    _wait.appendChild(el('span', 'plan-change-waiting-text', 'Plan change waiting for you'));
    const review = el('button', 'memory-toolbar-btn draft-card-btn plan-change-waiting-review');
    review.type = 'button';
    review.appendChild(el('span', '', 'Review'));
    review.addEventListener('click', () => open());
    _wait.appendChild(review);
    center.appendChild(_wait);
  }
  return true;
}


const _pending = pendingChange;
const _hasChanges = hasChanges;

/** Changes shown: unseen at open plus arrivals while open. */
function _mergeChanges(a, b) {
  if (!_hasChanges(a)) return _hasChanges(b) ? b : null;
  if (!_hasChanges(b)) return a;
  return { steps: { ...a.steps, ...b.steps }, removed: [...new Set([...(a.removed || []), ...(b.removed || [])])],
    notes: { ...a.notes, ...b.notes }, diff: (b.diff || []).length ? b.diff : (a.diff || []), since: a.since };
}

function _post(path, body) {
  return apiJson('/api/plans/' + path, { method: 'POST', body: body || {} });
}

function _visible() {
  try { return document.visibilityState !== 'hidden'; } catch (_) { return true; }
}

/** Opened plan in view: keep changes shown, mark seen on server. */
function _markSeenSoon() {
  if (!_plan || !_plan.unseen || !_viewing() || !_visible()) return;
  _viewChanges = _mergeChanges(_viewChanges, _plan.changes);
  clearTimeout(_seenTimer);
  const id = _plan.id;
  _seenTimer = setTimeout(async () => {
    try {
      const res = await _post(encodeURIComponent(id) + '/seen', {});
      if (res && res.plan && _plan && _plan.id === id) { _plan = res.plan; _render(); }
    } catch (_) { /* stays unseen; retried next open */ }
  }, 400);
}

let _watchFailing = false;
function _watchBeat() {
  if (!_sid || !_visible()) return;
  _post('watch', { session_id: _sid }).then(() => { _watchFailing = false; }, (err) => {
    console.warn('[plans] watch heartbeat failed', err);
    if (_watchFailing) return;
    _watchFailing = true;
    window.uiModule?.showError?.("Couldn't reach Outis. Plan changes may also send notifications.");
  });
}

export function isOpen() { return !!_rail?.classList.contains('plan-rail-open'); }

function _setWait(show) {
  if (!_wait || _wait.hidden === !show) return;
  const history = document.getElementById('chat-history');
  const atEnd = !!history && history.scrollHeight - history.clientHeight - history.scrollTop <= 24;
  _wait.hidden = !show;
  if (show && atEnd) requestAnimationFrame(() => { history.scrollTop = history.scrollHeight; });
}

function _drawMarkers() {
  const markers = _rail.querySelector('.plan-rail-markers');
  const list = el('span', 'plan-rail-steps');
  const steps = _plan.steps || [];
  const done = steps.filter(s => s.done).length;
  const icon = el('span', 'plan-tab-icon');
  icon.appendChild(planIcon());
  markers.replaceChildren(icon, el('span', 'plan-tab-count', `${done}/${steps.length}`), list);
  const checking = _plan.status === 'verifying' ? ', checking the result' : '';
  markers.title = `${_plan.title}: ${done} of ${steps.length} done${checking}`;
  markers.setAttribute('aria-label', `Plan ${_plan.title}, ${done} of ${steps.length} steps done${checking}. Show the plan`);
  _rail.classList.toggle('plan-rail-verifying', !!checking);
  _chip?.classList.toggle('plan-rail-verifying', !!checking);
  steps.forEach((s, i) => {
    const m = el('span', 'plan-rail-step' + (s.done ? ' done' : '') + (i === _plan.current && _plan.status === 'approved' ? ' current' : ''));
    if (s.done) m.innerHTML = CHECK;
    else m.textContent = String(i + 1);
    list.appendChild(m);
  });
  const open = (_plan.notes || []).filter(n => !n.done && n.kind !== 'note');
  NOTE_KINDS.forEach((k) => {
    const c = open.filter(n => n.kind === k).length;
    if (!c) return;
    const m = el('span', 'plan-rail-note plan-note-' + k);
    m.title = `${c} open ${NOTE_LABEL[k].toLowerCase()} item${c === 1 ? '' : 's'} added`;
    m.append(noteIcon(k, 10), el('span', 'plan-rail-note-count', String(c)));
    list.appendChild(m);
  });
  if (open.length) {
    markers.title += `; ${open.length} added item${open.length === 1 ? '' : 's'} open`;
    markers.setAttribute('aria-label', markers.getAttribute('aria-label').replace('. Show', `, ${open.length} added items open. Show`));
  }
  const pending = _pending(_plan);
  const unseen = !!_plan.unseen && !_viewing();
  const flag = pending ? 'a plan change waits for you' : (unseen ? 'changed since you last looked' : '');
  const dot = () => {
    const d = el('span', 'plan-rail-dot' + (pending ? ' plan-rail-dot-pending' : ''));
    d.setAttribute('aria-hidden', 'true');
    return d;
  };
  _rail.classList.toggle('plan-rail-unseen', !!flag);
  if (flag) {
    markers.prepend(dot());
    markers.title += `; ${flag}`;
    markers.setAttribute('aria-label', markers.getAttribute('aria-label').replace('. Show', `, ${flag}. Show`));
  }
  const cur = list.querySelector('.current');
  if (cur) requestAnimationFrame(() => {
    if (list.scrollHeight > list.clientHeight) list.scrollTop = Math.max(0, cur.offsetTop - list.offsetTop - list.clientHeight / 2);
    if (list.scrollWidth > list.clientWidth) list.scrollLeft = Math.max(0, cur.offsetLeft - list.offsetLeft - list.clientWidth / 2);
  });
  _setWait(!!pending && !_viewing());
  if (_chip) {
    const dots = el('span', 'plan-tab-dots');
    dots.setAttribute('aria-hidden', 'true');
    steps.forEach((s, i) => dots.appendChild(el('span', 'plan-tab-dot' + (s.done ? ' done' : '')
      + (i === _plan.current && _plan.status === 'approved' ? ' current' : ''))));
    _chip.replaceChildren(planIcon(), el('span', 'plan-rail-chip-count plan-tab-count', `${done}/${steps.length}`), dots);
    const curDot = dots.querySelector('.current');
    if (curDot) requestAnimationFrame(() => {
      if (dots.scrollWidth > dots.clientWidth) dots.scrollLeft = Math.max(0, curDot.offsetLeft - dots.offsetLeft - dots.clientWidth / 2);
    });
    if (flag) _chip.appendChild(dot());
    _chip.classList.toggle('plan-rail-unseen', !!flag);
    let label = `Show the plan: ${done} of ${steps.length} steps done${flag ? ', ' + flag : ''}`;
    const top = NOTE_KINDS.find(k => open.some(n => n.kind === k));
    if (top) {
      const m = el('span', 'plan-rail-note plan-rail-chip-note plan-note-' + top);
      m.append(noteIcon(top, 10), el('span', 'plan-rail-note-count', String(open.length)));
      _chip.appendChild(m);
      label += `, ${open.length} added item${open.length === 1 ? '' : 's'} open`;
    }
    _chip.setAttribute('aria-label', label);
  }
}

const _hosts = [];

function _railHost() {
  if (!_hosts.length || _hosts[0].kind !== 'rail') _hosts.unshift({ el: _panel, kind: 'rail', shown: () => isOpen() });
  _hosts[0].el = _panel;
  return _hosts[0];
}

/** Register another plan view host (Plan window). */
export function addHost(el, { shown = () => !!el?.isConnected } = {}) {
  if (!el || _hosts.some(h => h.el === el)) return;
  _hosts.push({ el, kind: 'window', shown });
  if (_viewing()) _markSeenSoon();
  _drawHosts();
}

export function removeHost(el) {
  const i = _hosts.findIndex(h => h.el === el && h.kind === 'window');
  if (i < 0) return;
  _endEdit(_hosts[i]);
  _hosts.splice(i, 1);
  if (!_viewing()) _tuckChanges();
}

/** Plan on screen in some host. */
function _viewing() {
  return isOpen() || _hosts.some(h => h.kind === 'window' && h.shown());
}

function _busy() {
  return document.getElementById('chat-history')?.getAttribute('aria-busy') === 'true';
}

function _openInWindow() {
  close();
  import('./window.js').then(m => m.openPlanWindow()).catch((e) => window.uiModule?.showToast?.(e.message));
}

function _railExtras() {
  const dock = el('button', 'memory-toolbar-btn plan-rail-close plan-rail-dock', '');
  dock.type = 'button';
  dock.title = 'Open in a window you can dock beside the chat';
  dock.setAttribute('aria-label', 'Open the plan in a side window');
  dock.innerHTML = svgIcon('panel-right', { size: 13 });
  dock.addEventListener('click', _openInWindow);
  const closeBtn = el('button', 'memory-toolbar-btn plan-rail-close', '');
  closeBtn.type = 'button';
  closeBtn.title = 'Tuck the plan away (Esc)';
  closeBtn.setAttribute('aria-label', 'Tuck the plan away');
  closeBtn.innerHTML = svgIcon('chevron-down', { size: 13 });
  closeBtn.addEventListener('click', close);
  closeBtn.dataset.planClose = '1';
  return [dock, closeBtn];
}

function _emptyView() {
  const box = el('div', 'plan-view plan-view-empty');
  box.appendChild(el('div', 'draft-card-summary', _sid
    ? 'No plan in this chat yet. Turn on Plan beside the composer, or ask the agent for a plan.'
    : 'Open a chat to see its plan.'));
  return box;
}

function _editIn(host, p) {
  const form = planTextEditor({ plan: p, onClose: () => { host.edit = null; _drawHost(host); host.el.querySelector('.plan-edit-text-btn')?.focus({ preventScroll: true }); } });
  host.edit = { id: p.id, version: p.version, form };
  const box = el('div', 'plan-view plan-view-edit');
  const head = el('div', 'draft-card-head');
  head.append(planIcon(), el('span', 'draft-card-title', p.title || 'Plan'));
  box.append(head, form);
  host.el.replaceChildren(box);
}

/** Host tucked away or on another plan: edits are saved (kept as a draft when that fails). */
function _endEdit(host) {
  const form = host?.edit?.form;
  if (!form) return;
  host.edit = null;
  form.flush();
}

function _drawHost(host) {
  const p = _plan;
  if (host.edit && p && host.edit.id === p.id && p.status !== 'dropped') {
    if (host.edit.version !== p.version) { host.edit.version = p.version; host.edit.form.planChanged(p); }
    return;
  }
  _endEdit(host);
  const show = !!(p && (p.steps || []).length && p.status !== 'dropped');
  if (!show) { host.el.replaceChildren(host.kind === 'rail' ? '' : _emptyView()); return; }
  const changes = _viewing() ? (_viewChanges || (p.unseen && hasChanges(p.changes) ? p.changes : null)) : null;
  const active = document.activeElement;
  const focusKey = active && host.el.contains(active) && active !== host.el
    ? `${active.className}|${active.textContent}` : '';
  host.el.replaceChildren(planView(p, {
    host: host.kind, sid: _sid, busy: _busy(), autonomy: _autonomy, changes,
    diffOpen: _diffOpen, onDiffToggle: (on) => { _diffOpen = on; },
    historyOpen: _historyOpen, onHistoryToggle: (on) => { _historyOpen = on; },
    headExtras: host.kind === 'rail' ? _railExtras() : [],
    onEdit: (plan) => _editIn(host, plan),
    results: _results && _results.planId === p.id ? _results.steps : null,
  }));
  if (focusKey) {
    const same = [...host.el.querySelectorAll('button, a[href], summary')]
      .find(el => `${el.className}|${el.textContent}` === focusKey);
    same?.focus({ preventScroll: true });
  }
}

function _drawHosts() {
  if (!_panel) return;
  _railHost();
  _hosts.forEach(_drawHost);
  const pending = !!_plan && pendingChange(_plan);
  _rail?.classList.toggle('plan-rail-change', pending);
  _chip?.classList.toggle('plan-rail-change', pending);
  _loadResults();
  _armTick();
}

function _drawPanel() { _drawHosts(); }

/** Clear changed-since-last-look chips. */
function _tuckChanges() {
  _viewChanges = null;
  _diffOpen = false;
  if (_plan && _rail && !_rail.hidden) { _drawMarkers(); _drawHosts(); }
}

/** Plan shown in hosts. */
export function currentPlan() { return _plan; }

let _results = null;
let _resultsKey = '';
function _loadResults() {
  const p = _plan;
  if (!p || !_viewing()) return;
  const key = `${p.id}|${p.version}|${(p.steps || []).map(s => `${s.done_turn ?? ''}:${s.done_run || ''}`).join(',')}`;
  if (key === _resultsKey) return;
  _resultsKey = key;
  loadStepResults(p).then((steps) => {
    if (!_plan || _plan.id !== p.id || _resultsKey !== key) return;
    const before = JSON.stringify(_results && _results.planId === p.id ? _results.steps : {});
    _results = { planId: p.id, steps };
    if (JSON.stringify(steps) !== before) _drawHosts();
  }).catch(() => {});
}

let _autonomy = null;
function _planRec(snap = _autonomy) {
  return _plan && snap && snap.session_id === _sid ? planRecord(_plan, snap) : null;
}
/** Approved plan's clock end (ms) from its record: set = nothing runs, clock frozen. */
function _endedAt() { return frozenAt(_plan, _planRec()); }
window.addEventListener('outis:autonomy', (e) => {
  const next = e?.detail || null;
  const rec = (s) => { const r = _planRec(s); return r ? `${r.state}|${r.ended_at || ''}` : ''; };
  const key = (s) => (s ? `${s.session_id}|${s.plan_auto}|${s.plan_waiting}|${s.run_active}|${rec(s)}` : '');
  const changed = key(next) !== key(_autonomy);
  _autonomy = next;
  if (next && next.session_id && next.session_id !== _sid && next.session_id === _currentSid()) { refresh(); return; }
  if (next && next.session_id === _sid && _sid && 'plan_version' in next) {
    const have = _plan ? `${_plan.id}|${_plan.version}|${_plan.status}` : '|0|';
    const want = `${next.plan_id || ''}|${next.plan_version || 0}|${next.plan_status || ''}`;
    if (have !== want) { refresh({ force: true }); return; }
  }
  if (changed && _plan) { _render(); _armTick(); }
});

let _tickTimer = 0;
function _armTick(delay = 0) {
  clearTimeout(_tickTimer);
  _tickTimer = 0;
  if (!_plan || !_viewing() || !_visible()) return;
  const ended = _endedAt();
  const wait = delay || tickDelay(_plan, Date.now(), ended);
  if (!wait) return;
  _tickTimer = setTimeout(() => {
    _tickTimer = 0;
    if (!_plan || !_viewing() || !_visible()) return;
    const end = _endedAt();
    document.querySelectorAll('.plan-view .plan-progress-text').forEach((el) => {
      const text = progressText(_plan, Date.now(), end);
      if (el.textContent !== text) el.textContent = text;
    });
    _armTick();
  }, wait);
}

function _render() {
  if (!_ensure()) return;
  const show = !!(_plan && (_plan.steps || []).length && _plan.status !== 'dropped');
  _rail.hidden = !show;
  document.body.classList.toggle('plan-rail-on', show);
  if (_chip) _chip.hidden = !show;
  if (!show) {
    if (_wait) _wait.hidden = true;
    close();
    _drawHosts();
    return;
  }
  _drawMarkers();
  _drawPanel();
  _place();
}


/** Messenger while standing in for covered chat. */
function _messengerHost() {
  const m = document.getElementById('chat-messenger');
  if (!m || !document.body.classList.contains('chat-messenger-on')) return null;
  if (m.dataset.open !== 'true' && !m.classList.contains('cm-pinned')) return null;
  return getComputedStyle(m).display === 'none' ? null : m;
}

const GUTTER_MIN = 320;
const GUTTER_PAD = 24;

function _setGutter(g, side = '') {
  const was = _rail.classList.contains('plan-rail-gutter') ? (_rail.dataset.gutter || '') : '';
  _rail.classList.toggle('plan-rail-gutter', !!g);
  if (g) _rail.dataset.gutter = side; else delete _rail.dataset.gutter;
  if (was !== (g ? side : '')) window.dispatchEvent(new CustomEvent('outis:plan-gutter', { detail: { side: g ? side : '' } }));
  for (const k of ['--plan-gutter-left', '--plan-gutter-bottom', '--plan-gutter-w', '--plan-gutter-h']) {
    if (g) _rail.style.setProperty(k, g[k]); else _rail.style.removeProperty(k);
  }
}

function _dockChanged() {
  try { window.chatAutonomy?.measureDock?.(); } catch (_) { /* no dock */ }
}

function _place() {
  if (!_rail || !_rail.isConnected) return;
  const m = _messengerHost();
  const history = document.getElementById('chat-history');
  const slot = document.querySelector('#composer-overlay > .composer-slot-left');
  const tab = !m && !!slot && !isPhone();
  const want = m || (tab ? slot : history && history.parentNode);
  if (want && _rail.parentNode !== want && isOpen()) close();
  _rail.classList.toggle('plan-rail-tab', tab);
  if (m) {
    if (_rail.parentNode !== m) m.appendChild(_rail);
    const r = m.getBoundingClientRect();
    _rail.classList.add('plan-rail-in-messenger');
    _rail.classList.toggle('plan-rail-flip', r.left + r.width / 2 < (window.innerWidth || 0) / 2);
    _rail.classList.toggle('plan-rail-top', r.top + r.height / 2 < (window.innerHeight || 0) / 2);
    _rail.style.removeProperty('--plan-room');
    _setGutter(null);
    const head = m.querySelector('.cm-head');
    if (_chip && head && _chip.parentNode !== head) head.insertBefore(_chip, head.querySelector('.cm-expand'));
    return;
  }
  _rail.classList.remove('plan-rail-in-messenger', 'plan-rail-flip', 'plan-rail-top');
  if (_chip && slot && _chip.parentNode !== slot) slot.prepend(_chip);
  if (!tab) {
    if (history && _rail.parentNode !== history.parentNode) history.insertAdjacentElement('afterend', _rail);
    _rail.style.removeProperty('--plan-room');
    _setGutter(null);
    _dockChanged();
    return;
  }
  if (_rail.parentNode !== slot) slot.prepend(_rail);
  _dockChanged();
  const host = history && history.parentNode;
  const bar = slot.closest('.chat-input-bar');
  if (!host || !bar || _rail.hidden) { _setGutter(null); return; }
  const c = host.getBoundingClientRect();
  const b = bar.getBoundingClientRect();
  const markers = _rail.querySelector('.plan-rail-markers');
  const tabH = (markers && markers.offsetHeight) || 24;
  _rail.style.setProperty('--plan-room', `${Math.max(160, Math.round(b.top - c.top - 56 - tabH - 6))}px`);
  const g = window.floatStack?.chatGutters?.();
  const fits = (side) => !!g && g[side].width >= GUTTER_MIN + 2 * GUTTER_PAD;
  const side = fits('left') ? 'left' : (fits('right') && !_lookoutInGutter() ? 'right' : '');
  if (side) {
    const w = Math.min(380, g[side].width - 2 * GUTTER_PAD);
    const rail = _rail.getBoundingClientRect();
    const x = side === 'left' ? Math.max(g.left.x0 + GUTTER_PAD, b.left - GUTTER_PAD - w)
      : Math.min(g.right.x1 - GUTTER_PAD - w, b.right + GUTTER_PAD);
    _setGutter({
      '--plan-gutter-left': `${Math.round(x - rail.left)}px`,
      '--plan-gutter-bottom': `${Math.round(rail.bottom - b.bottom)}px`,
      '--plan-gutter-w': `${Math.round(w)}px`,
      '--plan-gutter-h': `${Math.max(200, Math.round(b.bottom - Math.max(c.top, g.top) - 56))}px`,
    }, side);
  } else {
    _setGutter(null);
  }
}

/** Lookout pane open in right gutter. */
function _lookoutInGutter() {
  const pane = document.getElementById('lookout-pane');
  return !!pane && !pane.hidden && pane.classList.contains('lookout-pane-gutter');
}

function _placeSoon() {
  if (_placeQueued) return;
  _placeQueued = true;
  requestAnimationFrame(() => { _placeQueued = false; _place(); });
}

function _watchPlacement() {
  if (typeof MutationObserver === 'undefined') return;
  const container = document.getElementById('chat-container');
  const bar = container?.querySelector('.chat-input-bar');
  if (window.ResizeObserver) {
    const ro = new ResizeObserver(_placeSoon);
    for (const el of [container, bar]) if (el) ro.observe(el);
  }
  window.addEventListener('resize', _placeSoon);
  window.addEventListener('outis:lookout-pane', _placeSoon);
  let watched = null;
  const watchMessenger = () => {
    const m = document.getElementById('chat-messenger');
    if (!m || m === watched) return;
    watched = m;
    new MutationObserver(_placeSoon).observe(m, { attributes: true, attributeFilter: ['class', 'data-open', 'data-corner'] });
  };
  new MutationObserver(() => { watchMessenger(); _placeSoon(); })
    .observe(document.body, { attributes: true, attributeFilter: ['class'], childList: true });
  watchMessenger();
}

function _regEsc() {
  _unregEsc?.();
  _unregEsc = registerEscapeLayer(() => {
    _unregEsc = null;
    close();
  }, () => isOpen());
}

export function open() {
  if (!_ensure() || _rail.hidden) return;
  const was = isOpen();
  _rail.classList.add('plan-rail-open');
  _rail.querySelector('.plan-rail-markers')?.setAttribute('aria-expanded', 'true');
  _chip?.setAttribute('aria-expanded', 'true');
  if (!was) _regEsc();
  if (!was) window.dispatchEvent(new CustomEvent('outis:plan-rail-toggle', { detail: { open: true } }));
  if (!was && _plan) {
    _markSeenSoon();
    _drawMarkers();
    _drawPanel();
  }
  _panel.querySelector('[data-plan-close]')?.focus();
}

export function close() {
  if (!_rail) return;
  const hadFocus = !!_panel && _panel.contains(document.activeElement);
  const wasOpen = _rail.classList.contains('plan-rail-open');
  _rail.classList.remove('plan-rail-open');
  const host = _hosts.find(h => h.kind === 'rail');
  if (host?.edit) { _endEdit(host); _drawHost(host); }
  if (wasOpen) window.dispatchEvent(new CustomEvent('outis:plan-rail-toggle', { detail: { open: false } }));
  const markers = _rail.querySelector('.plan-rail-markers');
  markers?.setAttribute('aria-expanded', 'false');
  _chip?.setAttribute('aria-expanded', 'false');
  _unregEsc?.();
  _unregEsc = null;
  if (!_viewing() && (_viewChanges || _diffOpen)) _tuckChanges();
  else if (_plan && !_rail.hidden) _drawMarkers();
  if (hadFocus) {
    const target = (markers && markers.getClientRects().length) ? markers : _chip;
    target?.focus?.();
  }
}

/** Re-read chat's current plan (chat switch or forced). */
export async function refresh({ force = false } = {}) {
  const sid = _currentSid();
  if (sid === _sid && !force) return;
  const switched = sid !== _sid;
  if (switched) { _viewChanges = null; _diffOpen = false; _results = null; _resultsKey = ''; }
  _sid = sid;
  const seq = ++_seq;
  // the last chat's plan never shows (or answers) under this one, not even while its own loads
  if (switched || !sid) { _plan = null; _render(); _wantPings(); }
  if (!sid) return;
  let data = null;
  try { data = await plansApi.forChat(sid); } catch (_) { data = null; }
  if (seq !== _seq || sid !== _currentSid()) return;
  if (!data) return;
  const next = data.current || null;
  if (next && _plan && next.id === _plan.id && next.version !== _plan.version) {
    _plan = next;
    try { updatePlanCard(next); } catch (_) { /* no cards */ }
  }
  _plan = next;
  _markSeenSoon();
  _render();
  _watchBeat();
  _wantPings();
}

function _leadProject() {
  if (!_plan || !(_plan.steps || []).some(s => s.worker?.chat)) return '';
  try { return window.projectsModule?.projectOfChat?.(_sid)?.id || ''; } catch (_) { return ''; }
}
function _wantPings() { liveWant('plan-rail', !!_leadProject()); }
const _pinged = liveDebounce(() => refresh({ force: true }), 300);
onPing((ping) => { const pid = _leadProject(); if (pid && ping.project_id === pid) _pinged(); });

/** Plan changed elsewhere (card, plan tools, approve / drop). */
export function update(plan) {
  if (!plan || typeof plan.id !== 'string') return;
  const sid = _currentSid();
  if (plan.session_id && plan.session_id !== sid) return;
  if (_plan && _plan.id === plan.id) {
    if (plan.status === 'dropped') { refresh({ force: true }); return; }
    _plan = plan;
    _markSeenSoon();
    _render();
    return;
  }
  refresh({ force: true });
}

export function init() {
  if (!_ensure()) return;
  const history = document.getElementById('chat-history');
  if (history && !history._planRailObserved) {
    history._planRailObserved = true;
    _watchPlacement();
    window.addEventListener('outis:chat-switched', () => setTimeout(() => { if (_currentSid() !== _sid) refresh(); }, 0));
    window.addEventListener('outis:chat-blank', () => { if (_sid) refresh(); });
    setInterval(_watchBeat, WATCH_MS);
    document.addEventListener('visibilitychange', () => {
      if (!_visible()) return;
      _watchBeat();
      if (_viewing()) { _markSeenSoon(); _render(); }
      _armTick();
    });
    let wasBusy = _busy();
    window.addEventListener('outis:chat-busy-change', (e) => {
      const busy = !!e?.detail?.active;
      if (_currentSid() !== _sid) refresh();
      else if (wasBusy && !busy) refresh({ force: true });
      else if (_plan && _viewing()) _drawHosts();
      wasBusy = busy;
    });
    document.addEventListener('pointerdown', (e) => {
      if (!isOpen() || !_rail.classList.contains('plan-rail-tab') || _rail.classList.contains('plan-rail-gutter')) return;
      const t = e.target;
      if (!(t instanceof Element) || _rail.contains(t) || _chip?.contains(t)) return;
      if (t.closest('.app-context-menu, .modal, [role="dialog"], .styled-dialog, #toast, .ctx-detail-popup')) return;
      close();
    }, true);
    window.addEventListener('outis:vault-page-saved', (e) => {
      const d = e.detail || {};
      if (d.type === 'plan' || String(d.path || '').startsWith('Plans/')) setTimeout(() => refresh({ force: true }), 400);
    });
  }
  refresh({ force: true });
}

window.planRail = { open, close, refresh, update, isOpen, addHost, removeHost, currentPlan };

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init, { once: true });
else init();

export default { init, open, close, refresh, update, isOpen, addHost, removeHost, currentPlan };
