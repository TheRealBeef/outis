import { fmtDate, fmtDateTime } from '../ui/widgets/fmtTime.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import settingsModule from './index.js?v=20261027b9';
import { providerLogoFromUrl } from '../models/providers.js';
import { sortModelObjects } from '../models/sort.js';
import { getTools, invalidateSettings, invalidateTools } from '../ui/boot/appConfig.js';
import { renderSafetyFilter, applySafetyFilter, toolSettingsButton, openSetting } from './toolPages.js?v=20261027b9';
import { convertAgentToolsPage, refreshAgentToolsPage, openToolDrawer } from './agentToolsPage.js';
import { saveStatus, openDrawer } from './kit.js';
import { openUserDrawer } from './accountPages.js';
import { toolInstructionsButton, wireToolInstructions } from './toolInstructions.js';
import { registerContextMenu, itemsFromButtons } from '../ui/widgets/contextMenu.js';
import { renderError, errorText, emptyHtml, errorHtml } from '../ui/widgets/panelStates.js';
import { undoToast } from '../data/trash.js';
import { whenPageShown } from './lazy.js';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { copyText } from '../ui/widgets/clipboard.js';
import Storage from '../ui/boot/storage.js';
import { lazyOpen } from '../ui/boot/lazyOpen.js';
import { TOKEN_SCOPES, mergeScopes, syncScopeBoxes } from './tokenScopes.js';

const _ADMIN_ROW_PANELS = '.admin-priv-panel, .mcp-tools-panel, [data-adm-tok-perm]';
const _adminRowItems = el => itemsFromButtons(el, 'button, a.admin-btn-sm', { exclude: _ADMIN_ROW_PANELS });
registerContextMenu('#adm-userList .admin-user-row, [data-adm-ep-id], [data-adm-tok-row], #adm-whList .admin-ep-item',
  _adminRowItems, { order: true, skip: el => !_adminRowItems(el).length });

let initialized = false;
let modalEl = null;
let _recentlyAddedEpId = null;
let _lastEndpoints = [];
let _authPolicy = { password_min_length: 8, reserved_usernames: [] };
let _endpointSelectMode = false;
const _selectedEndpointIds = new Set();

function el(id) { return document.getElementById(id); }


const PRIV_LABELS = {
  can_use_agent: 'Agent mode',
  can_use_bash: 'Shell / Python / Files',
  can_use_documents: 'Document editor',
  can_use_research: 'Research',
  can_generate_images: 'Image generation',
  can_manage_memory: 'Memory & skills',
};

async function loadUsers() {
  const list = el('adm-userList');
  if (list?.closest('[data-needs-signin]')?.hidden) return;
  try {
    let data;
    try { data = await apiJson('/api/auth/users'); } catch (e) {
      if (e.status === 401 || e.status === 403) { list.innerHTML = errorHtml({ text: 'Your account does not have access.', compact: true }); return; }
      throw e;
    }
    if (!data.users || data.users.length === 0) { list.innerHTML = emptyHtml({ text: 'No users found', compact: true }); return; }
    list.innerHTML = '';
    const me = String(data.me || '').toLowerCase();
    const adminCount = data.users.filter(u => u.is_admin).length;
    data.users.forEach(u => {
      const row = document.createElement('div');
      row.className = 'admin-user-row';

      const header = document.createElement('div');
      header.style.cssText = 'display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;cursor:pointer;padding:4px 0;';
      const initial = u.username.charAt(0).toUpperCase();
      header.innerHTML = `
        <div class="admin-user-info">
          <div style="width:28px;height:28px;border-radius:50%;background:color-mix(in srgb, var(--accent) 20%, var(--panel));display:flex;align-items:center;justify-content:center;font-size:var(--text-sm);font-weight:600;flex-shrink:0;color:var(--accent);">${esc(initial)}</div>
          <div>
            <span class="admin-user-name">${esc(u.username)}</span>
            ${u.is_admin ? '<span class="admin-badge" style="margin-left:6px;">ADMIN</span>' : ''}
          </div>
        </div>
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
          ${u.is_admin ? '' : '<button type="button" class="admin-btn-sm" data-adm-privileges aria-haspopup="dialog" style="font-size:var(--text-xs);">Privileges</button>'}
          ${u.is_admin && (u.username.toLowerCase() === me || adminCount <= 1)
            ? `<button class="admin-btn-sm" disabled title="${u.username.toLowerCase() === me ? 'Another admin can revoke your admin rights' : 'The last admin stays admin'}" style="font-size:var(--text-xs);">Revoke admin</button>`
            : `<button class="admin-btn-sm" data-adm-toggle-admin="${esc(u.username)}" data-make-admin="${u.is_admin ? '0' : '1'}" style="font-size:var(--text-xs);">${u.is_admin ? 'Revoke admin' : 'Make admin'}</button>`}
          <button class="admin-btn-sm" data-adm-rename-user="${esc(u.username)}" style="font-size:var(--text-xs);">Rename</button>
          ${u.is_admin
            ? '<button class="admin-btn-sm" disabled title="An admin changes their own password in Settings > Account" style="font-size:var(--text-xs);">Change password</button>'
            : '<button class="admin-btn-sm" data-adm-reset-password style="font-size:var(--text-xs);">Change password</button>'}
          ${u.is_admin ? '' : `<button class="admin-btn-delete" data-adm-del-user="${esc(u.username)}" style="font-size:var(--text-xs);">Move to Trash</button>`}
          ${u.is_admin ? '' : icon('chevron-right', { size: 12, cls: 'admin-user-chevron', attrs: 'style="opacity:0.5;"' })}
        </div>
      `;
      row.appendChild(header);

      if (!u.is_admin) {
        const privPanel = document.createElement('div');
        privPanel.className = 'admin-priv-panel hidden';
        privPanel.style.cssText = 'padding:8px 0 4px;border-top:1px solid var(--border);margin-top:8px;';

        let html = '<div style="font-size:calc(10px * var(--font-scale));text-transform:uppercase;letter-spacing:0.5px;color:var(--color-muted);font-weight:600;margin-bottom:4px;">Features</div>';
        for (const [key, label] of Object.entries(PRIV_LABELS)) {
          const checked = u.privileges && u.privileges[key] ? 'checked' : '';
          html += `<div style="display:flex;align-items:center;justify-content:space-between;padding:4px 0;">
            <span style="font-size:var(--text-sm);">${label}</span>
            <label class="admin-switch" style="transform:scale(0.85);"><input type="checkbox" data-priv="${key}" data-user="${esc(u.username)}" ${checked}><span class="admin-slider"></span></label>
          </div>`;
        }
        html += '<div style="font-size:calc(10px * var(--font-scale));text-transform:uppercase;letter-spacing:0.5px;color:var(--color-muted);font-weight:600;margin:10px 0 4px;">Limits</div>';
        const maxMsg = (u.privileges && u.privileges.max_messages_per_day) || 0;
        html += `<div style="display:flex;align-items:center;justify-content:space-between;padding:4px 0;">
          <div>
            <span style="font-size:var(--text-sm);">Daily message limit</span>
            <div style="font-size:calc(10px * var(--font-scale));color:var(--color-muted);">0 = no limit</div>
          </div>
          <input type="number" min="0" value="${maxMsg}" data-priv="max_messages_per_day" data-user="${esc(u.username)}" style="width:70px;padding:4px 6px;background:var(--bg);border:1px solid var(--border);border-radius:4px;color:var(--fg);font-size:var(--text-sm);text-align:center;">
        </div>`;
        const allowedModels = Array.isArray(u.privileges && u.privileges.allowed_models)
          ? u.privileges.allowed_models
          : [];
        const allowedSet = new Set(allowedModels);
        const modelsRestricted = !!(u.privileges && u.privileges.allowed_models_restricted);
        const blockAllModels = !!(u.privileges && u.privileges.block_all_models);
        html += `<div style="padding:4px 0;">
          <div style="display:flex;align-items:center;justify-content:space-between;">
            <span style="font-size:var(--text-sm);">Allowed models</span>
            <div style="display:flex;gap:8px;">
              <a href="#" class="priv-models-all" data-user="${esc(u.username)}" style="font-size:calc(10px * var(--font-scale));opacity:max(0.5, var(--dim-min));">All</a>
              <a href="#" class="priv-models-none" data-user="${esc(u.username)}" style="font-size:calc(10px * var(--font-scale));opacity:max(0.5, var(--dim-min));">None</a>
            </div>
          </div>
          <div class="priv-models-hint" style="font-size:calc(10px * var(--font-scale));color:var(--color-muted);margin-bottom:4px;">${blockAllModels ? 'No models allowed' : (!modelsRestricted ? 'All models allowed (no restrictions)' : (allowedSet.size === 0 ? 'No models allowed' : allowedSet.size + ' model(s) allowed'))}</div>
          <div class="priv-models-list" data-user="${esc(u.username)}">
            <span style="color:var(--color-muted);font-size:var(--text-xs);">Loading models...</span>
          </div>
        </div>`;
        privPanel.innerHTML = html;
        row.appendChild(privPanel);

        let _modelsLoaded = false;
        const privBtn = header.querySelector('[data-adm-privileges]');
        header.addEventListener('click', (e) => {
          if (e.target.closest('.admin-btn-delete, [data-adm-rename-user], [data-adm-toggle-admin], [data-adm-reset-password]')) return;
          openUserDrawer(u.username, privPanel, {
            opener: privBtn || header,
            onOpen: () => {
              if (_modelsLoaded) return;
              _modelsLoaded = true;
              _loadModelsForUser(u.username, allowedSet, modelsRestricted, blockAllModels, privPanel);
            },
          });
        });

        privPanel.querySelectorAll('[data-priv]').forEach(input => {
          const handler = async () => {
            const username = input.dataset.user;
            const key = input.dataset.priv;
            let value;
            if (input.type === 'checkbox') value = input.checked;
            else if (input.type === 'number') value = parseInt(input.value) || 0;
            else value = input.value;
            try {
              await apiJson(`/api/auth/users/${encodeURIComponent(username)}/privileges`, {
                method: 'PUT', body: { [key]: value }, fallback: 'Not saved',
              });
              input.dataset.saved = String(value);
            } catch (e) {
              if (input.type === 'checkbox') input.checked = !value;
              else input.value = input.dataset.saved ?? input.defaultValue;
              uiModule.showError(errorText(e, `Couldn't save the privilege for ${username}.`));
            }
          };
          if (input.type === 'checkbox') input.addEventListener('change', handler);
          else input.addEventListener('change', handler);
        });
      }

      const passwordBtn = row.querySelector('[data-adm-reset-password]');
      passwordBtn?.addEventListener('click', async (e) => {
        e.stopPropagation();
        const options = { title: 'Change password', inputType: 'password', maxLength: 72 };
        const password = await uiModule.styledPrompt(`New password for "${u.username}". Their existing sessions will be signed out.`, options);
        if (password === null) return;
        const confirmation = await uiModule.styledPrompt('Confirm the new password', options);
        if (confirmation === null) return;
        if (password !== confirmation) { uiModule.showError('Passwords do not match'); return; }
        passwordBtn.disabled = true;
        try {
          await apiJson(`/api/auth/users/${encodeURIComponent(u.username)}/password`, {
            method: 'PUT', body: { new_password: password }, fallback: 'Failed to change password',
          });
          uiModule.showToast('Password changed. Existing sessions signed out.');
        } catch (e) { uiModule.showError(errorText(e, 'Failed to change password')); }
        finally { passwordBtn.disabled = false; }
      });

      const renameBtn = row.querySelector('[data-adm-rename-user]');
      if (renameBtn) {
        renameBtn.addEventListener('click', async (e) => {
          e.stopPropagation();
          const oldUsername = renameBtn.dataset.admRenameUser;
          const next = await uiModule.styledPrompt(`Rename "${oldUsername}"`, {
            defaultValue: oldUsername,
            placeholder: 'New username',
            confirmText: 'Rename',
          });
          const username = (next || '').trim();
          if (!username || username === oldUsername) return;
          try {
            const data = await apiJson(`/api/auth/users/${encodeURIComponent(oldUsername)}/rename`, {
              method: 'PUT', body: { username }, fallback: 'Failed to rename user',
            });
            if (data.renamed_self) {
              window.location.reload();
              return;
            }
            loadUsers();
          } catch (err) {
            uiModule.showError(errorText(err, 'Failed to rename user'));
          }
        });
      }

      const delBtn = row.querySelector('[data-adm-del-user]');
      if (delBtn) {
        delBtn.addEventListener('click', async (e) => {
          e.stopPropagation();
          const username = delBtn.dataset.admDelUser;
          if (!await uiModule.styledConfirm(`Move "${username}" to the Trash? They are signed out and their API tokens are revoked; restore from the Trash.`,
            { title: 'Move to Trash', confirmText: 'Move to Trash', danger: true })) return;
          let data;
          try {
            data = await apiJson('/api/auth/users', { method: 'DELETE', body: { username }, fallback: 'Failed to remove user' });
          } catch (e) { uiModule.showError(errorText(e, 'Failed to remove user')); return; }
          loadUsers();
          const undo = data.undo || {};
          if (undo.source) undoToast(`Moved "${username}" to the Trash (signed out, API tokens revoked)`, undo.source, undo.id, { onRestored: loadUsers });
        });
      }

      const adminToggleBtn = row.querySelector('[data-adm-toggle-admin]');
      if (adminToggleBtn) {
        adminToggleBtn.addEventListener('click', async (e) => {
          e.stopPropagation();
          const username = adminToggleBtn.dataset.admToggleAdmin;
          const makeAdmin = adminToggleBtn.dataset.makeAdmin === '1';
          const confirmMsg = makeAdmin
            ? `Grant admin rights to "${username}"? They'll get full access to all settings and users — including the power to demote or remove other admins (you included).`
            : `Revoke admin rights from "${username}"? They'll lose access to the admin panel.`;
          if (!await uiModule.styledConfirm(confirmMsg, { confirmText: makeAdmin ? 'Make admin' : 'Revoke admin', danger: !makeAdmin })) return;
          adminToggleBtn.disabled = true;
          try {
            const data = await apiJson(`/api/auth/users/${encodeURIComponent(username)}/admin`, {
              method: 'PUT', body: { is_admin: makeAdmin }, fallback: 'Failed to change admin status',
            });
            if (data.self) { window.location.reload(); return; }
            loadUsers();
          } catch (err) {
            uiModule.showError(errorText(err, 'Failed to change admin status'));
            adminToggleBtn.disabled = false;
          }
        });
      }

      list.appendChild(row);
    });
  } catch (e) { renderError(list, { text: 'Could not load the users.', error: e, onRetry: loadUsers }); }
}

async function _loadModelsForUser(username, allowedSet, modelsRestricted, blockAllModels, privPanel) {
  const listEl = privPanel.querySelector(`.priv-models-list[data-user="${username}"]`);
  if (!listEl) return;
  try {
    const data = await apiJson('/api/model-endpoints');
    const allModels = [];
    const inventory = new Set();
    (Array.isArray(data) ? data : []).forEach(ep => {
      (ep.models || []).forEach(mid => inventory.add(mid));
      if (!ep.online) return;
      (ep.models || []).forEach(mid => {
        allModels.push({ mid, epName: ep.name || '', display: mid.split('/').pop() });
      });
    });
    if (!allModels.length) {
      listEl.innerHTML = '<span style="color:var(--color-muted);font-size:var(--text-xs);">No models available</span>';
      return;
    }
    let restricted = modelsRestricted;
    let blockAll = blockAllModels;
    const rendered = new Set(allModels.map(m => m.mid));
    const hiddenInventory = [...inventory].filter(mid => !rendered.has(mid));
    let hiddenAllowed = new Set(blockAll ? []
      : (restricted ? [...allowedSet].filter(mid => !rendered.has(mid)) : hiddenInventory));
    listEl.innerHTML = sortModelObjects(allModels).map(m => {
      const checked = !blockAll && (!restricted || allowedSet.has(m.mid)) ? 'checked' : '';
      return `<label>
        <input type="checkbox" class="priv-model-cb" data-mid="${esc(m.mid)}" ${checked}>
        <span>${esc(m.display)}</span>
        <span style="color:var(--color-muted);font-size:calc(10px * var(--font-scale));margin-left:auto;">${esc(m.epName)}</span>
      </label>`;
    }).join('');

    function _saveModels() {
      const checked = [];
      listEl.querySelectorAll('.priv-model-cb').forEach(cb => {
        if (cb.checked) checked.push(cb.dataset.mid);
      });
      const allowed = [...new Set([...checked, ...hiddenAllowed])];
      const everything = checked.length === allModels.length && hiddenInventory.every(mid => hiddenAllowed.has(mid));
      let value, hintText;
      if (everything) {
        restricted = false;
        blockAll = false;
        value = [];
        hintText = 'All models allowed (no restrictions)';
      } else if (allowed.length === 0) {
        restricted = true;
        blockAll = true;
        value = [];
        hintText = 'No models allowed';
      } else {
        restricted = true;
        blockAll = false;
        value = allowed;
        hintText = value.length + ' model(s) allowed';
      }
      const hint = privPanel.querySelector('.priv-models-hint');
      if (hint) hint.textContent = hintText;
      apiJson(`/api/auth/users/${encodeURIComponent(username)}/privileges`, {
        method: 'PUT', body: { allowed_models: value, allowed_models_restricted: restricted, block_all_models: blockAll },
        fallback: 'Not saved',
      }).catch((err) => {
        console.warn('[admin] model access not saved', err);
        uiModule.showError(errorText(err, `Couldn't save the model access for ${username}.`));
      });
    }
    listEl.querySelectorAll('.priv-model-cb').forEach(cb => cb.addEventListener('change', _saveModels));

    privPanel.querySelector(`.priv-models-all[data-user="${username}"]`)?.addEventListener('click', (e) => {
      e.preventDefault();
      listEl.querySelectorAll('.priv-model-cb').forEach(cb => cb.checked = true);
      hiddenAllowed = new Set(hiddenInventory);
      _saveModels();
    });
    privPanel.querySelector(`.priv-models-none[data-user="${username}"]`)?.addEventListener('click', (e) => {
      e.preventDefault();
      listEl.querySelectorAll('.priv-model-cb').forEach(cb => cb.checked = false);
      hiddenAllowed = new Set();
      _saveModels();
    });
  } catch (e) {
    listEl.innerHTML = errorHtml({ text: 'The models could not be loaded.', compact: true });
  }
}

function initSignupToggle() {
  const toggle = el('adm-signupToggle');
  whenPageShown(toggle, () => fetch('/api/auth/status', { credentials: 'same-origin' })
    .then(r => r.json())
    .then(d => { toggle.checked = !!d.signup_enabled; })
    .catch(e => console.warn('Auth status fetch failed:', e)), 'admin-signup');
  toggle.addEventListener('change', async () => {
    const want = toggle.checked;
    try {
      const data = await apiJson('/api/auth/open-signup', { method: 'PUT', body: { enabled: want }, fallback: 'Not saved' });
      toggle.checked = !!data.signup_enabled;
    } catch (e) {
      toggle.checked = !want;
      uiModule.showError(errorText(e, 'Could not change open signup.'));
    }
  });
}

function initAddUser() {
  whenPageShown(el('adm-newPassword'), () => apiJson('/api/auth/policy')
    .then(policy => {
      if (!policy) return;
      _authPolicy = policy;
      const admPw = el('adm-newPassword');
      if (admPw) admPw.placeholder = `Password (min ${policy.password_min_length})`;
    })
    .catch(() => {}), 'admin-policy');
  el('adm-addBtn').addEventListener('click', async () => {
    const msg = el('adm-addMsg');
    msg.textContent = ''; msg.className = '';
    const username = el('adm-newUsername').value.trim();
    const password = el('adm-newPassword').value;
    const is_admin = el('adm-newIsAdmin').checked;
    if (!username) { msg.textContent = 'Username required'; msg.className = 'admin-error'; return; }
    if (password.length < _authPolicy.password_min_length) { msg.textContent = `Password must be at least ${_authPolicy.password_min_length} characters`; msg.className = 'admin-error'; return; }
    if (_authPolicy.reserved_usernames.includes(username.toLowerCase())) { msg.textContent = 'This username is reserved'; msg.className = 'admin-error'; return; }
    el('adm-addBtn').disabled = true;
    try {
      await apiJson('/api/auth/users', { body: { username, password, is_admin }, fallback: 'Failed' });
      msg.textContent = 'User created'; msg.className = 'admin-success'; el('adm-newUsername').value = ''; el('adm-newPassword').value = ''; el('adm-newIsAdmin').checked = false; loadUsers();
    } catch (e) { msg.textContent = errorText(e, 'Request failed'); msg.className = 'admin-error'; }
    el('adm-addBtn').disabled = false;
  });
}

function _isLocalEndpoint(url) {
  if (!url) return false;
  try {
    const u = new URL(url);
    const h = u.hostname.toLowerCase();
    if (h === 'localhost' || h === '127.0.0.1' || h === '0.0.0.0') return true;
    if (h.endsWith('.local')) return true;
    if (/^10\./.test(h)) return true;
    if (/^192\.168\./.test(h)) return true;
    if (/^172\.(1[6-9]|2[0-9]|3[01])\./.test(h)) return true;
    if (/^100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\./.test(h)) return true;
    if (!h.includes('.')) return true;
    return false;
  } catch { return false; }
}

async function _refreshAfterEndpointChange(deletedEndpointId) {
  try {
    const sm = window.sessionModule;
    const pending = sm && sm.getPendingChat ? sm.getPendingChat() : null;
    if (deletedEndpointId && pending && String(pending.endpointId || '') === String(deletedEndpointId)) {
      if (sm.setPendingChat) sm.setPendingChat(null);
    }
  } catch (_) {}
  try {
    if (window.modelsModule && window.modelsModule.refreshModels) {
      await window.modelsModule.refreshModels(true);
    }
  } catch (_) {}
  try {
    window.dispatchEvent(new CustomEvent('ge:model-endpoints-updated', {
      detail: { deletedEndpointId: deletedEndpointId || null }
    }));
  } catch (_) {}
  try {
    if (window.sessionModule && window.sessionModule.updateModelPicker) {
      window.sessionModule.updateModelPicker();
    }
  } catch (_) {}
}

function _updateEndpointBulkControls() {
  const selectBtn = el('adm-epSelectBtn');
  const probeBtn = el('adm-epProbeAllBtn');
  const bulk = el('adm-epBulkActions');
  const count = el('adm-epSelectedCount');
  if (selectBtn) {
    selectBtn.classList.toggle('active', _endpointSelectMode);
    selectBtn.setAttribute('aria-pressed', _endpointSelectMode ? 'true' : 'false');
    selectBtn.style.display = _endpointSelectMode ? 'none' : 'inline-flex';
  }
  if (probeBtn) probeBtn.style.display = _endpointSelectMode ? 'none' : 'inline-flex';
  if (bulk) bulk.style.display = _endpointSelectMode ? 'inline-flex' : 'none';
  if (count) count.textContent = `${_selectedEndpointIds.size} selected`;
  const deleteBtn = el('adm-epDeleteSelectedBtn');
  if (deleteBtn) deleteBtn.disabled = _selectedEndpointIds.size === 0;
}

function _ensureEndpointBulkControls() {
  const probeBtn = el('adm-epProbeAllBtn');
  if (!probeBtn || el('adm-epSelectBtn')) {
    _updateEndpointBulkControls();
    return;
  }
  const selectBtn = document.createElement('button');
  selectBtn.type = 'button';
  selectBtn.id = 'adm-epSelectBtn';
  selectBtn.className = 'admin-btn-sm';
  selectBtn.title = 'Select endpoints to delete';
  selectBtn.setAttribute('aria-pressed', 'false');
  selectBtn.style.cssText = 'font-size:var(--text-xs);font-weight:normal;display:inline-flex;align-items:center;gap:4px;';
  selectBtn.innerHTML = icon('circle-dot', { size: 11 }) + 'Select';

  const bulk = document.createElement('span');
  bulk.id = 'adm-epBulkActions';
  bulk.style.cssText = 'display:none;align-items:center;gap:5px;';
  bulk.innerHTML = `
    <span id="adm-epSelectedCount" style="font-size:var(--text-xs);font-weight:normal;opacity:max(.65, var(--dim-min));white-space:nowrap;">0 selected</span>
    <button type="button" class="admin-btn-sm" id="adm-epSelectAllBtn" style="font-size:var(--text-xs);font-weight:normal;">All</button>
    <button type="button" class="admin-btn-delete" id="adm-epDeleteSelectedBtn" disabled style="font-size:var(--text-xs);display:inline-flex;align-items:center;gap:4px;">${icon('trash-2', { size: 11 })}Delete</button>
    <button type="button" class="admin-btn-sm" id="adm-epCancelSelectBtn" style="font-size:var(--text-xs);font-weight:normal;display:inline-flex;align-items:center;gap:4px;">${icon('x', { size: 11 })}Cancel</button>`;
  probeBtn.before(selectBtn, bulk);

  selectBtn.addEventListener('click', () => {
    _endpointSelectMode = true;
    _selectedEndpointIds.clear();
    loadEndpoints();
  });
  el('adm-epCancelSelectBtn')?.addEventListener('click', () => {
    _endpointSelectMode = false;
    _selectedEndpointIds.clear();
    loadEndpoints();
  });
  el('adm-epSelectAllBtn')?.addEventListener('click', () => {
    document.querySelectorAll('[data-adm-ep-select]').forEach(cb => {
      cb.checked = true;
      _selectedEndpointIds.add(cb.dataset.admEpSelect);
    });
    _updateEndpointBulkControls();
  });
  el('adm-epDeleteSelectedBtn')?.addEventListener('click', async () => {
    const ids = Array.from(_selectedEndpointIds);
    if (!ids.length) return;
    const ok = await uiModule.styledConfirm(
      `Delete ${ids.length} selected endpoint${ids.length === 1 ? '' : 's'}?`,
      { confirmText: 'Delete', danger: true }
    );
    if (!ok) return;
    const deleteBtn = el('adm-epDeleteSelectedBtn');
    if (deleteBtn) deleteBtn.disabled = true;
    document.querySelectorAll('[data-adm-ep-id]').forEach(row => {
      if (_selectedEndpointIds.has(row.dataset.admEpId)) row.remove();
    });
    const results = await Promise.all(ids.map(async id => {
      try {
        const res = await fetch(`/api/model-endpoints/${encodeURIComponent(id)}`, {
          method: 'DELETE', credentials: 'same-origin'
        });
        return res.ok;
      } catch (_) {
        return false;
      }
    }));
    const deletedCount = results.filter(Boolean).length;
    _endpointSelectMode = false;
    _selectedEndpointIds.clear();
    await _refreshAfterEndpointChange(ids.length === 1 ? ids[0] : null);
    await loadEndpoints();
    if (uiModule?.showToast) {
      const failedCount = ids.length - deletedCount;
      uiModule.showToast(
        failedCount
          ? `Deleted ${deletedCount}/${ids.length} endpoints; ${failedCount} failed`
          : `Deleted ${deletedCount} endpoint${deletedCount === 1 ? '' : 's'}`,
        failedCount ? 4200 : 1800
      );
    }
  });
  _updateEndpointBulkControls();
}

function shouldDisplayEndpointBaseUrl(ep) {
  if (!ep || !ep.base_url) return false;
  if (isFeatherlessEndpoint(ep)) return false;
  return true;
}

function isFeatherlessEndpoint(ep) {
  if (!ep) return false;
  if (ep.provider === 'featherless') return true;
  const url = String(ep.base_url || '').toLowerCase();
  try {
    const host = new URL(url).hostname;
    return host === 'api.featherless.ai' || host.endsWith('.featherless.ai');
  } catch (_) {
    return url.includes('api.featherless.ai');
  }
}

function endpointDetailHtml(ep, category) {
  const showUrl = shouldDisplayEndpointBaseUrl(ep);
  const copyBtn = (showUrl && category === 'local')
    ? `<button type="button" class="admin-ep-copy-btn" data-adm-copy-url="${esc(ep.base_url)}" title="Copy URL" aria-label="Copy URL" style="background:none;border:none;padding:0 2px;margin-left:6px;cursor:pointer;color:inherit;opacity:max(0.45, var(--dim-min));vertical-align:-2px;line-height:1;">${icon('copy', { size: 11 })}</button>`
    : '';
  const keyLabel = ep.has_key
    ? (ep.api_key_fingerprint ? ` (key ${esc(ep.api_key_fingerprint)})` : ' (key set)')
    : '';
  const parts = [];
  if (showUrl) {
    parts.push(esc(ep.base_url) + copyBtn);
    if (keyLabel) parts.push(keyLabel);
  } else if (keyLabel) {
    parts.push(keyLabel.trim());
  }
  if (!parts.length) return '';
  return `<div class="admin-ep-detail">${parts.join('')}</div>`;
}

function renderFeatherlessPanel(panel, ep, row) {
  const epId = ep.id;
  const initialPinned = Array.isArray(ep.pinned_models)
    ? ep.pinned_models
    : (typeof ep.pinned_models === 'string' ? JSON.parse(ep.pinned_models || '[]') : []);
  const enabledSet = new Set(initialPinned);
  panel.dataset.pickerMode = 'pinned';

  panel.innerHTML = `<div class="mcp-tools-header">
    <span>Featherless Catalog</span>
  </div>
  <div class="featherless-panel" style="display:flex;flex-direction:column;gap:12px;padding:6px 0;">
    <div class="featherless-search-bar" style="position:relative;display:flex;align-items:center;">
      <input type="search" class="mcp-tools-search featherless-search-input" placeholder="Search Featherless models (min 2 chars)..." style="width:100%;box-sizing:border-box;" data-featherless-search="${esc(epId)}">
      <span class="featherless-spinner-host" style="display:none;position:absolute;right:8px;font-size:calc(10px * var(--font-scale));opacity:max(0.55, var(--dim-min));">Searching...</span>
    </div>
    <div class="featherless-enabled-section">
      <div style="font-size:var(--text-xs);font-weight:600;opacity:max(0.8, var(--dim-min));margin-bottom:4px;">
        Enabled models (<span class="featherless-enabled-count">${enabledSet.size}</span>)
      </div>
      <div class="featherless-enabled-list mcp-tools-list" style="max-height:160px;overflow-y:auto;"></div>
    </div>
    <div class="featherless-results-section">
      <div style="font-size:var(--text-xs);font-weight:600;opacity:max(0.8, var(--dim-min));margin-bottom:4px;">
        Search results
      </div>
      <div class="featherless-results-list mcp-tools-list" style="max-height:280px;overflow-y:auto;">
        <span class="featherless-search-hint" style="opacity:max(0.5, var(--dim-min));font-size:var(--text-xs);padding:4px 0;display:block;">Type at least 2 characters to search over 20,000+ models.</span>
      </div>
      <div class="featherless-pagination" style="display:none;margin-top:6px;text-align:center;">
        <button type="button" class="admin-btn-sm featherless-load-more" style="width:100%;">Load more</button>
      </div>
    </div>
  </div>`;

  const searchInput = panel.querySelector('.featherless-search-input');
  const spinnerHost = panel.querySelector('.featherless-spinner-host');
  const enabledListEl = panel.querySelector('.featherless-enabled-list');
  const enabledCountSpan = panel.querySelector('.featherless-enabled-count');
  const resultsList = panel.querySelector('.featherless-results-list');
  const paginationHost = panel.querySelector('.featherless-pagination');
  const loadMoreBtn = panel.querySelector('.featherless-load-more');

  const showSpinner = () => { if (spinnerHost) spinnerHost.style.display = 'inline-flex'; };
  const hideSpinner = () => { if (spinnerHost) spinnerHost.style.display = 'none'; };

  const formatTokens = (tokens) => {
    if (!tokens || typeof tokens !== 'number') return '';
    if (tokens >= 1000000) return `${(tokens / 1000000).toFixed(tokens % 1000000 === 0 ? 0 : 1)}M`;
    if (tokens >= 1000) return `${Math.round(tokens / 1024)}k`;
    return String(tokens);
  };

  const updateHeaderCount = () => {
    const countBadge = row ? row.querySelector(`[data-adm-ep-models-count="${epId}"]`) : null;
    if (countBadge) {
      countBadge.textContent = `${enabledSet.size} models enabled`;
    }
    if (enabledCountSpan) {
      enabledCountSpan.textContent = String(enabledSet.size);
    }
    ep.pinned_models = Array.from(enabledSet);
  };

  const saveState = async (before) => {
    try {
      await apiJson(`/api/model-endpoints/${encodeURIComponent(epId)}/models`, {
        method: 'PATCH', body: { pinned_models: Array.from(enabledSet) },
      });
      _refreshAfterEndpointChange();
    } catch (err) {
      enabledSet.clear();
      for (const id of before || []) enabledSet.add(id);
      updateHeaderCount();
      renderEnabledList();
      syncSearchCheckboxes();
      uiModule.showToast(errorText(err, 'Featherless models not saved.'), { kind: 'error' });
    }
  };

  const syncSearchCheckboxes = () => {
    resultsList.querySelectorAll('input[data-featherless-search-id]').forEach(cb => {
      const id = cb.dataset.featherlessSearchId;
      cb.checked = enabledSet.has(id);
    });
  };

  const renderEnabledList = () => {
    if (!enabledListEl) return;
    if (enabledSet.size === 0) {
      enabledListEl.innerHTML = '<span style="opacity:max(0.5, var(--dim-min));font-size:var(--text-xs);padding:4px 0;display:block;">No models enabled. Search below to add models.</span>';
      return;
    }
    const sortedIds = Array.from(enabledSet).sort((a, b) => a.localeCompare(b));
    enabledListEl.innerHTML = sortedIds.map(id => {
      const displayName = id.split('/').pop() || id;
      return `<div title="${esc(id)}" data-ep-model-row="${esc(id)}" data-model-id="${esc(id)}" class="adm-model-row">
        <label class="adm-model-label">
          <input type="checkbox" class="adm-cb-hidden" data-featherless-enabled-id="${esc(id)}" checked>
          <span class="adm-check-dot" aria-hidden="true"></span>
          <span class="adm-model-name">${esc(displayName)}</span>
        </label>
      </div>`;
    }).join('');

    enabledListEl.querySelectorAll('input[data-featherless-enabled-id]').forEach(cb => {
      cb.addEventListener('change', () => {
        const id = cb.dataset.featherlessEnabledId;
        if (!cb.checked) {
          const before = Array.from(enabledSet);
          enabledSet.delete(id);
          updateHeaderCount();
          renderEnabledList();
          syncSearchCheckboxes();
          saveState(before);
        }
      });
    });
    enabledListEl.querySelectorAll('[data-ep-model-row]').forEach(r => r.addEventListener('click', (ev) => {
      if (ev.target.closest('label, input')) return;
      lazyOpen(() => import('../models/settings.js'), m => m.openModelSettings({ model: r.dataset.epModelRow, endpoint: epId }), 'the Models window');
    }));
  };

  renderEnabledList();

  let currentQuery = '';
  let currentPage = 1;
  let searchAbortController = null;
  let searchTimeout = null;
  let isSearching = false;

  const renderSearchResults = (items, append = false, hasMore = false) => {
    if (!append) {
      resultsList.innerHTML = '';
    }
    if (!items || items.length === 0) {
      if (!append) {
        resultsList.innerHTML = emptyHtml({ text: 'No models match your search.', compact: true });
      }
      if (paginationHost) paginationHost.style.display = 'none';
      return;
    }

    const itemsHtml = items.map(item => {
      const isChecked = enabledSet.has(item.id);
      const displayName = item.name || item.id;
      const ctx = item.context_length ? `${formatTokens(item.context_length)} ctx` : '';
      return `<div title="${esc(item.id)}" data-ep-model-row data-model-id="${esc(item.id)}" class="adm-model-row">
        <label class="adm-model-label" style="width:100%;">
          <input type="checkbox" class="adm-cb-hidden" data-featherless-search-id="${esc(item.id)}" ${isChecked ? 'checked' : ''}>
          <span class="adm-check-dot" aria-hidden="true"></span>
          <span class="adm-model-name" style="flex:1;">${esc(displayName)}</span>
          ${ctx ? `<span class="admin-badge" style="margin-left:auto;font-size:calc(9px * var(--font-scale));opacity:max(0.6, var(--dim-min));">${esc(ctx)}</span>` : ''}
        </label>
      </div>`;
    }).join('');

    if (append) {
      resultsList.insertAdjacentHTML('beforeend', itemsHtml);
    } else {
      resultsList.innerHTML = itemsHtml;
    }

    resultsList.querySelectorAll('input[data-featherless-search-id]').forEach(cb => {
      if (cb.dataset.listenerAttached) return;
      cb.dataset.listenerAttached = '1';
      cb.addEventListener('change', () => {
        const id = cb.dataset.featherlessSearchId;
        const before = Array.from(enabledSet);
        if (cb.checked) {
          enabledSet.add(id);
        } else {
          enabledSet.delete(id);
        }
        updateHeaderCount();
        renderEnabledList();
        syncSearchCheckboxes();
        saveState(before);
      });
    });

    if (paginationHost) {
      paginationHost.style.display = hasMore ? '' : 'none';
    }
  };

  if (searchInput) {
    searchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        e.stopPropagation();
      }
    });

    searchInput.addEventListener('input', () => {
      if (searchTimeout) clearTimeout(searchTimeout);
      searchTimeout = setTimeout(async () => {
        const q = searchInput.value.trim();
        if (q.length < 2) {
          if (searchAbortController) searchAbortController.abort();
          hideSpinner();
          resultsList.innerHTML = '<span class="featherless-search-hint" style="opacity:max(0.5, var(--dim-min));font-size:var(--text-xs);padding:4px 0;display:block;">Type at least 2 characters to search over 20,000+ models.</span>';
          if (paginationHost) paginationHost.style.display = 'none';
          return;
        }

        if (searchAbortController) {
          searchAbortController.abort();
        }
        searchAbortController = new AbortController();
        currentQuery = q;
        currentPage = 1;
        showSpinner();

        try {
          const data = await apiJson(`/api/model-endpoints/${epId}/catalog-search?q=${encodeURIComponent(q)}&page=1&per_page=50`, {
            signal: searchAbortController.signal,
          });
          renderSearchResults(data.items, false, data.has_more);
        } catch (err) {
          if (err.name === 'AbortError') return;
          resultsList.innerHTML = errorHtml({ text: errorText(err, 'The search failed.'), compact: true });
          if (paginationHost) paginationHost.style.display = 'none';
        } finally {
          hideSpinner();
        }
      }, 250);
    });
  }

  if (loadMoreBtn) {
    loadMoreBtn.addEventListener('click', async (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (!currentQuery || isSearching) return;
      isSearching = true;
      loadMoreBtn.disabled = true;
      loadMoreBtn.textContent = 'Loading...';
      currentPage += 1;

      try {
        const data = await apiJson(`/api/model-endpoints/${epId}/catalog-search?q=${encodeURIComponent(currentQuery)}&page=${currentPage}&per_page=50`);
        renderSearchResults(data.items, true, data.has_more);
      } catch (err) {
        if (typeof uiModule !== 'undefined' && uiModule?.showToast) {
          uiModule.showToast(`Failed to load more models: ${err.message}`, 4000);
        }
      } finally {
        isSearching = false;
        loadMoreBtn.disabled = false;
        loadMoreBtn.textContent = 'Load more';
      }
    });
  }
}

function _endpointTitle(ep) {
  if (isFeatherlessEndpoint(ep) && (!ep.name || ep.name === 'api.featherless.ai')) return 'Featherless.ai';
  return ep.name;
}

function _endpointCounts(ep) {
  const epModels = Array.isArray(ep.models) ? ep.models : [];
  const pinnedModels = Array.isArray(ep.pinned_models) ? ep.pinned_models : [];
  const visibleCount = ep.picker_requires_pinning ? pinnedModels.length : epModels.length;
  const totalCount = Number.isFinite(Number(ep.model_count))
    ? Number(ep.model_count)
    : visibleCount + (ep.hidden_count || 0);
  const countText = isFeatherlessEndpoint(ep)
    ? `${visibleCount} models enabled`
    : `${visibleCount}/${totalCount} models enabled`;
  return { visibleCount, totalCount, countText };
}

function _endpointStatusBadge(ep) {
  const { countText } = _endpointCounts(ep);
  if (ep.status === 'empty') return '<span class="admin-badge">no models</span>';
  if (ep.online) return `<span class="admin-badge" data-adm-ep-models-count="${ep.id}">${countText}</span>`;
  return '<span class="admin-badge admin-badge-off">offline</span>';
}

function _endpointRowHtml(ep, view) {
  const category = ep.category || (_isLocalEndpoint(ep.base_url) ? 'local' : 'api');
  const kindLabel = ep.endpoint_kind && ep.endpoint_kind !== 'auto' ? ep.endpoint_kind.toUpperCase() : '';
  const justAddedClass = (_recentlyAddedEpId && String(ep.id) === _recentlyAddedEpId) ? ' adm-ep-just-added' : '';
  const { totalCount } = _endpointCounts(ep);
  const logo = `<span class="adm-ep-row-logo" style="display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;flex-shrink:0;opacity:0.9;">${providerLogoFromUrl(ep.base_url) || ''}</span>`;
  const imageBadge = ep.model_type === 'image' ? '<span class="admin-badge" style="background:color-mix(in srgb, var(--accent) 20%, transparent);color:var(--accent);">Image</span>' : '';
  const offBadge = ep.is_enabled ? '' : '<span class="admin-badge admin-badge-off">disabled</span>';
  if (view === 'models') {
    const hasModels = ep.online && (totalCount > 0 || isFeatherlessEndpoint(ep));
    return `
        <div class="admin-user-row${ep.is_enabled ? '' : ' admin-ep-disabled'}${justAddedClass}" data-adm-ep-id="${ep.id}">
          <div style="display:flex;align-items:center;justify-content:space-between;${hasModels ? 'cursor:pointer;' : ''}padding:4px 0;" data-adm-ep-header="${ep.id}">
            <div class="admin-user-info" style="flex:1;flex-wrap:wrap;gap:0.3rem;align-items:center;">
              ${logo}
              <span class="admin-user-name">${esc(_endpointTitle(ep))}</span>
              <span class="admin-badge">${ep.host ? 'Host' : 'API'}</span>
              ${imageBadge}
              ${_endpointStatusBadge(ep)}
              ${offBadge}
            </div>
            ${hasModels ? icon('chevron-down', { size: 12, cls: 'admin-user-chevron', attrs: 'style="opacity:0.3;transition:transform 0.2s,opacity 0.2s;"' }) : ''}
          </div>
          ${hasModels ? `<div class="mcp-tools-panel hidden" data-adm-ep-models-panel="${ep.id}"></div>` : ''}
        </div>`;
  }
  return `
        <div class="admin-user-row${ep.is_enabled ? '' : ' admin-ep-disabled'}${justAddedClass}" data-adm-ep-id="${ep.id}">
          <div style="display:flex;align-items:center;justify-content:space-between;padding:4px 0;" data-adm-ep-header="${ep.id}">
            <div class="admin-user-info" style="flex:1;flex-wrap:wrap;gap:0.3rem;align-items:center;">
              ${_endpointSelectMode ? `<label class="adm-model-row adm-endpoint-select-label" title="Select ${esc(ep.name)}">
                <input type="checkbox" class="adm-cb-hidden" data-adm-ep-select="${ep.id}" aria-label="Select ${esc(ep.name)}" ${_selectedEndpointIds.has(String(ep.id)) ? 'checked' : ''}>
                <span class="adm-check-dot adm-endpoint-select-dot" aria-hidden="true"></span>
              </label>` : ''}
              ${logo}
              <span class="admin-user-name">${esc(_endpointTitle(ep))}</span>
              ${imageBadge}
              <span class="admin-badge"${kindLabel ? ` title="Kind: ${esc(kindLabel.toLowerCase())}"` : ''}>${ep.host ? 'Host' : 'API'}</span>
              ${_endpointStatusBadge(ep)}
              ${offBadge}
            </div>
            <div style="display:flex;gap:4px;align-items:center;">
              ${_endpointSelectMode ? '' : `
                ${ep.host ? '' : `<button class="admin-btn-sm" data-adm-edit-ep="${ep.id}" title="Name, address and API key">Edit</button>`}
                <button class="admin-btn-sm" data-adm-toggle-ep="${ep.id}">${ep.is_enabled ? 'Disable' : 'Enable'}</button>
                <button class="admin-btn-delete" data-adm-del-ep="${ep.id}" data-adm-ep-online="${ep.online ? '1' : '0'}">Delete</button>`}
            </div>
          </div>
          ${endpointDetailHtml(ep, category)}
        </div>`;
}

function _fmtCtx(n) {
  if (!n) return '';
  return n >= 1024 ? `${Math.round(n / 1024)}k` : String(n);
}

async function _loadHostContext(epId, into) {
  try {
    const host = await apiJson(`/api/model-hosts/${encodeURIComponent(epId)}`);
    ((host.status && host.status.models) || []).forEach(m => {
      if (m.context_length) into[m.id] = { text: `${_fmtCtx(m.context_length)} ctx`, title: 'Loaded with this context' };
      else if (m.max_context_length) into[m.id] = { text: `up to ${_fmtCtx(m.max_context_length)}`, title: 'Largest context it supports' };
    });
  } catch (_) { /* hint only */ }
}

async function loadEndpoints() {
  const listApi = el('adm-epList-api');
  const listModels = el('adm-epList-models');
  _ensureEndpointBulkControls();
  // Render rows first; don't wait on /api/models or probes.
  const refreshDependentModelUi = (force = false) => {
    setTimeout(() => {
      if (window.modelsModule && window.modelsModule.refreshModels) {
        window.modelsModule.refreshModels(!!force, force ? {} : { cacheOnly: true }).then(() => {
          if (window.sessionModule && window.sessionModule.updateModelPicker) {
            window.sessionModule.updateModelPicker();
          }
        }).catch(() => {});
      }
    }, 0);
  };
  try {
    const res = await fetch('/api/model-endpoints', { credentials: 'same-origin' });
    let data = [];
    if (res.status >= 500) throw new Error(`HTTP ${res.status}`);
    if (res.ok) {
      try { data = await res.json(); } catch { data = []; }
    }
    if (!Array.isArray(data)) data = [];
    _lastEndpoints = data;
    const byEnabled = (a, b) => Number(!!b.is_enabled) - Number(!!a.is_enabled);
    const apiEps = data.filter(ep => !ep.host).sort(byEnabled);
    const allEps = data.slice().sort(byEnabled);
    if (listApi) {
      listApi.innerHTML = apiEps.length
        ? apiEps.map(ep => _endpointRowHtml(ep, 'endpoint')).join('')
        : emptyHtml({ text: 'None yet.', compact: true });
    }
    const openModelPanels = listModels
      ? Array.from(listModels.querySelectorAll('[data-adm-ep-models-panel]:not(.hidden)')).map(p => p.dataset.admEpModelsPanel)
      : [];
    if (listModels) {
      listModels.innerHTML = allEps.length
        ? allEps.map(ep => _endpointRowHtml(ep, 'models')).join('')
        : emptyHtml({ text: 'No hosts or APIs yet. Add one on Hosts.', compact: true });
    }
    const availableIds = new Set(data.map(ep => String(ep.id)));
    Array.from(_selectedEndpointIds).forEach(id => {
      if (!availableIds.has(String(id))) _selectedEndpointIds.delete(id);
    });
    _updateEndpointBulkControls();
    const queryAll = (sel) => {
      const out = [];
      [listApi, listModels].forEach(c => {
        if (c) c.querySelectorAll(sel).forEach(n => out.push(n));
      });
      return out;
    };
    queryAll('[data-adm-toggle-ep]').forEach(btn => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        try {
          await apiJson(`/api/model-endpoints/${encodeURIComponent(btn.dataset.admToggleEp)}`, { method: 'PATCH' });
        } catch (err) {
          uiModule.showToast(errorText(err, 'Not changed.'), { kind: 'error' });
          return;
        }
        await _refreshAfterEndpointChange();
        loadEndpoints();
      });
    });
    queryAll('[data-adm-edit-ep]').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        _openApiDrawer(btn.dataset.admEditEp, btn);
      });
    });
    queryAll('[data-adm-copy-url]').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const url = btn.dataset.admCopyUrl || '';
        if (!url) return;
        uiModule.copyToClipboard(url).then(() => {
          const prev = btn.innerHTML;
          btn.innerHTML = icon('check', { size: 11 });
          btn.style.opacity = '1';
          setTimeout(() => { btn.innerHTML = prev; btn.style.opacity = ''; }, 1400);
        }).catch(() => {});
      });
    });
    queryAll('[data-adm-del-ep]').forEach(btn => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        var epId = btn.dataset.admDelEp;
        var isOffline = btn.dataset.admEpOnline === '0';
        if (!isOffline) {
          var deps = [];
          try {
            var depRes = await fetch('/api/model-endpoints/' + epId + '/dependents', { credentials: 'same-origin' });
            var depData = await depRes.json();
            deps = depData.dependents || [];
          } catch (e) { /* proceed */ }
          var msg = 'Delete this endpoint?';
          if (deps.length) {
            msg += '\n\nThe following settings use this endpoint and will be reset:\n— ' + deps.join('\n— ');
          }
          if (!await uiModule.styledConfirm(msg, { confirmText: 'Delete', danger: true })) return;
        }
        const row = btn.closest('[data-adm-ep-id]');
        if (row) row.remove();
        apiJson('/api/model-endpoints/' + encodeURIComponent(epId), { method: 'DELETE', fallback: 'Not deleted' })
          .then(() => _refreshAfterEndpointChange(epId))
          .then(() => loadEndpoints())
          .catch((err) => {
            uiModule.showToast(errorText(err, 'Not deleted.'), { kind: 'error' });
            loadEndpoints();
          });
      });
    });
    queryAll('[data-adm-ep-select]').forEach(cb => {
      cb.addEventListener('click', e => e.stopPropagation());
      cb.addEventListener('change', () => {
        const id = String(cb.dataset.admEpSelect || '');
        if (cb.checked) _selectedEndpointIds.add(id);
        else _selectedEndpointIds.delete(id);
        _updateEndpointBulkControls();
      });
    });
    if (_recentlyAddedEpId) _recentlyAddedEpId = null;
    (listModels ? Array.from(listModels.querySelectorAll('[data-adm-ep-id]')) : []).forEach(row => {
      const header = row.querySelector('[data-adm-ep-header]');
      if (!header) return;
      let _modelsLoaded = false;
      const hostCtx = {};
      row.style.cursor = 'pointer';
      row.addEventListener('click', async (e) => {
        if (_endpointSelectMode && !e.target.closest('button, input, select, a, label')) {
          const cb = row.querySelector('[data-adm-ep-select]');
          if (cb) {
            cb.checked = !cb.checked;
            cb.dispatchEvent(new Event('change'));
          }
          return;
        }
        // Panel clicks must not bubble to expand/collapse.
        if (e.target.closest('.admin-btn-sm, .admin-btn-delete, .mcp-tools-list, .mcp-tools-header, .mcp-tools-search, input, select, label, button, .featherless-panel, .featherless-search-bar, [data-ep-model-row]')) return;
        const epId = header.dataset.admEpHeader;
        const panel = row.querySelector(`[data-adm-ep-models-panel="${epId}"]`);
        if (!panel) return;
        panel.classList.toggle('hidden');
        const chevron = row.querySelector('.admin-user-chevron');
        const isOpen = !panel.classList.contains('hidden');
        if (chevron) {
          chevron.style.transform = isOpen ? 'rotate(180deg)' : '';
          chevron.style.opacity = `max(${isOpen ? 0.7 : 0.3}, var(--icon-min))`;
        }
        if (!_modelsLoaded && isOpen) {
          _modelsLoaded = true;
          const ep = data.find(x => String(x.id) === String(epId));
          if (ep && isFeatherlessEndpoint(ep)) {
            renderFeatherlessPanel(panel, ep, row);
            return;
          }
          panel.innerHTML = '';
          let _modelsSpin = null;
          const _ld = document.createElement('span');
          _ld.style.cssText = 'opacity:0.55;font-size:var(--text-xs);display:inline-flex;align-items:center;gap:8px;';
          _ld.appendChild(document.createTextNode('Loading models…'));
          try {
            const _sp = (await import('../ui/widgets/spinner.js')).default;
            _modelsSpin = _sp.createWhirlpool(14);
            _modelsSpin.element.style.cssText = 'width:14px;height:14px;margin:0;display:inline-block;';
            _ld.appendChild(_modelsSpin.element);
          } catch (_) {}
          panel.appendChild(_ld);
          const _stopSpin = () => { try { _modelsSpin && _modelsSpin.stop(); } catch (_) {} };
          const _loadingHtml = (label) => `<span style="opacity:max(0.55, var(--dim-min));font-size:var(--text-xs);display:inline-flex;align-items:center;gap:8px;">${esc(label)}</span>`;
          const renderModels = (models, warning = '') => {
            const sortedModels = sortModelObjects(models);
            const usesPinnedPicker = sortedModels.some(m => !!m.picker_requires_pinning);
            panel.dataset.pickerMode = usesPinnedPicker ? 'pinned' : 'hidden';
            const warningHtml = warning ? `<div class="admin-error" style="font-size:var(--text-xs);margin:6px 0;">${esc(warning)}</div>` : '';
            const attachRefresh = () => {
              panel.querySelector(`[data-ep-refresh-models="${epId}"]`)?.addEventListener('click', async (e) => {
                e.preventDefault();
                panel.innerHTML = _loadingHtml('Refreshing models...');
                try {
                  const res = await apiJson(`/api/model-endpoints/${epId}/models?refresh=true&refresh_timeout=60`, { raw: true });
                  const refreshWarning = res.headers.get('X-Model-Refresh-Warning') || '';
                  const refreshedModels = await res.json();
                  renderModels(refreshedModels, refreshWarning);
                  _refreshAfterEndpointChange();
                  if (refreshWarning && uiModule?.showToast) uiModule.showToast(refreshWarning, 6000);
                } catch (_) {
                  renderModels(sortedModels, 'Model refresh failed; kept cached models.');
                }
              });
            };
            if (!sortedModels.length) {
              panel.innerHTML = `<div class="mcp-tools-header">
                <span>Models</span>
                <span style="display:flex;gap:8px;align-items:center;">
                  <a href="#" data-ep-refresh-models="${epId}">Refresh</a>
                </span>
              </div>${warningHtml}<span style="opacity:max(0.5, var(--dim-min));font-size:var(--text-xs);">No models</span>`;
              attachRefresh();
              return;
            }
            const enabledCount = usesPinnedPicker
              ? sortedModels.filter(m => m.is_pinned).length
              : sortedModels.filter(m => !m.is_hidden).length;
            const showSearch = sortedModels.length >= 8;
            const changed = (m) => Object.entries(m.sampling || {}).map(([k, v]) => `${k.replace(/_/g, ' ')} ${v}`).join(', ');
            panel.innerHTML = `<div class="mcp-tools-header">
              <span>Models</span>
              <span style="display:flex;gap:8px;align-items:center;">
                <a href="#" data-ep-refresh-models="${epId}">Refresh</a>
                <a href="#" data-ep-select-all="${epId}">All</a>
                <a href="#" data-ep-select-none="${epId}">None</a>
              </span>
            </div>${warningHtml}${showSearch ? `<input type="search" class="mcp-tools-search" placeholder="Search ${sortedModels.length} models..." data-ep-search="${epId}">` : ''}<div class="mcp-tools-list">` + sortedModels.map(m => {
              const ctx = hostCtx[m.id];
              return `<div title="${esc(m.id)}" data-ep-model-row="${esc(m.id)}" data-search="${esc((m.display + ' ' + m.id).toLowerCase())}" class="adm-model-row">
                <label class="adm-model-label">
                  <input type="checkbox" class="adm-cb-hidden" data-ep-model-id="${esc(m.id)}" ${(usesPinnedPicker ? m.is_pinned : !m.is_hidden) ? 'checked' : ''} aria-label="Show ${esc(m.display)} in pickers">
                  <span class="adm-check-dot" aria-hidden="true"></span>
                  <span class="adm-model-name">${esc(m.display)}</span>
                </label>
                ${changed(m) ? `<span class="adm-model-ctx" title="Generation settings: ${esc(changed(m))}">Generation: ${Object.keys(m.sampling).length} set</span>` : ''}
                ${ctx ? `<span class="adm-model-ctx" title="${esc(ctx.title)}">${esc(ctx.text)}</span>` : ''}
              </div>`;
            }
            ).join('') + '</div>';
            const filterRows = (q) => {
              const needle = q.trim().toLowerCase();
              panel.querySelectorAll('[data-ep-model-row]').forEach(row => {
                row.style.display = (!needle || row.dataset.search.includes(needle)) ? '' : 'none';
              });
            };
            attachRefresh();
            panel.querySelector(`[data-ep-search="${epId}"]`)?.addEventListener('input', (e) => filterRows(e.target.value));
            panel.querySelector(`[data-ep-select-all="${epId}"]`)?.addEventListener('click', (e) => {
              e.preventDefault();
              const before = _checkSnapshot(panel);
              panel.querySelectorAll('[data-ep-model-row]').forEach(row => {
                if (row.style.display !== 'none') row.querySelector('input[type=checkbox]').checked = true;
              });
              _saveEpModelState(epId, panel, before);
            });
            panel.querySelector(`[data-ep-select-none="${epId}"]`)?.addEventListener('click', (e) => {
              e.preventDefault();
              const before = _checkSnapshot(panel);
              panel.querySelectorAll('[data-ep-model-row]').forEach(row => {
                if (row.style.display !== 'none') row.querySelector('input[type=checkbox]').checked = false;
              });
              _saveEpModelState(epId, panel, before);
            });
            panel.querySelectorAll('input[type=checkbox]').forEach(cb => {
              cb.addEventListener('change', () => {
                const before = _checkSnapshot(panel);
                before.set(cb, !cb.checked);
                _saveEpModelState(epId, panel, before);
              });
            });
            panel.querySelectorAll('[data-ep-model-row]').forEach(r => r.addEventListener('click', (ev) => {
              if (ev.target.closest('label, input')) return;
              lazyOpen(() => import('../models/settings.js'), m => m.openModelSettings({ model: r.dataset.epModelRow, endpoint: epId }), 'the Models window');
            }));
          };
          try {
            const ep = data.find(x => String(x.id) === String(epId));
            const [models] = await Promise.all([
              apiJson(`/api/model-endpoints/${epId}/models`),
              ep && ep.host ? _loadHostContext(epId, hostCtx) : null,
            ]);
            _stopSpin();
            renderModels(models);
          } catch (e) { _stopSpin(); panel.innerHTML = errorHtml({ text: 'The models could not be loaded.', compact: true }); }
        }
      });
    });
    openModelPanels.forEach(id => {
      const row = listModels.querySelector(`[data-adm-ep-id="${CSS.escape(id)}"]`);
      if (row && row.querySelector(`[data-adm-ep-models-panel="${CSS.escape(id)}"]`)) row.querySelector('[data-adm-ep-header]')?.click();
    });
    refreshDependentModelUi();
  } catch (e) {
    [listApi, listModels].forEach(c => renderError(c, { text: 'The endpoints could not be loaded.', error: e, onRetry: () => loadEndpoints() }));
  }
}

const _apiKeyState = (ep) => (ep.has_key ? `Stored (${ep.api_key_fingerprint || '…'})` : 'None');

function _apiDrawerHtml(ep) {
  const key = esc(_apiKeyState(ep));
  return `<div class="ms-use" data-api-drawer="${esc(ep.id)}">
      <div class="ms-use-head">Connection <span class="admin-toggle-sub">saved at once</span></div>
      <div class="settings-row ms-row" data-api-row="name">
        <label class="settings-label" for="api-ep-name">Name</label>
        <input type="text" class="settings-select" id="api-ep-name" data-api-field="name" maxlength="80" value="${esc(ep.name || '')}">
      </div>
      <div class="settings-row ms-row" data-api-row="base_url">
        <label class="settings-label" for="api-ep-url">Address</label>
        <input type="url" class="settings-select" id="api-ep-url" data-api-field="base_url" spellcheck="false" value="${esc(ep.base_url || '')}">
        <span class="admin-toggle-sub ms-help">the provider's OpenAI-compatible base URL</span>
      </div>
      <div class="settings-row ms-row" data-api-row="key">
        <span class="settings-label">API key</span>
        <span class="admin-toggle-sub" style="margin:0;flex:1" data-api-key-state>${key}</span>
        <button type="button" class="admin-btn-sm" data-api-act="clear-key"${ep.has_key ? '' : ' hidden'}>Remove</button>
      </div>
      <div class="settings-row ms-row" data-api-row="new-key">
        <label class="settings-label" for="api-ep-key">New key</label>
        <input type="password" autocomplete="off" class="settings-select" id="api-ep-key" placeholder="Paste to replace (never shown again)">
        <button type="button" class="admin-btn-sm" data-api-act="save-key">Save</button>
      </div>
    </div>`;
}

function _openApiDrawer(epId, opener) {
  const find = () => _lastEndpoints.find(x => String(x.id) === String(epId));
  const ep = find();
  if (!ep) return null;
  const refocus = () => {
    const sel = `[data-adm-edit-ep="${window.CSS?.escape ? CSS.escape(String(epId)) : String(epId)}"]`;
    const btn = document.querySelector(sel);
    if (btn && btn !== opener && !opener?.isConnected) { try { btn.focus(); } catch (_) {} }
  };
  const drawer = openDrawer({ id: `api-${epId}`, title: `${ep.name || 'Cloud API'} settings`, opener, onClose: refocus });
  if (!drawer) return null;
  const render = () => { const cur = find(); if (cur) drawer.body.innerHTML = _apiDrawerHtml(cur); };
  const sync = () => {
    const cur = find();
    if (!cur) return;
    const state = drawer.body.querySelector('[data-api-key-state]');
    if (state) state.textContent = _apiKeyState(cur);
    const remove = drawer.body.querySelector('[data-api-act="clear-key"]');
    if (remove) remove.hidden = !cur.has_key;
    const title = drawer.el?.querySelector('.set-drawer-title');
    if (title) title.textContent = `${cur.name || 'Cloud API'} settings`;
  };
  const patch = async (body, done) => {
    try {
      await apiJson(`/api/model-endpoints/${encodeURIComponent(epId)}`, { method: 'PATCH', body });
      await loadEndpoints();
      await _refreshAfterEndpointChange();
      if (done) done();
      sync();
      uiModule.showToast('Saved');
    } catch (err) {
      uiModule.showToast(errorText(err, 'Not saved.'), { kind: 'error' });
    }
  };
  drawer.body.addEventListener('change', (e) => {
    const field = e.target.closest('[data-api-field]');
    if (!field) return;
    const key = field.dataset.apiField;
    const value = String(field.value || '').trim();
    const cur = find();
    if (!value || !cur || value === String(cur[key] || '')) { if (!value && cur) field.value = cur[key] || ''; return; }
    patch({ [key]: value });
  });
  drawer.body.addEventListener('click', async (e) => {
    const act = e.target.closest('[data-api-act]')?.dataset.apiAct;
    if (act === 'save-key') {
      const input = drawer.body.querySelector('#api-ep-key');
      const value = String(input?.value || '').trim();
      if (!value) { input?.focus(); return; }
      patch({ api_key: value }, () => { if (input) input.value = ''; });
    } else if (act === 'clear-key') {
      if (!await uiModule.styledConfirm('Remove the stored API key? Requests to this API then go without one.', { confirmText: 'Remove', danger: true })) return;
      patch({ api_key: '' });
    }
  });
  render();
  return drawer;
}

/** Checkbox states of a Shown in pickers panel (put back when a save fails). */
function _checkSnapshot(panel) {
  return new Map([...panel.querySelectorAll('input.adm-cb-hidden[type=checkbox]')].map(cb => [cb, cb.checked]));
}

async function _saveEpModelState(epId, panel, before = null) {
  const hidden = [];
  const pinned = [];
  const modelToolModes = {};
  const usesPinnedPicker = panel && panel.dataset && panel.dataset.pickerMode === 'pinned';
  panel.querySelectorAll('input.adm-cb-hidden[type=checkbox]').forEach(cb => {
    if (cb.checked) pinned.push(cb.dataset.epModelId);
    else hidden.push(cb.dataset.epModelId);
  });
  panel.querySelectorAll('.adm-model-tool-mode').forEach(sel => {
    const modelId = sel.dataset.epModelId || '';
    const value = String(sel.value || '').toLowerCase();
    const original = String(sel.dataset.originalToolMode || '').toLowerCase();
    if (modelId && (sel.dataset.toolModeTouched === '1' || original)) {
      modelToolModes[modelId] = ['none', 'compact', 'full'].includes(value) ? value : '';
    }
  });
  const total = panel.querySelectorAll('input.adm-cb-hidden[type=checkbox]').length;
  const enabled = usesPinnedPicker ? pinned.length : total - hidden.length;
  const body = usesPinnedPicker ? { pinned_models: pinned } : { hidden };
  if (Object.keys(modelToolModes).length) body.model_tool_modes = modelToolModes;
  try {
    await apiJson(`/api/model-endpoints/${encodeURIComponent(epId)}/models`, { method: 'PATCH', body });
    const row = panel.closest('[data-adm-ep-id]');
    if (row) {
      const badge = row.querySelector('[data-adm-ep-models-count]');
      if (badge) {
        const match = String(badge.textContent || '').match(/\/(\d+)/);
        const canonicalTotal = match ? Number(match[1]) : total;
        badge.textContent = `${enabled}/${canonicalTotal} models enabled`;
      }
    }
    _refreshAfterEndpointChange();
  } catch (e) {
    if (before) for (const [cb, was] of before) cb.checked = was;
    uiModule.showToast(errorText(e, 'Shown in pickers not saved.'), { kind: 'error' });
  }
}

function initEndpointForm() {

  document.addEventListener('click', (e) => {
    const explicit = e.target.closest('[data-go-settings-tab]');
    if (explicit) {
      e.preventDefault();
      const tab = explicit.getAttribute('data-go-settings-tab');
      const settingKey = explicit.getAttribute('data-go-setting');
      if (settingKey) { openSetting({ keys: [settingKey], tab, source: explicit }); return; }
      const scrollTo = explicit.getAttribute('data-go-scroll-to');
      const btn = document.querySelector(`[data-settings-tab="${tab}"]`);
      if (btn) btn.click();
      if (scrollTo) {
        requestAnimationFrame(() => {
          const target = document.querySelector(scrollTo);
          if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
        });
      }
      return;
    }
  });

  const _refreshOfflineCount = () => {
    const lbl = el('adm-epOfflineCount');
    if (!lbl) return;
    const n = document.querySelectorAll('#adm-epList-api [data-adm-ep-id] [data-adm-ep-online="0"]').length;
    lbl.textContent = n > 0 ? `(${n})` : '';
    const btn = el('adm-epClearOfflineBtn');
    if (btn) btn.style.display = n === 0 ? 'none' : '';
  };
  const _obsRoots = ['adm-epList-api']
    .map(id => el(id)).filter(Boolean);
  if (_obsRoots.length) {
    const mo = new MutationObserver(_refreshOfflineCount);
    _obsRoots.forEach(r => mo.observe(r, { childList: true, subtree: true }));
    _refreshOfflineCount();
  }

  const _fetchWithTimeout = async (url, opts = {}, timeoutMs = 25000) => {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), timeoutMs);
    try {
      return await fetch(url, { ...opts, signal: ctrl.signal });
    } finally {
      clearTimeout(timer);
    }
  };
  const _collectAddedEndpointIds = async () => {
    const domIds = Array.from(document.querySelectorAll('#adm-epList-api [data-adm-ep-id]'))
      .map(r => r.getAttribute('data-adm-ep-id'))
      .filter(Boolean);
    if (domIds.length) return Array.from(new Set(domIds));
    try {
      const data = await apiJson('/api/model-endpoints');
      return (Array.isArray(data) ? data : []).filter(ep => ep && !ep.host).map(ep => ep.id).filter(Boolean);
    } catch (_) {
      return [];
    }
  };
  const _setProbeAllButtonLabel = async (btn, text, whirlpoolRef) => {
    btn.innerHTML = '';
    if (whirlpoolRef && whirlpoolRef.element) btn.appendChild(whirlpoolRef.element);
    btn.appendChild(document.createTextNode(text));
  };
  if (!window.__admEpProbeAllWired) {
    window.__admEpProbeAllWired = true;
    document.addEventListener('click', async (ev) => {
      const probeAllBtn = ev.target.closest('#adm-epProbeAllBtn');
      if (!probeAllBtn || probeAllBtn.disabled) return;
      ev.preventDefault();
      probeAllBtn.disabled = true;
      const origHTML = probeAllBtn.innerHTML;
      let _wp = null;
      try {
        try {
          const sp = window.spinnerModule || (await import('../ui/widgets/spinner.js')).default;
          _wp = sp.createWhirlpool(11);
          _wp.element.style.cssText = 'display:inline-flex;width:11px;height:11px;margin:0 4px 0 0;';
          await _setProbeAllButtonLabel(probeAllBtn, 'Probing', _wp);
        } catch (_) {
          probeAllBtn.innerHTML = '<span style="opacity:max(0.7, var(--dim-min));">Probing...</span>';
        }
        const ids = await _collectAddedEndpointIds();
        if (!ids.length) {
          await loadEndpoints();
          if (uiModule && uiModule.showToast) uiModule.showToast('No cloud APIs to probe', 1800);
          return;
        }
        let done = 0;
        let failed = 0;
        const lane = async (id) => {
          try {
            const res = await _fetchWithTimeout(`/api/model-endpoints/${encodeURIComponent(id)}/models?refresh=true&refresh_timeout=20`, {
              credentials: 'same-origin'
            }, 25000);
            if (!res || !res.ok || res.headers.get('X-Model-Refresh-Status') === 'failed') failed += 1;
            else await res.json().catch(() => null);
          } catch (err) {
            failed += 1;
            console.warn('Endpoint probe failed', id, err);
          } finally {
            done += 1;
            try { await _setProbeAllButtonLabel(probeAllBtn, `Probing ${done}/${ids.length}`, _wp); } catch (_) {}
          }
        };
        const queue = [...ids];
        const workers = Array.from({ length: Math.min(4, queue.length) }, () => (async () => {
          while (queue.length) {
            const id = queue.shift();
            if (id) await lane(id);
          }
        })());
        await Promise.all(workers);
        await loadEndpoints();
        await _refreshAfterEndpointChange();
        _refreshOfflineCount();
        if (uiModule && uiModule.showToast) {
          const ok = Math.max(0, ids.length - failed);
          uiModule.showToast(failed ? `Probed ${ok}/${ids.length} endpoints; ${failed} failed` : `Probed ${ids.length} endpoints`, failed ? 4200 : 1800);
        }
      } finally {
        if (_wp) { try { _wp.destroy(); } catch (_) {} }
        probeAllBtn.innerHTML = origHTML;
        probeAllBtn.disabled = false;
      }
    });
  }

  const clearOfflineBtn = el('adm-epClearOfflineBtn');
  if (clearOfflineBtn) {
    clearOfflineBtn.addEventListener('click', async () => {
      const offlineBtns = Array.from(document.querySelectorAll('#adm-epList-api [data-adm-del-ep][data-adm-ep-online="0"]'));
      const ids = offlineBtns.map(b => b.getAttribute('data-adm-del-ep')).filter(Boolean);
      if (!ids.length) {
        if (uiModule && uiModule.showToast) {
          uiModule.showToast('No offline endpoints — nothing to clear', 1800);
        }
        return;
      }
      const confirmMsg = ids.length === 1
        ? 'Remove 1 offline endpoint?'
        : `Remove ${ids.length} offline endpoints?`;
      const ok = await uiModule.styledConfirm(confirmMsg, { confirmText: 'Remove', danger: true });
      if (!ok) return;
      clearOfflineBtn.disabled = true;
      const results = await Promise.all(offlineBtns.map(async (b) => {
        const id = b.getAttribute('data-adm-del-ep');
        try {
          await apiJson('/api/model-endpoints/' + id, { method: 'DELETE', fallback: 'Not removed' });
        } catch (err) {
          if (err?.status !== 404) { console.warn('[admin] endpoint not removed', id, err); return false; }
        }
        b.closest('[data-adm-ep-id]')?.remove();
        return true;
      }));
      clearOfflineBtn.disabled = false;
      const removed = results.filter(Boolean).length;
      const failed = ids.length - removed;
      await _refreshAfterEndpointChange();
      try { await loadEndpoints(); } catch (_) {}
      _refreshOfflineCount();
      if (failed) uiModule?.showError?.(`Removed ${removed} of ${ids.length} offline endpoints; ${failed} failed`);
      else uiModule?.showToast?.(`Removed ${ids.length} offline endpoint${ids.length === 1 ? '' : 's'}`, 1800);
    });
  }


  document.querySelectorAll('.adm-quickstart-section').forEach((sec) => {
    const head = sec.querySelector('.adm-quickstart-toggle');
    if (!head) return;
    const key = 'outis.addModels.' + sec.id + '.open';
    let open = Storage.getBool(key);
    const apply = () => {
      sec.classList.toggle('collapsed', !open);
      head.setAttribute('aria-expanded', open ? 'true' : 'false');
    };
    apply();
    const toggle = () => {
      open = !open;
      Storage.setBool(key, open);
      apply();
    };
    head.addEventListener('click', toggle);
    head.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); }
    });
  });
}


const TOOL_RISK_LABELS = {
  read: ['read', 'Only reads; runs without approval'],
  write: ['writes', 'Changes app data or files; the approval gate can hold it'],
  admin: ['admin', 'Changes app settings or servers; the approval gate can hold it'],
  code: ['runs code', 'Runs shell or Python commands; the approval gate and watch list check it'],
  external: ['external', 'Reaches outside the app (network, email, other services); the approval gate can hold it'],
  destructive: ['deletes', 'Deletes data; the approval gate holds it'],
};

function _safetyTitle(safety, labelNames) {
  const lines = [safety.reason || ''];
  if (safety.verified === false) lines.push('Unverified');
  const actions = Array.isArray(safety.actions) ? safety.actions : [];
  if (actions.length) {
    lines.push('Per action:');
    for (const a of actions) {
      lines.push(`  ${a.action}: ${(a.labels || []).map(id => labelNames[id] || id).join(', ')} (${a.danger})`);
    }
  }
  return lines.filter(Boolean).join('\n');
}

const _openToolCats = new Set();

async function loadBuiltinTools() {
  const list = el('adm-builtin-tools-list');
  if (!list) return;
  try {
    invalidateTools();
    const data = await getTools();
    const tools = data.tools || [];
    if (!tools.length) { list.innerHTML = emptyHtml({ text: 'No tools found', compact: true }); return; }

    const groups = {};
    for (const t of tools) {
      const cat = t.category || 'other';
      if (!groups[cat]) groups[cat] = [];
      groups[cat].push({ ...t, name: t.name || t.id, desc: t.desc || '', ctx: t.tokens ? `~${t.tokens}` : '' });
    }
    const categories = Array.isArray(data.categories) && data.categories.length
      ? data.categories : [{ id: 'other', label: 'Other' }];
    const known = new Set(categories.map(c => c.id));
    for (const cat of Object.keys(groups)) {
      if (!known.has(cat)) categories.push({ id: cat, label: cat });
    }
    const panel = list.closest('[data-settings-panel]');
    const labelInfo = {};
    for (const l of (Array.isArray(data.safety_labels) ? data.safety_labels : [])) labelInfo[l.id] = l;
    const labelNames = Object.fromEntries(Object.entries(labelInfo).map(([id, l]) => [id, l.label]));
    list.innerHTML = '';
    for (const { id: cat, label } of categories) {
      const items = groups[cat];
      if (!items) continue;
      const target = list;
      const enabledCount = items.filter(i => i.enabled).length;
      const totalCount = items.length;
      const catId = 'tool-cat-' + cat.replace(/[^a-zA-Z]/g, '');
      // Some on = indeterminate (set after insert); always-on tools don't count.
      const free = items.some(i => !i.locked) ? items.filter(i => !i.locked) : items;
      const freeOn = free.filter(i => i.enabled).length;
      const allEnabled = freeOn === free.length;
      const mixed = freeOn > 0 && !allEnabled;
      const isOpen = _openToolCats.has(cat);
      let html = `<div class="admin-tool-category" data-category="${esc(cat)}">
        <div class="admin-tool-cat-header" data-tool-cat="${catId}" role="button" tabindex="0" aria-expanded="${isOpen ? 'true' : 'false'}" style="cursor:pointer;display:flex;align-items:center;justify-content:space-between;">
          <span>${esc(label)}</span>
          <span style="display:flex;align-items:center;gap:6px;" class="admin-tool-cat-right">
            <span class="admin-tool-cat-count" style="font-size:calc(10px * var(--font-scale));opacity:max(0.75, var(--dim-min));">${enabledCount}/${totalCount}</span>
            <label class="admin-switch" style="flex-shrink:0;">
              <input type="checkbox" data-tool-cat-toggle="${catId}" ${allEnabled ? 'checked' : ''}${mixed ? ' data-mixed="1" aria-checked="mixed"' : ''} aria-label="${esc('All tools in ' + label)}">
              <span class="admin-slider"></span>
            </label>
            ${icon('chevron-down', { size: 12, cls: 'admin-tool-cat-chevron', attrs: `style="transition:transform 0.2s,opacity 0.2s;${isOpen ? 'transform:rotate(180deg);opacity:max(0.7, var(--icon-min));' : 'opacity:max(0.3, var(--icon-min));'}"` })}
          </span>
        </div>
        <div class="admin-tool-cat-body${isOpen ? '' : ' hidden'}" id="${catId}">`;
      for (const t of items) {
        const risk = TOOL_RISK_LABELS[t.risk] || TOOL_RISK_LABELS.read;
        const safety = t.safety || null;
        const safetyLabels = (safety && safety.labels) || [];
        const dangerTitle = safety ? _safetyTitle(safety, labelNames) : risk[1];
        html += `
        <div class="admin-tool-row" data-tool-row="${esc(t.id)}" data-tool-labels="${esc(safetyLabels.join(' '))}">
          <div class="admin-tool-info">
            <span class="admin-tool-name">${esc(t.name)}</span>
            <span class="admin-tool-desc">${esc(t.desc)}</span>
            ${safetyLabels.length ? `<span class="tool-safety-labels">${safetyLabels.map(id =>
              `<span class="tool-safety-label" data-tool-label="${esc(id)}" title="${esc((labelInfo[id] || {}).description || '')}">${esc(labelNames[id] || id)}</span>`).join('')}</span>` : ''}
          </div>
          <span class="admin-tool-ctx" data-tool-risk="${esc(t.risk || 'read')}"${safety ? ` data-tool-danger="${esc(safety.danger)}"` : ''} title="${esc(dangerTitle)}">${esc(safety ? safety.danger : risk[0])}</span>
          <span class="admin-tool-ctx" title="Approximate context tokens used">${esc(t.ctx)}</span>
          <span class="tool-settings-slot">${toolInstructionsButton(t)}</span>
          <span class="tool-settings-slot">${toolSettingsButton(t)}</span>
          <label class="admin-switch" style="flex-shrink:0;"${t.locked ? ' title="Always on: the agent needs it to talk to you"' : ''}>
            <input type="checkbox" data-tool-id="${esc(t.id)}" ${t.enabled || t.locked ? 'checked' : ''}${t.locked ? ' disabled data-tool-locked="1"' : ''} aria-label="${esc(t.name)}">
            <span class="admin-slider"></span>
          </label>
        </div>`;
      }
      html += '</div></div>';
      target.insertAdjacentHTML('beforeend', html);
    }
    const root = panel || list;
    if (panel) convertAgentToolsPage(panel);
    root.querySelectorAll('input[data-tool-cat-toggle][data-mixed="1"]').forEach(c => { c.indeterminate = true; });
    const toolsById = new Map(tools.map(t => [t.id, { ...t, name: t.name || t.id }]));
    list.querySelectorAll('[data-tool-settings]').forEach(btn => {
      btn.addEventListener('click', event => {
        event.preventDefault();
        event.stopPropagation();
        const id = btn.dataset.toolSettings;
        const toggle = list.querySelector(`input[data-tool-id="${CSS.escape(id)}"]`);
        openToolDrawer(toolsById.get(id), { opener: btn, toggle });
      });
    });
    const toolsHead = el('adm-builtin-tools-card')?.querySelector('h2');
    const status = saveStatus(toolsHead || list);
    wireToolInstructions(list);
    if (panel) refreshAgentToolsPage(panel);
    if (panel && Object.keys(labelInfo).length) {
      renderSafetyFilter(panel, Object.values(labelInfo), tools, {
        async onBulk(label, enabled) {
          invalidateTools();
          try {
            return await apiJson('/api/tools/by-label', { body: { label, enabled }, fallback: 'Failed to update tools' });
          } finally {
            invalidateTools();
            invalidateSettings();
          }
        },
        reload: () => loadBuiltinTools(),
      });
      applySafetyFilter(panel);
    }

    // Toggle clicks don't expand
    root.querySelectorAll('.admin-tool-cat-right').forEach(span => {
      span.addEventListener('click', e => e.stopPropagation());
    });

    root.querySelectorAll('[data-tool-cat]').forEach(header => {
      const toggleCat = () => {
        const body = el(header.dataset.toolCat);
        if (!body) return;
        body.classList.toggle('hidden');
        const chevron = header.querySelector('.admin-tool-cat-chevron');
        const isOpen = !body.classList.contains('hidden');
        header.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
        const cat = header.closest('.admin-tool-category')?.dataset.category;
        if (cat) { if (isOpen) _openToolCats.add(cat); else _openToolCats.delete(cat); }
        if (chevron) {
          chevron.style.transform = isOpen ? 'rotate(180deg)' : '';
          chevron.style.opacity = `max(${isOpen ? 0.7 : 0.3}, var(--icon-min))`;
        }
      };
      header.addEventListener('click', toggleCat);
      header.addEventListener('keydown', e => {
        if (e.target === header && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); toggleCat(); }
      });
    });

    async function _saveToolState(changes) {
      invalidateTools();
      const latest = await getTools();
      const state = new Map(
        (latest.tools || []).map(t => [t.id, !!t.enabled])
      );

      for (const change of changes) {
        if (state.has(change.id)) {
          state.set(change.id, !!change.enabled);
        }
      }

      const disabled = Array.from(state.entries())
        .filter(([, enabled]) => !enabled)
        .map(([id]) => id);

      try {
        await apiJson('/api/tools', { body: { disabled } });

        root.querySelectorAll('input[data-tool-id]').forEach(c => {
          if (state.has(c.dataset.toolId)) {
            c.checked = state.get(c.dataset.toolId);
          }
        });
        root.querySelectorAll('.admin-tool-category').forEach(_updateCatCounter);
      } finally {
        invalidateTools();
        invalidateSettings();
      }
    }
    function _updateCatCounter(catEl) {
      if (!catEl) return;
      const catChecks = catEl.querySelectorAll('input[data-tool-id]');
      const catEnabled = Array.from(catChecks).filter(c => c.checked).length;
      const counter = catEl.querySelector('.admin-tool-cat-count');
      if (counter) counter.textContent = catEnabled + '/' + catChecks.length;
      const catToggle = catEl.querySelector('input[data-tool-cat-toggle]');
      if (catToggle) {
        // All on = on, none = off, some = mixed; always-on tools don't count.
        const free = catEl.querySelectorAll('input[data-tool-id]:not([data-tool-locked])');
        const switchable = free.length ? Array.from(free) : Array.from(catChecks);
        const on = switchable.filter(c => c.checked).length;
        const mixed = on > 0 && on < switchable.length;
        catToggle.checked = (on === switchable.length);
        catToggle.indeterminate = mixed;
        if (mixed) { catToggle.dataset.mixed = '1'; catToggle.setAttribute('aria-checked', 'mixed'); }
        else { delete catToggle.dataset.mixed; catToggle.removeAttribute('aria-checked'); }
      }
    }

    async function _saveWithFeedback(changes) {
      status.saving();
      try {
        await _saveToolState(changes);
        status.saved();
        return true;
      } catch (err) {
        for (const change of changes) {
          const c = root.querySelector(`input[data-tool-id="${CSS.escape(change.id)}"]`);
          if (c) c.checked = !change.enabled;
        }
        root.querySelectorAll('.admin-tool-category').forEach(_updateCatCounter);
        status.failed(errorText(err, "Couldn't save the tool switch."));
        return false;
      }
    }

    root.querySelectorAll('input[data-tool-id]').forEach(chk => {
      chk.addEventListener('change', async () => {
        const catEl = chk.closest('.admin-tool-category');
        _updateCatCounter(catEl);
        await _saveWithFeedback([{ id: chk.dataset.toolId, enabled: chk.checked }]);
        _updateCatCounter(catEl);
      });
    });

    root.querySelectorAll('input[data-tool-cat-toggle]').forEach(chk => {
      chk.addEventListener('change', async () => {
        const catEl = chk.closest('.admin-tool-category');
        if (!catEl) return;
        if (chk.dataset.mixed === '1') chk.checked = false;
        const checked = chk.checked;
        const inputs = Array.from(catEl.querySelectorAll('input[data-tool-id]:not([data-tool-locked])'));
        const changes = inputs.filter(c => c.checked !== checked)
          .map(c => ({ id: c.dataset.toolId, enabled: checked }));
        inputs.forEach(c => { c.checked = checked; });
        _updateCatCounter(catEl);
        if (!changes.length) return;
        await _saveWithFeedback(changes);
        _updateCatCounter(catEl);
      });
    });
  } catch (e) {
    console.error('Failed to load tools:', e);
    list.innerHTML = errorHtml({ text: "Couldn't load the tools.", compact: true });
  }
}



function _renderTokenScopeRows(t) {
  const have = new Set(t.scopes || []);
  return TOKEN_SCOPES.map(s => {
    const action = (s.key.split(':')[1] || '').toLowerCase();
    const pill = action === 'read'
      ? 'background:rgba(150,150,150,0.18);color:var(--color-muted);'
      : 'background:color-mix(in srgb, var(--accent) 18%, transparent);color:var(--accent);';
    const tool = s.label.replace(/\s+(read|write|draft|send|launch|run)$/i, '');
    return `
      <label style="display:flex;align-items:center;gap:8px;min-height:28px;padding:1px 0;">
        <span class="settings-label" style="width:90px;flex-shrink:0;padding:0;font-size:var(--text-sm);">${esc(tool)}</span>
        <span style="font-size:calc(9px * var(--font-scale));font-weight:600;text-transform:uppercase;letter-spacing:0.5px;padding:1px 7px;border-radius:999px;flex-shrink:0;min-width:44px;text-align:center;box-sizing:border-box;${pill}">${esc(action)}</span>
        <span style="font-size:var(--text-xs);line-height:1.35;opacity:max(0.62, var(--dim-min));flex:1;min-width:0;">${esc(s.detail)}</span>
        <label class="admin-switch" style="margin-left:auto;flex-shrink:0;"><input type="checkbox" class="adm-tok-scope" data-token-id="${esc(t.id)}" data-scope="${esc(s.key)}" ${have.has(s.key) ? 'checked' : ''}><span class="admin-slider"></span></label>
      </label>`;
  }).join('');
}

const WEBHOOK_EVENT_LABELS = { 'chat.completed': 'Answer finished', 'chat.message': 'Each message', 'session.created': 'New chat', 'webhook.test': 'Test' };

async function loadTokens() {
  const list = el('adm-tokenList');
  if (!list) return;
  try {
    const tokens = await apiJson('/api/tokens');
    if (!tokens.length) { list.innerHTML = emptyHtml({ text: 'No API tokens', compact: true }); return; }
    const scopesById = new Map(tokens.map(t => [String(t.id), t.scopes || []]));
    list.innerHTML = tokens.map(t => `
      <div class="admin-user-row" data-adm-tok-row="${esc(t.id)}" style="display:block;">
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <div class="admin-user-info" style="flex:1;min-width:0;flex-wrap:wrap;gap:0.3rem;">
            <input type="text" class="adm-tok-rename" data-token-id="${esc(t.id)}" value="${esc(t.name || '')}" placeholder="Token name" style="font-size:var(--text-md);font-weight:600;padding:3px 6px;background:transparent;border:1px solid transparent;border-radius:4px;flex:1 1 100%;min-width:0;width:100%;box-sizing:border-box;" title="Click to rename">
            <span class="admin-badge">${esc(t.token_prefix)}…</span>
            <span class="admin-toggle-sub" style="margin:0;">${[t.owner ? `Owner: ${esc(t.owner)}` : '', t.last_used_at ? `Last used: ${fmtDate(t.last_used_at)}` : 'Never used'].filter(Boolean).join(' · ')}</span>
          </div>
          <button class="admin-btn-sm" data-adm-tok-toggle="${esc(t.id)}" style="opacity:max(0.75, var(--dim-min));">Permissions</button>
          <button class="admin-btn-delete" data-adm-del-token="${esc(t.id)}">Revoke</button>
        </div>
        <div data-adm-tok-perm="${esc(t.id)}" style="display:none;margin-top:8px;padding:8px 4px 0;border-top:1px solid var(--border);">
          ${_renderTokenScopeRows(t)}
          <div class="adm-tok-scope-msg" data-token-id="${esc(t.id)}" style="font-size:var(--text-xs);min-height:14px;margin-top:4px;"></div>
        </div>
      </div>`).join('');

    list.querySelectorAll('[data-adm-del-token]').forEach(btn => {
      btn.addEventListener('click', async () => {
        if (!await uiModule.styledConfirm('Revoke this API token? External integrations using it will stop working.', { confirmText: 'Revoke', danger: true })) return;
        try {
          await apiJson(`/api/tokens/${btn.dataset.admDelToken}`, { method: 'DELETE' });
          uiModule.showToast('API token revoked');
        } catch (e) { uiModule.showError(`Could not revoke the token: ${errorText(e)}`); }
        loadTokens();
        try { window.dispatchEvent(new CustomEvent('outis-integrations-changed')); } catch (_) {}
      });
    });
    list.querySelectorAll('[data-adm-tok-toggle]').forEach(btn => {
      btn.addEventListener('click', () => {
        const panel = list.querySelector(`[data-adm-tok-perm="${btn.dataset.admTokToggle}"]`);
        if (!panel) return;
        panel.style.display = panel.style.display === 'none' ? '' : 'none';
      });
    });
    list.querySelectorAll('.adm-tok-rename').forEach(input => {
      const original = input.value;
      const commit = async () => {
        const name = (input.value || '').trim();
        if (!name || name === original) return;
        try {
          await apiJson(`/api/tokens/${input.dataset.tokenId}`, { method: 'PATCH', body: { name }, fallback: 'Save failed' });
          loadTokens();
        } catch (_) { input.value = original; }
      };
      input.addEventListener('blur', commit);
      input.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); input.blur(); } });
    });
    list.querySelectorAll('.adm-tok-scope').forEach(cb => {
      cb.addEventListener('change', async () => {
        const tokenId = cb.dataset.tokenId;
        const panel = list.querySelector(`[data-adm-tok-perm="${tokenId}"]`);
        const msg = list.querySelector(`.adm-tok-scope-msg[data-token-id="${tokenId}"]`);
        const shown = Array.from(panel.querySelectorAll('.adm-tok-scope')).map(input => input.dataset.scope);
        const checked = Array.from(panel.querySelectorAll('.adm-tok-scope:checked')).map(input => input.dataset.scope);
        const scopes = mergeScopes(scopesById.get(String(tokenId)), shown, checked);
        try {
          const d = await apiJson(`/api/tokens/${tokenId}`, { method: 'PATCH', body: { scopes }, fallback: 'Failed' });
          let adjusted = false;
          if (Array.isArray(d?.scopes)) {
            scopesById.set(String(tokenId), d.scopes);
            adjusted = syncScopeBoxes(panel.querySelectorAll('.adm-tok-scope'), d.scopes);
          }
          if (msg) {
            msg.textContent = 'Saved';
            msg.style.color = 'var(--green)';
            setTimeout(() => { msg.textContent = ''; }, adjusted ? 3000 : 1200);
          }
        } catch (err) {
          cb.checked = !cb.checked;
          if (msg) { msg.textContent = (err && err.message) || 'Failed'; msg.style.color = 'var(--red)'; }
        }
      });
    });
  } catch (e) { renderError(list, { text: 'Could not load the API tokens.', error: e, onRetry: loadTokens }); }
}

function initTokenForm() {
  const addBtn = el('adm-tokenAddBtn');
  if (!addBtn || addBtn.dataset.bound) return;
  addBtn.dataset.bound = '1';
  addBtn.addEventListener('click', async () => {
    const msg = el('adm-tokenMsg');
    const reveal = el('adm-tokenReveal');
    msg.textContent = ''; msg.className = ''; reveal.style.display = 'none';
    const name = el('adm-tokenName').value.trim();
    if (!name) { msg.textContent = 'Token name is required'; msg.className = 'admin-error'; return; }
    const fd = new FormData(); fd.append('name', name);
    const scopes = (el('adm-tokenScopes')?.value || '').trim();
    if (scopes) fd.append('scopes', scopes);
    try {
      const data = await apiJson('/api/tokens', { form: fd, fallback: 'Failed' });
      el('adm-tokenValue').textContent = data.token;
      reveal.style.display = '';
      el('adm-tokenName').value = '';
      if (el('adm-tokenScopes')) el('adm-tokenScopes').selectedIndex = 0;
      loadTokens();
    } catch (e) { msg.textContent = errorText(e, 'Request failed'); msg.className = 'admin-error'; }
  });
  const TOKEN_COPY_ICON = icon('copy', { size: 13 });
  const TOKEN_CHECK_ICON = icon('check', { size: 13 });
  el('adm-tokenCopyBtn')?.addEventListener('click', () => {
    const val = el('adm-tokenValue').textContent;
    const btn = el('adm-tokenCopyBtn');
    copyText(val).then(() => {
      btn.innerHTML = TOKEN_CHECK_ICON;
      btn.style.color = 'var(--accent)';
      btn.style.opacity = '1';
      setTimeout(() => {
        btn.innerHTML = TOKEN_COPY_ICON;
        btn.style.color = '';
        btn.style.opacity = '0.7';
      }, 1600);
    });
  });
}

async function loadWebhooks() {
  const list = el('adm-whList');
  if (!list) return;
  try {
    const hooks = await apiJson('/api/webhooks');
    if (!hooks.length) { list.innerHTML = emptyHtml({ text: 'No webhooks configured', compact: true }); return; }
    list.innerHTML = hooks.map(w => {
      const events = (w.events || []).map(e => `<span class="admin-badge" title="Event ${esc(e)}">${esc(WEBHOOK_EVENT_LABELS[e] || e)}</span>`).join(' ');
      const statusBadge = w.last_status_code
        ? `<span class="admin-badge" style="background:${w.last_status_code < 400 ? 'color-mix(in srgb, var(--fg) 20%, transparent)' : 'color-mix(in srgb, var(--red) 20%, transparent)'};color:${w.last_status_code < 400 ? 'var(--fg)' : 'var(--red)'};">${w.last_status_code}</span>`
        : '';
      const lastTriggered = w.last_triggered_at ? fmtDateTime(w.last_triggered_at) : 'Never';
      const errorText = w.last_error ? `<div style="font-size:0.75rem;color:var(--red);margin-top:0.2rem;">Error: ${esc(w.last_error.substring(0, 80))}</div>` : '';
      return `
        <div class="admin-ep-item" style="flex-wrap:wrap;">
          <div class="admin-ep-info" style="flex:1;min-width:200px;">
            <div class="admin-ep-name">${esc(w.name)} ${w.is_active ? '' : '<span class="admin-badge admin-badge-off">disabled</span>'} ${w.has_secret ? '<span class="admin-badge">signed</span>' : ''}</div>
            <div class="admin-ep-detail">${esc(w.url)}</div>
            <div style="margin-top:0.3rem;">${events}</div>
            <div class="admin-ep-detail">Last: ${lastTriggered} ${statusBadge}</div>
            ${errorText}
          </div>
          <div class="admin-ep-actions">
            <button class="admin-btn-sm" data-adm-wh-test="${w.id}">Test</button>
            <button class="admin-btn-sm" data-adm-wh-toggle="${w.id}">${w.is_active ? 'Disable' : 'Enable'}</button>
            <button class="admin-btn-delete" data-adm-wh-delete="${w.id}">Delete</button>
          </div>
        </div>`;
    }).join('');
    list.querySelectorAll('[data-adm-wh-test]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const msg = el('adm-whMsg'); msg.textContent = 'Sending test...'; msg.className = '';
        try {
          const res = await fetch(`/api/webhooks/${btn.dataset.admWhTest}/test`, { method: 'POST', credentials: 'same-origin' });
          msg.textContent = res.ok ? 'Test sent!' : 'Test failed'; msg.className = res.ok ? 'admin-success' : 'admin-error';
          setTimeout(() => loadWebhooks(), 1000);
        } catch (e) { msg.textContent = errorText(e); msg.className = 'admin-error'; }
      });
    });
    list.querySelectorAll('[data-adm-wh-toggle]').forEach(btn => {
      btn.addEventListener('click', async () => {
        try { await apiJson(`/api/webhooks/${btn.dataset.admWhToggle}`, { method: 'PATCH' }); }
        catch (e) { uiModule.showError(`Could not change the webhook: ${errorText(e)}`); }
        loadWebhooks();
      });
    });
    list.querySelectorAll('[data-adm-wh-delete]').forEach(btn => {
      btn.addEventListener('click', async () => {
        if (!await uiModule.styledConfirm('Delete this webhook?', { confirmText: 'Delete', danger: true })) return;
        try { await apiJson(`/api/webhooks/${btn.dataset.admWhDelete}`, { method: 'DELETE' }); uiModule.showToast('Webhook deleted'); }
        catch (e) { uiModule.showError(`Could not delete the webhook: ${errorText(e)}`); }
        loadWebhooks();
      });
    });
  } catch (e) { renderError(list, { text: 'Could not load the webhooks.', error: e, onRetry: loadWebhooks }); }
}

function initWebhookForm() {
  const addBtn = el('adm-whAddBtn');
  if (!addBtn || addBtn.dataset.bound) return;
  addBtn.dataset.bound = '1';
  addBtn.addEventListener('click', async () => {
    const msg = el('adm-whMsg');
    msg.textContent = ''; msg.className = '';
    const name = el('adm-whName').value.trim();
    const url = el('adm-whUrl').value.trim();
    const secret = el('adm-whSecret').value.trim();
    const events = Array.from((modalEl || document).querySelectorAll('.adm-wh-event:checked')).map(e => e.value).join(',');
    if (!name) { msg.textContent = 'Name is required'; msg.className = 'admin-error'; return; }
    if (!url) { msg.textContent = 'URL is required'; msg.className = 'admin-error'; return; }
    if (!events) { msg.textContent = 'Select at least one event'; msg.className = 'admin-error'; return; }
    const fd = new FormData();
    fd.append('name', name); fd.append('url', url); fd.append('secret', secret); fd.append('events', events);
    try {
      await apiJson('/api/webhooks', { form: fd, fallback: 'Failed' });
      msg.textContent = 'Webhook added'; msg.className = 'admin-success'; el('adm-whName').value = ''; el('adm-whUrl').value = ''; el('adm-whSecret').value = ''; loadWebhooks();
    } catch (e) { msg.textContent = errorText(e); msg.className = 'admin-error'; }
  });
}




let logsPollInterval = null;
let isLogsPolling = false;
let cachedLogs = [];
let logsAbortController = null;

function renderLogs(isAutoPoll = false) {
  const consoleContainer = el('log-console-container');
  const levelSelect = el('log-level-select');
  const searchInput = el('log-search-input');

  if (!consoleContainer) return;

  const levelFilter = levelSelect ? levelSelect.value : 'ALL';
  const searchQuery = searchInput ? searchInput.value.trim().toLowerCase() : '';

  let logs = cachedLogs;

  if (levelFilter !== 'ALL') {
    const levels = levelFilter === 'ERROR' ? ['ERROR', 'CRITICAL'] : [levelFilter];
    logs = logs.filter(line => levels.some(l => line.includes(` - ${l} - `)));
  }

  if (searchQuery) {
    logs = logs.filter(line => line.toLowerCase().includes(searchQuery));
  }

  if (logs.length === 0) {
    consoleContainer.innerHTML = emptyHtml({ text: 'No logs match these filters.', compact: true });
    return;
  }

  const atBottom = consoleContainer.scrollHeight - consoleContainer.scrollTop - consoleContainer.clientHeight < 40;

  consoleContainer.innerHTML = logs.map(line => {
    let levelClass = 'log-line-default';

    if (line.includes(' - INFO - ')) {
      levelClass = 'log-line-info';
    } else if (line.includes(' - WARNING - ')) {
      levelClass = 'log-line-warning';
    } else if (line.includes(' - ERROR - ') || line.includes(' - CRITICAL - ')) {
      levelClass = 'log-line-error';
    } else if (line.includes(' - DEBUG - ')) {
      levelClass = 'log-line-debug';
    }

    // XSS escape
    const escaped = esc(line);

    return `<div class="log-line ${levelClass}">${escaped}</div>`;
  }).join('');

  if (!isAutoPoll || atBottom) {
    consoleContainer.scrollTop = consoleContainer.scrollHeight;
  }
}

async function loadLogs(isAutoPoll = false) {
  const consoleContainer = el('log-console-container');
  const limitSelect = el('log-limit-select');

  if (!consoleContainer) return;

  const limit = limitSelect ? limitSelect.value : 200;

  if (logsAbortController) {
    logsAbortController.abort();
  }
  logsAbortController = new AbortController();
  const { signal } = logsAbortController;

  try {
    const res = await fetch(`/api/diagnostics/logs?limit=${limit}`, {
      credentials: 'same-origin',
      signal
    });

    if (!res.ok) {
      if (!isAutoPoll) {
        renderError(consoleContainer, { text: 'The logs could not be loaded.', error: new Error(`HTTP ${res.status}`), onRetry: () => loadLogs() });
      }
      return;
    }

    const data = await res.json();
    if (data.status !== 'success' || !data.logs) {
      if (!isAutoPoll) {
        renderError(consoleContainer, { text: 'The logs could not be loaded.', error: null, onRetry: () => loadLogs() });
      }
      return;
    }

    cachedLogs = data.logs;
    renderLogs(isAutoPoll);
  } catch (err) {
    if (err.name === 'AbortError') {
      return;
    }
    if (!isAutoPoll) {
      renderError(consoleContainer, { text: 'The logs could not be loaded.', error: err, onRetry: () => loadLogs() });
    }
  } finally {
    if (logsAbortController?.signal === signal) {
      logsAbortController = null;
    }
  }
}

function startLogsPolling() {
  if (isLogsPolling) return;
  isLogsPolling = true;
  const toggle = el('log-auto-refresh-toggle');
  if (toggle) toggle.checked = true;

  logsPollInterval = setInterval(() => {
    const modal = el('settings-modal');
    const systemPanel = el('settings-modal')?.querySelector('[data-settings-panel="users"]');

    if (!modal || modal.classList.contains('hidden') || !systemPanel || systemPanel.classList.contains('hidden')) {
      stopLogsPolling();
      return;
    }

    loadLogs(true);
  }, 3000);
}

function stopLogsPolling() {
  if (!isLogsPolling) return;
  isLogsPolling = false;
  if (logsPollInterval) {
    clearInterval(logsPollInterval);
    logsPollInterval = null;
  }
  const toggle = el('log-auto-refresh-toggle');
  if (toggle) toggle.checked = false;
}

function initLogsView() {
  const refreshBtn = el('log-refresh-btn');
  const levelSelect = el('log-level-select');
  const limitSelect = el('log-limit-select');
  const searchInput = el('log-search-input');
  const autoRefreshToggle = el('log-auto-refresh-toggle');

  if (refreshBtn) refreshBtn.addEventListener('click', () => loadLogs(false));
  if (levelSelect) levelSelect.addEventListener('change', () => renderLogs(false));
  if (limitSelect) limitSelect.addEventListener('change', () => loadLogs(false));
  if (searchInput) searchInput.addEventListener('input', () => renderLogs(false));

  if (autoRefreshToggle) {
    autoRefreshToggle.addEventListener('change', (e) => {
      if (e.target.checked) {
        startLogsPolling();
      } else {
        stopLogsPolling();
      }
    });
  }

  whenPageShown(el('log-console-container'), () => loadLogs(false), 'admin-logs');
}

function initAll() {
  modalEl = el('settings-modal');
  const inits = [
    initSignupToggle, initAddUser, initEndpointForm,
    initTokenForm, initWebhookForm, initLogsView,
  ];
  for (const fn of inits) {
    try { fn(); } catch (e) { console.error('Admin init error in', fn.name || 'anonymous', e); }
  }
  initialized = true;
  refreshAll();
}

function refreshAll() {
  whenPageShown(el('adm-userList'), loadUsers, 'admin-users');
  whenPageShown([el('adm-epList-api'), el('adm-epList-models')].filter(Boolean), loadEndpoints, 'admin-endpoints');
  whenPageShown(el('adm-builtin-tools-list'), loadBuiltinTools, 'admin-tools', { fields: true });
  if (window._isAdmin !== false) {
    whenPageShown(el('adm-tokenList'), loadTokens, 'admin-tokens');
    whenPageShown(el('adm-whList'), loadWebhooks, 'admin-webhooks');
  }
  whenPageShown(el('log-console-container'), () => loadLogs(false), 'admin-logs');
}

export function _initData() {
  if (!initialized) initAll();
  else refreshAll();
}

let _refreshedSpell = null;

export function open(tab) {
  const m = document.getElementById('settings-modal');
  const shown = !!m && !m.classList.contains('hidden') && typeof m._settingsPendingClose !== 'function';
  const stale = !initialized || !shown || m.dataset.openSpell !== _refreshedSpell;
  if (stale) _initData();
  settingsModule.open(tab || 'hosts');
  if (stale && m) _refreshedSpell = m.dataset.openSpell;
}

export function close() {
  stopLogsPolling();
  settingsModule.close();
}

export { shouldDisplayEndpointBaseUrl, isFeatherlessEndpoint, endpointDetailHtml, renderFeatherlessPanel };
export { loadEndpoints as loadEndpointLists };

const adminModule = { open, close, _initData, get _initialized() { return initialized; } };
export default adminModule;
