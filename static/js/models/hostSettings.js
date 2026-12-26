import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { emptyHtml, errorText } from '../ui/widgets/panelStates.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { clamp } from '../ui/widgets/placement.js';
import { openDrawer } from '../settings/kit.js';
import { stateBadgeHtml, slotsHtml, tokenText, idleUnloadSub, fmtCtx } from './hosts.js';

let _d = null;

const _runtimes = () => _d?.getData?.()?.runtimes || {};
const _host = () => (_d?.getData?.()?.hosts || []).find(h => h.id === _d.hostId) || null;

/** Open host ``hostId``'s drawer; null when unknown or Settings is closed. */
export function openHostDrawer({ hostId, getData, opener = null, onHost = null } = {}) {
  const host = (getData?.()?.hosts || []).find(h => h.id === hostId);
  if (!host) return null;
  const drawer = openDrawer({ id: `host-${hostId}`, title: `${host.name} settings`, opener,
    onClose: () => { if (_d && _d.drawer === drawer) _d = null; } });
  if (!drawer) return null;
  _d = { drawer, hostId, getData, onHost, seq: 0 };
  drawer.body.addEventListener('change', _onChange);
  drawer.body.addEventListener('click', _onClick);
  drawer.foot.addEventListener('click', _onClick);
  _render();
  return drawer;
}

/** Redraw from fresh list data (the host's own fields too) unless a field in it is being typed in. */
export function refreshHostDrawer() {
  if (!_d || !_host()) return;
  const typing = _d.drawer.body.contains(document.activeElement) && document.activeElement.matches('input:not([type=checkbox])');
  if (!typing) _render();
}

function _row(key, label, input, help = '') {
  return `<div class="settings-row ms-row" data-hs-row="${key}">
      <label class="settings-label" for="hs-${key}">${label}</label>${input}
      ${help ? `<span class="admin-toggle-sub ms-help">${help}</span>` : ''}
    </div>`;
}

function _switch(key, o, title = '') {
  return `<label class="admin-switch"${title ? ` title="${_esc(title)}"` : ''}><input type="checkbox" id="hs-${key}" data-hs-opt="${key}"${o[key] ? ' checked' : ''}><span class="admin-slider"></span></label>`;
}

function _num(key, value, max, step) {
  return `<input type="number" min="0" max="${max}" step="${step}" class="settings-select settings-num" id="hs-${key}" data-hs-opt="${key}" value="${_esc(value || 0)}">`;
}

function _statusLine(host) {
  const st = host.status || {};
  const bits = [];
  if (st.runtime) bits.push(_esc(_runtimes()[st.runtime] || st.runtime));
  if ((st.loaded || []).length) bits.push(`Loaded: ${_esc(st.loaded.join(', '))}`);
  else if (st.stopped) bits.push('Stopped; the next request starts it');
  const slots = slotsHtml(st.slots, st.full);
  if (slots) bits.push(slots);
  return `<div class="ms-status" data-ms-state="${st.state === 'up' ? 'running' : (st.state === 'down' || st.state === 'error' ? 'failed' : 'idle')}" data-hs-status>
    ${host.enabled ? stateBadgeHtml(st) : '<span class="admin-badge admin-badge-off">disabled</span>'} ${bits.join(' · ')}
    ${st.error ? `<div class="admin-toggle-sub${st.state === 'waking' ? '' : ' is-bad'}" style="margin:0">${_esc(st.error)}</div>` : ''}
  </div>`;
}

function _modelsHtml(host) {
  const st = host.status || {};
  const models = st.models || [];
  if (!models.length) return emptyHtml({ text: host.enabled ? 'No models reported.' : 'Disabled: Enable it on its card.', compact: true });
  const caps = st.capabilities || {};
  const runtimeLabel = (st.runtime && _runtimes()[st.runtime]) || 'This host';
  const unsupported = (what) => `${runtimeLabel} has no API to ${what} a model here`;
  return models.map((m) => {
    const loaded = m.loaded === true;
    const state = m.state || (loaded ? 'loaded' : '');
    const ctx = m.context_length || m.max_context_length;
    const btn = (act, label, enabled, title) => `<button type="button" class="admin-btn-sm" data-hs-act="${act}" data-model="${_esc(m.id)}"${enabled ? '' : ' disabled'} title="${_esc(title)}">${label}</button>`;
    return `<div class="host-model-row" data-hs-model-row="${_esc(m.id)}">
      <button type="button" class="admin-btn-sm host-model-name" data-hs-act="model-settings" data-model="${_esc(m.id)}" title="Models window: ${_esc(m.id)}">${_esc(m.display || m.id)}</button>
      ${state ? `<span class="admin-badge host-model-state" data-model-state="${_esc(state)}">${_esc(state.replace('-', ' '))}</span>` : ''}
      ${ctx ? `<span class="host-meta-item" title="${m.context_length ? 'Loaded with this context' : 'Largest context it supports'}">${fmtCtx(ctx)} ctx</span>` : ''}
      <span class="host-spacer"></span>
      ${loaded
    ? btn('unload', 'Unload', caps.unload, caps.unload ? 'Unload this model' : unsupported('unload'))
    : `${btn('load', 'Load', caps.load, caps.load ? 'Load this model' : unsupported('load'))}${btn('switch', 'Switch to', caps.switch, caps.switch ? 'Unload the others and load this one' : unsupported('switch'))}`}
    </div>`;
  }).join('');
}

function _render() {
  const host = _host();
  if (!_d || !host) return;
  const { body, foot, el } = _d.drawer;
  const o = host.options || {};
  const runtimes = _runtimes();
  const runtimeOpts = Object.entries(runtimes).map(([k, v]) => `<option value="${_esc(k)}"${(o.runtime || 'auto') === k ? ' selected' : ''}>${_esc(v)}</option>`).join('');
  const title = el.querySelector('.set-drawer-title');
  if (title) title.textContent = `${host.name} settings`;
  const advOpen = body.dataset.hsHost === host.id && !!body.querySelector('[data-hs-block="advanced"]')?.open;
  body.dataset.hsHost = host.id;
  body.innerHTML = `${_statusLine(host)}
    <div class="ms-use" data-hs-block="connection">
      <div class="ms-use-head">Connection <span class="admin-toggle-sub">saved at once</span></div>
      ${_row('name', 'Name', `<input type="text" class="settings-select" id="hs-name" data-hs-ep="name" maxlength="80" value="${_esc(host.name)}">`)}
      ${_row('base_url', 'Address', `<input type="url" class="settings-select" id="hs-base_url" data-hs-ep="base_url" spellcheck="false" value="${_esc(host.base_url)}">`, 'the server\'s OpenAI-compatible base URL')}
      <div class="settings-row ms-row" data-hs-row="token">
        <span class="settings-label">Token</span>
        <span class="admin-toggle-sub host-token-source" style="margin:0;flex:1">${tokenText(host.token)}</span>
        ${host.token?.source === 'stored' ? '<button type="button" class="admin-btn-sm" data-hs-act="clear-token">Remove</button>' : ''}
      </div>
      <div class="settings-row ms-row" data-hs-row="new-token">
        <label class="settings-label" for="hs-token">New token</label>
        <input type="password" autocomplete="off" class="settings-select" id="hs-token" placeholder="Paste to replace (never shown again)">
        <button type="button" class="admin-btn-sm" data-hs-act="save-token">Save</button>
      </div>
    </div>
    <div class="ms-use" data-hs-block="power">
      <div class="ms-use-head">Wake and sleep <span class="admin-toggle-sub">saved at once</span></div>
      ${_row('keepalive', 'Keep awake', _switch('keepalive', o), 'ask the host every minute so it does not go to sleep')}
      ${_row('idle_unload_minutes', 'Unload when idle', _num('idle_unload_minutes', o.idle_unload_minutes, 1440, 5), idleUnloadSub(host))}
    </div>
    <div class="ms-use" data-hs-block="machine">
      <div class="ms-use-head">Machine</div>
      <div class="admin-toggle-sub" style="margin:0" data-hs-machine>${Number(o.control_port) > 0 ? 'Reading…' : 'RAM and GPU need a control port.'}</div>
    </div>
    <div class="ms-use" data-hs-block="models">
      <div class="ms-use-head">Models it serves <span class="admin-toggle-sub">a name opens its tab in the Models window</span></div>
      <div class="host-models">${_modelsHtml(host)}</div>
    </div>
    <details class="fold settings-advanced" data-hs-block="advanced">
      <summary class="settings-advanced-summary">Advanced</summary>
      <div class="settings-col settings-advanced-body">
      ${_row('runtime', 'Runtime', `<select class="settings-select" id="hs-runtime" data-hs-opt="runtime">${runtimeOpts}</select>`, host.status?.runtime ? `Detected: ${_esc(runtimes[host.status.runtime] || host.status.runtime)}` : 'Detect is right almost always')}
      ${_row('control_port', 'Control port', _num('control_port', o.control_port, 65535, 1), "port of the NInfer control endpoint on this host's address (NInfer's default 1238; behind a wake proxy, the proxied port; 0 = none): RAM and GPU readout, server profile, start and stop. Uses this host's token")}
      <div class="settings-row ms-row" data-hs-row="api_key_env">
        <label class="settings-label" for="hs-env">Token variable</label>
        <input type="text" autocomplete="off" spellcheck="false" class="settings-select" id="hs-env" placeholder="e.g. MODEL_HOST_GPU" value="${_esc(o.api_key_env || '')}">
        <button type="button" class="admin-btn-sm" data-hs-act="save-env">Save</button>
        <span class="admin-toggle-sub ms-help">A stored token wins over the variable. The variable is read from the server's environment (e.g. set in the stack env); its name must start with MODEL_HOST_ or end in _MODEL_TOKEN.</span>
      </div>
      ${_row('wake_proxy', 'Wake proxy', _switch('wake_proxy', o), 'behind a proxy that wakes the machine: a slow answer means waking, not down')}
      ${_row('wake_timeout_seconds', 'Wake timeout', _num('wake_timeout_seconds', o.wake_timeout_seconds, 1800, 30), 'seconds to wait for a host that sleeps: raises the stream read timeout, and the first-reply wait (Settings > Hosts > Requests) when that is above 0. With Wake proxy on it is also how long control calls wait (0 = 300 s)')}
      </div>
    </details>`;
  if (advOpen) body.querySelector('[data-hs-block="advanced"]').open = true;
  foot.innerHTML = '<button type="button" class="admin-btn-sm" data-hs-act="refresh" title="Ask the host now">Check</button>';
  if (Number(o.control_port) > 0) _loadMachine(host.id);
}

/** RAM / GPU line from the control endpoint (never wakes a sleeping machine). */
export function machineText(v) {
  if (!v || v.ok === false) return (v && v.error) || 'Not supported on this host.';
  if (v.asleep) return "Machine asleep; the host's Server tab in the Models window can wake it.";
  const parts = [];
  const ram = v.host_memory;
  if (ram && ram.total_mib) {
    parts.push(`RAM ${Number(ram.available_mib ?? 0).toLocaleString()} MiB free of ${Number(ram.total_mib).toLocaleString()} MiB${ram.pinned_mib != null ? `, ${Number(ram.pinned_mib).toLocaleString()} MiB pinned` : ''}`);
  }
  const m = v.memory;
  if (m) {
    const avail = m.available_after_weights_mib ?? m.available_mib;
    if (m.reservation_mib != null && avail != null) parts.push(`GPU: the model's last ${m.source === 'fit' ? 'test fit' : 'start'} needs ${Number(m.reservation_mib).toLocaleString()} of ${Number(avail).toLocaleString()} MiB after weights`);
    else parts.push(`GPU: last start ${m.fits ? 'fitted' : 'did not fit'}`);
  }
  return parts.length ? parts.join(' · ') : 'No readout yet.';
}

async function _loadMachine(id) {
  const d = _d;
  const seq = ++d.seq;
  let text;
  try {
    text = machineText(await apiJson(`/api/model-hosts/${encodeURIComponent(id)}/profile`));
  } catch (err) {
    text = errorText(err, 'Could not read the machine.');
  }
  if (d !== _d || seq !== d.seq) return;
  const box = d.drawer.body.querySelector('[data-hs-machine]');
  if (box) box.textContent = text;
}

/** Store ``host``; the card list redraws, the drawer too unless ``quiet``. */
function _replaceHost(host, { quiet = false } = {}) {
  const data = _d?.getData?.();
  if (!data || !host) return null;
  const i = (data.hosts || []).findIndex(h => h.id === host.id);
  if (i < 0) return null;
  data.hosts[i] = { ...host, status: host.status || data.hosts[i].status };
  try { _d.onHost?.(data.hosts[i]); } catch (_) {}
  if (!quiet && host.id === _d.hostId) _render();
  return data.hosts[i];
}

function _changed() {
  try { window.dispatchEvent(new CustomEvent('ge:model-endpoints-updated', { detail: { deletedEndpointId: null } })); } catch (_) {}
}

async function _saveOpt(input) {
  const id = _d?.hostId;
  if (!id) return;
  const key = input.dataset.hsOpt;
  let value;
  if (input.type === 'checkbox') value = input.checked;
  else if (input.type === 'number') value = clamp(parseInt(input.value, 10) || 0, 0, parseInt(input.max, 10) || 1440);
  else value = input.value;
  try {
    const host = await apiJson(`/api/model-hosts/${encodeURIComponent(id)}/options`, { method: 'PATCH', body: { [key]: value } });
    const quiet = key !== 'control_port' && key !== 'runtime';
    const stored = _replaceHost(host, { quiet });
    const sub = quiet && stored && _d?.hostId === host.id ? _d.drawer.body.querySelector('[data-hs-row="idle_unload_minutes"] .ms-help') : null;
    if (sub) sub.innerHTML = idleUnloadSub(stored);
    uiModule.showToast('Saved');
  } catch (err) {
    uiModule.showToast(errorText(err, 'Not saved.'), { kind: 'error' });
  }
}

async function _saveEndpoint(input) {
  const id = _d?.hostId;
  const key = input.dataset.hsEp;
  const value = String(input.value || '').trim();
  const host = _host();
  if (!value || !host || value === host[key]) { if (!value && host) input.value = host[key]; return; }
  try {
    await apiJson(`/api/model-endpoints/${encodeURIComponent(id)}`, { method: 'PATCH', body: { [key]: value } });
    _replaceHost(await apiJson(`/api/model-hosts/${encodeURIComponent(id)}?refresh=1`));
    _changed();
    uiModule.showToast('Saved');
  } catch (err) {
    uiModule.showToast(errorText(err, 'Not saved.'), { kind: 'error' });
  }
}

function _onChange(e) {
  const opt = e.target.closest('[data-hs-opt]');
  if (opt) { _saveOpt(opt); return; }
  const ep = e.target.closest('[data-hs-ep]');
  if (ep) _saveEndpoint(ep);
}

async function _onClick(e) {
  const btn = e.target.closest('[data-hs-act]');
  if (!btn) return;
  const act = btn.dataset.hsAct;
  const id = _d?.hostId;
  if (!id) return;
  const model = btn.dataset.model || '';
  if (act === 'model-settings') {
    import('./settings.js').then(m => m.openModelSettings({ model, endpoint: id }))
      .catch(err => uiModule.showToast(errorText(err, 'Could not open the Models window.'), { kind: 'error' }));
    return;
  }
  btn.disabled = true;
  try {
    if (act === 'refresh') {
      _replaceHost(await apiJson(`/api/model-hosts/${encodeURIComponent(id)}?refresh=1`));
      uiModule.showToast('Checked');
    } else if (act === 'load' || act === 'unload' || act === 'switch') {
      uiModule.showToast(act === 'unload' ? 'Unloading…' : 'Loading…');
      const out = await apiJson(`/api/model-hosts/${encodeURIComponent(id)}/${act}`, { body: { model } });
      if (out.ok === false) { uiModule.showToast(out.error || 'Not supported', { kind: 'error' }); return; }
      _replaceHost(await apiJson(`/api/model-hosts/${encodeURIComponent(id)}`));
      uiModule.showToast(act === 'unload' ? `Unloaded ${model}` : `Loaded ${model}`);
    } else if (act === 'save-token') {
      const input = _d?.drawer.body.querySelector('#hs-token');
      const value = (input?.value || '').trim();
      if (!value) { uiModule.showToast('Paste a token first', { kind: 'error' }); return; }
      const host = await apiJson(`/api/model-hosts/${encodeURIComponent(id)}/options`, { method: 'PATCH', body: { api_key: value } });
      if (input) input.value = '';
      _replaceHost(host);
      uiModule.showToast('Token saved');
    } else if (act === 'clear-token') {
      _replaceHost(await apiJson(`/api/model-hosts/${encodeURIComponent(id)}/options`, { method: 'PATCH', body: { clear_api_key: true } }));
      uiModule.showToast('Token removed');
    } else if (act === 'save-env') {
      const input = _d?.drawer.body.querySelector('#hs-env');
      _replaceHost(await apiJson(`/api/model-hosts/${encodeURIComponent(id)}/options`, { method: 'PATCH', body: { api_key_env: (input?.value || '').trim() } }));
      uiModule.showToast('Saved');
    }
  } catch (err) {
    uiModule.showToast(errorText(err, 'Not saved.'), { kind: 'error' });
  } finally {
    btn.disabled = false;
  }
}

export default { openHostDrawer, refreshHostDrawer, machineText };
