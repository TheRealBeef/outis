import { openContextMenu, closeContextMenu, isContextMenuOpen } from '../widgets/contextMenu.js';
import { clampLeft } from '../widgets/placement.js';
import { icon, CONCEPT } from '../widgets/icons.js';
import { toggleInbox } from '../../notify/inboxTabs.js';
import { openSettingsPage } from '../../settings/toolSettings.js';
import { windowsMenu } from './windowsMenu.js';
import { getWindowBadge, onBadges, badgeText } from './windowBadges.js';
import { toggleRunningPop } from '../../running/index.js';

const PHONE_MAX = 768;
const ICON_SIZE = 16;
const MENU_ICON = 14;

const _byId = (id) => document.getElementById(id);
const _phone = () => window.innerWidth <= PHONE_MAX;
const _dock = () => window.odyDockAreas || null;

let _menuAnchor = null;

function _icons() {
  for (const btn of document.querySelectorAll('#top-bar [data-top-icon]')) {
    if (btn.querySelector(':scope > svg')) continue;
    const name = btn.dataset.topIcon;
    btn.insertAdjacentHTML('afterbegin', icon(CONCEPT[name] || name, { size: ICON_SIZE }));
  }
  for (const id of ['top-chats', 'top-projects']) {
    const b = _byId(id);
    if (b && !b.querySelector('.top-bar-caret')) b.insertAdjacentHTML('beforeend', icon('chevron-down', { size: 12, cls: 'top-bar-caret' }));
  }
}

function _settingsItems() {
  const go = (page) => () => openSettingsPage(page);
  return [
    { label: 'Settings', icon: icon('settings', { size: MENU_ICON }), action: go() },
    { label: 'Account', icon: icon('user-round', { size: MENU_ICON }), action: go('account') },
    { label: 'Appearance', icon: icon('palette', { size: MENU_ICON }), action: go('appearance') },
    { label: 'Shortcuts', icon: icon('keyboard', { size: MENU_ICON }), action: go('shortcuts') },
  ];
}

const MENUS = {
  'top-settings': _settingsItems,
  'top-windows': () => windowsMenu({ settings: true }),
};

function _setExpanded(btn, on) {
  if (!btn) return;
  btn.setAttribute('aria-expanded', String(on));
  btn.classList.toggle('top-bar-open', on);
}

/** Open the menu of bar button `id` ('top-settings' | 'top-windows'). */
export function openMenu(id, { keyboard = false } = {}) {
  const btn = _byId(id);
  const items = MENUS[id]?.();
  if (!btn || !items?.length) return false;
  closeMenu();
  const r = btn.getBoundingClientRect();
  const el = openContextMenu(items, { x: r.left, y: r.bottom + 4, minTop: r.bottom + 4, keyboard, ignore: btn, keepOnScroll: true });
  if (!el) return false;
  el.classList.add('top-bar-pop');
  el.dataset.topAnchor = id;
  const w = el.getBoundingClientRect().width;
  el.style.left = `${clampLeft(Math.round(r.right - w), w)}px`;
  _menuAnchor = btn;
  _setExpanded(btn, true);
  const mo = new MutationObserver(() => {
    if (el.isConnected) return;
    mo.disconnect();
    if (_menuAnchor === btn) { _menuAnchor = null; _setExpanded(btn, false); }
  });
  mo.observe(document.body, { childList: true });
  return true;
}

export function closeMenu() {
  if (_menuAnchor && isContextMenuOpen()) closeContextMenu();
  if (_menuAnchor) _setExpanded(_menuAnchor, false);
  _menuAnchor = null;
}

/** Home: the dashboard (a fresh blank chat under it). */
export function goHome() {
  return window.homeDashboard?.goHome?.();
}

function _wireButtons() {
  _byId('top-new-chat')?.addEventListener('click', (e) => {
    e.preventDefault();
    window.newChat?.();
  });
  _byId('top-home')?.addEventListener('click', (e) => { e.preventDefault(); goHome(); });
  const running = _byId('top-running');
  running?.addEventListener('click', (e) => { e.stopPropagation(); closeMenu(); toggleRunningPop(running); });
  const inbox = _byId('top-inbox');
  inbox?.addEventListener('click', (e) => { e.stopPropagation(); toggleInbox(inbox); });
  for (const id of Object.keys(MENUS)) {
    const btn = _byId(id);
    if (!btn) continue;
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      if (_menuAnchor === btn) { closeMenu(); return; }
      openMenu(id, { keyboard: e.detail === 0 });
    });
    btn.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowDown') return;
      e.preventDefault();
      if (_menuAnchor !== btn) openMenu(id, { keyboard: true });
    });
  }
}


function _paintDot(btn, dot, pulse) {
  if (dot) btn.dataset.railDot = dot; else delete btn.dataset.railDot;
  if (dot && pulse) btn.dataset.railPulse = ''; else delete btn.dataset.railPulse;
}

function _paintRunning() {
  const b = getWindowBadge('running');
  const count = b?.count || 0;
  const run = _byId('top-running');
  if (run) {
    let badge = run.querySelector(':scope > .needs-you-badge');
    if (!count) badge?.remove();
    else {
      if (!badge) {
        badge = document.createElement('span');
        badge.className = 'needs-you-badge needs-you-badge-rail';
        badge.setAttribute('aria-hidden', 'true');
        run.appendChild(badge);
      }
      badge.textContent = badgeText(count);
    }
    _paintDot(run, b?.dot || '', !!b?.pulse);
    const label = count ? `Running: ${count} now` : 'Running';
    run.setAttribute('aria-label', label);
    run.dataset.twTitle = label;
  }
  const win = _byId('top-windows');
  if (win) {
    _paintDot(win, count ? (b?.dot || 'run') : '', count ? !!b?.pulse : false);
    win.setAttribute('aria-label', count ? `Windows (${count} running)` : 'Windows');
  }
}


function _paintMessages() {
  const btn = _byId('top-messages');
  if (!btn) return;
  const count = getWindowBadge('messages')?.count || 0;
  let badge = btn.querySelector(':scope > .needs-you-badge');
  if (!count) badge?.remove();
  else {
    if (!badge) {
      badge = document.createElement('span');
      badge.className = 'needs-you-badge needs-you-badge-rail';
      badge.setAttribute('aria-hidden', 'true');
      btn.appendChild(badge);
    }
    badge.textContent = badgeText(count);
  }
  const label = count ? `Messages: ${count} unread` : 'Messages';
  btn.setAttribute('aria-label', label);
  btn.dataset.twTitle = label;
}


function _syncChatTitle() {
  const on = !_phone() && !(_dock()?.isChatDocked?.());
  const root = document.documentElement;
  if (root.classList.contains('chat-title-top') !== on) root.classList.toggle('chat-title-top', on);
}

function _wireChatTitle() {
  const menu = () => _byId('export-dropdown-menu');
  const run = {
    'export-move-btn': () => _dock()?.openMenu?.(_byId('export-dl-btn'), 'chat', { keyboard: false }),
    'export-model-btn': () => _byId('model-picker-btn')?.click(),
    'export-nobody-btn': () => _byId('incognito-btn')?.click(),
  };
  for (const [id, fn] of Object.entries(run)) {
    _byId(id)?.addEventListener('click', (e) => {
      e.stopPropagation();
      menu()?.classList.remove('open');
      setTimeout(fn, 0);
    });
  }
  const close = _byId('chat-close-btn');
  close?.addEventListener('click', (e) => {
    e.stopPropagation();
    menu()?.classList.remove('open');
    goHome();
  });
  const syncClose = () => { if (close) close.hidden = !window.sessionModule?.getCurrentSessionId?.(); };
  window.addEventListener('outis:chat-switched', syncClose);
  window.addEventListener('outis:chat-blank', syncClose);
  syncClose();
  window.addEventListener('outis:dock-layout', _syncChatTitle);
  window.addEventListener('outis:layout-changed', _syncChatTitle);
  window.addEventListener('resize', _syncChatTitle);
  _syncChatTitle();
}

function _init() {
  if (!_byId('top-bar')) return;
  _icons();
  _wireButtons();
  _wireChatTitle();
  onBadges((key) => { if (key === 'running') _paintRunning(); else if (key === 'messages') _paintMessages(); });
  _paintRunning();
  _paintMessages();
  window.addEventListener('resize', () => { if (_menuAnchor) closeMenu(); });
}

if (typeof window !== 'undefined') window.odyTopBar = { openMenu, closeMenu, goHome };

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _init, { once: true });
  else _init();
}
