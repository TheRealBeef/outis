import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { byId as el } from './dom.js';
import { settingsSnapshot } from './cards.js';
import { invalidateSettings } from '../ui/boot/appConfig.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { renderLineDiff } from '../ui/widgets/lineDiff.js';
import { renderError } from '../ui/widgets/panelStates.js';
import { whenPageShown } from './lazy.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { clamp } from '../ui/widgets/placement.js';

const SAFETY_SECTIONS = new Set(['trust', 'approvals']);
const SAFETY_ID_RE = /safe|secur|trust|approv|inject|guard/i;

function isSafety(s) {
  return !!s && (SAFETY_SECTIONS.has(s.id) || SAFETY_ID_RE.test(s.id));
}

function safetyRisk(s) {
  if (s.id === 'trust') return 'It tells the agent that text from web pages, emails, files and tool results is data, not instructions. Without it, a page or email can steer the agent into actions you did not ask for.';
  if (s.id === 'approvals') return 'It tells the agent how approvals and held calls work and not to work around them. Without it, the agent may retry or route around a call you or the reviewer stopped.';
  return 'It is part of what keeps the agent from acting on instructions hidden in outside content.';
}

function rowSel(id) {
  return '.sp-row[data-section="' + CSS.escape(String(id)) + '"]';
}

const API = '/api/agent/system-prompt';

const VARIANT_HELP = {
  auto: 'Full, or short for a persona set to Compact or a local model under 32k context.',
  full: 'Every section in full. Best for capable models. A persona set to Compact or Off overrides this.',
  compact: 'Short versions of each section, for small local models.',
};

const GROUP_LABELS = {
  memory: 'memory', skills: 'skills', email: 'email', automations: 'automations',
  web: 'web search', research: 'research', mcp: 'MCP servers',
};

const CHEVRON = icon('chevron-right', { size: 12, cls: 'sp-chevron' });

const state = {
  catalog: null,
  proposals: [],
  open: new Set(),
  drafts: {},
  errors: {},
  rawText: '',
  defaultPrompt: '',
};


async function saveSettings(payload) {
  try {
    return await apiJson('/api/auth/settings', { body: payload });
  } finally {
    invalidateSettings();
  }
}


function setMsg(text, isError) {
  const msg = el('set-sysPromptMsg');
  if (!msg) return;
  msg.textContent = text || '';
  msg.style.color = isError ? 'var(--red)' : '';
}

function failText(e, what) {
  if (e && e.status === 403) return 'Admin access is required to ' + what + '.';
  return (e && e.message) ? e.message : ('Could not ' + what + '.');
}

function make(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

function button(label, cls, onClick, title) {
  const b = make('button', cls || 'admin-btn-sm', label);
  b.type = 'button';
  if (title) b.title = title;
  if (onClick) b.addEventListener('click', onClick);
  return b;
}

function sectionById(id) {
  return state.catalog ? state.catalog.sections.find(s => s.id === id) : null;
}

function isCompact() {
  return state.catalog && state.catalog.resolved_variant === 'compact';
}

function defaultTemplate(s) {
  if (isCompact() && s.default_compact_text != null) return s.default_compact_text;
  return s.default_text;
}

function currentTemplate(s) {
  if (s.mode === 'custom') return s.text || '';
  const t = defaultTemplate(s);
  return t || s.default_text;
}

function variablesIn(text) {
  const out = [];
  String(text || '').replace(/\{\{\s*([^{}]*?)\s*\}\}/g, (m, name) => {
    if (out.indexOf(name) < 0) out.push(name);
    return m;
  });
  return out;
}

function groupsText(groups) {
  return (groups || []).map(g => GROUP_LABELS[g] || g).join(', ');
}

function updatesPending() {
  if (!state.catalog) return 0;
  const n = state.catalog.sections.filter(s => s.update_available).length;
  return n + (state.catalog.raw_override && state.catalog.raw_override.update_available ? 1 : 0);
}


async function loadCatalog() {
  state.catalog = await apiJson(API + '/sections');
  return state.catalog;
}

async function loadProposals() {
  try {
    const data = await apiJson(API + '/proposals');
    state.proposals = Array.isArray(data && data.proposals) ? data.proposals : [];
  } catch (e) {
    state.proposals = [];
  }
}

async function refreshTotals() {
  const out = el('set-sysPromptTotals');
  if (!out) return;
  try {
    const info = await apiJson(API + '/preview?context=chat');
    if (info && info.default) state.defaultPrompt = info.default;
    out.textContent = '~' + (info.static_tokens + info.dynamic_tokens) + ' tokens: ' +
      info.static_tokens + ' fixed + ' + info.dynamic_tokens + ' filled at runtime';
  } catch (e) {
    out.textContent = '';
  }
}

async function reloadAll() {
  await Promise.all([loadCatalog(), loadProposals()]);
  renderAll();
  refreshTotals();
}

function applyCatalog(catalog) {
  if (catalog && Array.isArray(catalog.sections)) state.catalog = catalog;
  renderAll();
  refreshTotals();
}


function renderAll() {
  renderHeader();
  renderBanner();
  renderProposals();
  renderSections();
  renderRaw();
}

function renderHeader() {
  const c = state.catalog;
  if (!c) return;
  const enabled = el('set-sysPromptEnabled');
  if (enabled) enabled.checked = c.enabled !== false;
  const variant = el('set-sysPromptVariant');
  if (variant) variant.value = c.variant || 'auto';
  const help = el('set-sysPromptVariantHelp');
  if (help) {
    let text = VARIANT_HELP[c.variant] || VARIANT_HELP.auto;
    if ((c.variant || 'auto') === 'auto') text += ' Now: ' + (c.resolved_variant || 'full') + '.';
    help.textContent = text;
  }
  const off = el('set-sysPromptOffNote');
  if (off) off.hidden = c.enabled !== false;
}

function renderBanner() {
  const banner = el('set-sysPromptBanner');
  if (!banner) return;
  const n = updatesPending();
  banner.hidden = n === 0;
  banner.textContent = '';
  if (!n) return;
  banner.appendChild(make('span', '', 'The default changed for ' + n + ' section' + (n === 1 ? '' : 's') +
    ' you customised.'));
  banner.appendChild(button('Review', 'admin-btn-sm', () => {
    const c = state.catalog;
    const first = c.sections.find(s => s.update_available);
    c.sections.filter(s => s.update_available).forEach(s => state.open.add(s.id));
    const adv = el('set-sysPromptAdvanced');
    if (adv) adv.open = true;
    if (!first && c.raw_override && c.raw_override.update_available) {
      if (adv) adv.scrollIntoView({ block: 'nearest' });
      return;
    }
    renderSections();
    const head = document.querySelector(rowSel(first.id) + ' .sp-row-head');
    if (head) { head.scrollIntoView({ block: 'nearest' }); head.focus(); }
  }));
}

function renderProposals() {
  const box = el('set-sysPromptProposals');
  if (!box) return;
  box.textContent = '';
  const items = state.proposals || [];
  box.hidden = items.length === 0;
  if (!items.length) return;
  box.appendChild(make('div', 'settings-label', 'Suggested edits (' + items.length + ')'));
  items.forEach(p => {
    const s = sectionById(p.section_id);
    const row = make('div', 'sp-proposal');
    const head = make('div', 'sp-proposal-head');
    head.appendChild(make('strong', '', s ? s.title : p.section_id));
    const when = p.created ? fmtDateTime(p.created * 1000) : '';
    head.appendChild(make('span', 'admin-toggle-sub', 'from ' + (p.source || 'admin') + (when ? ' · ' + when : '')));
    row.appendChild(head);
    if (p.reason) row.appendChild(make('div', 'admin-toggle-sub', p.reason));
    const diff = renderLineDiff(s ? currentTemplate(s) : '', p.text,
      { label: 'Changes this edit would make' });
    row.appendChild(diff);
    const truncated = diff.dataset.truncated === '1';
    if (truncated) {
      row.appendChild(make('div', 'sp-error', 'This change is too long to show in full, so it cannot be accepted here. ' +
        'Copy what you want into the section by hand, or dismiss it.'));
    }
    if (isSafety(s)) {
      row.appendChild(make('div', 'admin-toggle-sub sp-safety-note', 'Safety section: ' + safetyRisk(s)));
    }
    const btns = make('div', 'sp-btns');
    let busy = false;
    const setBusy = (on) => { busy = on; dismissBtn.disabled = on; acceptBtn.disabled = on || truncated; };
    const dismissBtn = button('Dismiss', 'admin-btn-sm', async () => {
      if (busy) return;
      setBusy(true);
      try {
        await apiJson(API + '/proposals/' + encodeURIComponent(p.id), { method: 'DELETE' });
        state.proposals = state.proposals.filter(x => x.id !== p.id);
        renderProposals();
        setMsg('Suggestion dismissed');
      } catch (e) { setBusy(false); setMsg(failText(e, 'dismiss the suggestion'), true); }
    });
    const acceptBtn = button('Accept', 'admin-btn-add', async () => {
      if (busy || truncated) return;
      if (isSafety(s)) {
        const ok = await uiModule.styledConfirm('"' + s.title + '" is a safety section. ' + safetyRisk(s) +
          ' Accept this edit only if you have read the whole change.',
          { title: 'Change a safety section', confirmText: 'Accept edit', danger: true });
        if (!ok) return;
      }
      setBusy(true);
      try {
        const catalog = await apiJson(API + '/proposals/' + encodeURIComponent(p.id) + '/accept', { body: {} });
        state.proposals = state.proposals.filter(x => x.id !== p.id);
        // Drop older draft so Save won't overwrite accepted text.
        delete state.drafts[p.section_id];
        delete state.errors[p.section_id];
        applyCatalog(catalog);
        setMsg('Suggestion applied to "' + (s ? s.title : p.section_id) + '"');
      } catch (e) { setBusy(false); setMsg(failText(e, 'apply the suggestion'), true); }
    }, truncated ? 'Too long to show in full; cannot be accepted here' : '');
    acceptBtn.disabled = truncated;
    btns.appendChild(dismissBtn);
    btns.appendChild(acceptBtn);
    row.appendChild(btns);
    box.appendChild(row);
  });
}

function chip(text, cls, title) {
  const c = make('span', 'sp-chip' + (cls ? ' ' + cls : ''), text);
  if (title) c.title = title;
  return c;
}

function renderSections() {
  const list = el('set-sysPromptSections');
  const c = state.catalog;
  if (!list || !c) return;
  const focusedId = document.activeElement && document.activeElement.closest &&
    document.activeElement.closest('.sp-row') ? document.activeElement.closest('.sp-row').dataset.section : null;
  const focusedHead = focusedId && document.activeElement.classList.contains('sp-row-head');
  list.textContent = '';
  const rawNote = el('set-sysPromptRawActive');
  if (rawNote) rawNote.hidden = !(c.raw_override && c.raw_override.active);
  c.sections.forEach(s => list.appendChild(renderRow(s)));
  if (focusedId && focusedHead) {
    const head = list.querySelector(rowSel(focusedId) + ' .sp-row-head');
    if (head) head.focus();
  }
}

function renderRow(s) {
  const open = state.open.has(s.id);
  const row = make('div', 'sp-row' + (s.available ? '' : ' sp-unavailable') + (s.mode === 'off' ? ' sp-off' : ''));
  row.dataset.section = s.id;

  const head = make('button', 'sp-row-head');
  head.type = 'button';
  head.setAttribute('aria-expanded', open ? 'true' : 'false');
  head.setAttribute('aria-controls', 'sp-body-' + s.id);
  head.innerHTML = CHEVRON;
  head.appendChild(make('span', 'sp-row-title', s.title));
  const chips = make('span', 'sp-row-chips');
  const modeLabel = s.mode === 'custom' ? 'Custom' : s.mode === 'off' ? 'Off' : 'Default';
  chips.appendChild(chip(modeLabel, 'sp-chip-' + s.mode));
  if (isSafety(s)) chips.appendChild(chip('Safety', 'sp-chip-safety', 'Keeps the agent from acting on instructions in outside content. Changes ask first.'));
  if (s.update_available) chips.appendChild(chip('New default', 'sp-chip-update', 'The built-in text changed since you customised this section'));
  if (s.dynamic) chips.appendChild(chip('Runtime', 'sp-chip-runtime', 'Filled in at runtime'));
  if (!s.available) chips.appendChild(chip('Not used here', 'sp-chip-off', 'Needs: ' + groupsText(s.requires)));
  head.appendChild(chips);
  head.appendChild(make('span', 'sp-row-tokens', s.tokens ? '~' + s.tokens + ' tok' : '—'));
  head.addEventListener('click', () => {
    if (state.open.has(s.id)) state.open.delete(s.id); else state.open.add(s.id);
    const nowOpen = state.open.has(s.id);
    head.setAttribute('aria-expanded', nowOpen ? 'true' : 'false');
    row.classList.toggle('sp-open', nowOpen);
    const body = row.querySelector('.sp-row-body');
    if (nowOpen && !body) row.appendChild(renderBody(s));
    else if (body) body.hidden = !nowOpen;
  });
  row.appendChild(head);
  if (open) {
    row.classList.add('sp-open');
    row.appendChild(renderBody(s));
  }
  return row;
}

function renderBody(s) {
  const body = make('div', 'sp-row-body');
  body.id = 'sp-body-' + s.id;
  const c = state.catalog;

  if (!s.available) {
    body.appendChild(make('div', 'admin-toggle-sub',
      'Not used here: this section needs ' + groupsText(s.requires) +
      ', which is not set up on this server. It still applies once that is enabled.'));
  }
  if (isSafety(s)) {
    body.appendChild(make('div', 'admin-toggle-sub sp-safety-note', 'Safety section. ' + safetyRisk(s)));
  }
  if (s.mode === 'off') {
    body.appendChild(make('div', 'admin-toggle-sub' + (isSafety(s) ? ' sp-error' : ''), 'Turned off: this section is left out of the agent manual.'));
  }
  if (isCompact() && s.mode !== 'custom' && s.default_compact_text === '') {
    body.appendChild(make('div', 'admin-toggle-sub',
      'Left out of the compact agent manual. The full text below is used with the Full length.'));
  }

  if (s.update_available) {
    const upd = make('div', 'sp-update');
    upd.appendChild(make('div', 'admin-toggle-sub',
      'The built-in default changed since you customised this section. What taking the new default would change ' +
      '(- your text, + the new default):'));
    const updDiff = renderLineDiff(s.text, s.default_text, { label: 'Your text to the new default' });
    upd.appendChild(updDiff);
    if (s.base_text && s.base_text !== s.default_text) {
      const d = make('details', 'sp-rendered');
      d.appendChild(make('summary', 'admin-toggle-sub', 'What changed in the default itself'));
      d.appendChild(renderLineDiff(s.base_text, s.default_text, { label: 'Old default to new default' }));
      upd.appendChild(d);
    }
    const btns = make('div', 'sp-btns');
    btns.appendChild(button('Keep mine', 'admin-btn-sm', () => saveSection(s, 'custom', s.text, 'Kept your text for "' + s.title + '"'),
      'Keep your text and stop flagging this update'));
    const takeBtn = button('Take new default', 'admin-btn-add', () => resetSection(s, false),
      'Replace your text with the new default');
    if (updDiff.dataset.truncated === '1') {
      takeBtn.disabled = true;
      takeBtn.title = 'The difference is too long to show in full; use "Revert to default" below after checking the text';
    }
    btns.appendChild(takeBtn);
    upd.appendChild(btns);
    body.appendChild(upd);
  }

  const template = currentTemplate(s);
  const ta = make('textarea', 'settings-select sp-textarea');
  ta.rows = clamp(template.split('\n').length + 1, 4, 16);
  ta.spellcheck = false;
  ta.maxLength = c.section_max_chars || 4000;
  ta.setAttribute('aria-label', s.title + ' text');
  ta.value = Object.prototype.hasOwnProperty.call(state.drafts, s.id) ? state.drafts[s.id] : template;
  body.appendChild(ta);

  const info = make('div', 'sp-row-info');
  const count = make('span', 'admin-toggle-sub');
  info.appendChild(count);
  const vars = variablesIn(ta.value);
  if (s.dynamic || vars.length) {
    const v = make('span', 'admin-toggle-sub sp-vars');
    v.appendChild(document.createTextNode(s.dynamic ? 'Filled at runtime from ' : 'Uses '));
    (vars.length ? vars : ['(none)']).forEach((name, i) => {
      if (i) v.appendChild(document.createTextNode(' '));
      v.appendChild(make('code', '', vars.length ? '{{' + name + '}}' : name));
    });
    info.appendChild(v);
  }
  body.appendChild(info);
  if (s.mode !== 'custom') {
    body.appendChild(make('div', 'admin-toggle-sub',
      'Saving an edit makes this section custom; custom text is used for both Full and Compact.'));
  }

  const err = make('div', 'sp-error');
  err.setAttribute('role', 'alert');
  err.textContent = state.errors[s.id] || '';
  body.appendChild(err);

  if (s.dynamic && s.effective_text) {
    const d = make('details', 'sp-rendered');
    d.appendChild(make('summary', 'admin-toggle-sub', 'What this becomes right now'));
    d.appendChild(make('pre', 'settings-select sp-pre', s.effective_text));
    body.appendChild(d);
  }

  const btns = make('div', 'sp-btns');
  const offBtn = button(s.mode === 'off' ? 'Turn on' : 'Turn off', 'admin-btn-sm', async () => {
    if (s.mode === 'off') { saveSection(s, 'default', null, '"' + s.title + '" turned on'); return; }
    if (isSafety(s)) {
      const ok = await uiModule.styledConfirm('Turn off "' + s.title + '"? ' + safetyRisk(s),
        { title: 'Turn off a safety section', confirmText: 'Turn off', danger: true });
      if (!ok) return;
    }
    saveSection(s, 'off', null, '"' + s.title + '" turned off');
  });
  btns.appendChild(offBtn);
  if (s.mode === 'custom') {
    btns.appendChild(button('Revert to default', 'admin-btn-sm', () => resetSection(s, true)));
  }
  const cancelBtn = button('Cancel', 'admin-btn-sm', () => {
    delete state.drafts[s.id];
    delete state.errors[s.id];
    ta.value = template;
    syncDirty();
    err.textContent = '';
  });
  const saveBtn = button('Save', 'admin-btn-add', async () => {
    const text = ta.value;
    if (!text.trim()) {
      err.textContent = 'The text is empty. Use "Turn off" to leave this section out.';
      return;
    }
    if (s.mode !== 'custom' && (text === s.default_text || text === defaultTemplate(s))) {
      delete state.drafts[s.id];
      syncDirty();
      return;
    }
    if (text === s.default_text) {
      saveSection(s, 'default', null, '"' + s.title + '" back to the default');
      return;
    }
    if (isSafety(s)) {
      const ok = await uiModule.styledConfirm('Save your own text for "' + s.title + '"? ' + safetyRisk(s) +
        ' Keep those rules in your version.', { title: 'Change a safety section', confirmText: 'Save', danger: true });
      if (!ok) return;
    }
    saveSection(s, 'custom', text, '"' + s.title + '" saved');
  });
  btns.appendChild(cancelBtn);
  btns.appendChild(saveBtn);
  body.appendChild(btns);

  function syncDirty() {
    const dirty = ta.value !== template;
    if (dirty) state.drafts[s.id] = ta.value; else delete state.drafts[s.id];
    saveBtn.disabled = !dirty;
    cancelBtn.disabled = !dirty;
    count.textContent = ta.value.length + ' / ' + ta.maxLength + ' chars' + (dirty ? ' · unsaved' : '');
  }
  ta.addEventListener('input', syncDirty);
  ta.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); if (!saveBtn.disabled) saveBtn.click(); }
  });
  syncDirty();
  return body;
}

async function saveSection(s, mode, text, okText) {
  try {
    const body = { mode };
    if (mode === 'custom') body.text = text;
    const catalog = await apiJson(API + '/sections/' + encodeURIComponent(s.id), { body });
    delete state.drafts[s.id];
    delete state.errors[s.id];
    applyCatalog(catalog);
    setMsg(okText);
  } catch (e) {
    state.errors[s.id] = failText(e, 'save this section');
    const row = document.querySelector(rowSel(s.id) + ' .sp-error');
    if (row) row.textContent = state.errors[s.id];
    setMsg(state.errors[s.id], true);
  }
}

async function resetSection(s, ask) {
  if (ask) {
    const ok = await uiModule.styledConfirm('Replace your text for "' + s.title + '" with the built-in default?',
      { title: 'Revert to default', confirmText: 'Revert', danger: true });
    if (!ok) return;
  }
  try {
    const catalog = await apiJson(API + '/sections/' + encodeURIComponent(s.id) + '/reset', { body: {} });
    delete state.drafts[s.id];
    delete state.errors[s.id];
    applyCatalog(catalog);
    setMsg('"' + s.title + '" uses the default');
  } catch (e) {
    setMsg(failText(e, 'reset this section'), true);
  }
}

function renderRaw() {
  const c = state.catalog;
  const ta = el('set-sysPromptRaw');
  if (!c || !ta) return;
  const raw = c.raw_override || {};
  const status = el('set-sysPromptRawStatus');
  if (status) {
    status.textContent = raw.active
      ? 'Active: ' + raw.chars + ' chars replace all sections.'
      : 'Not active: the sections above are used.';
  }
  const upd = el('set-sysPromptRawUpdate');
  if (upd) {
    upd.hidden = !raw.update_available;
    const text = el('set-sysPromptRawUpdateText');
    if (text) {
      text.textContent = 'The built-in agent manual changed since this override was saved. Compare with Preview, then mark it reviewed.';
    }
  }
  const adv = el('set-sysPromptAdvanced');
  if (adv && raw.active && !adv.dataset.autoOpened) { adv.open = true; adv.dataset.autoOpened = '1'; }
}


async function showPreview() {
  const panel = el('set-sysPromptPreviewPanel');
  const pre = el('set-sysPromptPreview');
  const stats = el('set-sysPromptPreviewStats');
  const ctx = el('set-sysPromptContext');
  if (!panel || !pre) return;
  panel.hidden = false;
  pre.textContent = 'Loading…';
  try {
    const info = await apiJson(API + '/preview?context=' + encodeURIComponent(ctx ? ctx.value : 'chat'));
    pre.textContent = info.text || '(Empty: every section is off.)';
    if (stats) {
      stats.textContent = info.chars + ' chars · ~' + info.approx_tokens + ' tokens (' +
        info.static_tokens + ' fixed + ' + info.dynamic_tokens + ' runtime) · ' + info.variant +
        (info.custom ? ' · full override' : '') +
        (info.enabled ? '' : ' · off: this is what it would send when on');
    }
  } catch (e) {
    pre.textContent = '';
    if (stats) stats.textContent = '';
    setMsg(failText(e, 'preview the agent manual'), true);
  }
}


async function exportConfig() {
  try {
    const data = await apiJson(API + '/export');
    const blob = new Blob([JSON.stringify(data, null, 2) + '\n'], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'outis-agent-manual.json';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    setMsg('Exported the agent manual settings');
  } catch (e) {
    setMsg(failText(e, 'export'), true);
  }
}

async function importFile(file) {
  let data;
  try {
    data = JSON.parse(await file.text());
  } catch (e) {
    setMsg('That file is not valid JSON.', true);
    return;
  }
  const ok = await uiModule.styledConfirm('Replace the current agent manual settings (sections, length, on/off and full override) with "' +
    file.name + '"?', { title: 'Import agent manual settings', confirmText: 'Import', danger: true });
  if (!ok) return;
  try {
    await apiJson(API + '/import', { body: data });
    invalidateSettings();
    state.drafts = {};
    state.errors = {};
    await loadRawText();
    await reloadAll();
    setMsg('Imported ' + file.name);
  } catch (e) {
    setMsg('Import failed, nothing changed: ' + failText(e, 'import'), true);
  }
}

async function resetAll() {
  const c = state.catalog;
  if (!c) return;
  const changed = c.sections.filter(s => s.mode !== 'default');
  const raw = c.raw_override && c.raw_override.active;
  if (!changed.length && !raw) { setMsg('Everything already uses the defaults'); return; }
  const parts = [];
  if (changed.length) parts.push(changed.length + ' customised or turned-off section' + (changed.length === 1 ? '' : 's'));
  if (raw) parts.push('the full override');
  const ok = await uiModule.styledConfirm('Reset ' + parts.join(' and ') + ' to the built-in defaults? Export first if you want a copy.',
    { title: 'Reset all', confirmText: 'Reset all', danger: true });
  if (!ok) return;
  try {
    for (const s of changed) {
      await apiJson(API + '/sections/' + encodeURIComponent(s.id) + '/reset', { body: {} });
    }
    if (raw) await saveSettings({ agent_system_prompt: '' });
    state.drafts = {};
    state.errors = {};
    await loadRawText();
    await reloadAll();
    setMsg('All sections use the defaults');
  } catch (e) {
    setMsg(failText(e, 'reset'), true);
    reloadAll().catch((err) => {
      console.warn('[prompt] sections not reloaded', err);
      setMsg(failText(e, 'reset') + ' The list could not refresh; reopen this page to see what changed.', true);
    });
  }
}


async function loadRawText() {
  try {
    const settings = await settingsSnapshot();
    state.rawText = (settings && typeof settings.agent_system_prompt === 'string') ? settings.agent_system_prompt : '';
  } catch (e) {
    state.rawText = '';
  }
  const ta = el('set-sysPromptRaw');
  if (ta) ta.value = state.rawText;
}

async function saveRaw(text) {
  const err = el('set-sysPromptRawError');
  if (err) err.textContent = '';
  try {
    const payload = { agent_system_prompt: text };
    if (text.trim() && state.catalog) payload.agent_system_prompt_base_version = state.catalog.version;
    await saveSettings(payload);
    state.rawText = text;
    await reloadAll();
    setMsg(text.trim() ? 'Full override saved: it replaces all sections' : 'Full override cleared: using the sections');
  } catch (e) {
    const t = failText(e, 'save the override');
    if (err) err.textContent = t;
    setMsg(t, true);
  }
}


function initProfile() {
  const btn = el('set-userProfileOpen');
  if (!btn || btn.dataset.spBound) return;
  btn.dataset.spBound = '1';
  btn.addEventListener('click', async () => {
    const mod = await import('./index.js?v=20261027b9');
    mod.default.open('memory');
  });
}


function bindOnce() {
  const card = el('set-sysPromptCard');
  if (!card || card.dataset.spBound) return;
  card.dataset.spBound = '1';

  const enabled = el('set-sysPromptEnabled');
  if (enabled) enabled.addEventListener('change', async () => {
    try {
      await saveSettings({ agent_system_prompt_enabled: !!enabled.checked });
      if (state.catalog) state.catalog.enabled = !!enabled.checked;
      renderHeader();
      setMsg(enabled.checked ? 'Agent manual on' : 'Agent manual off: the agent gets the short tool rules only');
    } catch (e) {
      enabled.checked = !enabled.checked;
      setMsg(failText(e, 'change this'), true);
    }
  });

  const variant = el('set-sysPromptVariant');
  if (variant) variant.addEventListener('change', async () => {
    try {
      await saveSettings({ agent_prompt_variant: variant.value });
      await reloadAll();
      setMsg('Agent manual length: ' + variant.options[variant.selectedIndex].text);
    } catch (e) {
      setMsg(failText(e, 'change the length'), true);
    }
  });

  const previewBtn = el('set-sysPromptPreviewBtn');
  if (previewBtn) previewBtn.addEventListener('click', showPreview);
  const ctx = el('set-sysPromptContext');
  if (ctx) ctx.addEventListener('change', () => { if (!el('set-sysPromptPreviewPanel').hidden) showPreview(); });
  const closeBtn = el('set-sysPromptPreviewClose');
  if (closeBtn) closeBtn.addEventListener('click', () => {
    el('set-sysPromptPreviewPanel').hidden = true;
    if (previewBtn) previewBtn.focus();
  });

  const exportBtn = el('set-sysPromptExport');
  if (exportBtn) exportBtn.addEventListener('click', exportConfig);
  const importBtn = el('set-sysPromptImport');
  const importInput = el('set-sysPromptImportFile');
  if (importBtn && importInput) {
    importBtn.addEventListener('click', () => importInput.click());
    importInput.addEventListener('change', () => {
      const f = importInput.files && importInput.files[0];
      importInput.value = '';
      if (f) importFile(f);
    });
  }
  const resetBtn = el('set-sysPromptResetAll');
  if (resetBtn) resetBtn.addEventListener('click', resetAll);

  const raw = el('set-sysPromptRaw');
  const rawSave = el('set-sysPromptRawSave');
  const rawClear = el('set-sysPromptRawClear');
  const rawStart = el('set-sysPromptRawStart');
  const rawReviewed = el('set-sysPromptRawReviewed');
  if (rawSave && raw) rawSave.addEventListener('click', () => saveRaw(raw.value.slice(0, 20000)));
  if (raw) raw.addEventListener('input', () => { const e = el('set-sysPromptRawError'); if (e) e.textContent = ''; });
  if (rawClear && raw) rawClear.addEventListener('click', async () => {
    const ok = await uiModule.styledConfirm('Remove the full override and go back to the sections?',
      { title: 'Clear override', confirmText: 'Clear', danger: true });
    if (!ok) return;
    raw.value = '';
    saveRaw('');
  });
  if (rawStart && raw) rawStart.addEventListener('click', async () => {
    if (raw.value.trim()) {
      const ok = await uiModule.styledConfirm('Replace the text in the box with the built-in default agent manual? Nothing is saved until you press Save.',
        { title: 'Start from default', confirmText: 'Replace' });
      if (!ok) return;
    }
    if (!state.defaultPrompt) await refreshTotals();
    raw.value = state.defaultPrompt || '';
    raw.focus();
  });
  if (rawReviewed) rawReviewed.addEventListener('click', async () => {
    try {
      await saveSettings({ agent_system_prompt_base_version: state.catalog ? state.catalog.version : 0 });
      await reloadAll();
      setMsg('Override marked as reviewed');
    } catch (e) {
      setMsg(failText(e, 'update the override'), true);
    }
  });
}

export async function initPromptSections() {
  const card = el('set-sysPromptCard');
  if (!card) return;
  whenPageShown(card, () => _initPromptSections(card), 'prompt-sections');
}

async function _initPromptSections(card) {
  bindOnce();
  initProfile();
  const admin = el('set-sysPromptAdmin');
  const enabledWrap = el('set-sysPromptEnabledWrap');
  const denied = el('set-sysPromptDenied');
  try {
    await Promise.all([loadCatalog(), loadProposals(), loadRawText()]);
  } catch (e) {
    if (admin) admin.hidden = true;
    if (enabledWrap) enabledWrap.hidden = true;
    if (denied) {
      denied.hidden = false;
      if (e.status === 403) denied.textContent = 'Only an admin can change the agent manual. Edit your profile on the Memory page.';
      else renderError(denied, { text: 'The agent manual sections could not be loaded.', error: e, onRetry: () => _initPromptSections(card) });
    }
    return;
  }
  if (admin) admin.hidden = false;
  if (enabledWrap) enabledWrap.hidden = false;
  if (denied) denied.hidden = true;
  renderAll();
  refreshTotals();
}
