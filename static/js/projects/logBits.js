import uiModule, { styledDialog, undoToastFor } from '../ui/widgets/ui.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { openContextMenu } from '../ui/widgets/contextMenu.js';
import { fmtDate } from '../ui/widgets/fmtTime.js';
import { upgradeDateFields } from '../ui/widgets/dateField.js';
import { picHtml } from '../ui/widgets/picPreview.js';

const LOOKS = { progress: 'Progress', decision: 'Decision', failed: "Didn't work", tried: 'Tried', idea: 'Idea', photo: 'Photos', note: 'Note' };
const KINDS = [['', 'Note'], ['Progress', 'Progress'], ['Decision', 'Decision'], ['Problem', "Didn't work"], ['Tried', 'Tried'], ['Idea', 'Idea']];
const SHAPES = {
  progress: '<circle cx="6" cy="6" r="4.5" fill="currentColor"/>',
  decision: '<path d="M6 1 11 6 6 11 1 6z" fill="currentColor"/>',
  failed: '<path d="m2 2 8 8M10 2l-8 8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
  tried: '<circle cx="6" cy="6" r="4" fill="none" stroke="currentColor" stroke-width="1.6"/>',
  idea: '<path d="M6 1.2 11 10.4H1z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>',
  photo: '<rect x="1.5" y="1.5" width="9" height="9" rx="1" fill="none" stroke="currentColor" stroke-width="1.6"/>',
  note: '<circle cx="6" cy="6" r="2" fill="currentColor"/>',
};

export const day = (d, opts = {}) => (d ? fmtDate(`${d}T12:00:00`, opts) : '');
export const mark = (look) => `<svg class="log-mark" data-look="${esc(look)}" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true">${SHAPES[look] || SHAPES.note}</svg>`;
export const lookWord = (e) => (e.look === 'note' && e.kind) || LOOKS[e.look] || 'Note';
export const legendHtml = () => `<span class="log-legend">${Object.entries(LOOKS).map(([k, l]) => `<span>${mark(k)}${l}</span>`).join('')}</span>`;
export const fail = (e, text = 'That did not go through') => uiModule.showError(errorText(e, text));
export const send = (method, path, body) => apiJson(`/api/projects${path}`, { method, ...(body ? { body } : {}) });
export const photoHtml = (p, words = p.title || '') => picHtml(p, { max: [120, 80], cls: 'project-card-pic', alt: p.title || '', title: words });
export const small = (name) => icon(name, { size: 12 });
export const btn = (act, label, { ic = '', primary = false, attrs = '', title = '' } = {}) => `<button type="button" class="${primary ? 'btn btn-primary btn-sm' : 'memory-toolbar-btn'}" data-pg="${act}" ${attrs}${title ? ` title="${esc(title)}"` : ''}>${ic ? small(ic) : ''}<span>${esc(label)}</span></button>`;
export const moreBtn = (act, attrs, title) => `<button type="button" class="todo-icon-btn" data-pg="${act}" ${attrs} title="${esc(title)}" aria-label="Actions">${icon('ellipsis', { size: 13 })}</button>`;
export const menuAt = (el, items) => { const r = el.getBoundingClientRect(); openContextMenu(items, { x: r.left, y: r.bottom + 4, returnFocus: el }); };

/** Choose one of `rows` [{id, name, hint?}] with a search; `fresh`: words for making a new one. -> row, {name} (new) or null. */
export function pickOne(title, rows, { fresh = '', placeholder = 'Search' } = {}) {
  const dlg = styledDialog({
    title, closeButton: true, className: 'log-pick',
    body: `<input class="styled-prompt-input" type="search" placeholder="${esc(placeholder)}" aria-label="${esc(placeholder)}" autocomplete="off"><div class="log-pick-list"></div>`,
  });
  const input = dlg.body.querySelector('input');
  const list = dlg.body.querySelector('.log-pick-list');
  const draw = () => {
    const q = input.value.trim().toLowerCase();
    const hits = rows.filter(r => r.name.toLowerCase().includes(q));
    const known = rows.some(r => r.name.toLowerCase() === q);
    const html = hits.map(r => `<button type="button" class="todos-nav-item" data-id="${esc(r.id)}"><span class="todos-nav-label">${esc(r.name)}</span>${r.hint ? `<span class="project-muted">${esc(r.hint)}</span>` : ''}</button>`).join('');
    const make = fresh && q && !known ? `<button type="button" class="todos-nav-item" data-fresh="1">${small('plus')}<span class="todos-nav-label">${esc(`${fresh} "${input.value.trim()}"`)}</span></button>` : '';
    list.innerHTML = html + make || `<p class="project-muted">${fresh ? 'Type a name.' : 'Nothing matches.'}</p>`;
  };
  input.addEventListener('input', draw);
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); list.querySelector('button')?.click(); } });
  list.addEventListener('click', (e) => {
    const b = e.target.closest('button');
    if (b) dlg.close(b.dataset.fresh ? { name: input.value.trim() } : rows.find(r => r.id === b.dataset.id));
  });
  draw();
  return dlg.done;
}

async function _change(pid, body, said, onDone) {
  try {
    const out = await send('PATCH', `/${encodeURIComponent(pid)}/log`, body);
    undoToastFor(said, async () => {
      try { await send('POST', '/log/undo', out.undo); } catch (e) { fail(e, 'Not undone'); }
      onDone?.();
    });
  } catch (e) { fail(e); }
  onDone?.();
}

/** Words, kind and day of an entry. */
export async function fixEntry(pid, e, onDone) {
  const words = e.raw || e.text;
  const kinds = KINDS.some(([k]) => k === e.kind) ? KINDS : [[e.kind, e.kind], ...KINDS];
  const dlg = styledDialog({
    title: 'Fix the Log entry', closeButton: true, className: 'log-fix',
    body: `<label class="project-field-label">What happened<textarea class="styled-prompt-input project-textarea" data-f="text" rows="4" maxlength="600">${esc(words)}</textarea></label>
      <div class="project-repo-row"><label class="project-field-label">Kind <select class="memory-sort-select" data-f="kind">${kinds.map(([k, l]) => `<option value="${esc(k)}"${k === e.kind ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select></label>
      <label class="project-field-label">Day <input type="date" class="styled-prompt-input" data-f="day" value="${esc(e.day)}"></label></div>`,
    buttons: [{ label: 'Cancel', value: null }, { label: 'Save', kind: 'primary', onClick: (d) => d.close(Object.fromEntries([...d.body.querySelectorAll('[data-f]')].map(x => [x.dataset.f, x.value.trim()]))) }],
  });
  upgradeDateFields(dlg.body);
  const got = await dlg.done;
  if (!got) return;
  const body = { line: e.line };
  if (got.text !== words) body.text = got.text;
  if (got.kind !== e.kind) body.kind = got.kind;
  if (got.day && got.day !== e.day) body.day = got.day;
  if (Object.keys(body).length > 1) await _change(pid, body, 'Log entry changed', onDone);
}

/** `projects`: [{id, name}] it can move to. */
export async function moveEntry(pid, e, projects, onDone) {
  const to = await pickOne('Which project does it belong to?', projects.filter(p => p.id !== pid), { placeholder: 'Search projects' });
  if (to) await _change(pid, { line: e.line, to: to.id }, `Moved to ${to.name}`, onDone);
}

export function entryMenu(el, pid, e, { projects, onDone, open, openChat }) {
  const items = e.line ? [
    { label: 'Fix…', icon: small('square-pen'), action: () => fixEntry(pid, e, onDone) },
    { label: 'Wrong project…', icon: small('folder-input'), action: () => moveEntry(pid, e, projects(), onDone) },
  ] : [];
  if (e.chat) items.push({ label: 'Open its chat', icon: small('message-square'), action: () => openChat(e.chat) });
  if (open) items.push({ label: 'Open the project', icon: small('external-link'), action: () => open(pid) });
  if (e.line) items.push({ separator: true }, { label: 'Remove from the Log', icon: small('trash-2'), danger: true, action: () => _change(pid, { line: e.line, remove: true }, 'Log entry removed', onDone) });
  menuAt(el, items);
}

/** One entry as a row: mark, words, `where` (HTML) + kind + day, `tail` (buttons). */
export const rowHtml = (e, { where = '', tail = '' } = {}) => `<div class="log-row">${mark(e.look)}<div class="log-row-text"><span>${esc(e.text)}</span>
  <span class="project-muted">${[where, esc(lookWord(e)), esc(day(e.day))].filter(Boolean).join(' · ')}</span>${e.photos?.length ? `<span class="log-photos">${e.photos.map(p => photoHtml(p)).join('')}</span>` : ''}</div>${tail}</div>`;
