// Keys window, `manage_vault show` reveal card, `propose` card. SECURITY: values only via own reveal fetch (after
// re-auth when signed in); emptied on hide; fields masked, form-less, cleared after save (no password-manager
// capture).

import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { registerToastReplay } from '../ui/widgets/toastCenter.js';
import { buildToolWindow, closeToolWindow } from '../ui/window/shell.js';
import { renderLoading, renderError, emptyHtml, errorText } from '../ui/widgets/panelStates.js';
import { fitTabRow } from '../ui/widgets/libraryChrome.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { subscribe as liveSubscribe, connected as liveConnected } from '../ui/live.js';
import { BACKSTOP_MS } from '../ui/widgets/statusChip.js';
import { copyText } from '../ui/widgets/clipboard.js';

export const REVEAL_HIDE_MS = 30000;
const API = '/api/keyvault';
const ID = 'vault-modal';

const ICONS = {
  lock: 'key-round',
  list: 'list',
  trash: 'trash-2',
  log: 'file-clock',
  plus: 'plus',
  search: 'search',
  back: 'chevron-left',
  user: 'user',
  key: 'key-round',
  terminal: 'terminal',
  inbox: 'inbox',
  copy: 'copy',
};
const KIND_ICON = { login: 'user', key: 'key', ssh: 'terminal' };
const KIND_LABEL = { login: 'Login', key: 'Key / token', ssh: 'SSH key' };
const KIND_HINT = {
  login: 'Username and password. The agent binds both by name: secrets={"USER": "name.username", "PASS": "name.password"}, or sends them as http Basic auth ("Basic name").',
  key: 'One value: an API key or token. The agent gets it as a variable in bash / python or as a request header.',
  ssh: 'A private key (and its passphrase if it has one). bash / python get a key file; the variable holds its path.',
};
const VALUE_LABEL = { login: 'Password', key: 'Value', ssh: 'Private key' };
export function icon(name, size = 14) {
  return drawIcon(ICONS[name] || name, { size });
}

const SCOPE_HINT = {
  shell: 'bash / python get it as an environment variable',
  ssh: 'bash / python get a private key file; the variable holds its path',
  http: 'web_fetch / api_call send it as a request header, only to a host in Hosts',
  mcp: 'not supported yet: no MCP tool takes entries',
};
const FLAG_TEXT = {
  use_without_asking: ['Use without asking', 'On: uses run without an approval card, until the run reads outside content '
    + '(web, email, files, MCP; the agent\'s own shell output does not count). '
    + 'Hosts the command reaches without naming them are not checked.'],
  agent_may_read: ['Agent may read', 'On: show sends the value to the model (and its provider); it stays in this chat\'s log '
    + 'and the agent can repeat it in a reply.'],
};
const _byWord = (by) => ({ user: 'you', agent: 'the agent' }[by] || by);
const HOSTS_HINT = 'Refused: a command that names another host. Not checked: hosts it reaches without naming them. Empty: any host.';
const AUDIT_WORDS = {
  create: 'added', rotate: 'rotated', update: 'changed', delete: 'moved to Trash', restore: 'restored',
  purge: 'deleted for good', reveal: 'revealed', reveal_card: 'reveal card sent', use: 'used', use_not_run: 'use refused, not run',
  rename: 'moved to the renamed user', restore_backup: 'values restored from a backup',
  propose: 'proposed', propose_denied: 'proposal denied', auto_store: 'stored: auto', unlock: 'unlocked', unlock_failed: 'unlock refused (wrong password)',
  scan: 'checked the wiki and memory for passwords',
};

// Value field: masked textarea (keeps SSH key newlines), never password field or form; blurred where unmaskable.
// Ctrl+Enter saves.
const _MASK = typeof CSS !== 'undefined' && typeof CSS.supports === 'function' && CSS.supports('-webkit-text-security', 'disc');
function _valueInput(name, placeholder, label, style = '', required = true) {
  const css = `${_MASK ? '-webkit-text-security:disc;' : 'filter:blur(4px);'}resize:vertical;min-height:2.4em;font-family:inherit;${style}`;
  return `<textarea class="todo-input" name="${name}" rows="2" autocomplete="off" autocapitalize="off"`
    + ` autocorrect="off" spellcheck="false" wrap="off" data-1p-ignore="true" data-lpignore="true" data-bwignore="true" data-form-type="other" data-vault-value`
    + `${required ? ' required' : ''}${placeholder ? ` placeholder="${esc(placeholder)}"` : ''} aria-label="${esc(label)}" style="${css}"></textarea>`;
}
function _saveKey(ev) {
  if (ev.key !== 'Enter' || ev.isComposing) return false;
  return ev.target?.tagName !== 'TEXTAREA' || ev.ctrlKey || ev.metaKey;
}

const _json = (path, opts = {}) => apiJson(API + path, opts);
const _post = (path, body) => _json(path, { method: 'POST', body: body || {} });
const _patch = (path, body) => _json(path, { method: 'PATCH', body: body || {} });
const _del = (path) => _json(path, { method: 'DELETE' });
const _enc = encodeURIComponent;

function _fail(e, fallback) { uiModule.showToast(errorText(e, fallback), { kind: 'error', duration: 4000, source: 'Keys' }); }

function _when(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? String(iso) : fmtDateTime(d);
}

function _hosts(text) {
  return String(text || '').split(/[\s,]+/).map(s => s.trim()).filter(Boolean);
}


/** Show `value` in `codeEl` until hide(). Returns { hide(), copy() }; hide drops the value. */
const VALUE_STYLE = 'white-space:pre-wrap;word-break:break-all;padding:6px 8px;border:var(--border-width) solid var(--border);'
  + 'border-radius:6px;background:var(--bg);max-height:12em;overflow:auto;font-family:inherit;flex-shrink:0;';

export function showValue(codeEl, value, { onHide = null, hideMs = REVEAL_HIDE_MS, clearMs = REVEAL_HIDE_MS } = {}) {
  let secret = String(value ?? '');
  codeEl.textContent = secret;
  codeEl.hidden = false;
  codeEl.style.display = 'block';
  let timer = null;
  let watch = null;
  const hide = () => {
    if (secret === null) return;
    secret = null;
    clearTimeout(timer);
    if (watch) { watch.disconnect(); watch = null; }
    codeEl.textContent = '';
    codeEl.hidden = true;
    codeEl.style.display = 'none';
    try { onHide?.(); } catch (_) { /* caller gone */ }
  };
  timer = setTimeout(hide, hideMs);
  if (typeof MutationObserver !== 'undefined' && document.body) {
    watch = new MutationObserver(() => { if (!codeEl.isConnected) hide(); });
    watch.observe(document.body, { childList: true, subtree: true });
  }
  const copy = async () => {
    if (secret === null) return false;
    try { await copyText(secret); }
    catch (_) { uiModule.showToast('Copy did not work in this browser; select the text instead.', { kind: 'warning', history: false }); return false; }
    _clearClipboardLater(secret, clearMs);
    uiModule.showToast(`Copied; clipboard cleared in ${Math.round(clearMs / 1000)} s`, { history: false });
    return true;
  };
  return { hide, copy, shown: () => secret !== null };
}

/** Best effort: clear clipboard `ms` after copy (only if still the value when readable). */
let _clipTimer = null;
function _clearClipboardLater(value, ms) {
  clearTimeout(_clipTimer);
  let pending = String(value);
  const attempt = async () => {
    if (pending === null) return;
    try {
      let mayRead = false;
      try { mayRead = (await navigator.permissions?.query({ name: 'clipboard-read' }))?.state === 'granted'; } catch (_) { /* no query */ }
      if (mayRead && (await navigator.clipboard.readText()) !== pending) { pending = null; return; }
      await copyText('');
      pending = null;
    } catch (_) {
      window.addEventListener('focus', () => { attempt(); }, { once: true });
    }
  };
  _clipTimer = setTimeout(attempt, ms);
}


/** Run `fn`; on 428 (not unlocked) ask for the account password once, unlock, run again. */
async function _withUnlock(fn) {
  try { return await fn(); } catch (e) {
    if (e?.status !== 428) throw e;
  }
  const password = await uiModule.styledPrompt('Type your account password to show or copy Keys values for the next few minutes.', {
    title: 'Unlock Keys', confirmText: 'Unlock', inputType: 'password', maxLength: 200,
  });
  if (!password) { const e = new Error('Not unlocked.'); e.quiet = true; throw e; }
  await _post('/unlock', { password });
  return fn();
}

function _revealFail(e, fallback) { if (!e?.quiet) _fail(e, fallback); }


const S = {
  view: 'entries',
  q: '',
  entries: [],
  trash: [],
  proposals: [],
  scan: null,
  scopes: ['shell', 'http', 'ssh', 'mcp'],
  selected: null,
  addKind: 'login',
};
let _win = null;
let _escSync = null;
let _shown = null;
let _scanTimer = null;
let _scanUnsub = null;
const SCAN_FIRST_READ_MS = 1000;  // a ping sent before the feed opened is lost
const SCAN_FEED_DOWN_MS = 3000;

const $ = (sel) => _win?.modal.querySelector(sel) || null;

export function isVaultOpen() {
  return !!(_win?.isOpen() && isWindowShown(_win.modal));
}

/** Open Keys window. */
export async function openVault(opts = {}) {
  if (opts.view) S.view = opts.view;
  else if (opts.proposal) S.view = 'proposals';
  else if (opts.name) S.view = 'entries';
  if (_win?.isOpen()) {
    _win.modal.classList.remove('hidden');
  } else {
    _build();
  }
  await _load();
  if (opts.name) _select(opts.name);
  else if (opts.proposal) _select(`p:${opts.proposal}`);
}

export function closeVault() {
  const modal = _win?.modal || document.getElementById(ID);
  _teardown();
  if (modal && !closeToolWindow(modal)) modal.remove();
}

function _teardown() {
  _hideValue();
  if (_escSync) { _escSync.drop(); _escSync = null; }
  _stopScanFollow();
  S.selected = null;
  S.q = '';
  _win = null;
}

function _hideValue() {
  if (_shown) { _shown.hide(); _shown = null; }
}

function _build() {
  _win = buildToolWindow({
    id: ID, titleId: `${ID}-title`, closeId: `${ID}-close`,
    title: 'Keys', icon: icon('lock', 14),
    contentClass: 'todos-modal-content vault-modal-content',
    onClose: () => closeVault(),
    body: `
      <div class="todos-layout vault-layout">
        <nav class="todos-nav" aria-label="Keys views"></nav>
        <section class="todos-main">
          <div class="todos-toolbar">
            <h5 class="todos-view-title" id="vault-view-title"></h5>
            <label class="todos-search">${icon('search', 12)}<input id="vault-search" type="search" placeholder="Search" aria-label="Search Keys"></label>
            <button type="button" class="btn btn-primary btn-sm" id="vault-add-btn" title="Add a login, key or SSH key">${icon('plus', 13)}<span>New key</span></button>
            <button type="button" class="memory-toolbar-btn danger" id="vault-empty-trash" hidden>Empty trash</button>
          </div>
          <div class="todos-banner" id="vault-intro">${icon('lock', 12)}<span>The agent sees names, kinds, usernames and hosts, never passwords or keys. Each use asks you unless the entry says otherwise.</span></div>
          <div class="todos-banner" id="vault-signin-off" hidden>${icon('lock', 12)}<span>Sign-in is off: a program on this computer, the agent's own python included, could act as you here, so values are not shown and entries only narrow. Turn sign-in on to reveal, copy or widen.</span></div>
          <div class="todos-banner" id="vault-scan-bar" hidden>${icon('search', 12)}<span class="vault-scan-text"></span>
            <button type="button" class="memory-toolbar-btn" id="vault-scan-btn">Find passwords in the wiki and memory</button>
            <button type="button" class="memory-toolbar-btn" id="vault-move-all" hidden>Move all to Keys</button></div>
          <div class="todos-items" id="vault-items" role="list"></div>
        </section>
        <aside class="todos-detail" id="vault-detail" hidden aria-label="Keys entry"></aside>
      </div>`,
  });
  _escSync = _win.escapeLayer(() => S.selected !== null, () => _closeDetail());
  const modal = _win.modal;
  for (const kind of ['copy', 'cut']) {
    modal.addEventListener(kind, (e) => { if (e.target?.closest?.('[data-vault-value]')) e.preventDefault(); });
  }
  modal.querySelector('#vault-search').addEventListener('input', (e) => { S.q = e.target.value.trim().toLowerCase(); _renderItems(); });
  modal.querySelector('#vault-add-btn').addEventListener('click', () => _select(''));
  modal.querySelector('#vault-empty-trash').addEventListener('click', () => _emptyTrash());
  modal.querySelector('#vault-scan-btn').addEventListener('click', () => _startScan());
  modal.querySelector('#vault-move-all').addEventListener('click', () => _moveAll());
  fitTabRow(modal.querySelector('.todos-nav'), { items: '.todos-nav-item', moreClass: 'todos-nav-item', label: 'More views' });
  modal.querySelector('.todos-nav').addEventListener('click', (e) => {
    const b = e.target.closest('[data-view]');
    if (!b) return;
    S.view = b.dataset.view;
    _closeDetail();
    _load();
  });
  modal.querySelector('#vault-items').addEventListener('click', (e) => {
    const restore = e.target.closest('[data-act="restore"]');
    if (restore) { _restore(restore.dataset.id); return; }
    const purge = e.target.closest('[data-act="purge"]');
    if (purge) { _purge(purge.dataset.id, purge.dataset.name); return; }
    const copyUser = e.target.closest('[data-act="copy-user"]');
    if (copyUser) { e.stopPropagation(); _copyText(copyUser.dataset.user, 'Username copied'); return; }
    const pAct = e.target.closest('[data-pact]');
    if (pAct) { e.stopPropagation(); _proposalAction(pAct.dataset.pid, pAct.dataset.pact); return; }
    const prow = e.target.closest('[data-pid]');
    if (prow && S.view === 'proposals') { _select(`p:${prow.dataset.pid}`); return; }
    const row = e.target.closest('[data-name]');
    if (row && S.view === 'entries') _select(row.dataset.name);
  });
}

function _renderNav() {
  const nav = $('.todos-nav');
  if (!nav) return;
  const item = (view, ic, label, count) => `<button type="button" class="todos-nav-item${S.view === view ? ' active' : ''}" data-view="${view}"`
    + `${S.view === view ? ' aria-current="true"' : ''}>${icon(ic, 13)}<span class="todos-nav-label">${label}</span>`
    + `${count != null ? `<span class="todos-nav-count">${count}</span>` : ''}</button>`;
  nav.innerHTML = `<div class="todos-nav-group">${item('entries', 'list', 'Entries', S.entries.length)}`
    + `${item('proposals', 'inbox', 'Proposed', S.proposals.length || null)}`
    + `${item('trash', 'trash', 'Trash', S.trash.length || null)}${item('audit', 'log', 'Audit log', null)}</div>`;
  const title = { entries: 'Entries', proposals: 'Proposed', trash: 'Trash', audit: 'Audit log' }[S.view];
  $('#vault-view-title').textContent = title;
  $('#vault-add-btn').hidden = S.view !== 'entries';
  $('#vault-search').closest('label').hidden = S.view === 'audit';
  $('#vault-empty-trash').hidden = !(S.view === 'trash' && S.trash.length);
  $('#vault-intro').hidden = S.view !== 'entries';
  const off = $('#vault-signin-off');
  if (off) off.hidden = !(S.view === 'entries' && S.signInOff);
  _renderScanBar();
}

async function _load() {
  const host = $('#vault-items');
  if (!host) return;
  if (!host.childElementCount) renderLoading(host);
  try {
    const [list, trash, props, scan] = await Promise.all([
      _json('/entries'), _json('/trash').catch(() => ({ trash: [] })),
      _json('/proposals').catch(() => ({ proposals: [] })), _json('/scan').catch(() => null)]);
    S.entries = list.entries || [];
    if (Array.isArray(list.scopes) && list.scopes.length) S.scopes = list.scopes;
    S.signInOff = !!list.sign_in_off;
    S.trash = trash.trash || [];
    S.proposals = props.proposals || [];
    S.scan = scan;
    _renderNav();
    if (S.view === 'audit') await _renderAudit(host);
    else _renderItems();
    if (S.selected) _renderDetail();
    if (S.scan?.running) _pollScan();
  } catch (e) {
    _renderNav();
    renderError(host, { text: errorText(e, 'Keys could not be loaded.'), error: e, onRetry: () => _load() });
  }
}

function _matches(e) {
  if (!S.q) return true;
  return [e.name, e.description, e.username, e.url, e.kind, KIND_LABEL[e.kind], ...(e.hosts || []), ...(e.tools || []),
    e.note, e.source?.label].join(' ').toLowerCase().includes(S.q);
}

function _flagsText(e) {
  return [e.use_without_asking ? 'use without asking' : '', e.agent_may_read ? 'agent may read' : ''].filter(Boolean).join(', ');
}

function _who(e) {
  const host = (e.hosts || [])[0] || '';
  if (e.kind === 'login' && e.username) return host ? `${e.username} @ ${host}` : e.username;
  return (e.hosts || []).length ? (e.hosts || []).join(', ') : 'any host';
}

function _renderItems() {
  const host = $('#vault-items');
  if (!host || S.view === 'audit') return;
  if (S.view === 'trash') {
    const rows = S.trash.filter(_matches);
    host.innerHTML = rows.length ? rows.map(t => `
      <div class="todo-row" role="listitem" data-trash="${esc(t.id)}">
        <span class="todos-list-icon" aria-hidden="true">${icon(KIND_ICON[t.kind] || 'lock', 13)}</span>
        <div class="todo-row-main">
          <div class="todo-title">${esc(t.name)}</div>
          <div class="todo-meta"><span class="todo-meta-text">Deleted ${esc(_when(t.deleted_at))}</span>
            ${t.description ? `<span class="todo-meta-text">${esc(t.description)}</span>` : ''}</div>
        </div>
        <button type="button" class="memory-toolbar-btn" data-act="restore" data-id="${esc(t.id)}">Restore</button>
        <button type="button" class="memory-toolbar-btn danger" data-act="purge" data-id="${esc(t.id)}" data-name="${esc(t.name)}">Delete forever</button>
      </div>`).join('')
      : emptyHtml({ icon: 'trash', text: S.q ? 'Nothing in the Trash matches.' : 'The Trash is empty. Deleted entries stay here 30 days.' });
    return;
  }
  if (S.view === 'proposals') {
    const rows = S.proposals.filter(_matches);
    host.innerHTML = rows.length ? rows.map(_proposalRow).join('')
      : emptyHtml({ icon: S.q ? 'search' : 'window', text: S.q ? 'No proposal matches.'
        : 'Nothing proposed. The agent proposes entries you give it in chat; the password check and "Find passwords" put what they find here.' });
    return;
  }
  const rows = S.entries.filter(_matches);
  host.innerHTML = rows.length ? rows.map(e => {
    const flags = _flagsText(e);
    return `
      <div class="todo-row${S.selected === e.name ? ' selected' : ''}" role="listitem" tabindex="0" data-name="${esc(e.name)}">
        <span class="todos-list-icon" aria-hidden="true" title="${esc(KIND_LABEL[e.kind] || '')}">${icon(KIND_ICON[e.kind] || 'lock', 13)}</span>
        <div class="todo-row-main">
          <div class="todo-title">${esc(e.name)}</div>
          <div class="todo-meta">
            <span class="todo-meta-text">${esc([_who(e), e.description, (e.tools || []).join(', ') || 'no tools', flags,
              e.last_used_at ? `used ${_when(e.last_used_at)}` : 'never used'].filter(Boolean).join(' · '))}</span>
          </div>
        </div>
        ${e.kind === 'login' && e.username ? `<button type="button" class="todo-icon-btn" data-act="copy-user" data-user="${esc(e.username)}" title="Copy username" aria-label="Copy username of ${esc(e.name)}">${icon('copy', 13)}</button>` : ''}
      </div>`;
  }).join('')
    : emptyHtml({ icon: S.q ? 'search' : 'window', text: S.q ? 'No entry matches.' : 'No entries yet. Add a login, key or SSH key with New key.' });
  host.querySelectorAll('.todo-row[data-name]').forEach(r => r.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); _select(r.dataset.name); }
  }));
}

function _sourceText(p) {
  const src = p.source || {};
  if (src.type === 'chat') return 'from the agent in a chat';
  if (src.type === 'page' || src.type === 'memory') return `found in ${src.label || src.type}`;
  return `kept out of ${src.label || src.type || 'a save'}`;
}

function _moves(p) { return ['page', 'memory'].includes(p.source?.type); }

function _proposalRow(p) {
  return `
    <div class="todo-row${S.selected === `p:${p.id}` ? ' selected' : ''}" role="listitem" tabindex="0" data-pid="${esc(p.id)}">
      <span class="todos-list-icon" aria-hidden="true">${icon(KIND_ICON[p.kind] || 'lock', 13)}</span>
      <div class="todo-row-main">
        <div class="todo-title">${esc(p.name)}</div>
        <div class="todo-meta">
          <span class="todo-meta-text">${esc(KIND_LABEL[p.kind] || p.kind)}${p.note ? ` (${esc(p.note)})` : ''}</span>
          <span class="todo-meta-text">${esc(_sourceText(p))}</span>
          ${p.username ? `<span class="todo-meta-text">${esc(p.username)}</span>` : ''}
          <span class="todo-meta-text">${esc(_when(p.created_at))}</span>
        </div>
      </div>
      <button type="button" class="memory-toolbar-btn" data-pact="approve" data-pid="${esc(p.id)}">${_moves(p) ? 'Move to Keys' : 'Approve'}</button>
      <button type="button" class="memory-toolbar-btn" data-pact="deny" data-pid="${esc(p.id)}">${_moves(p) ? 'Ignore' : 'Deny'}</button>
    </div>`;
}


function _renderScanBar() {
  const bar = $('#vault-scan-bar');
  if (!bar) return;
  bar.hidden = S.view !== 'proposals';
  const st = S.scan || {};
  const text = bar.querySelector('.vault-scan-text');
  const btn = bar.querySelector('#vault-scan-btn');
  btn.disabled = !!st.running;
  const all = bar.querySelector('#vault-move-all');
  all.hidden = !S.proposals.length || !!st.running;
  all.textContent = `Move all ${S.proposals.length} to Keys`;
  let line = 'The Utility model reads your wiki pages and memories and lists any password or key it finds. Each find: Move to Keys (stored, the text points to the entry) or Ignore.';
  if (st.running) line = `Checking: ${st.checked || 0} of ${st.total || 0} texts…`;
  else if (st.error) line = st.error;
  else if (st.done_at) line = `Last check: ${st.checked || 0} texts read (${st.skipped || 0} unchanged skipped), ${st.found || 0} found.`;
  if (!st.running && st.unchecked) line += ` ${st.unchecked} saves were not checked when they were made (model not reachable); the next check reads them.`;
  text.textContent = line;
}

async function _moveAll() {
  try {
    const res = await _post('/proposals/approve-all');
    const failed = (res.failed || []).length;
    uiModule.showToast(`Stored ${(res.stored || []).length} in Keys${res.replaced ? `; ${res.replaced} replaced in pages and memories` : ''}`
      + (failed ? `; ${failed} left (open them for the reason)` : ''), { history: false });
    await _load();
  } catch (err) { _fail(err, 'Nothing was moved.'); }
}

async function _startScan() {
  try {
    S.scan = await _post('/scan');
    _renderScanBar();
    _pollScan();
  } catch (err) { _fail(err, 'The check did not start.'); }
}

function _stopScanFollow() {
  clearTimeout(_scanTimer);
  _scanTimer = null;
  if (_scanUnsub) { _scanUnsub(); _scanUnsub = null; }
}

function _pollScan() {
  const first = !_scanUnsub;
  if (first) {
    _scanUnsub = liveSubscribe('status', (ping) => {
      if (ping.resync || (ping.what || []).includes('keys_scan')) _readScan();
    });
  }
  clearTimeout(_scanTimer);
  _scanTimer = setTimeout(_readScan, first ? SCAN_FIRST_READ_MS : liveConnected() ? BACKSTOP_MS : SCAN_FEED_DOWN_MS);
}

async function _readScan() {
  clearTimeout(_scanTimer);
  if (!_win) { _stopScanFollow(); return; }
  try {
    S.scan = await _json('/scan');
    if (!S.scan.running) {
      _stopScanFollow();
      await _load();
      return;
    }
    _renderScanBar();
    _pollScan();
  } catch (_) { _stopScanFollow(); /* window gone or offline: next open shows state */ }
}

async function _renderAudit(host) {
  renderLoading(host);
  const data = await _json('/audit?limit=200');
  const lines = data.audit || [];
  host.innerHTML = lines.length ? lines.map(_auditRow).join('')
    : emptyHtml({ icon: 'notes', text: 'Nothing yet. Every use, reveal and change is listed here.' });
}

function _auditRow(a) {
  const parts = [
    a.tool ? `in ${a.tool}` : '',
    Array.isArray(a.hosts) && a.hosts.length ? `hosts ${a.hosts.join(', ')}` : '',
    a.approved ? `approved: ${a.approved}` : '',
    a.by ? `by ${_byWord(a.by)}` : '',
    Array.isArray(a.changed) && a.changed.length ? a.changed.join(', ') : '',
    a.reason || '',
    a.detail || '',
  ].filter(Boolean);
  return `
    <div class="todo-row vault-audit-row" role="listitem">
      <div class="todo-row-main">
        <div class="todo-title">${esc(`${a.entry || 'Keys'} ${AUDIT_WORDS[a.action] || a.action || ''}`.trim())}</div>
        <div class="todo-meta"><span class="todo-meta-text">${esc(_when(a.at))}</span>
          ${parts.map(p => `<span class="todo-meta-text">${esc(p)}</span>`).join('')}</div>
        ${a.command ? `<div class="todo-hint vault-audit-command"><code>${esc(a.command)}</code></div>` : ''}
      </div>
    </div>`;
}


function _select(name) {
  _hideValue();
  S.selected = name;
  _renderDetail();
  _renderItems();
  _escSync?.();
}

function _closeDetail() {
  _hideValue();
  S.selected = null;
  const pane = $('#vault-detail');
  if (pane) { pane.hidden = true; pane.replaceChildren(); }
  $('.vault-layout')?.classList.remove('has-detail');
  _renderItems();
  _escSync?.();
}

function _field(label, html, hint = '') {
  return `<div class="todo-field"><span class="todo-label">${esc(label)}</span>${html}${hint ? `<span class="todo-hint">${esc(hint)}</span>` : ''}</div>`;
}

function _scopeHtml(tools) {
  return S.scopes.map(s => `<label class="todo-inline-check" title="${esc(SCOPE_HINT[s] || '')}">`
    + `<input type="checkbox" data-scope="${esc(s)}"${tools.includes(s) ? ' checked' : ''}> ${esc(s)}</label>`).join(' ');
}

function _flagHtml(flag, on) {
  const [label, hint] = FLAG_TEXT[flag];
  return `<label class="todo-inline-check"><input type="checkbox" data-flag="${flag}"${on ? ' checked' : ''}> ${esc(label)}</label>`
    + `<span class="todo-hint">${esc(hint)}</span>`;
}

const SCOPE_LINE = 'shell: a variable in bash / python. ssh: a key file (also any value over several lines). http: a header in web_fetch / api_call (needs Hosts). mcp: not supported yet.';
const KIND_TOOLS = { login: ['shell', 'http'], key: ['shell'], ssh: ['ssh'] };

function _kindPicker(kind) {
  return `<div class="todo-field-row" role="group" aria-label="Kind">${['login', 'key', 'ssh'].map(k =>
    `<button type="button" class="memory-toolbar-btn${k === kind ? ' active' : ''}" data-kind="${k}" aria-pressed="${k === kind}">`
    + `${icon(KIND_ICON[k], 12)} ${esc(KIND_LABEL[k])}</button>`).join('')}</div>`;
}

function _head(iconName, title) {
  return `<div class="todo-detail-head">
      <button type="button" class="todo-icon-btn todo-detail-back" data-act="close" title="Close (Esc)" aria-label="Close details">${icon('back', 14)}</button>
      <span class="todos-list-icon" aria-hidden="true">${icon(iconName, 15)}</span>
      <span class="todo-detail-title" id="vault-detail-title">${esc(title)}</span>
    </div>`;
}

function _renderDetail() {
  const pane = $('#vault-detail');
  if (!pane) return;
  if (typeof S.selected === 'string' && S.selected.startsWith('p:')) { _renderProposal(pane, S.selected.slice(2)); return; }
  const isNew = S.selected === '';
  const e = isNew ? null : S.entries.find(x => x.name === S.selected);
  if (!isNew && !e) { _closeDetail(); return; }
  pane.hidden = false;
  $('.vault-layout')?.classList.add('has-detail');
  if (isNew) _renderAdd(pane);
  else _renderEntry(pane, e);
  pane.querySelectorAll('[data-act="close"]').forEach(b => b.addEventListener('click', () => _closeDetail()));
}

function _kindFields(kind, { prefix = '' } = {}) {
  const v = VALUE_LABEL[kind];
  const parts = [];
  if (kind === 'login') {
    parts.push(_field('Username', '<input class="todo-input" name="username" maxlength="256" autocomplete="off" autocapitalize="off" spellcheck="false" data-1p-ignore="true" data-lpignore="true" aria-label="Username">'));
  }
  parts.push(_field(v, _valueInput('value', prefix, v),
    kind === 'ssh' ? 'Paste the whole key; its line breaks are kept. Ctrl+Enter adds.'
      : 'Stored encrypted; never shown to the agent unless Agent may read is on. Ctrl+Enter adds.'));
  if (kind === 'ssh') parts.push(_field('Passphrase', _valueInput('passphrase', 'Only if the key has one', 'Passphrase', '', false), 'Bound as "name.passphrase" when a command asks for it.'));
  if (kind === 'login') parts.push(_field('Sign-in URL', '<input class="todo-input" name="url" maxlength="2048" placeholder="https://example.com/login" autocomplete="off" aria-label="Sign-in URL">', 'Optional; its host becomes the allowed host if Hosts is empty.'));
  return parts.join('');
}

function _renderAdd(pane) {
  const kind = S.addKind;
  pane.innerHTML = `${_head(KIND_ICON[kind], 'New entry')}
    <div class="todo-detail-body" id="vault-add-form">
      ${_field('Kind', _kindPicker(kind), KIND_HINT[kind])}
      ${_field('Name', '<input class="todo-input" name="name" required maxlength="64" pattern="[A-Za-z0-9][A-Za-z0-9_.\\-]*" placeholder="github" autocomplete="off" aria-label="Entry name">',
        'Letters, digits, . _ -; the agent uses this name.')}
      ${_kindFields(kind)}
      ${_field(kind === 'login' ? 'Notes' : 'Description', '<textarea class="todo-input todo-content" name="description" rows="2" maxlength="300" placeholder="What it is for" aria-label="Description"></textarea>')}
      ${_field('Hosts', '<input class="todo-input" name="hosts" placeholder="api.github.com, *.example.com" autocomplete="off" aria-label="Allowed hosts">',
        HOSTS_HINT)}
      ${_field('Tools', `<div class="todo-field-row">${_scopeHtml(KIND_TOOLS[kind])}</div>`, SCOPE_LINE)}
      ${_field('Switches', `<div class="todo-field">${_flagHtml('use_without_asking', false)}${_flagHtml('agent_may_read', false)}</div>`)}
      <div class="todo-field-row">
        <button type="button" class="memory-toolbar-btn" data-act="add">Add</button>
        <button type="button" class="memory-toolbar-btn" data-act="close">Cancel</button>
      </div>
    </div>`;
  const addBox = pane.querySelector('#vault-add-form');
  addBox.querySelectorAll('[data-kind]').forEach(b => b.addEventListener('click', () => {
    if (b.dataset.kind === S.addKind) return;
    const keep = Object.fromEntries(['name', 'description', 'hosts'].map(n => [n, addBox.querySelector(`[name="${n}"]`)?.value || '']));
    S.addKind = b.dataset.kind;
    _renderDetail();
    const box = $('#vault-add-form');
    for (const [n, v] of Object.entries(keep)) { const i = box?.querySelector(`[name="${n}"]`); if (i) i.value = v; }
  }));
  addBox.querySelector('[data-act="add"]').addEventListener('click', () => _create(addBox));
  addBox.querySelectorAll('input.todo-input, textarea[data-vault-value]').forEach(i => i.addEventListener('keydown', (ev) => {
    if (_saveKey(ev)) { ev.preventDefault(); _create(addBox); }
  }));
  // Skip once user is typing in pane: late focus would move their text to Name.
  setTimeout(() => {
    if (!pane.contains(document.activeElement)) pane.querySelector('input[name="name"]')?.focus({ preventScroll: true });
  }, 30);
}

function _renderEntry(pane, e) {
  const kind = e.kind || 'key';
  const dates = [`Added ${_when(e.created_at)}`, e.rotated_at ? `rotated ${_when(e.rotated_at)}` : '',
    e.last_used_at ? `last used ${_when(e.last_used_at)}` : 'never used'].filter(Boolean).join(' · ');
  const v = VALUE_LABEL[kind];
  const noReveal = S.signInOff ? ' hidden' : '';
  pane.innerHTML = `${_head(KIND_ICON[kind], e.name)}
    <div class="todo-detail-body">
      <span class="todo-hint">${esc(KIND_LABEL[kind])} · ${esc(dates)}</span>
      ${kind === 'login' ? _field('Username', `<div class="todo-field-row">
          <input class="todo-input" data-field="username" value="${esc(e.username || '')}" maxlength="256" autocomplete="off" spellcheck="false" data-1p-ignore="true" data-lpignore="true" aria-label="Username" style="flex:1;min-width:0">
          <button type="button" class="memory-toolbar-btn" data-act="copy-username">Copy</button></div>`,
          `Bound as "${e.name}.username"; not a secret, so not masked.`)
        + _field('Sign-in URL', `<input class="todo-input" data-field="url" value="${esc(e.url || '')}" maxlength="2048" placeholder="none" autocomplete="off" aria-label="Sign-in URL">`) : ''}
      ${_field(v, `<div class="todo-field-row">
          <button type="button" class="memory-toolbar-btn" data-act="reveal"${noReveal}>Reveal</button>
          <button type="button" class="memory-toolbar-btn" data-act="copy-value"${noReveal}>Copy</button>
          <button type="button" class="memory-toolbar-btn" data-act="copy" hidden>Copy</button>
          <button type="button" class="memory-toolbar-btn" data-act="hide" hidden>Hide</button>
          ${kind === 'ssh' && e.has_passphrase ? `<button type="button" class="memory-toolbar-btn" data-act="reveal-passphrase"${noReveal}>Passphrase</button>` : ''}
        </div>
        <code class="vault-value" hidden style="${VALUE_STYLE}"></code>`,
        S.signInOff ? 'Sign-in is off, so values are not shown here.'
          : `Shown here only, for ${Math.round(REVEAL_HIDE_MS / 1000)} s; asks for your password once every few minutes. Every reveal is in the audit log and sends a notification.`)}
      ${_field(kind === 'login' ? 'Notes' : 'Description', `<textarea class="todo-input todo-content" data-field="description" rows="2" maxlength="300" placeholder="What it is for" aria-label="Description">${esc(e.description || '')}</textarea>`)}
      ${_field('Hosts', `<input class="todo-input" data-field="hosts" value="${esc((e.hosts || []).join(', '))}" placeholder="any host" autocomplete="off" aria-label="Allowed hosts">`,
        HOSTS_HINT)}
      ${_field('Tools', `<div class="todo-field-row">${_scopeHtml(e.tools || [])}</div>`, SCOPE_LINE)}
      ${_field('Switches', `<div class="todo-field">${_flagHtml('use_without_asking', !!e.use_without_asking)}${_flagHtml('agent_may_read', !!e.agent_may_read)}</div>`)}
      ${_field('Rotate', `<div class="todo-field-row" data-act="rotate-form">
          ${_valueInput('value', `New ${v.toLowerCase()}`, `New ${v.toLowerCase()}`, 'flex:1;min-width:0;')}
          <button type="button" class="memory-toolbar-btn" data-act="rotate">Rotate</button>
        </div>${kind === 'ssh' ? `<div class="todo-field-row" data-act="passphrase-form">
          ${_valueInput('passphrase', 'New passphrase (blank: none)', 'New passphrase', 'flex:1;min-width:0;', false)}
          <button type="button" class="memory-toolbar-btn" data-act="set-passphrase">Set passphrase</button></div>` : ''}`,
        'Replaces the value; name, scope and switches stay. Ctrl+Enter rotates.')}
      ${_field('Recent activity', '<div class="vault-entry-audit" style="display:flex;flex-direction:column;gap:2px;min-width:0"><span class="todo-hint">Loading…</span></div>')}
      <div class="todo-field-row">
        <button type="button" class="memory-toolbar-btn danger" data-act="delete">Move to Trash</button>
      </div>
    </div>`;
  _wireEntry(pane, e);
}

async function _copySecret(value, clearMs = REVEAL_HIDE_MS) {
  try { await copyText(String(value)); }
  catch (_) { uiModule.showToast('Copy did not work in this browser; use Reveal and select the text.', { kind: 'warning', history: false }); return false; }
  _clearClipboardLater(String(value), clearMs);
  uiModule.showToast(`Copied; clipboard cleared in ${Math.round(clearMs / 1000)} s`, { history: false });
  return true;
}

async function _copyText(text, done) {
  try { await copyText(String(text || '')); uiModule.showToast(done, { history: false }); }
  catch (_) { uiModule.showToast('Copy did not work in this browser; select the text instead.', { kind: 'warning', history: false }); }
}

function _wireEntry(pane, e) {
  const name = e.name;
  const save = async (body) => {
    try {
      const res = await _patch(`/entries/${_enc(name)}`, body);
      const i = S.entries.findIndex(x => x.name === name);
      if (i >= 0 && res.entry) S.entries[i] = res.entry;
      _renderItems();
      uiModule.showToast('Saved', { history: false });
    } catch (err) { _fail(err, 'That change was not saved.'); _renderDetail(); }
  };
  pane.querySelector('[data-field="description"]').addEventListener('change', (ev) => save({ description: ev.target.value }));
  pane.querySelector('[data-field="hosts"]').addEventListener('change', (ev) => save({ hosts: _hosts(ev.target.value) }));
  pane.querySelector('[data-field="username"]')?.addEventListener('change', (ev) => save({ username: ev.target.value }));
  pane.querySelector('[data-field="url"]')?.addEventListener('change', (ev) => save({ url: ev.target.value }));
  pane.querySelectorAll('[data-scope]').forEach(cb => cb.addEventListener('change', () => {
    save({ tools: [...pane.querySelectorAll('[data-scope]:checked')].map(x => x.dataset.scope) });
  }));
  pane.querySelectorAll('[data-flag]').forEach(cb => cb.addEventListener('change', () => save({ [cb.dataset.flag]: cb.checked })));
  const code = pane.querySelector('.vault-value');
  const btn = (act) => pane.querySelector(`[data-act="${act}"]`);
  const setShown = (on) => {
    for (const a of ['reveal', 'copy-value', 'reveal-passphrase']) { const b = btn(a); if (b && !S.signInOff) b.hidden = on; }
    btn('copy').hidden = !on; btn('hide').hidden = !on;
  };
  const fetchValue = (field = '') => _withUnlock(() => _post(`/entries/${_enc(name)}/reveal${field ? `?field=${field}` : ''}`));
  const show = async (field = '') => {
    try {
      const res = await fetchValue(field);
      _hideValue();
      _shown = showValue(code, res.value, { onHide: () => { if (code.isConnected) setShown(false); } });
      setShown(true);
    } catch (err) { _revealFail(err, 'The value could not be shown.'); }
  };
  btn('reveal').addEventListener('click', () => show());
  btn('reveal-passphrase')?.addEventListener('click', () => show('passphrase'));
  btn('copy-value').addEventListener('click', async () => {
    try {
      const res = await fetchValue();
      await _copySecret(res.value);
    } catch (err) { _revealFail(err, 'The value could not be copied.'); }
  });
  btn('copy-username')?.addEventListener('click', () => _copyText(pane.querySelector('[data-field="username"]')?.value, 'Username copied'));
  btn('copy').addEventListener('click', () => _shown?.copy());
  btn('hide').addEventListener('click', () => _hideValue());
  const rotateInput = pane.querySelector('[data-act="rotate-form"] [name="value"]');
  rotateInput.addEventListener('keydown', (ev) => {
    if (_saveKey(ev)) { ev.preventDefault(); btn('rotate').click(); }
  });
  btn('rotate').addEventListener('click', async () => {
    const input = rotateInput;
    const value = input.value;
    if (!value) { input.reportValidity(); input.focus(); return; }
    input.value = '';
    try {
      await _post(`/entries/${_enc(name)}/rotate`, { value });
      uiModule.showToast(`Rotated ${name}`, { history: false });
      _hideValue();
      await _load();
    } catch (err) { _fail(err, 'The value was not rotated.'); }
  });
  btn('set-passphrase')?.addEventListener('click', async () => {
    const input = pane.querySelector('[data-act="passphrase-form"] [name="passphrase"]');
    const passphrase = input.value;
    input.value = '';
    try {
      await _post(`/entries/${_enc(name)}/rotate`, { passphrase });
      uiModule.showToast(passphrase ? `Passphrase of ${name} set` : `Passphrase of ${name} removed`, { history: false });
      await _load();
    } catch (err) { _fail(err, 'The passphrase was not saved.'); }
  });
  btn('delete').addEventListener('click', () => _delete(name));
  _json(`/audit?limit=8&entry=${_enc(name)}`).then((d) => {
    const box = pane.querySelector('.vault-entry-audit');
    if (!box) return;
    const lines = d.audit || [];
    box.replaceChildren();
    const line = (text) => {
      const row = document.createElement('div');
      row.className = 'todo-hint vault-entry-audit-row';
      row.style.display = 'block';
      row.textContent = text;
      box.appendChild(row);
    };
    if (!lines.length) line('Nothing yet.');
    lines.forEach((a) => {
      const extra = [
        Array.isArray(a.changed) && a.changed.length ? a.changed.join(', ') : '',
        a.reason || '', a.detail || '',
      ].filter(Boolean).join('; ');
      line(`${_when(a.at)}: ${AUDIT_WORDS[a.action] || a.action}${a.tool ? ` in ${a.tool}` : ''}${a.by ? ` by ${_byWord(a.by)}` : ''}${extra ? ` (${extra})` : ''}`);
    });
  }).catch(() => {
    const box = pane.querySelector('.vault-entry-audit');
    if (box) box.innerHTML = '<span class="todo-hint">Not available.</span>';
  });
}

let _creating = false;
async function _create(form) {
  if (_creating) return;
  const field = (n) => form.querySelector(`[name="${n}"]`);
  const valueInput = field('value');
  const phraseInput = field('passphrase');
  for (const n of ['name', 'value']) {
    if (!field(n).checkValidity()) { field(n).reportValidity(); field(n).focus(); return; }
  }
  const kind = S.addKind;
  if (kind === 'login' && !field('username').value.trim()) {
    uiModule.showToast('A login needs a username.', { kind: 'warning', history: false });
    field('username').focus();
    return;
  }
  const body = {
    kind,
    name: field('name').value.trim(),
    value: valueInput.value,
    username: field('username')?.value || '',
    url: field('url')?.value || '',
    passphrase: phraseInput?.value || '',
    description: field('description').value,
    tools: [...form.querySelectorAll('[data-scope]:checked')].map(x => x.dataset.scope),
    hosts: _hosts(field('hosts').value),
    use_without_asking: !!form.querySelector('[data-flag="use_without_asking"]')?.checked,
    agent_may_read: !!form.querySelector('[data-flag="agent_may_read"]')?.checked,
  };
  valueInput.value = '';
  if (phraseInput) phraseInput.value = '';
  _creating = true;
  try {
    const res = await _post('/entries', body);
    body.value = ''; body.passphrase = '';
    uiModule.showToast(`Added ${res.entry?.name || body.name}`, { history: false });
    const created = res.entry?.name || null;
    if (form.isConnected && S.selected === '') S.selected = created;
    await _load();
    if (created && S.selected === created) _renderDetail();
  } catch (err) {
    // Refused add keeps value in field.
    if (valueInput.isConnected && !valueInput.value) valueInput.value = body.value;
    if (phraseInput?.isConnected && !phraseInput.value) phraseInput.value = body.passphrase;
    body.value = ''; body.passphrase = '';
    _fail(err, 'The entry was not added.');
    valueInput.focus();
  } finally {
    _creating = false;
  }
}

async function _delete(name) {
  try {
    const res = await _del(`/entries/${_enc(name)}`);
    _closeDetail();
    await _load();
    uiModule.undoToastFor(`Deleted ${name} (in the Keys Trash)`, () => _restore(res.trash_id), {
      source: 'Keys',
      replay: res.trash_id ? { kind: 'vault-entry-restore', args: { trashId: String(res.trash_id) } } : undefined,
    });
  } catch (err) { _fail(err, 'The entry was not deleted.'); }
}

async function _restore(trashId) {
  try {
    const res = await _post(`/trash/${_enc(trashId)}/restore`);
    uiModule.showToast(`Restored ${res.entry?.name || ''}`.trim(), { history: false });
    if (_win) await _load();
    return true;
  } catch (err) { _fail(err, 'The entry was not restored.'); return err?.status === 404 ? null : false; }
}
registerToastReplay('vault-entry-restore', (args) => (typeof args?.trashId === 'string' && args.trashId ? _restore(args.trashId) : null));

async function _purge(trashId, name) {
  const ok = await uiModule.styledConfirm(`Delete ${name} for good? The value cannot be brought back.`,
    { title: 'Delete forever', confirmText: 'Delete forever', danger: true });
  if (!ok) return;
  try { await _del(`/trash?id=${_enc(trashId)}`); await _load(); } catch (err) { _fail(err, 'The entry was not deleted.'); }
}

async function _emptyTrash() {
  const n = S.trash.length;
  const ok = await uiModule.styledConfirm(`Delete ${n} ${n === 1 ? 'entry' : 'entries'} in the Trash for good? The values cannot be brought back.`,
    { title: 'Empty trash', confirmText: 'Empty trash', danger: true });
  if (!ok) return;
  try { await _del('/trash'); await _load(); } catch (err) { _fail(err, 'The Trash was not emptied.'); }
}


/** Approve (with `edits`) or deny proposal `pid`; returns the server answer or null. */
export async function decideProposal(pid, act, edits = {}) {
  try {
    const res = act === 'approve' ? await _post(`/proposals/${_enc(pid)}/approve`, edits)
      : await _post(`/proposals/${_enc(pid)}/deny`);
    if (act === 'approve') {
      const where = res.moved?.replaced ? ` and replaced in ${res.moved.where || 'the text'}` : '';
      uiModule.showToast(`Stored ${res.entry?.name || 'the entry'} in Keys${where}`, { history: false });
    } else {
      uiModule.showToast('Proposal removed; nothing stored', { history: false });
    }
    document.querySelectorAll(`.vault-proposal-card[data-proposal-id="${CSS.escape(pid)}"]`).forEach(c => _cardDone(c, act, res));
    if (_win) {
      if (S.selected === `p:${pid}`) _closeDetail();
      await _load();
    }
    return res;
  } catch (err) {
    _fail(err, act === 'approve' ? 'The entry was not stored.' : 'The proposal was not removed.');
    return null;
  }
}

function _proposalAction(pid, act) {
  if (act === 'edit') { _select(`p:${pid}`); return; }
  decideProposal(pid, act);
}

function _renderProposal(pane, pid) {
  const p = S.proposals.find(x => x.id === pid);
  if (!p) { _closeDetail(); return; }
  pane.hidden = false;
  $('.vault-layout')?.classList.add('has-detail');
  const kind = p.kind || 'key';
  const moves = _moves(p);
  pane.innerHTML = `${_head(KIND_ICON[kind], p.name)}
    <div class="todo-detail-body" id="vault-proposal-form">
      <span class="todo-hint">Proposed ${esc(_when(p.created_at))}, ${esc(_sourceText(p))}${p.note ? ` (${esc(p.note)})` : ''}.</span>
      ${moves ? `<span class="todo-hint">Move to Keys stores it and replaces the value in the ${esc(p.source.type)} with "(in Keys: name)"; the page history drops it too.</span>` : ''}
      ${_field('Kind', _kindPicker(kind), KIND_HINT[kind])}
      ${_field('Name', `<input class="todo-input" name="name" maxlength="64" value="${esc(p.name)}" autocomplete="off" aria-label="Entry name">`)}
      ${kind === 'login' ? _field('Username', `<input class="todo-input" name="username" maxlength="256" value="${esc(p.username || '')}" autocomplete="off" spellcheck="false" data-1p-ignore="true" data-lpignore="true" aria-label="Username">`) : ''}
      ${_field(`Proposed ${VALUE_LABEL[kind].toLowerCase()}`, `<div class="todo-field-row">
          <button type="button" class="memory-toolbar-btn" data-act="reveal"${S.signInOff ? ' hidden' : ''}>Show</button>
          <button type="button" class="memory-toolbar-btn" data-act="hide" hidden>Hide</button></div>
        <code class="vault-value" hidden style="${VALUE_STYLE}"></code>
        ${_valueInput('value', 'Replace it (optional)', 'Replacement value', '', false)}`,
        'The agent never sees it again; leave the field empty to keep the proposed value.')}
      ${_field(kind === 'login' ? 'Notes' : 'Description', `<textarea class="todo-input todo-content" name="description" rows="2" maxlength="300" aria-label="Description">${esc(p.description || '')}</textarea>`)}
      ${_field('Hosts', `<input class="todo-input" name="hosts" value="${esc((p.hosts || []).join(', '))}" placeholder="any host" autocomplete="off" aria-label="Allowed hosts">`, HOSTS_HINT)}
      <div class="todo-field-row">
        <button type="button" class="memory-toolbar-btn" data-act="approve">${moves ? 'Move to Keys' : 'Approve'}</button>
        <button type="button" class="memory-toolbar-btn" data-act="deny">${moves ? 'Ignore' : 'Deny'}</button>
      </div>
    </div>`;
  const box = pane.querySelector('#vault-proposal-form');
  let kindNow = kind;
  box.querySelectorAll('[data-kind]').forEach(b => b.addEventListener('click', () => {
    kindNow = b.dataset.kind;
    p.kind = kindNow;
    const keep = { name: box.querySelector('[name="name"]').value, description: box.querySelector('[name="description"]').value,
      hosts: box.querySelector('[name="hosts"]').value };
    _renderProposal(pane, pid);
    const nb = pane.querySelector('#vault-proposal-form');
    for (const [n, v] of Object.entries(keep)) nb.querySelector(`[name="${n}"]`).value = v;
  }));
  const code = box.querySelector('.vault-value');
  const btn = (a) => box.querySelector(`[data-act="${a}"]`);
  btn('reveal').addEventListener('click', async () => {
    try {
      const res = await _withUnlock(() => _post(`/proposals/${_enc(pid)}/reveal`));
      _hideValue();
      _shown = showValue(code, res.value, { onHide: () => { if (code.isConnected) { btn('reveal').hidden = false; btn('hide').hidden = true; } } });
      btn('reveal').hidden = true; btn('hide').hidden = false;
    } catch (err) { _revealFail(err, 'The value could not be shown.'); }
  });
  btn('hide').addEventListener('click', () => _hideValue());
  btn('deny').addEventListener('click', () => decideProposal(pid, 'deny'));
  btn('approve').addEventListener('click', () => {
    const f = (n) => box.querySelector(`[name="${n}"]`);
    const edits = { kind: kindNow, name: f('name').value.trim(), description: f('description').value,
      hosts: _hosts(f('hosts').value) };
    if (f('username')) edits.username = f('username').value;
    if (f('value').value) edits.value = f('value').value;
    f('value').value = '';
    if (S.signInOff) delete edits.hosts;
    decideProposal(pid, 'approve', edits);
  });
  pane.querySelectorAll('[data-act="close"]').forEach(b => b.addEventListener('click', () => _closeDetail()));
}


/** Reveal card for `manage_vault show` ({id, entry, expires_in, kind, username}); claims the one-time link
 * from this browser (account password inline on 428). `check`: from history, ask whether it still waits. */
export function renderRevealCard(root, reveal, { check = false } = {}) {
  const r = reveal || {};
  if (!root || typeof r.id !== 'string' || !r.id || typeof r.entry !== 'string') return null;
  const existing = [...root.querySelectorAll('.vault-reveal-card')].find(c => c.dataset.revealId === r.id);
  if (existing) return existing;
  const kind = KIND_LABEL[r.kind] ? r.kind : 'key';
  const card = document.createElement('div');
  card.className = 'ask-user-card draft-card vault-reveal-card';
  card.setAttribute('role', 'group');
  card.setAttribute('aria-label', `Keys entry ${r.entry}`);
  card.dataset.revealId = r.id;
  const ttl = Math.max(1, Math.round(Number(r.expires_in) || 120));
  card.innerHTML = `
    <div class="draft-card-head">${icon(KIND_ICON[kind], 14)}<span class="draft-card-title"></span></div>
    <div class="ask-user-option-desc vault-reveal-note"></div>
    <div class="todo-field-row vault-reveal-user" hidden style="display:none"><span class="ask-user-option-desc vault-reveal-username"></span>
      <button type="button" class="memory-toolbar-btn draft-card-btn" data-act="copy-user"><span>Copy username</span></button></div>
    <div class="todo-field-row vault-reveal-unlock" hidden style="display:none">
      <input class="todo-input" type="password" autocomplete="current-password" aria-label="Account password" placeholder="Account password" style="flex:1;min-width:0">
      <button type="button" class="memory-toolbar-btn draft-card-btn" data-act="unlock"><span>Unlock</span></button></div>
    <code class="vault-value" hidden style="${VALUE_STYLE}"></code>
    <code class="vault-passphrase-value" hidden style="${VALUE_STYLE}"></code>
    <div class="draft-card-actions">
      <button type="button" class="memory-toolbar-btn draft-card-btn" data-act="reveal"><span>Reveal</span></button>
      <button type="button" class="memory-toolbar-btn draft-card-btn" data-act="copy" hidden style="display:none"><span>Copy ${esc(VALUE_LABEL[kind].toLowerCase())}</span></button>
      <button type="button" class="memory-toolbar-btn draft-card-btn" data-act="copy-passphrase" hidden style="display:none"><span>Copy passphrase</span></button>
      <button type="button" class="memory-toolbar-btn draft-card-btn" data-act="hide" hidden style="display:none"><span>Hide</span></button>
      <button type="button" class="memory-toolbar-btn draft-card-btn" data-act="open"><span>Open Keys</span></button>
    </div>`;
  card.querySelector('.draft-card-title').textContent = `Keys entry ${r.entry} (${KIND_LABEL[kind]})`;
  const note = card.querySelector('.vault-reveal-note');
  note.textContent = `The assistant asked to show you this entry. Reveal works once, within ${ttl} s; the value is not sent to the assistant or saved in the chat.`;
  const code = card.querySelector('code.vault-value');
  const phraseCode = card.querySelector('code.vault-passphrase-value');
  const btn = (act) => card.querySelector(`[data-act="${act}"]`);
  const show = (el, on) => { el.hidden = !on; el.style.display = on ? '' : 'none'; };
  const vis = (act, on) => show(btn(act), on);
  const userRow = card.querySelector('.vault-reveal-user');
  let username = typeof r.username === 'string' ? r.username : '';
  const setUser = () => {
    if (!username) return;
    card.querySelector('.vault-reveal-username').textContent = `Username: ${username}`;
    show(userRow, true);
  };
  setUser();
  const unlockRow = card.querySelector('.vault-reveal-unlock');
  const pw = unlockRow.querySelector('input');
  let shown = null;
  let shownPhrase = null;
  let expiresAt = Date.now() + ttl * 1000;
  const done = (text) => { note.textContent = text; vis('reveal', false); show(unlockRow, false); };
  const claim = async () => {
    btn('reveal').disabled = true;
    if (Date.now() > expiresAt) { done('This reveal card has expired; open Keys to see the value.'); return; }
    try {
      const res = await _post(`/reveal/${_enc(r.id)}`);
      show(unlockRow, false);
      vis('reveal', false);
      vis('copy', true);
      vis('hide', true);
      if (res.username) { username = res.username; setUser(); }
      note.textContent = `Hides in ${Math.round(REVEAL_HIDE_MS / 1000)} s.`;
      const onHide = () => {
        shownPhrase?.hide();
        vis('copy', false); vis('copy-passphrase', false); vis('hide', false);
        note.textContent = 'Hidden. The link was used; open Keys to see the value again.';
      };
      shown = showValue(code, res.value, { onHide });
      if (res.passphrase) {
        shownPhrase = showValue(phraseCode, res.passphrase);
        vis('copy-passphrase', true);
      }
      card.dataset.state = 'shown';
    } catch (err) {
      btn('reveal').disabled = false;
      if (err?.status === 428) {
        note.textContent = 'Type your account password to unlock Keys values for a few minutes.';
        show(unlockRow, true);
        pw.focus();
        return;
      }
      done(errorText(err, 'The value could not be shown; open Keys.'));
    }
  };
  btn('reveal').addEventListener('click', claim);
  const unlock = async () => {
    if (!pw.value) { pw.focus(); return; }
    const password = pw.value;
    pw.value = '';
    try { await _post('/unlock', { password }); } catch (err) { note.textContent = errorText(err, 'Not unlocked.'); pw.focus(); return; }
    claim();
  };
  btn('unlock').addEventListener('click', unlock);
  pw.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') { ev.preventDefault(); unlock(); } });
  btn('copy').addEventListener('click', () => shown?.copy());
  btn('copy-passphrase').addEventListener('click', () => shownPhrase?.copy());
  btn('copy-user').addEventListener('click', () => _copyText(username, 'Username copied'));
  btn('hide').addEventListener('click', () => shown?.hide());
  btn('open').addEventListener('click', () => openVault({ name: r.entry }));
  root.appendChild(card);
  if (check) {
    _json(`/reveal-states?ids=${_enc(r.id)}`).then((res) => {
      const st = res.states?.[r.id] || { state: 'expired' };
      if (st.state === 'waiting') expiresAt = Date.now() + (Number(st.seconds_left) || 0) * 1000;
      else if (st.state === 'shown') { card.dataset.state = 'shown'; done('Shown. The link was used; open Keys to see the value again.'); }
      else { card.dataset.state = 'expired'; done('This reveal card has expired; open Keys to see the value.'); }
    }).catch((err) => {
      console.warn('[vault] reveal state not checked', err);
      note.textContent = "Couldn't check this card. Reveal may still work; if not, open Keys.";
    });
  }
  return card;
}


function _cardDone(card, act, res) {
  card.querySelectorAll('[data-act]').forEach(b => { if (b.dataset.act !== 'open') { b.hidden = true; b.style.display = 'none'; } });
  card.dataset.state = { approve: 'approved', deny: 'denied', undone: 'undone' }[act] || 'gone';
  const note = card.querySelector('.vault-proposal-note');
  if (note) {
    note.textContent = act === 'approve' ? `Stored as ${res?.entry?.name || 'an entry'}. The agent can use it by name. This chat still holds what was written; delete the chat to remove it.`
      : act === 'deny' ? 'Denied; nothing was stored.'
        : act === 'undone' ? 'Undone: the entry is in the Keys Trash (restorable 30 days).'
          : 'No longer waiting (decided elsewhere or expired).';
  }
}

/** Auto-stored entry: one line, Undo (to the Keys Trash) and Edit. */
function _storedLine(card, name) {
  const btn = (a) => card.querySelector(`[data-act="${a}"]`);
  for (const a of ['approve', 'deny', 'edit']) { const b = btn(a); b.hidden = true; b.style.display = 'none'; }
  card.dataset.state = 'stored';
  card.querySelector('.draft-card-title').textContent = `Stored in Keys: ${name}`;
  card.querySelector('.vault-proposal-note').textContent = 'Stored without asking (auto-store). Every use still asks you (or the reviewer). This chat still holds what was written; delete the chat to remove it.';
  for (const [act, label] of [['undo', 'Undo'], ['open-entry', 'Edit']]) {
    if (btn(act)) continue;
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'memory-toolbar-btn draft-card-btn';
    b.dataset.act = act;
    b.innerHTML = `<span>${label}</span>`;
    card.querySelector('.draft-card-actions').appendChild(b);
  }
  btn('open-entry').onclick = () => openVault({ name });
  btn('undo').onclick = async () => {
    try {
      await _del(`/entries/${_enc(name)}`);
      _cardDone(card, 'undone');
      if (_win) await _load();
    } catch (err) { _fail(err, 'The entry was not removed.'); }
  };
}

const _stateQueue = new Map();
let _stateTimer = null;
function _checkState(id, card) {
  _stateQueue.set(id, card);
  clearTimeout(_stateTimer);
  _stateTimer = setTimeout(async () => {
    const batch = new Map(_stateQueue);
    _stateQueue.clear();
    try {
      const res = await _json(`/proposals?ids=${[...batch.keys()].map(_enc).join(',')}`);
      for (const [pid, c] of batch) {
        const st = res.states?.[pid];
        if (!st || st.state === 'pending') continue;
        if (st.state === 'approved' && st.auto) { _storedLine(c, st.name); continue; }
        _cardDone(c, { approved: 'approve', denied: 'deny', undone: 'undone' }[st.state] || 'gone', { entry: { name: st.name } });
      }
    } catch (_) { /* offline: buttons answer with the server's message */ }
  }, 50);
}

/** Card for `manage_vault propose` ({id, kind, name, username, hosts, description}); never carries the value.
 * `check`: from history, so ask the server whether it still waits. */
export function renderProposalCard(root, proposal, { check = false } = {}) {
  const p = proposal || {};
  if (!root || typeof p.id !== 'string' || !p.id || typeof p.name !== 'string') return null;
  const existing = [...root.querySelectorAll('.vault-proposal-card')].find(c => c.dataset.proposalId === p.id);
  if (existing) return existing;
  const card = document.createElement('div');
  card.className = 'ask-user-card draft-card vault-proposal-card';
  card.setAttribute('role', 'group');
  card.setAttribute('aria-label', `Proposed Keys entry ${p.name}`);
  card.dataset.proposalId = p.id;
  const kind = KIND_LABEL[p.kind] ? p.kind : 'key';
  card.innerHTML = `
    <div class="draft-card-head">${icon(KIND_ICON[kind], 14)}<span class="draft-card-title"></span></div>
    <div class="ask-user-option-desc vault-proposal-meta"></div>
    <div class="ask-user-option-desc vault-proposal-note"></div>
    <div class="draft-card-actions">
      <button type="button" class="memory-toolbar-btn draft-card-btn" data-act="approve"><span>Approve</span></button>
      <button type="button" class="memory-toolbar-btn draft-card-btn" data-act="edit"><span>Edit</span></button>
      <button type="button" class="memory-toolbar-btn draft-card-btn" data-act="deny"><span>Deny</span></button>
    </div>`;
  card.querySelector('.draft-card-title').textContent = `Save to Keys: ${p.name} (${KIND_LABEL[kind]})`;
  card.querySelector('.vault-proposal-meta').textContent = [
    p.username ? `Username: ${p.username}` : '',
    `Hosts: ${(p.hosts || []).join(', ') || 'any'}`,
    p.description ? p.description : '',
  ].filter(Boolean).join(' · ');
  card.querySelector('.vault-proposal-note').textContent = 'The assistant asked to store this. The value is held by the app and masked where it is shown. This chat still holds what was written; delete the chat to remove it.';
  const btn = (a) => card.querySelector(`[data-act="${a}"]`);
  btn('approve').addEventListener('click', () => decideProposal(p.id, 'approve'));
  btn('deny').addEventListener('click', () => decideProposal(p.id, 'deny'));
  btn('edit').addEventListener('click', () => openVault({ proposal: p.id }));
  root.appendChild(card);
  if (p.stored) _storedLine(card, p.stored);
  if (check) _checkState(p.id, card);
  return card;
}

export default { openVault, closeVault, isVaultOpen, renderRevealCard, renderProposalCard, decideProposal, showValue, REVEAL_HIDE_MS };
