import { buildToolWindow, toolWindowFor } from '../ui/window/shell.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { addHost, removeHost, refresh as refreshPlan } from './rail.js';
import { icon } from '../ui/widgets/icons.js';
import { registerOpener } from '../ui/window/registry.js';

const MODAL_ID = 'plan-window';
const ICON = icon('milestone', { size: 14 });

let _win = null;
let _body = null;

export function isPlanWindowOpen() { return isWindowShown(document.getElementById(MODAL_ID)); }

export function openPlanWindow() {
  const existing = document.getElementById(MODAL_ID);
  if (_win && _win.isOpen() && existing) {
    existing.classList.remove('hidden');
    refreshPlan({ force: true });
    return;
  }
  existing?.remove();
  const win = buildToolWindow({
    id: MODAL_ID, title: 'Plan', icon: ICON, closeId: 'plan-window-close',
    contentClass: 'plan-window-content',
    body: '<div class="plan-window-body" role="region" aria-label="The chat\'s plan"></div>',
    onClose: () => closePlanWindow(),
    onClosed: () => { if (_win === win) _win = null; },
  });
  _win = win;
  _body = win.modal.querySelector('.plan-window-body');
  addHost(_body, { shown: () => !!_win && _win.isOpen() && !_win.modal.classList.contains('hidden') });
  refreshPlan({ force: true });
}

export function closePlanWindow() {
  if (_body) removeHost(_body);
  _body = null;
  const h = toolWindowFor(MODAL_ID);
  if (h) h.close(); else document.getElementById(MODAL_ID)?.remove();
}

window.planWindow = { open: openPlanWindow, close: closePlanWindow, isOpen: isPlanWindowOpen };
registerOpener('plan', ({ toggle } = {}) => { if (toggle && isPlanWindowOpen()) closePlanWindow(); else openPlanWindow(); });

export default { openPlanWindow, closePlanWindow, isPlanWindowOpen };
