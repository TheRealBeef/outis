import spinnerModule from '../ui/widgets/spinner.js';
import { SELECT_MENU_ICON, actionMenuRank, orderActionMenuItems } from '../ui/widgets/actionMenuOrder.js';
import { bindMenuDismiss, dismissOrRemove } from '../ui/window/escMenuStack.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { registerContextMenu, itemsFromDropdown } from '../ui/widgets/contextMenu.js';
import { showToast, styledConfirm } from '../ui/widgets/ui.js?v=20261027b9';
import { showUndoToast } from '../data/housekeepingRuns.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { state } from './state.js';
import { savePersonEmail, emitEmailRemoved } from './shared.js';

const _emitHere = (uids) => emitEmailRemoved(state._libAccountId || null, state._libFolder, uids);
import {
  _handleAiReplyButton,
  _showEmailTranslateSubmenu,
  _showLibRemindSubmenu,
} from './aiReply.js';
import {
  _acct,
  _animateEmailCardRemoval,
  _clearDoneResponseTagsLocal,
  _emailDeletedToast,
  _emailMutationQuery,
  _exportSelectedAttachments,
  _findSiblingEmailCard,
  _fitEmailDropdown,
  _libCacheWriteBack,
  _loadEmailsFresh,
  _renderGrid,
  _requireSuccessfulEmailMutation,
  _showEmailDeleteOverlay,
  _syncEmailReadState,
  _toggleCardPreview,
} from './index.js';
import { EXPORT_ICON, showExportSubmenu } from './mailExport.js';
import { _openEmailAsTab } from './reader.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';
import { closeIcon } from '../ui/widgets/closeIcon.js';
import { createSelectMode } from '../ui/widgets/selectMode.js';
import { apiJson, detailText } from '../ui/boot/http.js';
import { lazyOpen } from '../ui/boot/lazyOpen.js';

const API_BASE = window.location.origin;

export function _showReaderMoreMenu(em, card, reader, anchor, data) {
  const existing = document.querySelector('.email-card-dropdown');
  if (existing && existing._anchor === anchor) {
    dismissOrRemove(existing);
    return;
  }
  document.querySelectorAll('.email-card-dropdown').forEach(dismissOrRemove);

  const dropdown = document.createElement('div');
  dropdown.className = 'email-card-dropdown';
  dropdown._anchor = anchor;
  anchor.classList.add('reader-more-active');
  const rect = anchor.getBoundingClientRect();
  dropdown.style.cssText = `position:fixed;z-index:${topPortalZ()};min-width:180px;background:var(--panel,var(--bg));border:1px solid var(--border);border-radius:8px;box-shadow:0 8px 24px rgba(0,0,0,0.3);padding:4px;font-size:var(--text-sm);top:${rect.bottom + 4}px;right:${window.innerWidth - rect.right}px;`;

  const _icon = (svg) => `<span class="dropdown-icon">${svg}</span>`;
  const _unreadIcon = icon('dot', { size: 14 });
  const _archIcon = icon('archive', { size: 14 });
  const _spamIcon = icon('octagon-alert', { size: 14 });
  const _trashIcon = icon('trash-2', { size: 14 });
  const _deleteForeverIcon = icon('trash-x', { size: 14 });
  const _bellIcon = icon('bell-dot', { size: 14 });
  const _newTabIcon = icon('external-link', { size: 14 });
  const _checkIcon = icon('check', { size: 14 });
  const _translateIcon = icon('languages', { size: 14, attrs: 'style="color:var(--accent-primary)"' });

  const closeAndRemove = async () => {
    const sibling = _findSiblingEmailCard(card, +1) || _findSiblingEmailCard(card, -1);
    const nextUid = sibling ? sibling.dataset.uid : null;
    await _animateEmailCardRemoval([em.uid]);
    state._libEmails = state._libEmails.filter(e => String(e.uid) !== String(em.uid));
    _emitHere([em.uid]);
    _renderGrid();
    _libCacheWriteBack();
    if (!nextUid) return;
    const grid = document.getElementById('email-lib-grid');
    const nextCard = grid?.querySelector(`.doclib-card[data-uid="${CSS.escape(String(nextUid))}"]`);
    const nextEm = state._libEmails.find(e => String(e.uid) === String(nextUid));
    if (nextCard && nextEm) {
      _toggleCardPreview(nextCard, nextEm, { step: 'replace' });
      nextCard.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  };

  const _bubblesIcon = icon('message-square', { size: 14 });
  const _contactIcon = icon('user-plus', { size: 14 });
  const overflowActions = Array.from(reader.querySelectorAll('.reader-action-overflowed')).map(button => ({
    label: button.querySelector('.reader-btn-label')?.textContent?.trim() || button.title || 'Action',
    icon: button.querySelector('svg')?.outerHTML || '',
    button,
    action: (positionAnchor) => {
      if (button.dataset.act === 'ai-reply') {
        _handleAiReplyButton({
          currentTarget: button,
          stopPropagation() {},
        }, em, data, positionAnchor || button);
      } else {
        button.click();
      }
    },
  }));
  const actions = [
    ...overflowActions,
    ...(overflowActions.length ? [{ separator: true }] : []),
    {
      label: 'Open in new tab',
      icon: _newTabIcon,
      action: async () => {
        const folder = state._libFolder || 'INBOX';
        await _openEmailAsTab(em, folder);
      },
    },
    {
      label: 'Remind to reply',
      icon: _bellIcon,
      submenu: 'remind',
    },
    {
      label: 'Translate',
      icon: _translateIcon,
      submenu: 'translate',
    },
    {
      label: 'Export',
      icon: EXPORT_ICON,
      submenu: 'export',
    },
    {
      label: 'Save to wiki',
      icon: icon('file-plus', { size: 14 }),
      action: () => {
        if (!window.notebookJobs?.fileEmail) { showToast('The wiki is still loading; try again.'); return; }
        window.notebookJobs.fileEmail({
          uid: String(em.uid),
          folder: String(em.folder || state._libFolder || 'INBOX'),
          account_id: state._libAccountId || '',
        });
      },
    },
    ...(window.chatWizard?.wizardHidden?.('email_rule') ? [] : [{
      label: 'New rule for this sender',
      icon: icon('funnel', { size: 14 }),
      action: () => {
        const sender = (em.from_address || em.from || '').trim();
        const address = (sender.match(/<([^>]+)>/) || [])[1] || sender;
        lazyOpen(() => import('../settings/wizards/wizardRunner.js'),
          m => m.openWizard('email_rule', { answers: address ? { from: address } : {} }), 'the rule wizard');
      },
    }]),
    { separator: true },
    {
      label: em.is_read ? 'Mark as unread' : 'Mark as read',
      icon: _unreadIcon,
      action: async () => {
        const newRead = !em.is_read;
        _syncEmailReadState(em.uid, newRead);
        try {
          if (newRead) {
            await fetch(`${API_BASE}/api/email/mark-read/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
          } else {
            await fetch(`${API_BASE}/api/email/mark-unread/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
          }
        } catch (e) { console.error(e); }
        _renderGrid();
      },
    },
    {
      label: em.is_flagged ? 'Unfavourite' : 'Favourite (pin to top)',
      icon: icon(CONCEPT.favourite, { size: 14, fill: !!em.is_flagged }),
      action: async () => {
        const next = !em.is_flagged;
        em.is_flagged = next;
        _renderGrid();
        try {
          await fetch(`${API_BASE}/api/email/flag/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}&on=${next ? 'true' : 'false'}`, { method: 'POST' });
        } catch (e) {
          em.is_flagged = !next;
          _renderGrid();
          console.error('Failed to toggle favourite:', e);
        }
      },
    },
    {
      label: em.is_answered ? 'Mark as not done' : 'Mark as done',
      icon: _checkIcon,
      action: async () => {
        const newState = !em.is_answered;
        em.is_answered = newState;
        if (newState) {
          _clearDoneResponseTagsLocal(em);
          _syncEmailReadState(em.uid, true);
        }
        try {
          if (newState) {
            await fetch(`${API_BASE}/api/email/mark-answered/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
            await fetch(`${API_BASE}/api/email/mark-read/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
          } else {
            await fetch(`${API_BASE}/api/email/clear-answered/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
          }
        } catch (e) { console.error('Failed to toggle done:', e); }
        _renderGrid();
      },
    },
    {
      label: 'Archive',
      icon: _archIcon,
      action: async () => {
        try {
          const res = await fetch(`${API_BASE}/api/email/archive/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
          await _requireSuccessfulEmailMutation(res, 'Not archived');
        } catch (e) { console.error(e); showToast(errorText(e, 'Not archived.')); return; }
        await closeAndRemove();
      },
    },
    {
      label: 'Save sender to Entities',
      icon: _contactIcon,
      action: async () => {
        const email = (em.from_address || em.from || '').trim();
        if (!email) {
          import('../ui/widgets/ui.js?v=20261027b9').then(m => m.showError && m.showError('No sender address')).catch(() => {});
          return;
        }
        const name = (em.from_name || '').trim() || email.split('@')[0];
        try {
          const outcome = await savePersonEmail(name, email);
          import('../ui/widgets/ui.js?v=20261027b9').then(m => {
            if (!m.showToast) return;
            m.showToast(outcome === 'exists' ? 'Already in Entities' : 'Saved to Entities');
          }).catch(() => {});
        } catch (_) {
          import('../ui/widgets/ui.js?v=20261027b9').then(m => m.showError && m.showError('Failed to save contact')).catch(() => {});
        }
      },
    },
    { separator: true },
    {
      label: 'Move to Spam',
      icon: _spamIcon,
      action: async () => {
        try {
          const res = await fetch(`${API_BASE}/api/email/move/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}&dest=Junk`, { method: 'POST' });
          await _requireSuccessfulEmailMutation(res, 'Not moved to Spam');
        } catch (e) { console.error(e); showToast(errorText(e, 'Not moved to Spam.')); return; }
        await closeAndRemove();
      },
    },
    {
      label: 'Move to Trash',
      icon: _trashIcon,
      action: async () => {
        const busy = _showEmailDeleteOverlay(card);
        await busy?.ready;
        let data;
        try {
          const response = await fetch(`${API_BASE}/api/email/delete/${encodeURIComponent(em.uid)}?${_emailMutationQuery(em)}`, { method: 'DELETE' });
          data = await _requireSuccessfulEmailMutation(response, 'Failed to delete email');
        } catch (e) {
          console.error(e);
          busy?.remove?.();
          showToast(errorText(e, 'Could not move the email to Trash.'));
          return;
        }
        busy?.remove?.();
        await closeAndRemove();
        _emailDeletedToast(data);
      },
    },
    {
      label: 'Delete forever',
      icon: _deleteForeverIcon,
      danger: true,
      action: async () => {
        const subject = em.subject || '(no subject)';
        const ok = await styledConfirm(
          `Delete "${subject}" forever? This cannot be undone.`,
          { title: 'Delete forever?', confirmText: 'Delete forever', cancelText: 'Cancel', danger: true, focus: 'cancel' }
        );
        if (!ok) return;
        const busy = _showEmailDeleteOverlay(card);
        await busy?.ready;
        try {
          const response = await fetch(`${API_BASE}/api/email/delete-permanent/${encodeURIComponent(em.uid)}?${_emailMutationQuery(em)}`, { method: 'DELETE' });
          await _requireSuccessfulEmailMutation(response, 'Failed to delete email');
        } catch (e) {
          console.error(e);
          busy?.remove?.();
          showToast('Failed to delete email');
          return;
        }
        busy?.remove?.();
        await closeAndRemove();
      },
    },
  ];

  for (const a of actions) {
    if (a.separator) {
      const sep = document.createElement('div');
      sep.className = 'dropdown-divider';
      dropdown.appendChild(sep);
      continue;
    }
    const item = document.createElement('div');
    item.className = 'dropdown-item-compact' + (a.danger ? ' dropdown-item-danger' : '');
    item.innerHTML = _icon(a.icon);
    const label = document.createElement('span');
    label.textContent = a.label;
    item.appendChild(label);
    if (a.submenu) {
      const arrow = document.createElement('span');
      arrow.style.cssText = 'margin-left:auto;opacity:0.5;';
      arrow.textContent = '›';
      item.appendChild(arrow);
    }
    item.addEventListener('click', (e) => {
      e.stopPropagation();
      if (a.submenu === 'remind') {
        _showLibRemindSubmenu(em, dropdown);
        return;
      }
      if (a.submenu === 'export') {
        showExportSubmenu(em, dropdown);
        return;
      }
      if (a.submenu === 'translate') {
        _showEmailTranslateSubmenu(reader, dropdown);
        return;
      }
      if (a.button?.dataset.act === 'ai-reply') {
        a.action(item);
        close();
        return;
      }
      close();
      a.action();
    });
    dropdown.appendChild(item);
  }
  const _cancelIco = icon('x', { size: 14 });
  const cancelItem = document.createElement('div');
  cancelItem.className = 'dropdown-item-compact dropdown-cancel-mobile';
  cancelItem.innerHTML = _icon(_cancelIco) + '<span>Cancel</span>';
  cancelItem.addEventListener('click', (e) => {
    e.stopPropagation();
    close();
  });
  dropdown.appendChild(cancelItem);

  document.body.appendChild(dropdown);
  _fitEmailDropdown(dropdown, rect);
  const close = bindMenuDismiss(dropdown, () => {
    dropdown.remove();
    anchor.classList.remove('reader-more-active');
  }, (ev) => !dropdown.contains(ev.target) && ev.target !== anchor);
}

export function emailCardMenuItems(em, anchor) {
  const _replyIcon = icon('reply', { size: 14 });
  const _archIcon = icon('archive', { size: 14 });
  const _delIcon = icon('trash-2', { size: 14 });
  const _unreadIcon = icon('dot', { size: 14 });
  const _checkIcon = icon('check', { size: 14 });
  const _cardBellIcon = icon('bell-dot', { size: 14 });

  const isSentFolder = /sent/i.test(state._libFolder);
  const isTrashFolder = /^(trash|deleted|bin)$|\/(trash|deleted items|bin)$/i.test(String(state._libFolder || ''));
  const _dropHere = async () => {
    await _animateEmailCardRemoval([em.uid]);
    state._libEmails = state._libEmails.filter(e => String(e.uid) !== String(em.uid));
    _emitHere([em.uid]);
    _renderGrid();
    _libCacheWriteBack();
  };

  const _newTabIcon = icon('external-link', { size: 14 });
  const actions = [
    { label: 'Open', icon: _replyIcon, action: async () => {
      const card = anchor.closest('.doclib-card');
      if (card && !card.classList.contains('doclib-card-expanded')) {
        await _toggleCardPreview(card, em);
      }
    }},
    { label: 'Open in new tab', icon: _newTabIcon, action: async () => {
      const folder = state._libFolder || 'INBOX';
      await _openEmailAsTab(em, folder);
    }},
    { label: 'Remind to reply', icon: _cardBellIcon, submenu: 'remind' },
  ];

  if (isTrashFolder) {
    actions.splice(2);
    actions.push({ label: 'Restore to Inbox', icon: _replyIcon, action: async () => {
      try {
        const d = await apiJson(`${API_BASE}/api/email/move/${encodeURIComponent(em.uid)}?folder=${encodeURIComponent(state._libFolder)}${_acct()}&dest=INBOX`, { method: 'POST', fallback: 'Restore failed' });
        if (d?.success === false) throw new Error(detailText(d, 'Restore failed'));
      } catch (e) { showToast(errorText(e, 'Could not restore the email.')); return; }
      await _dropHere();
      showToast('Email restored to Inbox');
    }});
    actions.push({ label: 'Export', icon: EXPORT_ICON, submenu: 'export' });
    actions.push({ label: 'Select', icon: SELECT_MENU_ICON, action: () => {
      mailSelect.enterWith(em.uid);
    }});
    actions.push({ label: 'Delete forever', icon: _delIcon, danger: true, action: async () => {
      const ok = await styledConfirm(
        `Delete "${em.subject || '(no subject)'}" forever? This cannot be undone.`,
        { title: 'Delete forever?', confirmText: 'Delete forever', cancelText: 'Cancel', danger: true, focus: 'cancel' });
      if (!ok) return;
      try {
        const response = await fetch(`${API_BASE}/api/email/delete-permanent/${encodeURIComponent(em.uid)}?${_emailMutationQuery(em)}`, { method: 'DELETE' });
        await _requireSuccessfulEmailMutation(response, 'Failed to delete email');
      } catch (e) { showToast(errorText(e, 'Could not delete the email.')); return; }
      await _dropHere();
    }});
    return actions;
  }

  if (!isSentFolder) {
    const _cardForLabel = anchor.closest('.doclib-card');
    const _checkForLabel = _cardForLabel ? _cardForLabel.querySelector('.email-card-done') : null;
    const _currentlyDone = _checkForLabel ? _checkForLabel.classList.contains('active') : !!em.is_answered;
    actions.push({
      label: _currentlyDone ? 'Not done' : 'Done',
      icon: _checkIcon,
      action: async () => {
        const card = anchor.closest('.doclib-card');
        const check = card ? card.querySelector('.email-card-done') : null;
        const wasActive = check ? check.classList.contains('active') : !!em.is_answered;
        const newState = !wasActive;
        em.is_answered = newState;
        if (newState) {
          _clearDoneResponseTagsLocal(em);
          _syncEmailReadState(em.uid, true);
        }
        try {
          if (newState) {
            await fetch(`${API_BASE}/api/email/mark-answered/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
            await fetch(`${API_BASE}/api/email/mark-read/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
          } else {
            await fetch(`${API_BASE}/api/email/clear-answered/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
          }
        } catch (e) { console.error('Failed to toggle done:', e); }
        if (card) {
          if (check) check.classList.toggle('active', newState);
          if (newState) {
            _syncEmailReadState(em.uid, true);
            card.querySelectorAll('.email-tag-urgent, .email-tag-reply-soon, .email-tag-action-needed').forEach(n => n.remove());
          }
        }
      },
    });
    actions.push({
      label: em.is_flagged ? 'Unfavourite' : 'Favourite (pin to top)',
      icon: icon(CONCEPT.favourite, { size: 14, fill: !!em.is_flagged }),
      action: async () => {
        const next = !em.is_flagged;
        em.is_flagged = next;
        _renderGrid();
        try {
          await fetch(`${API_BASE}/api/email/flag/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}&on=${next ? 'true' : 'false'}`, { method: 'POST' });
        } catch (e) {
          em.is_flagged = !next;
          _renderGrid();
          console.error('Failed to toggle favourite:', e);
        }
      },
    });
    actions.push({
      label: 'Archive',
      icon: _archIcon,
      action: async () => {
        await fetch(`${API_BASE}/api/email/archive/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
        await _animateEmailCardRemoval([em.uid]);
        state._libEmails = state._libEmails.filter(e => String(e.uid) !== String(em.uid));
        _emitHere([em.uid]);
        _renderGrid();
        _libCacheWriteBack();
      },
    });
  } else {
    actions.push({
      label: em.is_flagged ? 'Unfavourite' : 'Favourite (pin to top)',
      icon: icon(CONCEPT.favourite, { size: 14, fill: !!em.is_flagged }),
      action: async () => {
        const next = !em.is_flagged;
        em.is_flagged = next;
        _renderGrid();
        try {
          await fetch(`${API_BASE}/api/email/flag/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}&on=${next ? 'true' : 'false'}`, { method: 'POST' });
        } catch (e) {
          em.is_flagged = !next;
          _renderGrid();
          console.error('Failed to toggle favourite:', e);
        }
      },
    });
    actions.push({
      label: 'Archive',
      icon: _archIcon,
      action: async () => {
        await fetch(`${API_BASE}/api/email/archive/${em.uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
        await _animateEmailCardRemoval([em.uid]);
        state._libEmails = state._libEmails.filter(e => String(e.uid) !== String(em.uid));
        _emitHere([em.uid]);
        _renderGrid();
        _libCacheWriteBack();
      },
    });
  }

  actions.push({ label: 'Export', icon: EXPORT_ICON, submenu: 'export' });

  const _selectIcon = SELECT_MENU_ICON;
  actions.push({
    label: 'Select',
    icon: _selectIcon,
    action: () => {
      mailSelect.enterWith(em.uid);
    },
  });

  actions.push(
    { label: 'Move to Trash', icon: _delIcon, danger: true, action: async () => {
      const card = document.querySelector(`#email-lib-grid .doclib-card[data-uid="${CSS.escape(String(em.uid))}"]`);
      const busy = _showEmailDeleteOverlay(card);
      await busy?.ready;
      let data;
      try {
        const response = await fetch(`${API_BASE}/api/email/delete/${encodeURIComponent(em.uid)}?${_emailMutationQuery(em)}`, { method: 'DELETE' });
        data = await _requireSuccessfulEmailMutation(response, 'Failed to delete email');
      } catch (e) {
        busy?.remove?.();
        showToast(errorText(e, 'Could not move the email to Trash.'));
        return;
      }
      busy?.remove?.();
      await _animateEmailCardRemoval([em.uid]);
      state._libEmails = state._libEmails.filter(e => String(e.uid) !== String(em.uid));
      _emitHere([em.uid]);
      _renderGrid();
      _libCacheWriteBack();
      _emailDeletedToast(data);
    }},
  );

  return actions;
}

export function _showCardMenu(em, anchor) {
  const openMenu = document.querySelector('.email-card-dropdown:not(.email-bulk-menu)');
  if (openMenu && openMenu._emailMenuAnchor === anchor) {
    dismissOrRemove(openMenu);
    return;
  }
  document.querySelectorAll('.email-card-dropdown').forEach(dismissOrRemove);

  const dropdown = document.createElement('div');
  dropdown.className = 'email-card-dropdown';
  dropdown._emailMenuAnchor = anchor;
  const rect = anchor.getBoundingClientRect();
  dropdown.style.cssText = `position:fixed;z-index:${topPortalZ()};min-width:140px;background:var(--panel,var(--bg));border:1px solid var(--border);border-radius:8px;box-shadow:0 8px 24px rgba(0,0,0,0.3);padding:4px;font-size:var(--text-sm);top:${rect.bottom + 4}px;right:${window.innerWidth - rect.right}px;`;

  const _icon = (svg) => `<span class="dropdown-icon">${svg}</span>`;
  const orderedActions = orderActionMenuItems(emailCardMenuItems(em, anchor));
  let addedActionDivider = false;
  for (const [index, a] of orderedActions.entries()) {
    if (!addedActionDivider && index > 0 && actionMenuRank(a) >= 700) {
      const divider = document.createElement('div');
      divider.className = 'dropdown-divider';
      dropdown.appendChild(divider);
      addedActionDivider = true;
    }
    const item = document.createElement('div');
    item.className = 'dropdown-item-compact' + (a.danger ? ' dropdown-item-danger' : '');
    const arrow = a.submenu ? '<span style="margin-left:auto;opacity:max(0.5, var(--dim-min));">›</span>' : '';
    item.innerHTML = _icon(a.icon) + `<span>${a.label}</span>${arrow}`;
    item.addEventListener('click', (e) => {
      e.stopPropagation();
      if (a.submenu === 'remind') {
        _showLibRemindSubmenu(em, dropdown);
        return;
      }
      if (a.submenu === 'export') {
        showExportSubmenu(em, dropdown);
        return;
      }
      close();
      a.action();
    });
    dropdown.appendChild(item);
  }
  const _cancelIco = icon('x', { size: 14 });
  const cancelItem = document.createElement('div');
  cancelItem.className = 'dropdown-item-compact dropdown-cancel-mobile';
  cancelItem.innerHTML = _icon(_cancelIco) + '<span>Cancel</span>';
  cancelItem.addEventListener('click', (e) => {
    e.stopPropagation();
    close();
  });
  dropdown.appendChild(cancelItem);

  document.body.appendChild(dropdown);
  _fitEmailDropdown(dropdown, rect);
  const close = bindMenuDismiss(dropdown, () => {
    dropdown.remove();
    anchor.classList.remove('reader-more-active');
  }, (ev) => !dropdown.contains(ev.target) && ev.target !== anchor);
}

function _cardEmail(card) {
  if (card._email) return card._email;
  const uid = card.dataset.uid;
  return (state._libEmails || []).find(e => String(e.uid) === String(uid)) || null;
}
registerContextMenu('#email-lib-grid .doclib-card', (card) => {
  const em = _cardEmail(card);
  if (!em) return [];
  return emailCardMenuItems(em, card).map((item) => {
    const showSubmenu = { remind: _showLibRemindSubmenu, export: showExportSubmenu }[item.submenu];
    if (!showSubmenu) return item;
    return { ...item, submenu: () => {
      const tmp = document.createElement('div');
      showSubmenu(em, tmp);
      return itemsFromDropdown(tmp).slice(1);
    } };
  });
}, {
  order: true,
  longPress: false,
  skip: (card) => mailSelect.isActive()
    || card.classList.contains('doclib-card-expanded') || card.classList.contains('email-card-expanded'),
});

export function _showBulkActionsMenu(anchor) {
  document.querySelectorAll('.email-card-dropdown').forEach(dismissOrRemove);
  const dropdown = document.createElement('div');
  dropdown.className = 'email-card-dropdown email-bulk-menu';
  const rect = anchor.getBoundingClientRect();
  dropdown.style.cssText = `position:fixed;z-index:${topPortalZ()};min-width:160px;background:var(--panel,var(--bg));border:1px solid var(--border);border-radius:8px;box-shadow:0 8px 24px rgba(0,0,0,0.3);padding:4px;font-size:var(--text-sm);top:${rect.bottom + 4}px;left:${rect.left}px;`;
  const _readIco = icon('send', { size: 14 });
  const _unreadIco = icon('dot', { size: 14 });
  const _doneIco = icon('check', { size: 14 });
  const items = [
    { label: 'Export', icon: EXPORT_ICON, submenu: true, action: () => showExportSubmenu(null, dropdown) },
    { label: 'Export attachments', icon: EXPORT_ICON, action: () => _exportSelectedAttachments() },
    { label: 'Done', icon: _doneIco, action: () => _bulkAction('done') },
    { label: 'Mark as read', icon: _readIco, action: () => _bulkAction('read') },
    { label: 'Mark as unread', icon: _unreadIco, action: () => _bulkAction('unread') },
  ];
  for (const a of items) {
    const it = document.createElement('div');
    it.className = 'dropdown-item-compact' + (a.danger ? ' dropdown-item-danger' : '');
    it.innerHTML = `<span class="dropdown-icon">${a.icon}</span><span>${a.label}</span>${a.submenu ? '<span style="margin-left:auto;opacity:max(0.5, var(--dim-min));">›</span>' : ''}`;
    it.addEventListener('click', (e) => { e.stopPropagation(); if (!a.submenu) close(); a.action(); });
    dropdown.appendChild(it);
  }
  const _cancelIco2 = icon('x', { size: 14 });
  const cancelIt = document.createElement('div');
  cancelIt.className = 'dropdown-item-compact dropdown-cancel-mobile';
  cancelIt.innerHTML = `<span class="dropdown-icon">${_cancelIco2}</span><span>Cancel</span>`;
  cancelIt.addEventListener('click', (e) => {
    e.stopPropagation();
    close();
    mailSelect.exit();
  });
  dropdown.appendChild(cancelIt);
  document.body.appendChild(dropdown);
  _fitEmailDropdown(dropdown, rect, 'start');
  const close = bindMenuDismiss(dropdown, () => {
    dropdown.remove();
  }, (ev) => !dropdown.contains(ev.target) && ev.target !== anchor);
}

const _SELECT_BTN_DOT_SVG = icon('circle-dot', { size: 11, cls: 'memory-select-btn-icon', attrs: 'style="vertical-align:-2px;margin-right:3px;"' });
const _SELECT_BTN_X_SVG = closeIcon({ cls: 'memory-select-btn-icon', attrs: 'style="vertical-align:-2px;margin-right:3px;"' });
export const mailSelect = createSelectMode({
  selected: state._selectedUids,
  bar: 'email-lib-bulk',
  button: 'email-lib-select-btn',
  selectAll: 'email-lib-select-all',
  count: 'email-lib-selected-count',
  cancel: 'email-lib-bulk-cancel',
  countText: n => `${n} Selected`,
  buttonHtml: { on: _SELECT_BTN_X_SVG + 'Cancel', off: _SELECT_BTN_DOT_SVG + 'Select' },
  visibleIds: () => state._libEmails.map(e => e.uid),
  rerender: () => _renderGrid(),
  onSync: (sel) => {
    document.getElementById('email-lib-grid')?.classList.toggle('email-selecting', sel.isActive());
    const n = sel.size;
    const actions = document.getElementById('email-lib-bulk-actions');
    if (actions) actions.style.color = n > 0 ? 'var(--fg)' : '';
    const deleteBtn = document.getElementById('email-lib-bulk-delete');
    if (deleteBtn) deleteBtn.style.color = n > 0 ? 'var(--red)' : '';
  },
});

export function _updateBulkBar() { mailSelect.sync(); }

export async function _bulkAction(action) {
  const uids = Array.from(state._selectedUids);
  if (uids.length === 0) return;
  let failedReadSync = 0;
  const failedUids = new Set();
  if (action === 'delete') {
    const removed = new Set(uids.map(uid => String(uid)));
    const before = state._libEmails.slice();
    state._libEmails = state._libEmails.filter(e => !removed.has(String(e.uid)));
    mailSelect.exit();
    _libCacheWriteBack();
    const _n = (k) => `${k} email${k === 1 ? '' : 's'}`;
    const folder = state._libFolder;
    const accountId = state._libAccountId || null;
    const post = (list, allowPermanent = false) => fetch(`${API_BASE}/api/email/delete-bulk`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ uids: list, folder, account_id: accountId, ...(allowPermanent ? { allow_permanent: true } : {}) }),
    }).then(async (res) => ({ res, data: await res.json().catch(() => null) }));
    post(uids).then(async ({ res, data }) => {
      const ask = data?.needs_permanent_uids || [];
      let done = (data?.deleted_uids || []).length;
      let failed = (data?.failed_uids || []).length;
      if (!data || (!done && !ask.length) || (!res.ok && !done)) {
        throw new Error(data?.error || `HTTP ${res.status}`);
      }
      const reload = () => _loadEmailsFresh({ force: true, useCache: false, refreshAfterCache: false }).catch(() => {});
      let gone = (data.permanent_uids || []).length;
      const runs = [data.run];
      let kept = 0;
      if (data.deleted_uids?.length) emitEmailRemoved(accountId, folder, data.deleted_uids);
      if (ask.length) {
        const askSet = new Set(ask.map(String));
        const sameBox = state._libFolder === folder && (state._libAccountId || null) === accountId;
        if (sameBox) {
          const cur = new Set(state._libEmails.map(e => String(e.uid)));
          const seen = new Set(before.map(e => String(e.uid)));
          state._libEmails = before.filter(e => askSet.has(String(e.uid)) || cur.has(String(e.uid)))
            .concat(state._libEmails.filter(e => !seen.has(String(e.uid))));
          _renderGrid();
        }
        const ok = await styledConfirm(
          `${ask.length === 1 ? 'This email' : `These ${_n(ask.length)}`} will be deleted for good: this mailbox has no usable Trash, so there is no Undo.`,
          { title: 'Delete forever?', confirmText: 'Delete forever', cancelText: 'Keep them', danger: true, focus: 'cancel' },
        );
        if (ok) {
          if (state._libFolder === folder && (state._libAccountId || null) === accountId) {
            state._libEmails = state._libEmails.filter(e => !askSet.has(String(e.uid)));
            _renderGrid();
            _libCacheWriteBack();
          }
          const second = await post(ask, true).catch(() => null);
          const now = (second?.data?.deleted_uids || []).length;
          if (now) emitEmailRemoved(accountId, folder, second.data.deleted_uids);
          done += now;
          gone += (second?.data?.permanent_uids || []).length;
          failed += second?.data ? (second.data.failed_uids || []).length : ask.length;
          runs.push(second?.data?.run);
        } else {
          kept = ask.length;
        }
        reload();
      }
      const trashed = done - gone;
      const notDone = failed ? `; ${_n(failed)} could not be deleted` : '';
      const keptPart = kept ? `; ${_n(kept)} kept` : '';
      if (failed && !ask.length) reload();
      if (!trashed) {
        if (!gone) {
          if (kept) showToast(`Kept ${_n(kept)}; nothing deleted${notDone}`, { duration: 4000 });
          else showToast(`Delete failed${notDone}`, { kind: 'warning', duration: 8000 });
          return;
        }
        showToast(`${_n(gone)} deleted for good (this mailbox has no usable Trash)${notDone}`, { kind: 'warning', duration: 8000 });
        return;
      }
      const moved = `Moved ${_n(trashed)} to Trash` + (gone ? `; ${_n(gone)} deleted for good (no usable Trash)` : '') + keptPart + notDone;
      showUndoToast(moved, runs, { onUndone: () => { reload(); emitEmailRemoved(accountId, folder, [], { restored: true }); } });
    }).catch((error) => {
      console.error('Background bulk email delete failed:', error);
      showToast('Delete failed; restoring mailbox');
      _loadEmailsFresh({ force: true, useCache: false, refreshAfterCache: false }).catch(() => {});
    });
    return;
  }

  const deleteBtn = action === 'delete' ? document.getElementById('email-lib-bulk-delete') : null;
  const actionsBtn = document.getElementById('email-lib-bulk-actions');
  const cancelBtn = document.getElementById('email-lib-bulk-cancel');
  const selectAll = document.getElementById('email-lib-select-all');
  const countEl = document.getElementById('email-lib-selected-count');
  const originalDeleteHtml = deleteBtn?.innerHTML || '';
  const originalCountText = countEl?.textContent || '';
  let busySpinner = null;
  const verbing = {
    delete: 'Deleting',
    archive: 'Archiving',
    done: 'Marking done',
    read: 'Marking read',
    unread: 'Marking unread',
  }[action] || 'Updating';
  const targetBtn = action === 'delete' ? deleteBtn : actionsBtn;
  let originalTargetHtml = '';
  if (targetBtn) {
    originalTargetHtml = targetBtn.innerHTML;
    targetBtn.disabled = true;
    targetBtn.classList.add('email-bulk-loading');
    targetBtn.innerHTML = `<span class="email-bulk-loading-label">${verbing}</span>`;
    busySpinner = spinnerModule.create('', 'clean', 'whirlpool');
    const spEl = busySpinner.createElement();
    spEl.classList.add('email-bulk-whirlpool');
    targetBtn.appendChild(spEl);
    busySpinner.start();
  }
  if (action !== 'delete' && deleteBtn) deleteBtn.disabled = true;
  if (action === 'delete' && actionsBtn) actionsBtn.disabled = true;
  if (cancelBtn) cancelBtn.disabled = true;
  if (selectAll) selectAll.disabled = true;
  if (countEl) countEl.textContent = `${verbing} ${uids.length}…`;
  const deleteOverlays = action === 'delete'
    ? uids.map(uid => {
        const card = document.querySelector(`#email-lib-grid .doclib-card[data-uid="${CSS.escape(String(uid))}"]`);
        return _showEmailDeleteOverlay(card);
      }).filter(Boolean)
    : [];
  if (deleteOverlays.length) {
    await Promise.all(deleteOverlays.map(busy => busy.ready).filter(Boolean));
  }

  const handleOne = async (uid) => {
    try {
      if (action === 'archive') {
        const data = await apiJson(`${API_BASE}/api/email/archive/${uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
        if (data?.success === false) throw new Error(detailText(data, 'Not archived'));
      } else if (action === 'delete') {
        const data = await apiJson(`${API_BASE}/api/email/delete-permanent/${uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'DELETE' });
        if (data?.success === false) throw new Error(detailText(data, 'Not deleted'));
      } else if (action === 'done') {
        const em = state._libEmails.find(e => String(e.uid) === String(uid));
        if (em) {
          em.is_answered = true;
          em.is_read = true;
          _clearDoneResponseTagsLocal(em);
        }
        const ansRes = await fetch(`${API_BASE}/api/email/mark-answered/${uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
        const readRes = await fetch(`${API_BASE}/api/email/mark-read/${uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
        if (!ansRes.ok || !readRes.ok) throw new Error(`mark-done HTTP ${ansRes.status}/${readRes.status}`);
      } else if (action === 'read' || action === 'unread') {
        const endpoint = action === 'read' ? 'mark-read' : 'mark-unread';
        const data = await apiJson(`${API_BASE}/api/email/${endpoint}/${uid}?folder=${encodeURIComponent(state._libFolder)}${_acct()}`, { method: 'POST' });
        if (data?.success === false) throw new Error(detailText(data, 'Not changed'));
        _syncEmailReadState(uid, action === 'read');
      }
    } catch (e) {
      if (action === 'read' || action === 'unread') failedReadSync += 1;
      failedUids.add(String(uid));
      console.error(`Failed to ${action} ${uid}:`, e);
    }
  };

  try {
    const CONCURRENCY = 6;
    const queue = uids.slice();
    let inFlight = 0;
    let nextSlot = 0;
    let finishedCount = 0;
    let bulkDeletedUids = null;
    if (action === 'delete') {
      const data = await apiJson(`${API_BASE}/api/email/delete-bulk`, { body: { uids, folder: state._libFolder, account_id: state._libAccountId || null } });
      if (data?.success === false) throw new Error(detailText(data, 'Request failed'));
      for (const uid of data?.failed_uids || []) failedUids.add(String(uid));
      bulkDeletedUids = (data?.deleted_uids || []).map(String);
      if (countEl) countEl.textContent = `${verbing} ${bulkDeletedUids.length}/${uids.length}…`;
    } else await new Promise((resolve) => {
      const launch = () => {
        while (inFlight < CONCURRENCY && nextSlot < queue.length) {
          const uid = queue[nextSlot++];
          inFlight++;
          handleOne(uid).finally(() => {
            inFlight--;
            finishedCount++;
            if (countEl) countEl.textContent = `${verbing} ${finishedCount}/${queue.length}…`;
            if (nextSlot >= queue.length && inFlight === 0) resolve();
            else launch();
          });
        }
        if (queue.length === 0) resolve();
      };
      launch();
    });

    if (action === 'archive' || action === 'delete') {
      const successfulUids = bulkDeletedUids || uids.filter(uid => !failedUids.has(String(uid)));
      if (action === 'delete') {
        deleteOverlays.forEach(busy => busy.remove?.());
      }
      await _animateEmailCardRemoval(successfulUids);
      const removed = new Set(successfulUids.map(uid => String(uid)));
      state._libEmails = state._libEmails.filter(e => !removed.has(String(e.uid)));
      if (successfulUids.length) _emitHere(successfulUids);
    } else if (action === 'done' && state._libFilter === 'undone') {
      await _animateEmailCardRemoval(uids);
      const removed = new Set(uids.map(uid => String(uid)));
      state._libEmails = state._libEmails.filter(e => !removed.has(String(e.uid)));
    }
  } finally {
    deleteOverlays.forEach(busy => busy.remove?.());
    if (busySpinner) busySpinner.destroy();
    if (targetBtn) {
      targetBtn.disabled = false;
      targetBtn.classList.remove('email-bulk-loading');
      targetBtn.innerHTML = originalTargetHtml || targetBtn.innerHTML;
    }
    if (deleteBtn && deleteBtn !== targetBtn) {
      deleteBtn.disabled = false;
      deleteBtn.innerHTML = originalDeleteHtml || deleteBtn.innerHTML;
    }
    if (actionsBtn && actionsBtn !== targetBtn) actionsBtn.disabled = false;
    if (cancelBtn) cancelBtn.disabled = false;
    if (selectAll) selectAll.disabled = false;
    if (countEl) countEl.textContent = originalCountText;
  }
  mailSelect.exit();
  if (failedReadSync > 0) {
    showToast(`Failed to update ${failedReadSync} email${failedReadSync === 1 ? '' : 's'}`);
  }
  if (failedUids.size > 0 && (action === 'delete' || action === 'archive')) {
    showToast(`${failedUids.size} email${failedUids.size === 1 ? '' : 's'} could not be ${action === 'delete' ? 'deleted' : 'archived'}`);
  }
  _libCacheWriteBack();
}
