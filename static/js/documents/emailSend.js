/** Document editor: email send, recovery drafts, AI reply, scheduled send and signed replies. */

import { fmtDateTime, localDateTimeInput } from '../ui/widgets/fmtTime.js';
import { dateField } from '../ui/widgets/dateField.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import { readEmailReplyResponse } from '../mail/replyStream.js';
import { savePersonEmail, noEmailModelToastOpts } from '../mail/shared.js';
import spinnerModule from '../ui/widgets/spinner.js';
import { closeLibrary, isLibraryOpen } from './library.js?v=20261027b9';
import { bindMenuDismiss, dismissOrRemove } from '../ui/window/escMenuStack.js';
import { smallDialog } from '../ui/window/shell.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { placeNear, PLACE_MARGIN, clamp } from '../ui/widgets/placement.js';
import { _autoCreateSession, addDocToTabs, loadDocument } from './crud.js';
import { _clearCurrentEmailLocalDraft, _clearEmailLocalDraft, _emailBodyToHtml, _emailReplyOwnText, _emailRichbodyActive, _sanitizeOutgoingEmailBody, _setEmailBodyText, _splitEmailReplyQuote, _syncEmailRichbody } from './emailBody.js';
import { closePanel } from './panel.js';
import { _renderComposeAttachments } from './richImages.js';
import { API_BASE, _lastSessionId, activeDocId, docs, isOpen, setActiveDocId } from './state.js';
import { _dropDraftDoc, _saveClosing, _syncDocIndicator, renderTabs, saveCurrentToMap, switchToDoc } from './tabs.js';
  let _emailAccountsCache = null;
  let _emailAccountsCacheAt = 0;

  async function _getEmailAccountsCached() {
    const now = Date.now();
    if (_emailAccountsCache && (now - _emailAccountsCacheAt) < 30000) return _emailAccountsCache;
    try {
      const data = await apiJson(`${API_BASE}/api/email/accounts`, { fallback: 'accounts failed' });
      _emailAccountsCache = Array.isArray(data.accounts) ? data.accounts : [];
    } catch (_) {
      _emailAccountsCache = [];
    }
    _emailAccountsCacheAt = now;
    return _emailAccountsCache;
  }

  function _accountCanSend(account) {
    if (!account || !account.smtp_host || !account.smtp_user) return false;
    return !!(account.has_smtp_password || account.oauth_provider);
  }

  async function _resolveComposeSendAccountId() {
    const activeAccountId = window.__outisActiveEmailAccount || null;
    const accounts = await _getEmailAccountsCached();
    const activeAccount = activeAccountId ? accounts.find(a => String(a.id) === String(activeAccountId)) : null;
    if (activeAccountId && (!activeAccount || _accountCanSend(activeAccount))) return activeAccountId;
    const sender = accounts.find(a => a.enabled !== false && _accountCanSend(a));
    if (activeAccount && sender && uiModule) uiModule.showToast('Selected email account is receive-only; using your SMTP account.');
    return sender ? sender.id : null;
  }

  let _emailSendInFlight = false;
  const EMAIL_RECOVERY_DRAFT_TIMEOUT_MS = 5000;
  let _emailAiReplyGeneration = 0;

  const _ATTACH_RE = /\b(attach(ed|ment|ments|ing)?|enclosed|enclosing|PFA|find attached|see attached|ci-joint|en pi[eè]ce jointe|ajout[eé]|joint|jointe|anbei|im Anhang|beigef[uü]gt|添付|fichier joint)\b/i;

  function _bodyMentionsAttachment(text) {
    if (!text) return false;
    return _ATTACH_RE.test(_emailReplyOwnText(text));
  }

  let _attachWarnDlg = null;

  function _clearMissingAttachmentWarnings() {
    const dlg = _attachWarnDlg;
    _attachWarnDlg = null;
    if (dlg?.isOpen()) dlg.close(false);
  }

  // Shared dialog: Escape = Go back, focus trap, portal z, theme colours.
  function _confirmMissingAttachment() {
    _clearMissingAttachmentWarnings();
    const dlg = uiModule.styledDialog({
      id: 'email-attachment-warning', title: 'No attachments found', portal: true,
      classes: { overlay: 'modal email-attachment-warning-modal' },
      body: '<p>Your message mentions an attachment, but nothing is attached. Send anyway?</p>',
      buttons: [
        { id: 'att-warn-cancel', label: 'Go back', value: false },
        { id: 'att-warn-send', label: 'Send anyway', value: true, kind: 'primary' },
      ],
      dismissValue: false,
      focus: '#att-warn-cancel',
    });
    _attachWarnDlg = dlg;
    return dlg.done.then((ok) => !!ok);
  }

  async function _saveEmailDraftForRecovery({
    accountId, doc, to, cc, bcc, subject, body, bodyHtml, inReplyTo, references, attachments,
    timeoutMs = 18000,
  }) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const data = await apiJson(`${API_BASE}/api/email/draft`, {
        signal: controller.signal,
        fallback: 'Draft save failed',
        body: {
          to: to || '',
          cc: cc || null,
          bcc: bcc || null,
          subject: subject || '',
          body: body || '',
          body_html: bodyHtml,
          in_reply_to: inReplyTo || null,
          references: references || null,
          account_id: accountId || null,
          attachments: attachments?.length ? attachments : null,
          draft_uid: doc?._emailDraftUid || null,
          draft_folder: doc?._emailDraftFolder || null,
        },
      });
      if (!data?.success) throw new Error(data?.error || 'Draft save failed');
      if (doc) {
        doc._emailDraftUid = data.draft_uid || doc._emailDraftUid || null;
        doc._emailDraftFolder = data.draft_folder || doc._emailDraftFolder || null;
      }
      return data;
    } catch (e) {
      if (e?.name === 'AbortError') throw new Error('Saving draft timed out');
      throw e;
    } finally {
      clearTimeout(timeout);
    }
  }

  // Never throws; `saved` = mailbox draft exists. No IMAP: skip; else short budget.
  async function _saveEmailDraftBestEffort(args) {
    try {
      const accounts = await _getEmailAccountsCached();
      const account = args.accountId ? accounts.find(a => String(a.id) === String(args.accountId)) : null;
      if (account && !account.imap_host) return { saved: false, draft_uid: null, draft_folder: null };
      const data = await _saveEmailDraftForRecovery({ ...args, timeoutMs: EMAIL_RECOVERY_DRAFT_TIMEOUT_MS });
      return { saved: true, draft_uid: data?.draft_uid || null, draft_folder: data?.draft_folder || null };
    } catch (_) {
      return { saved: false, draft_uid: null, draft_folder: null };
    }
  }

  function _showEmailSendFailure(reason, { recoveryDraftSaved = false, offerSetup = false } = {}) {
    if (!uiModule) return;
    const text = String(reason || 'Could not send').replace(/\.?\s*$/, '.');
    const where = recoveryDraftSaved ? ' Draft kept in Drafts.' : ' Your message is still open.';
    if (!offerSetup) {
      uiModule.showError(text + where);
      return;
    }
    uiModule.showToast(text + where, {
      duration: 12000,
      toastClass: 'error',
      action: 'Set up mail account',
      onAction: () => {
        if (window.adminModule && typeof window.adminModule.open === 'function') window.adminModule.open('integrations');
      },
    });
  }

  export async function _sendEmail() {
    if (_emailSendInFlight) {
      if (uiModule) uiModule.showToast('Already sending');
      return;
    }
    if (uiModule) uiModule.showToast('Preparing send', { duration: 1200 });
    const sendDocId = activeDocId;
    const to = document.getElementById('doc-email-to')?.value?.trim();
    const cc = document.getElementById('doc-email-cc')?.value?.trim() || '';
    const bcc = document.getElementById('doc-email-bcc')?.value?.trim() || '';
    const subject = document.getElementById('doc-email-subject')?.value?.trim();
    const inReplyTo = document.getElementById('doc-email-in-reply-to')?.value?.trim();
    const references = document.getElementById('doc-email-references')?.value?.trim();
    const sourceUid = document.getElementById('doc-email-source-uid')?.value?.trim();
    const sourceFolder = document.getElementById('doc-email-source-folder')?.value?.trim() || 'INBOX';
    const _rich = _emailRichbodyActive();
    if (_rich) _syncEmailRichbody(_rich);
    const textarea = document.getElementById('doc-editor-textarea');
    const rawBody = (_rich ? (_rich.innerText || _rich.textContent || '') : (textarea?.value || '')).trim();
    const body = _sanitizeOutgoingEmailBody(rawBody);
    let bodyHtml = _rich ? _rich.innerHTML : null;
    if (_rich && body !== rawBody) bodyHtml = _emailBodyToHtml(body);
    const doc = docs.get(activeDocId);
    const attachments = (doc?._composeAtts || []).map(a => a.token);
    if (!to || !body) {
      if (uiModule) uiModule.showError('To and body are required');
      return;
    }
    if (inReplyTo && !_emailReplyOwnText(body)) {
      if (uiModule) uiModule.showError('Reply body is empty');
      return;
    }
    if (attachments.length === 0 && _bodyMentionsAttachment(body)) {
      const proceed = await _confirmMissingAttachment();
      if (!proceed) return;
      _clearMissingAttachmentWarnings();
    }
    const btn = Array.from(document.querySelectorAll('#doc-email-send-btn')).find((candidate) => candidate.offsetParent !== null) || document.getElementById('doc-email-send-btn');
    let sendSpinner = null;
    let origBtnHtml = '';
    let recoveryDraftSaved = Boolean(doc?._emailDraftUid);
    _emailSendInFlight = true;
    if (btn) {
      btn.disabled = true;
      origBtnHtml = btn.innerHTML;
      sendSpinner = spinnerModule.createWhirlpool(14);
      sendSpinner.element.style.cssText = 'display:inline-block;vertical-align:-2px;margin-right:6px;width:14px;height:14px;';
      btn.innerHTML = '';
      btn.appendChild(sendSpinner.element);
      btn.appendChild(document.createTextNode('Sending'));
    }
    try {
      if (uiModule) uiModule.showToast('Sending', { duration: 2200, leadingIcon: 'spinner', toastClass: 'toast-sending' });

      const activeAccountIdPromise = _resolveComposeSendAccountId();
      const activeAccountId = await activeAccountIdPromise;
      // Recovery draft best effort; never blocks SMTP. Composer stays open as copy.
      const recoveryDraft = await _saveEmailDraftBestEffort({
        accountId: activeAccountId,
        doc,
        to,
        cc,
        bcc,
        subject,
        body,
        bodyHtml,
        inReplyTo,
        references,
        attachments,
      });
      recoveryDraftSaved = recoveryDraft.saved;
      const sendRequest = fetch(`${API_BASE}/api/email/send`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          to, cc: cc || null, bcc: bcc || null, subject, body, body_html: bodyHtml,
          in_reply_to: inReplyTo || null, references: references || null,
          attachments: attachments.length > 0 ? attachments : null,
          account_id: activeAccountId,
          source_uid: sourceUid || null,
          source_folder: sourceFolder || null,
          draft_uid: recoveryDraft.draft_uid || doc?._emailDraftUid || null,
          draft_folder: recoveryDraft.draft_folder || doc?._emailDraftFolder || null,
          wait_for_delivery: true,
        }),
      });
      if (recoveryDraftSaved) {
        if (isLibraryOpen()) closeLibrary();
        if (isOpen && activeDocId === sendDocId) closePanel();
      }
      const res = await sendRequest;
      let data = null;
      try {
        data = await res.json();
      } catch (_) {
        data = { success: false, error: `Send failed (${res.status})` };
      }
      if (!res.ok && data && !data.error) data.error = `Send failed (${res.status})`;
      if (data.success) {
        _clearMissingAttachmentWarnings();
        // Refresh open email library. Lazy stand-in, no-op if never loaded.
        import('../ui/boot/lazyModules.js').then(L => L.emailLibrary.refreshEmailLibrary()).catch(() => {});
        if (uiModule) {
          uiModule.showToast('Message sent', {
            duration: 7000,
            leadingIcon: 'check',
            toastClass: 'toast-message-sent',
            action: 'View Message',
            onAction: async () => {
        import('../ui/boot/lazyModules.js').then(L => L.lazyOpen(() => L.loaded('email'), async mod => {
                const open = mod.openEmailLibrary || (mod.default && mod.default.openEmailLibrary);
                const refresh = mod.refreshEmailLibrary || (mod.default && mod.default.refreshEmailLibrary);
                if (open) open({
                  account_id: data.account_id || activeAccountId || null,
                  folder: data.sent_folder || 'Sent',
                  uid: data.sent_uid || null,
                });
                if (refresh) {
                  await new Promise(resolve => setTimeout(resolve, 0));
                  await refresh();
                }
              }, 'the email'));
            },
          });
        }
        const _contactPieces = [to, cc, bcc].join(',').split(/[,;]/).map(s => s.trim()).filter(Boolean);
        const _seenContacts = new Set();
        const _contactSaves = [];
        for (const piece of _contactPieces) {
          const match = piece.match(/^(.*?)<([^>]+)>$/);
          const email = (match ? match[2] : piece).trim();
          const name = (match ? match[1] : '').replace(/^["']|["']$/g, '').trim();
          if (!email || !/@/.test(email)) continue;
          const key = email.toLowerCase();
          if (_seenContacts.has(key)) continue;
          _seenContacts.add(key);
          _contactSaves.push(savePersonEmail(name, email));
        }
        Promise.allSettled(_contactSaves).then((done) => {
          const failed = done.filter(r => r.status === 'rejected');
          if (!failed.length) return;
          console.warn('[documents] recipients not saved as entities', failed.map(r => r.reason));
          uiModule?.showError?.(failed.length === 1 ? "Sent, but couldn't save a recipient to Entities."
            : `Sent, but couldn't save ${failed.length} recipients to Entities.`);
        });
        if (sourceUid) {
          _clearEmailLocalDraft(sourceUid, sourceFolder, inReplyTo);
          const markParams = new URLSearchParams({ folder: sourceFolder });
          if (data.account_id || activeAccountId) markParams.set('account_id', data.account_id || activeAccountId);
          apiJson(`${API_BASE}/api/email/mark-answered/${encodeURIComponent(sourceUid)}?${markParams.toString()}`, { method: 'POST' }).catch((err) => {
            console.warn('[documents] mark answered failed', err);
            uiModule?.showError?.("Sent, but couldn't mark the email as answered.");
          });
          window.dispatchEvent(new CustomEvent('email-answered', { detail: { uid: sourceUid, folder: sourceFolder, account_id: data.account_id || activeAccountId || null } }));
        }
        if (sendDocId) {
          _dropDraftDoc(sendDocId, "Sent, but couldn't remove the draft from Documents.");
          const wasActiveSentDoc = isOpen && activeDocId === sendDocId;
          docs.delete(sendDocId);
          if (wasActiveSentDoc) {
            setActiveDocId(null);
            const nextId = _visibleDocIdsForCurrentSession().find(id => docs.has(id));
            if (nextId) switchToDoc(nextId);
            else closePanel();
          } else {
            renderTabs();
          }
          _syncDocIndicator();
        }
      } else {
        _showEmailSendFailure(data.error || 'Could not send', {
          recoveryDraftSaved,
          offerSetup: data.error_code === 'no_send_account' || data.error_code === 'send_failed',
        });
      }
    } catch (e) {
      _showEmailSendFailure(`Could not send: ${e?.message || 'connection lost'}`, { recoveryDraftSaved, offerSetup: false });
    } finally {
      _emailSendInFlight = false;
      if (sendSpinner) sendSpinner.destroy();
      if (btn) {
        btn.disabled = false;
        if (origBtnHtml) btn.innerHTML = origBtnHtml;
      }
    }
  }

  export async function _saveDraft() {
    const to = document.getElementById('doc-email-to')?.value?.trim();
    const cc = document.getElementById('doc-email-cc')?.value?.trim() || '';
    const bcc = document.getElementById('doc-email-bcc')?.value?.trim() || '';
    const subject = document.getElementById('doc-email-subject')?.value?.trim();
    const inReplyTo = document.getElementById('doc-email-in-reply-to')?.value?.trim();
    const references = document.getElementById('doc-email-references')?.value?.trim();
    const _rich = _emailRichbodyActive();
    if (_rich) _syncEmailRichbody(_rich);
    const textarea = document.getElementById('doc-editor-textarea');
    const rawBody = (_rich ? (_rich.innerText || _rich.textContent || '') : (textarea?.value || '')).trim();
    const body = _sanitizeOutgoingEmailBody(rawBody);
    let bodyHtml = _rich ? _rich.innerHTML : null;
    if (_rich && body !== rawBody) bodyHtml = _emailBodyToHtml(body);
    const btn = document.getElementById('doc-email-draft-btn');
    if (btn) { btn.disabled = true; btn.textContent = 'Saving...'; }
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 18000);
    try {
      const res = await fetch(`${API_BASE}/api/email/draft`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        signal: controller.signal,
        body: JSON.stringify({
          to: to || '',
          cc: cc || null,
          bcc: bcc || null,
          subject: subject || '',
          body: body || '',
          body_html: bodyHtml,
          in_reply_to: inReplyTo || null,
          references: references || null,
          account_id: window.__outisActiveEmailAccount || null,
          attachments: (docs.get(activeDocId)?._composeAtts || []).map(a => a.token),
          draft_uid: docs.get(activeDocId)?._emailDraftUid || null,
          draft_folder: docs.get(activeDocId)?._emailDraftFolder || null,
        }),
      });
      const data = await res.json();
      if (data.success) {
        const savedDoc = docs.get(activeDocId);
        if (savedDoc) {
          savedDoc._emailDraftUid = data.draft_uid || null;
          savedDoc._emailDraftFolder = data.draft_folder || null;
        }
        if (uiModule) uiModule.showToast('Draft saved to mailbox');
      } else {
        if (uiModule) uiModule.showError(data.error || 'Failed to save draft');
      }
    } catch (e) {
      const timedOut = e && e.name === 'AbortError';
      if (uiModule) uiModule.showError(timedOut ? 'Saving draft timed out' : 'Failed to save draft');
    } finally {
      clearTimeout(timeout);
      if (btn) { btn.disabled = false; btn.textContent = 'Draft'; }
    }
  }

  export function _discardEmail() {
    if (!activeDocId) return;
    _closeWithoutDeleting(true);
  }

  function _visibleDocIdsForCurrentSession() {
    const curSession = sessionModule?.getCurrentSessionId() || '';
    const ids = [];
    for (const [id, doc] of docs) {
      if (doc.sessionId && curSession && doc.sessionId !== curSession) continue;
      ids.push(id);
    }
    return ids;
  }

  function _closeWithoutDeleting(deleteDoc = false) {
    if (!activeDocId) return;
    if (deleteDoc) _dropDraftDoc(activeDocId, "Couldn't remove the email draft from Documents.");
    saveCurrentToMap();
    if (!deleteDoc) _saveClosing();
    docs.delete(activeDocId);
    const remaining = Array.from(docs.keys());
    if (remaining.length > 0) {
      switchToDoc(remaining[0]);
    } else {
      closePanel();
    }
    renderTabs();
  }

  let _docAiReplyChoiceMenu = null;
  const _AI_REPLY_CONTEXT_STORE_PREFIX = 'outis:email-ai-reply-context:v1:';
  function _docAiReplyContextKey() {
    try {
      const sourceUid = document.getElementById('doc-email-source-uid')?.value?.trim() || '';
      const sourceFolder = document.getElementById('doc-email-source-folder')?.value?.trim() || 'INBOX';
      const inReplyTo = document.getElementById('doc-email-in-reply-to')?.value?.trim() || '';
      const to = document.getElementById('doc-email-to')?.value?.trim() || '';
      const subject = document.getElementById('doc-email-subject')?.value?.trim() || '';
      const stable = sourceUid
        ? `uid:${sourceFolder}:${sourceUid}`
        : inReplyTo
          ? `msg:${inReplyTo}`
          : activeDocId
            ? `doc:${activeDocId}`
            : `compose:${to}:${subject}`;
      return _AI_REPLY_CONTEXT_STORE_PREFIX + stable;
    } catch (_) {
      return '';
    }
  }
  function _loadDocAiReplyContext(key) {
    if (!key) return '';
    return Storage.get(key) || '';
  }
  function _saveDocAiReplyContext(key, value) {
    if (!key) return;
    const text = String(value || '');
    if (text.trim()) Storage.set(key, text);
    else Storage.remove(key);
  }
  function _clearDocAiReplyContext(key) {
    if (!key) return;
    Storage.remove(key);
  }
  function _closeDocAiReplyChoice() {
    if (_docAiReplyChoiceMenu) {
      try { dismissOrRemove(_docAiReplyChoiceMenu); } catch (_) {}
      _docAiReplyChoiceMenu = null;
    }
  }
  export function _showDocAiReplyChoice(btn) {
    _closeDocAiReplyChoice();
    if (!btn) return;
    const menu = document.createElement('div');
    menu.className = 'doc-ai-reply-choice';
    menu.style.cssText = [
      'position:fixed',
      `max-width:${Math.min(240, window.innerWidth - 2 * PLACE_MARGIN)}px`,
      'box-sizing:border-box',
      'z-index:10060',
      'display:flex',
      'gap:6px',
      'padding:6px',
      'background:var(--bg)',
      'border:1px solid var(--border)',
      'border-radius:7px',
      'box-shadow:0 8px 24px rgba(0,0,0,.28)',
    ].join(';');
    menu.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:6px;min-width:200px;">
        <textarea data-note-input rows="2" placeholder="Context (optional)" style="width:100%;box-sizing:border-box;resize:vertical;min-height:42px;font-family:inherit;font-size:var(--text-xs);padding:5px 6px;border-radius:5px;border:1px solid var(--border);background:var(--panel);color:var(--fg);"></textarea>
        <div style="display:flex;align-items:center;gap:4px;">
          <button class="memory-toolbar-btn" data-mode="ai-reply-fast" title="Draft reply" style="display:inline-flex;align-items:center;justify-content:center;gap:5px;flex:1;">
            ${svgIcon('sparkles', { size: 11, attrs: 'style="color:var(--accent);"' })}
            Submit
          </button>
        </div>
      </div>
    `;
    const noteInput = menu.querySelector('[data-note-input]');
    const contextKey = _docAiReplyContextKey();
    if (noteInput) {
      noteInput.value = _loadDocAiReplyContext(contextKey);
      noteInput.addEventListener('input', () => {
        _saveDocAiReplyContext(contextKey, noteInput.value || '');
      });
    }
    setTimeout(() => noteInput?.focus(), 0);
    menu.addEventListener('mousedown', (ev) => ev.stopPropagation());
    document.body.appendChild(menu);
    placeNear(btn, menu, { gap: 6 });
    _docAiReplyChoiceMenu = menu;
    // Outside-click + Escape via bindMenuDismiss.
    const close = bindMenuDismiss(menu, () => {
      try { menu.remove(); } catch (_) {}
      if (_docAiReplyChoiceMenu === menu) _docAiReplyChoiceMenu = null;
    });
    menu.addEventListener('click', async (ev) => {
      const choice = ev.target.closest('[data-mode]');
      if (!choice) return;
      ev.preventDefault();
      ev.stopPropagation();
      const mode = choice.getAttribute('data-mode') || 'ai-reply-fast';
      const noteHint = (noteInput?.value || '').trim();
      _saveDocAiReplyContext(contextKey, noteInput?.value || '');
      close();
      await _aiReply({ mode, noteHint, contextKey });
    });
  }

  export async function generateEmailReply(opts = {}) {
    return _aiReply(opts);
  }

  async function _aiReply(opts = {}) {
    const { mode = 'auto', noteHint = '', contextKey = '' } = (opts || {});
    const to = document.getElementById('doc-email-to')?.value?.trim() || '';
    const subject = document.getElementById('doc-email-subject')?.value?.trim() || '';
    const textarea = document.getElementById('doc-editor-textarea');
    if (!textarea) return;
    const currentBody = textarea.value || '';
    const inReplyTo = document.getElementById('doc-email-in-reply-to')?.value?.trim() || '';
    const sourceUid = document.getElementById('doc-email-source-uid')?.value?.trim() || '';
    const sourceFolder = document.getElementById('doc-email-source-folder')?.value?.trim() || 'INBOX';
    const sourceAccountId = docs.get(activeDocId)?.sourceEmailAccountId || window.__outisActiveEmailAccount || '';
    const cleanAiReplyText = (text) => {
      if (!text) return '';
      let t = String(text);
      const open = /<<<\s*(?:REPLY|SUMMARY|OUTPUT)\s*>>+/i;
      const close = /<<<\s*END\s*>>+/i;
      const m = open.exec(t);
      if (m) {
        const rest = t.slice(m.index + m[0].length);
        const c = close.exec(rest);
        t = c ? rest.slice(0, c.index) : rest;
      }
      return t
        .replace(/<<<\s*(?:REPLY|SUMMARY|OUTPUT)\s*>>+/gi, '')
        .replace(/<<<\s*END\s*>>+/gi, '')
        .replace(/<\/?\|(?:assistant|assistan|user|system|tool)\|>?|<\/\|end\|>?/gi, '')
        .trim();
    };
    const splitCurrent = _splitEmailReplyQuote(currentBody);
    const ownBody = document.createElement('template');
    ownBody.innerHTML = String(splitCurrent.body || '');
    const ownText = (ownBody.content.textContent || '').trim();
    const isReplaceableDraft = (!ownText && !ownBody.content.querySelector('img,video,audio,iframe,table')) || /^(\[AI reply draft will appear here\]|Drafting AI reply)/i.test(ownText);
    if (!isReplaceableDraft) {
      if (uiModule) uiModule.showToast('Reply already has text');
      return;
    }

    // Late AI response never overwrites typing.
    const generationId = ++_emailAiReplyGeneration;
    const generationDocId = activeDocId;
    let generationBody = currentBody;
    const generationRich = _emailRichbodyActive();
    const richDraftSnapshot = () => {
      if (!generationRich) return '';
      const clone = generationRich.cloneNode(true);
      clone.querySelectorAll('.email-reply-edit-slot').forEach(slot => {
        if (!slot.textContent.trim() && !slot.querySelector('img,video,audio,iframe,table')) slot.remove();
      });
      return clone.innerHTML;
    };
    let generationRichHtml = richDraftSnapshot();
    let manuallyEdited = false;
    const markEdited = () => { manuallyEdited = true; };
    textarea.addEventListener('input', markEdited);
    generationRich?.addEventListener('input', markEdited);
    const draftStillUnchanged = () => (
      generationId === _emailAiReplyGeneration &&
      !manuallyEdited &&
      activeDocId === generationDocId &&
      textarea.value === generationBody &&
      (!generationRich || richDraftSnapshot() === generationRichHtml)
    );

    let currentModel = '';
    let currentSessionId = '';
    try {
      currentModel = sessionModule?.getCurrentModel() || '';
      currentSessionId = sessionModule?.getCurrentSessionId() || '';
    } catch (_) {}

    const btn = document.getElementById('doc-email-ai-reply-btn');
    if (btn) { btn.disabled = true; btn.innerHTML = svgIcon('sparkles', { size: 11, attrs: 'style="vertical-align:-1px;margin-right:3px"' }) + 'Drafting...'; }
    if (uiModule) uiModule.showToast('Writing AI reply', {
      duration: 8000,
      leadingIcon: 'spinner',
      aiReplyProgress: true,
    });

    try {
      const bodyForApi = opts.originalBody || splitCurrent.quote || currentBody || (noteHint ? '(no prior email -- compose from the user instructions)' : '');
      const res = await fetch(`${API_BASE}/api/email/ai-reply`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          to: to,
          subject: subject,
          original_body: bodyForApi,
          stream: true,
          model: currentModel,
          session_id: currentSessionId,
          message_id: inReplyTo,
          uid: sourceUid,
          folder: sourceFolder,
          account_id: sourceAccountId,
          fast: mode !== 'ai-reply-full',
          user_hint: noteHint || '',
        }),
      });
      const data = await readEmailReplyResponse(res, text => {
        if (!draftStillUnchanged()) return false;
        const quote = splitCurrent.quote || '';
        _setEmailBodyText(textarea, text + (quote ? `\n\n${quote}` : ''));
        generationBody = textarea.value;
        generationRichHtml = richDraftSnapshot();
        return true;
      });
      if (!res.ok) {
        throw new Error(data.error || `AI reply service returned HTTP ${res.status}`);
      }
      if (data.success && data.reply) {
        if (!draftStillUnchanged()) {
          if (uiModule) uiModule.showToast('AI reply ready, but draft was edited', { aiReplyResult: true });
          return;
        }
        let cleanReply = cleanAiReplyText(data.reply);
        cleanReply = cleanReply.replace(/\n*On\b[\s\S]*?\bwrote:[\s\S]*$/m, '').trim();
        const quote = splitCurrent.quote || '';
        const newBody = cleanReply + (quote ? `\n\n${quote}` : '');
        if (!draftStillUnchanged()) {
          if (uiModule) uiModule.showToast('AI reply ready, but draft was edited', { aiReplyResult: true });
          return;
        }
        _setEmailBodyText(textarea, newBody);
        _clearDocAiReplyContext(contextKey || _docAiReplyContextKey());
        if (uiModule) uiModule.showToast(`AI draft inserted (${data.model_used || 'AI'})`, { aiReplyResult: true });
        return true;
      } else {
        if (draftStillUnchanged()) _setEmailBodyText(textarea, currentBody);
        const rawMsg = data.error || 'Failed to generate reply';
        const msg = /empty response/i.test(rawMsg)
          ? 'AI reply failed: AI returned empty response.'
          : rawMsg;
        if (data.error_code === 'no_model') {
          if (uiModule) uiModule.showToast(msg, noEmailModelToastOpts());
        } else if (data.retryable && uiModule) {
          uiModule.showToast(msg, { duration: 9000, action: 'Retry', onAction: () => { _aiReply(opts); } });
        } else if (uiModule) uiModule.showError(msg);
      }
    } catch (e) {
      if (draftStillUnchanged()) _setEmailBodyText(textarea, currentBody);
      if (uiModule) uiModule.showError(`AI reply failed: ${e?.message || 'Unable to reach the AI reply service'}`);
    } finally {
      textarea.removeEventListener('input', markEdited);
      generationRich?.removeEventListener('input', markEdited);
      if (btn) { btn.disabled = false; btn.innerHTML = svgIcon('sparkles', { size: 12, attrs: 'style="color:var(--accent);flex-shrink:0;position:relative;top:-1px;"' }) + '<span style="font-size:var(--text-xs);margin-left:4px;">Reply</span>'; }
    }
  }

  export async function _scheduleSend(anchorEl = null) {
    const to = document.getElementById('doc-email-to')?.value?.trim();
    const cc = document.getElementById('doc-email-cc')?.value?.trim() || '';
    const bcc = document.getElementById('doc-email-bcc')?.value?.trim() || '';
    const subject = document.getElementById('doc-email-subject')?.value?.trim();
    const inReplyTo = document.getElementById('doc-email-in-reply-to')?.value?.trim();
    const references = document.getElementById('doc-email-references')?.value?.trim();
    const _rich = _emailRichbodyActive();
    if (_rich) _syncEmailRichbody(_rich);
    const rawBody = (_rich
      ? (_rich.innerText || _rich.textContent || '')
      : (document.getElementById('doc-editor-textarea')?.value || '')
    ).trim();
    const body = _sanitizeOutgoingEmailBody(rawBody);
    const doc = docs.get(activeDocId);
    const attachments = (doc?._composeAtts || []).map(a => a.token);

    if (!to || !body) {
      if (uiModule) uiModule.showError('To and body are required');
      return;
    }
    if (inReplyTo && !_emailReplyOwnText(body)) {
      if (uiModule) uiModule.showError('Reply body is empty');
      return;
    }
    if (attachments.length === 0 && _bodyMentionsAttachment(body)) {
      const proceed = await _confirmMissingAttachment();
      if (!proceed) return;
      _clearMissingAttachmentWarnings();
    }

    const _SCHED_ICON = svgIcon('hourglass', { size: 14 });
    const dlg = smallDialog({
      id: 'sched-send-dialog', title: 'Schedule Send', icon: _SCHED_ICON, portal: true,
      className: 'schedule-send-modal',
      classes: { body: 'modal-body schedule-send-body', foot: 'modal-footer schedule-send-footer' },
      body: `
          <label class="schedule-send-label">Quick presets</label>
          <div class="schedule-send-presets">
            <button class="memory-toolbar-btn" data-preset="1h">In 1 hour</button>
            <button class="memory-toolbar-btn" data-preset="3h">In 3 hours</button>
            <button class="memory-toolbar-btn" data-preset="tomorrow">Tomorrow 09:00</button>
            <button class="memory-toolbar-btn" data-preset="monday">Monday 09:00</button>
          </div>
          <label class="schedule-send-label" for="sched-datetime">Or pick a specific time</label>
          <input type="datetime-local" id="sched-datetime" class="schedule-send-datetime" />`,
      foot: `
          <button class="memory-toolbar-btn" id="sched-cancel">Cancel</button>
          <button class="memory-toolbar-btn schedule-send-confirm" id="sched-confirm">${svgIcon('hourglass', { size: null })}Schedule</button>`,
    });
    if (dlg.closeBtn) dlg.closeBtn.id = 'sched-close';
    const overlay = dlg.box;
    const modalContent = dlg.box;
    const anchor = anchorEl || document.getElementById('doc-email-send-caret') || document.getElementById('doc-email-send-btn');
    if (modalContent && anchor) {
      modalContent.style.width = `${clamp(window.innerWidth - 2 * PLACE_MARGIN, 280, 400)}px`;
      modalContent.style.position = 'fixed';
      modalContent.style.margin = '0';
      modalContent.style.transform = 'none';
      placeNear(anchor, modalContent, { align: 'end', gap: 8 });
    }

    const dtInput = overlay.querySelector('#sched-datetime');
    dateField(dtInput);
    const now = new Date(Date.now() + 60 * 60 * 1000);
    dtInput.value = localDateTimeInput(now);

    const cleanup = () => dlg.close();
    overlay.querySelector('#sched-cancel').addEventListener('click', cleanup);

    overlay.querySelectorAll('[data-preset]').forEach(btn => {
      btn.addEventListener('click', () => {
        const preset = btn.getAttribute('data-preset');
        const d = new Date();
        if (preset === '1h') d.setHours(d.getHours() + 1);
        else if (preset === '3h') d.setHours(d.getHours() + 3);
        else if (preset === 'tomorrow') { d.setDate(d.getDate() + 1); d.setHours(9, 0, 0, 0); }
        else if (preset === 'monday') {
          const daysUntilMon = (8 - d.getDay()) % 7 || 7;
          d.setDate(d.getDate() + daysUntilMon);
          d.setHours(9, 0, 0, 0);
        }
        dtInput.value = localDateTimeInput(d);
      });
    });

    overlay.querySelector('#sched-confirm').addEventListener('click', async () => {
      const localDt = dtInput.value;
      if (!localDt) { if (uiModule) uiModule.showError('Please pick a time'); return; }
      const utcIso = new Date(localDt).toISOString();
      try {
        const activeAccountId = await _resolveComposeSendAccountId();
        const res = await fetch(`${API_BASE}/api/email/schedule`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            to, cc: cc || null, bcc: bcc || null, subject, body,
            in_reply_to: inReplyTo || null,
            references: references || null,
            attachments: attachments.length > 0 ? attachments : null,
            send_at: utcIso,
            account_id: activeAccountId,
          }),
        });
        const data = await res.json();
        if (data.success) {
          _clearMissingAttachmentWarnings();
          if (uiModule) uiModule.showToast(`Scheduled for ${fmtDateTime(localDt)}`);
          _clearCurrentEmailLocalDraft();
          cleanup();
          _closeWithoutDeleting(true);
        } else {
          if (uiModule) uiModule.showError(data.error || 'Failed to schedule');
        }
      } catch (e) {
        if (uiModule) uiModule.showError('Failed to schedule');
      }
    });
  }

  export async function _markUnreadAndClose() {
    const sourceUid = document.getElementById('doc-email-source-uid')?.value || '';
    const sourceFolder = document.getElementById('doc-email-source-folder')?.value || 'INBOX';
    if (sourceUid) {
      try {
        await fetch(`${API_BASE}/api/email/mark-unread/${sourceUid}?folder=${encodeURIComponent(sourceFolder)}`, { method: 'POST' });
      } catch (e) { console.error('Failed to mark unread:', e); }
    }
    _discardEmail();
  }

  /** "Send signed reply": flatten PDF to compose uploads; append to open draft for same thread, else new draft. Switches to it. */
  export async function _sendSignedReply(docId) {
    const doc = docs.get(docId);
    if (!doc || !doc.sourceEmailUid) return;
    if (uiModule) uiModule.showToast('Preparing signed reply…');
    let result;
    try {
      const res = await fetch(`${API_BASE}/api/document/${encodeURIComponent(docId)}/prepare-signed-reply`, {
        method: 'POST',
        credentials: 'same-origin',
      });
      result = await res.json().catch(() => ({}));
      if (!res.ok || !result.ok) {
        const msg = (result && result.error) || `HTTP ${res.status}`;
        if (uiModule) uiModule.showError(`Couldn't prepare signed reply: ${msg}`);
        return;
      }
    } catch (e) {
      console.error('prepare-signed-reply failed:', e);
      if (uiModule) uiModule.showError("Couldn't prepare signed reply");
      return;
    }

    const att = result.attachment;
    const reply = result.reply || {};
    const mid = reply.source_message_id || doc.sourceEmailMessageId || '';

    for (const [, d] of docs) {
      if (d.language === 'email' && d._draftForMessageId === mid && mid) {
        d._composeAtts = (d._composeAtts || []).concat([att]);
        await loadDocument(d.id);
        _renderComposeAttachments();
        if (uiModule) uiModule.showToast(`Added "${att.filename}" to the reply draft`);
        return;
      }
    }

    const headerLines = [
      `To: ${reply.to || ''}`,
      `Subject: ${reply.subject || ''}`,
      reply.in_reply_to ? `In-Reply-To: ${reply.in_reply_to}` : null,
      reply.references ? `References: ${reply.references}` : null,
      reply.source_uid ? `X-Source-UID: ${reply.source_uid}` : null,
      reply.source_folder ? `X-Source-Folder: ${reply.source_folder}` : null,
    ].filter(Boolean);
    const content = headerLines.join('\n') + '\n---\n\nHi' + (reply.to_name ? ' ' + reply.to_name.split(/\s+/)[0] : '') + ',\n\nPlease find the signed copy attached.\n\nBest,\n';

    let draftId = null;
    try {
      let sessionId = doc.sessionId
        || _lastSessionId
        || (sessionModule && sessionModule.getCurrentSessionId());
      if (!sessionId) {
        try { sessionId = await _autoCreateSession(); } catch (_) {}
      }
      const cRes = await fetch(`${API_BASE}/api/document`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({
          session_id: sessionId,
          title: reply.subject || 'Signed reply',
          language: 'email',
          content,
        }),
      });
      const created = await cRes.json();
      draftId = created && (created.id || created.doc_id);
      if (!draftId) throw new Error('No draft id returned');
    } catch (e) {
      console.error('Failed to create draft doc:', e);
      if (uiModule) uiModule.showError("Couldn't create reply draft");
      return;
    }

    addDocToTabs({
      id: draftId,
      title: reply.subject || 'Signed reply',
      language: 'email',
      current_content: content,
      version_count: 1,
    }, doc.sessionId);
    const draft = docs.get(draftId);
    if (draft) {
      draft._composeAtts = [att];
      draft._draftForMessageId = mid;
      if (reply.account_id) draft._draftAccountId = reply.account_id;
    }

    await loadDocument(draftId);
    _renderComposeAttachments();
    if (uiModule) uiModule.showToast(`Reply draft ready — "${att.filename}" attached`);
  }
