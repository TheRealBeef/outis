import spinnerModule from '../ui/widgets/spinner.js';
import { showUndoToast } from '../data/housekeepingRuns.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { showToast } from '../ui/widgets/ui.js?v=20261027b9';
import { state } from './state.js';
import { emitEmailRemoved } from './shared.js';
import { showEmailDeleteOverlay as _showEmailDeleteOverlay } from './deleteOverlay.js';
import { _updateBulkBar } from './menus.js';
import { localDay } from '../ui/widgets/fmtTime.js';
import { detailText, ApiError, throwIfNotOk } from '../ui/boot/http.js';
import { _libCacheWriteBack, _loadEmailsFresh } from './list.js';
import { _findSiblingEmailCard, _renderGrid } from './cards.js';
import { _toggleCardPreview } from './cardReader.js';

const API_BASE = window.location.origin;

export async function _deleteEmailAndAdvance(em, card) {
  if (!em || em.uid == null) return;
  const busy = _showEmailDeleteOverlay(card);
  await busy?.ready;
  const wasExpanded = !!card?.classList?.contains('doclib-card-expanded');
  const sibling = wasExpanded
    ? (_findSiblingEmailCard(card, +1) || _findSiblingEmailCard(card, -1))
    : null;
  const nextUid = sibling ? sibling.dataset.uid : null;
  let data;
  try {
    const response = await fetch(`${API_BASE}/api/email/delete/${encodeURIComponent(em.uid)}?${_emailMutationQuery(em)}`, { method: 'DELETE' });
    data = await _requireSuccessfulEmailMutation(response, 'Failed to delete email');
  } catch (err) {
    console.error('Failed to delete email:', err);
    busy?.remove?.();
    showToast(errorText(err, 'Could not move the email to Trash.'));
    return;
  }
  busy?.remove?.();
  await _animateEmailCardRemoval([em.uid]);
  state._libEmails = state._libEmails.filter(e => String(e.uid) !== String(em.uid));
  emitEmailRemoved(em?.account_id || state._libAccountId || null, state._libFolder, [em.uid]);
  state._selectedUids.delete(em.uid);
  _updateBulkBar();
  _renderGrid();
  _libCacheWriteBack();
  _emailDeletedToast(data);
  if (!wasExpanded || !nextUid) return;
  const grid = document.getElementById('email-lib-grid');
  const nextCard = grid?.querySelector(`.doclib-card[data-uid="${CSS.escape(String(nextUid))}"]`);
  const nextEm = state._libEmails.find(e => String(e.uid) === String(nextUid));
  if (nextCard && nextEm) {
    await _toggleCardPreview(nextCard, nextEm, { step: 'replace' });
    nextCard.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  } else {
    document.getElementById('email-lib-modal')?.classList.remove('email-reading');
  }
}

export function _animateEmailCardRemoval(uids, opts = {}) {
  const uidSet = new Set((uids || []).map(uid => String(uid)));
  if (!uidSet.size) return Promise.resolve();
  const grid = document.getElementById('email-lib-grid');
  if (!grid) return Promise.resolve();
  const cards = Array.from(grid.querySelectorAll('.doclib-card[data-uid]'))
    .filter(card => uidSet.has(String(card.dataset.uid)));
  if (!cards.length) return Promise.resolve();
  const duration = Number(opts.duration || 230);

  for (const card of cards) {
    const rect = card.getBoundingClientRect();
    card.style.setProperty('--email-remove-h', `${Math.max(rect.height, card.scrollHeight)}px`);
    card.style.maxHeight = 'var(--email-remove-h)';
    card.style.overflow = 'hidden';
    card.classList.add('email-card-removing');
  }

  return new Promise(resolve => {
    window.setTimeout(resolve, duration + 35);
  });
}

export function _emailExportRow(em) {
  const parsed = em.date_epoch ? new Date(Number(em.date_epoch) * 1000) : new Date(em.date || '');
  return {
    uid: String(em.uid || ''),
    folder: String(em.folder || state._libFolder || 'INBOX'),
    account_id: String(em.account_id || state._libAccountId || ''),
    subject: String(em.subject || ''),
    date: Number.isFinite(parsed.getTime()) ? localDay(parsed) : '',
  };
}

export function _selectedEmailExportPayload() {
  const selected = new Set(Array.from(state._selectedUids || []).map(uid => String(uid)));
  return (state._libEmails || [])
    .filter(em => selected.has(String(em.uid)))
    .map(_emailExportRow)
    .filter(em => em.uid);
}

export function _downloadBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename || 'selected-email-attachments.zip';
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}

export function _filenameFromContentDisposition(header) {
  const value = String(header || '');
  const utf = value.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf) {
    try { return decodeURIComponent(utf[1]); } catch (_) {}
  }
  const quoted = value.match(/filename="([^"]+)"/i);
  if (quoted) return quoted[1];
  const bare = value.match(/filename=([^;]+)/i);
  return bare ? bare[1].trim() : '';
}

/** Selection bar locked, `countText` shown, while `work` runs. */
export async function _withBulkExportBusy(countText, work) {
  const actionsBtn = document.getElementById('email-lib-bulk-actions');
  const deleteBtn = document.getElementById('email-lib-bulk-delete');
  const cancelBtn = document.getElementById('email-lib-bulk-cancel');
  const selectAll = document.getElementById('email-lib-select-all');
  const countEl = document.getElementById('email-lib-selected-count');
  const originalActionsHtml = actionsBtn?.innerHTML || '';
  const originalCountText = countEl?.textContent || '';
  let busySpinner = null;
  try {
    if (actionsBtn) {
      actionsBtn.disabled = true;
      actionsBtn.classList.add('email-bulk-loading');
      actionsBtn.innerHTML = '<span class="email-bulk-loading-label">Exporting</span>';
      busySpinner = spinnerModule.create('', 'clean', 'whirlpool');
      const spEl = busySpinner.createElement();
      spEl.classList.add('email-bulk-whirlpool');
      actionsBtn.appendChild(spEl);
      busySpinner.start();
    }
    if (deleteBtn) deleteBtn.disabled = true;
    if (cancelBtn) cancelBtn.disabled = true;
    if (selectAll) selectAll.disabled = true;
    if (countEl) countEl.textContent = countText;
    return await work();
  } finally {
    if (busySpinner) busySpinner.destroy();
    if (actionsBtn) {
      actionsBtn.disabled = false;
      actionsBtn.classList.remove('email-bulk-loading');
      actionsBtn.innerHTML = originalActionsHtml || actionsBtn.innerHTML;
    }
    if (deleteBtn) deleteBtn.disabled = false;
    if (cancelBtn) cancelBtn.disabled = false;
    if (selectAll) selectAll.disabled = false;
    if (countEl) countEl.textContent = originalCountText;
    _updateBulkBar();
  }
}

export async function _exportSelectedAttachments() {
  const messages = _selectedEmailExportPayload();
  if (!messages.length) {
    showToast('Select emails first');
    return;
  }
  await _withBulkExportBusy(`Exporting attachments from ${messages.length}…`, async () => {
    const res = await fetch(`${API_BASE}/api/email/attachments-download-bulk`, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        messages,
        category: String(state._libFilter || '').replace(/^tag:/, ''),
      }),
    });
    await throwIfNotOk(res, 'Export failed');
    const blob = await res.blob();
    const filename = _filenameFromContentDisposition(res.headers.get('Content-Disposition')) || 'selected-email-attachments.zip';
    _downloadBlob(blob, filename);
    showToast(`Exported attachments from ${messages.length} selected email${messages.length === 1 ? '' : 's'}`);
  }).catch(err => {
    console.error('Failed to export selected email attachments:', err);
    showToast(err?.message || 'Failed to export attachments');
  });
}

export function _acct() {
  return state._libAccountId ? `&account_id=${encodeURIComponent(state._libAccountId)}` : '';
}

export function _emailMutationQuery(em, fallbackFolder = state._libFolder) {
  const folder = String(em?.folder || fallbackFolder || 'INBOX');
  const accountId = em?.account_id || state._libAccountId || '';
  const params = new URLSearchParams({ folder });
  if (accountId) params.set('account_id', String(accountId));
  if (em?.message_id) params.set('message_id', String(em.message_id));
  return params.toString();
}

export function _emailDeletedToast(data) {
  if (data?.already_deleted) { showToast('The email was already gone from this folder'); return; }
  const accountId = state._libAccountId || null, folder = state._libFolder;
  showUndoToast('Moved to Trash', [data?.run], {
    onUndone: () => {
      emitEmailRemoved(accountId, folder, [], { restored: true });
      return _loadEmailsFresh({ force: true, useCache: false, refreshAfterCache: false }).catch(() => {});
    },
  });
}

export async function _requireSuccessfulEmailMutation(response, fallback = 'Email operation failed') {
  await throwIfNotOk(response, fallback);
  const data = await response.json().catch(() => null);
  if (data?.success !== true) throw new ApiError(detailText(data, fallback), response.status, data);
  return data;
}
