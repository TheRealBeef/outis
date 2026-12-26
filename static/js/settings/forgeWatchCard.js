import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { relTime } from '../ui/widgets/relTime.js';
import { compactTable } from './kit.js';

function _note(text, attrs = {}) {
  return el('div', { class: 'admin-toggle-sub', ...attrs }, text);
}

function _switch(label, checked, onChange) {
  const input = el('input', { type: 'checkbox' });
  input.checked = !!checked;
  input.addEventListener('change', () => onChange(input.checked, input));
  return el('label', { class: 'settings-row' }, el('span', { class: 'settings-label' }, label),
    el('span', { class: 'admin-switch' }, input, el('span', { class: 'admin-slider' })));
}

const CI_WORDS = { success: 'passing', failure: 'failing', running: 'running', cancelled: 'cancelled', none: 'no runs', unknown: 'unknown' };

export function forgeWatchCard(ctx) {
  const wrap = el('div', { class: 'set-row-wrap', id: ctx.isPage ? 'set-forgeWatch' : null });
  const status = _note('');
  let view = null;

  async function save(patch) {
    status.textContent = 'Saving…';
    try {
      view = await apiJson('/api/forge/watch', { method: 'PUT', body: patch });
      draw();
      status.textContent = 'Saved.';
    } catch (e) {
      status.textContent = errorText(e, 'Not saved.');
      status.setAttribute('role', 'alert');
    }
  }

  function draw() {
    const repos = el('textarea', { class: 'styled-prompt-input', rows: '3', placeholder: 'owner/name, one per line',
      'aria-label': 'More repos to watch' });
    repos.value = (view.repos || []).join('\n');
    const known = view.known || [];
    wrap.replaceChildren(
      el('div', { class: 'settings-row' }, el('span', { class: 'settings-label' }, 'Watch'),
        _note('CI state and milestones every few minutes, dependencies weekly, for linked projects\' repos and the repos below. Failing CI and security findings go to Needs you.')),
      _switch('CI and milestones', view.ci, (on) => save({ ci: on })),
      _switch('Dependency watch (PyPI, weekly)', view.deps, (on) => save({ deps: on })),
      el('label', { class: 'settings-row' }, el('span', { class: 'settings-label' }, 'More repos'), repos),
      el('div', { class: 'settings-row' }, btn('Save repos', 'admin-btn-sm', () => save({ repos: repos.value }), { attrs: { 'data-forge-watch-save': '' } }), status),
      known.length ? compactTable({
        label: 'Watched repos',
        columns: [{ key: 'repo', label: 'Repo' }, { key: 'ci', label: 'CI' }, { key: 'deps', label: 'Dependencies' }, { key: 'from', label: 'From' }],
        rows: known.map((r) => ({ cells: {
          repo: r.repo,
          ci: r.ci ? `${CI_WORDS[r.ci.state] || r.ci.state}${r.ci.streak > 1 ? ` (${r.ci.streak} in a row)` : ''}${r.ci.checked_at ? ` · ${relTime(r.ci.checked_at)}` : ''}` : (r.error || 'not checked'),
          deps: r.deps ? `${r.deps.vulns ? `${r.deps.vulns} finding(s), ` : ''}${r.deps.outdated} outdated · ${relTime(r.deps.checked_at)}` : 'not checked',
          from: [r.listed ? 'listed' : '', ...(r.projects || []).map((p) => p.name)].filter(Boolean).join(', '),
        } })),
      }) : _note('No repos yet: link one to a project (project Code) or list it above.'),
    );
  }

  apiJson('/api/forge/watch').then((v) => { view = v; draw(); })
    .catch((e) => wrap.replaceChildren(_note(errorText(e, 'Could not load the forge watch.'), { role: 'alert' })));
  return wrap;
}
