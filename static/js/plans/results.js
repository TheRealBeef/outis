import { diffRowsHtml, unifiedRows } from '../ui/widgets/lineDiff.js';
import { el } from '../ui/widgets/dom.js';
import { iconEl, CONCEPT } from '../ui/widgets/icons.js';

const KIND_ICON = { page: 'file', document: CONCEPT.documents, file: 'folder' };
const KIND_LABEL = { page: 'Page', document: 'Document', file: 'Workspace file' };

function _icon(kind) {
  return iconEl(KIND_ICON[kind] || KIND_ICON.page, { size: 11, cls: 'plan-result-icon' });
}

const _SAFE_HREF = /^#[\w=&%.\-/]+$/;

/** Step results of plan `p`: {"<index>": {turn, steps, items, more}} ({} on failure). */
export async function loadStepResults(p) {
  if (!p || !(p.steps || []).some(s => s.done)) return {};
  try {
    const res = await fetch('/api/plans/' + encodeURIComponent(p.id) + '/results', { credentials: 'same-origin' });
    if (!res.ok) return {};
    const data = await res.json();
    return (data && data.steps) || {};
  } catch (_) {
    return {};
  }
}

function _item(it) {
  const li = el('li', 'plan-result plan-result-' + (it.kind || 'page'));
  li.appendChild(_icon(it.kind));
  const label = it.label || KIND_LABEL[it.kind] || 'Change';
  let name;
  if (it.href && _SAFE_HREF.test(it.href) && it.change !== 'deleted') {
    name = el('a', 'plan-result-link', label);
    name.href = it.href;
  } else {
    name = el('span', 'plan-result-link', label);
  }
  name.title = `${KIND_LABEL[it.kind] || 'Item'}${it.path ? ': ' + it.path : ''}`;
  li.appendChild(name);
  li.appendChild(el('span', 'plan-note-meta plan-result-change', [it.change, it.detail].filter(Boolean).join(' · ')));
  if (it.diff_href && _SAFE_HREF.test(it.diff_href)) {
    const d = el('a', 'plan-result-diff', 'Changes');
    d.href = it.diff_href;
    d.title = 'Open the page with its History (compare versions)';
    li.appendChild(d);
  }
  if (it.diff) {
    const toggle = el('button', 'plan-result-diff plan-result-diff-toggle', 'Diff');
    toggle.type = 'button';
    toggle.setAttribute('aria-expanded', 'false');
    const box = el('div', 'plan-result-diffbox');
    box.hidden = true;
    toggle.addEventListener('click', () => {
      if (!box.dataset.drawn) {
        box.dataset.drawn = '1';
        box.innerHTML = diffRowsHtml(unifiedRows(it.diff), { header: false, label: `Changes to ${label}` });
      }
      box.hidden = !box.hidden;
      toggle.setAttribute('aria-expanded', String(!box.hidden));
    });
    li.append(toggle, box);
  }
  return li;
}

/** "Changed" list under step, or null. */
export function stepResultsBlock(entry) {
  const items = (entry && entry.items) || [];
  if (!items.length) return null;
  const box = el('div', 'plan-results');
  const head = el('div', 'plan-results-head');
  const shared = (entry.steps || []).length > 1;
  head.textContent = shared ? `Changed (steps ${entry.steps.map(i => i + 1).join(', ')})` : 'Changed';
  if (entry.turn != null) head.title = `In turn ${entry.turn}`;
  else if (entry.run) head.title = 'In the run that ticked it';
  box.appendChild(head);
  const ul = el('ul', 'plan-results-list');
  items.forEach(it => ul.appendChild(_item(it)));
  if (entry.more) ul.appendChild(el('li', 'plan-note-meta', `and ${entry.more} more`));
  box.appendChild(ul);
  return box;
}

export default { loadStepResults, stepResultsBlock };
