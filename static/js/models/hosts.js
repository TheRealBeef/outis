import { hostDotHtml } from './hostStatus.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { registerContextMenu, itemsFromButtons } from '../ui/widgets/contextMenu.js';
import { renderError, renderLoading, emptyHtml, errorHtml, friendlyError, errorText } from '../ui/widgets/panelStates.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

registerContextMenu('#set-hosts-list .host-card', el => itemsFromButtons(el, '.host-card-actions button'), { order: true });

const STATE_LABELS = { up: 'Up', waking: 'Waking', down: 'Down', error: 'Error', unknown: 'Not checked' };

let _modal = null;
let _data = null;
let _loading = false;
let _want = '';
let _drawer = null;

function _q(sel) { return _modal ? _modal.querySelector(sel) : null; }

function _msg(text, bad = false) {
  const el = _q('#set-hosts-msg');
  if (!el) return;
  el.textContent = text || '';
  el.style.color = bad ? 'var(--red)' : 'var(--fg)';
  if (text && !bad) setTimeout(() => { if (el.textContent === text) el.textContent = ''; }, 2500);
}

export function fmtCtx(n) {
  if (!n) return '';
  return n >= 1024 ? `${Math.round(n / 1024)}k` : String(n);
}

export function stateBadgeHtml(st) {
  const state = st?.state || 'unknown';
  let text = STATE_LABELS[state] || state;
  if (state === 'up' && st?.latency_ms != null) text += ` · ${st.latency_ms} ms`;
  if (state === 'up' && st?.loading) text += ' · loading';
  return `<span class="admin-badge host-state-badge" data-host-state="${_esc(state)}">${_esc(text)}</span>`;
}

export function slotsHtml(slots, full) {
  if (!slots || (!slots.total && slots.busy == null)) return '';
  const busy = slots.busy == null ? '?' : slots.busy;
  const total = slots.total || '?';
  return `<span class="host-meta-item${full ? ' is-bad' : ''}" title="${_esc(slots.source || '')}">Slots ${_esc(busy)}/${_esc(total)}${slots.waiting ? `, ${_esc(slots.waiting)} waiting` : ''}</span>`;
}

export function tokenText(tok) {
  if (!tok) return 'None';
  if (tok.source === 'stored') return 'Stored here (encrypted)';
  if (tok.source === 'env') return `From ${_esc(tok.env)} (set)`;
  if (tok.env) return `From ${_esc(tok.env)} (<span class="is-bad">not set in the environment</span>)`;
  return 'None';
}

// Says when this runtime cannot unload (backend idle_unload flag)
export function idleUnloadSub(host) {
  const o = host.options || {};
  const sup = host.idle_unload || {};
  const parts = ['minutes without a request (0 = never)'];
  if (sup.supported === false) parts.push(`<span class="is-bad">Not supported here: ${_esc(sup.reason)}</span>`);
  else if (sup.reason) parts.push(_esc(sup.reason));
  if (o.keepalive && o.idle_unload_minutes) parts.push('Keep awake pings do not count as use, so idle unload still runs.');
  return parts.join(' · ');
}

function _hostCard(host) {
  const st = host.status;
  const problem = st?.problem || null;
  const loaded = st?.loaded || [];
  const ctx = (st?.models || []).filter(m => m.loaded && m.context_length).map(m => m.context_length)[0];
  const meta = [];
  if (st?.runtime) meta.push(`<span class="admin-badge">${_esc((_data?.runtimes || {})[st.runtime] || st.runtime)}</span>`);
  if (st?.wake) meta.push(`<span class="admin-badge" title="Wake proxy">${st.wake === 'waking' ? 'waking up' : 'awake'}</span>`);
  (host.roles || []).forEach(r => meta.push(`<span class="admin-badge host-role-chip">${_esc((_data?.role_labels || {})[r] || r)}</span>`));
  const facts = [];
  const asleep = (st?.models || []).filter(m => m.state === 'sleeping').map(m => m.id);
  const awake = loaded.filter(id => !asleep.includes(id));
  if (awake.length) facts.push(`<span class="host-meta-item" data-host-residency="awake">Loaded: ${_esc(awake.join(', '))}</span>`);
  if (asleep.length) facts.push(`<span class="host-meta-item" data-host-residency="asleep" title="Asleep: GPU memory given back; the next request wakes it in about 2 s">Asleep: ${_esc(asleep.join(', '))}</span>`);
  if (loaded.length) { /* listed above */ } else if (st?.stopped) facts.push('<span class="host-meta-item" title="Runtime stopped (idle); not contacted until a request">Stopped; the next request starts it</span>');
  else if (st?.state === 'up') facts.push('<span class="host-meta-item">Nothing loaded</span>');
  // Fixed context_window host option wins over the server's report.
  const setCtx = host.options?.context_window;
  if (setCtx) facts.push(`<span class="host-meta-item" title="Fixed in the Models window, Server tab (wins over the server's report)">Context ${_esc(fmtCtx(setCtx))} (set)</span>`);
  else if (ctx) facts.push(`<span class="host-meta-item">Context ${_esc(fmtCtx(ctx))}</span>`);
  // Background work waiting for its model (it never swaps the router's model)
  const deferred = host.deferred || [];
  if (deferred.length) {
    const names = [...new Set(deferred.map(d => d.model))];
    facts.push(`<span class="host-meta-item" data-host-deferred title="Background work does not swap models; it runs once this model is loaded">Background work waiting for ${_esc(names.join(', '))} (${deferred.length})</span>`);
  }
  const slots = slotsHtml(st?.slots, st?.full);
  if (slots) facts.push(slots);
  const count = (st?.models || []).length;
  return `<div class="admin-user-row host-card${host.enabled ? '' : ' admin-ep-disabled'}" data-host-id="${_esc(host.id)}" data-host-state="${_esc(st?.state || 'unknown')}">
    <div class="host-card-head">
      ${hostDotHtml(problem) || `<span class="host-status-dot" data-host-state="${_esc(st?.state || 'unknown')}" aria-hidden="true"></span>`}
      <span class="admin-user-name">${_esc(host.name)}</span>
      ${host.enabled ? stateBadgeHtml(st) : '<span class="admin-badge admin-badge-off">disabled</span>'}
      ${meta.join('')}
    </div>
    <div class="host-card-url">${_esc(host.base_url)}</div>
    ${facts.length ? `<div class="host-card-facts">${facts.join('<span class="host-sep">·</span>')}</div>` : ''}
    ${st?.error ? `<div class="host-card-error${st.state === 'waking' ? '' : ' is-bad'}">${_esc(st.error)}</div>` : ''}
    <div class="host-card-actions">
      <button type="button" class="admin-btn-sm" data-host-act="host-settings" aria-haspopup="dialog" data-host="${_esc(host.id)}" title="Address, token, control port, wake and sleep, the machine and its models${count ? ` (${count})` : ''}">Settings</button>
      ${host.enabled ? `<button type="button" class="admin-btn-sm" data-host-act="refresh" data-host="${_esc(host.id)}">Check</button>` : ''}
      <span class="host-spacer"></span>
      <button type="button" class="admin-btn-sm" data-host-act="toggle" data-host="${_esc(host.id)}" data-enabled="${host.enabled ? '1' : '0'}">${host.enabled ? 'Disable' : 'Enable'}</button>
      <button type="button" class="admin-btn-delete" data-host-act="delete" data-host="${_esc(host.id)}">Delete</button>
    </div>
  </div>`;
}

function _render() {
  const list = _q('#set-hosts-list');
  if (!list || !_data) return;
  const hosts = _data.hosts || [];
  list.innerHTML = hosts.length
    ? hosts.map(_hostCard).join('')
    : emptyHtml({ text: 'No model hosts yet. Add one with "Add host…", or "Scan network" to look for servers here.', compact: true });
}

export async function loadHosts({ refresh = false } = {}) {
  if (_loading) return _data;
  _loading = true;
  const list = _q('#set-hosts-list');
  if (list && !_data) renderLoading(list, 'Checking hosts…');
  try {
    _data = await apiJson(`/api/model-hosts${refresh ? '?refresh=1' : ''}`);
    _render();
    if (_want) _openDrawer(_want);
    else _drawer?.refreshHostDrawer();
  } catch (err) {
    renderError(list, { text: 'Hosts could not be loaded.', error: err, onRetry: () => loadHosts({ refresh }) });
  } finally {
    _loading = false;
  }
  return _data;
}

async function _hostAction(btn) {
  const act = btn.dataset.hostAct;
  const id = btn.dataset.host;
  if (act === 'host-settings') { _openDrawer(id, btn); return; }
  btn.disabled = true;
  try {
    if (act === 'refresh') {
      const host = await apiJson(`/api/model-hosts/${encodeURIComponent(id)}?refresh=1`);
      _replaceHost(host);
      _msg('Checked');
    } else if (act === 'toggle') {
      const enable = btn.dataset.enabled !== '1';
      await apiJson(`/api/model-endpoints/${encodeURIComponent(id)}`, { method: 'PATCH', body: { is_enabled: enable } });
      await loadHosts();
      _endpointsChanged();
      _msg(enable ? 'Enabled' : 'Disabled');
    } else if (act === 'delete') {
      if (!await _confirmDelete(id)) return;
      await apiJson(`/api/model-endpoints/${encodeURIComponent(id)}`, { method: 'DELETE', fallback: 'Not deleted' });
      await loadHosts();
      _endpointsChanged(id);
      _msg('Deleted');
    }
  } catch (err) {
    _msg(errorText(err, 'Not done.'), true);
  } finally {
    btn.disabled = false;
  }
}

async function _confirmDelete(id) {
  const host = (_data?.hosts || []).find(h => h.id === id);
  let deps = [];
  try {
    deps = (await apiJson(`/api/model-endpoints/${encodeURIComponent(id)}/dependents`)).dependents || [];
  } catch (_) { }
  let text = `Delete the host "${host?.name || id}"?`;
  if (deps.length) text += `\n\nThese roles use it and will be unset:\n- ${deps.join('\n- ')}`;
  return uiModule.styledConfirm(text, { confirmText: 'Delete', danger: true });
}

function _endpointsChanged(deletedId) {
  try { window.modelsModule?.refreshModels?.(true); } catch (_) {}
  try {
    window.dispatchEvent(new CustomEvent('ge:model-endpoints-updated', { detail: { deletedEndpointId: deletedId || null } }));
  } catch (_) {}
}

async function _scan(btn) {
  const box = _q('#set-hosts-scan-results');
  if (!box) return;
  btn.disabled = true;
  box.hidden = false;
  renderLoading(box, 'Looking for model servers on the usual ports…');
  try {
    const data = await apiJson('/api/discover');
    const known = new Set((_data?.hosts || []).map(h => String(h.base_url || '').replace(/\/+$/, '')));
    const items = (data.items || []).map(i => ({ ...i, base: String(i.url || '').replace('/chat/completions', '').replace(/\/+$/, '') }));
    if (!items.length) {
      box.innerHTML = emptyHtml({ text: 'No model servers found. Make sure LM Studio, llama.cpp, vLLM or Ollama is running and reachable from this server.', compact: true });
      return;
    }
    box.innerHTML = items.map(i => {
      const added = known.has(i.base);
      const models = Array.isArray(i.models) ? i.models.length : 0;
      return `<div class="hosts-scan-row">
        <span class="host-model-name">${_esc(i.base)}</span>
        ${i.provider ? `<span class="admin-badge">${_esc((_data?.runtimes || {})[i.provider] || i.provider)}</span>` : ''}
        <span class="host-meta-item">${models} model${models === 1 ? '' : 's'}</span>
        <span class="host-spacer"></span>
        ${added ? '<span class="admin-badge">added</span>' : `<button type="button" class="admin-btn-sm" data-host-scan-add="${_esc(i.base)}">Add…</button>`}
      </div>`;
    }).join('');
  } catch (err) {
    box.innerHTML = errorHtml({ text: friendlyError(err, 'The scan failed.'), compact: true });
  } finally {
    btn.disabled = false;
  }
}

function _openDrawer(id, opener = null) {
  _want = '';
  const card = _q(`.host-card[data-host-id="${CSS.escape(id)}"]`);
  if (!card) return;
  card.scrollIntoView?.({ block: 'nearest' });
  import('./hostSettings.js')
    .then(m => (_drawer = m).openHostDrawer({ hostId: id, getData: () => _data, opener: opener || card.querySelector('[data-host-act="host-settings"]'), onHost: () => _render() }))
    .catch(err => _msg(errorText(err, 'Could not open the host settings.'), true));
}

/** Settings > Hosts with ``id``'s drawer open (#open=host_settings&host=<id>, a Server tab's Connection…). */
export async function openHostSettings(id, { source = null } = {}) {
  _want = String(id || '');
  const { openSetting } = await import('../settings/toolPages.js?v=20261027b9');
  await openSetting({ tab: 'hosts', source });
  if (_want && _data && !_loading) _openDrawer(_want);
}

function _replaceHost(host) {
  if (!_data || !host) return;
  const i = (_data.hosts || []).findIndex(h => h.id === host.id);
  if (i >= 0) _data.hosts[i] = { ...host, status: host.status || _data.hosts[i].status };
  _render();
}

function _bind() {
  if (!_modal || _modal.dataset.hostsBound === '1') return;
  _modal.dataset.hostsBound = '1';
  const panel = _modal.querySelector('[data-settings-panel="hosts"]');
  if (!panel) return;
  panel.addEventListener('click', (e) => {
    const act = e.target.closest('[data-host-act]');
    if (act) { _hostAction(act); return; }
    if (e.target.closest('#set-hosts-refresh')) { loadHosts({ refresh: true }).then(() => _msg('Checked')); return; }
    const scanBtn = e.target.closest('#set-hosts-scan');
    if (scanBtn) { _scan(scanBtn); return; }
    const scanAdd = e.target.closest('[data-host-scan-add]');
    if (scanAdd) {
      import('../settings/wizards/wizardRunner.js')
        .then(m => m.openWizard('model_host', { answers: { host_kind: 'Model server', url: scanAdd.dataset.hostScanAdd }, startAt: 'host' }))
        .catch(err => _msg(err.message, true));
    }
  });
  window.addEventListener('ge:model-endpoints-updated', () => { if (_data) loadHosts(); });
}

/** Settings shell hook: Hosts tab opened. */
export function openHostsPanel(modalEl) {
  _modal = modalEl || document.getElementById('settings-modal');
  _bind();
  return loadHosts();
}

export default { openHostsPanel, loadHosts, openHostSettings };
