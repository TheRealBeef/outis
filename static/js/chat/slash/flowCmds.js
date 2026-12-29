import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../sessions.js';
import spinnerModule from '../../ui/widgets/spinner.js';
import { runRecap } from '../summaries.js';
import { esc as _escText } from '../../ui/widgets/escape.js';
import { apiJson } from '../../ui/boot/http.js';
import { slashState } from './state.js';
import { REFUSED, _isCmd, slashReply } from './shared.js';
import { _lastSentUserBubble } from './dataCmds.js';

function _wizardHiddenNote(def) {
  return `"${def.title}" is hidden. Show it again in Settings > Set up > Wizards.`;
}

const _SETUP_ALIASES = {
  host: 'model_host', model: 'model_host', local: 'model_host', server: 'model_host', cloud: 'model_host', api: 'model_host',
  email: 'email_account', mail: 'email_account', account: 'email_account',
  mcp: 'mcp_server', tools: 'mcp_server', tasks: 'ticktick',
};
const _WIZARD_ALIASES = {
  automations: 'automation', personas: 'persona', skills: 'skill', research: 'research_project',
  rule: 'email_rule',
};

export async function _pickFlow(kind, raw) {
  const mod = await import('../../settings/wizards/wizardRunner.js');
  const all = (await mod.listWizards().catch(() => [])).filter((w) => (w.kind || 'create') === kind);
  const aliases = kind === 'setup' ? _SETUP_ALIASES : _WIZARD_ALIASES;
  const id = all.some((w) => w.id === raw) ? raw : (aliases[raw] || '');
  return { mod, all, hit: all.find((w) => w.id === id) };
}

export async function _cmdWizard(args) {
  const words = Array.isArray(args) ? args : [];
  const raw = String(words[0] || '').toLowerCase().replace(/-/g, '_');
  const text = words.slice(1).join(' ').trim();
  if (!raw) {
    const mod = await import('../../settings/wizards/wizardRunner.js');
    setTimeout(() => mod.openWizardPicker([], { title: 'Wizards', kind: 'create' }), 300);
    return true;
  }
  if (raw === 'project' || raw === 'projects') {
    const projects = await import('../../projects/index.js');
    setTimeout(() => projects.openNewProjectDialog(), 300);
    return true;
  }
  const { mod, all, hit } = await _pickFlow('create', raw);
  if (!hit) {
    const setup = await _pickFlow('setup', raw);
    if (setup.hit) { slashReply(`"${setup.hit.title}" is a set-up step: use /setup ${raw}`); return true; }
    slashReply('Usage: /wizard <name> [what it should do]. Wizards: ' + all.filter((w) => !w.hidden).map((w) => w.id).join(', '));
    return true;
  }
  if (hit.hidden) { slashReply(_wizardHiddenNote(hit)); return true; }
  if (hit.id === 'automation') {
    const aw = await import('../../automations/wizard.js');
    setTimeout(() => aw.startAutomationWizard(text), 400);
    return true;
  }
  setTimeout(() => mod.openWizard(hit.id), 300);
  return true;
}

const TYPE_ARG = { plan: 'plan', ask: 'ask', goal: 'goal', research: 'research', auto: 'auto', off: 'auto' };
const TYPE_REPLY = {
  auto: 'Auto: the agent picks what fits.',
  ask: 'Ask: the chat only looks and answers; it changes nothing.',
  plan: 'Plan: the agent makes a plan before it changes anything.',
  goal: 'Goal: your next message is the goal; the chat keeps working until it is done and checked.',
  research: 'Research: your next message is the question; many sources are read and a report is written.',
};

export async function _cmdPlan(args, ctx = {}) {
  const words = (Array.isArray(args) ? args : []).map(String).filter(Boolean);
  const first = (words[0] || 'plan').toLowerCase();
  const state = TYPE_ARG[first] || 'plan';
  const text = (TYPE_ARG[first] ? words.slice(1) : words).join(' ').trim();
  if (!window.chatType) { slashReply('Still loading; try again.'); return text ? REFUSED : true; }
  if (window.chatType.running()) {
    slashReply('A goal is running in this chat. Stop it first (the Goal button beside the persona); a message you send steers it.');
    return text ? REFUSED : true;
  }
  if (window.personaChooser?.current?.()?.plan_locked && state !== 'plan') {
    slashReply('This persona always plans first; pick another persona to change that.');
    return text ? REFUSED : true;
  }
  const why = window.chatType.blocked(state);
  if (why) { slashReply(`${window.chatType.typeName(state)}: ${why[0].toLowerCase()}${why.slice(1)}.`); return text ? REFUSED : true; }
  if (text && slashState._isStreamingFn()) { slashReply('An answer is still running; stop it first.'); return REFUSED; }
  window.chatType.set(state);
  if (!text) {
    slashReply(TYPE_REPLY[state]);
    return true;
  }
  const sid = ctx.sid || sessionModule.getCurrentSessionId?.() || '';
  setTimeout(() => {  // after the send debounce; never into a chat opened meanwhile
    if ((sessionModule.getCurrentSessionId?.() || '') !== sid) {
      uiModule.showToast('Chat changed: the request was not sent');
      return;
    }
    window.chatModule?.sendKeepingDraft?.(text);
  }, 400);
  return true;
}

export async function _cmdGoal(args, ctx) {
  return _cmdPlan(['goal', ...(Array.isArray(args) ? args : [])], ctx);
}

export async function _cmdAsk(args, ctx) {
  return _cmdPlan(['ask', ...(Array.isArray(args) ? args : [])], ctx);
}

export async function _cmdResearch(args, ctx) {
  return _cmdPlan(['research', ...(Array.isArray(args) ? args : [])], ctx);
}

export async function _cmdRetry(args, ctx) {
  if (!ctx.sid) { slashReply('No active chat'); return true; }
  if (slashState._isStreamingFn()) { slashReply('An answer is still running; stop it first.'); return REFUSED; }
  const bubble = _lastSentUserBubble();
  if (!bubble || !window.chatModule?.resendUserMessage) { slashReply('Nothing to retry yet.'); return true; }
  setTimeout(() => window.chatModule.resendUserMessage(bubble), 350);
  return true;
}

export async function _cmdUndo(args, ctx) {
  if (!ctx.sid) { slashReply('No active chat'); return true; }
  if (slashState._isStreamingFn()) { slashReply('An answer is still running; stop it first.'); return REFUSED; }
  const bubble = _lastSentUserBubble();
  if (!bubble) { slashReply('Nothing to undo.'); return true; }
  await _rewindTo(ctx.sid, bubble);
  return true;
}

async function _rewindTo(sid, bubble) {
  const text = (bubble.dataset.raw || bubble.querySelector('.body')?.textContent || '').trim();
  if (!bubble.dataset.dbId) { slashReply('This message is not saved yet. Reload the chat and try again.'); return false; }
  const res = await fetch(`${slashState.API_BASE}/api/session/${encodeURIComponent(sid)}/truncate`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ before_msg_id: bubble.dataset.dbId, undoable: true }),
  });
  if (!res.ok) { slashReply('Rewind failed (' + res.status + ')'); return false; }
  const undoToken = (await res.json().catch(() => ({})))?.undo_token;
  window.dispatchEvent(new CustomEvent('outis:chat-history-changed', { detail: { sid } }));
  let node = bubble;
  while (node) {
    const prev = node;
    node = node.nextElementSibling;
    prev.remove();
  }
  setTimeout(() => {
    const input = document.getElementById('message');
    if (input && text) {
      input.value = text;
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.focus();
    }
  }, 50);
  if (undoToken) {
    uiModule.undoToastFor('Rewound the chat', async () => {
        try {
          await apiJson(`${slashState.API_BASE}/api/session/${encodeURIComponent(sid)}/untruncate`, { body: { token: undoToken } });
          const input = document.getElementById('message');
          if (input && text && input.value.trim() === text) {
            input.value = '';
            input.dispatchEvent(new Event('input', { bubbles: true }));
          }
          await sessionModule.selectSession(sid);
          window.dispatchEvent(new CustomEvent('outis:chat-history-changed', { detail: { sid } }));
          uiModule.showToast('Restored');
        } catch (e) {
          uiModule.showError(`Could not undo the rewind: ${e.message || e}`);
        }
      });
  }
  return true;
}

function _sentUserBubbles() {
  const box = document.getElementById('chat-history');
  if (!box) return [];
  return Array.from(box.querySelectorAll('.msg.msg-user:not(.msg-user-steer):not(.msg-user-queued)')).filter((b) => {
    const raw = (b.dataset.raw || b.querySelector('.body')?.textContent || '').trim();
    return raw && !_isCmd(raw);
  });
}

function _messagesPreview(bubble) {
  const text = (bubble.dataset.raw || bubble.querySelector('.body')?.textContent || '').replace(/\s+/g, ' ').trim();
  return text.length > 120 ? text.slice(0, 119) + '…' : text;
}

export async function _cmdMessages(args, ctx) {
  if (!ctx.sid) { slashReply('No active chat'); return true; }
  const bubbles = _sentUserBubbles();
  if (!bubbles.length) { slashReply('Nothing sent in this chat yet.'); return true; }
  setTimeout(() => _openMessages(ctx.sid), 50);
  return true;
}

function _openMessages(sid) {
  // styledDialog: Escape, backdrop, Tab trap, focus return.
  const dlg = uiModule.styledDialog({
    id: 'messages-picker', title: 'Your messages in this chat', className: 'context-ref-box',
    body: '<div class="context-ref-note messages-note"></div>'
      + '<div class="context-ref-results messages-results" role="listbox" tabindex="0"></div>',
    buttons: [{ label: 'Close', value: null, className: 'messages-close' }],
    focus: '.messages-results',
  });
  const { overlay } = dlg;
  const list = overlay.querySelector('.messages-results');
  const note = overlay.querySelector('.messages-note');
  let bubbles = _sentUserBubbles();
  let sel = bubbles.length - 1;
  const busy = () => slashState._isStreamingFn();

  const draw = () => {
    note.textContent = 'Enter jumps to a message. Rewind removes it and everything after (its text goes back into the box); Retry sends it again.'
      + (sessionModule.hasOlderHistory?.() ? ' Earlier messages appear here once you scroll up to load them.' : '');
    list.innerHTML = bubbles.map((b, i) => `<div class="slash-ac-row messages-row${i === sel ? ' slash-ac-row-sel' : ''}" role="option" data-idx="${i}">`
      + `<span class="slash-ac-token">${i + 1}</span><span class="slash-ac-help messages-text">${_escText(_messagesPreview(b))}</span>`
      + '<span class="messages-actions"><button type="button" class="confirm-btn confirm-btn-secondary" data-act="rewind">Rewind</button>'
      + '<button type="button" class="confirm-btn confirm-btn-secondary" data-act="retry">Retry</button></span></div>').join('');
    list.querySelector('.slash-ac-row-sel')?.scrollIntoView({ block: 'nearest' });
  };
  const close = () => dlg.close(null);
  const jump = (b) => {
    close();
    b.scrollIntoView({ block: 'center' });
    b.classList.add('messages-flash');
    setTimeout(() => b.classList.remove('messages-flash'), 1600);
  };
  const act = async (what, b) => {
    if (busy()) { note.textContent = 'An answer is still running; stop it first.'; return; }
    if (what === 'retry') {
      if (!window.chatModule?.resendUserMessage) return;
      close();
      setTimeout(() => window.chatModule.resendUserMessage(b), 350);
      return;
    }
    close();
    await _rewindTo(sid, b);
  };
  const onClick = (e) => {
    const row = e.target.closest('.messages-row');
    if (!row) return;
    const b = bubbles[Number(row.dataset.idx)];
    const btn = e.target.closest('button[data-act]');
    if (btn) act(btn.dataset.act, b);
    else jump(b);
  };
  const onKey = (e) => {
    if (e.key === 'Enter' && !e.target.closest('button')) { e.preventDefault(); if (bubbles[sel]) jump(bubbles[sel]); return; }
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + bubbles.length) % bubbles.length;
      draw();
    }
  };
  draw();
  overlay.addEventListener('click', onClick);
  overlay.addEventListener('keydown', onKey);
}

export async function _cmdCompact(args, ctx) {
  if (!ctx.sid) { slashReply('No active chat to compact'); return true; }
  const reply = slashReply('Compacting context ');
  const compactSpinner = spinnerModule.create('Compacting context', 'inline', 'whirlpool');
  if (reply?.body) {
    const spinnerEl = compactSpinner.createElement();
    spinnerEl.style.position = 'relative';
    spinnerEl.style.top = '2px';
    reply.body.appendChild(spinnerEl);
    compactSpinner.start(110);
  }
  const res = await fetch(`${slashState.API_BASE}/api/session/${encodeURIComponent(ctx.sid)}/compact`, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json' },
  });
  compactSpinner.destroy();
  if (res.ok) {
    const d = await res.json();
    slashReply(`Conversation compacted. Summarized ${d.summarized || 0} older messages, kept ${d.kept || 0} recent messages.`);
    if (sessionModule?.selectSession) await sessionModule.selectSession(ctx.sid);
  } else {
    let detail = 'Compaction failed';
    try {
      const err = await res.json();
      detail = err.detail || detail;
    } catch {}
    slashReply(ctx.esc(detail));
  }
  return true;
}

export async function _cmdLearn(args, ctx) {
  if (!ctx.sid) { slashReply('No active chat'); return true; }
  if (slashState._isStreamingFn()) { slashReply('An answer is still running; stop it first.'); return REFUSED; }
  const focus = (Array.isArray(args) ? args : []).join(' ').trim();
  const m = await import('../../skills/actions.js');
  await m.saveAsSkill(null, { focus, sid: ctx.sid });
  return true;
}

export async function _cmdRefine(args, ctx) {
  if (!ctx.sid) { slashReply('No active chat'); return true; }
  if (slashState._isStreamingFn()) { slashReply('An answer is still running; stop it first.'); return REFUSED; }
  const parts = Array.isArray(args) ? args : [];
  const m = await import('../../skills/actions.js');
  await m.updateSkill(null, { name: (parts[0] || '').trim(), focus: parts.slice(1).join(' ').trim(), sid: ctx.sid });
  return true;
}

export async function _cmdRecap(args, ctx) {
  if (!ctx.sid) { slashReply('No active chat to recap'); return true; }
  if (slashState._isStreamingFn()) { slashReply('An answer is still running; stop it first.'); return REFUSED; }
  const focus = (Array.isArray(args) ? args : []).join(' ').trim();
  try {
    await runRecap(ctx.sid, focus);
  } catch (err) {
    slashReply(ctx.esc(err.message || 'Recap failed'));
  }
  return true;
}


async function _cmdTts(args, ctx) {
  const text = args.join(' ');
  if (!text) { slashReply('Usage: /tts &lt;text to speak&gt;'); return true; }
  slashReply('Synthesizing...');
  try {
    const res = await fetch(`${slashState.API_BASE}/api/tts/synthesize`, {
      method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, format: 'base64' })
    });
    if (res.ok) {
      const data = await res.json();
      if (data.audio) {
        const bytes = Uint8Array.from(atob(data.audio), c => c.charCodeAt(0));
        const url = URL.createObjectURL(new Blob([bytes], { type: 'audio/wav' }));
        const audio = new Audio(url);
        audio.onended = () => URL.revokeObjectURL(url);
        try {
          await audio.play();
          slashReply('Playing...');
        } catch (_) {
          URL.revokeObjectURL(url);
          slashReply('Could not play the audio.');
        }
      } else { slashReply('No audio returned'); }
    } else { slashReply('TTS failed (is Kokoro running?)'); }
  } catch(e) { slashReply('TTS service unavailable'); }
  return true;
}

// ── Command prefix ──────────────────────────────────────────────

export async function _cmdDaily(args) {
  const day = (Array.isArray(args) ? args : []).join(' ').trim();
  if (day && !/^\d{4}-\d{2}-\d{2}$/.test(day)) { slashReply('Usage: /daily [YYYY-MM-DD]'); return true; }
  const nb = window.libraryModule;
  if (!nb?.openDaily) { slashReply('The wiki is still loading; try again.'); return true; }
  setTimeout(() => nb.openDaily(day || undefined), 50);
  return true;
}

export async function _cmdFileChat(args) {
  if (!window.notebookJobs?.fileChat) { slashReply('The wiki is still loading; try again.'); return true; }
  const focus = (Array.isArray(args) ? args : []).join(' ').trim();
  setTimeout(() => window.notebookJobs.fileChat({ focus }), 50);
  return true;
}

export async function _cmdTidy(args, ctx) {
  const { runHousekeeping } = await import('../../data/housekeepingRuns.js');
  const folder = (Array.isArray(args) ? args : []).join(' ').trim().replace(/^\/+|\/+$/g, '');
  const params = { area: 'wiki' };
  if (folder) params.folder = folder;
  const persona = ctx?.sid ? window.personaChooser?.current?.()?.id : '';
  if (persona) params.persona = persona;
  if (!ctx?.sid) {
    slashReply(`Tidying ${folder ? folder + '/' : 'the wiki'} in the background; the result shows when it ends (Running > Activity).`);
    setTimeout(() => runHousekeeping('organise_tidy', params).catch((e) => window.uiModule?.showToast?.(e.message)), 50);
    return true;
  }
  slashReply(`Tidying ${folder ? folder + '/' : 'the wiki'} in the background; its progress card shows below, each change with its own Undo.`);
  setTimeout(() => _tidyInChat({ ...params, session_id: ctx.sid }), 50);
  return true;
}

async function _tidyInChat(params) {
  const { startHousekeeping, waitForRun } = await import('../../data/housekeepingRuns.js');
  const refresh = () => { try { window.notebookJobs?.poll?.(); } catch (_) { /* next tick */ } };
  try {
    const started = await startHousekeeping('organise_tidy', params);
    let shown = false;
    await waitForRun(started.run_id, (run) => { if (!shown && run.record) { shown = true; refresh(); } });
    refresh();
  } catch (e) {
    window.uiModule?.showToast?.(e.message);
  }
}

export async function _cmdLookout(args, ctx) {
  if (!ctx.sid) { slashReply('No active chat'); return true; }
  if (!window.lookout?.runNow) { slashReply('Lookout is still loading; try again.'); return true; }
  const text = (Array.isArray(args) ? args : []).join(' ').trim();
  setTimeout(() => (text ? window.lookout.ask(text) : window.lookout.runNow()), 50);
  return true;
}
