// Claude Code session button (Settings > Integrations > Machines; src/machines/routes.py). MACHINES interface:
// ccSessionButton({machine, session, cwd, commands, btnClass}) -> HTMLElement Status dot (running / not / unknown)
// + Start or Stop + Push. `cwd` / `commands` = the location's `path` and `claude_code.commands`; only Push needs
// them (without them Push is hidden). `btnClass`: the buttons' class (Settings: admin-btn-sm; project Overview:
// memory-toolbar-btn). mountSessionButton(el, {machine, session, pid, locationId, btnClass}) -> HTMLElement Same,
// mounted into `el`; Push reads the location from GET /api/projects/{pid}/code when pressed.
// refreshCcSessions(machine?) -> re-read the status of every button (one machine, or all). Admin only (the routes
// refuse others, API tokens and agent tools); a 403 removes the button. One guard `list` call per machine per
// LIST_TTL_MS is shared by all buttons on the page.

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';
import { errorText } from '../ui/widgets/panelStates.js';

const LIST_TTL_MS = 15000;
const _lists = new Map();
const _buttons = new Set();

function _url(machine, session = '', verb = '') {
  let u = `/api/machines/${encodeURIComponent(machine)}/sessions`;
  if (session) u += `/${encodeURIComponent(session)}`;
  if (verb) u += `/${verb}`;
  return u;
}

function _list(machine, fresh = false) {
  const hit = _lists.get(machine);
  if (!fresh && hit && Date.now() - hit.at < LIST_TTL_MS) return hit.promise;
  const promise = apiJson(_url(machine), { fallback: 'Could not reach the machine' });
  _lists.set(machine, { at: Date.now(), promise });
  promise.catch(() => { if (_lists.get(machine)?.promise === promise) _lists.delete(machine); });
  return promise;
}

export function refreshCcSessions(machine = '') {
  for (const b of [..._buttons]) {
    if (!b.node.isConnected) { _buttons.delete(b); continue; }
    if (!machine || b.machine === machine) b.refresh(true);
  }
}

function _say(text, kind = '') {
  try { uiModule.showToast(text, kind ? { kind } : undefined); } catch (_) { /* no toast host */ }
}

export function ccSessionButton({ machine, session, cwd = '', commands = null, loadPush = null, btnClass = 'admin-btn-sm' } = {}) {
  const dot = el('span', { class: 'project-worker-dot', 'data-state': 'checking', 'aria-hidden': 'true' });
  const label = el('span', { class: 'cc-session-label' }, 'Claude Code');
  const start = btn('Start', btnClass, null, { title: `Start Claude Code (tmux ${session}) on ${machine}`, attrs: { 'data-cc-act': 'start' } });
  const stop = btn('Stop', btnClass, null, { title: `Stop tmux session ${session} on ${machine}`, attrs: { 'data-cc-act': 'stop' } });
  const canPush = !!(loadPush || (cwd && Array.isArray(commands) && commands.length));
  const push = btn('Push commands', btnClass, null,
    { title: `Save this location's folder and commands as session ${session} on ${machine} (the machine must allow saving sessions from Outis)`, attrs: { 'data-cc-act': 'push' } });
  const node = el('span', { class: 'cc-session', 'data-cc-machine': machine, 'data-cc-session': session,
    role: 'group', 'aria-label': `Claude Code on ${machine}` }, dot, label, start, stop, canPush ? push : null);
  let state = 'checking';

  function show(next, text) {
    state = next;
    dot.dataset.state = next === 'running' ? 'running' : next === 'error' ? 'failed' : next === 'checking' ? 'checking' : '';
    label.textContent = text;
    node.title = text;
    start.hidden = next === 'running';
    stop.hidden = next !== 'running';
  }

  async function refresh(fresh = false) {
    show('checking', 'Claude Code: checking…');
    try {
      const r = await _list(machine, fresh);
      const row = (r.sessions || []).find((s) => s.session === session);
      if (!row) show('missing', `Not set up on ${machine}${canPush && r.allow_push ? ' (Push commands)' : ''}`);
      else show(row.running ? 'running' : 'stopped', row.running ? `Running on ${machine}: tmux attach -t ${session}` : `Stopped on ${machine}`);
    } catch (e) {
      if (e.status === 403) { node.remove(); _buttons.delete(entry); return; }
      show('error', errorText(e, `Could not reach ${machine}`));
    }
  }

  async function act(verb, body) {
    for (const b of [start, stop, push]) b.disabled = true;
    try {
      const r = await apiJson(_url(machine, session, verb), { method: 'POST', body: body || {}, fallback: `${verb} failed` });
      if (verb === 'start') _say(r.already ? `Already running on ${machine}` : `Started on ${machine}: tmux attach -t ${session}`);
      else if (verb === 'stop') _say(r.already ? 'Was not running' : `Stopped on ${machine}`);
      else _say(`Saved session ${session} on ${machine}`);
    } catch (e) {
      _say(errorText(e, `${verb} failed`), 'error');
    } finally {
      for (const b of [start, stop, push]) b.disabled = false;
      refreshCcSessions(machine);
    }
  }

  start.addEventListener('click', () => act('start'));
  stop.addEventListener('click', async () => {
    const ok = await uiModule.styledConfirm(`Stop the Claude Code session ${session} on ${machine}? Unsaved work in it is lost.`,
      { title: 'Stop Claude Code', confirmText: 'Stop', danger: true });
    if (ok) act('stop');
  });
  push.addEventListener('click', async () => {
    let data = { cwd, commands };
    if (loadPush) {
      try { data = await loadPush(); } catch (e) { _say(errorText(e, 'Could not read the location'), 'error'); return; }
    }
    if (!data || !data.cwd || !Array.isArray(data.commands) || !data.commands.length) {
      _say('This location has no folder or Claude Code commands to push.', 'warning');
      return;
    }
    const ok = await uiModule.styledConfirm(
      `Save session ${session} on ${machine}? Folder: ${data.cwd}. Commands: ${data.commands.join(' && ')}. Start runs exactly these on ${machine}.`,
      { title: 'Push commands', confirmText: 'Push' });
    if (ok) act('push', { cwd: data.cwd, commands: data.commands });
  });

  const entry = { node, machine, refresh };
  _buttons.add(entry);
  show('checking', 'Claude Code: checking…');
  refresh(false);
  return node;
}

export function mountSessionButton(host, { machine, session, pid, locationId, btnClass } = {}) {
  if (!host || !machine || !session) return null;
  const loadPush = pid && locationId ? async () => {
    const r = await apiJson(`/api/projects/${encodeURIComponent(pid)}/code`);
    const loc = ((r.code || {}).locations || []).find((l) => l.id === locationId);
    const cc = (loc && loc.claude_code) || {};
    return { cwd: loc ? loc.path : '', commands: cc.commands || [] };
  } : null;
  const node = ccSessionButton({ machine, session, loadPush, btnClass });
  host.replaceChildren(node);
  return node;
}
