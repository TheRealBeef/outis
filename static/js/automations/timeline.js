import * as api from './api.js';
import { esc, icon, fmtDuration } from './util.js';
import { canOpenRef } from './actions.js';
import { canUndoRecord, runRecord, elapsedHtml, mountSpinners, startTicker } from './runs.js';

const KIND = {
  stage: { icon: 'layers', label: 'Stage' },
  model: { icon: 'cpu', label: 'Model call' },
  tool: { icon: 'hammer', label: 'Tool call' },
  write: { icon: 'pen-line', label: 'Change' },
  warn: { icon: 'alert', label: 'Warning' },
  error: { icon: 'circle-x', label: 'Error' },
  note: { icon: 'info', label: 'Note' },
};

const _cache = new Map();
const _loading = new Map();
const _errorsOnly = new Set();
const _openGroups = new Set();

/** Summary from a list row: {n, errors, v} or null (old run / nothing recorded). */
export function stepsSummary(run) {
  let s = run?.steps;
  if (typeof s === 'string') { try { s = JSON.parse(s); } catch (_) { s = null; } }
  if (!s || typeof s !== 'object') return null;
  if (Array.isArray(s.items)) {
    const bad = s.items.filter(isBad).length;
    return { n: s.items.length + Object.values(s.dropped || {}).reduce((a, b) => a + (Number(b) || 0), 0), errors: bad, v: s.v || s.items.length };
  }
  return s.n ? { n: s.n, errors: s.errors || 0, v: s.v || s.n } : null;
}

export function isBad(step) {
  return step && (step.kind === 'error' || step.kind === 'warn' || step.ok === false);
}

/** Placeholder in a run body; mountTimelines() fills it. */
export function timelineSlot(run) {
  const sum = stepsSummary(run);
  const running = run.status === 'running' || run.status === 'queued';
  if (!sum && !running) return '';
  return `<div class="run-steps" data-steps-run="${esc(run.id)}" data-steps-v="${esc(sum ? sum.v : 0)}"></div>`;
}

function _fmtTok(n) {
  const v = Number(n) || 0;
  return v >= 1000 ? `${(v / 1000).toFixed(1)}k` : String(v);
}

function _counts(c) {
  if (!c || typeof c !== 'object') return '';
  return Object.entries(c).map(([k, v]) => `${esc(v)} ${esc(k)}`).join(' · ');
}

function _refHtml(ref) {
  if (!ref || !ref.id) return '';
  const raw = ref.type === 'wiki' ? `note:${ref.id}` : `${ref.type}:${ref.id}`;
  if (!canOpenRef(raw)) return '';
  return ` <button type="button" class="doc-action-icon-btn run-step-btn" data-act="open-ref" data-ref="${esc(raw)}" title="Open ${esc(ref.label || ref.id)}" aria-label="Open ${esc(ref.label || ref.id)}">${icon('external', 10)}</button>`;
}

function _undoHtml(step, run) {
  const rec = runRecord(run);
  if (!rec || !canUndoRecord(run)) return '';
  if (Number.isInteger(step.undo)) {
    const u = (rec.undo || [])[step.undo];
    if (!u) return '';
    if (u.undone) return ' <span class="automation-dim">(undone)</span>';
    return ` <button type="button" class="doc-action-icon-btn run-step-btn" data-act="undo-item" data-step="${esc(step.undo)}" title="Put back this change" aria-label="Undo this change">${icon('revert', 10)}</button>`;
  }
  if (Number.isInteger(step.undo_op)) {
    const op = (rec.ops || []).find(o => o.n === step.undo_op);
    if (!op) return '';
    if (op.undone) return ' <span class="automation-dim">(undone)</span>';
    return ` <button type="button" class="doc-action-icon-btn run-step-btn" data-act="undo-op" data-op="${esc(step.undo_op)}" title="Put back this change" aria-label="Undo this change">${icon('revert', 10)}</button>`;
  }
  return '';
}

function _stepHtml(step, run, startMs) {
  const k = KIND[step.kind] || KIND.note;
  const bad = isBad(step);
  const meta = [];
  if (step.kind === 'model') {
    if (step.model) meta.push(esc(String(step.model).split('/').pop()));
    if (step.tok_in != null || step.tok_out != null) meta.push(`${_fmtTok(step.tok_in)} in / ${_fmtTok(step.tok_out)} out`);
    if (step.attempts > 1) meta.push(`${esc(step.attempts)} attempts`);
    if (step.wait_ms) meta.push(`waited ${esc(fmtDuration(step.wait_ms))}`);
  }
  const counts = _counts(step.counts);
  if (counts) meta.push(counts);
  const dur = step.running
    ? `<span class="run-step-ms run-step-running"><span data-spin></span>${startMs ? elapsedHtml(new Date(startMs + (step.at || 0)).toISOString()) : ''}</span>`
    : (step.ms != null && step.kind !== 'write' && step.kind !== 'note' ? `<span class="run-step-ms">${esc(fmtDuration(step.ms) || '0s')}</span>` : '');
  const sub = [step.args ? `<code>${esc(step.args)}</code>` : '', step.detail ? `<span>${esc(step.detail)}</span>` : '']
    .filter(Boolean).join(' ');
  const excerpt = step.excerpt
    ? `<details class="run-step-excerpt"><summary class="automation-dim">${step.outside ? 'Show model output (outside content)' : 'Show model output'}</summary><pre class="automation-run-pre">${esc(step.excerpt)}</pre></details>`
    : '';
  return `<li class="run-step${bad ? ' is-bad' : ''}" data-kind="${esc(step.kind)}" style="--run-step-depth:${Math.min(4, Number(step.depth) || 0)}">
    <span class="run-step-at" title="Time since the run started">+${esc(fmtDuration(step.at || 0) || '0s')}</span>
    <span class="run-step-icon" title="${esc(k.label)}">${icon(bad && step.kind !== 'warn' ? 'circle-x' : k.icon, 11)}</span>
    <span class="run-step-main"><span class="run-step-label">${esc(step.label || k.label)}</span>${meta.length ? ` <span class="automation-dim run-step-meta">${meta.join(' · ')}</span>` : ''}${_refHtml(step.ref)}${_undoHtml(step, run)}${sub ? `<div class="automation-dim run-step-detail">${sub}</div>` : ''}${excerpt}</span>
    ${dur}
  </li>`;
}

function _groupHtml(group, run, startMs) {
  const first = group[0];
  const key = `${run.id}:${first.i}`;
  const ms = group.reduce((a, s) => a + (Number(s.ms) || 0), 0);
  const tin = group.reduce((a, s) => a + (Number(s.tok_in) || 0), 0);
  const tout = group.reduce((a, s) => a + (Number(s.tok_out) || 0), 0);
  const bad = group.filter(isBad).length;
  const purposes = [...new Set(group.map(s => s.label))].slice(0, 3).join(', ');
  return `<li class="run-step run-step-group-row${bad ? ' is-bad' : ''}" data-kind="model" style="--run-step-depth:${Math.min(4, Number(first.depth) || 0)}">
    <details class="run-steps-group" data-group="${esc(key)}"${_openGroups.has(key) ? ' open' : ''}>
      <summary><span class="run-step-at">+${esc(fmtDuration(first.at || 0) || '0s')}</span><span class="run-step-icon">${icon('cpu', 11)}</span><span class="run-step-main"><span class="run-step-label">${esc(group.length)} model calls</span> <span class="automation-dim run-step-meta">${esc(purposes)} · ${_fmtTok(tin)} in / ${_fmtTok(tout)} out${bad ? ` · ${esc(bad)} failed` : ''}</span></span><span class="run-step-ms">${esc(fmtDuration(ms) || '0s')}</span></summary>
      <ol class="run-steps-list">${group.map(s => _stepHtml({ ...s, depth: (Number(first.depth) || 0) + 1 }, run, startMs)).join('')}</ol>
    </details>
  </li>`;
}

/** Timeline HTML for ``run`` with full ``steps`` ({items, dropped}). */
export function timelineHtml(run, steps) {
  const items = Array.isArray(steps?.items) ? steps.items : [];
  const running = run.status === 'running' || run.status === 'queued';
  const errorsOnly = _errorsOnly.has(run.id);
  const nBad = items.filter(isBad).length;
  const dropped = Object.entries(steps?.dropped || {}).filter(([, n]) => n);
  const startMs = run.started_at ? Date.parse(run.started_at) : 0;
  const shown = errorsOnly ? items.filter(isBad) : items;
  const rows = [];
  for (let i = 0; i < shown.length; i++) {
    const s = shown[i];
    if (!errorsOnly && s.kind === 'model' && !s.running) {
      const group = [s];
      while (i + 1 < shown.length && shown[i + 1].kind === 'model' && !shown[i + 1].running
        && (shown[i + 1].depth || 0) === (s.depth || 0)) group.push(shown[++i]);
      rows.push(group.length > 1 ? _groupHtml(group, run, startMs) : _stepHtml(s, run, startMs));
    } else {
      rows.push(_stepHtml(s, run, startMs));
    }
  }
  const head = `<div class="run-steps-head">
      <span class="automation-section-label">Steps${items.length ? ` (${items.length})` : ''}</span>
      ${running ? `<span class="automation-run-live run-steps-live"><span data-spin></span><span>running</span>${elapsedHtml(run.started_at)}</span>` : ''}
      <span class="automation-run-spacer"></span>
      ${nBad || errorsOnly ? `<button type="button" class="memory-cat-chip${errorsOnly ? ' active' : ''}${nBad ? ' is-bad' : ''}" data-steps-act="errors" aria-pressed="${errorsOnly}" title="Show only warnings and errors">Errors only (${nBad})</button>` : ''}
    </div>`;
  const empty = !shown.length
    ? `<div class="automation-dim">${errorsOnly ? 'No warnings or errors.' : (running ? 'No steps yet.' : 'No steps recorded.')}</div>` : '';
  const more = dropped.length
    ? `<div class="automation-dim">Not listed (step limit): ${dropped.map(([k, n]) => `${esc(n)} ${esc((KIND[k] || KIND.note).label.toLowerCase())}${n === 1 ? '' : 's'}`).join(', ')}</div>` : '';
  return head + empty + (rows.length ? `<ol class="run-steps-list">${rows.join('')}</ol>` : '') + more;
}

function _render(slot, run, steps) {
  const focused = slot.contains(document.activeElement) ? document.activeElement.dataset.stepsAct || '' : '';
  slot.innerHTML = timelineHtml(run, steps);
  mountSpinners(slot);
  startTicker();
  if (focused) slot.querySelector(`[data-steps-act="${CSS.escape(focused)}"]`)?.focus();
}

/** Fill every timeline slot under ``root``; ``runs`` = the rows shown (id -> run). Refetches when v changed. */
export function mountTimelines(root, runs) {
  if (!root) return;
  const byId = new Map((runs || []).map(r => [r.id, r]));
  byId.forEach((r, id) => _runs.set(id, r));
  root.querySelectorAll('.run-steps[data-steps-run]').forEach((slot) => {
    const id = slot.dataset.stepsRun;
    const run = byId.get(id);
    if (!run) return;
    const v = String(slot.dataset.stepsV || '0');
    const hit = _cache.get(id);
    const live = run.status === 'running' || run.status === 'queued';
    if (hit && (hit.v === v && hit.status === run.status)) { _render(slot, run, hit.steps); return; }
    if (hit) _render(slot, run, hit.steps);
    else slot.innerHTML = '<div class="automation-dim">Loading steps…</div>';
    if (_loading.has(id)) return;
    const p = api.getRun(id).then((out) => {
      const r = out?.run || {};
      let steps = r.steps;
      if (typeof steps === 'string') { try { steps = JSON.parse(steps); } catch (_) { steps = null; } }
      _cache.set(id, { v, status: r.status || run.status, steps: steps || {} });
      const fresh = { ...run, ...r };
      _runs.set(id, fresh);
      document.querySelectorAll(`.run-steps[data-steps-run="${CSS.escape(id)}"]`).forEach(el => _render(el, fresh, steps || {}));
    }).catch(() => {
      if (!hit) slot.innerHTML = `<div class="automation-dim">${live ? 'Steps not loaded yet.' : "Couldn't load the steps."}</div>`;
    }).finally(() => _loading.delete(id));
    _loading.set(id, p);
  });
}

const _runs = new Map();

/** Re-render a run's timelines from the cache (errors toggle). */
function _rerender(id) {
  const hit = _cache.get(id);
  if (!hit) return;
  const run = { ...(_runs.get(id) || { id }), status: hit.status };
  document.querySelectorAll(`.run-steps[data-steps-run="${CSS.escape(id)}"]`).forEach(slot => _render(slot, run, hit.steps));
}

if (typeof document !== 'undefined') {
  document.addEventListener('click', (e) => {
    const btn = e.target.closest?.('.run-steps [data-steps-act]');
    if (!btn) return;
    e.preventDefault();
    e.stopPropagation();
    const id = btn.closest('.run-steps')?.dataset.stepsRun;
    if (!id) return;
    if (btn.dataset.stepsAct === 'errors') {
      if (_errorsOnly.has(id)) _errorsOnly.delete(id); else _errorsOnly.add(id);
      _rerender(id);
    }
  }, true);
  document.addEventListener('toggle', (e) => {
    const d = e.target;
    if (!(d instanceof HTMLElement) || !d.matches('details.run-steps-group')) return;
    if (d.open) _openGroups.add(d.dataset.group); else _openGroups.delete(d.dataset.group);
  }, true);
}
