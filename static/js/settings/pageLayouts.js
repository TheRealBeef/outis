import { applyRowGrammar, markChangedRows } from './kit.js';

/** Per page: `grammar` cards. Cards render open; only each card's Advanced group is closed. */
export const PAGE_LAYOUTS = Object.freeze({
  hosts: { grammar: ['#set-modelRequests-card'] },
  models: { grammar: [] },
  personas: { grammar: [] },
  search: { grammar: [] },
  voice: { grammar: [] },
  memory: { grammar: ['#memory-profile-card'] },
  lookout: { grammar: [] },
  trust: { grammar: ['#set-approvalLog-card'] },
  library: { grammar: [] },
});

const _done = new WeakSet();

/** Lay out ``panel`` once (``tab`` = PAGE_LAYOUTS key). */
export function layoutPage(panel, tab) {
  const spec = PAGE_LAYOUTS[tab];
  if (!panel || !spec || _done.has(panel)) return;
  _done.add(panel);
  for (const sel of spec.grammar || []) applyRowGrammar(panel.querySelector(sel));
  let timer = null;
  panel.addEventListener('change', () => {
    clearTimeout(timer);
    timer = setTimeout(() => markChangedRows(panel), 900);
  });
  document.addEventListener('outis:settings-reset', () => { if (panel.isConnected) markChangedRows(panel); });
}

/** Refresh changed dots on open. */
export function openPage(modalEl, tab) {
  if (!PAGE_LAYOUTS[tab]) return;
  const panel = (modalEl || document).querySelector(`[data-settings-panel="${tab}"]`);
  if (!panel) return;
  layoutPage(panel, tab);
  markChangedRows(panel);
}

let _bound = false;

/** Lay out every page once, before any shows. */
export function initPageLayouts(modalEl) {
  const root = modalEl || document;
  for (const tab of Object.keys(PAGE_LAYOUTS)) {
    layoutPage(root.querySelector(`[data-settings-panel="${tab}"]`), tab);
  }
  if (_bound) return;
  _bound = true;
  document.addEventListener('outis:settings-panel-activated', (event) => {
    openPage(modalEl, event && event.detail && event.detail.tab);
  });
}

export default { PAGE_LAYOUTS, layoutPage, openPage, initPageLayouts };
