import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { relTime } from '../ui/widgets/relTime.js';
import { mountIssuesSync } from './issuesSync.js';
import { mountForgeBits } from './forgeBits.js';
import { mountSessionButton } from '../machines/ccButton.js';
import { mountLocationExtras } from '../machines/projectMachines.js';

const API = '/api/projects';
const FRESH_MS = 5000;
const _cache = new Map();
const _drafts = new Map();
let _slot = null;

const ROLE_WORDS = { dev: 'dev', deploy: 'deploy', data: 'data', backup: 'backup', other: 'other' };
const MODE_WORDS = {
  none: 'None (read only)',
  sandbox: 'Sandbox clone in the project folder',
  host_path: 'A folder on the host (Run on host)',
};

function mountCcButton(el, ctx) {
  el.innerHTML = `<span class="project-muted">tmux ${esc(ctx.session)}</span>`;
  mountSessionButton(el.appendChild(document.createElement('span')), { machine: ctx.machine, session: ctx.session, pid: ctx.pid,
    locationId: ctx.location.id, btnClass: 'memory-toolbar-btn' });
}

function _api(method, path, body) { return apiJson(API + path, { method, body }); }

export async function loadCode(pid, { force = false } = {}) {
  const hit = _cache.get(pid);
  if (hit && !force && Date.now() - hit.at < FRESH_MS) return hit.data;
  const data = await _api('GET', `/${encodeURIComponent(pid)}/code`);
  _cache.set(pid, { data, at: Date.now() });
  return data;
}

/** Overview fold slot. `ctx`: {pid, writable}. Redraws from cache at once, then fresh data. */
export function renderCode(slot, ctx) {
  if (!slot) return;
  slot._codeCtx = ctx;
  _slot = slot;
  const hit = _cache.get(ctx.pid);
  if (hit) _draw(slot, hit.data);
  else slot.innerHTML = '<p class="project-muted">Loading…</p>';
  loadCode(ctx.pid).then(data => { if (slot.isConnected && slot._codeCtx === ctx) _draw(slot, data); })
    .catch(e => { if (slot.isConnected && !hit) slot.innerHTML = `<p class="project-muted">${esc(errorText(e))}</p>`; });
}

/** Live ping "code" (Set up progress, edits elsewhere; pid null = any): drop the cache; the shown slot of that project redraws
 * (not while its form is open). */
export function forgetCode(pid) {
  if (pid) _cache.delete(pid); else _cache.clear();
  if (_slot?.isConnected && (!pid || _slot._codeCtx.pid === pid) && !_drafts.has(_slot._codeCtx.pid)) renderCode(_slot, _slot._codeCtx);
}

function _draw(slot, data) {
  const pid = slot._codeCtx.pid;
  if (_drafts.has(pid) && slot._codeCtx.writable) { _drawForm(slot, data); return; }
  _drawView(slot, data);
}

function _chip(text, title = '') {
  return `<span class="project-badge"${title ? ` title="${esc(title)}"` : ''}>${esc(text)}</span>`;
}

function _drawView(slot, data) {
  const { code, summary } = data;
  const w = slot._codeCtx.writable;
  const repo = code.repo;
  const repoLine = repo
    ? `${icon('git-branch', { size: 13 })}${repo.url
      ? `<a href="${esc(repo.url)}" target="_blank" rel="noopener noreferrer">${esc(repo.full_name)}</a>`
      : `<span>${esc(repo.full_name)}</span>`}${_chip(repo.default_branch, 'Default branch')}`
    : `<span class="project-muted">No repository linked.${data.forge?.configured ? '' : ' Set the forge first: <button type="button" class="project-link-btn" data-open-settings-page="integrations">Settings &gt; Integrations</button>'}</span>`;
  const locs = (code.locations || []).map(l => `
    <li class="project-repo-loc" data-loc="${esc(l.id)}">
      <span class="project-repo-loc-head"><span class="project-repo-online" data-machine="${esc(l.machine)}"></span>${_chip(l.machine, 'Machine')}${_chip(ROLE_WORDS[l.role] || l.role, 'Role')}
        <span class="project-file-path" title="${esc(l.path)}">${esc(l.path)}</span></span>
      ${l.note ? `<span class="project-muted">${esc(l.note)}</span>` : ''}
      ${l.claude_code ? '<span class="project-repo-cc"></span>' : ''}
      <span class="project-repo-mstate"></span>
    </li>`).join('');
  const work = code.agent_work || { mode: 'none' };
  const setup = code.setup || {};
  let workLine = esc(MODE_WORDS[work.mode] || work.mode);
  if (work.mode === 'host_path') workLine += `: <span class="project-file-path">${esc(work.host_path)}</span>${work.machine ? _chip(work.machine, 'Machine') : ''}`;
  const setupLine = work.mode === 'sandbox' ? `
    <div class="project-repo-setup">
      ${setup.state ? `<span class="project-muted${setup.state === 'failed' ? ' project-status-warn' : ''}">${esc(setup.message || setup.state)}${setup.at ? ` · ${esc(relTime(setup.at))}` : ''}</span>` : '<span class="project-muted">Not set up yet.</span>'}
      ${w ? `<button type="button" class="memory-toolbar-btn" data-act="code-setup"${setup.state === 'running' ? ' disabled' : ''}>${icon('refresh-cw', { size: 12 })}<span>${setup.state === 'done' ? 'Update' : 'Set up'}</span></button>` : ''}
      ${setup.log ? `<details class="project-fold project-repo-log"><summary class="project-muted">Output</summary><pre class="project-file-preview">${esc(setup.log)}</pre></details>` : ''}
    </div>` : '';
  const iss = summary.issues || {};
  slot.innerHTML = `
    <div class="project-repo">
      <div class="project-doc-bar">
        <span class="project-repo-line">${repoLine}</span>
        ${w ? `<span class="project-doc-actions"><button type="button" class="memory-toolbar-btn" data-act="code-edit">${icon('square-pen', { size: 12 })}<span>Edit</span></button></span>` : ''}
      </div>
      <section class="project-doc-section"><h6>Where it lives</h6>
        ${locs ? `<ul class="project-repo-locs">${locs}</ul>` : '<p class="project-muted">No places yet (machine, folder, role).</p>'}
      </section>
      <section class="project-doc-section"><h6>Agent's work</h6><p class="project-repo-line">${workLine}</p>${setupLine}</section>
      ${iss.enabled ? `<section class="project-doc-section"><h6>Issues</h6><p class="project-muted">Synced with the forge issues${iss.open != null ? `: ${iss.open} open` : ''}${iss.last_sync ? ` · ${esc(relTime(iss.last_sync))}` : ''}</p><div class="project-repo-issues-slot"></div></section>` : ''}
      ${repo ? '<section class="project-doc-section"><h6>CI and releases</h6><div class="project-repo-forge-slot"></div></section>' : ''}
      ${code.notes ? `<section class="project-doc-section"><h6>Notes</h6><p class="project-repo-notes">${esc(code.notes)}</p></section>` : ''}
    </div>`;
  const issuesSlot = slot.querySelector('.project-repo-issues-slot');
  if (issuesSlot) mountIssuesSync(issuesSlot, { pid: slot._codeCtx.pid, writable: w });
  const forgeSlot = slot.querySelector('.project-repo-forge-slot');
  if (forgeSlot) mountForgeBits(forgeSlot, { pid: slot._codeCtx.pid, writable: w });
  slot.querySelectorAll('.project-repo-cc').forEach(el => {
    const id = el.closest('[data-loc]')?.dataset.loc;
    const loc = (code.locations || []).find(l => l.id === id);
    if (loc) mountCcButton(el, { pid: slot._codeCtx.pid, location: loc, machine: loc.machine, session: loc.claude_code.tmux_session });
  });
  mountLocationExtras(slot, { pid: slot._codeCtx.pid });
  slot.querySelector('[data-act="code-edit"]')?.addEventListener('click', () => {
    _drafts.set(slot._codeCtx.pid, JSON.parse(JSON.stringify(code)));
    _drawForm(slot, data);
  });
  slot.querySelector('[data-act="code-setup"]')?.addEventListener('click', async (e) => {
    e.currentTarget.disabled = true;
    try {
      const r = await _api('POST', `/${encodeURIComponent(slot._codeCtx.pid)}/code/setup`);
      if (r && r.started === false && r.message) uiModule.showToast(r.message);
      _draw(slot, await loadCode(slot._codeCtx.pid, { force: true }));
    } catch (err) { uiModule.showError(errorText(err)); e.currentTarget.disabled = false; }
  });
}

function _opts(values, current, words = {}) {
  return values.map(v => `<option value="${esc(v)}"${v === current ? ' selected' : ''}>${esc(words[v] || v)}</option>`).join('');
}

function _machineField(names, value, attrs) {
  const list = names.includes(value) || !value ? names : [value, ...names];
  return `<select class="memory-sort-select" ${attrs}><option value="">${list.length ? 'Pick a machine' : 'No machines yet (Settings > Integrations > Machines)'}</option>${_opts(list, value)}</select>`;
}

function _field(label, control, hint = '') {
  return `<label class="project-field-label project-repo-field"><span>${esc(label)}${hint ? ` <span class="project-muted">${esc(hint)}</span>` : ''}</span>${control}</label>`;
}

function _switch(attrs, on, label) {
  return `<label class="project-new-switch"><span class="admin-switch"><input type="checkbox" ${attrs}${on ? ' checked' : ''}><span class="admin-slider"></span></span><span>${label}</span></label>`;
}

function _drawForm(slot, data) {
  const pid = slot._codeCtx.pid;
  const d = _drafts.get(pid);
  const names = data.machines;
  const locs = (d.locations || []).map((l, i) => `
    <fieldset class="project-repo-edit-loc" data-i="${i}">
      <div class="project-repo-row">
        ${_field('Machine', _machineField(names, l.machine, 'data-f="machine"'))}
        ${_field('Role', `<select class="memory-sort-select" data-f="role">${_opts(data.roles, l.role, ROLE_WORDS)}</select>`)}
        <button type="button" class="memory-toolbar-btn" data-act="loc-del" title="Remove this place" aria-label="Remove this place">${icon('x', { size: 12 })}</button>
      </div>
      ${_field('Folder', `<input class="styled-prompt-input project-textarea" data-f="path" value="${esc(l.path || '')}" placeholder="/home/you/src/project">`, '(full path on that machine)')}
      ${_field('Note', `<input class="styled-prompt-input project-textarea" data-f="note" value="${esc(l.note || '')}">`, '(optional)')}
      ${_switch('data-f="cc"', !!l.claude_code, 'Claude Code session here')}
      ${l.claude_code ? `
        ${_field('tmux session', `<input class="styled-prompt-input project-textarea" data-f="session" value="${esc(l.claude_code.tmux_session || '')}">`, '(empty: the repo name)')}
        ${_field('Start commands', `<textarea class="styled-prompt-input project-textarea" data-f="commands" rows="3" placeholder="claude --continue">${esc((l.claude_code.commands || []).join('\n'))}</textarea>`, '(one per line)')}` : ''}
    </fieldset>`).join('');
  const work = d.agent_work || { mode: 'none' };
  slot.innerHTML = `
    <div class="project-main-edit project-repo-edit">
      <div class="project-repo-row">
        ${_field('Repository', `<input class="styled-prompt-input project-textarea" data-f="repo" value="${esc(d.repo?.full_name || '')}" placeholder="owner/name">`, '(on the forge)')}
        ${_field('Default branch', `<input class="styled-prompt-input project-textarea" data-f="branch" value="${esc(d.repo?.default_branch || '')}" placeholder="main">`)}
      </div>
      <span class="project-field-label">Where it lives</span>
      ${locs}
      <div><button type="button" class="memory-toolbar-btn" data-act="loc-add">${icon('plus', { size: 12 })}<span>Add a place</span></button></div>
      <label class="project-field-label" for="project-repo-mode">Agent's own work</label>
      <select id="project-repo-mode" class="memory-sort-select" data-f="mode">${_opts(data.modes, work.mode, MODE_WORDS)}</select>
      ${work.mode === 'host_path' ? `
        <div class="project-repo-row">
          ${_field('Host folder', `<input class="styled-prompt-input project-textarea" data-f="host_path" value="${esc(work.host_path || '')}" placeholder="/srv/project">`)}
          ${_field('Host machine', _machineField(names, work.machine, 'data-f="host_machine"'))}
        </div>` : ''}
      ${_switch('data-f="issues"', !!d.issues_sync?.enabled, 'Sync forge issues with a task list')}
      <label class="project-field-label" for="project-repo-notes">Notes</label>
      <textarea id="project-repo-notes" class="styled-prompt-input project-textarea" data-f="notes" rows="3" placeholder="Where things are, quirks">${esc(d.notes || '')}</textarea>
      <div class="project-edit-error" role="alert" hidden></div>
      <div class="project-actions">
        <button type="button" class="memory-toolbar-btn" data-act="code-cancel">Cancel</button>
        <button type="button" class="memory-toolbar-btn project-primary" data-act="code-save">Save</button>
      </div>
    </div>`;
  const val = (root, f) => root.querySelector(`[data-f="${f}"]`);
  const read = () => {
    const repoName = val(slot, 'repo').value.trim();
    d.repo = repoName ? { full_name: repoName, default_branch: val(slot, 'branch').value.trim() } : null;
    slot.querySelectorAll('.project-repo-edit-loc').forEach(fs => {
      const l = d.locations[+fs.dataset.i];
      l.machine = val(fs, 'machine').value.trim();
      l.role = val(fs, 'role').value;
      l.path = val(fs, 'path').value.trim();
      l.note = val(fs, 'note').value.trim();
      if (val(fs, 'cc').checked) {
        l.claude_code = l.claude_code || { commands: [], tmux_session: '' };
        if (val(fs, 'session')) l.claude_code.tmux_session = val(fs, 'session').value.trim();
        if (val(fs, 'commands')) l.claude_code.commands = val(fs, 'commands').value.split('\n').map(s => s.trim()).filter(Boolean);
      } else l.claude_code = null;
    });
    const mode = val(slot, 'mode').value;
    d.agent_work = { mode, host_path: val(slot, 'host_path')?.value.trim() || '', machine: val(slot, 'host_machine')?.value.trim() || '' };
    d.issues_sync = { ...(d.issues_sync || {}), enabled: val(slot, 'issues').checked };
    d.notes = val(slot, 'notes').value;
  };
  slot.querySelector('.project-repo-edit').addEventListener('input', read);
  slot.querySelectorAll('[data-f="cc"], [data-f="mode"]').forEach(el => el.addEventListener('change', () => { read(); _drawForm(slot, data); }));
  slot.querySelector('[data-act="loc-add"]').addEventListener('click', () => {
    read();
    d.locations = [...(d.locations || []), { machine: '', path: '', role: 'dev', note: '', claude_code: null }];
    _drawForm(slot, data);
  });
  slot.querySelectorAll('[data-act="loc-del"]').forEach(b => b.addEventListener('click', () => {
    read();
    d.locations.splice(+b.closest('[data-i]').dataset.i, 1);
    _drawForm(slot, data);
  }));
  slot.querySelector('[data-act="code-cancel"]').addEventListener('click', () => { _drafts.delete(pid); _drawView(slot, data); });
  slot.querySelector('[data-act="code-save"]').addEventListener('click', async (e) => {
    read();
    const btn = e.currentTarget;
    const errBox = slot.querySelector('.project-edit-error');
    btn.disabled = true;
    errBox.hidden = true;
    try {
      const body = { repo: d.repo, locations: d.locations, agent_work: d.agent_work,
        issues_sync: { enabled: !!d.issues_sync?.enabled }, notes: d.notes };
      const out = await _api('PUT', `/${encodeURIComponent(pid)}/code`, body);
      _drafts.delete(pid);
      _cache.set(pid, { data: out, at: Date.now() });
      (out.warnings || []).forEach(w => uiModule.showToast(w));
      _draw(slot, out);
    } catch (err) {
      errBox.textContent = errorText(err);
      errBox.hidden = false;
      btn.disabled = false;
    }
  });
}
