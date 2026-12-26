import { esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { mountEntityChips } from '../entities/chips.js';
import { setNav, tagsFromField } from './board.js';

const API = '/api/projects';
const DIR_WORDS = { out: 'links to', in: 'linked from', both: 'linked both ways' };
const DIR_ICONS = { out: 'arrow-right', in: 'arrow-left', both: 'arrow-left-right' };

/** `ctx`: {pid, tags, projects: [{id, name}] (all, for the picker), writable, open(pid), onChange({tags}?),
 * onLinks(links) (each read of both sides)}. */
export function renderLinks(slot, ctx) {
  if (!slot) return;
  slot._ctx = ctx;
  slot.innerHTML = `
    <div class="project-links">
      <div class="project-links-row"><span class="todo-label">Tags</span>
        ${ctx.writable
          ? `<input class="todo-input project-links-tags" value="${esc((ctx.tags || []).join(', '))}" placeholder="Tags, comma between" aria-label="Tags (comma between)" maxlength="400">`
          : `<span class="project-muted">${esc((ctx.tags || []).join(', ') || 'None')}</span>`}
      </div>
      <div class="project-links-row"><span class="todo-label">Projects</span><div class="project-links-list" aria-live="polite"></div></div>
      <div class="project-links-entities"></div>
    </div>`;
  if (ctx.writable) mountEntityChips(slot.querySelector('.project-links-entities'), { targetType: 'project', targetId: ctx.pid, label: 'Entities', onChange: () => ctx.onChange?.() });
  else slot.querySelector('.project-links-entities').remove();
  _drawProjects(slot);
  if (slot._wired) return;
  slot._wired = true;
  slot.addEventListener('change', async (e) => {
    const c = slot._ctx;
    if (e.target.matches('.project-links-tags')) {
      try { const nav = await setNav(c.pid, { tags: tagsFromField(e.target.value) }); c.tags = nav.tags; c.onChange?.({ tags: nav.tags }); } catch (err) { _err(slot, err); }
    } else if (e.target.matches('.project-links-pick') && e.target.value) {
      const id = e.target.value;
      e.target.disabled = true;
      try { await apiJson(`${API}/${encodeURIComponent(c.pid)}/links`, { method: 'POST', body: { kind: 'project', id }, fallback: 'Not linked' }); c.onChange?.(); } catch (err) { _err(slot, err); }
      _drawProjects(slot);
    }
  });
  slot.addEventListener('click', async (e) => {
    const c = slot._ctx;
    const open = e.target.closest('[data-link-open]');
    if (open) { c.open?.(open.dataset.linkOpen); return; }
    const un = e.target.closest('[data-link-drop]');
    if (un) {
      un.disabled = true;
      try { await apiJson(`${API}/${encodeURIComponent(c.pid)}/links`, { method: 'DELETE', body: { kind: 'project', id: un.dataset.linkDrop }, fallback: 'Not unlinked' }); c.onChange?.(); } catch (err) { _err(slot, err); }
      _drawProjects(slot);
    }
  });
}

function _err(slot, err) {
  try { window.uiModule?.showToast?.(errorText(err, 'Not saved'), { kind: 'error' }); } catch (_) { /* no toast host */ }
}

async function _drawProjects(slot) {
  const c = slot._ctx;
  const box = slot.querySelector('.project-links-list');
  if (!box) return;
  let links = [];
  try { links = (await apiJson(`${API}/${encodeURIComponent(c.pid)}/links`)).links || []; } catch (_) { links = []; }
  if (!box.isConnected) return;
  const projects = links.filter(l => l.kind === 'project');
  c.onLinks?.(links);
  const taken = new Set([c.pid, ...projects.map(l => l.id)]);
  const choices = (c.projects || []).filter(p => !taken.has(p.id));
  box.innerHTML = projects.map(l => `<span class="todo-chip project-plink-chip" title="${esc(`${DIR_WORDS[l.dir] || ''} ${l.name}${l.note ? `: ${l.note}` : ''}`)}">
      ${icon(DIR_ICONS[l.dir] || 'link', { size: 11 })}<button type="button" class="entity-chip-name" data-link-open="${esc(l.id)}">${esc(l.name)}</button>
      ${c.writable ? `<button type="button" data-link-drop="${esc(l.id)}" aria-label="Unlink ${esc(l.name)}" title="Unlink">${icon('x', { size: 10 })}</button>` : ''}
    </span>`).join('')
    + (c.writable && choices.length ? `<select class="memory-sort-select project-links-pick" aria-label="Link a project"><option value="">Link a project…</option>${choices.map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('')}</select>` : '')
    + (!projects.length && !(c.writable && choices.length) ? '<span class="project-muted">None</span>' : '');
}

export default { renderLinks };
