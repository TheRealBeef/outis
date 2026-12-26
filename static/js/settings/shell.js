import { activateSettingsPanel, getActiveSettingsTab } from './navigation.js';
import { showSettingsModal, hideSettingsModal } from './lifecycle.js';
import { isAdminManagedSettingsTab, getSettingsPanel, DEFAULT_SETTINGS_PANEL_ID } from './registry.js';
import { syncSettingsPeek } from './peek.js';
import { registerView, pushView } from '../ui/window/viewHistory.js';

/**
 * @param {object} options
 * @param {() => Element|null} options.getModal          the Settings modal, once initialized
 * @param {() => void} options.ensureInitialized         first-open panel initialization
 * @param {() => void} options.syncAppearanceCheckboxes  Appearance panel state refresh
 * @param {() => boolean} options.isAdmin                current admin status
 * @param {() => object|null} options.getAdminModule     the lazily loaded admin module
 */
export function createSettingsShell(options = {}) {
  const getModal = options.getModal;
  const ensureInitialized = options.ensureInitialized;
  const syncAppearanceCheckboxes = options.syncAppearanceCheckboxes;
  const isAdmin = options.isAdmin;
  const getAdminModule = options.getAdminModule;

  const _modal = () => (typeof getModal === 'function' ? getModal() : null);
  const _admin = () => (typeof getAdminModule === 'function' ? getAdminModule() : null);

  let _rootTab = null;
  let _opening = false;
  function _noteView(tab) {
    if (_opening) { _rootTab = tab; return; }
    pushView('settings', !tab || tab === _rootTab ? null : { tab });
  }
  registerView('settings', (state) => {
    const tab = state?.tab || _rootTab;
    const btn = tab && _modal()?.querySelector(`[data-settings-tab="${CSS.escape(tab)}"]`);
    if (!btn) return false;
    btn.click();
    return true;
  });

  function onPanelActivated(tab) {
    _noteView(tab);
    document.body.classList.toggle('settings-appearance-open', tab === 'appearance');
    syncSettingsPeek(_modal(), tab === 'appearance');

    if (tab === 'hosts') {
      import('../models/hosts.js')
        .then(m => m.openHostsPanel(_modal()))
        .catch(err => console.warn('Hosts panel failed to load', err));
    }
    if (tab === 'roles') {
      import('../models/roles.js')
        .then(m => m.openRolesPanel(_modal()))
        .catch(err => console.warn('Roles panel failed to load', err));
    }
    if (tab === 'setup') {
      import('./setupChain.js')
        .then(m => m.openSetupPanel(_modal(), { close }))
        .catch(err => console.warn('Set up panel failed to load', err));
    }
    if (tab === 'personas') {
      import('../agent/personaEditor.js')
        .then(m => m.mount())
        .catch(err => console.warn('Personas panel failed to load', err));
    }
    if (tab === 'data') {
      import('./dataPage.js')
        .then(m => m.openDataPanel(_modal()))
        .catch(err => console.warn('Data panel failed to load', err));
    }
    try {
      document.dispatchEvent(new CustomEvent('outis:settings-panel-activated', { detail: { tab } }));
    } catch (_) {}
  }

  function openAdminTab(tab) {
    const admin = _admin();
    if (admin && typeof admin.open === 'function') {
      admin.open(tab);
      return true;
    }
    return false;
  }

  function syncAdminVisibility() {
    const modalEl = _modal();
    if (!modalEl) return;
    const admin = typeof isAdmin === 'function' ? !!isAdmin() : false;
    modalEl.querySelectorAll('.admin-only').forEach(el => {
      el.style.display = admin ? '' : 'none';
    });
  }

  function open(tab) {
    if (typeof ensureInitialized === 'function') ensureInitialized();
    if (tab && !getSettingsPanel(tab)) tab = DEFAULT_SETTINGS_PANEL_ID;

    if (typeof syncAppearanceCheckboxes === 'function') syncAppearanceCheckboxes();

    const modalEl = _modal();
    // A nav row that opens a window (Archive & Trash) is never the page a bare open lands on
    if (!tab && getSettingsPanel(getActiveSettingsTab(modalEl))?.opensWindow) tab = DEFAULT_SETTINGS_PANEL_ID;
    _opening = !modalEl || modalEl.classList.contains('hidden') || !!modalEl._settingsPendingClose;
    if (modalEl && (modalEl.classList.contains('hidden') || !modalEl.dataset.openSpell)) {
      modalEl.dataset.openSpell = String((Number(modalEl.dataset.openSpell) || 0) + 1);
    }
    showSettingsModal(modalEl);
    syncAdminVisibility();

    if (tab) {
      activateSettingsPanel(modalEl, tab);
    }

    const activeTab = tab || getActiveSettingsTab(modalEl);
    try { onPanelActivated(activeTab); } finally { _opening = false; }

    const admin = _admin();
    if (isAdminManagedSettingsTab(activeTab) && admin && !admin._initialized) {
      admin._initData();
    }
  }

  function close() {
    const modalEl = _modal();
    if (!modalEl) return;

    document.body.classList.remove('settings-appearance-open');
    syncSettingsPeek(modalEl, false);

    hideSettingsModal(modalEl);
  }

  return { open, close, onPanelActivated, openAdminTab, syncAdminVisibility };
}
