/** two-pane skill editor over Skills library. Public: openSkillEditor({ name } | { template } | { draft }),
 * closeSkillEditor(). Fires `outis:skills-changed` after every write; `draft` saves go to its chat card. */

import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { makeWindowDraggable } from '../ui/window/drag.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { raise as raiseWindow } from '../ui/window/toolWindowZOrder.js';
import { renderEmpty, errorHtml, errorText, loadingHtml } from '../ui/widgets/panelStates.js';
import { diffRowsHtml } from '../ui/widgets/lineDiff.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { ApiError, apiJson, detailText } from '../ui/boot/http.js';

const API = window.location.origin;
const LINT_DELAY = 450;
const ICONS = {
  skill: 'graduation-cap',
  x: 'x',
  plus: 'plus',
  search: 'search',
  pin: 'pin',
  archive: 'archive',
  restore: 'archive-restore',
  trash: 'trash-2',
  save: 'save',
  check: 'check',
  error: 'circle-alert',
  warning: 'triangle-alert',
  info: 'info',
  play: 'play',
  shield: 'shield-check',
};

function icon(name, size = 13) {
  return drawIcon(ICONS[name] || name, { size });
}

const S = {
  skills: [],
  q: '',
  archived: false,
  current: null,
  mode: 'form',
  tab: 'checks',  // preview | injected | checks
  draft: null,
  dirty: false,
  templates: [],
  stale: false,
  similar: [],
  draftCard: null,
  assist: { refs: [], turns: [], proposal: null, busy: false, options: null },
  history: null,
};
let _lintTimer = null;
let _lintSeq = 0;
let _modeSeq = 0;
let _busyCount = 0;
let _escUnreg = null;
let _opener = null;
let _similarSeq = 0;
let _similarTimer = null;
let _lastSaveErr = null;

function $(sel) { return document.querySelector(`#skill-editor-modal ${sel}`); }

function request(path, { body, ...opts } = {}) {
  return apiJson(`${API}/api/skills${path}`, { ...opts, body: body || undefined });
}

function changed() {
  try { window.dispatchEvent(new CustomEvent('outis:skills-changed')); } catch (_) {}
}


export function isSkillEditorOpen() { return !!document.getElementById('skill-editor-modal'); }

export async function openSkillEditor(opts = {}) {
  let modal = document.getElementById('skill-editor-modal');
  if (!modal) {
    const active = document.activeElement;
    _opener = active && active !== document.body ? active : null;
    modal = _build();
    document.body.appendChild(modal);
    _escUnreg = registerEscapeLayer(() => { _escUnreg = null; closeSkillEditor(); },
      () => isSkillEditorOpen());
  }
  raiseWindow(modal);
  await Promise.all([_loadList(), _loadTemplates()]);
  S.draftCard = null;
  if (opts.draft && opts.draft.draftId) {
    const d = opts.draft;
    if (d.name && S.skills.some(s => s.name === d.name)) await _select(d.name, { force: true });
    else await _newSkill('blank', { force: true });
    S.draftCard = { draftId: String(d.draftId), sessionId: String(d.sessionId || ''), digest: String(d.digest || ''),
      initial: String(d.markdown || '') };
    $('#skill-editor-markdown').value = String(d.markdown || '');
    await _setMode('markdown', { skipConvert: true });
    S.dirty = true;
    _renderActions();
    await _lintNow();
    _focusFirst();
    return;
  }
  if (opts.name) {
    if (!S.skills.some(s => s.name === opts.name)) {
      await closeSkillEditor({ force: true });
      throw new Error(`Skill "${opts.name}" is not editable in the skill editor`);
    }
    await _select(opts.name, { force: true });
    _focusFirst();
  } else {
    await _newSkill(opts.template || 'blank', { force: true });
  }
}

function _focusFirst() {
  const el = S.mode === 'markdown'
    ? $('#skill-editor-markdown')
    : document.querySelector('#skill-editor-form [data-field]:not([readonly]):not([type="hidden"])');
  el?.focus({ preventScroll: true });
}

function _trapTab(e) {
  if (e.key !== 'Tab') return;
  const content = document.querySelector('#skill-editor-modal .modal-content');
  if (!content) return;
  const items = [...content.querySelectorAll(
    'button, input, textarea, select, summary, [tabindex]:not([tabindex="-1"])')]
    .filter(el => !el.disabled && el.type !== 'hidden' && el.offsetParent !== null);
  if (!items.length) return;
  const first = items[0];
  const last = items[items.length - 1];
  if (!content.contains(document.activeElement)) { e.preventDefault(); first.focus(); return; }
  if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
  else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
}

export async function closeSkillEditor({ force = false } = {}) {
  if (!force && !(await _flushPending())) {
    if (!_escUnreg && isSkillEditorOpen()) {
      _escUnreg = registerEscapeLayer(() => { _escUnreg = null; closeSkillEditor(); },
        () => isSkillEditorOpen());
    }
    return;
  }
  clearTimeout(_lintTimer);
  if (_escUnreg) { _escUnreg(); _escUnreg = null; }
  document.getElementById('skill-editor-modal')?.remove();
  S.current = null; S.draft = null; S.dirty = false;
  _busyCount = 0;
  const opener = _opener;
  _opener = null;
  if (opener && opener.isConnected && typeof opener.focus === 'function') {
    try { opener.focus({ preventScroll: true }); } catch (_) {}
  }
}

async function _flushPending() {
  if (!S.dirty) return true;
  if (S.draftCard && S.mode === 'markdown' && $('#skill-editor-markdown')?.value === S.draftCard.initial) return true;
  if (_lintTimer) { clearTimeout(_lintTimer); _lintTimer = null; await _lintNow(); }
  const ok = await _save();
  if (!ok) uiModule.showToast(errorText(_lastSaveErr, 'Skill not saved: fix the checks first'), { kind: 'error' });
  return ok;
}

function _build() {
  const modal = document.createElement('div');
  modal.className = 'modal';
  modal.id = 'skill-editor-modal';
  modal.dataset.windowChrome = 'dialog';
  modal.innerHTML = `
    <div class="modal-content skill-editor-content" role="dialog" aria-modal="true" aria-labelledby="skill-editor-title">
      <div class="modal-header">
        <h4 id="skill-editor-title">${icon('skill', 14)}<span>Skill editor</span></h4>
        <button type="button" class="close-btn" id="skill-editor-close" title="Close" aria-label="Close skill editor">${icon('x', 14)}</button>
      </div>
      <div class="skill-editor-layout">
        <nav class="skill-editor-list" aria-label="Skills">
          <div class="skill-editor-list-tools">
            <label class="skill-editor-search">${icon('search', 12)}<input id="skill-editor-search" type="search" placeholder="Search" aria-label="Search skills"></label>
            <button type="button" class="memory-toolbar-btn" id="skill-editor-new" title="New skill from a template">${icon('plus', 11)}<span>New</span></button>
          </div>
          <div class="skill-editor-templates" id="skill-editor-templates" hidden></div>
          <label class="skill-editor-archived"><input type="checkbox" id="skill-editor-archived"> Archived</label>
          <label class="skill-editor-archived" title="Skills the agent wrote that haven't been used for a while"><input type="checkbox" id="skill-editor-stale"> Unused</label>
          <div class="skill-editor-items" id="skill-editor-items" role="listbox" aria-label="Skills"></div>
        </nav>
        <section class="skill-editor-main">
          <div class="skill-editor-bar">
            <div class="skill-editor-modes" role="tablist" aria-label="Edit as">
              <button type="button" role="tab" data-mode="form" class="skill-editor-mode active">Form</button>
              <button type="button" role="tab" data-mode="markdown" class="skill-editor-mode">Markdown</button>
            </div>
            <span class="skill-editor-status" id="skill-editor-status"></span>
            <span class="skill-editor-spacer"></span>
            <button type="button" class="memory-toolbar-btn" id="skill-editor-pin" title="Pinned skills sort first and are never binned by the audit">${icon('pin', 11)}<span>Pin</span></button>
            <button type="button" class="memory-toolbar-btn" id="skill-editor-trust" hidden>${icon('shield', 11)}<span>Mark trusted</span></button>
            <button type="button" class="memory-toolbar-btn" id="skill-editor-archive">${icon('archive', 11)}<span>Archive</span></button>
            <button type="button" class="memory-toolbar-btn danger" id="skill-editor-delete" hidden>${icon('trash', 11)}<span>Delete forever</span></button>
            <button type="button" class="memory-toolbar-btn" id="skill-editor-publish"></button>
            <button type="button" class="confirm-btn confirm-btn-primary skill-editor-save" id="skill-editor-save">${icon('save', 11)}<span>Save</span></button>
          </div>
          <div class="skill-editor-error" id="skill-editor-error" role="alert" hidden></div>
          <div class="skill-editor-similar" id="skill-editor-similar" aria-live="polite" hidden></div>
          <div class="skill-editor-merge" id="skill-editor-merge" hidden></div>
          <div class="skill-editor-form" id="skill-editor-form">
            <input type="hidden" data-field="version">
            <label class="skill-editor-field"><span class="skill-editor-label">Name</span>
              <input class="skill-editor-input" data-field="name" id="skill-editor-name" maxlength="80" autocomplete="off">
              <span class="skill-editor-hint" id="skill-editor-name-hint"></span></label>
            <label class="skill-editor-field"><span class="skill-editor-label">Description <span class="skill-editor-counter" id="skill-editor-desc-count"></span></span>
              <input class="skill-editor-input" data-field="description" maxlength="200" autocomplete="off">
              <span class="skill-editor-hint" id="skill-editor-index-line"></span></label>
            <div class="skill-editor-row">
              <label class="skill-editor-field"><span class="skill-editor-label">Category</span>
                <input class="skill-editor-input" data-field="category" maxlength="40" list="skill-editor-categories" autocomplete="off">
                <datalist id="skill-editor-categories"></datalist></label>
              <label class="skill-editor-field"><span class="skill-editor-label">Tags (comma-separated)</span>
                <input class="skill-editor-input" data-field="tags" autocomplete="off"></label>
            </div>
            <label class="skill-editor-field"><span class="skill-editor-label">When to use</span>
              <textarea class="skill-editor-input" data-field="when_to_use" rows="2" placeholder="What the user asks, or the situation that calls for this skill"></textarea></label>
            <label class="skill-editor-field"><span class="skill-editor-label">Procedure (one step per line)</span>
              <textarea class="skill-editor-input" data-field="procedure" rows="6"></textarea></label>
            <label class="skill-editor-field"><span class="skill-editor-label">Pitfalls (one per line)</span>
              <textarea class="skill-editor-input" data-field="pitfalls" rows="2"></textarea></label>
            <label class="skill-editor-field"><span class="skill-editor-label">Verification (one per line): how to tell it worked</span>
              <textarea class="skill-editor-input" data-field="verification" rows="2"></textarea></label>
            <details class="skill-editor-advanced">
              <summary>Advanced</summary>
              <label class="skill-editor-field"><span class="skill-editor-label">Requires tools (comma-separated)</span>
                <input class="skill-editor-input" data-field="requires_toolsets" autocomplete="off"></label>
              <label class="skill-editor-field"><span class="skill-editor-label">Requires any of these tools</span>
                <input class="skill-editor-input" data-field="requires_any_toolsets" autocomplete="off"></label>
              <label class="skill-editor-field"><span class="skill-editor-label">Fallback when these tools are on</span>
                <input class="skill-editor-input" data-field="fallback_for_toolsets" autocomplete="off"></label>
              <label class="skill-editor-field"><span class="skill-editor-label">Platforms</span>
                <input class="skill-editor-input" data-field="platforms" autocomplete="off"></label>
              <label class="skill-editor-field"><span class="skill-editor-label">Extra notes (kept above the sections)</span>
                <textarea class="skill-editor-input" data-field="body_extra" rows="3"></textarea></label>
            </details>
          </div>
          <textarea class="skill-editor-input skill-editor-markdown" id="skill-editor-markdown" spellcheck="false" hidden aria-label="Skill page"></textarea>
        </section>
        <aside class="skill-editor-side" aria-label="Checks and preview">
          <div class="skill-editor-tabs" role="tablist">
            <button type="button" role="tab" data-tab="checks" class="skill-editor-tab active">Checks <span id="skill-editor-check-count"></span></button>
            <button type="button" role="tab" data-tab="preview" class="skill-editor-tab">Preview</button>
            <button type="button" role="tab" data-tab="injected" class="skill-editor-tab" title="What a chat gets from this skill">In chat</button>
            <button type="button" role="tab" data-tab="assist" class="skill-editor-tab" title="Ask the model to change this skill; accept its changes one by one">Assist</button>
            <button type="button" role="tab" data-tab="history" class="skill-editor-tab" title="Earlier versions of this skill: see what changed, restore one">History</button>
          </div>
          <div class="skill-editor-panel" data-panel="checks" id="skill-editor-checks"></div>
          <div class="skill-editor-panel" data-panel="preview" hidden>
            <p class="skill-editor-hint">The skill page as the agent reads it (<code>manage_skills view</code>).</p>
            <pre class="skill-editor-pre" id="skill-editor-preview"></pre>
          </div>
          <div class="skill-editor-panel" data-panel="injected" hidden>
            <p class="skill-editor-hint">Its line in the skills index:</p>
            <pre class="skill-editor-pre" id="skill-editor-index"></pre>
            <p class="skill-editor-hint">Its how-to line when the request matches its When to use (the body loads only when the agent opens it):</p>
            <pre class="skill-editor-pre" id="skill-editor-injected"></pre>
            <p class="skill-editor-hint">The block a chat gets when the client activates the skill:</p>
            <pre class="skill-editor-pre" id="skill-editor-activated"></pre>
          </div>
          <div class="skill-editor-panel" data-panel="assist" hidden>
            <p class="skill-editor-hint">Say what to change. The model proposes edits to the Markdown; accept or reject each one. Accepted edits are like typing: Ctrl+Z undoes them, Save keeps them.</p>
            <div class="skill-editor-assist-row">
              <select class="skill-editor-input" id="skill-editor-assist-pick" aria-label="Reference to compare with"></select>
              <button type="button" class="memory-toolbar-btn" id="skill-editor-assist-add" title="Give the model this skill or tool description as reference">${icon('plus', 11)}<span>Reference</span></button>
            </div>
            <div class="skill-editor-assist-refs" id="skill-editor-assist-refs"></div>
            <div class="skill-editor-assist-log" id="skill-editor-assist-log" aria-live="polite"></div>
            <form class="skill-editor-assist-row" id="skill-editor-assist-form" autocomplete="off">
              <textarea class="skill-editor-input" id="skill-editor-assist-input" rows="2" maxlength="2000" placeholder="Tighten this, add a pitfall, match the referenced tool" aria-label="What to change"></textarea>
              <button type="submit" class="memory-toolbar-btn" id="skill-editor-assist-send">${icon('play', 11)}<span>Ask</span></button>
            </form>
            <div id="skill-editor-assist-proposal"></div>
          </div>
          <div class="skill-editor-panel" data-panel="history" hidden>
            <p class="skill-editor-hint">Every change to this skill, newest first. Pick a version to see what Restore would change. A restored text from outside stays from outside unless you had marked exactly that text trusted.</p>
            <div id="skill-editor-history-list" role="listbox" aria-label="Versions"></div>
            <div id="skill-editor-history-view" aria-live="polite"></div>
          </div>
          <form class="skill-editor-try" id="skill-editor-try" autocomplete="off">
            <span class="skill-editor-label">Try a query</span>
            <div class="skill-editor-try-row">
              <input class="skill-editor-input" id="skill-editor-try-input" maxlength="4000" placeholder="A message a user might send" aria-label="Sample message">
              <button type="submit" class="memory-toolbar-btn">${icon('play', 11)}<span>Try</span></button>
            </div>
            <div class="skill-editor-try-result" id="skill-editor-try-result" aria-live="polite"></div>
          </form>
        </aside>
      </div>
    </div>`;
  _wire(modal);
  const content = modal.querySelector('.modal-content');
  const header = modal.querySelector('.modal-header');
  if (content && header) makeWindowDraggable(modal, { content, header });
  return modal;
}

function _wire(modal) {
  modal.querySelector('#skill-editor-close').addEventListener('click', () => closeSkillEditor());
  modal.addEventListener('mousedown', (e) => { if (e.target === modal) closeSkillEditor(); });
  modal.addEventListener('keydown', _trapTab);
  modal.querySelector('#skill-editor-search').addEventListener('input', (e) => { S.q = e.target.value.trim().toLowerCase(); _renderList(); });
  modal.querySelector('#skill-editor-archived').addEventListener('change', (e) => { S.archived = e.target.checked; _renderList(); });
  modal.querySelector('#skill-editor-stale').addEventListener('change', (e) => { S.stale = e.target.checked; _renderList(); });
  modal.querySelector('#skill-editor-similar').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-similar-action]');
    if (!btn) return;
    if (btn.dataset.similarAction === 'open') _select(btn.dataset.name);
    else _openMerge(btn.dataset.name);
  });
  modal.querySelector('#skill-editor-merge').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-merge-action]');
    if (!btn) return;
    if (btn.dataset.mergeAction === 'cancel') _closeMerge();
    else _doMerge();
  });
  modal.querySelector('#skill-editor-new').addEventListener('click', () => {
    const box = $('#skill-editor-templates');
    if (box.hidden) _renderTemplates();
    box.hidden = !box.hidden;
  });
  modal.querySelector('#skill-editor-templates').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-template]');
    if (!btn) return;
    $('#skill-editor-templates').hidden = true;
    if (btn.dataset.template === '__chat') _newFromChat();
    else _newSkill(btn.dataset.template);
  });
  modal.querySelector('#skill-editor-items').addEventListener('click', (e) => {
    const row = e.target.closest('[data-name]');
    if (row) _select(row.dataset.name);
  });
  modal.querySelectorAll('.skill-editor-mode').forEach(btn => btn.addEventListener('click', () => _setMode(btn.dataset.mode)));
  modal.querySelectorAll('.skill-editor-tab').forEach(btn => btn.addEventListener('click', () => _setTab(btn.dataset.tab)));
  const onEdit = () => { S.dirty = true; _scheduleLint(); };
  modal.querySelector('#skill-editor-form').addEventListener('input', onEdit);
  modal.querySelector('#skill-editor-markdown').addEventListener('input', onEdit);
  modal.querySelector('#skill-editor-markdown').addEventListener('input', () => _assistReconcile());
  modal.querySelector('#skill-editor-save').addEventListener('click', _save);
  modal.querySelector('#skill-editor-publish').addEventListener('click', _togglePublish);
  modal.querySelector('#skill-editor-pin').addEventListener('click', _togglePin);
  modal.querySelector('#skill-editor-trust').addEventListener('click', () => _toggleTrust());
  modal.querySelector('#skill-editor-archive').addEventListener('click', _toggleArchive);
  modal.querySelector('#skill-editor-delete').addEventListener('click', _deleteForever);
  modal.querySelector('#skill-editor-checks').addEventListener('click', (e) => {
    const row = e.target.closest('[data-field]');
    if (row && row.dataset.field) _focusField(row.dataset.field);
  });
  modal.querySelector('#skill-editor-try').addEventListener('submit', (e) => { e.preventDefault(); _try(); });
  modal.querySelector('#skill-editor-assist-form').addEventListener('submit', (e) => { e.preventDefault(); _assistAsk(); });
  modal.querySelector('#skill-editor-assist-input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); _assistAsk(); }
  });
  modal.querySelector('#skill-editor-assist-add').addEventListener('click', _assistAddRef);
  modal.querySelector('#skill-editor-assist-refs').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-ref-remove]');
    if (!btn) return;
    S.assist.refs.splice(Number(btn.dataset.refRemove), 1);
    _renderAssist();
  });
  modal.querySelector('#skill-editor-history-list').addEventListener('click', (e) => {
    const row = e.target.closest('[data-version]');
    if (row) _historyShow(Number(row.dataset.version));
  });
  modal.querySelector('#skill-editor-history-view').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-history-restore]');
    if (btn) _historyRestore(Number(btn.dataset.historyRestore));
  });
  modal.querySelector('#skill-editor-assist-proposal').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-hunk-action]');
    if (!btn) return;
    const action = btn.dataset.hunkAction;
    if (action === 'accept-all' || action === 'reject-all') _assistResolveAll(action === 'accept-all');
    else _assistResolve(Number(btn.dataset.hunk), action === 'accept');
  });
}


async function _loadList() {
  try {
    const data = await request('');
    S.skills = (data.skills || []).filter(s => !(s.source === 'builtin' && !s.owner));
  } catch (e) {
    S.skills = [];
    _showError(e.message);
  }
  const cats = new Set(['general', ...S.skills.map(s => s.category || 'general')]);
  const dl = $('#skill-editor-categories');
  if (dl) dl.innerHTML = [...cats].sort().map(c => `<option value="${esc(c)}"></option>`).join('');
  _renderList();
}

async function _loadTemplates() {
  if (S.templates.length) return _renderTemplates();
  try { S.templates = (await request('/templates')).templates || []; } catch (_) { S.templates = []; }
  _renderTemplates();
}

function _renderTemplates() {
  const box = $('#skill-editor-templates');
  if (!box) return;
  const chat = _currentSessionId()
    ? `<button type="button" class="skill-editor-template" data-template="__chat" title="Draft a skill from the open chat (you review it before saving)">From this chat</button>`
    : '';
  box.innerHTML = chat + S.templates.map(t =>
    `<button type="button" class="skill-editor-template" data-template="${esc(t.id)}">${esc(t.label)}</button>`).join('');
}

function _renderList() {
  const box = $('#skill-editor-items');
  if (!box) return;
  const rows = S.skills
    .filter(s => (s.status === 'binned') === S.archived)
    .filter(s => !S.stale || s.stale)
    .filter(s => !S.q || `${s.name} ${s.description || ''} ${(s.tags || []).join(' ')}`.toLowerCase().includes(S.q))
    .sort((a, b) => (Number(!!b.pinned) - Number(!!a.pinned)) || String(a.name).localeCompare(String(b.name)));
  if (!rows.length) {
    renderEmpty(box, { text: S.q ? 'No skills match.' : S.stale ? 'No unused agent skills.' : S.archived ? 'No archived skills.' : 'No skills yet.', compact: true });
    return;
  }
  const current = S.current && S.current.name;
  box.innerHTML = rows.map(s => `
    <button type="button" role="option" class="skill-editor-item${s.name === current ? ' active' : ''}" data-name="${esc(s.name)}" aria-selected="${s.name === current}">
      <span class="skill-editor-item-name">${s.pinned ? `<span class="skill-editor-pinmark" title="Pinned">${icon('pin', 10)}</span>` : ''}${esc(s.name)}</span>
      <span class="skill-editor-item-status">${_originChip(s)}${s.stale ? `<span class="skill-editor-stale" title="Written by the agent, not used for ${esc(s.stale_days)} days">unused</span> ` : ''}${esc(_statusLabel(s.status))}</span>
    </button>`).join('');
}

function _originChip(s) {
  if (!s) return '';
  if (s.user_trusted) return '<span class="skill-editor-origin trusted" title="You marked this skill trusted. Any change to its text drops the mark.">trusted by you</span> ';
  if (s.from_outside) return '<span class="skill-editor-origin" title="Imported, or written by a run that had read outside content: reading it is treated as reading outside content">from outside</span> ';
  return '';
}

function _statusLabel(status) {
  if (status === 'published') return 'published';
  if (status === 'binned') return 'archived';
  return 'draft';
}


async function _select(name, { force = false } = {}) {
  if (!force && S.current && S.current.name === name) return;
  if (!force && !(await _flushPending())) return;
  const stored = S.skills.find(s => s.name === name);
  if (!stored) { _showError(`Skill "${name}" not found`); return; }
  if (stored.status === 'binned' && !S.archived) {
    S.archived = true;
    const cb = $('#skill-editor-archived');
    if (cb) cb.checked = true;
  }
  S.current = stored;
  S.dirty = false;
  S.draftCard = null;
  _assistReset();
  _closeMerge();
  _fillForm(stored);
  $('#skill-editor-markdown').value = '';
  _setMode('form', { skipConvert: true });
  _renderList();
  _renderActions();
  _showError('');
  if (S.tab === 'history') _historyLoad();
  await _lintNow();
}

function _newSkill(templateId, { force = false } = {}) {
  const go = async () => {
    if (!force && !(await _flushPending())) return;
    const tpl = S.templates.find(t => t.id === templateId) || S.templates[0];
    S.current = null;
    S.dirty = false;
    S.draftCard = null;
    _assistReset();
    _closeMerge();
    _fillForm(tpl ? tpl.skill : { name: '', description: '', category: 'general' });
    _setMode('form', { skipConvert: true });
    _renderList();
    _renderActions();
    _showError('');
    if (S.tab === 'history') _historyLoad();
    await _lintNow();
    $('#skill-editor-name')?.focus({ preventScroll: true });
  };
  return go();
}


const LIST_FIELDS = new Set(['procedure', 'pitfalls', 'verification']);
const COMMA_FIELDS = new Set(['tags', 'requires_toolsets', 'requires_any_toolsets', 'fallback_for_toolsets', 'platforms']);

function _fillForm(skill) {
  document.querySelectorAll('#skill-editor-form [data-field]').forEach(el => {
    const key = el.dataset.field;
    const value = skill ? skill[key] : '';
    if (LIST_FIELDS.has(key)) el.value = (value || []).join('\n');
    else if (COMMA_FIELDS.has(key)) el.value = (value || []).join(', ');
    else el.value = value ?? '';
  });
  const name = $('#skill-editor-name');
  if (name) {
    name.readOnly = !!S.current;
    $('#skill-editor-name-hint').textContent = S.current ? 'An existing skill keeps its name.' : '';
  }
}

function _formFields() {
  const out = {};
  document.querySelectorAll('#skill-editor-form [data-field]').forEach(el => {
    const key = el.dataset.field;
    if (LIST_FIELDS.has(key)) out[key] = el.value.split('\n').map(s => s.replace(/^\s*(?:[-*]|\d+[.)])\s+/, '').trim()).filter(Boolean);
    else if (COMMA_FIELDS.has(key)) out[key] = el.value.split(',').map(s => s.trim()).filter(Boolean);
    else if (key === 'version') { if (el.value.trim()) out.version = el.value.trim(); }
    else out[key] = el.value;
  });
  return out;
}

function _draftBody() {
  const body = S.mode === 'markdown'
    ? { markdown: $('#skill-editor-markdown').value }
    : { skill: _formFields() };
  if (S.current) body.name = S.current.name;
  return body;
}

function _setBusy(on) {
  _busyCount = Math.max(0, _busyCount + (on ? 1 : -1));
  const busy = _busyCount > 0;
  const modal = document.getElementById('skill-editor-modal');
  if (!modal) return;
  modal.querySelector('.skill-editor-main')?.setAttribute('aria-busy', String(busy));
  modal.querySelectorAll('#skill-editor-form [data-field], #skill-editor-markdown').forEach(el => {
    if (el.type === 'hidden') return;
    el.readOnly = busy || (el.dataset.field === 'name' && !!S.current);
  });
}

async function _setMode(mode, { skipConvert = false } = {}) {
  if (mode !== 'form' && mode !== 'markdown') return;
  const seq = ++_modeSeq;
  const from = S.mode;
  if (!skipConvert && from !== mode) {
    _setBusy(true);
    try {
      const bundle = await request('/lint', { method: 'POST', body: _draftBody() });
      if (seq !== _modeSeq) return;
      if (mode === 'markdown') $('#skill-editor-markdown').value = bundle.markdown || '';
      else _fillForm(bundle.skill || {});
      _applyBundle(bundle);
    } catch (e) {
      if (seq === _modeSeq) _showError(e.message);
      return;
    } finally {
      _setBusy(false);
    }
  }
  S.mode = mode;
  document.querySelectorAll('#skill-editor-modal .skill-editor-mode').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.mode === mode);
    btn.setAttribute('aria-selected', String(btn.dataset.mode === mode));
  });
  $('#skill-editor-form').hidden = mode !== 'form';
  $('#skill-editor-markdown').hidden = mode !== 'markdown';
}

function _setTab(tab) {
  S.tab = tab;
  document.querySelectorAll('#skill-editor-modal .skill-editor-tab').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.tab === tab);
    btn.setAttribute('aria-selected', String(btn.dataset.tab === tab));
  });
  document.querySelectorAll('#skill-editor-modal .skill-editor-panel').forEach(p => { p.hidden = p.dataset.panel !== tab; });
  if (tab === 'assist') { _assistLoadOptions(); _renderAssist(); }
  if (tab === 'history') _historyLoad();
}

function _focusField(field) {
  const go = () => {
    const el = document.querySelector(`#skill-editor-form [data-field="${CSS.escape(field)}"]`);
    if (!el) return;
    const details = el.closest('details');
    if (details) details.open = true;
    el.focus({ preventScroll: false });
    el.scrollIntoView({ block: 'center' });
  };
  if (S.mode !== 'form') _setMode('form').then(go); else go();
}


function _scheduleLint() {
  clearTimeout(_lintTimer);
  _lintTimer = setTimeout(_lintNow, LINT_DELAY);
}

async function _lintNow() {
  const seq = ++_lintSeq;
  try {
    const bundle = await request('/lint', { method: 'POST', body: _draftBody() });
    if (seq !== _lintSeq) return;
    _applyBundle(bundle);
    _scheduleSimilar();
  } catch (e) {
    if (seq === _lintSeq) _showError(e.message);
  }
}

function _applyBundle(bundle) {
  S.draft = bundle;
  const findings = bundle.findings || [];
  const errors = findings.filter(f => f.severity === 'error').length;
  const warnings = findings.filter(f => f.severity === 'warning').length;
  const count = $('#skill-editor-check-count');
  if (count) {
    count.textContent = errors || warnings ? `(${errors ? errors + ' error' + (errors > 1 ? 's' : '') : ''}${errors && warnings ? ', ' : ''}${warnings ? warnings + ' warning' + (warnings > 1 ? 's' : '') : ''})` : '';
    count.className = errors ? 'skill-editor-count-error' : '';
  }
  const checks = $('#skill-editor-checks');
  if (checks) {
    checks.innerHTML = findings.length
      ? findings.map(f => `
          <button type="button" class="skill-editor-finding ${esc(f.severity)}" data-field="${esc(f.field || '')}" ${f.field ? '' : 'disabled'}>
            ${icon(f.severity === 'error' ? 'error' : f.severity === 'warning' ? 'warning' : 'info', 12)}
            <span>${esc(f.message)}</span>
          </button>`).join('')
      : `<div class="skill-editor-ok">${icon('check', 12)}<span>No problems found.</span></div>`;
  }
  $('#skill-editor-preview').textContent = bundle.markdown || '';
  $('#skill-editor-index').textContent = bundle.index_line || '';
  $('#skill-editor-injected').textContent = bundle.injected || '';
  $('#skill-editor-activated').textContent = bundle.activated || '';
  const desc = (bundle.skill && bundle.skill.description) || '';
  const counter = $('#skill-editor-desc-count');
  if (counter) {
    counter.textContent = `${desc.length}/120`;
    counter.classList.toggle('over', desc.length > 120);
  }
  const line = $('#skill-editor-index-line');
  if (line) line.textContent = bundle.index_line ? `Model sees: ${bundle.index_line}` : '';
  const save = $('#skill-editor-save');
  if (save) {
    save.disabled = !!bundle.errors;
    save.title = bundle.errors ? 'Fix the errors in Checks first' : 'Save';
  }
}


function _renderActions() {
  const cur = S.current;
  const archived = cur && cur.status === 'binned';
  const status = $('#skill-editor-status');
  if (status) {
    status.textContent = cur ? _statusLabel(cur.status) : 'new';
    status.title = '';
    if (cur && cur.stale) {
      status.textContent += ` · unused ${cur.stale_days}d`;
      status.title = `Written by the agent and not used for ${cur.stale_days} days: consider archiving it`;
    }
    if (cur && (cur.user_trusted || cur.from_outside)) {
      status.textContent += cur.user_trusted ? ' · trusted by you' : ' · from outside';
    }
  }
  const pin = $('#skill-editor-pin');
  pin.hidden = !cur || archived;
  pin.classList.toggle('active', !!(cur && cur.pinned));
  pin.querySelector('span').textContent = cur && cur.pinned ? 'Unpin' : 'Pin';
  const trust = $('#skill-editor-trust');
  if (trust) {
    const canTrust = !!(cur && !archived && (cur.from_outside || cur.user_trusted));
    trust.hidden = !canTrust;
    trust.classList.toggle('active', !!(cur && cur.user_trusted));
    trust.querySelector('span').textContent = cur && cur.user_trusted ? 'Mark untrusted' : 'Mark trusted';
    trust.title = cur && cur.user_trusted
      ? 'Treat this skill as from outside again'
      : 'You checked this text: reading it no longer counts as reading outside content. Any change to it drops the mark.';
  }
  const arch = $('#skill-editor-archive');
  arch.hidden = !cur;
  arch.innerHTML = archived ? `${icon('restore', 11)}<span>Restore</span>` : `${icon('archive', 11)}<span>Archive</span>`;
  arch.title = archived ? 'Restore as a draft (audited again; with the confidence threshold at "All", drafts are used right away)' : 'Move to Trash: never used, can be restored';
  $('#skill-editor-delete').hidden = !archived;
  const pub = $('#skill-editor-publish');
  pub.hidden = !cur || archived;
  if (cur) {
    const published = cur.status === 'published';
    pub.innerHTML = published ? `<span>Unpublish</span>` : `${icon('check', 11)}<span>Publish</span>`;
    pub.title = published ? 'Move back to draft' : 'Approve: the skill can be used once it passes the audit settings';
  }
}

function _showError(msg, findings = null) {
  const box = $('#skill-editor-error');
  if (!box) return;
  box.hidden = !msg;
  box.textContent = msg || '';
  if (findings) {
    _applyBundle({ ...(S.draft || {}), findings, errors: findings.some(f => f.severity === 'error') });
    _setTab('checks');
  }
}

async function _refreshAfterWrite(name) {
  changed();
  await _loadList();
  if (name) {
    const stored = S.skills.find(s => s.name === name);
    if (stored) {
      S.current = stored;
      _renderList();
      _renderActions();
    }
  }
}

async function _saveDraftCard() {
  const card = S.draftCard;
  const markdown = S.mode === 'markdown'
    ? $('#skill-editor-markdown').value
    : (await request('/lint', { method: 'POST', body: _draftBody() })).markdown;
  const data = await apiJson(`${API}/api/drafts/${encodeURIComponent(card.draftId)}/resolve`, {
    method: 'POST', fallback: 'Save failed',
    body: { decision: 'save', session_id: card.sessionId, card_digest: card.digest, args: { markdown }, resume: 'client' },
  });
  if (data.error) throw new ApiError(detailText(data, 'Save failed'), 200, data);
  try { window.dispatchEvent(new CustomEvent('outis:draft-resolved', { detail: data })); } catch (_) {}
  if (['saved', 'discarded', 'failed'].includes(data.status) && !data.review && !data.notice && !data.user_action) {
    document.dispatchEvent(new CustomEvent('outis:card-resume',
      { detail: { kind: 'draft', id: card.draftId, session_id: data.session_id || card.sessionId || '' } }));
  }
  S.draftCard = null;
  S.dirty = false;
  uiModule.showToast('Skill saved from the card');
  return data.result_id || null;
}

async function _save() {
  _lastSaveErr = null;
  if (S.draft && S.draft.errors) { _setTab('checks'); return false; }
  const btn = $('#skill-editor-save');
  btn.disabled = true;
  _showError('');
  _setBusy(true);
  try {
    let name;
    if (S.draftCard) {
      name = await _saveDraftCard();
      await _refreshAfterWrite(name);
      if (name) await _select(name, { force: true });
      _setBusy(false);
      return true;
    }
    if (S.current) {
      const markdown = S.mode === 'markdown'
        ? $('#skill-editor-markdown').value
        : (await request('/lint', { method: 'POST', body: _draftBody() })).markdown;
      const via = S.assist.proposal && S.assist.proposal.count > 0 ? 'assist' : undefined;
      const res = await request(`/${encodeURIComponent(S.current.name)}/markdown`,
        { method: 'POST', body: { markdown, strict: true, via } });
      name = res.name || S.current.name;
      if (res.ignored && res.ignored.length) uiModule.showToast(`Saved (${res.ignored.join(', ')} unchanged: set by publish / audit)`);
      else uiModule.showToast('Skill saved');
    } else {
      const fields = S.mode === 'markdown'
        ? (await request('/lint', { method: 'POST', body: _draftBody() })).skill
        : _formFields();
      const res = await request('/add', { method: 'POST', body: { ...fields, status: 'draft', strict: true } });
      name = res.skill && res.skill.name;
      uiModule.showToast(res.deduped ? `A near-identical skill exists: ${name}` : 'Skill saved as a draft');
    }
    S.dirty = false;
    // Read-only until refill: keystrokes would be lost.
    await _refreshAfterWrite(name);
    if (name) await _select(name, { force: true });
    _setBusy(false);
    return true;
  } catch (e) {
    _setBusy(false);
    _lastSaveErr = e;
    _showError(e.message, e.data?.detail?.findings || null);
    return false;
  } finally {
    if (btn.isConnected) btn.disabled = !!(S.draft && S.draft.errors);
  }
}

async function _togglePublish() {
  const cur = S.current;
  if (!cur) return;
  if (S.dirty) { _showError('Save your changes first.'); return; }
  const status = cur.status === 'published' ? 'draft' : 'published';
  try {
    await request(`/${encodeURIComponent(cur.name)}`, { method: 'PUT', body: { status } });
    uiModule.showToast(status === 'published' ? 'Skill published' : 'Skill moved to draft');
    await _refreshAfterWrite(cur.name);
  } catch (e) { _showError(e.message); }
}

async function _togglePin() {
  const cur = S.current;
  if (!cur) return;
  try {
    await request(`/${encodeURIComponent(cur.name)}/pin`, { method: 'POST', body: { pinned: !cur.pinned } });
    await _refreshAfterWrite(cur.name);
  } catch (e) { _showError(e.message); }
}

async function _toggleTrust(target) {
  const cur = S.current;
  if (!cur) return;
  const trusted = typeof target === 'boolean' ? target : !cur.user_trusted;
  const name = cur.name;
  if (trusted && S.dirty) { _showError('Save your changes first.'); return; }
  const key = cur.trust_key || '';
  try {
    await request(`/${encodeURIComponent(name)}/trust`, { method: 'POST', body: { trusted, trust_key: key } });
    await _refreshAfterWrite(name);
    _scheduleLint();
    try {
      uiModule.undoToastFor(trusted ? 'Skill marked trusted' : 'Skill marked untrusted', async () => {
          try {
            await request(`/${encodeURIComponent(name)}/trust`, { method: 'POST', body: { trusted: !trusted, trust_key: key } });
            await _refreshAfterWrite(name);
            _scheduleLint();
          } catch (e) { _showError(e.message); }
        });
    } catch (_) {}
  } catch (e) {
    if (e.status === 409) {
      await _loadList();
      if (S.skills.some(s => s.name === name)) await _select(name, { force: true });
    }
    _showError(e.message);
  }
}

async function _toggleArchive() {
  const cur = S.current;
  if (!cur) return;
  const restoring = cur.status === 'binned';
  if (S.dirty && !(await _flushPending())) return;
  _setBusy(true);
  try {
    await request(`/${encodeURIComponent(cur.name)}/${restoring ? 'restore' : 'archive'}`, { method: 'POST', body: {} });
    uiModule.showToast(restoring ? 'Skill restored as a draft' : 'Skill archived');
    S.dirty = false;
    S.archived = !restoring;
    const cb = $('#skill-editor-archived');
    if (cb) cb.checked = S.archived;
    await _refreshAfterWrite(cur.name);
    await _select(cur.name, { force: true });
  } catch (e) { _showError(e.message); }
  finally { _setBusy(false); }
}

async function _deleteForever() {
  const cur = S.current;
  if (!cur || cur.status !== 'binned') return;
  const ok = await uiModule.styledConfirm(`Delete "${cur.name}" for good? This removes its page and history and cannot be undone.`,
    { confirmText: 'Delete forever', danger: true, title: 'Delete skill' });
  if (!ok) return;
  try {
    await request(`/${encodeURIComponent(cur.name)}`, { method: 'DELETE' });
    uiModule.showToast('Skill deleted');
    S.current = null;
    S.dirty = false;
    await _refreshAfterWrite(null);
    _newSkill('blank', { force: true });
  } catch (e) { _showError(e.message); }
}

async function _try() {
  const input = $('#skill-editor-try-input');
  const out = $('#skill-editor-try-result');
  const query = (input.value || '').trim();
  if (!query) { input.focus(); return; }
  out.textContent = 'Checking…';
  try {
    const res = await request('/try', { method: 'POST', body: { ..._draftBody(), query } });
    const t = res.target;
    const parts = [];
    if (t) {
      let verdict;
      if (t.selected) verdict = '<strong class="skill-editor-try-yes">Would be listed</strong> as a how-to for this message.';
      else if (t.matched && t.blocked) verdict = `<strong>Matches</strong>, but is not listed yet: ${esc(t.blocked)}`;
      else if (t.matched) verdict = '<strong>Matches</strong>, but other skills ranked higher (limit '
        + esc(res.max_injected) + ' per message).';
      else verdict = '<strong class="skill-editor-try-no">No match</strong>: its When to use is too far from this message.';
      parts.push(`<p>${verdict}</p>`);
      const lex = t.lexical != null ? `shared words ${t.lexical} (needs ${t.lexical_threshold})` : '';
      const sem = t.semantic != null && t.semantic >= 0 ? `meaning ${t.semantic} (needs ${t.semantic_threshold})` : '';
      if (lex || sem) parts.push(`<p class="skill-editor-hint">${esc([lex, sem].filter(Boolean).join(' · '))}</p>`);
    }
    parts.push(`<p class="skill-editor-hint">Listed for this message: ${res.selected && res.selected.length
      ? res.selected.map(n => `<code>${esc(n)}</code>`).join(', ') : 'no skills'}.</p>`);
    out.innerHTML = parts.join('');
  } catch (e) {
    out.textContent = e.message;
  }
}


function _currentSessionId() {
  try {
    const sm = window.sessionModule;
    return (sm && sm.getCurrentSessionId && sm.getCurrentSessionId()) || '';
  } catch (_) { return ''; }
}

async function _newFromChat() {
  const sid = _currentSessionId();
  if (!sid) { uiModule.showToast('Open a chat first'); return; }
  if (!(await _flushPending())) return;
  _setBusy(true);
  _showError('');
  const status = $('#skill-editor-status');
  if (status) status.textContent = 'drafting from this chat…';
  try {
    const data = await request('/from-chat', { method: 'POST', body: { session_id: sid } });
    S.current = null;
    S.dirty = true;
    _fillForm({ category: 'general', ...(data.skill || {}) });
    _setMode('form', { skipConvert: true });
    _renderList();
    _renderActions();
    uiModule.showToast('Draft ready: review it, then Save');
    await _lintNow();
  } catch (e) {
    _renderActions();
    _showError(e.message);
  } finally {
    _setBusy(false);
  }
}

function _scheduleSimilar() {
  clearTimeout(_similarTimer);
  _similarTimer = setTimeout(_checkSimilar, 300);
}

async function _checkSimilar() {
  const box = $('#skill-editor-similar');
  if (!box) return;
  if ((S.current && S.current.status === 'binned') || S.mode !== 'form') { box.hidden = true; return; }
  const seq = ++_similarSeq;
  let similar = [];
  try {
    const body = { skill: _formFields() };
    if (S.current) body.name = S.current.name;
    similar = (await request('/similar', { method: 'POST', body })).similar || [];
  } catch (_) { similar = []; }
  if (seq !== _similarSeq) return;
  S.similar = similar;
  if (!similar.length) { box.hidden = true; box.innerHTML = ''; return; }
  const top = similar[0];
  box.hidden = false;
  box.innerHTML = `
    ${icon('info', 12)}
    <span>Looks like <strong>${esc(top.name)}</strong>${top.description ? ` — ${esc(top.description)}` : ''}</span>
    <span class="skill-editor-spacer"></span>
    <button type="button" class="memory-toolbar-btn" data-similar-action="open" data-name="${esc(top.name)}">Open</button>
    <button type="button" class="memory-toolbar-btn" data-similar-action="merge" data-name="${esc(top.name)}" title="Combine into ${esc(top.name)}">Merge…</button>`;
}

const MERGE_ROWS = [
  ['description', 'Description', false], ['when_to_use', 'When to use', false],
  ['procedure', 'Procedure', true], ['pitfalls', 'Pitfalls', true],
  ['verification', 'Verification', true], ['tags', 'Tags', true],
];

function _mergeValue(value, isList) {
  if (isList) return (value || []).length ? (value || []).map(v => `• ${esc(v)}`).join('<br>') : '<em>empty</em>';
  return value ? esc(value) : '<em>empty</em>';
}

function _openMerge(targetName) {
  const target = S.skills.find(s => s.name === targetName);
  if (!target) return;
  if (S.current && S.dirty) { uiModule.showToast('Save your changes first, then merge'); return; }
  const mine = S.current ? S.current : _formFields();
  const panel = $('#skill-editor-merge');
  panel.dataset.target = targetName;
  panel.hidden = false;
  panel.innerHTML = `
    <div class="skill-editor-merge-head">
      <strong>Merge into ${esc(targetName)}</strong>
      <span class="skill-editor-hint">${S.current ? `"${esc(S.current.name)}" is archived afterwards (restorable).` : 'This draft is not saved separately.'}</span>
    </div>
    <div class="skill-editor-merge-grid" role="group" aria-label="Pick a value per field">
      <span></span><span class="skill-editor-label">${esc(targetName)}</span><span class="skill-editor-label">${S.current ? esc(S.current.name) : 'This draft'}</span>
      ${MERGE_ROWS.map(([key, label, isList]) => `
        <span class="skill-editor-label">${label}
          <select class="skill-editor-input" data-merge-pick="${key}" aria-label="${label}">
            <option value="target">Keep ${esc(targetName)}</option>
            <option value="other">Take ${S.current ? esc(S.current.name) : 'this draft'}</option>
            ${isList ? '<option value="both">Both (combined)</option>' : ''}
          </select></span>
        <div class="skill-editor-merge-cell">${_mergeValue(target[key], isList)}</div>
        <div class="skill-editor-merge-cell">${_mergeValue(mine[key], isList)}</div>`).join('')}
    </div>
    <div class="skill-editor-merge-actions">
      <button type="button" class="memory-toolbar-btn" data-merge-action="cancel">Cancel</button>
      <button type="button" class="confirm-btn confirm-btn-primary" data-merge-action="merge">Merge</button>
    </div>`;
  panel.querySelector('select')?.focus({ preventScroll: true });
}

function _closeMerge() {
  const panel = $('#skill-editor-merge');
  if (panel) { panel.hidden = true; panel.innerHTML = ''; }
}

async function _doMerge() {
  const panel = $('#skill-editor-merge');
  const target = panel && panel.dataset.target;
  if (!target) return;
  const picks = {};
  panel.querySelectorAll('[data-merge-pick]').forEach(sel => { picks[sel.dataset.mergePick] = sel.value; });
  const body = { picks };
  if (S.current) body.from = S.current.name;
  else body.skill = _formFields();
  try {
    await request(`/${encodeURIComponent(target)}/merge`, { method: 'POST', body });
  } catch (e) { _showError(e.message); return; }
  _closeMerge();
  S.dirty = false;
  uiModule.showToast(`Merged into ${target}`);
  await _refreshAfterWrite(null);
  await _select(target, { force: true });
}


function _assistReset() {
  S.assist.refs = [];
  S.assist.turns = [];
  S.assist.proposal = null;
  _renderAssist();
}

async function _assistLoadOptions() {
  if (S.assist.options) return;
  try {
    S.assist.options = await request('/assist/references');
  } catch (_) {
    S.assist.options = { skills: [], tools: [] };
  }
  const pick = $('#skill-editor-assist-pick');
  if (!pick) return;
  const own = S.current && S.current.name;
  const group = (label, kind, names) => names.length
    ? `<optgroup label="${label}">${names.map(n => `<option value="${kind}:${esc(n)}">${esc(n)}</option>`).join('')}</optgroup>` : '';
  pick.innerHTML = '<option value="">Compare with a skill or tool…</option>'
    + group('Skills', 'skill', (S.assist.options.skills || []).filter(n => n !== own))
    + group('Tools', 'tool', S.assist.options.tools || []);
}

function _assistAddRef() {
  const pick = $('#skill-editor-assist-pick');
  const value = pick && pick.value;
  if (!value) { pick?.focus(); return; }
  const i = value.indexOf(':');
  const ref = { kind: value.slice(0, i), name: value.slice(i + 1) };
  if (!S.assist.refs.some(r => r.kind === ref.kind && r.name === ref.name)) {
    if (S.assist.refs.length >= 3) { uiModule.showToast('Up to 3 references'); return; }
    S.assist.refs.push(ref);
  }
  pick.value = '';
  _renderAssist();
}

function _hunkLabel(h) {
  if (!h.old.length) return `Add before line ${h.start + 1}`;
  return h.end - h.start > 1 ? `Lines ${h.start + 1}-${h.end}` : `Line ${h.start + 1}`;
}

function _renderAssist() {
  const refs = $('#skill-editor-assist-refs');
  if (!refs) return;
  refs.innerHTML = S.assist.refs.map((r, i) => `
    <span class="skill-editor-assist-ref">${esc(r.kind)} <code>${esc(r.name)}</code>
      <button type="button" data-ref-remove="${i}" title="Remove" aria-label="Remove ${esc(r.name)}">${icon('x', 10)}</button></span>`).join('');
  $('#skill-editor-assist-log').innerHTML = S.assist.turns.map(t => `
    <p class="skill-editor-assist-turn"><strong>${esc(t.instruction)}</strong><br><span class="skill-editor-hint">${esc(t.note || '')}</span></p>`).join('');
  const send = $('#skill-editor-assist-send');
  if (send) send.disabled = S.assist.busy;
  const box = $('#skill-editor-assist-proposal');
  const p = S.assist.proposal;
  if (S.assist.busy) { box.innerHTML = '<p class="skill-editor-hint">Asking the model…</p>'; return; }
  if (!p) { box.innerHTML = ''; return; }
  if (!p.hunks.length) { box.innerHTML = '<p class="skill-editor-hint">No changes proposed.</p>'; return; }
  const open = p.hunks.filter(h => !h.state).length;
  const over = p.body_chars > p.budget;
  box.innerHTML = `
    <div class="skill-editor-assist-actions">
      <span class="skill-editor-hint${over ? ' skill-editor-count-error' : ''}">Body ${esc(p.body_chars)} / ${esc(p.budget)} characters after all changes</span>
      <span class="skill-editor-spacer"></span>
      ${open ? `<button type="button" class="memory-toolbar-btn" data-hunk-action="reject-all">Reject all</button>
      <button type="button" class="memory-toolbar-btn" data-hunk-action="accept-all">${icon('check', 11)}<span>Accept all</span></button>` : ''}
    </div>
    ${p.hunks.map(h => `
      <div class="skill-editor-hunk${h.state ? ' resolved' : ''}" data-hunk-id="${h.id}">
        <div class="skill-editor-hunk-head">
          <span>${esc(_hunkLabel(h))}</span><span class="skill-editor-spacer"></span>
          ${h.state ? `<span class="skill-editor-hint">${esc(h.state)}</span>` : `
            <button type="button" class="memory-toolbar-btn" data-hunk-action="reject" data-hunk="${h.id}">Reject</button>
            <button type="button" class="memory-toolbar-btn" data-hunk-action="accept" data-hunk="${h.id}">${icon('check', 11)}<span>Accept</span></button>`}
        </div>
        <div class="skill-editor-hunk-body">${diffRowsHtml([...h.old.map(text => ({ op: 'del', text })), ...h.new.map(text => ({ op: 'add', text }))],
          { header: false, context: Infinity, label: _hunkLabel(h), start: _hunkStart(p, h) })}</div>
      </div>`).join('')}`;
}

function _hunkStart(p, h) {
  const shift = p.hunks.filter(o => o !== h && o.start < h.start)
    .reduce((n, o) => n + o.new.length - (o.end - o.start), 0);
  return { a: h.start + 1, b: h.start + shift + 1 };
}

async function _assistAsk() {
  const input = $('#skill-editor-assist-input');
  const instruction = (input.value || '').trim();
  if (!instruction) { input.focus(); return; }
  if (S.assist.busy) return;
  if (S.mode !== 'markdown') await _setMode('markdown');
  if (S.mode !== 'markdown') return;
  const base = $('#skill-editor-markdown').value;
  S.assist.busy = true;
  S.assist.proposal = null;
  _renderAssist();
  try {
    const turns = S.assist.turns.filter(t => !t.error).map(t => ({ instruction: t.instruction, note: t.note }));
    const body = { markdown: base, instruction, references: S.assist.refs, turns };
    if (S.current) body.name = S.current.name;
    const sid = _currentSessionId();
    if (sid) body.session_id = sid;
    const res = await request('/assist', { method: 'POST', body });
    S.assist.proposal = { base, hunks: (res.hunks || []).map(h => ({ ...h, state: '' })),
      body_chars: res.body_chars, budget: res.budget, applied: [], count: 0, applying: false };
    S.assist.turns.push({ instruction, note: res.note || '' });
    S.assist.turns = S.assist.turns.slice(-6);
    input.value = '';
  } catch (e) {
    S.assist.turns.push({ instruction, note: e.message, error: true });
  } finally {
    S.assist.busy = false;
    _renderAssist();
  }
}

function _assistExpected(p, k = p.count) {
  const lines = p.base.split('\n');
  p.applied.slice(0, k).map(id => p.hunks.find(h => h.id === id))
    .sort((a, b) => b.start - a.start || b.end - a.end)
    .forEach(h => lines.splice(h.start, h.end - h.start, ...h.new));
  return lines.join('\n');
}

function _assistReconcile() {
  const p = S.assist.proposal;
  const el = $('#skill-editor-markdown');
  if (!p || p.applying || !el || !p.applied.length) return;
  if (el.value === _assistExpected(p)) return;
  for (let k = p.applied.length; k >= 0; k--) {
    if (k === p.count || el.value !== _assistExpected(p, k)) continue;
    p.count = k;
    p.applied.forEach((id, i) => { p.hunks.find(h => h.id === id).state = i < k ? 'accepted' : ''; });
    _renderAssist();
    return;
  }
}

function _assistShift(p, start) {
  return p.hunks.filter(h => h.state === 'accepted' && h.start < start)
    .reduce((n, h) => n + h.new.length - (h.end - h.start), start);
}

function _replaceRange(el, s, e, text) {
  el.focus({ preventScroll: true });
  el.setSelectionRange(s, e);
  let ok = false;
  try { ok = text ? document.execCommand('insertText', false, text) : document.execCommand('delete'); } catch (_) { ok = false; }
  if (!ok || el.value.slice(s, s + text.length) !== text) {
    el.setRangeText(text, s, e, 'end');
    el.dispatchEvent(new Event('input', { bubbles: true }));
  }
}

async function _assistResolve(id, accept) {
  const p = S.assist.proposal;
  const h = p && p.hunks.find(x => x.id === id);
  if (!h || h.state) return;
  if (!accept) { h.state = 'rejected'; _renderAssist(); return; }
  if (S.mode !== 'markdown') await _setMode('markdown');
  const el = $('#skill-editor-markdown');
  if (!el || S.mode !== 'markdown' || el.readOnly) return;
  _assistReconcile();
  if (el.value !== _assistExpected(p)) {
    h.state = 'text changed: ask again';
    _renderAssist();
    return;
  }
  const lines = el.value.split('\n');
  const at = _assistShift(p, h.start);
  const n = h.end - h.start;
  const offset = lines.slice(0, at).reduce((sum, l) => sum + l.length + 1, 0);
  let s = offset;
  let e = offset + lines.slice(at, at + n).join('\n').length;
  let text = h.new.join('\n');
  if (!n) {
    if (at < lines.length) text += '\n';
    else { s = e = el.value.length; text = '\n' + text; }
  } else if (!h.new.length) {  // pure deletion, eat line break
    if (at + n < lines.length) e += 1;
    else if (s > 0) s -= 1;
  }
  p.applied = p.applied.slice(0, p.count);
  p.applying = true;
  try { _replaceRange(el, s, e, text); } finally { p.applying = false; }
  p.applied.push(h.id);
  p.count = p.applied.length;
  h.state = 'accepted';
  _renderAssist();
}

async function _assistResolveAll(accept) {
  const p = S.assist.proposal;
  if (!p) return;
  for (const h of [...p.hunks].filter(x => !x.state).sort((a, b) => b.start - a.start)) {
    await _assistResolve(h.id, accept);
  }
}


const HISTORY_AUTHOR = { user: 'you', agent: 'agent', audit: 'audit', teacher: 'teacher', import: 'import', system: 'app' };
const HISTORY_OP = {
  create: 'created', edit: 'edited', patch: 'patched', repair: 'repaired', rewrite: 'rewrote', merge: 'merged',
  assist: 'edited with Assist', restore: 'restored', undo: 'undid a run', import: 'imported', baseline: 'text before history',
  approve: 'approved', review: 'reviewed', rename: 'renamed',
};

function _historyWhen(ts) {
  return fmtDateTime(ts) || ts;
}

function _historyChips(v) {
  const chips = [];
  if (v.current) chips.push('<span class="skill-editor-origin trusted">current</span>');
  if (v.user_trusted) chips.push('<span class="skill-editor-origin trusted" title="You marked exactly this text trusted">trusted by you</span>');
  else if (v.outside) chips.push('<span class="skill-editor-origin" title="Imported, or written by a run that had read outside content">from outside</span>');
  return chips.join(' ');
}

async function _historyLoad() {
  const list = $('#skill-editor-history-list');
  const view = $('#skill-editor-history-view');
  if (!list || !view) return;
  view.innerHTML = '';
  const cur = S.current;
  S.history = null;
  if (!cur) { renderEmpty(list, { text: 'Save the skill first: its history starts then.', compact: true }); return; }
  const name = cur.name;
  try {
    const data = await request(`/${encodeURIComponent(name)}/history`);
    if (!S.current || S.current.name !== name) return;
    S.history = data;
  } catch (e) {
    renderEmpty(list, { text: e.message, compact: true });
    return;
  }
  const versions = S.history.versions || [];
  if (!versions.length) { renderEmpty(list, { text: 'No earlier versions yet.', compact: true }); return; }
  list.innerHTML = versions.map(v => `
    <button type="button" role="option" class="skill-editor-finding" data-version="${esc(v.v)}" aria-selected="false"${v.reason ? ` title="${esc(v.reason)}"` : ''}>
      <span>${esc(_historyWhen(v.ts))} · ${esc(HISTORY_AUTHOR[v.author] || v.author)} ${esc(HISTORY_OP[v.op] || v.op)}${v.op === 'approve' && v.reason ? ` <span class="skill-editor-hint">(${esc(v.reason)})</span>` : ''} ${_historyChips(v)}</span>
    </button>`).join('');
}

async function _historyShow(v) {
  const view = $('#skill-editor-history-view');
  const cur = S.current;
  if (!view || !cur) return;
  document.querySelectorAll('#skill-editor-history-list [data-version]').forEach(row => {
    const on = Number(row.dataset.version) === v;
    row.classList.toggle('active', on);
    row.setAttribute('aria-selected', String(on));
  });
  view.innerHTML = loadingHtml();
  const stale = () => S.current?.name !== cur.name
    || Number(document.querySelector('#skill-editor-history-list [data-version].active')?.dataset.version) !== v;
  let data;
  try { data = await request(`/${encodeURIComponent(cur.name)}/history/${encodeURIComponent(v)}`); }
  catch (e) { if (!stale()) view.innerHTML = errorHtml({ text: errorText(e, 'That version could not be loaded.'), compact: true }); return; }
  if (stale()) return;
  const OPS = { '-': 'del', '+': 'add', '~': 'hunk' };
  const rows = (data.diff || []).map(d => (d.t === '~'
    ? { op: 'hunk', text: '\u2026', a: Number.isInteger(d.a) ? d.a : null, b: Number.isInteger(d.b) ? d.b : null }
    : { op: OPS[d.t] || 'eq', text: String(d.s ?? '') }));
  view.innerHTML = `
    <div class="skill-editor-hunk">
      <div class="skill-editor-hunk-head">
        <span>${data.current ? 'This is the current text.' : 'Restore changes the current text like this:'}</span>
        <span class="skill-editor-spacer"></span>
        ${data.current ? '' : `<button type="button" class="memory-toolbar-btn" data-history-restore="${esc(data.v)}">${icon('restore', 11)}<span>Restore</span></button>`}
      </div>
      <div class="skill-editor-hunk-body">${diffRowsHtml(rows, { header: false, empty: '(no text changes)', label: 'Changes' })}</div>
    </div>`;
}

async function _historyRestore(v, { undo = false } = {}) {
  const cur = S.current;
  if (!cur) return;
  if (S.dirty && !(await _flushPending())) return;
  const name = cur.name;
  _setBusy(true);
  try {
    const body = undo ? {} : { base_key: S.history && S.history.ckey };
    const res = await request(`/${encodeURIComponent(name)}/history/${encodeURIComponent(v)}/restore`, { method: 'POST', body });
    S.dirty = false;
    await _refreshAfterWrite(name);
    await _select(name, { force: true });
    if (S.tab === 'history') await _historyLoad();
    const note = res.from_outside ? ' (from outside)' : '';
    try {
      uiModule.undoToastFor((undo ? 'Restore undone' : 'Version restored') + note,
        res.undo_v && !undo ? () => _historyRestore(res.undo_v, { undo: true }) : null);
    } catch (_) {}
  } catch (e) {
    _showError(e.message);
  } finally {
    _setBusy(false);
  }
}

export default { openSkillEditor, closeSkillEditor, isSkillEditorOpen };
