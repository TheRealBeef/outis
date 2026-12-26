import { renderStepStrip } from './wizards/stepStrip.js';
import { renderError } from '../ui/widgets/panelStates.js';
import { apiJson } from '../ui/boot/http.js';
import { el } from '../ui/widgets/dom.js';

const STEPS = [
  { id: 'host', label: 'Host' },
  { id: 'roles', label: 'Roles' },
  { id: 'integrations', label: 'Integrations' },
  { id: 'done', label: 'Done' },
];
const SHOWN_ROLES = ['main', 'utility', 'lookout', 'task', 'vision', 'image', 'research', 'embeddings'];
const REDIRECT_PARAM = 'setup';

let _modal = null;
let _status = null;
let _step = 'host';
let _skipped = new Set();
let _loading = null;
let _closeSettings = null;

function _q(sel) { return _modal ? _modal.querySelector(sel) : null; }

function _msg(text, bad = false) {
  const el = _q('#set-setup-msg');
  if (!el) return;
  el.textContent = text || '';
  el.style.color = bad ? 'var(--red)' : '';
  if (text && !bad) setTimeout(() => { if (el.textContent === text) el.textContent = ''; }, 2500);
}

async function _loadStatus() {
  _status = await apiJson('/api/setup/status');
  return _status;
}

async function _saveProgress() {
  try {
    await apiJson('/api/setup/progress', { body: { step: _step, skipped: [..._skipped], done: _step === 'done' } });
  } catch (e) {
    _msg(e.message || 'Not saved', true);
  }
}

function _openWizard(id) {
  return import('./wizards/wizardRunner.js')
    .then(m => m.openWizard(id, { allowHidden: true, onClose: () => _refresh() }))
    .catch(e => _msg(e.message || String(e), true));
}

function _button(cls, label, onClick) {
  const b = el('button', cls, label);
  b.type = 'button';
  b.addEventListener('click', onClick);
  return b;
}

function _goTab(tab, label) {
  const a = el('a', 'setup-chain-link', label);
  a.href = '#';
  a.dataset.goSettingsTab = tab;
  a.addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();
    (_modal || document).querySelector(`[data-settings-tab="${tab}"]`)?.click();
  });
  return a;
}

/** Status row: title, current state, action. */
function _row(id, title, state, ok, ...actions) {
  const row = el('div', 'settings-row setup-chain-row');
  row.dataset.item = id;
  const text = el('div', 'setup-chain-text');
  text.appendChild(el('div', 'settings-label', title));
  const st = el('div', 'admin-toggle-sub setup-chain-state' + (ok ? ' is-ok' : ''), state);
  text.appendChild(st);
  row.appendChild(text);
  actions.filter(Boolean).forEach(a => row.appendChild(a));
  return row;
}

function _names(list) {
  const names = (list || []).filter(Boolean);
  return names.length ? ': ' + names.join(', ') : '';
}

// ── steps ───────────────────────────────────────────────────────

function _hostStep(body) {
  const hosts = _status.hosts || [];
  const on = hosts.filter(h => h.enabled);
  const up = on.filter(h => h.up);
  const down = on.filter(h => !h.up);
  body.appendChild(el('div', 'admin-toggle-sub setup-chain-intro',
    'What runs your models: a server on your network (LM Studio, llama.cpp, Ollama, vLLM) or a cloud API with a key. '
    + 'The wizard tests it before it is added and asks what it should do.'));
  const label = h => `${h.name} (${h.kind === 'cloud' ? 'cloud API' : 'server'})`;
  const parts = [];
  if (up.length) parts.push(`${up.length} answering${_names(up.map(label))}`);
  if (down.length) parts.push(`${down.length} not answering${_names(down.map(label))}`);
  const state = on.length ? parts.join('. ') : 'No model host yet. Outis needs one to chat.';
  body.appendChild(_row('host', 'Model hosts', state, up.length > 0,
    _button('admin-btn-sm setup-chain-add-host', on.length ? 'Add another host…' : 'Add host…', () => _openWizard('model_host')),
    _goTab('hosts', 'Hosts page')));
}

function _rolesStep(body) {
  body.appendChild(el('div', 'admin-toggle-sub setup-chain-intro',
    'Which model does which job. The host wizard already set the roles you ticked; an unset role shows what it uses instead. '
    + 'Other roles (Approval reviewer, Teacher) and every change are on the Roles page.'));
  const roles = (_status.roles || []).filter(r => SHOWN_ROLES.includes(r.role));
  const list = el('div', 'setup-chain-roles');
  roles.forEach(r => {
    const value = r.set ? (r.model ? `${r.model} on ${r.host}` : `${r.host}: no model picked`)
      : r.effective ? `Not set (uses ${r.effective})`
        : r.role === 'embeddings' ? 'Built-in embedder' : 'Not set';
    const line = el('div', 'setup-chain-role' + (r.set && r.model ? ' is-set' : ''));
    line.dataset.role = r.role;
    line.append(el('span', 'setup-chain-role-label', r.label), el('span', 'setup-chain-role-value', value));
    list.appendChild(line);
  });
  body.appendChild(list);
  const open = _goTab('roles', 'Open the Roles page');
  open.classList.add('admin-btn-add', 'setup-chain-open-roles');
  const row = el('div', 'settings-row setup-chain-actions');
  row.appendChild(open);
  body.appendChild(row);
}

function _integrationsStep(body) {
  body.appendChild(el('div', 'admin-toggle-sub setup-chain-intro',
    'All optional. Each wizard tests the connection before it saves anything.'));
  const s = _status;
  const email = s.email || {};
  body.appendChild(_row('email', 'Email',
    email.count ? `${email.count} account${email.count === 1 ? '' : 's'}${_names(email.names)}` : 'No account yet.',
    !!email.count, _button('admin-btn-sm setup-chain-start', 'Set up…', () => _openWizard('email_account'))));
  const tt = s.ticktick || {};
  body.appendChild(_row('ticktick', 'TickTick', tt.connected ? 'Connected.' : 'Not connected.', !!tt.connected,
    _button('admin-btn-sm setup-chain-start', 'Set up…', () => _openWizard('ticktick'))));
  const mcp = s.mcp || {};
  body.appendChild(_row('mcp', 'Tool servers (MCP)',
    mcp.count ? `${mcp.count} added${_names(mcp.names)}` : 'None added.', !!mcp.count,
    _button('admin-btn-sm setup-chain-start', 'Set up…', () => _openWizard('mcp_server'))));
}

/** What is still unset, from live status. Host-fallback roles count. */
export function notSetUp(st) {
  const s = st || {};
  const out = [];
  if (s.needs_host) out.push('Model host');
  else (s.roles || []).filter(r => SHOWN_ROLES.includes(r.role) && !r.set && !r.effective)
    .forEach(r => out.push(`${r.label || r.role} role`));
  if (!(s.email || {}).count) out.push('Email');
  if (!(s.ticktick || {}).connected) out.push('TickTick');
  if (!(s.mcp || {}).count) out.push('Tool servers');
  return out;
}

function _doneStep(body) {
  const box = el('div', 'wizard-done setup-chain-done');
  box.setAttribute('role', 'status');
  const skipped = STEPS.filter(st => _skipped.has(st.id)).map(st => st.label);
  const missing = notSetUp(_status);
  box.appendChild(el('div', 'wizard-done-title', 'Set up is done'));
  const summary = el('div', 'wizard-done-text setup-chain-summary', missing.length
    ? `Not set up: ${missing.join(', ')}. Pick any of it up from here later.`
    : 'Everything on this list is connected or chosen.');
  box.appendChild(summary);
  if (skipped.length) box.appendChild(el('div', 'wizard-done-text setup-chain-skipped', `Skipped: ${skipped.join(', ')}.`));
  if (_status.needs_host) {
    box.appendChild(el('div', 'wizard-done-text setup-chain-warn', 'There is still no model host, so chats cannot answer yet.'));
  }
  const next = el('ul', 'setup-chain-next');
  [
    ['Turn agent tools on or off.', ['tools', 'Agent Tools']],
    ['More guided flows (personas, automations, skills, research runs, email rules): the Wizards card below.', null],
    ['How Lookout, the side reviewer, behaves.', ['lookout', 'Lookout']],
  ].forEach(([text, link]) => {
    const li = el('li', '', text + (link ? ' ' : ''));
    if (link) li.appendChild(_goTab(link[0], link[1]));
    next.appendChild(li);
  });
  box.appendChild(next);
  body.appendChild(box);
}

/** Done closes Settings on new chat. */
async function _startChat() {
  try { _closeSettings?.(); } catch (_) {}
  try {
    const m = await import('../chat/picker.js');
    await m.startNewChat({ materialize: false });
  } catch (e) { console.warn('New chat failed', e); }
}

const RENDER = { host: _hostStep, roles: _rolesStep, integrations: _integrationsStep, done: _doneStep };

function _index(id) { return Math.max(0, STEPS.findIndex(s => s.id === id)); }

function _strip() {
  const host = _q('#set-setup-strip');
  if (!host) return;
  renderStepStrip(host, STEPS, _index(_step), {});
  host.querySelectorAll('.wizard-strip-step').forEach((li) => {
    if (_skipped.has(li.dataset.step) && li.dataset.step !== _step) {
      li.classList.remove('is-done');
      li.classList.add('is-skipped');
      li.title = 'Skipped';
    }
  });
  if (_step === 'done') {
    host.querySelectorAll('.wizard-strip-step.is-current').forEach(li => { li.classList.remove('is-current'); li.classList.add('is-done'); });
    const where = host.querySelector('.wizard-strip-where');
    if (where) where.textContent = 'Done';
  }
}

let _moves = 0;

async function _go(step, { skip = false } = {}) {
  _moves += 1;
  if (skip) _skipped.add(_step);
  else if (step !== _step && _index(step) > _index(_step)) _skipped.delete(_step);
  _step = step;
  await _saveProgress();
  _render();
}

function _foot() {
  const foot = _q('#set-setup-foot');
  if (!foot) return;
  foot.replaceChildren();
  const i = _index(_step);
  if (_step === 'done') {
    foot.appendChild(_button('admin-btn-sm setup-chain-back', 'Back', () => _go(STEPS[i - 1].id)));
    foot.appendChild(el('span', 'setup-chain-spacer'));
    foot.appendChild(_button('admin-btn-sm setup-chain-restart', 'Start over', () => {
      _skipped = new Set();
      _go('host');
    }));
    foot.appendChild(_button('admin-btn-add setup-chain-start-chat', 'Start a chat', _startChat));
    return;
  }
  if (i > 0) foot.appendChild(_button('admin-btn-sm setup-chain-back', 'Back', () => _go(STEPS[i - 1].id)));
  foot.appendChild(el('span', 'setup-chain-spacer'));
  foot.appendChild(_button('admin-btn-sm setup-chain-skip', 'Skip', () => _go(STEPS[i + 1].id, { skip: true })));
  const next = _button('admin-btn-add setup-chain-next', STEPS[i + 1].id === 'done' ? 'Finish' : 'Next',
    () => _go(STEPS[i + 1].id));
  if (_step === 'host' && _status.needs_host) {
    next.disabled = true;
    next.title = 'Add a host first, or skip this step';
  }
  foot.appendChild(next);
}

function _render() {
  const body = _q('#set-setup-body');
  if (!body || !_status) return;
  _strip();
  body.replaceChildren();
  body.dataset.step = _step;
  RENDER[_step](body);
  _foot();
}

async function _refresh() {
  if (!_modal) return;
  try {
    await _loadStatus();
    _render();
  } catch (e) {
    renderError(_q('#set-setup-body'), { text: 'Set-up status could not be loaded.', error: e, onRetry: _refresh });
  }
}

/** Settings shell: the Set up page was opened. Resumes the saved step. */
export async function openSetupPanel(modalEl, { close } = {}) {
  _modal = modalEl || document.getElementById('settings-modal');
  if (typeof close === 'function') _closeSettings = close;
  if (_loading) return _loading;
  _loading = (async () => {
    const moves = _moves;
    try {
      const st = await _loadStatus();
      if (moves !== _moves) return;
      const p = st.progress || {};
      _step = STEPS.some(s => s.id === p.step) ? p.step : 'host';
      _skipped = new Set(p.skipped || []);
      _render();
    } catch (e) {
      renderError(_q('#set-setup-body'), { text: 'Set-up status could not be loaded.', error: e, onRetry: () => openSetupPanel(_modal) });
    }
  })().finally(() => { _loading = null; });
  return _loading;
}

/** On load: ``?setup=1`` (sent by the login page) opens Settings > Set up. */
export function handleSetupRedirect({ openSettings } = {}) {
  let sp;
  try { sp = new URLSearchParams(window.location.search); } catch (_) { return; }
  if (!sp.has(REDIRECT_PARAM)) return;
  sp.delete(REDIRECT_PARAM);
  const rest = sp.toString();
  window.history.replaceState(null, '', window.location.pathname + (rest ? `?${rest}` : '') + window.location.hash);
  const go = () => apiJson('/api/auth/status')
    .then((d) => {
      if (!d.is_admin) return;
      window._isAdmin = true;
      openSettings?.('setup');
    })
    .catch(() => {});
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', go, { once: true });
  else go();
}

export default { openSetupPanel, handleSetupRedirect };
