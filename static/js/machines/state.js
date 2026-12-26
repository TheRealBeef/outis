// Machine online status, Wake-on-LAN button and git state chips (src/machines/online.py, gitstate.py). MACHINES2
// interface: machineStatuses(fresh?) -> Promise<{name: {state: online|offline|unknown, checked_at, address}}>
// onlineDot(machine) -> HTMLElement live dot (shared poll of /api/machines/status every POLL_MS)
// wakeButton(machine, {onSent}) -> HTMLElement admin button; the server refuses agents and API tokens
// machineGit(machine, refresh='stale') -> Promise<{state, message, repos: [GitState], checked_at, source}>
// repoFor(git, path) -> GitState | null; gitStateText(st) -> string; gitStateChip(st) -> HTMLElement Admin only: a
// 403 makes every helper quietly show nothing.

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { relTime } from '../ui/widgets/relTime.js';

const POLL_MS = 60000;
const GIT_TTL_MS = 60000;
let _status = null;
let _timer = null;
const _dots = new Set();
const _git = new Map();
let _denied = false;

export function machineStatuses(fresh = false) {
  if (_denied) return Promise.resolve({});
  if (!fresh && _status && Date.now() - _status.at < POLL_MS - 1000) return _status.promise;
  const promise = apiJson('/api/machines/status').then(r => r.machines || {}).catch((e) => {
    if (e.status === 403) _denied = true;
    if (_status?.promise === promise) _status = null;
    return {};
  });
  _status = { at: Date.now(), promise };
  return promise;
}

const WORDS = { online: 'online', offline: 'offline (asleep or off)', unknown: 'no address to check' };

function _paint(entry, all) {
  const st = all[entry.machine];
  const state = st ? st.state : '';
  entry.node.dataset.state = state === 'online' ? 'running' : state === 'offline' ? 'stopped' : '';
  entry.node.dataset.online = state || 'unknown';
  entry.node.title = st ? `${entry.machine}: ${WORDS[state] || state}${st.checked_at ? ` · checked ${relTime(st.checked_at)}` : ''}` : `${entry.machine}: not checked`;
  entry.node.setAttribute('aria-label', entry.node.title);
}

async function _poll(fresh = false) {
  for (const d of [..._dots]) if (!d.node.isConnected) _dots.delete(d);
  if (!_dots.size) { clearInterval(_timer); _timer = null; return; }
  const all = await machineStatuses(fresh);
  if (_denied) { for (const d of _dots) d.node.remove(); _dots.clear(); return; }
  for (const d of _dots) _paint(d, all);
}

export function refreshMachineStatus() { return _poll(true); }

export function onlineDot(machine) {
  const node = el('span', { class: 'project-worker-dot machine-online-dot', 'data-online-machine': machine, role: 'img' });
  const entry = { node, machine };
  _dots.add(entry);
  machineStatuses().then(all => { if (_denied) node.remove(); else _paint(entry, all); });
  if (!_timer) _timer = setInterval(() => _poll(false), POLL_MS);
  return node;
}

export function wakeButton(machine, { onSent = null } = {}) {
  const b = btn('Wake', 'admin-btn-sm', async () => {
    b.disabled = true;
    try {
      const r = await apiJson(`/api/machines/${encodeURIComponent(machine)}/wake`, { method: 'POST', body: {}, fallback: 'Not sent' });
      uiModule.showToast(`Wake packet sent to ${machine} (${r.via === 'host' ? 'from the Run on host machine' : 'from Outis'}). It shows online once it is up.`);
      if (onSent) onSent(r);
      setTimeout(() => _poll(true), 20000);
    } catch (e) {
      uiModule.showToast(errorText(e, 'Not sent'), { kind: 'error' });
    } finally {
      b.disabled = false;
    }
  }, { title: `Send a Wake-on-LAN packet to ${machine}`, attrs: { 'data-machine-wake': machine } });
  return b;
}

export function machineGit(machine, refresh = 'stale') {
  if (_denied) return Promise.resolve(null);
  const hit = _git.get(machine);
  if (refresh !== 'force' && hit && Date.now() - hit.at < GIT_TTL_MS) return hit.promise;
  const promise = apiJson(`/api/machines/${encodeURIComponent(machine)}/git?refresh=${refresh}`).catch((e) => {
    if (e.status === 403) _denied = true;
    if (_git.get(machine)?.promise === promise) _git.delete(machine);
    return null;
  });
  _git.set(machine, { at: Date.now(), promise });
  return promise;
}

function _norm(p) { return String(p || '').replace(/\/+$/, '') || '/'; }

export function repoFor(git, path) {
  const want = _norm(path);
  return ((git && git.repos) || []).find(r => _norm(r.path) === want) || null;
}

export function gitStateText(st) {
  if (!st) return '';
  if (!st.ok) return st.error || 'not readable';
  const parts = [st.detached ? 'detached' : (st.branch || '?')];
  if (st.upstream && st.ahead != null) {
    if (!st.ahead && !st.behind) parts.push(`even with ${st.upstream}`);
    else parts.push([st.ahead ? `${st.ahead} ahead` : '', st.behind ? `${st.behind} behind` : ''].filter(Boolean).join(', '));
  } else if (!st.detached) parts.push('no upstream');
  if (st.uncommitted) parts.push(`${st.uncommitted} changed`);
  if (st.untracked) parts.push(`${st.untracked} untracked`);
  if (!st.uncommitted && !st.untracked) parts.push('clean');
  return parts.join(' · ');
}

export function gitStateChip(st) {
  if (!st) return null;
  const lc = st.last_commit;
  const title = [gitStateText(st), lc ? `Last commit ${lc.sha.slice(0, 8)} ${relTime(lc.at)}: ${lc.subject}` : '',
    st.checked_at ? `Checked ${relTime(st.checked_at)} (ahead / behind as of the last fetch)` : ''].filter(Boolean).join('\n');
  const warn = !st.ok;
  return el('span', { class: `project-badge machine-git-chip${warn ? ' project-badge-warn' : ''}`, title, 'data-git-path': st.path },
    gitStateText(st) + (st.ok && lc ? ` · ${relTime(lc.at)}` : ''));
}
