import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { byId as el } from './dom.js';
import { settingsSnapshot } from './cards.js';
import { postSetting } from './postSetting.js';
import { renderError, friendlyError } from '../ui/widgets/panelStates.js';
import { compactTable } from './kit.js';
import { onSettingsChanged } from './bus.js';
import { whenPageShown } from './lazy.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { copyText } from '../ui/widgets/clipboard.js';
import { debounce } from '../ui/widgets/timing.js';
import { logStatusGroup, logStatusLabel } from './notifyLogStatus.js';

const WEBHOOK_PRESET_TEMPLATES = {
  discord_webhook: '{"embeds": [{"title": "{{title}}", "description": "{{message}}", "color": 5793266}]}',
};
const COPY_ICON = icon('copy', { size: 12 });
const DONE_ICON = icon('check', { size: 12 });

let _logs = [];
let _logAbort = null;
let _settings = {};
let _status = null;

function _say(text, isError) {
  const msg = el('set-notify-msg');
  if (!msg) return;
  msg.textContent = text || '';
  msg.style.color = isError ? 'var(--red)' : 'var(--fg)';
}

async function _save(patch, okText = 'Saved') {
  const err = await postSetting(patch, { source: 'notifications-page' });
  _say(err || okText, !!err);
  if (!err) Object.assign(_settings, patch);
  return !err;
}

function _picked() {
  return [...document.querySelectorAll('.set-notify-channel')].filter(b => b.checked).map(b => b.dataset.channel);
}

let _webhookSetup = false;

function _syncRows() {
  const on = new Set(_picked());
  if (_webhookSetup) on.add('webhook');
  const rows = {
    email: ['set-notify-email-from-row', 'set-notify-email-to-row'],
    webhook: ['set-notify-webhook-intg-row', 'set-notify-webhook-template-row'],
  };
  for (const [channel, ids] of Object.entries(rows)) {
    ids.forEach(id => {
      const row = el(id);
      if (!row) return;
      row.hidden = !on.has(channel);
      row.style.display = row.hidden ? 'none' : '';
    });
  }
}

function _renderChannels(status) {
  const picked = new Set(status.picked || []);
  document.querySelectorAll('.set-notify-channel').forEach(box => {
    const ch = box.dataset.channel;
    const info = (status.channels || {})[ch] || { available: true };
    box.checked = picked.has(ch);
    box.disabled = !info.available && !box.checked;
    if (ch === 'webhook') _webhookSetup = !info.available && (info.targets || 0) > 0;
    const hint = el(`set-notify-ch-${ch}-hint`);
    if (hint) {
      if (!hint.dataset.base) hint.dataset.base = hint.textContent;
      hint.textContent = info.available ? hint.dataset.base : (info.reason || hint.dataset.base);
    }
  });
  _syncRows();
}

function _syncPhoneDesktop() {
  const box = el('set-notify-phone-desktop');
  const row = el('set-notify-phone-desktop-row');
  if (box) box.checked = _settings.notify_phone_when_desktop_active === true;
  if (row) {
    row.hidden = !_picked().includes('app');
    row.style.display = row.hidden ? 'none' : '';
  }
}

// Checklist as compact table. Security sources say why they matter.
const SOURCE_HINT = {
  vault: 'Best kept on.',
};
function _securityWarning(status) {
  const off = (status.sources || []).filter(s => s.group === 'security' && !s.on);
  if (!(status.picked || []).length) return 'No channel is on: security alerts (revealed keys, wrong passwords, system status) reach you nowhere. Their records stay in the Keys audit log and System status.';
  if (!off.length) return '';
  return `Off: ${off.map(s => s.label.split(':')[0]).join(', ')}. ${off.some(s => s.id === 'vault') ? 'A key shown or copied, or a wrong unlock password, will not reach you (the Keys audit log still lists it).' : 'You will not be told when these change.'}`;
}
function _syncSecurityWarning(host, status) {
  const line = host.querySelector('#set-notify-security-warn');
  if (!line) return;
  const text = _securityWarning(status);
  line.textContent = text;
  line.hidden = !text;
  line.style.display = text ? '' : 'none';
}

function _sourceHint(src, status) {
  if (SOURCE_HINT[src.id]) return SOURCE_HINT[src.id];
  if (src.id !== 'reminders' || src.value !== 'auto') return '';
  return status.ticktick_connected ? 'automatic: off, TickTick is connected' : 'automatic: on until TickTick is connected';
}

function _syncAutoButton(host, src) {
  const btn = host.querySelector(`#set-notify-src-${CSS.escape(src.id)}-auto`);
  if (!btn) return;
  const hide = src.value === 'auto';
  btn.hidden = hide;
  btn.style.display = hide ? 'none' : '';
}

function _updateSourceRows(host, status) {
  for (const src of status.sources || []) {
    const box = host.querySelector(`#set-notify-src-${CSS.escape(src.id)}`);
    if (box) box.checked = !!src.on;
    _syncAutoButton(host, src);
    const label = host.querySelector(`label[for="set-notify-src-${CSS.escape(src.id)}"]`);
    if (!label) continue;
    const text = _sourceHint(src, status);
    let hint = label.querySelector('.vis-hint');
    if (!text) { if (hint) label.textContent = src.label; continue; }
    if (!hint) {
      hint = Object.assign(document.createElement('span'), { className: 'vis-hint' });
      label.append(' ', hint);
    }
    hint.textContent = text;
  }
  _syncSecurityWarning(host, status);
}

function _renderSources(status) {
  const host = el('set-notify-sources');
  if (!host) return;
  const key = JSON.stringify((status.sources || []).map(s => [s.id, s.label]));
  if (host.dataset.rendered === key && host.firstChild) { _updateSourceRows(host, status); return; }
  host.dataset.rendered = key;
  host.replaceChildren();
  const rows = [];
  const security = [];
  for (const src of status.sources || []) {
    const text = document.createElement('label');
    text.htmlFor = `set-notify-src-${src.id}`;
    text.className = 'set-notify-src-label';
    text.textContent = src.label;
    const hintText = _sourceHint(src, status);
    if (hintText) {
      const hint = document.createElement('span');
      hint.className = 'vis-hint';
      hint.textContent = hintText;
      text.append(' ', hint);
    }
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.id = `set-notify-src-${src.id}`;
    box.dataset.source = src.id;
    box.checked = !!src.on;
    box.setAttribute('aria-label', `Send ${src.label}`);
    const sw = document.createElement('label');
    sw.className = 'admin-switch';
    sw.append(box, Object.assign(document.createElement('span'), { className: 'admin-slider' }));
    let send = sw;
    if (src.id === 'reminders') {
      const auto = document.createElement('button');
      auto.type = 'button';
      auto.className = 'admin-btn-sm';
      auto.id = `set-notify-src-${src.id}-auto`;
      auto.textContent = 'Reset to automatic';
      auto.title = 'Automatic: reminders on until TickTick is connected, then its apps remind you';
      auto.addEventListener('click', async () => {
        let saved = _settings.notify_sources || {};
        try { saved = (await apiJson('/api/auth/settings')).notify_sources || saved; } catch (_) { /* keep */ }
        if (!(await _save({ notify_sources: { ...saved, [src.id]: 'auto' } }))) return;
        try { _renderSources(await apiJson('/api/notifications/status')); } catch (_) {}
      });
      send = document.createElement('span');
      send.className = 'set-row-control-inline';
      send.append(sw, auto);
    }
    (src.group === 'security' ? security : rows).push({ attrs: { 'data-source-row': src.id }, cells: { source: text, send } });
    box.addEventListener('change', async () => {
      let saved = _settings.notify_sources || {};
      try { saved = (await apiJson('/api/auth/settings')).notify_sources || saved; } catch (_) { /* keep */ }
      const next = { ...saved, [src.id]: box.checked };
      if (!(await _save({ notify_sources: next }))) { box.checked = !box.checked; return; }
      try { _renderSources(await apiJson('/api/notifications/status')); } catch (_) {}
    });
  }
  const columns = [{ key: 'source', label: 'Source' }, { key: 'send', label: 'Send', class: 'set-col-switch' }];
  if (security.length) {
    host.appendChild(compactTable({ label: 'Security alerts', columns: [{ ...columns[0], label: 'Security alerts' }, columns[1]], rows: security }));
    const warn = Object.assign(document.createElement('p'), { id: 'set-notify-security-warn', className: 'vis-hint setup-chain-warn' });
    warn.setAttribute('role', 'status');
    host.appendChild(warn);
    _syncSecurityWarning(host, status);
  }
  host.appendChild(compactTable({ label: 'What sends notifications', columns, rows }));
  for (const src of status.sources || []) _syncAutoButton(host, src);
}

async function _fillEmailAccounts() {
  const sel = el('set-notify-email-account');
  if (!sel) return;
  let accounts = [];
  try {
    const data = await apiJson('/api/email/accounts');
    accounts = (data.accounts || []).filter(a => a.smtp_host && a.smtp_user
      && (a.has_smtp_password || a.oauth_provider === 'google'));
  } catch (_) {}
  sel.replaceChildren();
  const first = document.createElement('option');
  first.value = '';
  first.textContent = accounts.length ? 'Default account' : 'No account with SMTP';
  sel.appendChild(first);
  for (const a of accounts) {
    const opt = document.createElement('option');
    opt.value = a.id;
    opt.textContent = (a.name || a.from_address || a.imap_user || 'Unnamed') + (a.is_default ? ' (default)' : '');
    sel.appendChild(opt);
  }
  sel.value = accounts.some(a => a.id === _settings.notify_email_account_id) ? _settings.notify_email_account_id : '';
}

let _integrations = [];
async function _fillWebhooks() {
  const sel = el('set-notify-webhook-intg');
  if (!sel) return;
  try {
    const data = await apiJson('/api/auth/integrations');
    _integrations = (data.integrations || []).filter(i => i.base_url && i.enabled !== false);
  } catch (_) { _integrations = []; }
  sel.replaceChildren();
  const first = document.createElement('option');
  first.value = '';
  first.textContent = _integrations.length ? 'Pick an integration' : 'No integrations configured';
  sel.appendChild(first);
  for (const i of _integrations) {
    const opt = document.createElement('option');
    opt.value = i.id;
    opt.textContent = i.name || i.id;
    sel.appendChild(opt);
  }
  sel.value = _integrations.some(i => i.id === _settings.notify_webhook_integration_id)
    ? _settings.notify_webhook_integration_id : '';
}

/** Reload settings, channel availability, log. */
export async function refreshNotifications() {
  if (!el('set-notify-channels-card')) return;
  try {
    _settings = await settingsSnapshot();
    const status = await apiJson('/api/notifications/status');
    _status = status;
    _renderChannels(status);
    _syncPhoneDesktop();
    _renderSources(status);
  } catch (err) {
    _say(friendlyError(err, 'The notification settings could not be loaded (admin only).'), true);
    return;
  }
  const to = el('set-notify-email-to');
  if (to && document.activeElement !== to) to.value = _settings.notify_email_to || '';
  const tpl = el('set-notify-webhook-template');
  if (tpl && document.activeElement !== tpl) tpl.value = _settings.notify_webhook_payload_template || '';
  await Promise.all([_fillEmailAccounts(), _fillWebhooks()]);
  loadNotificationLog();
}

async function _copy(text) {
  try { return await copyText(text); } catch (_) { return false; }
}

function _sourceOf(note) {
  const id = String(note.automation_id || '');
  return id.startsWith('notify:') ? id.slice(7) : (id ? 'automation' : '');
}

function renderNotificationLog() {
  const host = el('notification-log-container');
  if (!host) return;
  const status = el('notification-log-status-select')?.value || 'ALL';
  const query = (el('notification-log-search-input')?.value || '').trim().toLowerCase();
  let rows = _logs;
  if (status !== 'ALL') rows = rows.filter(n => logStatusGroup(n.status) === status);
  if (query) {
    rows = rows.filter(n => [n.automation_name, n.status, n.body, n.automation_id]
      .some(v => String(v || '').toLowerCase().includes(query)));
  }
  host.replaceChildren();
  if (!rows.length) {
    const empty = document.createElement('div');
    empty.className = 'settings-system-logs-placeholder';
    empty.textContent = _logs.length ? 'No notifications match the filters.' : 'No notifications recorded yet.';
    host.appendChild(empty);
    return;
  }
  const frag = document.createDocumentFragment();
  for (const note of rows) {
    const entry = document.createElement('article');
    entry.className = `notification-log-entry notification-log-${logStatusGroup(note.status)}`;
    const heading = document.createElement('div');
    heading.className = 'notification-log-heading';
    const name = document.createElement('strong');
    name.className = 'notification-log-automation';
    name.textContent = note.automation_name || 'Notification';
    const badge = document.createElement('span');
    badge.className = 'notification-log-status';
    badge.textContent = logStatusLabel(note.status);
    heading.append(name, badge);
    const meta = document.createElement('div');
    meta.className = 'notification-log-meta';
    const date = note.timestamp ? new Date(note.timestamp) : null;
    const bits = [];
    if (date && !Number.isNaN(date.getTime())) bits.push(fmtDateTime(date));
    const source = _sourceOf(note);
    if (source) bits.push(source.replace(/_/g, ' '));
    meta.textContent = bits.join(' · ');
    entry.append(heading, meta);
    if (note.body) {
      const body = document.createElement('div');
      body.className = 'notification-log-body';
      const text = document.createElement('span');
      text.className = 'notification-log-body-text';
      text.textContent = note.body;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'notification-log-copy';
      btn.title = 'Copy notification';
      btn.setAttribute('aria-label', 'Copy notification');
      btn.innerHTML = COPY_ICON;
      btn.addEventListener('click', async (event) => {
        event.stopPropagation();
        const ok = await _copy(note.body);
        btn.innerHTML = ok ? DONE_ICON : COPY_ICON;
        btn.title = ok ? 'Copied' : 'Could not copy';
        btn.classList.toggle('copied', ok);
        setTimeout(() => { btn.innerHTML = COPY_ICON; btn.title = 'Copy notification'; btn.classList.remove('copied'); }, 1400);
      });
      body.append(text, btn);
      entry.appendChild(body);
    }
    frag.appendChild(entry);
  }
  host.appendChild(frag);
}

export async function loadNotificationLog() {
  const host = el('notification-log-container');
  if (!host) return;
  if (_logAbort) _logAbort.abort();
  _logAbort = new AbortController();
  const { signal } = _logAbort;
  try {
    const data = await apiJson('/api/automations/notification-logs?limit=500', { signal });
    _logs = Array.isArray(data.notifications) ? data.notifications : [];
    renderNotificationLog();
  } catch (err) {
    if (err.name === 'AbortError') return;
    renderError(host, { text: 'The notification log could not be loaded.', error: err, onRetry: () => loadNotificationLog() });
  } finally {
    if (_logAbort?.signal === signal) _logAbort = null;
  }
}

async function _test() {
  const btn = el('set-notify-test-btn');
  const msg = el('set-notify-test-msg');
  if (btn) btn.disabled = true;
  if (msg) { msg.textContent = 'Sending'; msg.style.color = 'var(--fg)'; }
  try {
    const data = await apiJson('/api/notifications/test', { body: {} });
    const errors = Object.entries(data.errors || {});
    const parts = [];
    if ((data.sent || []).length) parts.push('Sent to ' + data.sent.join(', '));
    if (errors.length) parts.push('Not sent: ' + errors.map(([c, e]) => `${c} (${e})`).join('; '));
    if (!parts.length) parts.push('No channel is on.');
    if (msg) { msg.textContent = parts.join('. '); msg.style.color = errors.length ? 'var(--red)' : 'var(--fg)'; }
    loadNotificationLog();
  } catch (err) {
    if (msg) { msg.textContent = 'Failed: ' + err.message; msg.style.color = 'var(--red)'; }
  } finally {
    if (btn) btn.disabled = false;
  }
}

function _debounced(input, fn) {
  input.addEventListener('input', debounce(() => fn(), 600));
}

export function initNotificationSettings() {
  const card = el('set-notify-channels-card');
  if (!card || card.dataset.bound === '1') return;
  card.dataset.bound = '1';
  document.querySelectorAll('.set-notify-channel').forEach(box => {
    box.addEventListener('change', async () => {
      const channels = _picked();
      if (!(await _save({ notify_channels: channels }))) { box.checked = !box.checked; return; }
      _syncRows();
      _syncPhoneDesktop();
      try { window.dispatchEvent(new CustomEvent('outis-notify-channels-changed', { detail: { channels } })); } catch (_) {}
    });
  });
  const phoneDesktop = el('set-notify-phone-desktop');
  phoneDesktop?.addEventListener('change', async () => {
    if (!(await _save({ notify_phone_when_desktop_active: phoneDesktop.checked }))) phoneDesktop.checked = !phoneDesktop.checked;
  });
  const to = el('set-notify-email-to');
  if (to) _debounced(to, () => _save({ notify_email_to: to.value.trim() }));
  el('set-notify-email-account')?.addEventListener('change', e => _save({ notify_email_account_id: e.target.value || '' }));
  const tpl = el('set-notify-webhook-template');
  const recheckChannels = async () => {
    try { _status = { ..._status, ...(await apiJson('/api/notifications/status')) }; _renderChannels(_status); } catch (_) {}
  };
  el('set-notify-webhook-intg')?.addEventListener('change', async e => {
    await _save({ notify_webhook_integration_id: e.target.value || '' });
    const intg = _integrations.find(i => i.id === e.target.value);
    const preset = WEBHOOK_PRESET_TEMPLATES[intg?.preset] || '';
    if (tpl && !tpl.value.trim() && preset) {
      tpl.value = preset;
      await _save({ notify_webhook_payload_template: preset });
    }
    recheckChannels();
  });
  if (tpl) _debounced(tpl, async () => { if (await _save({ notify_webhook_payload_template: tpl.value.trim() })) recheckChannels(); });
  el('set-notify-test-btn')?.addEventListener('click', _test);
  el('notification-log-refresh-btn')?.addEventListener('click', loadNotificationLog);
  el('notification-log-status-select')?.addEventListener('change', renderNotificationLog);
  el('notification-log-search-input')?.addEventListener('input', renderNotificationLog);
  card.querySelectorAll('[data-settings-goto]').forEach(link => link.addEventListener('click', e => {
    e.preventDefault();
    document.querySelector(`[data-settings-tab="${e.currentTarget.dataset.settingsGoto}"]`)?.click();
  }));
  document.addEventListener('outis:settings-panel-activated', event => {
    if (event?.detail?.tab === 'notifications') refreshNotifications();
  });
  window.addEventListener('outis-integrations-changed', () => refreshNotifications());
  onSettingsChanged(({ keys, source }) => {
    if (source === 'notifications-page') return;
    if (keys.includes('*') || keys.some(k => k.startsWith('notify_'))) refreshNotifications();
  });
  document.addEventListener('outis:settings-reset', () => refreshNotifications());
  whenPageShown(card, refreshNotifications, 'notifications');
}
