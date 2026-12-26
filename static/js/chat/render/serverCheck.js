import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { BRAND_NAME } from '../../ui/theme/branding.js';
import { isChatTail, lastChatChild } from '../tail.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { RESEND_ICON } from './shared.js';

const SERVER_CHECK_ICON = svgIcon('shield-check', { size: 12 });
const _SERVER_CHECK_ALERT = new Set(['change_failed', 'change_not_seen', 'incomplete']);
const _SERVER_CHECK_TOP = new Set(['change_failed', 'change_not_seen', 'unverified_change', 'change_unknown', 'incomplete']);
const UNVERIFIED_CLAIM_TITLE = 'No tool result in this turn shows this happened';

function _serverCheckLabel(note) {
  const label = String((note && note.label) || 'Server check');
  const cut = label.indexOf(' · ');
  return cut >= 0 ? [label.slice(0, cut), label.slice(cut + 3)] : [label, ''];
}

function _callNode(box, callId) {
  if (!box || !callId) return null;
  const found = box.querySelectorAll('.agent-thread-node[data-call-id]');
  for (let i = found.length - 1; i >= 0; i--) {
    if (found[i].dataset.callId === String(callId)) return found[i];
  }
  return null;
}

export function serverCheckNode(note, box) {
  const esc = uiModule.esc;
  const [head, status] = _serverCheckLabel(note);
  const items = Array.isArray(note && note.items) ? note.items : [];
  const rows = items.map(raw => {
    const item = (raw && typeof raw === 'object') ? raw : { text: String(raw || '') };
    const lines = [`<div class="server-check-item-text">${esc(item.text || '')}</div>`];
    if (item.args) lines.push(`<div class="server-check-item-meta">Sent: ${esc(item.args)}</div>`);
    if (item.result) lines.push(`<div class="server-check-item-meta">Reply: ${esc(item.result)}</div>`);
    if (item.why) lines.push(`<div class="server-check-item-meta">${note && note.kind === 'unverified_claims' ? 'Why unsure' : 'Missing'}: ${esc(item.why)}</div>`);
    if (item.call_id && _callNode(box, item.call_id)) {
      lines.push(`<a href="#" class="server-check-jump" data-call-id="${esc(item.call_id)}">Jump to call</a>`);
    }
    return `<li>${lines.join('')}</li>`;
  }).join('');
  const node = document.createElement('div');
  node.className = 'agent-thread-node server-check-node' + (_SERVER_CHECK_ALERT.has(note && note.kind) ? ' error' : '');
  node.dataset.kind = String((note && note.kind) || '');
  const actions = Array.isArray(note && note.actions) ? note.actions : [];
  const continueBtn = actions.includes('continue')
    ? '<button type="button" class="server-check-continue continue-btn resume-btn" title="Continue the answer from where it stopped"><span class="resume-btn-label">Continue</span>' + svgIcon('play-filled', { cls: 'resume-btn-icon' }) + '</button>'
    : '';
  const retryBtn = actions.includes('retry')
    ? '<button type="button" class="server-check-retry continue-btn resume-btn" title="Send the question again"><span class="resume-btn-label">Retry</span>' + RESEND_ICON + '</button>'
    : '';
  node.innerHTML = `<div class="agent-thread-dot"></div><div class="agent-thread-header"><span class="agent-thread-tool-icon">${SERVER_CHECK_ICON}</span><span class="agent-thread-tool">${esc(head)}</span>${status ? `<span class="agent-thread-status">${esc(status)}</span>` : ''}${continueBtn}${retryBtn}<span class="agent-thread-chevron" aria-hidden="true"></span></div><div class="agent-thread-content">${note && note.detail ? `<div class="server-check-detail">${esc(note.detail)}</div>` : ''}${rows ? `<ul class="server-check-items">${rows}</ul>` : ''}</div>`;
  return node;
}

export function appendServerCheck(box, notes, { merge = true } = {}) {
  if (!box || !Array.isArray(notes) || !notes.length) return null;
  const valid = notes.filter(note => note && typeof note === 'object');
  const answer = _turnAnswerBubble(box);
  const top = answer ? valid.filter(note => _SERVER_CHECK_TOP.has(note.kind)) : [];
  const after = valid.filter(note => !top.includes(note));
  if (answer) {
    answer._serverCheckTop = top;
    answer._claimMarks = _claimMarks(valid);
    _applyServerCheckToAnswer(answer, box);
  }
  if (!after.length) return null;
  let thread = null;
  let last = lastChatChild(box);
  while (last && (last.style.display === 'none' || last.classList.contains('agent-thinking-dots') || isChatTail(last))) {
    last = last.previousElementSibling;
  }
  if (merge && last && last.classList.contains('agent-thread') && !last.classList.contains('server-check-thread')) {
    thread = last;
  }
  const created = !thread;
  if (created) {
    thread = document.createElement('div');
    thread.className = 'agent-thread server-check-thread';
    if (last && (last.classList.contains('msg') || last.classList.contains('agent-thread'))) thread.classList.add('has-top');
  }
  for (const note of after) thread.appendChild(serverCheckNode(note, box));
  if (created) box.appendChild(thread);
  return created ? thread : null;
}

function _turnAnswerBubble(box) {
  let el = lastChatChild(box);
  while (el) {
    if (el.classList.contains('msg-user')) return null;
    if (el.classList.contains('msg') && el.classList.contains('msg-ai') && el.style.display !== 'none') {
      const body = el.querySelector(':scope > .body');
      if (body && body.textContent.trim()) return el;
    }
    el = el.previousElementSibling;
  }
  return null;
}

function _claimMarks(notes) {
  const marks = [];
  for (const note of notes) {
    if (note.kind !== 'unverified_claims' || !Array.isArray(note.items)) continue;
    for (const item of note.items) {
      if (item && typeof item.mark === 'string' && item.mark.trim()) marks.push(item.mark);
    }
  }
  return marks;
}

function _applyServerCheckToAnswer(answer, box) {
  const top = answer._serverCheckTop || [];
  if (top.length && !answer.querySelector(':scope > .server-check-top')) {
    const wrap = document.createElement('div');
    wrap.className = 'server-check-top';
    wrap.setAttribute('role', 'note');
    for (const note of top) wrap.appendChild(serverCheckNode(note, box));
    const body = answer.querySelector(':scope > .body');
    answer.insertBefore(wrap, body || null);
  }
  const body = answer.querySelector(':scope > .body');
  if (body) for (const mark of answer._claimMarks || []) markUnverifiedClaim(body, mark);
}

export function refreshServerCheckMarks(box) {
  if (!box) return;
  box.querySelectorAll('.msg.msg-ai').forEach(answer => {
    if (answer._claimMarks || answer._serverCheckTop) _applyServerCheckToAnswer(answer, box);
  });
}

const _MARK_SKIP = new Set(['PRE', 'SCRIPT', 'STYLE', 'TEXTAREA', 'BUTTON']);
const _QUOTES = { '‘': "'", '’': "'", '“': '"', '”': '"' };

function _normChar(ch) {
  return _QUOTES[ch] || ch;
}

// Wrap ``mark`` text in span.claim-unverified; splits text nodes only (never HTML). True if found.
export function markUnverifiedClaim(root, mark) {
  const target = Array.from(String(mark || '').replace(/\s+/g, ' ').trim()).map(_normChar).join('');
  if (!root || !target) return false;
  const chars = [];
  let text = '';
  let lastSpace = true;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      for (let el = node.parentElement; el && el !== root; el = el.parentElement) {
        if (_MARK_SKIP.has(el.tagName) || el.classList.contains('thinking-section')
            || el.classList.contains('claim-unverified')) return NodeFilter.FILTER_REJECT;
      }
      return NodeFilter.FILTER_ACCEPT;
    },
  });
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const value = node.nodeValue;
    for (let i = 0; i < value.length; i++) {
      const space = /\s/.test(value[i]);
      if (space && lastSpace) continue;
      text += space ? ' ' : _normChar(value[i]);
      chars.push([node, i]);
      lastSpace = space;
    }
    if (node.parentElement && /^(P|LI|DIV|H[1-6]|TD|TH|BLOCKQUOTE)$/.test(node.parentElement.tagName)
        && !node.nextSibling && !lastSpace) {
      text += ' ';
      chars.push([node, value.length]);
      lastSpace = true;
    }
  }
  const at = text.indexOf(target);
  if (at < 0) return false;
  const runs = new Map();
  for (let k = at; k < at + target.length; k++) {
    const [node, offset] = chars[k];
    if (offset >= node.nodeValue.length) continue;
    const run = runs.get(node);
    if (run) run[1] = offset + 1;
    else runs.set(node, [offset, offset + 1]);
  }
  for (const [node, [from, to]] of runs) {
    let piece = node;
    if (from > 0) piece = piece.splitText(from);
    if (to - from < piece.nodeValue.length) piece.splitText(to - from);
    const span = document.createElement('span');
    span.className = 'claim-unverified';
    span.title = UNVERIFIED_CLAIM_TITLE;
    piece.parentNode.insertBefore(span, piece);
    span.appendChild(piece);
  }
  return true;
}

export function continueCutOffAnswer(button) {
  const node = button && button.closest('.server-check-node');
  const box = document.getElementById('chat-history');
  if (!node || !box || !window.chatModule) return false;
  let wrap = node.closest('.agent-thread');
  while (wrap && !(wrap.classList.contains('msg') && wrap.classList.contains('msg-ai'))) {
    wrap = wrap.previousElementSibling;
  }
  const answers = box.querySelectorAll('.msg.msg-ai');
  const isLast = wrap && answers.length && answers[answers.length - 1] === wrap;
  if (!window.chatModule.sendKeepingDraft) return false;
  _markCutOffContinued(node);
  window.chatModule.sendKeepingDraft(CONTINUE_TEXT, { mergeInto: isLast ? wrap : null });
  return true;
}

export function jumpToServerCheckCall(link) {
  const box = document.getElementById('chat-history');
  const node = _callNode(box, link && link.dataset ? link.dataset.callId : '');
  if (!node) return false;
  node.scrollIntoView({ block: 'center', behavior: 'smooth' });
  node.classList.add('server-check-target');
  setTimeout(() => node.classList.remove('server-check-target'), 1600);
  return true;
}

const _LEGACY_EFFECT = /External operation ([^;\n]{1,200}?) (reported success; any external change it made was not independently verified\.|reported failure; it may have partially taken effect\.|has an unknown outcome; it may or may not have taken effect\.)/g;
const _LEGACY_OMITTED = /\n*Unsupported execution claims were omitted: ([^\n]{1,300}?)\.\s*$/;

function _legacyToolLabel(tool) {
  const parts = String(tool).split('__');
  return parts.length >= 3 && parts[0] === 'mcp' ? parts[1] + ' › ' + parts.slice(2).join('__') : String(tool);
}

export function liftLegacyServerCheck(text) {
  let value = typeof text === 'string' ? text : '';
  const notes = [];
  const tail = value.match(/(?:\s*External operation [^\n]*?(?:verified\.|taken effect\.))+\s*$/);
  if (tail && tail[0].replace(_LEGACY_EFFECT, '').trim() === '') {
    const groups = { unverified_change: [], change_failed: [], change_unknown: [] };
    for (const m of tail[0].matchAll(_LEGACY_EFFECT)) {
      const label = _legacyToolLabel(m[1]);
      if (m[2].startsWith('reported success')) groups.unverified_change.push(label + ' said it succeeded');
      else if (m[2].startsWith('reported failure')) groups.change_failed.push(label + ' reported a failure; it may have partly happened.');
      else groups.change_unknown.push(label + ' outcome unknown; it may or may not have happened.');
    }
    const words = {
      unverified_change: ['not double-checked', "No read from the service in this turn showed these changes, so " + BRAND_NAME + " can't confirm they took effect."],
      change_failed: ['reported a failure', 'The tool said it failed, but part of the change may still have happened.'],
      change_unknown: ['with unknown outcome', BRAND_NAME + " couldn't tell whether these took effect."],
    };
    for (const kind of Object.keys(groups)) {
      const items = groups[kind];
      if (!items.length) continue;
      notes.push({
        kind,
        label: `Server check · ${items.length} change${items.length === 1 ? '' : 's'} ${words[kind][0]}`,
        detail: words[kind][1],
        items: items.map(t => ({ text: t })),
      });
    }
    value = value.slice(0, tail.index);
  }
  const omitted = value.match(_LEGACY_OMITTED);
  if (omitted) {
    notes.unshift({
      kind: 'claims_removed',
      label: 'Server check · Claims removed',
      detail: 'Something no tool result in this turn backs was taken out: ' + omitted[1] + '.',
      items: [],
    });
    value = value.slice(0, omitted.index);
  }
  return { text: notes.length ? value.trimEnd() : text, notes };
}

const CONTINUE_TEXT = 'Continue from where you left off.';

function _markCutOffContinued(node) {
  if (!node) return;
  node.querySelectorAll('.server-check-continue').forEach(b => b.remove());
  const status = node.querySelector('.agent-thread-status');
  if (status && !node.dataset.continued) status.textContent += ' \u00b7 continued';
  node.dataset.continued = '1';
}

export function _settleContinueButtons(role, content) {
  const box = document.getElementById('chat-history');
  if (!box) return;
  box.querySelectorAll('.server-check-retry').forEach(b => b.remove());
  const live = box.querySelectorAll('.server-check-node[data-kind="cut_off"]:not([data-continued])');
  if (live.length && role === 'user' && String(content || '').trim() === CONTINUE_TEXT) {
    _markCutOffContinued(live[live.length - 1]);
  }
  box.querySelectorAll('.server-check-continue, .server-check-retry').forEach(b => b.remove());
}

export function retryFailedTurn(button) {
  const box = document.getElementById('chat-history');
  if (!box || !button) return;
  let el = button.closest('.msg, .agent-thread');
  while (el && el.parentElement !== box) el = el.parentElement;
  for (; el; el = el.previousElementSibling) {
    if (el.classList.contains('msg-user')) {
      window.chatModule?.resendUserMessage?.(el);
      return;
    }
  }
}
