import { apiJson } from '../ui/boot/http.js';
/** Chat Overrides window (inject prefix/suffix, group chat). */

let API_BASE = '';
let presets = {};

export function init(apiBase) {
  API_BASE = apiBase;
  initCharTabs();
}

function initCharTabs() {
  document.querySelectorAll('.preset-tab[data-chartab]').forEach(tab => {
    tab.addEventListener('click', () => {
      const target = tab.dataset.chartab;
      document.querySelectorAll('.preset-tab[data-chartab]').forEach(t => t.classList.toggle('active', t === tab));
      document.querySelectorAll('.preset-chartab[data-chartab-panel]').forEach(p => {
        p.style.display = p.dataset.chartabPanel === target ? '' : 'none';
      });
    });
  });
}

function _custom() {
  const c = presets.custom;
  return (c && typeof c === 'object') ? c : { inject_prefix: '', inject_suffix: '', enabled: false };
}

/** Overrides on and non-empty. */
export function overridesOn() {
  const c = _custom();
  return c.enabled !== false && !!(c.inject_prefix || c.inject_suffix);
}

async function _post(config) {
  const out = await apiJson(`${API_BASE}/api/presets/custom`, { body: config }).catch(() => ({}));
  return !!out.success;
}

/** Load presets from server. */
export async function loadPresets(showError) {
  try {
    const res = await fetch(`${API_BASE}/api/presets`);
    presets = await res.json();
    setTimeout(() => { _syncIndicator(); }, 0);
  } catch (error) {
    console.error('Failed to load presets:', error);
    if (showError) showError('Failed to load presets');
  }
}

/** Open Chat Overrides window ('' / 'inject' or 'group'). */
export function openCustomPresetModal(openTab = '') {
  const modal = document.getElementById('custom-preset-modal');
  if (!modal) return;
  const c = _custom();
  const prefixInput = document.getElementById('inject-prefix');
  const suffixInput = document.getElementById('inject-suffix');
  if (prefixInput) prefixInput.value = c.inject_prefix || '';
  if (suffixInput) suffixInput.value = c.inject_suffix || '';

  function _updateStartBtn() {
    const btn = document.getElementById('save-custom-preset');
    if (!btn) return;
    const activeTab = document.querySelector('.preset-tab.active')?.dataset.chartab || 'inject';
    btn.textContent = activeTab === 'group' ? 'Start Group' : 'Turn on';
    const cancelBtn = document.getElementById('cancel-custom-preset');
    if (cancelBtn) {
      const groupOn = !!(window.groupModule && window.groupModule.isActive && window.groupModule.isActive());
      const featOn = activeTab === 'group' ? groupOn : overridesOn();
      cancelBtn.style.display = featOn ? '' : 'none';
      cancelBtn.textContent = activeTab === 'group' ? 'Cancel group' : 'Turn off';
    }
  }
  document.querySelectorAll('.preset-tab[data-chartab]').forEach(tab => {
    if (tab._startLabelSync) tab.removeEventListener('click', tab._startLabelSync);
    tab._startLabelSync = _updateStartBtn;
    tab.addEventListener('click', _updateStartBtn);
  });
  const _cancelBtn = document.getElementById('cancel-custom-preset');
  if (_cancelBtn && !_cancelBtn._wired) {
    _cancelBtn._wired = true;
    _cancelBtn.addEventListener('click', () => {
      const t = document.querySelector('.preset-tab.active')?.dataset.chartab || 'inject';
      if (t === 'group') {
        try { if (window.groupModule && window.groupModule.stopGroup) window.groupModule.stopGroup(); } catch {}
        if (window._syncGroupIndicator) window._syncGroupIndicator(false);
      } else {
        deactivateOverrides({ save: true });
      }
      const m = document.getElementById('custom-preset-modal');
      if (m) m.classList.add('hidden');
    });
  }
  _updateStartBtn();
  modal.classList.remove('hidden');
  if (openTab) {
    const tab = document.querySelector(`.preset-tab[data-chartab="${openTab}"]`);
    if (tab) tab.click();
  }
}

/** Save Inject tab; turn overrides on. */
export async function saveCustomPreset(showToast, showError) {
  try {
    if (window.groupModule && window.groupModule.isActive()) {
      window.groupModule.stopGroup();
      if (window._syncGroupIndicator) window._syncGroupIndicator(false);
    }
  } catch (_) {}
  const config = {
    enabled: true,
    inject_prefix: document.getElementById('inject-prefix')?.value || '',
    inject_suffix: document.getElementById('inject-suffix')?.value || '',
  };
  try {
    if (!(await _post(config))) {
      if (showError) showError('Could not save the Chat Overrides');
      return;
    }
    presets.custom = { ...(presets.custom || {}), ...config };
    _syncIndicator();
    if (showToast) showToast(overridesOn() ? 'Chat Overrides on' : 'Chat Overrides saved (nothing to add)');
    document.getElementById('custom-preset-modal')?.classList.add('hidden');
  } catch (error) {
    console.error('Error saving the Chat Overrides:', error);
    if (showError) showError('Could not save the Chat Overrides');
  }
}

/** Prefix / suffix for next message (empty while off). */
export function getInject() {
  if (!overridesOn()) return { prefix: '', suffix: '' };
  const c = _custom();
  return { prefix: c.inject_prefix || '', suffix: c.inject_suffix || '' };
}

/** Turn overrides off (``save``: persist on server). Text kept. */
export function deactivateOverrides({ save = false } = {}) {
  if (presets.custom) presets.custom.enabled = false;
  _syncIndicator();
  if (save) {
    _post({ ..._custom(), enabled: false }).then((ok) => {
      if (!ok) window.uiModule?.showError?.("Couldn't save turning off the Chat Overrides; they may come back after a reload.");
    });
  }
}

/** Composer chip: shown while on; click opens, x turns off. */
function _syncIndicator() {
  const btn = document.getElementById('character-indicator-btn');
  const nameSpan = document.getElementById('character-indicator-name');
  const miniBtn = document.getElementById('overflow-preset-btn');
  const on = overridesOn();
  if (miniBtn) miniBtn.classList.toggle('active', on);
  if (!btn) return;
  btn.style.display = on ? '' : 'none';
  btn.classList.toggle('active', on);
  if (nameSpan) { nameSpan.textContent = 'Chat Overrides'; nameSpan.style.display = ''; }
  btn.title = 'Chat Overrides on: click to change, x to turn off';
  if (!btn._wired) {
    btn._wired = true;
    btn.addEventListener('click', (e) => {
      if (e.target.closest('.tool-indicator-x')) { deactivateOverrides({ save: true }); return; }
      openCustomPresetModal('inject');
    });
  }
}

const presetsModule = {
  init,
  loadPresets,
  openCustomPresetModal,
  saveCustomPreset,
  overridesOn,
  getInject,
  deactivateOverrides,
};

export default presetsModule;
