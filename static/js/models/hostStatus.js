import { esc as _esc } from '../ui/widgets/escape.js';

export const HOST_STATE_LABELS = {
  down: 'Host down',
  error: 'Host error',
  waking: 'Host waking',
  full: 'Host busy',
};

/** Status dot HTML for host problem, or ''. */
export function hostDotHtml(problem) {
  if (!problem || !problem.state) return '';
  const label = HOST_STATE_LABELS[problem.state] || 'Host problem';
  const text = problem.text || label;
  return `<span class="host-status-dot" data-host-state="${_esc(problem.state)}" role="img" aria-label="${_esc(label)}: ${_esc(text)}" title="${_esc(text)}"></span>`;
}

/** Status dot as element. */
export function hostDotEl(problem) {
  if (!problem || !problem.state) return null;
  const span = document.createElement('span');
  span.className = 'host-status-dot';
  span.dataset.hostState = problem.state;
  const label = HOST_STATE_LABELS[problem.state] || 'Host problem';
  span.setAttribute('role', 'img');
  span.setAttribute('aria-label', `${label}: ${problem.text || label}`);
  span.title = problem.text || label;
  return span;
}

export default { hostDotHtml, hostDotEl, HOST_STATE_LABELS };
