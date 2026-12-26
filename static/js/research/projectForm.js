import * as api from './projectApi.js?v=20261027b9';
import { styledDialog, styledConfirm, showToast } from '../ui/widgets/ui.js?v=20261027b9';
import { researchDefaults, defaultLabel } from './specDefaults.js';
import { icon } from '../ui/widgets/icons.js';
import Storage from '../ui/boot/storage.js';
import { clamp } from '../ui/widgets/placement.js';

const esc = api.escapeHtml;

const BUILTIN_PRESETS = {
  full_report: { format: 'full_report', depth: 'full' },
  classic_report: { format: 'classic', depth: 'full' },
  literature_review: { format: 'literature_review', depth: 'full' },
  quick_brief: { format: 'brief', length: 'short', depth: 'outline' },
  decision_memo: { format: 'decision_memo', length: 'short', depth: 'full' },
  compare_options: { format: 'comparison_table', length: 'medium', depth: 'full' },
  how_to_checklist: { format: 'checklist', length: 'medium', depth: 'outline' },
  faq: { format: 'faq', length: 'medium', depth: 'outline' },
  weekly_digest: { format: 'digest', length: 'short', depth: 'quick', questions: 'skip' },
  slide_outline: { format: 'slide_outline', length: 'medium', depth: 'outline' },
};
const BUILTIN_LABELS = {
  full_report: 'Full report', classic_report: 'Classic report', literature_review: 'Literature review',
  quick_brief: 'Quick brief', decision_memo: 'Decision memo',
  compare_options: 'Compare options', how_to_checklist: 'How-to checklist', faq: 'FAQ',
  weekly_digest: 'Weekly digest', slide_outline: 'Slide outline',
};
const FORMAT_DEFAULT_LENGTH = {
  full_report: 'long', classic: 'long', literature_review: 'long', brief: 'short', decision_memo: 'short', comparison_table: 'medium',
  checklist: 'medium', faq: 'medium', digest: 'short', slide_outline: 'medium', auto: 'auto',
};
const SPEC_DEFAULTS = {
  audience: '', tone: '', language: 'auto', sections: [],
  personal_parts: ['memory', 'entities', 'preferences'],
  source_policy: { exclude: ['ai_slop'], min_score: 30, weights: {} },
  sources: 'web',
};
const SETTING_FIELDS = ['format', 'style', 'citation_style', 'depth', 'questions', 'followup_questions'];
const LENGTHS = [['short', 'Short'], ['medium', 'Medium'], ['long', 'Long'], ['auto', 'Let the agent decide'], ['words', 'Words…']];
const STYLE_FORMATS = new Set(['full_report', 'brief', 'auto']);
const SOURCE_MODES = [['web', 'Web'], ['library', 'My library'], ['both', 'Web + library']];
const PERSONAL_PARTS = [['memory', 'Memories'], ['entities', 'People & things'], ['preferences', 'Preferences']];
const WORDS_MIN = 150;

const CHEVRON = icon('chevron-down', { size: 10 });
const DOC_ICON = icon('file-text', { size: 12 });

let _presets = { builtin: BUILTIN_PRESETS, labels: BUILTIN_LABELS, user: {} };
let _defaults = null;
let _presetsLoaded = false;
let _root = null;
let _collapsed = true;
const _COLLAPSE_KEY = 'outis-research-output-collapsed';

function _opts(list, value) {
  return list.map(([v, label]) => `<option value="${esc(v)}"${v === value ? ' selected' : ''}>${esc(label)}</option>`).join('');
}

function _field(label, inner, cls = '') {
  return `<label class="rp-field ${cls}"><span class="research-setting-label">${esc(label)}</span>${inner}</label>`;
}

/** Mount Output block into `container`. */
export function mountSpecForm(container) {
  if (!container) return;
  _root = container;
  _collapsed = Storage.getBool(_COLLAPSE_KEY, true);
  const classes = Object.keys(api.SOURCE_CLASS_LABELS);
  const blank = '<option value="">Default</option>';
  container.classList.add('rp-spec');
  container.innerHTML = `
    <button type="button" class="research-settings-toggle rp-spec-toggle${_collapsed ? ' collapsed' : ''}" aria-expanded="${_collapsed ? 'false' : 'true'}" data-rp="toggle">
      ${DOC_ICON}<span>Output</span><span class="rp-spec-summary" data-rp="summary"></span><span class="research-settings-chevron">${CHEVRON}</span>
    </button>
    <div class="research-settings-row rp-spec-body" data-rp="body"${_collapsed ? ' hidden' : ''}>
      <div class="rp-preset-row">
        ${_field('Preset', `<select class="memory-sort-select rp-select" data-rp="preset"></select>`, 'rp-field-grow')}
        <button type="button" class="memory-toolbar-btn" data-rp="save-preset" title="Save these settings as a preset">Save as preset</button>
        <button type="button" class="memory-toolbar-btn danger" data-rp="delete-preset" title="Delete this preset" hidden>Delete</button>
      </div>
      <div class="rp-grid">
        ${_field('Format', `<select class="memory-sort-select rp-select" data-rp="format">${blank}</select>`)}
        ${_field('Style', `<select class="memory-sort-select rp-select" data-rp="style" title="How a full report or brief is written; other formats keep their own shape">${blank}</select>`)}
        ${_field('Length', `<span class="rp-inline"><select class="memory-sort-select rp-select" data-rp="length"><option value="">Default (for the format)</option>${_opts(LENGTHS, '')}</select><input type="number" class="rp-input rp-words" data-rp="words" min="${WORDS_MIN}" step="50" placeholder="words" aria-label="Target words" hidden></span>`)}
        ${_field('Citations', `<select class="memory-sort-select rp-select" data-rp="citation_style">${blank}</select>`)}
        ${_field('Synthesis', `<select class="memory-sort-select rp-select" data-rp="depth">${blank}</select>`)}
        ${_field('Audience', `<input type="text" class="rp-input" data-rp="audience" maxlength="200" placeholder="e.g. me, a beginner">`)}
        ${_field('Tone', `<input type="text" class="rp-input" data-rp="tone" maxlength="200" placeholder="e.g. plain, technical">`)}
        ${_field('Language', `<input type="text" class="rp-input" data-rp="language" maxlength="40" placeholder="auto">`)}
        ${_field('Sources', `<select class="memory-sort-select rp-select" data-rp="sources">${_opts(SOURCE_MODES, SPEC_DEFAULTS.sources)}</select>`)}
        ${_field('Charts', `<select class="memory-sort-select rp-select" data-rp="charts" title="Charts the writer draws from figures the findings state (off: tables only)">${_opts([['auto', 'When figures compare'], ['off', 'Off']], 'auto')}</select>`)}
        ${_field('Questions', `<select class="memory-sort-select rp-select" data-rp="questions">${blank}</select>`)}
        ${_field('Round 2', `<select class="memory-sort-select rp-select" data-rp="followup_questions" title="Second round of questions after the first scan">${blank}</select>`)}
      </div>
      ${_field('Sections (one per line, optional)', `<textarea class="rp-input rp-sections" data-rp="sections" rows="3" placeholder="Summary&#10;Options&#10;Recommendation"></textarea>`, 'rp-field-wide')}
      <fieldset class="rp-fieldset" data-rp="personal">
        <legend class="research-setting-label">Personal context</legend>
        <label class="rp-check"><input type="checkbox" data-rp="pc-enabled" checked> Use what Outis knows about me</label>
        <span class="rp-check-row" data-rp="pc-parts">
          ${PERSONAL_PARTS.map(([v, l]) => `<label class="rp-check"><input type="checkbox" data-rp-part="${v}" checked> ${esc(l)}</label>`).join('')}
        </span>
      </fieldset>
      <fieldset class="rp-fieldset rp-classes">
        <legend class="research-setting-label">Source classes <span class="rp-hint">uncheck to exclude; weight 0–100</span></legend>
        <div class="rp-class-grid">
          ${classes.map(c => `
            <label class="rp-class-row" data-class="${c}">
              <input type="checkbox" data-rp-class="${c}"${SPEC_DEFAULTS.source_policy.exclude.includes(c) ? '' : ' checked'}>
              <span class="rp-class-badge rp-class-${c}">${esc(api.SOURCE_CLASS_LABELS[c])}</span>
              <input type="number" class="rp-input rp-weight" data-rp-weight="${c}" min="0" max="100" step="5" value="${api.SOURCE_CLASS_WEIGHTS[c]}" aria-label="${esc(api.SOURCE_CLASS_LABELS[c])} weight">
            </label>`).join('')}
        </div>
        ${_field('Minimum score', `<input type="number" class="rp-input rp-weight" data-rp="min_score" min="0" max="100" step="5" value="${SPEC_DEFAULTS.source_policy.min_score}">`, 'rp-field-inline')}
      </fieldset>
    </div>`;
  _wire(container);
  _renderPresetOptions('');
  _syncSummary();
  loadPresets();
  _fillDefaults();
}

async function _fillDefaults({ fresh = false } = {}) {
  const data = await researchDefaults({ fresh });
  if (!_root) return;
  _defaults = data;
  for (const field of SETTING_FIELDS) {
    const sel = _q(`[data-rp="${field}"]`);
    if (!sel) continue;
    const keep = sel.value;
    const choices = data ? data.choices[field] : [];
    sel.innerHTML = `<option value="">${esc(defaultLabel(data, field))}</option>` + _opts(choices, keep);
    sel.value = choices.some(([v]) => v === keep) ? keep : '';
  }
  const lenBlank = _q('[data-rp="length"] option[value=""]');
  const lenDefault = data && data.values.length;
  if (lenBlank) lenBlank.textContent = lenDefault ? defaultLabel(data, 'length') : 'Default (for the format)';
  const pc = _q('[data-rp="pc-enabled"]');
  if (pc && !pc.dataset.touched && data) pc.checked = data.values.personal_context !== false;
  _syncPersonal();
  _syncStyle();
  _syncSummary();
}

/** Reset to Settings defaults (blank fields). */
export function resetToDefaults() {
  applySpec({});
  const pc = _q('[data-rp="pc-enabled"]');
  if (pc) delete pc.dataset.touched;
  _fillDefaults({ fresh: true });
}

function _q(sel) { return _root ? _root.querySelector(sel) : null; }

function _wire(c) {
  c.querySelector('[data-rp="toggle"]').addEventListener('click', () => {
    _collapsed = !_collapsed;
    const body = _q('[data-rp="body"]');
    body.hidden = _collapsed;
    const btn = _q('[data-rp="toggle"]');
    btn.classList.toggle('collapsed', _collapsed);
    btn.setAttribute('aria-expanded', _collapsed ? 'false' : 'true');
    Storage.setBool(_COLLAPSE_KEY, _collapsed);
  });
  c.querySelector('[data-rp="length"]').addEventListener('change', _syncWords);
  c.querySelector('[data-rp="format"]').addEventListener('change', () => {
    _syncWords();
    _syncStyle();
  });
  c.querySelector('[data-rp="pc-enabled"]').addEventListener('change', (e) => {
    e.target.dataset.touched = '1';
    _syncPersonal();
  });
  c.querySelector('[data-rp="pc-parts"]').addEventListener('change', () => {
    const pc = _q('[data-rp="pc-enabled"]');
    if (pc) pc.dataset.touched = '1';
  });
  c.querySelector('[data-rp="preset"]').addEventListener('change', (e) => {
    const name = e.target.value;
    _q('[data-rp="delete-preset"]').hidden = !(name && _presets.user && _presets.user[name]);
    if (!name) { _syncSummary(); return; }
    const spec = (_presets.builtin || {})[name] || (_presets.user || {})[name];
    if (spec) applySpec({ ...spec }, { keepPreset: true });
  });
  c.querySelector('[data-rp="save-preset"]').addEventListener('click', _savePresetFlow);
  c.querySelector('[data-rp="delete-preset"]').addEventListener('click', _deletePresetFlow);
  c.addEventListener('change', _syncSummary);
  c.addEventListener('input', (e) => { if (e.target.matches('input[type="text"]')) _syncSummary(); });
}

function _syncWords() {
  const isWords = _q('[data-rp="length"]').value === 'words';
  const w = _q('[data-rp="words"]');
  w.hidden = !isWords;
  if (isWords && !w.value) w.value = '1500';
}

function _syncStyle() {
  const sel = _q('[data-rp="style"]');
  if (!sel) return;
  const fmt = _effective('format', { format: _q('[data-rp="format"]')?.value || '' });
  sel.disabled = !STYLE_FORMATS.has(fmt);
  sel.title = sel.disabled ? 'This format keeps its own shape' : 'How a full report or brief is written; other formats keep their own shape';
}

function _syncPersonal() {
  const on = _q('[data-rp="pc-enabled"]').checked;
  _q('[data-rp="pc-parts"]').querySelectorAll('input').forEach(i => { i.disabled = !on; });
}

function _effective(field, spec) {
  if (spec[field]) return spec[field];
  return _defaults ? _defaults.values[field] : '';
}

function _syncSummary() {
  const el = _q('[data-rp="summary"]');
  if (!el) return;
  const s = readSpec();
  const fmt = _effective('format', s);
  const length = s.length || (_defaults && _defaults.values.length) || FORMAT_DEFAULT_LENGTH[fmt] || '';
  const len = length === 'auto' ? 'agent picks length'
    : (String(length).startsWith('words:') ? length.slice(6) + ' words' : length);
  const style = STYLE_FORMATS.has(fmt) ? _effective('style', s) : '';
  const cite = _effective('citation_style', s);
  const citeLabel = ((_defaults && _defaults.choices.citation_style) || []).find(([v]) => v === cite);
  el.textContent = [api.FORMAT_LABELS[fmt] || fmt, style ? (api.STYLE_LABELS[style] || style) : '', len,
    citeLabel ? citeLabel[1] : cite].filter(Boolean).join(' · ');
}

/** Spec as ResearchSpec.from_args input. */
export function readSpec() {
  if (!_root) return {};
  const v = (k) => (_q(`[data-rp="${k}"]`)?.value || '').trim();
  let length = v('length');
  if (length === 'words') {
    const n = Math.max(WORDS_MIN, parseInt(v('words'), 10) || 1500);
    length = `words:${n}`;
  }
  const exclude = [];
  const weights = {};
  _root.querySelectorAll('[data-rp-class]').forEach(cb => { if (!cb.checked) exclude.push(cb.dataset.rpClass); });
  _root.querySelectorAll('[data-rp-weight]').forEach(inp => {
    const cls = inp.dataset.rpWeight;
    const n = parseInt(inp.value, 10);
    if (Number.isFinite(n) && n !== api.SOURCE_CLASS_WEIGHTS[cls]) weights[cls] = clamp(n, 0, 100);
  });
  const parts = [..._root.querySelectorAll('[data-rp-part]')].filter(i => i.checked).map(i => i.dataset.rpPart);
  const spec = {
    audience: v('audience'), tone: v('tone'), language: v('language') || 'auto',
    sections: v('sections').split('\n').map(s => s.trim()).filter(Boolean),
    source_policy: { exclude, min_score: clamp(parseInt(v('min_score'), 10) || 0, 0, 100), weights },
    sources: v('sources'),
  };
  if (v('charts') === 'off') spec.charts = 'off';
  for (const field of SETTING_FIELDS) if (v(field)) spec[field] = v(field);
  if (length) spec.length = length;
  const pc = _q('[data-rp="pc-enabled"]');
  if (pc && (pc.dataset.touched || parts.length !== SPEC_DEFAULTS.personal_parts.length)) {
    spec.personal_context = { enabled: !!pc.checked, parts };
  }
  const preset = v('preset');
  if (preset) spec.preset = preset;
  return spec;
}

/** Fill form from stored spec (preset, project, retry). */
export function applySpec(spec, { keepPreset = false } = {}) {
  if (!_root || !spec) return;
  const set = (k, val) => {
    const el = _q(`[data-rp="${k}"]`);
    if (!el || val === undefined || val === null) return;
    if (el.tagName === 'SELECT' && val !== '' && ![...el.options].some(o => o.value === val)) {
      el.append(new Option(String(val).replace(/_/g, ' '), val));
    }
    el.value = val;
  };
  for (const field of SETTING_FIELDS) set(field, spec[field] || '');
  const len = String(spec.length || '');
  if (len.startsWith('words:')) { set('length', 'words'); set('words', len.slice(6)); } else set('length', len);
  set('audience', spec.audience || '');
  set('tone', spec.tone || '');
  set('language', spec.language && spec.language !== 'auto' ? spec.language : '');
  set('sources', spec.sources || SPEC_DEFAULTS.sources);
  set('charts', spec.charts === 'off' ? 'off' : 'auto');
  set('sections', Array.isArray(spec.sections) ? spec.sections.join('\n') : '');
  const pcBox = _q('[data-rp="pc-enabled"]');
  const pc = spec.personal_context;
  if (pc === undefined || pc === null) {
    delete pcBox.dataset.touched;
    pcBox.checked = !_defaults || _defaults.values.personal_context !== false;
  } else {
    pcBox.dataset.touched = '1';
    pcBox.checked = typeof pc === 'boolean' ? pc : pc.enabled !== false;
  }
  const parts = (pc && Array.isArray(pc.parts)) ? pc.parts : SPEC_DEFAULTS.personal_parts;
  _root.querySelectorAll('[data-rp-part]').forEach(i => { i.checked = parts.includes(i.dataset.rpPart); });
  const sp = spec.source_policy || SPEC_DEFAULTS.source_policy;
  const exclude = Array.isArray(sp.exclude) ? sp.exclude : SPEC_DEFAULTS.source_policy.exclude;
  _root.querySelectorAll('[data-rp-class]').forEach(cb => { cb.checked = !exclude.includes(cb.dataset.rpClass); });
  _root.querySelectorAll('[data-rp-weight]').forEach(inp => {
    const c = inp.dataset.rpWeight;
    inp.value = (sp.weights && sp.weights[c] !== undefined) ? sp.weights[c] : api.SOURCE_CLASS_WEIGHTS[c];
  });
  set('min_score', sp.min_score ?? SPEC_DEFAULTS.source_policy.min_score);
  if (!keepPreset) set('preset', spec.preset || '');
  _syncWords();
  _syncPersonal();
  _syncStyle();
  _syncSummary();
}

export async function loadPresets() {
  try {
    const data = await api.listPresets();
    _presets = {
      builtin: data.builtin || BUILTIN_PRESETS,
      labels: { ...BUILTIN_LABELS, ...(data.labels || {}) },
      user: data.user || {},
    };
    _presetsLoaded = true;
  } catch (_) {
    _presetsLoaded = false;
  }
  _renderPresetOptions(_q('[data-rp="preset"]')?.value || '');
  return _presets;
}

function _renderPresetOptions(selected) {
  const sel = _q('[data-rp="preset"]');
  if (!sel) return;
  const builtin = Object.keys(_presets.builtin || {});
  const user = Object.keys(_presets.user || {});
  sel.innerHTML = '<option value="">Custom</option>'
    + `<optgroup label="Built-in">${builtin.map(n => `<option value="${esc(n)}">${esc(_presets.labels[n] || n)}</option>`).join('')}</optgroup>`
    + (user.length ? `<optgroup label="Mine">${user.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join('')}</optgroup>` : '');
  sel.value = selected && [...builtin, ...user].includes(selected) ? selected : '';
  _q('[data-rp="delete-preset"]').hidden = !(sel.value && _presets.user[sel.value]);
  _q('[data-rp="save-preset"]').hidden = !_presetsLoaded;
}

async function _savePresetFlow() {
  const name = await promptText('Save preset', 'Preset name', '', { maxLength: 60, confirmText: 'Save' });
  if (!name) return;
  if ((_presets.builtin || {})[name]) { showToast('Pick a name that isn\'t a built-in preset.'); return; }
  const spec = readSpec();
  delete spec.preset;
  try {
    await api.savePreset(name, spec);
    await loadPresets();
    _q('[data-rp="preset"]').value = name;
    _q('[data-rp="delete-preset"]').hidden = false;
    showToast(`Saved preset "${name}".`);
  } catch (e) {
    showToast(`Preset not saved: ${e.message}`);
  }
}

async function _deletePresetFlow() {
  const name = _q('[data-rp="preset"]')?.value;
  if (!name || !_presets.user[name]) return;
  const ok = await styledConfirm(`Delete the preset "${name}"?`, { confirmText: 'Delete', danger: true });
  if (!ok) return;
  try {
    await api.deletePreset(name);
    await loadPresets();
  } catch (e) {
    showToast(`Preset not deleted: ${e.message}`);
  }
}



/** Modal dialog via styledDialog; focus trapped. Resolves with `onOk` result, null on Cancel / Escape / backdrop. */
export function openDialog({ title, build, okText = 'OK', cancelText = 'Cancel', onOk, wide = false, okHidden = false }) {
  const dlg = styledDialog({
    title, ariaLabel: title, closeButton: true, portal: true,
    focus: (d) => d.body.querySelector('input, textarea, select, button') || d.box.querySelector('[data-rp-ok]'),
    className: wide ? 'rp-dialog-wide' : '',
    classes: {
      overlay: 'modal rp-dialog-overlay', box: 'modal-content rp-dialog',
      body: 'modal-body rp-dialog-body', foot: 'rp-dialog-actions',
    },
    foot: `<span class="rp-dialog-error" role="alert" hidden></span>
        <button type="button" class="memory-toolbar-btn" data-rp-cancel>${esc(cancelText)}</button>
        ${okHidden ? '' : `<button type="button" class="memory-toolbar-btn rp-primary" data-rp-ok>${esc(okText)}</button>`}`,
  });
  const { box, body } = dlg;
  dlg.closeBtn.setAttribute('data-rp-close', '');
  dlg.closeBtn.innerHTML = '&#x2716;';
  const errBox = box.querySelector('.rp-dialog-error');
  build?.(body, { close: dlg.close });
  const clearErr = () => { if (!errBox.hidden) { errBox.hidden = true; errBox.textContent = ''; } };
  body.addEventListener('input', clearErr);
  body.addEventListener('change', clearErr);
  box.querySelector('[data-rp-cancel]').addEventListener('click', () => dlg.close(null));
  box.querySelector('[data-rp-ok]')?.addEventListener('click', async () => {
    const okBtn = box.querySelector('[data-rp-ok]');
    errBox.hidden = true;
    okBtn.disabled = true;
    try {
      const value = onOk ? await onOk(body) : true;
      if (value === undefined || value === false) { okBtn.disabled = false; return; }
      dlg.close(value);
    } catch (e) {
      errBox.textContent = e.message || String(e);
      errBox.hidden = false;
      okBtn.disabled = false;
    }
  });
  return dlg.done;
}

/** One-line text prompt via openDialog. */
export function promptText(title, label, value = '', { maxLength = 200, confirmText = 'OK' } = {}) {
  return openDialog({
    title, okText: confirmText,
    build: (body) => {
      body.innerHTML = `<label class="rp-field rp-field-wide"><span class="research-setting-label">${esc(label)}</span><input type="text" class="rp-input" maxlength="${maxLength}" value="${esc(value)}"></label>`;
      body.querySelector('input').addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); body.closest('.rp-dialog').querySelector('[data-rp-ok]')?.click(); }
      });
    },
    onOk: (body) => {
      const v = body.querySelector('input').value.trim();
      if (!v) throw new Error('Enter a name.');
      return v;
    },
  });
}

// Questions step. Answerable here or in chat; first answer wins.

/**
 * Render open question round of `project` into `container`.
 * `onAnswered(result)` runs after successful POST.
 */
export function renderQuestions(container, project, onAnswered) {
  const rounds = Array.isArray(project.questions) ? project.questions : [];
  const open = [...rounds].reverse().find(r => !r.answered_at && !r.skipped) || rounds[rounds.length - 1];
  if (!open || !Array.isArray(open.questions) || !open.questions.length) {
    container.innerHTML = '<p class="memory-desc">Waiting for questions…</p>';
    return;
  }
  const roundNo = Number(open.round) || 1;
  container.innerHTML = `
    <div class="rp-questions" data-round="${roundNo}">
      <div class="rp-questions-head">
        <h3>${roundNo === 2 ? 'A few follow-up questions' : 'Before I start'}</h3>
        <span class="memory-count">Round ${roundNo} · answer here or in chat; empty answers use the default</span>
      </div>
      <ol class="rp-question-list">
        ${open.questions.map((q, i) => `
          <li class="rp-question" data-qid="${esc(q.id)}">
            <div class="rp-question-text">${esc(q.text)}</div>
            ${q.why ? `<div class="rp-question-why">${esc(q.why)}</div>` : ''}
            ${Array.isArray(q.options) && q.options.length ? `<div class="rp-question-options">${q.options.map(o => `<button type="button" class="skills-summary-chip rp-option" data-option="${esc(o)}">${esc(o)}</button>`).join('')}</div>` : ''}
            <textarea class="rp-input rp-answer" rows="2" aria-label="Answer to question ${i + 1}" placeholder="${esc(q.default ? 'Default: ' + q.default : 'Your answer')}"></textarea>
          </li>`).join('')}
      </ol>
      <div class="rp-question-actions">
        <span class="rp-dialog-error" role="alert" hidden></span>
        <button type="button" class="memory-toolbar-btn" data-rp-skip>Skip all</button>
        <button type="button" class="research-start-btn rp-answer-btn" data-rp-answer>Continue</button>
      </div>
    </div>`;
  container.querySelectorAll('.rp-option').forEach(btn => btn.addEventListener('click', () => {
    const ta = btn.closest('.rp-question').querySelector('textarea');
    ta.value = btn.dataset.option;
    btn.parentElement.querySelectorAll('.rp-option').forEach(b => b.classList.toggle('active', b === btn));
  }));
  const errBox = container.querySelector('.rp-dialog-error');
  const send = async (skip) => {
    const answers = {};
    if (!skip) {
      container.querySelectorAll('.rp-question').forEach(li => {
        const v = li.querySelector('textarea').value.trim();
        if (v) answers[li.dataset.qid] = v;
      });
    }
    container.querySelectorAll('button').forEach(b => { b.disabled = true; });
    errBox.hidden = true;
    try {
      const res = await api.answerQuestions(project.id, skip ? { round: roundNo, skip: true } : { round: roundNo, answers });
      onAnswered?.(res);
    } catch (e) {
      if (e.status === 409) { onAnswered?.({ id: project.id, status: 'running', conflict: true }); return; }
      errBox.textContent = e.message;
      errBox.hidden = false;
      container.querySelectorAll('button').forEach(b => { b.disabled = false; });
    }
  };
  container.querySelector('[data-rp-skip]').addEventListener('click', () => send(true));
  container.querySelector('[data-rp-answer]').addEventListener('click', () => send(false));
}
