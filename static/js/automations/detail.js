import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import * as api from './api.js';
import * as actions from './actions.js';
import { S, nav, noModel } from './state.js';
import { hostDotHtml } from '../models/hostStatus.js';
import { friendlyError, renderLoading, emptyHtml, errorHtml } from '../ui/widgets/panelStates.js';
import {
  cadenceHtml, esc, icon, automationIcon, automationState, STATE_LABELS, triggerSentence, fmtLocalIso, relTime, fmtInZone,
  usesModel, notifiesOnFinish, outputLabel, OUTPUT_HELP, parseEmailTarget, actionLabel,
  heldCallFields, eventDataNote, WEBHOOK_DATA_NOTE, eventLabel, toolLabel, healthText, categoryFor,
} from './util.js';
import {
  outputHtml, runStatusChip, runMetaHtml, toolFailuresHtml, elapsedHtml, startTicker,
  mountSpinners, timeLabel, isBadRun, saysWhy, runReasonHtml,
  recordHtml, canUndoWholeRecord,
} from './runs.js';
import { headlineHtml, runMessagesHtml, hasMessageArea, wireReplies, beforeRender as automsgBefore, afterRender as automsgAfter } from './runMessages.js';
import { openClearOldRuns } from './clearRuns.js';
import { bindWork } from '../ui/widgets/statusChip.js';
import { seenApi } from '../ui/widgets/newSince.js';
import { allowed as privilegeAllowed } from '../ui/boot/privileges.js';
import { renderLineDiff } from '../ui/widgets/lineDiff.js';
import { timelineSlot, mountTimelines } from './timeline.js';
import { describeConditions, describeWindow, describeFolder } from './triggerFields.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { runMarksHtml, runInputHtml, runInputActionsHtml, mountRunInputs } from './runInput.js';
import { lessonsHtml, versionsHtml, mountQuality, wireQuality, feedbackHtml, mountFeedback, wireFeedback, noteRuns } from './quality.js';
import { qualityRows, describeCheck } from './qualityFields.js';

const RUNS_PAGE = 10;
const TYPE_LABELS = { llm: 'Prompt', research: 'Research', action: 'Action' };
let _runs = [];
let _runsHasMore = false;
let _runsTotal = 0;
let _runsError = '';
let _runsKey = '';
let _runsSeq = 0;
let _openRuns = new Set();
let _autoOpened = new Set();
let _sections = {};
let _actionsCache = null;
let _targetsCache = null;
let _familiesCache = null;
let _payloadMsg = { id: '', text: '' };
let _focusRun = '';
let _pinned = new Set();
let _changes = new Map();
let _openDiffs = new Set();

const _famLabel = (id) => (_familiesCache || []).find(f => f.id === id)?.label || id;

const body = () => document.querySelector('#automations-modal .modal-body');

/** Drop cached option lists on panel open. */
export function resetDetailCache() {
  _actionsCache = null; _targetsCache = null; _familiesCache = null;
}

export function stateChip(automation) {
  const st = automationState(automation);
  const bad = st === 'failed' || st === 'approval';
  return `<span class="automation-chip automation-state-chip${bad ? ' is-bad' : ''}" data-state="${st}">${esc(STATE_LABELS[st])}</span>`;
}

export function typeLabel(automation) {
  return TYPE_LABELS[automation?.automation_type || 'llm'] || 'Prompt';
}

export function renderDetail(id) {
  const root = body();
  if (!root) return;
  if (S.detailId !== id) {
    if (id) seenApi.viewed('automations', [id]).catch(() => {});
    _runs = []; _runsHasMore = false; _runsTotal = 0; _runsKey = ''; _runsError = '';
    _openRuns = new Set(); _autoOpened = new Set();
    _pinned = new Set(); _changes = new Map(); _openDiffs = new Set();
  }
  S.detailId = id;
  _sections = {};
  _runsSeq += 1;
  const automation = S.byId.get(id);
  if (!automation) {
    root.innerHTML = `<div class="admin-card automations-pane automations-detail-missing">${S.loaded
      ? emptyHtml({ icon: 'automation', text: 'This automation no longer exists.', className: 'automations-empty', action: { label: 'Back to automations', data: { act: 'back' } } })
      : '<div data-detail-loading></div>'}</div>`;
    if (!S.loaded) renderLoading(root.querySelector('[data-detail-loading]'));
    root.querySelector('[data-act="back"]')?.addEventListener('click', () => nav.showList());
    return;
  }
  root.innerHTML = `
    <div class="admin-card automations-pane automations-detail" data-automation-id="${esc(id)}">
      <div class="automations-detail-head" data-sec="head"></div>
      <div class="status-work-slot automation-work-slot" aria-live="polite"></div>
      <div class="automations-detail-scroll">
        <div data-sec="live"></div>
        <div class="item-talk-host automation-item-talk"></div>
        <section class="automation-section" data-sec="schedule" aria-label="Schedule"></section>
        <section class="automation-section" data-sec="what" aria-label="What it does"></section>
        <section class="automation-section" data-sec="perms" aria-label="What it can use"></section>
        <section class="automation-section" data-sec="rules" aria-label="Remembered approvals"></section>
        <section class="automation-section" data-sec="lessons" aria-label="Lessons"></section>
        <section class="automation-section" data-sec="versions" aria-label="Versions"></section>
        <section class="automation-section" data-sec="runs" aria-label="Runs">
          <div class="automation-section-title automation-runs-title">Runs <span class="automation-section-count" data-runs-count></span>
            <button type="button" class="memory-toolbar-btn automation-runs-clear" data-act="clear-runs" hidden title="Move old runs of this automation to the Trash (the latest run stays)">${icon('broom', 11)}<span>Clear old runs</span></button></div>
          <div class="automation-runs" data-runs></div>
        </section>
      </div>
    </div>`;
  _wire(root.querySelector('.automations-detail'));
  import('../ui/widgets/itemTalk.js').then(m => m.mountItemTalk(root.querySelector('.automation-item-talk'), {
    type: 'automation', id, noun: 'automation', onChanged: () => nav.refresh(),
  })).catch(() => {});
  updateDetail(automation, { force: true });
}

/** Re-render changed sections of open detail view. */
export function updateDetail(automation, { force = false } = {}) {
  const root = body()?.querySelector('.automations-detail');
  if (!root || root.dataset.automationId !== S.detailId) {
    if (automation && automation.id === S.detailId && body()?.querySelector('.automations-detail-missing')) renderDetail(automation.id);
    return;
  }
  if (!automation) { renderDetail(S.detailId); return; }
  _set(root, 'head', _headHtml(automation));
  _set(root, 'live', _liveHtml(automation));
  _set(root, 'schedule', _scheduleHtml(automation));
  _set(root, 'what', _whatHtml(automation));
  _set(root, 'perms', _permsHtml(automation));
  _set(root, 'rules', _rulesHtml(automation));
  const rulesSec = root.querySelector('[data-sec="rules"]');
  if (rulesSec) rulesSec.hidden = !_sections.rules;
  _set(root, 'lessons', lessonsHtml(automation));
  const lessonsSec = root.querySelector('[data-sec="lessons"]');
  if (lessonsSec) lessonsSec.hidden = !_sections.lessons;
  const versionsBefore = _sections.versions;
  _set(root, 'versions', versionsHtml(automation));
  if (_sections.versions !== versionsBefore) mountQuality(root, automation);
  const key = JSON.stringify([automation.last_run_detail, automation.live_state, automation.run_count]);
  if (force || key !== _runsKey) {
    _runsKey = key;
    _loadRuns(automation, { reset: true });
  }
  startTicker();
}

function _set(root, sec, html) {
  if (_sections[sec] === html) return;
  _sections[sec] = html;
  const el = root.querySelector(`[data-sec="${sec}"]`);
  if (!el) return;
  const hadFocus = el.contains(document.activeElement) ? document.activeElement.dataset?.act : null;
  const focusId = el.contains(document.activeElement) ? document.activeElement.id : '';
  const keep = [...el.querySelectorAll('textarea[id], input[id]:not([readonly])')].map(x => [x.id, x.value]);
  const opened = [...el.querySelectorAll('details[data-keep]')].map(d => d.open);
  el.innerHTML = html;
  keep.forEach(([id, value]) => { const x = el.querySelector(`#${CSS.escape(id)}`); if (x) x.value = value; });
  el.querySelectorAll('details[data-keep]').forEach((d, i) => { if (opened[i] !== undefined) d.open = opened[i]; });
  mountSpinners(el);
  if (sec === 'head') _bindRunWork(root);
  if (focusId) el.querySelector(`#${CSS.escape(focusId)}`)?.focus();
  else if (hadFocus) el.querySelector(`[data-act="${CSS.escape(hadFocus)}"]`)?.focus();
}

function _bindRunWork(root) {
  const id = root.dataset.automationId;
  const slot = root.querySelector('.automation-work-slot');
  if (!id || !slot) return;
  const href = `#open=automation:${id}`;
  root.querySelectorAll('[data-sec="head"] [data-act="run"]').forEach((btn) => {
    bindWork(btn, { kind: 'automation_run', slot, match: rec => rec.href === href });
  });
}

// ── Sections ────────────────────────────────────────────────────

function _headHtml(automation) {
  const paused = automation.status === 'paused';
  const done = automation.status === 'completed';
  const busy = ['running', 'queued'].includes(automation.live_state);
  // Retired built-in, never runs.
  const retired = !!automation.retired;
  const badges = [`<span class="automation-chip automation-chip-muted" title="Automation type">${esc(typeLabel(automation))}</span>`];
  if (retired) badges.push(`<span class="automation-chip automation-chip-muted" title="${esc(automation.retired.note)}">Retired</span>`);
  if (automation.is_builtin) badges.push(`<span class="automation-chip automation-chip-muted" title="Built-in maintenance automation">Built-in${automation.is_modified ? ', edited' : ''}</span>`);
  if (automation.created_via === 'agent') badges.push('<span class="automation-chip automation-chip-muted automation-chip-agent" title="The assistant created or last changed what this automation does. Review it before relying on it.">Created by the assistant</span>');
  const runWarn = !done && !busy && _modelMissing(automation);
  const gate = automation.needs_privilege ? ` data-needs-privilege="${esc(automation.needs_privilege)}"` : '';
  const canStart = !automation.needs_privilege || privilegeAllowed(automation.needs_privilege);
  return `
    <button type="button" class="memory-toolbar-btn automation-back-btn" data-act="back" title="Back to automations (Esc)">${icon('back', 12)}<span>Automations</span></button>
    <div class="automations-detail-title">
      ${automationIcon(automation)}
      <h2 class="automations-detail-name" tabindex="-1" title="${esc(automation.name)}">${esc(automation.name)}</h2>
    </div>
    <div class="automations-detail-chips">${stateChip(automation)}${badges.join('')}</div>
    <div class="automations-detail-actions">
      ${done || busy || retired || !canStart || automation.draft ? '' : `<button type="button" class="memory-toolbar-btn active" data-act="run"${gate} title="${runWarn ? 'No model is set up: this run will fail' : 'Run this automation now'}" aria-label="Run now">${icon('run', 11)}<span>Run now</span></button>`}
      ${done || busy || retired || !canStart || automation.draft || !(automation.can_dry_run ?? (automation.automation_type || 'llm') === 'llm') ? '' : `<button type="button" class="memory-toolbar-btn" data-act="dry-run" title="Run with read-only tools: nothing is changed or delivered, health untouched" aria-label="Test (no changes)">${icon('run', 11)}<span>Test (no changes)</span></button>`}
      ${done || automation.draft || (retired && paused) || (paused && !canStart) ? '' : `<button type="button" class="memory-toolbar-btn" data-act="${paused ? 'resume' : 'pause'}"${paused ? gate : ''} title="${paused ? 'Resume this automation' : 'Pause this automation'}" aria-label="${paused ? 'Resume' : 'Pause'}">${icon(paused ? 'run' : 'pause', 11)}<span>${paused ? 'Resume' : 'Pause'}</span></button>`}
      ${automationState(automation) === 'failed' ? `<button type="button" class="memory-toolbar-btn" data-act="dismiss-failure" title="Seen it: stop showing this failure under Needs attention (the run stays in history)" aria-label="Dismiss failure">${icon('check', 11)}<span>Dismiss</span></button>` : ''}
      <button type="button" class="memory-toolbar-btn" data-act="edit" title="Edit this automation" aria-label="Edit">${icon('edit', 11)}<span>${automation.draft ? 'Finish draft' : 'Edit'}</span></button>
      ${automation.draft ? '' : `<button type="button" class="memory-toolbar-btn" data-act="adjust" title="Talk this automation through in its chat ([Automation] ${esc(automation.name)}) and change it there" aria-label="Adjust">${icon('chat', 11)}<span>Adjust</span></button>`}
      <button type="button" class="memory-toolbar-btn automation-btn-kebab" data-act="menu" title="More actions" aria-label="More actions">${icon('kebab', 13)}</button>
    </div>`;
}

function _modelMissing(automation) {
  return usesModel(automation.automation_type || 'llm', automation.action) && !automation.model && noModel();
}

function _liveHtml(automation) {
  const parts = [];
  const live = automation.live_state || 'idle';
  if (automation.retired) {
    parts.push(`<div class="automation-live" data-retired><span class="automation-live-icon">${icon('pause', 12)}</span>
      <span class="automation-live-text">${esc(automation.retired.note.replace(/^Retired: /, 'Retired \u2014 '))}. It will not run again; delete it once you no longer need it (it goes to the Trash, with Undo).</span>
      <span class="automation-live-spacer"></span>
      <button type="button" class="memory-toolbar-btn" data-act="delete" title="Move this automation to the Trash (Undo in the toast)">${icon('trash', 11)}<span>Move to Trash</span></button></div>`);
  }
  if (live === 'running') {
    const started = automation.last_run_detail?.status === 'running' ? automation.last_run_detail.started_at : null;
    const wait = automation.waiting_reason ? ` <span class="automation-dim">\u2014 ${esc(automation.waiting_reason)}</span>` : '';
    parts.push(`<div class="automation-live automation-live-running"><span data-spin></span>
      <span class="automation-live-text">Running${started ? ' for ' + elapsedHtml(started) : ''}${wait}</span>
      <span class="automation-live-spacer"></span>
      <button type="button" class="memory-toolbar-btn" data-act="stop" title="Stop this run">${icon('stop', 10)}<span>Stop</span></button></div>`);
  } else if (live === 'queued') {
    parts.push(`<div class="automation-live"><span class="automation-live-icon">${icon('clock', 12)}</span>
      <span class="automation-live-text">${esc(automation.waiting_reason || 'Queued \u2014 waiting for another automation\'s run to finish.')}</span></div>`);
  } else if (live === 'waiting_idle') {
    const idle = S.idle;
    const w = (idle?.waiting || []).find(x => x.id === automation.id);
    const mins = w ? Math.round((w.waiting_seconds || 0) / 60) : 0;
    const policy = idle?.policy || 'smart';
    const slots = idle?.slots_total ? ` (${idle.slots_busy ?? 0} of ${idle.slots_total} model slots busy)` : '';
    const why = policy === 'smart' ? `waiting for a free model slot${slots}` : 'waiting until you stop using Outis';
    parts.push(`<div class="automation-live"><span class="automation-live-icon">${icon('clock', 12)}</span>
      <span class="automation-live-text">Due, ${esc(why)}${mins ? ` — ${mins} min so far` : ''}.</span>
      <span class="automation-live-spacer"></span>
      <button type="button" class="memory-toolbar-btn" data-act="force" title="Start now without waiting">${icon('bolt', 11)}<span>Run anyway</span></button></div>`);
  }
  if (_modelMissing(automation) && automation.status !== 'completed') {
    parts.push(`<div class="automation-live automation-live-warn" role="note"><span class="automation-live-icon">${icon('alert', 12)}</span>
      <span class="automation-live-text">No model is set up for automations, so runs fail. Pick one on the automation (Edit) or set a default.</span>
      <span class="automation-live-spacer"></span>
      <button type="button" class="memory-toolbar-btn" data-act="open-ai-settings">Settings › Roles</button></div>`);
  }
  if (automation.host_problem && automation.status !== 'completed') {
    parts.push(`<div class="automation-live automation-live-warn automation-host-problem" role="note" data-host-state="${esc(automation.host_problem.state || '')}">${hostDotHtml(automation.host_problem)}
      <span class="automation-live-text">${esc(automation.host_problem.text || 'Its model host has a problem.')}${automation.host_problem.state === 'down' ? _hostDownTail(automation) : ''}</span>
      <span class="automation-live-spacer"></span>
      <button type="button" class="memory-toolbar-btn" data-act="open-hosts-settings">Settings › Hosts</button></div>`);
  }
  if (automation.held_call) parts.push(_heldHtml(automation));
  return parts.join('');
}

function _hostDownTail(automation) {
  const fb = automation.host_fallback ? String(automation.host_fallback).split('/').pop() : '';
  return fb ? `. Runs use ${esc(fb)} until it is back.` : '. Runs fail until it is back.';
}

function _heldHtml(automation) {
  const h = automation.held_call || {};
  const review = h.review || {};
  const since = actions.approving.get(automation.id);
  const rerunning = !!since && Date.now() - since < 120000;
  const tool = toolLabel(h.tool || 'tool call');
  const fields = heldCallFields(h.command);
  const reviewer = review.reason && review.action !== 'user'
    ? `<div class="automation-held-reason"><span class="automation-dim">Reviewer${review.risk ? ` (${esc(review.risk)} risk)` : ''}:</span> ${esc(review.reason)}</div>` : '';
  const heldWhy = h.reason && h.reason !== review.reason
    ? `<div class="automation-held-reason"><span class="automation-dim">Held because:</span> ${esc(h.reason)}</div>` : '';
  const toolLine = h.tool && tool !== h.tool
    ? `<div class="automation-held-reason"><span class="automation-dim">Tool:</span> <code>${esc(h.tool)}</code></div>` : '';
  const args = fields
    ? `<div class="automation-held-fields">${fields.map(f => `<div class="automation-kv"><div class="automation-kv-k">${esc(f.label)}</div><div class="automation-kv-v"><div class="automation-held-val">${f.value === '' ? '<span class="automation-dim">(empty)</span>' : esc(f.value)}</div></div></div>`).join('')}</div>
       <details class="automation-held-raw"><summary>Exact call</summary><pre class="automation-held-cmd">${esc(h.command)}</pre></details>`
    : (h.command ? `<details class="automation-held-raw" open><summary>Exact call (approve only if this is what you expect)</summary><pre class="automation-held-cmd">${esc(h.command)}</pre></details>` : '');
  let title;
  if (rerunning) title = `Approved \u2014 re-running with ${esc(tool)}`;
  else if (h.approved) title = `Approved: ${esc(tool)} runs on the next run`;
  else title = `Needs approval: ${esc(tool)}`;
  const canAllow = !h.approved && !rerunning && (automation.automation_type || 'llm') === 'llm' && !!h.tool;
  const open = !h.approved && !rerunning;
  const shape = h.remember_as || '';
  const help = open ? `
      <ul class="automation-held-help">
        ${shape ? `<li><b>Approve and remember</b>: runs now; later calls matching <code>${esc(shape)}</code> run without asking.</li>` : ''}
        <li><b>Approve once</b>: only this exact call, this time; the next one asks again.</li>
        ${canAllow ? `<li><b>Always allow for this automation</b>: adds the ${esc(tool)} tool to the automation; the safety checks still apply.</li>` : ''}
        ${shape ? `<li><b>Deny and remember</b>: drops it; later matching calls are refused without asking.</li>` : ''}
      </ul>` : '';
  return `
    <div class="automation-held${h.approved || rerunning ? ' is-approved' : ''}" role="group" aria-label="Held tool call">
      <div class="automation-held-title">${icon('hand', 12)}<span>${title}</span></div>
      ${toolLine}${reviewer}${heldWhy}${args}${help}
      <div class="automation-held-actions">
        <button type="button" class="memory-toolbar-btn" data-act="dismiss-held" title="Drop this call; the automation does not retry it">Dismiss</button>
        ${open && shape ? '<button type="button" class="memory-toolbar-btn" data-act="deny-remember" title="Drop this call and refuse later calls like it on this automation">Deny and remember</button>' : ''}
        ${canAllow ? `<button type="button" class="memory-toolbar-btn" data-act="allow-tool" title="Add ${esc(tool)} to this automation's tools, then approve this call and run again">Always allow for this automation</button>` : ''}
        ${open ? `<button type="button" class="memory-toolbar-btn" data-act="approve-held" title="${h.reply_run_id ? 'Allow exactly this call once and answer your reply again' : 'Allow exactly this call once and run the automation again now'}">Approve once</button>` : ''}
        ${open && shape ? `<button type="button" class="memory-toolbar-btn active" data-act="approve-remember" title="Allow this call and later calls matching: ${esc(shape)}">Approve and remember</button>` : ''}
      </div>
    </div>`;
}

function _rulesHtml(automation) {
  const rules = Array.isArray(automation.approval_rules) ? automation.approval_rules : [];
  if (!rules.length) return '';
  const rows = rules.map(r => {
    const deny = r.decision === 'deny';
    const when = r.created_at ? relTime(new Date(r.created_at * 1000).toISOString()) : '';
    return `<li class="automation-rule" data-rule-id="${esc(r.id)}">
        <span class="automation-chip${deny ? ' is-bad' : ''} automation-rule-chip">${deny ? 'Refuse' : 'Allow'}</span>
        <span class="automation-rule-text"><code>${esc(r.description || r.tool)}</code>${when ? ` <span class="automation-dim">\u00b7 ${esc(when)}</span>` : ''}${r.note ? `<span class="automation-dim automation-rule-note">${esc(r.note)}</span>` : ''}</span>
        <button type="button" class="memory-toolbar-btn" data-act="rule-remove" data-rule-id="${esc(r.id)}" title="Forget this answer; matching calls ask again" aria-label="Remove remembered ${deny ? 'denial' : 'approval'}: ${esc(r.description || r.tool)}">${icon('trash', 11)}<span>Remove</span></button>
      </li>`;
  }).join('');
  return `<div class="automation-section-title">Remembered approvals <span class="automation-section-count">${rules.length}</span></div>
    <div class="automation-dim">Your answers to held calls on this automation. Matching calls run (Allow) or are refused (Refuse) without asking; hard-blocked commands never run.</div>
    <ul class="automation-rules">${rows}</ul>`;
}

function _row(label, valueHtml) {
  return `<div class="automation-kv"><div class="automation-kv-k">${esc(label)}</div><div class="automation-kv-v">${valueHtml}</div></div>`;
}

function _scheduleHtml(automation) {
  const rows = [];
  const tt = automation.trigger_type || 'schedule';
  rows.push(_row('When', esc(triggerSentence(automation, S.zone))
    + (automation.timezone && automation.timezone !== S.zone && tt === 'schedule' ? ` <span class="automation-dim">(${esc(automation.timezone)})</span>` : '')));
  if (automation.cadence) rows.push(_row('How often', cadenceHtml(automation)));
  if (tt === 'event') {
    const n = Math.max(1, automation.trigger_count || 1);
    if (automation.trigger_event !== 'event_missing') rows.push(_row('Progress', `${esc(automation.trigger_counter || 0)}/${esc(n)} <span class="automation-dim">${esc(eventLabel(automation.trigger_event))} events counted toward the next run</span>`));
    const watches = describeFolder(automation.trigger_folder);
    if (watches) rows.push(_row('Watches', esc(watches)));
    const only = describeConditions(automation.event_filter);
    if (automation.trigger_event === 'event_missing') {
      if (only) rows.push(_row('Counts', `only events where ${esc(only)}`));
      rows.push(_row('Last seen', automation.expect_last_seen ? esc(fmtDateTime(automation.expect_last_seen)) : '<span class="automation-dim">not yet</span>'));
    } else if (only) rows.push(_row('Only', `when ${esc(only)} <span class="automation-dim">(other events are ignored)</span>`));
    const gets = eventDataNote(automation.trigger_event, automation.automation_type || 'llm');
    if (gets) rows.push(_row('Gets', `<span class="automation-dim">${esc(gets)}</span>`));
  }
  const win = (tt === 'event' || tt === 'webhook') ? describeWindow(automation.trigger_window) : '';
  if (win) rows.push(_row('Window', `${esc(win)} <span class="automation-dim">(outside it, triggers wait for the window)</span>`));
  if (automation.run_mode_text) rows.push(_row('While running', esc(automation.run_mode_text)));
  if (automation.trigger_batch_text) rows.push(_row('Collects', esc(automation.trigger_batch_text)));
  if (tt === 'webhook' && automation.webhook_token) {
    const url = `${window.location.origin}/api/automations/${encodeURIComponent(automation.id)}/webhook/${encodeURIComponent(automation.webhook_token)}`;
    rows.push(_row('Webhook', `<div class="automation-webhook"><input class="automation-form-input" readonly value="${esc(url)}" aria-label="Webhook URL">
      <button type="button" class="memory-toolbar-btn" data-act="copy-webhook">${icon('copy', 11)}<span>Copy</span></button>
      <button type="button" class="memory-toolbar-btn" data-act="regen-webhook" title="Make a new URL; the old one stops working">${icon('refresh', 11)}<span>Regenerate</span></button></div>
      <div class="automation-dim">POST to this URL to run the automation. Anyone with the URL can trigger it.</div>
      <pre class="automation-notes automation-curl">curl -X POST '${esc(url)}'</pre>
      <div class="automation-dim">${esc(WEBHOOK_DATA_NOTE)}</div>
      <details class="automation-advanced automation-test-payload" data-keep>
        <summary>Send test payload</summary>
        <label class="automation-form-label" for="automation-test-payload-body">Request body <span class="automation-form-hint">JSON or plain text</span></label>
        <textarea id="automation-test-payload-body" class="automation-form-input automation-form-textarea" rows="3" spellcheck="false" placeholder='{"alert": "disk full", "host": "nas"}'></textarea>
        <div class="automation-test-payload-row">
          <span class="automation-dim" id="automation-test-payload-msg" role="status" aria-live="polite">${esc(_payloadMsg.id === automation.id ? _payloadMsg.text : '')}</span>
          <button type="button" class="memory-toolbar-btn active" data-act="test-payload">${icon('run', 10)}<span>Send and run</span></button>
        </div>
      </details>`));
  }
  const health = healthText(automation.health);
  if (health) rows.push(_row('Recent', `<span class="${automation.health.last_delivery_failed || automation.health.runs_ok_7 < automation.health.runs_total_7 ? 'automation-health is-bad' : 'automation-health'}">${esc(health)}</span>`));
  const hs = automation.health || {};
  if (hs.last_success_at || hs.consecutive_failures || hs.overdue) {
    const bits = [hs.last_success_at ? `${esc(fmtInZone(hs.last_success_at, automation.timezone || S.zone))} <span class="automation-dim">${esc(relTime(hs.last_success_at))}</span>` : '<span class="automation-dim">never</span>'];
    if (hs.consecutive_failures) bits.push(`<span class="automation-health is-bad">${hs.consecutive_failures} failed run${hs.consecutive_failures === 1 ? '' : 's'} in a row</span>`);
    rows.push(_row('Last good run', bits.join(' \u00b7 ')));
    if (hs.overdue) {
      rows.push(_row('', `<div class="automation-warn">${icon('alert', 11)}<span>Overdue: expected a good run by ${esc(fmtInZone(hs.overdue_expected_by, automation.timezone || S.zone))}. Check its runs, its schedule, or whether Outis was down.</span></div>`));
    }
  }
  const upcoming = automation.next_runs || [];
  if (automation.status === 'paused') rows.push(_row('Next', '<span class="automation-dim">Paused — nothing scheduled</span>'));
  else if (automation.status === 'completed') rows.push(_row('Next', '<span class="automation-dim">Done — no further runs</span>'));
  else if (upcoming.length) {
    rows.push(_row('Next', `<ol class="automation-next-runs">${upcoming.map(r =>
      `<li>${esc(fmtLocalIso(r.local))} <span class="automation-dim">${esc(relTime(r.utc))}</span></li>`).join('')}</ol>`));
  }
  const retry = automation.retry || {};
  const dflt = retry.is_default ? ' <span class="automation-dim">(default)</span>' : '';
  const off = S.info && S.info.retries_enabled === false
    ? ' <span class="automation-dim">— retries are switched off in Settings</span>' : '';
  if (retry.max_retries) {
    const delays = (retry.delays || []).slice(0, retry.max_retries).join(', ');
    let txt = esc(`${retry.max_retries} ${retry.max_retries === 1 ? 'retry' : 'retries'}${delays ? ` after ${delays} min` : ''}`) + dflt + off;
    if (retry.pending_attempt) txt += ` <span class="automation-dim">— retry ${esc(retry.pending_attempt)} of ${esc(retry.max_retries)} pending</span>`;
    rows.push(_row('On failure', txt));
  } else {
    rows.push(_row('On failure', `<span class="automation-dim">No retries</span>${dflt}`));
  }
  const al = automation.alerts;
  if (al) {
    let txt = esc(al.after_failures > 1 ? `After ${al.after_failures} failed runs in a row` : 'After a failed run')
      + (al.is_default ? ' <span class="automation-dim">(default)</span>' : '');
    if (al.mute?.mode === 'success') txt += ' <span class="automation-dim">— muted until it works again</span>';
    else if (al.mute?.mode === 'until') txt += ` <span class="automation-dim">— muted until ${esc(fmtInZone(al.mute.until, S.zone, {}))}</span>`;
    rows.push(_row('Failure alerts', txt));
  }
  const c = automation.continuation || {};
  if (c.hop_count || c.state_preview) {
    rows.push(_row('Follow-ups', `${esc(c.hop_count || 0)} of ${esc(c.max_hops || '?')} follow-up runs used`
      + (c.state_preview ? `<pre class="automation-notes">${esc(c.state_preview)}</pre>` : '')));
  }
  return `<div class="automation-section-title">Schedule</div>${rows.join('')}`;
}

function _actionDesc(automation) {
  const a = (_actionsCache || []).find(x => x.name === automation.action);
  return a ? a.description : '';
}

function _modelLabel(automation) {
  if (automation.model) return esc(automation.model.split('/').pop()) + (automation.host_problem ? ' ' + hostDotHtml(automation.host_problem) : '');
  const name = S.info?.model?.name;
  if (name) return `<span class="automation-dim">Default (${esc(name.split('/').pop())})</span>`;
  return noModel() ? '<span class="automation-dim is-bad">None set up</span>' : '<span class="automation-dim">Default (Automations & jobs model)</span>';
}

function _whatHtml(automation) {
  const rows = [];
  const type = automation.automation_type || 'llm';
  if (type === 'action') {
    const desc = _actionDesc(automation);
    rows.push(_row('Action', `${esc(actionLabel(automation.action || '?'))}${desc ? `<div class="automation-dim">${esc(desc)}</div>` : ''}`));
    if (automation.action === 'notify') rows.push(_row('Text', `<div class="automation-prompt-text">${esc(automation.prompt || '')}</div>`));
    if (Array.isArray(automation.options_on)) {
      const meta = (_actionsCache || []).find(x => x.name === automation.action);
      const label = (k) => (meta?.options || []).find(o => o.key === k)?.label || k;
      rows.push(_row('Options', automation.options_on.length ? esc(automation.options_on.map(label).join(', ')) : '<span class="automation-dim">None on (runs do nothing)</span>'));
    }
  } else {
    rows.push(_row(type === 'research' ? 'Question' : 'Prompt', `<div class="automation-prompt-text">${esc(automation.prompt || '')}</div>`));
  }
  if (type === 'research') {
    const spec = automation.research_spec && typeof automation.research_spec === 'object' ? automation.research_spec : null;
    const order = ['preset', 'format', 'length', 'depth', 'citation_style'];
    const rank = (k) => (order.includes(k) ? order.indexOf(k) : order.length);
    const bits = spec ? Object.entries(spec).sort(([a], [b]) => rank(a) - rank(b)).map(([k, v]) => {
      const val = k === 'personal_context' && v && typeof v === 'object' ? (v.enabled === false ? 'off' : 'on')
        : Array.isArray(v) ? v.join(', ') : (v && typeof v === 'object' ? JSON.stringify(v) : String(v));
      return `${k.replace(/_/g, ' ')}: ${val.replace(/_/g, ' ')}`;
    }) : [];
    rows.push(_row('Report', bits.length ? esc(bits.join('; ')) : '<span class="automation-dim">Settings defaults</span>'));
  }
  if (usesModel(type, automation.action)) rows.push(_row('Model', _modelLabel(automation)));
  if (type === 'llm' && automation.character_id) rows.push(_row('Persona', esc(automation.character_id.charAt(0).toUpperCase() + automation.character_id.slice(1))));
  const out = automation.output_target || 'inbox';
  const isEmail = parseEmailTarget(out).enabled;
  const help = OUTPUT_HELP[isEmail ? 'email' : out.split(':')[0]] || '';
  rows.push(_row('Delivery', `${esc(outputLabel(out, _targetsCache || [], automation.output_chat_name || ''))}${help ? `<div class="automation-dim">${esc(help)}</div>` : ''}`));
  rows.push(_row('Category', esc(categoryFor(automation)) + ((automation.tags || []).length
    ? ` <span class="automation-dim">${(automation.tags || []).map(t => `#${esc(t)}`).join(' ')}</span>` : '')));
  if (automation.save_to) rows.push(_row('Also saved', esc(outputLabel(automation.save_to))));
  if (notifiesOnFinish(type) && out !== 'notification') {
    rows.push(_row('Browser', automation.notifications_enabled === false ? '<span class="automation-dim">No extra notification</span>' : 'Also notifies in the browser'));
  }
  rows.push(_row('Activity', automation.needs_you === false ? '<span class="automation-dim">Results not marked New</span>' : 'Results New until opened'));
  if (automation.then_automation_id) {
    const next = S.byId.get(automation.then_automation_id);
    rows.push(_row('Then', next ? `<a href="#" class="automation-link" data-act="open-automation" data-id="${esc(next.id)}">${esc(next.name)}</a>` : '<span class="automation-dim">(missing automation)</span>'));
  }
  return `<div class="automation-section-title">What it does</div>${rows.join('')}`;
}

const chips = (list, cls = '') => list.map(x => `<span class="automation-chip automation-chip-muted ${cls}">${esc(x)}</span>`).join('');

function _toolChips(names) {
  return chips((names || []).map(toolLabel));
}

function _permsHtml(automation) {
  const p = automation.permissions || {};
  const rows = [];
  const type = automation.automation_type || 'llm';
  const unattended = p.unattended_tools || [];
  if (type === 'llm') {
    const labels = automation.tool_family_labels || [];
    if (Array.isArray(automation.tool_families)) {
      rows.push(_row('Tools', labels.length ? `<div class="automation-chips">${chips(labels)}</div>` : '<span class="automation-dim">None (a plain model answer)</span>'));
    } else {
      rows.push(_row('Tools', '<span class="automation-dim">Not pinned: every tool; reads run, writes and code go to review each run.</span>'
        + '<div class="automation-dim">Edit the automation to choose its families.</div>'));
    }
    if (Array.isArray(automation.tool_names) && automation.tool_names.length) {
      rows.push(_row('Only these', `<div class="automation-chips">${_toolChips(automation.tool_names)}</div><div class="automation-dim">The automation is offered exactly these tools.</div>`));
    }
    if ((automation.review_families || []).length) {
      const byFam = automation.review_family_tools || {};
      const reviewed = [...new Set(automation.review_families.flatMap(f => byFam[f] || []))];
      const trusted = automation.review_trusted || [];
      rows.push(_row('Reviewed', `<div class="automation-chips">${reviewed.length ? _toolChips(reviewed) : chips(automation.review_families.map(_famLabel))}</div>`
        + '<div class="automation-dim">Each call to these goes to the reviewer or to you first: whoever saved the automation (an agent or a chat turn) could not allow them. Edit and save the automation here to allow them.</div>'
        + (trusted.length ? `<div class="automation-dim">Trusted in Settings › Agent Tools › Trust (${esc(trusted.map(toolLabel).join(', '))}), but the automation's review comes first.</div>` : '')));
    }
    rows.push(_row('Memories', automation.gather_context ? 'Gathers related wiki pages, entities and memories before each run'
      : automation.use_memory ? 'Uses relevant memories' : '<span class="automation-dim">Off</span>'));
    if (automation.overnight) rows.push(_row('Runs', 'In the overnight window: a due run waits in Automations > Queue until you are away'));
    if (automation.since_viewed) rows.push(_row('Since last look', 'What changed on items you opened, since you last opened each, goes into each run'));
    if (automation.reply_note) rows.push(_row('Your replies', `Saved, dated, to the wiki page ${esc(automation.reply_note.replace(/^note:/i, ''))}`));
    if (automation.format) rows.push(_row('Format', `Writes following the ${esc(automation.format)} writing guide (Library › Wiki › Formats)`));
    if (automation.task_filter) rows.push(_row('Tasks as input', `Saved filter ${esc(automation.task_filter_name || 'deleted')}: its current tasks go into each run`));
    rows.push(_row('Past runs', automation.keep_runs > 0 ? `Keeps the last ${esc(automation.keep_runs)} runs' messages and replies` : '<span class="automation-dim">Off</span>'));
    for (const [label, html] of qualityRows(automation, describeCheck)) rows.push(_row(label, html));
    if (automation.monitor?.url) {
      const parts = [automation.monitor.selector && `selector ${automation.monitor.selector}`, automation.monitor.json_path && `JSON path ${automation.monitor.json_path}`,
                     automation.monitor.regex && `regex ${automation.monitor.regex}`].filter(Boolean);
      rows.push(_row('Runs when', `${esc(automation.monitor.url)} changes${parts.length ? ` <span class="automation-dim">(${esc(parts.join(', '))})</span>` : ''}`));
    } else if (automation.monitor?.kind === 'script') {
      const lang = automation.monitor.lang === 'bash' ? 'Bash' : 'Python';
      const review = automation.monitor_review || {};
      const state = review.verdict === 'pass' ? 'reviewed' : review.verdict === 'user' ? 'approved by you'
        : 'waits for your approval (edit the automation to approve it)';
      rows.push(_row('Runs when', `the output of its ${lang} check script changes <span class="automation-dim">(${esc(state)})</span>`));
    }
    if (automation.monitor?.mode === 'output') rows.push(_row('On a change', 'Sends the new value as-is <span class="automation-dim">(no AI call; empty output sends nothing)</span>'));
    else if (automation.monitor?.mode === 'diff') rows.push(_row('On a change', 'Sends only what changed <span class="automation-dim">(no AI call)</span>'));
    (automation.family_warnings || []).concat(automation.delivery_warnings || [])
      .forEach(w => rows.push(_row('', `<div class="automation-warn">${icon('alert', 11)}<span>${esc(w)}</span></div>`)));
  } else {
    const tools = p.tools || [];
    rows.push(_row('Tools', tools.length ? `<div class="automation-chips">${_toolChips(tools)}</div>` : '<span class="automation-dim">None (plain model call)</span>'));
    if ((p.backends || []).length) rows.push(_row('Services', `<div class="automation-chips">${chips(p.backends)}</div>`));
  }
  if (unattended.length) {
    rows.push(_row('Runs without asking', `<div class="automation-chips">${chips(unattended)}</div>`
      + '<div class="automation-dim">Set in <a href="#" class="automation-link" data-act="open-trust">Settings › Security › Approve</a>.</div>'));
  }
  const refuse = automation.outside_tools === 'refuse';
  rows.push(_row('Other tools', refuse
    ? 'Refused <div class="automation-dim">Calls outside its tools are blocked and the run reports them.</div>'
    : 'Sent to review <div class="automation-dim">Runs see only its tools; a call to another tool by name goes to the reviewer or to you.</div>'));
  const legacy = automation.legacy_identity_warning || p.legacy_identity_warning || [];
  if (legacy.length) {
    rows.push(_row('', `<div class="automation-warn">${icon('alert', 11)}<span>Saved before services were locked to their setup: ${esc(legacy.join(', '))}. Edit and save the automation to lock its services.</span></div>`));
  }
  return `<div class="automation-section-title">What it can use</div>${rows.join('')}`;
}

// ── Runs ────────────────────────────────────────────────────────

function _reloadRuns(id) {
  const t = S.byId.get(id);
  if (t && S.detailId === t.id) _loadRuns(t, { reset: true });
}

async function _loadRuns(automation, { reset = false } = {}) {
  const id = automation.id;
  const seq = ++_runsSeq;
  const offset = reset ? 0 : _runs.filter(r => !_pinned.has(r.id)).length;
  try {
    const data = await api.listRuns(id, offset, RUNS_PAGE);
    if (S.detailId !== id || seq !== _runsSeq) return;
    const page = data.runs || [];
    if (reset) {
      const ids = new Set(page.map(r => r.id));
      const oldest = page.length ? page[page.length - 1].started_at || '' : '';
      const older = _runs.filter(r => !ids.has(r.id) && (r.started_at || '') < oldest);
      _runs = page.concat(page.length >= RUNS_PAGE ? older : []);
      _runsHasMore = older.length ? _runsHasMore || !!data.has_more : !!data.has_more;
    } else {
      const ids = new Set(_runs.map(r => r.id));
      _runs = _runs.concat(page.filter(r => !ids.has(r.id)));
      _runsHasMore = !!data.has_more;
    }
    _runsTotal = data.total ?? _runs.length;
    _runsError = '';
    const newest = _runs[0];
    if (newest && isBadRun(newest) && newest.status !== 'running' && !_autoOpened.has(newest.id)) {
      _autoOpened.add(newest.id);
      _openRuns.add(newest.id);
    }
  } catch (e) {
    if (S.detailId !== id || seq !== _runsSeq) return;
    _runsError = friendlyError(e, "Couldn't load runs.");
  }
  _renderRuns(automation);
  if (_focusRun) _applyFocusRun(automation);
}

/** Open one run (Needs you): expand, scroll, mark read. */
export function focusRun(runId) {
  _focusRun = String(runId || '');
  const automation = S.byId.get(S.detailId);
  if (automation && (_runs.length || _runsTotal)) _applyFocusRun(automation);
}

async function _applyFocusRun(automation) {
  const id = _focusRun;
  _focusRun = '';
  if (!id) return;
  if (!_runs.some(r => r.id === id)) {
    try {
      const out = await api.getRun(id);
      if (out?.run && out.run.automation_id === automation.id && S.detailId === automation.id && !_runs.some(r => r.id === id)) {
        _pinned.add(id);
        _runs.push(out.run);
        _runs.sort((a, b) => String(b.started_at || '').localeCompare(String(a.started_at || '')));
      }
    } catch (_) { /* gone */ }
  }
  const run = _runs.find(r => r.id === id);
  if (!run || S.detailId !== automation.id) return;
  _openRuns.add(id);
  _markRead(run);
  _renderRuns(automation);
  const el = body()?.querySelector(`.automation-run[data-run-id="${CSS.escape(id)}"]`);
  el?.scrollIntoView({ block: 'start' });
  el?.querySelector('.automation-run-head')?.focus({ preventScroll: true });
}

function _markRead(run) {
  // opened = seen in Activity New (server skips runs that do not count)
  if (!run || run._seenSent || ['running', 'queued'].includes(run.status || '')) return;
  run._seenSent = true;
  api.markRunRead(run.id).catch((err) => {
    console.warn('[automations] mark seen failed', err);
    run._seenSent = false;
  });
}

// ── Changes ─────────────────────────────────────────────────────

/** Change count from run details (src/automations/run_changes.count). */
function _changeCount(run) {
  const d = run.details || {};
  let n = (d.changes || []).length + (d.changes_more || 0);
  if ((d.changes || []).length && Array.isArray(d.undo?.items)) n = d.undo.items.filter(i => i && i.status !== 'undone').length + (d.changes_more || 0);
  if (d.record && !d.record.undone) n += (d.record.items || []).length + (d.record.more || 0);
  if (d.notebook && !d.notebook.undo) n += ((d.notebook.report || {}).pages || []).length;
  return n;
}

const _CHANGE_WORD = { created: 'created', edited: 'edited', deleted: 'deleted' };

function _changeItemHtml(runId, it, i, done) {
  const label = esc(it.label || 'Change');
  const name = it.href && !it.deleted ? `<a href="${esc(it.href)}" class="automation-link" title="Open">${label}</a>` : label;
  const word = it.kind === 'call' ? (it.tool || 'call') : it.kind === 'delivery' ? 'delivery' : (_CHANGE_WORD[it.change] || it.change || it.kind);
  const gone = it.deleted ? ' <span class="automation-chip automation-run-chip is-bad">deleted</span>' : '';
  const detail = it.detail && it.detail !== it.label ? ` <span class="automation-dim">${esc(it.detail)}</span>` : '';
  const more = (it.links || []).slice(1).map(l => l.deleted
    ? `<span class="automation-dim">${esc(l.label)} (deleted)</span>`
    : `<a href="${esc(l.href)}" class="automation-link">${esc(l.label)}</a>`).join(', ');
  const settings = (it.settings || []).length ? ` <span class="automation-dim">settings: ${esc(it.settings.join(', '))}</span>` : '';
  const flags = (it.uncertain ? ' <span class="automation-chip automation-run-chip is-bad">uncertain</span>' : '')
    + (it.via ? ` <span class="automation-dim">(${esc(it.via)})</span>` : '');
  const diff = it.diff ? `<details class="automation-run-diff" data-diff="${i}"${_openDiffs.has(`${runId}:${i}`) ? ' open' : ''}><summary class="automation-dim">Diff${it.diff.truncated ? ' (long text cut)' : ''}</summary></details>` : '';
  const was = it.undo_key ? done?.[it.undo_key] : '';
  const undo = !it.undo_key ? '' : was
    ? ` <span class="automation-dim">(${esc(_UNDO_WORD[was] || was)})</span>`
    : ` <button type="button" class="memory-toolbar-btn" data-run-act="undo-change" data-undo-key="${esc(it.undo_key)}" title="Put back only this change">${icon('revert', 11)}<span>Undo</span></button>`;
  return `<li class="automation-run-change" data-kind="${esc(it.kind || '')}"><code>${esc(word)}</code> ${name}${gone}${flags}${detail}${more ? ` <span class="automation-dim">·</span> ${more}` : ''}${settings}${undo}${diff}</li>`;
}

function _changesHtml(run) {
  if (['running', 'queued'].includes(run.status || '')) return '';
  const d = run.details || {};
  if (!(d.changes || []).length) {
    return _changeCount(run) ? '' : '<div class="automation-run-changes"><div class="automation-section-label">Changes</div><div class="automation-dim">No changes</div></div>';
  }
  const c = _changes.get(run.id);
  let inner;
  if (!c || c.state === 'loading') inner = '<div class="automation-dim">Loading changes…</div>';
  else if (c.state === 'error') inner = `<div class="automation-dim">${esc(c.error || "Couldn't load the changes.")} <button type="button" class="memory-toolbar-btn" data-run-act="changes-retry">Retry</button></div>`;
  else {
    const items = c.data.items || [];
    const n = items.length + (c.data.more || 0);
    const done = Object.fromEntries((c.data.undo?.done?.items || []).filter(u => u.key).map(u => [u.key, u.status]));
    inner = n ? `<ul class="automation-run-nb-pages automation-run-change-list">${items.map((it, i) => _changeItemHtml(run.id, it, i, done)).join('')}${c.data.more ? `<li class="automation-dim">… and ${esc(c.data.more)} more</li>` : ''}</ul>`
      : '<div class="automation-dim">No changes</div>';
    return `<div class="automation-run-changes"><div class="automation-section-label">Changes (${n})</div>${inner}${_promptUndoHtml(c.data.undo?.done)}</div>`;
  }
  return `<div class="automation-run-changes"><div class="automation-section-label">Changes</div>${inner}</div>`;
}

const _UNDO_WORD = { undone: 'undone', skipped: 'changed since — skipped', cannot: "can't be undone", failed: 'failed', running: 'not finished' };

function _promptUndoSummary(u) {
  const parts = ['undone', 'skipped', 'cannot', 'failed'].filter(k => u[k]).map(k => `${u[k]} ${_UNDO_WORD[k]}`);
  if (u.not_recorded) parts.push(`${u.not_recorded} not recorded (not undone)`);
  return parts.join(', ') || 'nothing to undo';
}

function _promptUndoHtml(u) {
  if (!u || !Array.isArray(u.items)) return '';
  const rows = u.items.map(it => `<li class="automation-run-undo-item" data-status="${esc(it.status || '')}"><code>${esc(_UNDO_WORD[it.status] || it.status || '')}</code> ${esc(it.label || 'Change')}${it.message ? ` <span class="automation-dim">${esc(it.message)}</span>` : ''}</li>`).join('');
  return `<div class="automation-run-undo"><div class="automation-section-label">Undone</div><div class="automation-dim">${esc(_promptUndoSummary(u))}</div><ul class="automation-run-nb-pages">${rows}</ul></div>`;
}

const _canUndoPrompt = (run) => !['running', 'queued'].includes(run.status || '') && !!_changes.get(run.id)?.data?.undo?.can;

async function _undoPrompt(automation, run, btn) {
  const retry = !!_changes.get(run.id)?.data?.undo?.done;
  const ok = await uiModule.styledConfirm(retry
    ? 'Try again what the last Undo could not finish? What was undone stays undone.'
    : 'Put back what this run changed, newest first? Anything changed since the run is left as it is.', { confirmText: retry ? 'Retry undo' : 'Undo run', danger: true });
  if (!ok) return;
  btn.disabled = true;
  try {
    const out = await api.undoPromptRun(run.id);
    const u = out.undo || {};
    run.details = { ...(run.details || {}), undo: u };
    _changes.delete(run.id);
    _loadChanges(automation, run);
    uiModule.showToast?.(`Undo: ${_promptUndoSummary(u)}.`);
    try { window.dispatchEvent(new CustomEvent('outis:needs-you-refresh')); } catch (_) {}
  } catch (err) {
    btn.disabled = false;
    uiModule.showError(err.message);
  }
}

/** Undo one journaled change (its undo_key). */
async function _undoChange(automation, run, btn) {
  btn.disabled = true;
  try {
    const out = await api.undoRunItem(run.id, btn.dataset.undoKey);
    const it = (out.undo?.items || []).find(u => u.key === btn.dataset.undoKey) || {};
    _changes.delete(run.id);
    _loadChanges(automation, run);
    uiModule.showToast?.(it.status === 'undone' ? 'Change undone.' : `${_UNDO_WORD[it.status] || it.status || 'Not undone'}${it.message ? `: ${it.message}` : ''}`);
  } catch (err) {
    btn.disabled = false;
    uiModule.showError(err.message);
  }
}

async function _loadChanges(automation, run) {
  if (_changes.has(run.id) && _changes.get(run.id).state !== 'error') return;
  _changes.set(run.id, { state: 'loading' });
  try {
    const data = await api.runChanges(run.id);
    _changes.set(run.id, { state: 'ok', data: data || { items: [] } });
  } catch (e) {
    _changes.set(run.id, { state: 'error', error: friendlyError(e, "Couldn't load the changes.") });
  }
  if (S.detailId === automation.id) _renderRuns(automation);
}

/** Mount change diff when its <details> opens. */
function _mountDiff(detailsEl) {
  if (!detailsEl || detailsEl.dataset.mounted) return;
  const runId = detailsEl.closest('.automation-run')?.dataset.runId;
  const it = (_changes.get(runId)?.data?.items || [])[Number(detailsEl.dataset.diff)];
  if (!it || !it.diff) return;
  detailsEl.dataset.mounted = '1';
  detailsEl.appendChild(renderLineDiff(it.diff.before || '', it.diff.after || '', { label: `Changes to ${it.label || 'item'}` }));
}

function _renderRuns(automation) {
  const wrap = body()?.querySelector('.automations-detail [data-runs]');
  if (!wrap) return;
  const count = body().querySelector('.automations-detail [data-runs-count]');
  if (count) count.textContent = _runsTotal ? String(_runsTotal) : '';
  const clear = body().querySelector('.automations-detail [data-act="clear-runs"]');
  if (clear) clear.hidden = !(_runsTotal > 1);
  if (_runsError && !_runs.length) {
    wrap.innerHTML = errorHtml({ text: _runsError, compact: true, className: 'automations-empty', action: { label: 'Retry', data: { act: 'runs-retry' } } });
    return;
  }
  if (!_runs.length) {
    wrap.innerHTML = emptyHtml({ text: 'No runs yet.', compact: true, className: 'automations-empty' });
    return;
  }
  const focusedRun = wrap.contains(document.activeElement) ? document.activeElement.closest('.automation-run')?.dataset.runId : null;
  automsgBefore();
  wrap.innerHTML = _runs.map(r => _runHtml(automation, r)).join('')
    + (_runsHasMore ? '<button type="button" class="memory-toolbar-btn automations-load-more" data-act="runs-more">Load older runs</button>' : '');
  mountSpinners(wrap);
  mountTimelines(wrap, _runs);
  mountRunInputs(wrap);
  noteRuns(_runs); mountFeedback(wrap);
  _runs.forEach(r => { if (_openRuns.has(r.id) && (r.details?.changes || []).length && !_changes.has(r.id)) _loadChanges(automation, r); });
  wrap.querySelectorAll('details.automation-run-diff[open]').forEach(_mountDiff);
  if (focusedRun && !automsgAfter()) wrap.querySelector(`.automation-run[data-run-id="${CSS.escape(focusedRun)}"] .automation-run-head`)?.focus();
  startTicker();
}

function _runHtml(automation, run) {
  const open = _openRuns.has(run.id);
  const running = run.status === 'running' || run.status === 'queued';
  const result = String(run.result || '');
  const err = String(run.error || '');
  const type = automation.automation_type || 'llm';
  const chatWorthy = (type === 'llm' || type === 'research') && !!automation.session_id && result.trim() && !running && (automation.output_target || 'inbox') === 'session';
  const researchId = type === 'research' && automation.session_id ? automation.session_id : '';
  const canRetry = !running && saysWhy(run) && run.status !== 'needs_approval' && automation.status !== 'completed'
    && !['running', 'queued'].includes(automation.live_state)
    && (!automation.needs_privilege || privilegeAllowed(automation.needs_privilege));
  const nb = run.details?.notebook;
  const canUndo = (!running && !!nb && !nb.undo && (nb.report?.pages || []).length > 0) || canUndoWholeRecord(run)
    || _canUndoPrompt(run);
  const right = run.status === 'running'
    ? `<span class="automation-run-live"><span data-spin></span>${elapsedHtml(run.started_at)}</span>`
    : `<span class="automation-run-meta">${runMetaHtml(run)}</span>`;
  const bodyId = `automation-run-body-${esc(run.id)}`;
  const bodyHtml = !open ? '' : `
    <div class="automation-run-body" id="${bodyId}">
      ${err ? `<div class="automation-run-error"><div class="automation-section-label">Error</div><pre>${esc(err)}</pre></div>` : ''}
      ${run.waiting_reason && running ? `<div class="automation-dim">${esc(run.waiting_reason)}</div>` : ''}
      ${(run.warnings || []).length ? `<div class="automation-run-warnings">${run.warnings.map(w => `<div class="automation-warn">${icon('alert', 11)}<span>${esc(typeof w === 'string' ? w : (w && (w.message || w.text)) || JSON.stringify(w))}</span></div>`).join('')}</div>` : ''}
      ${toolFailuresHtml(run.tool_failures)}
      ${hasMessageArea(run, type) ? runMessagesHtml(run) : (result.trim() ? `<div class="automation-run-output automation-log-row-body">${outputHtml(result)}</div>` : (err ? '' : `<div class="automation-dim">${running ? 'Still running.' : 'No output.'}</div>`))}
      ${runInputHtml(run, S.zone)}
      ${timelineSlot(run)}
      ${_notebookHtml(run)}
      ${recordHtml(run)}
      ${_changesHtml(run)}
      ${feedbackHtml(run, type)}
      <div class="automation-run-actions">
        ${canUndo ? `<button type="button" class="memory-toolbar-btn" data-run-act="undo" title="${canUndoWholeRecord(run) || _canUndoPrompt(run) ? 'Put back everything this run changed' : 'Put every wiki page this run changed back the way it was'}">${icon('revert', 11)}<span>${!canUndoWholeRecord(run) && _canUndoPrompt(run) && _changes.get(run.id)?.data?.undo?.done ? 'Retry undo' : 'Undo this run'}</span></button>` : ''}
        ${canRetry ? `<button type="button" class="memory-toolbar-btn" data-run-act="retry" title="Run the automation again now">${icon('refresh', 11)}<span>Retry this run</span></button>` : ''}
        ${runInputActionsHtml(run, { canStart: automation.status !== 'completed' && !['running', 'queued'].includes(automation.live_state) && (!automation.needs_privilege || privilegeAllowed(automation.needs_privilege)), prompt: type === 'llm' })}
        ${chatWorthy ? `<button type="button" class="memory-toolbar-btn" data-run-act="chat" title="Open the automation's chat at this run">${icon('chat', 11)}<span>Open in chat</span></button>` : ''}
        ${running || automation.draft ? '' : `<button type="button" class="memory-toolbar-btn" data-run-act="adjust" title="Talk this automation through in its chat, starting from this run, and change it there">${icon('edit', 11)}<span>Adjust</span></button>`}
        ${researchId && result.trim() ? `<button type="button" class="memory-toolbar-btn" data-run-act="report">${icon('external', 11)}<span>Visual report</span></button>` : ''}
        ${result.trim() || err ? `<button type="button" class="memory-toolbar-btn" data-run-act="copy">${icon('copy', 11)}<span>Copy</span></button>` : ''}
      </div>
    </div>`;
  return `
    <div class="automation-run${open ? ' expanded' : ''}${isBadRun(run) ? ' is-bad' : ''}" data-run-id="${esc(run.id)}">
      <button type="button" class="automation-run-head" aria-expanded="${open}"${open ? ` aria-controls="${bodyId}"` : ''}>
        <span class="automation-run-caret">${icon('chevron', 10)}</span>
        <span class="automation-run-time">${timeLabel(run.started_at, S.zone)}</span>
        ${runStatusChip(run.status)}${runMarksHtml(run)}
        <span class="automation-run-spacer"></span>
        ${right}
      </button>
      ${(() => { const h = headlineHtml(run, type); return h ? `<div class="automation-run-headline">${h}</div>` : ''; })()}
      ${open ? '' : runReasonHtml(run)}
      ${bodyHtml}
    </div>`;
}

/** Undo run, show outcome. */
async function _undoRun(automation, run, btn) {
  if (canUndoWholeRecord(run)) { _undoRecord(automation, run, btn); return; }
  if (_canUndoPrompt(run)) { _undoPrompt(automation, run, btn); return; }
  const ok = await uiModule.styledConfirm('Put every wiki page this run changed back the way it was?', { confirmText: 'Undo run', danger: true });
  if (!ok) return;
  btn.disabled = true;
  try {
    const out = await api.undoNotebookRun(run.id);
    const nb = out.run?.details;
    if (nb) run.details = { ...(run.details || {}), notebook: nb };
    _renderRuns(automation);
    const u = nb?.undo || {};
    uiModule.showToast?.(`Undone: ${u.undone || 0} page(s) put back` + (u.conflicts ? `; ${u.conflicts} changed again since and left as they are.` : '.'));
  } catch (err) {
    btn.disabled = false;
    uiModule.showError(err.message);
  }
}

/** Undo one change (item step or Organise op). */
async function _undoOne(automation, run, btn, kind) {
  const n = parseInt(kind === 'op' ? btn.dataset.op : btn.dataset.step, 10);
  if (!Number.isInteger(n)) return;
  btn.disabled = true;
  try {
    const out = kind === 'op' ? await api.undoOrganiseOp(run.id, n) : await api.undoHousekeepingStep(run.id, n);
    if (out.run?.record) run.details = { ...(run.details || {}), record: out.run.record };
    _renderRuns(automation);
    uiModule.showToast?.('Change put back.');
  } catch (err) {
    btn.disabled = false;
    uiModule.showError(err.message);
  }
}

/** Undo whole clean-up run. */
async function _undoRecord(automation, run, btn) {
  btn.disabled = true;
  try {
    const out = await api.undoHousekeepingRun(run.id);
    if (out.run?.record) run.details = { ...(run.details || {}), record: out.run.record };
    _renderRuns(automation);
    const u = out.run?.record?.undone || {};
    uiModule.showToast?.(`Undone: ${u.undone || 0} change(s) put back` + (u.conflicts ? `; ${u.conflicts} changed again since and left as they are.` : '.'));
  } catch (err) {
    btn.disabled = false;
    uiModule.showError(err.message);
  }
}

/** Notebook run pages + undo. */
function _notebookHtml(run) {
  const nb = run.details?.notebook;
  if (!nb) return '';
  const pages = nb.report?.pages || [];
  const parts = [];
  if (pages.length) {
    parts.push(`<div class="automation-section-label">Wiki pages (${pages.length})</div><ul class="automation-run-nb-pages">${pages.map(p =>
      `<li><code>${esc(p.change)}</code> ${p.change === 'removed' ? esc(p.title || p.path)
        : `<a href="#" class="automation-link" data-run-act="open-page" data-path="${esc(p.path)}">${esc(p.title || p.path)}</a>`}</li>`).join('')}</ul>`);
  }
  if (nb.undo) {
    parts.push(`<div class="automation-dim">Undone: ${esc(nb.undo.undone || 0)} page(s) put back${nb.undo.conflicts ? `; ${esc(nb.undo.conflicts)} changed again since and left as they are` : ''}.</div>`);
  }
  return parts.length ? `<div class="automation-run-notebook">${parts.join('')}</div>` : '';
}

/** Run webhook automation once with typed body. */
async function _sendTestPayload(automation, btn) {
  const box = body()?.querySelector('#automation-test-payload-body');
  const msg = body()?.querySelector('#automation-test-payload-msg');
  const text = box?.value ?? '';
  let data = text;
  if (text.trim()) {
    try { data = JSON.parse(text); } catch (_) { data = text; }
  }
  btn.disabled = true;
  const say = (text) => {
    _payloadMsg = { id: automation.id, text };
    const el = body()?.querySelector('#automation-test-payload-msg') || msg;
    if (el) el.textContent = text;
  };
  say('Sending…');
  try {
    const res = await api.testPayload(automation.id, data);
    say(res.queued ? (res.message || 'The automation is running; the test data is queued for its next run.') : 'Started with the test data. The result shows in Runs.');
    nav.refresh({ soon: true });
  } catch (e) {
    say(e.message);
  } finally {
    btn.disabled = false;
  }
}

// ── Wiring (delegated, once per render) ─────────────────────────

function _wire(root) {
  if (!root) return;
  wireReplies(root, { findRun: (id) => _runs.find(r => r.id === id), rerender: () => { const t = S.byId.get(S.detailId); if (t) _renderRuns(t); }, onError: (m) => uiModule.showError(m) });
  wireQuality(root, () => S.byId.get(S.detailId));
  wireFeedback(root, { findRun: (id) => _runs.find(r => r.id === id), reload: () => _reloadRuns(S.detailId) });
  if (!_actionsCache) {
    api.builtinActions().then(a => {
      _actionsCache = a;
      const t = S.byId.get(S.detailId);
      if (t && t.automation_type === 'action') { _sections.what = null; updateDetail(t); }
    });
  }
  if (!_targetsCache) {
    api.outputTargets().then(t => {
      _targetsCache = t;
      const automation = S.byId.get(S.detailId);
      if (automation) { _sections.what = null; updateDetail(automation); }
    });
  }
  if (!_familiesCache) {
    api.familyCatalog().then(list => {
      _familiesCache = list;
      const automation = S.byId.get(S.detailId);
      if (automation && automation.automation_type === 'llm') { _sections.perms = null; updateDetail(automation); }
    });
  }
  root.addEventListener('toggle', (e) => {
    const d = e.target;
    if (!d?.matches?.('details.automation-run-diff')) return;
    const key = `${d.closest('.automation-run')?.dataset.runId}:${d.dataset.diff}`;
    if (d.open) { _openDiffs.add(key); _mountDiff(d); } else _openDiffs.delete(key);
  }, true);
  root.addEventListener('click', async (e) => {
    const automation = S.byId.get(S.detailId);
    const runHead = e.target.closest('.automation-run-head');
    const reason = !runHead && e.target.closest('.automation-run-reason');
    if (runHead || reason) {
      const id = (runHead || reason).closest('.automation-run')?.dataset.runId;
      if (!id) return;
      if (_openRuns.has(id)) _openRuns.delete(id); else { _openRuns.add(id); _markRead(_runs.find(r => r.id === id)); }
      if (automation) _renderRuns(automation);
      root.querySelector(`.automation-run[data-run-id="${CSS.escape(id)}"] .automation-run-head`)?.focus();
      return;
    }
    const runBtn = e.target.closest('[data-run-act]');
    if (runBtn && automation) {
      const run = _runs.find(r => r.id === runBtn.closest('.automation-run')?.dataset.runId);
      if (!run) return;
      const act = runBtn.dataset.runAct;
      if (act === 'chat') actions.openInChat(automation, run);
      else if (act === 'adjust') actions.adjust(automation, run);
      else if (act === 'retry') actions.runNow(automation.id);
      else if (act === 'rerun' || act === 'rerun-dry') actions.rerun(automation.id, run.id, act === 'rerun-dry').then(() => _reloadRuns(automation.id));
      else if (act === 'report') window.open(`/api/research/report/${encodeURIComponent(automation.session_id)}`, '_blank');
      else if (act === 'copy') actions.copyText([run.error, run.result].filter(Boolean).join('\n\n'));
      else if (act === 'open-page') { e.preventDefault(); window.libraryModule?.openPage?.(runBtn.dataset.path); }
      else if (act === 'undo') _undoRun(automation, run, runBtn);
      else if (act === 'undo-change') _undoChange(automation, run, runBtn);
      else if (act === 'changes-retry') _loadChanges(automation, run);
      return;
    }
    const cadence = e.target.closest('[data-cadence]')?.dataset.cadence;
    if (cadence && automation) { if (cadence !== automation.cadence) actions.setCadence(automation.id, cadence); return; }
    const btn = e.target.closest('[data-act]');
    if (!btn) return;
    const act = btn.dataset.act;
    if ((act === 'undo-item' || act === 'undo-op') && automation) {
      const run = _runs.find(r => r.id === btn.closest('.automation-run')?.dataset.runId);
      if (run) _undoOne(automation, run, btn, act === 'undo-op' ? 'op' : 'step');
      return;
    }
    if (act === 'open-ref') { actions.openSourceRef(btn.dataset.ref); return; }
    if (act === 'back') { nav.showList(); return; }
    if (act === 'runs-more' && automation) { btn.disabled = true; _loadRuns(automation); return; }
    if (act === 'runs-retry' && automation) { _loadRuns(automation, { reset: true }); return; }
    if (act === 'clear-runs' && automation) {
      openClearOldRuns({ automationId: automation.id, automationName: automation.name, onDone: () => {
        const t = S.byId.get(automation.id);
        if (t && S.detailId === t.id) { _runs = []; _loadRuns(t, { reset: true }); }
        nav.refresh();
      } });
      return;
    }
    if (act === 'open-trust') {
      e.preventDefault();
      import('../settings/toolPages.js?v=20261027b9')
        .then(m => m.openSetting({ keys: ['automation_unattended_tools'], tab: 'trust' }))
        .catch(() => nav.openSettings('trust'));
      return;
    }
    if (act === 'open-ai-settings') { nav.openSettings('roles'); return; }
    if (act === 'open-hosts-settings') { nav.openSettings('hosts'); return; }
    if (act === 'open-automation') { e.preventDefault(); nav.showDetail(btn.dataset.id); return; }
    if (!automation) return;
    if (act === 'run') actions.runNow(automation.id);
    else if (act === 'dry-run') actions.dryRun(automation.id).then(() => _reloadRuns(automation.id));
    else if (act === 'force') actions.runNow(automation.id, true);
    else if (act === 'stop') actions.stop(automation.id);
    else if (act === 'pause') actions.setPaused(automation.id, true);
    else if (act === 'resume') actions.setPaused(automation.id, false);
    else if (act === 'edit') nav.showForm(automation, { from: 'detail' });
    else if (act === 'delete') actions.remove(automation.id);
    else if (act === 'adjust') actions.adjust(automation);
    else if (act === 'menu') nav.menu(btn, nav.automationMenuItems(automation, { inDetail: true }));
    else if (act === 'approve-held') actions.held(automation.id, 'approve-held').then(() => { _sections.live = null; updateDetail(S.byId.get(automation.id)); });
    else if (act === 'dismiss-held') actions.held(automation.id, 'dismiss-held');
    else if (act === 'dismiss-failure') actions.dismissFailure(automation.id);
    else if (act === 'forget-reported') actions.forgetReported(automation.id);
    else if (act === 'approve-remember') actions.held(automation.id, 'approve-held', { remember: true }).then(() => { _sections.live = null; updateDetail(S.byId.get(automation.id)); });
    else if (act === 'deny-remember') actions.denyRemember(automation);
    else if (act === 'rule-remove') actions.removeRule(automation, btn.dataset.ruleId);
    else if (act === 'allow-tool') actions.allowHeldTool(automation).then(() => { _sections.live = null; _sections.perms = null; updateDetail(S.byId.get(automation.id)); });
    else if (act === 'test-payload') _sendTestPayload(automation, btn);
    else if (act === 'copy-webhook') {
      const input = btn.parentElement?.querySelector('input');
      actions.copyText(input?.value || '');
    } else if (act === 'regen-webhook') {
      const ok = await uiModule.styledConfirm('Make a new webhook URL? The current one stops working.', { confirmText: 'Regenerate' });
      if (!ok) return;
      try {
        await api.regenerateWebhook(automation.id);
        await nav.refresh();
      } catch (err) { uiModule.showError(err.message); }
    }
  });
}
