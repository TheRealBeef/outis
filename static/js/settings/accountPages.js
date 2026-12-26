import { applyRowGrammar, markChangedRows, openDrawer, borrowNodes } from './kit.js';
import { initAppearanceCards, refreshAppearanceCards } from './appearance.js';

const _done = new WeakSet();

function _panel(modalEl, tab) {
  return modalEl ? modalEl.querySelector(`[data-settings-panel="${tab}"]`) : null;
}


function _defaultOff() {
  return window.UI_VIS_DEFAULT_OFF || new Set();
}

/** Dot on tile whose switch differs from default. */
function _markTile(input) {
  const tile = input && input.closest('.vis-row');
  if (!tile || input.hasAttribute('data-vis-owner')) return;
  const off = input.dataset.uiKey ? _defaultOff().has(input.dataset.uiKey) : input.dataset.visDefault !== 'on';
  tile.classList.toggle('set-changed', input.checked === off);
}

function _markTiles(panel) {
  panel.querySelectorAll('.vis-row input[type="checkbox"]').forEach(_markTile);
}

function convertAppearance(panel) {
  panel.classList.add('set-appearance');
  panel.querySelectorAll('.vis-toggles:not(.set-vis-list)').forEach(box => {
    box.classList.add('set-vis-tiles');
    box.setAttribute('role', 'group');
    const title = box.closest('.admin-card')?.querySelector('h2')?.textContent.trim();
    if (title) box.setAttribute('aria-label', title);
  });
  panel.querySelectorAll('.vis-row').forEach(tile => {
    const label = tile.querySelector('.vis-label');
    if (label && !tile.title) tile.title = label.textContent.replace(/\s+/g, ' ').trim();
  });
  panel.addEventListener('change', e => {
    if (e.target.matches('.vis-row input[type="checkbox"]')) setTimeout(() => _markTile(e.target), 0);
  });
  initAppearanceCards(panel);
}


function convertShortcuts(panel) {
  panel.classList.add('set-shortcuts');
}


function convertAccount(panel) {
  const pw = panel.querySelector('#settings-pw-save')?.closest('.admin-card');
  if (pw) applyRowGrammar(pw);
  const tfa = panel.querySelector('#settings-2fa-card');
  if (tfa) applyRowGrammar(tfa);
}


function convertData(panel) {
  for (const id of ['#data-schedule-card', '#data-backups-card']) {
    const card = panel.querySelector(id);
    if (card) applyRowGrammar(card);
  }
}


function convertUsers(panel) {
  const users = panel.querySelector('#adm-userList')?.closest('.admin-card');
  if (users) panel.prepend(users);
  const add = panel.querySelector('#adm-addBtn')?.closest('.admin-card');
  if (add) add.classList.add('set-users-add');
  const reg = panel.querySelector('#adm-signupToggle')?.closest('.admin-card');
  if (reg) applyRowGrammar(reg);
}

/**
 * User privileges in side drawer. Borrowed ``privPanel`` returns hidden on close.
 * @param {string} username
 * @param {HTMLElement} privPanel
 * @param {{opener?: Element, onOpen?: Function}} opts
 */
export function openUserDrawer(username, privPanel, { opener = null, onOpen = null } = {}) {
  if (!privPanel) return null;
  let giveBack = () => {};
  let observer = null;
  const drawer = openDrawer({
    id: `user-${username}`,
    title: username,
    subtitle: 'What this account may use',
    opener,
    onClose: () => {
      if (observer) observer.disconnect();
      giveBack();
      privPanel.classList.add('hidden');
    },
  });
  if (!drawer) return null;
  privPanel.classList.remove('hidden');
  const row = privPanel.closest('.admin-user-row');
  giveBack = borrowNodes([privPanel], drawer.body);
  const list = row && row.parentElement;
  if (list) {
    observer = new MutationObserver(() => drawer.close());
    observer.observe(list, { childList: true });
  }
  if (typeof onOpen === 'function') onOpen();
  return drawer;
}


function convertSystem(panel) {
  const url = panel.querySelector('#set-app-public-url')?.closest('.admin-card');
  if (url) applyRowGrammar(url);
}

const CONVERT = {
  appearance: convertAppearance,
  shortcuts: convertShortcuts,
  account: convertAccount,
  data: convertData,
  users: (panel) => { convertUsers(panel); convertSystem(panel); },
};

const MARK_CHANGED = new Set(['users']);

/** Convert page once; refresh changed marks. */
export function convertAccountPage(modalEl, tab) {
  const fn = CONVERT[tab];
  const panel = _panel(modalEl, tab);
  if (!fn || !panel) return;
  if (!_done.has(panel)) {
    _done.add(panel);
    fn(panel);
    if (MARK_CHANGED.has(tab)) {
      let timer = null;
      panel.addEventListener('change', () => { clearTimeout(timer); timer = setTimeout(() => markChangedRows(panel), 900); });
    }
  }
  if (tab === 'appearance') { _markTiles(panel); refreshAppearanceCards(); }
  if (MARK_CHANGED.has(tab)) markChangedRows(panel);
}

/** Called once from settings.js initAll(). */
export function initAccountPages(modalEl) {
  if (!modalEl) return;
  document.addEventListener('outis:settings-panel-activated', event => {
    const tab = event && event.detail && event.detail.tab;
    if (tab && CONVERT[tab]) convertAccountPage(modalEl, tab);
  });
  const active = modalEl.querySelector('[data-settings-panel]:not(.hidden)');
  if (active) convertAccountPage(modalEl, active.dataset.settingsPanel);
}

export default { initAccountPages, convertAccountPage, openUserDrawer };
