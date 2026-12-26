import { toolWindows, windowByKey, openWindow, windowIcon } from './registry.js';
import { allowed as privilegeAllowed } from '../boot/privileges.js';
import { isWindowVisible } from './uiVisibility.js?v=20261027b9';
import { openSettingsPage } from '../../settings/toolSettings.js';
import { icon } from '../widgets/icons.js';
import { getWindowBadge, badgeText } from './windowBadges.js';

const AREA_NAME = { left: 'Left', right: 'Right', top: 'Top', bottom: 'Bottom' };
const PHONE_MAX = 768;

const _dock = () => (typeof window !== 'undefined' ? window.odyDockAreas || null : null);
const _halfName = (area, half) => (area === 'left' || area === 'right' ? half : (half === 'top' ? 'left' : 'right'));
const _phone = () => typeof window !== 'undefined' && window.innerWidth <= PHONE_MAX;

function _allowed(key) {
  const w = windowByKey(key);
  if (w?.privilege && !privilegeAllowed(w.privilege)) return false;
  if (w?.gate && !(typeof window !== 'undefined' && window.outisWindowGates?.[w.gate])) return false;
  let vis = {};
  try { vis = typeof window !== 'undefined' && window.loadUIVis ? window.loadUIVis() : {}; } catch (_) { vis = {}; }
  return isWindowVisible(key, vis);
}

function _iconOf(key) {
  return windowIcon(windowByKey(key), { size: 14 });
}

/** Desktop: dock a closed window into its stripe area; else open it. */
export function openFromMenu(key, area) {
  const d = _dock();
  const w = windowByKey(key);
  const frame = w && w.el && document.getElementById(w.frame || w.el);
  const open = !!frame && !frame.classList.contains('hidden') && frame.getClientRects().length > 0;
  if (!open && area && d?.openDocked && !_phone()) { d.openDocked(key, area); return; }
  openWindow(key);
}

/**
 * Menu rows (contextMenu.js items). Desktop: stripe groups, then windows on no stripe.
 * Phone (no stripes): one flat list. `settings`: add a Settings row (phone bar).
 */
export function windowsMenu({ settings = false } = {}) {
  const items = [];
  const d = _dock();
  const order = (!_phone() && d?.stripeWindowOrder?.()) || [];
  const listed = new Set();
  if (_phone() && settings) {
    items.push({ label: 'Home', icon: icon('layout-dashboard', { size: 14 }), title: 'The dashboard',
      action: () => window.homeDashboard?.goHome?.() });
  }
  if (_phone() && windowByKey('running') && _allowed('running')) {
    const n = getWindowBadge('running')?.count || 0;
    listed.add('running');
    items.push({ label: n ? `Running (${badgeText(n)})` : 'Running', icon: _iconOf('running'),
      title: n ? `${n} running now` : 'Nothing running now', action: () => openWindow('running') });
  }
  if (_phone()) listed.add('messages');
  let group = '';
  for (const e of order) {
    if (!_allowed(e.key)) continue;
    const g = `${e.area}:${e.half}`;
    if (g !== group) {
      if (group) items.push({ separator: true });
      group = g;
      items.push({ hint: true, label: `${AREA_NAME[e.area]} stripe, ${_halfName(e.area, e.half)}` });
    }
    listed.add(e.key);
    items.push({ label: e.label, icon: _iconOf(e.key), shortcut: d.windowShortcut?.(e.key) || '',
      action: () => openFromMenu(e.key, e.area) });
  }
  const rest = toolWindows().filter((w) => !w.popup && !listed.has(w.key) && _allowed(w.key));
  if (rest.length) {
    if (items.length) items.push({ separator: true });
    if (order.length) items.push({ hint: true, label: 'Not on a stripe' });
    for (const w of rest) items.push({ label: w.label, icon: _iconOf(w.key), action: () => openWindow(w.key) });
  }
  if (settings) {
    items.push({ separator: true },
      { label: 'Settings', icon: icon('settings', { size: 14 }), action: () => openSettingsPage() });
  }
  return items;
}
