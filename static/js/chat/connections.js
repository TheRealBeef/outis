// MCP servers of the open chat: "Connections" in the composer's tools menu. Server side: src/mcp_host/chat_routes.py.
import { nobodyTools } from '../agent/chatType.js';
import { apiJson } from '../ui/boot/http.js';
import { placeNear } from '../ui/widgets/placement.js';
import { bindMenuDismiss, dismissOrRemove } from '../ui/window/escMenuStack.js';
import { liveWindow } from '../ui/window/liveWindow.js';
import { esc } from '../ui/widgets/escape.js';
import { errorHtml, errorText, loadingHtml } from '../ui/widgets/panelStates.js';

const SEARCH_FROM = 10;
const PANEL_ID = 'mcp-connections';

let _rows = null;
let _failed = '';
let _sid = '';
let _blank = {};
let _panel = null;
let _query = '';
let _live = null;
let _load = 0;
const _busy = new Set();

const _btn = () => document.getElementById('overflow-mcp-btn');
const _openSid = () => window.sessionModule?.getCurrentSessionId?.() || '';
/** "Ask" / "Plan" while only reading works in this chat. */
const _reading = () => ({ ask: 'Ask', plan: 'Plan' })[window.chatType?.get?.()] || '';
const _nobody = () => !!document.getElementById('incognito-toggle')?.checked;

/** Choices for a chat that is not made yet; they go with POST /api/session. */
export function newChatChoices() {
  const pending = window.sessionModule?.getPendingChat?.();
  if (!pending) return _blank;
  if (!pending.mcp) { pending.mcp = _blank; _blank = {}; }
  return pending.mcp;
}

function _withChoices(rows) {
  const mine = _sid ? {} : newChatChoices();
  return rows.map((s) => {
    if (typeof mine[s.id] !== 'boolean') return s;
    const on = mine[s.id];
    return { ...s, connected: on, by: on ? 'user' : '', state: !on ? 'off' : s.reachable ? 'connected' : 'unreachable' };
  });
}

function _url(id = '', action = '') {
  if (!_sid) return id ? `/api/mcp/chat/${encodeURIComponent(id)}/${action}` : '/api/mcp/chat';
  const base = `/api/session/${encodeURIComponent(_sid)}/mcp`;
  return id ? `${base}/${encodeURIComponent(id)}/${action}` : base;
}

export async function refreshConnections() {
  const sid = _openSid();
  if (sid !== _sid) { _sid = sid; _rows = _rows && _rows.map(s => ({ ...s, connected: false, state: 'available' })); }
  const mine = ++_load;
  try {
    const data = await apiJson(_url());
    if (mine !== _load) return;
    _rows = data.servers || [];
    _failed = '';
  } catch (e) {
    if (mine !== _load) return;
    _failed = errorText(e, 'The servers could not be read');
  }
  _entry();
  _render();
}

function _entry() {
  const btn = _btn();
  if (!btn) return;
  btn.hidden = !(_rows && _rows.length);
  const n = _withChoices(_rows || []).filter(s => s.connected).length;
  const count = btn.querySelector('.mcp-entry-count');
  if (count) count.textContent = _nobody() ? `${nobodyTools()} in Nobody mode` : n ? `${n} connected` : '';
}

function _sub(s) {
  const purpose = s.purpose ? s.purpose[0].toUpperCase() + s.purpose.slice(1) : '';
  const how = s.connected
    ? { agent: 'connected by the agent', setting: 'in every chat' }[s.by]
    : { off: 'off in this chat', user_only: 'only you can connect it' }[s.state];
  const mode = _reading();
  const reads = !mode || !s.reachable ? '' : s.reads ? `${s.reads} work in ${mode}` : `none work in ${mode}`;
  return [purpose, s.tools || s.reachable ? `${s.tools} tool${s.tools === 1 ? '' : 's'}` : '', reads, how, s.reachable ? '' : 'not reachable']
    .filter(Boolean).join(' · ');
}

function _row(s) {
  const id = esc(s.id);
  const busy = _busy.has(s.id);
  const retry = s.reachable ? '' : `<button type="button" class="memory-toolbar-btn" data-retry="${id}"${busy ? ' disabled' : ''}
    aria-label="Try ${esc(s.name)} again">${busy ? 'Trying…' : 'Try again'}</button>`;
  return `<div class="mcp-row"><div class="mcp-row-text"><div class="mcp-row-name" id="mcp-n-${id}">${esc(s.name)}</div>
    <div class="mcp-row-sub" id="mcp-s-${id}">${esc(_sub(s))}</div></div>${retry}
    <label class="admin-switch"><input type="checkbox" role="switch" data-server="${id}"${s.connected ? ' checked' : ''}
      aria-labelledby="mcp-n-${id}" aria-describedby="mcp-s-${id}"><span class="admin-slider"></span></label></div>`;
}

function _listHtml() {
  if (_nobody()) return `<div class="mcp-group">Connections</div><div class="mcp-note">Nobody mode: ${nobodyTools()}. Servers can't be used there.</div>`;
  if (!_rows) return _failed ? errorHtml({ text: _failed }) : loadingHtml();
  const q = _query.trim().toLowerCase();
  const rows = _withChoices(_rows).filter(s => !q || `${s.name} ${s.purpose}`.toLowerCase().includes(q));
  const manual = s => ['off', 'user_only'].includes(s.state);
  const groups = [['Connected to this chat', rows.filter(s => s.connected)],
    ['Available, the agent connects them when needed', rows.filter(s => !s.connected && !manual(s))],
    ['Off until you connect them', rows.filter(s => !s.connected && manual(s))]];
  const html = groups.filter(([, list]) => list.length).map(([title, list]) => (
    `<div class="mcp-section" role="group" aria-label="${title}"><div class="mcp-group">${title}</div>${list.map(_row).join('')}</div>`)).join('');
  const note = _reading() && _rows.length
    ? `<div class="mcp-note">${_reading() === 'Ask' ? 'This chat is set to Ask' : 'While this chat plans'}: only read-only tools of servers you trust work.</div>` : '';
  return note + (_failed ? `<div class="mcp-note" role="alert">${esc(_failed)}</div>` : '')
    + (html || `<div class="mcp-note">${q ? 'No server matches' : 'No MCP server is set up'}</div>`);
}

function _place() {
  const anchor = document.getElementById('overflow-plus-btn');
  if (_panel && anchor) placeNear(anchor, _panel, { side: 'above', flip: false, gap: 8, capHeight: true });
}

function _render() {
  if (!_panel) return;
  const list = _panel.querySelector('.mcp-list');
  const at = document.activeElement;
  const key = list.contains(at) ? (at.dataset.server ? `[data-server="${CSS.escape(at.dataset.server)}"]`
    : at.dataset.retry ? `[data-retry="${CSS.escape(at.dataset.retry)}"]` : '') : '';
  const id = at?.dataset?.server || at?.dataset?.retry;
  const top = _panel.scrollTop;
  list.innerHTML = _listHtml();
  _panel.querySelector('.mcp-search').hidden = _nobody() || !(_rows && _rows.length >= SEARCH_FROM);
  if (key) (list.querySelector(key) || list.querySelector(`[data-server="${CSS.escape(id)}"]`))?.focus();
  _place();
  _panel.scrollTop = top;
}

async function _switch(id, on) {
  const server = _rows?.find(s => s.id === id);
  if (!server) return;
  if (!_sid) { newChatChoices()[id] = on; _entry(); _render(); return; }
  const mine = ++_load;
  try {
    const data = await apiJson(_url(id, on ? 'connect' : 'disconnect'), { method: 'POST' });
    if (mine !== _load) return;
    _rows = data.servers;
    _failed = '';
  } catch (e) {
    window.uiModule?.showError?.(errorText(e, `Could not ${on ? 'connect' : 'disconnect'} ${server.name}`));
  }
  _entry();
  _render();
}

async function _retry(id) {
  if (_busy.has(id)) return;
  _busy.add(id);
  _render();
  const name = _rows?.find(s => s.id === id)?.name || 'The server';
  try {
    await apiJson(_url(id, 'retry'), { method: 'POST' });
  } catch (e) {
    window.uiModule?.showError?.(errorText(e, `${name} could not be tried`));
  }
  _busy.delete(id);
  await refreshConnections();
  if (_panel && !_failed && _rows?.find(s => s.id === id)?.reachable === false) window.uiModule?.showToast?.(`${name} is still not reachable`);
}

function _keys(e) {
  if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
  const stops = [..._panel.querySelectorAll('input:not([disabled]), button:not([disabled])')].filter(n => n.closest('[hidden]') === null);
  const next = stops[stops.indexOf(document.activeElement) + (e.key === 'ArrowDown' ? 1 : -1)];
  if (next) { e.preventDefault(); next.focus(); }
}

export function openConnections() {
  if (_panel) { dismissOrRemove(_panel); return; }
  const back = document.getElementById('overflow-plus-btn');
  _query = '';
  _panel = document.createElement('div');
  _panel.id = PANEL_ID;
  _panel.className = 'overflow-menu mcp-menu';
  _panel.tabIndex = -1;
  _panel.setAttribute('role', 'dialog');
  _panel.setAttribute('aria-label', 'Connections of this chat');
  _panel.innerHTML = `<input type="search" class="settings-input mcp-search" placeholder="Search servers" aria-label="Search servers" autocomplete="off" hidden>
    <div class="mcp-list"></div>`;
  document.body.appendChild(_panel);
  _panel.addEventListener('keydown', _keys);
  _panel.addEventListener('input', (e) => { if (e.target.matches('.mcp-search')) { _query = e.target.value; _render(); } });
  _panel.addEventListener('change', (e) => { if (e.target.dataset.server) _switch(e.target.dataset.server, e.target.checked); });
  _panel.addEventListener('click', (e) => { const b = e.target.closest('[data-retry]'); if (b) _retry(b.dataset.retry); });
  window.addEventListener('resize', _place);
  window.visualViewport?.addEventListener('resize', _place);
  bindMenuDismiss(_panel, () => {
    const inside = _panel.contains(document.activeElement);
    window.removeEventListener('resize', _place);
    window.visualViewport?.removeEventListener('resize', _place);
    _panel.remove();
    _panel = null;
    _live?.sync();
    if (inside) back?.focus();
  }, ev => _panel && !_panel.contains(ev.target) && ev.target.isConnected);
  _live = _live || liveWindow(PANEL_ID, ['chats'], refreshConnections, {
    isOpen: () => !!_panel, filter: p => !Array.isArray(p.ids) || p.ids.map(String).includes(_sid) });
  _live.sync();
  _render();
  _panel.focus({ preventScroll: true });
  refreshConnections();
}

export function wireConnections() {
  const btn = _btn();
  if (!btn) return;
  btn.addEventListener('click', (e) => { e.stopPropagation(); setTimeout(openConnections, 0); });
  document.getElementById('overflow-plus-btn')?.addEventListener('click', refreshConnections);
  refreshConnections();
}

window.mcpNewChatChoices = newChatChoices;
