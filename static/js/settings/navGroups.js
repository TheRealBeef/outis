import { SETTINGS_GROUPS, SETTINGS_PANELS } from './registry.js';

const _done = new WeakSet();

const DESKTOP_ONLY = new Set(['shortcuts']);
function _isPhone() {
  try { return window.matchMedia('(max-width: 768px) and (pointer: coarse)').matches; } catch (_) { return false; }
}

function _groupAdminOnly(group) {
  if (group.adminOnly) return true;
  const panels = SETTINGS_PANELS.filter(p => p.group === group.id);
  return panels.length > 0 && panels.every(p => p.adminOnly);
}

/** Order nav buttons by registry under group labels; add dropdown. */
export function applyNavGroups(modalEl) {
  const content = modalEl && modalEl.querySelector('.settings-sidebar-content');
  if (!content || _done.has(modalEl)) return;
  _done.add(modalEl);
  content.querySelectorAll('.settings-sidebar-divider, .settings-sidebar-label').forEach(n => n.remove());
  const buttons = new Map(Array.from(content.querySelectorAll('[data-settings-tab]'),
    b => [b.dataset.settingsTab, b]));
  for (const group of SETTINGS_GROUPS) {
    const panels = SETTINGS_PANELS.filter(p => p.group === group.id && buttons.has(p.id));
    if (!panels.length) continue;
    const label = document.createElement('div');
    label.className = 'settings-sidebar-label' + (_groupAdminOnly(group) ? ' admin-only' : '');
    label.dataset.settingsGroup = group.id;
    label.textContent = group.label;
    content.append(label);
    for (const panel of panels) {
      const btn = buttons.get(panel.id);
      btn.dataset.settingsGroup = group.id;
      content.append(btn);
      buttons.delete(panel.id);
    }
  }
  for (const btn of buttons.values()) content.append(btn);
  if (_isPhone()) {
    for (const id of DESKTOP_ONLY) {
      const btn = content.querySelector(`[data-settings-tab="${id}"]`);
      if (btn) btn.hidden = true;
    }
  }

  const wrap = document.createElement('div');
  wrap.className = 'settings-nav-select-wrap';
  const select = document.createElement('select');
  select.className = 'settings-select settings-nav-select';
  select.setAttribute('aria-label', 'Settings page');
  wrap.append(select);
  const search = content.querySelector('.settings-nav-search-wrap');
  if (search) search.after(wrap); else content.prepend(wrap);
  select.addEventListener('change', () => {
    const btn = content.querySelector(`[data-settings-tab="${CSS.escape(select.value)}"]`);
    if (btn) btn.click();
  });
  content.addEventListener('click', event => {
    if (event.target.closest('[data-settings-tab]')) syncNavSelect(modalEl);
  });
  document.addEventListener('outis:settings-panel-activated', () => syncNavSelect(modalEl));
  syncNavSelect(modalEl);
}

/** Refill dropdown with visible pages, select open one. */
export function syncNavSelect(modalEl) {
  const select = modalEl && modalEl.querySelector('.settings-nav-select');
  if (!select) return;
  const content = select.closest('.settings-sidebar-content');
  select.replaceChildren();
  let active = '';
  for (const group of SETTINGS_GROUPS) {
    const og = document.createElement('optgroup');
    og.label = group.label;
    for (const btn of content.querySelectorAll(`[data-settings-tab][data-settings-group="${group.id}"]`)) {
      if (btn.style.display === 'none' || btn.hidden) continue;
      const opt = document.createElement('option');
      opt.value = btn.dataset.settingsTab;
      opt.textContent = btn.textContent.trim();
      og.append(opt);
      if (btn.classList.contains('active')) active = opt.value;
    }
    if (og.children.length) select.append(og);
  }
  if (active) select.value = active;
}

export default { applyNavGroups, syncNavSelect };
