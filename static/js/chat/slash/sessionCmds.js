import sessionModule from '../sessions.js';
import { slashState } from './state.js';
import { _hideWelcomeScreen, _resolveSession, slashReply, typewriterReply } from './shared.js';
import { fmtTime } from '../../ui/widgets/fmtTime.js';

export async function _cmdSessionNew(args, ctx) {
  const name = args.join(' ') || `Chat ${fmtTime(new Date(), { seconds: true })}`;
  const sessions = sessionModule.getSessions();
  const curSess = sessions.find(s => s.id === ctx.sid);
  let endpointUrl = curSess ? curSess.endpoint_url || '' : '';
  let model = curSess ? curSess.model || '' : '';
  let endpointId = curSess ? curSess.endpoint_id || '' : '';

  if (!endpointUrl || !model) {
    try {
      const dcRes = await fetch(`${slashState.API_BASE}/api/default-chat`);
      const dc = await dcRes.json();
      if (dc.endpoint_url && dc.model) {
        endpointUrl = dc.endpoint_url;
        model = dc.model;
        endpointId = dc.endpoint_id || '';
      }
    } catch (e) { /* ignore */ }
  }
  if (!endpointUrl || !model) {
    const withModel = sessions.filter(s => s.endpoint_url && s.model && !s.archived);
    if (withModel.length > 0) {
      endpointUrl = withModel[0].endpoint_url;
      model = withModel[0].model;
      endpointId = withModel[0].endpoint_id || '';
    }
  }
  if (!endpointUrl || !model) {
    try {
      const mRes = await fetch(`${slashState.API_BASE}/api/models`, { credentials: 'same-origin' });
      const mData = await mRes.json();
      for (const ep of (mData.items || [])) {
        if (ep.models && ep.models.length && ep.url) {
          endpointUrl = ep.url;
          model = ep.models[0];
          endpointId = ep.endpoint_id || '';
          break;
        }
      }
    } catch (e) { /* ignore */ }
  }
  if (!endpointUrl || !model) {
    slashReply('No model available — open the model picker and use the <code>+</code> button to add a model endpoint.');
    return true;
  }

  const fd = new FormData();
  fd.append('name', name);
  fd.append('endpoint_url', endpointUrl);
  fd.append('model', model);
  fd.append('skip_validation', 'true');
  if (endpointId) fd.append('endpoint_id', endpointId);
  const res = await fetch(`${slashState.API_BASE}/api/session`, { method: 'POST', body: fd, credentials: 'same-origin' });
  if (res.ok) {
    const data = await res.json();
    await sessionModule.loadSessions();
    await sessionModule.selectSession(data.id, { showLoading: false });
    _hideWelcomeScreen();
    const shortModel = (model || '').split('/').pop();
    await typewriterReply(`New session — ${shortModel || 'ready'}.`);
  } else { const err = await res.json().catch(() => null); slashReply('Failed to create session' + (err?.detail ? ': ' + ctx.esc(err.detail) : '')); }
  return true;
}

export async function _cmdSessionDelete(args, ctx) {
  const arg = args.join(' ').trim();
  if (!sessionModule.trashSessions) { slashReply('Chats are still loading; try again.'); return true; }
  if (arg === 'all') {
    const ids = sessionModule.getSessions().filter(s => !s.archived).map(s => s.id);
    if (!ids.length) { slashReply('No chats to delete'); return true; }
    const { moved, kept, failed } = await sessionModule.trashSessions(ids);
    let msg = `Moved ${moved.length} chat${moved.length !== 1 ? 's' : ''} to the Trash`;
    if (kept) msg += `, kept ${kept} favourite${kept !== 1 ? 's' : ''}`;
    if (failed.length) msg += `, ${failed.length} failed`;
    slashReply(msg);
    return true;
  }
  const target = _resolveSession(arg) || ctx.sid;
  if (!target) { slashReply('No chat to delete'); return true; }
  const sess = sessionModule.getSessions().find(s => s.id === target);
  if (sess?.is_important) { slashReply('Unfavourite the chat before deleting it'); return true; }
  const label = sess ? `"${ctx.esc(sess.name || target.slice(0,8))}"` : target.slice(0,8);
  if (target === ctx.sid) { await sessionModule.deleteCurrentSessionFromTopMenu(); return true; }
  const { moved, failed } = await sessionModule.trashSessions([target]);
  if (moved.length) await typewriterReply(`Moved ${label} to the Trash`);
  else slashReply('Delete failed' + (failed[0]?.error ? ': ' + ctx.esc(failed[0].error) : ''));
  return true;
}

export async function _cmdSessionArchive(args, ctx) {
  const target = _resolveSession(args[0]) || ctx.sid;
  if (!target) { slashReply('No session to archive'); return true; }
  const sessions = sessionModule.getSessions();
  const sess = sessions.find(s => s.id === target);
  const label = sess ? `"${ctx.esc(sess.name || target.slice(0,8))}"` : target.slice(0,8);
  if (sess && sess.archived) { await typewriterReply(`${label} is already archived`); return true; }
  const res = await fetch(`${slashState.API_BASE}/api/session/${target}/archive`, { method: 'POST', credentials: 'same-origin' });
  if (res.ok) { await typewriterReply(`Archived ${label}`); await sessionModule.loadSessions(); }
  else { slashReply('Archive failed'); }
  return true;
}

export async function _cmdSessionRename(args, ctx) {
  const newName = args.join(' ');
  if (!newName) { slashReply('Usage: /chats rename New Name'); return true; }
  const fd = new FormData(); fd.append('name', newName);
  const res = await fetch(`${slashState.API_BASE}/api/session/${ctx.sid}`, { method: 'PATCH', body: fd, credentials: 'same-origin' });
  if (res.ok) { await typewriterReply(`Renamed to "${ctx.esc(newName)}"`); await sessionModule.loadSessions(); }
  else { slashReply('Rename failed'); }
  return true;
}

export async function _cmdSessionImportant(args, ctx) {
  const fd = new FormData(); fd.append('important', 'true');
  await fetch(`${slashState.API_BASE}/api/session/${ctx.sid}/important`, { method: 'POST', body: fd, credentials: 'same-origin' });
  await typewriterReply('Chat marked as a favourite');
  return true;
}

export async function _cmdSessionUnimportant(args, ctx) {
  const fd = new FormData(); fd.append('important', 'false');
  await fetch(`${slashState.API_BASE}/api/session/${ctx.sid}/important`, { method: 'POST', body: fd, credentials: 'same-origin' });
  await typewriterReply('Chat is no longer a favourite');
  return true;
}

export async function _cmdSessionFork(args, ctx) {
  if (!ctx.sid) { slashReply('No active session'); return true; }
  const keepCount = parseInt(args[0]) || 0;
  const res = await fetch(`${slashState.API_BASE}/api/session/${ctx.sid}/fork`, {
    method: 'POST', credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ keep_count: keepCount })
  });
  if (res.ok) {
    const data = await res.json();
    await sessionModule.loadSessions();
    await sessionModule.selectSession(data.id);
    await typewriterReply(`Forked session (${data.kept || 0} messages)`);
  } else { slashReply('Fork failed'); }
  return true;
}

async function _cmdSessionList(args, ctx) {
  const sessions = sessionModule.getSessions();
  const active = sessions.filter(s => !s.archived);
  if (!active.length) { slashReply('No active sessions'); return true; }
  const lines = active.slice(0, 40).map(s => {
    const current = s.id === ctx.sid ? ' <b>(current)</b>' : '';
    return `${ctx.esc(s.name || 'Untitled')} <span style="opacity:0.5">${s.id.slice(0,8)}</span>${current}`;
  });
  if (active.length > 40) lines.push(`... and ${active.length - 40} more`);
  slashReply(`<pre>${lines.join('\n')}</pre>`);
  return true;
}

export async function _cmdSessionSwitch(args, ctx) {
  const query = args.join(' ').toLowerCase();
  if (!query) { slashReply('Usage: /chats switch &lt;name or id&gt;'); return true; }
  const sessions = sessionModule.getSessions();
  const match = sessions.find(s => !s.archived && (
    s.id.startsWith(query) || (s.name || '').toLowerCase().includes(query)
  ));
  if (match) {
    await sessionModule.selectSession(match.id);
    await typewriterReply(`Switched to "${ctx.esc(match.name)}"`);
  } else { await typewriterReply(`No session matching "${ctx.esc(query)}"`); }
  return true;
}

export async function _cmdSessionSort(args, ctx) {
  slashReply('Tidying chats...');
  try {
    const { runHousekeeping } = await import('../../data/housekeepingRuns.js');
    const persona = ctx.sid ? window.personaChooser?.current?.()?.id : '';
    const run = await runHousekeeping('chats_tidy', persona ? { persona } : {}, { onUndone: () => sessionModule.loadSessions() });
    await sessionModule.loadSessions();
    await typewriterReply(run ? ctx.esc(run.result || run.error || 'Done.') : 'Still running; see Running > Activity.');
  } catch (e) { slashReply(`Tidy failed: ${ctx.esc(e.message || 'error')}`); }
  return true;
}

export async function _cmdSessionInfo(args, ctx) {
  if (!ctx.sid) { slashReply('No active session'); return true; }
  const sessions = sessionModule.getSessions();
  const s = sessions.find(ss => ss.id === ctx.sid);
  if (!s) { slashReply('Session not found'); return true; }
  slashReply(`<pre>Session: ${ctx.esc(s.name || 'Untitled')}
ID:      ${s.id}
Model:   ${ctx.esc(s.model || '?')}
Folder:  ${ctx.esc(s.folder || '(none)')}
Messages: ${s.message_count || '?'}
Created: ${s.created_at || '?'}</pre>`);
  return true;
}

export async function _cmdSessionClear(args, ctx) {
  document.getElementById('chat-history').innerHTML = '';
  slashReply('Chat display cleared');
  return true;
}

export async function _cmdSessionExport(args, ctx) {
  if (!ctx.sid) { slashReply('No active session'); return true; }
  let filename = '';
  let fmt = 'md';
  const raw = args.join(' ').trim();
  const redir = raw.match(/^>\s*(.+)/);
  if (redir) {
    filename = redir[1].trim();
    const ext = filename.split('.').pop().toLowerCase();
    if (['json','txt','html','md'].includes(ext)) fmt = ext;
  } else if (raw) {
    const a = raw.toLowerCase();
    if (['json','txt','html','md'].includes(a)) fmt = a;
  }
  const params = new URLSearchParams({ fmt });
  if (filename) params.set('filename', filename);
  window.open(`${slashState.API_BASE}/api/session/${ctx.sid}/export?${params}`, '_blank');
  slashReply(`Exporting as .${fmt}${filename ? ' → ' + filename : ''}...`);
  return true;
}
