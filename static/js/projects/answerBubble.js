// A question card answered outside the asking chat, as the user's message there (metadata `question_answers` [{id,
// question, answer}], `question_skip`; src/questions/store.py): "Answered" block with the question quoted small
// and the answer as the user's words, not the model-facing text. Server text set escaped.

import { esc as _esc } from '../ui/widgets/escape.js';
/** True when `meta` carries answers from a question card. */
export const hasAnswers = (meta) => Array.isArray(meta?.question_answers);

/** Body HTML of the answer bubble. */
export function answersHtml(meta) {
  const items = (meta?.question_answers || []).filter(a => a && (a.question || a.answer));
  const skip = !!meta?.question_skip;
  const head = skip ? (items.length ? 'Skipped the questions: the asker goes on its assumptions' : 'Skipped the question')
    : (items.length > 1 ? 'Answered the questions' : 'Answered');
  const rows = items.map(a => `<li class="qa-item">
      <span class="qa-q">“${_esc(a.question)}”</span>
      ${skip ? '' : (a.answer ? `<span class="qa-a">${_esc(a.answer)}</span>` : '<span class="qa-a qa-none">Left to the asker</span>')}
    </li>`).join('');
  return `<div class="qa-block"><span class="project-field-label">${head}</span>${rows ? `<ul class="qa-list">${rows}</ul>` : ''}</div>`;
}
