import { loadAllPages } from './lazy.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { esc as _attr } from '../ui/widgets/escape.js';
import { el } from '../ui/widgets/dom.js';
import { apiJson } from '../ui/boot/http.js';
import { VISUAL_KEYS } from './visualDefs.js';

export const KEY_FIELD_IDS = Object.freeze({
  agent_max_tool_calls: 'set-agentMaxTools',
  auto_compact_threshold_percent: 'set-autoCompactPct',
  auto_compact_summary_timeout: 'set-compactTimeout',
  compaction_summary_max_percent: 'set-summaryMaxPct',
  approval_watch_patterns: 'set-watchPatterns',
  approval_blocked_patterns: 'set-blockedPatterns',
  approval_script_min_lines: 'set-scriptReviewLines',
  approval_script_review: 'set-scriptReviewLines',
  approval_reviewer_timeout: 'set-reviewerTimeout',
  approval_reviewer_notes: 'set-reviewerNotes',
  approval_decision_log_enabled: 'set-decisionLogEnabled',
  approval_decision_log_max_mb: 'set-decisionLogMaxMb',
  draft_cards_mode: 'set-draftCardsAutomations',
  trusted_mcp_servers: 'set-trustMcp',
  trusted_integrations: 'set-trustIntegrations',
  document_writing_style: 'set-document-style',
  image_model: 'set-role-image',
  image_endpoint_id: 'set-role-image',
  image_quality: 'set-role-image',
  image_gen_enabled: 'set-role-image',
  vision_model: 'set-role-vision',
  vision_endpoint_id: 'set-role-vision',
  vision_max_image_side: 'set-role-vision',
  vision_enabled: 'set-role-vision',
  vision_resize_retry: 'set-role-vision',
  image_guard_enabled: 'set-role-vision',
  image_model_fallback: 'set-role-vision',
  vision_model_fallbacks: 'set-role-vision',
  vision_evidence_images: 'set-role-vision',
  vision_evidence_frames: 'set-role-vision',
  image_grounding_model: 'set-role-image',
  image_mask_model: 'set-role-image',
  ...Object.fromEntries(VISUAL_KEYS.map(k => [k, 'set-role-image'])),
  default_endpoint_id: 'set-role-main',
  main_model_fallbacks: 'set-role-main',
  utility_model: 'set-role-utility',
  utility_endpoint_id: 'set-role-utility',
  utility_model_fallbacks: 'set-role-utility',
  lookout_model: 'set-role-lookout',
  lookout_endpoint_id: 'set-role-lookout',
  primary_model_host: 'set-roles-primary',
  reviewer_model: 'set-role-reviewer',
  reviewer_endpoint_id: 'set-role-reviewer',
  reviewer_model_fallbacks: 'set-role-reviewer',
  task_model: 'set-role-task',
  task_endpoint_id: 'set-role-task',
  research_model: 'set-role-research',
  teacher_model: 'set-role-teacher',
  teacher_endpoint_id: 'set-role-teacher',
  teacher_enabled: 'set-role-teacher',
  teacher_tier2_enabled: 'set-role-teacher',
  stt_provider: 'set-sttProviderSelect',
  tts_provider: 'set-ttsProviderSelect',
  tts_voice: 'set-ttsVoiceSelect',
  tts_speed: 'set-ttsSpeedSelect',
  tts_model: 'set-ttsModelSelect',
  tts_enabled: 'set-ttsEnabledToggle',
  research_default_depth: 'set-rp-depth',
  research_default_format: 'set-rp-format',
  research_citation_style: 'set-rp-citations',
  research_diagrams: 'set-rp-diagrams',
  research_questions: 'set-rp-questions',
  research_followup_questions: 'set-rp-followup',
  research_search_provider: 'set-researchSearch',
  research_endpoint_id: 'set-role-research',
  research_extraction_concurrency: 'set-researchExtractConcurrency',
  research_extraction_timeout_seconds: 'set-researchExtractTimeout',
  research_stall_timeout_seconds: 'set-researchStallTimeout',
  automation_catchup_max_minutes: 'set-automation-catchup',
  automation_prewake_minutes: 'set-automation-prewake',
  automation_max_wait_minutes: 'set-automation-max-wait',
  automation_run_timeout_seconds: 'set-automation-run-timeout',
  automation_plain_llm_fallback: 'set-automation-plain-fallback',
  automation_run_history_limit: 'set-automation-run-history',
  automation_idle_timeout_seconds: 'set-automation-idle-timeout',
  default_model: 'set-role-main',
  pending_expiry_days: 'set-pending-expiry-days',
  trash_keep_days: 'set-trash-keep-days',
  archive_trash_days: 'set-archive-trash-days',
  workspace_cleanup_days: 'set-workspace-cleanup-days',
  web_fetch_render: 'set-fetchRender',
  research_questions_timeout_minutes: 'set-rp-questions-timeout',
  research_personal_context: 'set-rp-personal-context',
  research_in_search: 'set-rp-in-search',
  research_tidy_after_days: 'set-rp-tidy-after',
  research_tidy_grace_days: 'set-rp-tidy-grace',
  memory_vectors: 'memory-vectors-toggle',
  wiki_vectors: 'wiki-vectors-toggle',
  tool_vectors: 'tool-vectors-toggle',
  memory_min_vector_score: 'mi-memory_min_vector_score',
  memory_stale_days: 'mi-memory_stale_days',
  memory_dedupe_turns: 'mi-memory_dedupe_turns',
  memory_chat_target_days: 'mi-memory_chat_target_days',
  stt_enabled: 'set-sttEnabledToggle',
  automation_pause_all: 'set-automation-pause-all',
  automation_retries_enabled: 'set-automation-retries-enabled',
  automation_run_keep_days: 'set-automation-run-keep-days',
  automation_audit_enabled: 'set-automation-audit-enabled',
  automation_audit_day: 'set-automation-audit-day',
  automation_timezone: 'set-automation-timezone',
  documents_ai_tidy: 'set-documents-ai-tidy',
  brave_api_key: 'set-searchKeyRow',
  google_pse_key: 'set-searchKeyRow',
  tavily_api_key: 'set-searchKeyRow',
  serper_api_key: 'set-searchKeyRow',
  ydc_api_key: 'set-searchKeyRow',
  agent_system_prompt_enabled: 'set-sysPromptEnabled',
  agent_prompt_variant: 'set-sysPromptVariant',
  approval_reviewer_notes_off: 'set-reviewerNotes',
  wizard_overrides: 'set-wizards-card',
});

const _SETTINGS_MODAL = '#settings-modal';

function _camel(key) {
  return String(key).replace(/_([a-z0-9])/g, (_m, c) => c.toUpperCase());
}

function _byId(id) {
  if (!id || typeof document === 'undefined') return null;
  const node = document.getElementById(id);
  return node && node.closest && node.closest(_SETTINGS_MODAL) ? node : null;
}

/** Settings field (or card, for `#id`) of a setting key, or null. */
export function fieldForSetting(key) {
  const k = String(key || '').trim();
  if (!k || typeof document === 'undefined') return null;
  if (k.startsWith('#')) return _byId(k.slice(1));
  const ids = [KEY_FIELD_IDS[k], `set-${_camel(k)}`, `set-${k.replace(/_/g, '-')}`];
  for (const id of ids) {
    const node = _byId(id);
    if (node) return node;
  }
  try {
    return document.querySelector(
      `${_SETTINGS_MODAL} [data-setting-key="${CSS.escape(k)}"]:not(.settings-search-result)`);
  } catch (_) {
    return null;
  }
}

/** First of ``keys`` with a Settings field: { key, field } or null. */
export function firstSettingField(keys) {
  for (const key of Array.isArray(keys) ? keys : []) {
    const field = fieldForSetting(key);
    if (field) return { key, field };
  }
  return null;
}

function _panelOf(node) {
  const panel = node && node.closest ? node.closest('[data-settings-panel]') : null;
  return panel ? panel.dataset.settingsPanel : '';
}

function _flashField(field) {
  const target = field.closest('.settings-row') || field;
  if (typeof target.scrollIntoView === 'function') target.scrollIntoView({ block: 'center' });
  if (target.classList) {
    target.classList.add('settings-field-flash');
    setTimeout(() => target.classList.remove('settings-field-flash'), 1600);
  }
}

async function _openPanel(tab) {
  const modal = document.querySelector(_SETTINGS_MODAL);
  const shown = modal && !modal.classList.contains('hidden') && modal.style.display !== 'none';
  const navBtn = document.querySelector(`[data-settings-tab="${CSS.escape(tab)}"]`);
  if (shown && navBtn) {
    navBtn.click();
    return;
  }
  if (typeof window !== 'undefined' && window.adminModule && typeof window.adminModule.open === 'function') {
    window.adminModule.open(tab);
    return;
  }
  const mod = await import('./index.js?v=20261027b9');
  const open = mod.open || (mod.default && mod.default.open);
  if (open) open(tab);
}

/**
 * Open Settings at first of ``keys`` with a field (else ``tab``); scroll, flash.
 * @param {{keys?: string[], tab?: string}} target
 * @returns {Promise<boolean>} false when there was nowhere to go
 */
export async function openSetting({ keys = [], tab = '', source = null } = {}) {
  if (typeof document === 'undefined') return false;
  let found = firstSettingField(keys);
  if (!found && keys.length) {
    const pending = loadAllPages();
    if (pending) { await pending; found = firstSettingField(keys); }
  }
  const panel = (found && _panelOf(found.field)) || String(tab || '');
  if (!panel) return false;
  await _openPanel(panel);
  if (source) {
    try { (await import('./toolSettings.js')).raiseSettingsAbove(source); } catch (_) {}
  }
  let drawerField = null;
  if (panel === 'roles') {
    try {
      const roles = await import('../models/roles.js');
      await roles.loadRoles();
      found = firstSettingField(found ? [found.key, ...keys] : keys);
      if (found) drawerField = (await roles.openRoleOption?.(found.key)) || null;
    } catch (_) {}
  }
  for (let i = 0; !found && keys.length && i < 60; i += 1) {
    await new Promise(resolve => setTimeout(resolve, 50));
    found = firstSettingField(keys);
  }
  if (!found) return true;
  const field = drawerField || found.field;
  for (let node = field.parentElement; node; node = node.parentElement) {
    if (node.tagName === 'DETAILS' && !node.open) node.open = true;
  }
  try {
    document.dispatchEvent(new CustomEvent('outis:settings-reveal', { detail: { element: field } }));
  } catch (_) {}
  await new Promise(resolve => setTimeout(resolve, 60));
  _flashField(field);
  return true;
}

/**
 * mark field a Lookout card will change (dashed). ``on`` false clears all.
 * @param {string[]} keys
 * @param {boolean} on
 */
let _pendingKeys = [];

export function markSettingPending(keys, on) {
  if (typeof document === 'undefined') return false;
  document.querySelectorAll('.settings-field-pending').forEach(el => el.classList.remove('settings-field-pending'));
  _pendingKeys = on ? [...(keys || [])] : [];
  if (!on) return true;
  const found = firstSettingField(keys);
  if (!found) return false;
  const target = found.field.closest('.settings-row') || found.field;
  target.classList.add('settings-field-pending');
  return true;
}

export function reapplySettingPending() {
  return _pendingKeys.length ? markSettingPending(_pendingKeys, true) : false;
}

const _GEAR = drawIcon('settings', { size: 13 });

/**
 * gear button HTML for a tool row, or '' without a Settings field.
 * @param {{id:string, name?:string, settings?:{keys:string[], tab:string}}} tool
 */
export function toolSettingsButton(tool) {
  const keys = (tool && tool.settings && tool.settings.keys) || [];
  const found = firstSettingField(keys);
  const tab = tool && tool.settings && tool.settings.tab;
  if (!found && !tab) return '';
  const where = _panelLabel(found ? _panelOf(found.field) : tab);
  const title = `Settings for ${tool.name || tool.id}${where ? ` (${where})` : ''}`;
  return `<button type="button" class="tool-settings-gear" data-tool-settings="${_attr(tool.id)}" `
    + `title="${_attr(title)}" aria-label="${_attr(title)}">${_GEAR}</button>`;
}

function _panelLabel(panelId) {
  if (!panelId || typeof document === 'undefined') return '';
  const btn = document.querySelector(`[data-settings-tab="${CSS.escape(panelId)}"] span`);
  return btn ? btn.textContent.trim() : '';
}


async function _fetchSections() {
  const { sharedSections } = await import('./kit.js');
  return sharedSections();
}

async function _confirmReset(section) {
  const keys = (section.keys || []).filter(k => k.changed && k.resettable);
  const names = keys.slice(0, 12).map(k => k.label || k.key).join(', ')
    + (keys.length > 12 ? `, and ${keys.length - 12} more` : '');
  const message = `Put these settings of "${section.label}" back to their defaults? ${names}`;
  return window.styledConfirm(message, { title: 'Reset to defaults', confirmText: 'Reset', danger: true });
}

function _announceReset(sectionId, result) {
  const keys = (result && result.reset) || [];
  try {
    document.dispatchEvent(new CustomEvent('outis:settings-reset', {
      detail: { section: sectionId, keys },
    }));
  } catch (_) {}
  import('./bus.js').then(m => m.emitSettingsChanged(keys.length ? keys : ['*'], { source: 'reset' })).catch(() => {});
}

const _labelFilter = new WeakMap();

function _safetyConfirm(message, confirmText, danger) {
  return window.styledConfirm(message, { title: 'Tools by safety label', confirmText, danger });
}

/**
 * Build or refresh safety-label bar.
 * @param {Element} panel
 * @param {Array<{id,label,description}>} labels
 * @param {Array<{id,name,enabled,protected,safety}>} tools
 * @param {{onBulk:(label:string, enabled:boolean)=>Promise<object>, reload:()=>any}} hooks
 */
export function renderSafetyFilter(panel, labels, tools, { onBulk, reload } = {}) {
  if (!panel) return null;
  let bar = panel.querySelector('[data-tool-label-bar]');
  if (!bar) {
    bar = el('div', { class: 'tool-label-bar', 'data-tool-label-bar': '' });
    const list = panel.querySelector('#adm-builtin-tools-list');
    if (list) list.before(bar);
    else panel.prepend(bar);
  }
  bar.replaceChildren();
  const current = _labelFilter.get(panel) || '';
  const withLabel = id => tools.filter(t => ((t.safety && t.safety.labels) || []).includes(id));

  const row = el('div', { class: 'settings-row tool-label-bar-row' });
  const select = el('select', { class: 'settings-select', 'data-tool-label-filter': '', 'aria-label': 'Filter tools by safety label' });
  select.appendChild(el('option', { value: '' }, 'All tools (no label filter)'));
  for (const l of labels) {
    const n = withLabel(l.id).length;
    if (!n) continue;
    const opt = el('option', { value: l.id }, `${l.label} (${n})`);
    if (l.id === current) opt.selected = true;
    select.appendChild(opt);
  }
  row.appendChild(el('span', { class: 'admin-toggle-sub' }, 'Safety label'));
  row.appendChild(select);
  const off = el('button', { type: 'button', class: 'admin-btn-sm', 'data-tool-label-disable': '' }, 'Disable all with label');
  const on = el('button', { type: 'button', class: 'admin-btn-sm', 'data-tool-label-enable': '' }, 'Enable all with label');
  row.append(off, on);
  bar.appendChild(row);
  const summary = el('div', { class: 'admin-toggle-sub', 'data-tool-label-summary': '', role: 'status' });
  bar.appendChild(summary);

  const sync = () => {
    const id = _labelFilter.get(panel) || '';
    off.hidden = on.hidden = !id;
    if (!id) {
      const info = 'Each tool shows what it can do. Pick a label to list those tools and turn them all off or on.';
      summary.textContent = info;
      return;
    }
    const match = withLabel(id);
    const desc = (labels.find(l => l.id === id) || {}).description || '';
    const enabled = match.filter(t => t.enabled).length;
    summary.textContent = `${desc}. ${match.length} tool(s), ${enabled} on: `
      + match.map(t => t.name || t.id).join(', ');
  };

  select.addEventListener('change', () => {
    _labelFilter.set(panel, select.value);
    sync();
    applySafetyFilter(panel);
  });

  const bulk = async (enabled) => {
    const id = _labelFilter.get(panel) || '';
    if (!id || typeof onBulk !== 'function') return;
    const label = (labels.find(l => l.id === id) || {}).label || id;
    const match = withLabel(id);
    const protectedNames = match.filter(t => t.protected).map(t => t.name || t.id);
    const message = enabled
      ? `Turn on all ${match.length} tool(s) labelled "${label}"?`
      : `Turn off all tools labelled "${label}"? `
        + match.filter(t => !t.protected).map(t => t.name || t.id).join(', ')
        + (protectedNames.length ? `. Kept on (chat-only, no outside effects): ${protectedNames.join(', ')}` : '');
    if (!(await _safetyConfirm(message, enabled ? 'Enable' : 'Disable', !enabled))) return;
    off.disabled = on.disabled = true;
    try {
      const result = await onBulk(id, enabled);
      if (typeof reload === 'function') await reload();
      const after = panel.querySelector('[data-tool-label-summary]');
      if (after) {
        const n = (result && result.changed && result.changed.length) || 0;
        const kept = (result && result.skipped && result.skipped.length) || 0;
        after.textContent = `${enabled ? 'Enabled' : 'Disabled'} ${n} tool(s)`
          + (kept ? `; kept ${kept} protected tool(s) on` : '') + '. ' + after.textContent;
      }
    } catch (e) {
      summary.textContent = e.message || 'Update failed';
      off.disabled = on.disabled = false;
    }
  };
  off.addEventListener('click', () => bulk(false));
  on.addEventListener('click', () => bulk(true));
  sync();
  return bar;
}

/** Hide rows without chosen label; matching categories open, others hide. */
export function applySafetyFilter(panel) {
  if (!panel) return;
  const id = _labelFilter.get(panel) || '';
  panel.querySelectorAll('.admin-tool-category').forEach(cat => {
    let matches = 0;
    cat.querySelectorAll('[data-tool-labels]').forEach(row => {
      const match = !id || row.dataset.toolLabels.split(' ').includes(id);
      row.classList.toggle('tool-row-filtered', !match);
      if (match) matches += 1;
    });
    cat.classList.toggle('tool-row-filtered', !!id && !matches);
    if (id && matches) {
      const body = cat.querySelector('.admin-tool-cat-body');
      if (body) body.classList.remove('hidden');
    }
  });
}

export {
  _fetchSections as fetchSettingsSections,
  _confirmReset as confirmSettingsReset, _announceReset as announceSettingsReset,
};
