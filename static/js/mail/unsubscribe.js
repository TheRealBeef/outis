import spinnerModule from '../ui/widgets/spinner.js';
import { emailApiUrl } from './shared.js';
import { showToast, styledConfirm } from '../ui/widgets/ui.js?v=20261027b9';
import { smallDialog } from '../ui/window/shell.js';
import { showUndoToast } from '../data/housekeepingRuns.js';
import { state } from './state.js';
import { _esc } from './utils.js';
import { _libCacheWriteBack, _renderGrid, refreshEmailLibrary } from './index.js';
import { icon } from '../ui/widgets/icons.js';
import Storage from '../ui/boot/storage.js';
import { safeUrl, WEB } from '../ui/widgets/safeUrl.js';
import { throwIfNotOk } from '../ui/boot/http.js';

function _unsubscribeMethodLabel(method) {
  if (!method) return 'No unsubscribe method';
  if (method.kind === 'mailto') return 'Request Unsubscribe';
  if (method.kind === 'url') return 'Link Unsubscribe';
  return method.target || method.kind || 'Unsubscribe';
}

function _unsubscribeFolderLabel(folder) {
  const value = String(folder || 'INBOX').trim();
  return value.toUpperCase() === 'INBOX' ? 'Inbox' : value;
}

function _setUnsubButtonBusy(btn, label) {
  if (!btn) return null;
  const previous = btn.innerHTML;
  const previousDisplay = btn.style.display;
  const previousAlignItems = btn.style.alignItems;
  const previousJustifyContent = btn.style.justifyContent;
  const previousGap = btn.style.gap;
  const previousWhiteSpace = btn.style.whiteSpace;
  btn.disabled = true;
  btn.style.display = 'inline-flex';
  btn.style.alignItems = 'center';
  btn.style.justifyContent = 'center';
  btn.style.gap = '5px';
  btn.style.whiteSpace = 'nowrap';
  btn.innerHTML = '';
  const sp = spinnerModule.createWhirlpool(14);
  sp.element.style.position = 'relative';
  sp.element.style.top = '-2px';
  sp.element.style.flexShrink = '0';
  sp.element.style.margin = '0';
  sp.element.style.display = 'inline-flex';
  btn.appendChild(sp.element);
  const text = document.createElement('span');
  text.textContent = label || 'Working';
  text.className = 'email-unsub-busy-label';
  text.style.whiteSpace = 'nowrap';
  text.style.display = 'inline-block';
  btn.appendChild(text);
  const restore = () => {
    btn.disabled = false;
    btn.innerHTML = previous;
    btn.style.display = previousDisplay;
    btn.style.alignItems = previousAlignItems;
    btn.style.justifyContent = previousJustifyContent;
    btn.style.gap = previousGap;
    btn.style.whiteSpace = previousWhiteSpace;
  };
  restore.setLabel = (next) => { text.textContent = next || label || 'Working'; };
  return restore;
}

const _UNSUB_EMAIL_ICON = icon('mail', { size: 11, cls: 'email-unsub-accent-icon' });
const _UNSUB_CHECK_ICON = icon('check', { size: 11, cls: 'email-unsub-accent-icon' });
const _UNSUB_CLOSE_ICON = icon('x', { size: 11, cls: 'email-unsub-accent-icon' });
const _UNSUB_AGENT_ICON = icon('bot', { size: 12, cls: 'email-unsub-agent-icon email-unsub-accent-icon' });
const _UNSUB_TRASH_ICON = icon('trash-2', { size: 11 });
const _UNSUB_REFRESH_ICON = icon('refresh-cw', { size: 11, cls: 'email-unsub-accent-icon' });
const _UNSUB_EXTERNAL_ICON = icon('external-link', { size: 11, cls: 'email-unsub-accent-icon' });

function _setUnsubStatusBusy(statusEl, label) {
  if (!statusEl) return null;
  statusEl.classList.remove('is-error');
  statusEl.classList.add('is-busy');
  statusEl.innerHTML = '';
  statusEl.style.display = 'inline-flex';
  statusEl.style.alignItems = 'center';
  statusEl.style.gap = '6px';
  statusEl.style.justifyContent = 'flex-end';
  statusEl.style.width = '100%';
  const text = document.createElement('span');
  text.textContent = label || 'Scanning…';
  statusEl.appendChild(text);
  const sp = spinnerModule.createWhirlpool(14);
  sp.element.style.position = 'relative';
  sp.element.style.top = '0';
  sp.element.style.flexShrink = '0';
  sp.element.style.margin = '0';
  sp.element.style.display = 'inline-flex';
  statusEl.appendChild(sp.element);
  return (next) => {
    statusEl.style.display = '';
    statusEl.style.alignItems = '';
    statusEl.style.gap = '';
    statusEl.style.justifyContent = '';
    statusEl.style.width = '';
    statusEl.classList.remove('is-busy');
    statusEl.textContent = next || '';
  };
}

function _submitAgentUnsubscribePrompt(prompt) {
  const input = document.getElementById('message') || document.getElementById('message-input');
  const form = document.getElementById('chat-form');
  if (!input || !form) {
    showToast?.('Chat composer not found');
    return false;
  }
  input.value = prompt;
  input.dispatchEvent(new Event('input', { bubbles: true }));
  input.focus();
  setTimeout(() => {
    if (!document.body.contains(input) || !document.body.contains(form)) return;
    try {
      form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    } catch (err) {
      console.error('agent unsubscribe submit failed', err);
      showToast?.('Could not start agent unsubscribe');
    }
  }, 350);
  return true;
}

function _agentUnsubscribeMethodIndex(candidate) {
  const methods = candidate?.methods || [];
  const mailtoIndex = methods.findIndex(method => method?.kind === 'mailto' && method?.executable !== false);
  return mailtoIndex >= 0 ? mailtoIndex : methods.findIndex(method => method?.kind === 'url' && method?.one_click);
}

function _agentUnsubscribeGroups(candidates) {
  const groups = new Map();
  (candidates || []).forEach(candidate => {
    const mailtoIndex = _agentUnsubscribeMethodIndex(candidate);
    const sender = String(candidate?.from_address || '').trim();
    const key = sender ? `sender:${sender.toLowerCase()}` : `uid:${_unsubscribeCandidateUids(candidate).join(',')}`;
    let group = groups.get(key);
    if (!group) {
      group = {
        subject: String(candidate?.subject || '(no subject)'),
        sender,
        uids: [],
        uid: String(candidate?.uid || ''),
        folder: String(candidate?.folder || ''),
        methodIndex: mailtoIndex,
        subjects: [],
      };
      groups.set(key, group);
    }
    _unsubscribeCandidateUids(candidate).forEach(uid => {
      if (!group.uids.includes(uid)) group.uids.push(uid);
    });
    const subject = String(candidate?.subject || '').trim();
    if (subject && !group.subjects.includes(subject)) group.subjects.push(subject);
    if (group.methodIndex < 0 && mailtoIndex >= 0) {
      group.methodIndex = mailtoIndex;
      group.uid = String(candidate?.uid || '');
      group.folder = String(candidate?.folder || '');
    }
  });
  return Array.from(groups.values());
}

function _askAgentToUnsubscribe(candidate) {
  const methodIndex = _agentUnsubscribeMethodIndex(candidate);
  if (methodIndex < 0) return false;
  const reviewedUids = _unsubscribeCandidateUids(candidate);
  const prompt = `The user explicitly clicked Agent Unsubscribe for this reviewed email. Call unsubscribe_email once with the UID, folder and method_index below. Do not call scan_email_unsubscribes again. If unsubscribe_email says to open the link yourself, stop: give the user that exact URL and delete nothing. After a successful unsubscribe, use manage_email action=delete only for the remaining reviewed UID(s) below so they are not rediscovered; do not delete any other message.\n\nEmail UID: ${candidate?.uid || ''}\nFolder: ${candidate?.folder || state._libFolder || 'INBOX'}\nAccount: ${state._libAccountId || '(default)'}\nmethod_index: ${methodIndex}\nReviewed UID(s): ${reviewedUids.join(', ')}`;
  return _submitAgentUnsubscribePrompt(prompt);
}

function _askAgentToUnsubscribeAll(candidates) {
  const reviewed = _agentUnsubscribeGroups(candidates)
    .filter(item => item.uids.length && item.methodIndex >= 0);
  if (!reviewed.length) {
    showToast?.('These senders need a real browser; use Link Unsubscribe');
    return false;
  }
  const account = state._libAccountId || '';
  const lines = reviewed.map((item, index) => (
    `${index + 1}. ${item.sender || '(unknown sender)'} | ${item.subjects.slice(0, 3).join(' / ') || item.subject} | UID: ${item.uid} | Folder: ${item.folder || state._libFolder || 'INBOX'} | method_index: ${item.methodIndex} | UID(s) to delete after: ${item.uids.join(', ')}`
  )).join('\n');
  const prompt = `The user explicitly chose Agent Unsubscribe All for these already-reviewed unsubscribe candidates. They are grouped by sender: call unsubscribe_email once per sender with the listed UID, folder and method_index, and never repeat an unsubscribe for the same sender. Do not call scan_email_unsubscribes again. If unsubscribe fails, skip that sender and report it. If unsubscribe_email says to open the link yourself, do not delete anything for that sender; give the user that exact URL. After a successful unsubscribe, use manage_email action=delete only for that sender group's exact reviewed UID(s), so those messages are not rediscovered. Do not delete any other messages. Report successful, skipped, and failed senders clearly.\n\nAccount: ${account || '(default)'}\n\nReviewed sender groups (${reviewed.length}):\n${lines}`;
  return _submitAgentUnsubscribePrompt(prompt);
}

function _unsubscribeCandidateUids(candidate) {
  const out = [];
  const seen = new Set();
  const add = (uid) => {
    const val = String(uid || '').trim();
    if (!val || seen.has(val)) return;
    seen.add(val);
    out.push(val);
  };
  add(candidate?.uid);
  (candidate?.duplicate_uids || []).forEach(add);
  return out;
}

function _unsubscribeHandledStorageKey() {
  return `outis.email.unsubscribeHandled.${String(state._libAccountId || 'default')}`;
}

function _unsubscribeScanStorageKey() {
  const account = String(state._libAccountId || 'default');
  const folder = String(state._libFolder || 'INBOX');
  return `outis.email.unsubscribeScan.v2.${account}.${folder}`;
}

function _readUnsubscribeScanCache() {
  const parsed = Storage.getJSON(_unsubscribeScanStorageKey(), null);
  return parsed && Array.isArray(parsed.candidates) ? parsed : null;
}

function _writeUnsubscribeScanCache(data, scanLimit) {
  if (!data || !Array.isArray(data.candidates)) return;
  Storage.setJSON(_unsubscribeScanStorageKey(), {
    candidates: data.candidates,
    scanned: Number(data.scanned || 0),
    raw_total: Number(data.raw_total || data.candidates.length || 0),
    scanLimit: scanLimit == null ? 180 : Number(scanLimit),
    scanMode: Number(scanLimit || 0) > 0 ? 'limited' : 'whole-folder',
    savedAt: Date.now(),
  });
}

function _readHandledUnsubscribeState() {
  try {
    const parsed = Storage.getJSON(_unsubscribeHandledStorageKey(), {});
    return {
      uids: new Set(Array.isArray(parsed.uids) ? parsed.uids.map(String) : []),
      senders: new Set(Array.isArray(parsed.senders) ? parsed.senders.map(v => String(v).toLowerCase()) : []),
      ignoredUids: new Set(Array.isArray(parsed.ignoredUids) ? parsed.ignoredUids.map(String) : []),
      ignoredSenders: new Set(Array.isArray(parsed.ignoredSenders) ? parsed.ignoredSenders.map(v => String(v).toLowerCase()) : []),
    };
  } catch (_) {
    return { uids: new Set(), senders: new Set(), ignoredUids: new Set(), ignoredSenders: new Set() };
  }
}

function _rememberUnsubscribeHandled(candidates) {
  const current = _readHandledUnsubscribeState();
  (candidates || []).forEach(candidate => {
    _unsubscribeCandidateUids(candidate).forEach(uid => current.uids.add(String(uid)));
    const sender = String(candidate?.from_address || '').trim().toLowerCase();
    if (sender) current.senders.add(sender);
  });
  Storage.setJSON(_unsubscribeHandledStorageKey(), {
    uids: Array.from(current.uids).slice(-2000),
    senders: Array.from(current.senders).slice(-500),
    ignoredUids: Array.from(current.ignoredUids).slice(-2000),
    ignoredSenders: Array.from(current.ignoredSenders).slice(-500),
  });
}

function _rememberUnsubscribeIgnored(candidate) {
  const current = _readHandledUnsubscribeState();
  _unsubscribeCandidateUids(candidate).forEach(uid => current.ignoredUids.add(String(uid)));
  const sender = String(candidate?.from_address || '').trim().toLowerCase();
  if (sender) current.ignoredSenders.add(sender);
  Storage.setJSON(_unsubscribeHandledStorageKey(), {
    uids: Array.from(current.uids).slice(-2000),
    senders: Array.from(current.senders).slice(-500),
    ignoredUids: Array.from(current.ignoredUids).slice(-2000),
    ignoredSenders: Array.from(current.ignoredSenders).slice(-500),
  });
}

function _filterHandledUnsubscribeCandidates(candidates) {
  const handled = _readHandledUnsubscribeState();
  return (candidates || []).flatMap(candidate => {
    const sender = String(candidate?.from_address || '').trim().toLowerCase();
    if (sender && (handled.senders.has(sender) || handled.ignoredSenders.has(sender))) return [];
    const remainingUids = _unsubscribeCandidateUids(candidate)
      .filter(uid => !handled.uids.has(String(uid)) && !handled.ignoredUids.has(String(uid)));
    if (!remainingUids.length) return [];
    if (remainingUids.length === _unsubscribeCandidateUids(candidate).length) return [candidate];
    return [{
      ...candidate,
      uid: remainingUids[0],
      duplicate_uids: remainingUids.slice(1),
      duplicate_count: remainingUids.length,
    }];
  });
}

function _dedupeUnsubscribeCandidatesForDisplay(candidates) {
  const out = [];
  const seen = new Map();
  (candidates || []).forEach(c => {
    const method = c?.recommended_method || {};
    const urlMethod = (c?.methods || []).find(m => m?.kind === 'url');
    const sender = String(c?.from_address || '').trim().toLowerCase();
    const key = sender || String(c?.list_id || urlMethod?.target || method.target || c?.uid || '').trim().toLowerCase();
    if (!key || !seen.has(key)) {
      if (key) seen.set(key, c);
      out.push(c);
      return;
    }
    const existing = seen.get(key);
    existing.duplicate_count = Number(existing.duplicate_count || 1) + Number(c.duplicate_count || 1);
    const uidSet = new Set(_unsubscribeCandidateUids(existing));
    _unsubscribeCandidateUids(c).forEach(uid => uidSet.add(uid));
    existing.duplicate_uids = Array.from(uidSet);
  });
  return out;
}

function _markUnsubscribeCardDone(modal, idx, label = 'Unsubscribed') {
  const card = modal?.querySelector?.(`.email-unsub-card[data-idx="${idx}"]`);
  if (!card) return;
  card.classList.add('is-unsubscribed');
  if (!card.querySelector('.email-unsub-done-badge')) {
    const badgeHost = card.querySelector('.email-unsub-subject-line') || card.querySelector('.email-unsub-card-top');
    badgeHost?.insertAdjacentHTML('beforeend', `<span class="email-tag email-unsub-done-badge">${_UNSUB_CHECK_ICON}<span>${_esc(label)}</span></span>`);
  }
  card.querySelectorAll('.email-unsub-link-btn, .email-unsub-agent-btn, .email-unsub-send-btn, .email-unsub-done-btn, .email-unsub-ignore-btn').forEach(el => {
    if (el.tagName === 'A') {
      el.setAttribute('aria-disabled', 'true');
      el.style.pointerEvents = 'none';
    } else {
      el.disabled = true;
    }
    el.style.opacity = '0.55';
  });
}

function _agentToolArgs(data) {
  const candidates = [data?.args, data?.tool_args, data?.command];
  for (const value of candidates) {
    if (value && typeof value === 'object' && !Array.isArray(value)) return value;
    if (typeof value !== 'string' || !value.trim()) continue;
    try {
      const parsed = JSON.parse(value);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) return parsed;
    } catch (_) {
      const start = value.indexOf('{');
      const end = value.lastIndexOf('}');
      if (start >= 0 && end > start) {
        try {
          const parsed = JSON.parse(value.slice(start, end + 1));
          if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) return parsed;
        } catch (_) {}
      }
    }
  }
  return {};
}

function _agentDeletedEmailUids(data) {
  const tool = String(data?.tool || '').toLowerCase();
  const args = _agentToolArgs(data);
  const action = String(args.action || data.action || '').toLowerCase();
  const output = String(data?.output || '').toLowerCase();
  const failed = /\b(?:failed|error|could not|unable|not found)\b/.test(output);
  const isDelete = tool.endsWith('manage_email') && action === 'delete';
  const isSuccessfulMailtoUnsubscribe = tool.includes('unsubscribe_email')
    && !failed
    && /(?:source email moved to trash|deleted|unsubscribe email sent)/.test(output);
  if (!isDelete && !isSuccessfulMailtoUnsubscribe) return [];
  if (isDelete && failed) return [];
  const values = [
    ...(Array.isArray(args.uids) ? args.uids : []),
    ...(Array.isArray(data.deleted_uids) ? data.deleted_uids : []),
    ...(Array.isArray(data.cleaned_uids) ? data.cleaned_uids : []),
  ];
  if (args.uid != null) values.push(args.uid);
  if (data.uid != null) values.push(data.uid);
  return Array.from(new Set(values.map(uid => String(uid || '').trim()).filter(Boolean)));
}

function _showAgentOpenLinkResult(data) {
  const tool = String(data?.tool || '').toLowerCase();
  const output = String(data?.output || '');
  if (!tool.includes('unsubscribe_email') || !/open this link yourself/i.test(output)) return;
  const url = (output.match(/^URL:\s*(https?:\/\/\S+)/mi) || [])[1] || '';
  const uid = String(_agentToolArgs(data).uid || data?.uid || '').trim();
  const modal = document.getElementById('email-unsubscribe-review-modal');
  if (!modal || !uid || !safeUrl(url, { allow: WEB })) return;
  const idx = (modal._unsubscribeCandidates || []).findIndex(c => _unsubscribeCandidateUids(c).includes(uid));
  const card = idx >= 0 ? modal.querySelector(`.email-unsub-card[data-idx="${idx}"]`) : null;
  if (!card || card.querySelector('.email-unsub-open-link-note')) return;
  const details = card.querySelector('.email-unsub-card-details');
  if (details) details.hidden = false;
  card.classList.add('is-expanded');
  card.querySelector('.email-unsub-card-toggle')?.setAttribute('aria-expanded', 'true');
  card.querySelector('.email-unsub-agent-btn')?.remove();
  const note = document.createElement('div');
  note.className = 'email-unsub-open-link-note';
  note.style.cssText = 'font-size:var(--text-xs);display:flex;flex-direction:column;gap:3px;min-width:0;';
  const label = document.createElement('span');
  label.textContent = 'Open this link yourself: the page needs a real browser.';
  const link = document.createElement('a');
  link.href = url;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  link.textContent = url;
  link.style.cssText = 'color:var(--fg);overflow-wrap:anywhere;';
  note.append(label, link);
  (card.querySelector('.email-unsub-actions-row') || card).insertAdjacentElement('beforebegin', note);
}

function _handleAgentEmailToolOutput(event) {
  const data = event?.detail || {};
  _showAgentOpenLinkResult(data);
  const ok = data.exit_code == null ? data.success !== false : data.exit_code === 0;
  if (!ok) return;
  const deletedUids = new Set(_agentDeletedEmailUids(data));
  if (!deletedUids.size) return;

  state._libEmails = (state._libEmails || []).filter(email => !deletedUids.has(String(email?.uid || '')));
  try { _libCacheWriteBack(); } catch (_) {}
  try { _renderGrid(); } catch (_) {}

  const modal = document.getElementById('email-unsubscribe-review-modal');
  const completed = [];
  (modal?._unsubscribeCandidates || []).forEach((candidate, idx) => {
    const remaining = _unsubscribeCandidateUids(candidate)
      .filter(uid => !deletedUids.has(String(uid)));
    if (remaining.length === _unsubscribeCandidateUids(candidate).length) return;
    if (!remaining.length) {
      completed.push(candidate);
      _markUnsubscribeCardDone(modal, idx, 'Agent done');
      return;
    }
    candidate.uid = remaining[0];
    candidate.duplicate_uids = remaining.slice(1);
    candidate.duplicate_count = remaining.length;
  });
  const run = modal?._agentUnsubscribeRun;
  if (run && completed.length) {
    completed.forEach(candidate => run.completed.add(candidate));
    run.restoreBusy?.setLabel?.(`Unsubscribed ${run.completed.size} / ${run.total}`);
  }
  if (completed.length) _rememberUnsubscribeHandled(completed);
  const visible = (modal?._unsubscribeCandidates || []).filter(candidate => (
    _unsubscribeCandidateUids(candidate).some(uid => !deletedUids.has(String(uid)))
  ));
  if (modal && !visible.length) {
    if (run) {
      run.restoreBusy?.setLabel?.(`Unsubscribed ${run.total} / ${run.total}`);
      run.restoreBusy = null;
      modal._agentUnsubscribeRun = null;
    }
    modal.querySelector('.email-unsub-list')?.style.setProperty('display', 'none');
    modal.querySelector('.email-unsub-followup')?.remove();
    modal.querySelector('.email-unsub-status')?.replaceChildren(document.createTextNode('Agent unsubscribe cleanup completed.'));
  }
}

window.addEventListener('outis:agent-tool-output', _handleAgentEmailToolOutput);

function _handleAgentUnsubscribeTerminal(event) {
  const modal = document.getElementById('email-unsubscribe-review-modal');
  const run = modal?._agentUnsubscribeRun;
  if (!run) return;
  const detail = event?.detail?.data || {};
  const completed = run.completed.size;
  const remaining = Math.max(0, run.total - completed);
  const failure = detail.failure || (detail.failed ? { message: 'The agent run failed before all unsubscribe flows completed.' } : null);
  run.restoreBusy?.();
  modal._agentUnsubscribeRun = null;
  modal.querySelector('.email-unsub-status')?.replaceChildren(document.createTextNode(
    failure
      ? `Agent unsubscribe failed: ${completed} / ${run.total} completed. ${remaining} still need review. ${failure.message || ''}`.trim()
      : remaining
        ? `Agent unsubscribe finished: ${completed} / ${run.total} completed. ${remaining} still need review.`
        : `Agent unsubscribe finished: ${completed} / ${run.total} completed.`,
  ));
  if (!failure && typeof refreshEmailLibrary === 'function') {
    setTimeout(() => refreshEmailLibrary().catch(() => {}), 0);
  }
}

window.addEventListener('outis:agent-terminal', _handleAgentUnsubscribeTerminal);

async function _runUnsubscribeCleanup(modal, candidates, action, btn) {
  const uids = [];
  const seen = new Set();
  (candidates || []).forEach(c => {
    _unsubscribeCandidateUids(c).forEach(uid => {
      if (seen.has(uid)) return;
      seen.add(uid);
      uids.push(uid);
    });
  });
  if (!uids.length) {
    showToast?.('No emails to update');
    return;
  }
  const busyLabel = action === 'junk'
    ? 'Marking spam'
    : action === 'junk_delete' ? 'Spam + delete' : 'Deleting';
  const restoreBusy = _setUnsubButtonBusy(btn, busyLabel);
  try {
    const r = await fetch(emailApiUrl('/api/email/unsubscribe/cleanup', {
      account_id: state._libAccountId || undefined,
    }), {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        action,
        uids,
        folder: state._libFolder || 'INBOX',
        account_id: state._libAccountId || '',
      }),
    });
    const d = await r.json().catch(() => ({}));
    if (!d.success) throw new Error(d.error || 'Cleanup failed');
    const removed = new Set(uids.map(uid => String(uid)));
    state._libEmails = state._libEmails.filter(e => !removed.has(String(e.uid)));
    try { _libCacheWriteBack(); } catch (_) {}
    try { _renderGrid(); } catch (_) {}
    _rememberUnsubscribeHandled(candidates);
    modal.querySelector('.email-unsub-followup')?.remove();
    showUndoToast(action === 'junk'
      ? `Marked ${d.changed || 0} email${Number(d.changed || 0) === 1 ? '' : 's'} as spam`
      : action === 'junk_delete'
        ? `Marked ${d.changed || 0} email${Number(d.changed || 0) === 1 ? '' : 's'} as spam and deleted ${d.changed || 0}`
        : `Deleted ${d.changed || 0} email${Number(d.changed || 0) === 1 ? '' : 's'}`, [d.run], { onUndone: _refreshAfterUndo });
  } catch (err) {
    console.error(err);
    showToast?.(err?.message || 'Cleanup failed');
  } finally {
    restoreBusy?.();
  }
}

function _refreshAfterUndo() {
  if (typeof refreshEmailLibrary === 'function') refreshEmailLibrary().catch(() => {});
}

async function _deleteAfterUnsubscribe(candidates) {
  const groups = new Map();
  (candidates || []).forEach(c => {
    const sender = String(c?.from_address || '').trim();
    const key = sender.toLowerCase() || `uids:${_unsubscribeCandidateUids(c).join(',')}`;
    if (!groups.has(key)) groups.set(key, { sender, uids: [] });
    const group = groups.get(key);
    const seen = new Set(group.uids);
    _unsubscribeCandidateUids(c).forEach(uid => {
      if (!seen.has(uid)) {
        seen.add(uid);
        group.uids.push(uid);
      }
    });
  });
  if (!groups.size) return { success: true, changed: 0, failed: 0, cleaned_uids: [], runs: [] };
  const result = { success: true, changed: 0, failed: 0, cleaned_uids: [], runs: [] };
  try {
  for (const group of groups.values()) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 30000);
    let r;
    try {
      r = await fetch(emailApiUrl('/api/email/unsubscribe/cleanup', {
        account_id: state._libAccountId || undefined,
      }), {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        signal: controller.signal,
        body: JSON.stringify({
          action: 'delete',
          scope: group.sender ? 'sender_unsubscribe' : '',
          sender: group.sender,
          uids: group.sender ? [] : group.uids,
          folder: state._libFolder || 'INBOX',
          account_id: state._libAccountId || '',
        }),
      });
    } catch (err) {
      if (err?.name === 'AbortError') throw new Error('Deleting timed out; the mail server did not respond');
      throw err;
    } finally {
      clearTimeout(timeout);
    }
    const d = await r.json().catch(() => ({}));
    if (d.run) result.runs.push(d.run);
    if (!d.success) throw new Error(d.error || 'Could not move unsubscribed emails to Trash');
    result.changed += Number(d.changed || 0);
    result.failed += Number(d.failed || 0);
    result.cleaned_uids.push(...(d.cleaned_uids || []));
  }
  } catch (err) {
    if (err && typeof err === 'object') err.runs = result.runs;
    throw err;
  }
  const removed = new Set(result.cleaned_uids.map(uid => String(uid)));
  state._libEmails = state._libEmails.filter(e => !removed.has(String(e.uid)));
  try { _libCacheWriteBack(); } catch (_) {}
  try { _renderGrid(); } catch (_) {}
  _rememberUnsubscribeHandled(candidates);
  return result;
}

function _showUnsubscribeCleanupPrompt(modal, candidates, options = {}) {
  if (!modal || !Array.isArray(candidates) || !candidates.length) return;
  modal.querySelector('.email-unsub-followup')?.remove();
  const count = candidates.reduce((sum, c) => sum + _unsubscribeCandidateUids(c).length, 0);
  const heading = options.heading || `Done. Mark all ${count} of these email${count === 1 ? '' : 's'} as spam?`;
  const rows = candidates.map(c => {
    const uids = _unsubscribeCandidateUids(c);
    return `
      <div style="display:flex;gap:8px;align-items:center;min-width:0;">
        <div style="min-width:0;flex:1;">
          <div style="font-weight:650;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${_esc(c.subject || '(no subject)')}</div>
          <div style="font-size:var(--text-xs);color:color-mix(in srgb,var(--fg) max(62%, var(--fg-min)),transparent);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${_esc(c.from_name || c.from_address || '')} · ${_esc(c.from_address || '')}</div>
        </div>
        ${uids.length > 1 ? `<span class="email-tag">x${uids.length}</span>` : ''}
      </div>`;
  }).join('');
  const box = document.createElement('div');
  box.className = 'email-unsub-followup';
  box.style.cssText = 'border:1px solid color-mix(in srgb,var(--accent) 35%,var(--border));border-radius:8px;padding:10px;background:color-mix(in srgb,var(--accent) 8%,transparent);display:flex;flex-direction:column;gap:8px;';
  box.innerHTML = `
    <div style="display:flex;gap:8px;align-items:flex-start;justify-content:space-between;flex-wrap:wrap;">
      <div style="font-size:var(--text-sm);font-weight:700;">${_esc(heading)}</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap;">
        <button type="button" class="memory-toolbar-btn email-unsub-clean-spam" style="display:inline-flex;align-items:center;gap:4px;">${_UNSUB_CHECK_ICON}<span>Mark as spam</span></button>
        <button type="button" class="memory-toolbar-btn email-unsub-clean-junk-delete" style="display:inline-flex;align-items:center;gap:4px;color:var(--red);">${_UNSUB_TRASH_ICON}<span>Spam + delete</span></button>
        <button type="button" class="memory-toolbar-btn email-unsub-clean-delete" style="display:inline-flex;align-items:center;gap:4px;color:var(--red);">${_UNSUB_TRASH_ICON}<span>Delete</span></button>
        <button type="button" class="memory-toolbar-btn email-unsub-clean-keep" style="display:inline-flex;align-items:center;gap:4px;">${_UNSUB_CHECK_ICON}<span>Keep</span></button>
        ${options.scanFurther ? '<button type="button" class="memory-toolbar-btn email-unsub-scan-further">Scan further</button>' : ''}
      </div>
    </div>
    <div style="display:flex;flex-direction:column;gap:5px;font-size:var(--text-sm);">${rows}</div>`;
  const body = modal.querySelector('.modal-body');
  const list = modal.querySelector('.email-unsub-list');
  body?.insertBefore(box, list || null);
  box.querySelector('.email-unsub-clean-spam')?.addEventListener('click', (e) => {
    _runUnsubscribeCleanup(modal, candidates, 'junk', e.currentTarget);
  });
  box.querySelector('.email-unsub-clean-junk-delete')?.addEventListener('click', async (e) => {
    const ok = await styledConfirm(`Mark ${count} reviewed email${count === 1 ? '' : 's'} as spam and delete ${count === 1 ? 'it' : 'them'}?`, {
      confirmText: 'Spam + delete',
      cancelText: 'Cancel',
      danger: true,
    });
    if (ok) _runUnsubscribeCleanup(modal, candidates, 'junk_delete', e.currentTarget);
  });
  box.querySelector('.email-unsub-clean-delete')?.addEventListener('click', async (e) => {
    const ok = await styledConfirm(`Move ${count} reviewed email${count === 1 ? '' : 's'} to the Trash?`, {
      confirmText: 'Move to Trash',
      cancelText: 'Cancel',
      danger: true,
    });
    if (ok) _runUnsubscribeCleanup(modal, candidates, 'delete', e.currentTarget);
  });
  box.querySelector('.email-unsub-clean-keep')?.addEventListener('click', () => box.remove());
  box.querySelector('.email-unsub-scan-further')?.addEventListener('click', () => {
    const nextAnchor = options.scanAnchor;
    _closeUnsubModal(modal);
    if (nextAnchor) setTimeout(() => _openUnsubscribeReviewModal(nextAnchor), 0);
  });
}

function _showUnsubscribeScanFurtherPrompt(modal, anchor, heading) {
  if (!modal || !anchor) return;
  modal.querySelector('.email-unsub-followup')?.remove();
  const box = document.createElement('div');
  box.className = 'email-unsub-followup';
  box.style.cssText = 'border:1px solid color-mix(in srgb,var(--accent) 35%,var(--border));border-radius:8px;padding:10px;background:color-mix(in srgb,var(--accent) 8%,transparent);display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;';
  box.innerHTML = `<span style="font-size:var(--text-sm);font-weight:700;">${_esc(heading)}</span><button type="button" class="memory-toolbar-btn email-unsub-scan-further">Scan further</button>`;
  const body = modal.querySelector('.modal-body');
  const list = modal.querySelector('.email-unsub-list');
  body?.insertBefore(box, list || null);
  box.querySelector('.email-unsub-scan-further')?.addEventListener('click', () => {
    _closeUnsubModal(modal);
    setTimeout(() => _openUnsubscribeReviewModal(anchor), 0);
  });
}

function _showUnsubscribeRemainingPrompt(modal, candidates) {
  if (!modal || !Array.isArray(candidates) || !candidates.length) return;
  modal.querySelector('.email-unsub-followup')?.remove();
  const remaining = new Set(candidates);
  modal.querySelectorAll('.email-unsub-card').forEach(card => {
    const idx = Number(card.dataset.idx || -1);
    card.hidden = !remaining.has(modal._unsubscribeCandidates?.[idx]);
  });
  const box = document.createElement('div');
  box.className = 'email-unsub-followup email-unsub-remaining-followup';
  box.style.cssText = 'border:1px solid color-mix(in srgb,var(--accent) 35%,var(--border));border-radius:8px;padding:10px;background:color-mix(in srgb,var(--accent) 8%,transparent);display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;';
  box.innerHTML = `
    <span style="font-size:var(--text-sm);font-weight:700;">${candidates.length} unsubscribe${candidates.length === 1 ? '' : 's'} still need review</span>
    <span class="email-unsub-remaining-actions">
      <button type="button" class="memory-toolbar-btn email-unsub-clean-remaining-btn">${_UNSUB_TRASH_ICON}<span>Spam + delete remaining</span></button>
      <button type="button" class="memory-toolbar-btn email-unsub-agent-all-btn">${_UNSUB_AGENT_ICON}<span>Agent Unsubscribe All</span></button>
    </span>`;
  const body = modal.querySelector('.modal-body');
  const list = modal.querySelector('.email-unsub-list');
  body?.insertBefore(box, list || null);
  box.querySelector('.email-unsub-clean-remaining-btn')?.addEventListener('click', async (event) => {
    const count = candidates.reduce((sum, candidate) => sum + _unsubscribeCandidateUids(candidate).length, 0);
    const ok = await styledConfirm(
      `Mark ${count} remaining email${count === 1 ? '' : 's'} as spam and delete ${count === 1 ? 'it' : 'them'}?`,
      { confirmText: 'Spam + delete', cancelText: 'Cancel', danger: true },
    );
    if (ok) _runUnsubscribeCleanup(modal, candidates, 'junk_delete', event.currentTarget);
  });
  box.querySelector('.email-unsub-agent-all-btn')?.addEventListener('click', (event) => {
    const button = event.currentTarget;
    if (modal._agentUnsubscribeRun) return;
    const total = candidates.length;
    const restoreBusy = _setUnsubButtonBusy(button, `Completed 0 / ${total}`);
    modal._agentUnsubscribeRun = {
      total,
      candidates: candidates.slice(),
      completed: new Set(),
      restoreBusy,
    };
    if (!_askAgentToUnsubscribeAll(candidates)) {
      restoreBusy?.();
      modal._agentUnsubscribeRun = null;
    }
  });
}

function _closeUnsubModal(modal) {
  if (modal?._dlg) modal._dlg.close();
  else modal?.remove();
}

export async function _openUnsubscribeReviewModal(anchor, options = {}) {
  const existing = document.getElementById('email-unsubscribe-review-modal');
  if (existing) {
    existing.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' });
    existing.querySelector('.email-unsub-status')?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' });
    return;
  }
  let modal = document.createElement('div');
  const scanFolderLabel = _unsubscribeFolderLabel(state._libFolder);
  modal.className = 'modal';
  modal.id = 'email-unsubscribe-review-modal';
  const settingsPage = anchor?.closest?.('#email-lib-settings-page, .email-settings-page-host');
  const inlineHost = settingsPage?.querySelector?.('.email-settings-cleanup-section');
  const inlineMode = !!inlineHost;
  if (inlineMode) {
    modal.className = 'email-unsubscribe-inline-panel';
    modal.style.cssText = 'display:none;margin-top:10px;';
    modal.innerHTML = `
      <div class="modal-body" style="display:flex;flex-direction:column;gap:10px;overflow:visible;">
          <div class="email-unsub-actions" style="display:none;gap:7px;justify-content:flex-end;align-items:center;flex-wrap:wrap;">
            <span class="email-unsub-panel-status" aria-live="polite"></span>
            <button type="button" class="memory-toolbar-btn email-unsub-rescan-btn" style="display:inline-flex;align-items:center;gap:4px;">${_UNSUB_REFRESH_ICON}<span>Rescan</span></button>
            <button type="button" class="memory-toolbar-btn email-unsub-delete-all-btn" style="display:inline-flex;align-items:center;gap:4px;">${_UNSUB_TRASH_ICON}<span>Delete all</span></button>
            <button type="button" class="memory-toolbar-btn email-unsub-auto-safe-btn" style="display:none;align-items:center;gap:4px;">${_UNSUB_CHECK_ICON}<span>Auto Unsubscribe All</span></button>
          </div>
          <div class="email-unsub-list" style="display:none;flex-direction:column;gap:8px;"></div>
      </div>`;
    inlineHost.appendChild(modal);
  } else {
    // smallDialog frame (X, Escape, backdrop, focus trap).
    const dlg = smallDialog({
      id: 'email-unsubscribe-review-modal', title: 'Unsubscribe review', portal: true,
      className: 'email-unsub-dialog',
      icon: icon('slash', { size: 14 }),
      classes: { foot: 'modal-footer email-unsub-dialog-foot' },
      body: `
        <div class="email-unsub-status" style="font-size:calc(10.5px * var(--font-scale));color:color-mix(in srgb,var(--fg) max(68%, var(--fg-min)),transparent);">Scanning ${_esc(scanFolderLabel)} headers…</div>
        <div class="email-unsub-actions" style="display:none;gap:7px;justify-content:flex-end;align-items:center;flex-wrap:wrap;">
          <span class="email-unsub-panel-status" aria-live="polite"></span>
          <button type="button" class="memory-toolbar-btn email-unsub-rescan-btn" style="display:inline-flex;align-items:center;gap:4px;">${_UNSUB_REFRESH_ICON}<span>Rescan</span></button>
          <button type="button" class="memory-toolbar-btn email-unsub-delete-all-btn" style="display:inline-flex;align-items:center;gap:4px;">${_UNSUB_TRASH_ICON}<span>Delete all</span></button>
          <button type="button" class="memory-toolbar-btn email-unsub-auto-safe-btn" style="display:none;align-items:center;gap:4px;">${_UNSUB_CHECK_ICON}<span>Auto Unsubscribe All</span></button>
        </div>
        <div class="email-unsub-list" style="display:none;flex-direction:column;gap:8px;"></div>`,
    });
    modal = dlg.overlay;
    modal._dlg = dlg;
  }
  const statusEl = inlineMode
    ? inlineHost.querySelector('.email-settings-clean-status')
    : modal.querySelector('.email-unsub-status');
  const panelStatusEl = modal.querySelector('.email-unsub-panel-status');
  const listEl = modal.querySelector('.email-unsub-list');
  const cachedScan = options.forceRescan ? null : _readUnsubscribeScanCache();
  const usingCachedScan = !!cachedScan;
  let finishScanStatus = _setUnsubStatusBusy(
    statusEl,
    usingCachedScan ? 'Loading last unsubscribe scan…' : `Scanning ${scanFolderLabel} headers…`,
  );
  const showFinalStatus = (message, isError = false) => {
    const actionsEl = modal.querySelector('.email-unsub-actions');
    if (actionsEl) actionsEl.style.display = 'flex';
    if (inlineMode && panelStatusEl) {
      finishScanStatus?.('');
      panelStatusEl.classList.toggle('is-error', isError);
      panelStatusEl.textContent = message || '';
      modal.style.display = 'block';
      return;
    }
    statusEl?.classList.toggle('is-error', isError);
    finishScanStatus?.(message);
  };
  const finishScanError = (message) => {
    showFinalStatus(message || 'Failed to scan email headers', true);
  };
  try {
    const scanUnsubscribeHeaders = (maxScan) => fetch(emailApiUrl('/api/email/unsubscribe/scan', {
      folder: state._libFolder || 'INBOX',
      limit: 500,
      max_scan: maxScan,
      account_id: state._libAccountId || undefined,
    }), { credentials: 'same-origin' });
    const readScanResponse = async (response) => {
      await throwIfNotOk(response, 'Email scan failed');
      return response.json().catch(() => ({}));
    };
    let scanLimit = 500;
    let res;
    let data = cachedScan;
    if (!data) {
      res = await scanUnsubscribeHeaders(scanLimit);
      data = await readScanResponse(res);
    } else {
      scanLimit = Number(data.scanLimit || scanLimit);
    }
    if (!data || (!data.success && !usingCachedScan)) {
      finishScanError(data?.error || 'Failed to scan email headers');
      return;
    }
    let candidates = _filterHandledUnsubscribeCandidates(
      _dedupeUnsubscribeCandidatesForDisplay(data.candidates || []),
    );
    if (!usingCachedScan && !candidates.length && scanLimit > 0 && Number(data.scanned || 0) >= scanLimit) {
      const searchMore = await styledConfirm(
        `No unsubscribe candidates found in ${scanLimit} recent emails. Search more?`,
        { title: 'Search more?', confirmText: 'Search more', cancelText: 'No' },
      );
      if (searchMore) {
        scanLimit = 0;
        finishScanStatus = _setUnsubStatusBusy(statusEl, `Scanning ${scanLimit} recent ${scanFolderLabel} headers…`);
        res = await scanUnsubscribeHeaders(scanLimit);
        data = await readScanResponse(res);
        if (!data.success) {
          finishScanError(data.error || 'Failed to scan email headers');
          return;
        }
        candidates = _filterHandledUnsubscribeCandidates(
          _dedupeUnsubscribeCandidatesForDisplay(data.candidates || []),
        );
      }
    }
    if (!usingCachedScan) _writeUnsubscribeScanCache(data, scanLimit);
    const rawTotal = Number(data.raw_total || candidates.length || 0);
    const scanPrefix = usingCachedScan ? 'Last scan: ' : '';
    const scanSuffix = usingCachedScan ? ' Rescan for fresh results.' : '';
    const scanScope = scanLimit > 0 ? `${data.scanned || 0} recent emails` : `all ${data.scanned || 0} emails`;
    const finalStatus = candidates.length
      ? `${scanPrefix}Found ${candidates.length} unsubscribe target${candidates.length === 1 ? '' : 's'} from ${scanScope}${rawTotal > candidates.length ? `, collapsed from ${rawTotal} matching emails` : ''}.${scanSuffix} Review before sending unsubscribe.`
      : `${scanPrefix}No unsubscribe candidates found in ${scanScope}.${scanSuffix}`;
    showFinalStatus(finalStatus);
    modal.querySelector('.email-unsub-actions').style.display = 'flex';
    modal.querySelector('.email-unsub-delete-all-btn').style.display = candidates.length ? 'inline-flex' : 'none';
    modal.querySelector('.email-unsub-auto-safe-btn').style.display = candidates.length ? 'inline-flex' : 'none';
    listEl.style.display = candidates.length ? 'flex' : 'none';
    listEl.innerHTML = candidates.map((c, idx) => {
      const method = c.recommended_method || null;
      const reasons = (c.reasons || []).map(r => `<span class="email-tag">${_esc(r)}</span>`).join('');
      const urlMethod = (c.methods || []).find(m => m.kind === 'url');
      const duplicateCount = Number(c.duplicate_count || 1);
      const duplicateBadge = duplicateCount > 1 ? `<span class="email-tag email-unsub-duplicate-badge">x${duplicateCount}</span>` : '';
      const deleteLabel = duplicateCount > 1 ? 'Delete all' : 'Delete';
      const deleteTitle = duplicateCount > 1
        ? 'Delete all unsubscribe emails from this sender'
        : 'Delete matching unsubscribe emails from this sender';
      return `
        <div class="email-unsub-card" data-idx="${idx}" style="border:1px solid var(--border);border-radius:8px;padding:10px;background:color-mix(in srgb,var(--fg) 3%,transparent);display:flex;flex-direction:column;gap:7px;">
          <div class="email-unsub-card-top" style="display:flex;gap:8px;align-items:center;padding-right:0;">
            <div class="email-unsub-card-summary" style="min-width:0;flex:1;">
              <div class="email-unsub-subject-line" style="display:flex;align-items:center;gap:6px;min-width:0;">
                <div style="font-weight:700;font-size:var(--text-md);min-width:0;flex:1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${_esc(c.subject || '(no subject)')}</div>
              </div>
              <div class="email-unsub-card-subtitle" style="font-size:var(--text-xs);color:color-mix(in srgb,var(--fg) max(62%, var(--fg-min)),transparent);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${_esc(c.from_name || c.from_address || '')} · ${_esc(c.from_address || '')}</div>
            </div>
            <button type="button" class="email-unsub-card-toggle" data-idx="${idx}" aria-expanded="false" aria-controls="email-unsub-details-${idx}" title="Show unsubscribe details" aria-label="Show unsubscribe details">
              ${icon('chevron-down', { size: 12 })}
            </button>
          </div>
          <div id="email-unsub-details-${idx}" class="email-unsub-card-details" hidden>
            <div class="email-unsub-detail-head" style="display:flex;gap:7px;align-items:center;flex-wrap:wrap;">
              <span class="email-tag email-tag-spam" style="flex:0 0 auto;">score ${_esc(c.score || 0)}</span>
              ${duplicateBadge}
              <span style="flex:1 1 auto;min-width:8px;"></span>
              <button type="button" class="memory-toolbar-btn email-unsub-done-btn" data-idx="${idx}" title="${deleteTitle}" aria-label="${deleteLabel} unsubscribe emails">${_UNSUB_TRASH_ICON}<span>${deleteLabel}</span></button>
              <button type="button" class="memory-toolbar-btn email-unsub-ignore-btn" data-idx="${idx}" title="Ignore this unsubscribe candidate" aria-label="Ignore this unsubscribe candidate">${_UNSUB_CLOSE_ICON}</button>
            </div>
            <div class="email-unsub-reasons" style="display:flex;flex-wrap:wrap;gap:4px;">${reasons}</div>
            <div class="email-unsub-actions-row" style="display:flex;gap:7px;align-items:center;justify-content:flex-end;flex-wrap:wrap;">
              ${c.can_execute ? `<button type="button" class="memory-toolbar-btn email-unsub-send-btn" data-idx="${idx}" style="display:inline-flex;align-items:center;gap:4px;">${_UNSUB_EMAIL_ICON}<span>${_esc(_unsubscribeMethodLabel(method))}</span></button>` : ''}
              ${!c.can_execute && _agentUnsubscribeMethodIndex(c) >= 0 ? `<button type="button" class="memory-toolbar-btn email-unsub-agent-btn" data-idx="${idx}" title="One-click unsubscribe through the agent" style="display:inline-flex;align-items:center;gap:6px;">${_UNSUB_AGENT_ICON}<span>Agent Unsubscribe</span></button>` : ''}
              ${urlMethod ? `<a class="memory-toolbar-btn email-unsub-link-btn" href="${_esc(urlMethod.target)}" target="_blank" rel="noopener noreferrer" title="${urlMethod.one_click ? 'Open the unsubscribe page in your browser' : 'This unsubscribe page needs a real browser: open it yourself'}" style="text-decoration:none;display:inline-flex;align-items:center;gap:4px;">${_UNSUB_EXTERNAL_ICON}<span>Link Unsubscribe</span></a>` : ''}
            </div>
          </div>
        </div>`;
    }).join('');
    modal._unsubscribeCandidates = candidates;
    listEl.querySelectorAll('.email-unsub-card-toggle').forEach(btn => {
      btn.addEventListener('click', () => {
        const card = btn.closest('.email-unsub-card');
        const details = card?.querySelector('.email-unsub-card-details');
        if (!details) return;
        const isOpen = !details.hidden;
        details.hidden = isOpen;
        card.classList.toggle('is-expanded', !isOpen);
        btn.setAttribute('aria-expanded', isOpen ? 'false' : 'true');
        btn.setAttribute('aria-label', isOpen ? 'Show unsubscribe details' : 'Hide unsubscribe details');
        btn.title = isOpen ? 'Show unsubscribe details' : 'Hide unsubscribe details';
      });
    });
    modal.querySelector('.email-unsub-rescan-btn')?.addEventListener('click', () => {
      _closeUnsubModal(modal);
      setTimeout(() => _openUnsubscribeReviewModal(anchor, { forceRescan: true }), 0);
    });
    modal.querySelector('.email-unsub-delete-all-btn')?.addEventListener('click', async (event) => {
      const allCandidates = modal._unsubscribeCandidates || [];
      const count = allCandidates.reduce((sum, candidate) => sum + _unsubscribeCandidateUids(candidate).length, 0);
      if (!count) {
        finishScanStatus?.('No unsubscribe emails to delete.');
        return;
      }
      const ok = await styledConfirm(
        `Delete all ${count} reviewed unsubscribe email${count === 1 ? '' : 's'}?`,
        { confirmText: 'Delete all', cancelText: 'Cancel', danger: true },
      );
      if (!ok) return;
      const restoreBusy = _setUnsubButtonBusy(event.currentTarget, 'Deleting all');
      try {
        const result = await _deleteAfterUnsubscribe(allCandidates);
        if (Number(result?.failed || 0) > 0 || Number(result?.changed || 0) <= 0) {
          throw new Error('Could not move the reviewed emails to Trash');
        }
        allCandidates.forEach((candidate, idx) => _markUnsubscribeCardDone(modal, idx, 'Deleted'));
        modal.querySelector('.email-unsub-list')?.style.setProperty('display', 'none');
        finishScanStatus?.(`Deleted ${result.changed} reviewed email${result.changed === 1 ? '' : 's'}`);
        showUndoToast(`Deleted ${result.changed} reviewed email${result.changed === 1 ? '' : 's'}`, result.runs, { onUndone: _refreshAfterUndo });
      } catch (error) {
        finishScanStatus?.(error?.message || 'Delete all failed');
        if (error?.runs?.length) showUndoToast(error.message || 'Delete all failed', error.runs, { onUndone: _refreshAfterUndo });
      } finally {
        restoreBusy?.();
      }
    });
    modal.querySelector('.email-unsub-auto-safe-btn')?.addEventListener('click', async () => {
      const safeCandidates = (modal._unsubscribeCandidates || [])
        .map((c, idx) => ({ c, idx }))
        .filter(item => item.c && item.c.can_execute);
      if (!safeCandidates.length) {
        finishScanStatus?.(`No automatic unsubscribe actions found. ${modal._unsubscribeCandidates?.length || 0} link${(modal._unsubscribeCandidates?.length || 0) === 1 ? '' : 's'} still need review.`);
        _showUnsubscribeRemainingPrompt(modal, modal._unsubscribeCandidates || []);
        return;
      }
      const ok = await styledConfirm(`Send unsubscribe emails for ${safeCandidates.length} target${safeCandidates.length === 1 ? '' : 's'}?`, {
        confirmText: 'Auto Unsubscribe All',
        cancelText: 'Cancel',
      });
      if (!ok) return;
      const btn = modal.querySelector('.email-unsub-auto-safe-btn');
      const restoreBusy = _setUnsubButtonBusy(btn, `Unsubscribing 0/${safeCandidates.length}`);
      let sent = 0;
      let failed = 0;
      const sentCandidates = [];
      const failedCandidates = [];
      const executeRuns = [];
      try {
        for (const item of safeCandidates) {
          const c = item.c;
          try {
            restoreBusy?.setLabel?.(`Unsubscribing ${sent + failed + 1}/${safeCandidates.length}`);
            const r = await fetch(emailApiUrl('/api/email/unsubscribe/execute', {
              account_id: state._libAccountId || undefined,
            }), {
              method: 'POST',
              credentials: 'same-origin',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                uid: c.uid,
                folder: c.folder || state._libFolder || 'INBOX',
                account_id: state._libAccountId || '',
                method_index: 0,
                move_to_spam: false,
              }),
            });
            const d = await r.json().catch(() => ({}));
            if (!d.success) throw new Error(d.error || 'Unsubscribe failed');
            if (d.run) executeRuns.push(d.run);
            sent += 1;
            sentCandidates.push(c);
            const rowBtn = modal.querySelector(`.email-unsub-send-btn[data-idx="${item.idx}"]`);
            if (rowBtn) {
              rowBtn.disabled = true;
              rowBtn.innerHTML = `${_UNSUB_CHECK_ICON}<span>Sent</span>`;
              rowBtn.style.display = 'inline-flex';
              rowBtn.style.alignItems = 'center';
              rowBtn.style.gap = '4px';
            }
            _markUnsubscribeCardDone(modal, item.idx);
          } catch (err) {
            failed += 1;
            failedCandidates.push(c);
            console.error(err);
          }
        }
      } finally {
        restoreBusy?.();
      }
      let deleteFailed = false;
      let cleanupResult = { success: true, changed: 0, failed: 0, cleaned_uids: [] };
      if (sentCandidates.length) {
        try {
          cleanupResult = await _deleteAfterUnsubscribe(sentCandidates);
          deleteFailed = Number(cleanupResult.failed || 0) > 0;
          const cleaned = new Set((cleanupResult.cleaned_uids || []).map(uid => String(uid)));
          (modal._unsubscribeCandidates || []).forEach((candidate, candidateIdx) => {
            if (_unsubscribeCandidateUids(candidate).some(uid => cleaned.has(String(uid)))) {
              _markUnsubscribeCardDone(modal, candidateIdx);
            }
          });
        } catch (err) {
          deleteFailed = true;
          cleanupResult = { ...cleanupResult, runs: err?.runs || [] };
          console.error(err);
        }
      }
      cleanupResult.runs = [...executeRuns, ...(cleanupResult.runs || [])];
      const handled = new Set();
      sentCandidates.forEach(c => _unsubscribeCandidateUids(c).forEach(uid => handled.add(String(uid))));
      (cleanupResult.cleaned_uids || []).forEach(uid => handled.add(String(uid)));
      const remainingCandidates = (modal._unsubscribeCandidates || []).filter(c => (
        !_unsubscribeCandidateUids(c).some(uid => handled.has(String(uid)))
      ));
      finishScanStatus?.(
        `Auto unsubscribe finished: ${sent} unsubscribed${failed ? `, ${failed} failed` : ''}${remainingCandidates.length ? `, ${remainingCandidates.length} still need review` : ''}.`,
      );
      if (sent && !failed && !deleteFailed) {
        showUndoToast(`Unsubscribed and deleted ${sent} email${sent === 1 ? '' : 's'}`, cleanupResult.runs, { onUndone: _refreshAfterUndo });
      } else if (sent || failed) {
        showUndoToast(deleteFailed
          ? `Unsubscribed ${sent}, but some emails could not be deleted`
          : `Sent ${sent}, failed ${failed}`, cleanupResult.runs, { onUndone: _refreshAfterUndo });
      }
      if (remainingCandidates.length) {
        _showUnsubscribeRemainingPrompt(modal, remainingCandidates);
      } else {
        _showUnsubscribeScanFurtherPrompt(
          modal,
          anchor,
          `Finished this batch: ${sent} unsubscribed. Search older emails?`,
        );
      }
    });
    listEl.querySelectorAll('.email-unsub-done-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const idx = Number(btn.dataset.idx || 0);
        const c = modal._unsubscribeCandidates?.[idx];
        if (!c) return;
        const sender = c.from_name || c.from_address || 'this sender';
        const ok = await styledConfirm(
          `Delete matching unsubscribe emails from ${sender}?`,
          { confirmText: 'Delete', cancelText: 'Cancel', danger: true },
        );
        if (!ok) return;
        const restoreBusy = _setUnsubButtonBusy(btn, 'Deleting');
        try {
          const res = await _deleteAfterUnsubscribe([c]);
          restoreBusy?.();
          _markUnsubscribeCardDone(modal, idx, 'Deleted');
          showUndoToast('Matching emails deleted', res.runs, { onUndone: _refreshAfterUndo });
        } catch (err) {
          restoreBusy?.();
          showUndoToast(err?.message || 'Could not delete matching emails', err?.runs, { onUndone: _refreshAfterUndo });
        }
      });
    });
    listEl.querySelectorAll('.email-unsub-ignore-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.idx || 0);
        const c = modal._unsubscribeCandidates?.[idx];
        if (!c) return;
        _rememberUnsubscribeIgnored(c);
        btn.closest('.email-unsub-card')?.remove();
        const remaining = listEl.querySelectorAll('.email-unsub-card:not([hidden])').length;
        if (!remaining) {
          listEl.style.display = 'none';
          modal.querySelector('.email-unsub-auto-safe-btn').style.display = 'none';
          finishScanStatus?.('No unsubscribe candidates left in this review.');
        } else {
          finishScanStatus?.(`${remaining} unsubscribe candidate${remaining === 1 ? '' : 's'} still need review.`);
        }
      });
    });
    listEl.querySelectorAll('.email-unsub-agent-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        const idx = Number(btn.dataset.idx || 0);
        const c = modal._unsubscribeCandidates?.[idx];
        if (!c || modal._agentUnsubscribeRun) return;
        const restoreBusy = _setUnsubButtonBusy(btn, 'Starting');
        modal._agentUnsubscribeRun = {
          total: 1,
          candidates: [c],
          completed: new Set(),
          restoreBusy,
        };
        if (!_askAgentToUnsubscribe(c)) {
          restoreBusy?.();
          modal._agentUnsubscribeRun = null;
        }
      });
    });
    listEl.querySelectorAll('.email-unsub-send-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const idx = Number(btn.dataset.idx || 0);
        const c = modal._unsubscribeCandidates?.[idx];
        if (!c) return;
        const ok = await styledConfirm(`Send unsubscribe email to ${_unsubscribeMethodLabel(c.recommended_method)}?`, {
          confirmText: 'Unsubscribe',
          cancelText: 'Cancel',
        });
        if (!ok) return;
        btn.disabled = true;
        btn.textContent = 'Sending…';
        try {
          const r = await fetch(emailApiUrl('/api/email/unsubscribe/execute', {
            account_id: state._libAccountId || undefined,
          }), {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              uid: c.uid,
              folder: c.folder || state._libFolder || 'INBOX',
              account_id: state._libAccountId || '',
              method_index: 0,
              move_to_spam: false,
            }),
          });
            const d = await r.json().catch(() => ({}));
            if (!d.success) throw new Error(d.error || 'Unsubscribe failed');
            btn.innerHTML = `${_UNSUB_CHECK_ICON}<span>Sent</span>`;
          btn.style.display = 'inline-flex';
            btn.style.alignItems = 'center';
            btn.style.gap = '4px';
            _markUnsubscribeCardDone(modal, idx);
          try {
            const res = await _deleteAfterUnsubscribe([c]);
            showUndoToast('Unsubscribed and deleted email', [d.run, ...(res.runs || [])].filter(Boolean), { onUndone: _refreshAfterUndo });
          } catch (deleteErr) {
            console.error(deleteErr);
            showUndoToast('Unsubscribed, but email could not be deleted', [d.run, ...(deleteErr?.runs || [])].filter(Boolean), { onUndone: _refreshAfterUndo });
            _showUnsubscribeCleanupPrompt(modal, [c], {
              heading: 'The unsubscribe request was sent. Mark this email as spam and delete it?',
            });
          }
        } catch (err) {
          console.error(err);
          btn.disabled = false;
          btn.innerHTML = `${_UNSUB_EMAIL_ICON}<span>${_esc(_unsubscribeMethodLabel(c.recommended_method))}</span>`;
          btn.style.display = 'inline-flex';
          btn.style.alignItems = 'center';
          btn.style.gap = '4px';
          showToast(err?.message || 'Unsubscribe failed');
        }
      });
    });
  } catch (err) {
    console.error(err);
    finishScanError('Failed to scan email headers');
  }
}
