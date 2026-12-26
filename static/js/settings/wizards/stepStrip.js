import { el } from '../../ui/widgets/dom.js';
import { clamp } from '../../ui/widgets/placement.js';

/** Fill `host` with strip; `index` 0-based. Returns host. */
export function renderStepStrip(host, steps, index, { title = '' } = {}) {
  const list = Array.isArray(steps) ? steps : [];
  const at = clamp(Number(index) || 0, 0, list.length - 1);
  host.innerHTML = '';
  host.classList.add('wizard-strip');
  host.dataset.step = list[at]?.id || '';
  host.dataset.index = String(at);
  const head = el('div', 'wizard-strip-head');
  if (title) head.appendChild(el('span', 'wizard-strip-title', title));
  const where = el('span', 'wizard-strip-where', list.length ? `Step ${at + 1} of ${list.length}: ${list[at].label}` : '');
  where.setAttribute('aria-live', 'polite');
  head.appendChild(where);
  host.appendChild(head);
  const pills = el('ol', 'wizard-strip-steps');
  pills.setAttribute('aria-label', 'Steps');
  list.forEach((s, i) => {
    const li = el('li', 'wizard-strip-step' + (i < at ? ' is-done' : i === at ? ' is-current' : ''));
    li.dataset.step = s.id;
    if (i === at) li.setAttribute('aria-current', 'step');
    li.appendChild(el('span', 'wizard-strip-num', String(i + 1)));
    li.appendChild(el('span', 'wizard-strip-label', s.label));
    pills.appendChild(li);
  });
  host.appendChild(pills);
  return host;
}

export default { renderStepStrip };
