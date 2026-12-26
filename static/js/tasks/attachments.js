// Task attachments (T16) = links to a workspace file, a wiki page or an email; Outis only, never sent to TickTick.
// Chips in the task detail open the item in its window; "Attach" picks one (Workspace / Wiki / Email tabs).

import * as api from './api.js';
import { esc, icon } from './util.js';
import { apiJson } from '../ui/boot/http.js';
import { emptyHtml, errorHtml, friendlyError } from '../ui/widgets/panelStates.js';

const KINDS = [
  ['file', 'Workspace file', 'file'],
  ['page', 'Wiki page', 'wiki'],
  ['email', 'Email', 'mail'],
];
const KIND_ICON = Object.fromEntries(KINDS.map(([k, , i]) => [k, i]));
const KIND_NOUN = { file: 'workspace file', page: 'wiki page', email: 'email' };

/** Attachments field of the task detail. */
export function attachmentsHtml(item) {
  const links = item.attachments || [];
  return `<div class="todo-field" data-section="attachments">
    <label class="todo-label">Attachments</label>
    <div class="todo-chips">
      ${links.map(a => `<span class="todo-chip todo-attachment" data-att="${esc(a.id)}" data-kind="${esc(a.kind)}">
        <button type="button" class="todo-chip-link" data-act="open-attachment" title="Open this ${esc(KIND_NOUN[a.kind] || 'item')}: ${esc(a.ref)}">${icon(KIND_ICON[a.kind] || 'link', 10)}${esc(a.title || a.ref)}</button>
        <button type="button" data-act="remove-attachment" aria-label="Remove the link to ${esc(a.title || a.ref)}">${icon('x', 9)}</button></span>`).join('')}
      <button type="button" class="todo-chip todo-chip-add-btn" data-act="attach" aria-haspopup="dialog">${icon('paperclip', 10)}Attach</button>
    </div>
  </div>`;
}

/** Open an attachment {kind, ref} in its window. */
export async function openAttachment(a) {
  if (!a) return;
  if (a.kind === 'page') {
    const mod = await import('../ui/boot/lazyModules.js').then(L => L.loaded('library'));
    mod.openPage(a.ref);
  } else if (a.kind === 'file') {
    const mod = await import('../workspace/files.js');
    await mod.openWorkspace({ root: 'default', file: a.ref });
  } else if (a.kind === 'email') {
    const hit = await apiJson(`/api/email/locate?ref=${encodeURIComponent(`email:${a.ref}`)}`, { fallback: 'That email was not found' });
    const mod = await import('../ui/boot/lazyModules.js').then(L => L.loaded('email'));
    await mod.openEmailFromTool({ account: hit.account_id, folder: hit.folder, uid: hit.uid });
  }
}

async function _search(kind, q) {
  if (kind === 'page') {
    const out = await apiJson('/api/vault/search?' + new URLSearchParams({ q, limit: '40' }));
    return (out.items || []).map(p => ({ ref: p.path, title: p.title, detail: p.path.includes('/') ? p.path.slice(0, p.path.lastIndexOf('/')) : '' }));
  }
  if (kind === 'file') {
    if (!q) return [];
    const out = await apiJson('/api/workspace/files/find?' + new URLSearchParams({ q }));
    return (out.entries || []).filter(e => !e.is_dir && e.kind !== 'folder' && e.type !== 'dir')
      .map(e => ({ ref: e.path, title: e.name || e.path.split('/').pop(), detail: e.path }));
  }
  if (q.length < 2) return [];
  const out = await apiJson('/api/email/search?' + new URLSearchParams({ q, limit: '30' }));
  return (out.emails || []).filter(m => m.message_id)
    .map(m => ({ ref: m.message_id, title: m.subject || '(no subject)', detail: m.from_name || m.from_address || '' }));
}

/** Pick something to link; resolves {kind, ref, title} or null. */
export async function pickAttachment({ kind = 'page' } = {}) {
  const { wikiDialog } = await import('../vault/wikiGallery.js');
  const dlg = wikiDialog({ title: 'Attach to task', className: 'wiki-page-picker todo-attach-picker' });
  dlg.body.innerHTML = `
    <div class="todo-attach-tabs" role="tablist">${KINDS.map(([k, label]) =>
      `<button type="button" role="tab" class="memory-toolbar-btn" data-kind="${k}" aria-selected="${k === kind}">${icon(KIND_ICON[k], 12)}<span>${label}</span></button>`).join('')}</div>
    <input type="search" class="wiki-dialog-input wiki-page-search" aria-label="Search" spellcheck="false">
    <ul class="wiki-page-list" role="listbox" aria-label="Results"></ul>`;
  dlg.foot.innerHTML = '<span class="wiki-dialog-hint">A link only: nothing is copied, and TickTick never sees it.</span>';
  const input = dlg.body.querySelector('.wiki-page-search');
  const list = dlg.body.querySelector('.wiki-page-list');
  let current = kind;
  let seq = 0;
  let found = [];
  const hint = { file: 'Type part of a file name.', page: 'No pages match.', email: 'Type at least two letters of a subject or sender.' };
  const load = async () => {
    const mine = ++seq;
    const q = input.value.trim();
    input.placeholder = current === 'page' ? 'Search pages' : current === 'file' ? 'Search workspace files' : 'Search mail';
    try { found = await _search(current, q); } catch (err) {
      if (mine === seq) list.innerHTML = `<li class="lib-empty-row">${errorHtml({ text: friendlyError(err, "Couldn't search."), compact: true })}</li>`;
      return;
    }
    if (mine !== seq) return;
    list.innerHTML = found.length ? found.map((r, i) => `<li><button type="button" class="wiki-page-item" role="option" data-i="${i}">
        ${icon(KIND_ICON[current], 13)}<span class="wiki-page-item-title">${esc(r.title)}</span>
        <span class="wiki-page-item-path">${esc(r.detail || '')}</span></button></li>`).join('')
      : emptyHtml({ text: (q || current === 'page') ? (current === 'page' ? hint.page : 'Nothing matches.') : hint[current], compact: true, li: true });
  };
  let t = null;
  input.addEventListener('input', () => { clearTimeout(t); t = setTimeout(load, 200); });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); list.querySelector('.wiki-page-item')?.click(); }
  });
  dlg.body.querySelector('.todo-attach-tabs').addEventListener('click', (e) => {
    const b = e.target.closest('[data-kind]');
    if (!b || b.dataset.kind === current) return;
    current = b.dataset.kind;
    dlg.body.querySelectorAll('[data-kind]').forEach(x => x.setAttribute('aria-selected', String(x.dataset.kind === current)));
    load();
    input.focus();
  });
  list.addEventListener('click', (e) => {
    const b = e.target.closest('.wiki-page-item');
    const r = b && found[Number(b.dataset.i)];
    if (r) dlg.close({ kind: current, ref: r.ref, title: r.title });
  });
  load();
  requestAnimationFrame(() => input.focus());
  return dlg.done;
}

/**
 * Detail clicks on the attachments field. h: {item(), refresh(id), error(e), ui}. True when handled.
 */
export async function attachmentClick(act, btn, h) {
  const item = h.item();
  if (!item) return false;
  if (act === 'attach') {
    const pick = await pickAttachment();
    if (!pick) return true;
    try { await api.addAttachment(item.id, pick); } catch (e) { h.error(e); return true; }
    await h.refresh(item.id);
    return true;
  }
  const id = btn.closest('[data-att]')?.dataset.att;
  const link = (item.attachments || []).find(a => a.id === id);
  if (!link) return false;
  if (act === 'open-attachment') {
    try { await openAttachment(link); } catch (e) { h.error(e); }
    return true;
  }
  if (act === 'remove-attachment') {
    try { await api.removeAttachment(item.id, id); } catch (e) { h.error(e); return true; }
    await h.refresh(item.id);
    h.ui?.undoToastFor?.(`Removed the link to "${link.title || link.ref}"`, async () => {
      try { await api.addAttachment(item.id, { kind: link.kind, ref: link.ref, title: link.title }); } catch (e) { h.error(e); }
      await h.refresh(item.id);
    });
    return true;
  }
  return false;
}
