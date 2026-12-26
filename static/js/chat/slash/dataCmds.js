import { fmtDateTime, localDay, localDateTimeInput } from '../../ui/widgets/fmtTime.js';
import promptTemplates from '../../vault/promptTemplates.js';
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../sessions.js';
import chatRenderer from '../renderer.js?v=20261027b9';
import * as todosApi from '../../tasks/api.js';
import { quickAdd } from '../quickAdd.js';
import { slashState } from './state.js';
import { _invokeSkillByName, _isCmd, _loadSkillSlashCatalog, slashReply, typewriterReply } from './shared.js';
import { _cmdOpenTarget } from './uiCmds.js';


export async function _cmdModels(args, ctx) {
  slashReply('Fetching models...');
  const res = await fetch(`${slashState.API_BASE}/api/models`, { credentials: 'same-origin' });
  const data = await res.json();
  let lines = [];
  (data.items || []).forEach(ep => {
    lines.push(`<b>${ctx.esc(ep.endpoint_name || ep.url)}</b>`);
    (ep.models || []).forEach(m => lines.push(`  ${ctx.esc(m)}`));
  });
  slashReply(`<pre>${lines.join('\n') || 'No models found'}</pre>`);
  return true;
}

export async function _cmdModel(args, ctx) {
  const sub = (args[0] || '').toLowerCase();
  if (sub === 'list' || sub === 'ls') return _cmdModels(args.slice(1), ctx);

  const model = sessionModule.getCurrentModel ? sessionModule.getCurrentModel() : '';
  const endpoint = sessionModule.getCurrentEndpointUrl ? sessionModule.getCurrentEndpointUrl() : '';
  slashReply(`<pre>${[
    `Current model: ${ctx.esc(model || 'None selected')}`,
    endpoint ? `Endpoint: ${ctx.esc(endpoint)}` : 'Endpoint: not available',
    '',
    'Usage: /model list to show all available models'
  ].join('\n')}</pre>`);
  return true;
}

export async function _cmdMcp(args, ctx) {
  const res = await fetch(`${slashState.API_BASE}/api/mcp/servers`, { credentials: 'same-origin' });
  if (!res.ok) {
    slashReply('MCP status is unavailable for this user.');
    return true;
  }
  const servers = await res.json();
  if (!Array.isArray(servers) || !servers.length) {
    slashReply('No MCP servers configured.');
    return true;
  }
  const lines = servers.map(s => {
    const status = s.status || (s.is_enabled ? 'enabled' : 'disabled');
    const enabled = Number(s.enabled_tool_count ?? s.tool_count ?? 0);
    const total = Number(s.tool_count ?? enabled);
    return `${s.name || s.id || 'MCP server'} - ${status} (${enabled}/${total} tools)`;
  });
  slashReply(`<pre>${lines.map(line => ctx.esc(line)).join('\n')}</pre>`);
  return true;
}


export async function _cmdMemoryList(args, ctx) {
  const res = await fetch(`${slashState.API_BASE}/api/memory`, { credentials: 'same-origin' });
  const data = await res.json();
  const mems = data.memory || [];
  if (!mems.length) { slashReply('No memories stored'); return true; }
  const lines = mems.slice(0, 40).map(m => `[${m.kind||'fact'}] ${m.id.slice(0,8)} — ${ctx.esc(m.text)}`);
  if (mems.length > 40) lines.push(`... and ${mems.length - 40} more`);
  slashReply(`<pre>${lines.join('\n')}</pre>`);
  return true;
}

export async function _cmdMemoryAdd(args, ctx) {
  const text = args.join(' ').trim();
  if (!text) { slashReply('Usage: /memory add Your text here'); return true; }
  let out;
  try { out = await quickAdd('memory', text); }
  catch (e) { slashReply(`Failed to add memory: ${ctx.esc(e.message || '')}`); return true; }
  if (out.duplicate) slashReply('That memory is already saved');
  else await typewriterReply(`Memory added: ${ctx.esc(text)}`);
  return true;
}

// One memory at a time (bulk in the Memory window). An id prefix must match exactly one memory: several matches
// are listed and nothing moves; one match moves to Trash with Undo.
export async function _cmdMemoryDelete(args, ctx) {
  const wanted = args.join(' ').trim();
  if (!wanted) { slashReply('Usage: /memory delete &lt;id&gt;'); return true; }
  let mems = [];
  try {
    const res = await fetch(`${slashState.API_BASE}/api/memory`, { credentials: 'same-origin' });
    mems = ((await res.json()).memory || []).filter(m => !m.archived);
  } catch (_) { slashReply('Could not load memories'); return true; }
  const exact = mems.find(m => m.id === wanted);
  const hits = exact ? [exact] : mems.filter(m => String(m.id).startsWith(wanted));
  if (!hits.length) { slashReply(`No memory with id ${ctx.esc(wanted)}`); return true; }
  if (hits.length > 1) {
    const lines = hits.slice(0, 20).map(m => `${ctx.esc(m.id.slice(0, 12))} — ${ctx.esc(String(m.text || '').slice(0, 80))}`);
    if (hits.length > 20) lines.push(`... and ${hits.length - 20} more`);
    slashReply(`${hits.length} memories start with ${ctx.esc(wanted)}; nothing moved. Give more of the id:<pre>${lines.join('\n')}</pre>`);
    return true;
  }
  const hit = hits[0];
  const res = await fetch(`${slashState.API_BASE}/api/memory/${encodeURIComponent(hit.id)}`, { method: 'DELETE', credentials: 'same-origin' });
  if (!res.ok) { slashReply('Could not move it to Trash'); return true; }
  const out = await res.json().catch(() => ({}));
  const text = String(hit.text || '');
  const preview = text.length > 50 ? `${text.slice(0, 50)}...` : text;
  await typewriterReply(`Moved to Trash: ${ctx.esc(preview)}`);
  const { undoToast } = await import('../../data/trash.js');
  undoToast('Memory moved to Trash', out.undo?.source || 'memories', out.undo?.id || hit.id);
  return true;
}

export async function _cmdMemorySearch(args, ctx) {
  const query = args.join(' ');
  if (!query) { slashReply('Usage: /memory search query'); return true; }
  const fd = new FormData(); fd.append('query', query);
  const res = await fetch(`${slashState.API_BASE}/api/memory/search`, { method: 'POST', body: fd, credentials: 'same-origin' });
  const data = await res.json();
  const mems = data.memories || [];
  if (!mems.length) { await typewriterReply(`No memories matching "${ctx.esc(query)}"`); return true; }
  const lines = mems.map(m => `[${m.kind||'fact'}] ${ctx.esc(m.text)}`);
  slashReply(`<pre>${lines.join('\n')}</pre>`);
  return true;
}


export async function _cmdSkills(args, ctx) {
  const sub = (args[0] || 'list').toLowerCase();
  const rest = args.slice(1);

  if (sub === 'list' || sub === 'ls') {
    const skills = await _loadSkillSlashCatalog(true);
    if (!skills.length) {
      slashReply('No published skills available for slash commands.');
      return true;
    }
    const lines = skills.map(s => {
      const uses = Number(s.uses || 0);
      const useText = uses > 0 ? `  uses:${uses}` : '';
      return `${ctx.esc(String(s.token || '').padEnd(24))}${ctx.esc(s.help || '')}${useText}`;
    });
    slashReply(`<pre>${lines.join('\n')}</pre>`);
    return true;
  }

  if (sub === 'search' || sub === 'find') {
    const query = rest.join(' ').trim();
    if (!query) { slashReply('Usage: /skills search query'); return true; }
    const res = await fetch(`${slashState.API_BASE}/api/skills/search`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query })
    });
    if (!res.ok) { slashReply('Skill search failed.'); return true; }
    const data = await res.json();
    const skills = Array.isArray(data.skills) ? data.skills : [];
    if (!skills.length) { slashReply(`No skills found for "${ctx.esc(query)}".`); return true; }
    const lines = skills.map(s =>
      ctx.esc(`/${s.name || s.id || ''}`.padEnd(24)) + ctx.esc(s.description || '')
    );
    slashReply(`<pre>${lines.join('\n')}</pre>`);
    return true;
  }

  if (sub === 'view' || sub === 'cat' || sub === 'show') {
    const name = (rest[0] || '').trim();
    if (!name) { slashReply('Usage: /skills view name'); return true; }
    const res = await fetch(`${slashState.API_BASE}/api/skills/${encodeURIComponent(name)}/markdown`, { credentials: 'same-origin' });
    if (!res.ok) { slashReply(`Skill "${ctx.esc(name)}" was not found.`); return true; }
    const data = await res.json();
    slashReply(`<pre>${ctx.esc(data.markdown || '')}</pre>`);
    return true;
  }

  if (sub === 'use' || sub === 'run') {
    const name = (rest[0] || '').trim();
    if (!name) { slashReply('Usage: /skills use name request'); return true; }
    return _invokeSkillByName(name, rest.slice(1).join(' ').trim(), ctx);
  }

  slashReply('Usage: /skills list | search query | view name | use name request');
  return true;
}

export async function _cmdReloadSkills(args, ctx) {
  const skills = await _loadSkillSlashCatalog(true);
  slashReply(`Reloaded skills. ${skills.length} skill command${skills.length === 1 ? '' : 's'} available.`);
  return true;
}


export async function _cmdNote(args, ctx) {
  const text = args.join(' ').trim();
  if (!text) { slashReply('Usage: /note Your note here'); return true; }
  let out;
  try { out = await quickAdd('note', text); }
  catch (e) { slashReply(`Failed to save note: ${ctx.esc(e.message || '')}`); return true; }
  uiModule.showToast?.(`Added ${out.label}: ${out.title}`, { action: 'Open', onAction: out.open, replay: { kind: 'open-page', args: { path: out.path, id: out.id } } });
  await typewriterReply(`Added to the wiki Inbox: ${ctx.esc(out.title)}`);
  return true;
}

// ── Todo / Remind ───────────────────────────────────────────────


/** Local ISO-8601, no Z/offset (calendar API format). */
function _toLocalIso(d) {
  return `${localDateTimeInput(d)}:00`;
}

/**
* Parse leading time spec: "in 30m", "today 14:00", "9am", "YYYY-MM-DD HH:MM".
* Returns { date, rest } or null.
*/
function _parseTimeSpec(input) {
  let s = (input || '').trim().replace(/^(me\s+)/i, '').trim();
  const now = new Date();

  let m = s.match(/^in\s+(\d+)\s*(m|min|mins|minutes|h|hr|hrs|hours|d|day|days)\b\s*(?:to\s+)?(.*)$/i);
  if (m) {
    const n = parseInt(m[1], 10);
    const unit = m[2].toLowerCase();
    const d = new Date(now);
    if (unit.startsWith('m')) d.setMinutes(d.getMinutes() + n);
    else if (unit.startsWith('h')) d.setHours(d.getHours() + n);
    else d.setDate(d.getDate() + n);
    return { date: d, rest: m[3].trim() };
  }

  m = s.match(/^(\d{4})-(\d{2})-(\d{2})[T\s]+(\d{1,2}):(\d{2})\s*(?:to\s+)?(.*)$/i);
  if (m) {
    const d = new Date(+m[1], +m[2]-1, +m[3], +m[4], +m[5]);
    return { date: d, rest: m[6].trim() };
  }

  m = s.match(/^(today|tomorrow)\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(?:to\s+)?(.*)$/i);
  if (m) {
    const d = new Date(now);
    if (m[1].toLowerCase() === 'tomorrow') d.setDate(d.getDate() + 1);
    let hh = parseInt(m[2], 10);
    const mm = m[3] ? parseInt(m[3], 10) : 0;
    const mer = (m[4] || '').toLowerCase();
    if (m[3] == null && !mer) return null;
    if (mer === 'pm' && hh < 12) hh += 12;
    if (mer === 'am' && hh === 12) hh = 0;
    if (hh > 23 || mm > 59) return null;
    d.setHours(hh, mm, 0, 0);
    return { date: d, rest: m[5].trim() };
  }

  m = s.match(/^(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b\s*(?:to\s+)?(.*)$/i);
  if (m) {
    const d = new Date(now);
    let hh = parseInt(m[1], 10);
    const mm = m[2] ? parseInt(m[2], 10) : 0;
    const mer = (m[3] || '').toLowerCase();
    if (mer === 'pm' && hh < 12) hh += 12;
    if (mer === 'am' && hh === 12) hh = 0;
    if (hh > 23 || mm > 59) return null;
    if (m[2] == null && !mer) return null;
    d.setHours(hh, mm, 0, 0);
    if (d.getTime() <= now.getTime()) d.setDate(d.getDate() + 1);
    return { date: d, rest: m[4].trim() };
  }

  return null;
}

function _parseDaySpec(input) {
  const m = String(input || '').trim().match(/^(today|tomorrow|tmrw|\d{4}-\d{2}-\d{2})\s+(.+)$/i);
  if (!m) return null;
  const d = new Date();
  const word = m[1].toLowerCase();
  if (word === 'tomorrow' || word === 'tmrw') d.setDate(d.getDate() + 1);
  const day = /^\d/.test(word) ? word : localDay(d);
  return { day, rest: m[2].trim() };
}

function _todoBody(text) {
  const timed = _parseTimeSpec(text);
  if (timed && timed.rest) {
    return { text: timed.rest, extra: { start: _toLocalIso(timed.date), duration: '1h' },
             when: fmtDateTime(timed.date) };
  }
  const day = _parseDaySpec(text);
  if (day) return { text: day.rest, extra: { start: day.day, due: day.day }, when: day.day };
  return { text, extra: {}, when: '' };
}

export async function _cmdTodo(args, ctx) {
  const sub = (args[0] || '').toLowerCase();
  if (sub === 'open' && args.length === 1) return _cmdOpenTarget('tasks');
  if (sub === 'list' || sub === 'ls') {
    let items;
    try { items = await todosApi.items({ view: 'all' }); }
    catch (e) { slashReply(`Failed to load tasks: ${ctx.esc(e.message || '')}`); return true; }
    if (!items.length) { slashReply('No open tasks'); return true; }
    const lines = items.slice(0, 30).map(t => {
      const when = t.day ? ` (${ctx.esc(t.day)})` : '';
      const list = t.list ? ` [${ctx.esc(t.list)}]` : '';
      return `• ${ctx.esc(String(t.title || '').slice(0, 80))}${when}${list}`;
    });
    const more = items.length > 30 ? `\n… ${items.length - 30} more — /todo open` : '';
    slashReply(`<pre>${lines.join('\n')}${more}</pre>`);
    return true;
  }
  const rest = (sub === 'add' ? args.slice(1) : args).join(' ').trim();
  if (!rest) { slashReply('Usage: /todo Your task  ·  /todo tomorrow 14:00 Team call  ·  /todo 2026-10-20 Title  ·  /todo list  ·  /todo open'); return true; }
  const { text, extra, when } = _todoBody(rest);
  let out;
  try {
    out = await quickAdd('task', text, extra);
  } catch (e) {
    slashReply(`Failed to add task: ${ctx.esc(e.message || '')}`);
    return true;
  }
  await typewriterReply(`Task added: ${ctx.esc(out.title)}${when ? ` (${ctx.esc(when)})` : ''}`);
  return true;
}


export async function _cmdWebSearch(args, ctx) {
  const query = args.join(' ');
  if (!query) { slashReply('Usage: /search &lt;query&gt;'); return true; }
  const chk = document.getElementById('web-toggle');
  const btn = document.getElementById('web-toggle-btn');
  if (chk) chk.checked = true;
  if (btn) btn.classList.add('active');
  uiModule.el('message').value = query;
  return false;
}

export async function _cmdUsage(args, ctx) {
  const sid = ctx.sid;
  if (!sid) {
    slashReply('No active session.');
    return true;
  }

  let session = null;
  try {
    const sessions = sessionModule.getSessions ? sessionModule.getSessions() : [];
    session = (sessions || []).find(s => s.id === sid) || null;
    if (!session) {
      const res = await fetch(`${slashState.API_BASE}/api/sessions`, { credentials: 'same-origin' });
      if (res.ok) {
        const data = await res.json();
        const items = Array.isArray(data) ? data : (data.sessions || data.items || []);
        session = items.find(s => s.id === sid) || null;
      }
    }
  } catch (_) {}

  const model = session?.model || 'Unknown';
  const endpointUrl = session?.endpoint_url || (
    sessionModule.getCurrentEndpointUrl ? sessionModule.getCurrentEndpointUrl() : ''
  );
  const messageCount = Number(session?.message_count || 0);
  const totalTokens = Number(session?.total_tokens || 0);
  const costTracked = chatRenderer.isCostTrackedEndpoint ? chatRenderer.isCostTrackedEndpoint(endpointUrl) : true;
  const cost = chatRenderer.getSessionCost ? Number(chatRenderer.getSessionCost(sid) || 0) : 0;
  const costLine = cost > 0
    ? `Estimated local cost: $${cost < 0.01 ? cost.toFixed(4) : cost.toFixed(3)}`
    : costTracked
      ? 'Estimated local cost: unavailable or zero'
      : 'Estimated local cost: no billable usage recorded';

  slashReply(`<pre>${[
    `Session: ${ctx.esc(session?.name || 'Current chat')}`,
    `Model: ${ctx.esc(model)}`,
    `Messages: ${messageCount.toLocaleString()}`,
    `Recorded tokens: ${totalTokens.toLocaleString()}`,
    costLine,
    '',
    'Provider account usage is not available from here; check the provider dashboard for account quota/billing.'
  ].join('\n')}</pre>`);
  return true;
}


export function _lastSentUserBubble() {
  const box = document.getElementById('chat-history');
  if (!box) return null;
  const users = Array.from(box.querySelectorAll('.msg.msg-user:not(.msg-user-steer):not(.msg-user-queued)'));
  for (let i = users.length - 1; i >= 0; i--) {
    const raw = (users[i].dataset.raw || users[i].querySelector('.body')?.textContent || '').trim();
    if (!_isCmd(raw)) return users[i];
  }
  return null;
}

export async function _cmdTemplate(args) {
  const words = Array.isArray(args) ? args.filter(Boolean) : [];
  if (!words.length) {
    setTimeout(() => promptTemplates.openTemplatePicker(''), 50);
    return true;
  }
  await promptTemplates.useTemplate(words[0], words.slice(1).join(' '));
  return true;
}

export async function _cmdAttach(args) {
  const mod = window.contextRefs;
  if (!mod?.openPicker) { slashReply('Attach is still loading; try again.'); return true; }
  const words = Array.isArray(args) ? args : [];
  const kind = mod.kindOf(words[0]);
  const query = (kind ? words.slice(1) : words).join(' ');
  setTimeout(() => mod.openPicker(kind || 'note', query), 50);
  return true;
}
