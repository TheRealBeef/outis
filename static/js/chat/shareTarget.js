// share-target sheet for /?share=<id>: add to chat or save to wiki. Composer filled, nothing sent; signed-out
// shares refused server-side.

import uiModule, { styledDialog } from '../ui/widgets/ui.js?v=20261027b9';
import { BRAND_NAME } from '../ui/theme/branding.js';
import fileHandlerModule from './fileHandler.js?v=20261027b9';
import { pickChat, startNewChat, openChat } from './picker.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { fmtBytes as _size } from '../ui/widgets/fmtBytes.js';
import { apiJson } from '../ui/boot/http.js';
import { errorText } from '../ui/widgets/panelStates.js';

/** Composer text: title (unless repeated), text, link (unless in text). */
export function composerText(share) {
  const parts = [];
  const text = (share.text || '').trim();
  const url = (share.url || '').trim();
  const title = (share.title || '').trim();
  if (title && title !== url && !text.includes(title)) parts.push(title);
  if (text) parts.push(text);
  if (url && !text.includes(url)) parts.push(url);
  return parts.join('\n\n');
}

async function _files(share) {
  const out = [];
  for (const f of share.files || []) {
    const res = await apiJson(`/api/share/${encodeURIComponent(share.id)}/files/${f.index}`, { raw: true });
    const blob = await res.blob();
    out.push(new File([blob], f.name, { type: f.type || blob.type }));
  }
  return out;
}

/** Delete the stored share; 404 = already gone. */
async function _dropShare(share) {
  try {
    await apiJson(`/api/share/${encodeURIComponent(share.id)}`, { method: 'DELETE', fallback: 'The share was not discarded' });
  } catch (err) {
    if (err?.status !== 404) throw err;
  }
}

async function _prefill(share) {
  const files = await _files(share);
  const input = document.getElementById('message');
  if (input) {
    const add = composerText(share);
    if (add) {
      input.value = input.value.trim() ? `${input.value.trimEnd()}\n\n${add}` : add;
      input.dispatchEvent(new Event('input', { bubbles: true }));
    }
  }
  if (files.length) await fileHandlerModule.addFiles(files, { skipCrop: true });
  try { await _dropShare(share); } catch (err) {
    console.warn('[share] not removed', err);
    uiModule.showError("Added, but couldn't remove the share from Outis.");
  }
  input?.focus();
}

function _preview(share) {
  const rows = [];
  if (share.title) rows.push(`<div class="share-sheet-title">${_esc(share.title)}</div>`);
  if (share.url) rows.push(`<div class="share-sheet-url">${_esc(share.url)}</div>`);
  if (share.text) rows.push(`<div class="share-sheet-text">${_esc(share.text)}</div>`);
  if ((share.files || []).length) {
    rows.push('<div class="share-sheet-files">' + share.files.map(f =>
      `<span class="share-sheet-file" title="${_esc(f.type)}">${_esc(f.name)} <span class="share-sheet-size">${_size(f.size)}</span></span>`).join('') + '</div>');
  }
  if ((share.skipped || []).length) {
    rows.push(`<div class="share-sheet-skipped">Not taken (file type): ${_esc(share.skipped.join(', '))}</div>`);
  }
  return rows.join('');
}

/** Show sheet for one fetched share. */
export function openShareSheet(share) {
  // styledDialog (Escape, backdrop, Tab trap, focus back).
  const dlg = styledDialog({
    id: 'share-sheet', title: 'Shared to ' + BRAND_NAME, className: 'share-sheet-box',
    classes: { overlay: 'modal share-sheet', foot: 'modal-footer share-sheet-actions' },
    body: '<div class="share-sheet-preview"></div><div class="share-sheet-note" role="status"></div>',
    focus: '.share-sheet-actions button',
  });
  const { overlay } = dlg;
  const preview = overlay.querySelector('.share-sheet-preview');
  const note = overlay.querySelector('.share-sheet-note');
  const actions = dlg.foot;
  preview.innerHTML = _preview(share);
  actions.innerHTML =
    '<button type="button" class="confirm-btn confirm-btn-primary" data-act="chat">Add to a chat...</button>'
    + '<button type="button" class="confirm-btn confirm-btn-secondary" data-act="notebook">Save to wiki</button>'
    + '<button type="button" class="confirm-btn confirm-btn-secondary share-sheet-discard" data-act="discard">Discard</button>';

  let busy = false;
  const close = () => dlg.close(null);
  const run = async (act) => {
    if (busy) return;
    busy = true;
    actions.querySelectorAll('button').forEach(b => { b.disabled = true; });
    try {
      if (act === 'chat') {
        close();
        const pick = await pickChat({ title: 'Add to which chat?', hint: 'It goes into the composer; nothing is sent until you send it.' });
        if (!pick) { openShareSheet(share); return; }
        if (pick.isNew) await startNewChat({ materialize: false });
        else await openChat(pick.id);
        await _prefill(share);
        return;
      }
      if (act === 'notebook') {
        const res = await apiJson(`/api/share/${encodeURIComponent(share.id)}/notebook`, { method: 'POST', raw: true });
        const { page } = await res.json();
        note.textContent = `Saved to ${page.path}`;
        actions.innerHTML = '<button type="button" class="confirm-btn confirm-btn-primary" data-act="open">Open page</button>'
          + '<button type="button" class="confirm-btn confirm-btn-secondary" data-act="close">Close</button>';
        actions.dataset.path = page.path || '';
        actions.dataset.id = page.id || '';
        busy = false;
        return;
      }
      if (act === 'open') {
        close();
        await window.libraryModule?.openPage?.(actions.dataset.path, actions.dataset.id || undefined);
        return;
      }
      if (act === 'discard') await _dropShare(share);
      close();
    } catch (e) {
      note.textContent = errorText(e, 'Something went wrong.');
      actions.querySelectorAll('button').forEach(b => { b.disabled = false; });
      busy = false;
    }
  };
  const onClick = (e) => {
    const btn = e.target.closest('button[data-act]');
    if (btn && !btn.disabled) run(btn.dataset.act);
  };
  overlay.addEventListener('click', onClick);
}

const SHARE_ERRORS = {
  too_large: 'the shared files are too large or too many',
  empty: 'nothing was shared',
  unreadable: 'the share could not be read',
};

/** On start: sheet for ?share=<id>, or share_error. */
export async function initShareTarget() {
  const params = new URLSearchParams(window.location.search);
  const id = params.get('share');
  const err = params.get('share_error');
  if (id || err) {
    params.delete('share');
    params.delete('share_error');
    const qs = params.toString();
    history.replaceState(history.state, '', window.location.pathname + (qs ? '?' + qs : '') + window.location.hash);
  }
  // Toast shows server code, never link text.
  if (err) { uiModule.showToast(`Share failed: ${SHARE_ERRORS[err] || SHARE_ERRORS.unreadable}`); return; }
  if (!id) return;
  try {
    const res = await apiJson(`/api/share/${encodeURIComponent(id)}`, { raw: true });
    openShareSheet(await res.json());
  } catch (e) {
    uiModule.showToast(e.message || 'This share has expired');
  }
}

export default { initShareTarget, openShareSheet, composerText };
