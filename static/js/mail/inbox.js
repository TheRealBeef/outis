/** Email reply/compose drafts, unread dot, Email window opener. */

import spinnerModule from '../ui/widgets/spinner.js';
import sessionModule from '../chat/sessions.js';
import { emailLibrary } from '../ui/boot/lazyModules.js';
const initEmailLibrary = (config) => emailLibrary.initEmailLibrary(config);
const openEmailLibrary = (opts) => {
  const r = emailLibrary.openEmailLibrary(opts);
  if (r && typeof r.catch === 'function') r.catch(() => {});
  return r;
};
const isLibOpen = () => emailLibrary.isOpen();
const prewarmEmailLibrary = (opts) => emailLibrary.prewarmEmailLibrary(opts);
const prewarmUnreadEmails = (opts) => emailLibrary.prewarmUnreadEmails(opts);
import * as Modals from '../ui/window/modalManager.js';
import { dockBesideDocument } from '../ui/window/modalSnap.js';
import { buildReplyAllCc, extractEmail } from './replyRecipients.js';
import { emailApiUrl, sharedGetJson, unreadPollDue } from './shared.js';
import tabs from '../ui/boot/tabs.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { apiJson } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { registerOpener } from '../ui/window/registry.js';
import { setWindowBadge } from '../ui/window/windowBadges.js';
import { clamp } from '../ui/widgets/placement.js';

const UNREAD_POLL_MS = 60000;
let _lastUnreadPoll = 0;

const API_BASE = window.location.origin;

const _replySeparator = '---------- Previous message ----------';

function _splitEmailAddresses(raw) {
  return (typeof raw === 'string' ? raw : '')
    .split(',')
    .map((x) => x.trim())
    .filter(Boolean);
}

function _isMyEmailAddress(addr, myAddresses) {
  const email = extractEmail(addr);
  if (!email) return false;
  return new Set((myAddresses || []).map(a => String(a || '').trim().toLowerCase()).filter(Boolean)).has(email);
}

function _withoutMyAddresses(raw, myAddresses) {
  return _splitEmailAddresses(raw).filter(addr => !_isMyEmailAddress(addr, myAddresses));
}


function _cleanAiReplyText(text) {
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
}

const _currentFolder = 'INBOX';
let _docModule = null;
let _openEmailRequestSeq = 0;

export function init(documentModule) {
  _docModule = documentModule;
  _bindEvents();
  initEmailLibrary({
    documentModule,
    onEmailClick: async (opts) => {
      // Reply/Compose: desktop docks email beside draft; mobile minimizes. Never closeEmailLibrary() here:
      // destroys state.
      try {
        if (Modals.isRegistered('email-lib-modal')) {
          const emailModal = document.getElementById('email-lib-modal');
          if (window.innerWidth > 768 && emailModal && !emailModal.classList.contains('hidden')) {
            dockBesideDocument(emailModal);
          }
        }
      } catch (_) {}
      if (opts.compose) { _composeNew(); return; }
      if (opts.email) {
        return await _openEmail(opts.email, null, opts.emailData, opts.mode || 'reply', opts.noteHint || '', '', opts.mailboxContext || null);
      }
      return false;
    },
  });
  prewarmEmailLibrary({ delay: 1800 });
  _watchDocOpenToReDockEmail();
}

function _bringEmailReplyDraftToFrontOnMobile() {
  if (window.innerWidth > 768) return;
  document.body.classList.remove('email-front');
  document.querySelectorAll('#email-lib-modal, .modal[id^="email-reader-"]').forEach(modal => {
    modal.classList.remove('modal-left-docked', 'modal-right-docked');
    modal.style.removeProperty('z-index');
  });
  const docPane = document.getElementById('doc-editor-pane');
  if (docPane) docPane.style.setProperty('z-index', '10010', 'important');
}

function _focusMobileReplyBody() {
  if (window.innerWidth > 768 || !_docModule?.focusEmailReplyBody) return;
  requestAnimationFrame(() => requestAnimationFrame(() => {
    _docModule.focusEmailReplyBody();
  }));
}

let _docOpenObs = null;
function _watchDocOpenToReDockEmail() {
  if (_docOpenObs) return;
  if (typeof MutationObserver === 'undefined') return;
  let last = document.body.classList.contains('doc-view');
  _docOpenObs = new MutationObserver(() => {
    const cur = document.body.classList.contains('doc-view');
    if (cur && !last) {
      if (window.innerWidth > 768) {
        const emailModal = document.getElementById('email-lib-modal');
        requestAnimationFrame(() => requestAnimationFrame(() => {
          if (emailModal && !emailModal.classList.contains('hidden')) {
            try { dockBesideDocument(emailModal); } catch (_) {}
          }
          document.querySelectorAll('.modal[id^="email-reader-"]').forEach(m => {
            if (m.classList.contains('hidden')) return;
            try { dockBesideDocument(m); } catch (_) {}
          });
        }));
      }
    }
    last = cur;
  });
  _docOpenObs.observe(document.body, { attributes: true, attributeFilter: ['class'] });
}

function _openEmailWindow() {
  openEmailLibrary();
  markInboxAsSeen();
}

function _bindEvents() {
  registerOpener('email', _openEmailWindow);
  setTimeout(_refreshUnreadCount, 8000);
  setInterval(() => {
    if (unreadPollDue({ hidden: document.hidden, leader: tabs.isLeader() })) _refreshUnreadCount();
  }, UNREAD_POLL_MS);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && Date.now() - _lastUnreadPoll > UNREAD_POLL_MS) _refreshUnreadCount();
  });
  const _recheckMail = () => {
    _mailConfigured = null;
    _checkMailConfigured().then(ok => {
      if (ok) _refreshUnreadCount();
    });
  };
  window.addEventListener('outis-integrations-changed', _recheckMail);
  window.addEventListener('outis:email-accounts-changed', _recheckMail);
  window.addEventListener('focus', () => { if (_mailConfigured === false) _recheckMail(); });

  _maybeOpenFromHash();
  window.addEventListener('hashchange', _maybeOpenFromHash);
}

function _maybeOpenFromHash() {
  const h = window.location.hash || '';
  if (h === '#email=__scheduled__') {
    try { openEmailLibrary({ folder: '__scheduled__' }); } catch (e) { console.error(e); }
    try { history.replaceState(null, '', window.location.pathname + window.location.search); } catch (_) {}
    return;
  }
  const m = h.match(/^#email=([^:]+):(\d+)/);
  if (!m) return;
  const folder = decodeURIComponent(m[1]);
  const uid = m[2];
  try { openEmailLibrary({ folder, uid }); } catch (e) { console.error(e); }
  try { history.replaceState(null, '', window.location.pathname + window.location.search); } catch (_) {}
}

let _mailConfigured = null;

async function _checkMailConfigured() {
  try {
    const d = await apiJson(`${API_BASE}/api/email/accounts`);
    _mailConfigured = typeof d.configured === 'boolean'
      ? d.configured
      : (d.accounts || []).some(a => a && a.enabled !== false);
  } catch (_) { /* unknown: retry */ }
  if (_mailConfigured !== true) _setNewMail(false);
  return _mailConfigured === true;
}

function _setNewMail(on) {
  setWindowBadge('email', on ? { dot: 'new', title: 'New mail' } : null, 'unread');
}

async function _refreshUnreadCount() {
  _lastUnreadPoll = Date.now();
  if (_mailConfigured === false) { _setNewMail(false); return; }
  if (_mailConfigured === null && !(await _checkMailConfigured())) return;
  try {
    const [data, urgRes] = await Promise.all([
      sharedGetJson(emailApiUrl('/api/email/unread-state', { folder: 'INBOX' })).catch(() => null),
      fetch(`${API_BASE}/api/email/urgency-state`, { credentials: 'same-origin' }).catch(() => null),
    ]);
    if (!data) return;

    const unreadCount = Number(data.unread_count || 0);
    if (unreadCount <= 0) { _setNewMail(false); return; }

    const lastSeen = parseInt(Storage.get('outis-email-last-seen-uid') || '0', 10);
    const maxUid = parseInt(data.max_uid || '0', 10) || 0;

    const hasNewUnread = maxUid > lastSeen;
    _setNewMail(hasNewUnread);
    if (hasNewUnread && !isLibOpen()) {
      prewarmUnreadEmails({ limit: clamp(unreadCount, 1, 10), maxUid }).catch(() => {});
    }

    if (hasNewUnread && urgRes && urgRes.ok) {
      try { window._emailUrgencyState = await urgRes.json(); } catch (_) {}
    }
  } catch (e) {
    _setNewMail(false);
  }
}

export function markInboxAsSeen() {
  if (_mailConfigured === false) return;
  if (!window.__outisActiveEmailAccount) {
    let done = false;
    const go = () => {
      if (done) return;
      done = true;
      window.removeEventListener('outis:email-active-account', go);
      _markInboxAsSeenNow();
    };
    window.addEventListener('outis:email-active-account', go);
    setTimeout(go, 5000);
    return;
  }
  _markInboxAsSeenNow();
}

function _markInboxAsSeenNow() {
  try {
    sharedGetJson(emailApiUrl('/api/email/unread-state', { folder: 'INBOX' }))
      .then(data => {
        const maxUid = parseInt(data.max_uid || '0', 10) || 0;
        if (maxUid > 0) {
          Storage.set('outis-email-last-seen-uid', String(maxUid));
        }
        _setNewMail(false);
      })
      .catch(() => {});
  } catch (e) {}
}

export function sortedFolders(folders) {
  const roleOf = (folder) => {
    const f = String(folder || '').toLowerCase();
    if (f === 'inbox') return 'inbox';
    if (f.includes('sent')) return 'sent';
    if (f.includes('starred') || f.includes('flagged')) return 'starred';
    if (f.includes('draft')) return 'drafts';
    if (f.includes('all mail') || f.includes('archive')) return 'archive';
    if (f.includes('spam') || f.includes('junk')) return 'junk';
    if (f.includes('trash') || f.includes('bin') || f.includes('deleted')) return 'trash';
    return '';
  };
  const roleOrder = ['inbox', 'sent', 'starred', 'archive', 'junk', 'trash', 'drafts'];
  const found = new Map();
  const others = [];
  for (const f of folders) {
    const role = roleOf(f);
    if (role) {
      if (!found.has(role)) found.set(role, f);
    } else {
      others.push(f);
    }
  }
  return { priority: roleOrder.map(role => found.get(role)).filter(Boolean), others };
}

export function folderDisplayName(folder) {
  const raw = String(folder || '');
  const f = raw.toLowerCase();
  if (f === 'inbox') return 'INBOX';
  if (f.includes('all mail')) return 'Archive / All Mail';
  if (f.includes('archive')) return 'Archive';
  if (f.includes('spam')) return 'Spam';
  if (f.includes('junk')) return 'Junk';
  if (f.includes('trash') || f.includes('bin') || f.includes('deleted')) return 'Trash';
  if (f.includes('sent')) return 'Sent';
  if (f.includes('starred') || f.includes('flagged')) return 'Starred';
  if (f.includes('draft')) return 'Drafts';
  return raw;
}

async function _openEmail(em, itemEl, preloadedData = null, mode = 'reply', noteHint = '', prefilledBody = '', mailboxContext = null) {
  const openRequestSeq = ++_openEmailRequestSeq;
  const folderAtStart = mailboxContext?.messageFolder || _currentFolder;
  const accountAtStart = mailboxContext?.accountId ?? (window.__outisActiveEmailAccount || '');
  const accountQueryAtStart = accountAtStart ? `&account_id=${encodeURIComponent(accountAtStart)}` : '';
  const mailboxContextIsCurrent = typeof mailboxContext?.isCurrent === 'function'
    ? mailboxContext.isCurrent
    : () => (
        folderAtStart === _currentFolder &&
        accountAtStart === (window.__outisActiveEmailAccount || '')
      );
  const isCurrentOpen = () => (
    openRequestSeq === _openEmailRequestSeq &&
    mailboxContextIsCurrent()
  );
  const aiReplyMode = mode === 'ai-reply-fast' ? 'fast' : '';
  const wantsAiReply = mode === 'ai-reply' || !!aiReplyMode;
  let aiSuggestedBody = (typeof prefilledBody === 'string' && prefilledBody.trim()) ? prefilledBody.trim() : null;
  if (wantsAiReply) {
    mode = 'reply-all';
  }
  let spinner = null;
  if (itemEl) {
    const sp = spinnerModule.createWhirlpool(16);
    spinner = sp;
    sp.element.style.cssText = 'margin:0;flex-shrink:0;';
    const menuWrap = itemEl.querySelector('.email-menu-wrap');
    if (menuWrap) menuWrap.style.display = 'none';
    itemEl.appendChild(sp.element);
  }

  try {
    let data = preloadedData;
    if (!data) {
      const fullQS = mode === 'forward' ? '&full=1' : '';
      const res = await fetch(`${API_BASE}/api/email/read/${em.uid}?folder=${encodeURIComponent(folderAtStart)}${accountQueryAtStart}&mark_seen=true${fullQS}`);
      data = await res.json();
    }
    if (!isCurrentOpen()) return;
    if (data.error) {
      console.error('Failed to read email:', data.error);
      import('../ui/widgets/ui.js?v=20261027b9').then(m => m.showError && m.showError('Could not load email: ' + data.error)).catch(() => {});
      return;
    }
    // partial read result must not blank To/Subject
    const _fallback = (primary, fallback) => {
      const p = primary == null ? '' : String(primary).trim();
      if (p) return primary;
      return fallback == null ? '' : fallback;
    };
    data = {
      ...em,
      ...data,
      uid: data.uid || em.uid,
      subject: _fallback(data.subject, em.subject),
      from_name: _fallback(data.from_name, em.from_name || em.from_address),
      from_address: _fallback(data.from_address, em.from_address),
      to: _fallback(data.to, em.to),
      cc: _fallback(data.cc, em.cc),
      date: _fallback(data.date, em.date),
      message_id: _fallback(data.message_id, em.message_id),
    };
    if (/draft/i.test(String(folderAtStart || '')) && _docModule?.openEmailDraft) {
      await _docModule.openEmailDraft(data);
      return;
    }
    if (wantsAiReply && _docModule?.generateEmailReply) {
      const opened = await _openEmail(em, itemEl, data, 'reply-all', '', '', mailboxContext);
      if (!opened) return false;
      return await _docModule.generateEmailReply({ mode: 'ai-reply-fast', noteHint, originalBody: data.body }) === true;
    }
    if (wantsAiReply) {
      const activeReplyAccount = data.account_id || em.account_id || accountAtStart;
      if (data.cached_ai_reply && !noteHint && !activeReplyAccount) {
        aiSuggestedBody = _cleanAiReplyText(data.cached_ai_reply);
      } else {
      import('../ui/widgets/ui.js?v=20261027b9').then(m => m.showToast && m.showToast('Writing AI reply', {
        duration: 8000,
        leadingIcon: 'spinner',
        aiReplyProgress: true,
      })).catch(() => {});
        try {
          let currentModel = '';
          let currentSessionId = '';
          try {
            currentModel = sessionModule?.getCurrentModel() || '';
            currentSessionId = sessionModule?.getCurrentSessionId() || '';
          } catch (_) {}
          const result = await apiJson(`${API_BASE}/api/email/ai-reply`, {
            fallback: 'AI reply service failed',
            body: {
              to: data.from_address,
              subject: `Re: ${data.subject}`,
              original_body: data.body,
              model: currentModel,
              session_id: currentSessionId,
              message_id: data.message_id || '',
              uid: String(em.uid || ''),
              folder: folderAtStart,
              account_id: activeReplyAccount,
              fast: aiReplyMode === 'fast',
              user_hint: (noteHint || '').trim() || undefined,
            },
          });
          if (!isCurrentOpen()) return;
          if (result.success && result.reply) {
            aiSuggestedBody = _cleanAiReplyText(result.reply);
          } else {
            const _rawMsg = result.error || 'AI reply could not be generated';
            const _msg = /empty response/i.test(_rawMsg)
              ? 'AI returned empty response.'
              : _rawMsg;
            console.error('AI reply generation failed:', _msg);
            import('../ui/widgets/ui.js?v=20261027b9').then(m => m.showError && m.showError('AI reply failed: ' + _msg)).catch(() => {});
            return;
          }
        } catch (e) {
          if (!isCurrentOpen()) return;
          console.error('AI reply generation failed:', e);
          import('../ui/widgets/ui.js?v=20261027b9').then(m => m.showError && m.showError('AI reply failed: ' + (e.message || e))).catch(() => {});
          return;
        }
      }
    }

    if (!isCurrentOpen()) return;
    const markedSeen = !data.mark_seen_failed;
    em.is_read = markedSeen;
    if (itemEl) itemEl.classList.toggle('email-unread', !markedSeen);

    const myAddresses = (Array.isArray(window._myEmailAddresses) && window._myEmailAddresses.length)
      ? window._myEmailAddresses
      : (window._myEmailAddress ? [window._myEmailAddress] : []);

    const fromIsMe = _isMyEmailAddress(data.from_address, myAddresses);
    const originalToWithoutMe = _withoutMyAddresses(data.to, myAddresses);
    const originalCcWithoutMe = _withoutMyAddresses(data.cc, myAddresses);

    let toAddress = fromIsMe
      ? (originalToWithoutMe.join(', ') || originalCcWithoutMe[0] || data.from_address)
      : data.from_address;
    let ccAddresses = '';
    let subjectPrefix = 'Re: ';

    if (mode === 'reply-all') {
      if (fromIsMe) {
        toAddress = originalToWithoutMe.join(', ') || originalCcWithoutMe[0] || data.from_address;
        ccAddresses = originalCcWithoutMe.filter(addr => !originalToWithoutMe.some(t => extractEmail(t) === extractEmail(addr))).join(', ');
      } else {
        ccAddresses = buildReplyAllCc(data, myAddresses);
      }
    } else if (mode === 'forward') {
      toAddress = '';
      subjectPrefix = 'Fwd: ';
    }

    let _baseSubject = (data.subject || '').trim();
    if (subjectPrefix === 'Re: ' && /^re\s*:/i.test(_baseSubject)) subjectPrefix = '';
    else if (subjectPrefix === 'Fwd: ' && /^fwd?\s*:/i.test(_baseSubject)) subjectPrefix = '';
    if (mode !== 'forward' && !String(toAddress || '').trim()) {
      throw new Error('Cannot create reply: sender address is missing from this email.');
    }
    let content = `To: ${toAddress}\nSubject: ${subjectPrefix}${_baseSubject}`;
    if (ccAddresses) content += `\nCc: ${ccAddresses}`;
    if (mode !== 'forward' && data.message_id) content += `\nIn-Reply-To: ${data.message_id}`;
    if (mode !== 'forward' && data.message_id) content += `\nReferences: ${data.references ? data.references + ' ' + data.message_id : data.message_id}`;
    content += `\nX-Source-UID: ${em.uid}`;
    content += `\nX-Source-Folder: ${folderAtStart}`;
    const forwardedAttachments = mode === 'forward'
      ? (data.attachments || []).filter(a => {
          const name = String(a?.filename || '').toLowerCase();
          const size = Number(a?.size) || 0;
          if (!/\.(png|jpe?g|gif|bmp|svg|webp)$/i.test(name)) return true;
          if (/^image\d{3,}\.(png|jpe?g|gif)$/i.test(name)) return false;
          if (/^(signature|logo|sig|footer|banner)[-_\d]*\.(png|jpe?g|gif|svg)$/i.test(name)) return false;
          return !(size > 0 && size < 30 * 1024);
        })
      : [];
    if (forwardedAttachments.length > 0) {
      const attStr = forwardedAttachments.map(a => `${a.index}:${a.filename}:${a.size}`).join('|');
      content += `\nX-Attachments: ${attStr}`;
      content += `\nX-Forward-Attachments: 1`;
    }
    content += '\n---\n';

    let niceDate = data.date || '';
    try {
      if (data.date) {
        const d = new Date(data.date);
        if (!isNaN(d.getTime())) {
          niceDate = fmtDateTime(d, { weekday: 'short' });
        }
      }
    } catch (_) {}

    let _origBody = (typeof data.body === 'string' && data.body.length) ? data.body : '';
    if (!_origBody && typeof data.body_html === 'string' && data.body_html) {
      _origBody = data.body_html
        .replace(/<style[\s\S]*?<\/style>/gi, '')
        .replace(/<script[\s\S]*?<\/script>/gi, '')
        .replace(/<br\s*\/?>/gi, '\n')
        .replace(/<\/p>/gi, '\n\n')
        .replace(/<[^>]+>/g, '')
        .replace(/&nbsp;/g, ' ')
        .replace(/&amp;/g, '&')
        .replace(/&lt;/g, '<')
        .replace(/&gt;/g, '>')
        .replace(/&quot;/g, '"')
        .replace(/\n{3,}/g, '\n\n')
        .trim();
    }

    if (mode === 'forward') {
      content += `\n\n---------- Forwarded message ----------\n`;
      content += `From: ${data.from_name} <${data.from_address}>\n`;
      content += `Date: ${niceDate}\n`;
      content += `Subject: ${data.subject}\n`;
      if (data.to) content += `To: ${data.to}\n`;
      content += `\n${_origBody}`;
    } else {
      const quotedBody = _origBody.split('\n').map(l => '> ' + l).join('\n');
      // ── AI body; header already ends "---\n" ────────────────────────
      if (aiSuggestedBody) {
        content += `${aiSuggestedBody}\n\n`;
      } else {
        content += '<p><br></p><p><br></p>\n';
      }
      content += `${_replySeparator}\nOn ${niceDate}, ${data.from_name} <${data.from_address}> wrote:\n${quotedBody}`;
    }

    let replyDraftOpened = false;
    if (_docModule) {
      const reuseExisting = mode !== 'forward' && !!aiSuggestedBody;
      const existingDocId = (reuseExisting && _docModule.findEmailDocId)
        ? _docModule.findEmailDocId(em.uid, folderAtStart)
        : null;
      if (existingDocId) {
        if (!_docModule.isPanelOpen()) _docModule.openPanel();
        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
        if (!isCurrentOpen()) return;
        await _docModule.loadDocument(existingDocId);
        if (!isCurrentOpen()) return;
        if (typeof _docModule.ensureEmailDraftEnvelope === 'function') {
          await _docModule.ensureEmailDraftEnvelope(existingDocId, content);
          if (!isCurrentOpen()) return;
        }
        if (aiSuggestedBody && typeof _docModule.replaceEmailReplyBody === 'function') {
          await _docModule.replaceEmailReplyBody(existingDocId, aiSuggestedBody, { force: false });
          if (!isCurrentOpen()) return;
        }
        _bringEmailReplyDraftToFrontOnMobile();
        if (mode !== 'forward') _focusMobileReplyBody();
        replyDraftOpened = true;
      } else {
        if (!isCurrentOpen()) return;
        let activeSid = sessionModule?.getCurrentSessionId?.() || '';
        if (!activeSid) {
          activeSid = await _createEmailChat(data);
        }
        if (!isCurrentOpen()) return;
        if (!activeSid) {
          console.error('reply: could not obtain a session_id');
          import('../ui/widgets/ui.js?v=20261027b9').then(m => m.showError && m.showError('Could not start a reply chat.')).catch(() => {});
          return;
        }

        const createReplyDoc = (sessionId) => fetch(`${API_BASE}/api/document`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            session_id: sessionId,
            title: data.subject,
            content: content,
            language: 'email',
          }),
        });
        let docRes = await createReplyDoc(activeSid);
        if (!isCurrentOpen()) return;
        if (docRes.status === 404) {
          console.warn('[reply-debug] draft session rejected; retrying in a fresh email chat', activeSid);
          if (!isCurrentOpen()) return;
          activeSid = await _createEmailChat(data, { forceNew: true });
          if (!isCurrentOpen()) return;
          if (activeSid) {
            docRes = await createReplyDoc(activeSid);
            if (!isCurrentOpen()) return;
          }
        }
        if (!docRes.ok) {
          const errText = await docRes.text();
          if (!isCurrentOpen()) return;
          console.error('[reply-debug] POST /api/document failed', docRes.status, errText);
          import('../ui/widgets/ui.js?v=20261027b9').then(m => m.showError && m.showError('Failed to create reply draft (' + docRes.status + ')')).catch(() => {});
          return;
        }
        const doc = await docRes.json();
        if (!isCurrentOpen()) return;
        if (doc.id) {
          const wasOpen = _docModule.isPanelOpen();
          if (!wasOpen) _docModule.openPanel();
          await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
          if (!isCurrentOpen()) return;
          // use POST doc dict: avoids GET 404 race
          if (_docModule.injectFreshDoc) {
            await _docModule.injectFreshDoc(doc);
            if (!isCurrentOpen()) return;
          } else {
            await _docModule.loadDocument(doc.id);
            if (!isCurrentOpen()) return;
          }
          _bringEmailReplyDraftToFrontOnMobile();
          if (mode !== 'forward') _focusMobileReplyBody();
          replyDraftOpened = true;
        }
      }
    }
    return replyDraftOpened;
  } catch (e) {
    if (!isCurrentOpen()) return;
    console.error('Failed to open email:', e);
    const msg = e && e.message ? e.message : String(e);
    import('../ui/widgets/ui.js?v=20261027b9').then(m => m.showError && m.showError('Reply failed: ' + msg)).catch(() => {});
  } finally {
    if (spinner) { spinner.destroy(); spinner.element.remove(); }
    if (itemEl) {
      const menuWrap = itemEl.querySelector('.email-menu-wrap');
      if (menuWrap) menuWrap.style.display = '';
    }
  }
}

async function _createEmailChat(emailData, opts = {}) {
  const subject = String(emailData?.subject || 'New Email').trim() || 'New Email';
  const title = subject === 'New Email' ? 'New Email' : `Email: ${subject.slice(0, 60)}`;
  const forceNew = !!opts.forceNew;
  try {
    const currentSid = sessionModule.getCurrentSessionId?.() || '';
    const current = sessionModule.getSessions?.().find(s => s.id === currentSid);
    const currentIsBlank = !!current
      && !current.archived
      && !current.has_documents
      && !current.has_images
      && Number(current.message_count || 0) === 0
      && current.folder !== 'Automations';
    if (!forceNew && currentIsBlank) {
      const meta = document.getElementById('current-meta');
      if (meta) meta.textContent = title;
      return current.id;
    }
    let url = current?.endpoint_url || '';
    let model = current?.model || '';
    let endpointId = current?.endpoint_id || '';
    if (!url || !model) {
      try {
        const dc = await apiJson(`${API_BASE}/api/default-chat`).catch(() => ({}));
        url = dc.endpoint_url || '';
        model = dc.model || '';
        endpointId = dc.endpoint_id || '';
      } catch (_) {}
    }

    const fd = new FormData();
    fd.append('name', title);
    fd.append('skip_validation', 'true');
    if (url) fd.append('endpoint_url', url);
    if (model) fd.append('model', model);
    if (endpointId) fd.append('endpoint_id', endpointId);
    const res = await fetch(`${API_BASE}/api/session`, { method: 'POST', body: fd, credentials: 'same-origin' });
    if (!res.ok) {
      console.error('email chat create failed', res.status, await res.text().catch(() => ''));
      return '';
    }
    const payload = await res.json().catch(() => ({}));
    const sid = payload?.id || '';
    if (!sid) return '';
    if (sessionModule?.loadSessions) await sessionModule.loadSessions();
    if (sessionModule?.selectSession) await sessionModule.selectSession(sid);
    const meta = document.getElementById('current-meta');
    if (meta) meta.textContent = title;
    return sid;
  } catch (e) {
    console.error('Failed to create email chat:', e);
    return '';
  }
}

const _BLANK_DRAFT_RE = /^(?:[A-Za-z-]+:[ \t]*\n)*---\s*$/;
async function _blankComposeChat() {
  const list = sessionModule.getSessions?.() || [];
  const cands = list.filter(s => s.name === 'New Email' && !s.archived && Number(s.message_count || 0) === 0);
  for (const s of cands.slice(0, 5)) {
    try {
      const r = await fetch(`${API_BASE}/api/documents/${s.id}`, { credentials: 'same-origin', cache: 'no-store' });
      if (!r.ok) continue;
      const docs = (await r.json()).filter(d => d.is_active);
      const blank = docs.filter(d => _BLANK_DRAFT_RE.test(String(d.current_content ?? d.content ?? '').trim()));
      if (docs.length === blank.length) return { sid: s.id, doc: blank[0] || null };
    } catch (_) {}
  }
  return null;
}

async function _composeNew() {
  if (!_docModule) return;
  try {
    const reuse = await _blankComposeChat();
    let sid = reuse?.sid || '';
    if (sid) {
      _docModule.prepareDocumentOpen?.(sid);
      if (sessionModule.getCurrentSessionId?.() !== sid) await sessionModule.selectSession?.(sid);
      if (reuse.doc) {
        if (_docModule.injectFreshDoc) _docModule.injectFreshDoc(reuse.doc);
        else _docModule.loadDocument(reuse.doc.id);
        return;
      }
    } else {
      sid = await _createEmailChat({ subject: 'New Email' });
    }
    if (!sid) {
      console.error('compose: could not obtain a session_id');
      import('../ui/widgets/ui.js?v=20261027b9').then(m => m.showError && m.showError('Could not start a new email (no chat).')).catch(() => {});
      return;
    }
    _docModule.prepareDocumentOpen?.(sid);
    const createComposeDoc = (sessionId) => fetch(`${API_BASE}/api/document`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        session_id: sessionId,
        title: 'New Email',
        content: 'To: \nSubject: \n---\n',
        language: 'email',
      }),
    });
    let res = await createComposeDoc(sid);
    if (res.status === 404) {
      console.warn('[compose-debug] draft chat rejected; retrying in a fresh email chat', sid);
      sid = await _createEmailChat({ subject: 'New Email' }, { forceNew: true });
      if (sid) { _docModule.prepareDocumentOpen?.(sid); res = await createComposeDoc(sid); }
    }
    if (!res.ok) {
      console.error('compose POST failed', res.status, await res.text().catch(() => ''));
      import('../ui/widgets/ui.js?v=20261027b9').then(m => m.showError && m.showError('Failed to create new email (' + res.status + ')')).catch(() => {});
      return;
    }
    const doc = await res.json();
    if (doc.id) {
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      // POST doc dict: avoids GET 404 race
      if (_docModule.injectFreshDoc) {
        _docModule.injectFreshDoc(doc);
      } else {
        _docModule.loadDocument(doc.id);
      }
    }
  } catch (e) {
    console.error('Failed to create email:', e);
  }
}

