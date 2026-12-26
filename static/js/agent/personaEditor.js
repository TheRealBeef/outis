import { iconSvg as chooserIcon } from './personaChooser.js';
import { openSettingsPage } from '../settings/toolSettings.js';
import { moreGroup } from '../settings/kit.js';
import { mountItemTalk } from '../ui/widgets/itemTalk.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

const API = '';
const HOST_ID = 'set-personas-editor';
const MANUAL_LABELS = [
  ['inherit', 'As in Settings (default)'],
  ['compact', 'Compact'],
  ['off', 'Off'],
];

async function _lookoutOptions() {
  let choices = [];
  try {
    const { choicesOf } = await import('../settings/cards.js');
    choices = await choicesOf('lookout_every');
  } catch (_) { choices = []; }
  const opts = [['default', 'Use the Lookout setting']];
  for (const c of choices) opts.push([c.value === 0 ? 'off' : String(c.value), c.value === 0 ? 'Off for this persona' : c.label]);
  return opts;
}

let _modal = null;
let _data = null;
let _selected = '';
let _onChange = () => window.personaChooser?.refresh?.();
let _iconSvg = chooserIcon;
let _pendingId;
let _showSeq = 0;
let _shownAt = 0;
let _mounting = null;
let _dirty = false;
let _skillIndex = [];
let _switchMode = '';
let _caps = { skills: 6, use_when_examples: 4, use_when_example_chars: 120 };

function _chosenSkills() {
  return [..._modal.querySelectorAll('#pe-skills input:checked')].map(i => i.value);
}

function _renderSkills(names) {
  const m = _modal;
  const max = _caps.skills;
  const chosen = [...new Set(names.map(n => String(n).trim()).filter(Boolean))].slice(0, max);
  const edit = _canEdit();
  m.querySelector('#pe-skills').innerHTML = chosen.map(n =>
    `<label class="persona-editor-cat"><input type="checkbox" value="${_esc(n)}" checked${edit ? '' : ' disabled'}> <span>${_esc(n)}</span></label>`).join('');
  const add = m.querySelector('#pe-skills-add');
  const rest = _skillIndex.filter(n => !chosen.includes(n));
  add.innerHTML = `<option value="">${chosen.length >= max ? `At most ${max} skills` : 'Add a skill…'}</option>`
    + rest.map(n => `<option value="${_esc(n)}">${_esc(n)}</option>`).join('');
  add.value = '';
  add.disabled = !edit || chosen.length >= max || !rest.length;
}

function _syncHandBack() {
  const m = _modal;
  if (!m) return;
  const chat = m.querySelector('#pe-mode').value === 'chat';
  const off = _switchMode === 'off';
  const box = m.querySelector('#pe-hand-back');
  box.disabled = !_canEdit() || chat || off;
  m.querySelector('#pe-hand-back-hint').textContent = chat
    ? 'Not used: chat-mode personas never hand back.'
    : off ? 'Not used while Persona switching is "Only when I pick".'
      : 'When it should hand the chat back. Used when persona switching is on; agent mode only.';
}

async function _switchTo(id) {
  if (_dirty && !(await _confirm('Discard the unsaved changes to this persona?', 'Discard'))) {
    _fillSelect();
    return;
  }
  _show(id);
}

async function _loadExtras() {
  try {
    const { getAppSpec } = await import('../ui/boot/appConfig.js');
    const caps = ((await getAppSpec()) || {}).personas?.caps || {};
    for (const k of Object.keys(_caps)) if (Number(caps[k]) > 0) _caps[k] = Number(caps[k]);
  } catch (_) {}
  try {
    const out = await apiJson('/api/skills/index');
    _skillIndex = (out.index || []).map(s => String(s.name || '').trim()).filter(Boolean).sort();
  } catch (_) { _skillIndex = []; }
  try {
    const { settingsSnapshot } = await import('../settings/cards.js');
    _switchMode = String((await settingsSnapshot()).persona_auto_switch || '');
  } catch (_) {}
  if (!_modal) return;
  const ex = _modal.querySelector('#pe-use-when-examples-hint');
  if (ex) ex.textContent = `(up to ${_caps.use_when_examples}, one per line, ${_caps.use_when_example_chars} chars each)`;
  const sk = _modal.querySelector('#pe-skills-hint');
  if (sk) sk.textContent = `(up to ${_caps.skills}; named in its prompt, read when the task fits)`;
  _renderSkills(_chosenSkills());
  _syncHandBack();
}

if (typeof document !== 'undefined') {
  document.addEventListener('change', (e) => {
    const t = e.target;
    if (t && t.dataset && t.dataset.settingKey === 'persona_auto_switch') { _switchMode = String(t.value || ''); _syncHandBack(); }
  });
}

async function _load() {
  _data = await apiJson(API + '/api/personas');
  return _data;
}

function _personas() { return (_data && Array.isArray(_data.personas)) ? _data.personas : []; }
function _find(id) { return _personas().find(p => p.id === id) || null; }
function _canEdit() { return !!(_data && _data.can_edit); }

function _status(msg, isError = false) {
  const el = _modal?.querySelector('.persona-editor-status');
  if (!el) return;
  el.textContent = msg || '';
  el.classList.toggle('error', !!isError);
}

function _build() {
  const host = document.getElementById(HOST_ID);
  if (!host) return null;
  const root = document.createElement('div');
  root.id = 'persona-editor';
  root.className = 'persona-editor-body';
  root.innerHTML = `
        <div class="persona-editor-top">
          <select id="persona-editor-select" class="settings-select" aria-label="Persona"></select>
          <button type="button" id="persona-editor-new" class="persona-editor-btn">New persona</button>
          <button type="button" id="persona-editor-wizard" class="persona-editor-btn" data-wizard-open="persona" title="Make a persona step by step (no model needed)">New (guided)</button>
          <button type="button" id="persona-editor-tune" class="persona-editor-btn" title="The model asks a few questions and updates this persona as you answer">Tune with questions</button>
          <button type="button" id="persona-editor-new-q" class="persona-editor-btn" title="Start a blank persona and shape it by answering questions">New from questions</button>
        </div>
        <div id="pe-talk" class="persona-editor-talk" hidden></div>
        <div class="persona-editor-flags" id="persona-editor-flags"></div>
        <form id="persona-editor-form" class="persona-editor-form set-grammar" autocomplete="off">
          <label class="persona-editor-field settings-row"><span class="settings-label">Name</span>
            <input type="text" id="pe-name" maxlength="60" required></label>
          <div class="persona-editor-field settings-row"><span class="settings-label">Icon</span>
            <div class="persona-editor-icons" id="pe-icons" role="radiogroup" aria-label="Icon"></div></div>
          <label class="persona-editor-field settings-row"><span class="settings-label">Description</span>
            <input type="text" id="pe-description" maxlength="200"></label>
          <div class="admin-toggle-sub">Shown in the persona picker; also the switch hint when "Switch to it when" is empty.</div>
          <label class="persona-editor-field settings-row"><span class="settings-label">Intro line</span>
            <input type="text" id="pe-intro" maxlength="500"></label>
          <label class="persona-editor-field settings-row"><span class="settings-label">Mode</span>
            <select id="pe-mode" class="settings-select">
              <option value="agent">Agent (can use tools)</option>
              <option value="chat">Chat (talks only)</option>
            </select></label>
          <label class="persona-editor-field"><span>Tone and instructions</span>
            <textarea id="pe-instructions" rows="6" maxlength="6000"></textarea></label>
          <label class="persona-editor-field"><span>Working style <em>(habits it keeps, one per line; added to the prompt without changing who it is)</em></span>
            <textarea id="pe-working-style" rows="3" maxlength="1200"></textarea></label>
          <div class="admin-toggle-sub persona-lens-update" id="pe-working-style-update" data-lens="working_style" hidden></div>
          <label class="persona-editor-field"><span>Avoid <em>(things it should never do or say)</em></span>
            <textarea id="pe-avoid" rows="2" maxlength="500"></textarea></label>
          <label class="persona-editor-field"><span>Tidy lens <em>(how it looks at a Tidy: what it looks for, the changes it may propose, what it never does; empty = not a Tidy perspective)</em></span>
            <textarea id="pe-tidy-lens" rows="3" maxlength="600"></textarea></label>
          <div class="admin-toggle-sub persona-lens-update" id="pe-tidy-lens-update" data-lens="tidy_lens" hidden></div>
          <label class="persona-editor-field"><span>Review lens <em>(how it looks at a Lookout system review: what it looks for, what it may propose, what it never does; empty = not a review lens)</em></span>
            <textarea id="pe-review-lens" rows="3" maxlength="600"></textarea></label>
          <div class="admin-toggle-sub persona-lens-update" id="pe-review-lens-update" data-lens="review_lens" hidden></div>
          <label class="persona-editor-field settings-row"><span class="settings-label">Greeting</span>
            <input type="text" id="pe-greeting" maxlength="300"></label>
          <div class="admin-toggle-sub">How it opens a new chat; optional.</div>
          <label class="persona-editor-field"><span>Switch to it when <em>(Outis reads this when persona switching is on)</em></span>
            <textarea id="pe-use-when" rows="2" maxlength="400"></textarea></label>
          <label class="persona-editor-field"><span>Example requests <em id="pe-use-when-examples-hint">(one per line)</em></span>
            <textarea id="pe-use-when-examples" rows="2" maxlength="600"></textarea></label>
          <label class="persona-editor-field settings-row"><span class="settings-label">Hand back when</span>
            <input type="text" id="pe-hand-back" maxlength="300"></label>
          <div class="admin-toggle-sub" id="pe-hand-back-hint">When it should hand the chat back. Used when persona switching is on; agent mode only.</div>
          <div id="pe-behaviour">
            <label class="persona-editor-field settings-row"><span class="settings-label">Lookout</span>
              <select id="pe-lookout" class="settings-select"><option value="default">Use the Lookout setting</option></select></label>
            <label class="persona-editor-field settings-row"><span class="settings-label">Agent manual</span>
              <select id="pe-manual" class="settings-select">
                ${MANUAL_LABELS.map(([v, l]) => `<option value="${v}">${l}</option>`).join('')}
              </select></label>
            <div class="admin-toggle-sub">How it works with tools in agent chats.</div>
            <div class="settings-row">
              <label class="settings-label" for="pe-plan">Start with Plan on</label>
              <label class="admin-switch"><input type="checkbox" id="pe-plan"><span class="admin-slider"></span></label>
            </div>
            <div class="persona-editor-field"><span>Tools it reaches for first</span>
              <div class="persona-editor-cats set-chips" id="pe-cats"></div></div>
            <div class="persona-editor-field"><span>Usual skills <em id="pe-skills-hint">(up to 6; named in its prompt, read when the task fits)</em></span>
              <div class="persona-editor-cats set-chips" id="pe-skills"></div>
              <select id="pe-skills-add" class="settings-select" aria-label="Add a usual skill"><option value="">Add a skill…</option></select></div>
          </div>
        </form>
        <div class="persona-editor-status" role="status" aria-live="polite"></div>
        <div class="persona-editor-actions">
          <button type="button" id="persona-editor-save" class="persona-editor-btn primary">Save</button>
          <button type="button" id="persona-editor-undo" class="persona-editor-btn">Undo last change</button>
          <button type="button" id="persona-editor-reset" class="persona-editor-btn">Reset to default</button>
          <button type="button" id="persona-editor-preview" class="persona-editor-btn" title="Show the full system prompt this persona's chats get, with token counts">Preview prompt</button>
          <span class="persona-editor-spacer"></span>
          <button type="button" id="persona-editor-remove" class="persona-editor-btn danger">Remove</button>
          <button type="button" id="persona-editor-restore" class="persona-editor-btn">Restore</button>
        </div>
        <div id="persona-editor-preview-panel" class="sp-preview persona-preview" hidden>
          <div class="sp-toolbar">
            <span id="persona-editor-preview-stats" class="admin-toggle-sub sp-grow" aria-live="polite"></span>
            <button type="button" id="persona-editor-preview-close" class="persona-editor-btn">Close</button>
          </div>
          <div id="persona-editor-preview-parts" class="persona-parts"></div>
          <pre id="persona-editor-preview-text" class="settings-select sp-pre" tabindex="0" aria-label="Full system prompt with this persona"></pre>
        </div>`;
  host.replaceChildren(root);
  const behaviour = root.querySelector('#pe-behaviour');
  const group = moreGroup({ id: 'persona-behaviour', title: 'Agent behaviour', summary: 'Lookout, agent manual, plan, preferred tools, skills' });
  group.body.append(...behaviour.childNodes);
  behaviour.replaceWith(group.el);
  const modal = root;
  modal.querySelector('#persona-editor-select').addEventListener('change', (e) => _switchTo(e.target.value));
  modal.querySelector('#persona-editor-new').addEventListener('click', () => _switchTo(''));
  const form = modal.querySelector('#persona-editor-form');
  form.addEventListener('input', () => { _dirty = true; });
  form.addEventListener('change', () => { _dirty = true; });
  modal.querySelector('#pe-mode').addEventListener('change', _syncHandBack);
  modal.querySelector('#pe-skills').addEventListener('change', (e) => {
    if (e.target.matches('input[type="checkbox"]') && !e.target.checked) _renderSkills(_chosenSkills());
  });
  modal.querySelector('#pe-skills-add').addEventListener('change', (e) => {
    const name = e.target.value;
    if (name) _renderSkills([..._chosenSkills(), name]);
  });
  modal.querySelector('#persona-editor-tune').addEventListener('click', () => _tune(false));
  modal.querySelector('#persona-editor-new-q').addEventListener('click', () => _tune(true));
  modal.querySelector('#persona-editor-form').addEventListener('submit', (e) => { e.preventDefault(); _save(); });
  modal.querySelector('#persona-editor-save').addEventListener('click', _save);
  modal.querySelector('#persona-editor-undo').addEventListener('click', _undo);
  modal.querySelector('#persona-editor-reset').addEventListener('click', _reset);
  modal.querySelector('#persona-editor-remove').addEventListener('click', _remove);
  modal.querySelector('#persona-editor-restore').addEventListener('click', _restore);
  modal.querySelector('#persona-editor-preview').addEventListener('click', _preview);
  modal.querySelector('#persona-editor-preview-close').addEventListener('click', () => {
    modal.querySelector('#persona-editor-preview-panel').hidden = true;
  });
  modal.querySelectorAll('.persona-lens-update').forEach(el => el.addEventListener('click', (e) => {
    const b = e.target.closest('[data-lens-act]');
    if (b) _applyLensUpdate(el.dataset.lens, b.dataset.lensAct);
  }));
  modal.querySelector('#pe-icons').addEventListener('click', (e) => {
    const b = e.target.closest('.persona-editor-icon');
    if (!b || b.disabled) return;
    _setIcon(b.dataset.icon);
    _dirty = true;
  });
  return modal;
}

async function _preview() {
  const m = _modal;
  const panel = m.querySelector('#persona-editor-preview-panel');
  const stats = m.querySelector('#persona-editor-preview-stats');
  const list = m.querySelector('#persona-editor-preview-parts');
  const pre = m.querySelector('#persona-editor-preview-text');
  panel.hidden = false;
  pre.textContent = 'Loading…';
  list.innerHTML = '';
  stats.textContent = '';
  try {
    const res = await fetch(API + '/api/agent/system-prompt/preview', {
      method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ context: 'chat', persona: _payload() }),
    });
    if (res.status === 403) { pre.textContent = ''; stats.textContent = 'Only an admin can preview the full prompt.'; return; }
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const info = await res.json();
    const parts = Array.isArray(info.parts) ? info.parts : [];
    stats.textContent = `~${info.total_tokens} tokens in ${parts.length} parts`
      + (info.persona_active ? ' · persona replaces the identity lines' : ' · base identity')
      + (info.operating_prompt === 'off' ? ' · agent manual off' : '')
      + (info.enabled ? '' : ' · agent manual is off in Settings')
      + (info.variant ? ` · ${info.variant} manual` : '')
      + (info.variant_note ? ` (${info.variant_note})` : '');
    list.innerHTML = parts.map(p => `<div class="persona-part"><span class="persona-part-title">${_esc(p.title)}</span>`
      + `<span class="sp-row-tokens">~${Number(p.tokens) || 0}</span></div>`).join('');
    pre.textContent = info.assembled || '(Empty.)';
  } catch (e) {
    pre.textContent = '';
    stats.textContent = 'Could not load the preview: ' + (e && e.message ? e.message : e);
  }
}

function _setIcon(name) {
  _modal.querySelectorAll('#pe-icons .persona-editor-icon').forEach(b => {
    const on = b.dataset.icon === name;
    b.classList.toggle('active', on);
    b.setAttribute('aria-checked', String(on));
  });
}

function _icon() {
  return _modal.querySelector('#pe-icons .persona-editor-icon.active')?.dataset.icon || 'user';
}

function _fillSelect() {
  const sel = _modal.querySelector('#persona-editor-select');
  const opts = _personas().map(p => {
    const tags = [p.builtin ? (p.overridden ? 'edited' : 'built-in') : 'yours', p.hidden ? 'hidden' : ''].filter(Boolean);
    return `<option value="${_esc(p.id)}">${_esc(p.name)} (${tags.join(', ')})</option>`;
  });
  if (!_selected) opts.push('<option value="">New persona</option>');
  sel.innerHTML = opts.join('');
  sel.value = _selected;
}

async function _show(id) {
  _showSeq++;
  _shownAt = Date.now();
  _selected = id || '';
  const p = _selected ? _find(_selected) : null;
  if (_selected && !p) _selected = '';
  _fillSelect();
  _status('');
  const m = _modal;
  const icons = (_data && _data.icons) || ['user'];
  m.querySelector('#pe-icons').innerHTML = icons.map(n =>
    `<button type="button" class="persona-editor-icon" role="radio" data-icon="${_esc(n)}" aria-label="${_esc(n)}" title="${_esc(n)}">${_iconSvg(n, 16)}</button>`).join('');
  const cats = (_data && _data.categories) || [];
  const chosen = new Set((p && p.preferred_categories) || []);
  m.querySelector('#pe-cats').innerHTML = cats.map(c =>
    `<label class="persona-editor-cat"><input type="checkbox" value="${_esc(c.id)}"${chosen.has(c.id) ? ' checked' : ''}> <span>${_esc(c.label)}</span></label>`).join('');
  m.querySelector('#pe-name').value = p ? p.name : '';
  _setIcon(p ? (p.icon || 'user') : 'user');
  m.querySelector('#pe-description').value = p ? (p.description || '') : '';
  const intro = m.querySelector('#pe-intro');
  intro.value = p ? (p.intro || '') : '';
  intro.placeholder = (p && p.id === 'generalist') ? 'Empty: the base identity (introduces itself as Outis)' : 'e.g. You are Outis, working as the user\'s gardener.';
  m.querySelector('#pe-instructions').value = p ? (p.instructions || '') : '';
  m.querySelector('#pe-avoid').value = p ? (p.avoid || '') : '';
  m.querySelector('#pe-tidy-lens').value = p ? (p.tidy_lens || '') : '';
  m.querySelector('#pe-review-lens').value = p ? (p.review_lens || '') : '';
  m.querySelector('#pe-working-style').value = p ? (p.working_style || '') : '';
  m.querySelector('#pe-use-when').value = p ? (p.use_when || '') : '';
  m.querySelector('#pe-use-when-examples').value = p ? (p.use_when_examples || []).join('\n') : '';
  m.querySelector('#pe-hand-back').value = p ? (p.hand_back || '') : '';
  const talk = m.querySelector('#pe-talk');
  if (talk.dataset.id && talk.dataset.id !== (p ? p.id : '')) { _talk?.destroy(); _talk = null; talk.hidden = true; talk.replaceChildren(); talk.dataset.id = ''; }
  _lensHints(p);
  m.querySelector('#pe-greeting').value = p ? (p.greeting || '') : '';
  m.querySelector('#pe-manual').value = p ? (p.operating_prompt || 'inherit') : 'inherit';
  m.querySelector('#persona-editor-preview-panel').hidden = true;
  m.querySelector('#pe-mode').value = p ? (p.mode === 'chat' ? 'chat' : 'agent') : 'agent';
  const look = m.querySelector('#pe-lookout');
  look.dataset.want = p ? (p.lookout || 'default') : 'default';
  look.value = look.dataset.want;
  const plan = m.querySelector('#pe-plan');
  plan.checked = p ? (!!p.plan_default || !!p.plan_locked) : false;
  plan.dataset.locked = p && p.plan_locked ? '1' : '';
  _renderSkills(p ? (p.skills || []) : []);

  const edit = _canEdit();
  m.querySelectorAll('#persona-editor-form input, #persona-editor-form select, #persona-editor-form textarea, #pe-icons button')
    .forEach(el => { el.disabled = !edit; });
  if (p && p.plan_locked) plan.disabled = true;
  _renderSkills(_chosenSkills());
  _syncHandBack();
  _dirty = false;
  const flags = [];
  if (p && p.builtin) flags.push(p.overridden ? 'Built-in, edited' : 'Built-in');
  if (p && p.user) flags.push('Your persona');
  if (p && p.plan_locked) flags.push('always plans first');
  if (p && p.hidden) flags.push('hidden from your picker');
  if (!edit) flags.push('only an admin can edit personas');
  m.querySelector('#persona-editor-flags').textContent = flags.join(' · ');

  const show = (sel, on) => { m.querySelector(sel).hidden = !on; };
  show('#persona-editor-new', edit);
  show('#persona-editor-tune', edit && !!p);
  show('#persona-editor-new-q', edit);
  show('#persona-editor-save', edit);
  show('#persona-editor-preview', edit);
  show('#persona-editor-reset', edit && !!(p && p.builtin && p.overridden));
  show('#persona-editor-restore', !!(p && p.builtin && p.hidden));
  show('#persona-editor-remove', !!p && p.id !== 'generalist' && !(p.builtin && p.hidden) && (p.builtin || edit));
  m.querySelector('#persona-editor-remove').textContent = p && p.builtin ? 'Hide' : 'Delete';
  show('#persona-editor-undo', false);
  if (edit && p) {
    try {
      const h = await apiJson(`${API}/api/personas/${encodeURIComponent(p.id)}/history`);
      if (_selected === p.id) show('#persona-editor-undo', Array.isArray(h.history) && h.history.length > 0);
    } catch (_) {}
  }
}

const LENS_NAMES = { tidy_lens: 'Tidy lens', review_lens: 'Review lens', working_style: 'Working style' };
const LENS_BOXES = { tidy_lens: '#pe-tidy-lens', review_lens: '#pe-review-lens', working_style: '#pe-working-style' };

function _lensHints(p) {
  const m = _modal;
  const updates = (p && p.lens_updates) || {};
  for (const field of Object.keys(LENS_NAMES)) {
    const el = m.querySelector(`.persona-lens-update[data-lens="${field}"]`);
    if (!el) continue;
    const u = updates[field];
    el.hidden = !u || !_canEdit();
    el.innerHTML = el.hidden ? '' : `<span>Shipped ${_esc(LENS_NAMES[field].toLowerCase())} updated since your edit — review.</span>
      <button type="button" class="persona-editor-btn" data-lens-act="merge" title="${_esc('Keep your lines and add the new shipped ones:\n' + u.merged)}">Merge</button>
      <button type="button" class="persona-editor-btn" data-lens-act="shipped" title="${_esc('Replace yours with the shipped lens:\n' + u.shipped)}">Use shipped</button>`;
  }
}

async function _applyLensUpdate(field, act) {
  const p = _find(_selected);
  const u = p && p.lens_updates && p.lens_updates[field];
  if (!u) return;
  const box = _modal.querySelector(LENS_BOXES[field]);
  box.value = act === 'merge' ? u.merged : u.shipped;
  const body = _payload();
  try {
    await apiJson(`${API}/api/personas/${encodeURIComponent(p.id)}`, { method: 'PUT', body });
    await _refresh(p.id, `${LENS_NAMES[field]} ${act === 'merge' ? 'merged with' : 'set to'} the shipped update. Undo last change brings yours back.`);
  } catch (e) { _status(e.message, true); }
}

function _payload() {
  const m = _modal;
  return {
    name: m.querySelector('#pe-name').value.trim(),
    icon: _icon(),
    description: m.querySelector('#pe-description').value.trim(),
    intro: m.querySelector('#pe-intro').value.trim(),
    instructions: m.querySelector('#pe-instructions').value,
    avoid: m.querySelector('#pe-avoid').value.trim(),
    tidy_lens: m.querySelector('#pe-tidy-lens').value.trim(),
    review_lens: m.querySelector('#pe-review-lens').value.trim(),
    working_style: m.querySelector('#pe-working-style').value.trim(),
    use_when: m.querySelector('#pe-use-when').value.trim(),
    use_when_examples: m.querySelector('#pe-use-when-examples').value.split('\n').map(s => s.trim()).filter(Boolean),
    hand_back: m.querySelector('#pe-hand-back').value.trim(),
    greeting: m.querySelector('#pe-greeting').value.trim(),
    operating_prompt: m.querySelector('#pe-manual').value,
    mode: m.querySelector('#pe-mode').value,
    lookout: m.querySelector('#pe-lookout').value,
    plan_default: m.querySelector('#pe-plan').checked,
    preferred_categories: [...m.querySelectorAll('#pe-cats input:checked')].map(i => i.value),
    skills: _chosenSkills(),
  };
}

let _talk = null;

async function _tune(fresh) {
  let id = _selected;
  try {
    if (fresh || !id) {
      const out = await apiJson(API + '/api/personas', { body: { name: 'New persona', icon: 'user', mode: 'agent', lookout: 'default' } });
      id = out.persona?.id;
      if (!id) return;
      await _refresh(id, 'New persona: answer the questions to shape it. Delete removes it again.');
    }
  } catch (e) { _status(e.message, true); return; }
  const host = _modal.querySelector('#pe-talk');
  _talk?.destroy();
  host.hidden = false;
  host.dataset.id = id;
  _talk = mountItemTalk(host, {
    type: 'persona', id, noun: 'persona',
    interview: { tryIt: () => _tryIt(id) },
    onChanged: async () => { await _load(); await _show(id); try { await _onChange?.(); } catch (_) {} },
  });
  _talk.start();
  host.scrollIntoView?.({ block: 'nearest' });
}

async function _tryIt(id) {
  close();
  try { if (typeof window.newChat === 'function') await window.newChat({ focus: true }); } catch (_) {}
  try { await window.personaChooser?.refresh?.(); await window.personaChooser?.select?.('persona:' + id); } catch (_) {}
}

async function _refresh(id, msg) {
  await _load();
  await _show(id);
  if (msg) _status(msg);
  try { await _onChange?.(); } catch (_) {}
}

async function _save() {
  const body = _payload();
  if (!body.name) { _status('A persona needs a name.', true); return; }
  try {
    const out = _selected
      ? await apiJson(`${API}/api/personas/${encodeURIComponent(_selected)}`, { method: 'PUT', body })
      : await apiJson(API + '/api/personas', { body });
    await _refresh(out.persona?.id || _selected, 'Saved.');
  } catch (e) { _status(e.message, true); }
}

async function _reset() {
  const p = _find(_selected);
  if (!p) return;
  try {
    await apiJson(`${API}/api/personas/${encodeURIComponent(p.id)}/reset`, { method: 'POST' });
    await _refresh(p.id, `${p.name} is back to its default. Undo last change brings your edit back.`);
  } catch (e) { _status(e.message, true); }
}

async function _undo() {
  const id = _selected;
  if (!id) return;
  try {
    const out = await apiJson(`${API}/api/personas/${encodeURIComponent(id)}/undo`, { method: 'POST' });
    await _refresh(out.persona ? id : 'generalist',
      out.persona ? 'Last change undone.' : 'Last change undone (that persona was new, so it is gone).');
  } catch (e) { _status(e.message, true); }
}

async function _confirm(message, confirmText) {
  return !!(await window.styledConfirm(message, { confirmText, danger: true, title: 'Personas' }));
}

async function _remove() {
  const p = _find(_selected);
  if (!p) return;
  if (p.builtin) {
    try {
      await apiJson(`${API}/api/personas/${encodeURIComponent(p.id)}`, { method: 'DELETE' });
      await _refresh(p.id, `${p.name} is hidden from your picker. Restore brings it back.`);
    } catch (e) { _status(e.message, true); }
    return;
  }
  if (!(await _confirm(`Delete the persona "${p.name}"? Undo in this editor can bring it back.`, 'Delete'))) return;
  try {
    await apiJson(`${API}/api/personas/${encodeURIComponent(p.id)}`, { method: 'DELETE' });
    await _load();
    await _show('generalist');
    _status(`Deleted ${p.name}.`);
    _showUndoDeleted(p);
    try { await _onChange?.(); } catch (_) {}
  } catch (e) { _status(e.message, true); }
}

function _showUndoDeleted(p) {
  const el = _modal.querySelector('.persona-editor-status');
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'persona-editor-btn persona-editor-inline';
  b.textContent = 'Undo';
  b.addEventListener('click', async () => {
    try {
      await apiJson(`${API}/api/personas/${encodeURIComponent(p.id)}/undo`, { method: 'POST' });
      await _refresh(p.id, `${p.name} is back.`);
    } catch (e) { _status(e.message, true); }
  });
  el.append(' ', b);
}

async function _restore() {
  const p = _find(_selected);
  if (!p) return;
  try {
    await apiJson(`${API}/api/personas/${encodeURIComponent(p.id)}/restore`, { method: 'POST' });
    await _refresh(p.id, `${p.name} is back in your picker.`);
  } catch (e) { _status(e.message, true); }
}

/** Render editor into Settings > Personas, show ``id`` ('' = new, null = first). */
export function mount(id = null) {
  const plain = id === null;
  if (plain && _pendingId !== undefined) id = _pendingId;
  if (_mounting && plain) return _mounting;
  // Activation from open(): form current, redraw would drop typing.
  if (plain && _modal && _modal.isConnected && Date.now() - _shownAt < 2000) return Promise.resolve();
  if (plain && _dirty && _modal && _modal.isConnected) return Promise.resolve();
  if (!plain && _dirty && _modal && _modal.isConnected) return _mountDirty(id);
  const run = _mountNow(id).finally(() => { if (_mounting === run) _mounting = null; });
  _mounting = run;
  return run;
}

async function _mountDirty(id) {
  const bare = String(id).replace(/^persona:/, '');
  if (bare === (_selected || '')) return;
  if (!(await _confirm('Discard the unsaved changes to this persona?', 'Discard'))) return;
  _dirty = false;
  const run = _mountNow(id).finally(() => { if (_mounting === run) _mounting = null; });
  _mounting = run;
  return run;
}

async function _mountNow(id) {
  if (!_modal || !_modal.isConnected) { _modal = _build(); if (_modal) _loadExtras(); }
  if (!_modal) return;
  const look = _modal.querySelector('#pe-lookout');
  if (look && look.options.length < 2 && !look.dataset.filling) {
    look.dataset.filling = '1';
    _lookoutOptions().then(opts => {
      const want = look.dataset.want || look.value || 'default';
      const disabled = look.disabled;
      look.replaceChildren(...opts.map(([v, l]) => new Option(l, v)));
      look.value = want;
      look.disabled = disabled;
    });
  }
  const seq = _showSeq;
  try { await _load(); } catch (e) { _data = { personas: [] }; }
  if (seq !== _showSeq) return;
  const bare = id === null ? (_selected || _personas()[0]?.id || '') : String(id).replace(/^persona:/, '');
  await _show(bare && _find(bare) ? bare : (id === '' ? '' : (_personas()[0]?.id || '')));
}

/** Open Settings > Personas on ``id``. */
export async function open(id = null, { onChange = null, iconSvg = null } = {}) {
  if (onChange) _onChange = onChange;
  if (iconSvg) _iconSvg = iconSvg;
  _pendingId = id;
  try { openSettingsPage('personas'); } catch (_) {}
  await mount(id);
  _pendingId = undefined;
  _modal?.querySelector('#pe-name')?.focus();
}

export function close() {
  document.querySelector('#settings-modal > .modal-content > .modal-header .close-btn, #settings-modal .modal-header .close-btn')?.click();
}

const personaEditor = { open, close, mount };
if (typeof window !== 'undefined') window.personaEditor = personaEditor;
export default personaEditor;
