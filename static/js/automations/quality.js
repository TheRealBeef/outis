// Result quality on the automation detail: lessons (accepted from run feedback), versions with diffs and Roll
// back, Improve (a proposed rewrite, never applied by itself) with Compare (two dry runs side by side), and
// feedback on a run (Good / Not good, comment, the user's edit of the output).

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import * as api from './api.js';
import { S, nav } from './state.js';
import { esc, icon, fmtInZone } from './util.js';
import { renderLineDiff } from '../ui/widgets/lineDiff.js';
import { renderDraftCard } from '../agent/draftCard.js?v=20261027b9';
import { outputHtml } from './runs.js';
import { emptyHtml, errorHtml } from '../ui/widgets/panelStates.js';

const enc = encodeURIComponent;
const COMPARE_POLL_MS = 2000;

let _id = '';
let _versions = null;
let _versionsOpen = false;
let _openVersions = new Set();
let _improve = null;
let _compareTimer = 0;

function _reset(id) {
  if (_id === id) return;
  _id = id; _versions = null; _versionsOpen = false; _openVersions = new Set(); _improve = null;
  clearTimeout(_compareTimer);
}

const _isPrompt = (a) => (a?.automation_type || 'llm') === 'llm';


/** Lessons section: what every run follows besides the instructions. */
export function lessonsHtml(automation) {
  _reset(automation.id);
  if (!_isPrompt(automation)) return '';
  const items = Array.isArray(automation.lessons) ? automation.lessons : [];
  const rows = items.map(l => `<li class="automation-rule automation-lesson" data-lesson-id="${esc(l.id)}">
      <span class="automation-rule-text">${esc(l.text)}${l.at ? ` <span class="automation-dim">· ${esc(fmtInZone(l.at, S.zone))}</span>` : ''}</span>
      <button type="button" class="memory-toolbar-btn" data-q-act="lesson-edit" data-lesson-id="${esc(l.id)}" aria-label="Edit lesson: ${esc(l.text)}">${icon('edit', 11)}<span>Edit</span></button>
      <button type="button" class="memory-toolbar-btn" data-q-act="lesson-remove" data-lesson-id="${esc(l.id)}" aria-label="Remove lesson: ${esc(l.text)}">${icon('trash', 11)}<span>Remove</span></button>
    </li>`).join('');
  return `<div class="automation-section-title">Lessons${items.length ? ` <span class="automation-section-count">${items.length}</span>` : ''}</div>
    <div class="automation-dim">Every run follows these next to its instructions. They come from your feedback on runs (you accept each one) or you add them here.</div>
    ${rows ? `<ul class="automation-rules">${rows}</ul>` : ''}
    <form class="automation-lesson-add" data-q-form="lesson-add">
      <input type="text" id="automation-lesson-new" class="automation-form-input" maxlength="200" placeholder="Add a lesson, e.g. Skip newsletters" aria-label="New lesson">
      <button type="submit" class="memory-toolbar-btn">${icon('plus', 11)}<span>Add</span></button>
    </form>`;
}

async function _saveLessons(automation, list) {
  try {
    await api.updateAutomation(automation.id, { lessons: list, base_version: automation.version ?? null });
    _versions = null;
    await _refresh();
  } catch (e) { uiModule.showError(e.message); }
}


/** Versions section (loaded when opened) and Improve. */
export function versionsHtml(automation) {
  _reset(automation.id);
  if (_versions && !_versions.error && _versions.current !== automation.version) _versions = null;
  const head = `<div class="automation-section-title automation-runs-title">Versions${automation.version ? ` <span class="automation-section-count">current v${esc(automation.version)}</span>` : ''}
      ${_isPrompt(automation) && String(automation.prompt || '').trim() ? `<button type="button" class="memory-toolbar-btn" data-q-act="improve" title="Have the Utility model rewrite the instructions as a clear spec; you see the diff and decide">${icon('sparkle', 11)}<span>Improve</span></button>` : ''}
    </div>`;
  return `${head}<div data-q-improve></div>
    <details class="automation-versions" data-q-versions${_versionsOpen ? ' open' : ''}>
      <summary>Every saved change, newest first</summary>
      <div data-q-version-list></div>
    </details>`;
}

function _versionHtml(v, automation) {
  const open = _openVersions.has(v.number);
  const what = v.first ? 'Created' : (v.changes.map(c => c.label).join(', ') || 'No shown change');
  return `<li class="automation-rule automation-version${v.current ? ' is-current' : ''}" data-version="${esc(v.number)}">
      <span class="automation-rule-text">
        <b>v${esc(v.number)}</b>${v.current ? ' <span class="automation-chip">current</span>' : ''}
        <span class="automation-dim">· ${esc(v.source_label)} · ${esc(fmtInZone(v.at, S.zone))}${v.runs ? ` · ${esc(v.runs)} run${v.runs === 1 ? '' : 's'}` : ''}</span>
        <span class="automation-rule-note">${esc(what)}${v.note && !v.first ? ` — ${esc(v.note)}` : ''}</span>
        ${open ? `<div class="automation-version-diff" data-q-diff="${esc(v.number)}"></div>` : ''}
      </span>
      ${v.changes.length && !v.first ? `<button type="button" class="memory-toolbar-btn" data-q-act="version-diff" aria-expanded="${open}" aria-label="${open ? 'Hide' : 'Show'} changes of version ${esc(v.number)}">${icon('chevron', 11)}<span>${open ? 'Hide' : 'Changes'}</span></button>` : ''}
      ${v.current ? '' : `<button type="button" class="memory-toolbar-btn" data-q-act="rollback" aria-label="Roll back to version ${esc(v.number)}">${icon('revert', 11)}<span>Roll back</span></button>`}
    </li>`;
}

function _mountDiffs(box) {
  if (!_versions?.versions) return;
  box.querySelectorAll('[data-q-diff]').forEach((slot) => {
    const v = _versions.versions.find(x => String(x.number) === slot.dataset.qDiff);
    slot.innerHTML = '';
    (v?.changes || []).forEach((c) => {
      const label = document.createElement('div');
      label.className = 'automation-section-label';
      label.textContent = c.label;
      slot.appendChild(label);
      slot.appendChild(renderLineDiff(c.before || '', c.after || '', { label: `Changes to ${c.label}` }));
    });
  });
}

function _renderVersions(root, automation) {
  const box = root.querySelector('[data-q-version-list]');
  if (!box) return;
  if (!_versions) { box.innerHTML = '<div class="automation-dim">Loading…</div>'; return; }
  if (_versions.error) {
    box.innerHTML = errorHtml({ text: _versions.error, compact: true, action: { label: 'Retry', data: { 'q-act': 'versions-retry' } } });
    return;
  }
  const list = _versions.versions || [];
  box.innerHTML = list.length
    ? `<ul class="automation-rules">${list.map(v => _versionHtml(v, automation)).join('')}</ul>`
    : emptyHtml({ text: 'No versions yet: the first change starts the history.', compact: true });
  _mountDiffs(box);
}

async function _loadVersions(root, automation) {
  _renderVersions(root, automation);
  try {
    _versions = await api.request(`/${enc(automation.id)}/versions`, { fallback: 'Could not load the versions' });
  } catch (e) { _versions = { error: e.message }; }
  if (_id === automation.id) _renderVersions(root, automation);
}


function _improveHtml(automation) {
  if (!_improve) return '';
  if (_improve.state === 'loading') return '<div class="automation-improve automation-dim">Rewriting the instructions…</div>';
  if (_improve.state === 'error') return `<div class="automation-improve">${errorHtml({ text: _improve.error, compact: true })}</div>`;
  const d = _improve.data;
  const cmp = _improve.compare;
  return `<div class="automation-improve" role="group" aria-label="Proposed instructions">
      <div class="automation-section-label">Proposed instructions (not saved)</div>
      ${d.unchanged ? '<div class="automation-dim">The model found nothing to change.</div>' : ''}
      ${(d.notes || []).length ? `<ul class="automation-improve-notes">${d.notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul>` : ''}
      ${(d.lost || []).length ? `<div class="automation-warn">${icon('alert', 11)}<span>Missing from the rewrite: ${esc(d.lost.join(', '))}</span></div>` : ''}
      <div data-q-improve-diff></div>
      <details class="automation-improve-edit"><summary>Edit the proposal</summary>
        <textarea id="automation-improve-text" class="automation-form-input" rows="8" aria-label="Proposed instructions">${esc(_improve.text)}</textarea>
      </details>
      <div class="automation-run-actions">
        <button type="button" class="memory-toolbar-btn" data-q-act="improve-compare" title="Run the current and the proposed instructions as two tests (nothing changed or delivered), side by side"${cmp && cmp.status === 'running' ? ' disabled' : ''}>${icon('run', 11)}<span>Compare</span></button>
        <button type="button" class="memory-toolbar-btn" data-q-act="improve-apply">${icon('check', 11)}<span>Use these instructions</span></button>
        <button type="button" class="memory-toolbar-btn" data-q-act="improve-discard">${icon('x', 11)}<span>Discard</span></button>
      </div>
      ${cmp ? _compareHtml(cmp) : ''}
    </div>`;
}

function _sideHtml(title, run) {
  if (!run) return `<div class="automation-compare-side"><div class="automation-section-label">${esc(title)}</div><div class="automation-dim">Waiting…</div></div>`;
  const msgs = (run.messages || []).map(m => (typeof m === 'string' ? m : m?.text || '')).filter(Boolean);
  const text = msgs.length ? msgs.join('\n\n') : run.result;
  const body = !run.finished ? '<div class="automation-dim">Running…</div>'
    : (run.error ? `<pre class="automation-run-error">${esc(run.error)}</pre>` : (String(text || '').trim() ? `<div class="automation-run-output automation-log-row-body">${outputHtml(text)}</div>` : '<div class="automation-dim">No output.</div>'));
  return `<div class="automation-compare-side"><div class="automation-section-label">${esc(title)}</div>${body}</div>`;
}

function _compareHtml(cmp) {
  if (cmp.error && !cmp.current) return `<div class="automation-compare-wrap">${errorHtml({ text: cmp.error, compact: true })}</div>`;
  return `<div class="automation-compare-wrap">
      <div class="automation-dim">Two tests (read-only tools, nothing delivered)${cmp.replay_of ? ' on the same input' : ''}.${cmp.status === 'failed' && cmp.error ? ` ${esc(cmp.error)}` : ''}</div>
      <div class="automation-compare">${_sideHtml('Current instructions', cmp.current)}${_sideHtml('Proposed instructions', cmp.candidate)}</div>
    </div>`;
}

function _renderImprove(root, automation) {
  const slot = root.querySelector('[data-q-improve]');
  if (!slot) return;
  const typed = slot.querySelector('#automation-improve-text');
  if (typed && _improve) _improve.text = typed.value;
  const editOpen = slot.querySelector('details.automation-improve-edit')?.open;
  slot.innerHTML = _improveHtml(automation);
  if (editOpen) { const d = slot.querySelector('details.automation-improve-edit'); if (d) d.open = true; }
  const diff = slot.querySelector('[data-q-improve-diff]');
  if (diff && _improve?.data) diff.appendChild(renderLineDiff(_improve.data.before || '', _improve.text || '', { label: 'Instructions: current and proposed' }));
}

async function _startImprove(root, automation) {
  _improve = { state: 'loading' };
  _renderImprove(root, automation);
  try {
    const data = await api.request(`/${enc(automation.id)}/improve`, { method: 'POST', fallback: 'Could not improve the instructions' });
    _improve = { state: 'ready', data, text: data.after, compare: null };
  } catch (e) { _improve = { state: 'error', error: e.message }; }
  if (_id === automation.id) _renderImprove(root, automation);
}

let _shownRuns = [];

/** The detail's loaded runs (newest first): Compare reuses the newest stored trigger input. */
export function noteRuns(runs) { _shownRuns = Array.isArray(runs) ? runs : []; }

function _inputRun() {
  const run = _shownRuns.find(r => r.automation_id === _id && r.input_count > 0 && !r.dry_run);
  return run?.id || null;
}

async function _startCompare(root, automation) {
  const text = root.querySelector('#automation-improve-text')?.value ?? _improve.text;
  _improve.text = text;
  try {
    const job = await api.request(`/${enc(automation.id)}/compare`, { method: 'POST', body: { prompt: text, run_id: _inputRun() }, fallback: 'Could not start the compare' });
    _improve.compare = { ...job };
  } catch (e) { _improve.compare = { status: 'failed', error: e.message }; }
  _renderImprove(root, automation);
  _pollCompare(root, automation);
}

function _pollCompare(root, automation) {
  clearTimeout(_compareTimer);
  const cmp = _improve?.compare;
  if (!cmp?.compare_id) return;
  _compareTimer = setTimeout(async () => {
    if (_id !== automation.id || !_improve?.compare) return;
    try {
      _improve.compare = await api.request(`/compare/${enc(cmp.compare_id)}`, { fallback: 'Could not read the compare' });
    } catch (e) { _improve.compare = { ...cmp, status: 'failed', error: e.message }; }
    const live = root.isConnected ? root : document.querySelector('#automations-modal .automations-detail');
    if (live) _renderImprove(live, automation);
    if (_improve.compare.status === 'running') _pollCompare(root, automation);
  }, COMPARE_POLL_MS);
}

async function _applyImprove(root, automation) {
  const text = root.querySelector('#automation-improve-text')?.value ?? _improve.text;
  try {
    await api.updateAutomation(automation.id, { prompt: text, version_source: 'improve', base_version: _improve.data.base_version ?? null });
    _improve = null; _versions = null;
    clearTimeout(_compareTimer);
    uiModule.showToast('Instructions saved as a new version');
    await _refresh();
  } catch (e) { uiModule.showError(e.message); }
}

async function _refresh() {
  try { await nav.refresh(); } catch (_) {}
}

/** After a detail section render: versions list and the Improve panel back in place. */
export function mountQuality(root, automation) {
  if (!root || !automation) return;
  _reset(automation.id);
  if (_versionsOpen) { if (_versions) _renderVersions(root, automation); else _loadVersions(root, automation); }
  _renderImprove(root, automation);
}

/** Detail clicks / submits / folds for lessons, versions, Improve. */
export function wireQuality(root, getAutomation) {
  root.addEventListener('toggle', (e) => {
    const d = e.target;
    if (!d?.matches?.('details[data-q-versions]')) return;
    _versionsOpen = d.open;
    const automation = getAutomation();
    if (d.open && automation) _loadVersions(root, automation);
  }, true);
  root.addEventListener('submit', (e) => {
    const form = e.target.closest?.('[data-q-form="lesson-add"]');
    if (!form) return;
    e.preventDefault();
    const automation = getAutomation();
    const input = form.querySelector('input');
    const text = String(input?.value || '').trim();
    if (!automation || !text) return;
    input.value = '';
    _saveLessons(automation, [...(automation.lessons || []), { text }]);
  });
  root.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-q-act]');
    if (!btn) return;
    const automation = getAutomation();
    if (!automation) return;
    const act = btn.dataset.qAct;
    const lessonId = btn.dataset.lessonId;
    if (act === 'lesson-remove') {
      _saveLessons(automation, (automation.lessons || []).filter(l => l.id !== lessonId));
    } else if (act === 'lesson-edit') {
      const cur = (automation.lessons || []).find(l => l.id === lessonId);
      if (!cur) return;
      const text = await uiModule.styledPrompt('', { title: 'Edit lesson', defaultValue: cur.text, maxLength: 200 });
      if (text == null || !String(text).trim()) return;
      _saveLessons(automation, (automation.lessons || []).map(l => (l.id === lessonId ? { id: l.id, text: String(text).trim() } : l)));
    } else if (act === 'versions-retry') {
      _loadVersions(root, automation);
    } else if (act === 'version-diff') {
      const n = Number(btn.closest('[data-version]')?.dataset.version);
      if (_openVersions.has(n)) _openVersions.delete(n); else _openVersions.add(n);
      _renderVersions(root, automation);
      root.querySelector(`[data-version="${n}"] [data-q-act="version-diff"]`)?.focus();
    } else if (act === 'rollback') {
      const n = Number(btn.closest('[data-version]')?.dataset.version);
      const ok = await uiModule.styledConfirm(`Roll back to version ${n}? Its definition is saved as a new version; nothing is lost.`, { confirmText: 'Roll back' });
      if (!ok) return;
      try {
        await api.request(`/${enc(automation.id)}/versions/${enc(n)}/rollback`, { method: 'POST', fallback: 'Could not roll back' });
        uiModule.showToast(`Back to version ${n}`);
        _versions = null;
        await _refresh();
        const fresh = getAutomation();
        if (fresh && _versionsOpen) _loadVersions(root, fresh);
      } catch (err) { uiModule.showError(err.message); }
    } else if (act === 'improve') {
      _startImprove(root, automation);
    } else if (act === 'improve-discard') {
      _improve = null; clearTimeout(_compareTimer);
      _renderImprove(root, automation);
    } else if (act === 'improve-apply') {
      _applyImprove(root, automation);
    } else if (act === 'improve-compare') {
      _startCompare(root, automation);
    }
  });
  root.addEventListener('input', (e) => {
    if (e.target?.id !== 'automation-improve-text' || !_improve) return;
    _improve.text = e.target.value;
    const diff = root.querySelector('[data-q-improve-diff]');
    if (diff && _improve.data) { diff.innerHTML = ''; diff.appendChild(renderLineDiff(_improve.data.before || '', _improve.text, { label: 'Instructions: current and proposed' })); }
  });
}


/** Feedback row of a finished prompt run (Good / Not good, comment, edit of the output) + its lesson card. */
export function feedbackHtml(run, type) {
  if (type !== 'llm' || ['running', 'queued'].includes(run.status) || run.dry_run) return '';
  const fb = run.details?.feedback || {};
  const said = [fb.rating === 'up' ? 'You marked this good' : fb.rating === 'down' ? 'You marked this not good' : '',
    fb.comment ? `“${fb.comment}”` : '', fb.edited ? 'you rewrote the output' : ''].filter(Boolean).join(' · ');
  return `<div class="automation-run-feedback" data-fb-run="${esc(run.id)}">
      <div class="automation-run-actions automation-feedback-actions">
        ${run.version ? `<span class="automation-dim automation-run-version">Version ${esc(run.version)}</span>` : ''}
        <button type="button" class="memory-toolbar-btn" data-fb-act="up" aria-pressed="${fb.rating === 'up'}">${icon('check', 11)}<span>Good</span></button>
        <button type="button" class="memory-toolbar-btn" data-fb-act="down" aria-pressed="${fb.rating === 'down'}">${icon('x', 11)}<span>Not good</span></button>
      </div>
      ${said ? `<div class="automation-dim">${esc(said)}${fb.lesson_note && !fb.lesson_draft ? ` · ${esc(fb.lesson_note)}` : ''}</div>` : ''}
      <details class="automation-feedback-more" id="automation-fb-more-${esc(run.id)}"${_fbOpen.has(`automation-fb-more-${run.id}`) ? ' open' : ''}><summary>Say what to change</summary>
        <form data-fb-form>
          <textarea id="automation-fb-comment-${esc(run.id)}" class="automation-form-input" rows="2" maxlength="1000" aria-label="What should change" placeholder="What should be different next time?">${esc(_typed.get(`automation-fb-comment-${run.id}`) ?? fb.comment ?? '')}</textarea>
          <details class="automation-feedback-edit" id="automation-fb-editbox-${esc(run.id)}"${_fbOpen.has(`automation-fb-editbox-${run.id}`) ? ' open' : ''}><summary>Edit the output instead</summary>
            <textarea id="automation-fb-edit-${esc(run.id)}" class="automation-form-input" rows="6" aria-label="The output as it should have been">${esc(_typed.get(`automation-fb-edit-${run.id}`) ?? fb.edited ?? run.result ?? '')}</textarea>
          </details>
          <div class="automation-run-actions"><button type="submit" class="memory-toolbar-btn">${icon('check', 11)}<span>Send feedback</span></button></div>
        </form>
      </details>
      <div class="automation-run-lesson" data-fb-lesson="${esc(fb.lesson_draft || '')}"></div>
    </div>`;
}

const _drafts = new Map();
const _typed = new Map();
const _fbOpen = new Set();

/** Lesson proposal cards of the shown runs (draft card: Accept / Skip). */
export function mountFeedback(wrap) {
  wrap.querySelectorAll('[data-fb-lesson]').forEach(async (slot) => {
    const id = slot.dataset.fbLesson;
    if (!id) return;
    let d = _drafts.get(id);
    if (!d) {
      try { d = await api.request(`/api/drafts/${enc(id)}`, { fallback: 'Could not load the lesson' }); _drafts.set(id, d); } catch (_) { return; }
    }
    if (slot.isConnected) renderDraftCard(d, { root: slot });
  });
}

async function _send(runId, body, reload) {
  try {
    const out = await api.request(`/runs/${enc(runId)}/feedback`, { method: 'POST', body, fallback: 'Could not save the feedback' });
    if (out.proposing) uiModule.showToast('Thanks: if it is a lasting change, a lesson is proposed for you to accept');
    reload();
    if (out.proposing) setTimeout(reload, 6000);
  } catch (e) { uiModule.showError(e.message); }
}

/** Run list clicks / submits for feedback. */
export function wireFeedback(root, { findRun, reload }) {
  root.addEventListener('input', (e) => {
    const id = e.target?.id || '';
    if (id.startsWith('automation-fb-')) _typed.set(id, e.target.value);
  });
  root.addEventListener('toggle', (e) => {
    const id = e.target?.id || '';
    if (!id.startsWith('automation-fb-')) return;
    if (e.target.open) _fbOpen.add(id); else _fbOpen.delete(id);
  }, true);
  root.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-fb-act]');
    if (!btn) return;
    const runId = btn.closest('[data-fb-run]')?.dataset.fbRun;
    const run = runId && findRun(runId);
    if (!run) return;
    const fb = run.details?.feedback || {};
    const rating = btn.dataset.fbAct === fb.rating ? null : btn.dataset.fbAct;
    _send(runId, { rating, comment: fb.comment || '', edited: fb.edited || '' }, reload);
  });
  root.addEventListener('submit', (e) => {
    const form = e.target.closest?.('[data-fb-form]');
    if (!form) return;
    e.preventDefault();
    const runId = form.closest('[data-fb-run]')?.dataset.fbRun;
    const run = runId && findRun(runId);
    if (!run) return;
    const comment = form.querySelector(`#automation-fb-comment-${CSS.escape(runId)}`)?.value || '';
    const edited = form.querySelector(`#automation-fb-edit-${CSS.escape(runId)}`)?.value || '';
    [`automation-fb-comment-${runId}`, `automation-fb-edit-${runId}`].forEach(k => _typed.delete(k));
    _fbOpen.delete(`automation-fb-more-${runId}`);
    _send(runId, { rating: run.details?.feedback?.rating || null, comment,
      edited: edited.trim() === String(run.result || '').trim() ? '' : edited }, reload);
  });
}
