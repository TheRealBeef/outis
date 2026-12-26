import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { errorText } from '../ui/widgets/panelStates.js';

const KINDS = [
  ['', 'Nothing'],
  ['repo', 'Forgejo repo'],
  ['folder', 'Workspace folder'],
  ['email', 'Email'],
  ['research', 'Research run'],
];
const HINTS = {
  repo: 'Links the repo and turns the Code section on.',
  folder: 'The folder moves into the project files.',
  email: 'The email is named in the project Log.',
  research: 'The run and its report are linked in the project Log.',
};
const DEBOUNCE_MS = 250;

/** Mount into `slot` (inside `form`). The form's own fields are filled from a pick when still empty. */
export function mountNewFrom(slot, form) {
  if (!slot) return;
  slot.innerHTML = `
    <label class="project-field-label" for="project-new-from-kind">Start from <span class="project-muted">(optional)</span></label>
    <select id="project-new-from-kind" class="memory-sort-select">${KINDS.map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join('')}</select>
    <div class="project-new-from-pick" hidden>
      <input type="search" class="styled-prompt-input project-new-from-q" placeholder="Filter" aria-label="Filter">
      <p class="project-muted project-new-from-hint"></p>
      <div class="project-new-from-list" role="listbox" aria-label="Pick one"></div>
      <label class="project-new-switch project-new-from-sync" hidden><span class="admin-switch"><input type="checkbox" class="project-new-from-issues"><span class="admin-slider"></span></span><span>Sync its issues with tasks</span></label>
    </div>`;
  const $ = (s) => slot.querySelector(s);
  slot._pick = null;
  let timer = null;
  let seq = 0;
  const load = async () => {
    const kind = $('#project-new-from-kind').value;
    const list = $('.project-new-from-list');
    const mine = ++seq;
    list.innerHTML = '<p class="project-muted">Loading…</p>';
    try {
      const out = await apiJson(`/api/projects/new-from/${kind}?q=${encodeURIComponent($('.project-new-from-q').value.trim())}`);
      if (mine !== seq) return;
      const picks = out.picks || [];
      list.innerHTML = picks.length ? picks.map((p, i) => `
        <button type="button" class="project-row project-new-from-row" role="option" aria-selected="false" data-i="${i}">
          <span class="project-row-main"><span class="memory-item-title">${esc(p.label)}${p.linked ? ' <span class="project-badge">linked</span>' : ''}</span>
          ${p.detail ? `<span class="project-muted">${esc(p.detail)}</span>` : ''}</span>
        </button>`).join('') : '<p class="project-muted">Nothing found.</p>';
      list.querySelectorAll('[data-i]').forEach(b => b.addEventListener('click', () => choose(kind, picks[+b.dataset.i], b)));
    } catch (e) {
      if (mine === seq) list.innerHTML = `<p class="project-muted">${esc(errorText(e))}</p>`;
    }
  };
  const choose = (kind, p, btn) => {
    slot._pick = { kind, ...p };
    slot.querySelectorAll('.project-new-from-row').forEach(x => { const on = x === btn; x.classList.toggle('active', on); x.setAttribute('aria-selected', String(on)); });
    const name = form.querySelector('#project-new-name');
    const goal = form.querySelector('#project-new-goal');
    if (name && !name.value.trim() && p.name) name.value = p.name;
    if (goal && !goal.value.trim() && p.goals) goal.value = p.goals;
    if (p.template) form.querySelector(`[data-template="${p.template}"]`)?.click();
  };
  $('#project-new-from-kind').addEventListener('change', () => {
    const kind = $('#project-new-from-kind').value;
    slot._pick = null;
    $('.project-new-from-pick').hidden = !kind;
    $('.project-new-from-sync').hidden = kind !== 'repo';
    $('.project-new-from-hint').textContent = HINTS[kind] || '';
    if (kind) load();
  });
  $('.project-new-from-q').addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(load, DEBOUNCE_MS); });
}

/** `from` for POST /api/projects, or null (nothing picked). */
export function newFromValue(slot) {
  const p = slot?._pick;
  if (!p) return null;
  if (p.kind === 'repo') return { kind: 'repo', repo: p.id, issue_sync: !!slot.querySelector('.project-new-from-issues')?.checked };
  if (p.kind === 'folder') return { kind: 'folder', path: p.id };
  if (p.kind === 'email') return { kind: 'email', message_id: p.id };
  return { kind: 'research', id: p.id };
}

/** True when a kind is chosen but nothing picked yet. */
export function newFromPending(slot) {
  return !!slot && !!slot.querySelector('#project-new-from-kind')?.value && !slot._pick;
}
