import { diffHtml } from '../ui/widgets/lineDiff.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';

export { esc };

/** "Send to chat...": queue pane card as note in a picked chat. */
export function sendToChatButton(attrs) {
  return `<button type="button" class="lookout-send-chat" ${attrs}`
    + ' title="Queue this as a Lookout note in a chat you pick">Send to chat...</button>';
}

/** in-chat Lookout sends to own chat only. */
export function sendHereButton(attrs) {
  return `<button type="button" class="lookout-send-here" ${attrs}`
    + ' title="Queue this as a Lookout note for this chat\'s agent">Send to agent</button>';
}

/** Where result went (no second Send). */
export function sentLine(text) {
  return `<div class="lookout-meta lookout-sent-line">${esc(text)}</div>`;
}

export const openedSent = new Set();
const X_SVG = drawIcon('x', { size: 12 });

/** One-line entry: click opens card, x dismisses.
 *  ``chat``: chat suggestion (x goes to lookout/index.js). */
export function sentMini({ id, kind, label, text, chat = false, xLabel = 'Dismiss', xTitle = 'Dismiss', extraClass = '' }) {
  return `<div class="lookout-card lookout-sent lookout-mini${extraClass ? ' ' + extraClass : ''}" data-id="${esc(id)}" data-kind="${esc(kind)}">`
    + `<button type="button" class="lookout-mini-open" data-id="${esc(id)}" aria-expanded="false" title="Show the card">`
    + `<span class="lookout-kind">${esc(label)}</span><span class="lookout-mini-text">${esc(text)}</span></button>`
    + `<button type="button" class="lookout-dismiss lookout-mini-x" ${chat ? 'data-chat="1" ' : ''}data-id="${esc(id)}"`
    + ` aria-label="${esc(xLabel)}" title="${esc(xTitle)}">${X_SVG}</button></div>`;
}

/** Opened card's way back to one line. */
export function minimizeButton(id) {
  return `<button type="button" class="lookout-run lookout-mini-close" data-id="${esc(id)}">Minimize</button>`;
}

/** Reads in one line, repeats merged ("Manage tasks x2, Wiki (1 failed)"). */
export function readsLine(reads) {
  const seen = new Map();
  for (const r of reads || []) {
    const name = String(r?.title || r?.tool || '').trim();
    if (!name) continue;
    const e = seen.get(name) || { n: 0, failed: 0 };
    e.n += 1;
    if (!r.ok) e.failed += 1;
    seen.set(name, e);
  }
  return [...seen].map(([name, e]) => name + (e.n > 1 ? ` x${e.n}` : '')
    + (e.failed ? (e.failed === e.n ? ' (failed)' : ` (${e.failed} failed)`) : '')).join(', ');
}

/** Lookout revised the card in place (update op). */
export function revisedTag(s) {
  return s && s.revision ? '<span class="lookout-revised-tag" title="Lookout revised this card">Updated</span>' : '';
}

/** Lookout withdrew it (withdraw op, claim done, chat moved on): faded line with the reason. */
export function withdrawnMini(s, { label = 'Withdrawn', chat = false } = {}) {
  return sentMini({ id: s.id, kind: s.kind, chat, label, extraClass: 'lookout-withdrawn',
    text: goneWhy(s) + ': ' + (s.text || '') });
}

/** Shared Lookout card frame. */
export function cardShell({ id, kind, label, body, reason = '', actions = '', extraClass = '', attrs = '', tag = '' }) {
  return `<div class="lookout-card${extraClass ? ' ' + extraClass : ''}" data-id="${esc(id)}" data-kind="${esc(kind)}"${attrs ? ' ' + attrs : ''}>`
    + `<div class="lookout-kind">${esc(label)}${tag}</div>${body}`
    + (reason ? `<div class="lookout-reason">${esc(reason)}</div>` : '')
    + `<div class="lookout-actions">${actions}</div></div>`;
}


/** One-tap action state by action id: {status: confirm|running|done|failed, summary}. */
export const linkActions = new Map();
const OPEN_VERB = {
  wiki: 'Open page', document: 'Open document', automation: 'Open automation', task: 'Open task',
  entity: 'Open entity', memory: 'Open memory', chat: 'Open chat', project: 'Open project',
  setting: 'Open in Settings', note: 'Open page',
};

/** Body + buttons for a card's checked ``open`` (pane.js handles the clicks). */
export function linkParts(s) {
  const o = s && s.open;
  if (!o || !o.kind || !o.id) return { body: '', actions: '' };
  const id = esc(s.id);
  const title = o.label ? ` title="${esc(o.label)}"` : '';
  let actions = `<button type="button" class="lookout-accept lookout-open-link" data-id="${id}"${title}>`
    + `${OPEN_VERB[o.kind] || 'Open'}</button>`;
  if (o.kind === 'wiki') {
    actions += `<button type="button" class="lookout-run lookout-edit-link" data-id="${id}"`
      + ` title="Edit this page in the wiki editor">Edit</button>`;
  }
  let body = '';
  const a = o.action;
  if (a && a.id) {
    const aid = esc(a.id);
    const st = linkActions.get(a.id) || {};
    if (st.status === 'confirm' || st.status === 'running') {
      const d = a.describe || {};
      body = '<div class="lookout-confirm" role="group" aria-label="Confirm action">'
        + `<div class="lookout-lead">Will run: ${esc(d.title || a.label || '')}</div>`
        + ((a.text || d.asked) ? `<div class="lookout-text">${esc(a.text || d.asked)}</div>` : '')
        + (s.untrusted ? '<div class="lookout-meta lookout-pane-warn">Based on outside content (mail, chats or web): check before you confirm.</div>' : '')
        + '</div>';
      actions += `<button type="button" class="lookout-accept lookout-link-confirm" data-id="${id}" data-action="${aid}"`
        + `${st.status === 'running' ? ' disabled' : ''}>${st.status === 'running' ? 'Running...' : 'Confirm'}</button>`
        + `<button type="button" class="lookout-dismiss lookout-link-cancel" data-id="${id}" data-action="${aid}">Cancel</button>`;
    } else if (st.status === 'done' || st.status === 'failed') {
      body = `<div class="lookout-meta lookout-pane-outcome">${esc((st.status === 'failed' ? 'Failed: ' : 'Done: ') + (st.summary || ''))}</div>`;
    } else {
      actions += `<button type="button" class="lookout-run lookout-link-action" data-id="${id}" data-action="${aid}">`
        + `${esc(a.label || 'Run')}...</button>`;
    }
  }
  return { body, actions };
}


export const CHAT_KIND_LABEL = {
  hint: 'Tip for the agent', check: 'Worth checking', memory: 'Memory', skill: 'Skill',
  persona: 'Persona', file_chat: 'Wiki', task: 'Task', answer: 'Answer',
  skill_update: 'Skill update',
  lesson: 'Lesson',
};
const CHAT_ACTION_LABEL = {
  hint: 'Send to agent', check: 'Ask agent to check', memory: 'Save', skill: 'Use skill', persona: 'Switch',
  file_chat: 'File chat', task: 'Create task', answer: 'Send to agent', lesson: 'Save',
};
const NOTE_KINDS = new Set(['hint', 'check', 'skill', 'answer']);

export function noteLead(s) {
  if (GONE.has(s.status)) return 'Withdrawn: ' + goneWhy(s) + '.';
  if (s.status === 'used') return 'I told the agent' + (s.round ? ` (at step ${s.round})` : '') + ':';
  if (s.status === 'sent') {
    return s.live ? 'I\'ll tell the agent (queued for its next step):'
      : (s.after ? 'I\'ll tell the agent (queued for your next message, as a note on the answer it missed):'
        : 'I\'ll tell the agent (queued for your next message):');
  }
  return 'I\'d like to tell the agent:';
}
const GONE = new Set(['dropped', 'stale', 'withdrawn']);
const GONE_WHY = { dropped: 'the chat moved on before the agent got it', stale: 'the answer already covered it' };
/** Why card was withdrawn. */
export function goneWhy(s) { return s.gone || GONE_WHY[s.status] || 'the agent was not told'; }

const LESSON_KIND = {
  problem: 'Went wrong', pattern: 'Pattern noticed', approach: 'Worked well',
  preference: 'Your preference', shortcut: 'Shortcut',
};
function _lessonBody(s) {
  const p = s.payload || {};
  const where = p.target === 'memory' ? 'Save as a memory:'
    : p.target === 'entity' ? `Add a fact to ${esc(p.entity || 'the entity')}:`
      : p.target === 'wiki' ? `Edit the wiki page ${esc(p.page || '')}:`
        : p.new ? `Save as a new draft skill ${esc(p.skill || '')}:`
          : `Propose an update of the skill ${esc(p.skill || '')} (for review):`;
  let what = `<div class="lookout-text lookout-quote">${esc(s.text)}</div>`;
  const diffOpts = { header: false, context: Infinity, className: 'lookout-diff', numbers: false };
  if (p.find) {
    what = diffHtml(String(p.find), String(p.replace || ''), { ...diffOpts, label: 'Proposed edit' });
  } else if (p.append) {
    what = diffHtml('', String(p.append), { ...diffOpts, label: 'Proposed addition' });
  }
  const lead = LESSON_KIND[p.type] ? LESSON_KIND[p.type] + (p.noticed ? ': ' + p.noticed : '')
    : (p.noticed ? 'Lesson: ' + p.noticed : 'Lesson from this chat');
  return `<div class="lookout-lead">${esc(lead)}</div>`
    + `<div class="lookout-meta">${where}</div>${what}`
    + (s.untrusted ? '<div class="lookout-meta">Written after outside content: check it before you save.</div>' : '');
}

function _taskListPicker(p) {
  const lists = Array.isArray(p.lists) && p.lists.length ? p.lists : ['Inbox'];
  const pick = lists.includes(p.list) ? p.list : lists[0];
  return '<label class="lookout-field">List <select class="lookout-task-list">'
    + lists.map(n => `<option value="${esc(n)}"${n === pick ? ' selected' : ''}>${esc(n)}</option>`).join('')
    + '</select></label>';
}

function _chatBody(s) {
  if (s.kind === 'hint' || s.kind === 'check') {
    // Queued note never claims agent was told; live one told at next step.
    const p = s.payload || {};
    const verified = s.kind === 'check' && p.claim && p.verified === 'missing'
      ? `<div class="lookout-meta">Looked up: ${esc(p.verified_why || 'not found')}.</div>` : '';
    return `<div class="lookout-lead">${noteLead(s)}</div><div class="lookout-text">${esc(s.text)}</div>${verified}`;
  }
  if (s.kind === 'lesson') return _lessonBody(s);
  if (s.kind === 'task') {
    const p = s.payload || {};
    return '<label class="lookout-field">Title <input type="text" class="lookout-task-title" maxlength="200"'
      + ` value="${esc(p.title || s.text)}"></label>`
      + _taskListPicker(p)
      + (p.due ? `<div class="lookout-meta">Due: ${esc(p.due)}</div>` : '')
      + (p.notes ? `<div class="lookout-meta">${esc(p.notes)}</div>` : '');
  }
  if (s.kind === 'memory') return `<div class="lookout-text lookout-quote">${esc(s.text)}</div>`;
  if (s.kind === 'answer') {
    const q = (s.payload || {}).question || '';
    return (q ? `<div class="lookout-lead">You asked: ${esc(q)}</div>` : '')
      + `<div class="lookout-text">${esc(s.text)}</div>`;
  }
  return `<div class="lookout-text">${esc(s.text)}</div>`;
}

/** Chat suggestion card; buttons carry data-chat="1" for lookout/index.js. ``labels``: card names from Settings >
 * Lookout. Targets this chat only; sent shows no second Send. */
export function chatCard(s, labels = {}) {
  const id = esc(s.id);
  const label = labels[s.kind] || CHAT_KIND_LABEL[s.kind] || s.kind;
  const dropped = GONE.has(s.status);
  const told = s.status === 'used';
  const mini = !!s.sent_to_chat || dropped || told;
  const waiting = !dropped && !!s.sent_to_chat && !!s.sent_waiting;
  const withdrawTitle = 'Withdraw this note before the agent gets it';
  if (dropped && !openedSent.has(s.id)) return withdrawnMini(s, { chat: true });
  if (mini && !openedSent.has(s.id)) {
    return sentMini({ id: s.id, kind: s.kind, chat: true,
      label: dropped ? 'Withdrawn' : (told ? 'Told the agent' : (waiting ? 'Queued' : 'Told the agent')),
      text: dropped ? goneWhy(s) + ': ' + (s.text || '')
        : (told ? 'I told the agent: ' : (waiting ? 'I\'ll tell the agent (queued): ' : 'I told the agent: ')) + (s.text || ''),
      ...(waiting ? { xLabel: "Don't send", xTitle: "Don't send: " + withdrawTitle.toLowerCase() } : {}) });
  }
  const sent = s.status === 'sent' || dropped || told;
  const noteKind = NOTE_KINDS.has(s.kind);
  let act = sent ? '' : `<button type="button" class="lookout-accept" data-chat="1" data-id="${id}">${CHAT_ACTION_LABEL[s.kind] || 'Accept'}</button>`;
  let body = _chatBody(s);
  if (s.kind === 'skill_update') {
    act = `<button type="button" class="lookout-accept lookout-skill-open" data-skill="${esc((s.payload || {}).skill || '')}">Open skill</button>`;
  } else if (!noteKind && !sent && s.kind !== 'lesson') {
    if (s.sent_to_chat) body += sentLine(s.sent_waiting ? 'I\'ll tell the agent (queued for your next message).' : 'I told the agent.');
    else act += sendHereButton(`data-chat="1" data-id="${id}"`);
  }
  const link = mini ? { body: '', actions: '' } : linkParts(s);
  body += link.body;
  act += link.actions;
  const dismiss = `<button type="button" class="lookout-dismiss" data-chat="1" data-id="${id}"`
    + ((s.status === 'sent' && !told) || waiting ? ` title="${withdrawTitle}">Don't send` : '>Dismiss') + '</button>';
  return cardShell({
    id: s.id, kind: s.kind, label,
    body, reason: s.reason || '',
    extraClass: [(sent && !s.live) || s.sent_to_chat ? 'lookout-sent' : '', s.revision ? 'lookout-revised' : '']
      .filter(Boolean).join(' '),
    tag: revisedTag(s),
    actions: (mini ? minimizeButton(s.id) : '') + act + dismiss,
  });
}
