import spinnerModule from '../ui/widgets/spinner.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { showToast } from '../ui/widgets/ui.js?v=20261027b9';
import { state } from './state.js';
import { _esc } from './utils.js';
import { fmtDateTime, snoozePresets, localDateTimeInput } from '../ui/widgets/fmtTime.js';
import { dateField } from '../ui/widgets/dateField.js';
import { emailAiReady, noEmailModelToastOpts, createReplyReminder, sharedGetJson } from './shared.js';
import { _snapEmailModalToLeftSidebar, _translateEmail } from './index.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';
import Storage from '../ui/boot/storage.js';
import { apiJson } from '../ui/boot/http.js';
import { saveNote } from '../chat/quickAdd.js';
import { placeNear, PLACE_MARGIN } from '../ui/widgets/placement.js';

const API_BASE = window.location.origin;

export function _aiReplyIcon(data) {
  return icon('sparkles', { size: 14, cls: 'email-ai-reply-icon' });
}

function _summaryIcon(data) {
  const color = data?.cached_summary ? 'var(--accent-primary)' : 'currentColor';
  return icon(CONCEPT.ai, { size: 14, attrs: `style="color:${color}"` });
}

async function _emailTranslateLanguage() {
  try {
    const cfg = await sharedGetJson(`${API_BASE}/api/email/config`);
    return cfg?.email_translate_language || 'English';
  } catch (_) {
    return 'English';
  }
}

async function _runAiReplyFromButton(btn, em, data, mode, noteHint = '') {
  _snapEmailModalToLeftSidebar(btn.closest('.modal'));
  btn.disabled = true;
  const orig = btn.innerHTML;
  let wp = null;
  try {
    wp = spinnerModule.createWhirlpool(14);
    wp.element.style.cssText = 'width:14px;height:14px;display:inline-block;vertical-align:middle;position:relative;top:-2px;';
    btn.innerHTML = '';
    btn.appendChild(wp.element);
  } catch (_) {}
  try {
    if (state._onEmailClick) {
      return await state._onEmailClick({ email: em, emailData: data, mode, noteHint });
    }
    return false;
  } finally {
    try { wp && wp.stop(); } catch (_) {}
    btn.disabled = false;
    btn.innerHTML = orig;
  }
}

const _AI_REPLY_CONTEXT_DRAFT_PREFIX = 'outis:email-ai-reply-context:v2:';
let _aiReplyChoiceOutsideClose = null;

function _aiReplyContextDraftKey(em, data) {
  const accountId = data?.account_id || em?.account_id || state._libAccountId || '';
  const folder = data?.folder || em?.folder || state._libFolder || 'INBOX';
  const uid = data?.uid || em?.uid || data?.message_id || em?.message_id || '';
  if (!uid) return '';
  return _AI_REPLY_CONTEXT_DRAFT_PREFIX
    + [accountId, folder, uid].map(value => encodeURIComponent(String(value || ''))).join(':');
}

function _loadAiReplyContextDraft(key) {
  if (!key) return '';
  return Storage.get(key) || '';
}

function _saveAiReplyContextDraft(key, value) {
  if (!key) return;
  const text = String(value || '');
  if (text.trim()) Storage.set(key, text);
  else Storage.remove(key);
}

function _clearAiReplyContextDraft(key) {
  if (!key) return;
  Storage.remove(key);
}

function _closeAiReplyChoice() {
  if (_aiReplyChoiceOutsideClose) {
    document.removeEventListener('click', _aiReplyChoiceOutsideClose, true);
    _aiReplyChoiceOutsideClose = null;
  }
  document.querySelectorAll('.email-ai-reply-choice').forEach(el => {
    const input = el.querySelector('[data-note-input]');
    _saveAiReplyContextDraft(el.dataset.contextDraftKey || '', input?.value || '');
    el.remove();
  });
}

function _showAiReplyChoice(btn, em, data, positionAnchor = btn) {
  _closeAiReplyChoice();
  const menu = document.createElement('div');
  menu.className = 'email-ai-reply-choice';
  menu.style.cssText = [
    'position:fixed',
    `max-width:${Math.min(220, window.innerWidth - 2 * PLACE_MARGIN)}px`,
    `max-height:${window.innerHeight - 2 * PLACE_MARGIN}px`,
    'overflow:auto',
    'box-sizing:border-box',
    `z-index:${topPortalZ()}`,
    'display:flex',
    'gap:6px',
    'padding:6px',
    'background:var(--bg)',
    'border:1px solid var(--border)',
    'border-radius:7px',
    'box-shadow:0 8px 24px rgba(0,0,0,.28)',
  ].join(';');
  menu.innerHTML = `
    <div class="email-ai-reply-row" style="display:flex;flex-direction:column;gap:6px;min-width:180px;">
      <textarea data-note-input rows="2" placeholder="Context (optional)" style="width:100%;box-sizing:border-box;resize:vertical;min-height:42px;font-family:inherit;font-size:var(--text-xs);padding:5px 6px;border-radius:5px;border:1px solid var(--border);background:var(--panel);color:var(--fg);"></textarea>
      <div style="display:flex;align-items:center;gap:4px;">
        <button class="memory-toolbar-btn" data-mode="ai-reply-fast" title="Draft reply" style="display:inline-flex;align-items:center;justify-content:center;gap:5px;flex:1;">
          ${icon('sparkles', { size: 11, attrs: 'style="color:var(--accent);"' })}
          Submit
        </button>
      </div>
    </div>
  `;
  const noteInput = menu.querySelector('[data-note-input]');
  const contextDraftKey = _aiReplyContextDraftKey(em, data);
  menu.dataset.contextDraftKey = contextDraftKey;
  noteInput.value = _loadAiReplyContextDraft(contextDraftKey);
  noteInput.addEventListener('input', () => {
    _saveAiReplyContextDraft(contextDraftKey, noteInput.value || '');
  });
  setTimeout(() => noteInput.focus(), 0);
  menu.addEventListener('click', async (ev) => {
    const choice = ev.target.closest('[data-mode]');
    if (!choice) return;
    ev.preventDefault();
    ev.stopPropagation();
    const mode = choice.getAttribute('data-mode') || 'ai-reply-fast';
    const noteHint = (noteInput.value || '').trim();
    _saveAiReplyContextDraft(contextDraftKey, noteInput.value || '');
    _closeAiReplyChoice();
    const draftOpened = await _runAiReplyFromButton(btn, em, data, mode, noteHint);
    if (draftOpened === true) _clearAiReplyContextDraft(contextDraftKey);
  });
  menu.addEventListener('mousedown', (ev) => ev.stopPropagation());
  document.body.appendChild(menu);
  placeNear(positionAnchor, menu, { gap: 6 });
  const outsideClose = (ev) => {
    if (menu.contains(ev.target)) return;
    document.removeEventListener('click', outsideClose, true);
    if (_aiReplyChoiceOutsideClose === outsideClose) _aiReplyChoiceOutsideClose = null;
    _closeAiReplyChoice();
  };
  _aiReplyChoiceOutsideClose = outsideClose;
  setTimeout(() => {
    if (_aiReplyChoiceOutsideClose === outsideClose) {
      document.addEventListener('click', outsideClose, true);
    }
  }, 0);
}

export async function _handleAiReplyButton(ev, em, data, positionAnchor = ev.currentTarget) {
  ev.stopPropagation();
  const btn = ev.currentTarget;
  if (data?.cached_ai_reply && !btn.dataset.shownOnce) {
    btn.dataset.shownOnce = '1';
    _runAiReplyFromButton(btn, em, data, 'ai-reply');
    return;
  }
  const ai = await emailAiReady();
  if (!ai.ready) {
    showToast(ai.error || 'No model is set for email AI.', noEmailModelToastOpts());
    return;
  }
  if (data?.cached_ai_reply) {
    data.cached_ai_reply = null;
    btn.dataset.shownOnce = '';
  }
  _showAiReplyChoice(btn, em, data, positionAnchor);
}

export function _hasMultipleRecipients(data) {
  const myAddress = (window._myEmailAddress || '').toLowerCase();
  const extractEmails = (str) => {
    if (!str) return [];
    return str.split(',')
      .map(s => {
        const m = s.match(/<([^>]+)>/);
        return (m ? m[1] : s).trim().toLowerCase();
      })
      .filter(e => e && e !== myAddress);
  };
  const recipients = new Set([
    ...extractEmails(data.to),
    ...extractEmails(data.cc),
  ]);
  if (data.from_address && data.from_address.toLowerCase() !== myAddress) {
    recipients.add(data.from_address.toLowerCase());
  }
  return recipients.size > 1;
}


export function _showEmailTranslateSubmenu(reader, parentDropdown) {
  parentDropdown.innerHTML = '';
  const header = document.createElement('div');
  header.className = 'dropdown-item-compact';
  header.style.cssText = 'opacity:0.5;font-size:calc(10px * var(--font-scale));pointer-events:none;text-transform:uppercase;letter-spacing:0.5px;padding-top:6px;';
  header.innerHTML = '<span>Translate to</span>';
  parentDropdown.appendChild(header);

  const customRow = document.createElement('div');
  customRow.className = 'dropdown-item-compact email-translate-custom-row';
  customRow.style.cssText = 'display:flex;gap:5px;align-items:center;padding:5px 7px;cursor:default;';
  customRow.innerHTML = `
    <input type="text" class="email-translate-custom-input" placeholder="Write language..." style="min-width:0;width:136px;height:26px;border:1px solid var(--border);border-radius:6px;background:var(--bg);color:var(--fg);font:inherit;font-size:var(--text-xs);padding:0 7px;">
    <button type="button" class="email-translate-custom-go" style="height:26px;padding:0 8px;border:1px solid var(--border);border-radius:6px;background:color-mix(in srgb, var(--fg) 5%, transparent);color:inherit;font:inherit;font-size:var(--text-xs);cursor:pointer;">Go</button>
  `;
  parentDropdown.appendChild(customRow);
  const input = customRow.querySelector('.email-translate-custom-input');
  const go = customRow.querySelector('.email-translate-custom-go');
  const runCustom = async () => {
    const language = (input?.value || '').trim();
    if (!language) {
      input?.focus();
      return;
    }
    parentDropdown.remove();
    await _translateEmail(reader, language);
  };
  customRow.addEventListener('click', e => e.stopPropagation());
  go?.addEventListener('click', async e => {
    e.stopPropagation();
    await runCustom();
  });
  input?.addEventListener('keydown', async e => {
    if (e.key === 'Enter') {
      e.preventDefault();
      e.stopPropagation();
      await runCustom();
    }
  });
  _emailTranslateLanguage().then(language => {
    if (input && !input.value) input.value = language || 'English';
  }).catch(() => {});

  const languages = ['English', 'Swedish', 'Japanese', 'Spanish', 'French', 'German'];
  for (const language of languages) {
    const item = document.createElement('div');
    item.className = 'dropdown-item-compact';
    item.innerHTML = `<span>${language}</span>`;
    item.addEventListener('click', async (e) => {
      e.stopPropagation();
      parentDropdown.remove();
      await _translateEmail(reader, language);
    });
    parentDropdown.appendChild(item);
  }
}

// ── Reminder submenu (used by both email menus) ─────────────────
export function _showLibRemindSubmenu(em, parentDropdown) {
  parentDropdown.innerHTML = '';
  const header = document.createElement('div');
  header.className = 'dropdown-item-compact';
  header.style.cssText = 'opacity:0.5;font-size:calc(10px * var(--font-scale));pointer-events:none;text-transform:uppercase;letter-spacing:0.5px;padding-top:6px;';
  header.innerHTML = '<span>Remind me</span>';
  parentDropdown.appendChild(header);

  const presets = snoozePresets();
  const tomorrow = presets[1].date;
  for (const p of presets) {
    const item = document.createElement('div');
    item.className = 'dropdown-item-compact';
    item.innerHTML = `<span>${p.label}</span><span style="margin-left:auto;opacity:max(0.5, var(--dim-min));font-size:calc(10px * var(--font-scale));">${p.sub}</span>`;
    item.addEventListener('click', async (e) => {
      e.stopPropagation();
      parentDropdown.remove();
      await _createEmailReplyReminder(em, p.date);
    });
    parentDropdown.appendChild(item);
  }
  const customItem = document.createElement('div');
  customItem.className = 'dropdown-item-compact';
  customItem.innerHTML = '<span>Pick date and time…</span>';
  customItem.addEventListener('click', (e) => {
    e.stopPropagation();
    parentDropdown.remove();
    const tmp = document.createElement('input');
    tmp.type = 'datetime-local';
    tmp.value = localDateTimeInput(tomorrow);
    tmp.setAttribute('aria-label', 'Reminder');
    document.body.appendChild(tmp);
    const text = dateField(tmp);
    const box = tmp.parentElement;
    box.style.cssText = 'position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);z-index:99999;padding:8px;background:var(--bg);border:1px solid var(--border);border-radius:6px;font-size:var(--text-md);';
    text.focus();
    if (typeof tmp.showPicker === 'function') { try { tmp.showPicker(); } catch {} }
    tmp.addEventListener('change', async () => {
      if (tmp.value) await _createEmailReplyReminder(em, new Date(tmp.value));
      box.remove();
    });
    box.addEventListener('focusout', (ev) => { if (!box.contains(ev.relatedTarget)) setTimeout(() => box.remove(), 200); });
  });
  parentDropdown.appendChild(customItem);
  const noteItem = document.createElement('div');
  noteItem.className = 'dropdown-item-compact';
  noteItem.innerHTML = '<span>Note</span>';
  noteItem.addEventListener('click', (e) => {
    e.stopPropagation();
    parentDropdown.remove();
    _promptEmailNote(em);
  });
  parentDropdown.appendChild(noteItem);
}

function _promptEmailNote(em) {
  const overlay = document.createElement('div');
  overlay.style.cssText = 'position:fixed;inset:0;z-index:99998;background:rgba(0,0,0,0.45);display:flex;align-items:center;justify-content:center;padding:16px;';
  const card = document.createElement('div');
  card.style.cssText = 'background:var(--bg);border:1px solid var(--border);border-radius:8px;padding:14px;min-width:280px;max-width:min(420px, 92vw);display:flex;flex-direction:column;gap:8px;box-shadow:0 12px 32px rgba(0,0,0,0.4);';
  const subject = em.subject || '(no subject)';
  card.innerHTML = `
    <div style="font-size:var(--text-xs);opacity:max(0.6, var(--dim-min));">Note about ${_esc(subject)}</div>
    <textarea data-note placeholder="Write your note…" rows="4" style="resize:vertical;min-height:80px;font-family:inherit;font-size:var(--text-sm);padding:7px 8px;border-radius:6px;border:1px solid var(--border);background:var(--panel);color:var(--fg);box-sizing:border-box;width:100%;"></textarea>
    <div class="email-note-actions" style="display:flex;gap:6px;justify-content:flex-end;">
      <button class="memory-toolbar-btn" data-act="cancel">${icon('x', { size: 11, attrs: 'style="vertical-align:-1px;margin-right:4px;"' })}Cancel</button>
      <button class="memory-toolbar-btn active" data-act="save">${icon('file-text', { size: 11, attrs: 'style="vertical-align:-1px;margin-right:4px;"' })}Save</button>
    </div>
  `;
  overlay.appendChild(card);
  document.body.appendChild(overlay);
  const ta = card.querySelector('[data-note]');
  setTimeout(() => ta.focus(), 0);
  const close = () => overlay.remove();
  overlay.addEventListener('click', (ev) => { if (ev.target === overlay) close(); });
  card.querySelector('[data-act="cancel"]').addEventListener('click', close);
  card.querySelector('[data-act="save"]').addEventListener('click', async () => {
    const text = (ta.value || '').trim();
    if (!text) { ta.focus(); return; }
    close();
    await _saveEmailNote(em, text);
  });
  ta.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') close();
    else if ((ev.ctrlKey || ev.metaKey) && ev.key === 'Enter') card.querySelector('[data-act="save"]').click();
  });
}

async function _createEmailReplyReminder(em, dueDate) {
  try {
    await createReplyReminder(em, dueDate, { folder: state._libFolder || 'INBOX' });
  } catch (e) {
    const { showError } = await import('../ui/widgets/ui.js?v=20261027b9');
    showError('Failed to create reminder');
    return;
  }
  const fmt = fmtDateTime(dueDate);
  showToast(`Reminder set for ${fmt}`);
}

async function _saveEmailNote(em, text) {
  const subject = em.subject || '(no subject)';
  const folder = state._libFolder || 'INBOX';
  let out;
  const deepLink = `${window.location.origin}/#email=${encodeURIComponent(folder)}:${em.uid}`;
  try {
    out = await saveNote(`Reply: ${subject}`, `${text}\n\n[Open the email](${deepLink})\n`, { set: { source: 'email' } });
  } catch (e) {
    const { showError } = await import('../ui/widgets/ui.js?v=20261027b9');
    showError('Failed to save note');
    return;
  }
  showToast(`Added ${out.label}: ${out.title}`, { action: 'Open', onAction: out.open, replay: { kind: 'open-page', args: { path: out.path, id: out.id } } });
}
