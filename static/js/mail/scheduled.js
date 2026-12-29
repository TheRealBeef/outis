import { emptyState, errorState, errorText } from '../ui/widgets/panelStates.js';
import { styledConfirm, showToast, undoToastFor } from '../ui/widgets/ui.js?v=20261027b9';
import { _esc } from './utils.js';
import { state } from './state.js';
import { fmtDateTime, parseTime } from '../ui/widgets/fmtTime.js';
import { icon } from '../ui/widgets/icons.js';
import { detailText, apiJson } from '../ui/boot/http.js';
import { isStale } from '../notify/decisionRow.js';
import { _loadEmails, _publishActiveAccount, _setEmailSyncStatus } from './list.js';
import { _createEmailDateHeader } from './cards.js';
import { _renderFolderPicker } from './accounts.js';

const API_BASE = window.location.origin;

const _AGENT_SEND_ICON = icon('send', { size: 14 });
const _AGENT_EDIT_ICON = icon('bot', { size: 14 });
const _AGENT_DISCARD_ICON = icon('trash-2', { size: 14 });
const _AGENT_KIND_TAG = { send: 'AGENT DRAFT', reply: 'AGENT REPLY', unsubscribe: 'AGENT UNSUBSCRIBE' };

function _agentPendingCount() {
  try {
    const src = (window.needsYou?.getState?.().sources || []).find(s => s.key === 'email_sends');
    if (src) return Number(src.count) || 0;
  } catch (_) { /* fall through */ }
  return Number.isFinite(state._agentPendingCount) ? state._agentPendingCount : 0;
}

export function _scheduledFolderLabel(n = _agentPendingCount()) {
  return n > 0 ? `Scheduled · ${n} to approve` : 'Scheduled';
}

function _syncScheduledFolderLabel(n) {
  const opt = document.querySelector('#email-lib-folder option[value="__scheduled__"]');
  if (opt) opt.textContent = _scheduledFolderLabel(n);
  _renderFolderPicker();
}

function _agentPendingChanged() {
  try { window.dispatchEvent(new CustomEvent('outis:needs-you-refresh')); } catch (_) {}
}

function _textEl(tag, text, css) {
  const el = document.createElement(tag);
  if (css) el.style.cssText = css;
  el.textContent = text == null ? '' : String(text);
  return el;
}

function _scheduledTag(text, danger = false) {
  return _textEl('span', text, danger
    ? 'font-size:calc(9px * var(--font-scale));color:var(--red);border:1px solid var(--red);padding:1px 4px;border-radius:4px;flex-shrink:0;'
    : 'font-size:calc(9px * var(--font-scale));opacity:max(0.6, var(--dim-min));border:1px solid var(--border);padding:1px 4px;border-radius:4px;flex-shrink:0;');
}

function _scheduledBtn(title, svg, onClick) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'memory-item-btn';
  btn.title = title;
  btn.setAttribute('aria-label', title);
  btn.innerHTML = svg;
  btn.addEventListener('click', (e) => { e.stopPropagation(); onClick(btn); });
  return btn;
}

async function _pendingCall(method, path) {
  const data = await apiJson(`${API_BASE}/api/email/pending/${path}`, { method });
  if (data.success === false) throw new Error(detailText(data, 'Request failed'));
  return data;
}

function _staleDraft(err) {
  showToast(err.message || 'Already changed', { duration: 6000 });
  _agentPendingChanged();
  _loadEmails();
}

async function _discardAgentDraft(it, subject) {
  const ok = await styledConfirm(`Discard the agent's email "${subject}"? Nothing is sent.`, { confirmText: 'Discard', cancelText: 'Keep', danger: true });
  if (!ok) return;
  try {
    await _pendingCall('DELETE', encodeURIComponent(it.id));
  } catch (err) {
    if (isStale(err)) { _staleDraft(err); return; }
    showToast(`Not discarded: ${err.message}`, { duration: 6000 });
    return;
  }
  _agentPendingChanged();
  _loadEmails();
  undoToastFor('Agent email discarded.', async () => {
      try { await _pendingCall('POST', `${encodeURIComponent(it.id)}/restore`); }
      catch (err) { showToast(`Not restored: ${err.message}`, { duration: 6000 }); return; }
      _agentPendingChanged();
      _loadEmails();
    });
}

async function _sendAgentDraft(it, subject, btn) {
  const to = it.to_addr || '(no recipient)';
  const ok = await styledConfirm(`Send "${subject}" to ${to}?`, { confirmText: 'Send', cancelText: 'Not yet' });
  if (!ok) return;
  btn.disabled = true;
  try {
    await _pendingCall('POST', `${encodeURIComponent(it.id)}/approve`);
  } catch (err) {
    if (isStale(err)) { _staleDraft(err); return; }
    btn.disabled = false;
    showToast(`Not sent: ${err.message}`, { duration: 6000 });
    return;
  }
  _agentPendingChanged();
  showToast('Sending now. It shows below until the mail server takes it.', { duration: 6000 });
  _loadEmails();
}

async function _editAgentDraft(it) {
  if (!state._docModule?.openEmailDraft) { showToast('The composer is not ready yet. Try again in a moment.', { duration: 6000 }); return; }
  const acct = it.account_id && (state._libAccounts || []).find(a => a && a.id === it.account_id);
  if (acct && state._libAccountId !== acct.id) {
    state._libAccountId = acct.id;
    _publishActiveAccount();
  }
  try {
    await state._docModule.openEmailDraft({
      to: it.to_addr || '', cc: it.cc || '', bcc: it.bcc || '', subject: it.subject || '',
      body: it.body || '', in_reply_to: it.in_reply_to || '', references: it.references || '',
    });
  } catch (err) {
    showToast(`Could not open the composer: ${errorText(err)}`, { duration: 6000 });
    return;
  }
  try { await _pendingCall('DELETE', encodeURIComponent(it.id)); } catch (err) { console.warn('pending draft not removed', err); }
  _agentPendingChanged();
  _loadEmails();
}

function _agentDraftCard(it) {
  const card = document.createElement('div');
  card.className = 'doclib-card memory-item email-agent-draft';
  card.dataset.pendingId = it.id;
  const subject = it.subject || '(no subject)';
  const content = document.createElement('div');
  content.style.cssText = 'flex:1;min-width:0;';
  const head = document.createElement('div');
  head.style.cssText = 'display:flex;align-items:center;gap:6px;min-width:0;';
  const title = _textEl('span', subject);
  title.className = 'memory-item-title';
  head.append(title, _scheduledTag(_AGENT_KIND_TAG[it.kind] || _AGENT_KIND_TAG.send));
  content.appendChild(head);
  const acct = it.account_id && (state._libAccounts || []).find(a => a && a.id === it.account_id);
  const meta = [`To: ${it.to_addr || '(no recipient)'}`];
  if (it.cc) meta.push(`Cc: ${it.cc}`);
  if (it.bcc) meta.push(`Bcc: ${it.bcc}`);
  if (acct) meta.push(`From: ${acct.name || acct.from_address || acct.imap_user || ''}`);
  const metaEl = _textEl('div', meta.join(' · '), 'font-size:calc(10px * var(--font-scale));opacity:max(0.7, var(--dim-min));margin-top:2px;overflow-wrap:anywhere;');
  metaEl.className = 'email-agent-draft-meta';
  content.appendChild(metaEl);
  const staged = parseTime(it.created_at);
  const expires = parseTime(it.expires_at);
  const when = [staged ? `Staged ${fmtDateTime(staged)}` : '',
    expires ? `expires ${fmtDateTime(expires)}` : ''].filter(Boolean).join(' · ');
  if (when) content.appendChild(_textEl('div', when, 'font-size:calc(10px * var(--font-scale));opacity:0.55;margin-top:1px;'));
  const body = _textEl('div', it.body || '', 'font-size:var(--text-xs);margin-top:4px;white-space:pre-wrap;overflow-wrap:anywhere;cursor:pointer;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;overflow:hidden;');
  body.className = 'email-agent-draft-body';
  body.title = 'Show the whole text';
  body.setAttribute('role', 'button');
  body.tabIndex = 0;
  body.setAttribute('aria-expanded', 'false');
  const toggleBody = () => {
    const open = body.getAttribute('aria-expanded') !== 'true';
    body.setAttribute('aria-expanded', String(open));
    body.style.webkitLineClamp = open ? 'unset' : '3';
    body.style.display = open ? 'block' : '-webkit-box';
    body.title = open ? 'Show less' : 'Show the whole text';
  };
  body.addEventListener('click', toggleBody);
  body.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleBody(); } });
  content.appendChild(body);
  card.appendChild(content);
  const actions = document.createElement('div');
  actions.className = 'memory-item-actions';
  actions.append(
    _scheduledBtn('Send', _AGENT_SEND_ICON, (btn) => _sendAgentDraft(it, subject, btn)),
    _scheduledBtn('Edit in the composer', _AGENT_EDIT_ICON, () => _editAgentDraft(it)),
    _scheduledBtn('Discard', _AGENT_DISCARD_ICON, () => _discardAgentDraft(it, subject)),
  );
  card.appendChild(actions);
  return card;
}

export async function _loadScheduled(grid, sp) {
  let items = [];
  let pending = [];
  let failed = false;
  try {
    const [schedRes, pendRes] = await Promise.all([
      fetch(`${API_BASE}/api/email/scheduled`, { credentials: 'same-origin' }),
      fetch(`${API_BASE}/api/email/pending`, { credentials: 'same-origin' }),
    ]);
    const data = schedRes.ok ? await schedRes.json() : { error: `HTTP ${schedRes.status}` };
    const pdata = pendRes.ok ? await pendRes.json() : { error: `HTTP ${pendRes.status}` };
    items = data.scheduled || [];
    pending = pdata.pending || [];
    failed = !!(data.error && pdata.error);
  } catch (_) {
    failed = true;
  }
  if (sp) sp.destroy();
  grid.innerHTML = '';
  state._agentPendingCount = pending.length;
  _syncScheduledFolderLabel(pending.length);
  const stats = document.getElementById('email-lib-stats');
  if (stats) stats.textContent = pending.length ? `${items.length} scheduled · ${pending.length} to approve` : `${items.length} scheduled`;
  _setEmailSyncStatus({
    updatedAt: new Date().toISOString(),
    source: 'local',
    loading: false,
  });

  if (failed) {
    grid.replaceChildren(errorState({ text: "Couldn't load scheduled emails.", onRetry: () => _loadEmails() }));
    return;
  }
  if (items.length === 0 && pending.length === 0) {
    grid.replaceChildren(emptyState({ icon: 'mail', text: 'No scheduled emails' }));
    return;
  }

  if (pending.length) {
    grid.appendChild(_createEmailDateHeader('Waiting for your approval'));
    for (const it of pending) grid.appendChild(_agentDraftCard(it));
    if (items.length) grid.appendChild(_createEmailDateHeader('Scheduled'));
  }

  for (const it of items) {
    const card = document.createElement('div');
    card.className = 'doclib-card memory-item';

    const sendDate = new Date(it.send_at);
    const dateStr = fmtDateTime(sendDate);

    const content = document.createElement('div');
    content.style.cssText = 'flex:1;min-width:0;';
    const subject = it.subject || '(no subject)';
    const toDisplay = it.to || '(no recipient)';

    content.innerHTML = `
      <div style="display:flex;align-items:center;gap:6px;">
        <span class="memory-item-title">${_esc(subject)}</span>
        ${it.status === 'failed' ? '<span style="font-size:calc(9px * var(--font-scale));color:var(--red);border:1px solid var(--red);padding:1px 4px;border-radius:4px;">FAILED</span>' : '<span style="font-size:calc(9px * var(--font-scale));opacity:max(0.6, var(--dim-min));border:1px solid var(--border);padding:1px 4px;border-radius:4px;">PENDING</span>'}
      </div>
      <div style="font-size:calc(10px * var(--font-scale));opacity:max(0.7, var(--dim-min));margin-top:2px;">
        To: ${_esc(toDisplay)} · Sends ${_esc(dateStr)}
      </div>
      ${it.error ? `<div style="font-size:calc(10px * var(--font-scale));color:var(--red);margin-top:2px;">${_esc(it.error)}</div>` : ''}
    `;
    card.appendChild(content);

    const cancelBtn = document.createElement('button');
    cancelBtn.className = 'memory-item-btn';
    cancelBtn.title = 'Cancel scheduled send';
    cancelBtn.innerHTML = icon('x', { size: 14 });
    cancelBtn.addEventListener('click', async (e) => {
      e.stopPropagation();
      const { styledConfirm } = await import('../ui/widgets/ui.js?v=20261027b9');
      const ok = await styledConfirm(`Cancel scheduled email "${subject}"?`, { confirmText: 'Cancel Send', cancelText: 'Keep', danger: true });
      if (!ok) return;
      try {
        await fetch(`${API_BASE}/api/email/scheduled/${it.id}`, { method: 'DELETE' });
        _loadEmails();
      } catch (err) { console.error(err); }
    });
    const actionsWrap = document.createElement('div');
    actionsWrap.className = 'memory-item-actions';
    actionsWrap.appendChild(cancelBtn);
    card.appendChild(actionsWrap);

    grid.appendChild(card);
  }
}
