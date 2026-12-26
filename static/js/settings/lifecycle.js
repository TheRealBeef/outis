import { makeWindowDraggable } from '../ui/window/drag.js';
import { raise as raiseWindow } from '../ui/window/toolWindowZOrder.js';

const _dragBound = new WeakSet();
const _closeBound = new WeakSet();

export function bindSettingsDrag(modalEl) {
  if (!modalEl || _dragBound.has(modalEl)) return;

  const header = modalEl.querySelector('.modal-header');
  const content = modalEl.querySelector('.settings-modal-content');
  if (!header || !content) return;

  _dragBound.add(modalEl);
  makeWindowDraggable(modalEl, {
    content,
    header,
    skipSelector: 'button, input, select, .theme-opacity-wrap',
    enableDock: true,
  });
}

export function resetSettingsWindowPlacement(modalEl) {
  const content = modalEl?.querySelector('.settings-modal-content');
  if (!content) return;

  modalEl.classList.remove('modal-left-docked', 'modal-right-docked');

  if (content._leftDockNavObs) {
    try { content._leftDockNavObs.navObs && content._leftDockNavObs.navObs.disconnect(); } catch (_) {}
    try { window.removeEventListener('resize', content._leftDockNavObs.reanchor); } catch (_) {}
    delete content._leftDockNavObs;
  }

  delete content._preDockSnapshot;
  delete content._dockSide;
  delete content._dockSuspended;
  delete content.dataset._tilePreSnap;
  delete content.dataset._tileZone;

  [
    'position', 'left', 'top', 'right', 'bottom', 'margin', 'transform',
    'width', 'height', 'max-width', 'max-height', 'border-radius', 'transition',
  ].forEach(property => content.style.removeProperty(property));
}

export function bindSettingsClose(modalEl, options = {}) {
  if (!modalEl || _closeBound.has(modalEl)) return;
  _closeBound.add(modalEl);

  const closeSettings = options.closeSettings;
  const isTouchInsideModal = options.isTouchInsideModal;

  const closeButton = modalEl.querySelector('.close-btn');
  closeButton?.addEventListener('click', () => {
    if (typeof closeSettings === 'function') closeSettings();
  });

  modalEl.addEventListener('mousedown', event => {
    if (typeof isTouchInsideModal === 'function' && isTouchInsideModal()) return;
    if (event.target === modalEl && typeof closeSettings === 'function') {
      closeSettings();
    }
  });

  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || modalEl.classList.contains('hidden')) return;

    const popoverOpen = modalEl.querySelector(
      '#adm-epLocalMoreMenu, #adm-epApiMoreMenu, #adm-provider-menu, #search-provider-menu, [data-popover-open="1"]'
    );
    if (
      popoverOpen
      && popoverOpen.style.display !== 'none'
      && !popoverOpen.classList.contains('hidden')
    ) {
      return;
    }

    const innerForm = modalEl.querySelector('#unified-intg-form, #set-email-accounts-form');
    if (
      innerForm
      && innerForm.style.display !== 'none'
      && innerForm.children.length > 0
    ) {
      event.preventDefault();
      event.stopPropagation();
      innerForm.style.display = 'none';
      innerForm.innerHTML = '';
      return;
    }

    event.preventDefault();
    event.stopPropagation();
    if (typeof closeSettings === 'function') closeSettings();
  });
}

export function showSettingsModal(modalEl) {
  if (!modalEl) return;
  // Stale close animation must not hide reopened Settings.
  if (typeof modalEl._settingsPendingClose === 'function') modalEl._settingsPendingClose();
  const wasOpen = !modalEl.classList.contains('hidden');
  if (!wasOpen) {
    resetSettingsWindowPlacement(modalEl);
  }
  modalEl.classList.remove('hidden');
  if (wasOpen) raiseWindow(modalEl);
}

export function hideSettingsModal(modalEl) {
  if (!modalEl) return;

  const content = modalEl.querySelector('.modal-content, .settings-modal-content');
  if (content && !content.classList.contains('modal-closing')) {
    content.classList.add('modal-closing');
    let settled = false;
    const onEnd = (event) => { if (!event || event.target === content) settle(true); };
    function settle(hide) {
      if (settled) return;
      settled = true;
      content.removeEventListener('animationend', onEnd);
      if (modalEl._settingsPendingClose === cancel) delete modalEl._settingsPendingClose;
      if (hide) modalEl.classList.add('hidden');
      content.classList.remove('modal-closing');
    }
    function cancel() { settle(false); }
    modalEl._settingsPendingClose = cancel;
    content.addEventListener('animationend', onEnd);
    setTimeout(() => settle(true), 250);
    return;
  }

  modalEl.classList.add('hidden');
}
