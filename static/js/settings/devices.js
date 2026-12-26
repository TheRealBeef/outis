import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { relTime } from '../tasks/util.js';
import { emptyHtml, errorHtml, loadingHtml, errorText } from '../ui/widgets/panelStates.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

function _el(id) { return document.getElementById(id); }

function _say(text, error = false) {
  const msg = _el('settings-devices-msg');
  if (!msg) return;
  msg.textContent = text;
  msg.style.color = error ? 'var(--red)' : 'var(--fg)';
}

function _row(d) {
  const meta = [d.platform, d.app_version && `v${d.app_version}`, `last seen ${relTime(d.last_seen_at)}`, d.last_ip]
    .filter(Boolean).map(esc).join(' · ');
  const mark = d.current ? '<span class="admin-badge">This device</span>' : '';
  const rename = `<button class="admin-btn-sm" data-device-rename="${esc(d.id)}" data-device-name="${esc(d.name)}">Rename</button>`;
  const revoke = d.current ? '' : `<button class="admin-btn-sm" data-device-revoke="${esc(d.id)}" data-device-name="${esc(d.name)}">Revoke</button>`;
  return `<div class="admin-user-row settings-device-row" data-device-id="${esc(d.id)}">
    <div class="admin-user-info">
      <div style="flex:1;min-width:0;">
        <div class="admin-user-name">${esc(d.name || 'Device')} ${mark}</div>
        <div class="admin-toggle-sub">${meta}</div>
      </div>
      ${rename}${revoke}
    </div>
  </div>`;
}

async function _load() {
  const list = _el('settings-devices-list');
  const others = _el('settings-devices-revoke-others');
  if (!list || _el('settings-devices-card')?.hidden) return;
  list.innerHTML = loadingHtml('Loading devices…');
  try {
    const devices = (await apiJson('/api/auth/devices')).devices || [];
    list.innerHTML = devices.length
      ? devices.map(_row).join('')
      : emptyHtml({ text: 'No devices are signed in. Log in from the Outis app to add one.', compact: true });
    if (others) others.hidden = !devices.some(d => !d.current);
  } catch (e) {
    list.innerHTML = errorHtml({ text: 'Could not load the devices.', compact: true });
    if (others) others.hidden = true;
  }
}

async function _revoke(id, name) {
  const ok = await uiModule.styledConfirm(`Revoke ${name || 'this device'}? It has to log in again.`,
    { confirmText: 'Revoke', danger: true });
  if (!ok) return;
  try {
    await apiJson(`/api/auth/devices/${encodeURIComponent(id)}`, { method: 'DELETE' });
    _say('Device revoked');
  } catch (e) {
    _say(errorText(e, 'Could not revoke the device.'), true);
  }
  await _load();
}

async function _rename(id, name) {
  const next = await uiModule.styledPrompt('', { title: 'Rename device', defaultValue: name || '', confirmText: 'Rename' });
  const clean = String(next ?? '').trim();
  if (!clean || clean === (name || '')) return;
  try {
    await apiJson(`/api/auth/devices/${encodeURIComponent(id)}`, { method: 'PATCH', body: { name: clean } });
    _say('Device renamed');
  } catch (e) {
    _say(errorText(e, 'Could not rename the device.'), true);
  }
  await _load();
}

async function _revokeOthers() {
  const ok = await uiModule.styledConfirm('Revoke every other device? Each has to log in again.',
    { confirmText: 'Revoke all', danger: true });
  if (!ok) return;
  try {
    const n = (await apiJson('/api/auth/devices/revoke_others', { method: 'POST' })).revoked || 0;
    _say(n === 1 ? '1 device revoked' : `${n} devices revoked`);
  } catch (e) {
    _say(errorText(e, 'Could not revoke the devices.'), true);
  }
  await _load();
}

export function initDeviceSettings(modalEl) {
  const card = _el('settings-devices-card');
  if (!card || card.dataset.bound) return;
  card.dataset.bound = '1';
  card.addEventListener('click', e => {
    const ren = e.target.closest('[data-device-rename]');
    if (ren) { _rename(ren.dataset.deviceRename, ren.dataset.deviceName); return; }
    const btn = e.target.closest('[data-device-revoke]');
    if (btn) _revoke(btn.dataset.deviceRevoke, btn.dataset.deviceName);
  });
  _el('settings-devices-revoke-others')?.addEventListener('click', _revokeOthers);
  document.addEventListener('outis:devices-changed', () => _load());
  document.addEventListener('outis:settings-panel-activated', event => {
    if (event && event.detail && event.detail.tab === 'account') { _say(''); _load(); }
  });
  const active = modalEl && modalEl.querySelector('[data-settings-panel="account"]:not(.hidden)');
  if (active) _load();
}

export default { initDeviceSettings };
