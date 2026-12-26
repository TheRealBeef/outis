// Settings window peek (background fade) for Appearance. Fade via color-mix on background, never opacity.

import { byId } from './dom.js';

const PEEK_OPACITY = 55;
const TOGGLE_ID = 'settings-opacity-wrap';

function _toggleEl() {
  return byId(TOGGLE_ID);
}

export function applySettingsPeek(modalEl, on) {
  const content = modalEl && modalEl.querySelector('.settings-modal-content, .modal-content');
  if (!content) return;
  const cards = content.querySelectorAll('.admin-card');
  if (on) {
    const bgMix = `color-mix(in srgb, var(--bg) ${PEEK_OPACITY}%, transparent)`;
    const panelMix = `color-mix(in srgb, var(--panel) ${PEEK_OPACITY}%, transparent)`;
    content.style.setProperty('background', bgMix, 'important');
    content.style.setProperty('backdrop-filter', 'none', 'important');
    content.style.setProperty('-webkit-backdrop-filter', 'none', 'important');
    cards.forEach(c => {
      c.style.setProperty('background', panelMix, 'important');
      c.style.setProperty('backdrop-filter', 'none', 'important');
      c.style.setProperty('-webkit-backdrop-filter', 'none', 'important');
    });
  } else {
    content.style.removeProperty('background');
    content.style.removeProperty('backdrop-filter');
    content.style.removeProperty('-webkit-backdrop-filter');
    cards.forEach(c => {
      c.style.removeProperty('background');
      c.style.removeProperty('backdrop-filter');
      c.style.removeProperty('-webkit-backdrop-filter');
    });
  }
}

export function syncSettingsPeek(modalEl, active) {
  const toggle = _toggleEl();
  if (toggle) toggle.classList.toggle('hidden', !active);
  if (active) {
    applySettingsPeek(modalEl, toggle ? toggle.classList.contains('active') : false);
  } else {
    applySettingsPeek(modalEl, false);
  }
}

export function bindSettingsPeekToggle(modalEl) {
  const toggle = _toggleEl();
  if (!toggle || toggle.dataset.bound === '1') return;
  toggle.dataset.bound = '1';
  toggle.addEventListener('click', () => {
    const on = !toggle.classList.contains('active');
    toggle.classList.toggle('active', on);
    toggle.setAttribute('aria-pressed', on ? 'true' : 'false');
    applySettingsPeek(modalEl, on);
  });
}
