import { esc } from './escape.js';
import { icon } from './icons.js';
import ticker, { fmtElapsed, toMs } from './ticker.js';
import { apiJson } from '../boot/http.js';

export const LIVE_STATES = Object.freeze(['queued', 'preparing', 'running', 'waiting', 'waiting_you', 'paused']);
export const BACKSTOP_MS = 60 * 1000;
const SPIN_STATES = new Set(['preparing', 'running', 'pending']);
const WORK_FIRST_READ_MS = 1000;
const WORK_GIVE_UP_MS = 2 * BACKSTOP_MS;
const ACTION_ICON = { stop: 'square', cancel: 'x', answer: 'message-square', resume: 'play', open: 'external-link', run_anyway: 'play' };
const _FOLLOWS = new Set(['open', 'answer']);
const CLAIM_TITLE = "The agent's own report, not counted by Outis";

export function isLive(state) { return LIVE_STATES.includes(state); }

/** The record waits for the user. */
export const asksYou = (r) => r?.state === 'waiting_you' || (r?.state === 'waiting' && r?.reason === 'you');

/** "2 running · 1 queued · 1 waiting for you · 1 paused" for a list of records. */
export function countWords(rows) {
  const n = (f) => rows.filter(f).length;
  const you = n(asksYou), held = n(r => r.state === 'paused');
  const queued = n(r => r.state === 'queued');
  const on = n(r => isLive(r.state)) - you - held - queued;
  return [on > 0 ? `${on} running` : '', queued ? `${queued} queued` : '', you ? `${you} waiting for you` : '', held ? `${held} paused` : ''].filter(Boolean).join(' · ');
}

/** Record id from a "<kind>:<id>" key. */
function _idOf(key) { const s = String(key || ''); const i = s.indexOf(':'); return i < 0 ? s : s.slice(i + 1); }

function _safeHref(href) {
  const h = String(href || '');
  return (h.startsWith('#') || (h.startsWith('/') && !h.startsWith('//'))) ? h : '';
}

function _progressText(p) {
  if (p.label) return String(p.label);
  const unit = p.unit ? ` ${p.unit}` : '';
  if (p.source === 'model') return `agent reports ${p.done ?? '?'}${p.total != null ? `/${p.total}` : ''}${unit}`;
  return p.total != null ? `${p.done ?? 0} of ${p.total}${unit}` : `${p.done ?? ''}${unit}`;
}

const SEP = '<span class="automation-run-meta-sep" aria-hidden="true">·</span>';

/** Progress entries: facts first, then model entries marked as the agent's report. '' when none. */
export function progressHtml(list) {
  const items = (Array.isArray(list) ? list : []).filter(p => p && typeof p === 'object' && (p.label || p.done != null || p.total != null));
  if (!items.length) return '';
  const facts = items.filter(p => p.source !== 'model');
  const model = items.filter(p => p.source === 'model');
  const parts = [
    ...facts.map(p => `<span class="status-fact" data-source="facts">${esc(_progressText(p))}</span>`),
    ...model.map(p => `<span class="status-claim" data-source="model" title="${esc(CLAIM_TITLE)}">${esc(_progressText(p))}</span>`),
  ];
  return `<span class="status-progress">${parts.join(SEP)}</span>`;
}

/** Elapsed counter for a record ('' without started_at). Frozen when ended_at is set or the state is over. */
export function elapsedHtml(rec) {
  const since = toMs(rec?.started_at);
  if (isNaN(since)) return '';
  let until = toMs(rec.ended_at);
  if (isNaN(until) && !isLive(rec.state) && rec.state !== 'pending') {
    until = toMs(rec.since);
    if (isNaN(until)) until = Date.now();
  }
  const end = isNaN(until) ? Date.now() : until;
  return `<span class="status-elapsed" data-since="${since}"${isNaN(until) ? '' : ` data-until="${until}"`}>${esc(fmtElapsed(end - since))}</span>`;
}

function _stepsHtml(steps, compact) {
  const n = Number(steps?.n) || 0;
  if (!n) return '';
  const cur = !compact && steps.current ? ` · ${esc(steps.current)}` : '';
  return `<span class="status-steps">${n} step${n === 1 ? '' : 's'}${cur}</span>`;
}

function _actionHtml(rec, compact) {
  return [rec?.action, ...(rec?.more_actions || [])].map(a => _oneAction(rec, a, compact)).join('');
}

function _oneAction(rec, a, compact) {
  if (!a?.kind || !a.label) return '';
  const href = _FOLLOWS.has(a.kind) ? _safeHref(a.href || rec.href) : '';
  const lbl = esc(a.label);
  return `<button type="button" class="memory-toolbar-btn status-action" data-status-act="${esc(a.kind)}"${href ? ` data-href="${esc(href)}"` : ''}`
    + `${compact ? ` aria-label="${lbl}" title="${lbl}"` : ''}>${icon(ACTION_ICON[a.kind] || 'play', { size: 11 })}${compact ? '' : `<span>${lbl}</span>`}</button>`;
}

function _optsAttr(o) {
  const flags = `${o.action ? 'a' : ''}${o.progress ? 'p' : ''}${o.detail ? 'd' : ''}${o.compact ? 'c' : ''}`;
  return ` data-status-opts="${flags}"`;
}

function _optsOf(el) {
  const f = el?.dataset?.statusOpts ?? 'ap';
  return { action: f.includes('a'), progress: f.includes('p'), detail: f.includes('d'), compact: f.includes('c') };
}

/**
 * The state pill: dot / spinner + server label. `dot: false` = label only; `title` = tooltip.
 * Classes `project-badge run-badge` carry the run-state colours (projects run control draws the same pill).
 */
export function badgeHtml(rec, { dot = true, title = '' } = {}) {
  if (!rec?.state) return '';
  const state = String(rec.state);
  const spin = SPIN_STATES.has(state) && !rec.ended_at;
  const lead = !dot ? '' : (spin ? '<span class="status-spin" data-status-spin aria-hidden="true"></span>'
    : `<span class="project-worker-dot status-dot" data-state="${esc(state)}" aria-hidden="true"></span>`);
  const label = rec.label ? `<span class="status-label">${esc(rec.label)}</span>` : '';
  return `<span class="project-badge run-badge status-badge" data-state="${esc(state)}" data-reason="${esc(rec.reason || '')}"`
    + `${title ? ` title="${esc(title)}"` : ''}>${lead}${label}</span>`;
}

/** One chip: state dot / spinner, server label, steps, elapsed, progress, its actions. */
export function chipHtml(rec, { action = true, progress = true, detail = false, compact = false } = {}) {
  if (!rec?.state) return '';
  const state = String(rec.state);
  const badge = badgeHtml(rec);
  const prog = progress && !compact ? progressHtml(rec.progress) : '';
  const timed = !!prog && (rec.progress || []).some(p => p?.source !== 'model' && p?.unit === 'hours');
  const meta = [_stepsHtml(rec.steps, compact), timed ? '' : elapsedHtml(rec)].filter(Boolean);
  const detailBits = detail && !compact ? [rec.detail, rec.phase?.detail].filter(Boolean).map(t => esc(t)) : [];
  if (detailBits.length) meta.push(`<span class="status-detail">${detailBits.join(' · ')}</span>`);
  const tip = [rec.title, rec.detail].filter(Boolean).join(' · ');
  const busy = state === 'pending' ? ' role="status" aria-busy="true"' : '';
  return `<span class="status-chip${compact ? ' is-compact' : ''}" data-status-key="${esc(rec.key || '')}" data-kind="${esc(rec.kind || '')}"`
    + ` data-id="${esc(rec.id ?? _idOf(rec.key))}" data-state="${esc(state)}" data-reason="${esc(rec.reason || '')}"`
    + `${rec.href && _safeHref(rec.href) ? ` data-href="${esc(_safeHref(rec.href))}"` : ''}${tip ? ` title="${esc(tip)}"` : ''}`
    + `${_optsAttr({ action, progress, detail, compact })}${busy}>`
    + badge
    + (meta.length ? `<span class="status-meta">${meta.join(SEP)}</span>` : '')
    + (meta.length && prog ? SEP : '') + prog
    + (action ? _actionHtml(rec, compact) : '')
    + '</span>';
}

let _spinner = null;
function _spin(slot) {
  const put = (mod) => {
    if (!slot.isConnected || !slot.hasAttribute('data-status-spin')) return;
    try {
      const wp = mod.createWhirlpool(12);
      wp.element.classList.add('status-spin');
      wp.element.style.margin = '0';
      slot.replaceWith(wp.element);
    } catch (_) { slot.removeAttribute('data-status-spin'); }
  };
  if (_spinner) { put(_spinner); return; }
  import('./spinner.js').then((m) => { _spinner = m; put(m); }).catch(() => {});
}

/** Spinners and clocks for every chip under `root` (call after drawing chipHtml into it). */
export function mount(root) {
  if (!root?.querySelectorAll) return;
  root.querySelectorAll('[data-status-spin]').forEach(_spin);
  ticker.scan(root, '.status-elapsed[data-since]');
}

function _chipIn(root, key) {
  if (!root) return null;
  if (root.matches?.(`.status-chip[data-status-key="${CSS.escape(key)}"]`)) return root;
  return root.querySelector?.(`.status-chip[data-status-key="${CSS.escape(key)}"]`) || null;
}

/** Patch one chip (by `rec.key`) in place with its new record; its drawing options stay. Returns the chip or null. */
export function update(root, rec, opts = null) {
  const el = _chipIn(root, rec?.key || '');
  if (!el) return null;
  const o = opts || _optsOf(el);
  const sig = JSON.stringify([rec, o]);
  if (el._statusSig === sig) return el;
  const html = chipHtml(rec, o);
  const tpl = document.createElement('template');
  tpl.innerHTML = html;
  const next = tpl.content.firstElementChild;
  if (!next) { el.remove(); return null; }
  el.querySelectorAll('.status-elapsed').forEach(x => ticker.remove(x));
  next._statusSig = sig;
  el.replaceWith(next);
  mount(next);
  return next;
}

/** Default action: `open` and `answer` follow href; others POST /api/status/{kind}/{id}/{action}. Returns the new record or null. */
export async function runAction({ action, kind, id, href } = {}) {
  if (_FOLLOWS.has(action)) {
    const h = _safeHref(href);
    if (h.startsWith('#')) window.location.hash = h.slice(1);
    else if (h) window.location.assign(h);
    return null;
  }
  const out = await apiJson(`/api/status/${encodeURIComponent(kind)}/${encodeURIComponent(id)}/${encodeURIComponent(action)}`, { method: 'POST', body: {} });
  return out?.record || (out?.state ? out : null);
}

/**
 * Clicks on chip actions under `root`. `handler({action, kind, id, key, href, chip, button})` replaces the default
 * (runAction + update in place). Returns unbind().
 */
export function onAction(root, handler = null) {
  if (!root?.addEventListener) return () => {};
  const fn = async (e) => {
    const btn = e.target.closest?.('[data-status-act]');
    if (!btn || !root.contains(btn)) return;
    const chip = btn.closest('.status-chip');
    if (!chip) return;
    e.preventDefault();
    e.stopPropagation();
    const ctx = { action: btn.dataset.statusAct, kind: chip.dataset.kind, id: chip.dataset.id, key: chip.dataset.statusKey,
      href: btn.dataset.href || chip.dataset.href || '', chip, button: btn };
    if (handler) { await handler(ctx); return; }
    btn.disabled = true;
    try {
      const rec = await runAction(ctx);
      if (rec?.key) update(root, rec);
    } catch (err) {
      import('./ui.js?v=20261027b9').then(m => m.default.showError(err?.message || 'Not done.')).catch(() => {});
    } finally { if (btn.isConnected) btn.disabled = false; }
  };
  root.addEventListener('click', fn);
  return () => root.removeEventListener('click', fn);
}

/**
 * Working signal step: phase 'pending' (clicked, nothing live yet) | 'live' (record live) | 'done' (left live: clear).
 * A non-live record before any live one keeps 'pending' (the last run's end, read before this one began).
 */
export function workStep(phase, rec) {
  if (rec && isLive(rec.state)) return 'live';
  return phase === 'live' ? 'done' : (phase || 'pending');
}

/** The record a bound control waits for, out of `records` (+ the chat's `turn`). */
export function pickWork(records, { sessionId = '', key = '', kind = '', turn = null } = {}) {
  const all = [...(Array.isArray(records) ? records : []), ...(turn ? [turn] : [])].filter(r => r && r.state);
  if (key) return all.find(r => r.key === key) || null;
  let rows = all;
  if (sessionId) rows = rows.filter(r => r.session_id === sessionId || (r.kind === 'chat_turn' && r.id === sessionId));
  if (kind) rows = rows.filter(r => r.kind === kind);
  else if (sessionId) {
    const own = rows.find(r => r.kind === 'chat_turn');
    if (own) return own;
  }
  const live = rows.filter(r => isLive(r.state));
  const newest = (xs) => xs.slice().sort((a, b) => (toMs(b.started_at) || 0) - (toMs(a.started_at) || 0))[0] || null;
  return newest(live) || newest(rows);
}

async function _readWork(opts) {
  if (opts.sessionId) {
    const out = await apiJson(`/api/status/chat/${encodeURIComponent(opts.sessionId)}`);
    return pickWork(out?.records, { ...opts, turn: out?.turn || null });
  }
  const out = await apiJson('/api/status');
  return pickWork(out?.records, opts);
}

let _live = null;
async function _liveModule() {
  if (!_live) _live = await import('../live.js');
  return _live;
}

/**
 * Working signal on a control that hands work to the agent (§2g): a click shows a pending chip at once; the first
 * live record (`status` ping, then GET) replaces it; it clears when that record leaves a live state.
 * opts: {sessionId, key, kind, slot (element the chip goes in; default: right after the button), match(rec)}.
 * Fires `outis:status-work` on the button ({phase, record}). Returns unbind().
 */
export function bindWork(button, opts = {}) {
  if (!button?.addEventListener) return () => {};
  const w = _work(button, opts);
  const onClick = () => w.start();
  button.addEventListener('click', onClick);
  return () => { button.removeEventListener('click', onClick); w.stop(); };
}

/**
 * The same working signal started now, with no click (work already handed over, e.g. a card's answer posted).
 * `anchor`: the element events fire on and the chip follows (unless opts.slot). Returns stop().
 */
export function trackWork(anchor, opts = {}) {
  if (!anchor?.dispatchEvent) return () => {};
  const w = _work(anchor, opts);
  w.start();
  return w.stop;
}

function _work(button, { sessionId = '', key = '', kind = '', slot = null, match = null } = {}) {
  let run = null;
  const opts = { sessionId: String(sessionId || ''), key: String(key || ''), kind: String(kind || '') };

  const emit = (phase, record) => {
    try { button.dispatchEvent(new CustomEvent('outis:status-work', { detail: { phase, record } })); } catch (_) { /* old browsers */ }
  };

  const stop = () => {
    if (!run) return;
    const r = run;
    run = null;
    clearTimeout(r.first); clearInterval(r.backstop); clearTimeout(r.giveUp);
    try { r.unsub?.(); } catch (_) { /* gone */ }
    r.box?.querySelectorAll('.status-elapsed').forEach(x => ticker.remove(x));
    r.box?.remove();
  };

  const draw = (rec) => {
    if (!run?.box) return false;
    const sig = JSON.stringify(rec);
    if (run.box._statusSig === sig) return false;
    run.box.querySelectorAll('.status-elapsed').forEach(x => ticker.remove(x));
    run.box.innerHTML = chipHtml(rec, { action: false, progress: false, compact: true });
    run.box._statusSig = sig;
    mount(run.box);
    return true;
  };

  const read = async () => {
    const r = run;
    if (!r) return;
    if (r.box && !r.box.isConnected) { stop(); return; }
    let rec = null;
    try {
      rec = await _readWork(opts);
      if (match) rec = typeof match === 'function' && rec && !match(rec) ? null : rec;
    } catch (_) { return; }
    if (r !== run) return;
    const phase = workStep(r.phase, rec);
    if (phase === 'done') { emit('done', rec); stop(); return; }
    if (phase === 'live') {
      if (r.phase !== 'live') clearTimeout(r.giveUp);
      r.phase = 'live';
      if (draw(rec)) emit('live', rec);
    }
  };

  const start = () => {
    stop();
    const box = document.createElement('span');
    box.className = 'status-work';
    if (slot) { slot.replaceChildren(box); } else button.insertAdjacentElement('afterend', box);
    run = { phase: 'pending', box, at: Date.now() };
    draw({ key: opts.key || `pending:${opts.sessionId}`, kind: opts.kind, state: 'pending', started_at: new Date().toISOString() });
    emit('pending', null);
    const r = run;
    r.first = setTimeout(read, WORK_FIRST_READ_MS);
    r.backstop = setInterval(read, BACKSTOP_MS);
    r.giveUp = setTimeout(() => { if (run === r && r.phase === 'pending') { emit('done', null); stop(); } }, WORK_GIVE_UP_MS);
    const id = opts.key ? _idOf(opts.key) : '';
    _liveModule().then((live) => {
      if (run !== r) return;
      r.unsub = live.subscribe('status', (ping) => {
        if (run !== r) return;
        if (ping.resync || live.touches(ping, opts.sessionId, id)) read();
      });
    }).catch(() => {});
  };

  return { start, stop };
}

export default { chipHtml, badgeHtml, mount, update, onAction, runAction, progressHtml, elapsedHtml, bindWork, trackWork, workStep, pickWork, isLive, asksYou, countWords, LIVE_STATES };
