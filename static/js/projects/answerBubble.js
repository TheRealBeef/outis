// A question card answered outside the asking chat, as the user's message there (metadata `question_answers` [{id,
// question, answer}], `question_skip`; src/questions/store.py): "Answered" block with the question quoted small
// and the answer as the user's words, not the model-facing text. Used by chat/renderer.js for saved user rows and
// steer bubbles. Server text set escaped.

import { esc as _esc } from '../ui/widgets/escape.js';
/** True when `meta` carries answers from a question card. */
export const isLeadAnswer = (meta) => Array.isArray(meta?.question_answers);

/** Body HTML of the answer bubble. */
export function leadAnswersHtml(meta) {
  const items = (meta?.question_answers || []).filter(a => a && (a.question || a.answer));
  const skip = !!meta?.question_skip;
  const head = skip ? (items.length ? 'Skipped the questions: the asker goes on its assumptions' : 'Dismissed the question')
    : (items.length > 1 ? 'Answered the questions' : 'Answered');
  const rows = items.map(a => `<li class="lead-answered-item">
      <span class="lead-answered-q">“${_esc(a.question)}”</span>
      ${skip ? '' : (a.answer ? `<span class="lead-answered-a">${_esc(a.answer)}</span>` : '<span class="lead-answered-a lead-answered-none">Left to the asker</span>')}
    </li>`).join('');
  return `<div class="lead-answered"><span class="project-field-label lead-answered-head">${head}</span>${rows ? `<ul class="lead-answered-list">${rows}</ul>` : ''}</div>`;
}

/** Worker <-> lead messages (`talk` [{by worker|lead, text, wait}], src/agent/lead/ talk_of) as compact
 * "To the lead:" / "From the lead:" rows in the answer-bubble look; '' when none. */
export function leadTalkHtml(talk, { waiting = false } = {}) {
  const items = (Array.isArray(talk) ? talk : []).filter(t => t && t.text);
  if (!items.length) return '';
  const rows = items.map(t => `<li class="lead-answered-item lead-talk-item" data-by="${t.by === 'lead' ? 'lead' : 'worker'}">
      <span class="lead-answered-q">${t.by === 'lead' ? 'From the lead:' : (t.wait ? 'To the lead (waiting):' : 'To the lead:')}</span>
      <span class="lead-answered-a">${_esc(t.text)}</span>
    </li>`).join('');
  const head = waiting ? 'Messages with the lead · waiting for its reply' : 'Messages with the lead';
  return `<div class="lead-answered lead-talk"><span class="project-field-label lead-answered-head">${head}</span><ul class="lead-answered-list">${rows}</ul></div>`;
}

export default { isLeadAnswer, leadAnswersHtml, leadTalkHtml };
