import { sortModelIds } from './sort.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { renderError, errorText } from '../ui/widgets/panelStates.js';
import { openDrawer } from '../settings/kit.js';
import { loadSpecs, renderCard } from '../settings/cards.js';
import { onSettingsChanged } from '../settings/bus.js';
import { postSettings } from '../settings/api.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { subscribe as liveSubscribe, connected as liveConnected } from '../ui/live.js';
import { BACKSTOP_MS } from '../ui/widgets/statusChip.js';
import { VISUAL_KEYS } from '../settings/visualDefs.js';

const LOADED_LABEL = 'Loaded model (primary host)';
const LOADED_STATE = { loaded: 'Loaded', sleeping: 'Loaded (asleep)', loading: 'Loading', startup: 'Startup model' };
const EMPTY_LABEL = {
  main: 'Not set', embeddings: 'Built-in embedder', vision: 'Automatic (by name)',
  image: 'Automatic (by name)', teacher: 'Off',
};
const OFF_PICK = '__off__';
const REINDEX_FIRST_READ_MS = 1000;  // a ping sent before the feed opened is lost
const REINDEX_FEED_DOWN_MS = 3000;
const EMBED_RE = /embed/i;
const IMAGE_RE = /image|dall-e|flux|sdxl|diffusion|hidream|z-image/i;

let _modal = null;
let _roles = null;
let _order = [];
let _endpoints = [];
let _settings = {};
let _primary = null;
let _loading = false;
let _pollTimer = null;
let _reindexUnsub = null;
let _bound = false;

function _q(sel) { return _modal ? _modal.querySelector(sel) : null; }

function _msg(text, bad = false) {
  const el = _q('#set-roles-msg');
  if (!el) return;
  el.textContent = text || '';
  el.style.color = bad ? 'var(--red)' : 'var(--fg)';
  if (text && !bad) setTimeout(() => { if (el.textContent === text) el.textContent = ''; }, 2500);
}


function _endpoint(id) { return _endpoints.find(e => e.id === id) || null; }

function _modelsOf(ep) {
  if (!ep) return [];
  return Array.from(new Set([...(ep.models || []), ...(ep.pinned_models || [])].filter(Boolean).map(String)));
}

/** Endpoint model ids fitting ``role`` (all when none fit). */
export function modelsForRole(ep, role) {
  const all = _modelsOf(ep);
  let fit;
  if (role === 'embeddings') fit = all.filter(m => EMBED_RE.test(m));
  else if (role === 'image') fit = ep && ep.model_type === 'image' ? all : all.filter(m => IMAGE_RE.test(m));
  else fit = all.filter(m => !EMBED_RE.test(m));
  return sortModelIds(fit.length ? fit : all);
}

function _endpointsForRole(role) {
  const eps = _endpoints.filter(e => e.is_enabled);
  if (role === 'image') return eps.slice().sort((a, b) => Number(b.model_type === 'image') - Number(a.model_type === 'image'));
  return eps.filter(e => e.model_type !== 'image');
}

function _modelLabel(ep, id) {
  const alias = ep && ep.aliases ? ep.aliases[id] : '';
  return alias ? `${alias} (${id.split('/').pop()})` : id.split('/').pop();
}

const PICK_SEP = '\u0001';

function _pickValue(epId, model) { return epId ? `${epId}${PICK_SEP}${model || ''}` : ''; }

function _splitPick(value) {
  const i = String(value || '').indexOf(PICK_SEP);
  return i < 0 ? { endpoint_id: '', model: '' } : { endpoint_id: value.slice(0, i), model: value.slice(i + 1) };
}

function _pickOptions(role, epId, model, emptyLabel, { off = null } = {}) {
  const opts = [];
  if (off !== null) opts.push(`<option value="${OFF_PICK}"${off ? ' selected' : ''}>Off</option>`);
  opts.push(`<option value=""${off ? '' : ' selected'}>${_esc(emptyLabel)}</option>`);
  const selected = off ? OFF_PICK : _pickValue(epId, model);
  let found = !selected || !!off;
  for (const e of _endpointsForRole(role)) {
    const models = modelsForRole(e, role);
    if (!models.length) continue;
    const host = `${e.name}${e.host ? '' : ' (API)'}${e.online === false ? ' (offline)' : ''}`;
    opts.push(`<optgroup label="${_esc(host)}">`);
    for (const id of models) {
      const v = _pickValue(e.id, id);
      if (v === selected) found = true;
      opts.push(`<option value="${_esc(v)}"${v === selected ? ' selected' : ''}>${_esc(_modelLabel(e, id))}</option>`);
    }
    opts.push('</optgroup>');
  }
  if (!found) {
    const ep = _endpoint(epId);
    const name = `${model ? model.split('/').pop() : 'Pick a model'} on ${ep ? ep.name : `${epId} (missing)`}`;
    opts.push(`<option value="${_esc(selected)}" selected>${_esc(name)}</option>`);
  }
  return opts.join('');
}


const SOURCE_LABEL = { loaded: 'the loaded model', main: 'Main', utility: 'Utility', 'main fallback': 'a Main fallback',
  'utility fallback': 'a Utility fallback', 'vision fallback': 'a Vision fallback' };
const OFF_SWITCH = { vision: 'vision_enabled', image: 'image_gen_enabled' };

function _stepLabel(c) {
  const name = c.endpoint_name || c.endpoint_id || '?';
  return `${c.model ? `${c.model.split('/').pop()} on ` : ''}${name}`;
}

function _isOff(role) {
  if (role === 'vision') return _settings.vision_enabled === false;
  if (role === 'image') return _settings.image_gen_enabled !== true;
  return false;
}

function _statusHtml(role, chain) {
  const steps = chain?.chain || [];
  const full = steps.length
    ? steps.map(c => `${_stepLabel(c)}${c.usable ? '' : ` (${c.state})`}`).join(' → ')
    : 'nothing to try';
  const eff = chain?.effective || null;
  let state = 'ok';
  let text;
  let via = '';
  if (_isOff(role)) {
    state = 'off';
    const cfg = chain?.configured;
    text = cfg?.model ? `Off (${_stepLabel(cfg)})` : 'Off';
  }
  else if (!eff) {
    state = role === 'teacher' ? 'off' : 'none';
    text = role === 'teacher' ? 'Off' : (role === 'main' ? 'Not set' : 'Nothing available');
    if (chain?.loaded?.note) via = chain.loaded.note;
  } else if (eff.source === 'loaded') {
    text = `${LOADED_STATE[eff.loaded_state] || 'Loaded'}: ${(eff.model || '').split('/').pop()}`;
    via = [`on ${eff.endpoint_name || eff.endpoint_id}`, eff.note].filter(Boolean).join('; ');
  } else {
    text = _stepLabel(eff);
    if (eff.source !== role && SOURCE_LABEL[eff.source]) {
      via = `via ${SOURCE_LABEL[eff.source]}`;
      if (chain.configured || /fallback/.test(eff.source)) state = 'fallback';
    }
    const cfg = chain.configured;
    if (cfg && !cfg.usable) {
      via = `${cfg.endpoint_name || 'its host'} is ${cfg.state}${via ? `, ${via}` : ''}`;
    }
    const ld = chain.loaded;
    if (ld && !ld.usable && ld.note) { via = via ? `${ld.note}; ${via}` : ld.note; state = 'fallback'; }
  }
  return `<div class="role-status" data-role-chain="${_esc(role)}" data-state="${state}" title="${_esc(`Order: ${full}`)}">`
    + `<span class="role-status-dot" aria-hidden="true"></span><span class="role-status-text">${_esc(text)}</span></div>`
    + (via ? `<div class="admin-toggle-sub">${_esc(via)}</div>` : '');
}

const HAS_OPTIONS = new Set(['vision', 'image', 'teacher']);

const _CHIP_X = icon('x', { size: 10 });

function _fallbacksHtml(role, chain, picking = false) {
  if (!chain?.has_fallbacks) return '';
  const chips = (chain.fallbacks || []).map((fb, i) => {
    const ep = _endpoint(fb.endpoint_id);
    const label = `${i + 1}. ${fb.model ? fb.model.split('/').pop() : '?'} on ${ep ? ep.name : `${fb.endpoint_id} (missing)`}`;
    return `<span class="role-chip" data-role-fallback="${i}" data-fb-endpoint="${_esc(fb.endpoint_id)}" data-fb-model="${_esc(fb.model)}" title="${_esc(label)}">${_esc(label)}`
      + `<button type="button" class="role-chip-remove" data-fb-remove title="Remove this fallback" aria-label="Remove fallback ${i + 1}">${_CHIP_X}</button></span>`;
  }).join('');
  const add = picking
    ? `<select class="settings-select role-fallback-pick" data-fb-pick aria-label="Add a fallback">${_pickOptions(role, '', '', 'Pick a fallback model')}</select>`
    : '<button type="button" class="role-chip-add" data-fb-add title="A model to try, in order, when the pick is down or busy">+ Add</button>';
  return `<div class="role-chips" data-role-fallbacks="${_esc(role)}">${chips}${add}</div>`;
}

function _roleHtml(role, { picking = false } = {}) {
  const chain = _roles?.[role] || {};
  const cfg = chain.configured || null;
  const label = chain.label || role;
  const empty = chain.follows_loaded ? LOADED_LABEL : (EMPTY_LABEL[role] || 'Automatic');
  const options = HAS_OPTIONS.has(role)
    ? `<button type="button" class="admin-btn-sm role-options-btn" data-role-options title="${_esc(label)} options">Options</button>`
    : (role === 'embeddings' ? '<button type="button" class="admin-btn-sm role-options-btn" data-role-reindex title="Rebuild memory, document and wiki vectors with the current embeddings model">Re-index</button>' : '');
  return `<tr class="role-row" id="set-role-${_esc(role)}" data-role="${_esc(role)}">
    <td class="roles-col-role" data-label="Role"><span class="role-name">${_esc(label)}</span><span class="admin-toggle-sub role-help">${_esc(chain.help || '')}</span>${options}</td>
    <td class="roles-col-model" data-label="Model"><select class="settings-select" data-role-pick="${_esc(role)}" aria-label="${_esc(label)} model">${_pickOptions(role, cfg?.endpoint_id || '', cfg?.model || '', empty, { off: OFF_SWITCH[role] ? _isOff(role) : null })}</select></td>
    <td class="roles-col-fallbacks" data-label="Fallbacks">${_fallbacksHtml(role, chain, picking)}</td>
    <td class="roles-col-status" data-label="Status">${_statusHtml(role, chain)}</td>
  </tr>`;
}

function _primaryHtml() {
  const p = _primary;
  if (!p) return '';
  const choices = p.choices || [];
  const auto = choices.find(c => c.auto);
  const autoLabel = auto ? `Automatic (${auto.name})` : 'No local host';
  const opts = [`<option value=""${p.picked ? '' : ' selected'}>${_esc(autoLabel)}</option>`]
    .concat(choices.map(c => `<option value="${_esc(c.id)}"${p.picked && c.id === p.id ? ' selected' : ''}>${_esc(c.name)}</option>`));
  const ld = p.loaded;
  const now = !p.id ? 'Unset roles use their older chain' : ld ? `${LOADED_STATE[ld.state] || 'Loaded'}: ${(ld.model || '').split('/').pop()}` : 'Nothing known loaded';
  return `<div class="set-row-wrap" id="set-roles-primary" data-roles-primary><div class="set-row">`
    + '<span class="settings-label">Primary host</span>'
    + `<span class="set-row-control"><select class="settings-select" data-primary-pick data-setting-key="primary_model_host" aria-label="Primary host"${choices.length ? '' : ' disabled'}>${opts.join('')}</select>`
    + `<span class="admin-toggle-sub" data-primary-loaded>${_esc(now)}</span></span></div>`
    + `<div class="set-hint admin-toggle-sub">Roles left on "${_esc(LOADED_LABEL)}" use the model loaded here, so background work never swaps models.</div></div>`;
}

function _render() {
  const list = _q('#set-roles-list');
  if (!list || !_roles) return;
  const rows = (_order.length ? _order : Object.keys(_roles)).map(r => _roleHtml(r)).join('');
  list.innerHTML = `${_primaryHtml()}<table class="set-table roles-table" aria-label="Model roles"><thead><tr>
    <th scope="col">Role</th><th scope="col">Model</th><th scope="col">Fallbacks</th><th scope="col">Status</th>
    </tr></thead><tbody>${rows}</tbody></table>`;
  _repending();
}

function _repending() {
  import('../settings/toolPages.js?v=20261027b9').then(m => m.reapplySettingPending?.()).catch(() => {});
}


let _loadPromise = null;

/** Load and render rows. Concurrent call returns running load's promise. */
export function loadRoles() {
  if (_loading && _loadPromise) return _loadPromise;
  _loading = true;
  _loadPromise = _loadRoles().finally(() => { _loading = false; });
  return _loadPromise;
}

async function _loadRoles() {
  if (!_modal && typeof document !== 'undefined') _modal = document.getElementById('settings-modal');
  const list = _q('#set-roles-list');
  try {
    const [roles, eps, settings] = await Promise.all([
      apiJson('/api/model-hosts/roles'),
      apiJson('/api/model-endpoints'),
      apiJson('/api/auth/settings'),
      loadSpecs().catch(() => null),
    ]);
    _roles = roles.roles || {};
    _primary = roles.primary || null;
    _order = roles.order || Object.keys(_roles);
    _endpoints = Array.isArray(eps) ? eps : [];
    _settings = settings || {};
    _render();
  } catch (err) {
    renderError(list, { text: 'Roles could not be loaded.', error: err, onRetry: () => loadRoles() });
  }
}

const _FOCUS_ATTRS = ['data-role-pick', 'data-fb-pick', 'data-fb-remove', 'data-fb-add', 'data-role-options'];

function _renderRow(role, opts = {}) {
  const row = _q(`.role-row[data-role="${role}"]`);
  if (!row) { _render(); return; }
  const active = document.activeElement;
  let focusSel = '';
  let focusIdx = -1;
  if (active && row.contains(active)) {
    const attr = _FOCUS_ATTRS.find(a => active.hasAttribute(a));
    if (attr) {
      const val = active.getAttribute(attr);
      focusSel = val ? `[${attr}="${CSS.escape(val)}"]` : `[${attr}]`;
      focusIdx = Array.from(row.querySelectorAll(focusSel)).indexOf(active);
    }
  }
  const tmp = document.createElement('tbody');
  tmp.innerHTML = _roleHtml(role, opts);
  const fresh = tmp.firstElementChild;
  if (!fresh) return;
  row.replaceWith(fresh);
  _refreshStatus(role);
  if (focusSel) {
    const again = fresh.querySelectorAll(focusSel)[Math.max(0, focusIdx)];
    if (again && typeof again.focus === 'function') again.focus();
  }
  _repending();
}

function _refreshStatus(except = '') {
  _modal?.querySelectorAll('.roles-col-status').forEach(cell => {
    const r = cell.closest('.role-row')?.dataset.role;
    if (r && r !== except && _roles?.[r]) cell.innerHTML = _statusHtml(r, _roles[r]);
  });
}

function _fallbacksFrom(row) {
  return Array.from(row.querySelectorAll('[data-role-fallback]')).map(fb => ({
    endpoint_id: fb.dataset.fbEndpoint || '',
    model: fb.dataset.fbModel || '',
  }));
}

async function _confirmEmbeddings() {
  const text = 'Stored vectors (memories, wiki sections, tool index) were made by the current embeddings model. '
    + 'After the change they are rebuilt with the new one; search is incomplete until that finishes. Change it and re-index now?';
  return uiModule.styledConfirm(text, { title: 'Change the embeddings model', confirmText: 'Change and re-index' });
}

/** Vision / Image: the picker's Off entry is the role's on-off switch; any other pick turns it on. */
async function _saveSwitch(role, on) {
  const key = OFF_SWITCH[role];
  if (!key || _isOff(role) === !on) return true;
  try {
    await postSettings({ [key]: on });
    _settings = { ..._settings, [key]: on };
    return true;
  } catch (err) {
    _msg(errorText(err, 'Not saved.'), true);
    _renderRow(role);
    return false;
  }
}

async function _saveRole(role, { fallbacksOnly = false, fallbacks = null } = {}) {
  const row = _q(`.role-row[data-role="${role}"]`);
  if (!row) return;
  const picked = row.querySelector('[data-role-pick]')?.value || '';
  if (!fallbacksOnly && OFF_SWITCH[role]) {
    if (picked === OFF_PICK) {
      if (await _saveSwitch(role, false)) { _renderRow(role); _msg('Saved'); }
      return true;
    }
    if (!await _saveSwitch(role, true)) return false;
  }
  let { endpoint_id: endpointId, model } = _splitPick(picked);
  if (fallbacksOnly) {
    const cfg = _roles?.[role]?.configured || {};
    endpointId = cfg.endpoint_id || '';
    model = cfg.model || '';
  } else if (endpointId && !model) return;
  const body = { role, endpoint_id: endpointId, model };
  if (_roles?.[role]?.has_fallbacks) body.fallbacks = (fallbacks || _fallbacksFrom(row)).filter(f => f.endpoint_id && f.model);
  if (role === 'embeddings' && !fallbacksOnly) {
    const before = _roles?.embeddings?.configured || {};
    if ((before.endpoint_id || '') !== endpointId || (before.model || '') !== model) {
      if (!await _confirmEmbeddings()) { _renderRow(role); return; }
    }
  }
  try {
    _msg('Saving…');
    const out = await apiJson('/api/model-hosts/roles', { body });
    _roles = out.roles || _roles;
    _primary = out.primary || _primary;
    _renderRow(role);
    _msg('Saved');
    if (role === 'embeddings' && !fallbacksOnly) await startReindex('embeddings');
    try { window.modelsModule?.refreshModels?.(true); } catch (_) {}
    if (role === 'main' && !fallbacksOnly) document.dispatchEvent(new CustomEvent('outis:default-chat-changed'));
    return true;
  } catch (err) {
    _msg(errorText(err, 'Not saved.'), true);
    loadRoles();
    return false;
  }
}


function _reindexHtml(job) {
  if (!job) return '';
  const head = job.state === 'running' ? 'Re-indexing…' : job.state === 'error' ? 'Re-index finished with errors' : 'Re-index done';
  const steps = (job.steps || []).map(s => {
    const what = s.state === 'done' ? `${s.count || 0}` : s.state === 'partial' ? `${s.count || 0}, partial: Re-index again for the rest` : s.state === 'skipped' ? 'skipped' : s.state === 'error' ? 'failed' : s.state === 'running' ? (s.count ? `${s.count}…` : 'working…') : 'waiting';
    const note = (s.state === 'error' || s.state === 'partial') && s.note
      ? `<span class="admin-toggle-sub reindex-step-note">${_esc(s.note)}</span>` : '';
    return `<li class="reindex-step" data-step-state="${_esc(s.state)}"><span>${_esc(s.label)}</span><span class="reindex-step-state" title="${_esc(s.note || '')}">${_esc(what)}</span>${note}</li>`;
  }).join('');
  return `<div class="reindex-card-head"><span>${_esc(head)}</span>${job.state === 'running' ? '' : '<button type="button" class="admin-btn-sm" data-reindex-close>Close</button>'}</div><ul class="reindex-steps">${steps}</ul>`;
}

function _showReindex(job) {
  const card = _q('#set-reindex-card');
  if (!card) return;
  card.hidden = !job;
  card.innerHTML = _reindexHtml(job);
}

/** Follow a running job on its `embed_reindex` status pings, plus a slow backstop. */
function _followReindex() {
  const first = !_reindexUnsub;
  if (first) {
    _reindexUnsub = liveSubscribe('status', (ping) => {
      if (ping.resync || (ping.what || []).includes('embed_reindex')) _pollReindex();
    });
  }
  clearTimeout(_pollTimer);
  _pollTimer = setTimeout(_pollReindex, first ? REINDEX_FIRST_READ_MS : liveConnected() ? BACKSTOP_MS : REINDEX_FEED_DOWN_MS);
}

function _unfollowReindex() {
  clearTimeout(_pollTimer);
  _pollTimer = null;
  if (_reindexUnsub) { _reindexUnsub(); _reindexUnsub = null; }
}

async function _pollReindex() {
  clearTimeout(_pollTimer);
  try {
    const st = await apiJson('/api/reindex');
    _showReindex(st.job);
    if (st.running && _q('#set-reindex-card')) _followReindex();
    else _unfollowReindex();
  } catch (_) {
    if (_q('#set-reindex-card')) _followReindex(); else _unfollowReindex();
  }
}

/** Start re-index job, follow on Roles page. */
export async function startReindex(reason = '') {
  try {
    const st = await apiJson('/api/reindex', { body: { reason } });
    _showReindex(st.job);
    if (st.running) _followReindex();
  } catch (err) {
    _msg(`Re-index not started: ${err.message}`, true);
  }
}


async function _savePrimary(value) {
  try {
    _msg('Saving…');
    await postSettings({ primary_model_host: value });
    await loadRoles();
    _msg('Saved');
  } catch (err) {
    _msg(errorText(err, 'Not saved.'), true);
    loadRoles();
  }
}

function _onChange(e) {
  if (e.target.matches('[data-primary-pick]')) { _savePrimary(e.target.value); return; }
  const row = e.target.closest('.role-row');
  if (!row) return;
  const role = row.dataset.role;
  if (e.target.matches('[data-fb-pick]')) {
    const pick = _splitPick(e.target.value);
    if (!pick.endpoint_id || !pick.model) { _renderRow(role); return; }
    _saveRole(role, { fallbacksOnly: true, fallbacks: [..._fallbacksFrom(row), pick] });
    return;
  }
  if (e.target.matches('[data-role-pick]')) _saveRole(role);
}

function _openOptions(role, opener) {
  const chain = _roles?.[role] || {};
  let card = null;
  const drawer = openDrawer({ id: `role-${role}`, title: `${chain.label || role} options`, subtitle: chain.help || '', opener,
    onClose: () => { if (card) card.dispose(); } });
  if (!drawer) return;
  drawer.body.classList.add('set-grammar');
  const box = document.createElement('div');
  box.dataset.roleDrawer = role;
  drawer.body.append(box);
  card = renderCard(`role.${role}`, box, { mode: 'drawer', bare: true });
  if (role === 'vision') _visionHostCap(drawer.body, chain);
  return card;
}

/** Vision drawer: the serving host's own image cap (tokens), read-only; set on its Server tab. */
async function _visionHostCap(body, chain) {
  const epId = chain?.effective?.endpoint_id || chain?.configured?.endpoint_id || '';
  if (!epId) return;
  let host = null;
  try { host = await apiJson(`/api/model-hosts/${encodeURIComponent(epId)}`); } catch (_) { return; }
  if (!host || !body.isConnected) return;
  const tokens = Number(host.options?.vision_max_tokens || 0);
  const line = document.createElement('div');
  line.className = 'settings-row';
  line.dataset.roleVisionHostCap = '';
  line.innerHTML = `<span class="settings-label">Largest image on ${_esc(host.name || epId)}</span>`
    + `<span class="admin-toggle-sub" style="margin:0;flex:1">${tokens ? `${tokens.toLocaleString()} tokens; a bigger photo is shrunk again before sending` : 'no limit set'} (Models window, the host's Server tab)</span>`;
  body.append(line);
}

const OPTION_KEYS = {
  vision: ['vision_max_image_side', 'vision_resize_retry', 'vision_evidence_images', 'vision_evidence_frames', 'image_model_fallback', 'image_guard_enabled'],
  image: ['image_quality', 'image_grounding_model', 'image_mask_model', ...VISUAL_KEYS],
  teacher: ['teacher_enabled', 'teacher_tier2_enabled'],
};
const SWITCH_KEYS = Object.values(OFF_SWITCH);

if (typeof document !== 'undefined') {
  onSettingsChanged(async ({ keys }) => {
    const watched = [...Object.values(OPTION_KEYS).flat(), ...SWITCH_KEYS];
    if (!_roles || !(keys || []).some(k => k === '*' || watched.includes(k))) return;
    try { _settings = (await apiJson('/api/auth/settings')) || _settings; } catch (_) { return; }
    if ((keys || []).some(k => k === '*' || SWITCH_KEYS.includes(k))) {
      for (const role of Object.keys(OFF_SWITCH)) if (_q(`.role-row[data-role="${role}"]`)) _renderRow(role);
    }
    _refreshStatus();
  });
}

/** Open Options drawer holding ``key``; resolves to field or null. */
export async function openRoleOption(key) {
  const role = Object.keys(OPTION_KEYS).find(r => OPTION_KEYS[r].includes(key));
  if (!role || !_roles) return null;
  const card = _openOptions(role, _q(`.role-row[data-role="${role}"] [data-role-options]`));
  if (card) await card.ready;
  return _q(`.set-drawer [data-setting-key="${CSS.escape(key)}"]`);
}

function _bind() {
  if (_bound || !_modal) return;
  const panel = _modal.querySelector('[data-settings-panel="roles"]');
  if (!panel) return;
  _bound = true;
  panel.addEventListener('change', _onChange);
  // Fallback picker: Escape or leaving it cancels
  panel.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || !e.target.matches?.('[data-fb-pick]')) return;
    e.preventDefault();
    e.stopPropagation();
    const role = e.target.closest('.role-row')?.dataset.role;
    if (role) { _renderRow(role); _q(`.role-row[data-role="${role}"] [data-fb-add]`)?.focus(); }
  });
  panel.addEventListener('focusout', (e) => {
    if (!e.target.matches?.('[data-fb-pick]')) return;
    const picker = e.target;
    setTimeout(() => {
      if (!picker.isConnected || picker.contains(document.activeElement)) return;
      const role = picker.closest('.role-row')?.dataset.role;
      if (role) _renderRow(role);
    }, 0);
  });
  panel.addEventListener('click', (e) => {
    if (e.target.closest('[data-reindex-close]')) { _showReindex(null); return; }
    if (e.target.closest('[data-role-reindex]')) { startReindex('manual'); return; }
    const row = e.target.closest('.role-row');
    if (!row) return;
    const role = row.dataset.role;
    const options = e.target.closest('[data-role-options]');
    if (options) { _openOptions(role, options); return; }
    if (e.target.closest('[data-fb-add]')) {
      if (!_roles?.[role]) return;
      _renderRow(role, { picking: true });
      _q(`.role-row[data-role="${role}"] [data-fb-pick]`)?.focus();
      return;
    }
    const remove = e.target.closest('[data-fb-remove]');
    if (remove) {
      const before = _fallbacksFrom(row);
      const idx = Number(remove.closest('[data-role-fallback]')?.dataset.roleFallback);
      const after = before.filter((_, i) => i !== idx);
      _saveRole(role, { fallbacksOnly: true, fallbacks: after }).then(ok => {
        if (ok) uiModule.undoToastFor('Fallback removed', () => _saveRole(role, { fallbacksOnly: true, fallbacks: before }));
      });
    }
  });
  window.addEventListener('ge:model-endpoints-updated', () => { if (_roles) loadRoles(); });
}

/** Settings shell hook: Roles tab opened. */
export function openRolesPanel(modalEl) {
  _modal = modalEl || document.getElementById('settings-modal');
  _bind();
  _pollReindex();
  return loadRoles();
}

export default { openRolesPanel, loadRoles, startReindex, modelsForRole, openRoleOption };
