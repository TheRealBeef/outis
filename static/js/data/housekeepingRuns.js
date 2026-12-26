import { topToolWindowZ } from '../ui/window/toolWindowZOrder.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { layer as floatStackLayer } from '../ui/window/floatStack.js';
import { fmtDuration } from '../automations/util.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { el } from '../ui/widgets/dom.js';
import { subscribe as liveSubscribe, touches as liveTouches, connected as liveConnected } from '../ui/live.js';

const API = '/api/automations/housekeeping-runs';
const ACTIVE = new Set(['queued', 'running']);
export const HOUSEKEEPING_FOLLOW_BACKSTOP_MS = 30000;
const FIRST_READ_MS = 0;
const PING_READ_MS = 150;
const FEED_DOWN_MS = 3000;
const POLL_MAX_MS = 15 * 60 * 1000;
const MISSES_GONE = 3;
const CHIP = { removed: 'removed', deleted: 'removed' };
const UPKEEP = new Set(['summarised', 'index made', 'indexed']);


const _fetch = (url) => apiJson(url);
const _post = (url, body) => apiJson(url, { method: 'POST', body: body || {} });

const _plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

/** "3 removed, 1 updated" from a run record's items. */
export function recordSummary(rec) {
  const n = new Map();
  const items = rec?.items || [];
  const real = items.filter(it => !UPKEEP.has(it.change));
  (real.length ? real : items).forEach((it) => n.set(it.change, (n.get(it.change) || 0) + 1));
  return [...n].map(([k, v]) => `${v} ${k}`).join(', ');
}

/** Start run of caller's built-in automation: {run_id, automation_name, ...}. */
export function startHousekeeping(action, params = {}) {
  return _post(API, { action, params });
}

export async function getHousekeepingRun(runId) {
  return (await _fetch(`${API}/${encodeURIComponent(runId)}`)).run;
}

export async function undoHousekeeping(runId) {
  return (await _post(`${API}/${encodeURIComponent(runId)}/undo`)).run;
}

/** multi-round Tidy progress ("2/7"), else ''. */
export function progressCount(run) {
  const p = run?.record?.progress;
  return p && p.round ? `${p.round}/${p.rounds || p.round}` : '';
}

/**
 * Follow run until end; returns finished run (or last seen). onProgress(run) per read.
 * Reads on the run's `automations` / `status` pings (and resyncs), with a slow backstop; gives up after 15 min.
 */
export function waitForRun(runId, onProgress) {
  return new Promise((resolve) => {
    const until = Date.now() + POLL_MAX_MS;
    let run = null;
    let misses = 0;
    let busy = false;
    let again = false;
    let over = false;
    let soon = null;
    let lastRead = 0;
    const offs = [];
    const finish = (out) => {
      if (over) return;
      over = true;
      clearTimeout(soon); clearInterval(backstop); clearTimeout(cap);
      offs.forEach(off => { try { off(); } catch (_) { /* gone */ } });
      resolve(out);
    };
    const read = async () => {
      if (over) return;
      if (busy) { again = true; return; }
      busy = true;
      lastRead = Date.now();
      try {
        run = await getHousekeepingRun(runId);
      } catch (e) {
        if (/Unknown run|404/.test(e.message || '') && ++misses >= MISSES_GONE) {
          finish({ id: runId, status: 'skipped', record: null, gone: true });
        }
      } finally { busy = false; }
      if (over) return;
      if (run && !ACTIVE.has(run.status)) { finish(run); return; }
      if (run) { try { onProgress?.(run); } catch (_) { /* caller's label */ } }
      if (again) { again = false; read(); }
    };
    const later = (ms) => { clearTimeout(soon); soon = setTimeout(read, ms); };
    const onPing = (ping) => { if (ping.resync || liveTouches(ping, runId)) later(PING_READ_MS); };
    try { offs.push(liveSubscribe('automations', onPing), liveSubscribe('status', onPing)); } catch (_) { /* no feed: backstop */ }
    const backstop = setInterval(() => {
      if (!document.hidden && (!liveConnected() || Date.now() - lastRead >= HOUSEKEEPING_FOLLOW_BACKSTOP_MS)) read();
    }, FEED_DOWN_MS);
    const cap = setTimeout(() => finish(run), Math.max(0, until - Date.now()));
    later(FIRST_READ_MS);
  });
}

/**
 * Start ``action``, wait, then popup (or toast if nothing changed).
 * Callbacks: onDone, onUndone, onProgress (run). Throws when run can't start.
 */
export async function runHousekeeping(action, params = {}, { onDone, onUndone, onProgress, live = true } = {}) {
  const started = await startHousekeeping(action, params);
  return followRun(started, { onDone, onUndone, onProgress, live });
}

/** Follow a started run ({run_id, automation_id, automation_name}): live popup (step, elapsed, changes so far,
 * Stop) at once, then the result popup in its place. Returns the finished run, or null. */
export async function followRun(started, { onDone, onUndone, onProgress, live = true } = {}) {
  const pop = live ? showLiveRun({ id: started.run_id, automation_id: started.automation_id,
    automation_name: started.automation_name, status: 'running', record: {} }) : null;
  const run = await waitForRun(started.run_id, (r) => {
    if (!r.automation_name) r.automation_name = started.automation_name;
    if (pop?.isConnected) updateChatRunCard(pop.querySelector('.nb-job-card'), r);
    onProgress?.(r);
  });
  pop?.remove();
  if (run && !run.automation_name) run.automation_name = started.automation_name;
  if (!run || ACTIVE.has(run.status)) {
    window.uiModule?.showToast?.(`${started.automation_name}: still running; see Running > Activity.`);
    return null;
  }
  afterRun(run, { onUndone });
  try { onDone?.(run); } catch (_) { /* caller's refresh */ }
  return run;
}

/** Finished run: popup, or toast if nothing changed. */
export function afterRun(run, { onUndone } = {}) {
  if (!run || ACTIVE.has(run.status)) return null;
  const rec = run.record || {};
  if (run.status !== 'error' && !(rec.items || []).length && !(rec.organise?.findings || []).length) {
    const why = run.status === 'skipped' && run.result ? run.result : 'nothing to change.';
    window.uiModule?.showToast?.(`${run.automation_name}: ${why}`);
    return null;
  }
  return showHousekeepingResult(run, { onUndone });
}

function _headline(run) {
  if (run.status === 'error') return `${run.automation_name} failed`;
  if (run.record?.undone) return `${run.automation_name}: undone`;
  return `${run.automation_name} finished`;
}

export async function undoHousekeepingStep(runId, step) {
  return (await _post(`${API}/${encodeURIComponent(runId)}/undo/${encodeURIComponent(step)}`)).run;
}

export async function undoOrganiseOp(runId, n) {
  return (await _post(`${API}/${encodeURIComponent(runId)}/undo-op/${encodeURIComponent(n)}`)).run;
}

const _canUndo = (run) => (run.record?.undo || []).length > 0 && !run.record?.undone && !ACTIVE.has(run.status);

function _oneUndoBtn(label, key, onClick) {
  const b = el('button', 'doc-action-icon-btn hk-one-undo');
  b.type = 'button';
  b.dataset.hkKey = key;
  b.title = 'Put back this change';
  b.setAttribute('aria-label', `Undo: ${label}`);
  b.innerHTML = UNDO_ICON;
  b.addEventListener('click', async (e) => {
    e.preventDefault();
    e.stopPropagation();
    b.disabled = true;
    try { await onClick(); } finally { if (b.isConnected) b.disabled = false; }
  });
  return b;
}

function _changeLi(it, rec, view) {
  const li = el('li', 'nb-job-page');
  li.appendChild(el('span', 'draft-card-chip nb-job-change-' + (CHIP[it.change] || it.change), it.change));
  li.appendChild(el('span', '', it.label));
  const was = it.before && it.after ? `${it.before} → ${it.after}` : (it.before || it.after || '');
  if (was) li.appendChild(el('span', 'nb-job-reason', it.change === 'updated' || it.change === 'retitled' ? `was: ${it.before}` : was));
  const step = Number.isInteger(it.step) ? (rec.undo || [])[it.step] : null;
  if (step && view) {
    if (step.undone) li.appendChild(el('span', 'hk-undone', '(undone)'));
    else if (view.open) li.appendChild(_oneUndoBtn(it.label, `step:${it.step}`, () => view.undo('step', it.step)));
  }
  return li;
}

function _itemsEl(rec, view) {
  const wrap = el('div', 'nb-job-report');
  const loose = (rec.ops || []).length ? (rec.items || []).filter(it => !Number.isInteger(it.op)) : (rec.items || []);
  if ((rec.ops || []).length) wrap.appendChild(_opsEl(rec, view));
  if (!loose.length) return _notesEl(wrap, rec);
  const more = (rec.ops || []).length ? 0 : (rec.more || 0);
  const main = loose.filter(it => !UPKEEP.has(it.change));
  const upkeep = loose.filter(it => UPKEEP.has(it.change));
  const shown = main.length ? main : upkeep;
  wrap.appendChild(el('div', 'draft-card-label', (rec.ops || []).length ? `Other changes (${shown.length})` : `${_plural(shown.length + more, 'change')}`));
  const ul = el('ul', 'nb-job-pages');
  shown.forEach((it) => ul.appendChild(_changeLi(it, rec, view)));
  if (more) ul.appendChild(el('li', 'nb-job-page nb-job-reason', `… and ${more} more (see Running > Activity)`));
  wrap.appendChild(ul);
  if (main.length && upkeep.length) {
    const det = el('details', 'nb-job-all-steps hk-upkeep');
    det.appendChild(el('summary', 'draft-card-note', `${_plural(upkeep.length, 'upkeep change')} (page cards, folder indexes)`));
    const ul2 = el('ul', 'nb-job-pages');
    upkeep.forEach((it) => ul2.appendChild(_changeLi(it, rec, view)));
    det.appendChild(ul2);
    wrap.appendChild(det);
  }
  return _notesEl(wrap, rec);
}

function _opsEl(rec, view) {
  const wrap = el('div', 'hk-ops');
  const ops = rec.ops || [];
  wrap.appendChild(el('div', 'draft-card-label', _plural(ops.length, 'change')));
  const ul = el('ul', 'nb-job-pages');
  ops.forEach((op) => {
    const li = el('li', 'nb-job-page');
    li.appendChild(el('span', 'draft-card-chip', op.op));
    li.appendChild(el('span', '', op.titles || ''));
    if (op.reason) li.appendChild(el('span', 'nb-job-reason', op.reason));
    if (op.undone) li.appendChild(el('span', 'hk-undone', '(undone)'));
    else if (view?.open) li.appendChild(_oneUndoBtn(`${op.op} ${op.titles || ''}`, `op:${op.n}`, () => view.undo('op', op.n)));
    ul.appendChild(li);
  });
  wrap.appendChild(ul);
  return wrap;
}

function _notesEl(wrap, rec) {
  if ((rec.skipped || []).length) wrap.appendChild(el('div', 'draft-card-note', `Skipped: ${rec.skipped.slice(0, 5).map(_skipText).join('; ')}`));
  const retry = rec.retry || [];
  if (retry.length) {
    const txt = retry.slice(0, 5).map((r) => `${r.item} (try ${r.try} of ${r.of}: ${r.why})`).join('; ');
    wrap.appendChild(el('div', 'draft-card-note', `To try again next run: ${txt}${retry.length > 5 ? ` and ${retry.length - 5} more` : ''}`));
  }
  const gave = rec.gave_up || [];
  if (gave.length) {
    const txt = gave.slice(0, 5).map((g) => `${g.item} (${g.why})`).join('; ');
    wrap.appendChild(el('div', 'draft-card-note', `Given up until it changes: ${txt}${gave.length > 5 ? ` and ${gave.length - 5} more` : ''}`));
  }
  return wrap;
}

function _skipText(x) {
  if (!x || typeof x !== 'object') return String(x ?? '');
  return [x.op, x.titles, x.why ? `(${x.why})` : ''].filter(Boolean).join(' ');
}

const VERDICT = { keep: 'kept', report: 'reported for you to check', undo: 'undone (clearly worse)' };

/** Organise run's review verdict and first findings. */
function _organiseEl(rec) {
  const wrap = el('div', 'nb-job-report');
  const rv = rec.review;
  if (rv?.verdict) {
    wrap.appendChild(el('div', 'draft-card-label', `Review: ${VERDICT[rv.verdict] || rv.verdict}`));
    if (rv.reason || rv.note) wrap.appendChild(el('div', 'draft-card-note', rv.reason || rv.note));
  }
  const hr = rec.organise?.hunk_review;
  if (hr && (hr.reviewed || hr.unreviewed || hr.off)) {
    const bits = [['accepted', hr.accepted], ['rejected', hr.rejected], ['edited', hr.edited], ['not reviewed', hr.unreviewed]]
      .filter(([, v]) => v).map(([k, v]) => `${v} ${k}`);
    wrap.appendChild(el('div', 'draft-card-label', 'Change review'));
    wrap.appendChild(el('div', 'draft-card-note', [...bits, hr.off].filter(Boolean).join(' · ')));
    const rows = [...(rec.ops || []), ...(rec.skipped || [])]
      .flatMap(o => (o.review || []).filter(r => r.verdict === 'reject' || r.verdict === 'edit')
        .map(r => `${o.titles || o.op}: ${r.verdict === 'edit' ? 'edited' : 'rejected'}, ${r.reason || ''}`));
    if (rows.length) {
      const ul = el('ul', 'nb-job-pages');
      rows.slice(0, 4).forEach((t) => { const li = el('li', 'nb-job-page'); li.appendChild(el('span', 'nb-job-reason', t)); ul.appendChild(li); });
      wrap.appendChild(ul);
    }
  }
  const found = rec.organise?.findings || [];
  if (found.length) {
    wrap.appendChild(el('div', 'draft-card-label', 'Findings'));
    const ul = el('ul', 'nb-job-pages');
    found.slice(0, 4).forEach((f) => { const li = el('li', 'nb-job-page'); li.appendChild(el('span', 'nb-job-reason', f)); ul.appendChild(li); });
    wrap.appendChild(ul);
  }
  return wrap;
}

function _undoneNote(u) {
  return `Undone: ${_plural(u.undone || 0, 'change')} put back` + (u.conflicts ? `; ${u.conflicts} changed again since and left as they are.` : '.');
}

const STATUS_LABEL = { queued: 'queued', running: 'running', success: 'done', skipped: 'nothing to do', error: 'failed', aborted: 'stopped', partial: 'partly done' };
const STATUS_CLASS = { success: 'done', skipped: 'done', error: 'failed', aborted: 'failed', partial: 'failed' };
const CARD_ICON = icon('sparkles', { size: 14 });

const STEP_LABEL = { cards: 'updating page cards', cluster: 'grouping pages', global: 'planning folders',
  local: 'planning changes', boundary: 'checking across groups', apply: 'applying changes', index: 'folder index pages',
  tags: 'tags', harvest: 'harvesting', pages: 'pages' };

const WAITING = { foreground: "waiting for the model: you're using Outis" };

/** Live line: "Step 4 of 41 · cluster 2/35 (12 items) · 3 changes so far · 1m 12s". */
function _progressText(run) {
  if (run.status === 'queued') return 'Waiting to start (another run or the model is busy)…';
  const p = run.record?.progress;
  const bits = [];
  if (p?.round) bits.push(`Step ${p.round}${p.rounds ? ` of ${p.rounds}` : ''}`);
  const now = String(run.result || '').replace(/^Round \d+\/\d+:\s*/, '').trim();
  const what = p?.text || (p?.step ? STEP_LABEL[p.step] || p.step : '');
  if (what) bits.push(what);
  if (now && now !== what) bits.push(now);
  if (run.waiting) bits.push(WAITING[run.waiting] || 'waiting for the model');
  const done = (run.record?.ops || []).length
    || (run.record?.items || []).filter(it => !UPKEEP.has(it.change)).length;
  if (done) bits.push(`${_plural(done, 'change')} so far`);
  const since = Date.parse(run.started_at || '');
  if (!Number.isNaN(since)) bits.push(fmtDuration(Date.now() - since));
  return bits.join(' · ') || 'Starting…';
}

/**
 * Fill run card (popup or chat). opts: {chat, popup, onChange(run), onUndone(run), onClose()}.
 * Rebuild keeps focus (data-hk-key); ``focusAfter`` = fallback keys.
 */
function _fillCard(card, run, opts = {}, focusAfter = null) {
  const rec = run.record || {};
  const active = ACTIVE.has(run.status);
  const had = card.contains(document.activeElement) ? document.activeElement.dataset?.hkKey : '';
  card.replaceChildren();
  card.dataset.runId = run.id;
  card.dataset.status = rec.undone ? 'undone' : run.status;
  if (opts.chat) {
    const head = el('div', 'draft-card-head');
    head.insertAdjacentHTML('beforeend', CARD_ICON);
    head.appendChild(el('span', 'draft-card-title', run.automation_name || 'Organise'));
    head.appendChild(el('span', 'draft-card-chip nb-job-status nb-job-status-' + (STATUS_CLASS[run.status] || run.status),
      rec.undone ? 'undone' : (STATUS_LABEL[run.status] || run.status)));
    if (card.dataset.live === '1') {
      const close = el('button', 'doc-action-icon-btn nb-run-popup-close');
      close.type = 'button';
      close.title = 'Hide (the run goes on; its result still shows)';
      close.setAttribute('aria-label', 'Hide');
      close.innerHTML = CLOSE_ICON;
      close.addEventListener('click', () => card.closest('.hk-live-popup')?.remove());
      head.appendChild(close);
    }
    card.appendChild(head);
  }
  const note = el('div', 'draft-card-note', rec.undone ? _undoneNote(rec.undone) : '');
  note.setAttribute('aria-live', 'polite');
  note.tabIndex = -1;
  note.dataset.hkKey = 'note';
  const refresh = (next, after) => {
    if (!next) return;
    _fillCard(card, next, opts, after);
    try { opts.onChange?.(next); } catch (_) { /* caller's title */ }
  };
  if (active) {
    card.appendChild(el('div', 'draft-card-summary hk-run-progress', _progressText(run)));
  } else {
    const sameAsError = run.status === 'error' && run.error && String(run.error).trim() === String(run.result || '').trim();
    if (run.result && !sameAsError) card.appendChild(el('div', 'draft-card-summary', run.result));
    if (run.status === 'error' && run.error) card.appendChild(el('div', 'draft-card-error nb-job-failed', run.error));
    const view = {
      open: _canUndo(run),
      undo: async (kind, key) => {
        note.textContent = 'Undoing…';
        try {
          const next = kind === 'op' ? await undoOrganiseOp(run.id, key) : await undoHousekeepingStep(run.id, key);
          refresh(next, _nextUndoKeys(card, `${kind}:${key}`));
          try { opts.onUndone?.(next); } catch (_) { /* caller's refresh */ }
        } catch (err) {
          note.textContent = err.message || 'Undo failed';
        }
      },
    };
    card.appendChild(_itemsEl(rec, view));
    if (rec.organise || rec.review) card.appendChild(_organiseEl(rec));
  }
  card.appendChild(note);
  const actions = el('div', 'draft-card-actions');
  const btn = (label, cls, fn, key) => {
    const b = el('button', 'memory-toolbar-btn draft-card-btn' + (cls ? ' ' + cls : ''), label);
    b.type = 'button';
    b.dataset.hkKey = key;
    b.addEventListener('click', async (e) => {
      e.preventDefault();
      e.stopPropagation();
      b.disabled = true;
      try { await fn(); } finally { if (b.isConnected) b.disabled = false; }
    });
    actions.appendChild(b);
    return b;
  };
  if (active && opts.chat) {
    btn('Stop', '', async () => {
      try { await _post(`/api/automations/${encodeURIComponent(run.automation_id)}/stop`); note.textContent = 'Stopping… what it applied keeps its Undo.'; }
      catch (err) { note.textContent = err.message || 'Could not stop'; }
    }, 'stop');
  }
  if (!active && _canUndo(run) && !run.record?.step_undo_only) {
    btn('Undo this run', 'nb-job-undo', async () => {
      note.textContent = 'Undoing…';
      try {
        const out = await undoHousekeeping(run.id);
        refresh(out, ['note']);
        try { opts.onUndone?.(out); } catch (_) { /* caller's refresh */ }
      } catch (err) {
        note.textContent = err.message || 'Undo failed';
      }
    }, 'undo-run');
  }
  if (!active && opts.chat) {
    btn('Dismiss', '', async () => {
      try {
        await _post(`${API}/${encodeURIComponent(run.id)}/dismiss`);
        const next = _dismissFocus(card);
        card.remove();
        next?.focus();
      } catch (err) { note.textContent = err.message || 'Could not dismiss'; }
    }, 'dismiss');
  }
  const openBtn = btn(opts.popup ? 'Open in Automations' : 'Automation', 'nb-job-open-automation', async () => {
    opts.onClose?.();
    window.automationsModule?.openAutomations?.(run.automation_id, { runId: run.id });
  }, 'open');
  openBtn.title = "Open this run in Automations: its steps (stages, model calls, changes) and details";
  card.appendChild(actions);
  _refocus(card, focusAfter || (had ? [had, 'note'] : null));
}

function _nextUndoKeys(card, key) {
  const all = [...card.querySelectorAll('.hk-one-undo')].map(b => b.dataset.hkKey);
  const i = all.indexOf(key);
  return [...all.slice(i + 1), ...all.slice(0, Math.max(i, 0)).reverse(), 'undo-run', 'note'];
}

function _refocus(card, keys) {
  if (!keys || !card.isConnected) return;
  for (const k of keys) {
    const el = card.querySelector(`[data-hk-key="${CSS.escape(k)}"]`);
    if (el && !el.disabled) { el.focus(); return; }
  }
}

function _dismissFocus(card) {
  const sib = (el, dir) => { let s = el[dir]; while (s && !s.matches?.('.nb-job-card')) s = s[dir]; return s; };
  const other = sib(card, 'nextElementSibling') || sib(card, 'previousElementSibling');
  return other?.querySelector('button:not([disabled])') || document.getElementById('message');
}

/** chat-started Tidy / Harvest run card (live progress, Stop, Undo). */
export function buildChatRunCard(run, { live = false } = {}) {
  const card = el('div', 'draft-card nb-job-card hk-chat-card');
  card.setAttribute('role', 'group');
  card.setAttribute('aria-label', run.automation_name || 'Organise run');
  if (live) card.dataset.live = '1';
  _fillCard(card, run, { chat: true });
  return card;
}

export function updateChatRunCard(card, run) {
  if (!card) return;
  const status = run.record?.undone ? 'undone' : run.status;
  const line = card.querySelector('.hk-run-progress');
  if (ACTIVE.has(run.status) && card.dataset.status === status && line) {
    const text = _progressText(run);
    if (line.textContent !== text) line.textContent = text;
    return;
  }
  _fillCard(card, run, { chat: true });
}

/** Runs started from chat ``sid`` (newest first). */
export async function chatRuns(sid) {
  return (await _fetch(`${API}?session_id=${encodeURIComponent(sid)}&limit=10`)).runs || [];
}

/** Popup with the run's live card (step, elapsed, Stop) while it goes; × only hides it. */
export function showLiveRun(run) {
  const layer = floatStackLayer('nb-run-popups');
  layer.querySelector(`.nb-run-popup[data-run-id="${CSS.escape(run.id)}"]`)?.remove();
  const pop = el('div', 'nb-run-popup hk-run-popup hk-live-popup');
  pop.dataset.runId = run.id;
  pop.setAttribute('role', 'status');
  pop.setAttribute('aria-label', `${run.automation_name || 'Run'} running`);
  const card = buildChatRunCard(run, { live: true });
  pop.appendChild(card);
  layer.appendChild(pop);
  return pop;
}

/** After-action popup for finished run (no backdrop). */
export function showHousekeepingResult(run, { onUndone } = {}) {
  const layer = floatStackLayer('nb-run-popups');
  layer.querySelector(`.nb-run-popup[data-run-id="${CSS.escape(run.id)}"]`)?.remove();
  const pop = el('div', 'nb-run-popup hk-run-popup');
  pop.dataset.runId = run.id;
  pop.setAttribute('role', 'dialog');
  const head = el('div', 'nb-run-popup-head');
  const title = el('strong', 'nb-run-popup-title', _headline(run));
  head.appendChild(title);
  const sum = el('span', 'nb-run-popup-sum', recordSummary(run.record));
  head.appendChild(sum);
  const close = el('button', 'doc-action-icon-btn nb-run-popup-close');
  close.type = 'button';
  close.title = 'Close';
  close.setAttribute('aria-label', 'Close');
  close.innerHTML = icon('x', { size: 12 });
  head.appendChild(close);
  pop.setAttribute('aria-label', _headline(run));
  pop.appendChild(head);
  let unreg = () => {};
  const done = () => { unreg(); pop.remove(); };
  const card = el('div', 'draft-card nb-job-card');
  _fillCard(card, run, {
    popup: true, onUndone, onClose: done,
    onChange: (next) => {
      title.textContent = _headline({ ...run, ...next, automation_name: next.automation_name || run.automation_name });
      sum.textContent = recordSummary(next.record);
    },
  });
  pop.appendChild(card);
  close.addEventListener('click', done);
  layer.appendChild(pop);
  // Escape closes only while no window opened over it.
  unreg = registerEscapeLayer(done, () => pop.isConnected
    && (parseInt(layer.style.zIndex, 10) || 0) > topToolWindowZ());
  return pop;
}

const CLOSE_ICON = icon('x', { size: 12 });
const UNDO_ICON = icon('undo-2', { size: 12 });

/** Toast for route-recorded runs; Undo undoes all, onUndone() after. */
export function showUndoToast(msg, runs, { onUndone } = {}) {
  const list = (runs || []).filter(r => r?.id && (r.record?.undo || []).length && !r.record?.undone);
  if (!list.length) { window.uiModule?.showToast?.(msg); return; }
  try {
    window.uiModule?.undoToastFor?.(msg, async () => {
        const total = { undone: 0, conflicts: 0 };
        for (const r of list) {
          try {
            const u = (await undoHousekeeping(r.id))?.record?.undone || {};
            total.undone += u.undone || 0;
            total.conflicts += u.conflicts || 0;
          } catch (_) { total.conflicts += 1; }
        }
        window.uiModule?.showToast?.(_undoneNote(total));
        try { onUndone?.(total); } catch (_) { /* caller's refresh */ }
      });
  } catch (_) { /* no toast */ }
}

const housekeepingRuns = { followRun, showLiveRun, showUndoToast, runHousekeeping, startHousekeeping, waitForRun, afterRun, showHousekeepingResult, getHousekeepingRun, undoHousekeeping, undoHousekeepingStep, undoOrganiseOp, recordSummary, progressCount, buildChatRunCard, updateChatRunCard, chatRuns };
if (typeof window !== 'undefined') window.housekeepingRuns = housekeepingRuns;
export default housekeepingRuns;
