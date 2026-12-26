import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { sortModelIds } from '../models/sort.js';
import { upgradeDateFields } from '../ui/widgets/dateField.js';
import { errorText, renderError } from '../ui/widgets/panelStates.js';
import { getSettings, invalidateSettings } from '../ui/boot/appConfig.js';
import * as api from './api.js';
import * as tasksApi from '../tasks/api.js';
import { mountConditions, readConditions, mountWindow, readWindow, mountOffset, readOffset, CALENDAR_EVENTS, mountExpect, readExpect, mountFolder, readFolder } from './triggerFields.js';
import { mountRunMode, readRunMode } from './runModeFields.js';
import { mountQuality, readQuality } from './qualityFields.js';
import { mountContext, readContext } from './contextFields.js';
import { S, nav, noModel } from './state.js';
import {
  esc, icon, EMAIL_ACCOUNT_ACTIONS, COMMAND_ACTIONS, usesModel, notifiesOnFinish,
  OUTPUT_HELP, parseEmailTarget, buildEmailTarget, promptConfig, builderToText, builderFromAutomation,
  textToBuilder, scheduleTextFromAutomation, scheduleTextFromDraft, fmtLocalIso, stripZone,
  DAY_LABELS, eventLabel, actionLabel, normClock, tomorrowInZone, humanizeDescription,
  DELIVERY_CHOICES, DELIVERY_SETUP, toolDeliveryTargets, eventDataNote, WEBHOOK_DATA_NOTE,
  toolLabel, CATEGORIES, categoryFor, parseTags, todayDowInZone,
} from './util.js';
import { outputHtml, runStatusChip, mountSpinners } from './runs.js';
import { subscribe as liveSubscribe, connected as liveConnected } from '../ui/live.js';
import { BACKSTOP_MS } from '../ui/widgets/statusChip.js';
import * as researchApi from '../research/projectApi.js?v=20261027b9';
import { researchDefaults, defaultLabel } from '../research/specDefaults.js';

let F = null;

const TYPE_BTNS = [
  ['llm', 'Prompt', 'chat'], ['research', 'Research', 'search'], ['action', 'Action', 'bolt'],
];
const TRIGGER_BTNS = [
  ['schedule', 'Schedule', 'clock'], ['event', 'Event', 'pulse'], ['webhook', 'Webhook', 'link'],
];
const FAMILY_GROUPS = [['builtin', 'Built-in'], ['mcp', 'Services (MCP)'], ['integration', 'Integrations']];

const SPEC_LENGTHS = [['short', 'Short'], ['medium', 'Medium'], ['long', 'Long']];
const SPEC_BUILTIN_LABELS = {
  full_report: 'Full report', classic_report: 'Classic report', literature_review: 'Literature review',
  quick_brief: 'Quick brief', decision_memo: 'Decision memo',
  compare_options: 'Compare options', how_to_checklist: 'How-to checklist', faq: 'FAQ',
  weekly_digest: 'Weekly digest', slide_outline: 'Slide outline',
};
const SPEC_KEYS = ['preset', 'format', 'length', 'depth', 'citation_style'];

const $ = (id) => document.getElementById(id);
const body = () => document.querySelector('#automations-modal .modal-body');

/**
 * Show form. `automation`: existing (has id), draft or null.
 * opts.from: 'list' | 'detail' (return target).
 */
export function renderForm(automation, opts = {}) {
  const root = body();
  if (!root) return;
  if (F) clearTimeout(F.previewTimer);
  const existing = automation && automation.id ? automation : null;
  const draft = existing ? null : (automation || {});
  const zone = existing?.timezone || S.zone;
  const type = existing?.automation_type || draft?.automation_type || 'llm';
  const trigger = existing?.trigger_type || draft?.trigger_type || 'schedule';
  const scheduleText = existing ? scheduleTextFromAutomation(existing, zone)
    : (draft.schedule_text || (draft.schedule ? scheduleTextFromDraft(draft) : 'daily 09:00'));
  const src = existing || draft || {};
  const seeded = !existing && !opts.aiDraft && Object.keys(draft || {}).length > 0;
  const famList = Array.isArray(src.tool_families) ? src.tool_families : null;
  F = {
    existing, draft, zone, type, trigger, from: opts.from || 'list',
    draftId: typeof opts.draftId === 'string' ? opts.draftId : null,
    draftSessionId: typeof opts.draftSessionId === 'string' ? opts.draftSessionId : null,
    tok: { type: 0, action: 0, event: 0, families: 0, infer: 0 },
    saving: false, dirty: !!opts.dirty, scheduleDirty: !existing, previewSeq: 0, previewTimer: null,
    initial: {},
    fam: {
      catalog: null,
      selected: new Set(famList || []),
      // Explicit list or user tick: never re-infer.
      touched: !!famList,
      legacy: !!existing && !famList,
      timer: null,
      tools: Array.isArray(src.tool_names) && src.tool_names.length ? new Set(src.tool_names) : null,
      hadTools: !!(existing && Array.isArray(existing.tool_names) && existing.tool_names.length),
      outside: src.outside_tools === 'refuse' ? 'refuse' : 'review',
    },
    testRun: null,
    spec: (src.research_spec && typeof src.research_spec === 'object') ? { ...src.research_spec } : {},
    hadSpec: !!(existing && existing.research_spec),
    presets: null,
  };
  const retry = existing?.retry || {};
  const hops = existing?.continuation?.max_hops;
  const d = S.info?.defaults || {};
  const retriesCustom = existing && !retry.is_default;
  const alerts = existing?.alerts || {};
  const alertsCustom = existing && alerts.is_default === false;
  root.innerHTML = `
    <div class="admin-card automations-pane automations-form-pane">
      <div class="automations-detail-head">
        <button type="button" class="memory-toolbar-btn automation-back-btn" id="automation-form-back" title="Back (Esc)">${icon('back', 12)}<span>${F.from === 'detail' ? 'Automation' : 'Automations'}</span></button>
        <div class="automations-detail-title"><h2 class="automations-detail-name" tabindex="-1" id="automation-form-title">${existing ? 'Edit automation' : 'New automation'}</h2></div>
      </div>
      <div class="automation-form automations-detail-scroll" id="automation-form">
        ${existing || seeded ? '' : `
        <div class="automation-form-draft">
          <input type="text" id="automation-ai-input" class="automation-form-input" placeholder="Describe it — e.g. &quot;every weekday 7am summarize my unread email&quot;" aria-label="Describe an automation for AI to draft" aria-describedby="automation-ai-error" />
          <button type="button" class="memory-toolbar-btn" id="automation-ai-btn">${icon('sparkle', 11)}<span>Draft with AI</span></button>
        </div>
        <div class="automation-form-error automation-ai-error" id="automation-ai-error" role="alert" hidden></div>`}

        <label class="automation-form-label" for="automation-form-name">Name</label>
        <input type="text" id="automation-form-name" class="automation-form-input" value="${esc(src.name || '')}" placeholder="${existing ? '' : 'Generated from the prompt if blank'}" />

        <div class="automation-form-row2">
          <div><label class="automation-form-label" for="automation-form-category">Category</label>
            <select id="automation-form-category" class="automation-form-input"${existing?.is_builtin ? ' disabled title="Built-in automations keep their category"' : ''}>
              ${existing || src.category ? '' : '<option value="" selected>Default (Custom; actions: their own)</option>'}
              ${CATEGORIES.map(c => `<option value="${c}"${(existing || src.category) && categoryFor(src) === c ? ' selected' : ''}>${c}</option>`).join('')}
            </select></div>
          <div><label class="automation-form-label" for="automation-form-tags">Tags <span class="automation-form-hint">comma-separated</span></label>
            <input type="text" id="automation-form-tags" class="automation-form-input" value="${esc((src.tags || []).join(', '))}" placeholder="e.g. work, weekly" /></div>
        </div>

        <div class="automation-form-label" id="automation-form-type-label">Type</div>
        <div class="automation-form-toggle" id="automation-form-type" role="radiogroup" aria-labelledby="automation-form-type-label">
          ${TYPE_BTNS.map(([v, l, ic]) => `<button type="button" class="automation-toggle-btn${v === type ? ' active' : ''}" data-val="${v}" role="radio" aria-checked="${v === type}" tabindex="${v === type ? 0 : -1}">${icon(ic, 11)}<span>${l}</span></button>`).join('')}
        </div>
        <div id="automation-form-type-opts"></div>

        <div class="automation-form-label" id="automation-form-trigger-label">Trigger</div>
        <div class="automation-form-toggle" id="automation-form-trigger" role="radiogroup" aria-labelledby="automation-form-trigger-label">
          ${TRIGGER_BTNS.map(([v, l, ic]) => `<button type="button" class="automation-toggle-btn${v === trigger ? ' active' : ''}" data-val="${v}" role="radio" aria-checked="${v === trigger}" tabindex="${v === trigger ? 0 : -1}">${icon(ic, 11)}<span>${l}</span></button>`).join('')}
        </div>
        <div id="automation-form-schedule-wrap">
          <label class="automation-form-label" for="automation-form-schedule-text">When <span class="automation-form-hint">times in ${esc(zone)}, 24-hour clock</span></label>
          <input type="text" id="automation-form-schedule-text" class="automation-form-input" spellcheck="false" value="${esc(scheduleText)}"
            placeholder="every weekday 07:00 · in 2h · tomorrow 9 · cron: 0 7 * * 1-5" aria-describedby="automation-form-schedule-preview" />
          <div class="automation-schedule-preview" id="automation-form-schedule-preview" aria-live="polite"></div>
          <div class="automation-schedule-builder" id="automation-form-builder" role="group" aria-label="Schedule builder"></div>
        </div>
        <div id="automation-form-event-wrap"></div>
        <div id="automation-form-webhook-wrap"></div>

        <label class="automation-check" id="automation-form-overnight-row">
          <input type="checkbox" id="automation-form-overnight" ${src.overnight ? 'checked' : ''}>
          <span><span>Run in the overnight window</span><span class="automation-form-help">When it is due, it waits in Automations &gt; Queue and runs while you are away (inside the overnight window, Settings &gt; Automations). For heavy work that is not urgent; Run now still runs at once.</span></span>
        </label>

        <div class="automation-form-label" id="automation-form-delivery-label">Delivery</div>
        <div id="automation-form-delivery" class="automation-choices" role="radiogroup" aria-labelledby="automation-form-delivery-label"><div class="automation-form-help">Loading…</div></div>

        <label class="automation-check" id="automation-form-notif-row">
          <input type="checkbox" id="automation-form-notif" ${src.notifications_enabled === false ? '' : 'checked'}>
          <span><span>Also notify in the browser</span><span class="automation-form-help">A browser notification when a run finishes.</span></span>
        </label>

        <label class="automation-check" id="automation-form-needsyou-row">
          <input type="checkbox" id="automation-form-needsyou" ${src.needs_you === false ? '' : 'checked'}>
          <span><span>Show results as New</span><span class="automation-form-help">Each finished run shows as New in Running &gt; Activity until you open it.</span></span>
        </label>


        <div id="automation-form-families-wrap"></div>
        <div id="automation-form-monitor-wrap"></div>

        <details class="automation-advanced" id="automation-form-advanced"${retriesCustom || alertsCustom || (existing && hops && hops !== d.max_hops) ? ' open' : ''}>
          <summary>Advanced</summary>
          <div class="automation-advanced-grid">
            <label class="automation-form-label" for="automation-form-retries">Retries on failure</label>
            <input type="number" id="automation-form-retries" class="automation-form-input" min="0" max="10" value="${esc(retriesCustom ? retry.max_retries ?? '' : '')}" placeholder="default (${esc(d.max_retries ?? 2)})" />
            <label class="automation-form-label" for="automation-form-delays">Wait between retries (min)</label>
            <input type="text" id="automation-form-delays" class="automation-form-input" value="${esc(retriesCustom ? (retry.delays || []).join(', ') : '')}" placeholder="default (${esc(String(d.retry_delays ?? '5, 15').replace(/,\s*/g, ', '))})" spellcheck="false" />
            <label class="automation-form-label" for="automation-form-alert-after">Alert after failed runs in a row</label>
            <input type="number" id="automation-form-alert-after" class="automation-form-input" min="1" max="20" value="${esc(alertsCustom ? alerts.after_failures ?? '' : '')}" placeholder="default (${esc(existing ? alerts.default ?? 1 : 'by kind')})" />
            <label class="automation-form-label" for="automation-form-hops">Max follow-up runs it can schedule itself</label>
            <input type="number" id="automation-form-hops" class="automation-form-input" min="1" max="100" value="${esc(existing && hops && hops !== d.max_hops ? hops : '')}" placeholder="default (${esc(d.max_hops ?? 10)})" />
            <label class="automation-form-label" for="automation-form-chain">Then run</label>
            <select id="automation-form-chain" class="automation-form-input"><option value="">Nothing</option></select>
          </div>
          <div class="automation-form-help">Empty fields use the default. Failure alerts wait for that many failed runs in a row (a retried attempt is one run); frequent sync and check jobs wait for a few, the rest tell you at once. A follow-up run is one the automation schedules for itself with notes (to continue later); the limit stops runaway chains.${S.info && S.info.retries_enabled === false ? ' Retries are switched off in Settings › Automations.' : ''}</div>
        </details>

        <div class="automation-form-error" id="automation-form-error" role="alert" hidden></div>
        <div class="automation-testrun" id="automation-form-testrun" aria-live="polite" hidden></div>
        <div class="automation-form-actions-warn" id="automation-form-actions-warn" aria-live="polite" hidden></div>
        <div class="automation-form-actions">
          <button type="button" id="automation-form-cancel" class="memory-toolbar-btn">Cancel</button>
          <label class="automation-check automation-test-deliver" style="margin:0;align-items:center" title="Off: the test result shows here only. On: it is also sent to the automation's delivery (notification / app / email).">
            <input type="checkbox" id="automation-form-test-deliver" style="margin:0"><span>Also deliver</span>
          </label>
          <button type="button" id="automation-form-test" class="memory-toolbar-btn" title="Run these settings once now, without saving the automation">${icon('run', 10)}<span>Test run</span></button>
          <button type="button" id="automation-form-save" class="memory-toolbar-btn active">${icon('check', 11)}<span>${existing && !existing.draft ? 'Save' : 'Create'}</span></button>
        </div>
      </div>
    </div>`;

  F.initial = {
    retries: $('automation-form-retries').value, delays: $('automation-form-delays').value, hops: $('automation-form-hops').value,
    alertAfter: $('automation-form-alert-after').value,
  };
  _wire();
  _renderTypeOpts();
  if (_fixedTrigger()) $('automation-form-trigger').querySelectorAll('.automation-toggle-btn').forEach(b => { b.disabled = !b.classList.contains('active'); });
  _renderTrigger();
  _fillOutputs();
  _fillChain();
  _syncNotif();
  _syncAiButton();
  const focusedAtRender = document.activeElement;
  const focusLater = (id) => setTimeout(() => {
    const form = $('automation-form');
    const active = document.activeElement;
    if (active && active !== document.body && active.id !== id
        && (form?.contains(active) || active !== focusedAtRender)) return;
    $(id)?.focus();
  }, 30);
  if (!existing) focusLater('automation-ai-input');
  else focusLater('automation-form-title');
}

// ── Type ────────────────────────────────────────────────────────

function _renderTypeOpts() {
  const box = $('automation-form-type-opts');
  if (!box) return;
  const token = ++F.tok.type;
  const src = F.existing || F.draft || {};
  const type = F.type;
  if (type === 'llm' || type === 'research') {
    const prev = $('automation-form-prompt')?.value;
    const promptText = prev !== undefined ? prev : (src.automation_type === 'action' ? '' : (src.prompt || ''));
    box.innerHTML = `
      <label class="automation-form-label" for="automation-form-prompt">${type === 'research' ? 'Research question' : 'Prompt'}</label>
      <textarea id="automation-form-prompt" class="automation-form-input automation-form-textarea" rows="4" placeholder="${type === 'research' ? 'What should be researched?' : 'What should the AI do?'}">${esc(promptText)}</textarea>
      <div class="automation-form-row2">
        <div><label class="automation-form-label" for="automation-form-model">Model</label>
          <select id="automation-form-model" class="automation-form-input"><option value="">${esc(_defaultModelLabel())}</option></select></div>
        ${type === 'llm' ? `<div><label class="automation-form-label" for="automation-form-persona">Persona</label>
          <select id="automation-form-persona" class="automation-form-input"><option value="">None</option></select></div>` : ''}
      </div>
      <div class="automation-form-warn" id="automation-form-model-warn" role="note" hidden></div>`;
    _fillModels(token, 'type');
    if (type === 'llm') _fillPersonas(token);
  } else {
    box.innerHTML = `
      <label class="automation-form-label" for="automation-form-action">Action</label>
      <select id="automation-form-action" class="automation-form-input"><option value="">Loading…</option></select>
      <div class="automation-form-help" id="automation-form-action-help"></div>
      <div id="automation-form-action-extra"></div>`;
    api.builtinActions().then(list => {
      if (!F || token !== F.tok.type) return;
      const sel = $('automation-form-action');
      if (!sel) return;
      const want = src.action;
      sel.innerHTML = list.length ? list.map(a => `<option value="${esc(a.name)}"${a.name === want ? ' selected' : ''}>${esc(actionLabel(a.name))}</option>`).join('')
        : '<option value="">No actions available</option>';
      if (want && !list.some(a => a.name === want)) {
        sel.insertAdjacentHTML('afterbegin', `<option value="${esc(want)}" selected>${esc(actionLabel(want))}</option>`);
      }
      sel.dataset.loaded = '1';
      sel.addEventListener('change', () => _renderActionExtra(list));
      _renderActionExtra(list);
    });
  }
  _renderFamilies();
  _syncNotif();
}

function _defaultModelLabel() {
  const name = S.info?.model?.name;
  if (name) return `Default (${name.split('/').pop()})`;
  return noModel() ? 'Default (none set up)' : 'Default (Automations & jobs model)';
}

async function _renderActionExtra(list) {
  const sel = $('automation-form-action');
  const extra = $('automation-form-action-extra');
  const help = $('automation-form-action-help');
  if (!sel || !extra) return;
  const token = ++F.tok.action;
  const action = sel.value;
  const meta = (list || []).find(a => a.name === action);
  if (help) help.textContent = meta?.description || '';
  const base = F.existing || F.draft;
  const src = base && base.action === action ? base : null;
  const parts = [];
  if (action === 'notify') {
    const prevText = $('automation-form-reminder')?.value;
    const text = prevText !== undefined ? prevText : (src?.prompt || '');
    parts.push(`<label class="automation-form-label" for="automation-form-reminder">Reminder text</label>
      <textarea id="automation-form-reminder" class="automation-form-input automation-form-textarea" rows="2" placeholder="Remind me to call the dentist">${esc(text)}</textarea>
      <div class="automation-form-help">Sent as written to the delivery below. No AI model is used.</div>`);
  }
  if (usesModel('action', action)) {
    parts.push(`<label class="automation-form-label" for="automation-form-model">Model</label>
      <select id="automation-form-model" class="automation-form-input"><option value="">${esc(_defaultModelLabel())}</option></select>
      <div class="automation-form-warn" id="automation-form-model-warn" role="note" hidden></div>`);
  }
  if (COMMAND_ACTIONS.has(action)) {
    parts.push(`<label class="automation-form-label" for="automation-form-command">${action === 'ssh_command' ? 'Command' : 'Script'}</label>
      <textarea id="automation-form-command" class="automation-form-input automation-form-textarea" rows="3" spellcheck="false">${esc(src?.prompt || '')}</textarea>`);
  }
  if (Array.isArray(meta?.options) && meta.options.length) {
    const on = new Set(Array.isArray(src?.options_on) ? src.options_on : (meta.default_options || []));
    parts.push(`<fieldset class="automation-form-options" id="automation-form-options" data-loaded="1" data-default="${esc((meta.default_options || []).join(','))}">
      <legend class="automation-form-label">Options</legend>
      ${meta.options.map(o => `<label class="automation-check automation-choice"><input type="checkbox" name="automation-option" value="${esc(o.key)}"${on.has(o.key) ? ' checked' : ''}>
        <span><span>${esc(o.label)}</span><span class="automation-form-help">${esc(o.help || '')}</span></span></label>`).join('')}
    </fieldset>`);
  }
  if (EMAIL_ACCOUNT_ACTIONS.has(action)) {
    parts.push(`<label class="automation-form-label" for="automation-form-email-account">Email account</label>
      <select id="automation-form-email-account" class="automation-form-input"><option value="">All accounts</option></select>`);
  }
  if (action === 'email_assistant') {
    parts.push(`<label class="automation-form-label" for="automation-form-urgent-email-prompt">Email triage rules <span class="automation-form-hint">shared setting</span></label>
      <textarea id="automation-form-urgent-email-prompt" class="automation-form-input automation-form-textarea" rows="3" placeholder="What counts as urgent? e.g. deadlines, blockers, people waiting."></textarea>`);
  }
  extra.innerHTML = parts.join('');
  if (usesModel('action', action)) _fillModels(token, 'action');
  if (EMAIL_ACCOUNT_ACTIONS.has(action)) {
    const accounts = await api.emailAccounts();
    if (!F || token !== F.tok.action) return;
    const sel2 = $('automation-form-email-account');
    const cfg = promptConfig(src?.prompt || '');
    const cur = String(cfg.account_id || cfg.email_account_id || '');
    if (sel2) {
      sel2.innerHTML = '<option value="">All accounts</option>' + accounts.map(a => {
        const id = String(a.id || '');
        const label = (a.name || a.from_address || a.imap_user || id.slice(0, 8)) + (a.is_default ? ' (default)' : '');
        return `<option value="${esc(id)}"${id === cur ? ' selected' : ''}>${esc(label)}</option>`;
      }).join('');
      if (cur && sel2.value !== cur) sel2.insertAdjacentHTML('beforeend', `<option value="${esc(cur)}" selected>${esc(cur.slice(0, 8))} (not listed)</option>`);
      sel2.dataset.loaded = '1';
    }
  }
  if (action === 'email_assistant') {
    try {
      const s = await getSettings();
      if (!F || token !== F.tok.action) return;
      const el = $('automation-form-urgent-email-prompt');
      if (el) { el.value = s?.urgent_email_prompt || ''; el.dataset.initial = el.value; }
    } catch (_) {}
  }
}

async function _fillModels(token, section) {
  const items = await api.models();
  if (!F || token !== F.tok[section]) return;
  const sel = $('automation-form-model');
  if (!sel) return;
  const src = F.existing || F.draft || {};
  const curKey = src.endpoint_url && src.model ? `${src.endpoint_url}::${src.model}` : '';
  let html = `<option value="">${esc(_defaultModelLabel())}</option>`;
  for (const it of items) {
    if (it.offline || !(it.models || []).length) continue;
    const all = sortModelIds([...(it.models || []), ...(it.models_extra || [])]);
    html += `<optgroup label="${esc(it.endpoint_name || it.host || 'endpoint')}">${all.map(m => {
      const v = `${it.url}::${m}`;
      return `<option value="${esc(v)}"${v === curKey ? ' selected' : ''}>${esc(m)}</option>`;
    }).join('')}</optgroup>`;
  }
  sel.innerHTML = html;
  if (curKey && sel.value !== curKey) {
    sel.insertAdjacentHTML('beforeend', `<option value="${esc(curKey)}" selected>${esc(src.model)} (endpoint not listed)</option>`);
  }
  sel.dataset.loaded = '1';
  _syncModelWarn();
}

/** "No model is set up" note under Default model. */
function _syncModelWarn() {
  const warn = $('automation-form-model-warn');
  const sel = $('automation-form-model');
  if (!warn) return;
  const show = noModel() && (!sel || !sel.value);
  warn.hidden = !show;
  warn.innerHTML = show
    ? `${icon('alert', 11)}<span>No model is set up for automations, so runs would fail. Pick one here or set the Automations & jobs role in <a href="#" class="automation-link" data-form-act="ai-settings">Settings › Roles</a>.</span>`
    : '';
}

async function _fillPersonas(token) {
  const list = await api.personas();
  if (!F || token !== F.tok.type) return;
  const sel = $('automation-form-persona');
  if (!sel) return;
  const cur = String((F.existing || F.draft || {}).character_id || '').toLowerCase();
  sel.innerHTML = '<option value="">None</option>' + list.map(p =>
    `<option value="${esc(p.id)}"${p.id === cur ? ' selected' : ''}>${esc(p.label)}</option>`).join('');
  if (cur && sel.value !== cur) sel.insertAdjacentHTML('beforeend', `<option value="${esc(cur)}" selected>${esc(cur)}</option>`);
  sel.dataset.loaded = '1';
}

// ── Tool families (prompt automations) ──────────────────────────

function _renderFamilies() {
  const wrap = $('automation-form-families-wrap');
  if (!wrap) return;
  if ($('automation-form-spec-preset')) _readSpec();
  const monWrap = $('automation-form-monitor-wrap');
  if (F.type !== 'llm' && monWrap) monWrap.innerHTML = '';
  if (F.type === 'research') { _renderSpec(wrap); return; }
  if (F.type !== 'llm') { wrap.innerHTML = ''; return; }
  const src = F.existing || F.draft || {};
  const d = S.info?.defaults || {};
  const refuse = F.fam.outside === 'refuse';
  wrap.innerHTML = `
    <fieldset class="automation-families" aria-describedby="automation-form-families-help">
      <legend class="automation-form-label">What it can use</legend>
      <div class="automation-form-help" id="automation-form-families-help">Each run sees only these tools (none ticked = it just answers). Open a group to pick single tools.${F.fam.legacy ? ' This automation still picks its tools from the prompt wording; ticking a box fixes the list.' : ''}</div>
      <div id="automation-form-families-list" class="automation-families-list"><div class="automation-form-help">Loading…</div></div>
      <div id="automation-form-families-warn" class="automation-families-warn" aria-live="polite"></div>
      <div class="automation-outside" role="radiogroup" aria-labelledby="automation-form-outside-label">
        <div class="automation-form-label" id="automation-form-outside-label">If a run asks for another tool by name</div>
        <label class="automation-check automation-choice"><input type="radio" name="automation-outside" value="review"${refuse ? '' : ' checked'}>
          <span><span>Review</span><span class="automation-form-help">The reviewer or you decide each one; nothing runs unchecked.</span></span></label>
        <label class="automation-check automation-choice"><input type="radio" name="automation-outside" value="refuse"${refuse ? ' checked' : ''}>
          <span><span>Refuse</span><span class="automation-form-help">They are blocked without asking, and the run reports them.</span></span></label>
      </div>
      <label class="automation-check">
        <input type="checkbox" id="automation-form-memory"${src.use_memory ? ' checked' : ''}>
        <span><span>Use relevant memories</span><span class="automation-form-help">Adds saved memories that match the prompt to each run.</span></span>
      </label>
      <label class="automation-check">
        <input type="checkbox" id="automation-form-keep-runs"${Number(src.keep_runs) > 0 ? ' checked' : ''}>
        <span><span>Keep past runs in context</span><span class="automation-form-help">Each run sees the messages of the last <input type="number" id="automation-form-keep-runs-n" class="automation-form-input automation-form-keep-n" min="1"${d.keep_runs_max ? ` max="${Number(d.keep_runs_max)}"` : ''} value="${Number(src.keep_runs) > 0 ? Number(src.keep_runs) : (Number(d.keep_runs) || '')}" aria-label="How many past runs"> runs and your replies, so it can follow up instead of repeating itself.</span></span>
      </label>
      <div>
        <label class="automation-form-label" for="automation-form-task-filter">Tasks as input</label>
        <select id="automation-form-task-filter" class="automation-form-input"><option value="">None</option></select>
        <div class="automation-form-help">Each run gets the current tasks of this saved filter (Tasks › Filters), with their ids.</div>
      </div>
      <div>
        <label class="automation-form-label" for="automation-form-format">Format</label>
        <select id="automation-form-format" class="automation-form-input"><option value="">None</option></select>
        <div class="automation-form-help">Each run writes following this guide (Library › Wiki › Formats); in a project chat, the project's version.</div>
      </div>
      <div id="automation-form-context"></div>
      <div id="automation-form-quality"></div>
    </fieldset>`;
  _renderMonitor(src);
  mountContext($('automation-form-context'), src);
  mountQuality($('automation-form-quality'), src, S.info?.output_checks,
    F.existing?.id ? () => api.forgetReported(F.existing.id).then(() => true, (e) => { uiModule.showToast(e.message); return false; }) : null);
  _fillTaskFilters(src.task_filter || '', src.task_filter_name || '');
  _fillFormats(src.format || '');
  const token = ++F.tok.families;
  const load = F.fam.catalog ? Promise.resolve(F.fam.catalog) : api.familyCatalog();
  load.then(list => {
    if (!F || token !== F.tok.families) return;
    F.fam.catalog = list || [];
    _drawFamilies();
    _inferFamilies(0);
  });
}

/** Saved task filters for "Tasks as input"; a deleted one stays listed as such. */
function _fillTaskFilters(current, name) {
  const sel = $('automation-form-task-filter');
  if (!sel) return;
  const add = (id, label) => { const o = document.createElement('option'); o.value = id; o.textContent = label; sel.appendChild(o); };
  if (current) { add(current, name || 'Deleted filter'); sel.value = current; }
  tasksApi.filters().then((list) => {
    if (!sel.isConnected) return;
    const keep = sel.value;
    sel.querySelectorAll('option[value]:not([value=""])').forEach(o => o.remove());
    for (const f of list) add(f.id, f.name);
    if (keep && !list.some(f => f.id === keep)) add(keep, 'Deleted filter');
    sel.value = keep;
  }).catch(() => {});
}

/** Writing guides for "Format" (Formats/; src/vault/formats.py); a gone one stays listed as such. */
function _fillFormats(current) {
  const sel = $('automation-form-format');
  if (!sel) return;
  const add = (name, label) => { const o = document.createElement('option'); o.value = name; o.textContent = label; sel.appendChild(o); };
  if (current) { add(current, current); sel.value = current; }
  fetch('/api/vault/formats', { credentials: 'same-origin' }).then(r => (r.ok ? r.json() : { formats: [] })).then((data) => {
    if (!sel.isConnected) return;
    const list = data.formats || [];
    const stored = sel.value;
    const keep = (list.find(f => f.name === stored) || list.find(f => (f.aliases || []).some(a => a.toLowerCase() === stored.toLowerCase())))?.name || stored;
    sel.querySelectorAll('option[value]:not([value=""])').forEach(o => o.remove());
    for (const f of list) add(f.name, f.stub ? `${f.name} (not written yet)` : f.name);
    if (keep && !list.some(f => f.name === keep)) add(keep, `${keep} (gone)`);
    sel.value = keep;
  }).catch(() => {});
}

/** Change check, closed unless set. */
function _renderMonitor(src) {
  const wrap = $('automation-form-monitor-wrap');
  if (!wrap) return;
  const wasOpen = !!$('automation-form-monitor')?.open;
  const mon = _monitorDraft(src);
  const set = !!(String(mon.url || '').trim() || String(mon.script || '').trim());
  wrap.innerHTML = `
    <details class="automation-advanced automation-monitor-details" id="automation-form-monitor"${set || wasOpen ? ' open' : ''}>
    <summary>Only run when something changes${set ? '' : '…'}</summary>
    <fieldset class="automation-families automation-monitor" aria-describedby="automation-form-monitor-help">
      <legend class="automation-form-label">Only run when this changes</legend>
      <div class="automation-form-help" id="automation-form-monitor-help">Optional. Before each run a page (or a script's output) is checked; only a change goes on: to the AI, or (below) straight to the delivery with no AI call. The first run sets the starting point. Leave it empty to always run.</div>
      <div class="automation-choices" role="radiogroup" aria-label="What to check">
        <label class="automation-check automation-choice"><input type="radio" name="automation-monitor-kind" value="url"${mon.kind === 'script' ? '' : ' checked'}>
          <span><span>A web page</span></span></label>
        <label class="automation-check automation-choice"><input type="radio" name="automation-monitor-kind" value="script"${mon.kind === 'script' ? ' checked' : ''}>
          <span><span>A script's output</span></span></label>
      </div>
      <div id="automation-form-monitor-scriptbox"${mon.kind === 'script' ? '' : ' hidden'}>
        <label class="automation-form-label" for="automation-form-monitor-lang">Language</label>
        <select id="automation-form-monitor-lang" class="automation-form-input">
          <option value="python"${mon.lang === 'bash' ? '' : ' selected'}>Python</option>
          <option value="bash"${mon.lang === 'bash' ? ' selected' : ''}>Bash</option>
        </select>
        <label class="automation-form-label" for="automation-form-monitor-script">Script (what it prints is the watched value)</label>
        <textarea id="automation-form-monitor-script" class="automation-form-input automation-form-textarea automation-monitor-script" rows="5" spellcheck="false" maxlength="8000" placeholder="import json, urllib.request&#10;print(json.load(urllib.request.urlopen('https://example.com/api'))['version'])">${esc(mon.script)}</textarea>
        <div class="automation-form-help">Runs in the sandbox before each run, with the Shell (sandbox) tools ticked above. The approval reviewer checks it when you save; any edit is checked again.</div>
        ${_scriptReviewHtml(src, mon)}
      </div>
      <div id="automation-form-monitor-urlbox"${mon.kind === 'script' ? ' hidden' : ''}>
      <label class="automation-form-label" for="automation-form-monitor-url">Page URL</label>
      <input type="url" id="automation-form-monitor-url" class="automation-form-input" spellcheck="false" maxlength="2000" value="${esc(mon.url)}" placeholder="https://example.com/status" />
      <label class="automation-form-label" for="automation-form-monitor-selector">CSS selector (optional)</label>
      <input type="text" id="automation-form-monitor-selector" class="automation-form-input" spellcheck="false" maxlength="300" value="${esc(mon.selector)}" placeholder="e.g. .price or #status" />
      <label class="automation-form-label" for="automation-form-monitor-jsonpath">JSON path (optional, for JSON pages)</label>
      <input type="text" id="automation-form-monitor-jsonpath" class="automation-form-input" spellcheck="false" maxlength="300" value="${esc(mon.json_path)}" placeholder="e.g. data.items[0].version" />
      <label class="automation-form-label" for="automation-form-monitor-regex">Regex (optional, keeps only the matches)</label>
      <input type="text" id="automation-form-monitor-regex" class="automation-form-input" spellcheck="false" maxlength="300" value="${esc(mon.regex)}" placeholder="e.g. v\\d+\\.\\d+" />
      </div>
      <div class="automation-choices" role="radiogroup" aria-labelledby="automation-form-monitor-mode-label">
        <div class="automation-form-label" id="automation-form-monitor-mode-label">When it changes</div>
        <label class="automation-check automation-choice"><input type="radio" name="automation-monitor-mode" value="model"${mon.mode === 'output' || mon.mode === 'diff' ? '' : ' checked'}>
          <span><span>Run the AI with the change</span><span class="automation-form-help">The prompt runs with the old value, the new one and the diff.</span></span></label>
        <label class="automation-check automation-choice"><input type="radio" name="automation-monitor-mode" value="output"${mon.mode === 'output' ? ' checked' : ''}>
          <span><span>Send the new value as-is</span><span class="automation-form-help">No AI call. Empty output sends nothing. A script's first line may be a [[push ...]] line.</span></span></label>
        <label class="automation-check automation-choice"><input type="radio" name="automation-monitor-mode" value="diff"${mon.mode === 'diff' ? ' checked' : ''}>
          <span><span>Send only what changed</span><span class="automation-form-help">No AI call; the diff against the last sent value (the whole value the first time).</span></span></label>
      </div>
      <div class="automation-monitor-actions"><button type="button" id="automation-form-monitor-test" class="memory-toolbar-btn" title="Fetch the page now and show the value the check watches">${icon('run', 10)}<span>Check now</span></button></div>
      <div id="automation-form-monitor-result" class="automation-monitor-result" aria-live="polite"></div>
      ${src.monitor_last?.checked_at ? `<div class="automation-form-help">Last stored value from ${esc(fmtLocalIso(src.monitor_last.checked_at))}.</div>` : ''}
    </fieldset>
    </details>`;
  $('automation-form-monitor-test')?.addEventListener('click', _testMonitor);
  wrap.querySelectorAll('input[name="automation-monitor-kind"]').forEach(radio => radio.addEventListener('change', () => {
    const script = _monitorKind() === 'script';
    $('automation-form-monitor-scriptbox').hidden = !script;
    $('automation-form-monitor-urlbox').hidden = script;
    $('automation-form-monitor-result').textContent = '';
  }));
  $('automation-form-monitor-approve')?.addEventListener('click', _approveScript);
  const withdrawApprove = () => {
    const btn = $('automation-form-monitor-approve');
    if (!btn) return;
    const box = btn.closest('.automation-monitor-actions');
    if (box) box.remove(); else btn.remove();
    const note = document.createElement('div');
    note.className = 'automation-form-help';
    note.textContent = 'Edited: the script is reviewed again when you save.';
    $('automation-form-monitor-scriptbox')?.appendChild(note);
  };
  $('automation-form-monitor-script')?.addEventListener('input', withdrawApprove);
  $('automation-form-monitor-lang')?.addEventListener('change', withdrawApprove);
}

/** change-check fields; typed win over saved. */
// ── Research spec ───────────────────────────────────────────────

function _specOpts(list, value, unset = 'Default') {
  const known = list.some(([v]) => v === value);
  return `<option value="">${esc(unset)}</option>`
    + (value && !known ? `<option value="${esc(value)}" selected>${esc(String(value).replace(/_/g, ' '))}</option>` : '')
    + list.map(([v, l]) => `<option value="${esc(v)}"${v === value ? ' selected' : ''}>${esc(l)}</option>`).join('');
}

function _specPresetOpts() {
  const want = F.spec.preset || '';
  const labels = { ...SPEC_BUILTIN_LABELS, ...(F.presets?.labels || {}) };
  const builtin = Object.keys(F.presets?.builtin || SPEC_BUILTIN_LABELS).map(n => [n, labels[n] || n]);
  const user = Object.keys(F.presets?.user || {}).map(n => [n, n]);
  return _specOpts([...builtin, ...user], want, 'None');
}

function _renderSpec(wrap) {
  const sp = F.spec;
  wrap.innerHTML = `
    <fieldset class="automation-families" aria-describedby="automation-form-spec-help">
      <legend class="automation-form-label">Report</legend>
      <div class="automation-form-help" id="automation-form-spec-help">How each run writes its report. Default = the preset's value, else Settings › Research &amp; Web. Automations never stop to ask clarifying questions.</div>
      <div class="automation-form-row2">
        <div><label class="automation-form-label" for="automation-form-spec-preset">Preset</label>
          <select id="automation-form-spec-preset" class="automation-form-input">${_specPresetOpts()}</select></div>
        <div><label class="automation-form-label" for="automation-form-spec-format">Format</label>
          <select id="automation-form-spec-format" class="automation-form-input">${_specOpts([], sp.format || '')}</select></div>
      </div>
      <div class="automation-form-row2">
        <div><label class="automation-form-label" for="automation-form-spec-length">Length</label>
          <select id="automation-form-spec-length" class="automation-form-input">${_specOpts(SPEC_LENGTHS, sp.length || '')}</select></div>
        <div><label class="automation-form-label" for="automation-form-spec-depth">Synthesis</label>
          <select id="automation-form-spec-depth" class="automation-form-input">${_specOpts([], sp.depth || '')}</select></div>
      </div>
      <label class="automation-form-label" for="automation-form-spec-citation">Citations</label>
      <select id="automation-form-spec-citation" class="automation-form-input">${_specOpts([], sp.citation_style || '')}</select>
    </fieldset>`;
  const token0 = F.tok.type;
  researchDefaults().then(data => {
    if (!F || token0 !== F.tok.type || F.type !== 'research' || !data) return;
    for (const [field, id] of [['format', 'automation-form-spec-format'], ['depth', 'automation-form-spec-depth'],
      ['citation_style', 'automation-form-spec-citation']]) {
      const sel = $(id);
      if (!sel) continue;
      const keep = sel.value;
      sel.innerHTML = _specOpts(data.choices[field], keep, defaultLabel(data, field));
    }
  });
  if (!F.presets) _loadSpecPresets();
}

function _loadSpecPresets() {
  const token = F.tok.type;
  const sel = $('automation-form-spec-preset');
  sel?.parentElement?.querySelector('.automation-presets-error')?.remove();
  researchApi.listPresets().then(data => {
    if (!F || token !== F.tok.type || F.type !== 'research') return;
    F.presets = { builtin: data.builtin || null, labels: data.labels || {}, user: data.user || {} };
    _readSpec();
    const now = $('automation-form-spec-preset');
    if (now) now.innerHTML = _specPresetOpts();
  }).catch((err) => {
    if (!F || token !== F.tok.type || F.type !== 'research') return;
    const now = $('automation-form-spec-preset');
    if (!now) return;
    const line = document.createElement('div');
    line.className = 'automation-presets-error';
    renderError(line, { text: "Couldn't load the research presets.", error: err, onRetry: () => _loadSpecPresets() });
    now.insertAdjacentElement('afterend', line);
  });
}

/** Spec picks into F.spec (other keys kept). */
function _readSpec() {
  const ids = { preset: 'automation-form-spec-preset', format: 'automation-form-spec-format', length: 'automation-form-spec-length',
    depth: 'automation-form-spec-depth', citation_style: 'automation-form-spec-citation' };
  for (const key of SPEC_KEYS) {
    const el = $(ids[key]);
    if (!el) continue;
    if (el.value) F.spec[key] = el.value; else delete F.spec[key];
  }
}

function _specPayload() {
  _readSpec();
  return Object.keys(F.spec).length ? { ...F.spec } : null;
}

function _monitorDraft(src) {
  const saved = src.monitor || {};
  const pick = (id, key) => { const el = $(id); return el ? el.value : (saved[key] || ''); };
  return {
    kind: $('automation-form-monitor-scriptbox') ? _monitorKind() : (saved.kind || 'url'),
    url: pick('automation-form-monitor-url', 'url'), selector: pick('automation-form-monitor-selector', 'selector'),
    json_path: pick('automation-form-monitor-jsonpath', 'json_path'), regex: pick('automation-form-monitor-regex', 'regex'),
    lang: pick('automation-form-monitor-lang', 'lang') || 'python', script: pick('automation-form-monitor-script', 'script'),
    mode: $('automation-form-monitor-scriptbox') ? _monitorMode() : (saved.mode || 'model'),
  };
}

function _monitorMode() {
  const v = document.querySelector('input[name="automation-monitor-mode"]:checked')?.value;
  return v === 'output' || v === 'diff' ? v : 'model';
}

function _monitorKind() {
  return document.querySelector('input[name="automation-monitor-kind"]:checked')?.value === 'script' ? 'script' : 'url';
}

/** Saved script review + "Approve script" when waiting. */
function _scriptReviewHtml(src, mon) {
  const review = src.monitor_review;
  if (!review || src.monitor?.kind !== 'script') return '';
  if ((mon.script || '') !== (src.monitor.script || '') || (mon.lang || 'python') !== (src.monitor.lang || 'python')) {
    return '<div class="automation-form-help">Edited: the script is reviewed again when you save.</div>';
  }
  if (review.verdict === 'pass') return '<div class="automation-form-help">Reviewed: the approval reviewer cleared this script.</div>';
  if (review.verdict === 'user') return '<div class="automation-form-help">Approved by you.</div>';
  return `<div class="automation-warn">${icon('alert', 11)}<span>Waits for your approval${review.reason ? `: ${esc(String(review.reason).replace(/[.\s]+$/, ''))}` : ''}. Until then runs fail.</span></div>
    <div class="automation-monitor-actions"><button type="button" id="automation-form-monitor-approve" class="memory-toolbar-btn" data-hash="${esc(review.hash || '')}">${icon('check', 10)}<span>Approve script</span></button></div>`;
}

async function _approveScript(ev) {
  const btn = ev.currentTarget;
  const box = $('automation-form-monitor-result');
  if (!F?.existing?.id || !btn) return;
  btn.disabled = true;
  try {
    const res = await api.request(`/${encodeURIComponent(F.existing.id)}/monitor/approve-script`,
      { method: 'POST', body: { hash: btn.dataset.hash || '' }, fallback: 'Could not approve the script' });
    if (res?.automation) F.existing = res.automation;
    _renderMonitor(F.existing);
    ($('automation-form-monitor-script') || $('automation-form-monitor-result'))?.focus?.({ preventScroll: true });
  } catch (e) {
    if (box) box.textContent = e.message || 'Could not approve the script.';
    btn.disabled = false;
  }
}

/** Change check from form, or null. */
function _monitorPayload() {
  const val = (id) => ($(id)?.value || '').trim();
  const mode = _monitorMode();
  if (_monitorKind() === 'script') {
    const script = $('automation-form-monitor-script')?.value || '';
    if (!script.trim()) return null;
    const out = { kind: 'script', lang: val('automation-form-monitor-lang') || 'python', script };
    if (mode !== 'model') out.mode = mode;
    return out;
  }
  const url = val('automation-form-monitor-url');
  if (!url) return null;
  const out = { kind: 'url', url };
  if (mode !== 'model') out.mode = mode;
  for (const [id, key] of [['automation-form-monitor-selector', 'selector'], ['automation-form-monitor-jsonpath', 'json_path'],
                           ['automation-form-monitor-regex', 'regex']]) {
    if (val(id)) out[key] = val(id);
  }
  return out;
}

async function _testMonitor() {
  const box = $('automation-form-monitor-result');
  const btn = $('automation-form-monitor-test');
  if (!box) return;
  const monitor = _monitorPayload();
  if (!monitor) { box.textContent = _monitorKind() === 'script' ? 'Write a script first.' : 'Enter a URL first.'; return; }
  if (btn) btn.disabled = true;
  box.textContent = 'Checking…';
  try {
    const res = await api.request('/monitor/test', { method: 'POST', body: { monitor, automation_id: F?.existing?.id || null },
                                                      fallback: 'Could not run the check' });
    if (!res.ok) { box.textContent = res.error || 'The check failed.'; return; }
    const note = res.changed === true ? 'Changed since the last run.' : res.changed === false ? 'Same as the last run.' : '';
    box.textContent = `${note ? note + '\n' : ''}Value (${res.length} characters${res.truncated ? ', first 2000 shown' : ''}):\n${res.value || '(empty)'}`;
  } catch (e) {
    box.textContent = e.message || 'The check failed.';
  } finally {
    if (btn) btn.disabled = false;
  }
}

/** Family tool details ({name, label, read_only}) or names. */
function _famTools(f) {
  if (Array.isArray(f.tool_details) && f.tool_details.length) return f.tool_details;
  return (f.tools || []).map(name => ({ name, label: null, read_only: false }));
}

/** Tool names of ticked families. */
function _selectedFamilyTools() {
  const out = new Set();
  for (const f of F.fam.catalog || []) {
    if (F.fam.selected.has(f.id)) _famTools(f).forEach(t => out.add(t.name));
  }
  return out;
}

function _toolOn(name) {
  return !F.fam.tools || F.fam.tools.has(name);
}

function _drawFamilies() {
  const box = $('automation-form-families-list');
  if (!box || !F.fam.catalog) return;
  const openIds = new Set([...box.querySelectorAll('details[data-family-tools][open]')].map(d => d.dataset.familyTools));
  const groups = FAMILY_GROUPS.map(([g, label]) => {
    const items = F.fam.catalog.filter(f => (f.group || 'builtin') === g);
    if (!items.length) return '';
    return `<div class="automation-families-group" role="group" aria-label="${esc(label)}">
      <div class="automation-section-label">${esc(label)}</div>
      ${items.map(f => {
        const on = F.fam.selected.has(f.id);
        const off = !f.available;
        const id = `automation-fam-${f.id.replace(/[^a-z0-9_-]/gi, '-')}`;
        const tools = _famTools(f);
        const picked = on ? tools.filter(t => _toolOn(t.name)).length : 0;
        const count = on && picked < tools.length ? `${picked} of ${tools.length} tools` : `${tools.length} tool${tools.length === 1 ? '' : 's'}`;
        const list = tools.length ? `
          <details class="automation-family-tools" data-family-tools="${esc(f.id)}"${openIds.has(f.id) ? ' open' : ''}>
            <summary>${esc(count)}</summary>
            <div class="automation-family-tool-list" role="group" aria-label="${esc(f.label)} tools">
              ${tools.map(t => `<label class="automation-check automation-tool${on ? '' : ' is-off'}">
                <input type="checkbox" data-tool="${esc(t.name)}" data-tool-family="${esc(f.id)}"${on && _toolOn(t.name) ? ' checked' : ''}${on ? '' : ' disabled'}>
                <span><span>${esc(t.label || toolLabel(t.name))}</span>${t.read_only ? '<span class="automation-form-help">reads only</span>' : ''}</span>
              </label>`).join('')}
            </div>
          </details>` : '';
        return `<div class="automation-family-item">
          <label class="automation-check automation-family${off ? ' is-off' : ''}" for="${esc(id)}" title="${esc(off ? f.reason || 'Not available' : (f.tools || []).join(', '))}">
            <input type="checkbox" id="${esc(id)}" data-family="${esc(f.id)}"${on ? ' checked' : ''}${off && !on ? ' disabled' : ''}>
            <span><span>${esc(f.label)}</span><span class="automation-form-help">${esc(off ? f.reason || 'Not available' : f.description || '')}</span></span>
          </label>${list}
        </div>`;
      }).join('')}
    </div>`;
  }).join('');
  box.innerHTML = groups || '<div class="automation-form-help">No tools are available.</div>';
  _drawFamilyWarnings();
}

/** Tick / untick one tool in every family. */
function _setTool(name, on) {
  if (!F.fam.tools) F.fam.tools = _selectedFamilyTools();
  if (on) F.fam.tools.add(name); else F.fam.tools.delete(name);
  for (const f of F.fam.catalog || []) {
    if (F.fam.selected.has(f.id) && !_famTools(f).some(t => F.fam.tools.has(t.name))) F.fam.selected.delete(f.id);
  }
  const all = _selectedFamilyTools();
  if ([...all].every(n => F.fam.tools.has(n))) F.fam.tools = null;
}

/** Family box changed: tools follow. */
function _setFamily(id, on) {
  if (on) F.fam.selected.add(id); else F.fam.selected.delete(id);
  if (F.fam.tools && on) {
    const f = (F.fam.catalog || []).find(x => x.id === id);
    if (f) _famTools(f).forEach(t => F.fam.tools.add(t.name));
  }
}

function _drawFamilyWarnings() {
  if (!F) return;
  const box = $('automation-form-families-warn');
  const unavailable = _unavailableFamilies();
  if (box && F.fam.catalog) {
    const lines = unavailable.map(f => `${f.label} is selected but unavailable: ${f.reason || 'not connected'}.`);
    lines.push(...(F.fam.delivery || []));
    box.innerHTML = lines.map(l => `<div class="automation-warn">${icon('alert', 11)}<span>${esc(l)}</span></div>`).join('');
  }
  const near = $('automation-form-actions-warn');
  if (near) {
    const needs = _needsSetup();
    near.hidden = !needs.length;
    near.innerHTML = needs.length ? `<div class="automation-warn">${icon('alert', 11)}<span>Needs ${esc(needs.map(f => f.label).join(', '))}: ${esc((needs[0].reason || 'not connected').replace(/\.$/, ''))}. Runs fail until it is set up. <a href="#" class="automation-link" data-form-act="settings" data-tab="${_setupTab(needs[0])}">Set it up</a></span></div>` : '';
  }
}

/** Ticked families unavailable now. */
function _unavailableFamilies() {
  if (!F || F.type !== 'llm' || !F.fam.catalog) return [];
  return F.fam.catalog.filter(f => F.fam.selected.has(f.id) && !f.available);
}

/** Picked trigger event, or ''. */
function _triggerEvent() {
  if (F.trigger !== 'event') return '';
  const sel = $('automation-form-event');
  if (sel?.dataset.loaded === '1') return sel.value || '';
  return String((F.existing || F.draft || {}).trigger_event || '');
}

/** unset-up needs (families, email server for email trigger). */
function _needsSetup() {
  const out = _unavailableFamilies();
  if (!F || F.type !== 'llm' || !F.fam.catalog || _triggerEvent() !== 'email_received') return out;
  if (out.some(f => String(f.id).startsWith('email'))) return out;
  const mail = F.fam.catalog.find(f => String(f.id).startsWith('email_') && !f.available && f.offline);
  if (mail) out.push({ id: mail.id, label: 'Email', reason: mail.reason, trigger: true });
  return out;
}

/** Settings tab that sets up a family. */
function _setupTab(f) {
  if (String(f?.id || '').startsWith('email')) return 'email';
  return f?.group === 'builtin' ? 'tools' : 'integrations';
}

/** Delivery pick as target kind ('' until loaded). */
function _deliveryKind() {
  if (!_loaded('automation-form-delivery')) return '';
  const choice = _deliveryChoice();
  if (choice === 'tool') return $('automation-form-output-tool')?.value || '';
  if (choice === 'chat') return F.currentTarget || '';
  return choice;
}

/** Load family catalog + delivery warnings (debounced); never pre-filled. */
function _inferFamilies(delay = 500) {
  clearTimeout(F.fam.timer);
  F.fam.timer = setTimeout(async () => {
    if (!F || F.type !== 'llm') return;
    const prompt = $('automation-form-prompt')?.value || '';
    const seq = ++F.tok.infer;
    let data = null;
    try { data = await api.toolFamilies(prompt, _deliveryKind()); } catch (_) { data = null; }
    if (!F || seq !== F.tok.infer) return;
    if (data?.families) F.fam.catalog = data.families;
    F.fam.delivery = data?.delivery_warnings || [];
    _drawFamilies();
  }, delay);
}

// ── Trigger ─────────────────────────────────────────────────────

/** built-ins editable; backend marks customized. */
function _fixedTrigger() {
  return false;
}

function _renderTrigger() {
  const t = F.trigger;
  $('automation-form-schedule-wrap').hidden = t !== 'schedule';
  const ev = $('automation-form-event-wrap');
  const wh = $('automation-form-webhook-wrap');
  ev.innerHTML = '';
  wh.innerHTML = '';
  if (t === 'schedule') {
    _renderBuilder(textToBuilder($('automation-form-schedule-text').value));
    _schedulePreview(0);
  } else if (t === 'event') {
    const src = F.existing || F.draft || {};
    const fixed = _fixedTrigger() ? ' disabled' : '';
    ev.innerHTML = `
      <div class="automation-form-row2">
        <div><label class="automation-form-label" for="automation-form-event">Event</label>
          <select id="automation-form-event" class="automation-form-input"${fixed}><option value="">Loading…</option></select></div>
        <div><label class="automation-form-label" for="automation-form-trigger-count">Run after every</label>
          <input type="number" id="automation-form-trigger-count" class="automation-form-input" min="1" max="1000" value="${esc(src.trigger_count || (_oneEach(src.trigger_event) ? 1 : 5))}"${fixed} /></div>
      </div>
      <div class="automation-form-help" id="automation-form-event-help"></div>
      <div id="automation-form-offset" hidden></div>
      <div id="automation-form-folder" hidden></div>
      <div id="automation-form-expect" hidden></div>
      <div id="automation-form-conditions" hidden></div>
      <div id="automation-form-window"></div>
      <div id="automation-form-runmode"></div>
      <div class="automation-form-help" id="automation-form-event-gets">${fixed ? 'Built-in maintenance automations keep their default trigger (it is restored on every load).' : ''}</div>`;
    const token = ++F.tok.event;
    api.triggerEvents().then(list => {
      if (!F || token !== F.tok.event) return;
      const sel = $('automation-form-event');
      if (!sel) return;
      sel.innerHTML = list.length
        ? list.map(e => `<option value="${esc(e.name)}"${e.name === src.trigger_event ? ' selected' : ''}>${esc(eventLabel(e.name))}</option>`).join('')
        : '<option value="">No events available</option>';
      if (src.trigger_event && !list.some(e => e.name === src.trigger_event)) {
        sel.insertAdjacentHTML('afterbegin', `<option value="${esc(src.trigger_event)}" selected>${esc(eventLabel(src.trigger_event))}</option>`);
      }
      sel.dataset.loaded = '1';
      const sync = (changed) => {
        const meta = list.find(e => e.name === sel.value);
        const help = $('automation-form-event-help');
        if (help) help.textContent = meta?.description || '';
        const sameEvent = sel.value === src.trigger_event;
        const expBox = $('automation-form-expect');
        if (sel.value === 'event_missing') {
          mountExpect(expBox, list, sameEvent ? src.trigger_expect : null, (fields, first) =>
            mountConditions($('automation-form-conditions'), fields, first && sameEvent ? src.event_filter : null));
        } else {
          if (expBox) { expBox.hidden = true; expBox.innerHTML = ''; }
          mountConditions($('automation-form-conditions'), meta?.fields || [], sameEvent ? src.event_filter : null);
        }
        mountFolder($('automation-form-folder'), sel.value, sameEvent ? src.trigger_folder : null);
        mountOffset($('automation-form-offset'), sel.value, sameEvent ? src.trigger_offset : (['entity_date', 'note_follow_up'].includes(sel.value) ? (sel.value === 'entity_date' ? -30 * 1440 : 0) : -30));
        const count = $('automation-form-trigger-count');
        if (changed && count && !count.dataset.touched) count.value = _oneEach(sel.value) ? '1' : '5';
        _syncEventGets();
        _drawFamilyWarnings();
      };
      sel.addEventListener('change', () => sync(true));
      sync(false);
    });
    mountWindow($('automation-form-window'), src.trigger_window);
    mountRunMode($('automation-form-runmode'), src);
  } else if (t === 'webhook') {
    const tok = F.existing?.webhook_token;
    wh.innerHTML = `<div class="automation-form-help">${tok
      ? 'The webhook URL (with a curl example) is on the automation page.'
      : 'A secret webhook URL is created when you save; POST to it to run the automation.'} ${esc(WEBHOOK_DATA_NOTE)}</div>
      <div id="automation-form-window"></div>
      <div id="automation-form-runmode"></div>`;
    mountWindow($('automation-form-window'), (F.existing || F.draft || {}).trigger_window);
    mountRunMode($('automation-form-runmode'), F.existing || F.draft || {});
  }
}

/** What run gets from picked event (prompt / research). */
function _syncEventGets() {
  const box = $('automation-form-event-gets');
  const sel = $('automation-form-event');
  if (!box || !sel || _fixedTrigger()) return;
  const text = sel.dataset.loaded === '1' ? eventDataNote(sel.value, F.type) : '';
  box.textContent = text;
  box.hidden = !text;
}

const REPEATS = [
  ['once', 'Once'], ['interval', 'Every N minutes / hours'], ['daily', 'Daily'], ['weekdays', 'Weekdays'],
  ['weekly', 'Weekly'], ['monthly', 'Monthly'], ['cron', 'Custom cron'], ['typed', 'Typed text'],
];

function _renderBuilder(st) {
  const box = $('automation-form-builder');
  if (!box) return;
  const state = st || null;
  const repeat = state ? state.repeat : 'typed';
  const s = state || builderFromAutomation(null);
  const field = (label, html, cls = '') => `<label class="automation-builder-field ${cls}"><span>${label}</span>${html}</label>`;
  let html = field('Repeat', `<select class="automation-form-input" data-b="repeat">${REPEATS.map(([v, l]) =>
    `<option value="${v}"${v === repeat ? ' selected' : ''}${v === 'typed' && repeat !== 'typed' ? ' hidden' : ''}>${l}</option>`).join('')}</select>`);
  if (repeat === 'once') html += field('Date', `<input type="date" class="automation-form-input" data-b="date" value="${esc(s.date)}">`);
  if (repeat === 'interval') {
    html += field('Every', `<span class="automation-builder-inline"><input type="number" class="automation-form-input" data-b="every" min="1" max="720" value="${esc(s.every)}" aria-label="Every">
      <select class="automation-form-input" data-b="unit" aria-label="Unit"><option value="m"${s.unit === 'm' ? ' selected' : ''}>minutes</option><option value="h"${s.unit === 'h' ? ' selected' : ''}>hours</option></select></span>`);
  }
  if (['once', 'daily', 'weekdays', 'weekly', 'monthly'].includes(repeat)) {
    html += field('At (24h)', `<input type="text" class="automation-form-input automation-builder-time" data-b="time" value="${esc(s.time)}" inputmode="numeric" maxlength="5" placeholder="HH:MM" spellcheck="false">`);
  }
  if (repeat === 'monthly') html += field('Day', `<input type="number" class="automation-form-input" data-b="dom" min="1" max="31" value="${esc(s.dom)}">`);
  if (repeat === 'cron') html += field('Cron', `<input type="text" class="automation-form-input" data-b="cron" value="${esc(s.cron)}" placeholder="min hour day month weekday" spellcheck="false">`, 'is-wide');
  if (repeat === 'weekly') {
    html += `<div class="automation-builder-days" role="group" aria-label="Days">${DAY_LABELS.map((d, i) =>
      `<label class="automation-day"><input type="checkbox" data-b-day="${i}"${(s.days || []).includes(i) ? ' checked' : ''}><span>${d}</span></label>`).join('')}</div>`;
  }
  box.innerHTML = html;
  upgradeDateFields(box);
}

function _builderState() {
  const box = $('automation-form-builder');
  const get = (k) => box.querySelector(`[data-b="${k}"]`)?.value;
  const days = [...box.querySelectorAll('[data-b-day]')].filter(c => c.checked).map(c => +c.dataset.bDay);
  return { repeat: get('repeat'), date: get('date') || '', time: get('time') || '09:00', every: get('every') || 30,
    unit: get('unit') || 'm', dom: get('dom') || 1, cron: get('cron') || '', days };
}

function _onBuilderChange(e) {
  const box = $('automation-form-builder');
  const st = _builderState();
  if (e?.target?.dataset?.b === 'repeat') {
    const prev = textToBuilder($('automation-form-schedule-text').value) || {};
    const seed = { ...builderFromAutomation(null), time: prev.time || st.time || '09:00', repeat: st.repeat };
    if (seed.repeat === 'once') seed.date = tomorrowInZone(F.zone);
    if (seed.repeat === 'weekly') {
      seed.days = prev.repeat === 'weekly' ? prev.days : prev.repeat === 'weekdays' ? [0, 1, 2, 3, 4] : [todayDowInZone(F.zone)];
    }
    if (seed.repeat === 'cron') seed.cron = prev.cron || '0 9 * * *';
    _renderBuilder(seed);
    if (seed.repeat !== 'typed') _setScheduleText(builderToText(seed));
    return;
  }
  if (e?.target?.dataset?.b === 'time') {
    const t = normClock(e.target.value);
    e.target.setAttribute('aria-invalid', t ? 'false' : 'true');
    if (!t) return;
    e.target.value = t;
  }
  if (box) _setScheduleText(builderToText(st));
}

function _setScheduleText(text) {
  const input = $('automation-form-schedule-text');
  if (!input) return;
  input.value = text;
  F.scheduleDirty = true;
  F.dirty = true;
  _schedulePreview(150);
}

function _schedulePreview(delay = 350) {
  clearTimeout(F.previewTimer);
  F.previewTimer = setTimeout(_runPreview, delay);
}

async function _runPreview() {
  if (!F) return;
  const out = $('automation-form-schedule-preview');
  const text = $('automation-form-schedule-text')?.value.trim() || '';
  if (!out) return;
  if (!text) { out.innerHTML = '<span class="automation-form-help">Type a schedule or use the builder below.</span>'; return; }
  const seq = ++F.previewSeq;
  out.classList.add('is-pending');
  try {
    const res = await api.previewSchedule(text, F.existing ? F.zone : '');
    if (!F || seq !== F.previewSeq) return;
    if (!res.ok) {
      out.innerHTML = `<span class="automation-schedule-error">${esc(res.error || 'Not understood')}</span>`;
    } else {
      const rep = $('automation-form-builder')?.querySelector('[data-b="repeat"]');
      if (res.fields && rep && rep.value === 'typed' && !textToBuilder(text)) _renderBuilder(builderFromAutomation(res.fields, F.zone));
      const runs = (res.next_runs || []).map(r => `<li>${esc(fmtLocalIso(r.local))}</li>`).join('');
      out.innerHTML = `<div class="automation-schedule-sentence">${icon('check', 11)}<span>${esc(humanizeDescription(stripZone(res.description, F.zone)))}</span></div>`
        + (runs ? `<ol class="automation-next-runs">${runs}</ol>` : '<div class="automation-form-help">No upcoming runs.</div>');
    }
  } catch (e) {
    if (F && seq === F.previewSeq) out.innerHTML = `<span class="automation-schedule-error">${esc(errorText(e, 'The schedule could not be checked.'))}</span>`;
  } finally {
    if (F && seq === F.previewSeq) out.classList.remove('is-pending');
  }
}

/** Tasks events; these and email default to one run per event. */
const _todoEvent = (ev) => ev === 'todo_completed' || ev === 'todo_overdue' || ev === 'todo_moved' || CALENDAR_EVENTS.includes(ev);
const _oneEach = (ev) => ev === 'email_received' || ev === 'event_missing' || ev === 'webhook_received' || _todoEvent(ev)
  || ev === 'file_added' || ev === 'file_changed';

// ── Delivery / chain / alert ────────────────────────────────────

/** Delivery choice for stored output target. */
function _choiceFor(target) {
  const raw = String(target || 'inbox');
  if (parseEmailTarget(raw).enabled) return 'email';
  if (raw.startsWith('chat:')) return 'chat';
  if (raw.toLowerCase().startsWith('doc:') || raw.toLowerCase().startsWith('note:')) return 'doc';
  if (['inbox', 'session', 'notification', 'app', 'none'].includes(raw)) return raw;
  return 'tool';
}

function _fillOutputs() {
  const src = F.existing || F.draft || {};
  Promise.all([api.outputTargets(), api.outputChoices()]).then(([targets, choicesMeta]) => {
    if (!F) return;
    const box = $('automation-form-delivery');
    if (!box) return;
    F.targets = targets || [];
    const have = new Set(F.targets.map(t => t.value));
    const choices = Array.isArray(choicesMeta) && choicesMeta.length ? choicesMeta : DELIVERY_CHOICES.map(([value, label]) => {
      const avail = value === 'inbox' || value === 'session' || value === 'notification' || have.has(value);
      const setup = DELIVERY_SETUP[value];
      return { value, label, description: '', available: avail, reason: avail ? '' : (setup?.[0] || 'Not available'), setup: avail ? '' : (setup?.[1] || '') };
    });
    F.choices = choices;
    const usable = new Set(choices.filter(c => c.available).map(c => c.value));
    let cur = String(src.output_target || 'inbox');
    if (!F.existing && Array.isArray(src.delivery_pref)) {
      cur = src.delivery_pref.find(v => usable.has(v) || have.has(v)) || 'inbox';
    }
    F.currentTarget = cur;
    const builtin = !!F.existing?.is_builtin;
    const choice = builtin && ['session', 'inbox'].includes(_choiceFor(cur)) ? 'none' : _choiceFor(cur);
    const tools = toolDeliveryTargets(F.targets);
    const rows = choices.map(c => {
      const v = c.value;
      if (builtin && v === 'session') return '';
      const label = builtin && v === 'inbox' ? 'Keep in Automations (run history)' : c.label;
      const value = builtin && v === 'inbox' ? 'none' : v;
      const avail = !!c.available;
      const checked = choice === value;
      const why = avail ? '' : `<span class="automation-form-help">${esc(c.reason || 'Not available')}${c.setup
        ? ` \u2014 <a href="#" class="automation-link" data-form-act="settings" data-tab="${esc(c.setup)}">open Settings</a>` : ''}</span>`;
      return `<label class="automation-check automation-choice${avail ? '' : ' is-off'}">
        <input type="radio" name="automation-delivery" value="${esc(value)}"${checked ? ' checked' : ''}${avail || checked ? '' : ' disabled'}>
        <span><span>${esc(label)}</span>${why}</span></label>`;
    });
    if (choice === 'chat') {
      const name = (F.existing || {}).output_chat_name || 'the chat it was set up from';
      rows.unshift(`<label class="automation-check automation-choice"><input type="radio" name="automation-delivery" value="chat" checked><span><span>${esc(`Chat "${name}"`)}</span></span></label>`);
    }
    if (choice === 'none' && !builtin) {
      rows.push(`<label class="automation-check automation-choice"><input type="radio" name="automation-delivery" value="none" checked><span><span>Nowhere (run history only)</span></span></label>`);
    }
    const toolCur = choice === 'tool' ? cur : '';
    const toolOpts = tools.map(t => `<option value="${esc(t.value)}"${t.value === toolCur ? ' selected' : ''}>${esc(t.label)}</option>`).join('')
      + (toolCur && !tools.some(t => t.value === toolCur) ? `<option value="${esc(toolCur)}" selected>${esc(toolCur.replace(/^mcp__/, '').replace(/__/g, ' > '))} (not available now)</option>` : '');
    box.innerHTML = rows.join('')
      + '<div class="automation-form-help" id="automation-form-output-help"></div><div id="automation-form-output-extra"></div>'
      + '<div id="automation-form-saveto"></div>'
      + (tools.length || toolCur ? `
      <details class="automation-advanced automation-send-tool"${choice === 'tool' ? ' open' : ''}>
        <summary>Advanced: send via tool</summary>
        <label class="automation-check automation-choice">
          <input type="radio" name="automation-delivery" value="tool"${choice === 'tool' ? ' checked' : ''}>
          <span><span>Send the result with an MCP tool</span></span></label>
        <select id="automation-form-output-tool" class="automation-form-input" aria-label="Delivery tool">${toolOpts}</select>
      </details>` : '');
    box.dataset.loaded = '1';
    _renderOutputExtra();
  });
}

function _deliveryChoice() {
  return document.querySelector('#automation-form-delivery input[name="automation-delivery"]:checked')?.value || 'inbox';
}

async function _renderOutputExtra() {
  const extra = $('automation-form-output-extra');
  const help = $('automation-form-output-help');
  if (!extra || !F) return;
  const choice = _deliveryChoice();
  if (help) help.textContent = OUTPUT_HELP[choice] || (choice === 'tool' ? 'The result is sent with the chosen tool; also kept in the run history.' : '');
  _syncNotif();
  _renderSaveTo(choice);
  if (choice === 'doc') {
    if (!extra.querySelector('#automation-form-doc-mode')) {
      const cur = String(F.currentTarget || '');
      extra.innerHTML = _docFields('automation-form-doc', /^(doc|note):/i.test(cur) ? cur : '');
    }
    return;
  }
  if (choice !== 'email') { extra.innerHTML = ''; return; }
  if (extra.querySelector('#automation-form-output-email-to')) return;
  const parsed = parseEmailTarget((F.existing || F.draft || {}).output_target || '');
  extra.innerHTML = `
    <div class="automation-form-row2">
      <div><label class="automation-form-label" for="automation-form-output-email-account">From</label>
        <select id="automation-form-output-email-account" class="automation-form-input"><option value="">Default sending account</option></select></div>
      <div><label class="automation-form-label" for="automation-form-output-email-to">To</label>
        <input id="automation-form-output-email-to" class="automation-form-input" type="email" value="${esc(parsed.to)}" placeholder="the sending account itself" /></div>
    </div>`;
  const accounts = await api.emailAccounts();
  const acc = $('automation-form-output-email-account');
  if (!acc || acc.dataset.loaded) return;
  acc.insertAdjacentHTML('beforeend', accounts.map(a => {
    const id = String(a.id || '');
    const label = (a.name || a.from_address || a.imap_user || id.slice(0, 8)) + (a.is_default ? ' (default)' : '');
    return `<option value="${esc(id)}"${id === parsed.accountId ? ' selected' : ''}>${esc(label)}</option>`;
  }).join(''));
  if (parsed.accountId && acc.value !== parsed.accountId) {
    acc.insertAdjacentHTML('beforeend', `<option value="${esc(parsed.accountId)}" selected>${esc(parsed.accountId.slice(0, 8))} (not listed)</option>`);
  }
  acc.dataset.loaded = '1';
}

function _fillChain() {
  const sel = $('automation-form-chain');
  if (!sel) return;
  const cur = F.existing?.then_automation_id || '';
  sel.innerHTML = '<option value="">Nothing</option>' + S.automations
    .filter(t => !F.existing || t.id !== F.existing.id)
    .map(t => `<option value="${esc(t.id)}"${t.id === cur ? ' selected' : ''}>${esc(t.name)}</option>`).join('');
}

/** Save target: doc:<title> / doc:new / note:daily / note:<page> / note:new:<folder>. */
const _SAVE_MODES = [
  ['append', 'A dated section in a Library document', 'Document title', 'e.g. Weekly review'],
  ['new', 'A new Library document per run', '', ''],
  ['note-daily', 'A section in today\'s daily note (wiki)', '', ''],
  ['note-page', 'A dated section in a wiki page', 'Page', 'e.g. Briefs/Weekly'],
  ['note-new', 'A new wiki page per run', 'Folder', 'e.g. Briefs'],
];

function _saveMode(target) {
  const t = String(target || '');
  const low = t.toLowerCase();
  if (low === 'doc:new') return ['new', ''];
  if (low.startsWith('doc:')) return ['append', t.slice(4)];
  if (low === 'note:daily') return ['note-daily', ''];
  if (low === 'note:new') return ['note-new', ''];
  if (low.startsWith('note:new:')) return ['note-new', t.slice(9)];
  if (low.startsWith('note:')) return ['note-page', t.slice(5)];
  return ['append', ''];
}

function _syncSaveMode(prefix) {
  const mode = $(`${prefix}-mode`)?.value || 'append';
  const spec = _SAVE_MODES.find(m => m[0] === mode) || _SAVE_MODES[0];
  const wrap = $(`${prefix}-title-wrap`);
  if (wrap) wrap.hidden = !spec[2];
  const label = wrap?.querySelector('label');
  if (label && spec[2]) label.textContent = spec[2];
  const input = $(`${prefix}-title`);
  if (input && spec[3]) input.placeholder = spec[3];
}

function _docFields(prefix, target) {
  const [mode, ref] = _saveMode(target);
  const spec = _SAVE_MODES.find(m => m[0] === mode);
  const opts = _SAVE_MODES.map(([v, label]) => `<option value="${v}"${v === mode ? ' selected' : ''}>${esc(label)}</option>`).join('');
  return `<div class="automation-form-row2">
      <div><label class="automation-form-label" for="${prefix}-mode">Save as</label>
        <select id="${prefix}-mode" class="automation-form-input" data-doc-mode="${prefix}">${opts}</select></div>
      <div id="${prefix}-title-wrap"${spec[2] ? '' : ' hidden'}><label class="automation-form-label" for="${prefix}-title">${esc(spec[2] || 'Document title')}</label>
        <input type="text" id="${prefix}-title" class="automation-form-input" maxlength="200" spellcheck="false" value="${esc(ref)}" placeholder="${esc(spec[3] || '')}" /></div>
    </div>
    <div class="automation-form-help">A missing document or page is created on the first run; new Library documents go to the folder "Automations", new wiki pages to the folder you name ("Automations" when empty). Research documents, entity pages and plans are never written. Quiet runs save nothing.</div>`;
}

function _docTarget(prefix) {
  const mode = $(`${prefix}-mode`)?.value || 'append';
  const ref = ($(`${prefix}-title`)?.value || '').trim();
  if (mode === 'new') return 'doc:new';
  if (mode === 'note-daily') return 'note:daily';
  if (mode === 'note-new') return ref ? `note:new:${ref}` : 'note:new';
  if (mode === 'note-page') {
    if (!ref) throw _fieldError('Enter the wiki page, e.g. Briefs/Weekly, or pick another way to save.', `${prefix}-title`);
    return `note:${ref}`;
  }
  if (!ref) throw _fieldError('Enter the Library document title, or pick "A new Library document per run".', `${prefix}-title`);
  return `doc:${ref}`;
}

/** "Also save" (hidden for document delivery). */
function _renderSaveTo(choice) {
  const box = $('automation-form-saveto');
  if (!box || !F) return;
  if (box.dataset.loaded !== '1') {
    const cur = String((F.existing || F.draft || {}).save_to || '');
    box.innerHTML = `<label class="automation-check">
        <input type="checkbox" id="automation-form-saveto-on"${cur ? ' checked' : ''}>
        <span><span>Also save to a document or the wiki</span><span class="automation-form-help">Each answer is also kept in a Library document or a wiki page.</span></span></label>
      <div id="automation-form-saveto-fields"${cur ? '' : ' hidden'}>${_docFields('automation-form-saveto', cur)}</div>`;
    box.dataset.loaded = '1';
  }
  box.hidden = choice === 'doc';
}

function _syncNotif() {
  const row = $('automation-form-notif-row');
  if (row) row.hidden = !notifiesOnFinish(F.type) || _deliveryChoice() === 'notification';
}

function _syncAiButton() {
  const btn = $('automation-ai-btn');
  if (!btn) return;
  const off = noModel();
  btn.disabled = off;
  btn.title = off ? 'Needs a model: set one in Settings › Roles' : 'Fill the form from your description';
}

// ── Wiring ──────────────────────────────────────────────────────

/** Arrow keys move between toggle buttons (radiogroup). */
function _toggleKeys(e) {
  if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key)) return;
  const btns = [...e.currentTarget.querySelectorAll('.automation-toggle-btn')];
  const i = btns.indexOf(document.activeElement);
  if (i < 0) return;
  e.preventDefault();
  const next = btns[(i + (e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? btns.length - 1 : 1)) % btns.length];
  next.focus();
  next.click();
}

function _wire() {
  const form = $('automation-form');
  form.addEventListener('input', (e) => {
    if (e.target.id !== 'automation-ai-input') { F.dirty = true; F.leaveRefused = false; }
    if (e.target.id === 'automation-form-trigger-count') e.target.dataset.touched = '1';
    if (e.target.id === 'automation-form-schedule-text') {
      F.scheduleDirty = true;
      _renderBuilder(textToBuilder(e.target.value));
      _schedulePreview();
    } else if (e.target.closest('#automation-form-builder')) {
      if (e.target.dataset.b !== 'time') _onBuilderChange(e);
    } else if (e.target.id === 'automation-form-prompt' && F.type === 'llm') {
      _inferFamilies();
    }
  });
  form.addEventListener('change', (e) => {
    F.leaveRefused = false;
    if (e.target.id === 'automation-form-saveto-on') {
      F.dirty = true;
      const fields = $('automation-form-saveto-fields');
      if (fields) fields.hidden = !e.target.checked;
    } else if (e.target.dataset.docMode) {
      F.dirty = true;
      _syncSaveMode(e.target.dataset.docMode);
    } else if (e.target.name === 'automation-delivery' || e.target.id === 'automation-form-output-tool') {
      F.dirty = true;
      if (e.target.id === 'automation-form-output-tool') {
        const r = document.querySelector('#automation-form-delivery input[value="tool"]');
        if (r) r.checked = true;
      }
      _renderOutputExtra();
      if (F.type === 'llm') _inferFamilies(0);
    } else if (e.target.dataset.family) {
      F.dirty = true;
      F.fam.touched = true;
      _setFamily(e.target.dataset.family, e.target.checked);
      _redrawFamilies(e.target);
    } else if (e.target.dataset.tool) {
      F.dirty = true;
      F.fam.touched = true;
      _setTool(e.target.dataset.tool, e.target.checked);
      _redrawFamilies(e.target);
    } else if (e.target.name === 'automation-outside') {
      F.dirty = true;
      F.fam.outside = e.target.value === 'refuse' ? 'refuse' : 'review';
    } else if (e.target.id === 'automation-form-model') {
      _syncModelWarn();
    } else if (e.target.dataset?.b === 'time' && e.target.closest('#automation-form-builder')) {
      _onBuilderChange(e);
    } else if (e.target.dataset?.b === 'date' && e.target.closest('#automation-form-builder')) {
      _onBuilderChange(e);
    }
  });
  form.addEventListener('click', (e) => {
    const a = e.target.closest('[data-form-act]');
    if (!a) return;
    e.preventDefault();
    if (a.dataset.formAct === 'ai-settings') nav.openSettings('roles');
    else if (a.dataset.formAct === 'settings') nav.openSettings(a.dataset.tab || 'integrations');
  });
  for (const id of ['automation-form-type', 'automation-form-trigger']) $(id).addEventListener('keydown', _toggleKeys);
  $('automation-form-type').addEventListener('click', (e) => {
    const b = e.target.closest('.automation-toggle-btn');
    if (!b || b.dataset.val === F.type) return;
    _setToggle('automation-form-type', b.dataset.val);
    F.type = b.dataset.val;
    F.dirty = true;
    _renderTypeOpts();
    _syncEventGets();
    _drawFamilyWarnings();
  });
  $('automation-form-trigger').addEventListener('click', (e) => {
    const b = e.target.closest('.automation-toggle-btn');
    if (!b || b.dataset.val === F.trigger) return;
    _setToggle('automation-form-trigger', b.dataset.val);
    F.trigger = b.dataset.val;
    F.dirty = true;
    if (F.trigger === 'schedule') F.scheduleDirty = true;
    _renderTrigger();
    _drawFamilyWarnings();
  });
  const ai = $('automation-ai-btn');
  if (ai) {
    $('automation-ai-input').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); if (!ai.disabled) ai.click(); } });
    ai.addEventListener('click', _aiDraft);
  }
  $('automation-form-back').addEventListener('click', () => cancelForm());
  $('automation-form-cancel').addEventListener('click', () => cancelForm());
  $('automation-form-save').addEventListener('click', () => _save());
  $('automation-form-test').addEventListener('click', _testRun);
}

/** Redraw family list, keep focus. */
function _redrawFamilies(changed) {
  const key = changed?.dataset.tool ? `[data-tool="${CSS.escape(changed.dataset.tool)}"][data-tool-family="${CSS.escape(changed.dataset.toolFamily)}"]`
    : changed?.dataset.family ? `[data-family="${CSS.escape(changed.dataset.family)}"]` : '';
  _drawFamilies();
  if (key) $('automation-form-families-list')?.querySelector(key)?.focus();
}

function _setToggle(groupId, val) {
  $(groupId)?.querySelectorAll('.automation-toggle-btn').forEach(b => {
    const on = b.dataset.val === val;
    b.classList.toggle('active', on);
    b.setAttribute('aria-checked', String(on));
    b.tabIndex = on ? 0 : -1;
  });
}

function _aiError(msg) {
  const box = $('automation-ai-error');
  if (!box) return;
  box.textContent = msg || '';
  box.hidden = !msg;
}

async function _aiDraft() {
  const input = $('automation-ai-input');
  const btn = $('automation-ai-btn');
  const desc = (input?.value || '').trim();
  _aiError('');
  if (!desc) { input?.focus(); return; }
  btn.disabled = true;
  btn.classList.add('is-busy');
  const label = btn.querySelector('span');
  if (label) label.textContent = 'Drafting…';
  try {
    const data = await api.parseDraft(desc);
    if (!data.success || !data.draft) throw new Error(data.message || 'Could not draft an automation');
    const draft = { ...data.draft, schedule_text: scheduleTextFromDraft(data.draft) };
    renderForm(draft, { from: F.from, dirty: true, aiDraft: true });
  } catch (e) {
    _aiError(e.message);
    input?.focus();
  } finally {
    if (btn.isConnected) {
      btn.classList.remove('is-busy');
      if (label) label.textContent = 'Draft with AI';
      _syncAiButton();
      if (!noModel()) btn.disabled = false;
    }
  }
}

/** Error naming field to fix. */
function _fieldError(msg, field) {
  return Object.assign(new Error(msg), { field });
}

function _showError(msg, field = '') {
  const box = $('automation-form-error');
  if (!box) return;
  box.textContent = msg || '';
  box.hidden = !msg;
  if (!msg) return;
  const el = field ? $(field) : null;
  if (el && !el.disabled) {
    el.closest('details')?.setAttribute('open', '');
    el.insertAdjacentElement('afterend', box);
    el.setAttribute('aria-invalid', 'true');
    el.addEventListener('input', () => { el.removeAttribute('aria-invalid'); box.hidden = true; }, { once: true });
    el.focus({ preventScroll: true });
    el.scrollIntoView({ block: 'center', behavior: 'smooth' });
  } else {
    box.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }
}

/** Leaving autosaves edits; true when ok to leave (drops form). Invalid form: not saved, stays open; second leave
 * with no new edits drops it. */
export async function confirmLeave() {
  if (!F) return true;
  if (F.saving) return false;
  if (F.dirty) {
    const form = F;
    const res = await _save({ leaving: true });
    if (res === 'invalid' && F === form && !form.leaveRefused) {
      form.leaveRefused = true;
      return false;
    }
    if (res === 'invalid') uiModule.showToast('Automation not saved');
    else if (!res) return false;
  }
  resetForm();
  return true;
}

/** Esc / Cancel / Back: return to opener. */
export async function cancelForm() {
  if (!F) return;
  const back = F.from === 'detail' && F.existing ? F.existing.id : null;
  if (!(await confirmLeave())) return;
  if (back) nav.showDetail(back); else nav.showList();
}

const _loaded = (id) => $(id)?.dataset.loaded === '1';

/** Save body. `skipDelivery`: omit delivery fields (undelivered test run). */
function _payload({ skipDelivery = false } = {}) {
  const v = (id) => $(id)?.value ?? '';
  const p = { automation_type: F.type, trigger_type: F.trigger };
  const name = v('automation-form-name').trim();
  if (name || F.existing) p.name = name || undefined;
  const cat = v('automation-form-category');
  if (cat && !F.existing?.is_builtin && (!F.existing || cat !== categoryFor(F.existing))) p.category = cat;
  const tags = parseTags(v('automation-form-tags'));
  if (tags.length > 8) throw _fieldError('At most 8 tags.', 'automation-form-tags');
  const hadTags = (F.existing || F.draft || {}).tags || [];
  if (tags.length || hadTags.length) p.tags = tags;
  if (F.type === 'llm' || F.type === 'research') {
    const prompt = v('automation-form-prompt').trim();
    if (!prompt) throw _fieldError(F.type === 'research' ? 'Enter a research question.' : 'Enter a prompt.', 'automation-form-prompt');
    p.prompt = prompt;
    if (F.type === 'llm') {
      if (_loaded('automation-form-persona') || !F.existing) p.character_id = v('automation-form-persona');
    } else {
      p.character_id = '';
    }
  } else {
    const action = v('automation-form-action');
    if (!_loaded('automation-form-action')) throw new Error('The action list is still loading.');
    if (!action) throw _fieldError('Pick an action.', 'automation-form-action');
    p.action = action;
    p.character_id = '';
    if (action === 'notify') {
      const text = v('automation-form-reminder').trim();
      if (!text) throw _fieldError('Enter the reminder text.', 'automation-form-reminder');
      p.prompt = text;
    } else if (COMMAND_ACTIONS.has(action)) p.prompt = v('automation-form-command');
    else if ($('automation-form-options') || (EMAIL_ACCOUNT_ACTIONS.has(action) && _loaded('automation-form-email-account'))) {
      const cfg = {};
      const box = $('automation-form-options');
      if (box) {
        const steps = [...box.querySelectorAll('input[name="automation-option"]:checked')].map(i => i.value);
        if (steps.join(',') !== (box.dataset.default || '')) {
          cfg.steps = steps;
          cfg.options_seen = [...box.querySelectorAll('input[name="automation-option"]')].map(i => i.value);
        }
      }
      if (EMAIL_ACCOUNT_ACTIONS.has(action) && _loaded('automation-form-email-account')) {
        const acc = v('automation-form-email-account');
        if (acc) cfg.account_id = acc;
      } else if (F.existing?.action === action) {
        const old = promptConfig(F.existing.prompt || '');
        if (old.account_id) cfg.account_id = old.account_id;
      }
      p.prompt = Object.keys(cfg).length ? JSON.stringify(cfg) : '';
    }
  }
  if (usesModel(F.type, p.action) && _loaded('automation-form-model')) {
    const mv = v('automation-form-model');
    const i = mv.indexOf('::');
    p.endpoint_url = i > 0 ? mv.slice(0, i) : '';
    p.model = i > 0 ? mv.slice(i + 2) : '';
  } else if (!F.existing && F.draft?.model && F.draft?.endpoint_url && usesModel(F.type, p.action)) {
    p.endpoint_url = F.draft.endpoint_url; p.model = F.draft.model;
  }
  if (F.type === 'llm') {
    if (F.fam.catalog && (!F.existing || F.fam.touched || !F.fam.legacy)) {
      p.tool_families = [...F.fam.selected];
      if (F.fam.tools) {
        const allowed = _selectedFamilyTools();
        const names = [...F.fam.tools].filter(n => allowed.has(n));
        if (!names.length && p.tool_families.length) throw _fieldError('Pick at least one tool, or untick its group.', 'automation-form-families-list');
        p.tool_names = names.length < allowed.size ? names : [];
      } else if (F.fam.hadTools) {
        p.tool_names = [];
      }
    }
    if ($('automation-form-families-wrap')?.querySelector('input[name="automation-outside"]')) p.outside_tools = F.fam.outside;
    const mem = $('automation-form-memory');
    if (mem) p.use_memory = !!mem.checked;
    const keep = $('automation-form-keep-runs');
    if (keep) {
      const n = parseInt($('automation-form-keep-runs-n')?.value, 10);
      const max = Number(S.info?.defaults?.keep_runs_max) || n;
      p.keep_runs = !keep.checked ? 0 : (n > 0 ? Math.min(n, max) : true);
    }
    const taskFilter = $('automation-form-task-filter');
    if (taskFilter) p.task_filter = taskFilter.value;
    const formatSel = $('automation-form-format');
    if (formatSel) p.format = formatSel.value;
    try {
      Object.assign(p, readContext($('automation-form-context')));
      Object.assign(p, readQuality($('automation-form-quality')));
    } catch (e) {
      e.field?.focus?.();
      throw _fieldError(e.message, '');
    }
    if ($('automation-form-monitor-url')) {
      const monitor = _monitorPayload();
      if (monitor || F.existing?.monitor) p.monitor = monitor;
    }
  }
  if (F.type === 'research' && $('automation-form-spec-preset')) {
    const spec = _specPayload();
    if (spec || F.hadSpec) p.research_spec = spec;
  }
  if (F.trigger === 'schedule' && (F.scheduleDirty || !F.existing)) {
    const text = v('automation-form-schedule-text').trim();
    if (!text) throw _fieldError('Enter when the automation should run.', 'automation-form-schedule-text');
    p.schedule_text = text;
  } else if (F.trigger === 'event' && !_fixedTrigger()) {
    if (!_loaded('automation-form-event')) throw new Error('The event list is still loading.');
    const ev = v('automation-form-event');
    if (!ev) throw _fieldError('Pick an event.', 'automation-form-event');
    p.trigger_event = ev;
    const count = Number(v('automation-form-trigger-count'));
    if (!Number.isInteger(count) || count < 1 || count > 1000) throw _fieldError('"Run after every" must be a whole number from 1 to 1000.', 'automation-form-trigger-count');
    p.trigger_count = count;
    try {
      p.event_filter = readConditions($('automation-form-conditions'));
      const offset = readOffset($('automation-form-offset'));
      if (offset != null) p.trigger_offset = offset;
      const expect = readExpect($('automation-form-expect'));
      if (expect) p.trigger_expect = expect;
      const folder = readFolder($('automation-form-folder'));
      if (folder) p.trigger_folder = folder;
      p.trigger_window = readWindow($('automation-form-window'));
      Object.assign(p, readRunMode($('automation-form-runmode')));
    } catch (e) {
      e.field?.focus?.();
      throw _fieldError(e.message, '');
    }
  } else if (F.trigger === 'webhook') {
    try {
      p.trigger_window = readWindow($('automation-form-window'));
      Object.assign(p, readRunMode($('automation-form-runmode')));
    } catch (e) {
      e.field?.focus?.();
      throw _fieldError(e.message, '');
    }
  }
  if (_loaded('automation-form-delivery') && !skipDelivery) {
    const choice = _deliveryChoice();
    if (choice === 'email') {
      const accLoaded = _loaded('automation-form-output-email-account');
      const parsed = parseEmailTarget(F.currentTarget || '');
      p.output_target = buildEmailTarget(v('automation-form-output-email-to'), accLoaded ? v('automation-form-output-email-account') : parsed.accountId);
    } else if (choice === 'chat') {
      p.output_target = F.currentTarget;
    } else if (choice === 'tool') {
      const tool = v('automation-form-output-tool');
      if (!tool) throw _fieldError('Pick the tool that sends the result.', 'automation-form-output-tool');
      p.output_target = tool;
    } else if (choice === 'doc') {
      p.output_target = _docTarget('automation-form-doc');
    } else {
      p.output_target = choice;
    }
    if (_loaded('automation-form-saveto')) {
      const on = !!$('automation-form-saveto-on')?.checked && choice !== 'doc';
      const next = on ? _docTarget('automation-form-saveto') : '';
      if (next || (F.existing && F.existing.save_to)) p.save_to = next;
    }
  } else if (!F.existing && !skipDelivery) {
    p.output_target = 'inbox';
  }
  if (notifiesOnFinish(F.type)) {
    p.notifications_enabled = _deliveryChoice() === 'notification' ? true : !!$('automation-form-notif')?.checked;
  }
  if ($('automation-form-needsyou')) p.needs_you = !!$('automation-form-needsyou').checked;
  if ($('automation-form-overnight')) p.overnight = !!$('automation-form-overnight').checked;
  p.then_automation_id = v('automation-form-chain');
  const limit = (id, key, parse) => {
    const now = v(id).trim();
    if (now === String(F.initial[key] ?? '').trim()) return undefined;
    return now === '' ? null : parse(now);
  };
  const whole = (label, lo, hi, field) => (x) => {
    const n = Number(x);
    if (!Number.isInteger(n) || n < lo || n > hi) throw _fieldError(`${label} must be a whole number from ${lo} to ${hi}.`, field);
    return n;
  };
  const r = limit('automation-form-retries', 'retries', whole('Retries on failure', 0, 10, 'automation-form-retries'));
  const dl = limit('automation-form-delays', 'delays', x => x);
  const h = limit('automation-form-hops', 'hops', whole('Max follow-up runs', 1, 100, 'automation-form-hops'));
  if (r !== undefined && F.existing) p.max_retries = r; else if (r != null) p.max_retries = r;
  if (dl !== undefined && F.existing) p.retry_delays_min = dl; else if (dl != null) p.retry_delays_min = dl;
  if (h !== undefined && F.existing) p.max_hops = h; else if (h != null) p.max_hops = h;
  const al = limit('automation-form-alert-after', 'alertAfter', whole('Alert after failed runs', 1, 20, 'automation-form-alert-after'));
  if (al !== undefined && F.existing) p.alert_after_failures = al; else if (al != null) p.alert_after_failures = al;
  return p;
}

// Saving from draft card marks draft saved; refusal reloads card.
async function _markDraftSaved(draftId, automationId, sessionId) {
  try {
    const res = await fetch(`/api/drafts/${encodeURIComponent(draftId)}/resolve`, {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ decision: 'edited', result_id: automationId, session_id: sessionId || '', resume: 'client' }),
    });
    if (res.ok) {
      const data = await res.json();
      window.dispatchEvent(new CustomEvent('outis:draft-resolved', { detail: data }));
      if (['saved', 'discarded', 'failed'].includes(data.status) && !data.review && !data.notice && !data.user_action) {
        document.dispatchEvent(new CustomEvent('outis:card-resume',
          { detail: { kind: 'draft', id: draftId, session_id: data.session_id || sessionId || '' } }));
      }
    } else {
      window.dispatchEvent(new CustomEvent('outis:draft-refresh', { detail: { draft_id: draftId } }));
    }
  } catch (_) { /* saved; card refreshes on reload */ }
}

async function _save({ leaving = false } = {}) {
  if (!F || F.saving) return false;
  _showError('');
  if (F.type === 'llm' && !F.fam.catalog) {
    const form = F;
    form.saving = true;
    const list = await api.familyCatalog().catch(() => null);
    form.saving = false;
    if (F !== form) return false;
    if (!F.fam.catalog && Array.isArray(list)) { F.fam.catalog = list; _drawFamilies(); }
  }
  let payload;
  try { payload = _payload(); } catch (e) {
    _showError(e.message, e.field);
    if (leaving) uiModule.showToast(errorText(e, 'Automation not saved'), { kind: 'error' });
    return leaving ? 'invalid' : false;
  }
  // Leaving saves a draft (paused, never runs); a second leave updates it; Create makes it live
  const draftOf = F.existing?.draft ? F.existing.id : (F.autosavedId || '');
  if (!F.existing || draftOf) payload.draft = !!leaving;
  const targetId = F.existing?.id || F.autosavedId || '';
  let createPaused = false;
  const missing = F.existing ? [] : _needsSetup();
  if (!leaving && missing.length && uiModule?.styledConfirm) {
    const names = missing.map(f => f.label).join(', ');
    const why = String(missing[0].reason || 'Not connected').replace(/\.$/, '');
    const pick = await uiModule.styledConfirm(`It needs ${names}: ${why.charAt(0).toLowerCase()}${why.slice(1)}. Its runs fail until that is set up. Create it paused and resume it once the service works?`,
      { title: 'Not connected', confirmText: 'Create paused', alternateText: 'Create active', cancelText: 'Keep editing' });
    if (!pick || !F) return false;
    createPaused = pick === true;
  }
  const btn = $('automation-form-save');
  F.saving = true;
  btn.disabled = true;
  const label = btn.querySelector('span');
  const orig = label?.textContent;
  if (label) label.textContent = 'Saving…';
  try {
    const saved = targetId ? await api.updateAutomation(targetId, payload) : await api.createAutomation(payload);
    if (createPaused && saved?.id) {
      try { await api.pauseAutomation(saved.id); } catch (e) { uiModule.showError(`Created, but not paused: ${e.message}`); }
    }
    const rules = $('automation-form-urgent-email-prompt');
    if (rules && rules.value !== (rules.dataset.initial ?? '')) {
      try {
        await api.request('/api/auth/settings', { method: 'POST', body: { urgent_email_prompt: rules.value }, fallback: 'Could not save the triage rules' });
      } catch (e) {
        uiModule.showError(e.message);
      } finally { invalidateSettings(); }
    }
    const wasNew = !F.existing || !!draftOf;
    const usesDefault = usesModel(F.type, payload.action) && !payload.model && !F.existing?.model;
    const specNotes = Array.isArray(saved?.warnings) ? saved.warnings : [];
    if (specNotes.length) uiModule.showToast(`${wasNew ? 'Automation created' : 'Automation saved'}. ${specNotes.join(' ')}`, { duration: 8000 });
    else uiModule.showToast(leaving && payload.draft ? 'Draft saved: open it from the list to finish it'
      : wasNew ? (createPaused ? 'Automation created, paused' : 'Automation created') : 'Automation saved');
    if (leaving) {
      const id = saved?.id || targetId;
      if (payload.draft && id && !F.existing) F.autosavedId = id;
      if (F.draftId && id) await _markDraftSaved(F.draftId, id, F.draftSessionId);
      if (F) { F.dirty = false; F.saving = false; }
      nav.refresh();
      return true;
    }
    if (usesDefault && noModel()) uiModule.showError('No model is set up for automations: its runs will fail until you pick one.');
    const id = saved?.id || F.existing?.id;
    if (F.draftId && id) await _markDraftSaved(F.draftId, id, F.draftSessionId);
    _dropTestRun(F.testRun);
    F = null;
    await nav.refresh();
    if (id) nav.showDetail(id); else nav.showList();
  } catch (e) {
    if (F) {
      F.saving = false;
      btn.disabled = false;
      if (label) label.textContent = orig;
      _showError(e.message);
    }
    if (leaving) uiModule.showToast(errorText(e, 'Automation not saved'), { kind: 'error' });
    return false;
  }
}

export function resetForm() {
  if (F) { clearTimeout(F.previewTimer); clearTimeout(F.fam.timer); _dropTestRun(F.testRun); }
  F = null;
}

// ── Test run ────────────────────────────────────────────────────

const TEST_POLL_MS = 2000;
const TEST_PING_READ_MS = 300;
const TEST_MAX_MS = 15 * 60 * 1000;

/** Stop test automation if running, then delete. */
function _dropTestRun(tr) {
  if (!tr || !tr.automationId || tr.dropped) return;
  tr.dropped = true;
  clearTimeout(tr.timer);
  const id = tr.automationId;
  (async () => {
    if (!tr.finished) { try { await api.stopAutomation(id); } catch (_) {} }
    try { await api.deleteAutomation(id, { forever: true }); } catch (_) {}
    S.hidden.delete(id);
  })();
}

/** Draft as POST /test-run body (edited automation merged). Delivery off unless "Also deliver" (server
 * enforces). */
function _testBody(payload, alsoDeliver = false) {
  const ex = F.existing;
  const base = ex ? {
    name: ex.name, prompt: ex.prompt, automation_type: ex.automation_type, action: ex.action || undefined,
    model: ex.model || undefined, endpoint_url: ex.endpoint_url || undefined, output_target: ex.output_target,
    character_id: ex.character_id || undefined, use_memory: !!ex.use_memory,
    notifications_enabled: ex.notifications_enabled,
    tool_families: Array.isArray(ex.tool_families) ? ex.tool_families : undefined,
    tool_names: Array.isArray(ex.tool_names) && ex.tool_names.length ? ex.tool_names : undefined,
    outside_tools: ex.outside_tools || undefined,
    research_spec: ex.automation_type === 'research' && ex.research_spec ? ex.research_spec : undefined,
  } : {};
  const body = { ...base, ...payload };
  for (const k of ['then_automation_id', 'schedule_text', 'trigger_event', 'trigger_count', 'event_filter', 'trigger_window', 'trigger_offset', 'trigger_expect', 'trigger_folder', 'run_mode', 'trigger_batch', 'retry_delays_min', 'max_hops']) delete body[k];
  body.trigger_type = 'webhook';
  body.max_retries = 0;
  if (Array.isArray(body.tool_names) && !body.tool_names.length) delete body.tool_names;
  if (!alsoDeliver || !body.output_target || ['session', 'inbox'].includes(body.output_target)) body.output_target = 'none';
  if (!alsoDeliver) delete body.save_to;
  Object.keys(body).forEach(k => body[k] === undefined && delete body[k]);
  return body;
}

function _testPanel(html) {
  const box = $('automation-form-testrun');
  if (!box) return;
  box.hidden = !html;
  box.innerHTML = html;
  mountSpinners(box);
  if (html) box.scrollIntoView({ block: 'nearest' });
}

async function _testRun() {
  if (!F || F.saving || (F.testRun && !F.testRun.finished)) return;
  _showError('');
  const alsoDeliver = !!$('automation-form-test-deliver')?.checked;
  let payload;
  try { payload = _payload({ skipDelivery: !alsoDeliver }); } catch (e) { _showError(e.message, e.field); return; }
  const btn = $('automation-form-test');
  _dropTestRun(F.testRun);
  const tr = { automationId: '', finished: false, dropped: false, timer: null, started: Date.now() };
  F.testRun = tr;
  if (btn) btn.disabled = true;
  _testPanel(`<div class="automation-live"><span data-spin></span><span class="automation-live-text">Starting a test run…</span></div>`);
  let res;
  try {
    res = await api.testRun(_testBody(payload, alsoDeliver), { alsoDeliver });
  } catch (e) {
    if (F && F.testRun === tr) { tr.finished = true; _testPanel(''); _showError(`Test run failed to start: ${e.message}`); if (btn) btn.disabled = false; }
    return;
  }
  tr.automationId = res.automation_id || res.automation?.id || '';
  if (tr.automationId) S.hidden.add(tr.automationId);
  if (!F || F.testRun !== tr) { _dropTestRun(tr); return; }
  if (!res.started) {
    tr.finished = true;
    _testPanel(`<div class="automation-warn">${icon('alert', 11)}<span>The test run could not start now (another run may be busy). Try again in a moment.</span></div>`);
    _dropTestRun(tr);
    if (btn) btn.disabled = false;
    return;
  }
  _testPanel(`<div class="automation-live automation-live-running"><span data-spin></span><span class="automation-live-text">Test run in progress. Nothing is saved; the test is deleted when it ends.</span>
    <span class="automation-live-spacer"></span><button type="button" class="memory-toolbar-btn" id="automation-form-test-stop">${icon('stop', 10)}<span>Stop</span></button></div>`);
  $('automation-form-test-stop')?.addEventListener('click', () => { tr.finished = false; _dropTestRun(tr); _testPanel('<div class="automation-dim">Test run stopped.</div>'); if (btn) btn.disabled = false; });
  let reading = false;
  const off = liveSubscribe('automations', () => {
    if (tr.dropped || !F || F.testRun !== tr) { off(); return; }
    clearTimeout(tr.timer);
    tr.timer = setTimeout(poll, TEST_PING_READ_MS);
  });
  const poll = async () => {
    if (tr.dropped || !F || F.testRun !== tr) { off(); return; }
    if (reading) { tr.timer = setTimeout(poll, TEST_PING_READ_MS); return; }
    reading = true;
    let run = null;
    try { run = (await api.listRuns(tr.automationId, 0, 1)).runs?.[0] || null; } catch (_) {}
    reading = false;
    if (tr.dropped || !F || F.testRun !== tr) { off(); return; }
    if (run && !['running', 'queued'].includes(run.status)) {
      off();
      tr.finished = true;
      const out = String(run.result || '');
      const err = String(run.error || '');
      _testPanel(`<div class="automation-testrun-head"><span class="automation-section-label">Test run</span> ${runStatusChip(run.status)}</div>
        ${err ? `<div class="automation-run-error"><pre>${esc(err)}</pre></div>` : ''}
        ${out.trim() ? `<div class="automation-run-output automation-log-row-body">${outputHtml(out)}</div>` : (err ? '' : '<div class="automation-dim">No output.</div>')}
        <div class="automation-dim">The test automation was deleted. ${F.existing ? 'Save to keep these settings.' : 'Create the automation to keep it.'}</div>`);
      _dropTestRun(tr);
      if (btn) btn.disabled = false;
      return;
    }
    if (Date.now() - tr.started > TEST_MAX_MS) {
      off();
      _testPanel(`<div class="automation-warn">${icon('alert', 11)}<span>The test run is still going after 15 minutes; it was stopped and deleted.</span></div>`);
      _dropTestRun(tr);
      if (btn) btn.disabled = false;
      return;
    }
    tr.timer = setTimeout(poll, liveConnected() ? BACKSTOP_MS : TEST_POLL_MS);
  };
  tr.timer = setTimeout(poll, TEST_POLL_MS);
}
