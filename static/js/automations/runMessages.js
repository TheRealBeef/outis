// A run's messages (send_user), its run log fold, the reply thread and the reply box. Used by Activity rows
// (activity.js) and the automation's run list (detail.js); server src/automations/messages.py. headlineHtml: the
// messages and replies, always shown under the run's head (never inside its fold); runMessagesHtml: what stays in
// the opened run (the run log fold, the reply box).

import * as api from './api.js';
import { esc, icon, fmtInZone } from './util.js';
import { messageHtml } from './messageText.js';
import { outputHtml } from './runs.js';
import { loadingHtml } from '../ui/widgets/panelStates.js';
import { S } from './state.js';
import { picturesHtml, hydratePictures } from '../messages/pictures.js';
import { questionsHtml, hydrateQuestions } from '../messages/questions.js';

const _drafts = new Map();
const _sending = new Set();
let _focusRun = '';

/** Model automation run that finished: it has a message area (and Reply). */
export function hasMessageArea(run, type) {
  const t = type || run.automation_type || 'llm';
  const d = run.details || {};
  return t === 'llm' && !['running', 'queued'].includes(run.status)
    && ((d.messages || []).length > 0 || !!d.no_message || (d.thread || []).length > 0);
}

function _when(iso) {
  return iso ? `<span class="automation-dim automsg-when">${esc(fmtInZone(iso, S.zone))}</span>` : '';
}

function _fold(label, html) {
  return `<details class="fold automsg-fold"><summary class="automation-dim">${esc(label)}</summary><div class="automation-run-output automation-log-row-body">${html}</div></details>`;
}

function _messageCard(text, at, attach, m = {}) {
  const asks = questionsHtml({ id: m.message_id, questions: m.questions, answers: m.answers });
  return `<div class="automsg-message automation-run-output automation-log-row-body">${messageHtml(text)}</div>${picturesHtml(attach)}${asks}${_when(at)}`;
}

function _entryHtml(e) {
  const who = e.role === 'user' ? 'You' : 'Automation';
  let body;
  if (e.role === 'agent' && e.status === 'pending') body = loadingHtml('Answering…');
  else if (e.role === 'agent' && e.status === 'failed') body = `<div class="automation-run-error"><pre>${esc(e.text || 'The reply failed.')}</pre></div>`;
  else if (e.role === 'agent' && e.no_message) body = `<div class="automation-dim">No message sent</div>${_fold('Its final text', outputHtml(e.text))}`;
  else body = (e.messages || [e]).map(m => `<div class="automsg-message automation-run-output automation-log-row-body">${messageHtml(m.text)}</div>${picturesHtml(m.attach)}`).join('');
  const log = e.role === 'agent' && e.answer ? _fold('Run log', outputHtml(e.answer)) : '';
  return `<div class="automsg-entry" data-role="${esc(e.role)}"><div class="automation-section-label">${who} ${_when(e.at)}</div>${body}${log}</div>`;
}

/** Headline of a finished model run: its messages and the reply thread, outside any fold ('' = none). */
export function headlineHtml(run, type) {
  if (!hasMessageArea(run, type)) return '';
  const d = run.details || {};
  const msgs = Array.isArray(d.messages) ? d.messages : [];
  const thread = Array.isArray(d.thread) ? d.thread : [];
  const parts = [];
  if (msgs.length) {
    parts.push(`<div class="automation-section-label">${msgs.length > 1 ? 'Messages' : 'Message'}</div>`);
    parts.push(msgs.map(m => _messageCard(m.text, msgs.length > 1 ? m.at : '', m.attach, m)).join(''));
  } else if (d.no_message) {
    parts.push('<div class="automsg-none automation-dim">No message sent</div>');
  }
  if (thread.length) parts.push(`<div class="automsg-thread">${thread.map(_entryHtml).join('')}</div>`);
  return `<div class="automsg automsg-headline" data-run-id="${esc(run.id)}">${parts.join('')}</div>`;
}

/** Opened run: the run log fold (text not sent) and the reply box; messages are in ``headlineHtml``. */
export function runMessagesHtml(run) {
  const d = run.details || {};
  const msgs = Array.isArray(d.messages) ? d.messages : [];
  const thread = Array.isArray(d.thread) ? d.thread : [];
  const parts = [];
  if (msgs.length) {
    if (String(d.answer || '').trim()) parts.push(_fold('Run log (not sent)', outputHtml(d.answer)));
  } else if (d.no_message) {
    if (String(run.result || '').trim()) parts.push(_fold('Its final text', outputHtml(run.result)));
  }
  const pending = thread.some(e => e.status === 'pending') || _sending.has(run.id);
  const draft = _drafts.get(run.id) || '';
  parts.push(`
    <form class="automsg-reply" data-automsg-reply="${esc(run.id)}">
      <textarea class="automation-form-input automsg-reply-input" rows="2" aria-label="Reply to this message" placeholder="Reply: ask for more detail…"${pending ? ' disabled' : ''}>${esc(draft)}</textarea>
      <button type="submit" class="memory-toolbar-btn" title="Send (Ctrl+Enter)"${pending ? ' disabled' : ''}>${icon('reply', 11)}<span>Reply</span></button>
    </form>`);
  return `<div class="automsg" data-run-id="${esc(run.id)}">${parts.join('')}</div>`;
}

/** Focus the reply box of ``runId`` once it is drawn (Inbox Reply). */
export function focusReply(runId) {
  _focusRun = String(runId || '');
  return _applyFocus();
}

function _applyFocus() {
  if (!_focusRun) return false;
  const box = document.querySelector(`form[data-automsg-reply="${CSS.escape(_focusRun)}"] textarea`);
  if (!box) return false;
  box.focus();
  box.scrollIntoView?.({ block: 'nearest' });
  _focusRun = '';
  return true;
}

/** Before a render: keep the reply box being typed in focused across it. */
export function beforeRender() {
  const el = document.activeElement;
  const form = el?.closest?.('form[data-automsg-reply]');
  if (form && !_focusRun) _focusRun = form.dataset.automsgReply;
}

/** After a render: message pictures drawn, pending focus; true when a reply box took it. */
export function afterRender() {
  hydratePictures(document);
  hydrateQuestions(document);
  return _applyFocus();
}

/**
 * Wire reply boxes under ``root`` once. ``findRun(id)`` -> the run object; ``rerender()`` redraws.
 */
export function wireReplies(root, { findRun, rerender, onError }) {
  if (!root || root.dataset.automsgWired) return;
  root.dataset.automsgWired = '1';
  const send = async (form) => {
    const id = form.dataset.automsgReply;
    const box = form.querySelector('textarea');
    const text = String(box?.value || '').trim();
    const run = findRun(id);
    if (!text || !run || _sending.has(id)) return;
    _sending.add(id);
    rerender();
    try {
      const out = await api.replyToRun(id, text);
      _drafts.delete(id);
      run.details = { ...(run.details || {}), thread: out.thread || [] };
    } catch (e) {
      onError?.(e.message || 'Could not send the reply');
    } finally {
      _sending.delete(id);
      rerender();
    }
  };
  root.addEventListener('submit', (e) => {
    const form = e.target.closest?.('form[data-automsg-reply]');
    if (!form) return;
    e.preventDefault();
    send(form);
  });
  root.addEventListener('input', (e) => {
    const form = e.target.closest?.('form[data-automsg-reply]');
    if (form) _drafts.set(form.dataset.automsgReply, e.target.value);
  });
  root.addEventListener('keydown', (e) => {
    const form = e.target.closest?.('form[data-automsg-reply]');
    if (form && e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(form); }
  });
}

export default { headlineHtml, runMessagesHtml, hasMessageArea, wireReplies, focusReply, beforeRender, afterRender };
