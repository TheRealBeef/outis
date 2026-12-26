import { fmtTime } from '../ui/widgets/fmtTime.js';
import * as api from '../tasks/api.js';
import { relTime } from '../tasks/util.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { whenPageShown } from './lazy.js';

function _el(id) { return document.getElementById(id); }

function _changed() {
  window.dispatchEvent(new CustomEvent('outis:todos-changed'));
  window.dispatchEvent(new CustomEvent('outis:ticktick-changed'));
}

/** One line for the Integrations list and the card. */
export function ticktickSummary(st) {
  if (!st) return 'Could not load the sync status.';
  if (!st.configured) {
    const until = st.disconnected_until ? new Date(st.disconnected_until) : null;
    return until
      ? `Disconnected. Undo disconnect keeps working until ${fmtTime(until)}; then the token is deleted.`
      : 'Not connected. Tasks work without it; connect to sync them with TickTick both ways.';
  }
  const counts = st.counts || {};
  const every = Number(st.interval_minutes) || 0;
  const bits = [`Connected. Last sync ${relTime(st.last_pull_at)}`, every ? `every ${every} min` : 'manual sync only'];
  if (typeof counts.tasks_new === 'number') bits.push(`${counts.tasks_new} new, ${counts.tasks_updated || 0} updated`);
  return bits.join(' · ') + (st.last_error ? ` · Error: ${st.last_error}` : '');
}

function _status(st) {
  const line = _el('set-ticktick-status');
  const connected = !!(st && st.configured);
  const connectBtn = _el('set-ticktick-connect');
  const disconnectBtn = _el('set-ticktick-disconnect');
  if (connectBtn) connectBtn.textContent = connected ? 'Replace token' : 'Connect';
  if (disconnectBtn) disconnectBtn.hidden = !connected;
  const syncBtn = _el('set-ticktick-sync-now');
  if (syncBtn) { syncBtn.disabled = !connected; syncBtn.title = connected ? 'Sync now' : 'Connect TickTick first'; }
  const reconnectBtn = _el('set-ticktick-reconnect');
  if (reconnectBtn) reconnectBtn.hidden = !(!connected && st && st.disconnected_until);
  if (!line) return;
  line.textContent = ticktickSummary(st);
  line.classList.toggle('error', !!(st && st.last_error));
}

async function _refresh() {
  let st = null;
  try { st = await api.syncStatus(); } catch (_) { st = null; }
  _status(st);
  if (st) {
    const sel = _el('set-ticktick-interval');
    if (sel) sel.value = String(st.interval_minutes ?? 2);
    const details = _el('set-ticktick-mirror-details');
    if (details) details.value = st.mirror_details || 'ids';
  }
  return st;
}

/** Undo of Disconnect; shared with the Integrations list row. */
export async function reconnectTickTick() {
  const r = await api.reconnect();
  _changed();
  return r;
}

/** Disconnect with an Undo toast; shared with the Integrations list row. */
export async function disconnectTickTick() {
  const r = await api.setToken('');
  if (r && r.disconnected_until) {
    uiModule.undoToastFor('TickTick disconnected', () => reconnectTickTick().then(_refresh, (e) => uiModule.showError(e.message)));
  }
  _changed();
  return r;
}

export function initTickTickSettings() {
  const card = _el('set-ticktick-card');
  if (!card || card.dataset.bound) return;
  card.dataset.bound = '1';
  const msg = _el('set-ticktick-msg');
  const say = (text, error = false) => {
    if (!msg) return;
    msg.textContent = text;
    msg.style.color = error ? 'var(--red)' : 'var(--fg)';
    if (!error) setTimeout(() => { if (msg.textContent === text) msg.textContent = ''; }, 2500);
  };
  _el('set-ticktick-connect')?.addEventListener('click', async () => {
    const input = _el('set-ticktick-token');
    const token = (input?.value || '').trim();
    if (!token) { say('Paste your TickTick API token first.', true); input?.focus(); return; }
    say('Connecting…');
    try {
      const r = await api.setToken(token);
      input.value = '';
      const sync = r && r.sync;
      say(sync && sync.ok === false ? `Connected, first sync failed: ${sync.error}` : 'Connected', !!(sync && sync.ok === false));
      _changed();
    } catch (e) { say(e.message, true); }
    _refresh();
  });
  _el('set-ticktick-reconnect')?.addEventListener('click', async () => {
    try {
      const r = await reconnectTickTick();
      const sync = r && r.sync;
      say(sync && sync.ok === false ? `Reconnected, sync failed: ${sync.error}` : 'Reconnected', !!(sync && sync.ok === false));
    } catch (e) { say(e.message, true); }
    _refresh();
  });
  _el('set-ticktick-disconnect')?.addEventListener('click', async () => {
    try { await disconnectTickTick(); say('Disconnected'); } catch (e) { say(e.message, true); }
    _refresh();
  });
  _el('set-ticktick-interval')?.addEventListener('change', async (e) => {
    try { await api.setSyncSettings({ interval_minutes: Number(e.target.value) }); say('Saved'); _changed(); } catch (err) { say(err.message, true); }
  });
  _el('set-ticktick-mirror-details')?.addEventListener('change', async (e) => {
    try { await api.setSyncSettings({ mirror_details: e.target.value }); say('Saved'); } catch (err) { say(err.message, true); }
  });
  _el('set-ticktick-sync-now')?.addEventListener('click', async () => {
    say('Syncing…');
    try {
      const r = await api.syncNow();
      say(r && r.ok === false ? (r.error || 'Sync failed') : 'Synced', !!(r && r.ok === false));
      _changed();
    } catch (e) { say(e.message, true); }
    _refresh();
  });
  window.addEventListener('outis:ticktick-changed', () => { _refresh(); });
  window.addEventListener('outis-integrations-changed', (e) => { if (e.detail && e.detail.wizard === 'ticktick') _refresh(); });
  whenPageShown(_el('set-ticktick-status'), _refresh, 'ticktick-status');
}
