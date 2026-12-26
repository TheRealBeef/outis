import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { buildAskForm, formatAskAnswers, showAnsweredForm } from '../agent/askUserForm.js';
import { friendlyError } from '../ui/widgets/panelStates.js';

const _list = (v) => (Array.isArray(v) ? v.filter((x) => x && typeof x === 'object') : []);

/** Placeholder for a message's questions ('' when none). */
export function questionsHtml({ id, questions, answers } = {}) {
  const qs = _list(questions);
  if (!id || !qs.length) return '';
  const data = JSON.stringify({ id, questions: qs, answers: _list(answers) });
  return `<div class="msg-questions" data-msg-questions="${esc(data)}"></div>`;
}

function _answeredText(questions, rows) {
  const map = {};
  rows.forEach((r) => { map[r.id] = { value: r.value, note: r.note || '' }; });
  return formatAskAnswers(questions, map);
}

function _settle(card, questions, rows) {
  card.classList.add('ask-user-answered');
  card.dataset.status = 'answered';
  showAnsweredForm(card, _answeredText(questions, rows), esc);
  if (!card.querySelector('.msg-questions-done')) {
    const line = document.createElement('div');
    line.className = 'msg-questions-done automation-dim';
    line.setAttribute('role', 'status');
    line.textContent = 'Answered. To change something, reply.';
    card.appendChild(line);
  }
}

function _error(card, text) {
  let line = card.querySelector('.msg-questions-error');
  if (!line) {
    line = document.createElement('div');
    line.className = 'msg-questions-error';
    line.setAttribute('role', 'alert');
    card.appendChild(line);
  }
  line.textContent = text;
}

/** Draw one form into ``box`` for {id, questions, answers}. */
export function mountQuestions(box, { id, questions, answers } = {}) {
  const qs = _list(questions);
  if (!box || !qs.length) return null;
  const card = document.createElement('div');
  card.className = 'ask-user-card msg-questions-card';
  card.setAttribute('role', 'group');
  card.setAttribute('aria-label', qs.length === 1 ? 'Question' : 'Questions');
  box.appendChild(card);
  if (_list(answers).length) { _settle(card, qs, _list(answers)); return card; }
  const send = async (_text, rows) => {
    const btn = card.querySelector('.ask-form-primary');
    if (btn) btn.disabled = true;
    try {
      const out = await apiJson(`/api/messages/${encodeURIComponent(id)}/answer`, {
        method: 'POST', body: { answers: rows || [] }, fallback: 'Could not send the answers' });
      const msg = out?.message || {};
      card.querySelector('.msg-questions-error')?.remove();
      _settle(card, _list(msg.questions).length ? _list(msg.questions) : qs, _list(msg.answers));
      try { window.dispatchEvent(new CustomEvent('outis:message-answered', { detail: { id, message: msg } })); } catch (_) {}
    } catch (e) {
      if (btn) btn.disabled = false;
      _error(card, friendlyError(e, 'Could not send the answers.'));
    }
  };
  buildAskForm(card, { questions: qs, layout: 'stack' }, { send, html: esc, review: false, submitLabel: 'Submit' });
  return card;
}

/** Fill every not yet drawn placeholder under ``root``. */
export function hydrateQuestions(root = document) {
  const boxes = Array.from(root.querySelectorAll?.('.msg-questions:not([data-drawn])') || []);
  for (const box of boxes) {
    box.dataset.drawn = '1';
    let data = null;
    try { data = JSON.parse(box.dataset.msgQuestions || 'null'); } catch { data = null; }
    if (data) mountQuestions(box, data);
  }
  return boxes.length;
}

export default { questionsHtml, mountQuestions, hydrateQuestions };
